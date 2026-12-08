# _simulators.py - simulated instruments for the `serial` extension.
#
# Each simulator behaves like a device on the other end of a serial cable: you write() one line
# (a command) and it may put reply lines in its output queue, which read_line() takes one at a time.
# An empty queue means "the device did not answer" (extension.py turns that into a timeout error).
#
# The multimeter and the power supply understand a small, teachable part of SCPI, the text command
# language most lab instruments use:
#   - commands are words separated by ':', a '?' at the end makes a query that sends a reply;
#   - long and short forms both work (MEASure:VOLTage:DC? = MEAS:VOLT:DC?), in any letter case;
#   - a mistake sends no reply; the instrument stores an error such as -113,"Undefined header",
#     which you read with SYST:ERR? ('0,"No error"' when there is none).
# Readings have a little noise from a seeded random number generator, so the same seed gives the same
# readings on every computer and every Python version.
import random

IDN = {
    "multimeter": "BranLang Instruments,SIM-DMM 100,000001,0.1.0",
    "power_supply": "BranLang Instruments,SIM-PSU 30,000002,0.1.0",
}

# Long SCPI words -> their short forms.
LONG_FORMS = {
    "MEASURE": "MEAS", "VOLTAGE": "VOLT", "CURRENT": "CURR", "RESISTANCE": "RES", "CONFIGURE": "CONF",
    "SYSTEM": "SYST", "ERROR": "ERR", "OUTPUT": "OUTP", "STATE": "STAT",
}

NO_ERROR = '0,"No error"'
UNDEFINED_HEADER = '-113,"Undefined header"'
DATA_TYPE_ERROR = '-104,"Data type error"'
MISSING_PARAMETER = '-109,"Missing parameter"'
OUT_OF_RANGE = '-222,"Data out of range"'


def scpi_number(value):
    """A number the way instruments send it: +4.998123E+00."""
    return f"{value:+.6E}"


def parse_command(line):
    """'meas:volt:dc?' -> ('MEAS:VOLT:DC', True, ''); 'VOLTage 5' -> ('VOLT', False, '5')."""
    header, _, argument = line.strip().partition(" ")
    header = header.upper().lstrip(":")
    query = header.endswith("?")
    if query:
        header = header[:-1]
    header = ":".join(LONG_FORMS.get(word, word) for word in header.split(":"))
    return header, query, argument.strip()


class Simulator:
    def __init__(self, seed):
        self.seed = seed
        self.count = 0          # readings taken so far (each one gets its own noise)
        self.replies = []       # lines waiting to be read
        self.errors = []        # the SCPI error queue
        self.reset()

    def reset(self):
        pass

    def noise(self, size):
        """A repeatable random number between -size and +size."""
        rng = random.Random(self.seed * 1_000_003 + self.count)
        self.count += 1
        return size * (2 * rng.random() - 1)

    def write(self, line):
        header, query, argument = parse_command(line)
        if header in ("*IDN", "*RST", "*CLS", "*OPC", "SYST:ERR"):
            if header == "*IDN" and query:
                return self.reply(IDN[self.kind])
            if header == "*RST" and not query:
                self.errors = []
                return self.reset()
            if header == "*CLS" and not query:
                self.errors = []
                return None
            if header == "*OPC" and query:
                return self.reply("1")
            if header == "SYST:ERR" and query:
                return self.reply(self.errors.pop(0) if self.errors else NO_ERROR)
            return self.error(UNDEFINED_HEADER)
        return self.command(header, query, argument)

    def command(self, header, query, argument):
        return self.error(UNDEFINED_HEADER)

    def reply(self, text):
        self.replies.append(text)

    def error(self, text):
        self.errors.append(text)

    def read_line(self):
        """The next reply line, or None when there is nothing to read."""
        return self.replies.pop(0) if self.replies else None


class Multimeter(Simulator):
    """A bench multimeter connected to a 5 V circuit with a 1 kOhm resistor."""
    kind = "multimeter"
    # function -> (true value, noise size)
    FUNCTIONS = {"VOLT:DC": (4.998, 0.002), "CURR:DC": (0.004994, 0.000004), "RES": (1000.2, 0.3)}

    def reset(self):
        self.function = "VOLT:DC"

    def measure(self, function):
        value, noise = self.FUNCTIONS[function]
        self.reply(scpi_number(value + self.noise(noise)))

    def command(self, header, query, argument):
        parts = header.split(":")
        if parts[0] in ("MEAS", "CONF") and len(parts) > 1:
            function = ":".join(parts[1:])
            function = {"VOLT": "VOLT:DC", "CURR": "CURR:DC"}.get(function, function)
            if function in self.FUNCTIONS:
                if parts[0] == "MEAS" and query:
                    self.function = function
                    return self.measure(function)
                if parts[0] == "CONF" and not query:
                    self.function = function
                    return None
        if header == "CONF" and query:
            return self.reply(f'"{self.function}"')
        if header == "READ" and query:
            return self.measure(self.function)
        return self.error(UNDEFINED_HEADER)


class PowerSupply(Simulator):
    """A 30 V / 3 A bench power supply driving a 10 Ohm load resistor."""
    kind = "power_supply"
    LOAD = 10.0
    LIMITS = {"VOLT": 30.0, "CURR": 3.0}

    def reset(self):
        self.settings = {"VOLT": 0.0, "CURR": 0.1}
        self.output = False

    def actual(self):
        """(volts, amps) at the load: constant voltage, or constant current when the limit is reached."""
        if not self.output:
            return 0.0, 0.0
        volts, limit = self.settings["VOLT"], self.settings["CURR"]
        amps = volts / self.LOAD
        if amps > limit:
            return limit * self.LOAD, limit
        return volts, amps

    def command(self, header, query, argument):
        if header in self.LIMITS:
            if query:
                return self.reply(scpi_number(self.settings[header]))
            if not argument:
                return self.error(MISSING_PARAMETER)
            try:
                value = float(argument)
            except ValueError:
                return self.error(DATA_TYPE_ERROR)
            if not 0 <= value <= self.LIMITS[header]:
                return self.error(OUT_OF_RANGE)
            self.settings[header] = value
            return None
        if header in ("OUTP", "OUTP:STAT"):
            if query:
                return self.reply("1" if self.output else "0")
            word = argument.upper()
            if word in ("ON", "1"):
                self.output = True
            elif word in ("OFF", "0"):
                self.output = False
            elif not word:
                return self.error(MISSING_PARAMETER)
            else:
                return self.error(DATA_TYPE_ERROR)
            return None
        if header in ("MEAS:VOLT", "MEAS:CURR") and query:
            volts, amps = self.actual()
            if header == "MEAS:VOLT":
                value = volts + self.noise(0.0005) if self.output else 0.0
            else:
                value = amps + self.noise(0.00005) if self.output else 0.0
            return self.reply(scpi_number(max(value, 0.0)))  # noise never makes a reading negative
        return self.error(UNDEFINED_HEADER)


class Echo(Simulator):
    """A loopback plug: every line you write comes straight back."""
    kind = "echo"

    def write(self, line):
        self.reply(line)


SIMULATORS = {"multimeter": Multimeter, "power_supply": PowerSupply, "echo": Echo}
