# Fresh-environment test results

**Date:** 2026-12-05
**Commit tested:** `253117e` (branch `feat/vm-closures`, PR #3)
**Method:** a new `git clone` from GitHub into an empty folder, then for each Python version a new virtual
environment, `pip install -r requirements.txt`, and the checks below. Nothing was reused from the development copy.
**Machine:** Linux x86-64 (cloud container).

| Check | Python 3.11.18 | Python 3.12.3 | Python 3.13.18 |
|---|---|---|---|
| `pip install -r requirements.txt` | ok | ok | ok |
| `python run_tests.py` (VM: tests, reference check, examples) | 43/43 | 43/43 | 43/43 |
| `python run_tests.py --ast` (AST interpreter) | 39/39 | 39/39 | 39/39 |
| Web IDE `/run`: output + plot captured | ok | ok | ok |
| Web IDE `/run`: error text `BranLang Error (line 1): Division by zero.` | ok | ok | ok |
| Web IDE `/`, `/reference`, `/examples` return 200 | ok | ok | ok |

Also checked on Python 3.12:
- `python app.py` starts a real server on port 5000, and an HTTP `POST /run` returns the right JSON.
- The REPL (`python branlang.py` with input from a pipe) keeps variables and functions between lines and prints
  expression values, on both engines.

The AST run has 4 fewer tests because tests marked `// vm-only` are skipped there.
The working tree was clean after each run (apart from `output.txt`, which `tests/test_files.bl` rewrites and which is restored).

**Not covered:** Windows and macOS (CI runs Linux only), and the `/complete` autocomplete route (it needs a
Gemini API key). The web IDE in a real browser was checked earlier with Playwright screenshots (`docs/images/`).

From now on the same checks run automatically on every push and pull request (`.github/workflows/tests.yml`,
Python 3.11–3.13).
