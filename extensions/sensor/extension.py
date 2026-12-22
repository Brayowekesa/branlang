# extension.py - the `sensor` extension: a simulated sensor with repeatable readings.
#
#   import "sensor"
#   mem probe = sensor.simulated("temperature", 7)
#   show(sensor.read(probe), sensor.unit(probe))
#
# This is also the template for new extensions: `python branpkg.py new my_device` copies this folder.
# The rules (docs/EXTENSIONS.md):
#   - build(ctx) returns {member name: value or python function}. A function takes one `args` list.
#   - Report mistakes with raise ctx.Error("plain-English text"), so try/catch can catch them.
#     Never let a raw Python error reach the user.
#   - ctx.call(fn, args) runs a BranLang function, ctx.is_callable(v) checks for one.
#   - ctx.extension_dir is this folder (for data files that ship with the extension).
#   - ctx.safe_mode is true in the web playground's safe mode.
#   - BranLang's own Python modules are in the branlang package: from branlang import stdlib,
#     from branlang.common import to_text. (The old names, import stdlib or from common import ...,
#     still work inside installed extensions written before the package, but new code uses branlang.)
#
# A device here is a plain BranLang object (a dict), so it prints and can be passed around like
# any other value. The readings come from a seeded random number generator: the same seed always
# gives the same readings, on every computer, so tests and examples have fixed output.
#
# A real hardware backend (a serial thermometer, say) would:
#   1. declare "capabilities": ["hardware"] and "requires": ["pyserial:serial"] in extension.json.
#      Safe mode then refuses to load it unless the server allows hardware, and a missing package
#      gets a clear "pip install" message, before this file is even run;
#   2. import the package inside the functions that use it (not at the top of this file);
#   3. keep the simulator, so tests and examples run without the device attached:
#      for example sensor.connect("sim") for the simulator and sensor.connect("/dev/ttyUSB0") for the
#      real one, refusing real devices when ctx.safe_mode is true.
import random

# kind -> (unit, starting value, change per reading, noise size)
KINDS = {
    "temperature": ("C", 21.5, 0.05, 0.4),
    "pressure": ("kPa", 101.3, -0.02, 0.15),
    "humidity": ("%", 45.0, 0.1, 1.5),
}


def build(ctx):
    def device_arg(args, function):
        """The device argument of function(device, ...), checked."""
        device = args[0] if args else None
        if not (isinstance(device, dict) and isinstance(device.get("kind"), str) and device["kind"] in KINDS
                and isinstance(device.get("count"), int)):
            raise ctx.Error(f"{function}() needs a device from sensor.simulated(...) as its first argument.")
        return device

    def next_reading(device):
        unit, start, drift, noise = KINDS[device["kind"]]
        count = device["count"]
        rng = random.Random(device["seed"] * 1_000_003 + count)
        device["count"] = count + 1
        return round(start + drift * count + noise * (2 * rng.random() - 1), 2)

    def simulated(args):
        if not 1 <= len(args) <= 2:
            raise ctx.Error("sensor.simulated(kind, seed) takes a kind and an optional seed.")
        kind = args[0]
        seed = args[1] if len(args) == 2 else 0
        if not isinstance(kind, str) or kind not in KINDS:
            raise ctx.Error("sensor.simulated(): the kind must be one of "
                            + ", ".join(f'"{k}"' for k in KINDS) + ".")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ctx.Error("sensor.simulated(): the seed must be a whole number.")
        return {"kind": kind, "unit": KINDS[kind][0], "seed": seed, "count": 0}

    def read(args):
        if len(args) != 1:
            raise ctx.Error("sensor.read(device) takes one device.")
        return next_reading(device_arg(args, "sensor.read"))

    def read_many(args):
        if len(args) != 2:
            raise ctx.Error("sensor.read_many(device, n) takes a device and a count.")
        device = device_arg(args, "sensor.read_many")
        n = args[1]
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ctx.Error("sensor.read_many(): n must be a whole number, 0 or more.")
        return [next_reading(device) for _ in range(n)]

    def unit(args):
        if len(args) != 1:
            raise ctx.Error("sensor.unit(device) takes one device.")
        return KINDS[device_arg(args, "sensor.unit")["kind"]][0]

    def reset(args):
        if len(args) != 1:
            raise ctx.Error("sensor.reset(device) takes one device.")
        device_arg(args, "sensor.reset")["count"] = 0
        return None

    return {
        "simulated": simulated,
        "read": read,            # also sensor.measure, from "aliases" in extension.json
        "read_many": read_many,
        "unit": unit,
        "reset": reset,
        "kinds": list(KINDS),
    }
