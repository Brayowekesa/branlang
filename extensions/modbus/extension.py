# extension.py - the `modbus` extension: a Modbus TCP and RTU client, and a simulated device.
#
#   import "modbus"
#   mem tank = modbus.connect("sim")                     # the simulated device (no hardware)
#   mem plc = modbus.connect("192.168.0.10", {"unit": 1})  # a real device over Modbus TCP
#   show(modbus.read_registers(tank, 0, 2))
#
# The protocol is written here with the Python standard library only (socket, struct):
#   - a request is a PDU: a function code and its data (1 read coils, 2 read discrete inputs,
#     3 read holding registers, 4 read input registers, 5 write one coil, 6 write one register,
#     15 write coils, 16 write registers). An answer with function code + 0x80 is an exception.
#   - Modbus TCP puts a 7-byte MBAP header in front: transaction id, protocol id (0), length, unit id.
#   - Modbus RTU sends unit id + PDU + CRC-16/MODBUS (low byte first) over a serial line. That needs
#     the Python package pyserial, which is imported only when a real RTU port is opened.
# The simulated device answers the same PDUs in this process, so it exercises the same code.
#
# A device is a plain BranLang object (a dict) with readable fields: id, kind, target, unit, open, ...
# Its socket or serial port stays on the Python side, in a registry keyed by the id.
# Addresses are 0-based protocol addresses: holding register 40001 is address 0.
import math
import random
import socket
import struct
import time

from branlang.common import BranError

SIZE = 100  # the simulated device has 100 of each: addresses 0 to 99

EXCEPTIONS = {
    1: "illegal function",
    2: "illegal data address",
    3: "illegal data value",
    4: "device failure",
    5: "acknowledge (the device is still busy with an earlier request)",
    6: "device busy",
    8: "memory parity error",
    10: "gateway path unavailable",
    11: "gateway target device failed to respond",
}

# table -> (name of one, name of many, first 5-digit number, first 6-digit number)
TABLES = {
    "coil": ("coil", "coils", 1, 1),
    "discrete": ("discrete input", "discrete inputs", 10001, 100001),
    "input": ("input register", "input registers", 30001, 300001),
    "holding": ("register", "registers", 40001, 400001),
}
TABLE_OF = {1: "coil", 2: "discrete", 3: "holding", 4: "input", 5: "coil", 6: "holding", 15: "coil", 16: "holding"}

OPTIONS = ("unit", "timeout", "baud", "parity", "stopbits", "seed")
PARITY = {"N": "N", "E": "E", "O": "O", "NONE": "N", "EVEN": "E", "ODD": "O"}
PYSERIAL_MESSAGE = ("Modbus RTU over a serial port needs the Python package 'pyserial'. "
                    "Install it with: pip install pyserial")


# ---- protocol helpers (pure functions, also used by tests/check_modbus.py) ------
def crc16(data):
    """CRC-16/MODBUS of `data`, as a number. In a frame it is sent low byte first."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def rtu_frame(unit, pdu):
    """unit id + PDU + CRC (low byte first)."""
    body = bytes([unit]) + pdu
    return body + struct.pack("<H", crc16(body))


def mbap_frame(transaction, unit, pdu):
    """Modbus TCP: transaction id, protocol id 0, length (unit + PDU), unit id, then the PDU."""
    return struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu


def pack_bits(bits):
    data = bytearray((len(bits) + 7) // 8)
    for i, bit in enumerate(bits):
        if bit:
            data[i // 8] |= 1 << (i % 8)
    return bytes(data)


def unpack_bits(data, count):
    return [bool(data[i // 8] >> (i % 8) & 1) for i in range(count)]


def plc_number(table, address):
    """The 1-based number people use for a 0-based address: holding address 0 is 40001."""
    _, _, five, six = TABLES[table]
    return five + address if address <= 9998 else six + address


def plural_seconds(value):
    return f"{value:g} second" + ("" if value == 1 else "s")


def exception_message(code, table, address, count, unit):
    name = EXCEPTIONS.get(code, "an unknown exception code")
    detail = ""
    if code == 2:
        one, many = TABLES[table][0], TABLES[table][1]
        first = plc_number(table, address)
        if count == 1:
            detail = f" ({one} {first} does not exist on unit {unit})"
        else:
            last = plc_number(table, address + count - 1)
            detail = f" ({many} {first} to {last} do not all exist on unit {unit})"
    elif code == 3:
        detail = " (the device does not accept this value or count)"
    return f"The device answered with Modbus exception {code}: {name}{detail}."


# ---- the simulated device -----------------------------------------------------------
class SimulatedTank:
    """A small simulated process: a water tank with a pump, a drain valve and a level controller.

    Holding registers (read/write)        Input registers (read only)
      0  level setpoint, 0.1 %  (750)        0  tank level, 0.1 %
      1  pump speed, %          (80)         1  water temperature, 0.1 C
      2  high level alarm, 0.1 % (900)       2  outdoor temperature, 0.1 C (signed, below 0)
      3  low level alarm, 0.1 %  (100)       3  seconds simulated so far
      4-99 free memory          (0)          4-5 tank level in % as a 32-bit float (high word first)
    Coils (read/write)                    Discrete inputs (read only)
      0  pump on                             0  high level alarm
      1  drain valve open                    1  low level alarm
      2  automatic level control             2  pump running
    One modbus.step() is one second. Noise comes from a seeded generator, so runs repeat exactly.
    """
    LIMITS = {0: 1000, 1: 100, 2: 1000, 3: 1000}  # holding registers with a range (exception 3 above it)

    def __init__(self, seed):
        self.seed = seed
        self.time = 0
        self.level = 40.0
        self.holding = [0] * SIZE
        self.holding[0:4] = [750, 80, 900, 100]
        self.coils = [False] * SIZE
        self.inputs = [0] * SIZE
        self.discrete = [False] * SIZE
        self.refresh()

    def refresh(self):
        rng = random.Random(self.seed * 1_000_003 + self.time)
        water = 18.0 + 0.04 * self.level + 0.2 * (2 * rng.random() - 1)
        outdoor = -5.0 + 0.5 * (2 * rng.random() - 1)
        hi, lo = struct.unpack(">HH", struct.pack(">f", self.level))
        self.inputs[0:6] = [round(self.level * 10), round(water * 10), round(outdoor * 10) & 0xFFFF,
                            self.time & 0xFFFF, hi, lo]
        level10 = self.inputs[0]
        self.discrete[0:3] = [level10 >= self.holding[2], level10 <= self.holding[3],
                              self.coils[0] and self.holding[1] > 0]

    def step(self):
        if self.coils[2]:  # automatic control: fill to the setpoint, start again 5 % below it
            if self.level * 10 >= self.holding[0]:
                self.coils[0] = False
            elif self.level * 10 < self.holding[0] - 50:
                self.coils[0] = True
        inflow = 2.0 * self.holding[1] / 100 if self.coils[0] else 0.0
        outflow = 0.6 if self.coils[1] else 0.2
        self.level = round(min(100.0, max(0.0, self.level + inflow - outflow)), 6)
        self.time += 1
        self.refresh()

    def handle(self, pdu):
        """Answer one request PDU, like a real Modbus server would."""
        fc = pdu[0] if pdu else 0
        try:
            if fc in (1, 2, 3, 4):
                address, count = struct.unpack(">HH", pdu[1:5])
                if address + count > SIZE:
                    return bytes([fc | 0x80, 2])
                if fc in (1, 2):
                    table = self.coils if fc == 1 else self.discrete
                    data = pack_bits(table[address:address + count])
                else:
                    table = self.holding if fc == 3 else self.inputs
                    data = struct.pack(f">{count}H", *table[address:address + count])
                return bytes([fc, len(data)]) + data
            if fc in (5, 6):
                address, value = struct.unpack(">HH", pdu[1:5])
                if address >= SIZE:
                    return bytes([fc | 0x80, 2])
                if fc == 5:
                    if value not in (0xFF00, 0):
                        return bytes([fc | 0x80, 3])
                    self.coils[address] = value == 0xFF00
                else:
                    if value > self.LIMITS.get(address, 0xFFFF):
                        return bytes([fc | 0x80, 3])
                    self.holding[address] = value
                self.refresh()
                return pdu[:5]
            if fc in (15, 16):
                address, count, size = struct.unpack(">HHB", pdu[1:6])
                if address + count > SIZE:
                    return bytes([fc | 0x80, 2])
                if fc == 15:
                    self.coils[address:address + count] = unpack_bits(pdu[6:6 + size], count)
                else:
                    values = struct.unpack(f">{count}H", pdu[6:6 + 2 * count])
                    if any(v > self.LIMITS.get(address + i, 0xFFFF) for i, v in enumerate(values)):
                        return bytes([fc | 0x80, 3])
                    self.holding[address:address + count] = values
                self.refresh()
                return pdu[:5]
        except (struct.error, IndexError):
            return bytes([(fc | 0x80) & 0xFF, 3])
        return bytes([(fc | 0x80) & 0xFF, 1])


# ---- transports: they take a request PDU and give back the answer PDU ------------
class SimTransport:
    def __init__(self, seed):
        self.sim = SimulatedTank(seed)

    def request(self, Error, unit, pdu):
        return self.sim.handle(pdu)

    def close(self):
        pass


class TcpTransport:
    def __init__(self, sock, host, port, timeout):
        self.sock, self.host, self.port, self.timeout = sock, host, port, timeout
        self.where = f"{host}:{port}"
        self.transaction = 0
        self.buffer = b""  # received, but not used yet
        self.late = False  # whether (part of) the answer to a request that timed out may still come

    def receive(self, Error, deadline):
        """Add what arrives next to self.buffer. The deadline holds for a whole request, also when the
        device never stops sending."""
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise socket.timeout
            self.sock.settimeout(remaining)
            part = self.sock.recv(4096)
        except socket.timeout:
            self.late = True
            raise Error(f"The Modbus device at {self.where} did not answer within "
                        f"{plural_seconds(self.timeout)}.") from None
        except OSError:
            raise Error(f"The connection to the Modbus device at {self.where} was lost.") from None
        if not part:
            raise Error(f"The Modbus device at {self.where} closed the connection.")
        self.buffer += part

    def find_answer(self, fc):
        """After a timeout: drop everything before the answer to this request. The device may have sent the
        rest of its late answer, or only a part of it, so answers can start anywhere."""
        start = struct.pack(">HH", self.transaction, 0)
        at = self.buffer.find(start)
        while at >= 0:
            frame = self.buffer[at:at + 8]
            if len(frame) < 8 or (2 <= struct.unpack(">H", frame[4:6])[0] <= 254 and frame[7] & 0x7F == fc):
                break
            at = self.buffer.find(start, at + 1)
        self.buffer = self.buffer[at:] if at >= 0 else self.buffer[-3:]
        return at >= 0 and len(self.buffer) >= 8

    def request(self, Error, unit, pdu):
        self.transaction = (self.transaction + 1) & 0xFFFF
        try:
            self.sock.settimeout(self.timeout)
            self.sock.sendall(mbap_frame(self.transaction, unit, pdu))
        except OSError:
            raise Error(f"The connection to the Modbus device at {self.where} was lost.") from None
        deadline = time.monotonic() + self.timeout
        while self.late and not self.find_answer(pdu[0]):
            self.receive(Error, deadline)
        while True:
            while len(self.buffer) < 7:
                self.receive(Error, deadline)
            transaction, protocol, length, answer_unit = struct.unpack(">HHHB", self.buffer[:7])
            if protocol != 0 or not 2 <= length <= 254:
                self.buffer = b""
                raise Error(f"The device at {self.where} did not answer with Modbus TCP "
                            "(the header of its answer is wrong).")
            while len(self.buffer) < 6 + length:
                self.receive(Error, deadline)
            body, self.buffer = self.buffer[7:6 + length], self.buffer[6 + length:]
            self.late = bool(self.buffer)
            if transaction != self.transaction:
                if 0 < (self.transaction - transaction) & 0xFFFF < 256:
                    continue  # a late answer to an earlier request that timed out: skip it
                raise Error(f"The Modbus device at {self.where} answered with the wrong transaction id "
                            f"({transaction} instead of {self.transaction}), so the answer was ignored.")
            if answer_unit != unit:
                raise Error(f"The Modbus device at {self.where} answered for unit {answer_unit} "
                            f"instead of unit {unit}, so the answer was ignored.")
            return body

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class RtuTransport:
    """Modbus RTU over a serial port. `port` is a pyserial Serial (or anything with read/write)."""
    def __init__(self, port, name, timeout):
        self.port, self.name, self.timeout = port, name, timeout

    def read(self, Error, size, unit, started):
        try:
            data = self.port.read(size)
        except Exception:
            raise Error(f"The connection to the serial port '{self.name}' was lost.") from None
        if len(data) < size:
            if started or data:
                raise Error(f"The Modbus device on {self.name} (unit {unit}) stopped in the middle of its "
                            "answer. Check the wiring, baud rate and parity.")
            raise Error(f"The Modbus device on {self.name} (unit {unit}) did not answer within "
                        f"{plural_seconds(self.timeout)}. Check the unit number, wiring, baud rate and parity.")
        return bytes(data)

    def request(self, Error, unit, pdu):
        try:
            if hasattr(self.port, "reset_input_buffer"):
                self.port.reset_input_buffer()
            self.port.write(rtu_frame(unit, pdu))
        except Exception:
            raise Error(f"The connection to the serial port '{self.name}' was lost.") from None
        if unit == 0:
            return None  # a broadcast: devices do not answer
        head = self.read(Error, 2, unit, False)
        fc = head[1]
        if fc & 0x80:
            rest = self.read(Error, 3, unit, True)
        elif fc in (1, 2, 3, 4):
            size = self.read(Error, 1, unit, True)
            rest = size + self.read(Error, size[0] + 2, unit, True)
        elif fc in (5, 6, 15, 16):
            rest = self.read(Error, 6, unit, True)
        else:
            raise Error(f"The device on {self.name} sent an answer that does not follow the Modbus protocol.")
        frame = head + rest
        if struct.pack("<H", crc16(frame[:-2])) != frame[-2:]:
            raise Error(f"The answer from the device on {self.name} had a bad checksum (CRC), so it was "
                        "ignored. Check the wiring, baud rate and parity.")
        if frame[0] != unit:
            raise Error(f"The answer on {self.name} came from unit {frame[0]} instead of unit {unit}, "
                        "so it was ignored.")
        return frame[1:-2]

    def close(self):
        try:
            self.port.close()
        except Exception:
            pass


def parse_target(text):
    """("sim", None) / ("rtu", port) / ("tcp", (host, port)) / (None, reason)."""
    text = text.strip()
    if text == "sim":
        return "sim", None
    if text.startswith("rtu:"):
        port = text[4:].strip()
        return ("rtu", port) if port else (None, 'write the serial port after "rtu:", like "rtu:COM3"')
    if text.startswith("tcp://"):
        text = text[6:].rstrip("/")
    if not text or "/" in text or " " in text:
        return None, 'use "sim", "host", "host:port", "tcp://host:port" or "rtu:PORT"'
    host, port = text, 502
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


# ---- the module -----------------------------------------------------------------
def build(ctx):
    Error = ctx.Error
    devices = {}  # id -> transport (socket, serial port or simulator)
    next_id = [1]

    def whole(value):
        return isinstance(value, int) and not isinstance(value, bool)

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def as_whole(value):
        """value as an int if it is a whole number (2 or 2.0), else None."""
        if whole(value):
            return value
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            return int(value)
        return None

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
                raise Error(f"modbus.{name}(): something went wrong inside the modbus extension "
                            f"(a Python {type(e).__name__}).") from None
        return member

    # ---- arguments ----
    def device_arg(args, function):
        device = args[0] if args else None
        if not (isinstance(device, dict) and type(device.get("id")) is int
                and device.get("kind") in ("simulated", "tcp", "rtu")):
            raise Error(f"{function}() needs a device from modbus.connect(...) as its first argument.")
        transport = devices.get(device["id"])
        if transport is None or device.get("open") is not True:
            raise Error(f"{function}(): the device is closed. Connect to it again with modbus.connect(...).")
        unit = device.get("unit")
        if not whole(unit) or not 0 <= unit <= 255:
            raise Error(f"{function}(): the device's unit must be a whole number from 0 to 255.")
        return device, transport, unit

    def address_arg(value, function):
        if not whole(value) or not 0 <= value <= 65535:
            raise Error(f"{function}(): the address must be a whole number from 0 to 65535 "
                        "(0 is the first one; modbus.address_of(40001) gives 0).")
        return value

    def count_arg(args, index, function, most):
        if len(args) <= index or args[index] is None:
            return 1
        value = args[index]
        if not whole(value) or not 1 <= value <= most:
            raise Error(f"{function}(): the count must be a whole number from 1 to {most}.")
        return value

    def register_value(value, function):
        value = as_whole(value)
        if value is None or not -32768 <= value <= 65535:
            raise Error(f"{function}(): a register value must be a whole number from -32768 to 65535.")
        return value & 0xFFFF

    def bit_value(value, function):
        if isinstance(value, bool):
            return value
        if whole(value) and value in (0, 1):
            return bool(value)
        raise Error(f"{function}(): a coil value must be true or false (or 1 or 0).")

    def options_arg(args, function):
        options = args[1] if len(args) > 1 and args[1] is not None else {}
        if not isinstance(options, dict):
            raise Error(f'{function}(): the options must be an object, like {{"unit": 1, "timeout": 1}}.')
        for key in options:
            if key not in OPTIONS:
                raise Error(f"{function}(): unknown option '{key}'. Options are: " + ", ".join(OPTIONS) + ".")
        unit = options.get("unit", 1)
        if not whole(unit) or not 0 <= unit <= 255:
            raise Error(f"{function}(): the unit must be a whole number from 0 to 255 (usually 1).")
        timeout = options.get("timeout", 1)
        if not number(timeout) or not 0 < timeout <= 60:
            raise Error(f"{function}(): the timeout must be a number of seconds, more than 0 and at most 60.")
        baud = options.get("baud", 9600)
        if not whole(baud) or not 300 <= baud <= 1_000_000:
            raise Error(f"{function}(): the baud rate must be a whole number, like 9600 or 19200.")
        parity = options.get("parity", "N")
        if not isinstance(parity, str) or parity.upper() not in PARITY:
            raise Error(f'{function}(): the parity must be "N" (none), "E" (even) or "O" (odd).')
        stopbits = options.get("stopbits", 1)
        if stopbits not in (1, 2) or isinstance(stopbits, bool):
            raise Error(f"{function}(): stopbits must be 1 or 2.")
        seed = options.get("seed", 0)
        if not whole(seed):
            raise Error(f"{function}(): the seed must be a whole number.")
        return {"unit": unit, "timeout": timeout, "baud": baud, "parity": PARITY[parity.upper()],
                "stopbits": stopbits, "seed": seed}

    # ---- one request ----
    def transact(transport, unit, pdu, table, address, count):
        """Send a request PDU and check the answer; raises the device's exception as plain English."""
        fc = pdu[0]
        answer = transport.request(Error, unit, pdu)
        if answer is None:
            return None
        if not answer:
            raise Error("The device sent an empty answer.")
        if answer[0] == fc | 0x80:
            if len(answer) != 2:
                raise Error("The device sent an answer that does not follow the Modbus protocol (wrong length).")
            raise Error(exception_message(answer[1], table, address, count, unit))
        if answer[0] != fc:
            raise Error(f"The device answered with function code {answer[0]} to a request with "
                        f"function code {fc}, so the answer was ignored.")
        return answer

    def read(args, fc, function, most):
        if not 2 <= len(args) <= 3:
            raise Error(f"{function}(device, address, count) takes a device, an address and an optional count.")
        device, transport, unit = device_arg(args, function)
        address = address_arg(args[1], function)
        count = count_arg(args, 2, function, most)
        if address + count > 65536:
            raise Error(f"{function}(): the addresses go past 65535.")
        if unit == 0:
            raise Error(f"{function}(): unit 0 is the broadcast address. You can write to it, but not read from it.")
        answer = transact(transport, unit, struct.pack(">BHH", fc, address, count), TABLE_OF[fc], address, count)
        size = (count + 7) // 8 if fc in (1, 2) else 2 * count
        if len(answer) != 2 + size or answer[1] != size:
            raise Error("The device sent an answer that does not follow the Modbus protocol (wrong length).")
        if fc in (1, 2):
            return unpack_bits(answer[2:], count)
        return list(struct.unpack(f">{count}H", answer[2:]))

    def write(transport, unit, pdu, address, count):
        answer = transact(transport, unit, pdu, TABLE_OF[pdu[0]], address, count)
        if answer is not None and answer[:5] != pdu[:5]:
            raise Error("The device's answer did not match the request, so the write may not have worked.")
        return None

    # ---- members ----
    def connect(args):
        if not 1 <= len(args) <= 2:
            raise Error('modbus.connect(target, options) takes a target like "sim", "192.168.0.10" or "rtu:COM3", '
                        "and optional options.")
        target = args[0]
        if not isinstance(target, str):
            raise Error('modbus.connect(): the target must be text, like "sim", "192.168.0.10:502" or "rtu:COM3".')
        kind, where = parse_target(target)
        if kind is None:
            raise Error(f"modbus.connect(): '{target}' is not a Modbus address: {where}.")
        options = options_arg(args, "modbus.connect")
        if kind != "sim" and ctx.safe_mode:
            raise Error("modbus.connect(): real Modbus devices are turned off in the web playground (safe mode). "
                        'Use modbus.connect("sim") for the simulated device.')
        device = {"id": next_id[0], "kind": None, "target": None, "unit": options["unit"]}
        if kind == "sim":
            transport = SimTransport(options["seed"])
            device.update(kind="simulated", target="sim")
        elif kind == "tcp":
            host, port = where
            label = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            try:
                sock = socket.create_connection((host, port), timeout=options["timeout"])
                sock.settimeout(options["timeout"])
            except socket.gaierror:
                raise Error(f"Could not find the Modbus device '{host}'. Check the address.") from None
            except ConnectionRefusedError:
                raise Error(f"Could not connect to the Modbus device at {label}: the connection was refused. "
                            "Check that the device is on and that the port is right (Modbus TCP uses 502).") from None
            except socket.timeout:
                raise Error(f"Could not connect to the Modbus device at {label}: no answer within "
                            f"{plural_seconds(options['timeout'])}.") from None
            except (OSError, OverflowError, ValueError):
                raise Error(f"Could not connect to the Modbus device at {label} (a network error).") from None
            transport = TcpTransport(sock, host, port, options["timeout"])
            device.update(kind="tcp", target=f"tcp://{label}", host=host, port=port, timeout=options["timeout"])
        else:
            try:
                import serial  # pyserial, only needed for a real RTU port
            except ImportError:
                raise Error(PYSERIAL_MESSAGE) from None
            try:
                port = serial.Serial(port=where, baudrate=options["baud"], bytesize=8, parity=options["parity"],
                                     stopbits=options["stopbits"], timeout=options["timeout"])
            except Exception:
                raise Error(f"Could not open the serial port '{where}'. Check the port name, and that no other "
                            "program is using it.") from None
            transport = RtuTransport(port, where, options["timeout"])
            device.update(kind="rtu", target=f"rtu:{where}", port=where, baud=options["baud"],
                          parity=options["parity"], timeout=options["timeout"])
        device["open"] = True
        devices[next_id[0]] = transport
        next_id[0] += 1
        return device

    def close(args):
        if len(args) != 1:
            raise Error("modbus.close(device) takes one device.")
        device = args[0]
        if not (isinstance(device, dict) and type(device.get("id")) is int):
            raise Error("modbus.close() needs a device from modbus.connect(...) as its first argument.")
        transport = devices.pop(device["id"], None)
        if transport is not None:
            transport.close()
        device["open"] = False  # closing twice does nothing
        return None

    def read_registers(args):
        return read(args, 3, "modbus.read_registers", 125)

    def read_inputs(args):
        return read(args, 4, "modbus.read_inputs", 125)

    def read_coils(args):
        return read(args, 1, "modbus.read_coils", 2000)

    def read_discrete(args):
        return read(args, 2, "modbus.read_discrete", 2000)

    def write_register(args):
        function = "modbus.write_register"
        if len(args) != 3:
            raise Error(f"{function}(device, address, value) takes a device, an address and a value.")
        device, transport, unit = device_arg(args, function)
        address = address_arg(args[1], function)
        value = register_value(args[2], function)
        return write(transport, unit, struct.pack(">BHH", 6, address, value), address, 1)

    def write_registers(args):
        function = "modbus.write_registers"
        if len(args) != 3:
            raise Error(f"{function}(device, address, values) takes a device, an address and an array of values.")
        device, transport, unit = device_arg(args, function)
        address = address_arg(args[1], function)
        values = args[2]
        if not isinstance(values, list) or not 1 <= len(values) <= 123:
            raise Error(f"{function}(): the values must be an array of 1 to 123 numbers.")
        values = [register_value(v, function) for v in values]
        if address + len(values) > 65536:
            raise Error(f"{function}(): the addresses go past 65535.")
        pdu = struct.pack(f">BHHB{len(values)}H", 16, address, len(values), 2 * len(values), *values)
        return write(transport, unit, pdu, address, len(values))

    def write_coil(args):
        function = "modbus.write_coil"
        if len(args) != 3:
            raise Error(f"{function}(device, address, on) takes a device, an address and true or false.")
        device, transport, unit = device_arg(args, function)
        address = address_arg(args[1], function)
        on = bit_value(args[2], function)
        return write(transport, unit, struct.pack(">BHH", 5, address, 0xFF00 if on else 0), address, 1)

    def write_coils(args):
        function = "modbus.write_coils"
        if len(args) != 3:
            raise Error(f"{function}(device, address, values) takes a device, an address and an array of true/false.")
        device, transport, unit = device_arg(args, function)
        address = address_arg(args[1], function)
        values = args[2]
        if not isinstance(values, list) or not 1 <= len(values) <= 1968:
            raise Error(f"{function}(): the values must be an array of 1 to 1968 true/false values.")
        values = [bit_value(v, function) for v in values]
        if address + len(values) > 65536:
            raise Error(f"{function}(): the addresses go past 65535.")
        data = pack_bits(values)
        pdu = struct.pack(">BHHB", 15, address, len(values), len(data)) + data
        return write(transport, unit, pdu, address, len(values))

    def step(args):
        function = "modbus.step"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(device, seconds) takes the simulated device and an optional number of seconds.")
        device, transport, unit = device_arg(args, function)
        if not isinstance(transport, SimTransport):
            raise Error(f'{function}() only works on the simulated device from modbus.connect("sim"). '
                        "A real device runs by itself.")
        seconds = args[1] if len(args) == 2 and args[1] is not None else 1
        if not whole(seconds) or not 0 <= seconds <= 100_000:
            raise Error(f"{function}(): the seconds must be a whole number from 0 to 100000.")
        for _ in range(seconds):
            transport.sim.step()
        return transport.sim.time

    def word_order(args, index, function):
        if len(args) <= index or args[index] is None:
            return "big"
        order = args[index]
        text = order.lower() if isinstance(order, str) else None
        if text in ("big", "abcd"):
            return "big"
        if text in ("little", "swapped", "cdab"):
            return "little"
        raise Error(f'{function}(): the word order must be "big" (high word first, the usual one) '
                    'or "little" (low word first).')

    def to_float(args):
        function = "modbus.to_float"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(registers, order) takes an array of two registers and an optional word order.")
        regs = args[0]
        if not isinstance(regs, list) or len(regs) != 2:
            raise Error(f"{function}(): it needs an array of exactly two register values.")
        hi, lo = [register_value(v, function) for v in regs]
        if word_order(args, 1, function) == "little":
            hi, lo = lo, hi
        value = struct.unpack(">f", struct.pack(">HH", hi, lo))[0]
        return float(f"{value:.7g}") if math.isfinite(value) else value

    def from_float(args):
        function = "modbus.from_float"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(x, order) takes a number and an optional word order.")
        x = args[0]
        if not number(x):
            raise Error(f"{function}(): it needs a number.")
        try:
            hi, lo = struct.unpack(">HH", struct.pack(">f", x))
        except (OverflowError, struct.error):
            raise Error(f"{function}(): the number is too big for a 32-bit float.") from None
        return [lo, hi] if word_order(args, 1, function) == "little" else [hi, lo]

    def to_signed(args):
        function = "modbus.to_signed"
        if len(args) != 1:
            raise Error(f"{function}(value) takes one register value (or an array of them).")

        def convert(value):
            if not whole(value) or not 0 <= value <= 65535:
                raise Error(f"{function}(): a register value must be a whole number from 0 to 65535.")
            return value - 65536 if value >= 32768 else value
        value = args[0]
        return [convert(v) for v in value] if isinstance(value, list) else convert(value)

    def address_of(args):
        function = "modbus.address_of"
        if len(args) != 1:
            raise Error(f"{function}(number) takes one register number, like 40001.")
        n = args[0]
        if whole(n):
            for low, high in ((1, 9999), (10001, 19999), (30001, 39999), (40001, 49999),
                              (100001, 165536), (300001, 365536), (400001, 465536)):
                if low <= n <= high:
                    return n - low
        raise Error(f"{function}(): {n} is not a register number. Use 1-9999 (coils), 10001-19999 (discrete inputs), "
                    "30001-39999 (input registers) or 40001-49999 (holding registers).")

    members = {
        "connect": connect,
        "close": close,                     # also modbus.disconnect
        "read_registers": read_registers,   # also modbus.read_holding
        "read_inputs": read_inputs,         # also modbus.read_input_registers
        "read_coils": read_coils,
        "read_discrete": read_discrete,     # also modbus.read_discrete_inputs
        "write_register": write_register,   # also modbus.write_holding
        "write_registers": write_registers,
        "write_coil": write_coil,
        "write_coils": write_coils,
        "step": step,
        "to_float": to_float,
        "from_float": from_float,
        "to_signed": to_signed,
        "address_of": address_of,           # also modbus.address
    }
    return {name: guarded(name, function) for name, function in members.items()}
