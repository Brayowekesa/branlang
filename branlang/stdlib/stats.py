# stdlib/stats.py - `import "stats"`: descriptive statistics and line fitting.
#
#   import "stats"
#   mem data = [2, 4, 4, 4, 5, 5, 7, 9]
#   show(stats.mean(data), stats.std(data))   # 5.0 2.0
#   show(stats.std(data, true))               # sample standard deviation (divides by n - 1)
#
# variance and std are POPULATION statistics (divide by n) unless the optional
# second argument is true (sample statistics, divide by n - 1).
# Float results are rounded to 12 significant digits to hide floating-point noise.
import math
import re

from .. import stdlib
from . import _check as check
from . import _fit
from . import _fourier
from ._complex import clean


def build(ctx):
    E = ctx.Error

    def data_arg(name, args, extra=0, usage=None, min_len=1):
        full = f"stats.{name}"
        check.count(E, full, args, (1, 1 + extra) if extra else 1, usage or "one array of numbers")
        return full, check.real_list(E, full, args[0], "data", min_len)

    def sample_flag(full, args):
        if len(args) < 2:
            return False
        if not isinstance(args[1], bool):
            raise E(f"{full}(): the second argument must be true (sample) or false (population), "
                    f"not {check.show_value(args[1])}.")
        return args[1]

    def total(xs):
        """math.fsum, with plain-English errors."""
        try:
            return math.fsum(xs)
        except OverflowError:
            raise E("stats: the numbers are too large to add up.") from None
        except ValueError:
            raise E("stats: the data contains both inf and -inf, so its total is undefined.") from None

    def mean(xs):
        return total(xs) / len(xs)

    def deviations(xs):
        """Each value minus the mean. The first value is subtracted before averaging, so equal values
        give exactly 0 (not 1e-17) and big whole numbers such as nanosecond times keep all their digits."""
        shifted = [x - xs[0] for x in xs]
        m = mean(shifted)
        return [x - m for x in shifted]

    def scaled_deviations(xs):
        """(deviations / 2^k, k). k is 0, except for very large or very small numbers: their squares
        would be too large, or 0 (1e-200 squared)."""
        k = 0
        if all(math.isfinite(x) for x in xs if isinstance(x, float)):
            if any(isinstance(x, float) and abs(x) > 1e150 for x in xs):
                k = 1000
                xs = [math.ldexp(x, -k) for x in xs]
            ds = deviations(xs)
            size = max(abs(d) for d in ds)
            if size and not 1e-140 < size < 1e140:
                more = math.frexp(size)[1]
                return [math.ldexp(d, -more) for d in ds], k + more
            return ds, k
        return deviations(xs), k

    def variance(full, xs, sample):
        """(v, k) for the variance v * 4^k."""
        if sample and len(xs) < 2:
            raise E(f"{full}(): the sample version needs at least 2 numbers, but data has {len(xs)}.")
        ds, k = scaled_deviations(xs)
        return math.fsum(d ** 2 for d in ds) / (len(xs) - 1 if sample else len(xs)), k

    def ordered(name, args):
        """The data for a function that compares the values: nan has no place in an order."""
        full, xs = data_arg(name, args)
        no_nan(full, xs)
        return xs

    def no_nan(full, xs):
        for i, x in enumerate(xs):
            if x != x:
                raise E(f"{full}(): data must not contain nan (not a number), but item {i} is nan.")

    def _sum(args):
        full = "stats.sum"
        check.count(E, full, args, 1, "one array of numbers")
        xs = check.real_list(E, full, args[0], "data", 0)
        if all(isinstance(x, int) for x in xs):
            return sum(xs)
        return clean(total(xs))

    def _mean(args):
        _, xs = data_arg("mean", args)
        return clean(mean(xs))

    def _median(args):
        xs = ordered("median", args)
        xs.sort()
        mid = len(xs) // 2
        if len(xs) % 2:
            return xs[mid]
        middle = (xs[mid - 1] + xs[mid]) / 2
        if math.isinf(middle):  # the sum of two numbers like 1e308 is too large
            middle = xs[mid - 1] / 2 + xs[mid] / 2
        return clean(middle)

    def _mode(args):
        xs = ordered("mode", args)
        counts = {}
        for x in xs:
            counts[x] = counts.get(x, 0) + 1
        best = max(counts.values())
        return min(x for x, n in counts.items() if n == best)  # ties: the smallest value

    def _variance(args):
        full, xs = data_arg("variance", args, 1, "an array of numbers and an optional true for the sample variance")
        v, k = variance(full, xs, sample_flag(full, args))
        return clean(math.ldexp(v, 2 * k))

    def _std(args):
        full, xs = data_arg("std", args, 1, "an array of numbers and an optional true for the sample standard deviation")
        v, k = variance(full, xs, sample_flag(full, args))
        return clean(math.ldexp(math.sqrt(v), k))

    def _min(args):
        xs = ordered("min", args)
        return min(xs)

    def _max(args):
        xs = ordered("max", args)
        return max(xs)

    def _range(args):
        xs = ordered("range", args)
        return clean(max(xs) - min(xs))

    def _percentile(args):
        full = "stats.percentile"
        check.count(E, full, args, 2, "an array of numbers and a percentage: stats.percentile(data, p) with p from 0 to 100")
        xs = check.real_list(E, full, args[0], "data")
        no_nan(full, xs)
        xs.sort()
        p = check.real(E, full, args[1], "p")
        if not 0 <= p <= 100:
            raise E(f"{full}(): p must be between 0 and 100, but got {check.fmt(p)}.")
        # Linear interpolation between closest ranks (the default in numpy, Excel PERCENTILE.INC).
        pos = (len(xs) - 1) * p / 100
        lo = math.floor(pos)
        hi = min(lo + 1, len(xs) - 1)
        if pos == lo:
            return xs[lo]
        if xs[hi] == xs[lo] or math.isinf(xs[hi] - xs[lo]):  # inf - inf has no value, and 1e308 - -1e308 is too large
            return clean(xs[lo] * (lo + 1 - pos) + xs[hi] * (pos - lo))
        return clean(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo))

    def pair(name, args, usage):
        full = f"stats.{name}"
        check.count(E, full, args, 2, usage)
        xs = check.real_list(E, full, args[0], "x", 2)
        ys = check.real_list(E, full, args[1], "y", 2)
        if len(xs) != len(ys):
            raise E(f"{full}(): x and y must have the same length, but x has {len(xs)} values and y has {len(ys)}.")
        (dx, kx), (dy, ky) = scaled_deviations(xs), scaled_deviations(ys)
        sxx = math.fsum(d ** 2 for d in dx)
        syy = math.fsum(d ** 2 for d in dy)
        sxy = math.fsum(a * b for a, b in zip(dx, dy))
        return full, mean(xs), mean(ys), sxx, syy, sxy, ky - kx

    def _correlation(args):
        full, _, _, sxx, syy, sxy, _ = pair("correlation", args, "two arrays of numbers: stats.correlation(x, y)")
        if sxx == 0 or syy == 0:
            which = "x" if sxx == 0 else "y"
            raise E(f"{full}(): all the {which} values are the same, so the correlation is undefined.")
        return clean(sxy / (math.sqrt(sxx) * math.sqrt(syy)))

    def _fit_line(args):
        full, mx, my, sxx, syy, sxy, k = pair("fit_line", args, "two arrays of numbers: stats.fit_line(x, y)")
        if sxx == 0:
            raise E(f"{full}(): all the x values are the same, so no line y = slope*x + intercept fits them.")
        slope = math.ldexp(sxy / sxx, k)
        intercept = my - slope * mx
        r2 = 1.0 if syy == 0 else (sxy / sxx) * (sxy / syy)
        return {"slope": clean(slope), "intercept": clean(intercept), "r2": clean(r2)}

    def measurements(full, x, y, min_len=2):
        xs, ys = check.real_list(E, full, x, "x", min_len), check.real_list(E, full, y, "y", min_len)
        if len(xs) != len(ys):
            raise E(f"{full}(): x and y must have the same length, but x has {len(xs)} values and y has {len(ys)}.")
        for what, values in (("x", xs), ("y", ys)):
            for i, v in enumerate(values):
                if isinstance(v, float) and not math.isfinite(v):
                    raise E(f"{full}(): {what} must contain ordinary numbers, but item {i} is {check.fmt(v)}.")
        return xs, ys

    def _fit_polynomial(args):
        full = "stats.fit_polynomial"
        check.count(E, full, args, 3, "two arrays of numbers and the degree: stats.fit_polynomial(x, y, 2)")
        xs, ys = measurements(full, args[0], args[1])
        degree = check.integer(E, full, args[2], "the degree", minimum=1)
        if degree > _fit.MAX_DEGREE:
            raise E(f"{full}(): the degree can be at most {_fit.MAX_DEGREE}, but it is {degree}.")
        different = len(set(xs))
        if different <= degree:
            raise E(f"{full}(): degree {degree} needs at least {degree + 1} different x values, but there "
                    f"{'is' if different == 1 else 'are'} only {different}.")
        return _fit.polynomial(E, full, xs, ys, degree)

    def _fit_formula(args):
        full = "stats.fit_formula"
        check.count(E, full, args, 4, "a formula, two arrays of numbers and start values for its constants: "
                                      "stats.fit_formula(fn(x, a, b) => a * x ** b, x, y, [1, 1])")
        given = check.function(E, ctx, full, args[0], "the formula")
        xs, ys = measurements(full, args[1], args[2], 1)
        start = check.real_list(E, full, args[3], "start")
        try:
            ys = [float(y) for y in ys]
        except OverflowError:
            raise E(f"{full}(): the numbers are too large or too small to fit.") from None
        try:
            start = [float(c) for c in start]
        except OverflowError:
            start = [math.inf]
        if not all(math.isfinite(c) for c in start):
            raise E(f"{full}(): the start values must be ordinary numbers.")
        if len(xs) < len(start):
            raise E(f"{full}(): {check.plural(len(start), 'constant')} can't be found from {check.plural(len(xs), 'measurement')}; "
                    "there must be at least as many measurements as constants.")

        def formula(x, constants, strict):
            """The formula's value. Away from the start values it may fail (a log of a negative number): that is no answer,
            and the search goes another way."""
            try:
                v = ctx.call(given, [x, *constants])
            except stdlib.LimitError:
                raise
            except Exception as e:
                if strict and re.fullmatch(rf"Expected \d+ arguments? but got {len(constants) + 1}\.", str(e)):
                    raise E(f"{full}(): the formula must take x and then one constant for each start value "
                            f"({len(constants)} here), like fn(x, a, b) => a * x + b with [1, 1].") from None
                if strict:
                    raise
                return math.nan
            if check.is_real(v):
                return v
            if strict:
                raise E(f"{full}(): the formula must give a number, but for x = {check.fmt(x)} it gave {check.show_value(v)}.")
            return math.nan
        return _fit.formula(E, full, formula, xs, ys, start)

    def _predict(args):
        full = "stats.predict"
        check.count(E, full, args, 2, "a fit and an x: stats.predict(fit, x)")
        fit = args[0]
        if isinstance(fit, dict) and isinstance(fit.get("coefficients"), list):
            coefficients = check.real_list(E, full, fit["coefficients"], "the coefficients")
        elif isinstance(fit, dict) and "slope" in fit and "intercept" in fit:
            coefficients = [check.real(E, full, fit[key], f"the {key}") for key in ("slope", "intercept")]
        else:
            hint = ""
            if isinstance(fit, dict) and isinstance(fit.get("constants"), list):  # of stats.fit_formula
                values = ", ".join(f"fit.constants[{i}]" for i in range(min(len(fit["constants"]), 3)))
                hint = f" To use a formula of your own, call it: f(x, {values}{', ...' if len(fit['constants']) > 3 else ''})."
            raise E(f"{full}(): the first argument must be what stats.fit_polynomial or stats.best_fit gave.{hint}")
        if isinstance(args[1], list):
            return [clean(_fit.value(coefficients, x)) for x in check.real_list(E, full, args[1], "x", 0)]
        return clean(_fit.value(coefficients, check.real(E, full, args[1], "x")))

    def _spectrum(args):
        full = "stats.spectrum"
        check.count(E, full, args, 2, "the readings and how many there are per second: stats.spectrum(readings, 1000)")
        readings = check.real_list(E, full, args[0], "readings", 2)
        for i, v in enumerate(readings):
            if not (isinstance(v, int) or math.isfinite(v)) or abs(v) > 1e290:
                raise E(f"{full}(): the readings must be ordinary numbers, but item {i} is not.")
        rate = check.real(E, full, args[1], "the number of readings per second")
        if not 0 < rate < math.inf:
            raise E(f"{full}(): the number of readings per second must be more than 0, but it is {check.fmt(rate)}.")
        n = len(readings)
        sizes = [abs(v) for v in _fourier.fft(readings)[:n // 2 + 1]]
        noise = 1e-14 * max(sizes)
        # Every frequency between 0 and rate / 2 appears twice in the transform, so its strength counts double.
        strengths = [clean(size / n * (1 if k == 0 or 2 * k == n else 2)) if size > noise else 0.0
                     for k, size in enumerate(sizes)]
        return {"frequencies": [clean(k * rate / n) for k in range(len(sizes))], "strengths": strengths}

    return {
        "spectrum": _spectrum,
        "fit_polynomial": _fit_polynomial, "fit_formula": _fit_formula, "predict": _predict,
        "sum": _sum, "mean": _mean, "median": _median, "mode": _mode,
        "variance": _variance, "std": _std,
        "min": _min, "max": _max, "range": _range,
        "percentile": _percentile, "correlation": _correlation, "fit_line": _fit_line,
    }
