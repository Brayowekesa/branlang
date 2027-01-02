# stdlib/_fit.py - fitting curves to measurements, for the stats module. Not a module users import.
import math
from fractions import Fraction

from . import _check as check
from ._complex import clean
from .solve import as_written

MAX_DEGREE = 20
MAX_ROUNDS = 500


def whole_numbers(values):
    """(the values times k as ints, k): exact, with the numbers as they are written."""
    exact = [as_written(v) for v in values]
    k = math.lcm(*(v.denominator for v in exact))
    return [int(v * k) for v in exact], k


def polynomial(E, full, xs, ys, degree):
    """Least squares with exact fractions, so a high degree or x values far from 0 lose no digits on the way."""
    size = degree + 1
    X, x_scale = whole_numbers(xs)
    Y, y_scale = whole_numbers(ys)
    sums, mixed = [0] * (2 * degree + 1), [0] * size  # of x^k, and of y * x^k
    for x, y in zip(X, Y):
        power = 1
        for k in range(2 * degree + 1):
            sums[k] += power
            if k <= degree:
                mixed[k] += power * y
            power *= x
    normal = [[Fraction(sums[i + j]) for j in range(size)] for i in range(size)]
    right = [[Fraction(mixed[i])] + [Fraction(int(i == j)) for j in range(size)] for i in range(size)]
    solved = solve_exactly(normal, right)
    exact = [row[0] for row in solved]
    missed = sum(y * y for y in Y) - sum(c * t for c, t in zip(exact, mixed))
    total = sum(y * y for y in Y) - Fraction(sum(Y) ** 2, len(Y))
    spare = len(Y) - size
    try:
        coefficients = [float(c * x_scale ** k / y_scale) for k, c in enumerate(exact)][::-1]
        uncertainty = None
        if spare:
            uncertainty = [clean(root(missed / spare * solved[k][k + 1] * Fraction(x_scale ** k, y_scale) ** 2))
                           for k in range(size)][::-1]
        result = {"coefficients": coefficients, "uncertainty": uncertainty,
                  "r2": clean(float(1 - missed / total)) if total else 1.0,
                  "typical_error": clean(root(Fraction(missed) / (spare or 1) / y_scale ** 2))}
        # Can ordinary numbers hold this polynomial? For x = 2001, 2002, ... and a high degree its terms are huge and
        # almost cancel, and what is left is nothing but rounding.
        look_at = {*range(0, len(xs), len(xs) // 50 + 1), xs.index(max(xs, key=abs))}
        worst = max(abs(value(coefficients, xs[i]) - float(exact_value(exact, X[i]) / y_scale)) for i in look_at)
        if worst > 1e-6 * (root(Fraction(total, y_scale ** 2)) or root(Fraction(max(map(abs, Y)), y_scale) ** 2)):
            raise E(f"{full}(): the x values are too far from 0 for this degree, and rounding would spoil the answer. "
                    "Subtract the first x from all of them, and fit that.")
    except (OverflowError, ValueError):
        raise E(f"{full}(): the numbers are too large or too small to fit.") from None
    return result


def solve_exactly(A, B):
    """The fractions X with A X = B, for an A that is not singular."""
    rows = [a + b for a, b in zip(A, B)]
    n = len(rows)
    for k in range(n):
        pivot = next(r for r in range(k, n) if rows[r][k])
        rows[k], rows[pivot] = rows[pivot], rows[k]
        rows[k] = [v / rows[k][k] for v in rows[k]]
        for r in range(n):
            if r != k and rows[r][k]:
                rows[r] = [v - rows[r][k] * p for v, p in zip(rows[r], rows[k])]
    return [row[n:] for row in rows]


def root(v):
    """The square root of an exact number, which may itself be too large or too small for a float."""
    if v <= 0:
        return 0.0
    v = Fraction(v)
    shift = (v.numerator.bit_length() - v.denominator.bit_length()) // 2
    return math.ldexp(math.sqrt(v / Fraction(4) ** shift), shift)


def exact_value(coefficients, x):
    total = Fraction(0)
    for c in reversed(coefficients):
        total = total * x + c
    return total


def value(coefficients, x):
    """A polynomial at x; the highest power comes first."""
    total = 0.0
    for c in coefficients:
        total = total * x + c
    return total


def formula(E, full, f, xs, ys, start):
    """Least squares for any formula f(x, constants) (the Levenberg-Marquardt method)."""
    def misses(constants, strict=False):
        try:
            found = [f(x, constants, strict) for x in xs]
            result = [y - v for y, v in zip(ys, found)]
        except OverflowError:
            return None
        return result if all(map(math.isfinite, result)) else None

    def size(values):
        return math.hypot(*values)

    largest = max(map(abs, ys))

    def around(constants, i, step):
        up, down = ([*constants[:i], constants[i] + s, *constants[i + 1:]] for s in (step, -step))
        return up, down, misses(up), misses(down)

    def slopes(constants, missed):
        """One column for each constant: how much every value changes with it."""
        columns = []
        for i, c in enumerate(constants):
            step = 6e-6 * abs(c) or 6e-9
            up, down, high, low = around(constants, i, step)
            while step < 1e-3 and high and low and max(abs(a - b) for a, b in zip(low, high)) <= 1e-9 * largest:
                step *= 100  # a constant close to 0: this step is too short to see what it does
                wider = around(constants, i, step)
                if not (wider[2] and wider[3]):
                    break
                up, down, high, low = wider
            if high is not None and low is not None:
                columns.append([(a - b) / (up[i] - down[i]) for a, b in zip(low, high)])
            elif high is not None:
                columns.append([(a - b) / (up[i] - c) for a, b in zip(missed, high)])
            elif low is not None:
                columns.append([(a - b) / (c - down[i]) for a, b in zip(low, missed)])
            else:
                raise E(f"{full}(): the formula gives no numbers close to the constants {shown(constants)}. "
                        "Start with other constants.")
        return columns

    constants = [float(c) for c in start]
    missed = misses(constants, strict=True)
    if missed is None:
        raise E(f"{full}(): the formula gives infinitely large values for the start constants {shown(start)}. "
                "Start with other constants.")
    best, damping, settled = size(missed), 1e-3, False
    for _ in range(MAX_ROUNDS):
        columns = slopes(constants, missed)
        lengths = [size(c) or 1.0 for c in columns]
        while True:
            # Each step solves the straight-line problem; the damping keeps it short where that is a bad picture.
            extra = math.sqrt(damping)
            scaled = [[v / n for v in c] + [extra * (i == j) for j in range(len(columns))]
                      for i, (c, n) in enumerate(zip(columns, lengths))]
            change = [d / n for d, n in zip(least_squares(scaled, missed + [0.0] * len(columns)), lengths)]
            trial = [c + d for c, d in zip(constants, change)]
            small = all(abs(d) <= 1e-11 * (abs(c) + 1e-30) for c, d in zip(constants, change))
            found = misses(trial)
            if found is not None and size(found) <= best:
                settled = small or best - size(found) <= 1e-14 * best and damping <= 1e-3
                constants, missed, best = trial, found, size(found)
                damping = max(damping / 10, 1e-12)
                break
            if small or damping > 1e12:
                settled = True
                break
            damping *= 10
        if settled:
            break
    else:
        raise E(f"{full}(): found no best constants in {MAX_ROUNDS} rounds. Start closer to the answer: draw the formula "
                "with your start constants and the data in one chart.")
    spare = len(xs) - len(constants)
    middle = math.fsum(ys) / len(ys)
    total = size([y - middle for y in ys])
    typical = best / math.sqrt(spare or 1)
    return {"constants": [clean(c, 10) for c in constants],
            "uncertainty": uncertainties(slopes(constants, missed), typical) if spare else None,
            "r2": clean(1 - (best / total) ** 2, 10) if total else 1.0, "typical_error": clean(typical, 10)}


def shown(constants):
    return "[" + ", ".join(check.fmt(c) for c in constants) + "]"


def least_squares(columns, right):
    """The factors that bring the sum of the columns closest to `right` (Householder reflections)."""
    columns, right = [c[:] for c in columns], right[:]
    n = len(columns)
    for k in range(n):
        reflect(columns, right, k)
    answer = [0.0] * n
    for k in reversed(range(n)):
        rest = right[k] - math.fsum(columns[j][k] * answer[j] for j in range(k + 1, n))
        answer[k] = rest / columns[k][k] if columns[k][k] else 0.0
    return answer


def reflect(columns, right, k):
    """Make everything below item k of column k zero, by mirroring all columns (and `right`) in the same plane."""
    column = columns[k]
    length = math.hypot(*column[k:])
    if length == 0:
        return
    if column[k] > 0:
        length = -length
    mirror = column[k:]
    mirror[0] -= length
    norm = math.hypot(*mirror)
    mirror = [v / norm for v in mirror]
    for other in [*columns[k:], right]:
        shared = 2 * math.fsum(a * b for a, b in zip(mirror, other[k:]))
        for i, v in enumerate(mirror):
            other[k + i] -= shared * v


def uncertainties(columns, typical):
    """The standard error of each constant, or null for one that the data says nothing about."""
    n = len(columns)
    lengths = [math.hypot(*c) for c in columns]
    if 0 in lengths:
        return [None] * n
    scaled = [[v / size for v in c] for c, size in zip(columns, lengths)]
    for k in range(n):
        reflect(scaled, [0.0] * len(scaled[0]), k)
    if min(abs(scaled[k][k]) for k in range(n)) < 1e-9:  # two constants that do the same: a * b * x
        return [None] * n
    # The rows of the inverse of the triangle that is left.
    result = [0.0] * n
    for col in range(n):
        x = [0.0] * n
        for row in reversed(range(col + 1)):
            x[row] = ((row == col) - sum(scaled[j][row] * x[j] for j in range(row + 1, col + 1))) / scaled[row][row]
            result[row] = math.hypot(result[row], x[row])
    return [clean(typical * r / size, 6) for r, size in zip(result, lengths)]
