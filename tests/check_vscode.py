# tests/check_vscode.py - keeps the VS Code extension (editors/vscode/) correct and in step with the language.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_vscode.py
#
# It fails when:
#   (a) a JSON file of the extension is invalid, or package.json does not match the grammar, the files
#       it names, or VERSION in branlang/version.py;
#   (b) the grammar, package.json or a README's install command differs from what tools/gen_vscode_grammar.py writes now
#       (fix: python tools/gen_vscode_grammar.py);
#   (c) a regular expression in the grammar or language-configuration.json does not compile, or uses an
#       Oniguruma-only feature (the grammar keeps to what Oniguruma and Python's re both understand);
#   (d) a lexer keyword, built-in function or module name is not highlighted, or sample lines are not
#       highlighted as expected by the small TextMate tokenizer below (a simplified version of what VS Code does);
#   (e) a snippet body, with its placeholders replaced by their sample values, does not get through
#       BranLang's real lexer and parser.
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import gen_vscode_grammar  # noqa: E402
from branlang.common import BranError  # noqa: E402
from branlang.lexer import KEYWORDS, Lexer  # noqa: E402
from branlang.parser_ast import Parser  # noqa: E402
from branlang.version import VERSION  # noqa: E402

VSCODE = ROOT / "editors" / "vscode"
FAILURES = []


def fail(message):
    FAILURES.append(message)


def load_json(relative):
    path = VSCODE / relative
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        fail(f"editors/vscode/{relative} is not valid JSON ({type(e).__name__}: {e})")
        return None


# --- (c) regular expressions -------------------------------------------------------------------------

# Features Python's re and Oniguruma treat differently, or only one of them has.
ONIGURUMA_ONLY = [(r"\\[GhHK]", "an Oniguruma-only escape"), (r"(?<!\\)[*+?}]\+", "a possessive quantifier"),
                  (r"\(\?~", "an absent operator"), (r"\\[pP]\{", "a Unicode property"), (r"\(\?[imx-]+\)", "inline flags")]

_compiled = {}


def compile_regex(source, where):
    if source in _compiled:
        return _compiled[source]
    for pattern, what in ONIGURUMA_ONLY:
        if re.search(pattern, source):
            fail(f"{where}: the regex {source!r} uses {what}; keep to the subset Oniguruma and Python share")
    try:
        _compiled[source] = re.compile(source)
    except re.error as e:
        fail(f"{where}: the regex {source!r} does not compile ({e})")
        _compiled[source] = None
    return _compiled[source]


def grammar_regexes(node, where="grammar"):
    """Every (where, regex) in the grammar: match, begin and end."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("match", "begin", "end") and isinstance(value, str):
                yield f"{where}.{key}", value
            else:
                yield from grammar_regexes(value, f"{where}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from grammar_regexes(value, f"{where}[{i}]")


# --- (d) a small TextMate tokenizer ------------------------------------------------------------------

class Tokenizer:
    """Enough of TextMate's rules for this grammar: match, begin/end (also over several lines), name,
    contentName, captures/beginCaptures/endCaptures, and include of #repository entries and $self.
    tokenize(text) gives, for each line, the list of scopes of each character."""

    def __init__(self, grammar):
        self.grammar, self.repository = grammar, grammar.get("repository", {})

    def leaves(self, rule, seen=None):
        """The match and begin rules a rule's patterns stand for, includes expanded, in order."""
        seen = set() if seen is None else seen
        out = []
        for pattern in rule.get("patterns", []):
            include = pattern.get("include")
            if include is None:
                out.append(pattern)
            elif include in seen:
                continue
            elif include == "$self":
                out += self.leaves(self.grammar, seen | {include})
            elif include.startswith("#"):
                target = self.repository.get(include[1:])
                if target is None:
                    fail(f"grammar: include {include} names no repository entry")
                    continue
                if "match" in target or "begin" in target:
                    out.append(target)
                else:
                    out += self.leaves(target, seen | {include})
            else:
                fail(f"grammar: include {include!r} is not supported by this check")
        return out

    @staticmethod
    def paint(scopes, match, base, name, captures):
        for i in range(match.start(), match.end()):
            scopes[i] = base + ([name] if name else [])
        for group, capture in sorted(captures.items(), key=lambda item: int(item[0])):
            group = int(group)
            if match.group(group) is None or "name" not in capture:
                continue
            for i in range(match.start(group), match.end(group)):
                scopes[i] = scopes[i] + capture["name"].split()

    def tokenize(self, text):
        root = [self.grammar["scopeName"]]
        stack = [(self.grammar, None, root, root)]  # (rule, end regex, outer scopes, content scopes)
        lines = []
        for line in text.split("\n"):
            scopes, pos = [None] * len(line), 0
            while pos < len(line):
                rule, end, outer, content = stack[-1]
                best = None
                if end is not None:
                    m = end.search(line, pos)
                    if m:
                        best = (m.start(), "end", m)
                for leaf in self.leaves(rule):
                    regex = compile_regex(leaf.get("match") or leaf["begin"], "grammar")
                    m = regex.search(line, pos) if regex else None
                    if m and (best is None or m.start() < best[0]):
                        best = (m.start(), leaf, m)
                if best is None:
                    for i in range(pos, len(line)):
                        scopes[i] = content
                    break
                start, leaf, m = best
                for i in range(pos, start):
                    scopes[i] = content
                if leaf == "end":
                    self.paint(scopes, m, outer, None, rule.get("endCaptures", rule.get("captures", {})))
                    stack.pop()
                elif "match" in leaf:
                    self.paint(scopes, m, content, leaf.get("name"), leaf.get("captures", {}))
                else:
                    new_outer = content + leaf.get("name", "").split()
                    self.paint(scopes, m, new_outer, None, leaf.get("beginCaptures", leaf.get("captures", {})))
                    end_regex = compile_regex(leaf["end"], "grammar")
                    stack.append((leaf, end_regex, new_outer, new_outer + leaf.get("contentName", "").split()))
                if m.end() > pos:
                    pos = m.end()
                else:  # an empty match must not stop the scan
                    scopes[pos] = scopes[pos] or content
                    pos += 1
            lines.append(scopes)
        return lines


def expect(tokenizer, line, fragment, scope, occurrence=0, absent=False):
    """Every character of `fragment` has (or, with absent=True, does not have) a scope starting with `scope`."""
    start = -1
    for _ in range(occurrence + 1):
        start = line.index(fragment, start + 1)
    painted = tokenizer.tokenize(line)[0]
    for i in range(start, start + len(fragment)):
        has = any(s == scope or s.startswith(scope + ".") for s in painted[i] or [])
        if has == absent:
            fail(f"highlighting: in {line!r}, {fragment!r} {'should not' if absent else 'should'} have scope "
                 f"{scope} (character {line[i]!r} has {painted[i]})")
            return


SAMPLES = [
    # (line, fragment, scope, occurrence, absent)
    ("mem total = 1_000 + 2.5e-3 // note", "mem", "storage.type", 0, False),
    ("mem total = 1_000 + 2.5e-3 // note", "1_000", "constant.numeric", 0, False),
    ("mem total = 1_000 + 2.5e-3 // note", "2.5e-3", "constant.numeric", 0, False),
    ("mem total = 1_000 + 2.5e-3 // note", "// note", "comment.line", 0, False),
    ("mem total = 1_000 + 2.5e-3 // note", "=", "keyword.operator.assignment", 0, False),
    ("mem total = 1_000 + 2.5e-3 // note", "+", "keyword.operator.arithmetic", 0, False),
    ("mem tiny = .5 + 6.02E23", ".5", "constant.numeric", 0, False),
    ("mem tiny = .5 + 6.02E23", "6.02E23", "constant.numeric", 0, False),
    ("mem name2 = 3", "2", "constant.numeric", 0, True),
    ("# a hash comment", "# a hash comment", "comment.line", 0, False),
    ('mem s = "# not a comment"', "# not", "comment", 0, True),
    ('mem s = "# not a comment"', "# not", "string.quoted.double", 0, False),
    ("plot.show()", "plot", "support.class.module", 0, False),
    ("plot.show()", "show", "entity.name.function.member", 0, False),
    ("plot.show()", "show", "support.function.builtin", 0, True),
    ("tank.level", "level", "variable.other.property", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "show", "support.function.builtin", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "Total", "string.quoted.double", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "{", "punctuation.definition.template-expression.begin", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "price * count", "meta.interpolation", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "*", "keyword.operator.arithmetic", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "\\{", "constant.character.escape", 0, False),
    ('show("Total: {price * count} \\{x\\} \\q")', "x", "meta.interpolation", 0, True),
    ('show("Total: {price * count} \\{x\\} \\q")', "\\q", "invalid.illegal", 0, False),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', "1", "constant.numeric", 0, False),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', " and ", "meta.interpolation", 0, True),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', " and ", "string.quoted.double", 0, False),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', "len", "support.function.builtin", 0, False),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', " end", "meta.interpolation", 0, True),
    ('show("{ {"a": 1}.a } and {len("x}")} end")', " end", "string.quoted.double", 0, False),
    ("fn area(radius):", "area", "entity.name.function", 0, False),
    ("fn area(radius):", ":", "punctuation.separator.colon", 0, False),
    ("    static fn make():", "static", "storage.modifier", 0, False),
    ("    static fn make():", "make", "entity.name.function", 0, False),
    ("class Dog(Animal):", "class", "storage.type", 0, False),
    ("class Dog(Animal):", "Dog", "entity.name.type.class", 0, False),
    ("class Dog(Animal):", "Animal", "entity.other.inherited-class", 0, False),
    ('mem rex = new Dog("Rex")', "new", "keyword.other.new", 0, False),
    ('mem rex = new Dog("Rex")', "Dog", "entity.name.type.class", 0, False),
    ('> "short form", 1 + 1', ">", "keyword.other.show", 0, False),
    ("when x > 3:", ">", "keyword.operator.comparison", 0, False),
    ("when x > 3:", "when", "keyword.control.conditional", 0, False),
    ("otherwise when (temperature > 5):", "otherwise", "keyword.control.conditional", 0, False),
    ('import "math"', "import", "keyword.control.import", 0, False),
    ('import "math"', "math", "support.class.module", 0, False),
    ('import "sensor"', "sensor", "support.class.module", 0, False),
    ('import "my_utils.bl"', "my_utils.bl", "entity.name.namespace", 0, False),
    ('import "my_utils.bl"', "my_utils.bl", "support.class.module", 0, True),
    ("when not done && x != 2:", "not", "keyword.operator.logical", 0, False),
    ("when not done && x != 2:", "&&", "keyword.operator.logical", 0, False),
    ("when not done && x != 2:", "!=", "keyword.operator.comparison", 0, False),
    ("loop (n < 10):", "loop", "keyword.control.loop", 0, False),
    ("loop (n < 10):", "loop", "entity.name.function.call", 0, True),
    ("for i from 1 to 10 step 2:", "step", "keyword.control.loop", 0, False),
    ("for item in items:", "in", "keyword.control.loop", 0, False),
    ('yeet "oops"', "yeet", "keyword.control.trycatch", 0, False),
    ("catch e:", "catch", "keyword.control.trycatch", 0, False),
    ("x **= 2", "**=", "keyword.operator.assignment.compound", 0, False),
    ("mem f = fn(x) => x * 2", "fn", "storage.type", 0, False),
    ("mem f = fn(x) => x * 2", "=>", "storage.type.function.arrow", 0, False),
    ("mem v = a ?? b", "??", "keyword.operator.null-coalescing", 0, False),
    ("mem v = area(2)", "area", "entity.name.function.call", 0, False),
    ("self.level = super.init(1)", "self", "variable.language", 0, False),
    ("show(true, false, null)", "true", "constant.language.boolean", 0, False),
    ("show(true, false, null)", "null", "constant.language.null", 0, False),
    ("mem total = 3 # warm", "# warm", "comment.line", 0, False),
]

MULTILINE = 'mem text = "first line\n{1 + 2} second" + "x"\nmem after = 1'


def check_highlighting(grammar):
    tokenizer = Tokenizer(grammar)
    for line, fragment, scope, occurrence, absent in SAMPLES:
        expect(tokenizer, line, fragment, scope, occurrence, absent)

    # A string may run over several lines; the next line starts outside it again.
    painted = tokenizer.tokenize(MULTILINE)
    lines = MULTILINE.split("\n")
    if not any(s.startswith("meta.interpolation") for s in painted[1][lines[1].index("1")]):
        fail("highlighting: an interpolation on the second line of a string is not highlighted")
    if not any(s.startswith("storage.type") for s in painted[2][0]):
        fail("highlighting: the line after a multi-line string is still inside the string")

    def first_scopes(line):
        return [s for s in tokenizer.tokenize(line)[0][0] or [] if s != grammar["scopeName"]]

    # Every reserved word of the lexer, the generated categories and the grammar agree.
    grouped = {w for _, words in gen_vscode_grammar.keyword_groups() for w in words}
    if grouped != set(KEYWORDS):
        fail(f"keywords: lexer and gen_vscode_grammar disagree: {sorted(grouped ^ set(KEYWORDS))}")
    for word in KEYWORDS:
        scopes = first_scopes(word)
        if not scopes or any(s.startswith(("entity.name.function.call", "variable.other")) for s in scopes):
            fail(f"keywords: the lexer keyword {word!r} is not highlighted as a keyword (scopes {scopes})")
    for name in gen_vscode_grammar.builtin_names():
        if "support.function.builtin.branlang" not in first_scopes(f"{name}(x)"):
            fail(f"built-ins: {name}() is not highlighted as a built-in function")
    for name in gen_vscode_grammar.module_names():
        if "support.class.module.branlang" not in first_scopes(f"{name}.member"):
            fail(f"modules: {name}.member does not highlight {name} as a module")
        painted = tokenizer.tokenize(f'import "{name}"')[0]
        if "support.class.module.branlang" not in (painted[len('import "')] or []):
            fail(f'modules: import "{name}" does not highlight {name} as a module')


# --- (e) snippets ------------------------------------------------------------------------------------

def expand_snippet(body):
    """The text a snippet inserts if every placeholder keeps its sample value: ${1:value} -> value,
    ${1|a,b|} -> a, $1 and ${1} -> nothing, \\$ \\} \\\\ -> $ } \\. Tabs become four spaces."""
    def parse(i, closing):
        out = []
        while i < len(body):
            c = body[i]
            if c == "\\" and i + 1 < len(body) and body[i + 1] in "$}\\":
                out.append(body[i + 1]); i += 2
            elif closing and c == "}":
                return "".join(out), i + 1
            elif c == "$":
                m = re.compile(r"\$(\d+)|\$\{(\d+)\}|\$\{(\d+)\|([^|]*)\|\}|\$\{(\d+):").match(body, i)
                if m is None:
                    raise ValueError(f"unsupported snippet syntax at {body[i:i + 12]!r}")
                if m.group(4) is not None:
                    out.append(m.group(4).split(",")[0])
                    i = m.end()
                elif m.group(5) is not None:
                    text, i = parse(m.end(), True)
                    out.append(text)
                else:
                    i = m.end()
            else:
                out.append(c); i += 1
        if closing:
            raise ValueError("a ${...} placeholder is not closed")
        return "".join(out), i
    text, _ = parse(0, False)
    # The lexer counts only spaces as indentation. package.json sets editor.insertSpaces (with tabSize 4 and
    # detectIndentation off) for BranLang files, so VS Code turns each snippet \t into four spaces too, and
    # this replacement is what the editor inserts. check_package makes sure those settings stay.
    return text.replace("\t", "    ")


def check_snippets(snippets):
    prefixes = {}
    for title, snippet in snippets.items():
        for key in ("prefix", "body", "description"):
            if key not in snippet:
                fail(f"snippet {title!r}: missing {key!r}")
        body = snippet.get("body", [])
        body = "\n".join(body) if isinstance(body, list) else body
        prefix = snippet.get("prefix")
        if prefix in prefixes:
            fail(f"snippets {prefixes[prefix]!r} and {title!r} have the same prefix {prefix!r}")
        prefixes[prefix] = title
        try:
            source = expand_snippet(body)
        except ValueError as e:
            fail(f"snippet {title!r}: {e}")
            continue
        try:
            Parser(Lexer(source + "\n").get_tokens()).parse()
        except BranError as e:
            fail(f"snippet {title!r} is not valid BranLang: {e}\n--- expanded body ---\n{source}")


# --- (a) package.json and language-configuration.json -------------------------------------------------

def check_package(package, grammar):
    if package.get("version") != VERSION:
        fail(f"package.json: version {package.get('version')!r} is not VERSION {VERSION!r} from branlang/version.py")
    if "vscode" not in package.get("engines", {}):
        fail("package.json: engines.vscode is missing")
    contributes = package.get("contributes", {})
    languages = [lang for lang in contributes.get("languages", []) if lang.get("id") == "branlang"]
    if not languages or ".bl" not in languages[0].get("extensions", []):
        fail('package.json: no language "branlang" with the file extension .bl')
    entries = languages[:1] and [languages[0].get("configuration")]
    entries += [g.get("path") for g in contributes.get("grammars", [])]
    entries += [s.get("path") for s in contributes.get("snippets", [])]
    for path in entries:
        if not path or not (VSCODE / path).is_file():
            fail(f"package.json: {path!r} does not name a file in editors/vscode/")
    grammars = contributes.get("grammars", [])
    if not grammars or grammars[0].get("scopeName") != grammar.get("scopeName"):
        fail("package.json: the grammar's scopeName does not match syntaxes/branlang.tmLanguage.json")
    defaults = package.get("contributes", {}).get("configurationDefaults", {}).get("[branlang]", {})
    wanted = {"editor.insertSpaces": True, "editor.tabSize": 4, "editor.detectIndentation": False}
    for key, value in wanted.items():
        if defaults.get(key) != value:
            fail(f'package.json: contributes.configurationDefaults["[branlang]"]["{key}"] must be {json.dumps(value)} '
                 "(the lexer only accepts spaces for indentation, and snippets indent with \\t)")
    if "dependencies" in package or "scripts" in package:
        fail("package.json: the extension must need no npm dependencies and no build step")


INDENT_SAMPLES = [  # (line, whether Enter after it should indent)
    ("when x > 0:", True), ("fn area(r):  # the area", True), ("otherwise:", True), ("class Dog(Animal):", True),
    ("mem motor = {", True), ('show("a:")', False), ("show(x) # note:", False), ("# heading:", False),
    ("mem x = 1", False), ('when name == "a:b":', True), ("mem s = \"x // y:\"", False),
    ("mem xs = [", True), ("mem total = max(", False),  # only { and [ can continue on the next line
]

OUTDENT_SAMPLES = [  # (line, whether Enter after it should go back a level)
    ("    return x", True), ("    break", True), ("    continue", True), ('    throw "bad"', True), ('    yeet "bad"', True),
    ("    return max(", False), ("    return {", False), ("    return [", False), ("    returned = 1", False),
]


def check_language_configuration(config):
    if config.get("comments", {}).get("lineComment") not in ("//", "#"):
        fail("language-configuration.json: lineComment must be // or #")
    rules = config.get("indentationRules", {})
    for key in ("increaseIndentPattern", "decreaseIndentPattern"):
        if key not in rules:
            fail(f"language-configuration.json: indentationRules.{key} is missing")
    increase = compile_regex(rules.get("increaseIndentPattern", ""), "language-configuration.json")
    decrease = compile_regex(rules.get("decreaseIndentPattern", ""), "language-configuration.json")
    on_enter = [compile_regex(rule["beforeText"], "language-configuration.json onEnterRules")
                for rule in config.get("onEnterRules", [])]
    colon_rule = on_enter[0] if on_enter else None
    if increase is not None:
        for line, indents in INDENT_SAMPLES:
            if bool(increase.search(line)) != indents:
                fail(f"language-configuration.json: increaseIndentPattern {'misses' if indents else 'matches'} {line!r}")
            if colon_rule is not None and line.rstrip().split("#")[0].rstrip().endswith(":") and indents:
                if not colon_rule.search(line):
                    fail(f"language-configuration.json: the first onEnterRule does not indent after {line!r}")
    outdent = on_enter[1] if len(on_enter) > 1 else None
    if outdent is None:
        fail("language-configuration.json: the second onEnterRule (outdent after return, break, ...) is missing")
    else:
        for line, outdents in OUTDENT_SAMPLES:
            if bool(outdent.search(line)) != outdents:
                fail(f"language-configuration.json: the outdent onEnterRule {'misses' if outdents else 'matches'} {line!r}")
    if decrease is not None and not decrease.search("    }"):
        fail("language-configuration.json: decreaseIndentPattern does not match a closing brace")
    if config.get("wordPattern"):
        compile_regex(config["wordPattern"], "language-configuration.json wordPattern")


def main():
    grammar = load_json("syntaxes/branlang.tmLanguage.json")
    package = load_json("package.json")
    config = load_json("language-configuration.json")
    snippets = load_json("snippets/branlang.json")
    if None in (grammar, package, config, snippets):
        print("\n".join(FAILURES))
        return 1
    if gen_vscode_grammar.main(["--check"]) != 0:
        fail("editors/vscode/ is out of date: run python tools/gen_vscode_grammar.py")
    for where, regex in grammar_regexes(grammar):
        compile_regex(regex, where)
    check_package(package, grammar)
    check_language_configuration(config)
    check_highlighting(grammar)
    check_snippets(snippets)
    if FAILURES:
        print("\n".join(FAILURES))
        return 1
    print(f"VS Code extension OK: {len(SAMPLES)} highlighting samples, {len(KEYWORDS)} keywords, "
          f"{len(snippets)} snippets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
