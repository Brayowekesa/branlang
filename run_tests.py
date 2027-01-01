# run_tests.py - the whole test suite, from a checkout: python run_tests.py [--ast] < /dev/null
# Each golden test runs in its own process through branlang/testing.py (which `branpkg test` uses too).
import os
import sys
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))
from branlang import testing  # noqa: E402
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
    return testing.run_single_test(test_name, engine, test_dir, cwd)

# Checks that run once per test run, as extra tests (tests/<script>, with a short description).
#   check_reference.py          every built-in and module member is in the cheat sheet
#                               (branlang/stdlib/reference.py) and used in some tests/*.bl file
#   check_language_doc.py       docs/LANGUAGE.md matches what tools/gen_language_doc.py writes now
#   check_language_examples.py  every example in docs/LANGUAGE.md and docs/TUTORIAL.md runs on both engines
#   check_extensions.py         branlang/extensions.py (manifests, search order, safe mode, old module
#                               names) and branlang/branpkg.py
#   check_live_run.py           the web IDE's live run (/run_live): streaming, Stop, safe-mode limits
#   check_server_limits.py      shared-server limits: plot size, slow readers, Stop in full mode, Host/Origin
#   check_cli.py                the command line stops with a BranLang message on Ctrl+C
#   check_command_line.py       python branlang.py and the REPL: unreadable files, closed pipes, blocks, cut-off programs
#   check_ide_editor.py         the web IDE's editor colours BranLang code the way the lexer reads it (needs Node.js)
#   check_vscode.py             the VS Code extension (editors/vscode/): grammar in step with the lexer
#                               (tools/gen_vscode_grammar.py), highlighting samples, snippets parse
#   check_packaging.py          pyproject.toml: build the sdist and the wheel, install it in a fresh venv,
#                               run the commands
#   check_bench.py              the benchmark programs (benchmarks/*.bl) give their expected checksum on both engines
CHECKS = [
    ("check_reference.py", "reference/coverage check"),
    ("check_language_doc.py", "docs/LANGUAGE.md is out of date"),
    ("check_language_examples.py", "docs/LANGUAGE.md and docs/TUTORIAL.md examples"),
    ("check_readme.py", "programs in README.md, docs/EXTENSIONS.md and the extension READMEs"),
    ("check_safe_mode.py", "safe mode check"),
    ("check_web_guard.py", "web IDE limits check"),
    ("check_extensions.py", "extension system and branpkg check"),
    ("check_live_run.py", "web IDE live run check"),
    ("check_server_limits.py", "web IDE server limits check"),
    ("check_cli.py", "command line check"),
    ("check_command_line.py", "command line and REPL check"),
    ("check_ide_editor.py", "web IDE editor colours check"),
    ("check_vscode.py", "VS Code extension check"),
    ("check_packaging.py", "packaging (pip install) check"),
    ("check_parity_fuzz.py", "random programs on both engines"),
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
    """Runs an example program; it passes if it finishes without an error (in a temporary folder)."""
    return testing.run_example(path, engine)

def is_vm_only(test_name, test_dir=TEST_DIR):
    """Tests whose first line contains 'vm-only' use features the AST interpreter lacks."""
    return testing.is_vm_only(test_name, test_dir)

golden_tests = testing.golden_tests  # [(test name, skipped for this engine), ...] for the *.bl files in a folder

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
    sys.stdout.reconfigure(errors="replace")  # the Windows console can't show every character
    run_tests('ast' if '--ast' in sys.argv[1:] else 'vm')