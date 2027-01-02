# tests/check_ide_editor.py - the colours of BranLang code in the web IDE's editor (templates/index.html).
# Checks that the page uses BranLang's own editor mode with every keyword and built-in function, that sample
# lines are coloured as expected (// comments above all), that the mode reads every .bl file in tests/ and
# examples/ the way branlang/lexer.py does, and how Enter indents.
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
    ("\"two\nlines\" # c", [('"two', "string"), ('lines"', "string"), ("# c", "comment")]),
    (r'show("{f("a\"}b")} c") # d', [("show", "keyword"), (r'"{f("a\"}b")} c"', "string"), ("# d", "comment")]),
    (r'show("\{") # d', [("show", "keyword"), (r'"\{"', "string"), ("# d", "comment")]),
    ("plot.\nshow", [("plot", "variable"), ("show", "keyword")]),
    ("plot . show", [("plot", "variable"), ("show", "property")]),
    (".5 + 1__2 + 1_", [(".5", "number"), ("+", "operator"), ("1", "number"), ("__2", "variable"), ("+", "operator"),
                        ("1", "number"), ("_", "variable")]),
    ("mem énergie = 1", [("mem", "keyword"), ("énergie", "variable"), ("=", "operator"), ("1", "number")]),
    ("returned", [("returned", "variable")]),
    ('"{f(\n"}")}" # d', [('"{f(', "string"), ('"}")}"', "string"), ("# d", "comment")]),
]
# (code, the text that follows the cursor, the indentation of the line Enter starts), with 2 spaces per step.
INDENTS = [("fn f(x):", "", 2), ("fn f(x): // why", "", 2), ("  when x:", "", 4), ("  show(1)", "", 2),
           ("fn f(x):\n  show(x)\n", "", 2), ("  show(1)\n// note", "", 2), ("mem x = 1", "", 0),
           # after return, break, continue and throw: one block out
           ("fn f(x):\n  return x", "", 0), ("fn f(x):\n  return x\n", "show(1)", 0), ("return", "", 0),
           ("fn f(x):\n  when x:\n    return x", "", 2), ("for i in a:\n    break // done", "", 0),
           ("fn f(x):\n  throw x", "", 0), ("fn f(x):\n  yeet x", "", 0), ("loop (x):\n  continue", "", 0),
           ("fn f(x):\n  when x:\n    when x:\n      show(1)\nshow(2)", "", 0),
           ("fn f(x):\n  returned = x", "", 2), ("fn f(x):\n  return x\nshow(f(1))", "", 0),
           ("fn f(x):\n  when x:\n    show(x)\n  show(1)", "", 2),
           # inside brackets that are still open, and their closing bracket
           ("mem o = {", "", 2), ('mem o = {\n  "a": 1,', "", 2), ('mem o = {\n  "a": 1', "}", 0),
           ("  mem a = f([", "", 4), ("  mem a = f([1,\n    2", "])", 2), ('mem o = {\n  "a": 1\n}', "", 0),
           ("fn f(x):\n  return {", "", 4), ("fn f(x):\n  return {\n  }", "", 0),
           # in a string that goes on: left to the editor (Pass)
           ('  mem s = "two', "", "pass")]
# (lines, cursor line, cursor column, the lines after Enter, or None: the editor's own Enter). The cursor must
# stay in front of the code, one line further down.
ENTERS = [(["fn f(r):", "  return r", "show(f(2))"], 2, 0, ["fn f(r):", "  return r", "", "show(f(2))"]),
          (["fn f(r):", "  show(r)", "show(f(2))"], 2, 0, ["fn f(r):", "  show(r)", "", "show(f(2))"]),
          (["when x:", "    show(1)"], 1, 0, ["when x:", "    ", "    show(1)"]),
          (["when x:", "    show(1)"], 1, 2, ["when x:", "    ", "    show(1)"]),
          (["when x:", "    show(1)"], 1, 4, ["when x:", "    ", "    show(1)"]),
          (["when x:", "    show(1)"], 1, 11, None), (["when x:", "    "], 1, 4, None), (["show(1) "], 0, 5, None)]
# The plain editor, used when CodeMirror can't be loaded: (text with | at both ends of the selection, or one | for
# the cursor, key, Shift, the text and selection after it, or None: the browser's own).
PLAIN_KEYS = [("fn f(x):|", "Enter", False, "fn f(x):\n  |"), ("  when x: // why|", "Enter", False, "  when x: // why\n    |"),
              ("  show(1)|", "Enter", False, "  show(1)\n  |"), ("a\n|b", "Enter", False, "a\n\n|b"),
              ("  a|xx|b", "Enter", False, "  a\n  |b"), ("a|", "Enter", True, None), ("a|", "x", False, None),
              ("|a", "Tab", False, "  |a"), ("a|", "Tab", False, "a |"), ("a\n  |b", "Tab", False, "a\n    |b"),
              ("    |b", "Tab", True, "  |b"), (" b|", "Tab", True, "b|"), ("b|", "Tab", True, "b|"),
              ("|", "Tab", True, "|"), ("  a\n|  b", "Tab", True, "  a\n|b"),
              ("x\na|a\n\n  b|b", "Tab", False, "x\n  a|a\n\n    b|b"), ("x\n  a|a\n\n  b|b", "Tab", True, "x\na|a\n\nb|b")]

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
  match(pattern, consume) {
    const rest = this.string.slice(this.pos);
    if (typeof pattern === 'string') { if (!rest.startsWith(pattern)) return false; this.pos += pattern.length; return true; }
    const found = rest.match(pattern);
    if (found && consume !== false) this.pos += found[0].length;
    return found;
  }
}
const mode = branlangMode(BRANLANG_WORDS, 2, 'pass');
const read = ([code, after]) => {
  let state = mode.startState();
  const pieces = [];
  for (const line of code.split('\n')) {
    const stream = new Stream(line);
    while (!stream.eol()) {
      const before = state, unchanged = JSON.stringify(before);
      state = mode.copyState(state);
      const goesOn = state.string !== null;
      stream.start = stream.pos;
      const colour = mode.token(stream, state);
      if (JSON.stringify(before) !== unchanged) throw new Error('copyState shares state in: ' + line);
      if (stream.pos === stream.start) throw new Error('the mode did not move on in: ' + line);
      if (colour) pieces.push([line.slice(stream.start, stream.pos), colour, goesOn]);
    }
  }
  return { pieces, indent: mode.indent(state, after) };
};
const enter = ([lines, line, ch], cursors = 1, selected = false) => {
  lines = lines.slice();
  const cursor = { line, ch };
  let moved = null;
  const result = branlangEnter('pass')({
    listSelections: () => Array(cursors).fill({ head: cursor, anchor: cursor }), somethingSelected: () => selected,
    setCursor: (to) => { moved = to; }, getLine: (n) => lines[n],
    replaceRange: (text, at) => lines.splice(at.line, 1, ...(lines[at.line].slice(0, at.ch) + text + lines[at.line].slice(at.ch)).split('\n')),
  });
  if (result === 'pass') return null;
  const code = lines[line + 1];
  if (!moved || moved.line !== line + 1 || code.slice(0, moved.ch).trim() || code[moved.ch] === ' ') return 'cursor ' + JSON.stringify(moved);
  return lines;
};
// Tab with the cursors at these columns: the texts typed there, or 'add' when lines are selected.
const tab = (columns, selected = false) => {
  let typed = null;
  branlangTab({
    somethingSelected: () => selected, indentSelection: (how) => { typed = how; }, getOption: () => 2,
    listSelections: () => columns.map((ch) => ({ head: { line: 0, ch } })), replaceSelections: (texts) => { typed = texts; },
  });
  return typed;
};
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify({ read: input.read.map(read), enter: input.enter.map((c) => enter(c)),
  tabs: [tab([0]), tab([3]), tab([4, 5]), tab([0], true)],
  others: [enter(input.enter[0], 2), enter(input.enter[0], 1, true)],
  plain: input.plain.map(([text, start, end, key, shift]) => {
    const edit = plainEditorKey(text, start, end, key, shift);
    return edit && [text.slice(0, edit.from) + edit.insert + text.slice(edit.to), edit.start, edit.end];
  }),
  electric: ['  }', ']', ' )', '}x', 'a}'].map((text) => mode.electricInput.test(text)) }));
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


def selection(marked):
    """"a|b|c" -> ("abc", 1, 2); "a|b" -> ("ab", 1, 1)."""
    start, end = marked.index("|"), marked.rindex("|")
    return marked.replace("|", ""), start, end - 1 if end > start else end


def page_with(key, autocomplete):
    """The page as it is with this API key (or None) and this AUTOCOMPLETE setting."""
    saved_key, saved_setting = os.environ.pop("GOOGLE_API_KEY", None), app.config["AUTOCOMPLETE"]
    if key: os.environ["GOOGLE_API_KEY"] = key
    app.config["AUTOCOMPLETE"] = autocomplete
    try:
        return app.test_client().get("/").get_data(as_text=True)
    finally:
        app.config["AUTOCOMPLETE"] = saved_setting
        os.environ.pop("GOOGLE_API_KEY", None)
        if saved_key is not None: os.environ["GOOGLE_API_KEY"] = saved_key


for key, autocomplete in (("not-a-real-key", True), ("not-a-real-key", False), (None, True), (None, False)):
    text, ai = page_with(key, autocomplete), bool(key and autocomplete)
    about = f"with {'an' if key else 'no'} API key and autocomplete {'on' if autocomplete else 'off'}"
    check(("const AI_COMPLETION = true;" in text) == ai, f"Tab asks the AI {about}: expected {ai}")
    check(("asks the AI" in text) == ai and ("</kbd> indents" in text) != ai, f"the hint under the editor {about}")
    check("not-a-real-key" not in text, "the page shows the API key")
page = app.test_client().get("/").get_data(as_text=True)
script = re.search(r"// editor-mode:start\n(.*?)// editor-mode:end", page, re.S)
words = re.search(r"const BRANLANG_WORDS = (\{.*?\});", page)
check(script and words, "the page has no editor-mode:start ... editor-mode:end part with BRANLANG_WORDS")
check("Enter: branlangEnter(CodeMirror.Pass)," in page and '"Shift-Tab": "indentLess"' in page, "the editor's keys")
check("if (hasCodeMirror) editor.setOption(" in page and "editor = plainEditor(" in page,
      "the page needs a plain editor for when CodeMirror can't be loaded")
check(page.count("CodeMirror.") == 4, "a new use of CodeMirror: check that the page still works without it")
check('mode: "branlang"' in page and "mode/python" not in page, "the editor does not use the branlang mode")
if script and words:
    listed = json.loads(words.group(1))
    check(set(listed["keywords"]) | set(listed["atoms"]) == set(KEYWORDS), "keywords differ from the lexer's")
    check(set(listed["builtins"]) == set(make_builtins(Exception, lambda f, a: None, lambda v: False)),
          "built-in functions differ from natives.py")

# A program that prints without end: the page keeps the last part of the output, in whole lines, and says so.
OUTPUT_HARNESS = """
const shown = () => outputElement.textContent, result = {};
const document = { createElement: () => ({}) };
const outputElement = { textContent: '', append(text) { this.textContent += text; },
                        prepend(note) { this.textContent = note.textContent + this.textContent; } };
%s
appendOutput('one\\n'); appendOutput('two\\n');
result.short = shown();
for (let i = 0; i < 100000; i++) appendOutput('line ' + i + '\\n');
drawOutput();
result.size = shown().length;
result.start = shown().split('\\n').slice(0, 2);
result.end = shown().slice(-12);
startOutput('again\\n'); drawOutput();
result.again = shown();
console.log(JSON.stringify(result));
"""
output_part = re.search(r"// output:start[^\n]*\n(.*?)// output:end", page, re.S)
check(output_part, "the page has no output:start ... output:end part")
node = shutil.which("node")
if node and output_part:
    result = subprocess.run([node, "-e", OUTPUT_HARNESS % output_part.group(1)], capture_output=True, text=True,
                            encoding="utf-8", timeout=60)
    got = json.loads(result.stdout) if result.returncode == 0 else result.stderr
    check(isinstance(got, dict) and got["short"] == "one\ntwo\n" and got["size"] < 151_000
          and got["start"][0] == "The program printed 1,088,898 characters. Only the last part is shown:"
          and re.fullmatch(r"line \d+", got["start"][1]) and got["end"] == "\nline 99999\n" and got["again"] == "again\n",
          f"a very long output on the page: {got}")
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
    codes = ([(code, "") for code, _ in SAMPLES] + [(code, after) for code, after, _ in INDENTS]
             + [(source, "") for _, source, _ in programs])
    result = subprocess.run([node, "-e", script.group(1) + HARNESS], input=json.dumps(
        {"read": codes, "enter": [case[:3] for case in ENTERS],
         "plain": [[*selection(text), key, shift] for text, key, shift, _ in PLAIN_KEYS]}), capture_output=True, text=True,
                            encoding="utf-8", timeout=60)
    check(result.returncode == 0, f"the editor mode failed in Node.js:\n{result.stderr}")
    if result.returncode == 0:
        everything = json.loads(result.stdout)
        answers = everything["read"]
        check(everything["tabs"] == [["  "], [" "], ["  ", " "], "add"], f"Tab without the AI types {everything['tabs']}")
        check(everything["others"] == [None, None], "Enter with several cursors or a selection is the editor's own")
        check(everything["electric"] == [True, True, True, False, False], "a closing bracket typed first on a line")
        for (lines, line, ch, expected), got in zip(ENTERS, everything["enter"]):
            check(got == expected, f"Enter in {lines} at line {line}, column {ch} gives {got}, expected {expected}")
        for (text, key, shift, expected), got in zip(PLAIN_KEYS, everything["plain"]):
            expected = expected if expected is None else list(selection(expected))
            check(got == expected, f"plain editor: {'Shift+' if shift else ''}{key} in {text!r} gives {got}, expected {expected}")
        for (code, expected), answer in zip(SAMPLES, answers):
            got = [(text, colour) for text, colour, _ in answer["pieces"]]
            check(got == expected, f"{code!r} is coloured {got}, expected {expected}")
        answers = answers[len(SAMPLES):]
        for (code, after, expected), answer in zip(INDENTS, answers):
            check(answer["indent"] == expected, f"Enter after {code!r}, before {after!r}, indents {answer['indent']}, expected {expected}")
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
