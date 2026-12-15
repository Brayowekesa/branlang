# Fresh-environment test results

**Date:** 2026-12-13
**Version tested:** v0.5.0, commit `e683eee` on `master` (the merge of PR #8, the `monitor` extension and live charts)
**Method:** for each Python version, a new `git clone` from GitHub into an empty folder, a new virtual
environment, the packages in `requirements.txt` (installed with `uv pip install -r requirements.txt`), and the
checks below. Nothing was reused from the development copy.
**Machine:** Linux x86-64 (cloud container).

| Check | Python 3.11.18 | Python 3.12.3 | Python 3.13.18 |
|---|---|---|---|
| Install `requirements.txt` | ok | ok | ok |
| `python branlang.py --version` | BranLang 0.5.0 | BranLang 0.5.0 | BranLang 0.5.0 |
| `python run_tests.py` (VM: tests, extension tests and checks, reference check, examples) | 95/95 | 95/95 | 95/95 |
| `python run_tests.py --ast` (AST interpreter) | 91/91 | 91/91 | 91/91 |
| Web IDE `/`, `/reference`, `/examples` return 200 | ok | ok | ok |
| Web IDE `/run`: output + plot captured | ok | ok | ok |
| Web IDE `/run`: error text `BranLang Error (line 1): Division by zero.` | ok | ok | ok |
| Web IDE `/run_live`, Live tank monitor example, full mode: chart updates stream, run ends ok, alarm at t = 2.55 s | ok (37 updates) | ok (35) | ok (35) |
| The same in safe mode (worker process) | ok (33) | ok (33) | ok (32) |

The number of live chart updates differs a little from run to run, because `monitor` sends updates in time-based
batches; the program's output is the same every time.

Also checked on Python 3.12:
- `python app.py` starts a real server on port 5000. An HTTP `POST /run_live` with the Live tank monitor example
  streamed 37 JSON lines; the first arrived after 0.03 s and the run ended after about 3 s, as the example
  runs in real time. `POST /run` returns the right JSON.

The run counts include `tests/check_live_run.py`, which covers streaming in both modes, the Stop button
(closing the stream ends the program, and kills the safe-mode worker), the safe-mode limits while streaming,
and the endpoint's refusals. The AST run has 4 fewer tests because tests marked `// vm-only` are skipped there.
The tracked files were unchanged after each run.

**Not covered:** Windows and macOS (CI runs Linux only); the IDE's Stop button pressed in a real browser
(the Stop path is covered by `check_live_run.py`); and the `/complete` autocomplete route (it needs a Gemini
API key). In v0.5.0, full-mode Stop only ended programs that call `monitor.add` or `monitor.watch`; this is fixed
after v0.5.0 (see the changelog, "Unreleased"), together with three other shared-server problems, and covered by
`tests/check_server_limits.py`.

The same checks, apart from the live-run rows, run automatically on every push and pull request
(`.github/workflows/tests.yml`, Python 3.11–3.13); `check_live_run.py` runs there as part of `run_tests.py`.
