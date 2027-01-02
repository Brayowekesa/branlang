# BranLang Architecture

This file describes how BranLang is built today and which rules keep it working.
Read it before you change the lexer, parser, either engine, built-ins, stdlib or the web IDE.
To see where the project is going, read [ROADMAP.md](ROADMAP.md). Rules for AI coding assistants are in [AGENTS.md](AGENTS.md).

## 1. The big picture

```
All code is in one Python package, branlang/ (paths below are inside it unless they start with a folder name).

source.bl ──► Lexer ──► tokens ──► Parser ──► AST ─┬─► Interpreter (tree-walking, --ast)
 (lexer.py)            (parser_ast.py)            │   (interpreter.py)
                                                  └─► Compiler ──► bytecode Chunk ──► VM (default)
                                                     (compiler.py)  (bytecode.py)      (vm.py)

Shared by both engines:  natives.py (built-in functions), objects.py (classes and instances)
                         stdlib/    (import "math", "plot", ...; branlang/stdlib/)
                         common.py  (errors, line numbers, error messages)
Front ends:              cli.py (CLI; python -m branlang), repl.py, app.py (web IDE; liverun.py, sandbox.py),
                         branpkg.py; checkout launchers at the top: branlang.py, app.py, branpkg.py, run_tests.py
Data (not code):         extensions/, templates/, examples/ at the top of the repository
                         (installed inside the package, in branlang/_data/)
```

BranLang has **one language and two engines**. The VM is the default. The AST interpreter is the
reference implementation, and the test suite runs both. One parser feeds both engines, so a new piece of syntax
is added once to the lexer and parser, then given meaning in each engine.

## 2. Files

BranLang's Python code is one package, `branlang/`, so `pip install branlang` adds a single top-level name.
Inside it, modules import each other with relative imports (`from .common import BranError`); code outside it
(tests, tools, extensions) uses `from branlang import stdlib`, `from branlang.common import ...`.

| File | Job |
|---|---|
| `branlang/lexer.py` | Turns text into tokens. Handles keywords (including aliases such as `yeet` for `throw`), indentation (INDENT/DEDENT), string escapes, `{expr}` interpolation (TEMPLATE tokens), and numbers with `_` separators or scientific notation. |
| `branlang/parser_ast.py` | Turns tokens into AST nodes. It stamps `node.line` and `node.file` on every statement for error messages. String interpolation becomes `"" + ...` additions here, so the engines never see it. The rules of classes that need no running (`self` outside a method, `return` in `init`, a method defined twice, ...) are checked here too, once for both engines. |
| `branlang/interpreter.py` | Tree-walking engine (`python branlang.py --ast file.bl`). It is simple and acts as the reference for what the language means. |
| `branlang/compiler.py` | Turns the AST into bytecode, and records a line table (`mark_line`) for error messages. Names are found as in the AST interpreter, which looks them up while running: a local is found at compile time, but a name that a nested function uses before its block declares it is hoisted (a local holding `UNSET` from the block's start, `hoist_names`) and looked up with `GET_DYNAMIC`/`SET_DYNAMIC`. Each closure keeps the globals of the file it was made in (`Closure.globals`). `import "file.bl"` inside a block puts the file's names in a hidden namespace local (`IMPORT_SCOPED`), and a name whose constness can change while its block runs keeps it in a hidden local (`changing_consts`), both checked by the dynamic lookups. |
| `branlang/bytecode.py` | Opcodes, `Chunk`, and VM value types (closures, classes, instances, `NativeFunction`). |
| `branlang/objects.py` | Classes and instances (`ObjClass`, `ObjInstance`), shared by both engines: property and method lookup, `_private` rules, inheritance, and Python's operators calling `__add__`, `__eq__`, `__str__`, ... An engine supplies its error class, what a bound method is, and `call_method_of`, which runs a method. |
| `branlang/vm.py` | Stack-based bytecode engine, the default (`python branlang.py file.bl`). |
| `branlang/natives.py` | `make_builtins(Error, call, is_callable)`, the built-in functions shared by both engines (`len`, `map`, `range`, `vibe`, ...), and `call_string_method` (`text.upper()`, `text.split(",")`, ...). |
| `branlang/common.py` | `BranError` and its subclasses, `note_location`, `describe` (the user-facing error text, including the Gen Z wording), and `from_python_error` (turns Python exceptions into BranLang errors). |
| `branlang/stdlib/` | Built-in modules loaded with `import "name"`: `math`, `solve`, `stats`, `matrix`, `plot`, `eng`, `genz`, plus `reference.py` (cheat-sheet data). Files starting with `_` are private helpers. `stdlib.is_module`/`load_module` are what both engines call for `import "name"`; they also load extensions. |
| `branlang/extensions.py` | The extension loader (section 6): finds, lists, validates and loads extensions, checks capabilities and required packages, finds `.bl` libraries in `$BRANLANG_HOME/libs`, and lets user extensions written before the package keep importing the old module names (`import stdlib`, `from common import ...`; `old_name_builtins`). `data_dir(name)` finds a data folder (`extensions`, `templates`, `examples`) at the top of a checkout or in `branlang/_data/` when installed. |
| `extensions/` | Bundled extensions, one folder each (`extensions/sensor/` is the simulated sensor and the template for new extensions). Data, not part of the package's code: installed as `branlang/_data/extensions/`. |
| `branlang/branpkg.py` | The package tool: `python branpkg.py install / list / info / remove / new / test` (the `branpkg` command) for extensions and `.bl` libraries. |
| `branlang/testing.py` | Runs golden tests and examples, each in its own process (`run_single_test`, `run_example`, `golden_tests`); used by `run_tests.py` and `branpkg test`. |
| `branlang/cli.py`, `branlang/__main__.py` | Command line: `run(source, engine)`, `main()` (`python branlang.py [--ast] [file.bl]`, `python -m branlang`, the `branlang` command; without a file it starts the REPL) and `ide_main()` (`branlang-ide`). `branlang/__init__.py` gives `branlang.run`, `branlang.main` and `branlang.__version__`. |
| `branlang/version.py` | The BranLang version (`VERSION`, also `branlang.__version__`), shown by `python branlang.py --version` and the REPL banner. It is also the package version in `pyproject.toml`. |
| `branlang.py`, `app.py`, `branpkg.py` | Launchers for a checkout (`python branlang.py`, `python app.py`, `python branpkg.py`): each calls into the package. Not installed by pip. `import app` / `import branpkg` next to them give `branlang.app` / `branlang.branpkg`. |
| `pyproject.toml`, `MANIFEST.in` | Packaging (setuptools): the wheel installs only the `branlang` package (with `branlang.stdlib`), plus `extensions/`, `templates/` and `examples/` as data in `branlang/_data/`. Commands: `branlang` (`branlang.cli:main`), `branpkg` (`branlang.branpkg:main`), `branlang-ide` (`branlang.cli:ide_main`, needs the `[ide]` extra: Flask, python-dotenv, requests). The sdist (`MANIFEST.in`) has the whole project needed to build the wheel and run the tests, never `.env`. The core has no dependencies. |
| `.github/workflows/publish.yml`, `docs/RELEASING.md` | Publishing to PyPI from a GitHub Release with Trusted Publishing (no tokens), and the release steps. |
| `branlang/repl.py` | Interactive prompt. It keeps state between inputs and prints the value of a bare expression. |
| `branlang/app.py`, `templates/index.html` | Flask web IDE (the page has its own CodeMirror mode for BranLang; its words come from the lexer and `natives.py` through `app.editor_words`, and its rules must follow `lexer.py`: `tests/check_ide_editor.py`; CodeMirror comes from a CDN, and without it `plainEditor`, a text box with the same keys, takes its place): `/run`, `/run_live` (what the Run button uses: output and live charts streamed while the program runs, section 7), `/reference`, `/examples` (in safe mode only those that can run there), `/complete` (optional Gemini autocomplete). |
| `branlang/sandbox.py` | Safe mode for the web IDE (section 7): `run_safely` (in-process, both engines), `run_in_subprocess` (a limited worker process) and `stream_in_subprocess` (the same worker, streaming live events). |
| `branlang/liverun.py` | The live run in full mode: `stream_in_process` runs the program in a server thread and yields the same live events as `stream_in_subprocess`. |
| `branlang/webguard.py` | Limits for a shared web IDE (safe mode only): programs running at once, requests per visitor. |
| `Dockerfile`, `requirements-deploy.txt`, `DEPLOY.md` | Hosting the web IDE for other people (gunicorn, a user with no rights). |
| `run_tests.py`, `tests/` | Golden-file tests (`x.bl` → `x.out` / `x.err`), `tests/check_reference.py`, `tests/check_language_doc.py`, `tests/check_language_examples.py` (every example in `docs/LANGUAGE.md`, `docs/TUTORIAL.md` and `docs/COOKBOOK.md`), `tests/check_readme.py` (every program in `README.md`, `docs/EXTENSIONS.md` and the extension READMEs, and what their comments say is printed), `tests/check_safe_mode.py`, `tests/check_web_guard.py`, `tests/check_extensions.py`, `tests/check_live_run.py`, `tests/check_server_limits.py`, `tests/check_cli.py`, `tests/check_command_line.py` (files that can't be read, the REPL, programs cut off anywhere), `tests/check_ide_editor.py` (the editor's colours against the lexer; needs Node.js), `tests/check_vscode.py`, `tests/check_packaging.py` (builds the sdist, then the wheel from it, checks both, and installs the wheel in a fresh virtual environment), `tests/check_bench.py`, `tests/check_parity_fuzz.py` (7,000 random programs, always the same ones, must do the same on both engines; `--random` makes new ones), every `examples/*.bl`, and every bundled extension's `tests/*.bl`, `tests/check_*.py` and `examples/*.bl`. |
| `examples/` | Engineering and math demos, also shown in the IDE's Examples menu. All of them must run without errors. |
| `benchmarks/` | Benchmark programs for both engines (`tools/bench.py`, results in `docs/BENCHMARKS.md`). Not golden tests: `tests/check_bench.py` runs each at a small size and checks its checksum. |
| `docs/` | The language reference `docs/LANGUAGE.md` (generated; its hand-written source is `docs/language_template.md`), the beginner's tutorial `docs/TUTORIAL.md` (hand-written; `tests/check_language_examples.py` runs every example in it on both engines and compares the output, and compares its charts `docs/images/tutorial-*.svg`), the cookbook `docs/COOKBOOK.md` (sixteen engineering programs, hand-written and checked in the same way; a program marked `<!-- check: example FILE -->` must be the same as `examples/FILE`), images, the beginner walkthrough `docs/BEGINNER_AUDIT.md` and generated reports (for example `docs/TEST_RESULTS.md`). |
| `tools/` | Developer scripts, standard library only. `gen_language_doc.py` writes `docs/LANGUAGE.md` from `docs/language_template.md`, `branlang/stdlib/reference.py`, `stdlib.ALIASES` and the lexer's keywords. `bench.py` times `benchmarks/*.bl` on both engines (`--quick`, `--profile`). `gen_vscode_grammar.py` writes the keyword, built-in and module lists of the VS Code grammar from `lexer.KEYWORDS`, `natives.py`, `stdlib.MODULE_NAMES` and the bundled extensions, and the version in `editors/vscode/package.json`, in the install commands of both READMEs and in README's "**Version X.Y.Z**" line from `branlang/version.py`. |
| `editors/vscode/` | VS Code extension for `.bl` files, with no code and no build step: `package.json`, the TextMate grammar `syntaxes/branlang.tmLanguage.json` (hand-written, except the lists `tools/gen_vscode_grammar.py` fills in), `language-configuration.json` (comments, brackets, indentation after `:`) and `snippets/branlang.json`. `tests/check_vscode.py` checks it is up to date, that every lexer keyword is highlighted, that its regexes compile, that sample lines highlight as expected, and that every snippet parses. A change to the lexer's keywords needs `python tools/gen_vscode_grammar.py`. |

## 3. Invariants (rules that must always hold)

These are the rules the project relies on. Breaking one is a bug, even if the change looks harmless.

1. **Both engines behave the same.** For every program, the VM and the AST interpreter print the same
   output and the same error text. Any behaviour change is made in both engines in the same change.
   `python tests/check_parity_fuzz.py --random` looks for differences with new random programs: run it after a change to an engine.
   There are no exceptions: both engines have every feature. (A test can be marked `// vm-only` on its first line; none is.)
2. **One parser.** Syntax lives only in `branlang/lexer.py` and `branlang/parser_ast.py`. Syntax sugar (interpolation,
   compound assignment, aliases) is removed in the parser where possible, so the engines stay small.
3. **Built-ins live in one place.** A built-in function goes in `branlang/natives.py`, or in a stdlib module, never in only one engine.
   Built-ins take a single `args` list and raise the `Error` class they are given, so `try/catch` works.
4. **Users never see a Python traceback.** Python exceptions become BranLang errors with a line number
   (`common.from_python_error`, `note_location`). Error messages are fixed text that does not change between Python versions.
5. **Plain English first, Gen Z on top.** Every feature has a clear, plain-English name and message. Fun
   aliases (`yeet`, `vibe`, `vibecheck`, `import "genz"`) are optional extras and never the only way to do something.
6. **The core does not depend on the outside world.** The core (lexer, parser, engines, natives, stdlib) uses
   only the Python standard library. Flask and requests are needed only by the web IDE. Hardware, network
   and third-party libraries belong in extensions (section 6), never in the core.
7. **Everything is tested and documented.** A new built-in or module member gets: an entry in
   `branlang/stdlib/reference.py` (the cheat sheet), a use in at least one test, and a line in the README if a user will see it.
   `tests/check_reference.py` fails the run when a documented name is missing or has no test.
8. **Examples always run.** `run_tests.py` runs every `examples/*.bl`, so a broken example fails the run.

## 4. How a feature is added (the checklist)

All paths here are in the `branlang/` package.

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
# branlang/stdlib/<name>.py
def build(ctx):
    # ctx.Error            raise ctx.Error("message"); try/catch can catch it
    # ctx.call(fn, args)   call a BranLang function (lambda, fn, built-in)
    # ctx.is_callable(v)   whether ctx.call can run v
    return {"member": python_function_taking_args_list, "constant": 3.14}
```

- Register the name in `MODULE_NAMES` in `branlang/stdlib/__init__.py`, and add plain-English aliases to `ALIASES`.
- `import "name"` (without `.bl`) creates one constant global `name` holding a `stdlib.Module`. Reading a missing
  member gives an error with a "Did you mean ...?" suggestion.
- Figures go through `stdlib.emit_figure(svg)`: the CLI writes SVG files, and the web IDE captures them with
  `capture_figures()` and shows them in the page.
- State that belongs to one program run is cleared by `stdlib.reset_run_state()`, which `branlang.run` calls.
- Live updates (the web IDE's live run) go through `stdlib.emit_live(event)`: a JSON-ready dict, sent only inside
  `stdlib.capture_live(send, stop)` and ignored everywhere else (CLI, REPL, `/run`). `on_live_finish(flush)` sends a
  last batch when the run ends, and `stop_requested()` tells long-running members that the person pressed Stop
  (they raise `LimitError(STOPPED_MESSAGE)`, which `try`/`catch` cannot catch). The `monitor` extension uses this.
- A member with a long calculation of its own (every row of a matrix, every reading) calls `stdlib.check_time()` now and
  then: it ends the program when Stop was pressed or the safe-mode time limit has passed.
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
- Extensions live **outside the core**, in the `extensions/` folder or in the user's folder, and are found and
  loaded only by `branlang/extensions.py`. Core code never imports an extension.
- Extension dependencies (pyserial, pymodbus, ...) are installed only with the extension, never in the core `requirements.txt`.
- Every hardware extension ships a **simulated backend** (a fake device), so its tests and examples run in CI
  and in the web IDE with no hardware attached.
- Anything that touches hardware, the network or files must be **off by default in the web IDE** and switched on
  by an explicit setting. A program pasted into a public page must never reach a serial port or a PLC.

### How extensions work

An extension is a folder named after it ([docs/EXTENSIONS.md](docs/EXTENSIONS.md) has the full guide):

```
<name>/extension.json   {"name", "version", "description", "capabilities": [...], "requires": [...],
                         "aliases": {"plain_name": "member"}, "reference": [{"call", "about", "aka"?}]}
<name>/extension.py     def build(ctx): return {"member": python_function_taking_args_list_or_value}
<name>/tests/*.bl       golden tests with .out / .err, run on both engines by run_tests.py
<name>/examples/*.bl    must run without errors (run_tests.py runs them)
```

- **Names** match `^[a-z][a-z0-9_]*$` and may not be a stdlib module, a keyword or a built-in function
  (validation rejects them). The folder name must equal `"name"`.
- **Search order** for `import "name"` (no `.bl`): 1) stdlib `MODULE_NAMES`, 2) bundled `extensions/<name>/`
  (`branlang/_data/extensions/<name>/` in a pip-installed BranLang),
  3) the user folder `$BRANLANG_HOME/extensions/<name>/` (`BRANLANG_HOME` defaults to `~/.branlang`). The first
  match wins, so a user extension can never replace a stdlib or bundled one. Folders starting with `_` or `.` are
  ignored. An unknown bare name gives "Module not found: 'x'. There is no built-in module or extension called 'x'.
  Available: ...".
- **Loading** (`stdlib.is_module` / `stdlib.load_module` → `extensions.load_extension`): both engines treat the
  result exactly like a stdlib module (one constant global holding a `stdlib.Module`; a missing member gives a
  "Did you mean" error). `extension.py` is imported with `importlib` under its own module name
  (`branlang_ext_<name>`, as a package, so it can use relative imports of its own helper files), so two
  extensions never clash. `ctx` is the stdlib `ModuleContext` plus `ctx.extension_dir` (the folder) and
  `ctx.safe_mode`. `"aliases"` are applied like stdlib `ALIASES`. An extension imports BranLang's own modules
  as `from branlang import stdlib`, `from branlang.common import to_text`. User extensions written before the
  package import the old top-level names (`stdlib`, `common`, `natives`, `extensions`, `sandbox`, ...): their
  code (`extension.py`, and each helper file in their folder, through a finder that answers only for
  `branlang_ext_<name>.*` modules) runs with its own `__builtins__`, whose `__import__` maps an absolute import of
  an old name to the package module (`extensions.old_name_builtins`). BranLang's module always wins there, there
  is one copy with one state, `sys.modules` never gets the old names, and imports anywhere else in the process
  are untouched. `importlib.import_module("stdlib")` and `exec`'d code are not mapped. Bundled extensions use
  the new names.
- **Errors**: a broken manifest gives its plain-English validation message; a missing package in `"requires"`
  (`"pip-name"` or `"pip-name:import_name"`, checked with `importlib.util.find_spec` before `extension.py` runs)
  gives "The 'x' extension needs the Python package 'p'. Install it with: pip install p"; any Python exception
  while importing or building becomes "The 'x' extension failed to load: its extension.py raised a Python
  KeyError. ..." (the exception type only, never Python's message). `ctx.Error` raised by `build` passes through.
  All of these are catchable BranLang errors with the import's line number. A member that raises a Python exception
  the engines have no words for (`ImportError`, `KeyError`, `OSError`, ...) while the program runs gives "x.read()
  failed: the code of the 'x' extension raised a Python KeyError. ..." with the line of the call
  (`extensions._guard_member`, shared by both engines). Threads importing the same extension at once wait for each
  other (one lock per extension), so a module is never seen half loaded.
- **Threads**: an extension may use `ctx.call` in threads it starts itself. Such a call never runs on the program's
  own VM or interpreter, which may be busy in another thread: it gets one of its own for that thread, with the
  program's globals, input, safe mode, time limit and Stop (`VM.on_this_thread`, `Interpreter._call_hook`). Captured
  output, figures and live updates are not carried over to those threads.
- **Capabilities** (`"files"`, `"network"`, `"hardware"`): in safe mode an extension loads only if every
  capability it declares is in `BRANLANG_ALLOW_CAPABILITIES` (a comma list, empty by default; the sandbox worker
  receives it), and in safe mode only bundled extensions are searched, never the user folder. Otherwise the import
  fails with "The 'x' extension uses hardware, which is turned off in the web playground (safe mode)." The CLI and
  REPL allow everything.
- **`.bl` libraries**: `import "utils.bl"` reads `utils.bl` relative to the current folder, and if it is not
  there, `$BRANLANG_HOME/libs/utils.bl` (not in safe mode, where file imports are blocked anyway).
- **Cheat sheet**: each bundled extension's `"reference"` entries are a section of the web IDE's `/reference`
  and of `docs/LANGUAGE.md` (`tools/gen_language_doc.py`). `tests/check_reference.py` checks that every member
  and alias is listed there and used in the extension's own tests.
- **`branlang/branpkg.py`** (standard library only): `install <folder | https:// or git@ URL | file.bl> [--force]` validates
  the manifest and copies the folder to `$BRANLANG_HOME/extensions/<name>` (a git URL is cloned with
  `git clone --depth 1` into a temporary folder first; `.bl` files go to `$BRANLANG_HOME/libs`). It never runs code
  from the package, never installs Python packages (it prints the `pip install` command), refuses stdlib and
  bundled names, refuses symbolic links, and does not overwrite without `--force`. `list`, `info <name>`,
  `remove <name>` (user folder only), `new <name> [--dir PATH]` (copies `extensions/sensor`, renamed) and
  `test <folder | name>` (the extension's tests on both engines and its examples).

## 7. Security model (current state)

- The CLI and REPL are trusted: the program runs with the user's permissions (`read_file`, `write_file`, `import "file.bl"`).
  They never turn safe mode on.
- **Full mode.** `python app.py` binds to `127.0.0.1` by default and then runs `/run` programs in the server process
  with the same permissions as the CLI. This is for use on your own machine. Because a program there can read and
  write your files, the IDE answers only its own page (`app.only_local_pages`, before every request): the `Host`
  header must name this computer (`localhost` or a loopback IP such as `127.0.0.1` or `::1`; names like
  `127.evil.example` do not count), and a request with an `Origin` header must come from exactly the address it
  was sent to. This stops DNS rebinding (a web site whose name is switched to point at 127.0.0.1) and other web
  pages sending requests (CSRF). Refusals are 403 with a fixed BranLang error. `BRANLANG_ALLOWED_HOSTS=a,b` allows
  more names; the `BRANLANG_HOST` that `python app.py` binds to is allowed too. Requests from another computer (a
  client address that is neither loopback nor the bound address, possible only when full mode was forced on
  another address) are refused as well, because they can send any `Host`, unless `BRANLANG_ALLOW_REMOTE=1`.
  Safe mode does not check `Host`.
- **Safe mode** (`sandbox.py`, `stdlib.safe_mode`). It is on whenever the IDE may be reachable by others:
  `python app.py` with `BRANLANG_HOST` not a loopback address, or the app served any other way (`flask run`,
  gunicorn, ...), where the bind address is unknown. `BRANLANG_SAFE_MODE=1`/`0` forces it on or off. In safe mode:
  - `read_file`, `write_file` and `import "file.bl"` raise a normal, catchable BranLang error with fixed text
    ("read_file() is turned off in the web playground (safe mode). ..."). Built-in modules (`import "math"`) work.
    Figures are only captured for the page, never written: `plot.save` shows the chart and prints a note instead.
  - **Time limit** (5 s, `BRANLANG_TIME_LIMIT`). `stdlib.safe_mode()` puts a `Limits` object in thread-local run
    state, next to `capture_figures`. Each engine reads its ticker once (`stdlib.run_ticker()`: the `Limits`, a
    `StopCheck` during a live run that can be stopped (see Live run), or `None`) and calls `tick()` on every loop
    iteration and function call: the VM on `LOOP` and `FOR_STEP` and on each frame push (`CALL`,
    `call_method`), the AST interpreter in `visit_Loop`/`visit_For`/`visit_ForEach` and `BranFunction.__call__`.
    `common.to_text` ticks for every array and object inside the value it writes.
    `tick()` checks the clock every 1000 ticks and raises `LimitError` ("The program took longer than 5 seconds and
    was stopped."). `LimitError` is a `BranError` that `try/catch` cannot catch, and `describe` prints it without a
    line number, so both engines give identical text. `plot.func` re-raises it instead of skipping the point.
  - **Worker process.** `/run` runs the program through `sandbox.run_in_subprocess`: a fresh Python process in an
    empty temporary folder, with only a few harmless environment variables (no `GOOGLE_API_KEY`), a memory limit
    (512 MB, `BRANLANG_MEMORY_LIMIT_MB`, via `RLIMIT_AS`) and a CPU limit (POSIX), and a hard kill after the time
    limit plus 2 s. This also stops single operations the tick checks cannot interrupt (e.g. `10 ** 10 ** 9`).
    In a live run, what the program printed before it was killed stays in the result.
  - **Output limit** (100,000 characters, `BRANLANG_OUTPUT_LIMIT`): `stdlib.LimitedOutput` keeps the first part,
    drops the rest and adds a note. Source code longer than 100,000 characters is refused.
  - **Plot limit** (2,000,000 characters of SVG per run, `BRANLANG_PLOT_LIMIT`): `stdlib.capture_figures(limit)`
    keeps figures until they add up to more than the limit; that figure and all later ones are dropped and one
    note is printed. Error messages are cut at 10,000 characters (`sandbox.ERROR_LIMIT`).
  - **Reply bound.** The server never reads more from a worker than a run within its limits can produce
    (`sandbox.reply_limit`: 12 characters per allowed character, for JSON escapes such as an emoji's surrogate
    pair, plus some room). A reply or a
    stream line over it kills the worker and gives "The program's results were too large for the web playground".
    So a worker that misbehaves still cannot fill the server's memory.
  - **Recursion**: both engines report "Maximum recursion depth exceeded." as a catchable error with a line number
    at the same depth: `common.MAX_FRAMES` calls, counting the main program (the VM's frame limit; the AST
    interpreter counts its calls the same way, shared with the interpreters of imported files).
    Files that import each other without end get the same error after `MAX_FRAMES` nested imports.
    `common.allow_deep_recursion()` raises Python's own recursion limit (less on Python 3.11, where that limit
    also guards C code that could overflow a thread's stack) so it doesn't stop ordinary code first; a
    `RecursionError` that still happens (code nested many blocks deep on the AST interpreter, an array nested
    more than `common.MAX_TEXT_DEPTH` levels) becomes the same catchable error on both engines.
  - `ask()` has no keyboard on the server: it gets empty input and raises "No more input available.".
- What safe mode is **not**: an operating-system jail. The worker runs as the same OS user as the server, and is
  limited by BranLang having no way to reach files, the network or Python internals from a program. Any new
  built-in or module that touches files, the network or hardware **must** check `stdlib.is_safe_mode()` and raise
  `ctx.Error(stdlib.blocked_message(...))`.
- **Extensions in safe mode** (section 6): only bundled extensions are searched (never `$BRANLANG_HOME`), and an
  extension that declares a capability (`files`, `network`, `hardware`) is refused with a catchable error unless
  `BRANLANG_ALLOW_CAPABILITIES` lists it. `.bl` libraries in `$BRANLANG_HOME/libs` are never read.
- **Shared-server limits** (`webguard.py`, safe mode only): `RunSlots` caps how many programs run at once
  (`BRANLANG_MAX_RUNS`; a run waits up to 3 s for a slot, then gets 503 "busy"), `RateLimiter` caps requests per
  visitor (`/run` 30 a minute, `/complete` 6; 429 with `Retry-After`), requests over 1 MB get 413, and visitors are
  told apart by `X-Forwarded-For` only when `BRANLANG_PROXY_COUNT` says how many trusted proxies are in front.
  These limits live in one process, so the server runs one gunicorn worker with threads.
  `app.ServerGuard` (WSGI middleware, inside `ProxyFix` so it sees the visitor's real address) keeps slow or
  silent visitors from taking the server's threads. It reads each POST body whole within 20 s
  (`BRANLANG_UPLOAD_TIME_LIMIT`; at the deadline the wait for the next byte ends, so a visitor sending a byte
  now and then is cut off too; 408 then (bytes that still arrive are thrown away for up to 1 s, because closing at once
  could reset the connection and lose the 408), 411 without a `Content-Length`, 413 over 1 MB). It puts a timeout on the
  visitor's socket (gunicorn and the Flask server pass it in the WSGI environ) and sends the reply in 64 KB
  pieces, so each piece must be taken within 15 s (`BRANLANG_SEND_TIMEOUT`; Python counts a socket timeout over
  one whole write); the whole reply must be sent within the time limit + 2 s + 60 s (`BRANLANG_SEND_TIME_LIMIT`),
  or the connection is shut mid-reply so the browser sees a broken reply, not a complete one. One visitor can
  have at most 4 POST requests open at once (`BRANLANG_OPEN_PER_VISITOR`; 429 beyond) and all visitors together
  6 (`BRANLANG_MAX_OPEN`; 503 beyond), counted by `webguard.OpenRequests` before the body is read. A visitor is
  an IPv4 address or an IPv6 /64 network (`webguard.visitor_key`), since one IPv6 user usually has a whole /64.
  When a write fails or the time is up, the server drops the connection and closes the reply, which stops a live
  run. The per-minute rate limits are also checked before the body is read. The server reads at most
  `sandbox.reply_limit` from a worker, 12 × (output + plot + error limit) characters plus 100,000 (JSON can turn
  one character into 12), so raising `BRANLANG_PLOT_LIMIT` raises the memory one run can take on the server.
- **Hosting**: `Dockerfile` (gunicorn, a user with no rights, no `.env` in the image) and [DEPLOY.md](DEPLOY.md).
- The Flask debugger runs only with `FLASK_DEBUG=1`, and is refused on non-loopback addresses: it would let anyone run Python.
- **Live run** (`/run_live`, the Run button): the reply is a stream of JSON lines while the program runs:
  `{"kind": "output", "text"}`, `{"kind": "live", "event"}` (from `stdlib.emit_live`), `{"kind": "notice", "text"}`,
  `{"kind": "ping"}` (full mode, every idle second, so a closed page is noticed), and last
  `{"kind": "done", "result"}` with exactly what `/run` answers. In safe mode it is `sandbox.stream_in_subprocess`:
  the same worker, limits and slot as `/run`; the worker writes events to its real stdout (the program's output is
  JSON-encoded inside them, so a program cannot forge an event), live updates are capped at 2,000,000 characters
  (then one notice), and closing the stream (Stop, or the visitor leaving) kills the worker. The run slot is given
  back when the worker process ends (a watcher thread, `on_exit`), at the latest after the time limit plus 2 s, even
  if the visitor never reads the reply; `app.LiveStream.close()` also gives it back if the reply never started
  (`webguard.Once` makes sure it is given back once). In full mode it is `liverun.stream_in_process`: a server
  thread with its own stdout and stderr (per-thread routing, so two runs never mix), and Stop sets the event that
  `stdlib.stop_requested()` reads. During the run `stdlib.run_ticker()` gives the engines a `StopCheck`, which looks
  at that event every 1000 ticks and raises `LimitError("The program was stopped.")`, so Stop ends any program that
  loops or calls a function (it looks at the event on every tick, so a pass full of built-in work stops at once
  too). Members that wait in real time use `stdlib.sleep_until(target)`, which ends the wait on Stop and at the
  safe-mode time limit (`monitor.watch`, `daq.record`; `mqtt.receive` checks `stdlib.stop_requested()`). Only one
  single long Python step (e.g. `10 ** 10 ** 9`) runs to its end, since a thread cannot be interrupted. The page draws live charts on a canvas from numbers and puts text in with `textContent`, so a
  program cannot run script in the page.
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
python tools/gen_vscode_grammar.py       # update the VS Code grammar after changing keywords, built-ins, modules or version.py
python -m branlang file.bl               # the same as python branlang.py (needs branlang importable: installed, or run here)
pip install .                            # or pip install ".[ide]": the branlang, branpkg and branlang-ide commands
python -m build                          # the sdist and wheel in dist/ (what .github/workflows/publish.yml uploads)
python tools/bench.py                    # time benchmarks/*.bl on both engines (docs/BENCHMARKS.md); --quick for a smoke test
```

After `pip install .` (or `pip install branlang`, once published) the commands `branlang`, `branpkg` and
`branlang-ide` do the same as `python branlang.py`, `python branpkg.py` and `python app.py`. Running the files from a
checkout keeps working as before. A new module goes in `branlang/` (a new subpackage also in `packages` in
`pyproject.toml`); a new data folder that the code reads at run time must be added to `pyproject.toml` and
`MANIFEST.in` and found with `extensions.data_dir`. `tests/check_packaging.py` checks the sdist, the wheel and the
installed copy (it needs setuptools, which CI installs, and skips without it). Releasing is in
[docs/RELEASING.md](docs/RELEASING.md).

Supported Python versions: 3.11 to 3.14 (CI runs all four). Files the tests write (such as `output.txt`)
are git-ignored, so a test run leaves the working tree clean.
