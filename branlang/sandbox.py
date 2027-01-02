# branlang/sandbox.py - run a BranLang program in safe mode (used by the web IDE).
#
# Two layers:
#   run_safely(...)        runs the program in this process with stdlib.safe_mode() on:
#                          no read_file/write_file/file imports, a time limit checked by
#                          both engines on every loop iteration and call, an output size
#                          limit, and figures captured (never written to disk).
#   run_in_subprocess(...) runs run_safely in a fresh Python process (_worker_command: a new
#                          Python running _worker_main) with a memory limit, a CPU limit and a hard kill timeout,
#                          and without the server's environment variables (no API keys).
#                          This also stops work the engines cannot interrupt, such as one
#                          huge calculation like 10 ** 10 ** 9.
# Both return {"ok": bool, "output": str, "error": str or None, "plots": [svg, ...]}.
#   stream_in_subprocess(...) is the live version for the IDE's /run_live: the same worker and limits,
#                          but it yields events while the program runs (see LIVE EVENTS below).
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading

from .common import MEMORY_MESSAGE  # the same text in the CLI and REPL

DEFAULT_TIME_LIMIT = 5.0          # seconds of wall-clock time
DEFAULT_OUTPUT_LIMIT = 100_000    # characters of output
DEFAULT_MEMORY_LIMIT_MB = 512     # address space of the worker process (POSIX only)
HARD_KILL_GRACE = 2.0             # extra seconds before the worker process is killed
DEFAULT_LIVE_LIMIT = 2_000_000    # characters of live chart updates per run (the final charts still come)
DEFAULT_PLOT_LIMIT = 2_000_000    # characters of plot drawings (SVG) per run; later plots are dropped with a note
ERROR_LIMIT = 10_000              # characters of an error message (a program can throw a huge string)

RECURSION_MESSAGE = "BranLang Error: Maximum recursion depth exceeded."
INTERNAL_MESSAGE = "BranLang Error: Something went wrong inside BranLang while running this program."
TOO_LARGE_MESSAGE = "BranLang Error: The program's results were too large for the web playground and were dropped."
# Only these environment variables reach the worker process; secrets such as GOOGLE_API_KEY never do.
# BRANLANG_ALLOW_CAPABILITIES says which extension capabilities safe mode allows (extensions.py).
WORKER_ENV_KEYS = ("PATH", "SYSTEMROOT", "PYTHONPATH", "PYTHONHOME", "LANG", "LC_ALL", "TMP", "TEMP", "TMPDIR",
                   "BRANLANG_ALLOW_CAPABILITIES")


def time_limit_error(time_limit):
    from . import stdlib
    return "BranLang Error: " + stdlib.time_limit_message(time_limit)


# ---- LIVE EVENTS ------------------------------------------------------------------------
# A live run sends one JSON object per line while the program runs:
#   {"kind": "output", "text": "..."}       text the program printed (only what the output limit keeps)
#   {"kind": "live", "event": {...}}         a live chart update from stdlib.emit_live (monitor extension)
#   {"kind": "notice", "text": "..."}        a note for the page, e.g. that live updates were cut off
#   {"kind": "done", "result": {...}}        the last line: the same result dict as run_safely
LIVE_CUT_NOTICE = ("Live chart updates were cut off: the program sent more than the web playground (safe mode) "
                   "shows. The finished charts still appear below.")


class _LiveOutput:
    """LimitedOutput that also sends each piece of text it keeps as an "output" event."""
    def __init__(self, inner, send):
        self.inner, self.send = inner, send

    def write(self, text):
        before = self.inner.size
        written = self.inner.write(text)
        kept = text[:self.inner.size - before]
        if kept:
            self.send({"kind": "output", "text": kept})
        return written

    def flush(self):
        pass

    def getvalue(self):
        return self.inner.getvalue()


class _LiveBudget:
    """Passes live chart updates on until they add up to `limit` characters of JSON, then sends one notice."""
    def __init__(self, send, limit):
        self.send, self.left, self.cut = send, limit, False

    def __call__(self, event):
        if self.cut:
            return
        item = {"kind": "live", "event": event}
        self.left -= len(json.dumps(item))
        if self.left < 0:
            self.cut = True
            self.send({"kind": "notice", "text": LIVE_CUT_NOTICE})
            return
        self.send(item)


def run_safely(source, stdin_text="", engine=None, time_limit=DEFAULT_TIME_LIMIT,
               output_limit=DEFAULT_OUTPUT_LIMIT, send=None, live_limit=DEFAULT_LIVE_LIMIT,
               plot_limit=DEFAULT_PLOT_LIMIT):
    """Run a program in this process in safe mode and return its result as a dict.
    With send (a function taking one event dict), output and live chart updates are also sent while
    the program runs (see LIVE EVENTS)."""
    from . import stdlib
    from .cli import run
    from .common import BranError, describe

    output = stdlib.LimitedOutput(output_limit)
    error = None
    # No keyboard on a server: a program that asks for input gets "No more input available."
    stdin_text = "" if stdin_text is None else stdin_text
    if send is None:
        writer, live = output, contextlib.nullcontext()
    else:
        writer, live = _LiveOutput(output, send), stdlib.capture_live(_LiveBudget(send, live_limit))
    with stdlib.capture_figures(plot_limit) as plots, stdlib.safe_mode(time_limit), live:
        try:
            # branlang.run also prints uncaught errors to stderr; the result carries them instead.
            with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(io.StringIO()):
                run(source, stdin_text=stdin_text, engine=engine)
        except BranError as e:
            error = describe(e)
        except RecursionError:
            error = RECURSION_MESSAGE
        except MemoryError:
            error = MEMORY_MESSAGE
        except Exception:
            error = INTERNAL_MESSAGE  # never show raw Python exception text
    if error is not None and len(error) > ERROR_LIMIT:
        error = error[:ERROR_LIMIT] + " [...]"
    return {"ok": error is None, "output": output.getvalue(), "error": error, "plots": list(plots)}


def _worker_request(source, stdin_text, engine, time_limit, output_limit, memory_limit_mb, plot_limit,
                    stream=False):
    return json.dumps({"source": source, "stdin": stdin_text, "engine": engine, "time_limit": time_limit,
                       "output_limit": output_limit, "memory_limit_mb": memory_limit_mb,
                       "plot_limit": plot_limit, "stream": stream})


def reply_limit(output_limit, plot_limit):
    """The most characters the server reads as one line from a worker: the result of a run within its limits,
    with room for JSON escapes (json.dumps writes a character above U+FFFF, like an emoji, as a surrogate
    pair: 12 characters). The worker keeps to its limits; this bound is the server's own check, so a worker
    that misbehaves cannot fill the server's memory either."""
    return 12 * (max(0, int(output_limit)) + max(0, int(plot_limit)) + ERROR_LIMIT) + 100_000


def _worker_env():
    env = {key: os.environ[key] for key in WORKER_ENV_KEYS if key in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _worker_command():
    """A fresh Python that loads this very branlang package (from its folder, so another `branlang` on
    PYTHONPATH cannot take its place) and runs _worker_main."""
    from .extensions import package_bootstrap
    return [sys.executable, "-c", package_bootstrap("from branlang.sandbox import _worker_main; _worker_main()")]


def _failed(error, output=""):
    return {"ok": False, "output": output, "error": error, "plots": []}


def _worker_died(returncode, stderr, time_limit):
    """The result when the worker ended without answering: killed by the CPU limit, or out of memory."""
    stderr = stderr or ""
    if returncode in (-9, -24) or "CPU time" in stderr:  # SIGKILL, SIGXCPU
        return _failed(time_limit_error(time_limit))
    if "MemoryError" in stderr:
        return _failed(MEMORY_MESSAGE)
    return _failed(INTERNAL_MESSAGE)


def run_in_subprocess(source, stdin_text="", engine=None, time_limit=DEFAULT_TIME_LIMIT,
                      output_limit=DEFAULT_OUTPUT_LIMIT, memory_limit_mb=DEFAULT_MEMORY_LIMIT_MB,
                      plot_limit=DEFAULT_PLOT_LIMIT):
    """Run a program in safe mode in a separate, resource-limited worker process."""
    request = _worker_request(source, stdin_text, engine, time_limit, output_limit, memory_limit_mb, plot_limit)
    limit = reply_limit(output_limit, plot_limit)
    with _Worker(time_limit) as worker:
        worker.send(request)
        # Read at most `limit` characters (plus one, to notice more): never the whole of a runaway reply.
        reply = worker.process.stdout.read(limit + 1)
        if len(reply) > limit:
            worker.kill()
            return _failed(TOO_LARGE_MESSAGE)
    lines = reply.strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (IndexError, ValueError):
        pass
    if worker.timed_out:
        return _failed(time_limit_error(time_limit))
    return _worker_died(worker.process.returncode, worker.stderr, time_limit)


class _Worker:
    """A worker process (_worker_command) in an empty temporary folder, killed after
    time_limit + HARD_KILL_GRACE seconds. on_exit, if given, is called once when the process has ended,
    from a watcher thread, so it runs even when nobody reads the worker's output any more."""
    def __init__(self, time_limit, on_exit=None):
        self.time_limit, self.on_exit = time_limit, on_exit
        self.timed_out = False

    def __enter__(self):
        self.workdir = tempfile.TemporaryDirectory()
        self.errors = tempfile.TemporaryFile("w+", encoding="utf-8")
        try:
            self.process = subprocess.Popen(
                _worker_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self.errors, text=True, encoding="utf-8", env=_worker_env(), cwd=self.workdir.name)
        except BaseException:
            self.errors.close()
            self.workdir.cleanup()
            if self.on_exit:
                self.on_exit()
            raise
        self.timer = threading.Timer(self.time_limit + HARD_KILL_GRACE, self._hard_kill)
        self.timer.daemon = True
        try:
            self.timer.start()
            if self.on_exit:
                threading.Thread(target=self._watch, name="branlang-worker-watch", daemon=True).start()
        except BaseException:  # e.g. no thread could be started: do not leave the worker or its files behind
            try:
                self.__exit__(None, None, None)
            finally:
                if self.on_exit:
                    self.on_exit()
            raise
        return self

    def _hard_kill(self):
        self.timed_out = True
        self.kill()

    def _watch(self):
        try:
            self.process.wait()
        finally:
            self.on_exit()

    def kill(self):
        if self.process.poll() is None:
            try:
                self.process.kill()
            except OSError:
                pass

    def send(self, request):
        try:
            self.process.stdin.write(request)
            self.process.stdin.close()
        except OSError:
            pass  # the worker already ended; its exit code says why

    def __exit__(self, *exc):
        self.timer.cancel()
        self.kill()
        self.process.wait()
        for pipe in (self.process.stdin, self.process.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        self.errors.seek(0)
        self.stderr = self.errors.read(100_000)  # enough to see why a worker died
        self.errors.close()
        self.workdir.cleanup()
        return False


LIVE_KINDS = ("output", "live", "notice")


def stream_in_subprocess(source, stdin_text="", engine=None, time_limit=DEFAULT_TIME_LIMIT,
                         output_limit=DEFAULT_OUTPUT_LIMIT, memory_limit_mb=DEFAULT_MEMORY_LIMIT_MB,
                         plot_limit=DEFAULT_PLOT_LIMIT, on_exit=None):
    """Like run_in_subprocess, but a generator of LIVE EVENTS: output and chart updates while the program
    runs, then {"kind": "done", "result": ...}. Closing the generator early (the person pressed Stop or
    left the page) kills the worker at once.
    on_exit (optional) is called once when the worker process has ended, at the latest time_limit +
    HARD_KILL_GRACE seconds after it started, even if nobody reads the events (the web IDE gives back the
    run slot with it). It is not called if the generator is never started; the caller handles that."""
    request = _worker_request(source, stdin_text, engine, time_limit, output_limit, memory_limit_mb, plot_limit,
                              stream=True)
    limit = reply_limit(output_limit, plot_limit)
    result, printed, room = None, [], max(0, int(output_limit)) + 1000  # what was printed (and the note that it was cut off)
    with _Worker(time_limit, on_exit) as worker:
        worker.send(request)
        while True:
            line = worker.process.stdout.readline(limit + 1)
            if not line:
                break
            if len(line) > limit:
                worker.kill()
                result = _failed(TOO_LARGE_MESSAGE)
                break
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if item.get("kind") == "done":
                result = item.get("result")
                break
            if item.get("kind") in LIVE_KINDS:
                if item["kind"] == "output" and isinstance(item.get("text"), str) and room > 0:
                    printed.append(item["text"][:room])
                    room -= len(item["text"])
                yield item
    if not isinstance(result, dict):  # it ended without an answer: what it printed before is still worth showing
        if worker.timed_out:
            result = _failed(time_limit_error(time_limit))
        else:
            result = _worker_died(worker.process.returncode, worker.stderr, time_limit)
        result["output"] = "".join(printed)
    yield {"kind": "done", "result": result}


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
    real_stdout = sys.stdout  # the program's output is redirected; events go to the real stdout

    def send(event):
        real_stdout.write(json.dumps(event) + "\n")
        real_stdout.flush()

    try:
        result = run_safely(request["source"], request.get("stdin"), request.get("engine"),
                            request["time_limit"], request["output_limit"],
                            send=send if request.get("stream") else None,
                            plot_limit=request.get("plot_limit", DEFAULT_PLOT_LIMIT))
    except MemoryError:
        result = _failed(MEMORY_MESSAGE)
    if request.get("stream"):
        send({"kind": "done", "result": result})
    else:
        sys.stdout.write("\n" + json.dumps(result) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":  # python -m branlang.sandbox: a worker that reads one request from stdin
    _worker_main()
