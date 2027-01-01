# extensions/modbus/tests/check_modbus.py - protocol checks for the modbus extension.
# Loads the extension through extensions.load_extension (like `import "modbus"` does) and checks:
#   - CRC-16/MODBUS and RTU framing against known frames
#   - the real Modbus TCP client against a small Modbus TCP server started here (127.0.0.1, a free
#     port): every function code, an exception answer, a timeout, a wrong transaction id, a wrong
#     unit, a late answer that must be skipped, an answer that stops halfway, a closed connection, a refused connection
#   - the real RTU client against a fake serial port (a fake `serial` module): reads, writes, a bad
#     CRC, a wrong unit, no answer, a broadcast; and the message when pyserial is missing
#   - safe mode: import "modbus" is refused on both engines, and with the capabilities allowed only
#     the simulated device can be used
# Run: python extensions/modbus/tests/check_modbus.py   (exit code 0 = all passed)
import os
import socket
import socketserver
import struct
import sys
import threading
import time
import types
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
    members = extensions.load_extension("modbus", Error, lambda f, args: f(*args), callable)
    module = next(m for name, m in sys.modules.items()
                  if name.startswith("branlang_ext_modbus") and getattr(m, "__file__", "") == str(EXT / "extension.py"))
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


# ---- CRC and framing ------------------------------------------------------------
same("CRC of 01 03 00 00 00 0A", MOD.rtu_frame(1, bytes.fromhex("030000000A")).hex(" "),
     "01 03 00 00 00 0a c5 cd")
same("CRC of 01 06 00 01 00 03", MOD.rtu_frame(1, bytes.fromhex("0600010003"))[-2:].hex(" "), "98 0b")
same("CRC of the spec example 11 03 00 6B 00 03", MOD.rtu_frame(0x11, bytes.fromhex("03006B0003"))[-2:].hex(" "),
     "76 87")
same("crc16 number", MOD.crc16(bytes.fromhex("01030000000A")), 0xCDC5)
same("MBAP frame", MOD.mbap_frame(1, 1, bytes.fromhex("0300000002")).hex(" "),
     "00 01 00 00 00 06 01 03 00 00 00 02")
same("bits", MOD.pack_bits([True, False, True, True, False, False, False, False, True]).hex(" "), "0d 01")
same("bits back", MOD.unpack_bits(bytes.fromhex("0d01"), 9),
     [True, False, True, True, False, False, False, False, True])


# ---- a small Modbus TCP server --------------------------------------------------------
class Memory:
    def __init__(self):
        self.holding = [100 + i for i in range(10)]
        self.inputs = [200 + i for i in range(10)]
        self.coils = [i % 3 == 0 for i in range(16)]
        self.discrete = [i % 2 == 1 for i in range(16)]
        self.writes = []  # (address, value) of every fc 6 request


def answer(memory, pdu):
    """The answer PDU of a tiny Modbus server written independently of the extension."""
    fc = pdu[0]
    if fc in (1, 2, 3, 4):
        address, count = struct.unpack(">HH", pdu[1:5])
        table = {1: memory.coils, 2: memory.discrete, 3: memory.holding, 4: memory.inputs}[fc]
        if address + count > len(table):
            return bytes([fc | 0x80, 2])
        values = table[address:address + count]
        if fc in (1, 2):
            data = bytearray((count + 7) // 8)
            for i, v in enumerate(values):
                data[i // 8] |= int(v) << (i % 8)
            data = bytes(data)
        else:
            data = struct.pack(f">{count}H", *values)
        return bytes([fc, len(data)]) + data
    if fc == 5:
        address, value = struct.unpack(">HH", pdu[1:5])
        if address >= len(memory.coils):
            return bytes([fc | 0x80, 2])
        memory.coils[address] = value == 0xFF00
        return pdu
    if fc == 6:
        address, value = struct.unpack(">HH", pdu[1:5])
        memory.writes.append((address, value))
        if address >= len(memory.holding):
            return bytes([fc | 0x80, 2])
        if value == 9999:
            return bytes([fc | 0x80, 4])
        memory.holding[address] = value
        return pdu
    if fc == 15:
        address, count, _ = struct.unpack(">HHB", pdu[1:6])
        for i in range(count):
            memory.coils[address + i] = bool(pdu[6 + i // 8] >> (i % 8) & 1)
        return pdu[:5]
    if fc == 16:
        address, count, _ = struct.unpack(">HHB", pdu[1:6])
        memory.holding[address:address + count] = struct.unpack(f">{count}H", pdu[6:6 + 2 * count])
        return pdu[:5]
    return bytes([fc | 0x80, 1])


MEMORY = Memory()


class Handler(socketserver.BaseRequestHandler):
    # Special units: 9 never answers, 8 answers with a wrong transaction id, 7 answers for unit 6,
    # 5 closes the connection, 4 first sends a late answer to an earlier request, 3 stops for 0.6 s in
    # the middle of an answer that starts at address 5, 2 sends old answers for ever (at
    # address 0 with short breaks, else without), 10 is like 3, but the rest of the answer never comes.
    def handle(self):
        sock = self.request
        while True:
            header = b""
            while len(header) < 7:
                part = sock.recv(7 - len(header))
                if not part:
                    return
                header += part
            tid, pid, length, unit = struct.unpack(">HHHB", header)
            pdu = b""
            while len(pdu) < length - 1:
                part = sock.recv(length - 1 - len(pdu))
                if not part:
                    return
                pdu += part
            if unit == 9:
                continue
            if unit == 5:
                return
            reply = answer(MEMORY, pdu)
            if unit == 4:
                sock.sendall(struct.pack(">HHHB", (tid - 1) & 0xFFFF, 0, len(reply) + 1, unit) + reply)
            if unit == 2:
                old = struct.pack(">HHHB", (tid - 1) & 0xFFFF, 0, len(reply) + 1, unit) + reply
                try:
                    while True:
                        sock.sendall(old if pdu[1:3] == b"\x00\x00" else old * 50)
                        if pdu[1:3] == b"\x00\x00":
                            time.sleep(0.05)
                except OSError:
                    return
            sent_tid = tid + 1000 if unit == 8 else tid
            sent_unit = 6 if unit == 7 else unit
            frame = struct.pack(">HHHB", sent_tid, 0, len(reply) + 1, sent_unit) + reply
            if unit == 10 and pdu[1:3] == b"\x00\x05":
                sock.sendall(frame[:9])
                continue
            if unit == 3 and pdu[1:3] == b"\x00\x05":
                sock.sendall(frame[:9])
                time.sleep(0.6)
                frame = frame[9:]
            sock.sendall(frame)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


server = Server(("127.0.0.1", 0), Handler)
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
WHERE = f"127.0.0.1:{PORT}"

try:
    dev = call("connect", f"tcp://{WHERE}", {"unit": 1, "timeout": 2})
    same("tcp device", (dev["kind"], dev["host"], dev["port"], dev["unit"], dev["target"], dev["open"]),
         ("tcp", "127.0.0.1", PORT, 1, f"tcp://{WHERE}", True))
    same("fc 3", call("read_registers", dev, 0, 3), [100, 101, 102])
    same("fc 3 alias", call("read_holding", dev, 9), [109])
    same("fc 4", call("read_inputs", dev, 2, 2), [202, 203])
    same("fc 1", call("read_coils", dev, 0, 10),
         [True, False, False, True, False, False, True, False, False, True])
    same("fc 2", call("read_discrete", dev, 0, 4), [False, True, False, True])
    call("write_register", dev, 1, 65535)
    call("write_register", dev, 2, -2)
    same("fc 6", MEMORY.holding[1:3], [65535, 65534])
    call("write_registers", dev, 4, [7, 8, 9])
    same("fc 16", call("read_registers", dev, 4, 3), [7, 8, 9])
    call("write_coil", dev, 1, True)
    call("write_coil", dev, 0, False)
    same("fc 5", MEMORY.coils[0:2], [False, True])
    call("write_coils", dev, 6, [True, True, False, True, False, True, True, True, True])
    same("fc 15", call("read_coils", dev, 6, 9), [True, True, False, True, False, True, True, True, True])
    same("float from the device", call("to_float", call("from_float", 3.25)), 3.25)

    error("exception 2", lambda: call("read_registers", dev, 8, 5),
          "The device answered with Modbus exception 2: illegal data address "
          "(registers 40009 to 40013 do not all exist on unit 1).")
    error("exception 2, one register", lambda: call("write_register", dev, 10, 1),
          "The device answered with Modbus exception 2: illegal data address (register 40011 does not exist on unit 1).")
    error("exception 4", lambda: call("write_register", dev, 0, 9999),
          "The device answered with Modbus exception 4: device failure.")
    same("still works after an exception", call("read_inputs", dev, 0), [200])

    # The same connection, other units (a device field can be changed, like for a gateway).
    dev["unit"] = 4
    same("late answer skipped", call("read_inputs", dev, 1), [201])
    fresh = call("connect", WHERE, {"unit": 8})  # a new connection starts at transaction id 1
    error("wrong transaction id", lambda: call("read_inputs", fresh, 0),
          f"The Modbus device at {WHERE} answered with the wrong transaction id (1001 instead of 1), "
          "so the answer was ignored.")
    call("close", fresh)
    dev["unit"] = 7
    error("wrong unit", lambda: call("read_inputs", dev, 0),
          f"The Modbus device at {WHERE} answered for unit 6 instead of unit 7, so the answer was ignored.")
    call("close", dev)
    same("closed", dev["open"], False)
    error("closed device", lambda: call("read_inputs", dev, 0),
          "modbus.read_inputs(): the device is closed. Connect to it again with modbus.connect(...).")
    call("disconnect", dev)  # closing twice does nothing

    slow = call("connect", WHERE, {"unit": 9, "timeout": 0.3})
    started = time.monotonic()
    error("timeout", lambda: call("read_registers", slow, 0),
          f"The Modbus device at {WHERE} did not answer within 0.3 seconds.")
    same("timeout took about 0.3 s", 0.2 < time.monotonic() - started < 2, True)
    call("close", slow)

    # An answer that stops halfway and goes on after the timeout must not spoil the answers after it.
    halting = call("connect", WHERE, {"unit": 3, "timeout": 0.3})
    error("answer stops halfway", lambda: call("read_inputs", halting, 5, 2),
          f"The Modbus device at {WHERE} did not answer within 0.3 seconds.")
    time.sleep(0.5)
    same("next answer is right", call("read_inputs", halting, 1, 2), [201, 202])
    same("and the one after it", call("read_inputs", halting, 3), [203])
    call("close", halting)

    # The same when the rest never comes. A write is sent once: the device got every write exactly once.
    cut_off = call("connect", WHERE, {"unit": 10, "timeout": 0.3})
    error("the rest never comes", lambda: call("read_inputs", cut_off, 5, 2),
          f"The Modbus device at {WHERE} did not answer within 0.3 seconds.")
    same("next answer without the rest", call("read_inputs", cut_off, 1, 2), [201, 202])
    before = len(MEMORY.writes)
    error("the answer to a write stops halfway", lambda: call("write_register", cut_off, 5, 77),
          f"The Modbus device at {WHERE} did not answer within 0.3 seconds.")
    call("write_register", cut_off, 6, 78)
    same("each write arrived once", MEMORY.writes[before:], [(5, 77), (6, 78)])
    same("reads still work", call("read_registers", cut_off, 6), [78])
    call("close", cut_off)

    # Old answers that keep coming do not extend the timeout, with or without breaks between them.
    for address in (0, 1):
        flood = call("connect", WHERE, {"unit": 2, "timeout": 0.3})
        for attempt in (1, 2):
            started = time.monotonic()
            error(f"endless old answers {address}, {attempt}", lambda: call("read_inputs", flood, address),
                  f"The Modbus device at {WHERE} did not answer within 0.3 seconds.")
            same(f"endless old answers {address}, {attempt} took about 0.3 s",
                 0.2 < time.monotonic() - started < 2, True)
        call("close", flood)

    gone = call("connect", WHERE, {"unit": 5})
    error("closed connection", lambda: call("read_coils", gone, 0),
          f"The Modbus device at {WHERE} closed the connection.")
    call("close", gone)

    error("step on a real device", lambda: call("step", call("connect", WHERE)),
          'modbus.step() only works on the simulated device from modbus.connect("sim"). A real device runs by itself.')
finally:
    server.shutdown()
    server.server_close()

# A port nobody listens on. (Windows tries again for about 2 seconds before it says so.)
probe = socket.socket()
probe.bind(("127.0.0.1", 0))
free_port = probe.getsockname()[1]
probe.close()
error("refused", lambda: call("connect", f"127.0.0.1:{free_port}", {"timeout": 10}),
      f"Could not connect to the Modbus device at 127.0.0.1:{free_port}: the connection was refused. "
      "Check that the device is on and that the port is right (Modbus TCP uses 502).")
error("unknown host", lambda: call("connect", "no-such-host.invalid"),
      "Could not find the Modbus device 'no-such-host.invalid'. Check the address.")


# ---- RTU over a fake serial port ------------------------------------------------------
class FakePort:
    """Acts like pyserial's Serial with a Modbus RTU device behind it."""
    opened = []

    def __init__(self, port, baudrate, bytesize, parity, stopbits, timeout):
        if port == "BUSY":
            raise OSError("could not open port")
        self.settings = (port, baudrate, bytesize, parity, stopbits, timeout)
        self.memory = Memory()
        self.reply = b""
        self.mode = "ok"  # ok, silent, bad_crc, other_unit, short
        self.written = []
        FakePort.opened.append(self)

    def reset_input_buffer(self):
        self.reply = b""

    def write(self, frame):
        self.written.append(bytes(frame))
        unit, pdu, crc = frame[0], frame[1:-2], frame[-2:]
        assert struct.pack("<H", MOD.crc16(frame[:-2])) == crc
        if unit == 0 or self.mode == "silent":
            if unit == 0:
                answer(self.memory, pdu)
            return len(frame)
        body = bytes([2 if self.mode == "other_unit" else unit]) + answer(self.memory, pdu)
        crc = struct.pack("<H", MOD.crc16(body))
        if self.mode == "bad_crc":
            crc = bytes([crc[0] ^ 0xFF, crc[1]])
        self.reply = body + crc
        if self.mode == "short":
            self.reply = self.reply[:4]
        return len(frame)

    def read(self, size):
        data, self.reply = self.reply[:size], self.reply[size:]
        return data

    def close(self):
        pass


fake_serial = types.ModuleType("serial")
fake_serial.Serial = FakePort
saved_serial = sys.modules.get("serial")
sys.modules["serial"] = fake_serial
try:
    rtu = call("connect", "rtu:/dev/ttyFAKE", {"unit": 1, "baud": 19200, "parity": "e", "timeout": 0.5})
    port = FakePort.opened[-1]
    same("rtu device", (rtu["kind"], rtu["port"], rtu["baud"], rtu["parity"], rtu["target"]),
         ("rtu", "/dev/ttyFAKE", 19200, "E", "rtu:/dev/ttyFAKE"))
    same("serial settings", port.settings, ("/dev/ttyFAKE", 19200, 8, "E", 1, 0.5))
    same("rtu fc 3", call("read_registers", rtu, 0, 10), [100 + i for i in range(10)])
    same("rtu request frame", port.written[-1].hex(" "), "01 03 00 00 00 0a c5 cd")
    same("rtu fc 2", call("read_discrete_inputs", rtu, 0, 3), [False, True, False])
    call("write_holding", rtu, 3, 42)
    same("rtu fc 6", port.memory.holding[3], 42)
    same("rtu fc 6 frame", port.written[-1].hex(" "), "01 06 00 03 00 2a " + MOD.rtu_frame(1, bytes.fromhex("060003002a"))[-2:].hex(" "))
    call("write_coils", rtu, 0, [True, True])
    same("rtu fc 15", port.memory.coils[0:3], [True, True, False])
    error("rtu exception", lambda: call("read_input_registers", rtu, 9, 2),
          "The device answered with Modbus exception 2: illegal data address "
          "(input registers 30010 to 30011 do not all exist on unit 1).")
    port.mode = "bad_crc"
    error("bad crc", lambda: call("read_registers", rtu, 0),
          "The answer from the device on /dev/ttyFAKE had a bad checksum (CRC), so it was ignored. "
          "Check the wiring, baud rate and parity.")
    port.mode = "other_unit"
    error("rtu wrong unit", lambda: call("read_registers", rtu, 0),
          "The answer on /dev/ttyFAKE came from unit 2 instead of unit 1, so it was ignored.")
    port.mode = "silent"
    error("rtu no answer", lambda: call("read_coils", rtu, 0),
          "The Modbus device on /dev/ttyFAKE (unit 1) did not answer within 0.5 seconds. "
          "Check the unit number, wiring, baud rate and parity.")
    port.mode = "short"
    error("rtu cut off", lambda: call("read_registers", rtu, 0, 4),
          "The Modbus device on /dev/ttyFAKE (unit 1) stopped in the middle of its answer. "
          "Check the wiring, baud rate and parity.")
    port.mode = "ok"
    rtu["unit"] = 0
    call("write_register", rtu, 5, 555)  # broadcast: no answer is waited for
    same("rtu broadcast", port.memory.holding[5], 555)
    call("close", rtu)
    error("rtu port busy", lambda: call("connect", "rtu:BUSY"),
          "Could not open the serial port 'BUSY'. Check the port name, and that no other program is using it.")
    # pyserial is not installed
    sys.modules["serial"] = None
    error("pyserial missing", lambda: call("connect", "rtu:COM3"),
          "Modbus RTU over a serial port needs the Python package 'pyserial'. Install it with: pip install pyserial")
finally:
    if saved_serial is None:
        sys.modules.pop("serial", None)
    else:
        sys.modules["serial"] = saved_serial


# ---- safe mode ----------------------------------------------------------------------
for engine in ("vm", "ast"):
    result = sandbox.run_safely('import "modbus"\nshow("loaded")', engine=engine)
    same(f"{engine} safe mode blocks the import", (result["output"], result["error"]),
         ("", "BranLang Error (line 1): The 'modbus' extension uses network and hardware, "
              "which are turned off in the web playground (safe mode)."))

os.environ["BRANLANG_ALLOW_CAPABILITIES"] = "network,hardware"
try:
    program = ('import "modbus"\n'
               'mem tank = modbus.connect("sim")\n'
               'show(modbus.read_registers(tank, 0, 2))\n'
               'try:\n'
               '    modbus.connect("127.0.0.1:502")\n'
               'catch e:\n'
               '    show(e)\n')
    for engine in ("vm", "ast"):
        result = sandbox.run_safely(program, engine=engine)
        same(f"{engine} safe mode allows only the simulator", (result["output"], result["error"]),
             ("[750, 80]\nmodbus.connect(): real Modbus devices are turned off in the web playground (safe mode). "
              'Use modbus.connect("sim") for the simulated device.\n', None))
finally:
    os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)


if failures:
    print(f"check_modbus: {len(failures)} of {checks[0]} checks failed:")
    for failure in failures:
        print("  " + failure)
    sys.exit(1)
print(f"check_modbus: all {checks[0]} checks passed.")
