# BranLang benchmarks

This page records how fast the two engines are, where the bytecode VM spends its time, and what was
changed because of it. It belongs to the roadmap item "Performance work on the VM (only with benchmarks
that show the need)". Measure again with `python tools/bench.py` before any further performance work.

## How to run them

```bash
python tools/bench.py                  # every benchmark, both engines, 5 runs each, median
python tools/bench.py --quick          # small sizes, 1 run: a smoke test in a few seconds
python tools/bench.py loops calls      # only these benchmarks
python tools/bench.py --engine vm      # only the VM
python tools/bench.py --profile data   # cProfile the VM on one benchmark
python tools/bench.py --markdown       # the table below
```

Each run is a fresh Python process. The time is `branlang.run()` (lex, parse, compile and run), without
Python's own start-up. Every program prints a `checksum:` line, and the tool reports a problem when the
two engines print different checksums.

## The programs (`benchmarks/*.bl`)

| benchmark | what it does | size `N` (quick) |
|---|---|---|
| `loops` | `for i from 1 to N` and `loop (...)` with arithmetic and `when`/`otherwise`, at the top level (globals) and inside a function (locals) | 300,000 (3,000) |
| `calls` | recursive `fib(N)`, a small helper called `N * N * 100` times, linear recursion | 23 (12) |
| `closures` | `map`/`filter`/`reduce` with lambdas, a counter closure, an adder made by a function | 60,000 (600) |
| `strings` | interpolation, `+`, `join`, `split`, `upper`/`lower`/`trim` | 40,000 (400) |
| `data` | matrix multiplication with nested arrays (`N` x `N`), then `N * 200` objects read and updated | 45 (8) |
| `classes` | a 2-D vector class with `__add__`, method calls and fields (the AST engine got classes later, so the results below have none for it) | 30,000 (300) |
| `engineering` | Simpson's rule on `math.sin(x) * math.exp(-x / 5)`, then an explicit-Euler damped spring with `max`/`abs` | 100,000 (1,000) |

The benchmarks are **not** golden tests in `tests/` (they would be slow at full size, and `tests/` is for
behaviour). Instead each file has a line `// quick checksum: ...` with its answer at the quick size, and
`tests/check_bench.py` (run by `run_tests.py`) checks that answer on both engines in under a second. So the
benchmarks keep working, and every VM optimisation is checked against the AST interpreter.

## Results

Machine: a 4-core Linux x86_64 cloud container, CPython 3.13.18 (PGO/LTO build). Median of 5 runs, in seconds.
Timings on this machine vary by about 5-10% between sessions, so compare numbers from the same session.

**Before** (commit `a2258ae`, the VM as it was):

| benchmark | N | VM (s) | AST (s) | VM/AST | VM speed-up |
|---|---:|---:|---:|---:|---:|
| calls | 23 | 0.731 | 1.130 | 0.65 | 1.55x |
| classes | 30000 | 2.025 | - | - | vm-only |
| closures | 60000 | 1.159 | 1.391 | 0.83 | 1.20x |
| data | 45 | 0.878 | 0.705 | 1.25 | **0.80x** |
| engineering | 100000 | 2.879 | 3.419 | 0.84 | 1.19x |
| loops | 300000 | 4.283 | 4.788 | 0.89 | 1.12x |
| strings | 40000 | 0.510 | 0.510 | 1.00 | 1.00x |

The bytecode VM, which exists to be the fast engine, was only 1.0-1.2x faster than the tree-walking
interpreter on loops, strings and math, and **slower** on array and object access (`data`). Only deep
recursion (`calls`) showed a clear gain.

**After** (this change, same session as the final row of numbers):

| benchmark | N | VM (s) | AST (s) | VM/AST | VM speed-up | VM before → after |
|---|---:|---:|---:|---:|---:|---:|
| calls | 23 | 0.509 | 1.119 | 0.45 | 2.20x | -30% |
| classes | 30000 | 1.436 | - | - | vm-only | -29% |
| closures | 60000 | 0.864 | 1.328 | 0.65 | 1.54x | -25% |
| data | 45 | 0.402 | 0.688 | 0.58 | 1.71x | -54% |
| engineering | 100000 | 2.030 | 3.348 | 0.61 | 1.65x | -29% |
| loops | 300000 | 3.151 | 4.908 | 0.64 | 1.56x | -26% |
| strings | 40000 | 0.351 | 0.514 | 0.68 | 1.46x | -31% |

The two steps separately (VM only, measured one after the other in one session):

| benchmark | before | step 1: dispatch loop | step 2: + fused counting loop |
|---|---:|---:|---:|
| calls | 0.738 | 0.553 | 0.517 |
| classes | 1.984 | 1.425 | 1.400 |
| closures | 1.193 | 0.906 | 0.874 |
| data | 0.874 | 0.476 | 0.411 |
| engineering | 3.005 | 2.231 | 2.079 |
| loops | 4.649 | 3.354 | 3.040 |
| strings | 0.529 | 0.390 | 0.414 |

(The module-member fast path in `GET_INDEX`, see below, came after this table; it saves about 3% more on
`engineering`.)

`python tools/bench.py --quick` on Python 3.11 and 3.12 gives the same checksums and the same picture.

## Where the time went (profile before the change)

`python tools/bench.py --profile <name>` on the old VM. Self time ("tottime") of the top entries:

| benchmark | `VM._execute` itself | `list.append` + `list.pop` | other notable |
|---|---:|---:|---|
| calls | 73% | 20% | `CallFrame.__init__` 1.5% |
| data | 60% | 20% | `_get_member` 17% (incl. its `isinstance` calls), one call per `a[i]` |
| classes | 61% | 17% | `_get_member` 10%, `call_method` 2% (operator `__add__` runs a nested VM loop) |
| closures | 46% | 16% | `call_method` + `call_value` + `_run_frames` 25%: every `map`/`filter`/`reduce` callback |
| engineering | 59% | 16% | `_get_member` 5% (`math.sin`), the math module itself ~15% |
| strings | 60% | 17% | `to_text` 12% |

cProfile cannot see inside `_execute`, so the instruction mix was counted separately (all benchmarks, share
of executed instructions): `GET_LOCAL` 26%, `POP` 13%, `CONST` 11%, `GET_GLOBAL` 8%, `ADD` 7%, `RETURN`,
`JUMP_IF_FALSE`, `CALL`, `MUL`, `LOOP`, `GET_INDEX` about 3% each, `SET_LOCAL`, `RANGE_COND`, `MOD`,
`SET_GLOBAL` about 2% each, everything else under 1%.

The hot spots this showed:

1. **The dispatch chain.** `_execute` is one `if/elif` chain over the opcode. It was in opcode-number order,
   so on average about 9 comparisons ran before the right branch; `ADD` was the 20th test, `GET_INDEX` the
   38th. In CPython every instruction costs roughly 20-35 bytecodes, so these tests were a large share.
2. **Per-instruction lookups.** `stack.append` / `stack.pop` (a method lookup each time), `self.const_globals`,
   `self.handlers`, and two dictionary lookups for each `GET_GLOBAL` (`in`, then `[]`).
3. **Indexing went through a function call.** Every `a[i]`, `obj.key` and `math.sin` called
   `_get_member`, which tests `isinstance(obj, ObjInstance)` before `list`.
4. **Counting loops cost 13 instructions of bookkeeping per iteration**: three `GET_LOCAL`s, `RANGE_COND`,
   `JUMP_IF_FALSE`, `POP` to test the end, `GET_LOCAL` for the loop variable, then `GET_LOCAL`, `GET_LOCAL`,
   `ADD`, `SET_LOCAL`, `POP`, `LOOP` for the step. `for i from a to b` is the most common loop in BranLang
   programs.
5. **Reading the code.** `code` was a `bytearray`; CPython indexes tuples and lists faster (its
   `BINARY_SUBSCR` is specialised for them, not for `bytearray`).

Not hot spots (checked): the safe-mode tick (`limits` is `None` outside safe mode, and in safe mode the
`loops` benchmark ran just as fast: 3.03-3.10 s against 3.02-3.15 s), the line table (only read when an
error happens), and exceptions for control flow (the VM uses none; `break`/`return` are jumps).

## What was changed

All changes are in `vm.py`, `compiler.py` and `bytecode.py`. Output and error texts are unchanged
(including line numbers, the safe-mode time limit, the recursion limit and Stop).

Step 1, without touching opcodes:

- The dispatch chain is ordered by the measured instruction mix (most frequent first). Each branch body is
  the same code as before.
- `stack.append` / `stack.pop`, `const_globals`, `handlers`, `_get_member` and `_set_member` are locals of
  `_execute` (these objects are changed in place and never replaced while a program runs).
- `GET_GLOBAL` does one dictionary lookup (a missing name still gives the same message).
- `GET_INDEX` / `SET_INDEX` have inline fast paths for exactly a `list` with an `int` index in range, a plain
  `dict` with a `str` key, a module member that exists, and an instance field whose name does not start
  with `_` (or any field inside a class). Everything else, and every error, still goes through
  `_get_member` / `_set_member`, which keep the full rules and messages.
- `Chunk.finish()` turns a finished function's code into a tuple.

Step 2, two new opcodes (appended as 61 and 62, after the 58-60 that the scope change added; nothing renumbered or reused):

- `FOR_RANGE slot, offset` tests the counter against the end and step (the same expression `RANGE_COND`
  uses) and pushes the loop variable, or jumps out of the loop. `FOR_STEP slot, offset` adds the step to the
  counter (with exactly `ADD`'s rules), ticks the safe-mode/Stop ticker like `LOOP`, and jumps back. A
  counting loop now has 2 instructions of bookkeeping per iteration instead of 13. `RANGE_COND` is no
  longer emitted, but the VM still runs it. The AST interpreter needed no change.
- `tests/check_safe_mode.py` gained two cases that check the time limit stops an endless counting loop
  (with and without `continue`) on both engines.

Step 2 is in its own commit, so it can be reverted on its own if new opcodes are not wanted; step 1 alone
gives most of the gain (see the step table above).

How behaviour was checked: both test suites, `check_safe_mode.py`, `check_live_run.py`, the new
`check_bench.py`, and a side-by-side run of the old and new VM over every `tests/*.bl`, every
`examples/*.bl` and about 30 extra edge cases (out-of-range and negative indexes, `true` as an index,
private fields inside and outside classes, dunder fields, module members that do not exist, assigning to a
module member, constants, `for` loops with string, `null`, zero, negative and decimal bounds and steps,
`break`/`continue` inside `try`, closures capturing the loop variable, recursion limit inside `try`).
The output was identical, apart from two that differ on every run anyway (a random Gen Z phrase, and the
memory address in the text of a string method shown as a value).

## Conclusion

Optimisation was needed: before this change the VM was not clearly faster than the AST interpreter,
and slower on array and object access. Now it is 1.5-2.2x faster on every benchmark, and 25-54% faster
than before.

What remains (not done, for later and only with new measurements):

- `_execute` is still most of the time. CPython spends roughly 20-35 bytecodes on each VM instruction,
  so the next gains would come from running fewer instructions (for example a statement such as
  `x = x + 1` still ends with `SET_LOCAL` + `POP`), which means more opcodes or compiler changes.
- Callbacks from `map`/`filter`/`reduce` and operator methods (`__add__`) start a nested `_run_frames` /
  `_execute` for every call (`call_method`). A cheaper path would help `closures` and `classes`.
- Calls to built-in and module functions go through `NativeFunction.__call__` and an argument list.
