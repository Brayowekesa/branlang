# tests/check_cli.py - how the command line ends a program that cannot finish: no Python traceback.
# Ctrl+C prints "Stopped." (exit code 130), on both engines.
# Starting the web IDE on a port that is in use gives a plain message.
# (Running out of memory is checked in check_extensions.py.)
# Run: python tests/check_cli.py   (exit code 0 = all passed)
import os
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
failures = []

if os.name == "nt":
    print("check_cli.py: SKIPPED (Ctrl+C cannot be sent to one process on Windows)")
    sys.exit(0)

with tempfile.TemporaryDirectory() as folder:
    program = Path(folder) / "forever.bl"
    program.write_text('mem i = 0\nshow("started")\nloop (true):\n  i += 1\n', encoding="utf-8")
    for engine in ("vm", "ast"):
        # -u: "started" arrives at once. Ctrl+C may be ignored in a background job, so it is switched on again.
        process = subprocess.Popen([sys.executable, "-u", str(ROOT / "branlang.py"), f"--{engine}", str(program)],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler))
        first = process.stdout.readline()
        process.send_signal(signal.SIGINT)
        try:
            _, error = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            error = "still running: " + process.communicate()[1]
        if (first, process.returncode, error) != ("started\n", 130, "\nStopped.\n"):
            failures.append(f"[{engine}] Ctrl+C: output {first!r}, exit code {process.returncode}, error {error!r}")

# The web IDE on a port that another program uses says so, and how to choose another.
try:
    import flask, dotenv, requests  # noqa: F401
except ImportError:
    print("(the web IDE's port check needs Flask: left out)")
else:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        ended = subprocess.run([sys.executable, str(ROOT / "app.py")], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL, env=dict(os.environ, BRANLANG_PORT=str(port), BRANLANG_HOST="127.0.0.1"))
    for setting, message in (({"BRANLANG_PORT": "abc"}, "BRANLANG_PORT must be a whole number from 1 to 65535, like 5000.\n"),
                             ({"BRANLANG_PORT": "99999"}, "BRANLANG_PORT must be a whole number from 1 to 65535, like 5000.\n"),
                             ({"BRANLANG_PORT": str(port), "BRANLANG_HOST": "no such host"}, "The IDE can't use the address 'no such host'. "
                              "Leave BRANLANG_HOST out to use this computer only (127.0.0.1).\n")):
        wrong = subprocess.run([sys.executable, str(ROOT / "app.py")], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL, env={**os.environ, "BRANLANG_HOST": "127.0.0.1", **setting})
        if wrong.returncode != 1 or wrong.stdout or wrong.stderr != message:
            failures.append(f"the web IDE with {setting}: {wrong.returncode} {wrong.stdout!r} {wrong.stderr!r}")
    if ended.returncode != 1 or ended.stdout or not ended.stderr.startswith(f"Port {port} is already in use"):
        failures.append(f"a port in use: exit code {ended.returncode}, output {ended.stdout!r}, error {ended.stderr!r}")

if failures:
    print(f"Command line check failed ({len(failures)} problems):")
    for failure in failures:
        print("  -", failure)
    sys.exit(1)
print("Command line check passed.")
