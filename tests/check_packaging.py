# tests/check_packaging.py - BranLang installs with pip and works from the installed copy (pyproject.toml).
#
# Builds a wheel from a copy of the repository (so the checkout gets no build/ or *.egg-info folders),
# checks what is in it, installs it into a fresh virtual environment in a temporary folder (offline:
# --no-index --no-deps), and runs the installed `branlang` and `branpkg` commands there, away from the
# checkout: --version, a program on both engines (a stdlib module and a bundled extension), the REPL,
# `branpkg list`, `branpkg new` + `branpkg test`, `branpkg test daq` (writes nothing into the install),
# and `branlang-ide` without the [ide] extra.
#
# Building needs setuptools in the Python that runs the tests (CI installs it). If that Python cannot
# build even a one-file project, or no virtual environment can be made, the check prints SKIPPED and
# passes - unless CI or BRANLANG_REQUIRE_PACKAGING=1 is set (the GitHub workflow sets it): then a skip is
# a failure. BRANLANG_BUILD_PYTHON can name another Python to build with.
# Run: python tests/check_packaging.py   (exit code 0 = passed or skipped)
import fnmatch
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extensions  # noqa: E402
from version import VERSION  # noqa: E402

BUILD_PYTHON = os.environ.get("BRANLANG_BUILD_PYTHON") or sys.executable
TIMEOUT = 120
failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


def run(cmd, cwd, env=None, stdin=""):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=TIMEOUT)


REQUIRED = os.environ.get("BRANLANG_REQUIRE_PACKAGING") == "1" or os.environ.get("CI", "").lower() in ("1", "true")


def skip(reason):
    if REQUIRED:
        print(f"check_packaging.py: FAILED: the check could not run ({reason}), and CI or "
              "BRANLANG_REQUIRE_PACKAGING=1 says it must")
        sys.exit(1)
    print(f"check_packaging.py: SKIPPED ({reason})")
    sys.exit(0)


def bundled_extension_files():
    """Every file of the bundled extensions that the wheel must carry, relative to extensions/: all files
    git tracks (or, without git, all files not matched by an extension's .gitignore), minus __pycache__,
    .gitignore and the checkout-only tests/check_*.py scripts."""
    try:
        r = subprocess.run(["git", "ls-files", "-z", "extensions"], cwd=ROOT, capture_output=True)
    except OSError:
        r = None
    if r is not None and r.returncode == 0 and r.stdout:
        files = [Path(p).relative_to("extensions").as_posix() for p in r.stdout.decode().split("\0") if p]
    else:
        files = []
        for folder in extensions._candidate_folders(ROOT / "extensions"):
            ignore = folder / ".gitignore"
            patterns = [p.strip().lstrip("/") for p in ignore.read_text().splitlines()
                        if p.strip() and not p.startswith("#")] if ignore.is_file() else []
            for path in folder.rglob("*"):
                inner = path.relative_to(folder).as_posix()
                if path.is_file() and not any(fnmatch.fnmatch(inner, p) or fnmatch.fnmatch(path.name, p)
                                              for p in patterns):
                    files.append(path.relative_to(ROOT / "extensions").as_posix())
    keep = []
    for name in files:
        parts = name.split("/")
        if parts[0].startswith(("_", ".")) or "__pycache__" in parts or parts[-1] == ".gitignore":
            continue
        if len(parts) == 3 and parts[1] == "tests" and fnmatch.fnmatch(parts[2], "check_*.py"):
            continue
        keep.append(name)
    return sorted(keep)


def build_wheel(project, out):
    return run([BUILD_PYTHON, "-m", "pip", "wheel", str(project), "--no-deps", "--no-build-isolation",
                "--no-index", "-w", str(out)], cwd=out)


def copy_source(target):
    """The repository without .git, caches, earlier builds and files the tests write."""
    ignore = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "build", "dist", "*.egg-info",
                                    ".venv", "venv", "env")
    shutil.copytree(ROOT, target, ignore=ignore)


def check_wheel_contents(wheel):
    names = zipfile.ZipFile(wheel).namelist()
    for name in names:
        parts = name.split("/")
        check(parts[0] not in ("tests", "scratch", "docs", "tools", "extensions", "templates", "examples"),
              f"the wheel should not contain {name}")
        check("__pycache__" not in parts and not name.endswith(".pyc"), f"the wheel contains a cache file: {name}")
        check(parts[-1] not in (".env", "output.txt", ".gitignore", "my_utils.bl"), f"the wheel contains {name}")
        check(not (len(parts) > 3 and parts[2] == "tests" and name.endswith(".py")),
              f"the wheel contains a checkout-only test script: {name}")
    for needed in ("branlang.py", "branpkg.py", "app.py", "run_tests.py", "version.py", "stdlib/__init__.py",
                   "stdlib/plot.py", "branlang_data/templates/index.html", "branlang_data/examples/engineering.bl",
                   "branlang_data/extensions/sensor/tests/sensor.bl", "branlang_data/extensions/serial/_simulators.py"):
        check(needed in names, f"the wheel is missing {needed}")
    # A new top-level module or stdlib file must be added to pyproject.toml (py-modules) too.
    for module in sorted(ROOT.glob("*.py")) + sorted((ROOT / "stdlib").glob("*.py")):
        name = module.relative_to(ROOT).as_posix()
        check(name in names, f"the wheel is missing {name}: add it to py-modules in pyproject.toml")
    # Every bundled extension file, so a new data file or subfolder is not silently dropped by the
    # package-data globs in pyproject.toml.
    expected = bundled_extension_files()
    check(any(name.endswith("/extension.json") for name in expected), "no bundled extension files were found")
    for name in expected:
        check(f"branlang_data/extensions/{name}" in names,
              f"the wheel is missing extensions/{name}: add a matching pattern to package-data in pyproject.toml")
    shipped = sorted(n[len("branlang_data/extensions/"):] for n in names if n.startswith("branlang_data/extensions/"))
    extra = [n for n in shipped if n not in expected]
    check(not extra, f"the wheel has extension files that are not in the repository: {extra}")
    entry_points = next((n for n in names if n.endswith(".dist-info/entry_points.txt")), None)
    text = zipfile.ZipFile(wheel).read(entry_points).decode() if entry_points else ""
    for script in ("branlang = branlang:main", "branpkg = branpkg:main", "branlang-ide = branlang:ide_main"):
        check(script in text, f"the wheel does not define the command: {script}")
    metadata = next((n for n in names if n.endswith(".dist-info/METADATA")), None)
    meta = zipfile.ZipFile(wheel).read(metadata).decode() if metadata else ""
    check(f"Version: {VERSION}\n" in meta, f"the wheel's version is not {VERSION} (from version.py)")
    check("\nRequires-Dist: Flask" in meta and "extra == \"ide\"" in meta.split("Requires-Dist: Flask", 1)[-1].split("\n", 1)[0],
          "Flask should be a dependency of the [ide] extra only")
    core = [line for line in meta.splitlines() if line.startswith("Requires-Dist:") and "extra ==" not in line]
    check(not core, f"the core should have no dependencies, but the wheel lists: {core}")


PROGRAM = """\
import "math"
import "control"
mem g = control.transfer_function([1], [1, 2, 1])
show("sqrt: {math.sqrt(16)}")
show(g.text)
"""
PROGRAM_OUT = "sqrt: 4.0\n1 / (s^2 + 2s + 1)\n"


def check_installed(venv, work):
    bindir = venv / ("Scripts" if os.name == "nt" else "bin")
    exe = ".exe" if os.name == "nt" else ""
    branlang, branpkg, ide = (bindir / f"{name}{exe}" for name in ("branlang", "branpkg", "branlang-ide"))
    python = bindir / f"python{exe}"
    home = work / "home"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "BRANLANG_HOME",
                                                             "BRANLANG_ENGINE", "VIRTUAL_ENV")}
    env.update(BRANLANG_HOME=str(home), PYTHONIOENCODING="utf-8")

    r = run([python, "-c", "import extensions, branlang; print(extensions.BUNDLED_DIR); print(branlang.__file__)"],
            work, env)
    check(r.returncode == 0, f"the installed modules do not import:\n{r.stderr}")
    bundled = None
    if r.returncode == 0:
        bundled, module = r.stdout.splitlines()[:2]
        check(Path(bundled).resolve().is_relative_to(venv.resolve()) and bundled.endswith(
              os.path.join("branlang_data", "extensions")), f"bundled extensions are not found in the install: {bundled}")
        check(Path(module).resolve().is_relative_to(venv.resolve()), f"branlang was imported from {module}, not the venv")

    r = run([branlang, "--version"], work, env)
    check(r.returncode == 0 and r.stdout == f"BranLang {VERSION}\n", f"branlang --version gave: {r.stdout!r} {r.stderr!r}")

    (work / "program.bl").write_text(PROGRAM, encoding="utf-8")
    for flags in ([], ["--ast"], ["--vm"]):
        r = run([branlang, *flags, "program.bl"], work, env)
        check(r.returncode == 0 and r.stdout == PROGRAM_OUT,
              f"branlang {' '.join(flags)} program.bl gave: {r.stdout!r} {r.stderr[-500:]!r}")

    r = run([branlang], work, env, stdin="mem x = 20\nx + 1\n")
    check(r.returncode == 0 and r.stdout == "21\n", f"the REPL (branlang with no file) gave: {r.stdout!r} {r.stderr!r}")

    r = run([branlang, "missing.bl"], work, env)
    check(r.returncode == 1 and "File not found" in r.stderr, f"branlang missing.bl gave: {r.returncode} {r.stderr!r}")

    r = run([branpkg, "list"], work, env)
    check(r.returncode == 0 and "control" in r.stdout and "sensor" in r.stdout and "monitor" in r.stdout,
          f"branpkg list gave: {r.stdout!r} {r.stderr!r}")

    r = run([branpkg, "new", "demo_gauge", "--dir", work], work, env)
    check("branpkg test" in r.stdout and "python branpkg.py" not in r.stdout and "github.com" in r.stdout,
          f"branpkg new should name the installed command and the online guide: {r.stdout!r}")
    check(r.returncode == 0 and (work / "demo_gauge" / "extension.json").is_file()
          and (work / "demo_gauge" / "tests" / "demo_gauge.bl").is_file(),
          f"branpkg new did not copy the template: {r.stdout!r} {r.stderr!r}")
    if r.returncode == 0:
        r = run([branpkg, "test", work / "demo_gauge"], work, env)
        check(r.returncode == 0 and "demo_gauge:" in r.stdout and "passed" in r.stdout,
              f"branpkg test of a new extension failed:\n{r.stdout}{r.stderr}")
        r = run([branpkg, "install", work / "demo_gauge"], work, env)
        check(r.returncode == 0 and (home / "extensions" / "demo_gauge").is_dir(), f"branpkg install gave: {r.stdout!r}")
        (work / "uses_demo.bl").write_text('import "demo_gauge"\nshow(type(demo_gauge))\n', encoding="utf-8")
        r = run([branlang, "uses_demo.bl"], work, env)
        check(r.returncode == 0, f"an installed user extension does not load: {r.stdout!r} {r.stderr!r}")

    # A bundled extension's tests run in a copy: daq's tests write CSV files, which must not land in the install.
    installed_daq = Path(bundled) / "daq" if bundled else None
    check(installed_daq is not None and installed_daq.is_dir(), f"the installed daq extension is missing: {installed_daq}")
    listing = lambda: sorted(p for p in installed_daq.rglob("*") if "__pycache__" not in p.parts) if installed_daq else []
    before = listing()
    r = run([branpkg, "test", "daq"], work, env)
    check(r.returncode == 0 and "daq:" in r.stdout, f"branpkg test daq (bundled) failed:\n{r.stdout[-1500:]}{r.stderr}")
    after = listing()
    check(before == after, f"branpkg test daq wrote into the install: {[str(p) for p in after if p not in before]}")
    check(not list(work.glob("_daq_*")), "branpkg test daq wrote files into the current folder")

    # Messages name the installed commands, not the checkout scripts.
    r = run([branlang, "one.bl", "two.bl"], work, env)
    check(r.returncode == 1 and r.stdout.startswith("Usage: branlang [--vm") and "python branlang.py" not in r.stdout,
          f"branlang usage text gave: {r.stdout!r}")
    r = run([branpkg, "--help"], work, env)
    check("  branpkg install" in r.stdout and "python branpkg.py" not in r.stdout, f"branpkg --help gave: {r.stdout!r}")

    r = run([python, "-c", "import flask"], work, env)
    if r.returncode != 0:  # the [ide] extra is not installed (the normal case here: --no-deps)
        r = run([ide], work, env)
        check(r.returncode == 1 and 'pip install "branlang[ide]"' in r.stderr and "Traceback" not in r.stderr,
              f"branlang-ide without Flask gave: {r.returncode} {r.stderr!r}")


def main():
    if extensions.BUNDLED_DIR != ROOT / "extensions":
        print(f"FAILED: in a checkout, bundled extensions should be {ROOT / 'extensions'}, not {extensions.BUNDLED_DIR}")
        return 1
    with tempfile.TemporaryDirectory(prefix="branlang-pkg-") as tmp:
        tmp = Path(tmp)
        # Can this Python build wheels at all? (setuptools, and a working one.)
        probe = tmp / "probe"
        probe.mkdir()
        (probe / "pyproject.toml").write_text('[build-system]\nrequires = ["setuptools"]\n'
                                              'build-backend = "setuptools.build_meta"\n[project]\n'
                                              'name = "probe"\nversion = "1"\n[tool.setuptools]\npy-modules = ["probe"]\n')
        (probe / "probe.py").write_text("")
        r = build_wheel(probe, tmp)
        if r.returncode != 0:
            skip(f"{BUILD_PYTHON} cannot build a wheel offline: setuptools is missing or not working; "
                 "pip install setuptools wheel, or set BRANLANG_BUILD_PYTHON")

        source = tmp / "src"
        copy_source(source)
        dist = tmp / "dist"
        dist.mkdir()
        r = build_wheel(source, dist)
        if r.returncode != 0:
            print("FAILED: building the BranLang wheel failed:\n" + r.stdout[-3000:] + r.stderr[-3000:])
            return 1
        wheels = list(dist.glob("branlang-*.whl"))
        if len(wheels) != 1:
            print(f"FAILED: expected one branlang wheel, found {wheels}")
            return 1
        check(wheels[0].name == f"branlang-{VERSION}-py3-none-any.whl", f"unexpected wheel name {wheels[0].name}")
        check_wheel_contents(wheels[0])

        venv = tmp / "venv"
        r = run([sys.executable, "-m", "venv", venv], tmp)
        if r.returncode != 0:
            skip(f"could not create a virtual environment: {r.stderr.strip()[-300:]}")
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        r = run([python, "-m", "pip", "install", "--no-index", "--no-deps", "--disable-pip-version-check",
                 wheels[0]], tmp)
        if r.returncode != 0:
            print("FAILED: installing the wheel failed:\n" + r.stdout[-2000:] + r.stderr[-2000:])
            return 1
        work = tmp / "work"
        work.mkdir()
        check_installed(venv, work)

    if failures:
        print("check_packaging.py: FAILED")
        for failure in failures:
            print(" -", failure)
        return 1
    print("check_packaging.py: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
