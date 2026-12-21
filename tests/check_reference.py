# tests/check_reference.py - keeps the cheat sheet and the tests in step with the code.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_reference.py
#
# It fails when:
#   (a) a built-in function, keyword-like built-in (show, ask, yeet, ...) or module member
#       (including every plain-English alias) is missing from branlang/stdlib/reference.py, or
#   (b) a module member is never used in any tests/*.bl file (one of its names is enough:
#       solve.roots counts for solve.quadratic). The search is plain text: "math.sqrt".
#   (c) for each bundled extension (extensions/<name>/): a member (or alias) is missing from the
#       "reference" entries of its extension.json, a reference entry names a member that does not
#       exist, or a member is never used in that extension's tests/*.bl files.
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from branlang import extensions  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang.natives import make_builtins  # noqa: E402
from branlang.stdlib.reference import REFERENCE  # noqa: E402

# Built-ins that are statements or keywords rather than entries in natives.py.
STATEMENTS = ["show", "ask", "askInt", "askFloat", "yeet", "throw"]

NAME = re.compile(r"[A-Za-z_][\w.]*")


class _Error(Exception):
    pass


def listed_names(sections=REFERENCE):
    """Every name the reference mentions: the start of each `call` and `aka` entry."""
    names = set()
    for section in sections:
        for item in section["items"]:
            for text in [item["call"], *item.get("aka", [])]:
                match = NAME.match(text)
                if match:
                    names.add(match.group(0))
    return names


def module_members():
    """module -> {member name: original name} (an original maps to itself)."""
    result = {}
    for module in stdlib.MODULE_NAMES:
        members = stdlib.load(module, _Error, lambda f, a: None, lambda v: False)
        aliases = stdlib.ALIASES.get(module, {})
        result[module] = {name: aliases.get(name, name) for name in members}
    stdlib.reset_run_state()  # loading genz switches on playful errors
    return result


def used_in_tests(text, qualified):
    return re.search(re.escape(qualified) + r"(?![\w])", text) is not None


def untested(module, names, tests_text, where):
    """Problems for member groups (a member and its aliases) never used in tests_text."""
    groups = {}
    for name, original in names.items():
        groups.setdefault(original, []).append(name)
    problems = []
    for original, group in groups.items():
        if not any(used_in_tests(tests_text, f"{module}.{n}") for n in group):
            spelled = " / ".join(f"{module}.{n}" for n in sorted(group))
            problems.append(f"tests: {spelled} is never used in {where}")
    return problems


def check_extensions():
    """Problems with the bundled extensions' reference entries and test coverage. Returns (problems, count)."""
    problems, count = [], 0
    for info in extensions.list_extensions(include_user=False):
        name = info["name"]
        if "error" in info:
            problems.append(f"extensions/{name}: {info['error']}")
            continue
        try:
            members = extensions.load_extension(name, _Error, lambda f, a: None, lambda v: False)
        except _Error as e:
            problems.append(f"extensions/{name}: {e}")
            continue
        names = {member: info["aliases"].get(member, member) for member in members}
        listed = listed_names([{"items": info["reference"]}])
        where = f"extensions/{name}/extension.json"
        for member in names:
            if f"{name}.{member}" not in listed:
                problems.append(f"{where}: '{name}.{member}' is not listed in \"reference\"")
        for qualified in sorted(listed):
            module, _, member = qualified.partition(".")
            if module == name and member and member not in members:
                problems.append(f"{where}: \"reference\" lists '{qualified}', which the extension does not have")
        tests_dir = Path(info["path"]) / "tests"
        tests_text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(tests_dir.glob("*.bl")))
        problems += untested(name, names, tests_text, f"extensions/{name}/tests/*.bl")
        count += len(names)
    return problems, count


def main():
    problems = []
    listed = listed_names()

    builtins = list(make_builtins(_Error, lambda f, a: None, lambda v: False)) + STATEMENTS
    for name in builtins:
        if name not in listed:
            problems.append(f"reference.py: built-in '{name}' is not listed")

    members = module_members()
    for module, names in members.items():
        for name in names:
            if f"{module}.{name}" not in listed:
                problems.append(f"reference.py: '{module}.{name}' is not listed")

    tests_text = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "tests").glob("*.bl")))
    for module, names in members.items():
        problems += untested(module, names, tests_text, "tests/*.bl")

    extension_problems, extension_count = check_extensions()
    problems += extension_problems

    total = len(builtins) + sum(len(n) for n in members.values()) + extension_count
    if problems:
        print(f"Reference/coverage check failed ({len(problems)} problems):")
        for problem in problems:
            print("  -", problem)
        return 1
    print(f"Reference/coverage check: all {total} names listed and every module member is tested.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
