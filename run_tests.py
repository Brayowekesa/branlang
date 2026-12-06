# run_tests.py
import os
import sys
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
TEST_DIR = ROOT_DIR / "tests"

def find_test_cases():
    """Finds all BranLang test files (*.bl) in the tests/ directory."""
    if not TEST_DIR.is_dir():
        print(f"Error: Test directory not found at '{TEST_DIR}'")
        sys.exit(1)
    
    test_files = sorted(TEST_DIR.glob("*.bl"))
    return [path.stem for path in test_files]

def run_single_test(test_name, engine='vm'):
    """
    Runs a single test case and compares its output/error to expected files.
    Returns (passed: bool, details: str).
    """
    source_file = TEST_DIR / f"{test_name}.bl"
    input_file = TEST_DIR / f"{test_name}.in"
    expected_out_file = TEST_DIR / f"{test_name}.out"
    expected_err_file = TEST_DIR / f"{test_name}.err"

    stdin_payload = input_file.read_text(encoding='utf-8') if input_file.exists() else None
    
    # We use subprocess to run each test in an isolated process.
    # This prevents a crash in one test from stopping the entire suite.
    # Set PYTHONIOENCODING to 'utf-8' to prevent UnicodeEncodeError on Windows
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'

    result = subprocess.run(
        [sys.executable, str(ROOT_DIR / 'branlang.py'), f'--{engine}', str(source_file)],
        capture_output=True, text=True, encoding='utf-8', input=stdin_payload, env=env,
        cwd=ROOT_DIR,  # module imports and file I/O in tests resolve from the repo root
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

def run_reference_check():
    """tests/check_reference.py: every built-in and module member is in the cheat sheet
    (stdlib/reference.py) and used in some tests/*.bl file. Returns (passed, details)."""
    result = subprocess.run(
        [sys.executable, str(TEST_DIR / 'check_reference.py')],
        capture_output=True, text=True, encoding='utf-8', cwd=ROOT_DIR,
    )
    if result.returncode == 0:
        return True, "PASSED"
    return False, "FAILED: reference/coverage check.\n" + result.stdout + result.stderr


def run_safe_mode_check():
    """tests/check_safe_mode.py: the web playground's safe mode (no files, time/output/recursion
    limits) on both engines and through the web IDE. Returns (passed, details)."""
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    result = subprocess.run(
        [sys.executable, str(TEST_DIR / 'check_safe_mode.py')],
        capture_output=True, text=True, encoding='utf-8', cwd=ROOT_DIR, env=env, input="",
    )
    if result.returncode == 0:
        return True, "PASSED"
    return False, "FAILED: safe mode check.\n" + result.stdout + result.stderr


def run_example(path, engine='vm'):
    """Runs an example program; it passes if it finishes without an error.
    It runs in a temporary folder so the charts it saves don't litter the repo."""
    import tempfile
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [sys.executable, str(ROOT_DIR / 'branlang.py'), f'--{engine}', str(path)],
            capture_output=True, text=True, encoding='utf-8', input="", env=env, cwd=tmp,
        )
    if result.returncode != 0:
        return False, f"FAILED (exit code {result.returncode})\n{result.stderr.strip()}"
    return True, "PASSED"

def is_vm_only(test_name):
    """Tests whose first line contains 'vm-only' use features the AST interpreter lacks."""
    with open(TEST_DIR / f"{test_name}.bl", encoding='utf-8') as f:
        return 'vm-only' in f.readline()

def run_tests(engine='vm'):
    test_cases = find_test_cases()
    if engine == 'ast':
        skipped = [t for t in test_cases if is_vm_only(t)]
        test_cases = [t for t in test_cases if t not in skipped]
        if skipped:
            print("Skipping VM-only tests:", ", ".join(skipped))
    passed_count = 0
    failed_tests = []

    print(f"=== Running BranLang Test Suite (engine: {engine}) ===")
    
    for test_name in test_cases:
        print(f"--- Running: {test_name}.bl ... ", end="")
        passed, details = run_single_test(test_name, engine)
        print(details.split('\n')[0]) # Print just the first line of the status
        if passed:
            passed_count += 1
        else:
            if '\n' in details: # Print multi-line details for mismatches
                print(details)
            failed_tests.append(test_name)

    print("--- Running: check_reference.py ... ", end="")
    passed, details = run_reference_check()
    print(details.split('\n')[0])
    if passed:
        passed_count += 1
    else:
        print(details)
        failed_tests.append("check_reference")

    print("--- Running: check_safe_mode.py ... ", end="")
    passed, details = run_safe_mode_check()
    print(details.split('\n')[0])
    if passed:
        passed_count += 1
    else:
        print(details)
        failed_tests.append("check_safe_mode")

    # The example programs (examples/*.bl, also in the web IDE's menu) must run without errors.
    examples = sorted((ROOT_DIR / "examples").glob("*.bl"))
    for example in examples:
        print(f"--- Running example: {example.name} ... ", end="")
        passed, details = run_example(example, engine)
        print(details)
        if passed:
            passed_count += 1
        else:
            failed_tests.append(f"examples/{example.name}")
    total = len(test_cases) + 2 + len(examples)  # + the reference and safe mode checks

    print("\n" + "="*30)
    print(f"Test Summary: {passed_count}/{total} passed.")
    if failed_tests:
        print("Failed tests:", ", ".join(failed_tests))
        sys.exit(1)
    else:
        print("All tests passed successfully! 🎉")
        sys.exit(0)

if __name__ == '__main__':
    run_tests('ast' if '--ast' in sys.argv[1:] else 'vm')