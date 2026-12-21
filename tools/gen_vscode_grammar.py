# tools/gen_vscode_grammar.py - keeps the VS Code extension (editors/vscode/) in step with the language.
#
#   python tools/gen_vscode_grammar.py           update the grammar, package.json and the READMEs
#   python tools/gen_vscode_grammar.py --check   exit 1 if any of them is out of date
#
# The grammar editors/vscode/syntaxes/branlang.tmLanguage.json is hand-written, except for four
# entries of its "repository", which this script fills in (anything you write there is replaced):
#   "keywords"             every reserved word, from KEYWORDS in lexer.py, grouped by kind (CATEGORIES below;
#                          a keyword that is in no group still gets highlighted, as keyword.other)
#   "builtin-functions"    the built-in functions, from natives.make_builtins
#   "module-access"        `name.` for the stdlib modules (stdlib.MODULE_NAMES) and the bundled extensions
#   "import-module-names"  the same names inside import "name"
# It also sets "version" in editors/vscode/package.json, and the version in the install commands
# (branlang-X.Y.Z) of editors/vscode/README.md and of the "## Editor support" section of README.md (only
# there), and the "**Version X.Y.Z**" line at the top of README.md (the PyPI page), to VERSION from
# branlang/version.py. So a version bump there needs a rerun of this script.
#
# Identifiers in the grammar must start with an ASCII letter or _ ([A-Za-z_]\w*), while the lexer also accepts
# names that start with other Unicode letters. Such names still work; they just get no function, class or member
# colouring.
# Both files are written as JSON with two-space indentation, so edit the grammar by hand and then run this
# script to tidy it. tests/check_vscode.py fails the test run when any of these files differs from what this
# script would write. Standard library only.
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from branlang import extensions  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang.lexer import KEYWORDS  # noqa: E402
from branlang.natives import make_builtins  # noqa: E402
from branlang.version import VERSION  # noqa: E402

VSCODE = ROOT / "editors" / "vscode"
GRAMMAR = VSCODE / "syntaxes" / "branlang.tmLanguage.json"
PACKAGE = VSCODE / "package.json"
README = VSCODE / "README.md"
ROOT_README = ROOT / "README.md"
VERSIONED = re.compile(r"\bbranlang-\d+\.\d+\.\d+\b")  # install commands name branlang-<version>

# TextMate scope -> keywords. Order matters only for the order of the patterns in the grammar.
CATEGORIES = [
    ("keyword.control.conditional.branlang", ["when", "otherwise"]),
    ("keyword.control.loop.branlang", ["for", "from", "to", "step", "in", "loop", "break", "continue"]),
    ("keyword.control.flow.branlang", ["return"]),
    ("keyword.control.trycatch.branlang", ["try", "catch", "throw", "yeet"]),
    ("keyword.control.import.branlang", ["import"]),
    ("storage.type.branlang", ["mem", "const", "fn", "class"]),
    ("storage.modifier.branlang", ["static"]),
    ("keyword.other.new.branlang", ["new"]),
    ("keyword.operator.logical.branlang", ["not"]),
    ("constant.language.boolean.branlang", ["true", "false"]),
    ("constant.language.null.branlang", ["null"]),
    ("variable.language.branlang", ["self", "super"]),
    ("support.function.builtin.branlang", ["show", "ask", "askInt", "askFloat"]),
]
OTHER_KEYWORDS = "keyword.other.branlang"


def words_regex(words):
    """\\b(?:a|b|...)\\b with the longest words first, so a prefix never wins."""
    alternatives = "|".join(re.escape(w) for w in sorted(words, key=lambda w: (-len(w), w)))
    return rf"\b(?:{alternatives})\b"


def keyword_groups():
    """[(scope, [keyword, ...]), ...] covering every keyword in lexer.KEYWORDS exactly once."""
    known = set(KEYWORDS)
    groups = [(scope, [w for w in words if w in known]) for scope, words in CATEGORIES]
    grouped = {w for _, words in groups for w in words}
    rest = sorted(known - grouped)
    if rest:
        groups.append((OTHER_KEYWORDS, rest))
    return [(scope, words) for scope, words in groups if words]


def builtin_names():
    return sorted(make_builtins(Exception, None, None))


def module_names():
    """Stdlib modules, then the bundled extensions (never the user's own folder)."""
    bundled = [info["name"] for info in extensions.list_extensions(include_user=False)]
    return list(stdlib.MODULE_NAMES) + [name for name in bundled if name not in stdlib.MODULE_NAMES]


def generated_entries():
    modules = module_names()
    alternatives = "|".join(re.escape(m) for m in sorted(modules, key=lambda m: (-len(m), m)))
    return {
        "keywords": {"patterns": [{"match": words_regex(words), "name": scope}
                                  for scope, words in keyword_groups()]},
        "builtin-functions": {"patterns": [{"match": words_regex(builtin_names()),
                                            "name": "support.function.builtin.branlang"}]},
        "module-access": {"patterns": [{"match": rf"\b(?:{alternatives})\b(?=\s*\.)",
                                        "name": "support.class.module.branlang"}]},
        "import-module-names": {"patterns": [{"match": rf'(?<=")(?:{alternatives})(?=")',
                                              "name": "support.class.module.branlang"}]},
    }


def dump(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def build():
    """{path: the text it should have}."""
    grammar = json.loads(GRAMMAR.read_text(encoding="utf-8"))
    grammar["repository"].update(generated_entries())
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    package["version"] = VERSION
    files = {GRAMMAR: dump(grammar), PACKAGE: dump(package)}
    new = f"branlang-{VERSION}"
    files[README] = VERSIONED.sub(new, README.read_text(encoding="utf-8").replace("\r\n", "\n"))
    # In the top-level README, only the "## Editor support" section, up to the next "## " heading.
    text = ROOT_README.read_text(encoding="utf-8").replace("\r\n", "\n")
    section = re.search(r"^## Editor support\n.*?(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL)
    if section is None:
        raise SystemExit('README.md: the "## Editor support" section is missing')
    text = text[:section.start()] + VERSIONED.sub(new, section.group()) + text[section.end():]
    # The "**Version X.Y.Z**" line near the top of README.md (also the PyPI page).
    text, found = re.subn(r"^\*\*Version \d+\.\d+\.\d+\S*\*\*", f"**Version {VERSION}**", text, count=1,
                          flags=re.MULTILINE)
    if not found:
        raise SystemExit('README.md: the "**Version X.Y.Z**" line is missing')
    files[ROOT_README] = text
    return files


def main(argv):
    files = build()
    if "--check" in argv:
        stale = [path for path, text in files.items()
                 if path.read_text(encoding="utf-8").replace("\r\n", "\n") != text]
        for path in stale:
            print(f"{path.relative_to(ROOT).as_posix()} is out of date: run python tools/gen_vscode_grammar.py")
        if not stale:
            print("The VS Code grammar, package.json and install commands are up to date.")
        return 1 if stale else 0
    for path, text in files.items():
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"Wrote {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
