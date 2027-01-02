# tests/check_extensions.py - the extension system and branpkg (ARCHITECTURE.md section 6).
# run_tests.py runs it as one extra test; run it alone with: python tests/check_extensions.py
#
# It checks, on both engines where a program runs:
#   - manifest validation: each kind of broken extension.json gives its plain-English message
#   - search order: stdlib modules, then bundled extensions, then $BRANLANG_HOME/extensions;
#     stdlib names cannot be taken; folders starting with _ or . are ignored
#   - loading: aliases, ctx.extension_dir / ctx.safe_mode, relative imports inside an extension,
#     the old module names (import stdlib, from common import ...) for extensions written for v0.6.0 and earlier,
#     two extensions with same-named helper files, fixed text when extension.py fails, a missing
#     Python package, an unknown import, fixed text when a member fails while the program runs,
#     several threads importing the same extension at once, extensions that call BranLang functions from their
#     own threads (results, errors, two programs at once, Stop)
#   - safe mode: capabilities are blocked (in this process and in the sandbox worker process),
#     BRANLANG_ALLOW_CAPABILITIES allows them, and user-folder extensions are never loaded
#   - .bl libraries in $BRANLANG_HOME/libs
#   - branpkg: install (folder, .bl, --force, refusals), list, info, remove, new, test
# Everything uses a temporary BRANLANG_HOME, never the real ~/.branlang.
import builtins
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="branlang_ext_check_"))
HOME = TMP / "home"
os.environ["BRANLANG_HOME"] = str(HOME)
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)
os.chdir(TMP)

from branlang import branpkg  # noqa: E402
from branlang import extensions  # noqa: E402
from branlang import liverun  # noqa: E402
from branlang import sandbox  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang import run  # noqa: E402
from branlang.common import BranError  # noqa: E402

ENGINES = ("vm", "ast")
SAFE_OFF = "which is turned off in the web playground (safe mode)."
# A bundled extension that needs hardware, made for this check only (removed at the end).
CAPABILITY_EXT = extensions.BUNDLED_DIR / "zz_capability_check"

failures = []
CHECKS_RUN = [0]

# An extension that calls BranLang functions from threads of its own.
WORKERS_CODE = """import threading
from concurrent.futures import ThreadPoolExecutor

def build(ctx):
    def pool(size):
        return ThreadPoolExecutor(size, thread_name_prefix="branlang-workers")
    def map_(args):
        with pool(4) as threads:
            return list(threads.map(lambda x: ctx.call(args[0], [x]), args[1]))
    def in_thread(function):
        with pool(1) as threads:
            return threads.submit(function).result()
    jobs = []
    def start(args):
        def work():
            for x in args[1]: ctx.call(args[0], [x])
        jobs.append(threading.Thread(target=work, daemon=True))
        jobs[-1].start()
        return len(jobs) - 1
    return {"map": map_, "start": start, "wait": lambda args: jobs[args[0]].join(30),
            "text": lambda args: in_thread(lambda: str(args[0])),
            "sum": lambda args: in_thread(lambda: args[0] + args[1])}
"""


def check(name, condition, detail=""):
    CHECKS_RUN[0] += 1
    if not condition:
        failures.append(f"{name}: {detail}")


def make_extension(folder, manifest=None, code=None, files=None):
    """Write an extension folder. manifest is a dict (written as JSON) or text."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if manifest is None:
        manifest = {"name": folder.name, "version": "0.1.0", "description": "A test extension."}
    (folder / "extension.json").write_text(manifest if isinstance(manifest, str) else json.dumps(manifest),
                                           encoding="utf-8")
    if code is not None:
        (folder / "extension.py").write_text(code, encoding="utf-8")
    for name, text in (files or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def run_cli_like(source, engine):
    """(output, error) where error is the text the CLI prints for an uncaught error, or None."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            run(source, stdin_text="", engine=engine)
        except BranError:
            pass
    return out.getvalue(), (err.getvalue().strip() or None)


def same_on_both(name, source, expected_output=None, expected_error=None, safe=False):
    """Run on both engines (full mode, or safe mode in this process) and compare with the expectation."""
    results = []
    for engine in ENGINES:
        if safe:
            r = sandbox.run_safely(source, engine=engine)
            result = (r["output"], r["error"])
        else:
            result = run_cli_like(source, engine)
        results.append(result)
        if expected_output is not None:
            check(f"{engine} {name}", result[0] == expected_output, f"output {result[0]!r}, expected {expected_output!r}")
        check(f"{engine} {name}", result[1] == expected_error, f"error {result[1]!r}, expected {expected_error!r}")
    check(f"same on both engines: {name}", results[0] == results[1], repr(results))


def pkg(*args):
    """(exit code, output) of python branpkg.py <args>."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = branpkg.main(list(args))
    return code, out.getvalue()


SIMPLE_CODE = "def build(ctx):\n    return {'double': lambda args: args[0] * 2, 'answer': 42}\n"


def main():
    # ---- manifest validation -------------------------------------------------
    bad = TMP / "bad"

    def manifest_error(folder_name, manifest, code=SIMPLE_CODE, check_folder_name=True):
        folder = bad / folder_name
        shutil.rmtree(folder, ignore_errors=True)
        make_extension(folder, manifest, code)
        try:
            extensions.read_manifest(folder, check_folder_name)
        except extensions.ExtensionError as e:
            return str(e)
        return None

    ok = {"name": "good", "version": "0.1.0", "description": "Fine.", "capabilities": ["hardware"],
          "requires": ["pyserial:serial"], "aliases": {"twice": "double"},
          "reference": [{"call": "good.double(x)", "about": "Twice x.", "aka": ["good.twice(x)"]}]}
    check("a good manifest reads", manifest_error("good", ok) is None, manifest_error("good", ok))
    manifest = extensions.read_manifest(bad / "good")
    check("defaults filled in", manifest["capabilities"] == ["hardware"] and manifest["aliases"] == {"twice": "double"},
          repr(manifest))
    minimal = extensions.read_manifest(make_extension(bad / "minimal", {"name": "minimal", "version": "1.0"},
                                                      SIMPLE_CODE))
    check("optional fields default", minimal["capabilities"] == [] and minimal["requires"] == []
          and minimal["reference"] == [] and minimal["description"] == "", repr(minimal))

    def m(**changes):
        data = dict(ok, **changes)
        if "reference" not in changes:
            data["reference"] = []  # the good entries are for "good.", not the new name
        return {k: v for k, v in data.items() if v is not None}

    J = "extension.json of the '{}' extension: "
    cases = [
        ("no manifest file", "nomanifest", None, "The 'nomanifest' extension has no extension.json file."),
        ("invalid JSON", "badjson", '{"name": "badjson",\n  "version": }',
         "extension.json of the 'badjson' extension is not valid JSON (line 2, column 14)."),
        ("not an object", "notobject", "[1, 2]", "extension.json of the 'notobject' extension must be a JSON object {...}."),
        ("a number with too many digits", "bignumber", '{"name": ' + "9" * 5000 + "}", J.format("bignumber")[:-2]
         + " can't be used: a number in it has too many digits, or its lists and objects are nested too deeply."),
        ("nested too deeply", "deep", "[" * 200_000, J.format("deep")[:-2]
         + " can't be used: a number in it has too many digits, or its lists and objects are nested too deeply."),
        ("missing name", "noname", m(name=None),
         J.format("noname") + '"name" is missing. Add the extension\'s name, like: "name": "my_sensor"'),
        ("invalid name", "Bad-Name", m(name="Bad-Name"),
         J.format("Bad-Name") + "'Bad-Name' is not a valid extension name. Use small letters, digits and _, "
         "starting with a letter, like: my_sensor"),
        ("stdlib name", "math", m(name="math"),
         J.format("math") + "'math' is the name of a built-in module, so an extension cannot use it."),
        ("keyword name", "loop", m(name="loop"),
         J.format("loop") + "'loop' is a BranLang keyword or built-in function, so an extension cannot use it."),
        ("built-in name", "len", m(name="len"),
         J.format("len") + "'len' is a BranLang keyword or built-in function, so an extension cannot use it."),
        ("name differs from folder", "folder_a", m(name="folder_b"),
         J.format("folder_a") + "\"name\" is 'folder_b', but the folder is called 'folder_a'. They must be the same."),
        ("bad version", "badversion", m(name="badversion", version="soon"),
         J.format("badversion") + '"version" must be a version number in quotes, like: "version": "0.1.0"'),
        ("unknown capability", "badcap", m(name="badcap", capabilities=["internet"]),
         J.format("badcap") + "unknown capability 'internet'. Capabilities are: files, network, hardware."),
        ("capabilities not a list", "capstr", m(name="capstr", capabilities="hardware"),
         J.format("capstr") + '"capabilities" must be a list, like: "capabilities": ["hardware"]'),
        ("bad requirement", "badreq", m(name="badreq", requires=["py serial"]),
         J.format("badreq") + "'py serial' in \"requires\" is not a package name. Use the pip name, or pip name:import "
         "name, like: \"pyserial:serial\""),
        ("bad alias", "badalias", m(name="badalias", aliases={"twice": 3}),
         J.format("badalias") + "the alias 'twice' must map a name to a member name, like: \"measure\": \"read\""),
        ("reference entry without about", "badref", m(name="badref", reference=[{"call": "badref.x()"}]),
         J.format("badref") + 'reference entry 1 needs a "call" and an "about" (both text).'),
        ("reference for another module", "otherref", m(name="otherref", reference=[{"call": "math.x()", "about": "."}]),
         J.format("otherref") + "reference entry 1 ('math.x()') must start with 'otherref.'"),
        ("no extension.py", "nocode", m(name="nocode"), "The 'nocode' extension has no extension.py file."),
    ]
    for name, folder, data, expected in cases:
        if folder == "nomanifest":
            (bad / folder).mkdir(parents=True, exist_ok=True)
            try:
                extensions.read_manifest(bad / folder)
                got = None
            except extensions.ExtensionError as e:
                got = str(e)
        else:
            got = manifest_error(folder, data, code=None if folder == "nocode" else SIMPLE_CODE)
        check(f"validation: {name}", got == expected, f"got {got!r}")
    check("install sources may have another folder name",
          manifest_error("some-repo", m(name="renamed"), check_folder_name=False) is None, "")

    # ---- search order and loading --------------------------------------------
    user_dir = extensions.user_extensions_dir()
    check("user folder is under BRANLANG_HOME", user_dir == HOME / "extensions", str(user_dir))
    make_extension(user_dir / "demo_ext", {
        "name": "demo_ext", "version": "1.2.3", "description": "Demo.", "aliases": {"twice": "double"},
        "reference": [{"call": "demo_ext.double(x)", "about": "Twice x.", "aka": ["demo_ext.twice(x)"]}]},
        "from . import _helper\n\n"
        "def build(ctx):\n"
        "    import os\n"
        "    return {'double': lambda args: args[0] * 2, 'helper': _helper.WHO,\n"
        "            'folder': os.path.basename(ctx.extension_dir), 'safe': ctx.safe_mode}\n",
        files={"_helper.py": "WHO = 'demo helper'\n"})
    make_extension(user_dir / "other_ext", None,
                   "from . import _helper\n\ndef build(ctx):\n    return {'helper': _helper.WHO}\n",
                   files={"_helper.py": "WHO = 'other helper'\n"})
    # A user extension called like a bundled one is hidden by it; one called like a stdlib module is broken.
    make_extension(user_dir / "sensor", {"name": "sensor", "version": "9.9.9"}, SIMPLE_CODE)
    make_extension(user_dir / "math", {"name": "math", "version": "1.0"}, SIMPLE_CODE)
    make_extension(user_dir / "_private", {"name": "_private", "version": "1.0"}, SIMPLE_CODE)
    make_extension(user_dir / ".hidden", {"name": "hidden", "version": "1.0"}, SIMPLE_CODE)

    found = extensions.find_extension("demo_ext")
    check("user extension found", found is not None and found["source"] == "user" and found["version"] == "1.2.3",
          repr(found))
    check("bundled wins over user", extensions.find_extension("sensor")["source"] == "bundled", "")
    check("stdlib wins over everything", extensions.find_extension("math") is None, "")
    listing = extensions.list_extensions()
    names = [(i["name"], i["source"]) for i in listing]
    check("list: bundled first", names[0] == ("sensor", "bundled") or names[0][1] == "bundled", repr(names))
    check("list: _ and . folders ignored", not any(n in ("_private", "hidden", ".hidden") for n, _ in names), repr(names))
    check("list: user sensor is shadowed",
          any(i["name"] == "sensor" and i["source"] == "user" and i.get("shadowed") for i in listing), repr(names))
    check("list: stdlib-named user folder is reported broken",
          any(i["name"] == "math" and "built-in module" in i.get("error", "") for i in listing), repr(names))
    check("available names", "demo_ext" in extensions.available_names() and "math" not in extensions.available_names(),
          repr(extensions.available_names()))
    check("safe mode only sees bundled", "demo_ext" not in extensions.available_names(include_user=False), "")

    same_on_both("import a user extension",
                 'import "demo_ext"\nshow(demo_ext.double(21), demo_ext.twice(4), demo_ext.helper)\n'
                 'show(demo_ext.folder, demo_ext.safe)\nimport "other_ext"\nshow(other_ext.helper)',
                 "42 8 demo helper\ndemo_ext false\nother helper\n")
    same_on_both("missing member suggests a name", 'import "demo_ext"\nshow(demo_ext.dubble(1))', "",
                 "BranLang Error (line 2): Module 'demo_ext' has no member 'dubble'. Did you mean 'double'?")
    # Like a stdlib module, an extension is a constant: the same error as for `math = 5`.
    same_on_both("the module is a constant", 'import "demo_ext"\ndemo_ext = 5', "",
                 run_cli_like('import "math"\nmath = 5', "vm")[1].replace("math", "demo_ext"))
    same_on_both("import math still loads stdlib", 'import "math"\nshow(math.sqrt(9))', "3.0\n")
    same_on_both("import the bundled sensor", 'import "sensor"\nshow(sensor.unit(sensor.simulated("pressure")))',
                 "kPa\n")

    # User extensions written for v0.6.0 and earlier import the old top-level names. Inside the extension's
    # own code (extension.py, its helper files, and imports done later inside functions) those names give the
    # package's modules (one copy: same objects, same state), even when something unrelated with the same name
    # is on sys.path. Nothing outside the extension sees the old names, and sys.modules never gets them.
    shadow = TMP / "shadow"
    make_extension(shadow, None, None, files={"common.py": "UNRELATED = 'an unrelated common module'\n"})
    sys.path.insert(0, str(shadow))  # an unrelated `common` on the path, like a PYTHONPATH entry
    make_extension(user_dir / "old_names", None,
                   "import stdlib\n"
                   "import stdlib.plot\n"
                   "import extensions\n"
                   "from common import to_text, BranError\n"
                   "from natives import type_name\n"
                   "from stdlib import _check as check\n"
                   "from stdlib._complex import Complex\n"
                   "from . import common as own_common\n"       # the extension's own helper called common.py
                   "from . import _helper\n"                    # a helper that uses the old names too
                   "import branlang.common, branlang.stdlib.plot, branlang.stdlib._complex\n\n"
                   "def build(ctx):\n"
                   "    from stdlib import plot\n"
                   "    def later(args):\n"
                   "        import version\n"                    # imported only when the member is called
                   "        from common import to_text as t\n"
                   "        return t(version.VERSION == branlang.version.VERSION)\n"
                   "    same = (stdlib is branlang.stdlib and plot is branlang.stdlib.plot\n"
                   "            and stdlib.plot is plot and extensions is branlang.extensions\n"
                   "            and BranError is branlang.common.BranError and _helper.SAME\n"
                   "            and Complex is branlang.stdlib._complex.Complex)\n"
                   "    return {'text': lambda args: to_text(args[0]), 'kind': lambda args: type_name(args[0]),\n"
                   "            'same': same, 'name': stdlib.__spec__.name, 'safe': stdlib.is_safe_mode(),\n"
                   "            'own': own_common.WHO, 'later': later}\n",
                   files={"common.py": "WHO = 'own helper'\n",
                          "_helper.py": "import branlang.common\nfrom common import BranError\n"
                                        "SAME = BranError is branlang.common.BranError\n"})
    old_keys = ("stdlib", "common", "natives", "extensions", "version", "stdlib.plot")
    try:
        same_on_both("old module names in a user extension (import stdlib, from common import to_text)",
                     'import "old_names"\nshow(old_names.text([1, "a"]), old_names.kind(2.5), old_names.same)\n'
                     'show(old_names.name, old_names.safe, old_names.own, old_names.later())',
                     '[1, "a"] float true\nbranlang.stdlib false own helper true\n')
        import common as unrelated  # code outside the extension still gets the unrelated module
        check("other code keeps the unrelated common", getattr(unrelated, "UNRELATED", None) is not None,
              repr(unrelated))
    finally:
        sys.path.remove(str(shadow))
        sys.modules.pop("common", None)
    leaked = [k for k in old_keys if k in sys.modules and k != "common"]
    check("old names never enter sys.modules", not leaked, repr(leaked))
    try:
        import version  # noqa: F401
        check("no leak: import version outside an extension fails", False, repr(version))
    except ModuleNotFoundError:
        pass
    sys.modules.pop("version", None)

    available = ", ".join(list(stdlib.MODULE_NAMES) + extensions.available_names())
    same_on_both("unknown import", 'import "nosuch"', "",
                 "BranLang Error (line 1): Module not found: 'nosuch'. There is no built-in module or extension "
                 f"called 'nosuch'. Available: {available}. To import a BranLang file, write its name with .bl, "
                 "like: import \"nosuch.bl\"")
    same_on_both("unknown .bl import keeps its message", 'import "nosuch.bl"', "",
                 "BranLang Error (line 1): Module not found: 'nosuch.bl'")
    same_on_both("unknown import can be caught", 'try:\n    import "nosuch"\ncatch e:\n    show("caught")', "caught\n")

    # Problems while loading become fixed BranLang text.
    make_extension(user_dir / "crashes", None, "def build(ctx):\n    return {}['missing']\n")
    same_on_both("build() raising a Python error", 'import "crashes"', "",
                 "BranLang Error (line 1): The 'crashes' extension failed to load: its extension.py raised a Python "
                 "KeyError. Check the extension with: python branpkg.py test crashes")
    make_extension(user_dir / "syntaxbad", None, "def build(ctx)\n    return {}\n")
    same_on_both("a syntax error in extension.py", 'import "syntaxbad"', "",
                 "BranLang Error (line 1): The 'syntaxbad' extension failed to load: its extension.py raised a Python "
                 "SyntaxError. Check the extension with: python branpkg.py test syntaxbad")
    make_extension(user_dir / "exits", None, "raise SystemExit(3)\n")
    same_on_both("sys.exit() in extension.py", 'import "exits"', "",
                 "BranLang Error (line 1): The 'exits' extension failed to load: its extension.py raised a Python "
                 "SystemExit. Check the extension with: python branpkg.py test exits")
    make_extension(user_dir / "nobuild", None, "x = 1\n")
    same_on_both("no build()", 'import "nobuild"', "",
                 "BranLang Error (line 1): The 'nobuild' extension failed to load: its extension.py has no build(ctx) "
                 "function.")
    # Problems while a member runs, too: fixed text, a line number, catchable, on both engines.
    make_extension(user_dir / "runfails", {"name": "runfails", "version": "1.0", "aliases": {"load": "need"}},
                   "def need(args):\n    import branlang_no_such_package\n"
                   "def key(args):\n    return {}['missing']\n"
                   "def build(ctx):\n"
                   "    def own(args):\n        raise ctx.Error('Pick a port first.')\n"
                   "    return {'need': need, 'key': key, 'own': own, 'each': lambda a: ctx.call(a[0], [1]),\n"
                   "            'text': lambda a: 'a' + 1, 'deep': deep, 'memory': memory, 'leave': leave}\n"
                   "def deep(args):\n    return deep(args)\n"
                   "def memory(args):\n    raise MemoryError\n"
                   "def leave(args):\n    raise SystemExit(3)\n")
    failed = ("{0}() failed: the code of the 'runfails' extension raised a Python {1}. "
              "Check the extension with: python branpkg.py test runfails")
    # (An alias is the same function as its member, so its message has the member's name.)
    for member, original, error in (("need", "need", "ModuleNotFoundError"), ("load", "need", "ModuleNotFoundError"),
                                    ("key", "key", "KeyError"), ("leave", "leave", "SystemExit")):
        text = failed.format(f"runfails.{original}", error)
        same_on_both(f"runfails.{member}() raising a Python error", f'import "runfails"\nrunfails.{member}()', "",
                     f"BranLang Error (line 2): {text}")
        same_on_both(f"runfails.{member}() can be caught",
                     f'import "runfails"\ntry:\n    runfails.{member}()\ncatch e:\n    show(e)', f"{text}\n")
    same_on_both("ctx.Error from a member is kept", 'import "runfails"\nrunfails.own()', "",
                 "BranLang Error (line 2): Pick a port first.")
    same_on_both("a thrown value passes through a member unchanged",
                 'import "runfails"\nfn boom(x):\n    throw [x, 2]\n'
                 'try:\n    runfails.each(boom)\ncatch e:\n    show(e[1])', "2\n")
    same_on_both("a Python TypeError in a member still reads as before", 'import "runfails"\nrunfails.text()', "",
                 'BranLang Error (line 2): Can\'t use \'+\' between string and int. '
                 'To turn text into a number, use int(...) or float(...).')

    same_on_both("a member that recurses without end", 'import "runfails"\nrunfails.deep()', "",
                 "BranLang Error (line 2): Maximum recursion depth exceeded.")
    memory_program = TMP / "work" / "memory.bl"
    memory_program.parent.mkdir(parents=True, exist_ok=True)
    memory_program.write_text('import "runfails"\nrunfails.memory()\n', encoding="utf-8")
    for engine in ENGINES:
        done = subprocess.run([sys.executable, str(ROOT / "branlang.py"), f"--{engine}", str(memory_program)],
                              input="", capture_output=True, text=True, encoding="utf-8")
        check(f"{engine} out of memory in the CLI", done.returncode == 1
              and done.stderr == "BranLang Error: The program used too much memory and was stopped.\n", done.stderr)

    last = list(liverun.stream_in_process('import "runfails"\nrunfails.memory()', ""))[-1]
    check("out of memory in the web IDE's full mode", last["result"]["error"]
          == "BranLang Error: The program used too much memory and was stopped.", repr(last))

    # Programs in several threads (the web IDE's full mode) importing one extension at the same moment:
    # each must wait for a slow extension.py to finish, never see it half loaded, and it runs only once.
    make_extension(user_dir / "slowload", None,
                   "import builtins, time\n"
                   "builtins.branlang_slowload_runs = getattr(builtins, 'branlang_slowload_runs', 0) + 1\n"
                   "time.sleep(0.3)\n" + SIMPLE_CODE)
    start, results = threading.Barrier(8), []

    def load_slowly():
        start.wait()
        try:
            members = extensions.load_extension("slowload", BranError, lambda f, a: f(a), callable)
            results.append(members["double"]([21]))
        except BranError as e:
            results.append(str(e))
    threads = [threading.Thread(target=load_slowly) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    check("one extension imported by 8 threads at once", results == [42] * 8, repr(results))
    check("extension.py runs once", builtins.__dict__.pop("branlang_slowload_runs", None) == 1, "")

    # An extension that is stuck while loading holds up neither other extensions nor Stop.
    make_extension(user_dir / "stuck", None,
                   "import builtins\nbuiltins.branlang_stuck_started.set()\nbuiltins.branlang_stuck_go.wait(30)\n"
                   + SIMPLE_CODE)
    builtins.branlang_stuck_started, builtins.branlang_stuck_go = threading.Event(), threading.Event()
    load = lambda name: extensions.load_extension(name, BranError, lambda f, a: f(a), callable)
    stuck = threading.Thread(target=load, args=("stuck",), daemon=True)
    stuck.start()
    builtins.branlang_stuck_started.wait(10)
    others = []
    other = threading.Thread(target=lambda: others.append(sorted(load("sensor"))[:1]), daemon=True)
    other.start()
    other.join(10)
    check("a stuck extension does not hold up another one", len(others) == 1, "still waiting after 10 s")
    stop = threading.Event()
    stop.set()
    stopped = []

    def wait_and_stop():
        with stdlib.capture_live(lambda event: None, stop):
            try:
                load("stuck")
            except BranError as e:
                stopped.append((type(e).__name__, str(e)))
    waiter = threading.Thread(target=wait_and_stop, daemon=True)
    waiter.start()
    waiter.join(10)
    check("Stop ends the wait for a stuck extension", stopped == [("LimitError", stdlib.STOPPED_MESSAGE)], repr(stopped))
    builtins.branlang_stuck_go.set()
    stuck.join(10)
    del builtins.branlang_stuck_started, builtins.branlang_stuck_go

    # ctx.call from threads the extension starts itself, also while the program runs in its own thread.
    make_extension(user_dir / "workers", None, WORKERS_CODE)
    prefix = 'import "workers"\n'
    same_on_both("ctx.call from another thread", prefix + "show(workers.map(fn(x) => x * 2, [21]))", "[42]\n")
    same_on_both("ctx.call from another thread: local variables, functions, map, recursion",
                 prefix + "fn fact(n):\n    when n < 2:\n        return 1\n    return n * fact(n - 1)\n"
                 "fn run(k):\n    mem seen = []\n    mem last = 0\n"
                 "    fn one(x):\n        last = k\n        push(seen, x)\n"
                 "        return reduce(map([1, 2, 3], fn(y) => x * y + k), fn(a, b) => a + b, 0) + fact(5)\n"
                 "    mem got = workers.map(one, range(200))\n    show(len(seen), last)\n    return got\n"
                 "mem got = run(7)\nshow(got[0], got[1], got[199], len(got))\n"
                 "show(workers.map(len, [[1, 2], \"abc\"]), workers.map(fn(f) => f([3, 1]), [sort, max]))",
                 "200 7\n141 147 1335 200\n[2, 3] [[1, 3], 3]\n")
    limits_file = (ROOT / "tests/modules/scope_limits.bl").as_posix()
    same_on_both("ctx.call from another thread: variables declared later, and by an import in the function",
                 prefix + "fn run():\n    fn one(x):\n        later += 1\n        level += LIMIT\n        return later + level + x\n"
                 f'    mem later = 100\n    import "{limits_file}"\n'
                 "    show(workers.map(one, [0])[0], later, level)\n"
                 "    fn fix(x):\n        LIMIT = x\n    try:\n        workers.map(fix, [1])\n    catch e:\n        show(e)\nrun()",
                 "112 101 11\nCannot assign to constant 'LIMIT'.\n")
    same_on_both("an error in ctx.call from another thread",
                 prefix + "try:\n    workers.map(fn(x) => 1 / x, [1, 0])\ncatch e:\n    show(e)\n"
                 "fn bad(x):\n    return x.nope()\nshow(1)\nworkers.map(bad, [\"a\"])",
                 "Division by zero.\n1\n", "BranLang Error (line 7): String has no method named 'nope'. A text has: upper, lower, trim, contains, split and replace.")
    same_on_both("functions and threads that call each other without end",
                 prefix + "fn again(x):\n    return workers.map(again, [x])\ntry:\n    again(1)\ncatch e:\n    show(e)",
                 "Maximum recursion depth exceeded.\n")
    same_on_both("a thread calls while the program runs",
                 prefix + "mem total = 0\nfn add(x):\n    mem y = x\n    for i from 1 to 20:\n        y += 1\n"
                 "    total += y - 20\nmem job = workers.start(add, range(300))\nmem own = 0\n"
                 "for i from 1 to 3000:\n    own += reduce([i, 1], fn(a, b) => a * b, 1)\n"
                 "workers.wait(job)\nshow(own, total)", "4501500 44850\n")
    out, err = run_cli_like(
        prefix + "class P:\n    fn init(x):\n        self.x = x\n    fn __add__(o):\n        return new P(self.x + o.x)\n"
        '    fn __str__():\n        return "P{self.x}"\n    fn get(y):\n        return self.x + y\n'
        "mem p = new P(1)\nshow(workers.map(fn(x) => p + new P(x), [1, 2]), workers.map(p.get, [5]), workers.map(P, [9]))\n"
        "show(workers.text(p), workers.sum(p, p))", "vm")
    check("[vm] classes in another thread", (out, err) == ("[P2, P3] [6] [P9]\nP1 P2\n", None), f"{out!r} {err!r}")

    # Two programs at once in the web IDE's full mode, each calling its functions from threads.
    for engine in ENGINES:
        program = (prefix + "mem total = 0\nfor i from 1 to 40:\n    mem part = workers.map(fn(x) => map([x], fn(y) => y * K)[0], "
                   "range(8))\n    total += reduce(part, fn(a, b) => a + b, 0)\nshow(total)\n")
        results = {}

        def run_live(k):
            results[k] = list(liverun.stream_in_process(program.replace("K", str(k)), "", engine))[-1]["result"]
        threads = [threading.Thread(target=run_live, args=(k,)) for k in (1, 2, 3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        got = {k: (r["output"], r["error"]) for k, r in results.items()}
        check(f"[{engine}] programs at once with threads", got == {k: (f"{1120 * k}\n", None) for k in (1, 2, 3)}, repr(got))

        # Stop also ends a function that runs in the extension's thread, and try/catch does not catch it.
        stream = liverun.stream_in_process(
            prefix + "fn forever(x):\n    loop (true):\n        x += 1\nshow(1)\n"
            "try:\n    workers.map(forever, [1, 2])\ncatch e:\n    show(e)\n", "", engine)
        while next(stream)["kind"] != "output":
            pass
        stream.close()
        deadline, alive = time.monotonic() + 10, ["?"]
        while alive and time.monotonic() < deadline:
            time.sleep(0.02)
            alive = [t.name for t in threading.enumerate() if t.name.startswith("branlang-")]
        check(f"[{engine}] Stop ends functions in the extension's threads", not alive, repr(alive))

        # The safe-mode time limit counts there too. (Safe mode never loads user extensions, so for this
        # run the user folder counts as the folder of bundled ones.)
        bundled, extensions.BUNDLED_DIR = extensions.BUNDLED_DIR, user_dir
        try:
            result = sandbox.run_safely(prefix + "fn forever(x):\n    loop (true):\n        x += 1\n"
                                        "try:\n    workers.map(forever, [1, 2])\ncatch e:\n    show(e)",
                                        engine=engine, time_limit=0.5)
            secret = (Path(user_dir) / "secret.txt").as_posix()
            files = sandbox.run_safely(prefix + f'fn use(x):\n    try:\n        write_file("{secret}", "x")\n'
                                       '    catch e:\n        return e\n    return "written"\n'
                                       "show(workers.map(use, [1])[0])", engine=engine)
        finally:
            extensions.BUNDLED_DIR = bundled
        check(f"[{engine}] files stay blocked in the extension's threads (safe mode)",
              files["output"].startswith("write_file() is turned off in the web playground (safe mode).")
              and not os.path.exists(secret), repr(files))
        check(f"[{engine}] the time limit in the extension's threads",
              result["error"] == "BranLang Error: The program took longer than 0.5 seconds and was stopped.", repr(result))

    make_extension(user_dir / "reader", None,
                   "def build(ctx):\n    return {'read': lambda args: open(args[0], encoding='utf-8').read()}\n")
    (TMP / "latin.txt").write_bytes(b"caf\xe9")
    same_on_both("reading text that is not UTF-8", 'import "reader"\nreader.read("latin.txt")', "",
                 "BranLang Error (line 2): This text can't be read, because it is not UTF-8 text.")

    make_extension(user_dir / "ctxerror", None, "def build(ctx):\n    raise ctx.Error('The device is not ready.')\n")
    same_on_both("ctx.Error from build() is kept and catchable",
                 'try:\n    import "ctxerror"\ncatch e:\n    show(e)', "The device is not ready.\n")
    make_extension(user_dir / "badalias", {"name": "badalias", "version": "1.0", "aliases": {"b": "nothere"}},
                   SIMPLE_CODE)
    same_on_both("alias to a missing member", 'import "badalias"', "",
                 "BranLang Error (line 1): The 'badalias' extension failed to load: its alias 'b' points to "
                 "'nothere', which build(ctx) does not return.")
    make_extension(user_dir / "broken_manifest", '{"name": "broken_manifest", "version": 1}', SIMPLE_CODE)
    same_on_both("a broken manifest", 'import "broken_manifest"', "",
                 "BranLang Error (line 1): extension.json of the 'broken_manifest' extension: \"version\" must be a "
                 "version number in quotes, like: \"version\": \"0.1.0\"")

    # A missing Python package: a clear pip message, before extension.py runs.
    make_extension(user_dir / "needs_pkg", {"name": "needs_pkg", "version": "1.0",
                                            "requires": ["branlang-no-such-package", "pyserial:branlang_no_serial"]},
                   "raise RuntimeError('must not run')\n")
    same_on_both("missing package", 'import "needs_pkg"', "",
                 "BranLang Error (line 1): The 'needs_pkg' extension needs the Python package "
                 "'branlang-no-such-package'. Install it with: pip install branlang-no-such-package")
    check("requirement names", extensions.parse_requirement("pyserial:serial") == ("pyserial", "serial")
          and extensions.parse_requirement("Py-Thing") == ("Py-Thing", "py_thing"), "")
    check("missing requirements listed",
          extensions.missing_requirements({"requires": ["json", "pyserial:branlang_no_serial"]})
          == [("pyserial", "branlang_no_serial")], "")

    # ---- .bl libraries in $BRANLANG_HOME/libs ------------------------------------
    libs = extensions.user_libs_dir()
    libs.mkdir(parents=True, exist_ok=True)
    (libs / "check_lib.bl").write_text('mem LIB_NAME = "from libs"\nfn lib_double(x):\n    return x * 2\n',
                                       encoding="utf-8")
    same_on_both("a .bl library from BRANLANG_HOME/libs",
                 'import "check_lib.bl"\nshow(LIB_NAME, lib_double(4))', "from libs 8\n")
    same_on_both("a library name too long for a file",
                 f'try:\n    import "{"a" * 300}.bl"\ncatch e:\n    show(e.contains("Module not found"))', "true\n")
    (TMP / "check_lib.bl").write_text('mem LIB_NAME = "local file"\nfn lib_double(x):\n    return x\n',
                                      encoding="utf-8")
    same_on_both("a local file wins over the library", 'import "check_lib.bl"\nshow(LIB_NAME)', "local file\n")
    (TMP / "check_lib.bl").unlink()

    # ---- safe mode ----------------------------------------------------------------
    same_on_both("safe mode: user extensions are not loaded", 'import "demo_ext"', "",
                 "BranLang Error (line 1): Module not found: 'demo_ext'. There is no built-in module or extension "
                 "called 'demo_ext'. Available: " + ", ".join(list(stdlib.MODULE_NAMES)
                                                             + extensions.available_names(include_user=False))
                 + ". To import a BranLang file, write its name with .bl, like: import \"demo_ext.bl\"", safe=True)
    same_on_both("safe mode: libraries are not loaded", 'import "check_lib.bl"', "",
                 "BranLang Error (line 1): Importing a file ('check_lib.bl') is turned off in the web playground "
                 "(safe mode). Run BranLang on your own computer to use files.", safe=True)
    same_on_both("safe mode: bundled extension without capabilities loads",
                 'import "sensor"\nshow(sensor.read(sensor.simulated("temperature", 7)))', "21.88\n", safe=True)

    make_extension(CAPABILITY_EXT, {"name": CAPABILITY_EXT.name, "version": "1.0", "capabilities": ["hardware", "network"]},
                   "def build(ctx):\n    return {'safe': ctx.safe_mode}\n")
    try:
        cap = CAPABILITY_EXT.name
        blocked = (f"The '{cap}' extension uses hardware and network, which are turned off in the web "
                   "playground (safe mode).")
        same_on_both("safe mode: capabilities blocked", f'import "{cap}"', "",
                     f"BranLang Error (line 1): {blocked}", safe=True)
        same_on_both("safe mode: the block can be caught",
                     f'try:\n    import "{cap}"\ncatch e:\n    show(e)', blocked + "\n", safe=True)
        same_on_both("full mode: capabilities allowed", f'import "{cap}"\nshow({cap}.safe)', "false\n")
        os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "hardware"
        same_on_both("safe mode: one capability allowed is not enough", f'import "{cap}"', "",
                     f"BranLang Error (line 1): The '{cap}' extension uses network, {SAFE_OFF}", safe=True)
        os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "hardware, network"
        same_on_both("safe mode: allowed capabilities", f'import "{cap}"\nshow({cap}.safe)', "true\n", safe=True)

        # The same through the sandbox's worker process (what the web IDE uses).
        os.environ.pop("BRANLANG_ALLOW_CAPABILITIES")
        for engine in ENGINES:
            result = sandbox.run_in_subprocess(f'show("start")\nimport "{cap}"', engine=engine)
            check(f"worker {engine}: capabilities blocked",
                  result["error"] == f"BranLang Error (line 2): {blocked}" and result["output"] == "start\n",
                  repr(result))
            result = sandbox.run_in_subprocess('import "demo_ext"', engine=engine)
            check(f"worker {engine}: user extensions not loaded",
                  not result["ok"] and "Module not found: 'demo_ext'" in result["error"], repr(result))
            result = sandbox.run_in_subprocess('import "sensor"\nshow(sensor.kinds)', engine=engine)
            check(f"worker {engine}: bundled extension works",
                  result["ok"] and result["output"] == '["temperature", "pressure", "humidity"]\n', repr(result))
        os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "network,hardware"
        result = sandbox.run_in_subprocess(f'import "{cap}"\nshow({cap}.safe)')
        check("worker: BRANLANG_ALLOW_CAPABILITIES reaches the worker", result["ok"] and result["output"] == "true\n",
              repr(result))
        os.environ.pop("BRANLANG_ALLOW_CAPABILITIES")
    finally:
        shutil.rmtree(CAPABILITY_EXT, ignore_errors=True)
        os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)
    check("safe mode is off again", not stdlib.is_safe_mode(), "")

    # ---- branpkg ---------------------------------------------------------------------
    shutil.rmtree(HOME)
    code, out = pkg("--help")
    check("branpkg --help", code == 0 and "install" in out and "remove" in out, out)
    code, out = pkg("frobnicate")
    check("branpkg unknown command", code == 1 and "Unknown command 'frobnicate'" in out, out)

    # A terminal that can't show a character, and a reader that stops early: no Python traceback.
    def real_pkg(*args, **options):
        env = dict(os.environ, PYTHONIOENCODING="ascii", BRANLANG_HOME=str(HOME))
        return subprocess.run([sys.executable, str(ROOT / "branpkg.py"), *args], stderr=subprocess.PIPE, env=env, **options)
    make_extension(extensions.user_extensions_dir() / "accented",
                   {"name": "accented", "version": "1.0", "description": "Caf\u00e9 \u2713"}, SIMPLE_CODE)
    for command in (["list"], ["info", "accented"]):
        ended = real_pkg(*command, stdout=subprocess.PIPE)
        check(f"branpkg {command[0]}: output that is not UTF-8",
              ended.returncode == 0 and b"Caf\\xe9 \\u2713" in ended.stdout and ended.stderr == b"", repr(ended))
    if os.name == "posix":
        reader, writer = os.pipe()
        os.close(reader)  # nobody reads the output
        ended = real_pkg("list", stdout=writer)
        os.close(writer)
        check("branpkg list: a closed pipe", ended.returncode == 1 and ended.stderr == b"", repr(ended))
    if os.path.exists("/dev/full"):
        with open("/dev/full", "w") as full: ended = real_pkg("list", stdout=full)
        check("branpkg list: a full disk", ended.returncode == 1 and ended.stderr
              == b"Error: The output can't be written. Is the disk full?\n", repr(ended))
    shutil.rmtree(HOME)

    code, out = pkg("new", "thermo", "--dir", str(TMP / "work"))
    new_dir = TMP / "work" / "thermo"
    check("new: creates the folder", code == 0 and (new_dir / "extension.py").is_file(), out)
    new_manifest = extensions.read_manifest(new_dir)
    check("new: renamed", new_manifest["name"] == "thermo"
          and all(e["call"].startswith("thermo.") for e in new_manifest["reference"])
          and (new_dir / "tests" / "thermo.bl").is_file()
          and 'import "thermo"' in (new_dir / "tests" / "thermo.bl").read_text(encoding="utf-8"), repr(new_manifest))
    code, out = pkg("new", "thermo", "--dir", str(TMP / "work"))
    check("new: refuses an existing folder", code == 1 and "already exists" in out, out)
    code, out = pkg("new", "plot")
    check("new: refuses a stdlib name", code == 1 and "built-in module" in out, out)
    code, out = pkg("new", "sensor")
    check("new: refuses a bundled name", code == 1 and "comes with BranLang" in out, out)
    code, out = pkg("new", "Bad Name")
    check("new: refuses an invalid name", code == 1 and "not a valid extension name" in out, out)

    code, out = pkg("test", str(new_dir))
    check("test: the new extension passes on both engines", code == 0 and "thermo: 6/6 passed." in out, out)
    code, out = pkg("test", "sensor")
    check("test: the bundled template passes", code == 0 and "sensor: 6/6 passed." in out, out)
    broken_test = new_dir / "tests" / "broken.bl"
    broken_test.write_text('import "thermo"\nshow(1)\n', encoding="utf-8")
    (new_dir / "tests" / "broken.out").write_text("2\n", encoding="utf-8")
    code, out = pkg("test", str(new_dir))
    check("test: a failing test fails", code == 1 and "STDOUT mismatch" in out, out)
    broken_test.unlink()
    (new_dir / "tests" / "broken.out").unlink()

    code, out = pkg("install", str(new_dir))
    installed = HOME / "extensions" / "thermo"
    check("install: copies the folder", code == 0 and (installed / "extension.json").is_file(), out)
    same_on_both("install: the installed extension imports",
                 'import "thermo"\nshow(thermo.read(thermo.simulated("temperature", 7)))', "21.88\n")
    code, out = pkg("install", str(new_dir))
    check("install: refuses to overwrite", code == 1 and "already installed" in out and "--force" in out, out)
    code, out = pkg("install", str(new_dir), "--force")
    check("install: --force replaces", code == 0 and installed.is_dir(), out)

    # Installing never costs the copy that is already there.
    code, out = pkg("install", str(installed), "--force")
    check("install: the installed folder itself", code == 1 and "nothing to install" in out
          and (installed / "extension.py").is_file(), out)
    (new_dir / "extra.txt").write_text("new", encoding="utf-8")
    real_copytree = shutil.copytree

    def full_disk(source, target, *args, **options):
        real_copytree(source, target, *args, **options)
        raise OSError(28, "No space left on device", str(target))

    branpkg.copy_package, real_copy = lambda source, target: full_disk(source, target), branpkg.copy_package
    try:
        code, out = pkg("install", str(new_dir), "--force")
    finally:
        branpkg.copy_package = real_copy
    check("install: a copy that fails leaves the old one", code == 1 and "could not read or write" in out
          and (installed / "extension.py").is_file() and not (installed / "extra.txt").exists()
          and os.listdir(installed.parent) == ["thermo"], out + repr(os.listdir(installed.parent)))
    (new_dir / "extra.txt").unlink()
    os.environ["BRANLANG_HOME"] = str(new_dir / "home")
    try:
        code, out = pkg("install", str(new_dir))
    finally:
        os.environ["BRANLANG_HOME"] = str(HOME)
    check("install: BranLang's folder inside the package", code == 1 and "is inside the package" in out
          and not (new_dir / "home").exists(), out)
    if hasattr(os, "symlink"):
        link = installed.parent / "linked_dev"
        try:
            os.symlink(new_dir, link, target_is_directory=True)
        except OSError:
            pass  # no permission to make links here (Windows)
        else:
            code, out = pkg("remove", "linked_dev")
            check("remove: a link goes, the folder it points to stays", code == 0 and not os.path.lexists(link)
                  and (new_dir / "extension.py").is_file(), out)

    renamed_source = TMP / "work" / "thermo-repo"
    shutil.copytree(new_dir, renamed_source)
    code, out = pkg("install", str(renamed_source), "--force")
    check("install: a folder with another name installs under the manifest name", code == 0 and installed.is_dir(), out)

    marked = make_extension(TMP / "work" / "marked", {"name": "marked", "version": "1.0"}, SIMPLE_CODE)
    (marked / "extension.json").write_text('{"name": "marked", "version": "1.0"}', encoding="utf-8-sig")
    code, out = pkg("install", str(marked))
    check("install: a manifest saved by Notepad (with a byte order mark)", code == 0, out)
    pkg("remove", "marked")
    (marked / "extension.json").write_text('{"name": "marked\\n", "version": "1.0"}', encoding="utf-8")
    code, out = pkg("install", str(marked))
    check("install: a name that ends in a new line", code == 1 and "not a valid extension name" in out, out)

    stdlib_named = make_extension(TMP / "work" / "stats", {"name": "stats", "version": "1.0"}, SIMPLE_CODE)
    code, out = pkg("install", str(stdlib_named))
    check("install: refuses a stdlib name", code == 1 and "built-in module" in out
          and not (HOME / "extensions" / "stats").exists(), out)
    bundled_copy = TMP / "work" / "sensor"
    shutil.copytree(extensions.BUNDLED_DIR / "sensor", bundled_copy)
    code, out = pkg("install", str(bundled_copy))
    check("install: refuses a bundled name", code == 1 and "comes with BranLang" in out, out)
    needs = make_extension(TMP / "work" / "needs_pkg", {"name": "needs_pkg", "version": "1.0",
                                                         "capabilities": ["hardware"],
                                                         "requires": ["branlang-no-such-package"]}, SIMPLE_CODE)
    code, out = pkg("install", str(needs))
    check("install: prints the pip command for missing packages",
          code == 0 and "pip install branlang-no-such-package" in out and "hardware" in out, out)
    if hasattr(os, "symlink"):
        linked = make_extension(TMP / "work" / "linked", None, SIMPLE_CODE)
        try:
            os.symlink(TMP / "home", linked / "elsewhere")
            code, out = pkg("install", str(linked))
            check("install: refuses symbolic links", code == 1 and "symbolic link" in out, out)
        except OSError:
            pass  # no permission to make links here (Windows)
    code, out = pkg("install", "ftp://example.com/x.git")
    check("install: only https and git@ URLs", code == 1 and "Only https:// and git@" in out, out)
    code, out = pkg("install", str(TMP / "work" / "does_not_exist"))
    check("install: a missing folder", code == 1 and "There is no folder" in out, out)

    lib = TMP / "work" / "shapes_lib.bl"
    lib.write_text("fn square(x):\n    return x * x\n", encoding="utf-8")
    code, out = pkg("install", str(lib))
    check("install: a .bl library", code == 0 and (HOME / "libs" / "shapes_lib.bl").is_file(), out)
    same_on_both("install: the library imports", 'import "shapes_lib.bl"\nshow(square(5))', "25\n")
    code, out = pkg("install", str(lib))
    check("install: refuses to overwrite a library", code == 1 and "--force" in out, out)
    code, out = pkg("install", str(HOME / "libs" / "shapes_lib.bl"), "--force")
    check("install: the installed library itself", code == 1 and "nothing to install" in out
          and "x * x" in (HOME / "libs" / "shapes_lib.bl").read_text(encoding="utf-8"), out)

    code, out = pkg("list")
    check("list", code == 0 and "sensor" in out and "thermo" in out and "needs_pkg" in out
          and "shapes_lib.bl" in out and "hardware" in out, out)
    code, out = pkg("info", "thermo")
    check("info", code == 0 and "thermo 0.1.0 (user)" in out and "thermo.read(device)" in out, out)
    code, out = pkg("info", "nothing_here")
    check("info: unknown name", code == 1 and "There is no extension called 'nothing_here'" in out, out)

    code, out = pkg("remove", "sensor")
    check("remove: refuses a bundled extension", code == 1 and "cannot be removed" in out, out)
    code, out = pkg("remove", "thermo")
    check("remove: an extension", code == 0 and not installed.exists(), out)
    code, out = pkg("remove", "thermo")
    check("remove: not installed", code == 1 and "No extension called 'thermo' is installed." in out, out)
    code, out = pkg("remove", "shapes_lib.bl")
    check("remove: a library", code == 0 and not (HOME / "libs" / "shapes_lib.bl").exists(), out)
    code, out = pkg("remove", "../outside")
    check("remove: refuses paths", code == 1 and "not an extension name" in out, out)


try:
    main()
finally:
    os.chdir(ROOT)
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(CAPABILITY_EXT, ignore_errors=True)

if failures:
    print(f"Extension check failed ({len(failures)} problems):")
    for failure in failures:
        print("  -", failure)
    sys.exit(1)
print(f"Extension check passed ({CHECKS_RUN[0]} checks).")
