# branlang/testing.py - runs BranLang golden tests and examples, each in its own process.
#
# A golden test is <dir>/<name>.bl with the expected output in <name>.out (or the expected error text in
# <name>.err, which must appear in what the program writes to stderr), and optional keyboard input in
# <name>.in. A test whose first line contains "vm-only" is skipped on the AST engine.
# Used by run_tests.py (a checkout) and by `branpkg test` (a checkout or an installed BranLang).
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .extensions import INSTALLED, ROOT


def command():
    """The start of a command line that runs the BranLang CLI in a new process with this Python:
    the checkout's branlang.py launcher, or, in an installed BranLang, the installed package (with -P,
    so files in the folder a test runs in can never hide Python's own modules)."""
    launcher = ROOT / "branlang.py"
    if not INSTALLED and launcher.is_file():
        return [sys.executable, str(launcher)]
    boot = f"import sys; sys.path.append({str(ROOT)!r}); from branlang.cli import main; main()"
    return [sys.executable, "-P", "-c", boot]


def _env():
    # PYTHONIOENCODING=utf-8 prevents UnicodeEncodeError on Windows
    return dict(os.environ, PYTHONIOENCODING='utf-8')


def run_single_test(test_name, engine, test_dir, cwd):
    """
    Runs a single test case (<test_dir>/<test_name>.bl) and compares its output/error to the
    expected files next to it. Returns (passed: bool, details: str).
    """
    test_dir = Path(test_dir)
    source_file = test_dir / f"{test_name}.bl"
    input_file = test_dir / f"{test_name}.in"
    expected_out_file = test_dir / f"{test_name}.out"
    expected_err_file = test_dir / f"{test_name}.err"

    stdin_payload = input_file.read_text(encoding='utf-8') if input_file.exists() else None

    # We use subprocess to run each test in an isolated process.
    # This prevents a crash in one test from stopping the entire suite.
    result = subprocess.run(
        [*command(), f'--{engine}', str(source_file)],
        capture_output=True, text=True, encoding='utf-8', input=stdin_payload or "", env=_env(),
        cwd=cwd,  # module imports and file I/O in tests resolve from here (the repo root for tests/)
    )

    # Normalize line endings for cross-platform compatibility
    actual_stdout = result.stdout.replace('\r\n', '\n')
    actual_stderr = result.stderr.replace('\r\n', '\n')

    # Case 1: Test is expected to fail
    if expected_err_file.exists():
        expected_stderr = expected_err_file.read_text(encoding='utf-8').replace('\r\n', '\n')
        if result.returncode == 0:
            return False, "FAILED: Expected a non-zero exit code but got 0."
        if expected_stderr not in actual_stderr:
            details = (
                f"FAILED: STDERR mismatch.\n"
                f"--- EXPECTED ---\n{expected_stderr}\n"
                f"---- ACTUAL ----\n{actual_stderr}\n"
                f"----------------"
            )
            return False, details
        return True, "PASSED (expected failure)"

    # Case 2: Test is expected to succeed
    if not expected_out_file.exists():
        return False, f"FAILED: Missing expected output file: {expected_out_file.name}"

    expected_stdout = expected_out_file.read_text(encoding='utf-8').replace('\r\n', '\n')

    if result.returncode != 0:
        return False, f"FAILED: Expected exit code 0 but got {result.returncode}.\nSTDERR:\n{actual_stderr}"

    if actual_stdout != expected_stdout:
        details = (
            f"FAILED: STDOUT mismatch.\n"
            f"--- EXPECTED ---\n{expected_stdout}\n"
            f"---- ACTUAL ----\n{actual_stdout}\n"
            f"----------------"
        )
        return False, details

    return True, "PASSED"


def run_example(path, engine='vm'):
    """Runs an example program; it passes if it finishes without an error.
    It runs in a temporary folder so the charts it saves don't litter the repo."""
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [*command(), f'--{engine}', str(path)],
            capture_output=True, text=True, encoding='utf-8', input="", env=_env(), cwd=tmp,
        )
    if result.returncode != 0:
        return False, f"FAILED (exit code {result.returncode})\n{result.stderr.strip()}"
    return True, "PASSED"


def is_vm_only(test_name, test_dir):
    """Tests whose first line contains 'vm-only' use features the AST interpreter lacks."""
    with open(Path(test_dir) / f"{test_name}.bl", encoding='utf-8') as f:
        return 'vm-only' in f.readline()


def golden_tests(test_dir, engine):
    """[(test name, skipped for this engine), ...] for the *.bl files in test_dir."""
    names = sorted(path.stem for path in Path(test_dir).glob("*.bl"))
    return [(name, engine == 'ast' and is_vm_only(name, test_dir)) for name in names]
