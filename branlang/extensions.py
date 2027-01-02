# extensions.py - finds, checks and loads BranLang extensions (ARCHITECTURE.md section 6).
#
# An extension is a folder named after it:
#     <name>/extension.json   the manifest: name, version, description, capabilities, requires,
#                             aliases, reference (see read_manifest below and docs/EXTENSIONS.md)
#     <name>/extension.py     def build(ctx): return {"member": python_function_or_value, ...}
#     <name>/tests/*.bl       golden tests (*.out / *.err), run on both engines by run_tests.py
#     <name>/examples/*.bl    examples that must run without errors
#
# `import "name"` (without .bl) looks in this order:
#     1. the built-in stdlib modules (stdlib.MODULE_NAMES)
#     2. bundled extensions:  <repo>/extensions/<name>/   (installed: branlang/_data/extensions/<name>/)
#     3. the user's folder:   $BRANLANG_HOME/extensions/<name>/   (BRANLANG_HOME defaults to ~/.branlang;
#                             never searched in safe mode)
# `import "file.bl"` that is not found next to the program is also looked for in $BRANLANG_HOME/libs/.
#
# Capabilities ("files", "network", "hardware") say what an extension can reach. In safe mode (the web
# playground) an extension only loads if every capability it declares is allowed by the
# BRANLANG_ALLOW_CAPABILITIES setting (a comma list, empty by default). The CLI and REPL allow everything.
#
# Standard library only. This file never imports an extension's code except in load_extension.
import builtins
import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
from pathlib import Path

from .common import BranError, LimitError, PYTHON_RUNTIME_ERRORS

PACKAGE_DIR = Path(__file__).resolve().parent   # the branlang/ package
ROOT = PACKAGE_DIR.parent                       # the top of a checkout (site-packages when installed)


# An installed BranLang (pip install, see pyproject.toml) keeps its data folders in branlang/_data/ inside the
# package; a checkout has them at the top of the repository. A stray branlang/_data/ folder in a checkout
# would take precedence (it is git-ignored; delete it if one appears).
INSTALLED = (PACKAGE_DIR / "_data").is_dir()
# How the user runs branpkg, for messages: the installed command, or the script in a checkout.
BRANPKG = "branpkg" if INSTALLED else "python branpkg.py"
EXTENSIONS_GUIDE = ("https://github.com/Brayowekesa/branlang/blob/master/docs/EXTENSIONS.md" if INSTALLED
                    else "docs/EXTENSIONS.md")


def data_dir(name):
    """A folder that ships with BranLang ("extensions", "templates", "examples"): branlang/_data/<name>
    in an installed BranLang, else <name> at the top of the checkout."""
    installed = PACKAGE_DIR / "_data" / name
    return installed if installed.is_dir() else ROOT / name


def package_bootstrap(statement):
    """Python code (for python -c) that loads this branlang package from its exact folder, whatever else is on
    sys.path (another `branlang` on PYTHONPATH cannot win), then runs `statement`."""
    init = str(PACKAGE_DIR / "__init__.py")
    return ("import sys, importlib.util as u; "
            f"s = u.spec_from_file_location('branlang', {init!r}, submodule_search_locations=[{str(PACKAGE_DIR)!r}]); "
            "m = u.module_from_spec(s); sys.modules['branlang'] = m; s.loader.exec_module(m); " + statement)


BUNDLED_DIR = data_dir("extensions")
MANIFEST = "extension.json"
ENTRY = "extension.py"
CAPABILITIES = ("files", "network", "hardware")
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
MEMBER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
REQUIREMENT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*(:[A-Za-z_][A-Za-z0-9_]*)?$")


class ExtensionError(BranError):
    """A problem with an extension's folder or manifest. The message is fixed, plain-English text."""


# ---- where extensions live ---------------------------------------------------
def user_home():
    """The user's BranLang folder: $BRANLANG_HOME, or ~/.branlang."""
    home = os.environ.get("BRANLANG_HOME")
    return Path(home).expanduser() if home else Path.home() / ".branlang"


def user_extensions_dir():
    return user_home() / "extensions"


def user_libs_dir():
    return user_home() / "libs"


def _safe_mode():
    from . import stdlib
    return stdlib.is_safe_mode()


def _search_dirs(include_user):
    """[(source, folder), ...] in search order."""
    dirs = [("bundled", BUNDLED_DIR)]
    if include_user:
        dirs.append(("user", user_extensions_dir()))
    return dirs


def _candidate_folders(folder):
    """Extension folders inside `folder`, sorted by name (folders starting with _ or . are ignored)."""
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    return [p for p in entries if p.is_dir() and not p.name.startswith(("_", "."))]


# ---- names ----------------------------------------------------------------
def reserved_names():
    """Names an extension may not have: stdlib modules, keywords and built-in functions."""
    from . import stdlib
    from .lexer import KEYWORDS
    from .natives import make_builtins
    builtins = make_builtins(Exception, lambda f, a: None, lambda v: False)
    return set(stdlib.MODULE_NAMES), set(KEYWORDS) | set(builtins)


def name_problem(name):
    """Why `name` cannot be an extension name, or None if it can."""
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        return (f"'{name}' is not a valid extension name. Use small letters, digits and _, "
                "starting with a letter, like: my_sensor")
    modules, words = reserved_names()
    if name in modules:
        return f"'{name}' is the name of a built-in module, so an extension cannot use it."
    if name in words:
        return f"'{name}' is a BranLang keyword or built-in function, so an extension cannot use it."
    return None


# ---- the manifest -----------------------------------------------------------
def read_manifest(folder, check_folder_name=True):
    """Read and check <folder>/extension.json. Returns the manifest with every field filled in
    (missing optional fields get their defaults). Raises ExtensionError with a plain-English
    message for the first problem found. With check_folder_name, the folder must be named
    after the extension (always true for installed extensions)."""
    folder = Path(folder)
    label = folder.name
    path = folder / MANIFEST
    if not folder.is_dir():
        raise ExtensionError(f"'{folder}' is not a folder.")
    if not path.is_file():
        raise ExtensionError(f"The '{label}' extension has no {MANIFEST} file.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))  # (-sig: Notepad may start a file with a mark)
    except json.JSONDecodeError as e:
        raise ExtensionError(f"{MANIFEST} of the '{label}' extension is not valid JSON "
                             f"(line {e.lineno}, column {e.colno}).") from None
    except (OSError, UnicodeDecodeError):
        raise ExtensionError(f"{MANIFEST} of the '{label}' extension could not be read as UTF-8 text.") from None
    except (ValueError, RecursionError):  # valid JSON that Python can't hold
        raise ExtensionError(f"{MANIFEST} of the '{label}' extension can't be used: a number in it has too many "
                             "digits, or its lists and objects are nested too deeply.") from None
    if not isinstance(data, dict):
        raise ExtensionError(f"{MANIFEST} of the '{label}' extension must be a JSON object {{...}}.")

    def problem(text):
        return ExtensionError(f"{MANIFEST} of the '{label}' extension: {text}")

    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise problem('"name" is missing. Add the extension\'s name, like: "name": "my_sensor"')
    reason = name_problem(name)
    if reason:
        raise problem(reason)
    if check_folder_name and name != folder.name:
        raise problem(f'"name" is \'{name}\', but the folder is called \'{folder.name}\'. '
                      "They must be the same.")
    label = name

    version = data.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+)*([.\-+][0-9A-Za-z.\-+]*)?", version):
        raise problem('"version" must be a version number in quotes, like: "version": "0.1.0"')

    description = data.get("description", "")
    if not isinstance(description, str) or "\n" in description:
        raise problem('"description" must be one line of text.')

    capabilities = data.get("capabilities", [])
    if not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities):
        raise problem('"capabilities" must be a list, like: "capabilities": ["hardware"]')
    for capability in capabilities:
        if capability not in CAPABILITIES:
            raise problem(f"unknown capability '{capability}'. Capabilities are: "
                          + ", ".join(CAPABILITIES) + ".")

    requires = data.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(r, str) for r in requires):
        raise problem('"requires" must be a list of Python package names, like: "requires": ["pyserial:serial"]')
    for requirement in requires:
        if not REQUIREMENT_PATTERN.fullmatch(requirement):
            raise problem(f"'{requirement}' in \"requires\" is not a package name. Use the pip name, "
                          "or pip name:import name, like: \"pyserial:serial\"")

    aliases = data.get("aliases", {})
    if not isinstance(aliases, dict):
        raise problem('"aliases" must be an object, like: "aliases": {"plain_name": "member"}')
    for alias, member in aliases.items():
        if not MEMBER_PATTERN.fullmatch(alias) or not isinstance(member, str) or not MEMBER_PATTERN.fullmatch(member):
            raise problem(f"the alias '{alias}' must map a name to a member name, like: \"measure\": \"read\"")

    reference = data.get("reference", [])
    if not isinstance(reference, list):
        raise problem('"reference" must be a list of {"call": ..., "about": ...} entries.')
    for number, entry in enumerate(reference, 1):
        if (not isinstance(entry, dict) or not isinstance(entry.get("call"), str)
                or not isinstance(entry.get("about"), str)):
            raise problem(f'reference entry {number} needs a "call" and an "about" (both text).')
        if not entry["call"].startswith(name + "."):
            raise problem(f"reference entry {number} ('{entry['call']}') must start with '{name}.'")
        aka = entry.get("aka", [])
        if not isinstance(aka, list) or not all(isinstance(a, str) for a in aka):
            raise problem(f'"aka" in reference entry {number} must be a list of text.')

    if not (folder / ENTRY).is_file():
        raise ExtensionError(f"The '{name}' extension has no {ENTRY} file.")

    manifest = dict(data)
    manifest.update(name=name, version=version, description=description, capabilities=list(capabilities),
                    requires=list(requires), aliases=dict(aliases),
                    reference=[dict(e, aka=list(e.get("aka", []))) for e in reference])
    return manifest


def _info(folder, source, check_folder_name=True):
    """An extension's description: the manifest plus "path" and "source" ("bundled" or "user"),
    or {"name", "path", "source", "error"} when the manifest has a problem."""
    try:
        info = read_manifest(folder, check_folder_name)
    except ExtensionError as e:
        return {"name": Path(folder).name, "path": str(folder), "source": source, "error": str(e)}
    info.update(path=str(folder), source=source)
    return info


# ---- finding extensions -----------------------------------------------------
def list_extensions(include_user=True):
    """Every extension folder, bundled ones first, then the user's. Each is a dict as described
    in _info; a user extension with the same name as a bundled one is listed with "shadowed": True."""
    found, seen = [], set()
    for source, folder in _search_dirs(include_user):
        for path in _candidate_folders(folder):
            info = _info(path, source)
            if info["name"] in seen:
                info["shadowed"] = True
            seen.add(info["name"])
            found.append(info)
    return found


def find_extension(name, include_user=None):
    """The first extension called `name` in search order (a dict as described in _info, which may
    carry an "error"), or None. include_user defaults to: not in safe mode."""
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        return None
    from . import stdlib
    if name in stdlib.MODULE_NAMES:
        return None  # stdlib always wins
    if include_user is None:
        include_user = not _safe_mode()
    for source, folder in _search_dirs(include_user):
        path = folder / name
        if os.path.isfile(path / MANIFEST):  # (false for a name too long for a file, where Path.is_file() fails)
            return _info(path, source)
    return None


def available_names(include_user=None):
    """The names `import "name"` can load as an extension right now."""
    if include_user is None:
        include_user = not _safe_mode()
    names = []
    for info in list_extensions(include_user):
        if "error" not in info and not info.get("shadowed") and info["name"] not in names:
            names.append(info["name"])
    return names


# ---- requirements and capabilities -----------------------------------------
def parse_requirement(requirement):
    """"pyserial:serial" -> ("pyserial", "serial"); "numpy" -> ("numpy", "numpy")."""
    pip_name, _, import_name = requirement.partition(":")
    return pip_name, import_name or pip_name.lower().replace("-", "_").replace(".", "_")


def missing_requirements(manifest):
    """[(pip name, import name), ...] for the required packages that are not installed."""
    missing = []
    for requirement in manifest.get("requires", []):
        pip_name, import_name = parse_requirement(requirement)
        try:
            found = importlib.util.find_spec(import_name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append((pip_name, import_name))
    return missing


def missing_requirement_message(name, pip_name):
    return (f"The '{name}' extension needs the Python package '{pip_name}'. "
            f"Install it with: pip install {pip_name}")


def allowed_capabilities():
    """Capabilities allowed in safe mode, from BRANLANG_ALLOW_CAPABILITIES (a comma list, default none)."""
    text = os.environ.get("BRANLANG_ALLOW_CAPABILITIES", "")
    return {part.strip().lower() for part in text.split(",") if part.strip()}


def blocked_capabilities(manifest, safe_mode=None):
    """The extension's capabilities that are not allowed now (always none outside safe mode)."""
    if safe_mode is None:
        safe_mode = _safe_mode()
    if not safe_mode:
        return []
    allowed = allowed_capabilities()
    return [c for c in manifest.get("capabilities", []) if c not in allowed]


def _join(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def blocked_message(name, capabilities):
    verb = "is" if len(capabilities) == 1 else "are"
    return (f"The '{name}' extension uses {_join(capabilities)}, which {verb} turned off "
            "in the web playground (safe mode).")


# ---- old module names --------------------------------------------------------
# Up to v0.6.0 BranLang's modules were top-level modules (stdlib, common, natives, ...), and extensions
# imported them by those names (`import stdlib`, `from common import to_text`). They now live in the
# branlang package (`from branlang import stdlib`, `from branlang.common import to_text`).
#
# So that user extensions written for the old layout keep loading, the code of a user extension (its
# extension.py and every helper file in its folder) runs with its own __builtins__, whose __import__ maps an
# old name to the package module: `import stdlib` in that code gives branlang.stdlib itself (one copy, so state
# and classes are shared), whatever else is on sys.path. Nothing else changes: every other import in the
# process is untouched, before and after an extension loads, and sys.modules never gets the old names.
# Only `import ...` / `from ... import ...` statements and __import__() calls in the extension's own files are
# mapped; importlib.import_module("stdlib") and code the extension builds with exec() are not.
# Bundled extensions use the new names and do not get this.
OLD_NAMES = ("bytecode", "common", "compiler", "extensions", "interpreter", "lexer", "liverun", "natives",
             "parser_ast", "repl", "sandbox", "stdlib", "version", "vm", "webguard")
_old_name_packages = set()   # module names of the loaded user extensions (their helpers are submodules)
_old_name_builtins = None


def _import_with_old_names(name, globals=None, locals=None, fromlist=(), level=0):
    """__import__ for user-extension code: an absolute import of an old name gets the branlang module."""
    if level == 0 and name.partition(".")[0] in OLD_NAMES:
        target = f"{__package__}.{name}"
        if fromlist:
            return builtins.__import__(target, globals, locals, fromlist, 0)
        builtins.__import__(target, globals, locals, (), 0)   # loads stdlib.plot for `import stdlib.plot`
        return sys.modules[f"{__package__}.{name.partition('.')[0]}"]   # bound to the old top-level name
    return builtins.__import__(name, globals, locals, fromlist, level)


def old_name_builtins():
    """The __builtins__ that user-extension code runs with: Python's own, with the mapping __import__."""
    global _old_name_builtins
    if _old_name_builtins is None:
        table = dict(builtins.__dict__)
        table["__import__"] = _import_with_old_names
        _old_name_builtins = table
    return _old_name_builtins


class _OldNamesLoader:
    """Wraps the normal loader of a user extension's helper file, so its code gets old_name_builtins()."""

    def __init__(self, loader):
        self.loader = loader

    def create_module(self, spec):
        return self.loader.create_module(spec)

    def exec_module(self, module):
        module.__builtins__ = old_name_builtins()
        self.loader.exec_module(module)

    def __getattr__(self, attribute):   # get_source, is_package, get_resource_reader, ...
        return getattr(self.loader, attribute)


class _ExtensionHelpers:
    """Finds the helper files of user extensions (branlang_ext_<name>.<helper>) the normal way and gives
    them _OldNamesLoader. It answers only for those module names; every other import passes it by."""

    def find_spec(self, fullname, path=None, target=None):
        package, dot, _ = fullname.partition(".")
        if not dot or package not in _old_name_packages:
            return None
        import importlib.machinery
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is not None and spec.loader is not None and hasattr(spec.loader, "exec_module"):
            spec.loader = _OldNamesLoader(spec.loader)
        return spec


_HELPERS = _ExtensionHelpers()


def _allow_old_names(module):
    """Run this user extension's code (and its helper files') with the old module names available."""
    _old_name_packages.add(module.__name__)
    if not any(isinstance(finder, _ExtensionHelpers) for finder in sys.meta_path):
        sys.meta_path.insert(0, _HELPERS)
    module.__builtins__ = old_name_builtins()


# ---- loading ----------------------------------------------------------------
# The web IDE's full mode runs programs in threads, which can import the same extension at the same moment.
# Each extension has a lock that makes the others wait until its extension.py has run to its end, so none of them
# sees a half-loaded module. One lock per extension, so a slow or stuck one never holds up the rest.
_import_locks = {}   # extension name -> RLock
_import_locks_guard = threading.Lock()


def _import_entry(info):
    """Import <folder>/extension.py (once) under a module name no other extension uses."""
    from . import stdlib
    with _import_locks_guard:
        lock = _import_locks.setdefault(info["name"], threading.RLock())
    while not lock.acquire(timeout=0.1):   # another program is loading it: wait, but not after Stop
        if stdlib.stop_requested():
            raise LimitError(stdlib.STOPPED_MESSAGE)
    try:
        return _import_entry_locked(info)
    finally:
        lock.release()


def _import_entry_locked(info):
    folder = Path(info["path"])
    entry = folder / ENTRY
    module_name = f"branlang_ext_{info['name']}"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None) != str(entry):
        digest = hashlib.sha1(str(entry).encode("utf-8")).hexdigest()[:8]
        module_name = f"{module_name}_{digest}"
        existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    # The folder is a package, so extension.py can use relative imports (from . import _helpers).
    spec = importlib.util.spec_from_file_location(module_name, entry, submodule_search_locations=[str(folder)])
    module = importlib.util.module_from_spec(spec)
    if info.get("source") == "user":
        _allow_old_names(module)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def failed_message(name, error):
    return (f"The '{name}' extension failed to load: its {ENTRY} raised a Python "
            f"{type(error).__name__}. Check the extension with: {BRANPKG} test {name}")


def member_failed_message(name, member, error):
    return (f"{name}.{member}() failed: the code of the '{name}' extension raised a Python "
            f"{type(error).__name__}. Check the extension with: {BRANPKG} test {name}")


def _guard_member(name, member, function, Error):
    """An extension's function, with a Python exception it does not handle (ImportError, KeyError, OSError, ...)
    turned into Error(fixed text), so a program can catch it and nobody sees a Python traceback. The engines
    already turn PYTHON_RUNTIME_ERRORS and RecursionError into BranLang errors, and the CLI, REPL and web IDE
    report MemoryError, so those pass through."""
    def guarded(args):
        try:
            return function(args)
        except (Error, BranError, RecursionError, MemoryError, *PYTHON_RUNTIME_ERRORS):
            raise
        except (Exception, SystemExit) as e:
            raise Error(member_failed_message(name, member, e)) from None
    return guarded


def load_extension(name, Error, call, is_callable):
    """The members of extension `name` (a fresh dict, aliases applied), for `import "name"`.
    Every problem is raised as Error(fixed plain-English text), so try/catch can catch it."""
    from . import stdlib
    safe = stdlib.is_safe_mode()
    info = find_extension(name, include_user=not safe)
    if info is None:
        raise Error(stdlib.module_not_found_message(name))
    if "error" in info:
        raise Error(info["error"])
    blocked = blocked_capabilities(info, safe)
    if blocked:
        raise Error(blocked_message(name, blocked))
    for pip_name, _ in missing_requirements(info)[:1]:
        raise Error(missing_requirement_message(name, pip_name))
    context = stdlib.ModuleContext(Error, call, is_callable, extension_dir=info["path"], safe_mode=safe)
    try:
        module = _import_entry(info)
        build = getattr(module, "build", None)
        if not callable(build):
            raise Error(f"The '{name}' extension failed to load: its {ENTRY} has no build(ctx) function.")
        members = build(context)
        if not isinstance(members, dict) or not all(isinstance(k, str) for k in members):
            raise Error(f"The '{name}' extension failed to load: build(ctx) must return a dict of members.")
    except BranError:
        raise  # a BranLang error the extension raised on purpose (ctx.Error), or a safe-mode limit
    except RecursionError:
        raise
    except (Exception, SystemExit) as e:  # sys.exit() in an extension must not end the program silently
        raise Error(failed_message(name, e)) from None
    members = {member: _guard_member(name, member, value, Error) if callable(value) else value
               for member, value in members.items()}
    for alias, original in info["aliases"].items():
        if original not in members:
            raise Error(f"The '{name}' extension failed to load: its alias '{alias}' points to "
                        f"'{original}', which build(ctx) does not return.")
        members.setdefault(alias, members[original])
    return members


# ---- .bl libraries ----------------------------------------------------------
def find_library(filename):
    """Where `import "filename"` reads from: the file itself (relative to the current folder) if it
    exists, else $BRANLANG_HOME/libs/<filename> (never in safe mode). None if neither exists."""
    if os.path.isfile(filename):
        return filename
    if _safe_mode():
        return None
    candidate = user_libs_dir() / filename
    if not os.path.isabs(filename) and os.path.isfile(candidate):
        return str(candidate)
    return None


def list_libraries():
    """[(file name, path), ...] for the .bl libraries in $BRANLANG_HOME/libs."""
    try:
        return sorted((p.name, str(p)) for p in user_libs_dir().iterdir() if p.is_file() and p.suffix == ".bl")
    except OSError:
        return []


# ---- cheat sheet --------------------------------------------------------------
def reference_sections(include_user=False):
    """Cheat-sheet sections (the shape of stdlib/reference.py) for the extensions that load here,
    bundled ones by default. Each section also has "extension": True and its "description"."""
    sections = []
    for info in list_extensions(include_user):
        if "error" in info or info.get("shadowed") or not info["reference"]:
            continue
        sections.append({"title": info["name"], "import": f'import "{info["name"]}"',
                         "description": info["description"], "extension": True,
                         "items": [dict(item) for item in info["reference"]]})
    return sections
