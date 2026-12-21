# extensions/monitor/tests/check_monitor.py - live behaviour of the monitor extension.
# Checks what golden tests cannot see: the live updates sent through stdlib.capture_live (batches, the
# last batch at the end of the run, clear/shown), that Stop ends monitor.add and monitor.watch on both
# engines, that real_time really waits and respects the safe-mode time limit, that the extension loads in
# safe mode (it has no capabilities) and that monitor.save shows the chart there instead of writing it.
# Run: python extensions/monitor/tests/check_monitor.py   (exit code 0 = all passed)
import contextlib
import io
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent
ROOT = EXT.parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)

from branlang import stdlib  # noqa: E402
from branlang import run  # noqa: E402
from branlang.common import BranError, LimitError, describe  # noqa: E402

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


def run_live(source, engine="vm", stop=None):
    """Run source with live updates on; returns (events, output, error text or None, figures)."""
    events, out, error = [], io.StringIO(), None
    with stdlib.capture_figures() as figures, stdlib.capture_live(events.append, stop):
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                run(source, engine=engine)
        except BranError as e:
            error = describe(e)
    return events, out.getvalue(), error, list(figures)


def points(events, chart_id=1):
    t, values = [], None
    for e in events:
        if e["action"] == "points" and e["id"] == chart_id:
            t += e["t"]
            values = e["values"] if values is None else [a + b for a, b in zip(values, e["values"])]
    return t, values


for engine in ("vm", "ast"):
    # Live updates: "new" first, every point exactly once and in order, the last batch at the end.
    src = ('import "monitor"\n'
           'mem c = monitor.chart("Tank", {"names": ["level", "flow"], "unit": "%", "high": {"level": 80}})\n'
           'for i from 0 to 999:\n'
           '    monitor.add(c, i * 0.1, [i, 2 * i])\n')
    events, out, error, _ = run_live(src, engine)
    check(error is None, f"[{engine}] live run failed: {error}")
    check(events and events[0]["action"] == "new", f"[{engine}] the first live event is not 'new': {events[:1]}")
    new = events[0]
    check(new["title"] == "Tank" and new["names"] == ["level", "flow"] and new["unit"] == "%"
          and new["high"] == {"level": 80, "flow": None} and new["keep"] == 10_000,
          f"[{engine}] wrong 'new' event: {new}")
    t, values = points(events)
    check(len(t) == 1000 and values[0] == list(range(1000)) and values[1] == [2 * i for i in range(1000)],
          f"[{engine}] live points lost or repeated: {len(t)} points")
    check(all(a <= b for a, b in zip(t, t[1:])), f"[{engine}] live points out of order")
    batches = [e for e in events if e["action"] == "points"]
    check(len(batches) < 100, f"[{engine}] {len(batches)} live batches for a fast loop; they should be grouped")

    # Nothing is sent outside a live run, and the CLI output is unchanged.
    events_outside = []
    stdlib.on_live_finish(lambda: events_outside.append("flushed"))
    check(stdlib.emit_live({"x": 1}) is False and not stdlib.is_live() and not events_outside,
          f"[{engine}] live updates leak outside capture_live")

    # clear and shown events; monitor.show still gives the picture.
    src = ('import "monitor"\nmem c = monitor.chart("A")\nmonitor.add(c, 0, 1)\nmonitor.clear(c)\n'
           'monitor.add(c, 1, 2)\nmonitor.show(c)\n')
    events, out, error, figures = run_live(src, engine)
    actions = [e["action"] for e in events]
    check(error is None and actions == ["new", "points", "clear", "points", "shown"],
          f"[{engine}] wrong live events for clear/show: {actions} {error}")
    check(len(figures) == 1 and figures[0].startswith("<svg") and out == "",
          f"[{engine}] monitor.show in the IDE: {len(figures)} figures, output {out!r}")

    # Stop: an endless monitoring loop ends with the fixed message, which try/catch cannot catch.
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    src = ('import "monitor"\nmem c = monitor.chart("Forever")\nmem i = 0\n'
           'loop (true):\n    try:\n        monitor.add(c, i, i)\n    catch e:\n        show("caught", e)\n'
           '    i = i + 1\n')
    started = time.monotonic()
    events, out, error, _ = run_live(src, engine, stop)
    check(error == "BranLang Error: The program was stopped." and "caught" not in out,
          f"[{engine}] Stop during monitor.add: {error!r} {out[:80]!r}")
    check(time.monotonic() - started < 3, f"[{engine}] Stop took too long")

    # Stop during a real-time watch returns quickly, not after the whole duration.
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    src = ('import "monitor"\nmem c = monitor.chart("Slow")\n'
           'monitor.watch(c, fn(t) => t, {"rate": 2, "duration": 30, "real_time": true})\n')
    started = time.monotonic()
    events, out, error, _ = run_live(src, engine, stop)
    took = time.monotonic() - started
    check(error == "BranLang Error: The program was stopped." and took < 1.5,
          f"[{engine}] Stop during monitor.watch: {error!r} after {took:.2f} s")

# real_time waits: 6 samples at 10 per second take about half a second; virtual time does not wait.
for real_time, low, high in (("true", 0.45, 1.5), ("false", 0.0, 0.3)):
    started = time.monotonic()
    with contextlib.redirect_stdout(io.StringIO()):
        run('import "monitor"\nmem c = monitor.chart("x")\n'
            f'monitor.watch(c, fn(t) => t, {{"rate": 10, "samples": 6, "real_time": {real_time}}})\n')
    took = time.monotonic() - started
    check(low <= took <= high, f"real_time {real_time}: 6 samples at 10/s took {took:.2f} s")

# Safe mode: monitor loads (no capabilities), real_time stops at the time limit with the usual message,
# and monitor.save shows the chart instead of writing a file.
with tempfile.TemporaryDirectory() as tmp:
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        out = io.StringIO()
        error = None
        started = time.monotonic()
        with stdlib.capture_figures() as figures, stdlib.safe_mode(time_limit=1):
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    run('import "monitor"\nmem c = monitor.chart("x")\nmonitor.add(c, 0, 1)\n'
                        'monitor.save(c, "chart.svg")\n'
                        'monitor.watch(c, fn(t) => t, {"rate": 4, "duration": 60, "real_time": true})\n')
            except LimitError as e:
                error = describe(e)
        took = time.monotonic() - started
        check(error == "BranLang Error: The program took longer than 1 second and was stopped.",
              f"safe mode real_time watch: {error!r}")
        check(took < 2, f"safe mode real_time watch ran {took:.2f} s with a 1 s limit")
        check(len(figures) == 1 and not os.path.exists("chart.svg") and "turned off in the web playground" in out.getvalue(),
              f"monitor.save in safe mode: {len(figures)} figures, file written: {os.path.exists('chart.svg')}")
    finally:
        os.chdir(cwd)

if failures:
    print("check_monitor.py: FAILED")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("check_monitor.py: all checks passed")
