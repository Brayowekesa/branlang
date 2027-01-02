from flask import Flask, Response, abort, render_template, request, jsonify
import errno, io, ipaddress, json, os, re, socket, sys, threading, time
from urllib.parse import urlsplit
import requests
from dotenv import load_dotenv
from .extensions import INSTALLED

# Load .env. A pip-installed BranLang (branlang-ide) reads it from the current folder only, never from a
# folder above site-packages; a checkout keeps python-dotenv's own search.
load_dotenv(os.path.join(os.getcwd(), '.env') if INSTALLED else None)

from . import extensions
from . import stdlib
from . import liverun
from . import sandbox
from . import webguard
from .extensions import data_dir  # templates/ and examples/, in a checkout or an installed BranLang

app = Flask(__name__, template_folder=str(data_dir('templates')))

# ---- safe mode -----------------------------------------------------------
# In safe mode /run executes programs in a separate worker process (sandbox.py) with no
# read_file/write_file/file imports, and with time, memory and output limits.
# `python app.py` on 127.0.0.1 (the default) runs in full mode, as before. Safe mode is on
# whenever the server is bound to another address, and whenever this app is served some
# other way (flask run, gunicorn, ...), because then the address is unknown.
# BRANLANG_SAFE_MODE=1 / 0 forces it on / off.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def env_flag(name):
    """True / False for an on/off environment variable, or None when it is not set."""
    value = os.getenv(name, "").strip().lower()
    if not value:
        return None
    return value in ("1", "true", "yes", "on")


def is_local_host(host):
    return is_loopback_name(host)


def env_number(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


app.config.update(
    SAFE_MODE=env_flag("BRANLANG_SAFE_MODE") is not False,  # served by an unknown server: safe
    SAFE_TIME_LIMIT=env_number("BRANLANG_TIME_LIMIT", sandbox.DEFAULT_TIME_LIMIT),
    SAFE_OUTPUT_LIMIT=int(env_number("BRANLANG_OUTPUT_LIMIT", sandbox.DEFAULT_OUTPUT_LIMIT)),
    SAFE_MEMORY_LIMIT_MB=int(env_number("BRANLANG_MEMORY_LIMIT_MB", sandbox.DEFAULT_MEMORY_LIMIT_MB)),
    SAFE_PLOT_LIMIT=max(0, int(env_number("BRANLANG_PLOT_LIMIT", sandbox.DEFAULT_PLOT_LIMIT))),
    SAFE_MAX_CODE=100_000,  # characters of source code accepted in safe mode
    SAFE_SEND_TIMEOUT=env_number("BRANLANG_SEND_TIMEOUT", 15),
    SAFE_SEND_TIME_LIMIT=env_number("BRANLANG_SEND_TIME_LIMIT", 60),
    SAFE_UPLOAD_TIME_LIMIT=env_number("BRANLANG_UPLOAD_TIME_LIMIT", 20),
)

# ---- protection for a shared IDE (safe mode only) -------------------------
# BRANLANG_MAX_RUNS                programs running at the same time (default: number of CPUs, at least 2)
# BRANLANG_RUNS_PER_MINUTE         /run requests per visitor per minute (default 30)
# BRANLANG_COMPLETIONS_PER_MINUTE  /complete requests per visitor per minute (default 6)
# BRANLANG_AUTOCOMPLETE=1          allow AI autocomplete in safe mode (off by default: it spends your API quota)
# BRANLANG_PROXY_COUNT=N           the app runs behind N reverse proxies: take the visitor's address from
#                                  X-Forwarded-For (only set this when a proxy you control adds that header)
# BRANLANG_SEND_TIMEOUT            seconds a visitor may take to read each 64 KB of a reply (default 15)
# BRANLANG_SEND_TIME_LIMIT         seconds, after the program's time limit, to read the whole reply (default 60)
# BRANLANG_OPEN_PER_VISITOR        requests (runs) one visitor can have open at the same time (default 4)
# BRANLANG_MAX_OPEN                requests (runs) open at the same time in all (default 6; keep it below the
#                                  server's thread count, so the page itself still loads)
# BRANLANG_UPLOAD_TIME_LIMIT       seconds a visitor may take to send a request (default 20)
MAX_REQUEST_BYTES = 1_000_000
BUSY_JSON = {"ok": False, "output": "", "plots": []}


def configure_safety():
    """Set up the limits for the current SAFE_MODE. Called at import and again by `python app.py`."""
    safe = app.config['SAFE_MODE']
    app.config['MAX_CONTENT_LENGTH'] = MAX_REQUEST_BYTES if safe else None
    autocomplete = env_flag("BRANLANG_AUTOCOMPLETE")
    app.config['AUTOCOMPLETE'] = (not safe) if autocomplete is None else autocomplete
    app.extensions['branlang_guard'] = {
        "slots": webguard.RunSlots(env_number("BRANLANG_MAX_RUNS", max(2, os.cpu_count() or 2))),
        "runs": webguard.RateLimiter(env_number("BRANLANG_RUNS_PER_MINUTE", 30), burst=10),
        "completions": webguard.RateLimiter(env_number("BRANLANG_COMPLETIONS_PER_MINUTE", 6), burst=3),
        "open": webguard.OpenRequests(env_number("BRANLANG_OPEN_PER_VISITOR", 4),
                                      total=env_number("BRANLANG_MAX_OPEN", 6)),
    }


class ServerGuard:
    """WSGI middleware for safe mode, so that visitors who are slow, or who never send or read anything, cannot
    take the server's threads (gunicorn runs a few threads; each request holds one until its reply is sent):
    - a POST body is read here, whole, within SAFE_UPLOAD_TIME_LIMIT seconds (408 after that; 411 without a
      Content-Length, 413 over MAX_REQUEST_BYTES), before the app sees it;
    - a timeout on the visitor's socket (gunicorn and the Flask development server give it to the app), and
      the reply is sent in pieces of PIECE bytes, so each piece must be taken within SAFE_SEND_TIMEOUT
      seconds (Python counts a socket timeout over one whole write); then the server drops the connection
      and closes the reply, which stops a live run;
    - the whole reply must be sent within the time limit, plus 2 s, plus SAFE_SEND_TIME_LIMIT seconds; after
      that the connection is shut down, so the visitor sees a broken reply, not a short one that looks whole;
    - at most SAFE_OPEN_PER_VISITOR POST requests open at the same time per visitor (429), and SAFE_MAX_OPEN in
      all (503), counted from before the body is read, so slow uploads count too."""
    PIECE = 64 * 1024
    LAST_WORDS = 1.0

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    @staticmethod
    def json_reply(start_response, status, error, retry_after=None):
        body = json.dumps({**BUSY_JSON, "error": "BranLang Error: " + error}).encode()
        headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                   ("Connection", "close")]
        if retry_after:
            headers.append(("Retry-After", retry_after))
        start_response(status, headers)
        return [body]

    @staticmethod
    def reply_then_wait(reply, sock):
        """Send the reply to a visitor who is still sending. A connection that is closed while bytes arrive is reset,
        and the visitor can lose a reply that was not read yet. So say that the reply is complete, then throw away
        what arrives until the visitor closes the connection too, for at most LAST_WORDS seconds."""
        if sock is not None:
            try:
                sock.settimeout(ServerGuard.LAST_WORDS)
            except OSError:
                pass
        yield from reply
        if sock is None:
            return
        deadline = time.monotonic() + ServerGuard.LAST_WORDS
        try:
            sock.shutdown(socket.SHUT_WR)
            while (left := deadline - time.monotonic()) > 0:
                sock.settimeout(left)
                if not sock.recv(65536):
                    break
        except OSError:
            pass  # closed by the visitor, or nothing came for LAST_WORDS seconds
        try:
            sock.shutdown(socket.SHUT_RD)  # gunicorn would go on reading what this visitor sends
        except OSError:
            pass

    def __call__(self, environ, start_response):
        if not app.config['SAFE_MODE']:
            return self.wsgi_app(environ, start_response)
        sock = environ.get('gunicorn.socket') or environ.get('werkzeug.socket')
        if not hasattr(sock, 'settimeout'):
            sock = None
        send_timeout = app.config['SAFE_SEND_TIMEOUT']
        release = None
        if environ.get('REQUEST_METHOD') == 'POST':
            open_requests, visitor = guard()["open"], webguard.visitor_key(environ.get('REMOTE_ADDR'))
            allowed = open_requests.acquire(visitor)
            if allowed is not True:
                if allowed == "visitor":
                    return self.json_reply(start_response, "429 TOO MANY REQUESTS", "Too many runs at once from "
                                           "your address. Wait for one to finish, then try again.", "5")
                return self.json_reply(start_response, "503 SERVICE UNAVAILABLE", "The playground is busy "
                                       "right now. Try again in a few seconds.", "5")
            release = webguard.Once(lambda: open_requests.release(visitor))
            try:
                refusal = self.read_body(environ, sock, start_response)
            except BaseException:
                release()
                raise
            if refusal is not None:
                release()
                return refusal
        if sock is not None and send_timeout and send_timeout > 0:
            try:
                sock.settimeout(send_timeout)
            except OSError:
                pass
        try:
            body = self.wsgi_app(environ, start_response)
        except BaseException:
            if release:
                release()
            raise
        deadline = (time.monotonic() + app.config['SAFE_TIME_LIMIT'] + sandbox.HARD_KILL_GRACE
                    + app.config['SAFE_SEND_TIME_LIMIT'])
        return GuardedBody(body, deadline, release, sock)

    def read_body(self, environ, sock, start_response):
        """Read the whole POST body within SAFE_UPLOAD_TIME_LIMIT seconds and give it to the app from memory.
        Returns None, or a refusal reply."""
        try:
            length = int(environ.get('CONTENT_LENGTH') or "")
        except ValueError:
            return self.json_reply(start_response, "411 LENGTH REQUIRED", "The request has no length.")
        if length < 0:
            return self.json_reply(start_response, "400 BAD REQUEST", "The request has a bad length.")
        if length > MAX_REQUEST_BYTES:
            return self.json_reply(start_response, "413 REQUEST ENTITY TOO LARGE", "The request is too large "
                                   f"for the web playground (up to {MAX_REQUEST_BYTES:,} bytes).")
        limit = app.config['SAFE_UPLOAD_TIME_LIMIT']
        deadline = time.monotonic() + limit
        stream, parts, got = environ['wsgi.input'], [], 0
        # A socket timeout only bounds each wait for more bytes, and one read() can keep waiting for as long as
        # the visitor keeps sending a byte now and then. So at the deadline the next wait for a byte is made to end
        # at once. A wait that began just before the deadline may still go on: a little later the read side of the
        # connection is shut, which ends that too. (Not at the deadline itself: Windows and macOS drop a connection
        # when a byte arrives after that, before the 408 is sent.)
        cut, finished = threading.Event(), threading.Event()
        def stop_reading():
            cut.set()
            try:
                sock.settimeout(0.001)
                if not finished.wait(0.5):
                    sock.shutdown(socket.SHUT_RD)
            except OSError:
                pass
        timer = threading.Timer(limit, stop_reading) if sock is not None else None
        if timer is not None:
            timer.daemon = True
            timer.start()
        try:
            while got < length:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                if sock is not None:
                    sock.settimeout(left)  # a visitor who sends nothing at all is noticed without the timer
                part = stream.read(min(length - got, 65536))
                if not part:
                    break
                parts.append(part)
                got += len(part)
        except (TimeoutError, OSError, ValueError):
            got = -1
        finally:
            finished.set()
            if timer is not None:
                timer.cancel()
                timer.join(1)  # so that it does not change the socket's timeout after this
        if got < length and (got < 0 or cut.is_set() or time.monotonic() >= deadline):
            reply = self.json_reply(start_response, "408 REQUEST TIMEOUT", "The request took too long to arrive.")
            return self.reply_then_wait(reply, sock)
        body = b"".join(parts)
        environ['wsgi.input'] = io.BytesIO(body)
        environ['CONTENT_LENGTH'] = str(len(body))
        return None


class GuardedBody:
    """A reply body sent in pieces of ServerGuard.PIECE bytes. After `deadline` the connection is shut down and
    the write is aborted, so the server drops the connection instead of ending the reply as if it were whole.
    close() closes the inner body (a live run stops) and then calls on_close."""
    def __init__(self, body, deadline, on_close, sock=None):
        self.body, self.deadline, self.on_close, self.sock = body, deadline, on_close, sock

    def __iter__(self):
        for chunk in self.body:
            for start in range(0, len(chunk), ServerGuard.PIECE):
                if time.monotonic() > self.deadline:
                    # The visitor took too long to read the reply.
                    if self.sock is not None:
                        try:
                            self.sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    raise ConnectionAbortedError("the visitor took too long to read the reply")
                yield chunk[start:start + ServerGuard.PIECE]
        if self.on_close:
            self.on_close()  # the whole reply was handed to the server; close() comes after (Once)

    def close(self):
        try:
            if hasattr(self.body, 'close'):
                self.body.close()
        finally:
            if self.on_close:
                self.on_close()


app.wsgi_app = ServerGuard(app.wsgi_app)
proxy_count = int(env_number("BRANLANG_PROXY_COUNT", 0))
if proxy_count > 0:  # outside ServerGuard, so ServerGuard sees the visitor's real address
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_count)
configure_safety()


def guard():
    return app.extensions['branlang_guard']


def too_many_requests(limiter, error_text):
    """A 429 reply when this visitor is over the limit, else None. Only in safe mode."""
    if not app.config['SAFE_MODE']:
        return None
    allowed, wait = limiter.check(webguard.visitor_key(request.remote_addr))
    if allowed:
        return None
    reply = jsonify({**BUSY_JSON, "error": error_text.format(wait="1 second" if wait == 1 else f"{wait} seconds")})
    reply.headers['Retry-After'] = str(wait)
    return reply, 429


# ---- full mode: answer only this computer's own pages ------------------------
# In full mode programs can read and write your files, so the IDE must answer only pages it served itself.
# A web page on another site cannot read the replies (no CORS headers), but it could still send requests,
# and with DNS rebinding (a site whose name is switched to point at 127.0.0.1) its requests even look
# same-origin to the browser. So in full mode every request must name a local host (Host header), and a
# request from a browser page must come from this same address (Origin header). Other names can be allowed
# with BRANLANG_ALLOWED_HOSTS=name1,name2 (and BRANLANG_HOST is allowed when python app.py binds to it).
# Requests from other computers are refused unless BRANLANG_ALLOW_REMOTE=1 (the address python app.py binds to
# counts as this computer).
LOCAL_HOST_NAMES = ("localhost",)


def is_loopback_name(name):
    """True for localhost and loopback IP addresses (127.x.x.x, ::1). Not for names like 127.evil.example."""
    if name in LOCAL_HOST_NAMES:
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)  # ::ffff:127.0.0.1 (older Pythons say it is not loopback)
    return (mapped or address).is_loopback


def host_name(host):
    """The name part of a Host header or URL netloc: no port, no [ ] around IPv6, lower case, no final dot."""
    host = (host or "").strip().lower()
    if host.startswith("["):
        name = host[1:host.find("]")] if "]" in host else host[1:]
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    return name.rstrip(".")


def is_this_computer(address):
    """True for a loopback client address, or the address python app.py was bound to (a browser on this
    computer then connects from it)."""
    name = host_name(address or "")
    bound = app.config.get('BIND_HOST')
    return is_loopback_name(name) or bool(bound and name == host_name(bound))


def allowed_host_names():
    names = {n.strip().lower().rstrip(".") for n in os.getenv("BRANLANG_ALLOWED_HOSTS", "").split(",") if n.strip()}
    bound = app.config.get('BIND_HOST')
    if bound and bound not in ("0.0.0.0", "::"):
        names.add(host_name(bound))
    return names


def refused(message):
    return jsonify({**BUSY_JSON, "error": "BranLang Error: " + message}), 403


@app.before_request
def only_local_pages():
    if app.config['SAFE_MODE']:
        return None  # safe mode can be reached by anyone on purpose, and programs cannot touch files there
    if not (is_this_computer(request.remote_addr) or env_flag("BRANLANG_ALLOW_REMOTE")):
        # Another computer (possible only when full mode was forced on another address): Host proves nothing.
        return refused("This IDE runs in full mode (programs can use your files), so it only answers this "
                       "computer. To allow other computers anyway, set BRANLANG_ALLOW_REMOTE=1.")
    name = host_name(request.host)
    if not (is_loopback_name(name) or name in allowed_host_names()):
        return refused(f"This IDE runs in full mode (programs can use your files), so it only answers requests "
                       f"for this computer, like http://127.0.0.1:{request.environ.get('SERVER_PORT', '5000')}. "
                       "To allow another name, set BRANLANG_ALLOWED_HOSTS.")
    origin = request.headers.get("Origin")
    if origin is not None:
        parts = urlsplit(origin)
        if parts.scheme not in ("http", "https") or parts.netloc.lower() != request.host.lower():
            return refused("This IDE runs in full mode (programs can use your files), so it only answers its own "
                           "page. A request from another web page was refused.")
    return None


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({**BUSY_JSON, "error": "BranLang Error: The request is too large for the web playground "
                                          f"(up to {MAX_REQUEST_BYTES:,} bytes)."}), 413


def editor_words():
    """The words the page's editor colours, from the language itself, so the two cannot drift apart."""
    from .lexer import KEYWORDS
    from .natives import make_builtins
    atoms = {"true", "false", "null"}
    return {"keywords": sorted(set(KEYWORDS) - atoms), "atoms": sorted(atoms),
            "builtins": sorted(make_builtins(Exception, lambda f, a: None, lambda v: False))}


@app.route('/')
def index():
    # The Tab key asks the AI only where /complete can answer; everywhere else it indents.
    ai_completion = bool(app.config['AUTOCOMPLETE'] and os.getenv("GOOGLE_API_KEY"))
    return render_template('index.html', editor_words=editor_words(), ai_completion=ai_completion)


def request_data():
    """The JSON object a request sent. Anything else (an array, a number, endless nesting) gets a 400 reply."""
    try:
        data = request.get_json() or {}
    except RecursionError:
        data = None
    if not isinstance(data, dict):
        reply = jsonify({**BUSY_JSON, "error": "BranLang Error: The request must be a JSON object."})
        reply.status_code = 400
        abort(reply)
    return data


@app.route('/run', methods=['POST'])
def run_code():
    # The rate limit comes before the body is read, so a refused visitor costs no upload time.
    limited = too_many_requests(guard()["runs"], "BranLang Error: Slow down a little: too many runs in a "
                                                "short time. Try again in {wait}.")
    if limited:
        return limited
    data = request_data()
    source = data.get('code', '')
    stdin_text = data.get('stdin', None)  # None => interactive mode, "" => batch zero-lines
    if app.config['SAFE_MODE']:
        slots = guard()["slots"]
        if not slots.acquire():
            reply = jsonify({**BUSY_JSON, "error": "BranLang Error: The playground is busy right now. "
                                                  "Try again in a few seconds."})
            reply.headers['Retry-After'] = "5"
            return reply, 503
        try:
            return run_code_safely(source, stdin_text)
        finally:
            slots.release()

    bad = not_text(source, stdin_text)
    if bad:
        return bad
    # Plots made with plot.show() are captured as SVG text instead of being saved to files, and plots shown before
    # an error are still returned. (stdin_text exactly as provided: branlang.run interprets None vs "".)
    result = liverun.run_in_process(source, stdin_text)
    return jsonify(result), (200 if result["ok"] else 400)


def not_text(source, stdin_text):
    """A 400 reply when the code or the input is not text, else None."""
    if isinstance(source, str) and (stdin_text is None or isinstance(stdin_text, str)):
        return None
    return jsonify({"ok": False, "output": "", "plots": [],
                    "error": "BranLang Error: The code and the input must be text."}), 400


def bad_safe_request(source, stdin_text):
    """A 400 reply when a safe-mode run request is not acceptable, else None."""
    bad = not_text(source, stdin_text)
    if bad:
        return bad
    if len(source) > app.config['SAFE_MAX_CODE']:
        return jsonify({"ok": False, "output": "", "plots": [],
                        "error": "BranLang Error: The program is too long for the web playground "
                                 f"(safe mode accepts up to {app.config['SAFE_MAX_CODE']:,} characters)."}), 400
    return None


def run_code_safely(source, stdin_text):
    """/run in safe mode: the program runs in a resource-limited worker process."""
    bad = bad_safe_request(source, stdin_text)
    if bad:
        return bad
    # No keyboard on a server: a program that asks for input gets "No more input available."
    result = sandbox.run_in_subprocess(
        source, stdin_text="" if stdin_text is None else stdin_text,
        time_limit=app.config['SAFE_TIME_LIMIT'], output_limit=app.config['SAFE_OUTPUT_LIMIT'],
        memory_limit_mb=app.config['SAFE_MEMORY_LIMIT_MB'], plot_limit=app.config['SAFE_PLOT_LIMIT'])
    return jsonify(result), (200 if result["ok"] else 400)


# ---- live run --------------------------------------------------------------
# /run_live is what the IDE's Run button uses: the same request as /run, but the reply is a stream of
# JSON lines (application/x-ndjson) sent while the program runs, so output and live charts (the monitor
# extension) appear at once. The events are described in sandbox.py (LIVE EVENTS); the last line is
# {"kind": "done", "result": <what /run would answer>}. Closing the connection stops the run: in safe mode
# the worker process is killed; in full mode monitor.add / monitor.watch end the program (liverun.py).
# Refused requests (rate limit, busy, too long) get the same JSON replies as /run.
class LiveStream:
    """The reply body: one JSON line per event. close() (called by the server when the reply ends or the
    visitor leaves) stops the run and gives back the safe-mode run slot, even if the body never started."""
    def __init__(self, events, on_close=None):
        self.events, self.on_close = events, on_close

    def __iter__(self):
        for event in self.events:
            yield json.dumps(event) + "\n"

    def close(self):
        try:
            self.events.close()
        finally:
            on_close, self.on_close = self.on_close, None
            if on_close:
                on_close()


def live_reply(events, on_close=None):
    reply = Response(LiveStream(events, on_close), mimetype='application/x-ndjson')
    reply.headers['Cache-Control'] = 'no-cache'
    reply.headers['X-Accel-Buffering'] = 'no'  # tell nginx-style proxies not to hold the stream back
    return reply


@app.route('/run_live', methods=['POST'])
def run_live():
    limited = too_many_requests(guard()["runs"], "BranLang Error: Slow down a little: too many runs in a "
                                                "short time. Try again in {wait}.")
    if limited:
        return limited
    data = request_data()
    source = data.get('code', '')
    stdin_text = data.get('stdin', None)
    if not app.config['SAFE_MODE']:
        bad = not_text(source, stdin_text)
        if bad:
            return bad
        return live_reply(liverun.stream_in_process(source, stdin_text))
    bad = bad_safe_request(source, stdin_text)
    if bad:
        return bad
    slots = guard()["slots"]
    if not slots.acquire():
        reply = jsonify({**BUSY_JSON, "error": "BranLang Error: The playground is busy right now. "
                                              "Try again in a few seconds."})
        reply.headers['Retry-After'] = "5"
        return reply, 503
    # The slot is given back as soon as the worker process ends (at the latest after the time limit), not
    # when the reply ends: a visitor who stops reading the stream must not keep a slot. It is also given
    # back when the reply is closed before the stream started (then no worker ever ran).
    release = webguard.Once(slots.release)
    try:
        events = sandbox.stream_in_subprocess(
            source, stdin_text="" if stdin_text is None else stdin_text,
            time_limit=app.config['SAFE_TIME_LIMIT'], output_limit=app.config['SAFE_OUTPUT_LIMIT'],
            memory_limit_mb=app.config['SAFE_MEMORY_LIMIT_MB'], plot_limit=app.config['SAFE_PLOT_LIMIT'],
            on_exit=release)
        return live_reply(events, on_close=release)
    except Exception:
        release()
        raise


@app.route('/reference')
def reference():
    # Cheat sheet for the IDE's Quick Reference drawer: built-ins and stdlib modules, then one
    # section per bundled extension (from the "reference" entries in its extension.json).
    from . import extensions
    from .stdlib.reference import REFERENCE
    return jsonify(REFERENCE + extensions.reference_sections())

# ---- Examples menu -------------------------------------------------------
# Each examples/<id>.bl starts with two comment lines: the title, then a one-line description.
EXAMPLES_DIR = str(data_dir('examples'))
EXAMPLE_ORDER = ("engineering", "rc_circuit", "ac_impedance", "projectile", "damped_spring",
                 "lab_data", "genz_mode")  # menu order; any other examples follow alphabetically


def example_ids():
    found = sorted(f[:-3] for f in os.listdir(EXAMPLES_DIR) if f.endswith('.bl'))
    return [i for i in EXAMPLE_ORDER if i in found] + [i for i in found if i not in EXAMPLE_ORDER]


def example_path(example_id):
    """The file for an example id, or None. Only ids listed from examples/ are accepted,
    so a request can never read a file outside that folder."""
    return os.path.join(EXAMPLES_DIR, example_id + '.bl') if example_id in example_ids() else None


def example_info(example_id):
    comments = []
    with open(example_path(example_id), encoding='utf-8') as f:
        for line in f:
            if not line.startswith('//') or len(comments) == 2:
                break
            comments.append(line[2:].strip())
    title = comments[0] if comments else example_id.replace('_', ' ').capitalize()
    description = comments[1] if len(comments) > 1 else ''
    return {"id": example_id, "title": title, "description": description}


def example_runs_here(example_id):
    """Whether the program can run in the current mode: safe mode turns off extensions that use files, the
    network or hardware (unless BRANLANG_ALLOW_CAPABILITIES allows them), so the menu leaves those examples out."""
    if not app.config['SAFE_MODE']:
        return True
    with open(example_path(example_id), encoding='utf-8') as f:
        names = re.findall(r'^\s*import\s+"(\w+)"', f.read(), re.MULTILINE)
    found = [extensions.find_extension(name, include_user=False) for name in names]
    return not any(info and extensions.blocked_capabilities(info, safe_mode=True) for info in found)


@app.route('/examples')
def examples():
    return jsonify([example_info(i) for i in example_ids() if example_runs_here(i)])


@app.route('/examples/<example_id>')
def example(example_id):
    path = example_path(example_id)
    if path is None:
        return jsonify({"error": f"No example called '{example_id}'."}), 404
    with open(path, encoding='utf-8') as f:
        return jsonify({**example_info(example_id), "code": f.read()})


# Google's name for its newest Flash model. A model with a number is switched off after a year or so, and then every
# completion fails.
GEMINI_MODEL = "gemini-flash-latest"
COMPLETION_PROMPT = """You complete programs in BranLang, a small language for math, engineering and plotting.
It is not Python. The rules:
- mem x = 5 makes a variable, x = 6 changes it, const g = 9.81 makes a constant.
- Blocks start with a colon and are indented with 4 spaces. Comments start with //
- fn area(r): starts a function, return gives its answer, fn(x) => x * 2 is a short one.
- when x > 0: / otherwise when x < 0: / otherwise: are the conditions. Use && and || and not.
- for i from 1 to 10: (10 included), for item in items: and loop (n < 10): are the loops.
- show("x = {round(x, 2)}") prints. Text is always in double quotes. ** is a power.
- len(a), push(a, item), map(a, fn(x) => x * 2), filter(a, fn(x) => x > 0), ask("Name? ")
- import "math" first, then math.sqrt(x), math.sin(x), math.pi. Other modules: solve, stats, matrix, plot, eng.
- plot.line(x, y, "label"), plot.graph(f, xmin, xmax), plot.name("title"), plot.show()
Answer only with the code that comes next. Don't repeat the code, don't explain, and don't use ``` marks.

The code:
"""


@app.route('/complete', methods=['POST'])
def complete():
    if not app.config['AUTOCOMPLETE']:
        return jsonify({"error": "AI autocomplete is turned off on this server."}), 403
    limited = too_many_requests(guard()["completions"], "Too many autocomplete requests. "
                                                        "Try again in {wait}.")
    if limited:
        return limited
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return jsonify({"error": "Missing Google API Key"}), 500

    data = request_data()
    user_code = data.get('code', '')

    model_name = os.getenv("GEMINI_MODEL") or GEMINI_MODEL
    # The key goes in a header, never in the URL, so it cannot show up in error messages or logs.
    gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {"contents": [{"parts": [{"text": COMPLETION_PROMPT + str(user_code)}]}]}
    try:
        response = requests.post(gemini_url, json=payload, timeout=30,
                                 headers={'Content-Type': 'application/json', 'x-goog-api-key': api_key})
        if response.status_code == 200:
            return jsonify({"completion": completion_text(response.json())})
        # Only what the status code means: the service's response body is not passed on to users.
        reasons = {400: "the completion service refused the request. Is GOOGLE_API_KEY a valid key?",
                   403: "the completion service refused GOOGLE_API_KEY.",
                   404: f"there is no AI model called '{model_name}' (any more). Set GEMINI_MODEL in .env to another one, "
                        f"or leave it out to use {GEMINI_MODEL}.",
                   429: "the completion service has had too many requests with this key. Try again later."}
        reason = reasons.get(response.status_code, f"the completion service answered with status {response.status_code}.")
        return jsonify({"error": f"AI Error: {reason}"}), 500
    except Exception:
        # Fixed text: a network error's own message can include request details.
        return jsonify({"error": "AI Error: could not reach the completion service."}), 500


def completion_text(reply):
    """The code in Gemini's reply, without the ``` lines that models like to put around code."""
    candidates = reply.get('candidates') or [{}]
    parts = (candidates[0].get('content') or {}).get('parts') or []
    text = "".join(part.get('text', '') for part in parts if not part.get('thought'))
    fenced = re.fullmatch(r"\s*```[^\n]*\n(.*?)\n?```\s*", text, re.DOTALL)
    return (fenced.group(1) if fenced else text) or '// AI returned no text'


def address_problem(host, port):
    """Why the IDE can't use this address, or None."""
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name == "posix": s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the server does
        try: s.bind((host, port))
        except OSError as e:
            if e.errno == errno.EADDRINUSE:
                other = port + 1 if port < 65535 else 5000
                return (f"Port {port} is already in use, maybe by another copy of the IDE. Close that program, or choose "
                        f"another port by setting BRANLANG_PORT, for example to {other}.")
            if e.errno in (errno.EACCES, errno.EPERM):
                return (f"This computer doesn't let you use port {port}. Choose another port by setting BRANLANG_PORT, "
                        "for example to 5000.")
            return (f"The IDE can't use the address '{host}'. Leave BRANLANG_HOST out to use this computer only "
                    "(127.0.0.1).")
    return None


def port_number(text):
    """The port in BRANLANG_PORT (5000 when it is empty), or None when it is not a port."""
    text = (text or "").strip() or "5000"
    return int(text) if re.fullmatch(r"[0-9]{1,5}", text) and 1 <= int(text) <= 65535 else None


def main():
    """`python app.py` and the `branlang-ide` command: the IDE on BRANLANG_HOST (default 127.0.0.1)."""
    host = os.getenv("BRANLANG_HOST", "127.0.0.1")
    port = port_number(os.getenv("BRANLANG_PORT"))
    if port is None:
        print("BRANLANG_PORT must be a whole number from 1 to 65535, like 5000.", file=sys.stderr)
        sys.exit(1)
    forced = env_flag("BRANLANG_SAFE_MODE")
    app.config['SAFE_MODE'] = forced if forced is not None else not is_local_host(host)
    app.config['BIND_HOST'] = host
    configure_safety()
    # The Flask debugger lets anyone who can reach it run Python code, so it is used only
    # when FLASK_DEBUG=1 asks for it, and only on localhost.
    debug = bool(env_flag("FLASK_DEBUG"))
    if debug and not is_local_host(host):
        print("FLASK_DEBUG is ignored: the debugger is only allowed on localhost.")
        debug = False
    mode = "safe mode" if app.config['SAFE_MODE'] else "full mode: programs can use your files"
    if app.config['SAFE_MODE']:
        mode += f", up to {guard()['slots'].count} programs at once"
        mode += ", AI autocomplete on" if app.config['AUTOCOMPLETE'] else ", AI autocomplete off"
    problem = None if os.environ.get("WERKZEUG_RUN_MAIN") else address_problem(host, port)  # (the debugger's reloader reuses its port)
    if problem:
        print(problem, file=sys.stderr)
        sys.exit(1)
    print(f"BranLang web IDE on http://{host}:{port} ({mode})\n"
          "Open that address in your browser. To stop the IDE, press Ctrl+C here.", flush=True)
    app.run(host=host, port=port, debug=debug)


if __name__ == '__main__':
    main()
