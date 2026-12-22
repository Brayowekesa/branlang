# extensions/mqtt/tests/check_mqtt.py - protocol checks for the mqtt extension.
# Loads the extension through extensions.load_extension (like `import "mqtt"` does) and checks:
#   - the remaining-length encoding against the examples in the MQTT 3.1.1 standard, and topic matching
#   - the real MQTT client against a small MQTT 3.1.1 broker started here (127.0.0.1, a free port):
#     connecting (with a refused user name / password), publish and subscribe with QoS 0 and 1,
#     retained messages, wildcards, unsubscribe, a refused subscription, a receive that times out,
#     keepalive pings, the broker closing the connection, a broker that never answers, a refused connection
#   - the IDE's Stop button ends a waiting mqtt.receive()
#   - safe mode: import "mqtt" is refused on both engines, and with the capability allowed only the
#     simulated broker can be used
# Run: python extensions/mqtt/tests/check_mqtt.py   (exit code 0 = all passed)
import os
import socket
import socketserver
import struct
import sys
import threading
import time
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent
ROOT = EXT.parent.parent
sys.path.insert(0, str(ROOT))

from branlang import extensions  # noqa: E402
from branlang import sandbox  # noqa: E402
from branlang import stdlib  # noqa: E402
from branlang.common import BranError  # noqa: E402


class Error(BranError):
    pass


def load():
    members = extensions.load_extension("mqtt", Error, lambda f, args: f(*args), callable)
    module = next(m for name, m in sys.modules.items()
                  if name.startswith("branlang_ext_mqtt") and getattr(m, "__file__", "") == str(EXT / "extension.py"))
    return members, module


M, MOD = load()
failures = []
checks = [0]


def call(name, *args):
    return M[name](list(args))


def same(label, got, want):
    checks[0] += 1
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def error(label, fn, want=None, kind=Exception):
    """Run fn, which must raise a BranLang Error; compare its text with want (if given)."""
    checks[0] += 1
    try:
        fn()
    except kind as e:
        if want is not None and str(e) != want:
            failures.append(f"{label}: error {str(e)!r}, want {want!r}")
        return
    failures.append(f"{label}: no error")


# ---- pure helpers ----------------------------------------------------------------------
for n, encoded in ((0, b"\x00"), (127, b"\x7f"), (128, b"\x80\x01"), (16383, b"\xff\x7f"),
                   (16384, b"\x80\x80\x01"), (2097151, b"\xff\xff\x7f"), (2097152, b"\x80\x80\x80\x01"),
                   (268435455, b"\xff\xff\xff\x7f")):
    same(f"encode_length({n})", MOD.encode_length(n), encoded)
    same(f"decode_length({n})", MOD.decode_length(b"\x30" + encoded), (n, 1 + len(encoded)))
same("decode_length incomplete", MOD.decode_length(b"\x30\x80"), None)
error("decode_length 5 bytes", lambda: MOD.decode_length(b"\x30\x80\x80\x80\x80\x01"), kind=ValueError)
same("connect packet", MOD.connect_packet("ab", 60, "u", "p"),
     b"\x10\x14\x00\x04MQTT\x04\xc2\x00\x3c\x00\x02ab\x00\x01u\x00\x01p")
for pattern, topic, want in (("a/b", "a/b", True), ("a/+", "a/b", True), ("a/+", "a/b/c", False),
                             ("a/#", "a", True), ("a/#", "a/b/c", True), ("#", "a/b", True),
                             ("+/+", "/a", True), ("+", "/a", False), ("#", "$SYS/x", False),
                             ("$SYS/#", "$SYS/x", True), ("a/b", "a/b/", False), ("a//b", "a//b", True)):
    same(f"matches({pattern!r}, {topic!r})", MOD.matches(pattern, topic), want)
for text, want in (("42", 42), ("-3.5", -3.5), ("1e3", 1000.0), (" 7 ", 7), ("true", True), ("nan", "nan"),
                   ("[1, 2]", [1, 2]), ('{"a": null}', {"a": None}), ("{bad", "{bad"), ("", ""), ("12abc", "12abc")):
    same(f"decode_value({text!r})", MOD.decode_value(text), want)
same("decode_value of a number with 5000 digits is its text", MOD.decode_value("9" * 5000), "9" * 5000)


# ---- a small MQTT 3.1.1 broker ------------------------------------------------------------------
class Broker:
    """Enough of a broker for the checks: one topic tree, retained messages, QoS 0 and 1, and some
    switches to misbehave. Filters starting with "secret/" are refused."""
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions = []          # (handler, {filter: qos})
        self.retained = {}
        self.pings = 0
        self.connects = []
        self.silent = False         # never answer CONNECT
        self.close_after_subscribe = False


BROKER = Broker()


def read_exact(sock, n):
    data = b""
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise ConnectionError
        data += part
    return data


def read_packet(sock):
    first = read_exact(sock, 1)[0]
    value, shift = 0, 0
    while True:
        byte = read_exact(sock, 1)[0]
        value += (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            break
    return first >> 4, first & 0x0F, read_exact(sock, value)


def mqtt_string(body, i):
    (size,) = struct.unpack(">H", body[i:i + 2])
    return body[i + 2:i + 2 + size].decode(), i + 2 + size


class Handler(socketserver.BaseRequestHandler):
    def send(self, data):
        with BROKER.lock:
            self.request.sendall(data)

    def route(self, topic, payload, qos, retain):
        if retain:
            if payload:
                BROKER.retained[topic] = payload
            else:
                BROKER.retained.pop(topic, None)
        for handler, subs in list(BROKER.sessions):
            granted = [min(qos, q) for f, q in subs.items() if MOD.matches(f, topic)]
            if granted:
                g = max(granted)
                handler.send(MOD.publish_packet(topic, payload, g, False, 77 if g else None))

    def handle(self):
        subs = {}
        try:
            ptype, _, body = read_packet(self.request)
            if ptype != 1:
                return
            client_id, i = mqtt_string(body, 10)
            flags = body[7]
            user = password = None
            if flags & 0x80:
                user, i = mqtt_string(body, i)
            if flags & 0x40:
                password, i = mqtt_string(body, i)
            BROKER.connects.append((client_id, user, password, struct.unpack(">H", body[8:10])[0]))
            if BROKER.silent:
                time.sleep(3)
                return
            if user == "bad":
                self.send(b"\x20\x02\x00\x04")
                return
            self.send(b"\x20\x02\x00\x00")
            BROKER.sessions.append((self, subs))
            while True:
                ptype, flags, body = read_packet(self.request)
                if ptype == 3:  # PUBLISH
                    topic, payload, qos, retain, pid = MOD.parse_publish(flags, body)
                    if qos == 1:
                        self.send(b"\x40\x02" + struct.pack(">H", pid))
                    self.route(topic, payload, qos, retain)
                elif ptype == 8:  # SUBSCRIBE
                    pid = body[:2]
                    pattern, i = mqtt_string(body, 2)
                    qos = body[i]
                    if pattern.startswith("secret/"):
                        self.send(b"\x90\x03" + pid + b"\x80")
                        continue
                    self.send(b"\x90\x03" + pid + bytes([qos]))
                    subs[pattern] = qos
                    for topic, payload in list(BROKER.retained.items()):
                        if MOD.matches(pattern, topic):
                            self.send(MOD.publish_packet(topic, payload, 0, True))
                    if BROKER.close_after_subscribe:
                        return
                elif ptype == 10:  # UNSUBSCRIBE
                    pattern, _ = mqtt_string(body, 2)
                    subs.pop(pattern, None)
                    self.send(b"\xb0\x02" + body[:2])
                elif ptype == 4:  # PUBACK from the client
                    pass
                elif ptype == 12:
                    BROKER.pings += 1
                    self.send(b"\xd0\x00")
                elif ptype == 14:
                    return
        except (ConnectionError, OSError):
            return
        finally:
            BROKER.sessions[:] = [(h, s) for h, s in BROKER.sessions if h is not self]


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


server = Server(("127.0.0.1", 0), Handler)
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
ADDRESS = f"127.0.0.1:{PORT}"

try:
    a = call("connect", ADDRESS, {"client_id": "checker-a", "timeout": 2})
    same("tcp client", (a["kind"], a["target"], a["client_id"], a["open"]),
         ("tcp", f"mqtt://{ADDRESS}", "checker-a", True))
    same("connect packet seen", BROKER.connects[-1], ("checker-a", None, None, 60))
    b = call("connect", f"mqtt://{ADDRESS}", {"username": "user", "password": "pw", "keepalive": 1})
    same("username and password", BROKER.connects[-1][1:], ("user", "pw", 1))
    same("default client id", b["client_id"].startswith("branlang-") and len(b["client_id"]) == 17, True)

    # publish / subscribe, QoS 0 and 1, wildcards
    same("subscribe qos 1", call("subscribe", a, "lab/+/temp", 1), 1)
    same("subscribe qos 0", call("subscribe", a, "lab/#"), 0)
    call("publish", b, "lab/1/temp", 21.5, {"qos": 1})
    m1 = call("receive", a, 2)
    same("message qos 1", (m1["topic"], m1["payload"], m1["value"], m1["qos"], m1["retain"]),
         ("lab/1/temp", "21.5", 21.5, 1, False))
    call("publish", b, "lab/door", "open")
    m2 = call("receive", a, 2)
    same("message qos 0", (m2["topic"], m2["value"], m2["qos"]), ("lab/door", "open", 0))
    same("latest", call("latest", a, "lab/1/temp"), 21.5)
    same("nothing more", call("receive", a, 0.3), None)
    started = time.monotonic()
    call("receive", a, 0.5)
    same("receive waits", 0.4 < time.monotonic() - started < 2, True)
    # a message that arrives while receive waits ends the wait at once
    threading.Timer(0.4, lambda: call("publish", b, "lab/late", 1)).start()
    started = time.monotonic()
    late = call("receive", a, 5)
    same("receive returns promptly", (late["topic"] if late else None, time.monotonic() - started < 1.5),
         ("lab/late", True))

    # retained messages
    call("publish", b, "cfg/setpoint", {"value": 75}, {"retain": True, "qos": 1})
    call("subscribe", b, "cfg/#")
    m3 = call("receive", b, 2)
    same("retained", (m3["topic"], m3["value"], m3["retain"]), ("cfg/setpoint", {"value": 75}, True))

    # several at once, and unsubscribe
    for i in range(3):
        call("publish", b, f"lab/n{i}", i)
    time.sleep(0.3)
    same("messages", [m["value"] for m in call("messages", a)], [0, 1, 2])
    call("unsubscribe", a, "lab/#")
    call("unsubscribe", a, "lab/+/temp")
    call("publish", b, "lab/n9", 9, {"qos": 1})
    same("after unsubscribe", call("receive", a, 0.3), None)

    # a refused subscription
    error("refused subscription", lambda: call("subscribe", a, "secret/#"),
          f"The MQTT broker at {ADDRESS} refused the subscription to 'secret/#' (it may not allow this "
          "client to read those topics).")

    # keepalive: b has keepalive 1, so waiting 1.5 seconds sends at least one ping
    pings = BROKER.pings
    call("receive", b, 1.5)
    same("keepalive ping", BROKER.pings > pings, True)

    # the IDE's Stop button ends a waiting receive
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    started = time.monotonic()
    with stdlib.capture_live(lambda event: None, stop):
        error("stop ends receive", lambda: call("receive", a, 30), "The program was stopped.")
    same("stop is quick", time.monotonic() - started < 2, True)

    call("close", a)
    call("close", a)
    same("closed", a["open"], False)
    error("use after close", lambda: call("receive", a),
          "mqtt.receive(): the client is closed. Connect again with mqtt.connect(...).")
    call("close", b)

    # the broker closes the connection
    BROKER.close_after_subscribe = True
    c = call("connect", ADDRESS)
    call("subscribe", c, "x/#")
    error("broker closes", lambda: call("receive", c, 2),
          f"The MQTT broker at {ADDRESS} closed the connection.")
    same("closed after a lost connection", c["open"], False)
    error("use after a lost connection", lambda: call("publish", c, "x/1", 1),
          "mqtt.publish(): the client is closed. Connect again with mqtt.connect(...).")
    call("close", c)
    d = call("connect", ADDRESS)
    call("close", {"id": d["id"]})
    same("a copied id does not close another client", (d["open"], call("subscribe", d, "y/#")), (True, 0))
    call("close", d)
    BROKER.close_after_subscribe = False

    # refused credentials, a silent broker, nothing listening
    error("bad password", lambda: call("connect", ADDRESS, {"username": "bad", "password": "x"}),
          f"The MQTT broker at {ADDRESS} refused the connection: the user name or password is wrong.")
    BROKER.silent = True
    error("silent broker", lambda: call("connect", ADDRESS, {"timeout": 0.5}),
          f"The MQTT broker at {ADDRESS} did not answer the connection request within 0.5 seconds.")
    BROKER.silent = False
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    free = probe.getsockname()[1]
    probe.close()
    error("refused", lambda: call("connect", f"127.0.0.1:{free}"),
          f"Could not connect to the MQTT broker at 127.0.0.1:{free}: the connection was refused. Check that "
          "the broker is running and that the port is right (MQTT uses 1883).")
    e = call("connect", ADDRESS)
    error("step on tcp", lambda: call("step", e),
          'mqtt.step() only works on the simulated broker from mqtt.connect("sim"). A real broker runs by itself.')
    call("close", e)
finally:
    server.shutdown()
    server.server_close()


# ---- safe mode ----------------------------------------------------------------------
for engine in ("vm", "ast"):
    result = sandbox.run_safely('import "mqtt"\nshow("loaded")', engine=engine)
    same(f"{engine} safe mode blocks the import", (result["output"], result["error"]),
         ("", "BranLang Error (line 1): The 'mqtt' extension uses network, "
              "which is turned off in the web playground (safe mode)."))

os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "network"
try:
    program = ('import "mqtt"\n'
               'mem c = mqtt.connect("sim")\n'
               'mqtt.subscribe(c, "plant/tank/level")\n'
               'show(mqtt.receive(c).value)\n'
               'try:\n'
               '    mqtt.connect("127.0.0.1:1883")\n'
               'catch e:\n'
               '    show(e)\n')
    for engine in ("vm", "ast"):
        result = sandbox.run_safely(program, engine=engine)
        same(f"{engine} safe mode allows only the simulator", (result["output"], result["error"]),
             ("40.0\nmqtt.connect(): real MQTT brokers are turned off in the web playground (safe mode). "
              'Use mqtt.connect("sim") for the simulated broker.\n', None))
finally:
    os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)


if failures:
    print(f"check_mqtt: {len(failures)} of {checks[0]} checks failed:")
    for failure in failures:
        print("  " + failure)
    sys.exit(1)
print(f"check_mqtt: all {checks[0]} checks passed.")
