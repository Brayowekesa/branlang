# liverun.py - the web IDE's live run in full mode (python app.py on your own computer).
#
# stream_in_process(source, stdin_text) runs the program in a background thread of the server
# process, with the same permissions as /run, and yields the same LIVE EVENTS as
# sandbox.stream_in_subprocess (safe mode):
#   {"kind": "output", "text": "..."}   {"kind": "live", "event": {...}}   {"kind": "ping"}
#   {"kind": "done", "result": {"ok", "output", "error", "plots"}}
# "ping" is sent when nothing else happened for a second, so the server notices a closed page.
# Closing the generator (Stop pressed, page closed) sets the stop flag. Both engines check it on every
# loop iteration and function call (stdlib.run_ticker), and members that wait in real time (monitor.add,
# monitor.watch, daq.record, mqtt.receive) check it while they wait, so the program ends with "The program
# was stopped." (try/catch cannot catch it) and its thread finishes. Only one single long step that never
# loops or calls a BranLang function, such as 10 ** 10 ** 9, runs on to its end, because Python cannot
# interrupt a thread.
import io
import queue
import sys
import threading

PING_EVERY = 1.0  # seconds without events before a "ping"
INTERNAL_MESSAGE = "BranLang Error: Something went wrong inside BranLang while running this program."
RECURSION_MESSAGE = "BranLang Error: Maximum recursion depth exceeded."


class _QueueOutput(io.TextIOBase):
    """stdout for the program: keeps everything, and queues each piece as an "output" event."""
    def __init__(self, events):
        self.events, self.parts = events, []

    def write(self, text):
        if text:
            self.parts.append(text)
            self.events.put({"kind": "output", "text": text})
        return len(text)

    def getvalue(self):
        return "".join(self.parts)


class _ThreadStream:
    """Installed as sys.stdout (and sys.stderr) once: each live run's thread writes to its own target, and
    every other thread to the original stream. (contextlib.redirect_stdout swaps sys.stdout for the whole
    process, so two live runs at once, e.g. Run pressed again after Stop, would mix up their output.)"""
    def __init__(self, fallback):
        self.fallback = fallback
        self.local = threading.local()

    def target(self):
        return getattr(self.local, "target", None) or self.fallback

    def write(self, text):
        return self.target().write(text)

    def flush(self):
        return self.target().flush()

    def __getattr__(self, name):
        return getattr(self.fallback, name)


_install_lock = threading.Lock()


def _thread_streams():
    """(stdout router, stderr router), installed on first use."""
    with _install_lock:
        if not isinstance(sys.stdout, _ThreadStream):
            sys.stdout = _ThreadStream(sys.stdout)
        if not isinstance(sys.stderr, _ThreadStream):
            sys.stderr = _ThreadStream(sys.stderr)
        return sys.stdout, sys.stderr


def _merge(items):
    """Join neighbouring output events, so a program that prints a lot sends fewer lines."""
    merged = []
    for item in items:
        if item["kind"] == "output" and merged and merged[-1]["kind"] == "output":
            merged[-1] = {"kind": "output", "text": merged[-1]["text"] + item["text"]}
        else:
            merged.append(item)
    return merged


def run_in_process(source, stdin_text=None, engine=None, output=None):
    """Run a program in this thread and return {"ok", "output", "error", "plots"}, for /run and the live run.
    The output of programs that run in other threads at the same time stays apart."""
    from . import stdlib
    from .cli import run
    from .common import MEMORY_MESSAGE, BranError, describe

    output = io.StringIO() if output is None else output
    error = None
    with stdlib.capture_figures() as plots:
        # The program's output goes to the page; branlang.run also prints uncaught errors to
        # stderr, which the result carries instead, so the server's console stays quiet.
        stdout, stderr = _thread_streams()
        stdout.local.target, stderr.local.target = output, io.StringIO()
        try:
            run(source, stdin_text=stdin_text, engine=engine)
        except BranError as e:
            error = describe(e)
        except RecursionError:
            error = RECURSION_MESSAGE
        except MemoryError:
            error = MEMORY_MESSAGE
        except Exception:
            error = INTERNAL_MESSAGE  # never show raw Python exception text
        finally:
            stdout.local.target = stderr.local.target = None
    return {"ok": error is None, "output": output.getvalue(), "error": error, "plots": list(plots)}


def stream_in_process(source, stdin_text=None, engine=None):
    from . import stdlib

    events = queue.Queue()
    stop = threading.Event()

    def worker():
        with stdlib.capture_live(lambda event: events.put({"kind": "live", "event": event}), stop):
            result = run_in_process(source, stdin_text, engine, _QueueOutput(events))
        events.put({"kind": "done", "result": result})

    thread = threading.Thread(target=worker, name="branlang-live-run", daemon=True)
    thread.start()
    try:
        while True:
            try:
                items = [events.get(timeout=PING_EVERY)]
            except queue.Empty:
                yield {"kind": "ping"}
                continue
            while True:
                try:
                    items.append(events.get_nowait())
                except queue.Empty:
                    break
            for item in _merge(items):
                yield item
                if item["kind"] == "done":
                    return
    finally:
        stop.set()
