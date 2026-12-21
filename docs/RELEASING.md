# Releasing BranLang

BranLang is published to PyPI as [`branlang`](https://pypi.org/project/branlang/) by the GitHub workflow
[`.github/workflows/publish.yml`](../.github/workflows/publish.yml). It runs when a GitHub Release is published
(or by hand: Actions tab, "publish", "Run workflow"), builds the sdist and the wheel with `python -m build`, checks
them with `twine check`, and uploads them with PyPI **Trusted Publishing**: PyPI trusts this one workflow in this
one repository, so there is no API token or password anywhere, not in the repository and not in its secrets.

Version rules are in [ROADMAP.md](../ROADMAP.md) ("Milestones").

## One-time setup (the project owner)

Nothing can be published until this is done.

1. **PyPI account.** Sign in at https://pypi.org (turn on two-factor authentication; PyPI requires it).
2. **Trusted publisher.** The project does not exist on PyPI yet, so add a *pending* trusted publisher, which
   creates the project on the first upload: https://pypi.org/manage/account/publishing/, "Add a new pending
   publisher", GitHub, with:

   | Field | Value |
   | --- | --- |
   | PyPI Project Name | `branlang` |
   | Owner | `Brayowekesa` |
   | Repository name | `branlang` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

   (Once the project exists, the same form is under the project: Manage, Publishing.)
3. **GitHub environment.** In the repository on GitHub: Settings, Environments, "New environment", name it
   `pypi`. Under "Deployment protection rules" tick **Required reviewers** and add yourself: every upload then
   waits until you approve it in the workflow run. Optionally limit "Deployment branches and tags" to tags
   like `v*`.
4. Optional: try the whole flow once on https://test.pypi.org with a pending publisher there, by changing the
   last step of `publish.yml` to `with: repository-url: https://test.pypi.org/legacy/` on a branch.

## Each release

1. Make sure `master` is green (both test runs and the packaging check pass in CI).
2. **Version.** Set `VERSION` in `branlang/version.py`, for example `"0.7.0"` (it is also the package version and
   `branlang.__version__`).
3. **Changelog.** In `CHANGELOG.md`, rename "Unreleased" to `vX.Y.Z (date), short title`, and start a new empty
   "Unreleased" section above it.
4. **Generated files.** Run `python tools/gen_vscode_grammar.py` (it writes the version into
   `editors/vscode/package.json` and the install commands in both READMEs) and `python tools/gen_language_doc.py`.
5. **Test.** `python run_tests.py < /dev/null`, then `python run_tests.py --ast < /dev/null`. To try the build
   yourself: `pip install build twine`, `python -m build`, `twine check dist/*`.
6. Commit, push and merge to `master`.
7. **GitHub Release.** On GitHub: Releases, "Draft a new release", tag `vX.Y.Z` (the version with a `v` in front;
   the workflow refuses a tag that does not match `branlang/version.py`), target `master`, title and notes from
   the changelog, "Publish release".
8. The **publish** workflow starts. Approve the `pypi` deployment when GitHub asks. A minute later
   `pip install branlang==X.Y.Z` works.

A version number can be uploaded to PyPI only once, even if it is deleted there later. If something is wrong with
a release, fix it and release the next patch version (v0.7.1).

## What gets published

- **The wheel** (`branlang-X.Y.Z-py3-none-any.whl`) installs one top-level package, `branlang` (with
  `branlang.stdlib`), the bundled extensions, the web IDE page and the examples as data inside it
  (`branlang/_data/`), and the commands `branlang`, `branpkg` and `branlang-ide`. No other top-level name, so it
  cannot clash with other packages.
- **The sdist** (`branlang-X.Y.Z.tar.gz`) is the source: everything needed to build the wheel and to run the
  test suite (`MANIFEST.in`). It never contains `.env`, files the tests write, or anything else git ignores.

`tests/check_packaging.py` (part of `python run_tests.py`) builds both and checks exactly this.
