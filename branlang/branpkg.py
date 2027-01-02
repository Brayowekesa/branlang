# branlang/branpkg.py - install, list and remove BranLang extensions and .bl libraries
# (`python branpkg.py` in a checkout, the `branpkg` command when installed).
#
#   python branpkg.py install <folder | git URL | file.bl> [--force]
#   python branpkg.py list
#   python branpkg.py info <name>
#   python branpkg.py remove <name | file.bl>
#   python branpkg.py new <name> [--dir PATH]
#   python branpkg.py test <folder | name>
#
# Extensions are installed into $BRANLANG_HOME/extensions/<name> and .bl libraries into
# $BRANLANG_HOME/libs/ (BRANLANG_HOME defaults to ~/.branlang). Installing only copies files and
# reads extension.json: it never runs code from the package, and it never installs Python packages
# (it prints the pip command for any that are missing). See docs/EXTENSIONS.md.
# Standard library only.
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import extensions
from .extensions import ExtensionError

TEMPLATE = extensions.BUNDLED_DIR / "sensor"   # `branpkg new` copies this extension
TEMPLATE_NAME = "sensor"
SKIP_NAMES = {".git", "__pycache__", ".DS_Store"}
PROG = extensions.BRANPKG   # "python branpkg.py" in a checkout, "branpkg" when installed with pip

USAGE = """\
branpkg - install and manage BranLang extensions and .bl libraries.

Usage:
  {prog} install <folder | git URL | file.bl> [--force]
        Install an extension from a folder or a git repository (https:// or git@),
        or a .bl library file. --force replaces one that is already installed.
  {prog} list
        Show the bundled and installed extensions and libraries.
  {prog} info <name>
        Show an extension's details and the functions it adds.
  {prog} remove <name | file.bl>
        Remove an installed extension or library (bundled ones cannot be removed).
  {prog} new <name> [--dir PATH]
        Create a new extension from the template, in PATH/<name> (default: ./<name>).
  {prog} test <folder | name>
        Run an extension's tests on both engines, and its examples.

Extensions and libraries are installed in: {home}
(set BRANLANG_HOME to use another folder)."""


class Failure(Exception):
    """A plain-English reason why the command could not be done."""


def say(text=""):
    try:
        print(text)
    except UnicodeEncodeError:  # a character this terminal can't show: print its code, like \u2713
        encoding = sys.stdout.encoding or "ascii"
        print(text.encode(encoding, "backslashreplace").decode(encoding))


# ---- install -----------------------------------------------------------------
def is_git_url(text):
    return text.startswith("https://") or text.startswith("git@")


def check_no_links(folder):
    for path in Path(folder).rglob("*"):
        if any(part in SKIP_NAMES for part in path.relative_to(folder).parts):
            continue
        if path.is_symlink():
            raise Failure(f"The package contains a symbolic link ({path.relative_to(folder).as_posix()}), "
                          "which branpkg does not install.")


def copy_package(source, target):
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*SKIP_NAMES, "*.pyc"))


def is_same(path, other):
    try:
        return os.path.samefile(path, other)
    except OSError:  # one of them does not exist
        return False


def put_in_place(target, make):
    """make(new) writes a file or folder, which then becomes `target`. What was there before is only removed when
    the new one is complete, so a full disk or a file that can't be read never costs the installed copy."""
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".branpkg-", dir=target.parent))  # (names that start with . are not listed)
    new, old = work / "new", work / "old"
    try:
        make(new)
        if os.path.lexists(target):
            os.rename(target, old)
        try:
            os.rename(new, target)
        except OSError:
            if os.path.lexists(old):
                os.rename(old, target)
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)  # (a link in it is removed, not what it points to)


def report_requirements(manifest):
    missing = extensions.missing_requirements(manifest)
    if missing:
        names = " ".join(pip_name for pip_name, _ in missing)
        say(f"The '{manifest['name']}' extension needs Python packages that are not installed.")
        say(f"Install them with: pip install {names}")


def install_folder(source, force, origin=None):
    source = Path(source)
    try:
        manifest = extensions.read_manifest(source, check_folder_name=False)
    except ExtensionError as e:
        raise Failure(f"Cannot install: {e}")
    name = manifest["name"]
    if (extensions.BUNDLED_DIR / name).is_dir():
        raise Failure(f"Cannot install '{name}': an extension with that name comes with BranLang.")
    target = extensions.user_extensions_dir() / name
    if is_same(source, target):
        raise Failure(f"'{source}' is the installed '{name}' extension itself, so there is nothing to install.")
    if target.resolve().is_relative_to(source.resolve()):
        raise Failure(f"Cannot install '{name}': BranLang's own folder ({extensions.user_home()}) is inside the package. "
                      "Move the package somewhere else, or set BRANLANG_HOME to another folder.")
    check_no_links(source)
    if os.path.lexists(target) and not force:
        raise Failure(f"The '{name}' extension is already installed in {target}. "
                      "Use --force to replace it.")
    put_in_place(target, lambda new: copy_package(source, new))
    say(f"Installed the '{name}' extension {manifest['version']} from {origin or source}")
    say(f"  into {target}")
    if manifest["capabilities"]:
        say("  It uses: " + ", ".join(manifest["capabilities"]) + " (off in the web playground's safe mode).")
    report_requirements(manifest)
    say(f'Use it with: import "{name}"')


def install_git(url, force):
    if shutil.which("git") is None:
        raise Failure("Installing from a git URL needs git, which was not found. Install git, "
                      "or download the package and install it from its folder.")
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp) / "package"
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        result = subprocess.run(["git", "clone", "--depth", "1", "--quiet", "--", url, str(checkout)],
                                capture_output=True, text=True, env=env)
        if result.returncode != 0:
            raise Failure(f"Could not download {url} with git clone. Check the URL and your connection.")
        install_folder(checkout, force, origin=url)


def install_library(path, force):
    path = Path(path)
    if not path.is_file():
        raise Failure(f"There is no file called '{path}'.")
    target = extensions.user_libs_dir() / path.name
    if is_same(path, target):
        raise Failure(f"'{path}' is the installed library itself, so there is nothing to install.")
    if os.path.lexists(target) and not force:
        raise Failure(f"The library '{path.name}' is already installed in {target}. Use --force to replace it.")
    put_in_place(target, lambda new: shutil.copyfile(path, new))
    say(f"Installed the library '{path.name}' into {target}")
    say(f'Use it with: import "{path.name}"')


def cmd_install(args):
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    if len(args) != 1:
        raise Failure(f"Usage: {PROG} install <folder | git URL | file.bl> [--force]")
    source = args[0]
    if is_git_url(source):
        install_git(source, force)
    elif "://" in source:
        raise Failure("Only https:// and git@ URLs can be installed.")
    elif source.endswith(".bl"):
        install_library(source, force)
    elif Path(source).is_dir():
        install_folder(source, force)
    else:
        raise Failure(f"There is no folder called '{source}'. Give an extension folder, "
                      "a git URL (https:// or git@) or a .bl file.")


# ---- list / info / remove ---------------------------------------------------
def describe_line(info):
    if "error" in info:
        return f"  {info['name']:<14} (broken) {info['error']}"
    caps = ", ".join(info["capabilities"]) or "none"
    note = "  [hidden by the bundled one]" if info.get("shadowed") else ""
    return f"  {info['name']:<14} {info['version']:<9} uses: {caps:<16} {info['description']}{note}"


def cmd_list(args):
    if args:
        raise Failure(f"Usage: {PROG} list")
    found = extensions.list_extensions(include_user=True)
    for source, title in (("bundled", "Bundled extensions"), ("user", "Installed extensions")):
        group = [info for info in found if info["source"] == source]
        say(f"{title}:")
        say("\n".join(describe_line(info) for info in group) if group else "  (none)")
    libraries = extensions.list_libraries()
    say("Installed libraries:")
    say("\n".join(f"  {name}" for name, _ in libraries) if libraries else "  (none)")
    say(f"User folder: {extensions.user_home()}")


def cmd_info(args):
    if len(args) != 1:
        raise Failure(f"Usage: {PROG} info <name>")
    info = extensions.find_extension(args[0], include_user=True)
    if info is None:
        raise Failure(f"There is no extension called '{args[0]}'. See them all with: {PROG} list")
    if "error" in info:
        raise Failure(info["error"])
    say(f"{info['name']} {info['version']} ({info['source']})")
    if info["description"]:
        say(f"  {info['description']}")
    say(f"  Folder:       {info['path']}")
    say("  Capabilities: " + (", ".join(info["capabilities"]) or "none"))
    say("  Requires:     " + (", ".join(extensions.parse_requirement(r)[0] for r in info["requires"]) or "nothing"))
    for alias, member in info["aliases"].items():
        say(f"  Alias:        {info['name']}.{alias} = {info['name']}.{member}")
    if info["reference"]:
        say(f'  Functions (after import "{info["name"]}"):')
        for item in info["reference"]:
            say(f"    {item['call']:<34} {item['about']}")
    report_requirements(info)


def cmd_remove(args):
    if len(args) != 1:
        raise Failure(f"Usage: {PROG} remove <name | file.bl>")
    name = args[0]
    if name.endswith(".bl"):
        target = extensions.user_libs_dir() / Path(name).name
        if not target.is_file():
            raise Failure(f"No library called '{name}' is installed.")
        target.unlink()
        say(f"Removed the library '{name}'.")
        return
    if "/" in name or "\\" in name or name.startswith(".") or not name:
        raise Failure(f"'{name}' is not an extension name.")
    target = extensions.user_extensions_dir() / name
    if not target.is_dir():
        if (extensions.BUNDLED_DIR / name).is_dir():
            raise Failure(f"The '{name}' extension comes with BranLang and cannot be removed.")
        raise Failure(f"No extension called '{name}' is installed.")
    if target.is_symlink():
        target.unlink()  # a link to a folder somewhere else: that folder stays
    else:
        shutil.rmtree(target)
    say(f"Removed the '{name}' extension.")


# ---- new ----------------------------------------------------------------------
def rename_template_text(text, name):
    """The template's text with the extension's name changed: import "sensor" and sensor.<member>."""
    text = text.replace(f'import "{TEMPLATE_NAME}"', f'import "{name}"')
    text = text.replace(f"Module '{TEMPLATE_NAME}'", f"Module '{name}'")
    return re.sub(rf"\b{TEMPLATE_NAME}\.(?=[A-Za-z_])", f"{name}.", text)


def new_manifest_text(text, name):
    """The template's extension.json for a new extension called `name`."""
    manifest = json.loads(text)
    manifest["name"] = name
    manifest["version"] = "0.1.0"
    manifest["description"] = f"TODO: say in one line what the {name} extension does."
    for item in manifest.get("reference", []):
        item["call"] = rename_template_text(item["call"], name)
        if "aka" in item:
            item["aka"] = [rename_template_text(a, name) for a in item["aka"]]
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def cmd_new(args):
    folder = "."
    if "--dir" in args:
        at = args.index("--dir")
        if at + 1 >= len(args):
            raise Failure("--dir needs a folder, like: --dir ~/projects")
        folder = args[at + 1]
        args = args[:at] + args[at + 2:]
    if len(args) != 1:
        raise Failure(f"Usage: {PROG} new <name> [--dir PATH]")
    name = args[0]
    reason = extensions.name_problem(name)
    if reason:
        raise Failure(reason)
    if (extensions.BUNDLED_DIR / name).is_dir():
        raise Failure(f"'{name}' is the name of an extension that comes with BranLang. Choose another name.")
    target = Path(folder).expanduser() / name
    if target.exists():
        raise Failure(f"'{target}' already exists.")
    copy_package(TEMPLATE, target)
    for path in sorted(target.rglob("*")):
        if path.is_file() and path.suffix in (".py", ".json", ".bl", ".out", ".err", ".md"):
            text = path.read_text(encoding="utf-8")
            if path.name == extensions.MANIFEST and path.parent == target:
                text = new_manifest_text(text, name)
            path.write_text(rename_template_text(text, name), encoding="utf-8", newline="\n")
        if path.is_file() and path.stem.startswith(TEMPLATE_NAME) and path.parent.name in ("tests", "examples"):
            path.rename(path.with_name(name + path.name[len(TEMPLATE_NAME):]))
    say(f"Created the '{name}' extension in {target}, a copy of the 'sensor' template.")
    say("Next steps:")
    say(f"  1. Edit {target / extensions.MANIFEST} (description, capabilities, reference)")
    say(f"     and {target / extensions.ENTRY} (build(ctx) returns the members).")
    say(f"  2. Run its tests on both engines:  {PROG} test {target}")
    say(f"  3. Install it for your programs:   {PROG} install {target}")
    say(f"See {extensions.EXTENSIONS_GUIDE} for the details.")


# ---- test ---------------------------------------------------------------------
def resolve_folder(text):
    if Path(text).is_dir():
        return Path(text).resolve()
    info = extensions.find_extension(text, include_user=True)
    if info is None:
        raise Failure(f"There is no extension folder or installed extension called '{text}'.")
    return Path(info["path"])


def cmd_test(args):
    if len(args) != 1:
        raise Failure(f"Usage: {PROG} test <folder | name>")
    folder = resolve_folder(args[0])
    try:
        manifest = extensions.read_manifest(folder)
    except ExtensionError as e:
        raise Failure(str(e))
    from . import testing
    name = manifest["name"]
    # Unless it is the bundled one, the extension is found through a temporary BRANLANG_HOME that
    # holds only a copy of this folder. The test programs run in the extension's own folder.
    with tempfile.TemporaryDirectory() as home:
        env_home = os.environ.get("BRANLANG_HOME")
        bundled = (extensions.BUNDLED_DIR / name).resolve() == folder.resolve()
        if not bundled:
            if (extensions.BUNDLED_DIR / name).is_dir():
                raise Failure(f"'{name}' is the name of an extension that comes with BranLang.")
            copy_package(folder, Path(home) / "extensions" / name)
            os.environ["BRANLANG_HOME"] = home
        elif extensions.INSTALLED:
            # A pip-installed BranLang: the tests run in a copy, so files they write (e.g. daq's CSV files)
            # never land in site-packages. The bundled extension itself is still the one imported.
            folder = Path(home) / "test_run" / name
            copy_package(extensions.BUNDLED_DIR / name, folder)
        try:
            return run_extension_tests(testing, folder, name)
        finally:
            if env_home is None:
                os.environ.pop("BRANLANG_HOME", None)
            else:
                os.environ["BRANLANG_HOME"] = env_home


def run_extension_tests(testing, folder, name):
    passed = failed = 0
    tests_dir = folder / "tests"
    for engine in ("vm", "ast"):
        for test_name, skip in testing.golden_tests(tests_dir, engine):
            label = f"{engine:<3} tests/{test_name}.bl"
            if skip:
                say(f"  {label} ... skipped (vm-only)")
                continue
            ok, details = testing.run_single_test(test_name, engine, test_dir=tests_dir, cwd=folder)
            say(f"  {label} ... {details.splitlines()[0]}")
            if not ok:
                failed += 1
                if "\n" in details:
                    say(details.split("\n", 1)[1])
            else:
                passed += 1
        for example in sorted((folder / "examples").glob("*.bl")):
            ok, details = testing.run_example(example, engine)
            say(f"  {engine:<3} examples/{example.name} ... {details}")
            passed, failed = (passed + 1, failed) if ok else (passed, failed + 1)
    if passed + failed == 0:
        raise Failure(f"The '{name}' extension has no tests (tests/*.bl) or examples (examples/*.bl).")
    say(f"{name}: {passed}/{passed + failed} passed.")
    return 0 if failed == 0 else 1


# ---- main ---------------------------------------------------------------------
COMMANDS = {"install": cmd_install, "list": cmd_list, "info": cmd_info, "remove": cmd_remove,
            "new": cmd_new, "test": cmd_test}


def main(argv=None):
    """`python branpkg.py ...` and the `branpkg` command."""
    try:
        code = _main(argv)
        if sys.stdout is not None: sys.stdout.flush()  # so a closed pipe or a full disk is noticed here
        return code
    except OSError as error:
        from .cli import output_failed
        output_failed(error)
        return 1


def _main(argv):
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        say(USAGE.format(home=extensions.user_home(), prog=PROG))
        return 0
    command, args = argv[0], argv[1:]
    if "--help" in args or "-h" in args:
        say(USAGE.format(home=extensions.user_home(), prog=PROG))
        return 0
    if command not in COMMANDS:
        say(f"Unknown command '{command}'. Commands: " + ", ".join(COMMANDS) + f". See: {PROG} --help")
        return 1
    try:
        return COMMANDS[command](args) or 0
    except Failure as e:
        say(f"branpkg: {e}")
        return 1
    except BrokenPipeError:
        raise  # main() ends quietly
    except OSError as e:
        name, kind = e.filename, type(e).__name__
        if isinstance(e, shutil.Error) and isinstance(e.args[0], list):  # from copytree: [(from, to, why), ...]
            name, kind = e.args[0][0][0], "copying failed"
        say(f"branpkg: could not read or write {name or 'a file'} ({kind}).")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
