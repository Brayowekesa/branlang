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
| `repl.py` | Interactive prompt. It keeps state between inputs and prints the value of a bare expression. |
| `app.py`, `templates/index.html` | Flask web IDE: `/run`, `/reference`, `/examples`, `/complete` (optional Gemini autocomplete). |
| `run_tests.py`, `tests/` | Golden-file tests (`x.bl` → `x.out` / `x.err`), `tests/check_reference.py`, `tests/check_language_doc.py`, `tests/check_language_examples.py`, and every `examples/*.bl`. |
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
- The web IDE runs code on the server **with the same permissions**. It is meant for local use (`python app.py`
  on your own machine). It is **not safe for public hosting** until the sandbox milestone in the roadmap is done.
- Secrets (`GOOGLE_API_KEY` for `/complete`) are read from `.env`, which is git-ignored and must never be committed.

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

Supported Python versions: 3.11, 3.12 and 3.13 (CI runs all three). `tests/test_files.bl` rewrites `output.txt`.
Restore it with `git checkout -- output.txt` before committing.
