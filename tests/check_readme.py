# tests/check_readme.py - the programs in README.md, docs/EXTENSIONS.md and the extensions' READMEs must work.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_readme.py
#
# Each ```branlang block is a whole program: it is run on both engines, in a temporary folder of its own, and must
# finish without an error (or, after a line <!-- check: error -->, must stop with one).
# A comment after a show(...) or vibe(...) line says exactly what that line prints. After three spaces it may go on
# with a remark, and a comment that starts with "(" is only a remark:
#   show(eng.parallel(100, 220))   // 68.75   (two resistors in parallel)
# A comment line "# BranLang Error ..." is the error the program stops with.
# (docs/LANGUAGE.md and docs/TUTORIAL.md, which show their output in boxes, have tests/check_language_examples.py.)
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FENCE = re.compile(r"^(<!-- check: (?P<check>[\w-]+) -->\n)?```(?P<language>\w*)\n(?P<code>.*?)^```$", re.M | re.S)
PRINTS = re.compile(r"^\s*(?:show|vibe)\(.*\)\s+(?://|#) (?P<text>.*)$")
ERROR = re.compile(r"^(?://|#) (?P<text>BranLang Error .*)$", re.M)


def programs():
    for path in [ROOT / "README.md", ROOT / "docs" / "EXTENSIONS.md", *sorted(ROOT.glob("extensions/*/README.md"))]:
        text = path.read_text(encoding="utf-8")
        for match in FENCE.finditer(text):
            if match["language"] == "branlang":
                line = text.count("\n", 0, match.start("code"))
                yield f"{path.relative_to(ROOT).as_posix()} line {line}", match["code"], match["check"]


def run(code, engine):
    with tempfile.TemporaryDirectory() as folder:
        result = subprocess.run([sys.executable, str(ROOT / "branlang.py"), f"--{engine}", "program.bl"],
                                cwd=write(folder, code), input="", capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
        return result.returncode, result.stdout.replace(os.path.realpath(folder), "").replace(folder, ""), result.stderr


def write(folder, code):
    Path(folder, "program.bl").write_text(code, encoding="utf-8")
    return folder


def check(program):
    where, code, marker = program
    problems, results = [], {}
    if marker not in (None, "error", "vm-only"): return [f"{where}: unknown marker '{marker}'"]
    for engine in ("vm",) if marker == "vm-only" else ("vm", "ast"):
        status, output, error = results[engine] = run(code, engine)
        if (status != 0) != (marker == "error"):
            problems.append(f"{where} ({engine}): exit code {status}\n{error}")
        printed = output.splitlines()
        for line in code.splitlines():
            says = PRINTS.match(line)
            if says and not says["text"].startswith("("):
                text = says["text"].split("   ")[0].rstrip()
                if text in printed: printed = printed[printed.index(text) + 1:]  # in the order of the program
                else: problems.append(f"{where} ({engine}): the comment says it prints {text!r}, but the output is:\n{output}")
        for text in ERROR.findall(code):
            if text not in error: problems.append(f"{where} ({engine}): expected the error {text!r}, got:\n{error}")
    if len(set(results.values())) > 1: problems.append(f"{where}: the engines differ:\n{results}")
    return problems


def main():
    found = list(programs())
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        problems = [problem for result in pool.map(check, found) for problem in result]
    if len(found) < 25: problems.append(f"only {len(found)} programs found: is the ```branlang fence still used?")
    if problems:
        print(f"README check failed ({len(problems)} problems):")
        for problem in problems: print("  - " + problem)
        return 1
    print(f"README check passed ({len(found)} programs).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
