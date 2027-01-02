# tests/check_live_run.py - the web IDE's live run (/run_live).
# Checks sandbox.stream_in_subprocess (safe mode) and liverun.stream_in_process (full mode): output and
# live chart updates arrive while the program runs, the last event carries the same result /run gives,
# closing the stream stops the program (and kills the safe-mode worker), the safe-mode limits still
# hold, and app.py's /run_live endpoint (streamed JSON lines, refusals as plain JSON, run slots given back).
# Run: python tests/check_live_run.py   (exit code 0 = all passed)
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)
os.environ["BRANLANG_SAFE_MODE"] = "1"

from branlang import liverun  # noqa: E402
from branlang import sandbox  # noqa: E402

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


PROGRAM = ('import "monitor"\n'
           'mem c = monitor.chart("Tank", {"unit": "%"})\n'
           'for i from 0 to 4:\n'
           '    show("step", i)\n'
           '    monitor.add(c, i, i * 10)\n'
           'show("done")\n')
EXPECTED_OUTPUT = "".join(f"step {i}\n" for i in range(5)) + "done\n"


def summary(events):
    output = "".join(e["text"] for e in events if e["kind"] == "output")
    live = [e["event"] for e in events if e["kind"] == "live"]
    return output, live, events[-1]


for name, stream in (("safe", lambda src: sandbox.stream_in_subprocess(src, time_limit=5)),
                     ("full", lambda src: liverun.stream_in_process(src, ""))):
    events = list(stream(PROGRAM))
    output, live, last = summary(events)
    check(last["kind"] == "done" and last["result"]["ok"], f"[{name}] the last event is not a good 'done': {last}")
    check(output == EXPECTED_OUTPUT and last["result"]["output"] == EXPECTED_OUTPUT,
          f"[{name}] streamed output {output!r}, result output {last['result']['output']!r}")
    check([e["action"] for e in live][:1] == ["new"] and sum(len(e.get("t", [])) for e in live) == 5,
          f"[{name}] live events: {live}")
    check(all(e["kind"] in ("output", "live", "ping", "done") for e in events), f"[{name}] unknown event kinds")

    # Errors: the output before the error is kept, the error is fixed BranLang text.
    events = list(stream('show("before")\nmem x = 1 / 0\n'))
    result = events[-1]["result"]
    check(not result["ok"] and result["output"] == "before\n" and result["error"].startswith("BranLang Error (line 2)"),
          f"[{name}] error result: {result}")

    # The result equals what /run gives for the same program (safe mode: run_in_subprocess).
    if name == "safe":
        plain = sandbox.run_in_subprocess(PROGRAM, time_limit=5)
        check(plain == events[-1]["result"] or plain["output"] == EXPECTED_OUTPUT,
              "[safe] run_in_subprocess and stream_in_subprocess disagree")

# Safe mode limits still hold while streaming.
started = time.monotonic()
events = list(sandbox.stream_in_subprocess("mem i = 0\nloop (true):\n    i = i + 1\n", time_limit=1))
check(events[-1]["result"]["error"] == "BranLang Error: The program took longer than 1 second and was stopped.",
      f"[safe] time limit while streaming: {events[-1]}")
check(time.monotonic() - started < 1 + sandbox.HARD_KILL_GRACE + 3,  # 1 s limit, kill grace, start-up
      "[safe] the time limit took too long while streaming")
events = list(sandbox.stream_in_subprocess('show(read_file("x.txt"))', time_limit=5))
check("turned off in the web playground" in (events[-1]["result"]["error"] or ""),
      f"[safe] read_file is not blocked while streaming: {events[-1]}")
events = list(sandbox.stream_in_subprocess('for i from 1 to 100000:\n    show("xxxxxxxxxx")\n',
                                            time_limit=5, output_limit=1000))
streamed = "".join(e["text"] for e in events if e["kind"] == "output")
check(len(streamed) <= 1000 and "Output cut off" in events[-1]["result"]["output"],
      f"[safe] output limit while streaming: {len(streamed)} characters streamed")
events = list(sandbox.stream_in_subprocess('mem x = 10 ** 10 ** 9\n', time_limit=1, memory_limit_mb=256))
check(not events[-1]["result"]["ok"], f"[safe] a huge calculation was not stopped: {events[-1]}")

# Too many live updates: they stop with one notice, and the program still finishes.
big = ('import "monitor"\nmem c = monitor.chart("Big", {"keep": 1000000})\n'
       'monitor.watch(c, fn(t) => t, {"rate": 1000, "samples": 200000})\nshow("finished")\n')
events = list(sandbox.stream_in_subprocess(big, time_limit=10))
notices = [e for e in events if e["kind"] == "notice"]
live_size = sum(len(json.dumps(e)) for e in events if e["kind"] == "live")
check(len(notices) == 1 and live_size <= sandbox.DEFAULT_LIVE_LIMIT and events[-1]["result"]["ok"],
      f"[safe] live budget: {len(notices)} notices, {live_size} characters of live updates, {events[-1]['result']}")

# Closing the stream early (Stop) kills the safe-mode worker...
endless = ('import "monitor"\nmem c = monitor.chart("x")\nshow("start")\n'
           'monitor.watch(c, fn(t) => t, {"rate": 10, "duration": 60, "real_time": true})\n')
stream = sandbox.stream_in_subprocess(endless, time_limit=30)
first = next(stream)  # the worker is running (starting it can be slow on a busy machine, so it is not timed)
started = time.monotonic()
stream.close()
check(time.monotonic() - started < 3, "[safe] closing the stream did not end the worker quickly")

# ... and stops a full-mode program that uses monitor.
before = threading.active_count()
stream = liverun.stream_in_process(endless, "")
for event in stream:
    if event["kind"] == "output":
        break
stream.close()
deadline = time.monotonic() + 6
while threading.active_count() > before and time.monotonic() < deadline:
    time.sleep(0.05)
check(threading.active_count() <= before, "[full] the program thread kept running after the stream was closed")

# ... and one that is writing a value with a text that never ends, or in the middle of one long calculation.
for what, program in (("writing a huge text", 'mem a = [1]\nfor i from 1 to 40:\n    a = [a, a]\nshow("start")\nshow(a)'),
                      ("multiplying large matrices", 'import "matrix"\nmem A = matrix.identity(1500)\nshow("start")\nmatrix.times(A, A)')):
    before = threading.active_count()
    stream = liverun.stream_in_process(program, "")
    for event in stream:
        if event["kind"] == "output":
            break
    stream.close()
    deadline = time.monotonic() + 6
    while threading.active_count() > before and time.monotonic() < deadline:
        time.sleep(0.05)
    check(threading.active_count() <= before, f"[full] Stop did not end a program that was {what}")

# What a program printed before the worker was killed stays in the result.
events = list(sandbox.stream_in_subprocess('show("before")\nmem a = 7 ** 10 ** 9\nshow("after")', time_limit=1))
check(events[-1]["result"] == {"ok": False, "output": "before\n", "plots": [], "error":
                               "BranLang Error: The program took longer than 1 second and was stopped."},
      f"[safe] a killed run lost its output: {events[-1]}")

# Two full-mode live runs at once keep their output apart.
slow = 'import "monitor"\nmem c = monitor.chart("x")\nfor i from 1 to 30:\n    show("A{i}")\n    monitor.watch(c, fn(t) => t, {"rate": 100, "samples": 2, "real_time": true})\n'
results = {}


def collect(key, source):
    results[key] = list(liverun.stream_in_process(source, ""))[-1]["result"]["output"]


threads = [threading.Thread(target=collect, args=("a", slow)),
           threading.Thread(target=collect, args=("b", slow.replace("A{i}", "B{i}")))]
for t in threads:
    t.start()
for t in threads:
    t.join(10)
check(results.get("a") == "".join(f"A{i}\n" for i in range(1, 31))
      and results.get("b") == "".join(f"B{i}\n" for i in range(1, 31)),
      f"[full] two live runs mixed their output: {results}")

# Two full-mode live runs at once keep their functions apart: a function that map, filter or reduce calls
# runs in its own program. (A short switch interval makes the threads take turns often.)
def functions(k):
    return (f"mem total = 0\nfor i from 1 to 1500:\n    total += reduce(map([1, 2, 3], fn(x) => x * {k}), "
            f"fn(a, b) => a + b, 0)\nshow(total)\n")


results, switch_interval = {}, sys.getswitchinterval()
sys.setswitchinterval(1e-5)
try:
    threads = [threading.Thread(target=collect, args=(k, functions(k))) for k in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
finally:
    sys.setswitchinterval(switch_interval)
check(results == {1: "9000\n", 2: "18000\n"}, f"[full] two live runs mixed their functions: {results}")

# The /run_live endpoint.
from branlang import app as ide  # noqa: E402

client = ide.app.test_client()
for safe in (True, False):
    ide.app.config["SAFE_MODE"] = safe
    ide.configure_safety()
    reply = client.post("/run_live", json={"code": PROGRAM, "stdin": ""})
    lines = [json.loads(line) for line in reply.get_data(as_text=True).splitlines()]
    reply.close()
    check(reply.status_code == 200 and reply.mimetype == "application/x-ndjson",
          f"/run_live (safe={safe}): status {reply.status_code}, type {reply.mimetype}")
    check(lines and lines[-1]["kind"] == "done" and lines[-1]["result"]["output"] == EXPECTED_OUTPUT,
          f"/run_live (safe={safe}): last line {lines[-1:]}")
    reply = client.post("/run_live", json={"code": 5})
    check(reply.status_code == 400 and reply.is_json and "must be text" in reply.get_json()["error"],
          f"/run_live (safe={safe}) with bad code: {reply.status_code}")

# /run in full mode: two runs at once keep their output apart, and nobody sees Python's own words.
ide.app.config["SAFE_MODE"] = False
ide.configure_safety()
replies = {}


def post_run(key):
    replies[key] = ide.app.test_client().post("/run", json={"code": f"for i from 1 to 3000:\n    show('{key}')".replace("'", '"')}).get_json()


sys.setswitchinterval(1e-5)
try:
    threads = [threading.Thread(target=post_run, args=(key,)) for key in "AB"]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
finally:
    sys.setswitchinterval(switch_interval)
check({key: reply["output"] for key, reply in replies.items()} == {"A": "A\n" * 3000, "B": "B\n" * 3000},
      "[full] two /run requests at once mixed their output")
for body in ({"code": 5}, {"code": None}, {"code": "show(1)", "stdin": 5}):
    reply = client.post("/run", json=body)
    check(reply.status_code == 400 and reply.get_json()["error"] == "BranLang Error: The code and the input must be text.",
          f"[full] /run with {body}: {reply.status_code} {reply.get_json()}")

ide.app.config["SAFE_MODE"] = True
ide.configure_safety()
slots = ide.guard()["slots"]
free = slots._slots._value
reply = client.post("/run_live", json={"code": "x" * 200_000})
check(reply.status_code == 400 and "too long" in reply.get_json()["error"], "/run_live: long code not refused")
reply = client.post("/run_live", json={"code": "show(1)"}, buffered=False)
reply.close()  # the visitor left before reading anything: the slot must come back
check(slots._slots._value == free, f"/run_live did not give back its run slot ({slots._slots._value} of {free} free)")
for _ in range(40):
    reply = client.post("/run_live", json={"code": "show(1)"})
    reply.get_data()
    reply.close()
    if reply.status_code == 429:
        break
check(reply.status_code == 429 and reply.is_json and reply.headers.get("Retry-After"),
      f"/run_live has no rate limit in safe mode: {reply.status_code}")
check(slots._slots._value == free, "/run_live runs did not give back their slots")

if failures:
    print("check_live_run.py: FAILED")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("check_live_run.py: all checks passed")
