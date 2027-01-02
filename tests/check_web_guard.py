# tests/check_web_guard.py - protection for a shared web IDE (roadmap M3): how many programs run at
# once, requests per visitor, request size, AI autocomplete off in safe mode. Run by run_tests.py.
import os
import subprocess
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from branlang import webguard  # noqa: E402

failures = []


def check(name, condition, detail=""):
    if not condition:
        failures.append(f"{name} {detail}".strip())


# ---- RateLimiter and RunSlots on their own -----------------------------------
now = [0.0]
limiter = webguard.RateLimiter(per_minute=60, burst=2, clock=lambda: now[0])
check("burst 1", limiter.check("a") == (True, 0))
check("burst 2", limiter.check("a") == (True, 0))
allowed, wait = limiter.check("a")
check("over the limit", not allowed and wait >= 1, (allowed, wait))
check("other visitor unaffected", limiter.check("b")[0])
now[0] += 1.0  # 60 a minute: one new request a second
check("refills over time", limiter.check("a")[0])

slots = webguard.RunSlots(1, wait_seconds=0.05)
check("first slot", slots.acquire())
check("no second slot", not slots.acquire())
slots.release()
check("slot free again", slots.acquire())
slots.release()

open_requests = webguard.OpenRequests(2, total=3)
check("open 1", open_requests.acquire("a") is True)
check("open 2", open_requests.acquire("a") is True)
check("no third open request", open_requests.acquire("a") == "visitor")
check("other visitor can open", open_requests.acquire("b") is True)
check("no more than the total", open_requests.acquire("c") == "total")
open_requests.release("a")
check("open again after one ends", open_requests.acquire("a") is True)
open_requests.release("x")  # never opened: changes nothing
check("unknown release ignored", open_requests.acquire("c") == "total")
check("IPv6 visitors by /64", webguard.visitor_key("2001:db8:1:2::5") == webguard.visitor_key("2001:db8:1:2:ffff::9")
      != webguard.visitor_key("2001:db8:1:3::5"))
check("IPv4 visitor key", webguard.visitor_key("10.0.0.1") == "10.0.0.1"
      and webguard.visitor_key("::ffff:10.0.0.1") == "10.0.0.1" and webguard.visitor_key(None) == "unknown")

once_calls = []
once = webguard.Once(lambda: once_calls.append(1))
once(); once()
check("Once runs once", once_calls == [1], once_calls)

# ---- through the web IDE --------------------------------------------------------
try:
    from branlang import app as web
except ImportError:
    print("Flask is not installed: skipping the web IDE part.")
    web = None

if web is not None:
    flask_app = web.app
    client = flask_app.test_client()
    flask_app.config['SAFE_MODE'] = True
    web.configure_safety()
    guard = web.guard()
    # Flask's test client never closes a reply it did not read, so each would stay "open" for ServerGuard;
    # the open-requests limit itself is checked above and in check_server_limits.py with a real server.
    guard["open"] = webguard.OpenRequests(1000)

    # Too many programs at the same time: the next one waits briefly, then gets "busy".
    guard["slots"] = webguard.RunSlots(1, wait_seconds=0.1)
    guard["slots"].acquire()
    r = client.post('/run', json={'code': 'show(1)'})
    check("busy status", r.status_code == 503, r.status_code)
    check("busy message", r.get_json()["error"] == "BranLang Error: The playground is busy right now. "
                                                   "Try again in a few seconds.", r.get_json())
    check("busy Retry-After", r.headers.get("Retry-After") == "5")
    guard["slots"].release()
    r = client.post('/run', json={'code': 'show(1)'})
    check("runs once a slot is free", r.status_code == 200 and r.get_json()["output"] == "1\n", r.get_json())

    # The slot is given back even when the program fails or is stopped.
    r = client.post('/run', json={'code': 'show(1 / 0)'})
    check("error run", r.status_code == 400)
    check("slot released after an error", guard["slots"].acquire())
    guard["slots"].release()

    # Several programs at once are allowed up to the limit.
    guard["slots"] = webguard.RunSlots(3, wait_seconds=5)
    results = []
    workers = [threading.Thread(target=lambda: results.append(
        client.post('/run', json={'code': 'show("hi")'}).status_code)) for _ in range(3)]
    for w in workers: w.start()
    for w in workers: w.join()
    check("parallel runs", results == [200, 200, 200], results)

    # Too many runs from one visitor in a short time.
    clock = [0.0]   # a clock that stands still, so a slow computer cannot earn another run in between
    guard["runs"] = webguard.RateLimiter(per_minute=60, burst=2, clock=lambda: clock[0])
    codes = [client.post('/run', json={'code': 'show(1)'}).status_code for _ in range(3)]
    check("rate limit", codes == [200, 200, 429], codes)
    clock[0] = 0.5
    r = client.post('/run', json={'code': 'show(1)'})
    check("rate limit message", r.get_json()["error"] == "BranLang Error: Slow down a little: too many runs in a short "
                                                         "time. Try again in 1 second.", r.get_json())
    check("rate limit Retry-After", int(r.headers.get("Retry-After", "0")) >= 1)
    other = client.post('/run', json={'code': 'show(1)'}, environ_base={'REMOTE_ADDR': '10.0.0.9'})
    check("other visitor not limited", other.status_code == 200, other.status_code)
    guard["runs"] = webguard.RateLimiter(per_minute=1000, burst=1000)

    # The Examples menu offers only programs that run here: in safe mode, none that need an extension that is
    # turned off (plant_monitor.bl uses modbus), and every one it offers runs.
    os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)
    offered = [e["id"] for e in client.get('/examples').get_json()]
    check("menu in safe mode", "engineering" in offered and "plant_monitor" not in offered, offered)
    for example in offered:
        r = client.post('/run', json={'code': client.get(f'/examples/{example}').get_json()["code"]})
        check(f"example {example} runs in safe mode", r.status_code == 200 and r.get_json()["ok"], r.get_json())
    os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "files,network,hardware"
    check("menu with the capabilities allowed", "plant_monitor" in [e["id"] for e in client.get('/examples').get_json()])
    del os.environ["BRANLANG_ALLOW_CAPABILITIES"]
    flask_app.config['SAFE_MODE'] = False
    check("menu in full mode", "plant_monitor" in [e["id"] for e in client.get('/examples', base_url="http://localhost")
                                                   .get_json()])
    flask_app.config['SAFE_MODE'] = True

    # A request that is far too big.
    r = client.post('/run', json={'code': 'show(1)' + ' ' * 1_100_000})
    check("too large status", r.status_code == 413, r.status_code)
    check("too large message", "too large" in (r.get_json() or {}).get("error", ""), r.data[:200])

    # JSON that is not an object, or is nested without end, is a bad request, not a crash of the server's code.
    for path in ('/run', '/run_live'):
        for body in ('[1]', '"text"', '5', '[' * 200_000):
            r = client.post(path, data=body, content_type='application/json')
            check(f"{path} with {body[:6]}", r.status_code == 400 and (r.get_json(silent=True) or {}).get("error")
                  == "BranLang Error: The request must be a JSON object.", (r.status_code, r.data[:80]))

    # AI autocomplete is off in safe mode unless BRANLANG_AUTOCOMPLETE=1.
    r = client.post('/complete', json={'code': 'mem x = '})
    check("autocomplete off", r.status_code == 403 and "turned off" in r.get_json()["error"], r.get_json())
    flask_app.config['AUTOCOMPLETE'] = True
    guard["completions"] = webguard.RateLimiter(per_minute=60, burst=1)
    saved_key = os.environ.pop("GOOGLE_API_KEY", None)
    try:
        codes = [client.post('/complete', json={'code': 'x'}).status_code for _ in range(2)]
    finally:
        if saved_key is not None: os.environ["GOOGLE_API_KEY"] = saved_key
    check("autocomplete rate limit", codes == [500, 429], codes)  # 500: no key in the test

    # Full mode (python app.py on your own machine) has none of these limits.
    flask_app.config['SAFE_MODE'] = False
    web.configure_safety()
    web.guard()["runs"] = webguard.RateLimiter(per_minute=1, burst=1)
    codes = [client.post('/run', json={'code': 'show(1)'}).status_code for _ in range(3)]
    check("full mode not rate limited", codes == [200, 200, 200], codes)
    check("full mode no size limit", flask_app.config['MAX_CONTENT_LENGTH'] is None)
    check("full mode autocomplete on", flask_app.config['AUTOCOMPLETE'] is True)

    # Behind a reverse proxy (BRANLANG_PROXY_COUNT=1), visitors are told apart by X-Forwarded-For.
    script = (
        "from branlang import app as web, webguard\n"
        "c = web.app.test_client()\n"
        "web.guard()['runs'] = webguard.RateLimiter(per_minute=60, burst=1)\n"
        "h = lambda ip: {'X-Forwarded-For': ip}\n"
        "codes = [c.post('/run', json={'code': 'show(1)'}, headers=h(ip)).status_code"
        " for ip in ('1.1.1.1', '1.1.1.1', '2.2.2.2')]\n"
        "print(codes)\n")
    env = dict(os.environ, BRANLANG_PROXY_COUNT="1", PYTHONIOENCODING="utf-8")
    env.pop("BRANLANG_SAFE_MODE", None)
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=ROOT, env=env)
    check("proxy visitors", out.stdout.strip() == "[200, 429, 200]", out.stdout + out.stderr)

if failures:
    print("Web guard check FAILED:")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("Web guard check passed.")
