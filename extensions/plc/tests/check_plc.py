# extensions/plc/tests/check_plc.py - protocol checks for the plc extension.
# Loads the extension through extensions.load_extension (like `import "plc"` does) and checks:
#   - the exact bytes of the COTP connection request and of S7 jobs (Read Var, Write Var, bit writes,
#     big-endian values)
#   - the real S7 client against a small S7 server started here (127.0.0.1, a free port), written
#     independently of the extension: COTP connect (and a refused rack/slot), Setup Communication with a
#     smaller PDU size (240), reads and writes of every type, requests split to fit the PDU size, many
#     tags in few requests, item errors, a PUT/GET header error, a timeout, a late answer that must be
#     skipped, a wrong PDU reference, an answer split over two COTP packets, a closed connection
#   - connection errors: refused, unknown host, a device that does not speak S7
#   - safe mode: import "plc" is refused on both engines, and with the capabilities allowed only the
#     simulated PLC can be used
# Run: python extensions/plc/tests/check_plc.py   (exit code 0 = all passed)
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
from branlang.common import BranError  # noqa: E402


class Error(BranError):
    pass


def load():
    members = extensions.load_extension("plc", Error, lambda f, args: f(*args), callable)
    module = next(m for name, m in sys.modules.items()
                  if name.startswith("branlang_ext_plc") and getattr(m, "__file__", "") == str(EXT / "extension.py"))
    return members, module


P, MOD = load()
failures = []
checks = [0]


def call(name, *args):
    return P[name](list(args))


def same(label, got, want):
    checks[0] += 1
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def error(label, fn, want=None):
    """Run fn, which must raise a BranLang Error; compare its text with want (if given)."""
    checks[0] += 1
    try:
        fn()
    except Error as e:
        if want is not None and str(e) != want:
            failures.append(f"{label}: got error {str(e)!r}, want {want!r}")
        return str(e)
    except Exception as e:  # any Python exception escaping is a bug
        failures.append(f"{label}: Python {type(e).__name__} escaped: {e}")
        return None
    failures.append(f"{label}: expected an error")
    return None


# ---- packet layouts -------------------------------------------------------------------
same("COTP connection request, rack 0 slot 1", MOD.cotp_connect_request(0, 1).hex(" "),
     "03 00 00 16 11 e0 00 00 00 01 00 c0 01 0a c1 02 01 00 c2 02 01 01")
same("TSAP for rack 0 slot 2", MOD.remote_tsap(0, 2), 0x0102)
same("TSAP for rack 1 slot 3", MOD.remote_tsap(1, 3), 0x0123)
same("COTP data", MOD.cotp_data(b"\x32").hex(" "), "03 00 00 08 02 f0 80 32")
same("setup communication job", MOD.s7_job(1, MOD.setup_params(480)).hex(" "),
     "32 01 00 00 00 01 00 08 00 00 f0 00 00 01 00 01 01 e0")
same("item DB1.DBD4 (4 bytes)", MOD.item_spec(0x84, 1, 4, None, 4).hex(" "), "12 0a 10 02 00 04 00 01 84 00 00 20")
same("item M0.1 (one bit)", MOD.item_spec(0x83, 0, 0, 1, 0).hex(" "), "12 0a 10 01 00 01 00 00 83 00 00 01")
same("item I2.7", MOD.item_spec(0x81, 0, 2, 7, 0).hex(" "), "12 0a 10 01 00 01 00 00 81 00 00 17")
same("real 42.0 big-endian", MOD.encode_value("real", 42.0).hex(" "), "42 28 00 00")
same("int -2", MOD.encode_value("int", -2).hex(" "), "ff fe")
same("dint 123456", MOD.encode_value("dint", 123456).hex(" "), "00 01 e2 40")
same("dword", MOD.encode_value("dword", 0xDEADBEEF).hex(" "), "de ad be ef")
same("decode real", MOD.decode_value("real", bytes.fromhex("3dcccccd")), 0.1)
same("decode word", MOD.decode_value("word", bytes.fromhex("fffe")), 65534)
same("address text", MOD.parse_address(" %db12.dbx3.4 ").text, "DB12.DBX3.4")
same("address parts", vars(MOD.parse_address("MD100")), {"area": 0x83, "db": 0, "start": 100, "bit": None,
                                                        "size": 4, "span": 1})
same("not an address", MOD.parse_address("C5"), None)
same("access error text", MOD.item_error_message(0x03, MOD.parse_address("DB1.DBW0")).split(". ")[0],
     "The PLC answered 'access not allowed' for DB1.DBW0")
same("unknown header error", MOD.header_error_message(0x83, 0x04),
     "The PLC refused the request with S7 error 0x8304 (no resources available).")
same("unknown item code", MOD.item_error_message(0x42, MOD.parse_address("M1.0")),
     "The PLC answered with S7 error code 66 (0x42) for M1.0.")


# ---- a small S7 server ----------------------------------------------------------------------
class Memory:
    def __init__(self):
        self.db1 = bytearray(500)
        self.db1[0:4] = struct.pack(">f", 21.5)        # DBD0 real
        self.db1[4:6] = struct.pack(">h", -300)        # DBW4 int
        self.db1[6:10] = struct.pack(">I", 3000000000)  # DBD6 dword
        self.db1[10] = 0b10100101                      # DBB10, bits
        for i in range(100, 500):
            self.db1[i] = i % 256
        self.m = bytearray(64)
        self.inputs = bytearray(16)
        self.inputs[0] = 0b00000101
        self.outputs = bytearray(16)

    def block(self, area, db):
        if area == 0x84:
            return self.db1 if db == 1 else None
        return {0x83: self.m, 0x81: self.inputs, 0x82: self.outputs}.get(area)


MEMORY = Memory()
JOBS = []          # every S7 job the server received (bytes)
SERVER_PDU = 240


def frame(pdu, last=True):
    return struct.pack(">BBH", 3, 0, len(pdu) + 7) + bytes([2, 0xF0, 0x80 if last else 0x00]) + pdu


def answer_header(ref, params, data, error=(0, 0)):
    return struct.pack(">BBHHHHBB", 0x32, 3, 0, ref, len(params), len(data), *error) + params + data


def read_exact(sock, size):
    data = b""
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            return None
        data += part
    return data


def serve_job(job):
    """(answer PDU, behaviour) for one S7 job; behaviour is None or one of the special cases below."""
    ref, plen, dlen = struct.unpack(">HHH", job[4:10])
    params, data = job[10:10 + plen], job[10 + plen:10 + plen + dlen]
    if len(job) > SERVER_PDU:
        return answer_header(ref, b"", b"", (0x85, 0x00)), None
    if params[0] == 0xF0:
        return answer_header(ref, struct.pack(">BBHHH", 0xF0, 0, 1, 1, SERVER_PDU), b""), None
    count = params[1]
    items = []
    for i in range(count):
        spec = params[2 + 12 * i:14 + 12 * i]
        transport, length, db, area = struct.unpack(">BHHB", spec[3:9])
        address = int.from_bytes(spec[9:12], "big")
        items.append((transport, length, db, area, address))
    dbs = {db for _, _, db, area, _ in items if area == 0x84}
    for special in (77, 99, 55, 44, 88, 33, 22, 11, 12):
        if special in dbs:
            if special == 77:
                return answer_header(ref, b"", b"", (0x81, 0x04)), None
            behaviour = {99: "silent", 55: "late", 44: "wrong_ref", 88: "split", 33: "stale_flood", 22: "drip",
                         11: "fragment_flood", 12: "fragment_slow"}[special]
            items = [(t, n, 1, a, addr) for t, n, db, a, addr in items]
            break
    else:
        behaviour = None
    if params[0] == 0x04:
        out = b""
        for i, (transport, length, db, area, address) in enumerate(items):
            if area == 0x84 and db == 66:
                out += bytes([0x03, 0, 0, 0])
                continue
            block = MEMORY.block(area, db)
            if block is None:
                out += bytes([0x0A, 0, 0, 0])
                continue
            start, bit = address // 8, address % 8
            if transport == 1:
                if start >= len(block):
                    out += bytes([0x05, 0, 0, 0])
                    continue
                out += bytes([0xFF, 0x03, 0x00, 0x01, (block[start] >> bit) & 1])
                size = 1
            else:
                if start + length > len(block):
                    out += bytes([0x05, 0, 0, 0])
                    continue
                out += struct.pack(">BBH", 0xFF, 0x04, length * 8) + bytes(block[start:start + length])
                size = length
            if size % 2 and i < len(items) - 1:
                out += b"\x00"
        return answer_header(ref, bytes([0x04, count]), out), behaviour
    codes, pos = b"", 0
    for i, (transport, length, db, area, address) in enumerate(items):
        _, dts, bits = struct.unpack(">BBH", data[pos:pos + 4])
        size = (bits + 7) // 8
        value = data[pos + 4:pos + 4 + size]
        pos += 4 + size + (size % 2 if i < len(items) - 1 else 0)
        block = MEMORY.block(area, db)
        start, bit = address // 8, address % 8
        if block is None:
            codes += b"\x0a"
        elif transport == 1:
            if dts != 0x03 or bits != 1:
                codes += b"\x07"
            elif start >= len(block):
                codes += b"\x05"
            else:
                block[start] = (block[start] & ~(1 << bit)) | ((value[0] & 1) << bit)
                codes += b"\xff"
        elif start + length > len(block):
            codes += b"\x05"
        elif dts != 0x04 or size != length:
            codes += b"\x07"
        else:
            block[start:start + length] = value
            codes += b"\xff"
    return answer_header(ref, bytes([0x05, count]), codes), behaviour


def hostile(sock, behaviour, reply):
    """A misbehaving PLC: it never finishes its answer, until the client gives up and closes."""
    stale = bytearray(reply)
    stale[4:6] = struct.pack(">H", (struct.unpack(">H", reply[4:6])[0] - 1) & 0xFFFF)
    try:
        for _ in range(2000):
            if behaviour == "stale_flood":      # endless answers to an earlier request
                sock.sendall(frame(bytes(stale)) * 20)  # many at once: a busy computer's pauses can be long
                time.sleep(0.005)
            elif behaviour == "drip":           # the right answer, one byte every 0.25 s
                for byte in frame(reply):
                    sock.sendall(bytes([byte]))
                    time.sleep(0.25)
            elif behaviour == "fragment_flood":  # endless empty, not-last COTP Data packets
                sock.sendall(frame(b"", last=False) * 20)
                time.sleep(0.002)
            else:                               # the same, slowly
                sock.sendall(frame(b"", last=False))
                time.sleep(0.2)
    except OSError:
        pass


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        head = read_exact(sock, 4)
        if not head:
            return
        cr = read_exact(sock, struct.unpack(">H", head[2:4])[0] - 4)
        if cr is None or cr[1] != 0xE0:
            return
        called = struct.unpack(">H", cr[cr.index(0xC2) + 2:cr.index(0xC2) + 4])[0]
        if called == 0x0103:      # slot 3: refused with a Disconnect Request
            dr = bytes([6, 0x80, 0, 1, 0, 0, 0])
            sock.sendall(struct.pack(">BBH", 3, 0, len(dr) + 4) + dr)
            return
        if called != 0x0101 and called != 0x0102:
            return                # any other rack/slot: the connection is just closed
        cc = bytes([cr[0], 0xD0]) + cr[4:6] + bytes([0, 2, 0]) + cr[7:]
        sock.sendall(struct.pack(">BBH", 3, 0, len(cc) + 4) + cc)
        while True:
            head = read_exact(sock, 4)
            if not head:
                return
            body = read_exact(sock, struct.unpack(">H", head[2:4])[0] - 4)
            if body is None:
                return
            job = body[body[0] + 1:]
            JOBS.append(job)
            reply, behaviour = serve_job(job)
            if behaviour == "silent":
                continue
            if behaviour in ("stale_flood", "drip", "fragment_flood", "fragment_slow"):
                hostile(sock, behaviour, reply)
                return
            if behaviour == "late":
                old = bytearray(reply)
                old[4:6] = struct.pack(">H", (struct.unpack(">H", reply[4:6])[0] - 1) & 0xFFFF)
                sock.sendall(frame(bytes(old)))
            if behaviour == "wrong_ref":
                wrong = bytearray(reply)
                wrong[4:6] = struct.pack(">H", (struct.unpack(">H", reply[4:6])[0] + 1000) & 0xFFFF)
                reply = bytes(wrong)
            if behaviour == "split":
                sock.sendall(frame(reply[:7], last=False) + frame(reply[7:]))
                continue
            sock.sendall(frame(reply))


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


server = Server(("127.0.0.1", 0), Handler)
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
WHERE = f"127.0.0.1:{PORT}"

try:
    cpu = call("connect", WHERE, {"timeout": 2})
    same("s7 device", (cpu["kind"], cpu["target"], cpu["host"], cpu["port"], cpu["rack"], cpu["slot"],
                       cpu["pdu_size"], cpu["open"]),
         ("s7", WHERE, "127.0.0.1", PORT, 0, 1, 240, True))
    same("setup job bytes", JOBS[-1].hex(" "), "32 01 00 00 00 01 00 08 00 00 f0 00 00 01 00 01 01 e0")

    same("read real", call("read", cpu, "DB1.DBD0", "real"), 21.5)
    same("read real job", JOBS[-1].hex(" "), "32 01 00 00 00 02 00 0e 00 00 04 01 12 0a 10 02 00 04 00 01 84 00 00 00")
    same("read int", call("read", cpu, "DB1.DBW4", "int"), -300)
    same("read word", call("read", cpu, "DB1.DBW4", "word"), 65236)
    same("read dword", call("read", cpu, "DB1.DBD6", "dword"), 3000000000)
    same("read dint", call("read", cpu, "DB1.DBD6", "dint"), 3000000000 - 2 ** 32)
    same("read byte", call("read", cpu, "DB1.DBB10"), 0b10100101)
    same("read bits", [call("read", cpu, f"DB1.DBX10.{b}") for b in range(8)],
         [True, False, True, False, False, True, False, True])
    same("read bit job", JOBS[-1][10:].hex(" "), "04 01 12 0a 10 01 00 01 00 01 84 00 00 57")
    same("read inputs", (call("read", cpu, "I0.0"), call("read", cpu, "I0.1"), call("read", cpu, "I0.2")),
         (True, False, True))

    call("write", cpu, "DB1.DBD20", 42, "real")
    same("write real bytes", bytes(MEMORY.db1[20:24]).hex(" "), "42 28 00 00")
    same("write real job", JOBS[-1][10:].hex(" "),
         "05 01 12 0a 10 02 00 04 00 01 84 00 00 a0 00 04 00 20 42 28 00 00")
    call("write", cpu, "DB1.DBW24", -2, "int")
    call("write", cpu, "DB1.DBD26", 123456, "dint")
    call("write", cpu, "MB3", 0x7F)
    same("write int, dint, byte", (bytes(MEMORY.db1[24:30]).hex(" "), MEMORY.m[3]), ("ff fe 00 01 e2 40", 0x7F))
    MEMORY.m[0] = 0b11110000
    call("write", cpu, "M0.1", True)
    same("bit write job", JOBS[-1][10:].hex(" "), "05 01 12 0a 10 01 00 01 00 00 83 00 00 01 00 03 00 01 01")
    call("write", cpu, "M0.7", False)
    same("bit writes leave the other bits", MEMORY.m[0], 0b01110010)
    call("write", cpu, "Q1.3", 1)
    same("write output bit", MEMORY.outputs[1], 0b1000)

    # Bigger than one PDU (240): split into requests that each fit.
    before = len(JOBS)
    data = call("read_bytes", cpu, "DB1.DBB100", 400)
    same("long read", data, [i % 256 for i in range(100, 500)])
    same("long read used 2 requests", len(JOBS) - before, 2)
    same("each request fits", all(len(j) <= 240 for j in JOBS[before:]), True)
    before = len(JOBS)
    call("write_bytes", cpu, "DB1.DBB100", [7] * 300)
    same("long write", bytes(MEMORY.db1[100:400]), bytes([7] * 300))
    same("long write used 2 requests", len(JOBS) - before, 2)
    same("write requests leave a margin", max(len(j) for j in JOBS[before:]), 240 - 35 + 28)
    same("byte after the long write", MEMORY.db1[400], 400 % 256)

    # Many tags: one request carries at most what fits (19 items of 12 bytes in a PDU of 240).
    tags = [call("tag", f"t{i}", f"DB1.DBW{40 + 2 * i}", "int") for i in range(25)]
    call("write_tags", cpu, tags, {f"t{i}": i * 100 - 1000 for i in range(25)})
    before = len(JOBS)
    values = call("read_tags", cpu, tags)
    same("25 tags", values, {f"t{i}": i * 100 - 1000 for i in range(25)})
    same("25 tags in 2 requests", len(JOBS) - before, 2)
    mixed = [call("tag", "flag", "DB1.DBX10.0"), call("tag", "small", "DB1.DBB11"), call("tag", "level", "DB1.DBD0", "real"),
             call("tag", "out", "Q1.3")]
    same("mixed tags (padding after odd items)", call("read_tags", cpu, mixed),
         {"flag": True, "small": 0, "level": 21.5, "out": True})
    call("write_tags", cpu, mixed, {"small": 5, "flag": False, "level": -0.5})
    same("mixed write with padding", (MEMORY.db1[10] & 1, MEMORY.db1[11], bytes(MEMORY.db1[0:4]).hex()),
         (0, 5, "bf000000"))

    # Errors the server answers with.
    error("no such data block", lambda: call("read", cpu, "DB2.DBW0", "int"),
          "The PLC answered 'object does not exist' for DB2.DBW0: there is no data block DB2 in the PLC.")
    error("out of range", lambda: call("read", cpu, "DB1.DBD498", "real"),
          "The PLC answered 'address out of range' for DB1.DBD498: it is past the end of data block DB1. "
          "On an S7-1200/1500 this also happens when the data block uses optimized block access: "
          "switch that off in the block's properties.")
    error("write out of range", lambda: call("write", cpu, "MW64", 1, "int"),
          "The PLC answered 'address out of range' for MW64: it is past the end of the merkers (M).")
    text = error("access not allowed", lambda: call("read", cpu, "DB66.DBB0"))
    same("access hint", text is not None and "PUT/GET access must be enabled" in text, True)
    error("PUT/GET disabled", lambda: call("read", cpu, "DB77.DBB0"),
          "The PLC refused the request: PUT/GET access is not enabled on the PLC. In TIA Portal, open the CPU's "
          "properties, go to Protection & Security > Connection mechanisms, tick 'Permit access with PUT/GET "
          "communication from remote partner', and download to the PLC.")
    error("one bad tag among good ones", lambda: call("read_tags", cpu, [mixed[0], call("tag", "x", "DB3.DBX0.0")]),
          "The PLC answered 'object does not exist' for DB3.DBX0.0: there is no data block DB3 in the PLC.")
    same("still works after errors", call("read", cpu, "DB1.DBB11"), 5)

    same("answer in two COTP packets", call("read", cpu, "DB88.DBD0", "real"), -0.5)
    same("late answer skipped", call("read", cpu, "DB55.DBB11"), 5)
    text = error("wrong PDU reference", lambda: call("read", cpu, "DB44.DBB0")) or ""
    same("wrong PDU reference text", (text.startswith("The PLC answered with the wrong PDU reference ("),
                                      text.endswith("so the answer was ignored. The connection was closed; "
                                                    "connect again with plc.connect(...).")), (True, True))
    same("a wrong reference closes the device", cpu["open"], False)
    error("closed after a wrong reference", lambda: call("read", cpu, "M0.0"),
          "plc.read(): the device is closed. Connect to it again with plc.connect(...).")
    call("close", cpu)

    # Misbehaving PLCs: each request ends within about its timeout, and the device is closed after it.
    hostile_cases = [
        ("endless old answers", "DB33.DBB0",
         f"The PLC at {WHERE} kept sending answers to earlier requests, so they were ignored."),
        ("one byte every 0.25 s", "DB22.DBB0", f"The PLC at {WHERE} did not answer within 1 second."),
        ("endless empty fragments", "DB11.DBB0", f"The PLC at {WHERE} sent an answer in too many pieces, so it was ignored."),
        ("slow empty fragments", "DB12.DBB0", f"The PLC at {WHERE} did not answer within 1 second."),
    ]
    for label, address, message in hostile_cases:
        bad = call("connect", WHERE, {"timeout": 1})
        started = time.monotonic()
        error(label, lambda: call("read", bad, address),
              message + " The connection was closed; connect again with plc.connect(...).")
        same(f"{label}: ends within about the timeout", time.monotonic() - started < 2.5, True)
        same(f"{label}: device closed", bad["open"], False)

    # Stop in the web IDE ends a wait at once, even with a long timeout.
    from branlang import stdlib  # noqa: E402
    waiting = call("connect", WHERE, {"timeout": 20})
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    started = time.monotonic()
    checks[0] += 1
    try:
        with stdlib.capture_live(lambda event: None, stop):
            call("read", waiting, "DB99.DBB0")
        failures.append("Stop: expected the program to stop")
    except stdlib.LimitError as e:
        if str(e) != stdlib.STOPPED_MESSAGE or time.monotonic() - started > 1.5:
            failures.append(f"Stop: got {str(e)!r} after {time.monotonic() - started:.1f} s")
    call("close", waiting)

    slow = call("connect", WHERE, {"timeout": 0.3})
    started = time.monotonic()
    error("timeout", lambda: call("read", slow, "DB99.DBB0"), f"The PLC at {WHERE} did not answer within 0.3 seconds. "
          "The connection was closed; connect again with plc.connect(...).")
    same("timeout took about 0.3 s", 0.2 < time.monotonic() - started < 2, True)
    same("a timeout closes the device", slow["open"], False)
    error("closed device", lambda: call("read", slow, "M0.0"),
          "plc.read(): the device is closed. Connect to it again with plc.connect(...).")
    call("close", slow)
    call("disconnect", slow)

    s7_300 = call("connect", f"s7://{WHERE}", {"rack": 0, "slot": 2})
    same("slot 2 accepted", s7_300["slot"], 2)
    error("step on a real PLC", lambda: call("step", s7_300),
          'plc.step() only works on the simulated PLC from plc.connect("sim"). A real PLC runs by itself.')
    error("put_get on a real PLC", lambda: call("connect", WHERE, {"put_get": False}),
          "plc.connect(): put_get is an option of the simulated PLC only.")
    call("close", s7_300)

    error("rack/slot refused (disconnect request)", lambda: call("connect", WHERE, {"slot": 3}),
          f"The PLC at {WHERE} did not accept the connection for rack 0, slot 3. Check the rack and slot: "
          "rack 0, slot 1 for an S7-1200/1500; rack 0, slot 2 for an S7-300.")
    error("rack/slot refused (closed)", lambda: call("connect", WHERE, {"rack": 1, "slot": 1}),
          f"The PLC at {WHERE} did not accept the connection for rack 1, slot 1. Check the rack and slot: "
          "rack 0, slot 1 for an S7-1200/1500; rack 0, slot 2 for an S7-300.")
finally:
    server.shutdown()
    server.server_close()


# A device that is not an S7 PLC (it answers like a web server).
class NotS7(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.recv(100)
        self.request.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")


web = Server(("127.0.0.1", 0), NotS7)
threading.Thread(target=web.serve_forever, daemon=True).start()
try:
    web_where = f"127.0.0.1:{web.server_address[1]}"
    error("not S7", lambda: call("connect", web_where),
          f"The device at {web_where} did not answer with S7 over ISO-on-TCP. "
          "Is it a Siemens S7 PLC, and is the port right (102)?")
finally:
    web.shutdown()
    web.server_close()

# A port nobody listens on. (Windows tries again for about 2 seconds before it says so.)
probe = socket.socket()
probe.bind(("127.0.0.1", 0))
free_port = probe.getsockname()[1]
probe.close()
error("refused", lambda: call("connect", f"127.0.0.1:{free_port}", {"timeout": 10}),
      f"Could not connect to the PLC at 127.0.0.1:{free_port}: the connection was refused. "
      "Check the address, that the PLC is on, and that nothing blocks port 102.")
error("unknown host", lambda: call("connect", "no-such-host.invalid"),
      "Could not find the PLC 'no-such-host.invalid'. Check the address.")


# ---- safe mode ----------------------------------------------------------------------
for engine in ("vm", "ast"):
    result = sandbox.run_safely('import "plc"\nshow("loaded")', engine=engine)
    same(f"{engine} safe mode blocks the import", (result["output"], result["error"]),
         ("", "BranLang Error (line 1): The 'plc' extension uses network and hardware, "
              "which are turned off in the web playground (safe mode)."))

os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "network,hardware"
try:
    program = ('import "plc"\n'
               'mem cpu = plc.connect("sim")\n'
               'show(plc.read(cpu, "DB1.DBD0", "real"))\n'
               'try:\n'
               '    plc.connect("127.0.0.1")\n'
               'catch e:\n'
               '    show(e)\n')
    for engine in ("vm", "ast"):
        result = sandbox.run_safely(program, engine=engine)
        same(f"{engine} safe mode allows only the simulator", (result["output"], result["error"]),
             ("80.0\nplc.connect(): real PLCs are turned off in the web playground (safe mode). "
              'Use plc.connect("sim") for the simulated PLC.\n', None))
finally:
    os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)


if failures:
    print(f"check_plc: {len(failures)} of {checks[0]} checks failed:")
    for failure in failures:
        print("  " + failure)
    sys.exit(1)
print(f"check_plc: all {checks[0]} checks passed.")
