# extension.py - the `plc` extension: a Siemens S7 client (S7comm), and a simulated S7 PLC.
#
#   import "plc"
#   mem cpu = plc.connect("sim")                                   # the simulated PLC (no hardware)
#   mem cpu = plc.connect("192.168.0.1", {"rack": 0, "slot": 1})   # a real S7-1200/1500 (PUT/GET on)
#   show(plc.read(cpu, "DB1.DBD12", "real"))
#   plc.write(cpu, "M0.0", true)
#
# The protocol is written here with the Python standard library only (socket, struct):
#   - ISO-on-TCP (RFC 1006), port 102: every packet is a 4-byte TPKT header (version 3, 0, length)
#     around a COTP packet. The connection starts with a COTP Connection Request (CR) that names the
#     PLC's TSAP (rack and slot) and the PLC's Connection Confirm (CC); after that, S7 PDUs travel in
#     COTP Data packets (DT).
#   - S7comm: a 10-byte job header (0x32, ROSCTR 1, PDU reference, parameter and data lengths) or a
#     12-byte answer header (ROSCTR 2 or 3, plus error class and error code), then the parameters and data.
#     Used here: Setup Communication (0xF0, agrees on the PDU size), Read Var (0x04) and Write Var (0x05)
#     with S7ANY item addresses (area, DB number, bit address). Bits are read and written as single bits
#     (transport size BIT); everything else as bytes. Bigger reads and writes are split to fit the PDU size,
#     and several tags are read or written with one request (up to 20 items) when they fit.
#   - Not supported: S7 "userdata" functions (block lists, CPU state, SZL), timers and counters, PLC
#     passwords, the S7-1200/1500 secure protocol (S7comm-plus): those CPUs are reached with PUT/GET and
#     non-optimized data blocks, like other S7comm tools do.
# The simulated PLC answers the same S7 PDUs in this process, so it exercises the same code.
#
# A device is a plain BranLang object (a dict) with readable fields: id, kind, target, rack, slot,
# pdu_size, open. Its socket stays on the Python side, in a registry keyed by the id.
import math
import re
import socket
import struct
import time

from branlang import stdlib
from branlang.common import BranError

DEFAULT_PORT = 102
PDU_REQUEST = 480        # the PDU size asked for in Setup Communication (the PLC may give less)
MAX_ITEMS = 20           # the most items one Read Var / Write Var request may carry
MAX_FRAGMENTS = 64       # the most COTP Data packets one answer may come in
MAX_STALE = 16           # the most late answers to earlier requests skipped while waiting for one answer
WRITE_MARGIN = 35        # bytes of a PDU kept free in raw writes, like snap7
RECONNECT = " The connection was closed; connect again with plc.connect(...)."
LOCAL_TSAP = 0x0100      # a PG connection, like other S7comm clients

# S7 areas
AREA_I, AREA_Q, AREA_M, AREA_DB = 0x81, 0x82, 0x83, 0x84
AREA_LETTER = {AREA_I: "I", AREA_Q: "Q", AREA_M: "M"}

# transport sizes in a request item, and in an answer's data item
TS_BIT, TS_BYTE = 0x01, 0x02
DTS_BIT, DTS_BYTE = 0x03, 0x04

# value types: name -> (bytes, struct format); bool is a single bit
TYPES = {"bool": (0, None), "byte": (1, ">B"), "word": (2, ">H"), "int": (2, ">h"),
         "dword": (4, ">I"), "dint": (4, ">i"), "real": (4, ">f")}
TYPE_NAMES = '"bool", "byte", "int", "word", "dint", "dword" or "real"'
RANGES = {"byte": (0, 255), "word": (0, 65535), "int": (-32768, 32767),
          "dword": (0, 4294967295), "dint": (-2147483648, 2147483647)}
EXAMPLE_FOR_SIZE = {0: '"DB1.DBX0.0" or "M0.0"', 1: '"DB1.DBB0" or "MB0"',
                    2: '"DB1.DBW0" or "MW0"', 4: '"DB1.DBD0" or "MD0"'}
TYPES_FOR_SIZE = {2: '"int" or "word"', 4: '"real", "dint" or "dword"'}

OPTIONS = ("rack", "slot", "timeout", "put_get")
PUT_GET_HINT = ("In TIA Portal, open the CPU's properties, go to Protection & Security > Connection mechanisms, "
                "tick 'Permit access with PUT/GET communication from remote partner', and download to the PLC.")

ADDRESS_HELP = ('Use the Siemens style, like "DB1.DBX0.0", "DB1.DBW2", "DB1.DBD4", "M0.1", "MW10", '
                '"I0.0" or "Q0.3".')
DB_ADDRESS = re.compile(r"DB(\d+)\.DB([XBWD])(\d+)(?:\.(\d+))?")
IO_ADDRESS = re.compile(r"([IQM])([XBWD]?)(\d+)(?:\.(\d+))?")
SIZE_OF = {"X": 0, "B": 1, "W": 2, "D": 4, "": 0}

ERROR_CLASSES = {0x81: "application relationship", 0x82: "object definition", 0x83: "no resources available",
                 0x84: "error on service processing", 0x85: "error on supplies", 0x87: "access error"}


# ---- protocol helpers (pure functions, also used by tests/check_plc.py) -----------------
def tpkt(payload):
    """A TPKT packet (RFC 1006): version 3, reserved 0, total length, then the payload."""
    return struct.pack(">BBH", 3, 0, len(payload) + 4) + payload


def remote_tsap(rack, slot):
    """The PLC's TSAP for a PG connection: 0x01, then rack * 32 + slot."""
    return 0x0100 | (rack << 5) | slot


def cotp_connect_request(rack, slot):
    """TPKT + COTP Connection Request: TPDU size 1024, calling TSAP 0x0100, called TSAP for rack/slot."""
    params = (bytes([0xC0, 1, 0x0A]) + bytes([0xC1, 2]) + struct.pack(">H", LOCAL_TSAP)
              + bytes([0xC2, 2]) + struct.pack(">H", remote_tsap(rack, slot)))
    body = bytes([0xE0]) + struct.pack(">HHB", 0, 1, 0) + params
    return tpkt(bytes([len(body)]) + body)


def cotp_data(pdu):
    """TPKT + COTP Data (last data unit) around an S7 PDU."""
    return tpkt(bytes([2, 0xF0, 0x80]) + pdu)


def s7_job(ref, params, data=b""):
    """An S7 job: protocol id 0x32, ROSCTR 1, redundancy 0, PDU reference, lengths, then params and data."""
    return struct.pack(">BBHHHH", 0x32, 1, 0, ref, len(params), len(data)) + params + data


def s7_answer(ref, params=b"", data=b"", error_class=0, error_code=0):
    """An S7 answer (ROSCTR 3, Ack-Data): the job header plus error class and code."""
    rosctr = 3 if params or data or not (error_class or error_code) else 2
    return (struct.pack(">BBHHHHBB", 0x32, rosctr, 0, ref, len(params), len(data), error_class, error_code)
            + params + data)


def setup_params(pdu_size):
    """Setup Communication: function 0xF0, 1 job at a time each way, the PDU size wanted."""
    return struct.pack(">BBHHH", 0xF0, 0, 1, 1, pdu_size)


def item_spec(area, db, start, bit, count):
    """One S7ANY item: a single bit (bit is 0-7) or count bytes (bit is None) from start."""
    transport = TS_BYTE if bit is None else TS_BIT
    position = start * 8 + (bit or 0)
    return (struct.pack(">BBBBHHB", 0x12, 0x0A, 0x10, transport, 1 if bit is not None else count, db, area)
            + position.to_bytes(3, "big"))


def encode_value(type_name, value):
    """The big-endian bytes of a value (bool: one byte, 1 or 0)."""
    if type_name == "bool":
        return b"\x01" if value else b"\x00"
    return struct.pack(TYPES[type_name][1], value)


def decode_value(type_name, data):
    if type_name == "bool":
        return bool(data[0] & 1)
    value = struct.unpack(TYPES[type_name][1], data)[0]
    if type_name == "real":
        return float(f"{value:.7g}") if math.isfinite(value) else value
    return value


def plural_seconds(value):
    return f"{value:g} second" + ("" if value == 1 else "s")


class Address:
    """A parsed S7 address: area, DB number (0 outside DBs), start byte, bit (or None), size in bytes (0 = bit)."""
    def __init__(self, area, db, start, bit, size, span=1):
        self.area, self.db, self.start, self.bit, self.size = area, db, start, bit, size
        self.span = span  # bytes from start, for a run of raw bytes (then size is 1)

    def spelled(self, start):
        letter = "X" if self.bit is not None else {1: "B", 2: "W", 4: "D"}[self.size]
        if self.area == AREA_DB:
            text = f"DB{self.db}.DB{letter}{start}"
        else:
            text = AREA_LETTER[self.area] + ("" if letter == "X" else letter) + str(start)
        return text + (f".{self.bit}" if self.bit is not None else "")

    @property
    def text(self):
        if self.span > 1:
            return f"{self.spelled(self.start)} to {self.spelled(self.start + self.span - 1)}"
        return self.spelled(self.start)

    def where(self):
        """The memory the address is in, for error messages."""
        if self.area == AREA_DB:
            return f"data block DB{self.db}"
        return {AREA_I: "the inputs (I)", AREA_Q: "the outputs (Q)", AREA_M: "the merkers (M)"}[self.area]


def parse_address(text):
    """An Address, or a reason (text) why `text` is not one. Accepts lower case and a leading %."""
    if not isinstance(text, str):
        return "the address must be text, like \"DB1.DBD4\""
    clean = text.strip().upper()
    if clean.startswith("%"):
        clean = clean[1:]
    match = DB_ADDRESS.fullmatch(clean)
    if match:
        db, letter, start, bit = match.groups()
        area, db = AREA_DB, int(db)
        if not 1 <= db <= 65535:
            return "the data block number must be from 1 to 65535"
    else:
        match = IO_ADDRESS.fullmatch(clean)
        if not match:
            return None
        letter_area, letter, start, bit = match.groups()
        area, db = {"I": AREA_I, "Q": AREA_Q, "M": AREA_M}[letter_area], 0
    size = SIZE_OF[letter]
    start = int(start)
    if start > 65535:
        return "the byte number must be from 0 to 65535"
    if size == 0:
        if bit is None:
            return f"a bit address needs the bit number after a dot, like \"{clean}.0\""
        if int(bit) > 7:
            return "the bit number after the dot must be from 0 to 7"
        return Address(area, db, start, int(bit), 0)
    if bit is not None:
        return "only bit addresses (like \"M0.1\" or \"DB1.DBX0.1\") have a dot and a bit number"
    return Address(area, db, start, None, size)


def item_error_message(code, address):
    """Plain English for an S7 item return code."""
    text = address.text
    if code == 0x05:
        message = f"The PLC answered 'address out of range' for {text}: it is past the end of {address.where()}."
        if address.area == AREA_DB:
            message += (" On an S7-1200/1500 this also happens when the data block uses optimized block access: "
                        "switch that off in the block's properties.")
        return message
    if code == 0x0A:
        if address.area == AREA_DB:
            return f"The PLC answered 'object does not exist' for {text}: there is no data block DB{address.db} in the PLC."
        return f"The PLC answered 'object does not exist' for {text}."
    if code == 0x03:
        return (f"The PLC answered 'access not allowed' for {text}. On an S7-1200/1500, PUT/GET access must be "
                "enabled and the data block must not use optimized block access. " + PUT_GET_HINT)
    if code == 0x01:
        return f"The PLC answered 'hardware fault' for {text}."
    if code == 0x06:
        return f"The PLC answered 'data type not supported' for {text}."
    if code == 0x07:
        return f"The PLC answered 'data type inconsistent' for {text} (the size of the data does not fit)."
    return f"The PLC answered with S7 error code {code} (0x{code:02X}) for {text}."


def header_error_message(error_class, error_code):
    """Plain English for an S7 answer header with an error class and code."""
    if (error_class, error_code) == (0x81, 0x04):
        return "The PLC refused the request: PUT/GET access is not enabled on the PLC. " + PUT_GET_HINT
    if (error_class, error_code) == (0x85, 0x00):
        return "The PLC refused the request: it is too big for the PLC's PDU size."
    name = ERROR_CLASSES.get(error_class, "unknown error class")
    return f"The PLC refused the request with S7 error 0x{error_class:02X}{error_code:02X} ({name})."


# ---- the simulated PLC -------------------------------------------------------------------
class SimulatedPlc:
    """A simulated S7-1200 controlling a water tank, scanned every 0.1 s. Memory map (also in the README):

      I0.0  low level switch (level at or below 10 %)    Q0.0  inlet valve
      I0.1  high level switch (level at or above 90 %)   Q0.1  outlet pump
      IW64  level, analog 0-27648 for 0-100 %            Q0.2  heater
      IW66  temperature, analog 0-27648 for 0-100 C      Q0.3  alarm lamp
      M0.0  automatic level control   M0.1 drain (outlet pump on)   M0.2 heating on   M0.3 inlet valve (manual)
      DB1   DBD0 high level setpoint % (80.0), DBD4 low level setpoint % (60.0), DBD8 temperature setpoint C (40.0),
            DBD12 level %, DBD16 temperature C, DBD20 volume L, DBW24 inlet valve starts (int),
            DBD28 scan cycles (dint, tenths of a second), DBX32.0 high level alarm, DBX32.1 low level alarm
      DB2   64 bytes of free memory
    The tank holds 1000 L; the inlet gives 20 L/s, the outlet pump takes 12 L/s, the heater adds 0.2 C/s.
    Everything is whole numbers inside (dL and 0.001 C), so runs repeat exactly.
    """
    CAPACITY = 10000   # dL
    SIZES = {AREA_I: 128, AREA_Q: 128, AREA_M: 256}

    def __init__(self, put_get=True):
        self.put_get = put_get
        self.areas = {area: bytearray(size) for area, size in self.SIZES.items()}
        self.dbs = {1: bytearray(40), 2: bytearray(64)}
        self.cycles = 0
        self.volume = 4000          # dL: 400 L, 40 %
        self.temperature = 15000    # 0.001 C
        self.heating = False
        self.inlet_was_open = False
        db1 = self.dbs[1]
        db1[0:12] = struct.pack(">fff", 80.0, 60.0, 40.0)
        self.input_scan()
        self.program()

    # -- memory helpers --
    def bit(self, block, byte, bit):
        return bool(block[byte] >> bit & 1)

    def set_bit(self, block, byte, bit, on):
        block[byte] = (block[byte] | 1 << bit) if on else (block[byte] & ~(1 << bit) & 0xFF)

    # -- the plant and the scan cycle --
    def level(self):
        return self.volume / 100

    def input_scan(self):
        inputs = self.areas[AREA_I]
        self.set_bit(inputs, 0, 0, self.volume <= 1000)
        self.set_bit(inputs, 0, 1, self.volume >= 9000)
        inputs[64:66] = struct.pack(">h", self.volume * 27648 // self.CAPACITY)
        inputs[66:68] = struct.pack(">h", min(27648, self.temperature * 27648 // 100000))

    def program(self):
        inputs, outputs, merkers, db1 = self.areas[AREA_I], self.areas[AREA_Q], self.areas[AREA_M], self.dbs[1]
        high_sp, low_sp, temp_sp = struct.unpack(">fff", bytes(db1[0:12]))
        level, temperature = self.level(), self.temperature / 1000
        low_switch, high_switch = self.bit(inputs, 0, 0), self.bit(inputs, 0, 1)
        inlet = self.bit(outputs, 0, 0)
        if self.bit(merkers, 0, 0):           # automatic: fill below the low setpoint, stop at the high one
            if level >= high_sp:
                inlet = False
            elif level <= low_sp:
                inlet = True
        else:
            inlet = self.bit(merkers, 0, 3)   # manual: the HMI bit opens the valve
        if high_switch:
            inlet = False                     # the high level switch always closes the inlet
        pump = self.bit(merkers, 0, 1) and not low_switch
        if not self.bit(merkers, 0, 2) or low_switch:
            self.heating = False
        elif temperature < temp_sp - 0.5:
            self.heating = True
        elif temperature >= temp_sp:
            self.heating = False
        if inlet and not self.inlet_was_open:
            starts = struct.unpack(">h", bytes(db1[24:26]))[0]
            db1[24:26] = struct.pack(">h", starts + 1 if starts < 32767 else -32768)
        self.inlet_was_open = inlet
        for bit, on in enumerate((inlet, pump, self.heating, high_switch or low_switch)):
            self.set_bit(outputs, 0, bit, on)
        db1[12:24] = struct.pack(">fff", level, temperature, self.volume / 10)
        db1[28:32] = struct.pack(">i", self.cycles & 0x7FFFFFFF)
        self.set_bit(db1, 32, 0, high_switch)
        self.set_bit(db1, 32, 1, low_switch)

    def scan(self):
        """One 0.1 s cycle: the plant runs with the outputs, then inputs are read and the program runs."""
        outputs = self.areas[AREA_Q]
        if self.bit(outputs, 0, 0):
            self.volume += 20
        if self.bit(outputs, 0, 1):
            self.volume -= 12
        self.volume = max(0, min(self.CAPACITY, self.volume))
        if self.bit(outputs, 0, 2):
            self.temperature += 20
        self.temperature -= (self.temperature - 15000) // 2000
        self.cycles += 1
        self.input_scan()
        self.program()

    # -- the S7 server side --
    def block(self, area, db):
        if area == AREA_DB:
            return self.dbs.get(db)
        return self.areas.get(area)

    def handle(self, pdu):
        """Answer one S7 job PDU, like a PLC would."""
        if len(pdu) < 10 or pdu[0] != 0x32 or pdu[1] != 1:
            return s7_answer(0, error_class=0x84, error_code=0x01)
        ref, plen, dlen = struct.unpack(">HHH", pdu[4:10])
        params, data = pdu[10:10 + plen], pdu[10 + plen:10 + plen + dlen]
        function = params[0] if params else 0
        if function == 0xF0:
            asked = struct.unpack(">H", params[6:8])[0] if len(params) >= 8 else PDU_REQUEST
            return s7_answer(ref, setup_params(min(asked, PDU_REQUEST)))
        if function not in (0x04, 0x05):
            return s7_answer(ref, error_class=0x81, error_code=0x04)
        if not self.put_get:
            return s7_answer(ref, error_class=0x81, error_code=0x04)
        count = params[1] if len(params) > 1 else 0
        items = []
        for i in range(count):
            spec = params[2 + 12 * i:14 + 12 * i]
            if len(spec) != 12 or spec[0] != 0x12:
                return s7_answer(ref, error_class=0x84, error_code=0x01)
            transport, length, db, area = struct.unpack(">BHHB", spec[3:9])
            position = int.from_bytes(spec[9:12], "big")
            items.append((transport, length, db, area, position))
        if function == 0x04:
            out = bytearray()
            for i, (transport, length, db, area, position) in enumerate(items):
                code, value, dts = self.read_item(transport, length, db, area, position)
                if code != 0xFF:
                    out += bytes([code, 0, 0, 0])
                    continue
                size = len(value) if dts == DTS_BYTE else 1
                out += struct.pack(">BBH", 0xFF, dts, size * 8 if dts == DTS_BYTE else 1) + value
                if len(value) % 2 and i < len(items) - 1:
                    out += b"\x00"
            return s7_answer(ref, bytes([0x04, count]), bytes(out))
        codes, pos = bytearray(), 0
        for transport, length, db, area, position in items:
            if pos + 4 > len(data):
                codes.append(0x07)
                continue
            dts, bits = struct.unpack(">xBH", data[pos:pos + 4])
            size = bits if dts not in (DTS_BIT, DTS_BYTE, 0x05) else (bits + 7) // 8
            value = data[pos + 4:pos + 4 + size]
            pos += 4 + size + (size % 2)
            codes.append(self.write_item(transport, length, db, area, position, dts, value))
        return s7_answer(ref, bytes([0x05, count]), bytes(codes))

    def read_item(self, transport, length, db, area, position):
        block = self.block(area, db)
        if block is None:
            return 0x0A, None, 0
        start, bit = position >> 3, position & 7
        if transport == TS_BIT:
            if start >= len(block):
                return 0x05, None, 0
            return 0xFF, bytes([block[start] >> bit & 1]), DTS_BIT
        if transport != TS_BYTE:
            return 0x06, None, 0
        if bit or start + length > len(block):
            return 0x05, None, 0
        return 0xFF, bytes(block[start:start + length]), DTS_BYTE

    def write_item(self, transport, length, db, area, position, dts, value):
        block = self.block(area, db)
        if block is None:
            return 0x0A
        start, bit = position >> 3, position & 7
        if transport == TS_BIT:
            if dts != DTS_BIT or len(value) != 1:
                return 0x07
            if start >= len(block):
                return 0x05
            self.set_bit(block, start, bit, value[0] & 1)
            return 0xFF
        if transport != TS_BYTE:
            return 0x06
        if dts != DTS_BYTE or len(value) != length:
            return 0x07
        if bit or start + length > len(block):
            return 0x05
        block[start:start + length] = value
        return 0xFF


# ---- transports: they take an S7 job PDU and give back the answer PDU ----------------------
class SimTransport:
    def __init__(self, put_get):
        self.sim = SimulatedPlc(put_get)

    def request(self, Error, pdu, ref):
        return self.sim.handle(pdu)

    def close(self):
        pass


class TcpTransport:
    """S7 PDUs over ISO-on-TCP. Every request has one deadline (now + timeout) for its whole answer, so a
    device that answers slowly, a byte at a time or with endless fragments or old answers cannot hang the
    program; the wait also ends when the person presses Stop in the web IDE."""
    POLL = 0.2  # seconds between checks of the Stop button while waiting

    def __init__(self, sock, label, timeout):
        self.sock, self.where, self.timeout = sock, label, timeout
        self.refused = None  # while connecting: the message for a PLC that closes the connection

    def deadline(self):
        return time.monotonic() + self.timeout

    def timed_out(self, Error):
        return Error(f"The PLC at {self.where} did not answer within {plural_seconds(self.timeout)}.")

    def receive(self, Error, size, deadline):
        data = b""
        while len(data) < size:
            if stdlib.stop_requested():
                raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise self.timed_out(Error)
            try:
                self.sock.settimeout(min(remaining, self.POLL))
                part = self.sock.recv(size - len(data))
            except socket.timeout:
                continue
            except OSError:
                raise Error(self.refused or f"The connection to the PLC at {self.where} was lost.") from None
            if not part:
                raise Error(self.refused or f"The PLC at {self.where} closed the connection.")
            data += part
        return data

    def not_s7(self, Error):
        return Error(f"The device at {self.where} did not answer with S7 over ISO-on-TCP. "
                     "Is it a Siemens S7 PLC, and is the port right (102)?")

    def receive_packet(self, Error, deadline):
        """One TPKT packet's COTP part."""
        version, _, length = struct.unpack(">BBH", self.receive(Error, 4, deadline))
        if version != 3 or length < 7:
            raise self.not_s7(Error)
        cotp = self.receive(Error, length - 4, deadline)
        if cotp[0] + 1 > len(cotp):
            raise self.not_s7(Error)
        return cotp

    def receive_pdu(self, Error, deadline):
        """One S7 PDU, joined from COTP Data packets until the last one (at most MAX_FRAGMENTS)."""
        pdu = b""
        for _ in range(MAX_FRAGMENTS):
            cotp = self.receive_packet(Error, deadline)
            if cotp[1] != 0xF0 or cotp[0] < 2:
                raise self.not_s7(Error)
            pdu += cotp[cotp[0] + 1:]
            if cotp[2] & 0x80:
                return pdu
            if len(pdu) > 65536:
                break
        raise Error(f"The PLC at {self.where} sent an answer in too many pieces, so it was ignored.")

    def send(self, Error, packet):
        try:
            self.sock.settimeout(self.timeout)
            self.sock.sendall(packet)
        except socket.timeout:
            raise self.timed_out(Error) from None
        except OSError:
            raise Error(f"The connection to the PLC at {self.where} was lost.") from None

    def request(self, Error, pdu, ref):
        deadline = self.deadline()
        self.send(Error, cotp_data(pdu))
        for _ in range(MAX_STALE + 1):
            answer = self.receive_pdu(Error, deadline)
            if len(answer) >= 6 and answer[0] == 0x32:
                answer_ref = struct.unpack(">H", answer[4:6])[0]
                if answer_ref != ref and 0 < (ref - answer_ref) & 0xFFFF < 256:
                    continue  # a late answer to an earlier request that timed out: skip it
            return answer
        raise Error(f"The PLC at {self.where} kept sending answers to earlier requests, so they were ignored.")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def parse_target(text):
    """("sim", None) / ("tcp", (host, port)) / (None, reason)."""
    text = text.strip()
    if text == "sim":
        return "sim", None
    if text.lower().startswith("s7://"):
        text = text[5:].rstrip("/")
    if not text or "/" in text or " " in text:
        return None, 'use "sim", an IP address like "192.168.0.1", "host" or "host:port"'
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


# ---- the module ----------------------------------------------------------------------
def build(ctx):
    Error = ctx.Error
    devices = {}  # id -> connection state
    next_id = [1]

    class Connection:
        def __init__(self, transport, pdu_size):
            self.transport, self.pdu_size, self.ref = transport, pdu_size, 0
            self.device = None  # the BranLang device object, once connected

        def fail(self, message):
            """The connection is out of step (no answer, or a broken one): close it, so a late answer can
            never be taken for the answer to a later request, and say so."""
            self.transport.close()
            if self.device is not None:
                devices.pop(self.device["id"], None)
                self.device["open"] = False
                message += RECONNECT
            return Error(message)

        def job(self, params, data=b""):
            """Send one job; gives the answer's (params, data), or raises the PLC's error in plain English."""
            self.ref = self.ref % 65535 + 1
            try:
                answer = self.transport.request(Error, s7_job(self.ref, params, data), self.ref)
            except Error as e:
                raise self.fail(str(e)) from None
            if len(answer) < 12 or answer[0] != 0x32 or answer[1] not in (2, 3):
                raise self.fail("The PLC sent an answer that does not follow the S7 protocol.")
            _, _, _, ref, plen, dlen, error_class, error_code = struct.unpack(">BBHHHHBB", answer[:12])
            if ref != self.ref:
                raise self.fail(f"The PLC answered with the wrong PDU reference ({ref} instead of {self.ref}), "
                                "so the answer was ignored.")
            if len(answer) != 12 + plen + dlen:
                raise self.fail("The PLC sent an answer that does not follow the S7 protocol (wrong length).")
            if error_class or error_code:
                raise Error(header_error_message(error_class, error_code))
            answer_params = answer[12:12 + plen]
            if not answer_params or answer_params[0] != params[0]:
                raise self.fail("The PLC answered a different S7 function than the one asked for, "
                                "so the answer was ignored.")
            return answer_params, answer[12 + plen:]

    def whole(value):
        return isinstance(value, int) and not isinstance(value, bool)

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def as_whole(value):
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
                raise Error(f"plc.{name}(): something went wrong inside the plc extension "
                            f"(a Python {type(e).__name__}).") from None
        return member

    # ---- arguments ----
    def device_arg(args, function):
        device = args[0] if args else None
        if not (isinstance(device, dict) and type(device.get("id")) is int
                and device.get("kind") in ("simulated", "s7")):
            raise Error(f"{function}() needs a device from plc.connect(...) as its first argument.")
        conn = devices.get(device["id"])
        if conn is None or device.get("open") is not True:
            raise Error(f"{function}(): the device is closed. Connect to it again with plc.connect(...).")
        return conn

    def address_arg(value, function):
        result = parse_address(value)
        if isinstance(result, Address):
            return result
        if result is None:
            raise Error(f"{function}(): '{value}' is not an S7 address. {ADDRESS_HELP}")
        if isinstance(value, str):
            raise Error(f"{function}(): '{value}' is not an S7 address: {result}.")
        raise Error(f"{function}(): {result}.")

    def type_arg(value, address, function):
        """The type name for an address: given, or bool/byte for bit and byte addresses."""
        if value is None:
            if address.size == 0:
                return "bool"
            if address.size == 1:
                return "byte"
            raise Error(f"{function}(): say what {address.text} holds by adding its type: "
                        f"{TYPES_FOR_SIZE[address.size]}.")
        name = value.lower() if isinstance(value, str) else None
        if name == "float":
            name = "real"
        if name not in TYPES:
            shown = f"'{value}'" if isinstance(value, str) else "that"
            raise Error(f"{function}(): {shown} is not a type. Types are {TYPE_NAMES}.")
        size = TYPES[name][0]
        if size != address.size:
            if address.size == 0:
                have = f"{address.text} is a single bit"
            else:
                have = f"{address.text} is {address.size} byte" + ("" if address.size == 1 else "s")
            need = "a single bit" if size == 0 else f"{size} byte" + ("" if size == 1 else "s")
            article = "an" if name == "int" else "a"
            raise Error(f"{function}(): {article} {name} is {need}, but {have}. "
                        f"Use an address like {EXAMPLE_FOR_SIZE[size]} for {article} {name}.")
        return name

    def value_arg(type_name, value, function):
        if type_name == "bool":
            if isinstance(value, bool):
                return value
            if as_whole(value) in (0, 1):
                return bool(as_whole(value))
            raise Error(f"{function}(): a bool value must be true or false (or 1 or 0).")
        if type_name == "real":
            if not number(value) or (isinstance(value, float) and math.isnan(value)):
                raise Error(f"{function}(): a real value must be a number.")
            try:
                if math.isinf(float(value)):   # float() of a huge whole number raises OverflowError too
                    raise OverflowError
                struct.pack(">f", value)
            except (OverflowError, struct.error):
                raise Error(f"{function}(): the number is too big for a real (32-bit float).") from None
            return value
        low, high = RANGES[type_name]
        whole_value = as_whole(value)
        if whole_value is None or not low <= whole_value <= high:
            article = "an" if type_name == "int" else "a"
            raise Error(f"{function}(): {article} {type_name} value must be a whole number from {low} to {high}.")
        return whole_value

    def tag_arg(value, function):
        """(name, Address, type) of a tag object from plc.tag(...)."""
        if not (isinstance(value, dict) and isinstance(value.get("name"), str)
                and isinstance(value.get("address"), str) and isinstance(value.get("type"), str)):
            raise Error(f"{function}(): a tag must come from plc.tag(name, address, type).")
        address = address_arg(value["address"], function)
        return value["name"], address, type_arg(value["type"], address, function)

    def target_arg(args, index, function):
        """(Address, type) from an address text plus an optional type, or from a tag."""
        target = args[index]
        given_type = args[index + 1] if len(args) > index + 1 else None
        if isinstance(target, dict):
            if given_type is not None:
                raise Error(f"{function}(): a tag already has a type, so leave the type out.")
            _, address, type_name = tag_arg(target, function)
            return address, type_name
        address = address_arg(target, function)
        return address, type_arg(given_type, address, function)

    def options_arg(args, function):
        options = args[1] if len(args) > 1 and args[1] is not None else {}
        if not isinstance(options, dict):
            raise Error(f'{function}(): the options must be an object, like {{"rack": 0, "slot": 1}}.')
        for key in options:
            if key not in OPTIONS:
                raise Error(f"{function}(): unknown option '{key}'. Options are: " + ", ".join(OPTIONS) + ".")
        rack = options.get("rack", 0)
        if not whole(rack) or not 0 <= rack <= 7:
            raise Error(f"{function}(): the rack must be a whole number from 0 to 7 (usually 0).")
        slot = options.get("slot", 1)
        if not whole(slot) or not 0 <= slot <= 31:
            raise Error(f"{function}(): the slot must be a whole number from 0 to 31 "
                        "(1 for an S7-1200/1500, 2 for an S7-300).")
        timeout = options.get("timeout", 2)
        if not number(timeout) or not 0 < timeout <= 60:
            raise Error(f"{function}(): the timeout must be a number of seconds, more than 0 and at most 60.")
        put_get = options.get("put_get", True)
        if not isinstance(put_get, bool):
            raise Error(f"{function}(): put_get must be true or false.")
        return {"rack": rack, "slot": slot, "timeout": timeout, "put_get": put_get}

    # ---- reading and writing items ----
    def check_code(code, address):
        if code != 0xFF:
            raise Error(item_error_message(code, address))

    def read_items(conn, items, label=None):
        """items: list of (Address, count in bytes, or 0 for a bit). Gives the bytes of each, in order.
        label: the Address to name in an error instead of the item's own (for a long run of bytes)."""
        results, group, request, answer = [], [], 12, 14

        def flush():
            if not group:
                return
            params = bytes([0x04, len(group)]) + b"".join(
                item_spec(a.area, a.db, a.start, a.bit if n == 0 else None, n) for a, n in group)
            answer_params, data = conn.job(params)
            if len(answer_params) != 2 or answer_params[1] != len(group):
                raise Error("The PLC sent an answer that does not follow the S7 protocol (wrong item count).")
            pos = 0
            for i, (a, n) in enumerate(group):
                if pos + 4 > len(data):
                    raise Error("The PLC sent an answer that does not follow the S7 protocol (it is too short).")
                code, dts, length = struct.unpack(">BBH", data[pos:pos + 4])
                pos += 4
                if code != 0xFF:
                    check_code(code, label or a)
                size = (length + 7) // 8 if dts in (DTS_BIT, DTS_BYTE, 0x05) else length
                value = data[pos:pos + size]
                pos += size + (size % 2 if i < len(group) - 1 else 0)
                if len(value) != max(n, 1) or size != max(n, 1):
                    raise Error(f"The PLC sent {size} byte" + ("" if size == 1 else "s")
                                + f" for {a.text} instead of {max(n, 1)}.")
                results.append(value)
            group.clear()

        for address, n in items:
            size = max(n, 1)
            if group and (len(group) == MAX_ITEMS or request + 12 > conn.pdu_size
                          or answer + 4 + size + size % 2 > conn.pdu_size):
                flush()
                request, answer = 12, 14
            group.append((address, n))
            request += 12
            answer += 4 + size + size % 2
        flush()
        return results

    def write_items(conn, items, label=None):
        """items: list of (Address, bytes, is_bit)."""
        group, request = [], 12

        def flush():
            if not group:
                return
            params = bytes([0x05, len(group)]) + b"".join(
                item_spec(a.area, a.db, a.start, a.bit if is_bit else None, len(value)) for a, value, is_bit in group)
            data = bytearray()
            for i, (a, value, is_bit) in enumerate(group):
                data += struct.pack(">BBH", 0, DTS_BIT if is_bit else DTS_BYTE, 1 if is_bit else 8 * len(value))
                data += value
                if len(value) % 2 and i < len(group) - 1:
                    data += b"\x00"
            answer_params, codes = conn.job(params, bytes(data))
            if len(answer_params) != 2 or answer_params[1] != len(group) or len(codes) != len(group):
                raise Error("The PLC sent an answer that does not follow the S7 protocol (wrong item count).")
            for code, (a, _, _) in zip(codes, group):
                check_code(code, label or a)
            group.clear()

        for address, value, is_bit in items:
            size = len(value) + 16 + len(value) % 2
            if group and (len(group) == MAX_ITEMS or request + size > conn.pdu_size):
                flush()
                request = 12
            group.append((address, value, is_bit))
            request += size
        flush()

    def byte_at(address, offset, span):
        return Address(address.area, address.db, address.start + offset, None, 1, span)

    # ---- members ----
    def connect(args):
        function = "plc.connect"
        if not 1 <= len(args) <= 2:
            raise Error(f'{function}(target, options) takes a target like "sim" or "192.168.0.1", and optional options.')
        target = args[0]
        if not isinstance(target, str):
            raise Error(f'{function}(): the target must be text, like "sim" or "192.168.0.1".')
        kind, where = parse_target(target)
        if kind is None:
            raise Error(f"{function}(): '{target}' is not a PLC address: {where}.")
        options = options_arg(args, function)
        device = {"id": next_id[0], "kind": None, "target": None, "rack": options["rack"], "slot": options["slot"]}
        if kind == "sim":
            transport = SimTransport(options["put_get"])
            device.update(kind="simulated", target="sim")
        else:
            if ctx.safe_mode:
                raise Error(f"{function}(): real PLCs are turned off in the web playground (safe mode). "
                            'Use plc.connect("sim") for the simulated PLC.')
            if len(args) > 1 and isinstance(args[1], dict) and "put_get" in args[1]:
                raise Error(f"{function}(): put_get is an option of the simulated PLC only.")
            host, port = where
            label = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            transport = open_tcp(host, port, label, options)
            device.update(kind="s7", target=label, host=host, port=port, timeout=options["timeout"])
        conn = Connection(transport, PDU_REQUEST)
        try:
            answer_params, _ = conn.job(setup_params(PDU_REQUEST))
            if len(answer_params) != 8:
                raise Error("The PLC sent an answer that does not follow the S7 protocol (setup communication).")
            pdu_size = min(PDU_REQUEST, struct.unpack(">H", answer_params[6:8])[0])
            if pdu_size < 64:
                raise Error(f"The PLC offered a PDU size of {pdu_size} bytes, which is too small to work with.")
        except BaseException:
            transport.close()
            raise
        conn.pdu_size = pdu_size
        conn.device = device
        device["pdu_size"] = pdu_size
        device["open"] = True
        devices[next_id[0]] = conn
        next_id[0] += 1
        return device

    def open_tcp(host, port, label, options):
        timeout = options["timeout"]
        try:
            sock = socket.create_connection((host, port), timeout=timeout)
            sock.settimeout(timeout)
        except socket.gaierror:
            raise Error(f"Could not find the PLC '{host}'. Check the address.") from None
        except ConnectionRefusedError:
            raise Error(f"Could not connect to the PLC at {label}: the connection was refused. "
                        "Check the address, that the PLC is on, and that nothing blocks port 102.") from None
        except socket.timeout:
            raise Error(f"Could not connect to the PLC at {label}: no answer within {plural_seconds(timeout)}.") from None
        except (OSError, OverflowError, ValueError):
            raise Error(f"Could not connect to the PLC at {label} (a network error).") from None
        transport = TcpTransport(sock, label, timeout)
        transport.refused = (f"The PLC at {label} did not accept the connection for rack {options['rack']}, "
                             f"slot {options['slot']}. Check the rack and slot: rack 0, slot 1 for an S7-1200/1500; "
                             "rack 0, slot 2 for an S7-300.")
        try:
            transport.send(Error, cotp_connect_request(options["rack"], options["slot"]))
            cotp = transport.receive_packet(Error, transport.deadline())
            if len(cotp) < 2 or cotp[1] == 0x80:   # Disconnect Request: the TSAP was refused
                raise Error(transport.refused)
            if cotp[1] != 0xD0:
                raise transport.not_s7(Error)
        except BaseException:
            transport.close()
            raise
        transport.refused = None
        return transport

    def close(args):
        if len(args) != 1:
            raise Error("plc.close(device) takes one device.")
        device = args[0]
        if not (isinstance(device, dict) and type(device.get("id")) is int):
            raise Error("plc.close() needs a device from plc.connect(...) as its first argument.")
        conn = devices.pop(device["id"], None)
        if conn is not None:
            conn.transport.close()
        device["open"] = False  # closing twice does nothing
        return None

    def read(args):
        function = "plc.read"
        if not 2 <= len(args) <= 3:
            raise Error(f"{function}(device, address, type) takes a device, an address (or a tag) and a type.")
        conn = device_arg(args, function)
        address, type_name = target_arg(args, 1, function)
        data = read_items(conn, [(address, address.size)])[0]
        return decode_value(type_name, data)

    def write(args):
        function = "plc.write"
        if not 3 <= len(args) <= 4:
            raise Error(f"{function}(device, address, value, type) takes a device, an address (or a tag), "
                        "a value and a type.")
        conn = device_arg(args, function)
        rest = [args[1]] + ([args[3]] if len(args) == 4 else [])
        address, type_name = target_arg(rest, 0, function)
        value = value_arg(type_name, args[2], function)
        write_items(conn, [(address, encode_value(type_name, value), type_name == "bool")])
        return None

    def byte_address_arg(value, function):
        address = address_arg(value, function)
        if address.bit is not None:
            raise Error(f"{function}(): give the first byte, like \"DB1.DBB0\" or \"MB0\", not a bit address.")
        return address

    def read_bytes(args):
        function = "plc.read_bytes"
        if len(args) != 3:
            raise Error(f"{function}(device, address, count) takes a device, the first byte's address and a count.")
        conn = device_arg(args, function)
        address = byte_address_arg(args[1], function)
        count = args[2]
        if not whole(count) or not 1 <= count <= 65536 - address.start:
            raise Error(f"{function}(): the count must be a whole number from 1 to {65536 - address.start}.")
        chunk = (conn.pdu_size - 18) & ~1
        items = [(byte_at(address, offset, min(chunk, count - offset)), min(chunk, count - offset))
                 for offset in range(0, count, chunk)]
        result = []
        for data in read_items(conn, items, byte_at(address, 0, count)):
            result.extend(data)
        return result

    def write_bytes(args):
        function = "plc.write_bytes"
        if len(args) != 3:
            raise Error(f"{function}(device, address, values) takes a device, the first byte's address "
                        "and an array of bytes.")
        conn = device_arg(args, function)
        address = byte_address_arg(args[1], function)
        values = args[2]
        if not isinstance(values, list) or not 1 <= len(values) <= 65536 - address.start:
            raise Error(f"{function}(): the values must be an array of 1 to {65536 - address.start} bytes.")
        data = bytearray()
        for v in values:
            b = as_whole(v)
            if b is None or not 0 <= b <= 255:
                raise Error(f"{function}(): every byte must be a whole number from 0 to 255.")
            data.append(b)
        chunk = conn.pdu_size - WRITE_MARGIN
        items = [(byte_at(address, offset, len(data[offset:offset + chunk])), bytes(data[offset:offset + chunk]), False)
                 for offset in range(0, len(data), chunk)]
        write_items(conn, items, byte_at(address, 0, len(data)))
        return None

    def tag(args):
        function = "plc.tag"
        if not 2 <= len(args) <= 3:
            raise Error(f"{function}(name, address, type) takes a name, an address and a type.")
        name = args[0]
        if not isinstance(name, str) or not name.strip():
            raise Error(f"{function}(): the name must be text, like \"level\".")
        address = address_arg(args[1], function)
        type_name = type_arg(args[2] if len(args) == 3 else None, address, function)
        return {"name": name, "address": address.text, "type": type_name}

    def tags_arg(value, function):
        if not isinstance(value, list) or not 1 <= len(value) <= 1000:
            raise Error(f"{function}(): the tags must be an array of 1 to 1000 tags from plc.tag(...).")
        tags, seen = [], set()
        for item in value:
            name, address, type_name = tag_arg(item, function)
            if name in seen:
                raise Error(f"{function}(): two tags are called '{name}'. Give each tag its own name.")
            seen.add(name)
            tags.append((name, address, type_name))
        return tags

    def read_tags(args):
        function = "plc.read_tags"
        if len(args) != 2:
            raise Error(f"{function}(device, tags) takes a device and an array of tags.")
        conn = device_arg(args, function)
        tags = tags_arg(args[1], function)
        values = read_items(conn, [(address, address.size) for _, address, _ in tags])
        return {name: decode_value(type_name, data) for (name, _, type_name), data in zip(tags, values)}

    def write_tags(args):
        function = "plc.write_tags"
        if len(args) != 3:
            raise Error(f"{function}(device, tags, values) takes a device, an array of tags and an object of "
                        "values by tag name.")
        conn = device_arg(args, function)
        tags = {name: (address, type_name) for name, address, type_name in tags_arg(args[1], function)}
        values = args[2]
        if not isinstance(values, dict) or not values:
            raise Error(f'{function}(): the values must be an object of values by tag name, like {{"setpoint": 75}}.')
        items = []
        for name, value in values.items():
            if name not in tags:
                raise Error(f"{function}(): there is no tag called '{name}' in the tags.")
            address, type_name = tags[name]
            items.append((address, encode_value(type_name, value_arg(type_name, value, function)),
                          type_name == "bool"))
        write_items(conn, items)
        return None

    def step(args):
        function = "plc.step"
        if not 1 <= len(args) <= 2:
            raise Error(f"{function}(device, seconds) takes the simulated PLC and an optional number of seconds.")
        conn = device_arg(args, function)
        if not isinstance(conn.transport, SimTransport):
            raise Error(f'{function}() only works on the simulated PLC from plc.connect("sim"). '
                        "A real PLC runs by itself.")
        seconds = args[1] if len(args) == 2 and args[1] is not None else 1
        if not number(seconds) or not 0 <= seconds <= 10_000:
            raise Error(f"{function}(): the seconds must be a number from 0 to 10000.")
        sim = conn.transport.sim
        for _ in range(int(seconds * 10 + 0.5 + 1e-9)):  # to the nearest scan cycle, halves up
            sim.scan()
        return sim.cycles // 10 if sim.cycles % 10 == 0 else sim.cycles / 10

    members = {
        "connect": connect,
        "close": close,             # also plc.disconnect
        "read": read,
        "write": write,
        "read_bytes": read_bytes,
        "write_bytes": write_bytes,
        "tag": tag,
        "read_tags": read_tags,
        "write_tags": write_tags,
        "step": step,
    }
    return {name: guarded(name, function) for name, function in members.items()}
