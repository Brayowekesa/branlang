# Changelog

Version rules are in [ROADMAP.md](ROADMAP.md) ("Milestones").

## v0.2.0 (2026-12-06), safe web IDE for hosting

Roadmap M3 is done: the web IDE can be hosted for other people by following [DEPLOY.md](DEPLOY.md). The language
itself is unchanged from v0.1.0.

**Shared-server protection** (safe mode only; `python app.py` on your own computer works as before): a limit on
programs running at once ("busy, try again" after a short wait), per-visitor limits on runs and autocompletes,
a 1 MB request limit, and AI autocomplete off unless `BRANLANG_AUTOCOMPLETE=1` (it spends your Gemini quota).
Behind a reverse proxy, `BRANLANG_PROXY_COUNT` lets visitors be told apart.

**Hosting.** A `Dockerfile` that runs the IDE with gunicorn as a user with no rights and never copies `.env` into
the image, `requirements-deploy.txt`, and a step-by-step [DEPLOY.md](DEPLOY.md).

## v0.1.0 (2026-12-06), first release

The first versioned release of BranLang Core. The language surface is frozen here: later changes to syntax or
keywords need an entry in the roadmap's decision log.

**Language.** `mem`/`const`; `when` / `otherwise when` / `otherwise`; `for ... from ... to ... step`, `for ... in`,
`loop (...)`; `break`/`continue`; functions, closures and lambdas (`fn(x) => x * 2`); classes with inheritance,
`static` methods and operator methods; `try`/`catch`/`throw` (alias `yeet`); string escapes and `{expr}`
interpolation; compound assignment; scientific notation and `_` in numbers; `not` (also `!`), `&&`, `||`, `??`.
Values print as `true`, `false` and `null`.

**Two engines** with identical behaviour: the bytecode VM (default) and the AST interpreter (`--ast`).

**Standard library.** `math` (with complex numbers), `solve`, `stats`, `matrix`, `plot` (SVG charts), `eng`
(constants, circuits, units) and `genz`, with plain-English names for their functions.

**Friendly errors.** Every error has a line number (and file name for imports), with no Python tracebacks. Words
from other languages (`let`, `if`, `else`, `while`, `def`, `print`) get a hint with the BranLang word to use.

**Tools.** REPL (`python branlang.py`), web IDE (`python app.py`) with examples, cheat sheet and chart download,
and a safe mode for running it where others can reach it. Language reference in [docs/LANGUAGE.md](docs/LANGUAGE.md).
Tests run on Python 3.11, 3.12 and 3.13 on every push.
