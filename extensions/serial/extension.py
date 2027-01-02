# extension.py - the `serial` extension: serial/USB instruments that talk in lines of text (SCPI style).
#
#   import "serial"
#   mem dmm = serial.connect("sim")                 // a simulated multimeter; "COM3" for a real port
#   show(serial.identify(dmm))
#   show(serial.ask_number(dmm, "MEAS:VOLT:DC?"))
#   serial.close(dmm)
#
# A device is a plain BranLang object (a dict) with readable fields: id, kind, target, simulated,
# baud, timeout and open. The thing that really talks to the device (a simulator from
# _simulators.py, or a pyserial port) is kept here on the Python side, in `devices`, under the
# device's id, so nothing that cannot be printed ends up in a BranLang value.
#
# Real ports use the Python package pyserial, imported only when a real port is opened, so the
# simulators need no extra packages. Real ports are refused in safe mode (the web playground also
# refuses to load this extension at all there, because it declares the "hardware" capability).
import math
import re

from ._simulators import SIMULATORS

DEFAULTS = {"baud": 9600, "timeout": 1, "newline": "\n", "seed": 0}
NUMBER = re.compile(r"^\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?\s*$")
INTEGER = re.compile(r"^\s*[+-]?\d+\s*$")
PYSERIAL_MISSING = ("Talking to a real serial port needs the Python package 'pyserial'. "
                    "Install it with: pip install pyserial")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def seconds(value):
    """1 -> '1 second', 0.5 -> '0.5 seconds'."""
    return f"{value:g} second" + ("" if value == 1 else "s")


def load_pyserial():
    """The pyserial module, or None when it is not installed."""
    try:
        import serial as pyserial
    except ImportError:
        return None
    # Without pyserial, `import serial` can find some other folder called serial (a namespace package).
    return pyserial if hasattr(pyserial, "serial_for_url") else None


class RealPort:
    """A real serial port, through pyserial."""

    def __init__(self, port, newline):
        self.port = port
        self.newline = newline.encode("utf-8")

    def write(self, text):
        self.port.write(text.encode("utf-8") + self.newline)
        self.port.flush()

    def read_line(self):
        data = self.port.read_until(self.newline)
        if not data.endswith(self.newline):
            return None  # the timeout passed before a whole line arrived
        return data[:-len(self.newline)].decode("utf-8", errors="replace").rstrip("\r")

    def clear_input(self):
        self.port.reset_input_buffer()

    def close(self):
        self.port.close()


class SimulatedPort:
    def __init__(self, simulator, newline):
        self.simulator = simulator
        self.newline = newline

    def write(self, text):
        for line in text.split(self.newline):
            self.simulator.write(line)

    def read_line(self):
        return self.simulator.read_line()

    def clear_input(self):
        pass

    def close(self):
        pass


def build(ctx):
    devices = {}    # device id -> SimulatedPort or RealPort, for the devices that are open
    next_id = [0]

    def device_arg(args, function):
        """(device dict, port) for function(device, ...), checked; an error for a closed device."""
        device = args[0] if args else None
        if not (isinstance(device, dict) and isinstance(device.get("id"), int) and "target" in device):
            raise ctx.Error(f"{function}() needs a device from serial.connect(...) as its first argument.")
        port = devices.get(device["id"])
        if port is None or not device.get("open"):
            raise ctx.Error(f"The device at {device['target']} is closed. Open it again with serial.connect(...).")
        return device, port

    def text_arg(value, function, what):
        if not isinstance(value, str):
            raise ctx.Error(f"{function}() sends text: put the {what} in quotes, like \"*IDN?\".")
        return value

    def lost(device):
        return ctx.Error(f"Lost the connection to the device at {device['target']}. "
                         "Check the cable, then connect again.")

    def options_arg(args):
        options = dict(DEFAULTS)
        if len(args) < 2:
            return options
        given = args[1]
        if not isinstance(given, dict):
            raise ctx.Error('serial.connect(): the options must be an object, like {"baud": 9600, "timeout": 1}.')
        for key, value in given.items():
            if key not in DEFAULTS:
                raise ctx.Error(f"serial.connect(): unknown option '{key}'. Options are: "
                                + ", ".join(DEFAULTS) + ".")
            if key == "baud" and not (is_number(value) and math.isfinite(value) and value == int(value) and value > 0):
                raise ctx.Error("serial.connect(): baud must be a whole number above 0, like 9600.")
            if key == "timeout" and not (is_number(value) and math.isfinite(value) and value > 0):
                raise ctx.Error("serial.connect(): timeout must be a number of seconds above 0, like 1.")
            if key == "newline" and not (isinstance(value, str) and value):
                raise ctx.Error('serial.connect(): newline must be text, like "\\n" or "\\r\\n".')
            if key == "seed" and not (isinstance(value, int) and not isinstance(value, bool)):
                raise ctx.Error("serial.connect(): the seed must be a whole number.")
            options[key] = value
        options["baud"] = int(options["baud"])
        return options

    def open_real(target, options):
        if ctx.safe_mode:
            raise ctx.Error("Real serial ports are turned off in the web playground (safe mode). "
                            'Use serial.connect("sim") for a simulated instrument.')
        if "://" in target and not target.startswith("loop://"):
            # pyserial also has URLs such as socket://, but those reach the network, not a serial port.
            raise ctx.Error(f"serial.connect(): '{target}' is not a serial port. Use a port name like \"COM3\" "
                            "or \"/dev/ttyUSB0\" (or \"loop://\" for a loopback test).")
        pyserial = load_pyserial()
        if pyserial is None:
            raise ctx.Error(PYSERIAL_MISSING)
        try:
            # serial_for_url opens plain port names ("COM3", "/dev/ttyUSB0") and "loop://".
            port = pyserial.serial_for_url(target, baudrate=options["baud"], timeout=options["timeout"],
                                           write_timeout=options["timeout"])
        except Exception:
            raise ctx.Error(f"Could not open the serial port {target}. Check the name with serial.ports(), "
                            "and that no other program is using the port.") from None
        return RealPort(port, options["newline"])

    def connect(args):
        if not 1 <= len(args) <= 2:
            raise ctx.Error("serial.connect(target, options) takes a port name and optional options.")
        target = args[0]
        if not isinstance(target, str) or not target.strip():
            raise ctx.Error('serial.connect() needs a port name in quotes, like "COM3" or "/dev/ttyUSB0", '
                            'or "sim" for a simulated instrument.')
        options = options_arg(args)
        if target == "sim" or target.startswith("sim:"):
            kind = target[4:] or "multimeter"
            if kind not in SIMULATORS:
                raise ctx.Error(f'serial.connect(): there is no simulated instrument called "{kind}". '
                                "Simulated instruments are: " + ", ".join(f'"sim:{k}"' for k in SIMULATORS) + ".")
            target = "sim:" + kind
            port = SimulatedPort(SIMULATORS[kind](options["seed"]), options["newline"])
        else:
            kind = "port"
            port = open_real(target, options)
        next_id[0] += 1
        port.timeout = options["timeout"]  # what the port uses, whatever a program later writes in device.timeout
        devices[next_id[0]] = port
        return {"id": next_id[0], "kind": kind, "target": target, "simulated": kind != "port",
                "baud": options["baud"], "timeout": options["timeout"], "open": True}

    def close(args):
        if len(args) != 1:
            raise ctx.Error("serial.close(device) takes one device.")
        device = args[0]
        if not (isinstance(device, dict) and isinstance(device.get("id"), int) and "target" in device):
            raise ctx.Error("serial.close() needs a device from serial.connect(...) as its first argument.")
        port = devices.pop(device["id"], None)
        device["open"] = False
        if port is not None:
            try:
                port.close()
            except Exception:
                pass  # it is closed either way
        return None

    def send(device, port, text):
        try:
            port.write(text)
        except Exception:
            raise lost(device) from None

    def receive(device, port):
        try:
            line = port.read_line()
        except Exception:
            raise lost(device) from None
        if line is None:
            raise ctx.Error(f"The device at {device['target']} did not answer within {seconds(port.timeout)}.")
        return line

    def write(args):
        if len(args) != 2:
            raise ctx.Error("serial.write(device, text) takes a device and the text to send.")
        device, port = device_arg(args, "serial.write")
        send(device, port, text_arg(args[1], "serial.write", "text"))
        return None

    def read_line(args):
        if len(args) != 1:
            raise ctx.Error("serial.read_line(device) takes one device.")
        device, port = device_arg(args, "serial.read_line")
        return receive(device, port)

    def ask_text(args, function):
        if len(args) != 2:
            raise ctx.Error(f"{function}(device, command) takes a device and a command.")
        device, port = device_arg(args, function)
        command = text_arg(args[1], function, "command")
        try:
            port.clear_input()  # an old, unread line must not be taken as the reply
        except Exception:
            raise lost(device) from None
        send(device, port, command)
        return device, receive(device, port)

    def ask(args):
        return ask_text(args, "serial.ask")[1]

    def ask_number(args):
        device, reply = ask_text(args, "serial.ask_number")
        if not NUMBER.match(reply):
            raise ctx.Error(f'The reply "{reply}" from the device at {device["target"]} is not a number.')
        return int(reply) if INTEGER.match(reply) else float(reply)

    def identify(args):
        if len(args) != 1:
            raise ctx.Error("serial.identify(device) takes one device.")
        return ask_text([args[0], "*IDN?"], "serial.identify")[1]

    def ports(args):
        if args:
            raise ctx.Error("serial.ports() takes no arguments.")
        pyserial = load_pyserial()
        if pyserial is None or ctx.safe_mode:
            return []
        try:
            from serial.tools import list_ports
            return sorted(p.device for p in list_ports.comports())
        except Exception:
            return []

    return {
        "connect": connect,
        "close": close,
        "write": write,              # also serial.send
        "read_line": read_line,      # also serial.readline
        "ask": ask,                  # also serial.query
        "ask_number": ask_number,    # also serial.query_number
        "identify": identify,        # also serial.idn
        "ports": ports,
        "instruments": list(SIMULATORS),
    }
