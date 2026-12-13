# extension.py - the `monitor` extension: live charts of values that change over time.
#
#   import "monitor"
#   mem tank = monitor.chart("Tank level", {"unit": "%", "high": 90, "low": 10})
#   for i from 0 to 50:
#       monitor.add(tank, i * 0.1, level_at(i * 0.1))
#   show(monitor.text(tank))      // Tank level: value ▁▂▃▅▆▇█ 56.3 %
#   monitor.show(tank)            // the whole chart as a picture
#
# In the web IDE every chart is drawn while the program runs (the Run button uses the live run,
# /run_live). In the CLI and the REPL nothing is drawn live: monitor.text gives a one-line status with
# a sparkline, and monitor.show / monitor.save give the chart as an SVG picture, drawn by the plot module.
#
# Charts are plain BranLang objects, {"source": "monitor.chart", "id": 1, "title", "names", "unit"};
# the values themselves stay here (monitor.data gives them back as a daq-style recording).
#
# Live updates go through stdlib.emit_live, never straight to the web page, in batches at most every
# FLUSH_EVERY seconds, so a fast loop does not flood the page. stdlib.on_live_finish sends the last batch.
#   {"type": "monitor", "action": "new", "id", "title", "names", "unit", "min", "max", "high", "low",
#    "window", "keep"}
#   {"type": "monitor", "action": "points", "id", "t": [...], "values": [[channel 1 ...], [channel 2 ...]]}
#   {"type": "monitor", "action": "clear" | "shown", "id"}
# "shown" means monitor.show / monitor.save made a picture of the chart, so the page can drop the live one.
#
# Capabilities: none. monitor only draws numbers it is given, so it works in the web playground (safe
# mode). A source that reads real hardware comes from another extension, and safe mode checks that one.
import math
import os
import time
from collections import deque

import stdlib
from stdlib import plot as plot_module

CHART_TAG = "monitor.chart"
CHART_OPTIONS = ["names", "unit", "min", "max", "high", "low", "window", "keep"]
WATCH_OPTIONS = ["rate", "duration", "samples", "real_time", "start"]
MAX_CHANNELS = 8
DEFAULT_KEEP = 10_000
MAX_KEEP = 1_000_000
MAX_SAMPLES = 1_000_000
FLUSH_EVERY = 0.05     # seconds between live batches
MAX_BATCH = 2_000      # points per live batch, whatever the time
SPARK_WIDTH = 20       # values in the sparkline of monitor.text
BLOCKS = "▁▂▃▄▅▆▇█"


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def type_name(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "a true/false value"
    if is_number(v):
        return "a number"
    if isinstance(v, str):
        return "text"
    if isinstance(v, list):
        return "an array"
    if isinstance(v, dict):
        return "an object"
    return "a function" if callable(v) else "a value"


def number_text(v):
    """A short, fixed way to write a number in status text: at most 3 decimals."""
    if is_whole(v):
        return str(v)
    text = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def sparkline(values, width=None):
    """Block characters for the values (averaged into `width` buckets when there are more)."""
    values = [float(v) for v in values]
    if width is not None and len(values) > width:
        buckets = []
        for i in range(width):
            part = values[i * len(values) // width:(i + 1) * len(values) // width]
            buckets.append(sum(part) / len(part))
        values = buckets
    if not values:
        return ""
    lo, hi = min(values), max(values)
    if hi - lo < 1e-12 * max(1.0, abs(hi)):
        return BLOCKS[3] * len(values)
    return "".join(BLOCKS[min(7, max(0, int(round((v - lo) / (hi - lo) * 7))))] for v in values)


class Chart:
    def __init__(self, chart_id, title, names, unit, ymin, ymax, high, low, window, keep):
        self.id, self.title, self.names, self.unit = chart_id, title, names, unit
        self.ymin, self.ymax, self.high, self.low = ymin, ymax, high, low
        self.window, self.keep = window, keep
        self.t = deque(maxlen=keep)
        self.channels = {name: deque(maxlen=keep) for name in names}
        self.alarms = deque(maxlen=keep)
        self.alarm_state = {name: None for name in names}
        self.pending_t, self.pending_v = [], [[] for _ in names]
        self.announced = False


def build(ctx):
    Error = ctx.Error
    charts = {}
    state = {"next_id": 1, "last_flush": 0.0, "pending": 0}

    def count(function, args, low, high, usage):
        if not low <= len(args) <= high:
            raise Error(f"monitor.{function}{usage}.")

    def chart_arg(function, v):
        if isinstance(v, dict) and v.get("source") == CHART_TAG and v.get("id") in charts:
            return charts[v["id"]]
        raise Error(f"monitor.{function}() needs a chart from monitor.chart(title, options), not {type_name(v)}.")

    def finite(function, v, what):
        if not is_number(v):
            raise Error(f"monitor.{function}(): {what} must be a number, not {type_name(v)}.")
        if not math.isfinite(v):
            raise Error(f"monitor.{function}(): {what} is {v}; a chart needs finite numbers.")
        return v

    def check_stop():
        if stdlib.stop_requested():
            raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)

    # ---- live updates ----------------------------------------------------------------------
    def announce(c):
        if c.announced:
            return
        c.announced = True
        stdlib.on_live_finish(flush)
        stdlib.emit_live({"type": "monitor", "action": "new", "id": c.id, "title": c.title,
                          "names": list(c.names), "unit": c.unit, "min": c.ymin, "max": c.ymax,
                          "high": dict(c.high), "low": dict(c.low), "window": c.window, "keep": c.keep})

    def flush():
        for c in charts.values():
            if c.pending_t:
                stdlib.emit_live({"type": "monitor", "action": "points", "id": c.id,
                                  "t": c.pending_t, "values": c.pending_v})
                c.pending_t, c.pending_v = [], [[] for _ in c.names]
        state["pending"] = 0
        state["last_flush"] = time.monotonic()

    def queue_point(c, t, values):
        if not stdlib.is_live():
            return
        announce(c)
        c.pending_t.append(t)
        for i, v in enumerate(values):
            c.pending_v[i].append(v)
        state["pending"] += 1
        if state["pending"] >= MAX_BATCH or time.monotonic() - state["last_flush"] >= FLUSH_EVERY:
            flush()

    def send(c, action):
        if stdlib.is_live():
            announce(c)
            flush()
            stdlib.emit_live({"type": "monitor", "action": action, "id": c.id})

    # ---- making a chart ----------------------------------------------------------------------
    def limits_option(names, options, key):
        value = options.get(key)
        if value is None:
            return {name: None for name in names}
        if is_number(value):
            finite("chart", value, f"the \"{key}\" limit")
            return {name: value for name in names}
        if isinstance(value, dict):
            for name, limit in value.items():
                if name not in names:
                    raise Error(f"monitor.chart(): the \"{key}\" limits name a channel '{name}' that the chart "
                                "does not have. Its channels are: " + ", ".join(names) + ".")
                if limit is not None:
                    finite("chart", limit, f"the \"{key}\" limit for '{name}'")
            return {name: value.get(name) for name in names}
        raise Error(f"monitor.chart(): \"{key}\" must be a number (for every channel) or an object of "
                    f"limits per channel, like {{\"temp\": 80}}; not {type_name(value)}.")

    def chart(args):
        count("chart", args, 1, 2, "(title, options) takes a title and optional options, like "
              "monitor.chart(\"Tank level\", {\"unit\": \"%\"})")
        title = args[0]
        if not isinstance(title, str):
            raise Error(f"monitor.chart(): the title must be text, not {type_name(title)}.")
        options = args[1] if len(args) > 1 and args[1] is not None else {}
        if not isinstance(options, dict):
            raise Error("monitor.chart(): the options must be an object, like {\"unit\": \"%\", \"high\": 90}.")
        for key in options:
            if key not in CHART_OPTIONS:
                raise Error(f"monitor.chart(): unknown option '{key}'. Options are: " + ", ".join(CHART_OPTIONS) + ".")
        names = options.get("names", ["value"])
        if not isinstance(names, list) or not names:
            raise Error("monitor.chart(): \"names\" must be an array of channel names, like [\"level\", \"setpoint\"].")
        if len(names) > MAX_CHANNELS:
            raise Error(f"monitor.chart(): a chart can show at most {MAX_CHANNELS} channels, not {len(names)}.")
        for name in names:
            if not isinstance(name, str) or not name.strip():
                raise Error("monitor.chart(): every channel name must be non-empty text.")
            if name == "t":
                raise Error("monitor.chart(): a channel cannot be called 't'; that name is for the times.")
        if len(set(names)) != len(names):
            raise Error("monitor.chart(): the channel names must all be different.")
        unit = options.get("unit", "")
        if not isinstance(unit, str):
            raise Error(f"monitor.chart(): the unit must be text, like \"%\" or \"V\"; not {type_name(unit)}.")
        ymin = options.get("min")
        ymax = options.get("max")
        if ymin is not None:
            finite("chart", ymin, "\"min\"")
        if ymax is not None:
            finite("chart", ymax, "\"max\"")
        if ymin is not None and ymax is not None and not ymin < ymax:
            raise Error(f"monitor.chart(): \"min\" ({number_text(ymin)}) must be smaller than \"max\" "
                        f"({number_text(ymax)}).")
        high = limits_option(names, options, "high")
        low = limits_option(names, options, "low")
        for name in names:
            if high[name] is not None and low[name] is not None and not low[name] < high[name]:
                raise Error(f"monitor.chart(): the low limit for '{name}' ({number_text(low[name])}) must be "
                            f"smaller than the high limit ({number_text(high[name])}).")
        window = options.get("window")
        if window is not None:
            finite("chart", window, "\"window\" (seconds of history to show)")
            if window <= 0:
                raise Error("monitor.chart(): \"window\" (seconds of history to show) must be above 0.")
        keep = options.get("keep", DEFAULT_KEEP)
        if not is_whole(keep) or not 10 <= keep <= MAX_KEEP:
            raise Error(f"monitor.chart(): \"keep\" (how many points to keep) must be a whole number from 10 to "
                        f"{MAX_KEEP:,}.")
        c = Chart(state["next_id"], title, list(names), unit, ymin, ymax, high, low, window, keep)
        charts[c.id] = c
        state["next_id"] += 1
        if stdlib.is_live():
            announce(c)
        return {"source": CHART_TAG, "id": c.id, "title": title, "names": list(names), "unit": unit}

    # ---- adding values -----------------------------------------------------------------------
    def values_of(function, c, value):
        """One number per channel, in channel order."""
        names = c.names
        if is_number(value):
            if len(names) > 1:
                raise Error(f"monitor.{function}(): the chart '{c.title}' has {len(names)} channels ("
                            + ", ".join(names) + "), so give one value per channel: an array like [1, 2] or an "
                            "object like {\"" + names[0] + "\": 1, ...}.")
            values = [value]
        elif isinstance(value, list):
            if len(value) != len(names):
                raise Error(f"monitor.{function}(): got {len(value)} value(s) but the chart '{c.title}' has "
                            f"{len(names)} channel(s): " + ", ".join(names) + ".")
            values = value
        elif isinstance(value, dict):
            unknown = [k for k in value if k not in names]
            if unknown:
                raise Error(f"monitor.{function}(): the chart '{c.title}' has no channel '{unknown[0]}'. "
                            "Its channels are: " + ", ".join(names) + ".")
            missing = [n for n in names if n not in value]
            if missing:
                raise Error(f"monitor.{function}(): no value for the channel '{missing[0]}'. Give a value for "
                            "every channel: " + ", ".join(names) + ".")
            values = [value[n] for n in names]
        else:
            raise Error(f"monitor.{function}(): the value must be a number, an array or an object of numbers, "
                        f"not {type_name(value)}.")
        for name, v in zip(names, values):
            finite(function, v, f"the value for '{name}'" if len(names) > 1 else "the value")
        return list(values)

    def add_point(function, c, t, values):
        check_stop()
        if c.t and t < c.t[-1]:
            raise Error(f"monitor.{function}(): time can't go backwards: t = {number_text(t)} comes after "
                        f"t = {number_text(c.t[-1])} on the chart '{c.title}'.")
        c.t.append(t)
        for name, v in zip(c.names, values):
            c.channels[name].append(v)
            high, low = c.high[name], c.low[name]
            kind = "high" if high is not None and v > high else "low" if low is not None and v < low else None
            if kind and kind != c.alarm_state[name]:
                c.alarms.append({"t": t, "name": name, "kind": kind, "value": v,
                                 "limit": high if kind == "high" else low})
            c.alarm_state[name] = kind
        queue_point(c, t, values)

    def add(args):
        count("add", args, 3, 3, "(chart, t, value) takes a chart, the time t and a value (one number per "
              "channel)")
        c = chart_arg("add", args[0])
        t = finite("add", args[1], "the time t")
        add_point("add", c, t, values_of("add", c, args[2]))
        return None

    def sleep_until(target):
        """Wait until time.monotonic() reaches target, while honouring Stop and the safe-mode time limit."""
        limits = stdlib.limits()
        while True:
            check_stop()
            now = time.monotonic()
            if now >= target:
                return
            if limits is not None and target > limits.deadline:
                time.sleep(max(0.0, limits.deadline - now))
                raise stdlib.LimitError(stdlib.time_limit_message(limits.time_limit))
            time.sleep(min(0.1, target - now))

    def watch(args):
        count("watch", args, 3, 3, "(chart, source, options) takes a chart, a source (a function of t, or an "
              "object of them per channel) and options like {\"rate\": 10, \"duration\": 2}")
        c = chart_arg("watch", args[0])
        source, options = args[1], args[2]
        if isinstance(source, dict):
            for name in source:
                if name not in c.names:
                    raise Error(f"monitor.watch(): the chart '{c.title}' has no channel '{name}'. "
                                "Its channels are: " + ", ".join(c.names) + ".")
            for name in c.names:
                if name not in source:
                    raise Error(f"monitor.watch(): no source for the channel '{name}'. Give a function of t "
                                "for every channel: " + ", ".join(c.names) + ".")
                if not ctx.is_callable(source[name]):
                    raise Error(f"monitor.watch(): the source for '{name}' must be a function of t, "
                                f"not {type_name(source[name])}.")
            sources = [source[name] for name in c.names]
        elif ctx.is_callable(source):
            if len(c.names) > 1:
                raise Error(f"monitor.watch(): the chart '{c.title}' has {len(c.names)} channels, so give an "
                            "object with a function of t per channel, like {\"" + c.names[0] + "\": fn(t) => ...}.")
            sources = [source]
        else:
            raise Error("monitor.watch(): the source must be a function of t, like fn(t) => sensor.read(probe), "
                        f"or an object of them per channel; not {type_name(source)}.")
        if not isinstance(options, dict):
            raise Error("monitor.watch(): the options must be an object, like {\"rate\": 10, \"duration\": 2}.")
        for key in options:
            if key not in WATCH_OPTIONS:
                raise Error(f"monitor.watch(): unknown option '{key}'. Options are: " + ", ".join(WATCH_OPTIONS) + ".")
        rate = options.get("rate", 1)
        if not is_number(rate) or not math.isfinite(rate) or rate <= 0:
            raise Error("monitor.watch(): the rate (samples per second) must be a number above 0.")
        if "samples" in options and "duration" in options:
            raise Error("monitor.watch(): give either \"samples\" or \"duration\", not both.")
        if "samples" in options:
            n = options["samples"]
            if not is_whole(n) or n < 1:
                raise Error("monitor.watch(): samples must be a whole number, 1 or more.")
        elif "duration" in options:
            duration = options["duration"]
            if not is_number(duration) or not math.isfinite(duration) or duration <= 0:
                raise Error("monitor.watch(): the duration (seconds) must be a number above 0.")
            n = max(1, int(round(duration * rate)))
        else:
            raise Error("monitor.watch(): say how long to watch: {\"rate\": 10, \"duration\": 2} or {\"samples\": 20}.")
        if n > MAX_SAMPLES:
            raise Error(f"monitor.watch(): at most {MAX_SAMPLES:,} samples at a time.")
        real_time = options.get("real_time", False)
        if not isinstance(real_time, bool):
            raise Error("monitor.watch(): real_time must be true or false.")
        if "start" in options:
            start = finite("watch", options["start"], "the start time")
        else:
            start = round(c.t[-1] + 1 / rate, 9) if c.t else 0
        times, columns = [], [[] for _ in c.names]
        wall_start = time.monotonic()
        for i in range(n):
            if real_time:
                sleep_until(wall_start + i / rate)
            t = round(start + i / rate, 9)
            values = []
            for name, fn in zip(c.names, sources):
                v = ctx.call(fn, [t])
                if not is_number(v) or not math.isfinite(v):
                    what = f"the source for '{name}'" if len(c.names) > 1 else "the source"
                    shown = f" '{v}'" if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""
                    raise Error(f"monitor.watch(): {what} gave {type_name(v)}{shown} at t = {number_text(t)}; "
                                "it must give a finite number.")
                values.append(v)
            add_point("watch", c, t, values)
            times.append(t)
            for column, v in zip(columns, values):
                column.append(v)
        channels = {name: column for name, column in zip(c.names, columns)}
        return {"t": times, "names": list(c.names), "channels": channels, "values": channels[c.names[0]],
                "rate": rate}

    # ---- reading a chart -----------------------------------------------------------------------
    def channel_name(function, c, args, index):
        name = args[index] if len(args) > index and args[index] is not None else c.names[0]
        if not isinstance(name, str):
            raise Error(f"monitor.{function}(): the channel name must be text, not {type_name(name)}.")
        if name not in c.names:
            raise Error(f"monitor.{function}(): the chart '{c.title}' has no channel '{name}'. "
                        "Its channels are: " + ", ".join(c.names) + ".")
        return name

    def no_values(function, c):
        return Error(f"monitor.{function}(): the chart '{c.title}' has no values yet. "
                     "Add some with monitor.add(chart, t, value).")

    def latest(args):
        count("latest", args, 1, 2, "(chart, name) takes a chart and an optional channel name")
        c = chart_arg("latest", args[0])
        name = channel_name("latest", c, args, 1)
        if not c.t:
            raise no_values("latest", c)
        return c.channels[name][-1]

    def data(args):
        count("data", args, 1, 1, "(chart) takes a chart")
        c = chart_arg("data", args[0])
        t = list(c.t)
        channels = {name: list(c.channels[name]) for name in c.names}
        span = t[-1] - t[0] if len(t) > 1 else 0
        rate = round((len(t) - 1) / span, 6) if span > 0 else 0
        return {"t": t, "names": list(c.names), "channels": channels, "values": channels[c.names[0]],
                "rate": rate}

    def alarms(args):
        count("alarms", args, 1, 1, "(chart) takes a chart")
        c = chart_arg("alarms", args[0])
        return [dict(a) for a in c.alarms]

    def text(args):
        count("text", args, 1, 1, "(chart) takes a chart")
        c = chart_arg("text", args[0])
        if not c.t:
            return f"{c.title}: no values yet"
        parts = []
        for name in c.names:
            values = list(c.channels[name])[-SPARK_WIDTH:]
            part = f"{name} {sparkline(values)} {number_text(values[-1])}"
            if c.unit:
                part += f" {c.unit}"
            if c.alarm_state[name]:
                part += " " + c.alarm_state[name].upper()
            parts.append(part)
        return f"{c.title}: " + ", ".join(parts)

    def sparkline_member(args):
        count("sparkline", args, 1, 2, "(values, width) takes an array of numbers and an optional width")
        values = args[0]
        if not isinstance(values, list):
            raise Error(f"monitor.sparkline(): the values must be an array of numbers, not {type_name(values)}.")
        for i, v in enumerate(values):
            finite("sparkline", v, f"values[{i}]")
        width = args[1] if len(args) > 1 else None
        if width is not None and (not is_whole(width) or width < 1):
            raise Error("monitor.sparkline(): the width must be a whole number, 1 or more.")
        return sparkline(values, width)

    def clear(args):
        count("clear", args, 1, 1, "(chart) takes a chart")
        c = chart_arg("clear", args[0])
        c.t.clear()
        for name in c.names:
            c.channels[name].clear()
            c.alarm_state[name] = None
        c.alarms.clear()
        c.pending_t, c.pending_v = [], [[] for _ in c.names]
        send(c, "clear")
        return None

    # ---- pictures ------------------------------------------------------------------------------
    def picture(function, c):
        if not c.t:
            raise no_values(function, c)
        figure = plot_module.Figure()
        figure.title = c.title or None
        figure.xlabel = "time (s)"
        figure.ylabel = c.unit or None
        t = [float(x) for x in c.t]
        many = len(c.names) > 1
        for name in c.names:
            points = list(zip(t, (float(v) for v in c.channels[name])))
            figure.series.append({"kind": "line", "segments": [points], "label": name if many else None})
        # One flat, labelled line per different limit, while the plot module has colours left.
        seen = []
        for kind, limits in (("high", c.high), ("low", c.low)):
            for name in c.names:
                limit = limits[name]
                if limit is None or (kind, limit) in seen or len(figure.series) >= len(plot_module.COLORS):
                    continue
                seen.append((kind, limit))
                label = f"{kind} limit {number_text(limit)}" + (f" {c.unit}" if c.unit else "")
                figure.series.append({"kind": "line", "segments": [[(t[0], float(limit)), (t[-1], float(limit))]],
                                      "label": label})
        if not many and len(figure.series) > 1:
            figure.series[0]["label"] = c.names[0]
        return plot_module.render(figure)

    def show(args):
        count("show", args, 1, 1, "(chart) takes a chart")
        c = chart_arg("show", args[0])
        where = stdlib.emit_figure(picture("show", c))
        send(c, "shown")
        if where is not None:
            print(f"Chart saved to {where}")
        return None

    def save(args):
        count("save", args, 2, 2, "(chart, file) takes a chart and a file name ending in .svg")
        c = chart_arg("save", args[0])
        filename = args[1]
        if not isinstance(filename, str) or not filename.strip():
            raise Error("monitor.save() takes a file name ending in .svg, e.g. monitor.save(chart, \"tank.svg\").")
        if os.path.splitext(filename)[1].lower() != ".svg":
            raise Error(f"monitor.save(): '{filename}' must end in .svg (charts are saved as SVG images).")
        svg = picture("save", c)
        if stdlib.is_safe_mode():  # web playground: no files, so show the chart instead
            stdlib.emit_figure(svg)
            send(c, "shown")
            print(f"Saving files is turned off in the web playground (safe mode), "
                  f"so '{filename}' was not saved. The chart is shown instead.")
            return None
        try:
            stdlib.emit_figure(svg, filename)
        except OSError:
            raise Error(f"monitor.save(): could not write '{filename}'. Check that the folder exists "
                        "and that you may write there.")
        print(f"Chart saved to {filename}")
        if stdlib.is_capturing():  # web IDE: show it too
            stdlib.emit_figure(svg)
            send(c, "shown")
        return None

    return {
        "chart": chart,
        "add": add,
        "watch": watch,
        "latest": latest,
        "data": data,
        "alarms": alarms,
        "text": text,
        "sparkline": sparkline_member,
        "clear": clear,
        "show": show,
        "save": save,
    }
