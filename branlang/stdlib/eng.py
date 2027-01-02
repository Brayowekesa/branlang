# stdlib/eng.py - `import "eng"`: engineering helpers. Constants, circuits, decibels and units.
#
#   import "eng"
#   show(eng.parallel(100, 100), eng.current(12, 4))      # 50.0 3.0
#   show(eng.convert(100, "km", "mi"), eng.db(1000))      # 62.1371192237 30.0
#
# Every constant is in SI units (see CONSTANTS). Circuit functions take ohms, volts, amps
# and watts; parallel/series/voltage_divider/current/voltage/resistance also accept complex
# impedances (built with math.j). Results are rounded to 12 significant digits.
import difflib
import math

from . import _check as check
from ._complex import clean

# name -> (value, unit). Exact values where the SI defines them (CODATA 2022 otherwise).
CONSTANTS = {
    "g": (9.80665, "m/s²"),                    # standard gravity
    "c": (299792458, "m/s"),                   # speed of light in vacuum
    "h": (6.62607015e-34, "J·s"),              # Planck constant
    "k_B": (1.380649e-23, "J/K"),              # Boltzmann constant
    "N_A": (6.02214076e23, "1/mol"),           # Avogadro constant
    "e_charge": (1.602176634e-19, "C"),        # elementary charge
    "eps0": (8.8541878188e-12, "F/m"),         # vacuum permittivity
    "mu0": (1.25663706127e-6, "N/A²"),         # vacuum permeability
    "R": (8.314462618, "J/(mol·K)"),           # molar gas constant
    "G": (6.6743e-11, "m³/(kg·s²)"),           # gravitational constant
    "atm": (101325, "Pa"),                     # standard atmosphere
}

# ---- units ------------------------------------------------------------------------
# kind -> {symbol: factor to the SI unit of that kind}. Temperature is special (offsets).
_LBF = 0.45359237 * 9.80665          # pound-force in newtons
_GAL, _GAL_UK = 0.003785411784, 0.00454609   # gallons in cubic metres
_TURN = 2 * math.pi
UNITS = {
    "length": {"m": 1, "cm": 0.01, "mm": 0.001, "km": 1000, "in": 0.0254, "ft": 0.3048,
               "yd": 0.9144, "mi": 1609.344, "um": 1e-6, "nm": 1e-9},
    "area": {"m2": 1, "cm2": 1e-4, "mm2": 1e-6, "km2": 1e6, "ha": 10000, "in2": 0.0254 ** 2, "ft2": 0.3048 ** 2,
             "acre": 4046.8564224},
    "volume": {"m3": 1, "L": 0.001, "mL": 1e-6, "cm3": 1e-6, "mm3": 1e-9, "in3": 0.0254 ** 3, "ft3": 0.3048 ** 3,
               "gal": _GAL, "gal_uk": _GAL_UK},
    "mass": {"kg": 1, "g": 0.001, "mg": 1e-6, "lb": 0.45359237, "oz": 0.028349523125, "t": 1000},
    "density": {"kg/m3": 1, "g/cm3": 1000, "lb/ft3": 0.45359237 / 0.3048 ** 3},
    "time": {"s": 1, "ms": 0.001, "min": 60, "h": 3600, "day": 86400, "us": 1e-6, "ns": 1e-9, "week": 604800},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "mph": 0.44704, "knot": 1852 / 3600, "ft/s": 0.3048},
    "flow": {"m3/s": 1, "m3/h": 1 / 3600, "L/s": 0.001, "L/min": 0.001 / 60, "gpm": _GAL / 60, "cfm": 0.3048 ** 3 / 60},
    "temperature": {"C": None, "F": None, "K": None},
    "force": {"N": 1, "kN": 1000, "MN": 1e6, "lbf": _LBF, "kgf": 9.80665},
    "torque": {"Nm": 1, "kNm": 1000, "lbf.ft": _LBF * 0.3048, "lbf.in": _LBF * 0.0254},
    "pressure": {"Pa": 1, "kPa": 1000, "bar": 100000, "atm": 101325, "psi": _LBF / 0.0254 ** 2, "MPa": 1e6, "GPa": 1e9,
                 "hPa": 100, "mbar": 100, "ksi": 1000 * _LBF / 0.0254 ** 2, "mmHg": 133.322387415},
    "energy": {"J": 1, "kJ": 1000, "cal": 4.184, "kcal": 4184, "Wh": 3600, "kWh": 3600000,
               "eV": 1.602176634e-19, "MJ": 1e6, "GJ": 1e9, "MWh": 3.6e9, "BTU": 1055.05585262},
    "power": {"W": 1, "kW": 1000, "hp": 550 * 0.3048 * _LBF,   # mechanical horsepower
              "mW": 0.001, "MW": 1e6, "GW": 1e9},
    "angle": {"deg": math.pi / 180, "rad": 1},
    "rotation": {"rpm": _TURN / 60, "rad/s": 1, "deg/s": math.pi / 180, "rev/s": _TURN},
    "frequency": {"Hz": 1, "kHz": 1000, "MHz": 1e6, "GHz": 1e9},
    "voltage": {"V": 1, "mV": 0.001, "kV": 1000},
    "current": {"A": 1, "mA": 0.001, "uA": 1e-6},
    "resistance": {"ohm": 1, "mohm": 0.001, "kohm": 1000, "Mohm": 1e6},
}

# Everyday words for the units (plurals ending in "s" are understood automatically).
WORDS = {
    "meter": "m", "metre": "m", "centimeter": "cm", "centimetre": "cm", "millimeter": "mm",
    "millimetre": "mm", "kilometer": "km", "kilometre": "km", "inch": "in", "inches": "in",
    "foot": "ft", "feet": "ft", "yard": "yd", "mile": "mi",
    "kilogram": "kg", "kilo": "kg", "gram": "g", "milligram": "mg", "pound": "lb", "lbs": "lb",
    "ounce": "oz", "tonne": "t",
    "second": "s", "sec": "s", "millisecond": "ms", "minute": "min", "hour": "h", "hr": "h",
    "kph": "km/h", "kmh": "km/h", "mps": "m/s",
    "celsius": "C", "°c": "C", "fahrenheit": "F", "°f": "F", "kelvin": "K",
    "pascal": "Pa", "kilopascal": "kPa", "atmosphere": "atm",
    "joule": "J", "kilojoule": "kJ", "calorie": "cal", "kilocalorie": "kcal",
    "electronvolt": "eV", "watt": "W", "kilowatt": "kW", "horsepower": "hp",
    "degree": "deg", "radian": "rad", "degc": "C", "degf": "F",
    "micrometer": "um", "micrometre": "um", "micron": "um", "nanometer": "nm", "nanometre": "nm",
    "microsecond": "us", "nanosecond": "ns",
    "hectare": "ha", "sqm": "m2", "sqft": "ft2",
    "liter": "L", "litre": "L", "milliliter": "mL", "millilitre": "mL", "cc": "cm3", "gallon": "gal",
    "uk gallon": "gal_uk", "imperial gallon": "gal_uk", "us gallon": "gal",
    "newton": "N", "kilonewton": "kN", "meganewton": "MN",
    "n.m": "Nm", "kn.m": "kNm", "newton meter": "Nm", "newton metre": "Nm",
    "lb.ft": "lbf.ft", "ft.lb": "lbf.ft", "ft.lbf": "lbf.ft", "lb.in": "lbf.in", "in.lb": "lbf.in", "in.lbf": "lbf.in",
    "megapascal": "MPa", "gigapascal": "GPa", "millibar": "mbar", "n/m2": "Pa", "kn/m2": "kPa", "n/mm2": "MPa",
    "megajoule": "MJ", "gigajoule": "GJ", "milliwatt": "mW", "megawatt": "MW", "gigawatt": "GW",
    "lps": "L/s", "lpm": "L/min", "ft3/min": "cfm", "gal/min": "gpm", "kg/l": "g/cm3", "g/ml": "g/cm3",
    "rev/min": "rpm", "hertz": "Hz", "kilohertz": "kHz", "megahertz": "MHz", "gigahertz": "GHz",
    "volt": "V", "millivolt": "mV", "kilovolt": "kV", "amp": "A", "ampere": "A", "milliamp": "mA", "milliampere": "mA",
    "microamp": "uA", "microampere": "uA",
    "milliohm": "mohm", "kiloohm": "kohm", "kilohm": "kohm", "megaohm": "Mohm", "megohm": "Mohm",
}

_KIND = {symbol: kind for kind, table in UNITS.items() for symbol in table}
# Capital letters don't matter ("KM", "kwh" and "c" work), except in the first letter of these: MW is a billion mW,
# and Nm is a torque but nm a length. "mpa" is an error, not MPa: read as milli, it would be off by a billion.
_FIRST_LETTER_COUNTS = {"nm", "Nm", "ns", "mL", "MN", "MPa", "mbar", "MJ", "MWh", "mW", "MW", "MHz", "mV", "mA", "mohm", "Mohm"}
_LOWER = {symbol.lower(): symbol for symbol in _KIND if symbol not in _FIRST_LETTER_COUNTS}
_LOWER.update(WORDS)
_PREFIXED = {symbol[0] + symbol[1:].lower(): symbol for symbol in _FIRST_LETTER_COUNTS}
# A plural "s" is understood after words and short forms ("meters", "hrs"), but not after a single letter: As and Ns
# are other units (ampere-seconds, newton-seconds).
_PLURAL = set(WORDS) | {symbol.lower() for symbol in _KIND if len(symbol) > 1 and symbol.isalpha()
                        and symbol not in _FIRST_LETTER_COUNTS} | {"m", "g", "t", "s", "h", "c", "f", "k", "j", "w",
                                                          "km/h", "m/s"}
# Other ways to write a unit: m², m^2 and m**2 are m2, µm is um, 10 kΩ is 10 kohm, N·m and N*m are N.m.
_SPELLINGS = (("\u00b2", "2"), ("\u00b3", "3"), ("**", ""), ("^", ""), ("\u00b5", "u"), ("\u03bc", "u"),
              ("\u03a9", "ohm"), ("\u2126", "ohm"), ("\u00b7", "."), ("\u22c5", "."), ("*", "."), ("\u00b0", ""),
              (" / ", "/"), ("/hr", "/h"), ("/sec", "/s"))

# Temperatures: celsius = (value - zero) * scale, where `zero` is 0 °C on that scale.
# Going through Celsius (not kelvin) keeps 32 F -> C exactly 0.
_TEMPERATURE = {"C": (0.0, 1.0), "F": (32.0, 5 / 9), "K": (273.15, 1.0)}
_ABSOLUTE_ZERO_C = -273.15


def _a(word):
    return f"an {word}" if word[0] in "aeiou" else f"a {word}"


def find_unit(name):
    """The table symbol for a unit name, or None. Exact symbols first, then any case,
    then everyday words, then plurals ("meters", "Hours")."""
    if name in _KIND:
        return name
    name = name.strip()
    for other, usual in _SPELLINGS:
        name = name.replace(other, usual)
    if name in _KIND:
        return name
    lower = name.lower()
    if name[:1] + lower[1:] in _PREFIXED:
        return _PREFIXED[name[:1] + lower[1:]]
    for text in (lower, lower.replace(" ", ".").replace("-", "."), lower.replace("-", " ")):  # N m, lb-ft, newton-meter
        if text in _LOWER:
            return _LOWER[text]
        if text.endswith("s") and text[:-1] in _PLURAL:
            return _LOWER[text[:-1]]
    return None


def unit_hint(name):
    """What to say after "I don't know the unit ...": the closest one."""
    other = [symbol for symbol in _FIRST_LETTER_COUNTS if symbol.lower() == name.strip().lower()]
    if other:
        why = ": M is mega (a million), m is milli (a thousandth)" if other[0][0] in "mM" else ""
        return f' Did you mean "{other[0]}"? The capital letter matters{why}.'
    known = list(_KIND) + list(WORDS)
    close = difflib.get_close_matches(name, known, n=1, cutoff=0.6) or \
        difflib.get_close_matches(name.lower(), known, n=1, cutoff=0.6)
    return f' Did you mean "{close[0]}"?' if close else ' eng.units() lists the units I know.'


def build(ctx):
    E = ctx.Error

    # ---- circuits -------------------------------------------------------------
    def values(name, args, what):
        """Numbers given one by one, or as one array: parallel(10, 20) or parallel([10, 20])."""
        full = f"eng.{name}"
        if len(args) == 1 and isinstance(args[0], list):
            args = args[0]
        if not args:
            raise E(f"{full}() needs at least one {what}, e.g. {full}(100, 220).")
        for i, v in enumerate(args):
            check.scalar(E, full, v, f"{what} {i + 1}")
        return list(args)

    def _series(args):
        return clean(sum(values("series", args, "resistance")))

    def _parallel(args):
        parts = values("parallel", args, "resistance")
        if any(v == 0 for v in parts):
            return 0.0  # a 0 ohm branch shorts out everything beside it
        total = sum(1 / v for v in parts)
        if total == 0 and all(v == math.inf for v in parts):
            return math.inf  # only open circuits
        if total == 0:
            raise E("eng.parallel(): the branches cancel out (1/r1 + 1/r2 + ... is 0), "
                    "so the total is infinite.")
        return clean(1 / total)

    def two(name, args, usage, first, second):
        full = f"eng.{name}"
        check.count(E, full, args, 2, usage)
        return check.scalar(E, full, args[0], first), check.scalar(E, full, args[1], second)

    def _voltage_divider(args):
        full = "eng.voltage_divider"
        check.count(E, full, args, 3, "three numbers: eng.voltage_divider(vin, r1, r2)")
        vin = check.scalar(E, full, args[0], "vin")
        r1 = check.scalar(E, full, args[1], "r1")
        r2 = check.scalar(E, full, args[2], "r2")
        if r1 + r2 == 0:
            raise E(f"{full}(): r1 + r2 is 0, so no divider can be formed.")
        if r2 == math.inf and check.is_real(r1) and math.isfinite(r1):
            return clean(vin * 1.0)  # nothing connected at r2: no current flows, so r1 takes no voltage
        return clean(vin * r2 / (r1 + r2))

    def _current(args):
        v, r = two("current", args, "two numbers: eng.current(volts, ohms)", "the voltage", "the resistance")
        if r == 0:
            raise E("eng.current(): the resistance is 0, so the current would be infinite.")
        return clean(v / r)

    def _voltage(args):
        i, r = two("voltage", args, "two numbers: eng.voltage(amps, ohms)", "the current", "the resistance")
        return clean(i * r)

    def _resistance(args):
        v, i = two("resistance", args, "two numbers: eng.resistance(volts, amps)", "the voltage", "the current")
        if i == 0:
            raise E("eng.resistance(): the current is 0, so the resistance would be infinite.")
        return clean(v / i)

    def _power(args):
        full = "eng.power"
        check.count(E, full, args, 2, "two numbers: eng.power(volts, amps)")
        for v, what in ((args[0], "the voltage"), (args[1], "the current")):
            if isinstance(v, complex):
                raise E(f"{full}(): {what} is complex; for AC phasors use v * math.conj(i) "
                        "(the real part is the power in watts).")
        v = check.real(E, full, args[0], "the voltage")
        i = check.real(E, full, args[1], "the current")
        return clean(v * i)

    # ---- decibels -------------------------------------------------------------
    def ratio_arg(name, args):
        full = f"eng.{name}"
        check.count(E, full, args, 1, "one ratio")
        x = check.real(E, full, args[0], "the ratio")
        if x <= 0:
            raise E(f"{full}(): the ratio must be greater than 0, but got {check.fmt(x)}.")
        return x

    def _db(args):
        return clean(10 * math.log10(ratio_arg("db", args)))

    def _db_voltage(args):
        return clean(20 * math.log10(ratio_arg("db_voltage", args)))

    def _from_db(args):
        check.count(E, "eng.from_db", args, 1, "one number of decibels")
        level = check.real(E, "eng.from_db", args[0], "the decibels")
        try:
            return clean(10 ** (level / 10))
        except OverflowError:
            raise E(f"eng.from_db(): {check.fmt(level)} dB is too large a ratio to represent.") from None

    # ---- unit conversion ------------------------------------------------------
    def unit_arg(name, what):
        full = "eng.convert"
        if not isinstance(name, str):
            raise E(f'{full}(): {what} must be a unit name in quotes, like "km", not {check.show_value(name)}.')
        symbol = find_unit(name)
        if symbol is None:
            raise E(f'{full}(): I don\'t know the unit "{name}".{unit_hint(name)}')
        return symbol

    def _convert(args):
        full = "eng.convert"
        check.count(E, full, args, 3, 'a value and two units: eng.convert(5, "km", "mi")')
        value = check.real(E, full, args[0], "the value")
        source = unit_arg(args[1], "the unit to convert from")
        target = unit_arg(args[2], "the unit to convert to")
        kind, target_kind = _KIND[source], _KIND[target]
        if kind != target_kind:
            raise E(f"{full}(): can't convert {source} to {target}: {source} is {_a(kind)} "
                    f"but {target} is {_a(target_kind)}.")
        if kind == "temperature":
            zero, scale = _TEMPERATURE[source]
            celsius = (value - zero) * scale
            if celsius < _ABSOLUTE_ZERO_C - 1e-9:
                raise E(f"{full}(): {check.fmt(value)} {source} is colder than absolute zero.")
            if source == target:
                return clean(float(value))  # 0.001 K, not 0.000999999999976
            zero, scale = _TEMPERATURE[target]
            result = celsius / scale + zero
            return 0.0 if abs(result) < 1e-9 else clean(result)  # -459.67 F is 0 K, not -5.7e-14
        return clean(value * UNITS[kind][source] / UNITS[kind][target])

    def _units(args):
        if args:
            raise E("eng.units() takes no arguments.")
        return {kind: list(table) for kind, table in UNITS.items()}

    members = {name: value for name, (value, _unit) in CONSTANTS.items()}
    members.update({
        "parallel": _parallel, "series": _series, "voltage_divider": _voltage_divider,
        "current": _current, "voltage": _voltage, "resistance": _resistance, "power": _power,
        "db": _db, "db_voltage": _db_voltage, "from_db": _from_db,
        "convert": _convert, "units": _units,
    })
    return members
