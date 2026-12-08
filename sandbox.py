# sandbox.py - run a BranLang program in safe mode (used by the web IDE).
#
# Two layers:
#   run_safely(...)        runs the program in this process with stdlib.safe_mode() on:
#                          no read_file/write_file/file imports, a time limit checked by
#                          both engines on every loop iteration and call, an output size
#                          limit, and figures captured (never written to disk).
#   run_in_subprocess(...) runs run_safely in a fresh Python process (this file run as a
#                          script) with a memory limit, a CPU limit and a hard kill timeout,
#                          and without the server's environment variables (no API keys).
#                          This also stops work the engines cannot interrupt, such as one
#                          huge calculation like 10 ** 10 ** 9.
# Both return {"ok": bool, "output": str, "error": str or None, "plots": [svg, ...]}.
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile

DEFAULT_TIME_LIMIT = 5.0          # seconds of wall-clock time
DEFAULT_OUTPUT_LIMIT = 100_000    # characters of output
DEFAULT_MEMORY_LIMIT_MB = 512     # address space of the worker process (POSIX only)
HARD_KILL_GRACE = 2.0             # extra seconds before the worker process is killed

MEMORY_MESSAGE = "BranLang Error: The program used too much memory and was stopped."
RECURSION_MESSAGE = "BranLang Error: Maximum recursion depth exceeded."
INTERNAL_MESSAGE = "BranLang Error: Something went wrong inside BranLang while running this program."
# Only these environment variables reach the worker process; secrets such as GOOGLE_API_KEY never do.
# BRANLANG_ALLOW_CAPABILITIES says which extension capabilities safe mode allows (extensions.py).
WORKER_ENV_KEYS = ("PATH", "SYSTEMROOT", "PYTHONPATH", "PYTHONHOME", "LANG", "LC_ALL", "TMP", "TEMP", "TMPDIR",
                   "BRANLANG_ALLOW_CAPABILITIES")


def time_limit_error(time_limit):
    import stdlib
    return "BranLang Error: " + stdlib.time_limit_message(time_limit)


def run_safely(source, stdin_text="", engine=None, time_limit=DEFAULT_TIME_LIMIT,
               output_limit=DEFAULT_OUTPUT_LIMIT):
    """Run a program in this process in safe mode and return its result as a dict."""
    import stdlib
    from branlang import run
    from common import BranError, describe

    output = stdlib.LimitedOutput(output_limit)
    error = None
    # No keyboard on a server: a program that asks for input gets "No more input available."
    stdin_text = "" if stdin_text is None else stdin_text
    with stdlib.capture_figures() as plots, stdlib.safe_mode(time_limit):
        try:
            # branlang.run also prints uncaught errors to stderr; the result carries them instead.
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                run(source, stdin_text=stdin_text, engine=engine)
        except BranError as e:
            error = describe(e)
        except RecursionError:
            error = RECURSION_MESSAGE
        except MemoryError:
            error = MEMORY_MESSAGE
        except Exception:
            error = INTERNAL_MESSAGE  # never show raw Python exception text
    return {"ok": error is None, "output": output.getvalue(), "error": error, "plots": list(plots)}


def run_in_subprocess(source, stdin_text="", engine=None, time_limit=DEFAULT_TIME_LIMIT,
                      output_limit=DEFAULT_OUTPUT_LIMIT, memory_limit_mb=DEFAULT_MEMORY_LIMIT_MB):
    """Run a program in safe mode in a separate, resource-limited worker process."""
    request = json.dumps({"source": source, "stdin": stdin_text, "engine": engine, "time_limit": time_limit,
                          "output_limit": output_limit, "memory_limit_mb": memory_limit_mb})
    env = {key: os.environ[key] for key in WORKER_ENV_KEYS if key in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    # An empty temporary folder as the working directory, so nothing can land next to the server.
    with tempfile.TemporaryDirectory() as workdir:
        try:
            finished = subprocess.run(
                [sys.executable, os.path.abspath(__file__)], input=request, capture_output=True,
                text=True, encoding="utf-8", env=env, cwd=workdir, timeout=time_limit + HARD_KILL_GRACE)
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": "", "error": time_limit_error(time_limit), "plots": []}
    lines = finished.stdout.strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (IndexError, ValueError):
        pass
    # The worker died without answering: killed by the CPU limit, or out of memory.
    stderr = finished.stderr or ""
    if finished.returncode in (-9, -24) or "CPU time" in stderr:  # SIGKILL, SIGXCPU
        return {"ok": False, "output": "", "error": time_limit_error(time_limit), "plots": []}
    if "MemoryError" in stderr:
        return {"ok": False, "output": "", "error": MEMORY_MESSAGE, "plots": []}
    return {"ok": False, "output": "", "error": INTERNAL_MESSAGE, "plots": []}


def _limit_worker_resources(time_limit, memory_limit_mb):
    try:
        import resource  # POSIX only; on Windows the hard kill timeout is the backstop
    except ImportError:
        return
    if memory_limit_mb:
        limit = int(memory_limit_mb) * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        except (ValueError, OSError):
            pass  # not supported here (e.g. macOS); the time limits still apply
    cpu = int(time_limit + HARD_KILL_GRACE) + 1
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
    except (ValueError, OSError):
        pass


def _worker_main():
    request = json.loads(sys.stdin.read())
    _limit_worker_resources(request["time_limit"], request.get("memory_limit_mb"))
    try:
        result = run_safely(request["source"], request.get("stdin"), request.get("engine"),
                            request["time_limit"], request["output_limit"])
    except MemoryError:
        result = {"ok": False, "output": "", "error": MEMORY_MESSAGE, "plots": []}
    sys.stdout.write("\n" + json.dumps(result) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    _worker_main()
