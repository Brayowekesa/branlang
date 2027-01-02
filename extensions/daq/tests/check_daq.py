# extensions/daq/tests/check_daq.py - numerical and file checks for the daq extension.
# Loads the extension through the real loader (extensions.load_extension) and checks signal maths,
# summary statistics against Python's statistics module, smoothing, crossings, a CSV round trip in a
# temporary folder, that real_time recording really waits, and that safe mode blocks the extension.
# Run: python extensions/daq/tests/check_daq.py   (exit code 0 = all passed)
import contextlib
import io
import math
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent
ROOT = EXT.parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)

from branlang import extensions  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang import run  # noqa: E402
from branlang.common import BranError  # noqa: E402


class Error(BranError):
    pass


def load():
    return extensions.load_extension("daq", Error, lambda f, args: f(*args), callable)


D = load()
failures = []


def call(name, *args):
    return D[name](list(args))


def check(label, condition, detail=""):
    if not condition:
        failures.append(f"{label}: {detail}")


def near(label, got, want, tol=1e-9):
    if isinstance(got, (list, tuple)):
        ok = len(got) == len(want) and all(abs(g - w) <= tol * max(1.0, abs(w)) for g, w in zip(got, want))
    else:
        ok = abs(got - want) <= tol * max(1.0, abs(want))
    if not ok:
        failures.append(f"{label}: got {got}, want {want}")


def error(label, fn, contains=""):
    try:
        fn()
    except Error as e:
        check(label, contains in str(e), f"message {str(e)!r} lacks {contains!r}")
        return str(e)
    except Exception as e:  # any Python exception escaping is a bug
        failures.append(f"{label}: Python {type(e).__name__} escaped: {e}")
        return None
    failures.append(f"{label}: expected an error")
    return None


# ---- the manifest and the members ---------------------------------------------------
info = extensions.find_extension("daq", include_user=False)
check("manifest loads", info is not None and "error" not in info, repr(info))
check("capabilities", info["capabilities"] == ["files"], repr(info.get("capabilities")))
check("no requirements", info["requires"] == [], repr(info.get("requires")))
for alias, original in info["aliases"].items():
    check(f"alias {alias}", D[alias] is D[original], "")

# ---- signals ------------------------------------------------------------------------
sine = call("signal", "sine", {"amplitude": 3, "frequency": 2, "offset": 1})
ts = [i / 1000 for i in range(1000)]
values = [call("value", sine, t) for t in ts]
near("sine formula", values, [1 + 3 * math.sin(2 * math.pi * 2 * t) for t in ts], 1e-11)
near("sine peak = offset + amplitude", max(values), 4, 1e-6)
near("sine trough = offset - amplitude", min(values), -2, 1e-6)
rec = call("record", sine, {"rate": 1000, "duration": 1})
ups = [e for e in call("crossings", rec, 1.5) if e["direction"] == "up"]
check("sine frequency: 2 upward crossings a second", len(ups) == 2, repr(ups))
near("sine period from crossings", ups[1]["t"] - ups[0]["t"], 0.5, 1e-6)
square = call("signal", "square", {"amplitude": 2, "frequency": 4})
check("square levels", {call("value", square, t) for t in ts} == {2.0, -2.0}, "")
near("square duty cycle 50%", sum(call("value", square, t) > 0 for t in ts) / len(ts), 0.5, 1e-9)
near("ramp slope", call("value", call("signal", "ramp", {"amplitude": 0.5}), 8), 4)
step = call("signal", "step", {"amplitude": 5, "delay": 2.5, "offset": 1})
check("step before/after", call("value", step, 2.49) == 1 and call("value", step, 2.5) == 6, "")
noise = call("signal", "noise", {"amplitude": 2, "seed": 3})
nrec = call("record", noise, {"rate": 100, "samples": 20000})
check("noise mean near 0", abs(statistics.fmean(nrec["values"])) < 0.05, statistics.fmean(nrec["values"]))
check("noise std near amplitude", abs(statistics.pstdev(nrec["values"]) - 2) < 0.05,
      statistics.pstdev(nrec["values"]))
again = call("record", call("signal", "noise", {"amplitude": 2, "seed": 3}), {"rate": 100, "samples": 20000})
check("same seed, same noise", again["values"] == nrec["values"], "")
temp = call("signal", "temperature")
tvals = [call("value", temp, t) for t in range(0, 100)]
check("temperature stays near 20 C", all(17 < v < 23 for v in tvals), repr(tvals[:5]))
check("values are floats", all(isinstance(v, float) for v in tvals), "")

# ---- functions as sources, several channels -----------------------------------------
two = call("record", {"a": lambda t: t * t, "b": lambda t: -t}, {"rate": 4, "samples": 9})
check("channel names", two["names"] == ["a", "b"], repr(two["names"]))
near("times", two["t"], [i / 4 for i in range(9)])
near("function channel", call("channel", two, "a"), [(i / 4) ** 2 for i in range(9)])
check("values is the first channel", two["values"] == two["channels"]["a"], "")
check("duration gives rate * duration samples", len(call("record", sine, {"rate": 10, "duration": 2.5})["t"]) == 25, "")

# ---- statistics against Python's statistics module ----------------------------------
data = nrec["values"][:500]
s = call("summary", data)
check("summary count", s["count"] == 500, s["count"])
near("summary mean", s["mean"], statistics.fmean(data), 1e-12)
near("summary std (population)", s["std"], statistics.pstdev(data), 1e-12)
check("summary min/max", s["min"] == min(data) and s["max"] == max(data), "")
near("average", call("average", data), statistics.fmean(data), 1e-12)
near("average of a channel", call("average", two, "b"), statistics.fmean(two["channels"]["b"]), 1e-12)

# ---- processing ---------------------------------------------------------------------
xs = [float(i % 7) for i in range(50)]
sm = call("smooth", xs, 5)
near("moving average", sm, [statistics.fmean(xs[max(0, i - 4):i + 1]) for i in range(50)], 1e-12)
near("decimate", call("decimate", xs, 4), xs[::4])
dec = call("decimate", rec, 10)
check("decimate rate", dec["rate"] == 100 and len(dec["t"]) == 100, repr(dec["rate"]))
lin = call("record", lambda t: 3 * t + 1, {"rate": 2, "samples": 11})
res = call("resample", lin, 10)
near("resample is linear", res["values"], [3 * t + 1 for t in res["t"]], 1e-9)
check("resample length", len(res["t"]) == 51, len(res["t"]))
near("crossing interpolation", [e["t"] for e in call("crossings", lin, 5.5)], [1.5])

# ---- CSV round trip in a temporary folder ------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "data.csv")
    rows = call("save_csv", two, path)
    check("save_csv row count", rows == 9, rows)
    with open(path, encoding="utf-8") as f:
        first_line = f.readline().strip()
    check("csv header", first_line == "t,a,b", first_line)
    back = call("load_csv", path)
    check("csv round trip", back["t"] == two["t"] and back["channels"] == two["channels"]
          and back["names"] == two["names"], repr(back))
    check("csv rate", back["rate"] == 4, repr(back["rate"]))
    call("save_csv", nrec, path)
    check("csv keeps every digit", call("load_csv", path)["values"] == nrec["values"], "")
    log_path = os.path.join(tmp, "log.csv")
    lg = call("logger", log_path, ["x"])
    for i in range(3):
        call("log", lg, i, i * 1.5)
    check("logger rows", call("load_csv", log_path)["values"] == [0.0, 1.5, 3.0], "")
    for what, data, table in (
            ("Excel's Unicode text", "Zeit\tW\u00e4rme\r\n0\t1,5\r\n".encode("utf-16"), {"Zeit": [0], "W\u00e4rme": [1.5]}),
            ("a byte order mark", b"\xef\xbb\xbfa,b\r\n1,-2e3\r\n", {"a": [1], "b": [-2000.0]}),
            ("an old Windows file", b"caf\xe9,b\n1,2\n", {"caf\u00e9": [1], "b": [2]}),
            ("empty columns at the end", b"a,b,,\n1,2,,\n,,,\n3,4,,\n", {"a": [1, 3], "b": [2, 4]}),
            ("a comma for thousands", b"a\tb\n1.5\t1,234\n", {"a": [1.5], "b": ["1,234"]}),
            ("a line break inside quotes", b'a,b\n"x\ny",2\n', {"a": ["x\ny"], "b": [2]}),
            ("only names", b"a,b\n", {"a": [], "b": []})):
        with open(path, "wb") as f:
            f.write(data)
        got = call("load_table", path)
        check("load_table: " + what, got == table, repr(got))
    for data, message in ((b"PK\x03\x04...", "is a spreadsheet, not a CSV file"), (bytes(range(256)), "can't be read as text"),
                          (b"\n \n", "is empty"), (b"a,b\n1,2,3\n", "has 3 values on line 2, but 2 columns")):
        with open(path, "wb") as f:
            f.write(data)
        error("load_table: " + message, lambda: call("load_table", path), message)
    error("missing file", lambda: call("load_csv", os.path.join(tmp, "nope.csv")), "there is no file")
    error("unwritable path", lambda: call("save_csv", two, os.path.join(tmp, "no", "dir", "x.csv")),
          "cannot write the file")

# ---- real time waits ----------------------------------------------------------------
start = time.monotonic()
call("record", lambda t: t, {"rate": 20, "samples": 5, "real_time": True})
elapsed = time.monotonic() - start
check("real_time waits between samples", 0.18 <= elapsed < 2, f"took {elapsed:.3f} s")
start = time.monotonic()
call("record", lambda t: t, {"rate": 20, "samples": 5})
check("virtual time does not wait", time.monotonic() - start < 0.1, "")

# ---- errors are BranLang errors -----------------------------------------------------
error("bad kind", lambda: call("signal", "triangle"), "the kind must be one of")
error("source gives text", lambda: call("record", lambda t: "x", {"samples": 2}), "did not give a number")
error("bad record options", lambda: call("record", sine, []), "the options must be an object")
error("crossings of text", lambda: call("crossings", "abc", 1), "needs a recording or an array")

# ---- safe mode ----------------------------------------------------------------------
for engine in ("vm", "ast"):
    out, err = io.StringIO(), io.StringIO()
    with stdlib.safe_mode(), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            run('import "daq"\nshow(daq.kinds)', engine=engine)
            failures.append(f"safe mode {engine}: import \"daq\" was not blocked")
        except BranError:
            pass
    check(f"safe mode {engine}: blocked with fixed text",
          "The 'daq' extension uses files, which is turned off in the web playground (safe mode)." in err.getvalue(),
          err.getvalue())
    out = io.StringIO()
    with stdlib.safe_mode(), contextlib.redirect_stdout(out):
        run('try:\n    import "daq"\ncatch e:\n    show("caught")\n', engine=engine)
    check(f"safe mode {engine}: try/catch catches it", out.getvalue() == "caught\n", out.getvalue())

# Defence in depth: even when the server allows the "files" capability, the file functions refuse.
os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "files"
try:
    with stdlib.safe_mode():
        safe = load()
        error("safe save_csv", lambda: safe["save_csv"]([two, "x.csv"]),
              "Saving files is turned off in the web playground (safe mode).")
        error("safe load_csv", lambda: safe["load_csv"](["x.csv"]),
              "Reading files is turned off in the web playground (safe mode).")
        error("safe load_table", lambda: safe["load_table"](["x.csv"]), "Reading files is turned off")
        error("safe logger", lambda: safe["logger"](["x.csv", ["a"]]), "Saving files is turned off")
        error("safe log", lambda: safe["log"]([{"path": "x.csv", "names": ["a"], "count": 0}, 0, 1]),
              "Saving files is turned off")
        check("safe mode: signals still work", safe["value"]([safe["signal"](["ramp"]), 2]) == 2.0, "")
finally:
    os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)
check("safe mode is off again", not stdlib.is_safe_mode(), "")
check("no x.csv was written", not os.path.exists("x.csv"), "")

if failures:
    print(f"daq check: {len(failures)} problem(s)")
    for f in failures:
        print("  " + f)
    sys.exit(1)
print("daq check: all passed")
