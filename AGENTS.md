# Rules for AI coding assistants

These rules apply to every AI assistant working on this repository (Claude Code, Copilot, Cursor, Gemini, Codex and others).
They are part of the project, not suggestions.

## Before you change anything

1. Read [ARCHITECTURE.md](ARCHITECTURE.md) (how BranLang is built and its invariants) and
   [ROADMAP.md](ROADMAP.md) (where it is going).
2. Find the milestone your task belongs to. If it does not fit any milestone, or it changes a principle,
   **stop and ask the project owner.** Do not change the direction on your own, even if it seems better.
3. Run the tests first, so you know the starting state:
   `python run_tests.py < /dev/null` and `python run_tests.py --ast < /dev/null`.

## Never do these without the owner's explicit approval

- Change the language's syntax or keywords, or remove or rename anything users can type.
- Add a dependency to the core (anything outside the Python standard library in the lexer, parser, engines,
  `natives.py` or `stdlib/`).
- Put hardware, network, Modbus, serial, PLC or IoT code into the core. Those are extensions (ARCHITECTURE.md section 6).
- Change one engine without the other, or delete, skip or loosen a test to make the suite pass.
- Renumber or reuse opcodes in `bytecode.py`.
- Rewrite large parts of the code base, switch frameworks, or "modernise" code that works.
- Edit ROADMAP.md principles or milestones (adding a decision-log entry the owner approved is fine).
- Commit `.env` or any secret, or make the web IDE reachable from outside localhost.

## Always do these

- Keep both engines identical. Every behaviour change goes into `interpreter.py` **and** the VM (`compiler.py` / `vm.py`).
- Follow the feature checklist in ARCHITECTURE.md section 4: tests (`tests/*.bl` + `.out` / `.err`),
  a `stdlib/reference.py` entry, and README docs for anything a user will see.
- Write plain-English names and error messages first. Gen Z aliases are optional extras on top.
- Error messages are fixed BranLang text, never raw Python exception text (which differs between Python versions).
- Finish with both test runs passing.
- In your summary, say which milestone the work belongs to and anything you could not do.

## Quick facts that assistants often get wrong

- Variables are declared with `mem`: `mem x = 5`. Plain `x = 5` assigns to an existing variable only.
- Blocks use a colon and indentation, like `fn area(r):`.
- Conditions are `when x > 0:`, `otherwise when x < 0:`, `otherwise:` (there is no `if`/`else`).
- Loops are `for i from 1 to 10:`, `for item in items:` and `loop (n < 10):` (there is no `while`).
- `import "math"` (no `.bl`) loads a stdlib module; `import "utils.bl"` runs a BranLang file.
- `show(...)` prints; `{expr}` inside a string is interpolation.
- Run `branlang.py` with `< /dev/null` in scripts, or it may wait for input.
- The code is one package, `branlang/` (`branlang/vm.py`, `branlang/stdlib/`, ...). `branlang.py`, `app.py` and
  `branpkg.py` at the top are launchers for a checkout; inside the package, use relative imports.
