# run_tests.py
import os
import sys
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
TEST_DIR = ROOT_DIR / "tests"
EXTENSIONS_DIR = ROOT_DIR / "extensions"  # bundled extensions: extensions/<name>/tests and /examples

def find_test_cases():
    """Finds all BranLang test files (*.bl) in the tests/ directory."""
    if not TEST_DIR.is_dir():
        print(f"Error: Test directory not found at '{TEST_DIR}'")
        sys.exit(1)
    
    test_files = sorted(TEST_DIR.glob("*.bl"))
    return [path.stem for path in test_files]

def extension_folders():
    """Bundled extension folders (extensions/<name>/; names starting with _ or . are skipped)."""
    if not EXTENSIONS_DIR.is_dir():
        return []
    return [p for p in sorted(EXTENSIONS_DIR.iterdir())
            if p.is_dir() and not p.name.startswith(("_", "."))]

def run_single_test(test_name, engine='vm', test_dir=TEST_DIR, cwd=ROOT_DIR):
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
    # Set PYTHONIOENCODING to 'utf-8' to prevent UnicodeEncodeError on Windows
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'

    result = subprocess.run(
        [sys.executable, str(ROOT_DIR / 'branlang.py'), f'--{engine}', str(source_file)],
        capture_output=True, text=True, encoding='utf-8', input=stdin_payload or "", env=env,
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

# Checks that run once per test run, as extra tests (tests/<script>, with a short description).
#   check_reference.py          every built-in and module member is in the cheat sheet
#                               (stdlib/reference.py) and used in some tests/*.bl file
#   check_language_doc.py       docs/LANGUAGE.md matches what tools/gen_language_doc.py writes now
#   check_language_examples.py  every example in docs/LANGUAGE.md runs on both engines
#   check_extensions.py         extensions.py (manifests, search order, safe mode) and branpkg.py
#   check_live_run.py           the web IDE's live run (/run_live): streaming, Stop, safe-mode limits
#   check_server_limits.py      shared-server limits: plot size, slow readers, Stop in full mode, Host/Origin
#   check_vscode.py             the VS Code extension (editors/vscode/): grammar in step with the lexer
#                               (tools/gen_vscode_grammar.py), highlighting samples, snippets parse
#   check_packaging.py          pyproject.toml: build the wheel, install it in a fresh venv, run the commands
#   check_bench.py              the benchmark programs (benchmarks/*.bl) give their expected checksum on both engines
CHECKS = [
    ("check_reference.py", "reference/coverage check"),
    ("check_language_doc.py", "docs/LANGUAGE.md is out of date"),
    ("check_language_examples.py", "docs/LANGUAGE.md examples"),
    ("check_safe_mode.py", "safe mode check"),
    ("check_web_guard.py", "web IDE limits check"),
    ("check_extensions.py", "extension system and branpkg check"),
    ("check_live_run.py", "web IDE live run check"),
    ("check_server_limits.py", "web IDE server limits check"),
    ("check_vscode.py", "VS Code extension check"),
    ("check_packaging.py", "packaging (pip install) check"),
    ("check_bench.py", "benchmark checksum check"),
]

def run_check(script, description):
    """Runs one Python check: tests/<script>, or a path such as extensions/x/tests/check_x.py.
    Returns (passed, details)."""
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    result = subprocess.run(
        [sys.executable, str(ROOT_DIR / script if "/" in script else TEST_DIR / script)],
        capture_output=True, text=True, encoding='utf-8', cwd=ROOT_DIR, env=env, input="",
    )
    if result.returncode == 0:
        # A check that cannot run here prints "<script name>: SKIPPED (reason)" and passes: show that line.
        marker = Path(script).name + ": SKIPPED"
        skipped = [line for line in result.stdout.splitlines() if line.startswith(marker)]
        return True, f"PASSED ({skipped[0]})" if skipped else "PASSED"
    return False, f"FAILED: {description}.\n" + result.stdout + result.stderr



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

def is_vm_only(test_name, test_dir=TEST_DIR):
    """Tests whose first line contains 'vm-only' use features the AST interpreter lacks."""
    with open(Path(test_dir) / f"{test_name}.bl", encoding='utf-8') as f:
        return 'vm-only' in f.readline()

def golden_tests(test_dir, engine):
    """[(test name, skipped for this engine), ...] for the *.bl files in test_dir."""
    names = sorted(path.stem for path in Path(test_dir).glob("*.bl"))
    return [(name, engine == 'ast' and is_vm_only(name, test_dir)) for name in names]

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

    for script, description in CHECKS:
        print(f"--- Running: {script} ... ", end="")
        passed, details = run_check(script, description)
        print(details.split('\n')[0])
        if passed:
            passed_count += 1
        else:
            print(details)
            failed_tests.append(script[:-len(".py")])

    # Bundled extensions: their golden tests (extensions/<name>/tests/*.bl, run from the extension's
    # folder) follow the same rules as tests/, and their examples must run without errors.
    extension_examples = []
    extension_test_count = 0
    for folder in extension_folders():
        # Python checks shipped with an extension: extensions/<name>/tests/check_*.py (run once, both engines inside).
        for check in sorted((folder / "tests").glob("check_*.py")):
            script = check.relative_to(ROOT_DIR).as_posix()
            extension_test_count += 1
            print(f"--- Running: {script} ... ", end="")
            passed, details = run_check(script, f"{folder.name} extension check")
            print(details.split('\n')[0])
            if passed:
                passed_count += 1
            else:
                print(details)
                failed_tests.append(script)
        for test_name, skip in golden_tests(folder / "tests", engine):
            label = f"extensions/{folder.name}/tests/{test_name}"
            if skip:
                print(f"--- Skipping VM-only test: {label}.bl")
                continue
            extension_test_count += 1
            print(f"--- Running: {label}.bl ... ", end="")
            passed, details = run_single_test(test_name, engine, test_dir=folder / "tests", cwd=folder)
            print(details.split('\n')[0])
            if passed:
                passed_count += 1
            else:
                if '\n' in details:
                    print(details)
                failed_tests.append(label)
        extension_examples += sorted((folder / "examples").glob("*.bl"))

    # The example programs (examples/*.bl, also in the web IDE's menu) must run without errors.
    examples = sorted((ROOT_DIR / "examples").glob("*.bl")) + extension_examples
    for example in examples:
        name = example.relative_to(ROOT_DIR).as_posix() if example.parent.parent.parent == EXTENSIONS_DIR else example.name
        print(f"--- Running example: {name} ... ", end="")
        passed, details = run_example(example, engine)
        print(details)
        if passed:
            passed_count += 1
        else:
            failed_tests.append(example.relative_to(ROOT_DIR).as_posix())
    total = len(test_cases) + extension_test_count + len(CHECKS) + len(examples)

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