# stdlib/math.py - `import "math"`: constants, functions and complex numbers.
#
#   import "math"
#   show(math.sqrt(16), math.sin(math.pi / 2))   # 4.0 1.0  (angles in radians)
#   mem z = 4 + 3 * math.j                        # complex number: 4+3j
#   show(math.mag(z), math.phase_deg(z))          # 5.0 36.869897645844
import cmath
import math

from . import _check as check
from ._complex import Complex, clean


def build(ctx):
    E = ctx.Error

    def real_fn(name, py_fn, complex_fn=None, domain=None, result=None):
        """A one-argument function. domain(x) returns an error message for bad input, or None.
        complex_fn handles complex input (e.g. math.exp(j * theta))."""
        full = f"math.{name}"

        def run(args):
            check.count(E, full, args, 1, "one number")
            x = args[0]
            if complex_fn is not None and isinstance(x, complex):
                try:
                    return clean(Complex(complex_fn(x)))
                except OverflowError:
                    raise E(f"{full}(): the result is too large to represent ({full}({x})).") from None
            check.real(E, full, x, "the argument")
            if domain is not None:
                problem = domain(x)
                if problem:
                    raise E(f"{full}(): {problem}")
            try:
                value = py_fn(x)
            except OverflowError:
                raise E(f"{full}(): the result is too large to represent ({full}({check.fmt(x)})).") from None
            return result(value) if result else value
        return run

    def trig(py_fn):
        """sin/cos/tan rounded to 12 significant digits, so sin(pi / 6) is 0.5 and sin(pi) is 0
        (math.pi is not exactly pi, which leaves tiny noise such as 1.2e-16)."""
        def run(x):
            value = py_fn(x)
            # (At most 1e-5: for a huge x the noise bound passes 1, but the float x still has one right sine.)
            if abs(x) >= 1 and abs(value) < min(4e-16 * abs(x), 1e-5):
                return 0.0
            return clean(value)
        return run

    def sqrt_domain(x):
        if x < 0:
            return (f"cannot take the square root of a negative number ({check.fmt(x)}). "
                    "Use math.csqrt(x) for a complex result.")

    def log_domain(x):
        if x <= 0:
            return f"the logarithm is only defined for positive numbers, but got {check.fmt(x)}."

    def unit_domain(x):
        if not -1 <= x <= 1:
            return f"the input must be between -1 and 1, but got {check.fmt(x)}."

    def nan_domain(x):
        if math.isnan(x):
            return "nan (not a number) cannot be rounded to a whole number."

    def cbrt(x):
        if x == 0:
            return 0.0
        if not math.isfinite(x):
            return x
        root = math.copysign(abs(x) ** (1 / 3), x)
        nearest = round(root)
        return float(nearest) if nearest ** 3 == x else root

    def _log(args):
        check.count(E, "math.log", args, (1, 2), "a number and an optional base: math.log(x) or math.log(x, base)")
        x = args[0]
        if len(args) == 1 and isinstance(x, complex):
            return clean(Complex(cmath.log(x)))
        check.real(E, "math.log", x, "x")
        problem = log_domain(x)
        if problem:
            raise E(f"math.log(): {problem}")
        if len(args) == 1:
            return math.log(x)
        base = check.real(E, "math.log", args[1], "the base")
        if base <= 0 or base == 1:
            raise E(f"math.log(): the base must be positive and not 1, but got {check.fmt(base)}.")
        if base == 10:
            return clean(math.log10(x))
        if base == 2:
            return clean(math.log2(x))
        return clean(math.log(x) / math.log(base))

    def _atan2(args):
        check.count(E, "math.atan2", args, 2, "two numbers: math.atan2(y, x)")
        y = check.real(E, "math.atan2", args[0], "y")
        x = check.real(E, "math.atan2", args[1], "x")
        return math.atan2(y, x)

    def _hypot(args):
        if not args:
            raise E("math.hypot() takes one or more numbers, e.g. math.hypot(3, 4).")
        for i, v in enumerate(args):
            check.real(E, "math.hypot", v, f"argument {i + 1}")
        return math.hypot(*args)

    def _factorial(args):
        check.count(E, "math.factorial", args, 1, "one whole number")
        n = check.integer(E, "math.factorial", args[0], "n", minimum=0)
        if n > 10000:
            raise E(f"math.factorial(): n is too large ({check.fmt(n)}); the limit is 10000.")
        return math.factorial(n)

    def int_reducer(name, py_fn):
        full = f"math.{name}"

        def run(args):
            if len(args) == 1 and isinstance(args[0], list):
                args = args[0]
            if len(args) < 2:
                raise E(f"{full}() takes two or more whole numbers, e.g. {full}(12, 18).")
            values = [check.integer(E, full, v, f"argument {i + 1}") for i, v in enumerate(args)]
            return py_fn(*values)
        return run

    def _lcm(*values):
        result = values[0]
        for v in values[1:]:
            result = abs(result * v) // math.gcd(result, v) if result and v else 0
        return result

    def _linspace(args):
        check.count(E, "math.linspace", args, 3, "three arguments: math.linspace(start, stop, n)")
        start = check.real(E, "math.linspace", args[0], "start")
        stop = check.real(E, "math.linspace", args[1], "stop")
        n = check.integer(E, "math.linspace", args[2], "n (the number of points)", minimum=1)
        if not (math.isfinite(start) and math.isfinite(stop) and math.isfinite(stop - start)):
            raise E("math.linspace(): start and stop must be finite numbers"
                    f"{', and not so far apart' if math.isfinite(start) and math.isfinite(stop) else ''}.")
        if n == 1:
            return [float(start)]
        return [start + (stop - start) * i / (n - 1) for i in range(n - 1)] + [float(stop)]

    def _clamp(args):
        check.count(E, "math.clamp", args, 3, "three numbers: math.clamp(x, low, high)")
        x = check.real(E, "math.clamp", args[0], "x")
        lo = check.real(E, "math.clamp", args[1], "low")
        hi = check.real(E, "math.clamp", args[2], "high")
        if lo > hi:
            raise E(f"math.clamp(): low ({check.fmt(lo)}) must not be greater than high ({check.fmt(hi)}).")
        return min(max(x, lo), hi)

    # ---- complex numbers ----------------------------------------------------
    def _complex(args):
        check.count(E, "math.complex", args, (1, 2), "a real part and an imaginary part: math.complex(re, im)")
        re = check.real(E, "math.complex", args[0], "the real part")
        im = check.real(E, "math.complex", args[1], "the imaginary part") if len(args) == 2 else 0
        return Complex(re, im)

    def one_scalar(name, args):
        full = f"math.{name}"
        check.count(E, full, args, 1, "one number")
        return check.scalar(E, full, args[0], "the argument")

    def _re(args):
        z = one_scalar("re", args)
        return z.real if isinstance(z, complex) else z

    def _im(args):
        z = one_scalar("im", args)
        return z.imag if isinstance(z, complex) else 0

    def _mag(args):
        return abs(one_scalar("mag", args))

    def _phase(args):
        return cmath.phase(one_scalar("phase", args))

    def _phase_deg(args):
        return clean(math.degrees(cmath.phase(one_scalar("phase_deg", args))))

    def cos_sin_deg(angle):
        """cos and sin of an angle in degrees, exact at multiples of 90."""
        quarter = angle / 90
        if quarter == int(quarter):
            return ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))[int(quarter) % 4]
        r = math.radians(angle)
        return math.cos(r), math.sin(r)

    def _polar(args):
        check.count(E, "math.polar", args, 2, "a magnitude and an angle in degrees: math.polar(mag, angle_deg)")
        mag = check.real(E, "math.polar", args[0], "the magnitude")
        angle = check.real(E, "math.polar", args[1], "the angle")
        if not math.isfinite(angle):
            raise E(f"math.polar(): the angle must be a finite number, but it is {check.fmt(angle)}.")
        c, s = cos_sin_deg(angle)
        return clean(Complex(mag * c, mag * s))

    def _conj(args):
        z = one_scalar("conj", args)
        return Complex(z).conjugate() if isinstance(z, complex) else z

    def _csqrt(args):
        z = one_scalar("csqrt", args)
        return clean(Complex(cmath.sqrt(z)))

    def _deg(args):
        check.count(E, "math.deg", args, 1, "one angle in radians")
        return clean(math.degrees(check.real(E, "math.deg", args[0], "the angle")))

    def _rad(args):
        check.count(E, "math.rad", args, 1, "one angle in degrees")
        return math.radians(check.real(E, "math.rad", args[0], "the angle"))

    return {
        "pi": math.pi, "e": math.e, "tau": math.tau, "inf": math.inf,
        "j": Complex(0, 1),
        "sqrt": real_fn("sqrt", math.sqrt, domain=sqrt_domain),
        "cbrt": real_fn("cbrt", cbrt),
        "sin": real_fn("sin", trig(math.sin), cmath.sin),
        "cos": real_fn("cos", trig(math.cos), cmath.cos),
        "tan": real_fn("tan", trig(math.tan), cmath.tan),
        "asin": real_fn("asin", math.asin, domain=unit_domain),
        "acos": real_fn("acos", math.acos, domain=unit_domain),
        "atan": real_fn("atan", math.atan),
        "atan2": _atan2,
        "sinh": real_fn("sinh", math.sinh, cmath.sinh),
        "cosh": real_fn("cosh", math.cosh, cmath.cosh),
        "tanh": real_fn("tanh", math.tanh, cmath.tanh),
        "exp": real_fn("exp", math.exp, cmath.exp),
        "log": _log,
        "log10": real_fn("log10", math.log10, domain=log_domain),
        "log2": real_fn("log2", math.log2, domain=log_domain),
        "floor": real_fn("floor", math.floor, domain=nan_domain),
        "ceil": real_fn("ceil", math.ceil, domain=nan_domain),
        "deg": _deg, "rad": _rad,
        "hypot": _hypot,
        "factorial": _factorial,
        "gcd": int_reducer("gcd", math.gcd),
        "lcm": int_reducer("lcm", _lcm),
        "linspace": _linspace,
        "clamp": _clamp,
        "complex": _complex,
        "re": _re, "im": _im, "mag": _mag, "phase": _phase, "phase_deg": _phase_deg,
        "polar": _polar, "conj": _conj, "csqrt": _csqrt,
    }
