# extension.py - the `daq` extension: data acquisition. Sample signals, record them, process them, and
# save and load CSV files.
#
#   import "daq"
#   mem room = daq.signal("temperature", {"seed": 3})
#   mem rec = daq.record(room, {"rate": 2, "duration": 60})
#   show(daq.summary(rec))
#   daq.save_csv(rec, "room.csv")
#
# A source is either a simulated signal from daq.signal(...) or any BranLang function of the time t,
# for example fn(t) => sensor.read(probe). That is how other extensions (sensor, serial, modbus) feed
# data into daq: through a BranLang function, never through a Python import.
#
# Signals, sources and recordings are plain BranLang objects (dicts):
#   signal:    {"source": "daq.signal", "kind": "sine", "amplitude": 1, "frequency": 1, ...}
#   recording: {"t": [...], "names": ["value"], "channels": {"value": [...]}, "values": [...], "rate": 10}
# "values" is the first channel (the only one when one source was recorded).
#
# Simulated noise is a pure function of (seed, t): the same seed and time always give the same value,
# on every computer and Python version (random.Random with a whole-number seed, and our own Box-Muller).
# Recording uses virtual time by default (no waiting); {"real_time": true} waits between samples.
#
# Capabilities: "files", because save_csv, load_csv, load_table, logger and log use files. Safe mode refuses to load
# an extension with that capability, and the file functions also refuse in safe mode (defence in depth).
import math
import random
import time

from branlang import stdlib
from branlang.common import to_text

from . import _table_file

KINDS = ["sine", "square", "ramp", "step", "noise", "temperature"]
OPTIONS = ["amplitude", "frequency", "offset", "noise", "seed", "delay"]
# Defaults per kind (anything not listed uses BASE).
BASE = {"amplitude": 1, "frequency": 1, "offset": 0, "noise": 0, "seed": 0, "delay": 1}
KIND_DEFAULTS = {
    "temperature": {"amplitude": 2, "frequency": 0.01, "offset": 20, "noise": 0.2},
}
RECORD_OPTIONS = ["rate", "duration", "samples", "real_time"]
MAX_SAMPLES = 1_000_000
SOURCE_TAG = "daq.signal"


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def gauss(seed, t):
    """A standard normal value that depends only on (seed, t)."""
    key = int(round(t * 1_000_000))
    rng = random.Random(seed * 1_000_003 + key * 7_919)
    u1 = rng.random() or 1e-12
    u2 = rng.random()
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def signal_value(s, t):
    kind, a, f, off = s["kind"], s["amplitude"], s["frequency"], s["offset"]
    if kind == "sine" or kind == "temperature":
        v = off + a * math.sin(2 * math.pi * f * t)
    elif kind == "square":
        # record() rounds its times to 1 ns, so 1/3 s arrives as 0.333333333, just before the edge.
        phase = (f * t + min(f * 1e-9, 1e-3)) % 1.0
        v = off + (a if phase < 0.5 else -a)
    elif kind == "ramp":
        v = off + a * t
    elif kind == "step":
        v = off + (a if t >= s["delay"] else 0)
    else:  # noise
        v = off + a * gauss(s["seed"], t)
    if s["noise"]:
        v += s["noise"] * gauss(s["seed"] + 1, t)
    # Always a float, rounded to 12 digits so sin(2 pi) shows as 0.0, not -2.4e-16 (and never -0.0).
    # A signal much smaller than 1 (microvolts, say) keeps 12 digits of its own size.
    size = max(abs(a), abs(off), abs(s["noise"]))
    return round(v, 11 - math.floor(math.log10(size)) if 0 < size < 1 else 12) + 0.0


def build(ctx):
    Error = ctx.Error

    # ---- argument checks ------------------------------------------------------------------
    def count(function, args, low, high, usage):
        if not low <= len(args) <= high:
            raise Error(f"daq.{function}{usage}.")

    def is_signal(v):
        return isinstance(v, dict) and v.get("source") == SOURCE_TAG and v.get("kind") in KINDS

    def is_source(v):
        return is_signal(v) or ctx.is_callable(v)

    def is_recording(v):
        return (isinstance(v, dict) and isinstance(v.get("t"), list) and isinstance(v.get("names"), list)
                and isinstance(v.get("channels"), dict) and all(n in v["channels"] for n in v["names"]))

    def recording_arg(function, v):
        if not is_recording(v):
            raise Error(f"daq.{function}() needs a recording from daq.record(...) or daq.load_csv(...).")
        return v

    def numbers_arg(function, v, what="data"):
        if not isinstance(v, list) or not all(is_number(x) for x in v):
            raise Error(f"daq.{function}(): the {what} must be an array of numbers.")
        return v

    def channel_of(function, rec, name):
        if name is None:
            if not rec["names"]:
                raise Error(f"daq.{function}(): the recording has no channels.")
            return rec["channels"][rec["names"][0]]
        if name not in rec["names"]:
            raise Error(f"daq.{function}(): the recording has no channel '{name}'. "
                        "Its channels are: " + ", ".join(rec["names"]) + ".")
        return rec["channels"][name]

    def data_values(function, args, name_index):
        """The numbers to work on: an array, or a channel of a recording (default: the first)."""
        data = args[0] if args else None
        name = args[name_index] if len(args) > name_index else None
        if name is not None and not isinstance(name, str):
            raise Error(f"daq.{function}(): the channel name must be text.")
        if is_recording(data):
            return numbers_arg(function, channel_of(function, data, name), "channel")
        if isinstance(data, list):
            if name is not None:
                raise Error(f"daq.{function}(): a channel name only works with a recording, not an array.")
            return numbers_arg(function, data)
        raise Error(f"daq.{function}() needs a recording or an array of numbers as its first argument.")

    def make_recording(t, names, channels, rate):
        channels = {n: channels[n] for n in names}
        return {"t": t, "names": list(names), "channels": channels,
                "values": channels[names[0]] if names else [], "rate": rate}

    def path_arg(function, v):
        if not isinstance(v, str) or not v:
            raise Error(f"daq.{function}(): the file name must be text, like \"data.csv\".")
        return v

    def no_files(saving):
        if ctx.safe_mode:
            word = "Saving" if saving else "Reading"
            raise Error(f"{word} files is turned off in the web playground (safe mode).")

    # ---- sources ---------------------------------------------------------------------------
    def signal(args):
        count("signal", args, 1, 2, "(kind, options) takes a kind and an optional options object")
        kind = args[0]
        if kind not in KINDS:
            raise Error("daq.signal(): the kind must be one of " + ", ".join(f'"{k}"' for k in KINDS) + ".")
        options = args[1] if len(args) == 2 else {}
        if options is None:
            options = {}
        if not isinstance(options, dict):
            raise Error("daq.signal(): the options must be an object, like {\"amplitude\": 2}.")
        s = {"source": SOURCE_TAG, "kind": kind}
        s.update(BASE)
        s.update(KIND_DEFAULTS.get(kind, {}))
        for key, value in options.items():
            if key not in OPTIONS:
                raise Error(f"daq.signal(): unknown option '{key}'. Options are: " + ", ".join(OPTIONS) + ".")
            if key == "seed":
                if not is_whole(value):
                    raise Error("daq.signal(): the seed must be a whole number.")
            elif not is_number(value) or not math.isfinite(value):
                raise Error(f"daq.signal(): the option '{key}' must be a number.")
            s[key] = value
        return s

    def sample(function, source, t, name):
        if is_signal(source):
            return signal_value(source, t)
        value = ctx.call(source, [t])
        if not is_number(value):
            label = f"the source '{name}'" if name else "the source"
            raise Error(f"daq.{function}(): {label} did not give a number at t = {t:g}. "
                        "A source must give a number.")
        return value

    def value(args):
        count("value", args, 2, 2, "(source, t) takes a source and a time")
        source, t = args
        if not is_source(source):
            raise Error("daq.value(): the source must be a signal from daq.signal(...) or a function of t.")
        if not is_number(t):
            raise Error("daq.value(): the time t must be a number.")
        if not math.isfinite(t) or abs(t) > 1e300:
            raise Error("daq.value(): the time t must be a finite number of seconds.")
        return sample("value", source, t, None)

    # ---- recording -------------------------------------------------------------------------
    def record(args):
        count("record", args, 2, 2, "(source, options) takes a source (or an object of named sources) "
              "and an options object")
        sources, options = args
        if is_source(sources):
            named = {"value": sources}
        elif isinstance(sources, dict) and sources:
            named = sources
            for name, src in named.items():
                if name == "t":
                    raise Error("daq.record(): a channel cannot be called 't'; that name is for the times.")
                if not is_source(src):
                    raise Error(f"daq.record(): the channel '{name}' is not a source. A source is a signal "
                                "from daq.signal(...) or a function of t.")
        else:
            raise Error("daq.record(): the first argument must be a source (a signal from daq.signal(...) or a "
                        "function of t), or an object of named sources like {\"temp\": a, \"pressure\": b}.")
        if not isinstance(options, dict):
            raise Error("daq.record(): the options must be an object, like {\"rate\": 10, \"duration\": 2}.")
        for key in options:
            if key not in RECORD_OPTIONS:
                raise Error(f"daq.record(): unknown option '{key}'. Options are: " + ", ".join(RECORD_OPTIONS) + ".")
        rate = options.get("rate", 1)
        if not is_number(rate) or not math.isfinite(rate) or rate <= 0:
            raise Error("daq.record(): the rate (samples per second) must be a number above 0.")
        if "samples" in options and "duration" in options:
            raise Error("daq.record(): give either \"samples\" or \"duration\", not both.")
        if "samples" in options:
            n = options["samples"]
            if not is_whole(n) or n < 1:
                raise Error("daq.record(): samples must be a whole number, 1 or more.")
        elif "duration" in options:
            duration = options["duration"]
            if not is_number(duration) or not math.isfinite(duration) or duration <= 0:
                raise Error("daq.record(): the duration (seconds) must be a number above 0.")
            n = max(1, int(round(min(duration * rate, MAX_SAMPLES + 1))))
        else:
            raise Error("daq.record(): say how long to record: {\"rate\": 10, \"duration\": 2} "
                        "or {\"samples\": 20}.")
        if n > MAX_SAMPLES:
            raise Error(f"daq.record(): at most {MAX_SAMPLES:,} samples at a time.")
        real_time = options.get("real_time", False)
        if not isinstance(real_time, bool):
            raise Error("daq.record(): real_time must be true or false.")

        names = list(named)
        times, channels = [], {name: [] for name in names}
        start = time.monotonic()
        for i in range(n):
            t = round(i / rate, 9)
            if real_time:  # Stop and the safe-mode time limit end the wait
                stdlib.sleep_until(start + t)
            times.append(t)
            for name in names:
                channels[name].append(sample("record", named[name], t, name if len(names) > 1 else None))
        return make_recording(times, names, channels, rate)

    def channel(args):
        count("channel", args, 2, 2, "(recording, name) takes a recording and a channel name")
        rec = recording_arg("channel", args[0])
        if not isinstance(args[1], str):
            raise Error("daq.channel(): the channel name must be text.")
        return list(channel_of("channel", rec, args[1]))

    # ---- processing ------------------------------------------------------------------------
    def average(args):
        count("average", args, 1, 2, "(data, name) takes a recording or an array, and an optional channel name")
        xs = data_values("average", args, 1)
        if not xs:
            raise Error("daq.average(): there are no values to average.")
        return math.fsum(xs) / len(xs)

    def summary(args):
        count("summary", args, 1, 2, "(data, name) takes a recording or an array, and an optional channel name")
        xs = data_values("summary", args, 1)
        if not xs:
            raise Error("daq.summary(): there are no values to summarise.")
        mean = math.fsum(xs) / len(xs)
        shifted = [x - xs[0] for x in xs]  # so equal values have a std of exactly 0
        middle = math.fsum(shifted) / len(xs)
        std = math.sqrt(math.fsum((x - middle) ** 2 for x in shifted) / len(xs))
        return {"count": len(xs), "min": min(xs), "max": max(xs), "mean": mean, "std": std}

    def moving_average(xs, window):
        # Each window is summed afresh with fsum (no running total), so rounding errors never build up.
        out = []
        for i in range(len(xs)):
            part = xs[max(0, i - window + 1):i + 1]
            out.append(math.fsum(part) / len(part))
        return out

    def smooth(args):
        count("smooth", args, 2, 2, "(data, window) takes a recording or an array, and a window size")
        data, window = args
        if not is_whole(window) or window < 1:
            raise Error("daq.smooth(): the window must be a whole number, 1 or more.")
        if is_recording(data):
            chans = {n: moving_average(numbers_arg("smooth", data["channels"][n], "channel"), window)
                     for n in data["names"]}
            return make_recording(list(data["t"]), data["names"], chans, data.get("rate"))
        if isinstance(data, list):
            return moving_average(numbers_arg("smooth", data), window)
        raise Error("daq.smooth() needs a recording or an array of numbers as its first argument.")

    def decimate(args):
        count("decimate", args, 2, 2, "(data, factor) takes a recording or an array, and a whole number")
        data, factor = args
        if not is_whole(factor) or factor < 1:
            raise Error("daq.decimate(): the factor must be a whole number, 1 or more.")
        if is_recording(data):
            rate = data.get("rate")
            new_rate = rate / factor if is_number(rate) else None
            chans = {n: data["channels"][n][::factor] for n in data["names"]}
            return make_recording(data["t"][::factor], data["names"], chans, new_rate)
        if isinstance(data, list):
            return data[::factor]
        raise Error("daq.decimate() needs a recording or an array as its first argument.")

    def resample(args):
        count("resample", args, 2, 2, "(recording, rate) takes a recording and a new rate")
        rec = recording_arg("resample", args[0])
        rate = args[1]
        if not is_number(rate) or not math.isfinite(rate) or rate <= 0:
            raise Error("daq.resample(): the rate (samples per second) must be a number above 0.")
        ts = numbers_arg("resample", rec["t"], "times")
        if len(ts) < 2 or any(b <= a for a, b in zip(ts, ts[1:])):
            raise Error("daq.resample(): the recording needs at least 2 samples, with times that go up.")
        chans = {n: numbers_arg("resample", rec["channels"][n], "channel") for n in rec["names"]}
        n = int(math.floor((ts[-1] - ts[0]) * rate + 1e-9)) + 1
        if n > MAX_SAMPLES:
            raise Error(f"daq.resample(): at most {MAX_SAMPLES:,} samples at a time.")
        new_t, out = [], {name: [] for name in rec["names"]}
        j = 0
        for i in range(n):
            t = round(ts[0] + i / rate, 9)
            while j < len(ts) - 2 and ts[j + 1] < t:
                j += 1
            frac = min(1.0, max(0.0, (t - ts[j]) / (ts[j + 1] - ts[j])))
            new_t.append(t)
            for name in rec["names"]:
                ys = chans[name]
                out[name].append(ys[j] + (ys[j + 1] - ys[j]) * frac)
        return make_recording(new_t, rec["names"], out, rate)

    def crossings(args):
        count("crossings", args, 2, 3, "(data, level, name) takes a recording or an array, a level, "
              "and an optional channel name")
        if len(args) >= 2 and not is_number(args[1]):
            raise Error("daq.crossings(): the level must be a number.")
        level = args[1]
        ys = data_values("crossings", args, 2)
        if is_recording(args[0]):
            ts = numbers_arg("crossings", args[0]["t"], "times")
        else:
            ts = list(range(len(ys)))
        events = []
        for i in range(1, len(ys)):
            a, b = ys[i - 1], ys[i]
            if a < level <= b or a >= level > b:
                frac = (level - a) / (b - a)
                events.append({"t": ts[i - 1] + (ts[i] - ts[i - 1]) * frac,
                               "direction": "up" if b > a else "down"})
        return events

    # ---- files -----------------------------------------------------------------------------
    def number_text(v):
        return repr(v) if isinstance(v, float) else str(v)

    def save_csv(args):
        count("save_csv", args, 2, 2, "(recording, file) takes a recording and a file name")
        no_files(True)
        rec = recording_arg("save_csv", args[0])
        path = path_arg("save_csv", args[1])
        columns = [numbers_arg("save_csv", rec["t"], "times")]
        for name in rec["names"]:
            if not isinstance(name, str) or "," in name or "\n" in name:
                raise Error("daq.save_csv(): channel names must be text without commas.")
            columns.append(numbers_arg("save_csv", rec["channels"][name], "channel"))
        if any(len(c) != len(columns[0]) for c in columns):
            raise Error("daq.save_csv(): every channel must have one value for each time.")
        lines = [",".join(["t"] + rec["names"])]
        lines += [",".join(number_text(c[i]) for c in columns) for i in range(len(columns[0]))]
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write("\n".join(lines) + "\n")
        except OSError:
            raise Error(f"daq.save_csv(): cannot write the file '{path}'.") from None
        return len(columns[0])

    def read_columns(function, args):
        """(file name, column names, rows, decimal comma?) of a CSV file; see _table_file.py."""
        count(function, args, 1, 1, "(file) takes a file name")
        no_files(False)
        path = path_arg(function, args[0])
        try:
            return (path, *_table_file.read(path))
        except FileNotFoundError:
            raise Error(f"daq.{function}(): there is no file '{path}'.") from None
        except OSError:
            raise Error(f"daq.{function}(): cannot read the file '{path}'.") from None
        except _table_file.Problem as problem:
            raise Error(f"daq.{function}(): the file '{path}' {problem}.") from None

    def load_csv(args):
        path, header, rows, decimal_comma = read_columns("load_csv", args)
        if len(header) < 2:
            raise Error(f"daq.load_csv(): the file '{path}' has only one column. A recording needs the time and at least "
                        "one channel. For other data, use daq.load_table(file).")
        names = header[1:]
        times, chans = [], {n: [] for n in names}
        for line, cells in rows:
            values = []
            for name, cell in zip(header, cells):
                value = _table_file.as_number(cell, decimal_comma)
                if value is None:
                    what = f"has '{cell}', which is not a number" if cell else f"has no value for '{name}'"
                    raise Error(f"daq.load_csv(): line {line} of '{path}' {what}. daq.load_table(file) also reads "
                                "text and empty cells.")
                values.append(value)
            times.append(values[0])
            for name, v in zip(names, values[1:]):
                chans[name].append(v)
        rate = None
        if len(times) >= 2 and times[1] > times[0]:
            rate = round(1 / (times[1] - times[0]), 9)
            if rate == int(rate):
                rate = int(rate)
        return make_recording(times, names, chans, rate)

    def load_table(args):
        _, names, rows, decimal_comma = read_columns("load_table", args)
        table = {}
        for i, name in enumerate(names):
            cells = [row[i] for _, row in rows]
            numbers = [_table_file.as_number(cell, decimal_comma) for cell in cells]
            # A column is numbers or text, never both; an empty cell is null.
            is_text = any(number is None and cell for number, cell in zip(numbers, cells))
            table[name] = [cell or None for cell in cells] if is_text else numbers
        return table

    def full_rows(args):
        count("full_rows", args, 1, 2, "(table, columns) takes a table from daq.load_table and optionally an array of column names")
        table = args[0]
        if (not isinstance(table, dict) or not table or not all(isinstance(column, list) for column in table.values())
                or len({len(column) for column in table.values()}) != 1):
            raise Error("daq.full_rows(): the first argument must be a table: an object with arrays of the same length, "
                        "like daq.load_table gives.")
        names = args[1] if len(args) == 2 and args[1] is not None else list(table)
        names = names if isinstance(names, list) else [names]
        for name in names:
            if not isinstance(name, str) or name not in table:
                raise Error(f"daq.full_rows(): the table has no column '{to_text(name)}'. "
                            "Its columns are: " + ", ".join(table) + ".")
        keep = [i for i in range(len(next(iter(table.values())))) if all(table[name][i] is not None for name in names)]
        return {name: [column[i] for i in keep] for name, column in table.items()}

    def logger(args):
        count("logger", args, 2, 2, "(file, names) takes a file name and an array of channel names")
        no_files(True)
        path = path_arg("logger", args[0])
        names = args[1]
        if isinstance(names, str):
            names = [names]
        if (not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names)
                or any("," in n or "\n" in n or n == "t" for n in names) or len(set(names)) != len(names)):
            raise Error("daq.logger(): the channel names must be an array of different names, like "
                        "[\"temp\", \"pressure\"] (no commas, and not \"t\").")
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(",".join(["t"] + names) + "\n")
        except OSError:
            raise Error(f"daq.logger(): cannot write the file '{path}'.") from None
        return {"path": path, "names": list(names), "count": 0}

    def log(args):
        count("log", args, 3, 3, "(logger, t, values) takes a logger, a time and the values")
        lg, t, values = args
        if not (isinstance(lg, dict) and isinstance(lg.get("path"), str) and isinstance(lg.get("names"), list)
                and is_whole(lg.get("count"))):
            raise Error("daq.log() needs a logger from daq.logger(...) as its first argument.")
        no_files(True)
        if not is_number(t):
            raise Error("daq.log(): the time t must be a number.")
        if is_number(values):
            values = [values]
        if not isinstance(values, list) or not all(is_number(v) for v in values):
            raise Error("daq.log(): the values must be a number or an array of numbers.")
        if len(values) != len(lg["names"]):
            raise Error(f"daq.log(): the logger has {plural(len(lg['names']), 'channel')}, "
                        f"but {plural(len(values), 'value')} {'was' if len(values) == 1 else 'were'} given.")
        try:
            with open(lg["path"], "a", encoding="utf-8", newline="") as f:
                f.write(",".join(number_text(v) for v in [t] + values) + "\n")
        except OSError:
            raise Error(f"daq.log(): cannot write the file '{lg['path']}'.") from None
        lg["count"] += 1
        return lg["count"]

    return {
        "kinds": list(KINDS),
        "signal": signal,
        "value": value,            # also daq.read
        "record": record,          # also daq.acquire
        "channel": channel,
        "average": average,        # also daq.mean
        "summary": summary,        # also daq.summarize
        "smooth": smooth,          # also daq.moving_average
        "decimate": decimate,      # also daq.downsample
        "resample": resample,
        "crossings": crossings,    # also daq.threshold
        "save_csv": save_csv,      # also daq.write_csv
        "load_csv": load_csv,      # also daq.read_csv
        "load_table": load_table,  # also daq.read_table
        "full_rows": full_rows,
        "logger": logger,
        "log": log,
    }
