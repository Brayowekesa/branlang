# extensions/control/tests/check_control.py - numerical checks for the control extension.
# Builds the module directly (no loader needed) and compares results with textbook values.
# Run: python extensions/control/tests/check_control.py   (exit code 0 = all passed)
import cmath
import importlib.util
import json
import math
import sys
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent
ROOT = EXT.parent.parent
sys.path.insert(0, str(ROOT))

from branlang import stdlib  # noqa: E402


class Error(Exception):
    pass


def load():
    spec = importlib.util.spec_from_file_location("branlang_ext_control", EXT / "extension.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ctx = stdlib.ModuleContext(Error, lambda f, args: f(*args), callable)
    ctx.extension_dir = str(EXT)
    ctx.safe_mode = False
    members = dict(module.build(ctx))
    manifest = json.loads((EXT / "extension.json").read_text(encoding="utf-8"))
    for alias, original in manifest["aliases"].items():
        members.setdefault(alias, members[original])
    return members, manifest


C, MANIFEST = load()
failures = []


def call(name, *args):
    return C[name](list(args))


def near(label, got, want, tol=1e-6):
    if isinstance(got, (list, tuple)):
        ok = len(got) == len(want) and all(abs(g - w) <= tol * max(1.0, abs(w)) for g, w in zip(got, want))
    else:
        ok = abs(got - want) <= tol * max(1.0, abs(want))
    if not ok:
        failures.append(f"{label}: got {got}, want {want}")


def error(label, fn):
    try:
        fn()
    except Error as e:
        return str(e)
    except Exception as e:  # any Python exception escaping is a bug
        failures.append(f"{label}: Python {type(e).__name__} escaped: {e}")
        return None
    failures.append(f"{label}: expected an error")
    return None


def at(result, t):
    """y at time t (t must be a sample time)."""
    k = min(range(len(result["t"])), key=lambda i: abs(result["t"][i] - t))
    return result["y"][k]


# ---- first order ---------------------------------------------------------------
g1 = call("tf", [1], [1, 1])
r = call("step", g1, 10, 1000)
near("1/(s+1) step at t=1", at(r, 1), 1 - math.exp(-1), 1e-10)
near("1/(s+1) step at t=5", at(r, 5), 1 - math.exp(-5), 1e-10)
near("1/(s+1) impulse at t=1", at(call("impulse", g1, 5), 1), math.exp(-1), 1e-10)
info = call("step_info", r)
near("first-order rise time", info["rise_time"], math.log(9), 1e-3)
near("first-order settling time", info["settling_time"], math.log(50), 1e-3)
near("first-order overshoot", info["overshoot"], 0, 1e-9)
if g1["text"] != "1 / (s + 1)":
    failures.append(f"text: {g1['text']}")

# ---- second order: wn = 1, zeta = 0.5 ------------------------------------------
g2 = call("second_order", 1, 0.5)
near("second_order coefficients", g2["den"], [1, 1, 1])
info = call("step_info", call("step", g2, 30, 750))
want_os = 100 * math.exp(-math.pi * 0.5 / math.sqrt(1 - 0.25))
near("overshoot zeta=0.5", info["overshoot"], want_os, 1e-4)
near("overshoot ~16.3%", round(info["overshoot"], 1), 16.3, 1e-12)
near("peak time", info["peak_time"], math.pi / math.sqrt(0.75), 1e-4)
near("peak", info["peak"], 1 + want_os / 100, 1e-6)
near("final value", info["final_value"], 1, 1e-4)
# exact second-order step response at t = 2
wd = math.sqrt(0.75)
exact = 1 - math.exp(-0.5 * 2) * (math.cos(wd * 2) + 0.5 / wd * math.sin(wd * 2))
near("second-order step at t=2", at(call("step", g2, 20, 500), 2), exact, 1e-10)

# ---- block diagrams, DC gain ----------------------------------------------------
cl = call("feedback", call("tf", [2], [1, 1]))
near("feedback num", cl["num"], [2])
near("feedback den", cl["den"], [1, 3])
near("dc_gain feedback", call("dc_gain", cl), 2 / 3, 1e-12)
near("positive feedback den", call("feedback", call("tf", [2], [1, 1]), 1, 1)["den"], [1, -1])
s = call("series", call("tf", [1], [1, 1]), call("tf", [1], [1, 2]))
near("series den", s["den"], [1, 3, 2])
p = call("parallel", call("tf", [1], [1, 1]), call("tf", [1], [1, 2]))
near("parallel num", p["num"], [2, 3])
near("parallel den", p["den"], [1, 3, 2])

# ---- poles, zeros, stability -----------------------------------------------------
near("poles s^2+3s+2", call("poles", call("tf", [1], [1, 3, 2])), [-1, -2], 1e-12)
pc = call("poles", call("tf", [1], [1, 2, 5]))
if not (abs(pc[0] - complex(-1, 2)) < 1e-12 and abs(pc[1] - complex(-1, -2)) < 1e-12):
    failures.append(f"complex poles: {pc}")
if type(pc[0]).__name__ != "complex" or str(pc[0]) != "-1+2j":
    failures.append(f"complex pole type/text: {type(pc[0])} {pc[0]}")
near("double pole", call("poles", call("tf", [1], [1, 2, 1])), [-1, -1], 1e-9)
near("triple pole", call("poles", call("tf", [1], [1, 3, 3, 1])), [-1, -1, -1], 1e-9)
near("zeros", call("zeros", call("tf", [1, -3], [1, 2, 1])), [3], 1e-12)
near("pole at 0", call("poles", call("tf", [1], [1, 1, 0])), [0, -1], 1e-12)
# A degree-8 polynomial with known roots 1..8 (negated).
poly = [1]
for k in range(1, 9):
    poly = [a + k * b for a, b in zip(poly + [0], [0] + poly)]
near("roots -1..-8", call("poles", call("tf", [1], poly)), [-k for k in range(1, 9)], 1e-7)
if call("is_stable", call("tf", [1], [1, 3, 2])) is not True:
    failures.append("s^2+3s+2 should be stable")
if call("stable", call("tf", [1], [1, 0, 1])) is not False:
    failures.append("s^2+1 (poles on the axis) should not be stable")
if call("is_stable", call("tf", [1], [1, -1])) is not False:
    failures.append("s-1 should be unstable")

# ---- Bode -------------------------------------------------------------------------
b = call("bode", g1, 0.01, 100, 5)  # w = 0.01, 0.1, 1, 10, 100
near("bode w", b["w"], [0.01, 0.1, 1, 10, 100], 1e-12)
near("bode dB at w=1", b["magnitude_db"][2], -10 * math.log10(2), 1e-9)
near("bode phase at w=1", b["phase_deg"][2], -45, 1e-9)
b3 = call("bode", call("tf", [1], [1, 3, 3, 1]), 0.01, 100, 101)
if not all(b3["phase_deg"][i] > b3["phase_deg"][i + 1] for i in range(100)):
    failures.append("phase of 1/(s+1)^3 should fall smoothly (unwrapped)")
near("phase of 1/(s+1)^3 at high w", b3["phase_deg"][-1], -270 + 3 * math.degrees(math.atan(0.01)), 1e-6)
nmp = call("bode", call("tf", [-1, 1], [1, 1]), 0.001, 1000, 3)
near("non-minimum phase", [nmp["phase_deg"][0], nmp["phase_deg"][-1]], [-0.1146, -179.8854], 1e-4)

# ---- PID and direct feedthrough ---------------------------------------------------
pid = call("pid", 2, 1, 0.5)
near("pid num", pid["num"], [0.5, 2, 1])
near("pid den", pid["den"], [1, 0])
pidf = call("pid", 2, 1, 0.5, 10)
near("filtered pid num", pidf["num"], [7, 21, 10])
near("filtered pid den", pidf["den"], [1, 10, 0])
near("p only", call("pid", 3, 0, 0)["num"], [3])
loop = call("feedback", call("series", pidf, call("tf", [1], [1, 2, 1])))
near("pid loop dc gain", call("dc_gain", loop), 1, 1e-12)
near("pid loop settles", call("step", loop, 30)["y"][-1], 1, 1e-4)
# (s + 2) / (s + 1): y(t) = 2 - e^-t, starts at 1 (direct feedthrough).
lead = call("step", call("tf", [1, 2], [1, 1]), 3, 300)
near("feedthrough y(0)", lead["y"][0], 1, 1e-12)
near("feedthrough y(1)", at(lead, 1), 2 - math.exp(-1), 1e-10)
near("static gain", call("step", 4, 1, 2)["y"], [4, 4, 4])

# ---- arbitrary input: sine through 1/(s+1) -----------------------------------------
r = call("response", g1, math.sin, 20, 2000)
t = 20
want = (math.sin(t) - math.cos(t) + math.exp(-t)) / 2
near("sine response at t=20", r["y"][-1], want, 1e-5)
ramp = call("response", g1, [0.1 * k for k in range(101)], 10)
near("ramp response", ramp["y"][-1], 10 - 1 + math.exp(-10), 1e-9)
# A stiff system: poles at -1 and -1000 (a fixed-step solver would blow up at h = 0.01).
stiff = call("step", call("tf", [1000], [1, 1001, 1000]), 10, 1000)
near("stiff step", stiff["y"][-1], 1 - (1000 * math.exp(-10) - math.exp(-10000)) / 999, 1e-9)

# ---- bad input gives BranLang errors, never Python exceptions ----------------------
bad = [
    ("improper step", lambda: call("step", pid, 5)),
    ("text system", lambda: call("poles", "abc")),
    ("empty den", lambda: call("tf", [1], [])),
    ("zero den", lambda: call("tf", [1], [0, 0])),
    ("text coefficient", lambda: call("tf", [1, "a"], [1])),
    ("t_end 0", lambda: call("step", g1, 0)),
    ("steps 0", lambda: call("step", g1, 1, 0)),
    ("integrator dc", lambda: call("dc_gain", call("tf", [1], [1, 0]))),
    ("bode range", lambda: call("bode", g1, 10, 1)),
    ("step_info bad", lambda: call("step_info", [1, 2])),
    ("step_info zero", lambda: call("step_info", {"t": [0, 1, 2], "y": [0, 0, 0]})),
    ("feedback sign", lambda: call("feedback", g1, 1, 2)),
    ("series one", lambda: call("series", g1)),
    ("unstable blows up", lambda: call("step", call("tf", [1], [1, -100]), 100)),
    ("response bad input", lambda: call("response", g1, "x", 1)),
    ("response length", lambda: call("response", g1, [1, 2, 3], 1, 5)),
    ("too many args", lambda: call("poles", g1, g1)),
]
for label, fn in bad:
    error(label, fn)

# ---- the manifest ------------------------------------------------------------------
for alias, original in MANIFEST["aliases"].items():
    if original not in C:
        failures.append(f"alias {alias} -> unknown member {original}")
listed = {item["call"].split("(")[0] for item in MANIFEST["reference"]}
for member in C:
    if f"control.{member}" not in listed:
        failures.append(f"control.{member} has no reference entry")

# ---- stability margins: every result must be what it says, also for slow, fast and lightly damped systems ----
def g_at(system, w):
    top = bottom = 0
    for c in system["num"]: top = top * 1j * w + c
    for c in system["den"]: bottom = bottom * 1j * w + c
    return top / bottom


for num, den, gain, phase in (([1], [1, 3, 2, 0], 6, 53.4107862), ([2], [1, -1], 0.5, 60), ([1], [1, 0, 0], None, 0),
                              ([1], [1, 1], None, None), ([-0.5], [1], 2, None), ([5], [1, 1], None, 101.5369590),
                              ([3], [1e-9, 3e-6, 3e-3, 1], 8 / 3, 41.6903261), ([1], [1e9, 3e6, 2e3, 0], 6, 53.4107862)):
    found = call("margin", call("tf", num, den))
    for what, want in (("gain_margin", gain), ("phase_margin", phase)):
        if want is None and found[what] is not None:
            failures.append(f"margin {num} {den}: {what} should be null, not {found[what]}")
        elif want is not None:
            near(f"margin {num} {den} {what}", found[what], want, 1e-7)
    if found["gain_margin"] is not None:
        near(f"margin {num} {den}: -180 degrees", g_at(call("tf", num, den), found["w_phase_180"]) * found["gain_margin"], -1, 1e-6)
    if found["phase_margin"] is not None:
        near(f"margin {num} {den}: gain 1", abs(g_at(call("tf", num, den), found["w_gain_1"])), 1, 1e-7)
# With the gain margin as extra gain the closed loop is exactly at the limit: poles on the imaginary axis.
for factor, stable in ((5.99, True), (6.01, False)):
    if call("margin", call("tf", [factor], [1, 3, 2, 0]))["stable"] is not stable:
        failures.append(f"margin: a gain of {factor} should be stable: {stable}")
if "always 0" not in (error("margin of 0", lambda: call("margin", call("tf", [0], [1, 1]))) or ""):
    failures.append("margin of a system that is always 0: no clear error")

if failures:
    print("control checks FAILED:")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("control checks passed.")
