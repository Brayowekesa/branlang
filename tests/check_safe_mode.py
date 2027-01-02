# tests/check_safe_mode.py - the web playground's safe mode (ARCHITECTURE.md section 7).
# run_tests.py runs it as one extra test; run it alone with: python tests/check_safe_mode.py
#
# Part 1 runs programs on both engines in safe mode (sandbox.run_safely) and checks that
# files are blocked with the exact message, try/catch can catch that, built-in modules and
# plots still work, the time, output and recursion limits work, and that both engines give
# exactly the same result. Part 2 does the same through the Flask web IDE (POST /run), which
# runs safe-mode programs in a separate worker process. Part 2 is skipped if Flask is missing.
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import contextlib  # noqa: E402
import io  # noqa: E402

from branlang import sandbox  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang import run  # noqa: E402

TIME_LIMIT = 1.0
FILES_OFF = "is turned off in the web playground (safe mode). Run BranLang on your own computer to use files."
STOPPED = "BranLang Error: The program took longer than 1 second and was stopped."
CUT_OFF = ("[Output cut off: the program printed more than 100,000 characters, "
           "which is the most the web playground (safe mode) shows.]\n")

failures = []


def check(name, condition, detail=""):
    if not condition:
        failures.append(f"{name}: {detail}")


# name -> (program, expected ok, expected error or None, expected output or None, expected plot count)
CASES = {
    "read_file blocked": ('show(read_file("README.md"))', False,
                          f"BranLang Error (line 1): read_file() {FILES_OFF}", "", 0),
    "write_file blocked": ('write_file("safe_mode_should_not_exist.txt", "x")', False,
                           f"BranLang Error (line 1): write_file() {FILES_OFF}", "", 0),
    "import .bl blocked": ('show("before")\nimport "my_utils.bl"', False,
                           f"BranLang Error (line 2): Importing a file ('my_utils.bl') {FILES_OFF}", "before\n", 0),
    "try/catch catches it": ('try:\n    read_file("x.txt")\ncatch e:\n    show("caught: " + e)\n'
                             'try:\n    import "my_utils.bl"\ncatch e:\n    show("caught: " + e)', True, None,
                             f"caught: read_file() {FILES_OFF}\ncaught: Importing a file ('my_utils.bl') {FILES_OFF}\n", 0),
    "import math works": ('import "math"\nshow(math.sqrt(16))', True, None, "4.0\n", 0),
    "plots are captured": ('import "plot"\nplot.line([1, 2, 3], [1, 4, 9])\nplot.show()\n'
                           'plot.line([1, 2], [3, 4])\nplot.save("safe_mode_chart.svg")', True, None,
                           "Saving files is turned off in the web playground (safe mode), so 'safe_mode_chart.svg' "
                           "was not saved. The plot is shown instead.\n", 2),
    "infinite loop stopped": ('show("start")\nloop (true):\n    mem x = 1', False, STOPPED, "start\n", 0),
    # Counting loops have their own fused VM instructions (FOR_RANGE / FOR_STEP), which must tick too.
    "endless counting loop stopped": ('show("start")\nfor i from 1 to 10 ** 15:\n    mem x = i', False, STOPPED,
                                      "start\n", 0),
    "counting loop with continue stopped": ('fn f():\n    for i from 1 to 10 ** 15:\n        continue\nf()', False,
                                            STOPPED, "", 0),
    "try/catch cannot catch the time limit": ('loop (true):\n    try:\n        mem x = 1\n    catch e:\n        show(e)',
                                              False, STOPPED, "", 0),
    "endless recursion inside plot.func stopped": ('import "plot"\nfn g(x):\n    loop (true):\n        mem y = x\n'
                                                   'plot.func(g, 0, 1)', False, STOPPED, "", 0),
    "a text of a million million characters stopped": ('mem a = [1]\nfor i from 1 to 40:\n    a = [a, a]\n'
                                                      'try:\n    show(a)\ncatch e:\n    show(e)', False, STOPPED, "", 0),
    **{f"a long calculation in one call stopped: {call}": (f'import "{call.split(".")[0]}"\nimport "matrix"\nshow("start")\n'
                                                           f'mem A = matrix.identity(500)\nmem x = range(400000)\n{call}', False, STOPPED, "start\n", 0)
       for call in ("matrix.times(A, A)", "matrix.inverse(A)", "math.fft(x)", "stats.fit_polynomial(x, x, 20)")},
    # 220,000 characters are printed; the first 100,000 are kept (ending part-way through a line).
    "huge output cut off": ('for i from 1 to 20000:\n    show("0123456789")\nshow("done")', True, None,
                            ("0123456789\n" * 20000)[:100_000] + "\n" + CUT_OFF, 0),
    "recursion limit": ('fn f(n):\n    return f(n + 1)\ntry:\n    f(0)\ncatch e:\n    show("caught: " + e)\nf(0)', False,
                        "BranLang Error (line 2): Maximum recursion depth exceeded.",
                        "caught: Maximum recursion depth exceeded.\n", 0),
    "ask without input": ('mem name = ask("Name? ")', False, "BranLang Error (line 1): No more input available.", "", 0),
}


def check_result(where, name, result, expected):
    _, ok, error, output, plots = expected
    check(f"{where} {name}", result["ok"] == ok, f"ok was {result['ok']}, expected {ok} ({result['error']})")
    check(f"{where} {name}", result["error"] == error, f"error was {result['error']!r}, expected {error!r}")
    if output is not None:
        check(f"{where} {name}", result["output"] == output,
              f"output was {result['output'][-200:]!r}, expected {output[-200:]!r}")
    check(f"{where} {name}", len(result["plots"]) == plots, f"{len(result['plots'])} plots, expected {plots}")
    check(f"{where} {name}", all(p.lstrip().startswith("<svg") for p in result["plots"]), "a plot is not SVG text")


# ---- part 1: both engines, in this process -----------------------------------
for name, case in CASES.items():
    results = {}
    for engine in ("vm", "ast"):
        started = time.monotonic()
        results[engine] = sandbox.run_safely(case[0], engine=engine, time_limit=TIME_LIMIT)
        took = time.monotonic() - started
        check(f"{engine} {name}", took < TIME_LIMIT + 1.5, f"took {took:.1f} s")
        check_result(engine, name, results[engine], case)
    check(f"same result on both engines: {name}", results["vm"] == results["ast"],
          f"vm {results['vm']['error']!r} vs ast {results['ast']['error']!r}")

check("no file was written", not (ROOT / "safe_mode_should_not_exist.txt").exists()
      and not (ROOT / "safe_mode_chart.svg").exists(), "safe mode wrote a file")
check("safe mode is off again after a run", not stdlib.is_safe_mode(), "the flag leaked")

# The CLI, REPL and branlang.run stay unrestricted: read_file works outside safe mode.
for engine in ("vm", "ast"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run('show(len(read_file("README.md")) > 0)', stdin_text="", engine=engine)
    check(f"{engine} full mode reads files", buf.getvalue() in ("true\n", "True\n"), repr(buf.getvalue()))

# ---- part 2: through the web IDE (POST /run) -----------------------------------
try:
    import flask  # noqa: F401
except ImportError:
    print("Flask is not installed: skipped the web IDE part.")
    flask = None

if flask is not None:
    os.environ.pop("BRANLANG_SAFE_MODE", None)
    from branlang import app as web  # noqa: E402

    if web.env_flag("BRANLANG_SAFE_MODE") is None:  # (a local .env file could set it)
        check("safe mode is on when the app is served by an unknown server", web.app.config["SAFE_MODE"] is True,
              "SAFE_MODE was off")
    check("localhost counts as local", web.is_local_host("127.0.0.1") and web.is_local_host("localhost"), "")
    check("0.0.0.0 is not local", not web.is_local_host("0.0.0.0"), "")

    web.app.config.update(SAFE_MODE=True, SAFE_TIME_LIMIT=TIME_LIMIT)
    # Flask's test client never closes a reply it did not read, so each would stay "open" for ServerGuard.
    web.guard()["open"] = web.webguard.OpenRequests(1000)
    client = web.app.test_client()
    for name in ("read_file blocked", "write_file blocked", "import .bl blocked", "try/catch catches it",
                 "import math works", "plots are captured", "infinite loop stopped", "huge output cut off",
                 "recursion limit"):
        case = CASES[name]
        started = time.monotonic()
        response = client.post("/run", json={"code": case[0]})
        took = time.monotonic() - started
        check(f"web {name}", response.status_code == (200 if case[1] else 400), f"status {response.status_code}")
        check(f"web {name}", took < TIME_LIMIT + sandbox.HARD_KILL_GRACE + 1.5, f"took {took:.1f} s")
        check_result("web", name, response.get_json(), case)

    # One huge calculation that no loop check can interrupt: the worker process is stopped.
    started = time.monotonic()
    result = client.post("/run", json={"code": "mem x = 10 ** 10 ** 9\nshow(x)"}).get_json()
    took = time.monotonic() - started
    check("web huge calculation stopped", result["error"] in
          (STOPPED, "BranLang Error: The program used too much memory and was stopped."), repr(result["error"]))
    check("web huge calculation stopped", took < TIME_LIMIT + sandbox.HARD_KILL_GRACE + 2, f"took {took:.1f} s")

    # Full mode (python app.py on localhost) still runs in-process, as before.
    web.app.config["SAFE_MODE"] = False
    result = client.post("/run", json={"code": 'show(len(read_file("README.md")) > 0)'}).get_json()
    check("web full mode reads files", result["ok"], repr(result.get("error")))

    # /complete never shows the API key, even when the request fails.
    secret = "test-secret-key-1234"
    os.environ["GOOGLE_API_KEY"] = secret
    autocomplete, web.app.config["AUTOCOMPLETE"] = web.app.config["AUTOCOMPLETE"], True
    seen = {}

    def failing_post(url, **kwargs):
        seen["url"] = url
        raise web.requests.ConnectionError(f"could not connect to {url} with key {secret}")

    class Reply:
        def __init__(self, status_code, text=""): self.status_code, self.text = status_code, text
        def json(self): return {"candidates": [{"content": {"parts": [{"text": self.text}]}}]}

    real_post, web.requests.post = web.requests.post, failing_post
    try:
        response = client.post("/complete", json={"code": "mem x = "})
        for reply, words in ((Reply(200, "```branlang\n5\n```"), {"completion": "5"}),
                             (Reply(404, secret), "there is no AI model called"), (Reply(403, secret), "refused GOOGLE_API_KEY"),
                             (Reply(429, secret), "too many requests"), (Reply(500, secret), "answered with status 500.")):
            web.requests.post = lambda url, **kwargs: reply
            got = client.post("/complete", json={"code": "mem x = "}).get_json()
            check(f"/complete when the service answers {reply.status_code}",
                  got == words if isinstance(words, dict) else words in got["error"] and secret not in got["error"], got)
    finally:
        web.requests.post = real_post
        os.environ.pop("GOOGLE_API_KEY", None)
        web.app.config["AUTOCOMPLETE"] = autocomplete
    check("/complete asked the service", "generativelanguage" in seen.get("url", ""), seen)
    check("/complete hides the key", secret not in response.get_data(as_text=True), response.get_data(as_text=True))
    check("/complete keeps the key out of the URL", secret not in seen.get("url", ""), seen.get("url"))

# The worker process loads this very branlang package: another `branlang` on PYTHONPATH cannot take its place.
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as fake:
    os.makedirs(os.path.join(fake, "branlang"))
    with open(os.path.join(fake, "branlang", "__init__.py"), "w", encoding="utf-8") as f:
        f.write("raise SystemExit('the wrong branlang package was loaded')\n")
    saved = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = fake
    try:
        result = sandbox.run_in_subprocess("show(40 + 2)")
    finally:
        if saved is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = saved
    check("worker ignores another branlang on PYTHONPATH", result["ok"] and result["output"] == "42\n", repr(result))

if failures:
    print("Safe mode check failed:")
    for failure in failures:
        print("  -", failure)
    sys.exit(1)
print("Safe mode check passed.")
