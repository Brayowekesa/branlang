# stdlib - built-in modules loaded with `import "name"` (no .bl extension).
#
#   import "math"
#   show(math.sqrt(16), math.pi)
#
# `import "name"` defines one constant global, `name`, holding an object whose
# members are the module's functions and values. Both engines share these modules.
#
# Writing a module: create stdlib/<name>.py with a function
#     def build(ctx): return {"member": value_or_python_function, ...}
# and add it to MODULE_NAMES below. Functions take a single `args` list (like the
# built-ins in natives.py). `ctx` gives:
#     ctx.Error             the engine's error class: raise ctx.Error("message") (try/catch can catch it)
#     ctx.call(fn, args)    call a BranLang function value (lambda, fn, built-in) and get its result
#     ctx.is_callable(v)    whether ctx.call can run v
import importlib
import random
import re
import os
import threading
from contextlib import contextmanager

MODULE_NAMES = ("math", "solve", "stats", "matrix", "plot", "genz", "eng")  # each needs stdlib/<name>.py

# Plain-English names for module functions. Both names work; the English one is
# what the docs, cheat sheet and examples use. (alias -> original member)
ALIASES = {
    "solve": {"roots": "quadratic", "zero": "root", "system": "linear", "slope": "diff",
              "area": "integrate", "simulate": "ode"},
    "stats": {"average": "mean", "middle": "median", "most_common": "mode", "spread": "std",
              "best_fit": "fit_line"},
    "matrix": {"times": "mul", "flip": "transpose", "size": "shape", "length": "norm"},
    "plot": {"graph": "func", "points": "scatter", "bars": "bar", "name": "title"},
    "math": {"degrees": "deg", "radians": "rad", "round_up": "ceil", "round_down": "floor"},
    "eng": {"gravity": "g", "light_speed": "c", "planck": "h", "boltzmann": "k_B",
            "avogadro": "N_A", "electron_charge": "e_charge", "gas_constant": "R"},
}


_ONE_CHART = "Every chart is a picture of its own: call plot.show() after each one."
_FITS = "The axes fit what is drawn. To look at a part, draw only that part."
# Names from Python and MATLAB that no similar name here explains: (module, name) -> what to write.
MEMBER_HINTS = {
    ("math", "ln"): "The natural logarithm is math.log(x).",
    ("math", "nan"): "For a missing value, use null.", ("math", "NaN"): "For a missing value, use null.",
    ("math", "pow"): "For a power, use '**', like: x ** 2",
    ("math", "derivative"): "It is in the solve module: solve.slope",
    ("solve", "derivative"): "Did you mean 'slope'?",
    ("solve", "integral"): "Did you mean 'area'?",
    ("matrix", "determinant"): "Did you mean 'det'?",
    ("stats", "hist"): "To draw how often values occur, use plot.histogram(data).",
    ("stats", "histogram"): "To draw how often values occur, use plot.histogram(data).",
    ("plot", "plot"): "To draw a line, use plot.line(x, y). To draw a function, use plot.graph(f, xmin, xmax).",
    ("plot", "legend"): "Give a label as the last argument, and the legend appears, like: plot.line(x, y, \"speed\")",
    ("plot", "label"): "Give a label as the last argument, and the legend appears, like: plot.line(x, y, \"speed\")",
    ("plot", "pie"): "To compare parts, use plot.bars(labels, values).",
    ("plot", "figure"): _ONE_CHART, ("plot", "subplot"): _ONE_CHART, ("plot", "subplots"): _ONE_CHART,
    ("plot", "xlim"): _FITS, ("plot", "ylim"): _FITS, ("plot", "axis"): _FITS,
    ("plot", "semilogx"): "Call plot.log_x() first, then plot.line(x, y).",
    ("plot", "semilogy"): "Use plot.line(x, y) and plot.log_y().",
    ("plot", "loglog"): "Call plot.log_x() and plot.log_y(), then plot.line(x, y).",
}


class Module(dict):
    """A loaded built-in module: an object whose members are its functions and values.
    Unlike a plain object, reading a member that doesn't exist is an error."""
    def __init__(self, name, members):
        super().__init__(members)
        self.name = name

    def missing_member_message(self, key):
        import difflib
        message = f"Module '{self.name}' has no member '{key}'."
        if (self.name, key) in MEMBER_HINTS: return message + " " + MEMBER_HINTS[self.name, key]
        if self.name == "math" and key in ("abs", "round", "max", "min"):
            return message + f" It needs no module: write {key}(...) without 'math.'."
        if f"random_{key}" in self: return message + f" Did you mean 'random_{key}'?"
        homes = [home for home in ("math", "stats", "solve", "matrix", "plot") if key in member_names(home)]
        if homes and self.name in MODULE_NAMES and self.name not in homes:
            return message + f" It is in the {homes[0]} module: {homes[0]}.{key}"
        close = difflib.get_close_matches(str(key), list(self.keys()), n=1)
        return message + (f" Did you mean '{close[0]}'?" if close else "")


class ModuleContext:
    """What build(ctx) gets. Extensions (extensions.py) also get extension_dir (their folder)
    and safe_mode (whether the run is in the web playground's safe mode)."""
    def __init__(self, Error, call, is_callable, extension_dir=None, safe_mode=None):
        self.Error, self.call, self.is_callable = Error, call, is_callable
        self.extension_dir = extension_dir
        self.safe_mode = is_safe_mode() if safe_mode is None else safe_mode


def is_builtin_module(name):
    return name in MODULE_NAMES


def is_module(name):
    """Whether `import "name"` loads a module: a built-in one, or an extension (extensions.py).
    In safe mode only bundled extensions count."""
    if name in MODULE_NAMES:
        return True
    from .. import extensions
    return extensions.find_extension(name) is not None


def load_module(name, Error, call, is_callable):
    """The members of the built-in module or extension `name`. Both engines use this for
    `import "name"`; problems are raised as Error(plain-English text)."""
    if name in MODULE_NAMES:
        return load(name, Error, call, is_callable)
    from .. import extensions
    return extensions.load_extension(name, Error, call, is_callable)


_member_names = {}

def member_names(module):
    """The names in a built-in module, to help someone who looks for one of them in another place."""
    if module not in _member_names:
        from ..common import BranError
        _member_names[module] = frozenset(load(module, BranError, None, None))
    return _member_names[module]


def math_names():
    """The names in the math module, to help someone who writes sin(x) instead of math.sin(x)."""
    return member_names("math")


def looks_like_module_name(name):
    """`import "name"` with a bare name (no .bl, no folder) means a module or an extension."""
    return re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name) is not None


def module_not_found_message(name):
    """Error text for `import "name"` when there is nothing to load."""
    import difflib
    message = f"Module not found: '{name}'"
    if not looks_like_module_name(name):
        return message
    from .. import extensions
    found = list(MODULE_NAMES) + [n for n in extensions.available_names() if n not in MODULE_NAMES]
    if name.lower() in ("random", "rand"):
        return message + ". Random numbers are in the math module: write import \"math\", then use math.random()"
    close = difflib.get_close_matches(name.lower(), found, n=1, cutoff=0.65)
    hint = f"Did you mean '{close[0]}'? " if close else ""
    return (message + f". There is no built-in module or extension called '{name}'. {hint}"
            "Available: " + ", ".join(found) + f". To import a BranLang file, write its name with .bl, "
            f"like: import \"{name}.bl\"")


def import_file_path(filename, Error):
    """The path `import "filename"` reads a BranLang file from (both engines use this).
    Bare names that are not files get the 'no module or extension' message; safe mode blocks files."""
    if is_safe_mode():
        if looks_like_module_name(filename):
            raise Error(module_not_found_message(filename))
        raise Error(blocked_message(f"Importing a file ('{filename}')"))
    from .. import extensions
    path = extensions.find_library(filename)
    if path is None:
        raise Error(module_not_found_message(filename))
    return path


def read_import_file(filename, Error):
    """The source text of the BranLang file that `import "filename"` runs."""
    path = import_file_path(filename, Error)
    try:
        with open(path, 'r', encoding='utf-8-sig') as f: return f.read()  # -sig: Notepad may add a BOM
    except FileNotFoundError:
        raise Error(f"Module not found: '{filename}'") from None
    except (OSError, ValueError) as e:
        from ..natives import file_problem
        raise Error(f"Cannot import '{filename}': {file_problem(e, path)}") from None


def load(name, Error, call, is_callable):
    """The members of built-in module `name` (a fresh dict each time)."""
    module = importlib.import_module(f".{name}", __name__)
    members = dict(module.build(ModuleContext(Error, call, is_callable)))
    for alias, original in ALIASES.get(name, {}).items():
        members.setdefault(alias, renamed(name, alias, original, members[original], Error))
    return members


def renamed(module, alias, original, member, Error):
    """A built-in module's member under its other name: its own errors say "solve.zero(): ..." to someone who wrote
    solve.zero, not "solve.root(): ..."."""
    if not callable(member):
        return member
    old_name = re.compile(rf"\b{re.escape(module)}\.{re.escape(original)}\b")
    def called(args):
        try:
            return member(args)
        except Error as e:
            # An error that already has a place comes from a function of the program that the member called.
            if type(e) is Error and e.args and isinstance(e.args[0], str) and getattr(e, "line", None) is None:
                e.args = (old_name.sub(f"{module}.{alias}", e.args[0]),) + e.args[1:]
            raise
    return called


# ---- per-run state ---------------------------------------------------------
def reset_run_state():
    """Called at the start of each program run (CLI, web IDE): forget run-level switches."""
    _local.genz = False
    _local.random = None

def random_numbers():
    """The random numbers of this run: every file of the program draws from the same series, so
    math.random_seed(1) also counts for imported files. Each run starts a new, unpredictable one."""
    if getattr(_local, 'random', None) is None:
        _local.random = random.Random()
    return _local.random


def genz_enabled():
    """True after `import "genz"` in the current run: errors are worded playfully."""
    return getattr(_local, 'genz', False)


def enable_genz():
    _local.genz = True


# ---- figures (used by the plot module) -----------------------------------
# A figure is SVG text. By default emit_figure saves it to plot1.svg, plot2.svg, ...
# in the current directory; the web IDE captures figures instead so it can show them.
_local = threading.local()
_saved_count = 0


class capture_figures:
    """with capture_figures() as figures: run(...)  -> figures is a list of SVG strings.
    With limit (characters, used in safe mode), figures are kept until their SVG text adds up to more than
    `limit`; that figure and every later one are dropped, and one note is printed instead, so a program
    that draws huge or endless plots cannot fill the server's memory."""
    def __init__(self, limit=None):
        self.limit = limit

    def __enter__(self):
        self.previous = (getattr(_local, 'figures', None), getattr(_local, 'figure_room', None),
                         getattr(_local, 'figures_cut', False))
        _local.figures, _local.figure_room, _local.figures_cut = [], self.limit, False
        return _local.figures

    def __exit__(self, *exc):
        _local.figures, _local.figure_room, _local.figures_cut = self.previous
        return False


def figures_cut_message(limit):
    return (f"[Plot not shown: the plots add up to more than {limit:,} characters of drawing, which is the most "
            "the web playground (safe mode) shows. Plot fewer points or fewer plots.]")


def is_capturing():
    """Whether figures are being captured (web IDE) rather than saved to files."""
    return getattr(_local, 'figures', None) is not None


def _keep_figure(captured, svg):
    """Add a captured figure, unless that goes over the capture's limit (see capture_figures)."""
    room = getattr(_local, 'figure_room', None)
    if room is not None:
        if getattr(_local, 'figures_cut', False):
            return
        if len(svg) > room:
            _local.figures_cut = True
            print(figures_cut_message(max(0, room) + sum(len(f) for f in captured)))
            return
        _local.figure_room = room - len(svg)
    captured.append(svg)


def emit_figure(svg, filename=None):
    """Show a finished figure. Returns where it went (a file name, or None when captured)."""
    global _saved_count
    captured = getattr(_local, 'figures', None)
    if captured is not None and filename is None:
        _keep_figure(captured, svg)
        return None
    if is_safe_mode():  # safe mode never writes files: a figure is captured or dropped
        if captured is not None:
            _keep_figure(captured, svg)
        return None
    if filename is None:
        _saved_count += 1
        filename = f"plot{_saved_count}.svg"
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(svg)
    return os.path.abspath(filename)


# ---- safe mode (the web playground's sandbox) ------------------------------
# The web IDE turns safe mode on when it may be reachable by other people:
#     with safe_mode(time_limit=5): run(...)
# While it is on, read_file/write_file and importing .bl files raise a normal,
# catchable BranLang error, figures are never written to disk, and both engines
# call limits().tick() on every loop iteration and function call, so a program
# that runs too long stops with a LimitError. The CLI and REPL never turn it on.
import time

from ..common import LimitError


def is_safe_mode():
    """Whether the current run is in safe mode (no files, time limit)."""
    return getattr(_local, 'limits', None) is not None


def limits():
    """The current run's Limits, or None outside safe mode. Engines read it once per run."""
    return getattr(_local, 'limits', None)


def blocked_message(what):
    """Fixed error text for something safe mode turns off, e.g. blocked_message("read_file()")."""
    return (f"{what} is turned off in the web playground (safe mode). "
            "Run BranLang on your own computer to use files.")


def time_limit_message(seconds):
    unit = "second" if seconds == 1 else "seconds"
    return f"The program took longer than {seconds:g} {unit} and was stopped."


class Limits:
    """Counts loop iterations and function calls, and checks the clock every CHECK_EVERY ticks."""
    CHECK_EVERY = 1000

    def __init__(self, time_limit):
        self.time_limit = time_limit
        self.deadline = time.monotonic() + time_limit
        self.countdown = self.CHECK_EVERY

    def tick(self):
        self.countdown -= 1
        if self.countdown <= 0:
            self.countdown = self.CHECK_EVERY
            if time.monotonic() > self.deadline:
                raise LimitError(time_limit_message(self.time_limit))


class safe_mode:
    """with safe_mode(time_limit=5): run(...)  -> the run is sandboxed (see above)."""
    def __init__(self, time_limit=5.0):
        self.time_limit = time_limit

    def __enter__(self):
        self.previous = getattr(_local, 'limits', None)
        _local.limits = Limits(self.time_limit)
        return _local.limits

    def __exit__(self, *exc):
        _local.limits = self.previous
        return False


# ---- live updates (used by the monitor extension) --------------------------
# The web IDE's live run (/run_live) shows charts while the program is still running:
#     with capture_live(send, stop): run(...)
# send(event) receives each live update, a dict that json.dumps can write. Code that sends
# updates in batches registers a flush function with on_live_finish(); capture_live calls them
# when the run ends, so the last batch is never lost. stop is a threading.Event set when the
# person presses Stop; stop_requested() tells long-running members (monitor.add, monitor.watch)
# to end the program with STOPPED_MESSAGE. The CLI and REPL never turn live updates on.
STOPPED_MESSAGE = "The program was stopped."


class capture_live:
    """with capture_live(send, stop=None): run(...)  -> send(event) gets every live update."""
    def __init__(self, send, stop=None):
        self.send, self.stop = send, stop

    def __enter__(self):
        self.previous = (getattr(_local, 'live', None), getattr(_local, 'live_stop', None),
                         getattr(_local, 'live_flush', None))
        _local.live, _local.live_stop, _local.live_flush = self.send, self.stop, []
        return self

    def __exit__(self, *exc):
        for flush in _local.live_flush:
            try:
                flush()
            except Exception:
                pass  # the program has finished; a lost last batch must not hide its result
        _local.live, _local.live_stop, _local.live_flush = self.previous
        return False


def is_live():
    """Whether live updates are being sent (the web IDE's live run)."""
    return getattr(_local, 'live', None) is not None


def emit_live(event):
    """Send one live update. Returns False (and does nothing) when nobody is listening."""
    send = getattr(_local, 'live', None)
    if send is None:
        return False
    send(event)
    return True


def on_live_finish(flush):
    """Call flush() when the live run ends (only while live updates are on)."""
    flushers = getattr(_local, 'live_flush', None)
    if flushers is not None and flush not in flushers:
        flushers.append(flush)


def stop_requested():
    """True once the person watching a live run pressed Stop."""
    stop = getattr(_local, 'live_stop', None)
    return bool(stop is not None and stop.is_set())


class StopCheck:
    """What the engines tick during a live run that can be stopped (the web IDE's full mode, liverun.py):
    on every tick it looks at the Stop flag (Event.is_set() costs almost nothing, and a loop whose every pass
    does a lot of built-in work must still stop at once) and ends the program with STOPPED_MESSAGE, which
    try/catch cannot catch. It also ticks the safe-mode Limits when there are any."""
    def __init__(self, stop, inner=None):
        self.stop, self.inner = stop, inner

    def tick(self):
        if self.inner is not None:
            self.inner.tick()
        if self.stop.is_set():
            raise LimitError(STOPPED_MESSAGE)


def check_time():
    """For members with long calculations of their own, now and then (once per row of a matrix, ...): ends the
    program when Stop was pressed (STOPPED_MESSAGE) or, in safe mode, when its time is up."""
    if stop_requested():
        raise LimitError(STOPPED_MESSAGE)
    run_limits = limits()
    if run_limits is not None and time.monotonic() > run_limits.deadline:
        raise LimitError(time_limit_message(run_limits.time_limit))


def sleep_until(target):
    """Wait until time.monotonic() reaches target, for members that run in real time (monitor.watch,
    daq.record). Ends the program when Stop is pressed (STOPPED_MESSAGE) and, in safe mode, when the wait
    would pass the time limit."""
    run_limits = limits()
    while True:
        if stop_requested():
            raise LimitError(STOPPED_MESSAGE)
        now = time.monotonic()
        if now >= target:
            return
        if run_limits is not None and target > run_limits.deadline:
            time.sleep(max(0.0, run_limits.deadline - now))
            raise LimitError(time_limit_message(run_limits.time_limit))
        time.sleep(min(0.1, target - now))


@contextmanager
def in_safe_mode_of(run_limits):
    """For a thread that an extension started: BranLang code it calls gets the safe mode of the program it
    belongs to (run_limits: that run's limits(), None outside safe mode), so files stay blocked there too."""
    before = getattr(_local, 'limits', None)
    _local.limits = run_limits
    try:
        yield
    finally:
        _local.limits = before


def run_ticker():
    """What the engines call tick() on for every loop iteration and function call, or None when nothing
    needs it: the safe-mode Limits (time limit), a StopCheck when the run can be stopped, or both.
    Engines read it once per run, like limits()."""
    stop = getattr(_local, 'live_stop', None)
    if stop is None:
        return limits()
    return StopCheck(stop, limits())


class LimitedOutput:
    """A stdout replacement that keeps at most `limit` characters and drops the rest,
    so a program that prints forever cannot fill the server's memory."""
    def __init__(self, limit):
        self.limit, self.parts, self.size, self.truncated = limit, [], 0, False

    def write(self, text):
        room = self.limit - self.size
        if len(text) > room:
            text, self.truncated = text[:max(room, 0)], True
        if text:
            self.parts.append(text)
            self.size += len(text)
        return len(text)

    def flush(self):
        pass

    def getvalue(self):
        text = "".join(self.parts)
        if self.truncated:
            if text and not text.endswith("\n"):
                text += "\n"
            text += (f"[Output cut off: the program printed more than {self.limit:,} characters, "
                     "which is the most the web playground (safe mode) shows.]\n")
        return text
