# Releasing BranLang

BranLang is published to PyPI as [`branlang`](https://pypi.org/project/branlang/) by the GitHub workflow
[`.github/workflows/publish.yml`](../.github/workflows/publish.yml). When a GitHub Release is published, it builds the
sdist and the wheel with `python -m build`, checks that the release tag matches `branlang/version.py`, checks the
files with `twine check`, and uploads them with PyPI **Trusted Publishing**: PyPI trusts this one workflow in this
one repository and environment, so there is no API token or password anywhere, not in the repository and not in
its secrets. Started by hand (Actions tab, "publish", "Run workflow"), the workflow only builds and checks; it
never uploads.

**Never upload a build made on your own computer** (no `twine upload`): every release goes through the workflow,
so what is on PyPI is exactly what the tagged commit builds to.

Version rules are in [ROADMAP.md](../ROADMAP.md) ("Milestones").

## One-time setup (the project owner)

Nothing can be published until this is done. Do the steps **in this order**: GitHub creates a missing environment
by itself, unprotected, the first time a workflow uses it, so the protected `pypi` environment must exist before
PyPI is told to trust it.

1. **Protected GitHub environment `pypi`.** In the repository on GitHub: Settings, Environments, "New
   environment", name it `pypi`. Then, both required:
   - "Deployment protection rules": tick **Required reviewers** and add yourself. Every upload then waits until
     you approve it in the workflow run.
   - "Deployment branches and tags": choose "Selected branches and tags" and add the tag rule **`v*`**. Only a
     release tag like `v0.7.0` can then deploy to it.
2. **PyPI account.** Sign in at https://pypi.org (PyPI requires two-factor authentication).
3. **Trusted publisher.** The project does not exist on PyPI yet, so add a *pending* trusted publisher, which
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

## Each release

1. Make sure `master` is green (both test runs and the packaging check pass in CI).
2. **Version.** Set `VERSION` in `branlang/version.py`, for example `"0.7.0"` (it is also the package version and
   `branlang.__version__`).
3. **Changelog.** In `CHANGELOG.md`, rename "Unreleased" to `vX.Y.Z (date), short title`, and start a new empty
   "Unreleased" section above it.
4. **Generated files.** Run `python tools/gen_vscode_grammar.py` (it writes the version into
   `editors/vscode/package.json`, the install commands in both READMEs and README's "**Version X.Y.Z**" line) and
   `python tools/gen_language_doc.py`. README.md is the PyPI page: its links and images are absolute GitHub URLs
   (`blob/master`, `raw.githubusercontent.com/.../master`), so keep new ones absolute too.
5. **Test.** `python run_tests.py < /dev/null`, then `python run_tests.py --ast < /dev/null`. To try the build,
   run the publish workflow by hand (it builds and checks, and uploads nothing), or locally
   `pip install build twine`, `python -m build`, `twine check dist/*` (only to look: never upload that build).
6. Commit, push and merge to `master`.
7. **GitHub Release.** On GitHub: Releases, "Draft a new release", tag `vX.Y.Z` (the version with a `v` in front;
   the workflow refuses a tag that does not match `branlang/version.py`), target `master`, title and notes from
   the changelog, "Publish release".
8. The **publish** workflow starts. Check the build job, then approve the `pypi` deployment when GitHub asks.
   A minute later `pip install branlang==X.Y.Z` works.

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
