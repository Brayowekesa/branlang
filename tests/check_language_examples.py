# tests/check_language_examples.py - every example in docs/LANGUAGE.md, docs/TUTORIAL.md and docs/COOKBOOK.md must work.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_language_examples.py
#
# Each ```branlang block is run on both engines (in its own temporary folder) and must finish without an error.
# An ```output block right after it is the exact text it must print. An HTML comment line just before a
# block changes the check (see the top of docs/language_template.md):
#   <!-- check: vm-only -->      run on the VM only
#   <!-- check: error -->        must stop with an error; its ```output block must appear in the error text
#   <!-- check: stdin TEXT -->   feed TEXT to ask() ("\n" separates lines)
#   <!-- check: file NAME -->    not run: saved as NAME in the folders the other blocks run in
#   <!-- check: skip -->         not run
#   <!-- check: chart FILE -->   the first chart it draws must be FILE (an SVG, relative to docs/)
#   <!-- check: example FILE --> examples/FILE must be the same program
#
# The tutorial and the cookbook are for beginners, who compare every line with their own screen, so they are checked
# strictly:
# every example runs on both engines and has an ```output block with all it prints, errors included, and
# anything else that looks like code, a check marker or a chart but would not be checked is refused
# (check_strict), and so are broken links. SHOWN_FOLDER stands for the folder the program runs in.
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
STRICT = {"LANGUAGE.md": False, "TUTORIAL.md": True, "COOKBOOK.md": True}  # the documents to check
SHOWN_FOLDER = "/home/you/branlang/"
ENGINES = ("vm", "ast")
MARKER = re.compile(r"^<!-- check: (vm-only|error|skip|stdin|file|chart|example)(?: (.*?))? -->$")
# In a strict document: a fence that is indented, quoted, in a list or not one of the three kinds, or indented code
CODE_LIKE = re.compile(r"[\s>*+\-\d.)]*(```|~~~)|>?\s*(\t|    )\s*\S")
SHELL_COMMANDS = {"python", "python3", "source", "pip", "cd", "git", "branlang", "branlang-ide"}


class Block:
    def __init__(self, doc, line, code, checks):
        self.doc, self.line, self.code, self.checks = doc, line, code, checks
        self.expected = None  # the ```output block after it, if any


def fenced(doc, lines, start):
    """The lines of the fenced block whose opening fence is lines[start], and the index after it."""
    body, i = [], start + 1
    while i < len(lines) and lines[i].strip() != "```":
        body.append(lines[i])
        i += 1
    if i == len(lines):
        raise SystemExit(f"{doc} line {start + 1}: code block is never closed")
    return "\n".join(body) + "\n", i + 1


def parse(doc, text):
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
            body, i = fenced(doc, lines, i)
            if line.strip() == "```branlang":
                blocks.append(Block(doc, fence_line + 1, body, checks))
                if i < len(lines) and lines[i].strip() == "```output":
                    blocks[-1].expected, i = fenced(doc, lines, i)
            elif line.strip() == "```output":
                raise SystemExit(f"{doc} line {fence_line + 1}: an ```output block must follow a ```branlang block")
            checks = {}
            continue
        if line.strip():
            checks = {}  # a marker only applies to the block right after it
        i += 1
    return blocks


def anchors(text):
    """The #names of a Markdown page's headings, as GitHub makes them."""
    text = re.sub(r"^```.*?^```$", "", text, flags=re.DOTALL | re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
            for heading in re.findall(r"^#+ (.*)$", text, re.MULTILINE)}


def check_strict(doc, text, blocks):
    """The rules for a strict document: nothing in it may look like an example or a chart and not be checked."""
    def require(ok, line, message):
        if not ok:
            raise SystemExit(f"{doc} line {line}: {message}")

    require(blocks, 1, "there are no ```branlang examples")
    for block in blocks:
        require(block.expected is not None, block.line, "the example needs an ```output block")
        require(block.checks.keys() <= {"error", "stdin", "chart", "example"}, block.line,
                "every example here must run on both engines")
        if "example" in block.checks:
            example = ROOT / "examples" / block.checks["example"]
            require(example.exists() and example.read_text(encoding="utf-8") == block.code, block.line,
                    f"the program and examples/{example.name} must be the same; copy the right one over the other")
    by_line = {block.line: block for block in blocks}
    lines, last, i = text.replace("\r\n", "\n").split("\n"), None, 0
    while i < len(lines):
        line, number = lines[i], i + 1
        if line in ("```branlang", "```output", "```bash"):
            body, i = fenced(doc, lines, i)
            last = by_line.get(number, last)
            if line == "```bash":
                require(all(command.split(" ")[0] in SHELL_COMMANDS for command in body.splitlines()), number,
                        "a ```bash block may only hold shell commands; BranLang code goes in a ```branlang block")
            continue
        require(not CODE_LIKE.match(line), number,
                "code goes in a ```branlang block at the left edge, so the example is tested")
        if "<!-- check:" in line:
            require(MARKER.match(line), number, f"unknown check marker: {line}")
            following = next((later for later in lines[i + 1:] if later.strip()), "")
            require(following == "```branlang" or MARKER.match(following), number,
                    "a check marker must be right before a ```branlang block")
        images = re.findall(r"!\[[^\]]*\]\(([^)\s]*)\)", line)
        require(len(images) == line.count("![") and "<img" not in line, number, "write images as ![text](file)")
        for image in images:
            require(last is not None and last.checks.get("chart") == image, number,
                    f"the example before this image needs the line <!-- check: chart {image} -->")
        for target in re.findall(r"(?<!!)\[[^\]]*\]\(([^)\s]*)\)", line):
            if "://" in target:
                continue
            name, _, anchor = target.partition("#")
            page = DOCS / name if name else DOCS / doc
            require(page.exists(), number, f"the link goes to a missing file: {target}")
            require(not anchor or anchor in anchors(page.read_text(encoding="utf-8")), number,
                    f"the link goes to a missing heading: {target}")
        i += 1


def run_block(block, engine, folder, files):
    folder.mkdir(parents=True)
    for name, code in files.items():
        (folder / name).write_text(code, encoding="utf-8")
    path = folder / "example.bl"
    path.write_text(block.code, encoding="utf-8")
    stdin = (block.checks.get("stdin") or "").replace("\\n", "\n")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "branlang.py"), f"--{engine}", path.name],
        capture_output=True, text=True, encoding="utf-8", input=stdin, env=env, cwd=folder, timeout=60,
    )
    out = result.stdout.replace("\r\n", "\n")
    err = result.stderr.replace("\r\n", "\n")
    where = f"{block.doc} line {block.line} ({engine})"
    if STRICT[block.doc]:
        out = (out + err).replace(f"{folder}{os.sep}", SHOWN_FOLDER)  # all of it, as on the screen
    if "error" in block.checks:
        if result.returncode == 0:
            return f"{where}: expected an error, but it finished without one"
        if STRICT[block.doc]:
            actual, matches = out, out == block.expected
        else:
            actual, matches = err, (block.expected or "").strip() in err
        if not matches:
            return f"{where}: wrong error.\n--- expected ---\n{block.expected}--- actual ---\n{actual}"
        return None
    if result.returncode != 0:
        return f"{where}: stopped with an error:\n{err}"
    if block.expected is not None and out != block.expected:
        return f"{where}: wrong output.\n--- expected ---\n{block.expected}--- actual ---\n{out}"
    if "chart" in block.checks:
        image = DOCS / block.checks["chart"]
        drawn = folder / "plot1.svg"
        if not drawn.exists():
            return f"{where}: it draws no chart with plot.show()"
        if not image.exists() or image.read_text(encoding="utf-8") != drawn.read_text(encoding="utf-8"):
            return (f"{where}: docs/{block.checks['chart']} is not the chart it draws. If the new chart is right, "
                    "run the example and save its plot1.svg there.")
    return None


def main():
    jobs, summary, problems = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()  # as programs see it (macOS: /tmp is a link)
        for doc in STRICT:
            if not (DOCS / doc).exists():
                print(f"docs/{doc} is missing" + (": run python tools/gen_language_doc.py" if doc == "LANGUAGE.md" else ""))
                return 1
            blocks = parse(doc, (DOCS / doc).read_text(encoding="utf-8"))
            if STRICT[doc]:
                check_strict(doc, (DOCS / doc).read_text(encoding="utf-8"), blocks)
            files = {b.checks["file"]: b.code for b in blocks if "file" in b.checks}
            runnable = [b for b in blocks if "file" not in b.checks and "skip" not in b.checks]
            before = len(jobs)
            for engine in ENGINES:
                for number, block in enumerate(runnable):
                    if engine == "ast" and "vm-only" in block.checks:
                        continue
                    jobs.append((block, engine, tmp / doc / engine / str(number), files))
            summary.append(f"{doc} examples: all {len(runnable)} examples work "
                           f"({len(jobs) - before} runs on {', '.join(ENGINES)}).")
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
            for problem in pool.map(lambda job: run_block(*job), jobs):
                if problem:
                    problems.append(problem)
    if problems:
        print(f"Documentation examples failed ({len(problems)} problems):")
        for problem in problems:
            print("  -", problem)
        return 1
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
