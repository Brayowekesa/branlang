# extension.py - the `mqtt` extension: an MQTT 3.1.1 client, and a simulated broker with a small plant.
#
#   import "mqtt"
#   mem client = mqtt.connect("sim")                    # the simulated broker (no network)
#   mem client = mqtt.connect("192.168.0.20")           # a real broker over TCP, port 1883
#   mqtt.subscribe(client, "plant/#")
#   mem msg = mqtt.receive(client, 5)                   # the next message, or null after 5 seconds
#   show(msg.topic, msg.value)
#   mqtt.publish(client, "plant/pump/set", "on")
#
# The protocol is written here with the Python standard library only (socket, struct, json):
#   - every packet is a fixed header (type and flags in one byte, then the "remaining length" as 1 to 4
#     bytes of 7 bits each), a variable header and a payload.
#   - used here: CONNECT/CONNACK, PUBLISH (QoS 0 and 1), PUBACK, SUBSCRIBE/SUBACK, UNSUBSCRIBE/UNSUBACK,
#     PINGREQ/PINGRESP and DISCONNECT. QoS 2 and TLS (mqtts://, port 8883) are not supported yet.
# The simulated broker runs in this process: it routes messages between the client's own publishes and
# its subscriptions (with retained messages and wildcards), and a simulated tank publishes on it.
#
# A client is a plain BranLang object (a dict) with readable fields: id, kind, target, client_id, open,
# dropped. Its socket stays on the Python side, in a registry keyed by the id.
import json
import math
import random
import re
import socket
import struct
import time
from collections import deque

from branlang import stdlib
from branlang.common import BranError, to_text

OPTIONS = ("client_id", "username", "password", "keepalive", "timeout", "seed")
MAX_WAITING = 10_000            # messages kept per client; when more arrive, the oldest are dropped
MAX_PACKET = 1024 * 1024        # the biggest packet accepted from a broker (1 MB)
DEFAULT_PORT = 1883

CONNACK_CODES = {
    1: "it does not speak MQTT 3.1.1",
    2: "it did not accept the client id",
    3: "the MQTT service is not available right now",
    4: "the user name or password is wrong",
    5: "this client is not allowed to connect",
}

# packet types (the high 4 bits of the first byte)
CONNECT, CONNACK, PUBLISH, PUBACK = 1, 2, 3, 4
SUBSCRIBE, SUBACK, UNSUBSCRIBE, UNSUBACK = 8, 9, 10, 11
PINGREQ, PINGRESP, DISCONNECT = 12, 13, 14

NUMBER = re.compile(r"-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")


# ---- protocol helpers (pure functions, also used by tests/check_mqtt.py) ---------------
def encode_length(n):
    """The remaining length as MQTT writes it: 7 bits per byte, low bits first, top bit = more follows."""
    if not 0 <= n <= 268_435_455:
        raise ValueError("remaining length out of range")
    out = bytearray()
    while True:
        byte, n = n % 128, n // 128
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def decode_length(data, start=1):
    """(length, index after it), or None if `data` does not hold all of it yet. Raises ValueError if too long."""
    value, shift = 0, 0
    for i in range(4):
        if start + i >= len(data):
            return None
        byte = data[start + i]
        value += (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, start + i + 1
        shift += 7
    raise ValueError("remaining length longer than 4 bytes")


def utf8(text):
    data = text.encode("utf-8")
    return struct.pack(">H", len(data)) + data


def packet(ptype, flags, body):
    return bytes([ptype << 4 | flags]) + encode_length(len(body)) + body


def connect_packet(client_id, keepalive, username=None, password=None):
    flags = 0x02  # clean session: the broker keeps nothing for us between connections
    payload = utf8(client_id)
    if username is not None:
        flags |= 0x80
        payload += utf8(username)
    if password is not None:
        flags |= 0x40
        payload += utf8(password)
    return packet(CONNECT, 0, utf8("MQTT") + bytes([4, flags]) + struct.pack(">H", keepalive) + payload)


def publish_packet(topic, payload, qos=0, retain=False, pid=None):
    body = utf8(topic) + (struct.pack(">H", pid) if qos else b"") + payload
    return packet(PUBLISH, (qos << 1) | (1 if retain else 0), body)


def parse_publish(flags, body):
    """(topic, payload bytes, qos, retain, packet id or None)."""
    qos, retain = (flags >> 1) & 3, bool(flags & 1)
    (size,) = struct.unpack(">H", body[:2])
    try:
        topic = body[2:2 + size].decode("utf-8")
    except UnicodeDecodeError:
        raise struct.error("a topic that is not UTF-8") from None
    if len(body) < 2 + size + (2 if qos else 0):
        raise struct.error("short publish")
    rest = body[2 + size:]
    pid = None
    if qos:
        (pid,) = struct.unpack(">H", rest[:2])
        rest = rest[2:]
    return topic, bytes(rest), qos, retain, pid


def topic_problem(topic):
    """Why `topic` cannot be published to, or None."""
    if not topic:
        return "a topic cannot be empty"
    if "+" in topic or "#" in topic:
        return "a topic name cannot contain the wildcards + or # (those are only for subscribing)"
    if "\0" in topic:
        return "a topic cannot contain the null character"
    if len(topic.encode("utf-8")) > 65535:
        return "a topic can be at most 65535 bytes long"
    return None


def filter_problem(pattern):
    """Why `pattern` is not a valid subscription filter, or None."""
    if not pattern:
        return "a topic filter cannot be empty"
    if "\0" in pattern:
        return "a topic filter cannot contain the null character"
    if len(pattern.encode("utf-8")) > 65535:
        return "a topic filter can be at most 65535 bytes long"
    levels = pattern.split("/")
    for i, level in enumerate(levels):
        if "#" in level and (level != "#" or i != len(levels) - 1):
            return "# must be on its own and at the end, like \"plant/#\""
        if "+" in level and level != "+":
            return "+ must fill a whole level, like \"plant/+/level\""
    return None


def matches(pattern, topic):
    """Whether a topic filter (with + and # wildcards) matches a topic name."""
    if topic.startswith("$") and pattern[:1] in ("+", "#"):
        return False  # $SYS/... topics are only matched by filters that name them
    want, have = pattern.split("/"), topic.split("/")
    for i, level in enumerate(want):
        if level == "#":
            return True
        if i >= len(have):
            return False
        if level != "+" and level != have[i]:
            return False
    return len(want) == len(have)


def decode_value(text):
    """The payload as a BranLang value: a number, true/false, an object or array (JSON), else the text."""
    stripped = text.strip()
    if NUMBER.fullmatch(stripped):
        if re.fullmatch(r"-?\d+", stripped):
            try:
                return int(stripped)
            except ValueError:  # Python refuses numbers of more than 4300 digits
                return text
        value = float(stripped)
        return value if math.isfinite(value) else text
    if stripped in ("true", "false"):
        return stripped == "true"
    if stripped[:1] in ("{", "[") and stripped[-1:] in ("}", "]"):
        try:
            value = json.loads(stripped)
        except (ValueError, RecursionError):
            return text
        return value
    return text


def plural_seconds(value):
    return f"{value:g} second" + ("" if value == 1 else "s")


# ---- the simulated broker and plant ------------------------------------------------------
class SimulatedBroker:
    """A broker in this process, with a small simulated plant publishing on it.

    The plant is a water tank with a pump. It publishes, retained:
      plant/status            "online"
      plant/tank/level        the level in %, every simulated second (starts at 40)
      plant/tank/temperature  the water temperature in C, every simulated second
      plant/pump/state        "on" or "off", at the start and whenever it changes
    and it listens on plant/pump/set for "on" / "off" (also true / false, 1 / 0).
    The pump fills 2 % a second; 0.2 % a second is used. Noise comes from a seeded generator,
    so runs repeat exactly. Time moves only with mqtt.step() or while mqtt.receive() waits.
    """
    def __init__(self, seed):
        self.seed = seed
        self.time = 0
        self.level = 40.0
        self.pump = False
        self.retained = {}
        self.subscriptions = {}     # filter -> qos
        self.deliver = None         # set by the client: deliver(topic, payload, qos, retain)
        self.publish("plant/status", b"online", 0, True)
        self.publish("plant/pump/state", b"off", 0, True)
        self.sample()

    def temperature(self):
        rng = random.Random(self.seed * 1_000_003 + self.time)
        return round(18.0 + 0.04 * self.level + 0.2 * (2 * rng.random() - 1), 2)

    def sample(self):
        self.publish("plant/tank/level", to_text(round(self.level, 2)).encode(), 0, True)
        self.publish("plant/tank/temperature", to_text(self.temperature()).encode(), 0, True)

    def publish(self, topic, payload, qos, retain):
        if retain:
            if payload:
                self.retained[topic] = (payload, qos)
            else:
                self.retained.pop(topic, None)  # an empty retained message clears it
        best = None
        for pattern, sub_qos in self.subscriptions.items():
            if matches(pattern, topic):
                best = max(best if best is not None else 0, min(qos, sub_qos))
        if best is not None and self.deliver is not None:
            self.deliver(topic, payload, best, False)
        if topic == "plant/pump/set":
            word = payload.decode("utf-8", errors="replace").strip().lower()
            if word in ("on", "true", "1", "off", "false", "0"):
                on = word in ("on", "true", "1")
                if on != self.pump:
                    self.pump = on
                    self.publish("plant/pump/state", b"on" if on else b"off", 0, True)

    def subscribe(self, pattern, qos):
        self.subscriptions[pattern] = qos
        for topic, (payload, msg_qos) in self.retained.items():
            if matches(pattern, topic) and self.deliver is not None:
                self.deliver(topic, payload, min(qos, msg_qos), True)
        return qos

    def unsubscribe(self, pattern):
        self.subscriptions.pop(pattern, None)

    def step(self):
        inflow = 2.0 if self.pump else 0.0
        self.level = round(min(100.0, max(0.0, self.level + inflow - 0.2)), 6)
        self.time += 1
        self.sample()


# ---- a real broker over TCP ------------------------------------------------------------------
class TcpConnection:
    def __init__(self, Error, sock, where, keepalive, timeout, on_message):
        self.Error, self.sock, self.where = Error, sock, where
        self.keepalive, self.timeout = keepalive, timeout
        self.on_message = on_message
        self.buffer = bytearray()
        self.next_pid = 0
        self.last_sent = time.monotonic()
        self.dead = False
        self.on_dead = None         # set by the module: marks the client closed

    def fatal(self, message):
        """The connection cannot be used any more: close it, mark the client closed, give the error."""
        if not self.dead:
            self.dead = True
            try:
                self.sock.close()
            except OSError:
                pass
            if self.on_dead is not None:
                self.on_dead()
        return self.Error(message)

    def lost(self):
        return self.fatal(f"The connection to the MQTT broker at {self.where} was lost.")

    def send(self, data):
        try:
            self.sock.settimeout(self.timeout)  # reads leave a short timeout; a send may wait for the broker
            self.sock.sendall(data)
        except OSError:
            raise self.lost() from None  # a half-sent packet would spoil the stream, so the connection ends
        self.last_sent = time.monotonic()

    def pid(self):
        self.next_pid = self.next_pid % 65535 + 1
        return self.next_pid

    def keep_alive(self):
        if self.keepalive and time.monotonic() - self.last_sent >= self.keepalive / 2:
            self.send(packet(PINGREQ, 0, b""))

    def take_packet(self):
        """One whole packet from the buffer as (type, flags, body), or None."""
        if len(self.buffer) < 2:
            return None
        try:
            found = decode_length(self.buffer)
        except ValueError:
            raise self.fatal(f"The broker at {self.where} sent data that does not follow the MQTT protocol, so the "
                             "connection was closed.") from None
        if found is None:
            return None
        size, start = found
        if size > MAX_PACKET:
            raise self.fatal(f"The broker at {self.where} sent a message bigger than 1 MB, so the connection "
                             "was closed.")
        if len(self.buffer) < start + size:
            return None
        first, body = self.buffer[0], bytes(self.buffer[start:start + size])
        del self.buffer[:start + size]
        return first >> 4, first & 0x0F, body

    def read_packet(self, deadline, until_message=False):
        """The next packet, or None at the deadline. A PUBLISH is handled here; it is returned (as
        (PUBLISH, 0, b"")) only when until_message is true, so a waiting receive ends at once."""
        polled = False  # at the deadline, still take in what has already arrived, without waiting
        while True:
            found = self.take_packet()
            if found is not None:
                ptype, flags, body = found
                if ptype == PUBLISH:
                    self.handle_publish(flags, body)
                    if until_message:
                        return PUBLISH, 0, b""
                    continue
                if ptype == PINGRESP:
                    continue
                return found
            if stdlib.stop_requested():
                raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)
            remaining = deadline - time.monotonic()
            if remaining <= 0 and polled:
                return None
            self.keep_alive()
            try:
                self.sock.settimeout(min(0.2, remaining) if remaining > 0 else 0.0)
                data = self.sock.recv(65536)
            except (socket.timeout, BlockingIOError):
                polled = remaining <= 0
                continue
            except OSError:
                raise self.lost() from None
            if not data:
                raise self.fatal(f"The MQTT broker at {self.where} closed the connection.")
            self.buffer += data

    def handle_publish(self, flags, body):
        try:
            topic, payload, qos, retain, pid = parse_publish(flags, body)
            if qos == 3:
                raise struct.error("QoS 3 does not exist")
        except (struct.error, IndexError, ValueError):
            raise self.fatal(f"The broker at {self.where} sent a message that does not follow the MQTT protocol, so the "
                             "connection was closed.") from None
        if qos == 1:
            self.send(packet(PUBACK, 0, struct.pack(">H", pid)))
        elif qos == 2:
            raise self.fatal(f"The broker at {self.where} sent a QoS 2 message, which this client does not "
                             "support yet. Subscribe with QoS 0 or 1.")
        self.on_message(topic, payload, qos, retain)

    def wait_for(self, ptype, pid, what):
        """Wait for an answer packet of type ptype (with packet id pid, if given); gives its body."""
        deadline = time.monotonic() + self.timeout
        while True:
            found = self.read_packet(deadline)
            if found is None:
                raise self.Error(f"The MQTT broker at {self.where} did not confirm the {what} within "
                                 f"{plural_seconds(self.timeout)}.")
            got, flags, body = found
            if got == ptype and (pid is None or body[:2] == struct.pack(">H", pid)):
                return body
            if got in (CONNACK, SUBACK, UNSUBACK, PUBACK):
                continue  # a late answer to something earlier
            raise self.fatal(f"The broker at {self.where} sent a packet this client did not expect "
                             f"(type {got}), so the connection was closed.")

    def pump(self):
        """Take in whatever has arrived, without waiting (stray acknowledgements are skipped)."""
        now = time.monotonic()
        while self.read_packet(now) is not None:
            pass

    def close(self):
        try:
            self.sock.sendall(packet(DISCONNECT, 0, b""))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def parse_target(text):
    """("sim", None) / ("tcp", (host, port)) / (None, reason)."""
    text = text.strip()
    if text == "sim":
        return "sim", None
    if text.startswith(("mqtts://", "ssl://", "tls://")):
        return None, "TLS connections (mqtts://) are not supported yet; use a broker's plain port, usually 1883"
    if text.startswith(("ws://", "wss://")):
        return None, "MQTT over WebSockets is not supported; use the broker's TCP port, usually 1883"
    for prefix in ("mqtt://", "tcp://"):
        if text.startswith(prefix):
            text = text[len(prefix):].rstrip("/")
    if not text or "/" in text or " " in text or "@" in text:
        return None, 'use "sim", "host", "host:port" or "mqtt://host:port"'
    host, port = text, DEFAULT_PORT
    if text.startswith("["):  # [IPv6]:port
        end = text.find("]")
        if end < 0:
            return None, "the address has a '[' without a ']'"
        host, rest = text[1:end], text[end + 1:]
        if rest:
            if not rest.startswith(":"):
                return None, 'use "[address]:port"'
            port = rest[1:]
    elif text.count(":") == 1:
        host, port = text.split(":")
    if isinstance(port, str):
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            return None, "the port must be a whole number from 1 to 65535"
        port = int(port)
    if not host:
        return None, "the host name is missing"
    return "tcp", (host, port)


# ---- the module -------------------------------------------------------------------------------
class Client:
    """The Python side of one connection: the transport, waiting messages and the latest values."""
    def __init__(self, obj):
        self.obj = obj
        self.inbox = deque()
        self.latest = {}
        self.sim = None
        self.conn = None

    def deliver(self, topic, payload, qos, retain):
        text = payload.decode("utf-8", errors="replace")
        message = {"topic": topic, "payload": text, "value": decode_value(text), "qos": qos, "retain": retain}
        self.latest[topic] = message["value"]
        self.inbox.append(message)
        if len(self.inbox) > MAX_WAITING:
            self.inbox.popleft()
            self.obj["dropped"] = self.obj.get("dropped", 0) + 1


def build(ctx):
    Error = ctx.Error
    clients = {}  # id -> Client
    next_id = [1]

    def whole(value):
        return isinstance(value, int) and not isinstance(value, bool)

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def guarded(name, function):
        """Any Python error that slips through becomes fixed BranLang text, never a traceback."""
        def member(args):
            try:
                return function(args)
            except (BranError, RecursionError):
                raise
            except Exception as e:
                if isinstance(e, Error):
                    raise
                raise Error(f"mqtt.{name}(): something went wrong inside the mqtt extension "
                            f"(a Python {type(e).__name__}).") from None
        return member

    # ---- arguments ----
    def client_arg(args, function):
        obj = args[0] if args else None
        if not (isinstance(obj, dict) and type(obj.get("id")) is int and obj.get("kind") in ("simulated", "tcp")):
            raise Error(f"{function}() needs a client from mqtt.connect(...) as its first argument.")
        client = clients.get(obj["id"])
        if client is None or client.obj is not obj or obj.get("open") is not True:
            raise Error(f"{function}(): the client is closed. Connect again with mqtt.connect(...).")
        return client

    def text_arg(value, function, what):
        if not isinstance(value, str):
            raise Error(f"{function}(): the {what} must be text, like \"plant/tank/level\".")
        return value

    def topic_arg(value, function, what="a topic you can publish to"):
        topic = text_arg(value, function, "topic")
        problem = topic_problem(topic)
        if problem:
            raise Error(f"{function}(): '{topic}' is not {what}: {problem}.")
        return topic

    def filter_arg(value, function):
        pattern = text_arg(value, function, "topic filter")
        problem = filter_problem(pattern)
        if problem:
            raise Error(f"{function}(): '{pattern}' is not a topic filter: {problem}.")
        return pattern

    def qos_arg(value, function):
        if value is None:
            return 0
        if value == 2 and whole(value):
            raise Error(f"{function}(): QoS 2 is not supported yet. Use QoS 0 (at most once) or 1 (at least once).")
        if not whole(value) or value not in (0, 1):
            raise Error(f"{function}(): the QoS must be 0 (at most once) or 1 (at least once).")
        return value

    def payload_bytes(value, function):
        if isinstance(value, str):
            return value.encode("utf-8")
        if value is None:
            return b""
        if isinstance(value, bool) or number(value):
            if isinstance(value, float) and not math.isfinite(value):
                raise Error(f"{function}(): {to_text(value)} cannot be sent; send a finite number.")
            return to_text(value).encode("utf-8")
        if isinstance(value, (list, dict)):
            try:
                return json.dumps(value, ensure_ascii=False, allow_nan=False,
                                  separators=(",", ":")).encode("utf-8")
            except (TypeError, ValueError, RecursionError):
                raise Error(f"{function}(): this array or object cannot be sent as JSON (it holds a function, "
                            "a complex number, a number that is not finite, or itself).") from None
        raise Error(f"{function}(): the message must be text, a number, true/false, an array, an object or null.")

    def timeout_arg(args, index, function, default):
        if len(args) <= index or args[index] is None:
            return default
        value = args[index]
        if not number(value) or not 0 <= value <= 3600:
            raise Error(f"{function}(): the time to wait must be a number of seconds from 0 to 3600.")
        return value

    def options_arg(value, function):
        options = value if value is not None else {}
        if not isinstance(options, dict):
            raise Error(f'{function}(): the options must be an object, like {{"client_id": "lab-pc", "timeout": 5}}.')
        for key in options:
            if key not in OPTIONS:
                raise Error(f"{function}(): unknown option '{key}'. Options are: " + ", ".join(OPTIONS) + ".")
        client_id = options.get("client_id")
        if client_id is not None and (not isinstance(client_id, str) or not 1 <= len(client_id) <= 256):
            raise Error(f"{function}(): the client_id must be text of 1 to 256 characters.")
        for key in ("username", "password"):
            if options.get(key) is not None and not isinstance(options[key], str):
                raise Error(f"{function}(): the {key} must be text.")
        if options.get("password") is not None and options.get("username") is None:
            raise Error(f"{function}(): a password needs a username too (MQTT 3.1.1 rule).")
        keepalive = options.get("keepalive", 60)
        if not whole(keepalive) or not 0 <= keepalive <= 65535:
            raise Error(f"{function}(): keepalive must be a whole number of seconds from 0 to 65535 (0 turns it off).")
        timeout = options.get("timeout", 5)
        if not number(timeout) or not 0 < timeout <= 60:
            raise Error(f"{function}(): the timeout must be a number of seconds, more than 0 and at most 60.")
        seed = options.get("seed", 0)
        if not whole(seed):
            raise Error(f"{function}(): the seed must be a whole number.")
        return {"client_id": client_id, "username": options.get("username"), "password": options.get("password"),
                "keepalive": keepalive, "timeout": timeout, "seed": seed}

    # ---- members ----
    def connect(args):
        function = "mqtt.connect"
        if not 1 <= len(args) <= 2:
            raise Error('mqtt.connect(target, options) takes a target like "sim", "192.168.0.20" or '
                        '"mqtt://broker.local:1883", and optional options.')
        target = args[0]
        if not isinstance(target, str):
            raise Error(f'{function}(): the target must be text, like "sim" or "192.168.0.20:1883".')
        kind, where = parse_target(target)
        if kind is None:
            raise Error(f"{function}(): '{target}' is not an MQTT broker address: {where}.")
        options = options_arg(args[1] if len(args) > 1 else None, function)
        if kind != "sim" and ctx.safe_mode:
            raise Error(f"{function}(): real MQTT brokers are turned off in the web playground (safe mode). "
                        'Use mqtt.connect("sim") for the simulated broker.')
        obj = {"id": next_id[0], "kind": None, "target": None, "client_id": None, "open": False, "dropped": 0}
        client = Client(obj)
        if kind == "sim":
            client.sim = SimulatedBroker(options["seed"])
            client.sim.deliver = client.deliver
            obj.update(kind="simulated", target="sim", client_id=options["client_id"] or "branlang")
        else:
            host, port = where
            label = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            client_id = options["client_id"] or "branlang-" + "".join(random.choice("0123456789abcdef")
                                                                      for _ in range(8))
            try:
                sock = socket.create_connection((host, port), timeout=options["timeout"])
            except socket.gaierror:
                raise Error(f"Could not find the MQTT broker '{host}'. Check the address.") from None
            except ConnectionRefusedError:
                raise Error(f"Could not connect to the MQTT broker at {label}: the connection was refused. "
                            "Check that the broker is running and that the port is right (MQTT uses 1883).") from None
            except socket.timeout:
                raise Error(f"Could not connect to the MQTT broker at {label}: no answer within "
                            f"{plural_seconds(options['timeout'])}.") from None
            except (OSError, OverflowError, ValueError):
                raise Error(f"Could not connect to the MQTT broker at {label} (a network error).") from None
            conn = TcpConnection(Error, sock, label, options["keepalive"], options["timeout"], client.deliver)
            number_id = next_id[0]

            def dead():
                clients.pop(number_id, None)
                obj["open"] = False
            conn.on_dead = dead
            try:
                conn.send(connect_packet(client_id, options["keepalive"], options["username"], options["password"]))
                deadline = time.monotonic() + options["timeout"]
                found = conn.read_packet(deadline)
                if found is None:
                    raise Error(f"The MQTT broker at {label} did not answer the connection request within "
                                f"{plural_seconds(options['timeout'])}.")
                ptype, _, body = found
                if ptype != CONNACK or len(body) != 2:
                    raise Error(f"The server at {label} did not answer like an MQTT broker.")
                if body[1] != 0:
                    reason = CONNACK_CODES.get(body[1], f"it answered with code {body[1]}")
                    raise Error(f"The MQTT broker at {label} refused the connection: {reason}.")
            except BaseException:
                conn.close()
                raise
            client.conn = conn
            obj.update(kind="tcp", target=f"mqtt://{label}", host=host, port=port, client_id=client_id)
        obj["open"] = True
        clients[next_id[0]] = client
        next_id[0] += 1
        return obj

    def close(args):
        if len(args) != 1:
            raise Error("mqtt.close(client) takes one client.")
        obj = args[0]
        if not (isinstance(obj, dict) and type(obj.get("id")) is int):
            raise Error("mqtt.close() needs a client from mqtt.connect(...) as its first argument.")
        client = clients.get(obj["id"])
        if client is None or client.obj is not obj:
            obj["open"] = False  # closing twice does nothing
            return None
        del clients[obj["id"]]
        if client.conn is not None:
            client.conn.close()
        obj["open"] = False
        return None

    def publish(args):
        function = "mqtt.publish"
        if not 3 <= len(args) <= 4:
            raise Error(f'{function}(client, topic, message, options) takes a client, a topic, a message and '
                        'optional options like {"qos": 1, "retain": true}.')
        client = client_arg(args, function)
        topic = topic_arg(args[1], function)
        payload = payload_bytes(args[2], function)
        options = args[3] if len(args) > 3 and args[3] is not None else {}
        if not isinstance(options, dict):
            raise Error(f'{function}(): the options must be an object, like {{"qos": 1, "retain": true}}.')
        for key in options:
            if key not in ("qos", "retain"):
                raise Error(f"{function}(): unknown option '{key}'. Options are: qos, retain.")
        qos = qos_arg(options.get("qos"), function)
        retain = options.get("retain", False)
        if not isinstance(retain, bool):
            raise Error(f"{function}(): retain must be true or false.")
        if len(payload) > MAX_PACKET - 65536:
            raise Error(f"{function}(): the message is too big; send at most about 1 MB at a time.")
        if client.sim is not None:
            client.sim.publish(topic, payload, qos, retain)
            return None
        conn = client.conn
        if qos == 0:
            conn.send(publish_packet(topic, payload, 0, retain))
        else:
            pid = conn.pid()
            conn.send(publish_packet(topic, payload, 1, retain, pid))
            conn.wait_for(PUBACK, pid, f"message on '{topic}'")
        return None

    def subscribe(args):
        function = "mqtt.subscribe"
        if not 2 <= len(args) <= 3:
            raise Error(f"{function}(client, filter, qos) takes a client, a topic filter like \"plant/#\" and an "
                        "optional QoS (0 or 1).")
        client = client_arg(args, function)
        pattern = filter_arg(args[1], function)
        qos = qos_arg(args[2] if len(args) > 2 else None, function)
        if client.sim is not None:
            return client.sim.subscribe(pattern, qos)
        conn = client.conn
        pid = conn.pid()
        conn.send(packet(SUBSCRIBE, 2, struct.pack(">H", pid) + utf8(pattern) + bytes([qos])))
        body = conn.wait_for(SUBACK, pid, f"subscription to '{pattern}'")
        if len(body) != 3:
            raise Error(f"The broker at {conn.where} sent an answer that does not follow the MQTT protocol.")
        if body[2] == 0x80:
            raise Error(f"The MQTT broker at {conn.where} refused the subscription to '{pattern}' "
                        "(it may not allow this client to read those topics).")
        return min(body[2], 1)

    def unsubscribe(args):
        function = "mqtt.unsubscribe"
        if len(args) != 2:
            raise Error(f"{function}(client, filter) takes a client and the topic filter it subscribed to.")
        client = client_arg(args, function)
        pattern = filter_arg(args[1], function)
        if client.sim is not None:
            client.sim.unsubscribe(pattern)
            return None
        conn = client.conn
        pid = conn.pid()
        conn.send(packet(UNSUBSCRIBE, 2, struct.pack(">H", pid) + utf8(pattern)))
        conn.wait_for(UNSUBACK, pid, f"end of the subscription to '{pattern}'")
        return None

    def receive(args):
        function = "mqtt.receive"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(client, seconds) takes a client and an optional number of seconds to wait "
                        "(default 1).")
        client = client_arg(args, function)
        seconds = timeout_arg(args, 1, function, 1)
        if client.sim is not None:
            waited = 0
            while not client.inbox and waited + 1 <= seconds:
                if stdlib.stop_requested():
                    raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)
                client.sim.step()
                waited += 1
        else:
            conn = client.conn
            deadline = time.monotonic() + seconds
            conn.pump()
            while not client.inbox:
                if conn.read_packet(deadline, until_message=True) is None:
                    break
        return client.inbox.popleft() if client.inbox else None

    def messages(args):
        function = "mqtt.messages"
        if len(args) != 1:
            raise Error(f"{function}(client) takes one client.")
        client = client_arg(args, function)
        if client.conn is not None:
            client.conn.pump()
        waiting = list(client.inbox)
        client.inbox.clear()
        return waiting

    def latest(args):
        function = "mqtt.latest"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(client, topic) takes a client and an optional topic.")
        client = client_arg(args, function)
        if client.conn is not None:
            client.conn.pump()
        if len(args) == 1 or args[1] is None:
            return dict(client.latest)
        topic = topic_arg(args[1], function, "a topic name")
        return client.latest.get(topic)

    def step(args):
        function = "mqtt.step"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(client, seconds) takes the simulated client and an optional number of seconds.")
        client = client_arg(args, function)
        if client.sim is None:
            raise Error(f'{function}() only works on the simulated broker from mqtt.connect("sim"). '
                        "A real broker runs by itself.")
        seconds = args[1] if len(args) == 2 and args[1] is not None else 1
        if not whole(seconds) or not 0 <= seconds <= 100_000:
            raise Error(f"{function}(): the seconds must be a whole number from 0 to 100000.")
        for _ in range(seconds):
            if stdlib.stop_requested():
                raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)
            client.sim.step()
        return client.sim.time

    def matches_member(args):
        function = "mqtt.matches"
        if len(args) != 2:
            raise Error(f"{function}(filter, topic) takes a topic filter and a topic.")
        pattern = filter_arg(args[0], function)
        topic = topic_arg(args[1], function, "a topic name")
        return matches(pattern, topic)

    members = {
        "connect": connect,
        "close": close,             # also mqtt.disconnect
        "publish": publish,         # also mqtt.send
        "subscribe": subscribe,     # also mqtt.listen
        "unsubscribe": unsubscribe,
        "receive": receive,
        "messages": messages,
        "latest": latest,
        "step": step,
        "matches": matches_member,
    }
    return {name: guarded(name, function) for name, function in members.items()}
