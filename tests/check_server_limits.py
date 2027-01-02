# tests/check_server_limits.py - four problems a review found in the web IDE on a shared server, each
# reproduced here and shown fixed (run by run_tests.py):
#   1. plots: a short program with huge plots made the server hold hundreds of MB per run
#   2. run slots: a visitor who never reads the streamed reply kept a run slot (and a server thread) for ever
#   3. Stop in full mode: closing a live run did not end an ordinary loop, so it ran (and used memory) on
#   4. full mode answered any web page: no check of the Host and Origin headers (DNS rebinding, CSRF)
# Run: python tests/check_server_limits.py   (exit code 0 = all passed)
import json
import os
import select
import socket
import subprocess
import tempfile
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)

from branlang import liverun  # noqa: E402
from branlang import sandbox  # noqa: E402
from branlang import stdlib  # noqa: E402

failures = []


def check(name, condition, detail=""):
    if not condition:
        failures.append(f"{name} {detail}".strip())


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(**settings):
    """python app.py in a subprocess on a free port; returns (process, port)."""
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRANLANG_")}
    env.update({"BRANLANG_PORT": str(port), **settings})
    log = tempfile.TemporaryFile()
    server = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env, stdout=log, stderr=log)
    deadline = time.monotonic() + 90  # a Mac can take long to look up its own name, which the server does first
    while time.monotonic() < deadline and server.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return server, port
        except OSError:
            time.sleep(0.1)
    ended = server.poll()
    server.kill()
    server.wait()
    log.seek(0)
    raise RuntimeError(f"the test server did not start (exit code {ended}): " + log.read().decode(errors="replace")[-2000:])


def post(port, path, payload, headers=None):
    """(status, JSON reply) for a POST to the test server."""
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, json.loads(reply.read().splitlines()[-1])
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# ---- 1. plots ------------------------------------------------------------------------------------
BIG_PLOTS = ('import "plot"\nmem xs = range(50000)\nfor k from 1 to 6:\n'
             '    plot.line(xs, xs)\n    plot.show()\nshow("finished")\n')  # about 600,000 characters a plot
LIMIT = 1_500_000

result = sandbox.run_in_subprocess(BIG_PLOTS, time_limit=10, plot_limit=LIMIT)
kept = sum(len(p) for p in result["plots"])
check("plots: the program still finishes", result["ok"] and result["output"].endswith("finished\n"), result["error"])
check("plots: kept within the limit", 0 < kept <= LIMIT and len(result["plots"]) < 6, (kept, len(result["plots"])))
check("plots: one note says plots were dropped",
      result["output"].count("[Plot not shown") == 1 and f"{LIMIT:,}" in result["output"], result["output"][:300])
events = list(sandbox.stream_in_subprocess(BIG_PLOTS, time_limit=10, plot_limit=LIMIT))
streamed = events[-1]["result"]
check("plots: the same limit while streaming", streamed["ok"] and sum(len(p) for p in streamed["plots"]) == kept,
      streamed["error"])
small = sandbox.run_in_subprocess('import "plot"\nplot.line([1, 2], [3, 4])\nplot.show()\n', time_limit=10)
check("plots: a normal plot is kept", small["ok"] and len(small["plots"]) == 1 and "Plot not shown" not in small["output"])

# The limit lives in stdlib.capture_figures: nothing captured past it, and no limit outside safe mode.
with stdlib.capture_figures(10) as figures:
    for svg in ("<svg1>", "<svg2>", "<s>"):
        with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
            stdlib.emit_figure(svg)
check("capture_figures: limit", figures == ["<svg1>"], figures)
with stdlib.capture_figures() as figures:
    stdlib.emit_figure("x" * 100_000)
check("capture_figures: no limit by default", len(figures) == 1)

# A huge error message is shortened.
result = sandbox.run_in_subprocess('mem s = "x" * 2000000\nthrow s\n', time_limit=10)
check("error text is limited", not result["ok"] and len(result["error"]) < sandbox.ERROR_LIMIT + 100,
      len(result["error"] or ""))

# Characters above U+FFFF (emoji) take 12 characters each in the worker's JSON: a run within its limits
# must still come through.
EMOJI = ('import "plot"\nplot.title("\U0001F600" * 300000)\nplot.line([1, 2], [3, 4])\nplot.show()\n'
         'show("\U0001F600" * 60000)\n')
result = sandbox.run_in_subprocess(EMOJI, time_limit=10)
check("emoji within the limits come through", result["ok"] and len(result["plots"]) == 1
      and len(result["output"]) == 60001, result["error"])

# The server's own bound: it never reads more than reply_limit characters from a worker, even if the worker
# sends more than its limits allow (simulated with a tiny bound).
real_reply_limit = sandbox.reply_limit
sandbox.reply_limit = lambda output_limit, plot_limit: 1000
try:
    result = sandbox.run_in_subprocess('for i from 1 to 500:\n    show("xxxxxxxxxx")\n', time_limit=10)
    check("reply bound (/run)", result == sandbox._failed(sandbox.TOO_LARGE_MESSAGE), result["error"])
    events = list(sandbox.stream_in_subprocess('show("x" * 5000)\n', time_limit=10))
    check("reply bound (/run_live)", events[-1]["result"] == sandbox._failed(sandbox.TOO_LARGE_MESSAGE),
          events[-1]["result"]["error"])
finally:
    sandbox.reply_limit = real_reply_limit

# ---- 2. run slots and visitors who stop reading ---------------------------------------------------
# on_exit is called when the worker ends, even though nobody reads the events any more.
exited = threading.Event()
stream = sandbox.stream_in_subprocess('loop (true):\n    show("busy")\n', time_limit=1, on_exit=exited.set)
next(stream)  # started; now nobody reads
check("on_exit runs when nobody reads", exited.wait(1 + sandbox.HARD_KILL_GRACE + 3))
stream.close()

# Through a real server, behind one trusted proxy so the test can be several visitors (X-Forwarded-For).
# Visitor 10.0.0.1 sends two runs and never reads the replies (about 8 MB of plots each, far more than the
# connection's buffers hold); 2 run slots, at most 2 open requests per visitor.
STUCK_PLOTS = BIG_PLOTS.replace("range(50000)", "range(120000)")


def server_threads(server):
    """How many threads the server process has (Linux only), or None."""
    try:
        return len(os.listdir(f"/proc/{server.pid}/task"))
    except OSError:
        return None


def raw_post(port, path, payload, visitor, rcvbuf=None):
    """A socket that has sent a POST and has not read anything."""
    body = json.dumps(payload).encode()
    s = socket.socket()
    if rcvbuf:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
    s.connect(("127.0.0.1", port))
    s.sendall(b"POST %s HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
              b"X-Forwarded-For: %s\r\nConnection: close\r\nContent-Length: %d\r\n\r\n"
              % (path.encode(), visitor.encode(), len(body)) + body)
    return s


server, port = start_server(BRANLANG_SAFE_MODE="1", BRANLANG_TIME_LIMIT="4", BRANLANG_MAX_RUNS="2",
                            BRANLANG_SEND_TIMEOUT="3", BRANLANG_PLOT_LIMIT="20000000", BRANLANG_PROXY_COUNT="1",
                            BRANLANG_OPEN_PER_VISITOR="2")
try:
    post(port, "/run", {"code": "show(1)"}, {"X-Forwarded-For": "10.0.0.9"})
    threads_before = server_threads(server)
    stuck = [raw_post(port, "/run_live", {"code": STUCK_PLOTS}, "10.0.0.1", rcvbuf=4096) for _ in range(2)]
    for s in stuck:  # the reply has started, so the server has counted this request; read no further
        s.settimeout(30)
        check("slow readers: the first two requests are accepted", s.recv(12) == b"HTTP/1.1 200")
    status, reply = post(port, "/run", {"code": "show(1)"}, {"X-Forwarded-For": "10.0.0.1"})
    check("slow readers: a third open request from the same visitor is refused",
          status == 429 and "at once" in reply.get("error", ""), (status, reply.get("error")))
    time.sleep(4 + sandbox.HARD_KILL_GRACE + 0.5)  # both programs are over; their replies are still unread
    status, reply = post(port, "/run", {"code": 'show("hello")'}, {"X-Forwarded-For": "10.0.0.2"})
    check("slow readers: another visitor can still run", status == 200 and reply.get("output") == "hello\n",
          (status, reply.get("error")))
    time.sleep(3 + 3)  # past the send timeout: the server must have given up on both connections
    threads_after = server_threads(server)
    check("slow readers: the server threads writing to them are free again",
          threads_before is None or threads_after <= threads_before, (threads_before, threads_after))
    status, _ = post(port, "/run", {"code": "show(1)"}, {"X-Forwarded-For": "10.0.0.1"})
    check("slow readers: the visitor can run again once those replies are dropped", status == 200, status)
    for s in stuck:
        s.close()

    # A visitor who reads steadily (about 1 MB/s here) gets the whole reply, even though one piece of it,
    # the last line, is far bigger than what can be sent within the 3 s send timeout at that speed.
    import http.client
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/run_live", json.dumps({"code": STUCK_PLOTS}),
                       {"Content-Type": "application/json", "X-Forwarded-For": "10.0.0.3"})
    response = connection.getresponse()
    received = bytearray()
    try:
        while True:
            piece = response.read(256 * 1024)
            if not piece:
                break
            received += piece
            time.sleep(0.25)
    except (http.client.HTTPException, OSError):
        pass  # the server cut the reply off: the check below fails
    connection.close()
    last = received.rstrip().rsplit(b"\n", 1)[-1]
    try:
        done = json.loads(last)
    except ValueError:
        done = {}
    done = done if isinstance(done, dict) else {}
    check("steady slow reader gets the whole reply", done.get("kind") == "done" and done["result"]["ok"]
          and len(done["result"]["plots"]) == 6, (len(received), last[:80]))
finally:
    server.kill()
    server.wait()

# A slow upload: the request must arrive within BRANLANG_UPLOAD_TIME_LIMIT, or it gets 408.
# A reply the visitor reads too slowly is cut off as broken (not ended as if it were whole).
server, port = start_server(BRANLANG_SAFE_MODE="1", BRANLANG_UPLOAD_TIME_LIMIT="2", BRANLANG_TIME_LIMIT="3",
                            BRANLANG_SEND_TIME_LIMIT="1", BRANLANG_PLOT_LIMIT="20000000",
                            BRANLANG_OPEN_PER_VISITOR="40", BRANLANG_MAX_OPEN="40")
try:
    def slow_upload(every, late=0.0, keep_sending=False):
        """Send a byte `every` seconds (the first one `late` seconds later). Returns (what came back, seconds):
        the seconds until the answer, or with keep_sending until the server no longer takes the bytes."""
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        s.sendall(b"POST /run HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                  b"Content-Length: 100000\r\n\r\n")
        started, sent = time.monotonic(), 0
        try:
            while time.monotonic() - started < 10:
                # The bytes go out on a fixed clock, so that they hit the time limit as closely as planned.
                wait = started + late + sent * every - time.monotonic()
                if select.select([s], [], [], max(0, wait))[0]:
                    answer = s.recv(4096)[:12].decode() or "closed without an answer"
                    break
                s.sendall(b" ")
                sent += 1
            else:
                answer = "no answer"
        except OSError as e:
            answer = type(e).__name__
        try:
            while keep_sending and time.monotonic() - started < 10:
                s.sendall(b" ")
                time.sleep(0.02)
        except OSError:
            pass
        s.close()
        return answer, round(time.monotonic() - started, 1)
    # A byte every 0.25 s comes at the 2 s limit too: from 5 ms before it to 18 ms after it. And some visitors
    # send all the time.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(30) as pool:
        uploads = list(pool.map(lambda job: slow_upload(*job),
                                [(0.25, 0.245 + n / 1000) for n in range(24)] + [(0.004, 0)] * 4
                                + [(0.25, 0.25, True), (0.01, 0, True)]))  # these do not stop after the answer
    wrong = [(n, *upload) for n, upload in enumerate(uploads) if upload[0] != "HTTP/1.1 408" or upload[1] >= 5]
    check("slow upload: 408 within the upload time limit", not wrong, (len(wrong), wrong))

    import http.client
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/run_live", json.dumps({"code": STUCK_PLOTS}), {"Content-Type": "application/json"})
    response = connection.getresponse()
    outcome = "complete"
    try:
        while response.read(64 * 1024):
            time.sleep(0.5)  # about 128 KB/s: far too slow for about 8 MB within 3 + 2 + 1 s
    except (http.client.HTTPException, OSError):
        outcome = "broken"
    connection.close()
    check("too slow a reader: the reply is cut off as broken", outcome == "broken", outcome)
finally:
    server.kill()
    server.wait()

# ---- 3. Stop in full mode ends any loop ---------------------------------------------------------
LOOPS = {
    "plain loop": 'mem i = 0\nloop (true):\n    i = i + 1\n',
    "calls": 'fn f(n):\n    return n + 1\nmem i = 0\nloop (true):\n    i = f(i)\n',
    "try/catch can't catch Stop": 'mem i = 0\nloop (true):\n    try:\n        i = i + 1\n    catch e:\n        show(e)\n',
    "recursion": 'fn deep(n):\n    when n > 50:\n        return 0\n    return deep(n + 1)\nloop (true):\n    deep(0)\n',
    "heavy built-in work per pass": 'loop (true):\n    mem a = range(300000)\n',
    "daq.record in real time": 'import "daq"\nmem r = daq.record(fn(t) => t, {"rate": 0.1, "samples": 5, "real_time": true})\n',
}
for engine in ("vm", "ast"):
    for name, source in LOOPS.items():
        before = threading.active_count()
        stream = liverun.stream_in_process(source, "", engine=engine)
        next(stream)  # a ping after a second: the program is running
        stream.close()
        deadline = time.monotonic() + 2
        while threading.active_count() > before and time.monotonic() < deadline:
            time.sleep(0.02)
        check(f"[full, {engine}] Stop ends within 2 seconds: {name}", threading.active_count() <= before)

# The stopped program's result says so.
events = []
stop = threading.Event()
with stdlib.capture_live(events.append, stop):
    stop.set()
    for engine in ("vm", "ast"):
        try:
            from branlang import run
            run('mem i = 0\nloop (true):\n    i = i + 1\n', stdin_text="", engine=engine)
            check(f"[{engine}] a stopped program ends with an error", False)
        except stdlib.LimitError as e:
            check(f"[{engine}] stopped message", str(e).endswith(stdlib.STOPPED_MESSAGE), str(e))
# Without live updates the engines tick nothing (CLI speed is unchanged).
check("no ticker outside safe mode and live runs", stdlib.run_ticker() is None)

# ---- 4. full mode answers only its own page --------------------------------------------------------
server, port = start_server()  # python app.py on 127.0.0.1: full mode
try:
    status, reply = post(port, "/run", {"code": "show(1)"})
    check("full mode: own page works", status == 200 and reply.get("output") == "1\n", (status, reply))
    status, reply = post(port, "/run", {"code": "show(1)"}, {"Origin": f"http://127.0.0.1:{port}"})
    check("full mode: same Origin works", status == 200, (status, reply))
    status, reply = post(port, "/run", {"code": "show(1)"}, {"Host": f"localhost:{port}",
                                                             "Origin": f"http://localhost:{port}"})
    check("full mode: localhost works", status == 200, (status, reply))
    # DNS rebinding: a page on attacker.example whose name now points at 127.0.0.1.
    for host in (f"attacker.example:{port}", "127.attacker.example", f"attacker.example.:{port}"):
        status, reply = post(port, "/run", {"code": "show(1)"}, {"Host": host, "Origin": f"http://{host}"})
        check(f"full mode: Host {host} refused", status == 403 and "full mode" in reply.get("error", ""), status)
        for path in ("/run_live", "/examples"):
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Host": host})
            try:
                urllib.request.urlopen(request, timeout=10)
                code = 200
            except urllib.error.HTTPError as e:
                code = e.code
            check(f"full mode: Host {host} refused on {path}", code in (403, 405) and code != 200, code)
    # Another web page sending a request (CSRF): refused by its Origin.
    for origin in ("http://attacker.example", "null", f"http://127.0.0.1:{port + 1}", "file://"):
        status, reply = post(port, "/run_live", {"code": "show(1)"}, {"Origin": origin})
        check(f"full mode: Origin {origin} refused", status == 403, status)
finally:
    server.kill()
    server.wait()

server, port = start_server(BRANLANG_ALLOWED_HOSTS="branlang.test")
try:
    status, _ = post(port, "/run", {"code": "show(1)"}, {"Host": f"branlang.test:{port}"})
    check("full mode: BRANLANG_ALLOWED_HOSTS", status == 200, status)
finally:
    server.kill()
    server.wait()

# Full mode forced on another address: another computer is refused even if it sends Host: 127.0.0.1,
# unless BRANLANG_ALLOW_REMOTE=1 says other computers are expected. The address the IDE is bound to counts
# as this computer.
from branlang import app as ide  # noqa: E402

ide.app.config["SAFE_MODE"] = False
ide.configure_safety()
client = ide.app.test_client()
reply = client.post("/run", json={"code": "show(1)"}, environ_base={"REMOTE_ADDR": "192.168.1.20"})
check("full mode: another computer refused", reply.status_code == 403, reply.status_code)
reply = client.post("/run", json={"code": "show(1)"}, environ_base={"REMOTE_ADDR": "::ffff:127.0.0.1"})
check("full mode: IPv4-mapped loopback is this computer", reply.status_code == 200, reply.status_code)
os.environ["BRANLANG_ALLOWED_HOSTS"] = "branlang.test"
try:
    reply = client.post("/run", json={"code": "show(1)"}, environ_base={"REMOTE_ADDR": "192.168.1.20"})
    check("full mode: BRANLANG_ALLOWED_HOSTS does not let other computers in", reply.status_code == 403,
          reply.status_code)
finally:
    del os.environ["BRANLANG_ALLOWED_HOSTS"]
ide.app.config["BIND_HOST"] = "192.168.1.20"
reply = client.post("/run", json={"code": "show(1)"}, environ_base={"REMOTE_ADDR": "192.168.1.20"},
                    headers={"Host": "192.168.1.20:5000"})
check("full mode: the bound address is this computer", reply.status_code == 200, reply.status_code)
ide.app.config["BIND_HOST"] = None
os.environ["BRANLANG_ALLOW_REMOTE"] = "1"
try:
    reply = client.post("/run", json={"code": "show(1)"}, environ_base={"REMOTE_ADDR": "192.168.1.20"})
    check("full mode: other computers allowed with BRANLANG_ALLOW_REMOTE", reply.status_code == 200,
          reply.status_code)
finally:
    del os.environ["BRANLANG_ALLOW_REMOTE"]

# Safe mode is meant to be reached by any name, so it does not check Host.
server, port = start_server(BRANLANG_SAFE_MODE="1")
try:
    status, _ = post(port, "/run", {"code": "show(1)"}, {"Host": "playground.example"})
    check("safe mode: any host name", status == 200, status)
finally:
    server.kill()
    server.wait()

if failures:
    print("check_server_limits.py: FAILED")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("check_server_limits.py: all checks passed")
