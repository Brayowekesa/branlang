# stdlib/plot.py - simple charts as SVG, no extra libraries needed.
#
#   import "plot"
#   plot.func(fn(x) => x * x, -3, 3, "x squared")
#   plot.title("A parabola")
#   plot.show()            # command line: saves plot1.svg; web IDE: shows the chart
#
# Everything draws onto one "current figure". show() or save() finishes it and
# starts a fresh one; clear() throws it away.
import math
import os
import re
from bisect import bisect_right
from fractions import Fraction
from html import escape

from .. import stdlib
from ..common import to_text
from ..natives import file_problem, type_name
from .solve import as_written

WIDTH, HEIGHT = 640, 420
MAX_BARS = 200  # of a histogram
SAMPLES = 200  # plot.func evaluates the function at SAMPLES + 1 evenly spaced x values

# Categorical colours, always used in this order (validated for colour-blind separation).
COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
INK, INK_SOFT = "#191919", "#666666"
GRID, AXIS, ZERO = "#e7e7e7", "#c2c2c2", "#9a9a9a"
GRID_SOFT = "#f3f3f3"  # the lines between the powers of ten on a logarithmic axis
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_finite_number(v):
    return _is_number(v) and math.isfinite(v)


_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _x(text):
    """Escape user text for XML (attributes and element content). Characters that XML does not
    allow at all, such as \\0, are left out: with them no program could open the picture."""
    return escape(_NOT_XML.sub("", str(text)), quote=True)


def _num_text(v):
    """How a data value (e.g. a bar label) reads, matching BranLang's own show()."""
    return str(v)


# ---- axis ticks ---------------------------------------------------------------
def _nice_step(span, target):
    """A 1, 2 or 5 times a power of ten step giving about `target` intervals."""
    raw = span / max(target, 1)
    power = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * power * 1.0000001:
            return m * power
    return 10 * power


def _pad_flat(lo, hi):
    """Give a zero-width range (one point, or all values equal) some room. Values that differ only by
    rounding noise (0.3 and 0.30000000000000004) count as equal: axis labels could not tell them apart."""
    if hi - lo > 1e-14 * max(abs(lo), abs(hi)):
        return lo, hi
    pad = abs(lo) * 0.1 if lo != 0 else 1.0
    return lo - pad, hi + pad


def _ticks(lo, hi, target, snap):
    """(axis_lo, axis_hi, ticks, step). With snap the axis grows to whole steps."""
    lo, hi = _pad_flat(lo, hi)
    step = _nice_step(hi - lo, target)
    if snap:
        lo = math.floor(lo / step + 1e-9) * step
        hi = math.ceil(hi / step - 1e-9) * step
    first = math.ceil(lo / step - 1e-9)
    ticks = []
    k = first
    while k * step <= hi + step * 1e-9:
        ticks.append(k * step)
        k += 1
    return lo, hi, ticks, step


def _tick_text(v, step):
    if v == 0 or abs(v) < step * 1e-9:
        return "0"
    big = max(abs(v), step)
    if big >= 1e6 or step < 1e-4:
        # Enough digits to tell neighbouring ticks apart: 1.000002e6 and 1.000004e6, not 1e6 twice.
        digits = math.floor(math.log10(big)) - math.floor(math.log10(step) + 1e-9) + 1
        text = f"{v:.{min(max(digits, 3), 15)}g}"
        return text.replace("e+0", "e").replace("e+", "e").replace("e-0", "e-")
    decimals = max(0, -math.floor(math.log10(step) + 1e-9))
    return f"{v:.{decimals}f}"


# ---- histograms ------------------------------------------------------------------
def _edges(values, bars):
    """Where the bars of a histogram start, and where the last one ends. Without a number of bars the edges are
    round numbers, and a few different whole numbers (dice, marks) get one bar each, in the middle above the number."""
    lo, hi = min(values), max(values)
    whole = all(v == int(v) for v in values)
    if bars is None and whole and hi - lo <= 20:
        return [int(lo) + i - 0.5 for i in range(int(hi - lo) + 2)]
    lo, hi = _pad_flat(lo, hi)
    if bars is not None:
        start, step = as_written(lo), (as_written(hi) - as_written(lo)) / bars
        return [float(start + step * i) for i in range(bars + 1)]
    wanted = (hi - lo) / (math.ceil(math.log2(len(values))) + 1)  # Sturges' rule
    power = math.floor(math.log10(wanted))
    step = min((Fraction(m) * Fraction(10) ** power for m in (1, 2, 5, 10)), key=lambda s: abs(math.log(s / Fraction(wanted))))
    if whole:
        step = max(step, Fraction(1))
    first, last = math.floor(as_written(lo) / step), math.ceil(as_written(hi) / step)
    return [float(step * i) for i in range(first, last + 1)]


# ---- logarithmic axes: the ends are powers of ten (2 is 100), the ticks are values ----
def _log_range(values, snap):
    """The ends of the axis for these values. With snap it grows to whole powers of ten."""
    lo, hi = math.log10(min(values)), math.log10(max(values))
    if snap:
        lo, hi = math.floor(lo + 1e-9), math.ceil(hi - 1e-9)
        return (lo, hi) if lo < hi else (lo - 1, hi + 1)
    return (lo, hi) if hi - lo > 1e-9 else (lo - 0.5, hi + 0.5)


def _log_ticks(lo, hi, target):
    """(ticks, their texts, the lines in between): powers of ten, or also 2 and 5 times them on a short axis."""
    def between(factors):
        values = [float(f"{m}e{k}") for k in range(max(math.floor(lo), -307), min(math.ceil(hi), 308) + 1)
                  for m in factors if m == 1 or k < 308]
        return [v for v in values if lo - 1e-9 <= math.log10(v) <= hi + 1e-9]
    powers = between((1,))
    if len(powers) > target:  # many powers of ten: label every second one, every third one, ...
        every = next(n for n in (2, 3, 5, 10, 20, 50, 100, 200, 500) if len(powers) <= n * target)
        ticks = [v for v in powers if round(math.log10(v)) % every == 0]
        return ticks, [_log_text(v) for v in ticks], powers if len(powers) <= 50 else []
    ticks = powers if len(powers) >= 3 else between((1, 2, 5))
    if len(ticks) < 2:  # a small part of one power of ten, such as 11 to 14
        _, _, ticks, step = _ticks(10 ** lo, 10 ** hi, target, snap=False)
        return ticks, [_tick_text(v, step) for v in ticks], []
    return ticks, [_log_text(v) for v in ticks], between(range(1, 10))


def _log_text(v):
    power = math.floor(math.log10(v) + 1e-9)
    if -4 <= power < 6:
        return f"{v:.{max(0, -power)}f}"
    return f"{round(v / 10.0 ** power)}e{power}"


def _text_width(text, size=12):
    """Rough rendered width of text in px (no font metrics available)."""
    return len(str(text)) * size * 0.58


# ---- figure state ---------------------------------------------------------------
class Figure:
    def __init__(self):
        self.series = []  # dicts: kind ('line' | 'scatter' | 'bar'), label, ...
        self.title = self.xlabel = self.ylabel = None
        self.grid = True
        self.log_x = self.log_y = False

    def kinds(self):
        return {s["kind"] for s in self.series}


def build(ctx):
    Error = ctx.Error
    state = {"figure": Figure()}

    def fig():
        return state["figure"]

    # ---- argument checks ----
    def check_count(name, args, low, high, usage):
        if not low <= len(args) <= high:
            raise Error(f"plot.{name}() takes {usage}.")

    def text_arg(name, value, what):
        if isinstance(value, str):
            return value
        if _is_number(value):
            return _num_text(value)
        raise Error(f"plot.{name}(): the {what} must be a string, not {type_name(value)}.")

    def numbers(name, value, what):
        if not isinstance(value, list):
            raise Error(f"plot.{name}(): {what} must be an array of numbers, not {type_name(value)}.")
        for i, v in enumerate(value):
            if not _is_number(v):
                found = "null" if v is None else f"{type_name(v)} '{to_text(v)}'"
                raise Error(f"plot.{name}(): {what}[{i}] is {found}, but every item must be a number.")
            if not math.isfinite(v):
                raise Error(f"plot.{name}(): {what}[{i}] is {v}; plots need finite numbers.")
        return [float(v) for v in value]

    def xy(name, args):
        check_count(name, args, 2, 3, "an x array, a y array and an optional label: "
                                      f"plot.{name}(x, y) or plot.{name}(x, y, \"label\")")
        xs, ys = numbers(name, args[0], "x"), numbers(name, args[1], "y")
        if len(xs) != len(ys):
            raise Error(f"plot.{name}(): x has {len(xs)} values but y has {len(ys)}; they must be the same length.")
        if not xs:
            raise Error(f"plot.{name}(): the arrays are empty, so there is nothing to draw.")
        label = text_arg(name, args[2], "label") if len(args) == 3 and args[2] is not None else None
        return xs, ys, label

    def add(name, series):
        kinds = fig().kinds()
        if kinds and (("bar" in kinds) != (series["kind"] == "bar")):
            raise Error(f"plot.{name}(): a bar chart can't share a figure with lines, points or a histogram. "
                        "Call plot.show() (or plot.clear()) first to start a new figure.")
        if "histogram" in kinds and series["kind"] == "histogram":
            raise Error(f"plot.{name}(): a figure can hold only one histogram. "
                        "Call plot.show() (or plot.clear()) first to start a new figure.")
        if len(fig().series) >= len(COLORS):
            raise Error(f"plot.{name}(): a figure can hold at most {len(COLORS)} series.")
        fig().series.append(series)

    # ---- plotting functions ----
    def line(args):
        xs, ys, label = xy("line", args)
        add("line", {"kind": "line", "segments": [list(zip(xs, ys))], "label": label})

    def scatter(args):
        xs, ys, label = xy("scatter", args)
        add("scatter", {"kind": "scatter", "points": list(zip(xs, ys)), "label": label})

    def bar(args):
        check_count("bar", args, 2, 3, "an array of labels, an array of values and an optional series label: "
                                       "plot.bar(labels, values)")
        labels, raw_values = args[0], args[1]
        if not isinstance(labels, list):
            raise Error(f"plot.bar(): labels must be an array, not {type_name(labels)}.")
        names = [text_arg("bar", v, f"label at position {i}") for i, v in enumerate(labels)]
        values = numbers("bar", raw_values, "values")
        if len(names) != len(values):
            raise Error(f"plot.bar(): got {len(names)} label(s) but {len(values)} value(s); there must be one value per label.")
        if not names:
            raise Error("plot.bar(): the arrays are empty, so there is nothing to draw.")
        for s in fig().series:
            if s["kind"] == "bar" and s["categories"] != names:
                raise Error("plot.bar(): every bar series in one figure needs the same labels in the same order.")
        label = text_arg("bar", args[2], "series label") if len(args) == 3 and args[2] is not None else None
        add("bar", {"kind": "bar", "categories": names, "values": values, "label": label})

    def histogram(args):
        check_count("histogram", args, 1, 3, "an array of numbers, and optionally how many bars and a label: "
                                             "plot.histogram(data) or plot.histogram(data, 10, \"label\")")
        values = numbers("histogram", args[0], "data")
        if not values:
            raise Error("plot.histogram(): the array is empty, so there is nothing to draw.")
        bars = args[1] if len(args) > 1 else None
        if bars is not None and not (_is_finite_number(bars) and bars == int(bars) and 1 <= bars <= MAX_BARS):
            raise Error(f"plot.histogram(): the number of bars must be a whole number from 1 to {MAX_BARS}, "
                        f"not {to_text(bars) if _is_number(bars) else type_name(bars)}.")
        label = text_arg("histogram", args[2], "label") if len(args) == 3 and args[2] is not None else None
        if not math.isfinite(max(values) - min(values)):
            raise Error("plot.histogram(): the values are too large to draw.")
        try:
            edges = _edges(values, None if bars is None else int(bars))
        except (OverflowError, ValueError, ZeroDivisionError):  # steps smaller than the smallest number there is
            raise Error("plot.histogram(): the values are too close together to draw.") from None
        counts = [0] * (len(edges) - 1)
        for v in values:  # a value on the border of two bars counts for the right one, except at the very end
            counts[min(max(bisect_right(edges, v) - 1, 0), len(counts) - 1)] += 1
        outline = [(edges[0], 0.0)]
        for i, n in enumerate(counts):
            outline += [(edges[i], float(n)), (edges[i + 1], float(n))]
        add("histogram", {"kind": "histogram", "edges": edges, "counts": counts, "label": label,
                          "segments": [outline + [(edges[-1], 0.0)]]})

    def func(args):
        check_count("func", args, 3, 4, "a function, xmin, xmax and an optional label: "
                                        "plot.func(fn(x) => x * x, -5, 5)")
        f, xmin, xmax = args[0], args[1], args[2]
        if not ctx.is_callable(f):
            raise Error(f"plot.func(): the first argument must be a function, not {type_name(f)}.")
        if not (_is_finite_number(xmin) and _is_finite_number(xmax)):
            raise Error("plot.func(): xmin and xmax must be numbers.")
        if not xmin < xmax:
            raise Error(f"plot.func(): xmin ({xmin}) must be smaller than xmax ({xmax}).")
        if not math.isfinite(xmax - xmin):
            raise Error("plot.func(): xmin and xmax are too far apart to draw.")
        label = text_arg("func", args[3], "label") if len(args) == 4 and args[3] is not None else None
        log_x = fig().log_x
        if log_x and xmin <= 0:
            raise Error(f"plot.func(): xmin must be more than 0 on a logarithmic x axis, but it is {xmin}.")
        segments, current, first_problem = [], [], None
        for i in range(SAMPLES + 1):
            if log_x and 0 < i < SAMPLES:  # as many points from 1 to 10 as from 100 to 1000
                part = i / SAMPLES
                x = min(max(10 ** (math.log10(xmin) * (1 - part) + math.log10(xmax) * part), xmin), xmax)
            else:
                x = xmin + (xmax - xmin) * i / SAMPLES
            try:
                y = ctx.call(f, [x])
                ok = _is_finite_number(y)
                if not ok and first_problem is None:
                    first_problem = f"it returned {type_name(y)} '{to_text(y)}' at x = {x:g}"
            except stdlib.LimitError:
                raise  # the web playground's time limit stops the program, it is not a bad point
            except Exception as e:  # a point the function can't handle: leave a gap
                ok = False
                if first_problem is None:
                    first_problem = f"at x = {x:g}: {e}"
            if ok:
                current.append((float(x), float(y)))
            elif current:
                segments.append(current)
                current = []
        if current:
            segments.append(current)
        if not segments:
            raise Error(f"plot.func(): the function gave no numbers between {xmin} and {xmax} ({first_problem}).")
        add("func", {"kind": "line", "segments": segments, "label": label, "function": True})

    def setter(name, key):
        def set_text(args):
            check_count(name, args, 1, 1, f"one string: plot.{name}(\"text\")")
            setattr(fig(), key, None if args[0] is None else text_arg(name, args[0], "text"))
        return set_text

    def grid(args):
        check_count("grid", args, 0, 1, "true or false: plot.grid(false)")
        if args and not isinstance(args[0], bool):
            raise Error(f"plot.grid() takes true or false, not {type_name(args[0])}.")
        fig().grid = args[0] if args else True

    def log_axis(name):
        def switch(args):
            check_count(name, args, 0, 1, f"nothing, or true or false: plot.{name}()")
            if args and not isinstance(args[0], bool):
                raise Error(f"plot.{name}() takes true or false, not {type_name(args[0])}.")
            on = args[0] if args else True
            if name == "log_x" and on != fig().log_x and any(s.get("function") for s in fig().series):
                raise Error("plot.log_x() must come before plot.graph(), because a curve needs other x values on a logarithmic axis.")
            setattr(fig(), name, on)
        return switch

    def check_log(name, figure):
        """What a logarithmic axis can't show is an error. Only a function's curve gets a gap there, as it does
        where the function fails."""
        if not (figure.log_x or figure.log_y):
            return
        if "bar" in figure.kinds():
            raise Error(f"plot.{name}(): a bar chart can't have a logarithmic axis, because bars start at 0 and that axis "
                        "has no 0. Use plot.points or plot.line.")
        if "histogram" in figure.kinds():
            raise Error(f"plot.{name}(): a histogram can't have a logarithmic axis, because its bars start at 0 and that "
                        "axis has no 0.")
        for s in figure.series:
            if s.get("function") and figure.log_y:
                parts = [[]]
                for segment in s["segments"]:
                    for x, y in segment:
                        if y > 0:
                            parts[-1].append((x, y))
                        elif parts[-1]:
                            parts.append([])
                    parts.append([])
                s["segments"] = [part for part in parts if part]
                if not s["segments"]:
                    raise Error(f"plot.{name}(): the function is never more than 0, so a logarithmic y axis can't show it.")
            for segment in s.get("segments", [s.get("points")]):
                for point in segment:
                    for axis, on, v in (("x", figure.log_x, point[0]), ("y", figure.log_y, point[1])):
                        if on and v <= 0:
                            raise Error(f"plot.{name}(): a logarithmic {axis} axis can only show numbers above 0, but one "
                                        f"of the {axis} values is {v:g}. Leave those values out, or leave out plot.log_{axis}().")

    # ---- finishing a figure ----
    def finished_svg(name):
        if not fig().series:
            raise Error(f"plot.{name}(): there is nothing to {name} yet. Draw something first with "
                        "plot.line, plot.scatter, plot.bar, plot.histogram or plot.func.")
        figure, state["figure"] = fig(), Figure()
        check_log(name, figure)
        try:
            svg = render(figure)
        except (OverflowError, ValueError):  # an axis would run past the largest number there is (1.8e308)
            raise Error(f"plot.{name}(): the values are too large to draw.") from None
        return svg

    def show(args):
        check_count("show", args, 0, 0, "no arguments")
        where = stdlib.emit_figure(finished_svg("show"))
        if where is not None:
            print(f"Plot saved to {where}")

    def save(args):
        check_count("save", args, 1, 1, "one file name ending in .svg: plot.save(\"chart.svg\")")
        filename = args[0]
        if not isinstance(filename, str) or not filename.strip():
            raise Error("plot.save() takes a file name ending in .svg, e.g. plot.save(\"chart.svg\").")
        if os.path.splitext(filename)[1].lower() != ".svg":
            raise Error(f"plot.save(): '{filename}' must end in .svg (plots are saved as SVG images).")
        svg = finished_svg("save")
        if stdlib.is_safe_mode():  # web playground: no files, so show the plot instead
            stdlib.emit_figure(svg)
            print(f"Saving files is turned off in the web playground (safe mode), "
                  f"so '{filename}' was not saved. The plot is shown instead.")
            return
        try:
            stdlib.emit_figure(svg, filename)
        except (OSError, ValueError) as e:
            raise Error(f"plot.save(): could not write '{filename}': {file_problem(e, filename)}") from None
        print(f"Plot saved to {filename}")
        if stdlib.is_capturing():  # web IDE: show it too
            stdlib.emit_figure(svg)

    def clear(args):
        check_count("clear", args, 0, 0, "no arguments")
        state["figure"] = Figure()

    return {
        "line": line, "scatter": scatter, "bar": bar, "func": func, "histogram": histogram,
        "title": setter("title", "title"), "xlabel": setter("xlabel", "xlabel"),
        "ylabel": setter("ylabel", "ylabel"), "grid": grid,
        "log_x": log_axis("log_x"), "log_y": log_axis("log_y"),
        "show": show, "save": save, "clear": clear,
    }


# ---- drawing ----------------------------------------------------------------------
def _f(v):
    """Compact coordinate text."""
    return f"{v:.2f}".rstrip("0").rstrip(".")


def render(figure):
    """The figure as a standalone SVG document."""
    series = figure.series
    is_bar = series[0]["kind"] == "bar"
    counting = any(s["kind"] == "histogram" for s in series)
    ylabel = "count" if counting and figure.ylabel is None else figure.ylabel
    log_x, log_y = figure.log_x, figure.log_y
    out = []

    # Data ranges.
    if is_bar:
        categories = series[0]["categories"]
        all_y = [v for s in series for v in s["values"]] + [0.0]
        ylo, yhi, yticks, ystep = _ticks(min(all_y), max(all_y), 6, snap=True)
    else:
        pts = [p for s in series for seg in s.get("segments", [s.get("points")]) for p in seg]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if log_y:
            ylo, yhi = _log_range(ys, snap=True)
            ys = [math.log10(y) for y in ys]
        else:
            # Up to 6 steps, and for a histogram no halves: 1.5 values can't fall in a bar.
            ylo, yhi, yticks, ystep = _ticks(min(ys), max(ys), min(6, max(1, int(max(ys)))) if counting else 6, snap=True)
        # Leave a little room so a line or point at the very top/bottom isn't hidden by the frame.
        margin = (yhi - ylo) * 0.04
        if min(ys) - ylo < margin * 0.5 and not (counting and min(ys) >= 0): ylo -= margin
        if yhi - max(ys) < margin * 0.5: yhi += margin
        only_lines = all(s["kind"] == "line" for s in series)
        xmin, xmax = _log_range(xs, snap=False) if log_x else (min(xs), max(xs))
        data_crosses_x0 = xmin < 0 < xmax and not log_x
        if not only_lines or xmin == xmax:  # points: keep markers off the frame
            if not log_x:
                xmin, xmax = _pad_flat(xmin, xmax)
            margin = (xmax - xmin) * 0.05
            xmin, xmax = xmin - margin, xmax + margin
        xlo, xhi = (xmin, xmax) if log_x else _ticks(xmin, xmax, 7, snap=False)[:2]

    # Layout.
    ybetween = []
    if log_y:
        yticks, ytexts, ybetween = _log_ticks(ylo, yhi, 7)
    else:
        ytexts = [_tick_text(t, ystep) for t in yticks]
    left = 16 + max(_text_width(t) for t in ytexts) + 10
    if ylabel:
        left += 22
    top = 50 if figure.title else 22
    rotate = False
    bottom = 34
    if is_bar:
        band = (WIDTH - left - 24) / len(categories)
        rotate = max(_text_width(c) for c in categories) > band - 6
        if rotate:
            longest = max(_text_width(c[:18]) for c in categories)
            bottom = 22 + longest * 0.72
    if figure.xlabel:
        bottom += 22
    right = 24
    pw, ph = WIDTH - left - right, HEIGHT - top - bottom

    def sy(v): return top + ph - ((math.log10(v) if log_y else v) - ylo) / (yhi - ylo) * ph

    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
               f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="{FONT}" font-size="12">')
    if figure.title:
        out.append(f'<title>{_x(figure.title)}</title>')
    out.append(f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>')
    out.append(f'<defs><clipPath id="plot-area"><rect x="{_f(left)}" y="{top}" width="{_f(pw)}" '
               f'height="{_f(ph)}"/></clipPath></defs>')

    # Grid and y ticks.
    for y in map(sy, ybetween):
        if figure.grid and y < top + ph - 0.5:
            out.append(f'<line x1="{_f(left)}" y1="{_f(y)}" x2="{_f(left + pw)}" y2="{_f(y)}" stroke="{GRID_SOFT}"/>')
    for t, text in zip(yticks, ytexts):
        y = sy(t)
        if figure.grid and (y < top + ph - 0.5 if log_y else t != ylo):
            out.append(f'<line x1="{_f(left)}" y1="{_f(y)}" x2="{_f(left + pw)}" y2="{_f(y)}" stroke="{GRID}"/>')
        out.append(f'<text x="{_f(left - 8)}" y="{_f(y)}" text-anchor="end" dominant-baseline="middle" '
                   f'fill="{INK_SOFT}">{text}</text>')

    if is_bar:
        band = pw / len(categories)
        group = band * 0.72
        width = group / len(series)
        base = sy(0)
        for ci, name in enumerate(categories):
            cx = left + band * (ci + 0.5)
            short = name if len(name) <= 18 else name[:17] + "…"
            if rotate:
                ty = top + ph + 12
                out.append(f'<text x="{_f(cx)}" y="{_f(ty)}" text-anchor="end" fill="{INK_SOFT}" '
                           f'transform="rotate(-40 {_f(cx)} {_f(ty)})">{_x(short)}</text>')
            else:
                out.append(f'<text x="{_f(cx)}" y="{_f(top + ph + 18)}" text-anchor="middle" '
                           f'fill="{INK_SOFT}">{_x(short)}</text>')
            for si, s in enumerate(series):
                v = s["values"][ci]
                x0 = cx - group / 2 + width * si + 1
                y0, y1 = sorted((sy(v), base))
                tip = f'{s["label"] + ": " if s["label"] else ""}{name} = {_num_text(v)}'
                out.append(f'<rect x="{_f(x0)}" y="{_f(y0)}" width="{_f(max(width - 2, 1))}" '
                           f'height="{_f(max(y1 - y0, 0.5))}" rx="2" fill="{COLORS[si]}">'
                           f'<title>{_x(tip)}</title></rect>')
        if ylo < 0 < yhi:
            out.append(f'<line x1="{_f(left)}" y1="{_f(base)}" x2="{_f(left + pw)}" y2="{_f(base)}" '
                       f'stroke="{ZERO}"/>')
    else:
        def sx(v): return left + ((math.log10(v) if log_x else v) - xlo) / (xhi - xlo) * pw
        for target in (7, 5, 4, 3, 2):  # fewer ticks when long labels (times in milliseconds) would overlap
            if log_x:
                xticks, xtexts, xbetween = _log_ticks(xlo, xhi, target)
                ends = [(sx(t) - _text_width(text) / 2, sx(t) + _text_width(text) / 2) for t, text in zip(xticks, xtexts)]
                if all(a[1] + 6 <= b[0] for a, b in zip(ends, ends[1:])):
                    break
                continue
            _, _, xticks, xstep = _ticks(xmin, xmax, target, snap=False)
            xtexts = [_tick_text(t, xstep) for t in xticks]
            if max(map(_text_width, xtexts), default=0) + 6 <= xstep / (xhi - xlo) * pw:
                break
        for x in map(sx, xbetween if log_x and figure.grid else []):
            if x - left > 0.5:
                out.append(f'<line x1="{_f(x)}" y1="{top}" x2="{_f(x)}" y2="{_f(top + ph)}" stroke="{GRID_SOFT}"/>')
        for t, text in zip(xticks, xtexts):
            x = sx(t)
            if figure.grid and abs(x - left) > 0.5:
                out.append(f'<line x1="{_f(x)}" y1="{top}" x2="{_f(x)}" y2="{_f(top + ph)}" stroke="{GRID}"/>')
            out.append(f'<line x1="{_f(x)}" y1="{_f(top + ph)}" x2="{_f(x)}" y2="{_f(top + ph + 4)}" '
                       f'stroke="{AXIS}"/>')
            out.append(f'<text x="{_f(x)}" y="{_f(top + ph + 18)}" text-anchor="middle" '
                       f'fill="{INK_SOFT}">{text}</text>')
        # Zero lines: the x axis (y = 0) and the y axis (x = 0) when they fall inside.
        if ylo < 0 < yhi and not log_y:
            out.append(f'<line x1="{_f(left)}" y1="{_f(sy(0))}" x2="{_f(left + pw)}" y2="{_f(sy(0))}" '
                       f'stroke="{ZERO}"/>')
        if data_crosses_x0:
            out.append(f'<line x1="{_f(sx(0))}" y1="{top}" x2="{_f(sx(0))}" y2="{_f(top + ph)}" '
                       f'stroke="{ZERO}"/>')
        out.append('<g clip-path="url(#plot-area)">')
        # A histogram first, lines on top of it, then points on top of them; colours stay in series order.
        order = sorted(range(len(series)), key=lambda i: ("histogram", "line", "scatter").index(series[i]["kind"]))
        for si in order:
            s = series[si]
            color = COLORS[si]
            if s["kind"] == "histogram":
                for x0, x1, n in zip(s["edges"], s["edges"][1:], s["counts"]):
                    if n:
                        out.append(f'<rect x="{_f(sx(x0) + 0.75)}" y="{_f(sy(n))}" width="{_f(max(sx(x1) - sx(x0) - 1.5, 0.5))}" '
                                   f'height="{_f(sy(0) - sy(n))}" fill="{color}" fill-opacity="0.85">'
                                   f'<title>{x0:.12g} to {x1:.12g}: {n}</title></rect>')
            elif s["kind"] == "line":
                for seg in s["segments"]:
                    if len(seg) == 1:
                        x, y = seg[0]
                        out.append(f'<circle cx="{_f(sx(x))}" cy="{_f(sy(y))}" r="2.5" fill="{color}"/>')
                        continue
                    path = " ".join(f"{_f(sx(x))},{_f(sy(y))}" for x, y in seg)
                    out.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2" '
                               f'stroke-linejoin="round" stroke-linecap="round"/>')
            else:
                for x, y in s["points"]:
                    out.append(f'<circle cx="{_f(sx(x))}" cy="{_f(sy(y))}" r="4" fill="{color}" '
                               f'stroke="#ffffff" stroke-width="1.5"><title>({x:g}, {y:g})</title></circle>')
        out.append('</g>')

    # Frame: baseline and left axis.
    out.append(f'<line x1="{_f(left)}" y1="{_f(top + ph)}" x2="{_f(left + pw)}" y2="{_f(top + ph)}" '
               f'stroke="{AXIS}"/>')
    out.append(f'<line x1="{_f(left)}" y1="{top}" x2="{_f(left)}" y2="{_f(top + ph)}" stroke="{AXIS}"/>')

    # Title and axis labels.
    if figure.title:
        out.append(f'<text x="{WIDTH / 2:g}" y="30" text-anchor="middle" font-size="17" font-weight="600" '
                   f'fill="{INK}">{_x(figure.title)}</text>')
    if figure.xlabel:
        out.append(f'<text x="{_f(left + pw / 2)}" y="{HEIGHT - 12}" text-anchor="middle" font-size="13" '
                   f'fill="{INK}">{_x(figure.xlabel)}</text>')
    if ylabel:
        cy = top + ph / 2
        out.append(f'<text x="18" y="{_f(cy)}" text-anchor="middle" font-size="13" fill="{INK}" '
                   f'transform="rotate(-90 18 {_f(cy)})">{_x(ylabel)}</text>')

    # Legend (top right, inside the plot) for labelled series.
    labelled = [(COLORS[i], s) for i, s in enumerate(series) if s["label"]]
    if labelled:
        names = [s["label"] if len(s["label"]) <= 28 else s["label"][:27] + "…" for _, s in labelled]
        box_w = 38 + max(_text_width(n) for n in names)
        box_h = 10 + 20 * len(labelled)
        # Put the legend where it covers the least of what is drawn: in a corner, or else in the middle of a side.
        marks = []  # pixel points, evenly spaced along everything drawn
        if is_bar:
            band = pw / len(categories)
            for s in series:
                for ci, v in enumerate(s["values"]):
                    for i in range(5):
                        for j in range(11):
                            marks.append((left + band * (ci + 0.14 + 0.72 * i / 4), sy(v * j / 10)))
        else:
            for s in series:
                if s["kind"] == "scatter":  # a point is about as wide as 3 marks on a line
                    marks.extend((sx(x), sy(y)) for x, y in s["points"] for _ in range(3))
                    continue
                if s["kind"] == "histogram":
                    marks.extend((sx(x0 + (x1 - x0) * i / 4), sy(n * j / 10)) for x0, x1, n in
                                 zip(s["edges"], s["edges"][1:], s["counts"]) if n for i in range(5) for j in range(11))
                    continue
                for seg in s["segments"]:
                    seg = [(sx(x), sy(y)) for x, y in seg]
                    marks.append(seg[0])
                    due = 4.0  # pixels to the next mark: one every 4, however many points the line has
                    for (x0, y0), (x1, y1) in zip(seg, seg[1:]):
                        # Steep parts far outside the chart can be very long; only the visible height counts.
                        y0, y1 = (min(max(y, top - 10), top + ph + 10) for y in (y0, y1))
                        size = math.hypot(x1 - x0, y1 - y0)
                        while due <= size:
                            marks.append((x0 + (x1 - x0) * due / size, y0 + (y1 - y0) * due / size))
                            due += 4.0
                        due -= size
        x_left, x_middle, x_right = left + 8, left + (pw - box_w) / 2, left + pw - box_w - 8
        y_top, y_middle, y_bottom = top + 8, top + (ph - box_h) / 2, top + ph - box_h - 8
        places = [(x_right, y_top), (x_left, y_top), (x_right, y_bottom), (x_left, y_bottom),
                  (x_middle, y_top), (x_middle, y_bottom), (x_right, y_middle), (x_left, y_middle)]
        def covered(place):
            cx, cy = place
            return sum(1 for mx, my in marks if cx - 6 <= mx <= cx + box_w + 6 and cy - 6 <= my <= cy + box_h + 6)
        bx, by = min(places, key=covered)  # ties keep the earlier place (top right first)
        out.append(f'<rect x="{_f(bx)}" y="{_f(by)}" width="{_f(box_w)}" height="{box_h}" rx="4" '
                   f'fill="#ffffff" fill-opacity="0.9" stroke="{GRID}"/>')
        for i, ((color, s), name) in enumerate(zip(labelled, names)):
            y = by + 15 + 20 * i
            if s["kind"] == "line":
                out.append(f'<line x1="{_f(bx + 9)}" y1="{_f(y)}" x2="{_f(bx + 27)}" y2="{_f(y)}" '
                           f'stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>')
            elif s["kind"] == "scatter":
                out.append(f'<circle cx="{_f(bx + 18)}" cy="{_f(y)}" r="4" fill="{color}"/>')
            else:
                out.append(f'<rect x="{_f(bx + 12)}" y="{_f(y - 6)}" width="12" height="12" rx="2" fill="{color}"/>')
            out.append(f'<text x="{_f(bx + 33)}" y="{_f(y)}" dominant-baseline="middle" fill="{INK}">'
                       f'{_x(name)}</text>')

    out.append('</svg>')
    return "\n".join(out) + "\n"
