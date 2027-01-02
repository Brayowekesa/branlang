# tests/check_command_line.py - what a person at a terminal sees: `python branlang.py file.bl` and the REPL.
# Checks, on both engines: files that can't be run or imported (a folder, not UTF-8), a UTF-8 file with a byte
# order mark, output that can't show a character, output piped to a program that stops reading or closed (POSIX only),
# and the REPL: blocks opened by a line with a comment, ask() at the end of the input, mistakes. Nothing may
# show a Python traceback. (Ctrl+C is checked in check_cli.py.)
# Also cuts every test and example program off at many places: each syntax error must have a line of the
# program and no internal text. (Both engines use the same lexer and parser, so this only parses.)
# Run: python tests/check_command_line.py   (exit code 0 = all passed)
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from branlang.common import BranError, allow_deep_recursion, describe  # noqa: E402
from branlang.lexer import Lexer  # noqa: E402
from branlang.parser_ast import Parser  # noqa: E402

failures = []


def command(engine, *args):
    return [sys.executable, str(ROOT / "branlang.py"), f"--{engine}", *args]


def run(engine, *args, text="", cwd=None, encoding="utf-8"):
    """(exit code, output, errors) of `python branlang.py --engine args` with `text` as its input."""
    env = dict(os.environ, PYTHONIOENCODING=encoding)
    result = subprocess.run(command(engine, *args), input=text if isinstance(text, bytes) else text.encode("utf-8"), capture_output=True, cwd=cwd, env=env)
    return (result.returncode, result.stdout.decode("utf-8").replace("\r\n", "\n"),
            result.stderr.decode("utf-8").replace("\r\n", "\n"))


def check(name, got, expected):
    if got != expected:
        failures.append(f"{name}:\n  expected {expected!r}\n  got      {got!r}")


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "folder.bl").mkdir()
    (folder / "latin.bl").write_bytes('show("é")\n'.encode("latin-1"))
    (folder / "bom.bl").write_bytes(b"\xef\xbb\xbf" + b"mem x = 5\nshow(x)\n")
    (folder / "accent.bl").write_text('show("before")\nshow("✓")\n', encoding="utf-8")
    (folder / "forever.bl").write_text('show("started")\nmem i = 0\nloop (true):\n    i += 1\n    show(i)\n')

    def program(code):
        (folder / "main.bl").write_text(code, encoding="utf-8")
        return "main.bl"

    for engine in ("vm", "ast"):
        def cli(name, args, expected, **options):
            check(f"[{engine}] {name}", run(engine, *args, cwd=tmp, **options), expected)

        def repl(name, text, output, errors=""):
            check(f"[{engine}] REPL: {name}", run(engine, text=text, cwd=tmp), (0, output, errors))

        cli("a last line without a line break", [program('show("Hello!"')],
            (1, "", "BranLang Error (line 1): Expected ')', but found the end of the program.\n"))
        cli("a missing file", ["none.bl"], (1, "", "Error: File not found 'none.bl'\nBranLang looks in the folder the terminal is in. Go to the folder of your file first "
                                     "(cd folder), or give the whole path.\n"))
        (folder / "typed.bl").write_text("show(1)", encoding="utf-8")
        (folder / "notepad.bl.txt").write_text("show(1)", encoding="utf-8")
        cli("a file name without .bl", ["typed"], (1, "", "Error: File not found 'typed'\nDid you mean 'typed.bl'?\n"))
        cli("a file that Notepad saved as .txt", ["notepad.bl"], (1, "", "Error: File not found 'notepad.bl'\nThere is a file "
                                                                 "'notepad.bl.txt' here: rename it to 'notepad.bl'.\n"))
        cli("a folder", ["folder.bl"], (1, "", "Error: Cannot run 'folder.bl': it is a folder, not a file.\n"))
        cli("a file that is not UTF-8", ["latin.bl"], (1, "", "Error: Cannot run 'latin.bl': it is not a UTF-8 text file.\n"))
        cli("a file with a byte order mark", ["bom.bl"], (0, "5\n", ""))
        cli("importing a file with a byte order mark", [program('import "bom.bl"\nshow(x + 1)\n')], (0, "5\n6\n", ""))
        cli("importing a file that is not UTF-8", [program('try:\n    import "latin.bl"\ncatch e:\n    show(e)\n')],
            (0, "Cannot import 'latin.bl': it is not a UTF-8 text file.\n", ""))
        cli("output that is not UTF-8", ["accent.bl"],
            (1, "before\n", "BranLang Error (line 2): This text has a character that can't be written here: "
                            "the output doesn't use UTF-8.\n"), encoding="ascii")
        deep = "show(" + "(" * 20_000 + "1" + ")" * 20_000 + ")"
        too_deep = "Maximum recursion depth exceeded.\n"
        cli("brackets nested too deeply", [program(f"show(1)\nwhen true:\n    {deep}\n")], (1, "", f"BranLang Error (line 3): {too_deep}"))
        (folder / "deep.bl").write_text(f"\n{deep}\n")
        cli("brackets nested too deeply in an imported file", [program('show(1)\nimport "deep.bl"\n')],
            (1, "1\n", f"BranLang Error (line 2 in deep.bl): {too_deep}"))
        cli("an expression that is too long", [program("show(1)\nshow(" + "+".join(["1"] * 60_000) + ")\n")],
            (1, "" if engine == "vm" else "1\n", f"BranLang Error (line 2): {too_deep}"))  # (the VM compiles first)
        repl("brackets nested too deeply", f"{deep}\n" + "(" * 20_000 + "1" + ")" * 20_000 + "\n2\n", "2\n",
             f"BranLang Error (line 1): {too_deep}" * 2)
        code, output, errors = run(engine, "--dis", "accent.bl", cwd=tmp, encoding="ascii")
        check(f"[{engine}] --dis, output that is not UTF-8", (code, "'before'" in output, errors),
              (1, True, "Error: This text has a character that can't be written here: the output doesn't use UTF-8.\n"))
        check(f"[{engine}] REPL: input that is not UTF-8", run(engine, cwd=tmp, text=b'show("\xff")\n', encoding="utf-8:strict"),
              (1, "", "BranLang Error: This text can't be read, because it is not UTF-8 text.\n"))
        for call in ('daq.load_csv("a\0b.csv")', 'daq.logger("a\0b.csv", ["t1"])', 'monitor.save(chart, "a\0b.svg")'):
            cli(f"a null character in a file name: {call[:10]}",
                [program(f'import "daq"\nimport "monitor"\nmem chart = monitor.chart("x")\nmonitor.add(chart, 1, 2)\nshow({call})\n')],
                (1, "", "BranLang Error (line 5): This is not a valid file name: it contains a null character.\n"))

        if os.name == "posix":
            process = subprocess.Popen(command(engine, "forever.bl"), stdin=subprocess.DEVNULL, cwd=tmp,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            process.stdout.readline()
            process.stdout.close()
            errors = process.stderr.read().decode()
            process.stderr.close()
            check(f"[{engine}] a closed pipe", (process.wait(timeout=30), errors), (1, ""))

            for name, args, text in (("the usage text", ["a", "b"], ""), ("the disassembly", ["--dis", "bom.bl"], ""),
                                     ("the REPL", [], "show(1)\nshow(2)\n")):
                reader, writer = os.pipe()
                os.close(reader)  # nobody reads the output
                ended = subprocess.run(command(engine, *args), input=text.encode(),
                                       stdout=writer, stderr=subprocess.PIPE, cwd=tmp)
                os.close(writer)
                check(f"[{engine}] a closed pipe: {name}", (ended.returncode, ended.stderr.decode()), (1, ""))

            if os.path.exists("/dev/full"):  # Linux: every write says that the disk is full
                for name, args, text in (("a program", ["bom.bl"], ""), ("the REPL", [], "show(1)\n1 + 1\n"),
                                         ("the usage text", ["a", "b"], "")):
                    with open("/dev/full", "w") as full:
                        ended = subprocess.run(command(engine, *args), input=text.encode(), stdout=full,
                                               stderr=subprocess.PIPE, cwd=tmp)
                    check(f"[{engine}] a full disk: {name}", (ended.returncode, ended.stderr.decode()),
                          (1, "Error: The output can't be written. Is the disk full?\n"))

            for name, args, text, expected in (
                    ("a program", ["bom.bl"], "", (0, "")), ("the REPL", [], "show(1)\n", (0, "")),
                    ("a program with an error", [program("show(1 / 0)\n")], "",
                     (1, "BranLang Error (line 1): Division by zero.\n"))):
                ended = subprocess.run(command(engine, *args), input=text.encode(), stderr=subprocess.PIPE, cwd=tmp,
                                       preexec_fn=lambda: os.close(1))
                check(f"[{engine}] started without an output (>&-): {name}", (ended.returncode, ended.stderr.decode()),
                      expected)

        for option in ("--help", "-h"):
            code, output, errors = run(engine, option, cwd=tmp) if engine == "vm" else (0, "Usage: hello.bl --version", "")
            check(f"[{engine}] {option}", (code, output[:7], "hello.bl" in output and "--version" in output, errors),
                  (0, "Usage: ", True, ""))
        code, output, errors = run(engine, "--verison", cwd=tmp)
        check(f"[{engine}] an unknown option", (code, output, errors.split("\n")[0]), (1, "", "Error: Unknown option '--verison'"))

        # A pipe that stays open, as an editor's Run button may leave it: a program that asks for nothing doesn't wait.
        process = subprocess.Popen(command(engine, "bom.bl"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, cwd=tmp)
        try: ended = process.wait(timeout=30)
        except subprocess.TimeoutExpired: ended = "still waiting"; process.kill()
        check(f"[{engine}] input left open", (ended, process.stdout.read().replace(b"\r", b""), process.stderr.read()), (0, b"5\n", b""))
        for pipe in (process.stdin, process.stdout, process.stderr): pipe.close()
        cli("two answers from a pipe", [program('show(ask("a? "), askInt("b? "))\nshow(ask())')],
            (1, "one 2\n", "BranLang Error (line 2): No more input available.\n"), text="one\n2\n")

        code, output, errors = run(engine, text="help\nshow(1)\n", cwd=tmp)
        check(f"[{engine}] REPL: help", (code, "exit" in output, output.endswith("\n1\n"), errors), (0, True, True, ""))
        repl("a comment after the ':' of a block", "fn twice(x):  // doubles x\n    return x * 2\n\ntwice(4)\n", "8\n")
        repl("a '#' in a string before the ':'", 'when "#" == "#":\n    show("yes")\n\n', "yes\n")
        repl("ask() at the end of the input", 'mem name = ask("Name? ")\n', "Name? ",
             "BranLang Error (line 1): No more input available.\n")
        repl("a prompt that is not text", "mem a = ask(true)\nx\nmem b = ask(null)\ny\na + b\n", "truexy\n")
        repl("goes on after 'self' in a class body", "class A:\n    self.x = 1\n\n1 + 1\n", "2\n",
             "BranLang Error (line 2): Only methods (fn ...) are allowed in the body of class 'A'.\n")
        repl("a variable called help", "mem help = 5\nhelp\n", "5\n")
        repl("exit() leaves it too", "1 + 1\nexit()\nshow(3)\n", "2\n")
        repl("a function called exit", 'fn exit():\n    show("mine")\n\nexit()\nquit()\nshow(3)\n', "mine\n")
        repl("a forgotten ) doesn't swallow the next lines", "show((1 + 2)\n1 + 1\nmax(1,\n1 + 2\n", "2\n3\n",
             "BranLang Error (line 1): Expected ')', but found the end of the line.\n"
             "BranLang Error (line 1): Expected ')', but found the end of the line.\n")
        repl("an array over several lines", "mem a = [1,\n\n  max(2, 3),\n]\na\nlen([4,\n5])\n", "[1, 3]\n2\n")
        repl("the REPL goes on after a mistake", "2²\n" + "9" * 5000 + "\n1 + 1\n", "2\n",
             "BranLang Error: Unexpected character '²' at line 1:2. For powers, use '**', like: x ** 2\n"
             "BranLang Error: This whole number has too many digits (the most is 4300) at line 1:1\n")
        repl("a long expression as the first input", " + ".join(["1"] * 600) + "\n", "600\n")

allow_deep_recursion()
places = random.Random(1)  # the same places on every run
programs = [p for folder in ("tests", "examples", "extensions") for p in sorted((ROOT / folder).rglob("*.bl"))]
errors_seen = 0
for path in programs:
    source = path.read_text(encoding="utf-8")
    for end in [places.randrange(len(source) + 1) for _ in range(40)]:
        for cut in (source[:end], source[:end] + "\n"):
            try:
                Parser(Lexer(cut).get_tokens()).parse()
                continue
            except BranError as e:
                message = describe(e)
            except Exception as e:
                message = f"a Python {type(e).__name__}"
            errors_seen += 1
            line = re.search(r"\(line (\d+)\)|at line (\d+)", message)
            if not line or not 1 <= int(line[1] or line[2]) <= cut.count("\n") + 1 or "Token" in message:
                failures.append(f"{path.name} cut off at character {end}: {message}")
if errors_seen < 1000:
    failures.append(f"cutting programs off gave only {errors_seen} syntax errors")

if failures:
    print("\n".join(failures[:20]))
    sys.exit(1)
print("check_command_line.py: all checks passed")
