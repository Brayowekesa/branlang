# BranLang Architecture

This file describes how BranLang is built today and which rules keep it working.
Read it before you change the lexer, parser, either engine, built-ins, stdlib or the web IDE.
To see where the project is going, read [ROADMAP.md](ROADMAP.md). Rules for AI coding assistants are in [AGENTS.md](AGENTS.md).

## 1. The big picture

```
source.bl ──► Lexer ──► tokens ──► Parser ──► AST ─┬─► Interpreter (tree-walking, --ast)
 (lexer.py)            (parser_ast.py)            │
                                                  └─► Compiler ──► bytecode Chunk ──► VM (default)
                                                     (compiler.py)  (bytecode.py)      (vm.py)

Shared by both engines:  natives.py (built-in functions)
                         stdlib/    (import "math", "plot", ...)
                         common.py  (errors, line numbers, error messages)
Front ends:              branlang.py (CLI + REPL), repl.py, app.py (web IDE), run_tests.py
```

BranLang has **one language and two engines**. The VM is the default. The AST interpreter is the
reference implementation, and the test suite runs both. One parser feeds both engines, so a new piece of syntax
is added once to the lexer and parser, then given meaning in each engine.

## 2. Files

| File | Job |
|---|---|
| `lexer.py` | Turns text into tokens. Handles keywords (including aliases such as `yeet` for `throw`), indentation (INDENT/DEDENT), string escapes, `{expr}` interpolation (TEMPLATE tokens), and numbers with `_` separators or scientific notation. |
| `parser_ast.py` | Turns tokens into AST nodes. It stamps `node.line` and `node.file` on every statement for error messages. String interpolation becomes `"" + ...` additions here, so the engines never see it. |
| `interpreter.py` | Tree-walking engine (`python branlang.py --ast file.bl`). It is simple and acts as the reference for what the language means. |
| `compiler.py` | Turns the AST into bytecode, and records a line table (`mark_line`) for error messages. |
| `bytecode.py` | Opcodes, `Chunk`, and VM value types (closures, classes, instances, `NativeFunction`). |
| `vm.py` | Stack-based bytecode engine, the default (`python branlang.py file.bl`). |
| `natives.py` | `make_builtins(Error, call, is_callable)`, the built-in functions shared by both engines (`len`, `map`, `range`, `vibe`, ...). |
| `common.py` | `BranError` and its subclasses, `note_location`, `describe` (the user-facing error text, including the Gen Z wording), and `from_python_error` (turns Python exceptions into BranLang errors). |
| `stdlib/` | Built-in modules loaded with `import "name"`: `math`, `solve`, `stats`, `matrix`, `plot`, `eng`, `genz`, plus `reference.py` (cheat-sheet data). Files starting with `_` are private helpers. |
| `branlang.py` | Command line: `run(source, engine)`, `python branlang.py [--ast] [file.bl]`. Without a file it starts the REPL. |
| `version.py` | The BranLang version (`VERSION`), shown by `python branlang.py --version` and the REPL banner. |
| `repl.py` | Interactive prompt. It keeps state between inputs and prints the value of a bare expression. |
| `app.py`, `templates/index.html` | Flask web IDE: `/run`, `/reference`, `/examples`, `/complete` (optional Gemini autocomplete). |
| `sandbox.py` | Safe mode for the web IDE (section 7): `run_safely` (in-process, both engines) and `run_in_subprocess` (a limited worker process). |
| `webguard.py` | Limits for a shared web IDE (safe mode only): programs running at once, requests per visitor. |
| `Dockerfile`, `requirements-deploy.txt`, `DEPLOY.md` | Hosting the web IDE for other people (gunicorn, a user with no rights). |
| `run_tests.py`, `tests/` | Golden-file tests (`x.bl` → `x.out` / `x.err`), `tests/check_reference.py`, `tests/check_language_doc.py`, `tests/check_language_examples.py`, `tests/check_safe_mode.py`, `tests/check_web_guard.py`, and every `examples/*.bl`. |
| `examples/` | Engineering and math demos, also shown in the IDE's Examples menu. All of them must run without errors. |
| `docs/` | The language reference `docs/LANGUAGE.md` (generated; its hand-written source is `docs/language_template.md`), images and generated reports (for example `docs/TEST_RESULTS.md`). |
| `tools/` | Developer scripts, standard library only. `gen_language_doc.py` writes `docs/LANGUAGE.md` from `docs/language_template.md`, `stdlib/reference.py`, `stdlib.ALIASES` and the lexer's keywords. |

## 3. Invariants (rules that must always hold)

These are the rules the project relies on. Breaking one is a bug, even if the change looks harmless.

1. **Both engines behave the same.** For every program, the VM and the AST interpreter print the same
   output and the same error text. Any behaviour change is made in both engines in the same change.
   The only exception is a test marked `// vm-only` on its first line, for things the AST engine cannot do.
2. **One parser.** Syntax lives only in `lexer.py` and `parser_ast.py`. Syntax sugar (interpolation,
   compound assignment, aliases) is removed in the parser where possible, so the engines stay small.
3. **Built-ins live in one place.** A built-in function goes in `natives.py`, or in a stdlib module, never in only one engine.
   Built-ins take a single `args` list and raise the `Error` class they are given, so `try/catch` works.
4. **Users never see a Python traceback.** Python exceptions become BranLang errors with a line number
   (`common.from_python_error`, `note_location`). Error messages are fixed text that does not change between Python versions.
5. **Plain English first, Gen Z on top.** Every feature has a clear, plain-English name and message. Fun
   aliases (`yeet`, `vibe`, `vibecheck`, `import "genz"`) are optional extras and never the only way to do something.
6. **The core does not depend on the outside world.** The core (lexer, parser, engines, natives, stdlib) uses
   only the Python standard library. Flask and requests are needed only by the web IDE. Hardware, network
   and third-party libraries belong in extensions (section 6), never in the core.
7. **Everything is tested and documented.** A new built-in or module member gets: an entry in
   `stdlib/reference.py` (the cheat sheet), a use in at least one test, and a line in the README if a user will see it.
   `tests/check_reference.py` fails the run when a documented name is missing or has no test.
8. **Examples always run.** `run_tests.py` runs every `examples/*.bl`, so a broken example fails the run.

## 4. How a feature is added (the checklist)

1. **Syntax** (if any): tokens in `lexer.py`, an AST node and parse rule in `parser_ast.py` (stamp `line`/`file`).
2. **AST engine**: a `visit_<Node>` method in `interpreter.py`.
3. **VM**: compile it in `compiler.py`, adding an opcode to `bytecode.py` only if existing ones cannot express it.
   Opcode numbers are never reused or renumbered. Execute it in `vm.py`.
4. **Built-in or module**: `natives.py` or `stdlib/<name>.py` (see section 5).
5. **Tests**: `tests/<feature>.bl` with `.out` (or `.err` for error cases). Cover both engines.
6. **Docs**: `stdlib/reference.py` entry, README section, and an example if it is a user-facing feature.
   New syntax or a change in behaviour also goes into `docs/language_template.md` with a working example.
   Then run `python tools/gen_language_doc.py` to regenerate `docs/LANGUAGE.md` (the tests fail if it is stale,
   and they run every example in it on both engines).
7. Run `python run_tests.py < /dev/null` and `python run_tests.py --ast < /dev/null`. Both must pass.

## 5. The stdlib module contract

```python
# stdlib/<name>.py
def build(ctx):
    # ctx.Error            raise ctx.Error("message"); try/catch can catch it
    # ctx.call(fn, args)   call a BranLang function (lambda, fn, built-in)
    # ctx.is_callable(v)   whether ctx.call can run v
    return {"member": python_function_taking_args_list, "constant": 3.14}
```

- Register the name in `MODULE_NAMES` in `stdlib/__init__.py`, and add plain-English aliases to `ALIASES`.
- `import "name"` (without `.bl`) creates one constant global `name` holding a `stdlib.Module`. Reading a missing
  member gives an error with a "Did you mean ...?" suggestion.
- Figures go through `stdlib.emit_figure(svg)`: the CLI writes SVG files, and the web IDE captures them with
  `capture_figures()` and shows them in the page.
- State that belongs to one program run is cleared by `stdlib.reset_run_state()`, which `branlang.run` calls.
- A module must work in both engines. It touches values only through `ctx`, never through engine internals.

## 6. Core and extensions

BranLang is split into two layers. The boundary is part of the architecture, not a style preference.

**BranLang Core** is the general-purpose language: syntax, both engines, built-ins, and the stdlib modules that
are pure computation (`math`, `solve`, `stats`, `matrix`, `plot`, `eng`, `genz`). Core is small, has no
dependencies beyond the Python standard library, and is safe to run anywhere.

**BranLang Engineering** is an ecosystem of extensions built on top of Core: instruments (serial/USB), Modbus
TCP/RTU, sensor data acquisition, PLC links, real-time monitoring, control simulation, IoT. Rules for extensions:

- An extension uses the **same `build(ctx)` contract** as a stdlib module and is loaded with `import "name"`.
  It needs no change to the lexer, parser or engines. If an extension seems to need new syntax, that is a
  Core proposal and goes through the roadmap first.
- Extensions live **outside the core**, either in an `extensions/` folder or as separate packages, and are
  discovered through one registry (planned: the `branpkg` work in the roadmap). Core never imports an extension.
- Extension dependencies (pyserial, pymodbus, ...) are installed only with the extension, never in the core `requirements.txt`.
- Every hardware extension ships a **simulated backend** (a fake device), so its tests and examples run in CI
  and in the web IDE with no hardware attached.
- Anything that touches hardware, the network or files must be **off by default in the web IDE** and switched on
  by an explicit setting. A program pasted into a public page must never reach a serial port or a PLC.

## 7. Security model (current state)

- The CLI and REPL are trusted: the program runs with the user's permissions (`read_file`, `write_file`, `import "file.bl"`).
  They never turn safe mode on.
- **Full mode.** `python app.py` binds to `127.0.0.1` by default and then runs `/run` programs in the server process
  with the same permissions as the CLI. This is for use on your own machine.
- **Safe mode** (`sandbox.py`, `stdlib.safe_mode`). It is on whenever the IDE may be reachable by others:
  `python app.py` with `BRANLANG_HOST` not a loopback address, or the app served any other way (`flask run`,
  gunicorn, ...), where the bind address is unknown. `BRANLANG_SAFE_MODE=1`/`0` forces it on or off. In safe mode:
  - `read_file`, `write_file` and `import "file.bl"` raise a normal, catchable BranLang error with fixed text
    ("read_file() is turned off in the web playground (safe mode). ..."). Built-in modules (`import "math"`) work.
    Figures are only captured for the page, never written: `plot.save` shows the chart and prints a note instead.
  - **Time limit** (5 s, `BRANLANG_TIME_LIMIT`). `stdlib.safe_mode()` puts a `Limits` object in thread-local run
    state, next to `capture_figures`. Each engine reads it once (`stdlib.limits()`, `None` outside safe mode) and
    calls `tick()` on every loop iteration and function call: the VM on `LOOP` and on each frame push (`CALL`,
    `call_method`), the AST interpreter in `visit_Loop`/`visit_For`/`visit_ForEach` and `BranFunction.__call__`.
    `tick()` checks the clock every 1000 ticks and raises `LimitError` ("The program took longer than 5 seconds and
    was stopped."). `LimitError` is a `BranError` that `try/catch` cannot catch, and `describe` prints it without a
    line number, so both engines give identical text. `plot.func` re-raises it instead of skipping the point.
  - **Worker process.** `/run` runs the program through `sandbox.run_in_subprocess`: a fresh Python process in an
    empty temporary folder, with only a few harmless environment variables (no `GOOGLE_API_KEY`), a memory limit
    (512 MB, `BRANLANG_MEMORY_LIMIT_MB`, via `RLIMIT_AS`) and a CPU limit (POSIX), and a hard kill after the time
    limit plus 2 s. This also stops single operations the tick checks cannot interrupt (e.g. `10 ** 10 ** 9`).
  - **Output limit** (100,000 characters, `BRANLANG_OUTPUT_LIMIT`): `stdlib.LimitedOutput` keeps the first part,
    drops the rest and adds a note. Source code longer than 100,000 characters is refused.
  - **Recursion**: both engines report "Maximum recursion depth exceeded." as a catchable error with a line number
    (the VM's frame limit; the AST interpreter turns Python's `RecursionError` into the same error).
  - `ask()` has no keyboard on the server: it gets empty input and raises "No more input available.".
- What safe mode is **not**: an operating-system jail. The worker runs as the same OS user as the server, and is
  limited by BranLang having no way to reach files, the network or Python internals from a program. Any new
  built-in or module that touches files, the network or hardware **must** check `stdlib.is_safe_mode()` and raise
  `ctx.Error(stdlib.blocked_message(...))`.
- **Shared-server limits** (`webguard.py`, safe mode only): `RunSlots` caps how many programs run at once
  (`BRANLANG_MAX_RUNS`; a run waits up to 3 s for a slot, then gets 503 "busy"), `RateLimiter` caps requests per
  visitor (`/run` 30 a minute, `/complete` 6; 429 with `Retry-After`), requests over 1 MB get 413, and visitors are
  told apart by `X-Forwarded-For` only when `BRANLANG_PROXY_COUNT` says how many trusted proxies are in front.
  These limits live in one process, so the server runs one gunicorn worker with threads.
- **Hosting**: `Dockerfile` (gunicorn, a user with no rights, no `.env` in the image) and [DEPLOY.md](DEPLOY.md).
- The Flask debugger runs only with `FLASK_DEBUG=1`, and is refused on non-loopback addresses: it would let anyone run Python.
- Secrets (`GOOGLE_API_KEY` for `/complete`) are read from `.env`, which is git-ignored and must never be committed.
  `/complete` sends the key in a request header (never in the URL) and returns fixed error text, so the key cannot
  appear in a response. In safe mode `/complete` is off (403) unless `BRANLANG_AUTOCOMPLETE=1`, because it spends the owner's quota.

## 8. Running and testing

```bash
pip install -r requirements.txt          # Flask, python-dotenv, requests (web IDE only)
python branlang.py file.bl               # run with the VM
python branlang.py --ast file.bl         # run with the AST interpreter
python branlang.py                       # REPL
python app.py                            # web IDE at http://127.0.0.1:5000
python run_tests.py < /dev/null          # all tests + reference check + examples (VM)
python run_tests.py --ast < /dev/null    # same on the AST engine
python tools/gen_language_doc.py         # regenerate docs/LANGUAGE.md after editing its template or the cheat sheet
```

Supported Python versions: 3.11, 3.12 and 3.13 (CI runs all three). Files the tests write (such as `output.txt`)
are git-ignored, so a test run leaves the working tree clean.
