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
import os
import threading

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


class Module(dict):
    """A loaded built-in module: an object whose members are its functions and values.
    Unlike a plain object, reading a member that doesn't exist is an error."""
    def __init__(self, name, members):
        super().__init__(members)
        self.name = name

    def missing_member_message(self, key):
        import difflib
        message = f"Module '{self.name}' has no member '{key}'."
        close = difflib.get_close_matches(str(key), list(self.keys()), n=1)
        return message + (f" Did you mean '{close[0]}'?" if close else "")


class ModuleContext:
    def __init__(self, Error, call, is_callable):
        self.Error, self.call, self.is_callable = Error, call, is_callable


def is_builtin_module(name):
    return name in MODULE_NAMES


def load(name, Error, call, is_callable):
    """The members of built-in module `name` (a fresh dict each time)."""
    module = importlib.import_module(f"stdlib.{name}")
    members = dict(module.build(ModuleContext(Error, call, is_callable)))
    for alias, original in ALIASES.get(name, {}).items():
        members.setdefault(alias, members[original])
    return members


# ---- per-run state ---------------------------------------------------------
def reset_run_state():
    """Called at the start of each program run (CLI, web IDE): forget run-level switches."""
    _local.genz = False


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
    """with capture_figures() as figures: run(...)  -> figures is a list of SVG strings."""
    def __enter__(self):
        self.previous = getattr(_local, 'figures', None)
        _local.figures = []
        return _local.figures

    def __exit__(self, *exc):
        _local.figures = self.previous
        return False


def is_capturing():
    """Whether figures are being captured (web IDE) rather than saved to files."""
    return getattr(_local, 'figures', None) is not None


def emit_figure(svg, filename=None):
    """Show a finished figure. Returns where it went (a file name, or None when captured)."""
    global _saved_count
    captured = getattr(_local, 'figures', None)
    if captured is not None and filename is None:
        captured.append(svg)
        return None
    if filename is None:
        _saved_count += 1
        filename = f"plot{_saved_count}.svg"
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(svg)
    return os.path.abspath(filename)
