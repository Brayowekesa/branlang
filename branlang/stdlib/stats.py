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

from . import _check as check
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

    def variance(full, xs, sample):
        if sample and len(xs) < 2:
            raise E(f"{full}(): the sample version needs at least 2 numbers, but data has {len(xs)}.")
        return math.fsum(d ** 2 for d in deviations(xs)) / (len(xs) - 1 if sample else len(xs))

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
        return clean((xs[mid - 1] + xs[mid]) / 2)

    def _mode(args):
        xs = ordered("mode", args)
        counts = {}
        for x in xs:
            counts[x] = counts.get(x, 0) + 1
        best = max(counts.values())
        return min(x for x, n in counts.items() if n == best)  # ties: the smallest value

    def _variance(args):
        full, xs = data_arg("variance", args, 1, "an array of numbers and an optional true for the sample variance")
        return clean(variance(full, xs, sample_flag(full, args)))

    def _std(args):
        full, xs = data_arg("std", args, 1, "an array of numbers and an optional true for the sample standard deviation")
        return clean(math.sqrt(variance(full, xs, sample_flag(full, args))))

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
        return clean(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo))

    def pair(name, args, usage):
        full = f"stats.{name}"
        check.count(E, full, args, 2, usage)
        xs = check.real_list(E, full, args[0], "x", 2)
        ys = check.real_list(E, full, args[1], "y", 2)
        if len(xs) != len(ys):
            raise E(f"{full}(): x and y must have the same length, but x has {len(xs)} values and y has {len(ys)}.")
        dx, dy = deviations(xs), deviations(ys)
        sxx = math.fsum(d ** 2 for d in dx)
        syy = math.fsum(d ** 2 for d in dy)
        sxy = math.fsum(a * b for a, b in zip(dx, dy))
        return full, mean(xs), mean(ys), sxx, syy, sxy

    def _correlation(args):
        full, _, _, sxx, syy, sxy = pair("correlation", args, "two arrays of numbers: stats.correlation(x, y)")
        if sxx == 0 or syy == 0:
            which = "x" if sxx == 0 else "y"
            raise E(f"{full}(): all the {which} values are the same, so the correlation is undefined.")
        return clean(sxy / (math.sqrt(sxx) * math.sqrt(syy)))

    def _fit_line(args):
        full, mx, my, sxx, syy, sxy = pair("fit_line", args, "two arrays of numbers: stats.fit_line(x, y)")
        if sxx == 0:
            raise E(f"{full}(): all the x values are the same, so no line y = slope*x + intercept fits them.")
        slope = sxy / sxx
        intercept = my - slope * mx
        r2 = 1.0 if syy == 0 else (sxy / sxx) * (sxy / syy)
        return {"slope": clean(slope), "intercept": clean(intercept), "r2": clean(r2)}

    return {
        "sum": _sum, "mean": _mean, "median": _median, "mode": _mode,
        "variance": _variance, "std": _std,
        "min": _min, "max": _max, "range": _range,
        "percentile": _percentile, "correlation": _correlation, "fit_line": _fit_line,
    }
