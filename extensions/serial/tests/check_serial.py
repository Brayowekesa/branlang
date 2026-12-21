# extensions/serial/tests/check_serial.py - Python checks for the serial extension.
# Loads the extension through the real loader (extensions.load_extension) and checks what the golden
# tests cannot: the real-port code path (with pyserial's "loop://" port, when pyserial is installed),
# the message when pyserial is missing, real ports refused in safe mode, and that safe mode blocks
# `import "serial"` on both engines.
# Run: python extensions/serial/tests/check_serial.py   (exit code 0 = all passed)
import json
import os
import sys
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent
ROOT = EXT.parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("BRANLANG_ALLOW_CAPABILITIES", None)

from branlang import extensions  # noqa: E402
from branlang import sandbox  # noqa: E402
from branlang import stdlib  # noqa: E402


class Error(Exception):
    pass


failures = []
CHECKS = [0]


def check(label, condition, detail=""):
    CHECKS[0] += 1
    if not condition:
        failures.append(f"{label}: {detail}")


def load():
    return extensions.load_extension("serial", Error, lambda f, args: f(*args), callable)


def call(members, name, *args):
    return members[name](list(args))


def error_text(label, fn):
    """The BranLang error text fn raises; a Python exception escaping is a failure."""
    try:
        fn()
    except Error as e:
        return str(e)
    except Exception as e:
        failures.append(f"{label}: Python {type(e).__name__} escaped: {e}")
        return None
    failures.append(f"{label}: expected an error")
    return None


S = load()

# ---- the manifest: every member and alias is listed -----------------------------
MANIFEST = json.loads((EXT / "extension.json").read_text(encoding="utf-8"))
check("capabilities", MANIFEST["capabilities"] == ["hardware"] and MANIFEST["requires"] == [], repr(MANIFEST))
listed = set()
for item in MANIFEST["reference"]:
    for text in [item["call"], *item.get("aka", [])]:
        listed.add(text.split("(")[0])
for member in S:
    check(f"reference lists serial.{member}", f"serial.{member}" in listed)

# ---- without pyserial: a clear pip message, and ports() is empty ------------------
saved = {name: mod for name, mod in sys.modules.items() if name == "serial" or name.startswith("serial.")}
for name in saved:
    del sys.modules[name]
sys.modules["serial"] = None  # makes `import serial` raise ImportError
try:
    got = error_text("pyserial missing", lambda: call(S, "connect", "COM3"))
    check("pyserial missing message", got == "Talking to a real serial port needs the Python package 'pyserial'. "
          "Install it with: pip install pyserial", repr(got))
    check("ports() without pyserial", call(S, "ports") == [], repr(call(S, "ports")))
    check("simulators need no pyserial", call(S, "connect", "sim")["kind"] == "multimeter")
    got = error_text("network URL", lambda: call(S, "connect", "socket://localhost:5025"))
    check("network URLs are refused", got is not None and "is not a serial port" in got, repr(got))
finally:
    del sys.modules["serial"]
    sys.modules.update(saved)

# ---- safe mode, defence in depth: real ports refused even if the extension loads ----
module = extensions._import_entry(extensions.find_extension("serial"))
safe_members = module.build(stdlib.ModuleContext(Error, lambda f, a: f(*a), callable,
                                                 extension_dir=str(EXT), safe_mode=True))
got = error_text("safe mode real port", lambda: call(safe_members, "connect", "/dev/ttyUSB0"))
check("safe mode refuses real ports", got is not None and "safe mode" in got, repr(got))
check("safe mode keeps simulators", call(safe_members, "connect", "sim:echo")["kind"] == "echo")
check("safe mode lists no ports", call(safe_members, "ports") == [])

# ---- safe mode blocks import "serial" on both engines ------------------------------
BLOCKED = "The 'serial' extension uses hardware, which is turned off in the web playground (safe mode)."
for engine in ("vm", "ast"):
    result = sandbox.run_safely('import "serial"', engine=engine)
    check(f"{engine}: safe mode blocks the import", result["error"] == f"BranLang Error (line 1): {BLOCKED}",
          repr(result))
    result = sandbox.run_safely('try:\n    import "serial"\ncatch e:\n    show(e)', engine=engine)
    check(f"{engine}: the block can be caught", result["output"] == BLOCKED + "\n", repr(result))
check("safe mode is off again", not stdlib.is_safe_mode())

# ---- the real-port code path, with pyserial's loopback port -------------------------
try:
    import serial as pyserial
    have_pyserial = hasattr(pyserial, "serial_for_url")
except ImportError:
    have_pyserial = False

if have_pyserial:
    S = load()
    port = call(S, "connect", "loop://", {"timeout": 0.2, "baud": 19200})
    check("real device fields", port["kind"] == "port" and port["target"] == "loop://" and port["simulated"] is False
          and port["baud"] == 19200 and port["open"] is True, repr(port))
    call(S, "write", port, "hello")
    call(S, "send", port, "world")
    check("write / read_line", call(S, "read_line", port) == "hello", "")
    check("send / readline", call(S, "readline", port) == "world", "")
    got = error_text("timeout", lambda: call(S, "read_line", port))
    check("timeout message", got == "The device at loop:// did not answer within 0.2 seconds.", repr(got))
    call(S, "write", port, "stale line")  # ask() must not take an old line as the reply
    check("ask", call(S, "ask", port, "*IDN?") == "*IDN?", "")
    check("query", call(S, "query", port, "MEAS?") == "MEAS?", "")
    check("identify", call(S, "identify", port) == "*IDN?", "")
    check("idn", call(S, "idn", port) == "*IDN?", "")
    check("ask_number", call(S, "ask_number", port, "+4.998123E+00") == 4.998123, "")
    check("query_number integer", call(S, "query_number", port, "7") == 7, "")
    got = error_text("not a number", lambda: call(S, "ask_number", port, "OK"))
    check("not a number", got == 'The reply "OK" from the device at loop:// is not a number.', repr(got))
    check("ports() is a list of text", isinstance(call(S, "ports"), list)
          and all(isinstance(p, str) for p in call(S, "ports")), "")
    call(S, "close", port)
    check("closed", port["open"] is False, "")
    got = error_text("closed device", lambda: call(S, "write", port, "x"))
    check("closed device message", got == "The device at loop:// is closed. Open it again with serial.connect(...).",
          repr(got))

    crlf = call(S, "connect", "loop://", {"newline": "\r\n", "timeout": 1})
    call(S, "write", crlf, "a")
    check("custom newline", call(S, "read_line", crlf) == "a", "")
    got = error_text("timeout 1 s", lambda: call(S, "read_line", crlf))
    check("timeout message, 1 second", got == "The device at loop:// did not answer within 1 second.", repr(got))
    call(S, "close", crlf)

    missing = "/dev/branlang_no_such_port" if os.name != "nt" else "COM250"
    got = error_text("missing port", lambda: call(S, "connect", missing))
    check("a port that does not exist", got == f"Could not open the serial port {missing}. Check the name with "
          "serial.ports(), and that no other program is using the port.", repr(got))
    real_part = "real-port checks with pyserial's loop:// ran"
else:
    real_part = "real-port checks SKIPPED (pyserial is not installed; pip install pyserial to run them)"

if failures:
    print(f"serial checks FAILED ({len(failures)} problems):")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print(f"serial checks passed ({CHECKS[0]} checks); {real_part}.")
