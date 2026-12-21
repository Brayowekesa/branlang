# tests/check_ide_editor.py - the colours of BranLang code in the web IDE's editor (templates/index.html).
# Checks that the page uses BranLang's own editor mode with every keyword and built-in function, that sample
# lines are coloured as expected (// comments above all), that the mode reads every .bl file in tests/ and
# examples/ the way branlang/lexer.py does, and how far Enter indents.
# The colouring is JavaScript, so that part needs Node.js: without it the check is SKIPPED (on CI it fails).
# Run: python tests/check_ide_editor.py   (exit code 0 = all passed)
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["BRANLANG_SAFE_MODE"] = "1"

from branlang.app import app  # noqa: E402
from branlang.common import BranError  # noqa: E402
from branlang.lexer import KEYWORDS, Lexer, TokenType  # noqa: E402
from branlang.natives import make_builtins  # noqa: E402

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


# (line of code, [(text, colour), ...]): the coloured pieces, without spaces and plain punctuation.
SAMPLES = [
    ("// if this is 2 words, \"fine\"", [("// if this is 2 words, \"fine\"", "comment")]),
    ("# also a comment", [("# also a comment", "comment")]),
    ("mem x = 5 // five", [("mem", "keyword"), ("x", "variable"), ("=", "operator"), ("5", "number"),
                           ("// five", "comment")]),
    ("mem y = 6 / 2", [("mem", "keyword"), ("y", "variable"), ("=", "operator"), ("6", "number"),
                       ("/", "operator"), ("2", "number")]),
    ('show("http://x.org") # y', [("show", "keyword"), ('"http://x.org"', "string"), ("# y", "comment")]),
    (r'show("a \" // b")', [("show", "keyword"), (r'"a \" // b"', "string")]),
    ('show("{names["a"]} // {n}")', [("show", "keyword"), ('"{names["a"]} // {n}"', "string")]),
    ("fn area(r):", [("fn", "keyword"), ("area", "def"), ("r", "variable")]),
    ("plot.show(len(xs))", [("plot", "variable"), ("show", "property"), ("len", "builtin"), ("xs", "variable")]),
    ("when true && not null:", [("when", "keyword"), ("true", "atom"), ("&", "operator"), ("&", "operator"),
                                ("not", "keyword"), ("null", "atom")]),
    ("> 1_000 + 2.5e-6", [(">", "keyword"), ("1_000", "number"), ("+", "operator"), ("2.5e-6", "number")]),
    ('"two', [('"two', "string")]),
]
# (code, the indentation Enter gives after it), with 2 spaces per step.
INDENTS = [("fn f(x):", 2), ("fn f(x): // why", 2), ("  when x:", 4), ("  show(1)", 2), ("fn f(x):\n  show(x)\n", 2),
           ("  show(1)\n// note", 2), ("mem x = 1", 0)]

# The few parts of CodeMirror's StringStream that the mode uses.
HARNESS = r"""
class Stream {
  constructor(text) { this.string = text; this.pos = this.start = 0; }
  sol() { return this.pos === 0; }
  eol() { return this.pos >= this.string.length; }
  next() { if (!this.eol()) return this.string.charAt(this.pos++); }
  column() { return this.start; }
  indentation() { return this.string.match(/^\s*/)[0].length; }
  skipToEnd() { this.pos = this.string.length; }
  eatSpace() { const from = this.pos; while (/\s/.test(this.string.charAt(this.pos))) this.pos++; return this.pos > from; }
  match(pattern) {
    const rest = this.string.slice(this.pos);
    if (typeof pattern === 'string') { if (!rest.startsWith(pattern)) return false; this.pos += pattern.length; return true; }
    const found = rest.match(pattern);
    if (found) this.pos += found[0].length;
    return found;
  }
}
const mode = branlangMode(BRANLANG_WORDS, 2, 'pass');
const read = (code) => {
  let state = mode.startState();
  const pieces = [];
  for (const line of code.split('\n')) {
    const stream = new Stream(line);
    while (!stream.eol()) {
      state = mode.copyState(state);
      const goesOn = state.string !== null;
      stream.start = stream.pos;
      const colour = mode.token(stream, state);
      if (stream.pos === stream.start) throw new Error('the mode did not move on in: ' + line);
      if (colour) pieces.push([line.slice(stream.start, stream.pos), colour, goesOn]);
    }
  }
  return { pieces, indent: mode.indent(state) };
};
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(input.map(read)));
"""


def lexer_kinds(source):
    """The words, numbers and strings of a program as the lexer reads them."""
    keyword_types = set(KEYWORDS.values())
    kinds = []
    for token in Lexer(source).get_tokens():
        if token.type == TokenType.ID:
            kinds.append("name")
        elif token.type == TokenType.NUMBER:
            kinds.append("number")
        elif token.type in (TokenType.STRING, TokenType.TEMPLATE):
            kinds.append("string")
        elif token.type in keyword_types and token.value is None:
            kinds.append("keyword")
    return kinds


def mode_kinds(pieces):
    """The same, as the editor's mode reads them."""
    names = {"variable": "name", "property": "name", "def": "name", "builtin": "name", "atom": "keyword"}
    return [names.get(colour, colour) for text, colour, goes_on in pieces
            if colour not in ("operator", "comment") and not goes_on and text != ">"]


page = app.test_client().get("/").get_data(as_text=True)
script = re.search(r"// editor-mode:start\n(.*?)// editor-mode:end", page, re.S)
words = re.search(r"const BRANLANG_WORDS = (\{.*?\});", page)
check(script and words, "the page has no editor-mode:start ... editor-mode:end part with BRANLANG_WORDS")
check('mode: "branlang"' in page and "mode/python" not in page, "the editor does not use the branlang mode")
if script and words:
    listed = json.loads(words.group(1))
    check(set(listed["keywords"]) | set(listed["atoms"]) == set(KEYWORDS), "keywords differ from the lexer's")
    check(set(listed["builtins"]) == set(make_builtins(Exception, lambda f, a: None, lambda v: False)),
          "built-in functions differ from natives.py")

node = shutil.which("node")
if node is None and os.environ.get("CI"):
    failures.append("Node.js is needed on CI to check the colours")
programs = []
if node and script:
    for path in sorted(ROOT.glob("tests/*.bl")) + sorted(ROOT.glob("examples/*.bl")):
        source = path.read_text(encoding="utf-8")
        try:
            programs.append((path.name, source, lexer_kinds(source)))
        except BranError:
            pass  # a test of a lexer error
    codes = [code for code, _ in SAMPLES] + [code for code, _ in INDENTS] + [source for _, source, _ in programs]
    result = subprocess.run([node, "-e", script.group(1) + HARNESS], input=json.dumps(codes), capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    check(result.returncode == 0, f"the editor mode failed in Node.js:\n{result.stderr}")
    if result.returncode == 0:
        answers = json.loads(result.stdout)
        for (code, expected), answer in zip(SAMPLES, answers):
            got = [(text, colour) for text, colour, _ in answer["pieces"]]
            check(got == expected, f"{code!r} is coloured {got}, expected {expected}")
        answers = answers[len(SAMPLES):]
        for (code, expected), answer in zip(INDENTS, answers):
            check(answer["indent"] == expected, f"Enter after {code!r} indents {answer['indent']}, expected {expected}")
        for (name, _, expected), answer in zip(programs, answers[len(INDENTS):]):
            check(mode_kinds(answer["pieces"]) == expected, f"{name}: the editor reads it differently from the lexer")
        check(len(programs) > 50, f"only {len(programs)} programs were compared")

if failures:
    print(f"IDE editor check failed ({len(failures)} problems):")
    for failure in failures:
        print("  -", failure)
    sys.exit(1)
if node is None:
    print("check_ide_editor.py: SKIPPED (the colours need Node.js; the word lists were checked)")
else:
    print(f"IDE editor check passed ({len(SAMPLES)} samples, {len(programs)} programs compared with the lexer).")
