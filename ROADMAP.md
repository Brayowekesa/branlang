# BranLang Roadmap

This is the permanent direction of the project. Change it only on purpose: a change to this file needs the
project owner's approval and an entry in the decision log at the bottom. Work that does not fit a milestone
here is either proposed here first or not done.

How the code is built is in [ARCHITECTURE.md](ARCHITECTURE.md). Rules for AI coding assistants are in [AGENTS.md](AGENTS.md).

## Vision

BranLang is a simple, friendly language for **math, engineering and plotting**. Commands read like plain English,
with an optional Gen Z flavour on top. It should not feel like Python or MATLAB, but it should get real work
done, and it runs in a terminal, a REPL and a web IDE.

The project has two layers, and they grow separately:

- **BranLang Core**: the general-purpose language. It covers syntax, the two engines (VM and AST interpreter), built-ins,
  and the pure-computation stdlib (`math`, `solve`, `stats`, `matrix`, `plot`, `eng`, `genz`). Core uses no
  dependencies beyond Python's standard library, is safe to run anywhere, and changes slowly.
- **BranLang Engineering**: an ecosystem of extensions on top of Core. It covers instruments, Modbus, sensors, PLCs,
  monitoring, control and IoT. Extensions are libraries loaded with `import`, never changes to the core language.

## Principles (do not change without a decision-log entry)

1. Plain English first; Gen Z aliases are optional extras, never the only way.
2. One language, two engines, identical behaviour. The test suite proves it on every change.
3. Core stays independent: no hardware, network or third-party dependencies in Core.
4. Extensions use the stdlib `build(ctx)` contract and ship a simulated backend.
5. No Python tracebacks for users: every error is a BranLang error with a line number.
6. Every user-facing name is in the cheat sheet, covered by a test, and documented.
7. Safety before reach: anything that touches files, network or hardware is opt-in, and stays off in a shared web IDE.

## Milestones

Versions: **v0.1.0** is the first release, at the end of M2 (the Core language is frozen there). Each later
milestone that changes what users can do raises the minor version (v0.2.0, v0.3.0, ...); fixes raise the patch
version (v0.1.1). v1.0.0 is decided separately, once Core has been stable in real use. The version lives in
`version.py` (`python branlang.py --version`). The milestones are ordered; a later one does not start
until the one before it is done, except where marked as parallel.

### M0. Core foundation — done
Lexer, parser, AST interpreter and bytecode VM; closures, classes (inheritance, static members, dunder methods),
lambdas, `map`/`filter`/`reduce`, `throw`/`try`/`catch`, string interpolation and escapes, compound assignment,
scientific notation, REPL, error line numbers, friendly error messages.

### M1. Math, engineering and plotting stdlib — done
`math` (with complex numbers), `solve` (roots, systems, derivatives, integrals, ODEs), `stats`, `matrix`,
`plot` (SVG), `eng` (constants, units, circuits), `genz`. Plain-English aliases. Web IDE with examples menu,
chart download (SVG/PNG), cheat sheet. Golden tests on both engines, reference coverage check,
fresh-environment run on Python 3.11–3.13 (see `docs/TEST_RESULTS.md`).

### M2. Stabilise Core — done (v0.1.0)
- Repository clean-up — done (2026-12-06). Stray root files moved to `scratch/` (nothing deleted);
  `output.txt`, which the tests rewrite, is no longer tracked. `my_utils.bl` stays: the tests import it.
- Continuous integration — done (2026-12-05).
- Friendlier first-contact errors — done (2026-12-05). `let`/`var`, `if`/`elif`/`else`, `while`, `def`/`function`,
  `print`/`console.log` and assigning to an undeclared name now suggest the BranLang word. Only the messages
  changed; the syntax is the same, and these words still work as ordinary names.
- A written language reference — done (2026-12-06). [docs/LANGUAGE.md](docs/LANGUAGE.md) covers every statement,
  operator and built-in. The built-ins are generated from `stdlib/reference.py` by `tools/gen_language_doc.py`, and
  the tests fail if the file is stale or any of its examples stops working on either engine.
- Language polish before the freeze — done (2026-12-06): `true`/`false`/`null` print the BranLang way (not Python's
  `True`/`False`/`None`), a `not` operator (also `!`), and errors inside lambdas report the lambda's line on both engines.
- Freeze the Core language surface for the first versioned release — done (2026-12-06), as **v0.1.0**. From now on,
  any change to syntax or keywords needs a decision-log entry approved by the owner.

### M3. Safe web IDE — done
- A sandbox mode for `/run`: no `read_file`/`write_file`/file imports, time and memory limits, output size limit — done (2026-12-06).
- Sandbox mode is the default whenever the IDE is not bound to localhost — done (2026-12-06).
- Shared-server protection — done (2026-12-06): a cap on programs running at once, per-visitor rate limits,
  a request size limit, AI autocomplete off in safe mode unless turned on, and a Docker image that runs as a user
  with no rights ([DEPLOY.md](DEPLOY.md)).
- Only after this milestone may the IDE be hosted publicly. M3 is done: hosting is allowed by following DEPLOY.md.

### M4. Extension system and `branpkg` — done (v0.3.0)
- One registry for extensions (an `extensions/` folder plus installed packages), loaded with `import "name"`
  through the same `build(ctx)` contract as stdlib — done (2026-12-08). `extensions.py` searches stdlib, then
  `extensions/<name>/`, then `$BRANLANG_HOME/extensions/<name>/`; the manifest is `extension.json`
  ([docs/EXTENSIONS.md](docs/EXTENSIONS.md)).
- A capability flag per extension (`files`, `network`, `hardware`) that the sandbox checks — done (2026-12-08).
  Safe mode loads only bundled extensions, and only with capabilities listed in `BRANLANG_ALLOW_CAPABILITIES`.
- `branpkg`: install, list and remove extensions and `.bl` libraries — done (2026-12-08). `python branpkg.py`
  installs from a local folder, a git URL or a `.bl` file, plus `info`, `new` and `test`.
- A template extension with a simulated backend and tests, to copy when writing new ones — done (2026-12-08):
  `extensions/sensor/`, copied by `python branpkg.py new <name>`.

### M5. BranLang Engineering, first extensions — done (v0.3.0–v0.6.0)
Each extension ships with a simulator, tests that run in CI without hardware, and an example.
1. `daq` — done (v0.4.0): reading and logging sensor data from files, simulated sources and serial devices.
2. `serial` — done (v0.4.0): serial/USB instruments (pyserial), SCPI-style commands.
3. `modbus` — done (v0.4.0): Modbus TCP and RTU client (read and write registers and coils).
4. `control` — done (v0.3.0): control-system simulation (transfer functions, PID, step response) and plots. Pure computation,
   so it can start in parallel with M4.
5. `monitor` — done (v0.5.0): live charts of streaming values in the web IDE (the IDE's Run button streams
   output and charts while the program runs, with a Stop button), alarm limits, and SVG pictures of the charts.
6. PLC links and IoT protocols, as separate extensions — done (v0.6.0): `plc` (Siemens S7) and `mqtt`.

### Later / open
- Performance work on the VM (only with benchmarks that show the need) — done (v0.6.0), see docs/BENCHMARKS.md.
- Packaging BranLang itself (`pip install branlang`, a `branlang` command) — `pip install .` done (v0.6.0); the
  one-package layout (`branlang/`) and the publish workflow are done; publishing to PyPI waits on the owner's PyPI setup
  (docs/RELEASING.md).
- Editor support (syntax highlighting for VS Code) — done (v0.6.0), `editors/vscode/`.

## Decision log

Add newest entries at the top. Each entry: date, decision, reason, who approved.

- **2027-01-02.** A power comes before a minus sign in v0.8.0: `-x ** 2` is `-(x ** 2)`, so -9 for `x = 3` (it was 9). School
  maths, Python and MATLAB do the same, and formulas such as the bell curve came out wrong without an error. `(-x) ** 2`
  squares the negative number. No new keywords or opcodes. Approved by the project owner.
- **2027-01-02.** An array takes a decimal that is a whole number as an index in v0.8.0: `a[4 / 2]` is `a[2]` (it was an
  error, because `/` always gives a decimal). `a[1.5]` stays an error. No new keywords or opcodes. Approved by the project
  owner.
- **2027-01-02.** One more change to the frozen Core surface in v0.8.0: a missing comma between the values of an array, a
  function call, `new` or a text method is an error. `[2 x, 3]` quietly became `[2, 7, 3]` (with `x = 7`), which gave wrong
  answers without a warning. Extra commas stay allowed. No new keywords or opcodes. Approved by the project owner.
- **2026-12-22.** Two more changes to the frozen Core surface: a chained comparison such as `2 < x < 5` is an error, and
  `&&` and `||` stop early when the left side decides the answer. Both trip up beginners, and few programs exist yet.
  No new keywords or opcodes; 17 `AND` and 18 `OR` become reserved. Approved by the project owner.
- **2026-12-22.** v0.8.0 changes the frozen Core surface in four places, because each one trips up beginners and few
  programs exist yet: a plain `=` as the condition of a `when` or `loop` is an error, arrays may go over several lines,
  empty lines are allowed between a `:` and its block, and `round(x)` without digits gives a whole number. No new
  keywords or opcodes. In the web IDE, Tab indents when the AI autocomplete is off. Approved by the project owner.
- **2026-12-22.** The last two scope differences between the engines are removed: the VM follows the AST interpreter for
  `import "file.bl"` inside a block (the file's names end with the block) and for a name declared with both `mem` and
  `const`. This adds opcodes 63 `IMPORT_SCOPED` and 64 `SET_CONST_FLAG`, appended after 62. Approved by the project owner.
- **2026-12-21.** Publishing to PyPI: the code moves into one `branlang` package (no other top-level modules), so
  `pip install branlang` cannot clash with other packages; the checkout commands (`python branlang.py`, `python app.py`,
  `python branpkg.py`) keep working, and extensions that import the old module names (`stdlib`, `common`, ...) keep
  loading. Releases publish from a GitHub Release with PyPI Trusted Publishing; the owner creates the PyPI project and
  approves each release. Approved by the project owner.
- **2026-12-21.** v0.6.0: the VM speed work adds opcodes 61 `FOR_RANGE` and 62 `FOR_STEP` (appended after
  58–60 from the scope change; 52 `RANGE_COND` stays reserved). `pip install` gives the permanent commands
  `branlang`, `branpkg` and `branlang-ide`; `python branlang.py` and the other files keep working. BranLang is
  released under the MIT license (`LICENSE`). Objects will print the BranLang way (`{"x": 1}`, not Python's
  `{'x': 1}`) on both engines, in a separate change after v0.6.0. Approved by the project owner.
- **2026-12-08.** M4: extensions and `.bl` libraries install from a local folder or a git URL (https:// or git@)
  with `branpkg`; a central package index waits until there are several extensions. Installing never runs package
  code or installs Python packages. `control` (M5 item 4) is built in parallel with M4, as the roadmap allows.
  Approved by the project owner.
- **2026-12-06.** First release is **v0.1.0**, and the Core language surface is frozen there; versioning rules are in
  "Milestones" above. Before the freeze: `true`/`false`/`null` print in BranLang spelling, `not`/`!` is added
  (new keyword `not`, opcode 57), and lambda errors report the lambda's line. M3 (safe web IDE) was started while
  M2 waited on these decisions. Approved by the project owner.
- **2026-12-05.** Split into BranLang Core and BranLang Engineering. Engineering features (instruments, Modbus,
  DAQ, PLC, monitoring, control, IoT) are built as extensions, keeping Core independent. A permanent roadmap and
  architecture guide (this file, ARCHITECTURE.md, AGENTS.md) are added so that assistants cannot change the
  direction without reading them. Approved by the project owner.
- **2026-12.** Style: plain-English names are the main way; Gen Z names and messages are optional extras on top.
  Approved by the project owner.
- **2026-12.** `branpkg` (package manager) postponed until after the stdlib and IDE work. Approved by the project owner.
