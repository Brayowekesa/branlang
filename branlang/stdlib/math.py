# stdlib/math.py - `import "math"`: constants, functions and complex numbers.
#
#   import "math"
#   show(math.sqrt(16), math.sin(math.pi / 2))   # 4.0 1.0  (angles in radians)
#   mem z = 4 + 3 * math.j                        # complex number: 4+3j
#   show(math.mag(z), math.phase_deg(z))          # 5.0 36.869897645844
#   show(math.random_int(1, 6))                   # a random whole number from 1 to 6
import cmath
import math

from .. import stdlib
from . import _check as check
from . import _fourier
from ._complex import Complex, clean


def build(ctx):
    E = ctx.Error

    def not_an_array(full, x, what):
        if isinstance(x, list):
            raise E(f"{full}(): {what} must be a number, not an array. For every item of an array, use map, "
                    f"like: map(items, {full})")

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
            not_an_array(full, x, "the argument")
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

    def sqrt(x):
        try:
            return math.sqrt(x)
        except OverflowError:  # a whole number over 1.8e308, such as 10 ** 400: its root 1e200 is not too large
            k = x.bit_length() // 2 - 64
            return math.ldexp(math.sqrt(x >> 2 * k), k)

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
        not_an_array("math.log", x, "x")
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
        if abs(stop - start) * (n - 1) > 1e308:  # (stop - start) * i would be too large
            return [start + (stop - start) * (i / (n - 1)) for i in range(n - 1)] + [float(stop)]
        return [start + (stop - start) * i / (n - 1) for i in range(n - 1)] + [float(stop)]

    # ---- random numbers: one series per program run (stdlib.random_numbers) ----
    def random_range(name, args, kind):
        """The limits (low, high) of math.random and math.random_int."""
        low, high = kind(E, name, args[0], "low"), kind(E, name, args[1], "high")
        if any(isinstance(v, float) and not math.isfinite(v) for v in (low, high)):
            raise E(f"{name}(): low and high must be ordinary numbers, not infinity or nan.")
        if low > high:
            raise E(f"{name}(): low ({check.fmt(low)}) is bigger than high ({check.fmt(high)}). Write the smaller number first.")
        return low, high

    def _random(args):
        if not args:
            return stdlib.random_numbers().random()
        if len(args) != 2:
            raise E("math.random() takes nothing (a number from 0 to 1) or two numbers: math.random(low, high), but got "
                    f"{check.plural(len(args), 'argument')}. For a whole number, use math.random_int(1, 6).")
        low, high = random_range("math.random", args, check.real)
        part = stdlib.random_numbers().random()
        if high - low == math.inf:
            return low * (1 - part) + high * part
        return float(low + (high - low) * part)

    def _random_int(args):
        check.count(E, "math.random_int", args, 2, "two whole numbers: math.random_int(low, high)")
        low, high = random_range("math.random_int", args, check.integer)
        return stdlib.random_numbers().randint(low, high)

    def _random_normal(args):
        check.count(E, "math.random_normal", args, 2, "two numbers: math.random_normal(mean, spread)")
        mean, spread = (check.real(E, "math.random_normal", v, what) for v, what in zip(args, ("mean", "spread")))
        if not (math.isfinite(mean) and math.isfinite(spread)):
            raise E("math.random_normal(): mean and spread must be ordinary numbers, not infinity or nan.")
        if spread < 0:
            raise E(f"math.random_normal(): spread can't be negative, but it is {check.fmt(spread)}.")
        return float(stdlib.random_numbers().gauss(mean, spread))

    def pick_from(name, args):
        check.count(E, name, args, 1, "one array")
        if not isinstance(args[0], list):
            raise E(f"{name}(): the argument must be an array, not {check.show_value(args[0])}.")
        return args[0]

    def _random_pick(args):
        items = pick_from("math.random_pick", args)
        if not items:
            raise E("math.random_pick(): the array is empty, so there is nothing to pick.")
        return items[stdlib.random_numbers().randint(0, len(items) - 1)]

    def _random_shuffle(args):
        mixed = pick_from("math.random_shuffle", args)[:]
        for i in range(len(mixed) - 1, 0, -1):
            k = stdlib.random_numbers().randint(0, i)
            mixed[i], mixed[k] = mixed[k], mixed[i]
        return mixed

    def _random_seed(args):
        check.count(E, "math.random_seed", args, 1, "one whole number: math.random_seed(1)")
        stdlib.random_numbers().seed(check.integer(E, "math.random_seed", args[0], "the seed"))
        return None

    # ---- Fourier transforms ----
    def signal(name, args):
        check.count(E, name, args, 1, "one array of numbers")
        if not isinstance(args[0], list) or not args[0]:
            what = "an empty one" if args[0] == [] else check.show_value(args[0])
            raise E(f"{name}(): the argument must be an array of numbers, not {what}.")
        for i, v in enumerate(args[0]):
            if not check.is_scalar(v):
                raise E(f"{name}(): every item must be a number, but item {i} is {check.show_value(v)}.")
            if not isinstance(v, int) and not cmath.isfinite(v) or abs(v) > 1e290:
                raise E(f"{name}(): every item must be an ordinary number, but item {i} is not.")
        return args[0]

    def _fft(args):
        return _fourier.tidy(_fourier.fft(signal("math.fft", args)))

    def _inverse_fft(args):
        values = signal("math.inverse_fft", args)
        result = _fourier.tidy([v / len(values) for v in _fourier.fft(values, 1)])
        return [v.real for v in result] if all(v.imag == 0 for v in result) else result

    # ---- tables of values ----
    def axis(name, values, what):
        """The x values of a table, which must go up (or down) all the way."""
        numbers = check.real_list(E, name, values, what, 2)
        if not all(math.isfinite(v) for v in numbers):
            raise E(f"{name}(): {what} must contain ordinary numbers, not infinity or nan.")
        up = numbers[0] < numbers[1]
        for i, (a, b) in enumerate(zip(numbers, numbers[1:])):
            if a == b or (a < b) != up:
                raise E(f"{name}(): {what} must go up (or down) all the way, but after {check.fmt(a)} comes {check.fmt(b)} "
                        f"(item {i + 1}).")
        return numbers

    def find(name, numbers, v, what):
        """(i, part): v lies between items i and i + 1, `part` of the way."""
        low, high = sorted((numbers[0], numbers[-1]))
        if not low <= v <= high:  # also nan
            raise E(f"{name}(): {check.fmt(v)} is outside the table: {what} goes from {check.fmt(low)} to {check.fmt(high)}.")
        first, last = 0, len(numbers) - 1
        while last - first > 1:
            middle = (first + last) // 2
            if (numbers[middle] <= v) == (numbers[0] < numbers[-1]) or numbers[middle] == v:
                first = middle
            else:
                last = middle
        return first, (v - numbers[first]) / (numbers[last] - numbers[first])

    def between(a, b, part):
        if part == 0 or a == b:
            return a
        return b if part == 1 else a * (1 - part) + b * part

    def _interpolate(args):
        name = "math.interpolate"
        check.count(E, name, args, 3, "the x values and y values of a table and an x: math.interpolate(xs, ys, x)")
        xs, ys = axis(name, args[0], "xs"), check.real_list(E, name, args[1], "ys")
        if len(xs) != len(ys):
            raise E(f"{name}(): xs and ys must have the same length, but xs has {len(xs)} values and ys has {len(ys)}.")
        def at(x):
            i, part = find(name, xs, check.real(E, name, x, "x"), "xs")
            return clean(between(ys[i], ys[i + 1], part))
        return [at(x) for x in args[2]] if isinstance(args[2], list) else at(args[2])

    def _interpolate_grid(args):
        name = "math.interpolate_grid"
        check.count(E, name, args, 5, "a table with two inputs: math.interpolate_grid(rows, columns, table, row, column)")
        rows, columns, table = axis(name, args[0], "rows"), axis(name, args[1], "columns"), args[2]
        if not isinstance(table, list) or len(table) != len(rows):
            got = f"{len(table)}" if isinstance(table, list) else check.show_value(table)
            raise E(f"{name}(): the table must be an array with one row for each of the {len(rows)} values of rows, not {got}.")
        r, down = find(name, rows, check.real(E, name, args[3], "row"), "rows")
        c, along = find(name, columns, check.real(E, name, args[4], "column"), "columns")
        ends = []
        for k in ((r,) if down == 0 else (r + 1,) if down == 1 else (r, r + 1)):
            row = table[k]
            if not isinstance(row, list) or len(row) != len(columns):
                got = check.plural(len(row), "value") if isinstance(row, list) else check.show_value(row)
                raise E(f"{name}(): every row of the table needs {len(columns)} values, one for each of columns, but row {k} "
                        f"{'has' if isinstance(row, list) else 'is'} {got}.")
            used = (c,) if along == 0 else (c + 1,) if along == 1 else (c, c + 1)
            for j in used:
                if not check.is_real(row[j]):
                    raise E(f"{name}(): the table needs a number at row {k}, column {j}, but it has {check.show_value(row[j])}.")
            ends.append(between(row[used[0]], row[used[-1]], along))
        return clean(between(ends[0], ends[-1], down))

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
        "sqrt": real_fn("sqrt", sqrt, domain=sqrt_domain),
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
        "random": _random, "random_int": _random_int, "random_normal": _random_normal, "random_seed": _random_seed,
        "random_pick": _random_pick, "random_shuffle": _random_shuffle,
        "fft": _fft, "inverse_fft": _inverse_fft,
        "interpolate": _interpolate, "interpolate_grid": _interpolate_grid,
        "clamp": _clamp,
        "complex": _complex,
        "re": _re, "im": _im, "mag": _mag, "phase": _phase, "phase_deg": _phase_deg,
        "polar": _polar, "conj": _conj, "csqrt": _csqrt,
    }
