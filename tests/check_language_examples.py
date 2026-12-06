# tests/check_language_examples.py - every example in docs/LANGUAGE.md must work.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_language_examples.py
#
# Each ```branlang block is run on both engines (in a temporary folder) and must finish without an error.
# An ```output block right after it is the exact text it must print. An HTML comment line just before a
# block changes the check (see the top of docs/language_template.md):
#   <!-- check: vm-only -->      run on the VM only
#   <!-- check: error -->        must stop with an error; its ```output block must appear in the error text
#   <!-- check: stdin TEXT -->   feed TEXT to ask() ("\n" separates lines)
#   <!-- check: file NAME -->    not run: saved as NAME in the folder the other blocks run in
#   <!-- check: skip -->         not run
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "LANGUAGE.md"
ENGINES = ("vm", "ast")
MARKER = re.compile(r"^<!-- check: (vm-only|error|skip|stdin|file)(?: (.*?))? -->$")


class Block:
    def __init__(self, line, code, checks):
        self.line, self.code, self.checks = line, code, checks
        self.expected = None  # the ```output block after it, if any


def fenced(lines, start):
    """The lines of the fenced block whose opening fence is lines[start], and the index after it."""
    body, i = [], start + 1
    while i < len(lines) and lines[i].strip() != "```":
        body.append(lines[i])
        i += 1
    if i == len(lines):
        raise SystemExit(f"LANGUAGE.md line {start + 1}: code block is never closed")
    return "\n".join(body) + "\n", i + 1


def parse(text):
    lines = text.replace("\r\n", "\n").split("\n")
    blocks, checks, i = [], {}, 0
    while i < len(lines):
        line = lines[i]
        marker = MARKER.match(line)
        if marker:
            checks[marker.group(1)] = marker.group(2)
            i += 1
            continue
        if line.startswith("```"):
            fence_line = i
            body, i = fenced(lines, i)
            if line.strip() == "```branlang":
                blocks.append(Block(fence_line + 1, body, checks))
                if i < len(lines) and lines[i].strip() == "```output":
                    blocks[-1].expected, i = fenced(lines, i)
            elif line.strip() == "```output":
                raise SystemExit(f"LANGUAGE.md line {fence_line + 1}: an ```output block must follow a ```branlang block")
            checks = {}
            continue
        if line.strip():
            checks = {}  # a marker only applies to the block right after it
        i += 1
    return blocks


def run_block(block, engine, folder, number):
    path = Path(folder) / f"example_{number}.bl"
    path.write_text(block.code, encoding="utf-8")
    stdin = (block.checks.get("stdin") or "").replace("\\n", "\n")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "branlang.py"), f"--{engine}", path.name],
        capture_output=True, text=True, encoding="utf-8", input=stdin, env=env, cwd=folder, timeout=60,
    )
    out = result.stdout.replace("\r\n", "\n")
    err = result.stderr.replace("\r\n", "\n")
    where = f"LANGUAGE.md line {block.line} ({engine})"
    if "error" in block.checks:
        if result.returncode == 0:
            return f"{where}: expected an error, but it finished without one"
        if block.expected is not None and block.expected.strip() not in err:
            return f"{where}: wrong error.\n--- expected ---\n{block.expected}--- actual ---\n{err}"
        return None
    if result.returncode != 0:
        return f"{where}: stopped with an error:\n{err}"
    if block.expected is not None and out != block.expected:
        return f"{where}: wrong output.\n--- expected ---\n{block.expected}--- actual ---\n{out}"
    return None


def main():
    if not DOC.exists():
        print("docs/LANGUAGE.md is missing: run python tools/gen_language_doc.py")
        return 1
    blocks = parse(DOC.read_text(encoding="utf-8"))
    files = {b.checks["file"]: b.code for b in blocks if "file" in b.checks}
    runnable = [b for b in blocks if "file" not in b.checks and "skip" not in b.checks]
    problems, runs = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for engine in ENGINES:
            folder = Path(tmp) / engine
            folder.mkdir()
            for name, code in files.items():
                (folder / name).write_text(code, encoding="utf-8")
            for number, block in enumerate(runnable):
                if engine == "ast" and "vm-only" in block.checks:
                    continue
                jobs.append((block, engine, str(folder), number))
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
            for problem in pool.map(lambda job: run_block(*job), jobs):
                if problem:
                    problems.append(problem)
        runs = len(jobs)
    if problems:
        print(f"LANGUAGE.md examples failed ({len(problems)} problems):")
        for problem in problems:
            print("  -", problem)
        return 1
    print(f"LANGUAGE.md examples: all {len(runnable)} examples work ({runs} runs on {', '.join(ENGINES)}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
