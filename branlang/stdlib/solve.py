# stdlib/solve.py - `import "solve"`: equations, roots, derivatives, integrals, ODEs.
#
#   import "solve"
#   show(solve.quadratic(1, -3, 2))                 # [1.0, 2.0]
#   show(solve.root(fn(x) => x * x - 2, 0, 2))      # 1.41421356237
#   show(solve.integrate(fn(x) => x ** 2, 0, 3))    # 9.0
#
# Results of approximate methods (root, diff, integrate, ode, linear) are rounded to
# 12 significant digits to hide floating-point noise.
import cmath
import heapq
import math
from fractions import Fraction

from ..common import LimitError, to_text
from . import _check as check
from . import check_time
from ._complex import Complex, clean

MAX_ITERATIONS = 200
SHRINK = 3.7  # solve.diff: how much smaller the next step is; odd, so that no wave looks flat to two steps


def build(ctx):
    E = ctx.Error
    fmt = check.fmt

    # ---- quadratic ----------------------------------------------------------
    def _quadratic(args):
        name = "solve.quadratic"
        check.count(E, name, args, 3, "three numbers: solve.quadratic(a, b, c) for a*x^2 + b*x + c = 0")
        a, b, c = (check.real(E, name, v, label) for v, label in zip(args, ("a", "b", "c")))
        for v, label in zip((a, b, c), ("a", "b", "c")):
            if not (isinstance(v, int) or math.isfinite(v)):
                raise E(f"{name}(): {label} must be a finite number, but it is {fmt(v)}.")
        if a == 0:
            if b == 0:
                raise E(f"{name}(): a and b are both 0, so there is no x to solve for.")
            raise E(f"{name}(): a is 0, so this is not a quadratic. "
                    f"The linear equation b*x + c = 0 has the single root x = -c/b = {fmt(clean(-c / b))}.")
        # Exact, with the numbers as they are written: 0.1 counts as 1/10. Otherwise rounding noise splits a
        # double root in two, or makes it complex: 0.1 x^2 - 1.54 x + 5.929 = 0 has the one root 7.7.
        disc = as_written(b) ** 2 - 4 * as_written(a) * as_written(c)
        # Calculated numbers (b = 2 * r, c = r * r) have 15 digits or more, and the last one is
        # rounded: for those, a difference that vanishes in the rounding counts as 0 too.
        if any(isinstance(v, float) and float(f"{v:.14g}") != v for v in (a, b, c)) and b * b == 4 * a * c:
            disc = Fraction(0)
        unit = 1.0
        if any(v and not 1e-100 < abs(v) < 1e100 for v in (a, b, c)):
            # b * b or a * c could overflow or vanish. Solve for x / unit, with coefficients near 1.
            shift = (power_of_2(c) - power_of_2(a)) // 2 if c else power_of_2(b) - power_of_2(a)
            top = max(power_of_2(v) + k for v, k in ((a, 2 * shift), (b, shift), (c, 0)) if v)
            a, b, c = (float(Fraction(v) * Fraction(2) ** (k - top)) if isinstance(v, int) else math.ldexp(v, k - top)
                       for v, k in ((a, 2 * shift), (b, shift), (c, 0)))
            disc *= Fraction(2) ** (2 * (shift - top))
            unit = math.ldexp(1.0, shift)
        return [Complex(clean(x.real * unit), clean(x.imag * unit)) if isinstance(x, complex) else clean(x * unit)
                for x in quadratic_roots(a, b, c, disc)]

    def quadratic_roots(a, b, c, disc):
        """disc is b^2 - 4ac as an exact fraction."""
        if disc == 0:
            return [-b / (2 * a)]
        disc = float(disc)
        if disc > 0:
            # Numerically stable form: avoids cancellation when b*b is much larger than 4ac.
            q = -(b + math.copysign(math.sqrt(disc), b)) / 2
            return sorted([q / a, c / q])
        re = -b / (2 * a)
        im = math.sqrt(-disc) / (2 * abs(a))
        return [Complex(re, im), Complex(re, -im)]

    # ---- roots --------------------------------------------------------------
    def _root(args):
        name = "solve.root"
        check.count(E, name, args, (2, 3),
                    "a function and either an interval or a starting guess: "
                    "solve.root(f, a, b) or solve.root(f, guess)")
        f = check.function(E, ctx, name, args[0])
        if len(args) == 3:
            a = check.real(E, name, args[1], "a (the start of the interval)")
            b = check.real(E, name, args[2], "b (the end of the interval)")
            if not (math.isfinite(a) and math.isfinite(b)):
                raise E(f"{name}(): the ends of the interval must be finite numbers.")
            return clean(bracketed_root(f, a, b))
        guess = check.real(E, name, args[1], "the starting guess")
        return clean(root_from_guess(f, guess))

    def bracketed_root(f, a, b):
        """Brent's method: bisection safety with inverse quadratic interpolation speed."""
        name = "solve.root"
        if a == b:
            raise E(f"{name}(): the interval is empty (a and b are both {fmt(a)}). "
                    "Give two different end points, or use solve.root(f, guess).")
        if a > b:
            a, b = b, a
        fa, fb = check.call_real(E, ctx, name, f, [a]), check.call_real(E, ctx, name, f, [b])
        if fa == 0:
            return float(a)
        if fb == 0:
            return float(b)
        if (fa > 0) == (fb > 0):
            raise E(f"{name}(): f(a) and f(b) have the same sign (f({fmt(a)}) = {fmt(fa)} and "
                    f"f({fmt(b)}) = {fmt(fb)}), so there may be no root between them. Choose a and b "
                    "where f changes sign, or give a single starting guess: solve.root(f, guess).")
        start, end = a, b
        size, smaller_end = max(abs(fa), abs(fb)), min(abs(fa), abs(fb))
        smallest = 1e-30 * (b - a)  # below this the root is 0; above it, all its digits are found
        if abs(fa) < abs(fb):
            a, b, fa, fb = b, a, fb, fa
        c, fc, d = a, fa, a
        bisected = True
        for _ in range(MAX_ITERATIONS):
            if fb == 0 or abs(b - a) <= max(4e-16 * abs(b), smallest):
                break
            if fa != fc and fb != fc:  # inverse quadratic interpolation
                # (Ratios first: for a tiny f, such as 1e-200, a product like fb * fc would be 0.)
                s = (a * (fb / (fa - fb)) * (fc / (fa - fc)) + b * (fa / (fb - fa)) * (fc / (fb - fc))
                     + c * (fa / (fc - fa)) * (fb / (fc - fb)))
            else:  # secant
                s = b - fb / (fb - fa) * (b - a)
            tol = max(2e-16 * abs(b), smallest / 2)
            lo, hi = sorted(((3 * a + b) / 4, b))
            if (not lo < s < hi
                    or (bisected and abs(s - b) >= abs(b - c) / 2)
                    or (not bisected and abs(s - b) >= abs(c - d) / 2)
                    or (bisected and abs(b - c) < tol)
                    or (not bisected and abs(c - d) < tol)):
                s = (a + b) / 2
                bisected = True
            else:
                bisected = False
            fs = check.call_real(E, ctx, name, f, [s])
            d, c, fc = c, b, fb
            if (fa > 0) == (fs > 0):
                a, fa = s, fs
            else:
                b, fb = s, fs
            if abs(fa) < abs(fb):
                a, b, fa, fb = b, a, fb, fa
        jump = abs(fb) > 1e-6 * size
        if not jump and abs(fb) > 1e-6 * smaller_end:
            # f may be huge at one end only, so compare with its values close by: they are much larger than
            # the one at a real root, but not at a jump.
            near = 1e-6 * (end - start)
            jump = abs(fb) > 0.1 * min(abs(check.call_real(E, ctx, name, f, [x]))
                                       for x in (max(start, b - near), min(end, b + near)))
        if jump:
            raise E(f"{name}(): f changes sign near x = {fmt(b)}, but f({fmt(b)}) = {fmt(fb)} is not close to 0: "
                    "the function jumps there (like tan(x) or 1/x) instead of crossing zero.")
        return b

    def root_from_guess(f, guess):
        """Secant method (Newton's method with a numerical slope) from one guess."""
        name = "solve.root"
        x0 = guess
        f0 = check.call_real(E, ctx, name, f, [x0])
        if f0 == 0:
            return float(x0)
        x1 = guess + 1e-4 * max(1.0, abs(guess))
        f1 = check.call_real(E, ctx, name, f, [x1])
        start_size = max(abs(f0), 1e-300)
        found, found_size = None, math.inf  # the best root so far
        for _ in range(MAX_ITERATIONS):
            if f1 == 0:
                return x1
            if f1 == f0:
                if found is not None:
                    break
                raise E(f"{name}(): the function is flat near x = {fmt(x1)} (f(x) = {fmt(f1)}), so the "
                        "search cannot continue. Try another guess, or an interval: solve.root(f, a, b).")
            x2 = x1 - f1 * (x1 - x0) / (f1 - f0)
            if not math.isfinite(x2) or abs(x2) > 1e15 * max(1.0, abs(guess)):
                break
            x0, f0 = x1, f1
            x1 = x2
            f1 = check.call_real(E, ctx, name, f, [x1])
            if abs(x1 - x0) <= 1e-14 * max(1.0, abs(x1)):
                if abs(f1) > 1e-9 * max(1.0, start_size):
                    break
                if abs(f1) < found_size:
                    found, found_size = x1, abs(f1)
                if abs(x1 - x0) <= 1e-14 * abs(x1):
                    break
                # A root far below 1 (say 2e-12) needs smaller steps before its digits are right.
        if found is not None:
            return found
        raise E(f"{name}(): could not find a root starting from the guess {fmt(guess)} "
                "(the search did not settle on a point where f(x) = 0). Try a different guess, "
                "or an interval where f changes sign: solve.root(f, a, b).")

    # ---- linear systems -----------------------------------------------------
    def _linear(args):
        name = "solve.linear"
        check.count(E, name, args, 2, "a matrix A and an array b: solve.linear(A, b) solves A x = b")
        A, b = args
        if not isinstance(A, list) or not A or not all(isinstance(row, list) for row in A):
            raise E(f"{name}(): A must be a matrix: an array of rows, e.g. [[2, 1], [1, 3]].")
        n = len(A)
        for i, row in enumerate(A):
            if len(row) != len(A[0]):
                raise E(f"{name}(): every row of A must have the same length, but row 0 has "
                        f"{len(A[0])} values and row {i} has {len(row)}.")
            for j, v in enumerate(row):
                if not check.is_scalar(v):
                    raise E(f"{name}(): A[{i}][{j}] must be a number, not {check.show_value(v)}.")
        if len(A[0]) != n:
            raise E(f"{name}(): A must be square (as many rows as columns) to have a unique solution, "
                    f"but it is {n}x{len(A[0])}.")
        if not isinstance(b, list):
            raise E(f"{name}(): b must be an array of numbers, not {check.show_value(b)}.")
        if len(b) != n:
            raise E(f"{name}(): the matrix has {check.plural(n, 'row')} but b has {check.plural(len(b), 'value')}.")
        for i, v in enumerate(b):
            if not check.is_scalar(v):
                raise E(f"{name}(): b[{i}] must be a number, not {check.show_value(v)}.")
        if n <= 12 and all(isinstance(v, int) for row in A + [b] for v in row):  # whole numbers: exact
            x = gauss_solve(E, name, [[Fraction(v) for v in row] for row in A], [[Fraction(v)] for v in b])
            return [clean(float(row[0])) for row in x]
        x = solve_as_written(E, name, A, [[v] for v in b])
        if x is None:
            x = gauss_solve(E, name, [list(row) for row in A], [[v] for v in b])
        return [clean(row[0]) for row in x]

    # ---- calculus -----------------------------------------------------------
    def _diff(args):
        name = "solve.diff"
        check.count(E, name, args, 2, "a function and a point: solve.diff(f, x)")
        f = check.function(E, ctx, name, args[0])
        x = check.real(E, name, args[1], "x")
        if not math.isfinite(x):
            raise E(f"{name}(): x must be a finite number, but it is {fmt(x)}.")

        def value(at):
            return check.call_real(E, ctx, name, f, [at])

        def estimate(h):
            """(slope, slope from the inner two points only, largest |f|, whether f is flat here) from a
            five-point central difference: exact for polynomials up to degree 4."""
            h = (x + h) - x  # make x + h exact in floating point
            fp1, fm1, fp2, fm2 = value(x + h), value(x - h), value(x + 2 * h), value(x - 2 * h)
            return ((fm2 - 8 * fm1 + 8 * fp1 - fp2) / (12 * h), (fp1 - fm1) / (2 * h),
                    max(abs(fp1), abs(fm1), abs(fp2), abs(fm2)), fp1 == fm1 == fp2 == fm2)

        first = problem = None
        h = 1e-3 * max(1.0, abs(x))
        try:
            first, rough, size, _ = estimate(h)
            # Two more points check it. The error of the rough slope falls with h * h; when it does, what is
            # left over is about the error of `first`. The allowance is for a rounded or measured f.
            h1 = (x + h / SHRINK) - x
            closer = (value(x + h1) - value(x - h1)) / (2 * h1)
            left_over = closer - first - (rough - first) * (h1 / h) ** 2
            if abs(left_over) <= 1e-5 * abs(first) + 1e-3 * abs(rough - first) + 3e-9 * size / h1:
                # All six points together are exact for polynomials up to degree 6. That matters when h is large
                # for this f (exp(x) at 50), but it also enlarges the noise of a rounded f: then `first` is better.
                u, v = (h / h1) ** 2, (2 * h / h1) ** 2
                wide = 4 * rough - 3 * first  # the slope from the two outer points
                better = (closer * u * v / ((u - 1) * (v - 1)) - rough * v / ((u - 1) * (v - u))
                          + wide * u / ((v - 1) * (v - u)))
                return clean(better if abs(better - first) > 1e-10 * size / h1 else first, 10)
        except LimitError:
            raise
        except Exception as e:  # f fails at one of the points: try closer ones
            problem = e
        return clean(small_step_slope(estimate, x, h, first, problem), 10)

    def small_step_slope(estimate, x, h, first, problem):
        """The slope of an f that is very fast (sin(6283 t)), or that ends or blows up close to x (1/x
        near 0). Smaller steps are used only when three in a row agree far better than the first two did:
        for an f that is rounded or noisy, smaller steps are worse, and `first` is the best there is."""
        slopes, best, best_change, flat = [first], None, math.inf, 0
        first_change = change = None
        # Near a large x (a time in seconds since 1970) a step of 1 can be a whole wave, so go on to 0.001.
        while h > max(min(1e-10 * max(1e-6, abs(x)), 1e-3), 64 * math.ulp(x)) and flat < 2:
            h /= SHRINK
            try:
                slope, _, size, is_flat = estimate(h)
            except LimitError:
                raise
            except Exception as e:
                problem = problem or e
                slopes.append(None)
                change = None
                continue
            last, before = slopes[-1], change
            slopes.append(slope)
            flat = flat + 1 if is_flat else 0  # a rounded f: the steps are too small to see it change
            change = None if last is None else abs(slope - last)
            if change is None or (is_flat and first is not None):
                continue
            if first is not None and first_change is None:
                first_change = change
                continue
            if first is not None and (before is None or max(change, before) > 0.1 * first_change
                                      or max(change, before) > 1e-3 * abs(slope)):
                if best is not None:
                    break  # the steps were good, and are now too small
                continue
            if best is None or change < 0.1 * best_change:
                # The smaller step is closer, unless the change is only rounding error.
                best, best_change = (slope if change > 1e-12 * size / h else last), change
            elif change > 10 * best_change and first is not None:
                break
            if change <= 1e-10 * abs(slope):
                break
        if best is not None:
            return best
        if first is not None:
            return first
        found = [s for s in slopes if s is not None]
        if found:
            return found[0]
        raise problem

    def _integrate(args):
        name = "solve.integrate"
        check.count(E, name, args, 3, "a function and two limits: solve.integrate(f, a, b)")
        f = check.function(E, ctx, name, args[0])
        a = check.real(E, name, args[1], "a (the lower limit)")
        b = check.real(E, name, args[2], "b (the upper limit)")
        if not (math.isfinite(a) and math.isfinite(b)):
            raise E(f"{name}(): the limits must be finite numbers.")
        if a == b:
            return 0.0
        total, scale, error = adaptive_simpson(lambda x: check.call_real(E, ctx, name, f, [x]), a, b)
        if error > 1e-5 * scale:
            raise E(f"{name}(): could not find the area under f accurately. f may grow without limit between "
                    "the limits (like 1/x at 0), or change too often there. If it only changes often, split the "
                    "range into shorter ones and add the areas.")
        if abs(total) <= 1e-13 * scale:
            return 0.0  # e.g. sin over a full period: what is left is rounding noise
        return clean(total)

    def adaptive_simpson(f, a, b):
        """(integral, integral of |f|, estimated error)."""
        pieces = 16

        def place(i):
            """The start of piece i. The pieces are not all equally wide: evenly spaced points would hit
            sin(32 x) ** 2 only where it is 0."""
            t = 2 * i / pieces - 1
            return a + (b - a) * (t * (1 - 0.0917 * (1 - t * t)) + 1) / 2

        def piece(x0, x1, y0, ym, y1, least_error=0):
            """Simpson's rule on [x0, x1], and on its two halves: (-error, x0, ..., integral, size)."""
            xm = (x0 + x1) / 2
            ylm, yrm = f((x0 + xm) / 2), f((xm + x1) / 2)
            whole = (x1 - x0) / 6 * (y0 + 4 * ym + y1)
            halves = (x1 - x0) / 12 * (y0 + 4 * ylm + 2 * ym + 4 * yrm + y1)
            size = abs(x1 - x0) / 12 * (abs(y0) + 4 * abs(ylm) + 2 * abs(ym) + 4 * abs(yrm) + abs(y1))
            error = halves - whole
            # + error / 15 is Richardson extrapolation
            return -max(abs(error), least_error), x0, x1, y0, ylm, ym, yrm, y1, halves + error / 15, size

        def split(p, least_error=0):
            _, x0, x1, y0, ylm, ym, yrm, y1, _, _ = p
            xm = (x0 + x1) / 2
            return piece(x0, xm, y0, ylm, ym, least_error), piece(xm, x1, ym, yrm, y1, least_error)

        def totals(ps):
            return -math.fsum(p[0] for p in ps), math.fsum(p[-1] for p in ps)

        def mostly_seen(ps):
            """Whether the points show what f does nearly everywhere (not so for a fast wave, or pulses)."""
            count = len(ps) * 1000
            scale = totals(ps)[1]
            return 10 * sum(-p[0] > 0.02 * p[-1] and p[-1] * count > scale for p in ps) <= len(ps)

        xs = [a] + [place(i) for i in range(1, pieces)] + [b]
        ys = [f(x) for x in xs]
        queue = [piece(x0, x1, y0, f((x0 + x1) / 2), y1) for x0, x1, y0, y1 in zip(xs, xs[1:], ys, ys[1:])]
        doubtful = math.inf  # pieces wider than this may look right by luck
        while not mostly_seen(queue):
            # Split every piece: some of them look right only by luck.
            if len(queue) > 4096:
                return 0.0, 1.0, math.inf
            queue = [half for p in queue for half in split(p)]
            doubtful = abs(b - a) / len(queue) / 8

        splits_left = 12500 - len(queue)  # 4 calls of f each

        def refine(queue):
            """Always splits the piece with the largest error, until all errors together are small compared to
            the integral of |f| (the integral itself may be 0), or there are no splits left."""
            nonlocal splits_left
            heapq.heapify(queue)
            done = []  # pieces that are as good as they get
            done_size = 0.0
            error, scale = totals(queue)
            while queue and splits_left > 0:
                if splits_left % 100 == 0 or error <= 1.5e-12 * scale:  # the running totals pick up rounding errors
                    error, scale = totals(queue)
                    scale += done_size
                    if error <= 1.5e-12 * scale:
                        break
                old = heapq.heappop(queue)
                _, x0, x1 = old[:3]
                if (-old[0] <= 3e-12 * old[-1]  # what is left is the rounding of f
                        or abs(x1 - x0) <= 1e-15 * max(abs(x0), abs(x1))
                        or (min(x0, x1) <= 0 <= max(x0, x1) and abs(x1 - x0) <= 1e-30 * abs(b - a))):
                    done.append(old)
                    done_size += old[-1]
                    error += old[0]
                    continue
                # On a wavy f the halves can agree by luck, so in the first splits an error much smaller than
                # expected from the whole piece is not believed (it falls 32 times for a smooth f).
                left, right = split(old, -old[0] / 500 if abs(x1 - x0) > doubtful else 0)
                splits_left -= 1
                error += old[0] - left[0] - right[0]
                scale += left[-1] + right[-1] - old[-1]
                # A tiny error that no longer falls is noise in f (solve.slope gives 10 digits, for example).
                if (left[0] + right[0] <= old[0] / 4 and -left[0] <= 1e-9 * left[-1]
                        and -right[0] <= 1e-9 * right[-1]):
                    done += [left, right]
                    done_size += left[-1] + right[-1]
                    error += left[0] + right[0]
                    continue
                heapq.heappush(queue, left)
                heapq.heappush(queue, right)
            return done + queue

        look_inside = abs(b - a) / len(queue) / 64  # pieces wider than this
        done = refine(queue)
        while True:
            # A wide piece next to a far narrower one: f is rough there, so look inside the wide one too.
            done.sort(key=lambda p: abs(p[1] - a))
            widths = [math.inf] + [abs(p[2] - p[1]) for p in done] + [math.inf]
            wide = [w > look_inside and w >= 8 * min(before, after)
                    for before, w, after in zip(widths, widths[1:], widths[2:])]
            if not any(wide):
                break
            # What shows up inside (another jump of a staircase, say) is split further like the rest.
            done = refine([part for p, look in zip(done, wide) for part in (split(p) if look else (p,))])
        error, scale = totals(done)
        return math.fsum(p[-2] for p in done), scale, error / 15

    def _ode(args):
        name = "solve.ode"
        # Also accept the time span as one array: solve.ode(f, y0, [t0, t1], steps)
        if 3 <= len(args) <= 4 and isinstance(args[2], list):
            if len(args[2]) != 2:
                raise E(f"{name}(): the time span must be [t0, t1], but got {check.plural(len(args[2]), 'value')}.")
            args = [args[0], args[1], args[2][0], args[2][1]] + list(args[3:])
        check.count(E, name, args, (4, 5),
                    "solve.ode(f, y0, t0, t1, steps) or solve.ode(f, y0, [t0, t1], steps) for dy/dt = f(t, y), with steps optional (default 100)")
        f = check.function(E, ctx, name, args[0])
        y0 = args[1]
        t0 = check.real(E, name, args[2], "t0 (the start time)")
        t1 = check.real(E, name, args[3], "t1 (the end time)")
        steps = check.integer(E, name, args[4], "steps", minimum=1) if len(args) == 5 else 100
        if steps > 1_000_000:
            raise E(f"{name}(): steps is too large ({fmt(steps)}); use at most 1000000.")
        system = isinstance(y0, list)
        if system:
            y0 = check.real_list(E, name, y0, "y0")
        else:
            check.real(E, name, y0, "y0 (the starting value)")

        def too_big(error, yes=True):
            error.blew_up = yes  # a smaller step may help
            return error

        def rate(t, y):
            result = ctx.call(f, [t, list(y) if system else y])
            where = f"f({fmt(t)}, y)"
            if system:
                if not isinstance(result, list) or len(result) != len(y):
                    raise E(f"{name}(): y0 has {check.plural(len(y), 'value')}, so f(t, y) must return an "
                            f"array of {len(y)} rates, but {where} returned {check.show_value(result)}"
                            + (f" with {check.plural(len(result), 'item')}." if isinstance(result, list) else "."))
                for v in result:
                    if not check.is_real(v) or not math.isfinite(v):
                        raise too_big(E(f"{name}(): f(t, y) must return finite numbers, but {where} returned "
                                        f"{to_text(result)}."), check.is_real(v))
                return result
            if not check.is_real(result):
                raise E(f"{name}(): f(t, y) must return a number (dy/dt), but {where} returned "
                        f"{check.show_value(result)}.")
            if not math.isfinite(result):
                raise too_big(E(f"{name}(): {where} is {fmt(result)}; the solution blew up. Try a shorter time "
                                "span or more steps."))
            return result

        def add(y, k, factor):
            if system:
                return [yi + factor * ki for yi, ki in zip(y, k)]
            return y + factor * k

        def items(y):
            return y if system else [y]

        def runge_kutta(t, y, h, end):
            """(y at t + h, whether h looks too large for this f). `end` is t + h, never rounded to a time after t1:
            f may be a table that stops at t1."""
            k1 = rate(t, y)
            k2 = rate(t + h / 2, add(y, k1, h / 2))
            k3 = rate(t + h / 2, add(y, k2, h / 2))
            k4 = rate(end, add(y, k3, h))
            if system:
                after = [yi + h / 6 * (a + 2 * b + 2 * c + d) for yi, a, b, c, d in zip(y, k1, k2, k3, k4)]
            else:
                after = y + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
            too_large = False
            for yi, zi, a, b, c, d in zip(items(y), items(after), items(k1), items(k2), items(k3), items(k4)):
                # k2 and k3 are both the rate in the middle of the step, so they should be nearly the same. The
                # rates at the start and the end should not be far off, or at least their mean should not.
                size = max(abs(yi), abs(zi))
                middle, start, bend = abs(h * (c - b)), abs(h * (b - a)), abs(h * (a + d - b - c))
                if (middle > 0.015 * size or start > 0.5 * size or bend > 0.05 * size
                        or (middle > start and middle > 1e-6 * max(abs(yi), abs(h * b)))):
                    too_large = True
            return after, too_large

        def in_parts(t, y, h, end, parts):
            """y at t + h in this many smaller steps, or None when the numbers get too large."""
            try:
                for i in range(parts):
                    start, part = t + h * i / parts, h / parts
                    y, _ = runge_kutta(start, y, part, end if i == parts - 1 else start + part)
            except LimitError:
                raise
            except Exception as e:
                if not blew_up(e):
                    raise
                return None
            return y if all(math.isfinite(v) for v in items(y)) else None

        def blew_up(e):
            return isinstance(e, OverflowError) or getattr(e, "blew_up", False)

        def careful_step(t, y, h, end, after, problem):
            """A step that looks too large (a fast f: y would swing ever wider, to 1e246): split it into 2, 4,
            8, ... parts until that no longer changes y. `after` is y after the whole step, or None when
            the numbers got too large (problem)."""
            nonlocal parts_used, parts_before, random
            if after is not None and all(math.isfinite(v) for v in items(after)):
                # With random numbers in f (noise) every try gives another y, so smaller parts can't settle on one.
                random = random or runge_kutta(t, y, h, end)[0] != after
                if random:
                    return after
            many = parts_used >= 100_000  # enough for one call: from now on, only compare with 2 parts
            parts = 1 if many else max(1, parts_before // 4)
            if parts > 1:
                after = in_parts(t, y, h, end, parts)
            change = rough = gap = math.inf
            halved = 0  # how many times in a row
            while parts < (2 if many else 8192):
                parts *= 2
                parts_used += parts
                before, after = after, in_parts(t, y, h, end, parts)
                if before is None or after is None:
                    continue
                last, change = change, max(abs(p - q) / (max(abs(s), abs(q), 1e-3 * top) or 1)
                                           for s, p, q, top in zip(items(y), items(before), items(after), largest))
                rough = max(abs(p - q) / (max(abs(q), top) or 1)
                            for p, q, top in zip(items(before), items(after), largest))
                # Near a jump in f (a heater that switches on and off) smaller parts help only slowly (for a
                # smooth f the change falls 16 times when they are halved), so a rough answer is enough.
                jumps = parts >= 8 and change > last / 4 and rough <= 0.01
                # When f jumps right at the end of the step (a switch turned on at t = 1), only the last part sees
                # it, and its effect halves every time. If y was 0 until then, it never gets small compared to y.
                last_gap, gap = gap, max(abs(p - q) for p, q in zip(items(before), items(after)))
                halved = halved + 1 if 0.49 * last_gap < gap < 0.51 * last_gap else 0
                jumps = jumps or parts >= 64 and halved >= 3
                if change <= 1e-5 or jumps:
                    parts_before = 1 if jumps else parts
                    return before if parts == 2 else after
            if problem is not None and not isinstance(problem, OverflowError):
                raise problem
            if rough <= (0.01 if many else 0.1):
                return after
            if after is None:
                raise E(f"{name}(): the numbers got too large after t = {fmt(t)}: the solution blew up there, or it "
                        f"changes too fast for steps of {fmt(h)}. Try a shorter time span or more steps.")
            raise E(f"{name}(): y changes too fast near t = {fmt(t)} to follow it in steps of {fmt(h)}. "
                    "Try more steps or a shorter time span.")

        h = (t1 - t0) / steps
        ts, ys = [t0], [y0]
        y = y0
        parts_used, parts_before, random = 0, 1, False
        largest = [abs(v) for v in items(y)]  # of each value so far
        for i in range(steps):
            t = t0 + (t1 - t0) * i / steps
            end = float(t1) if i == steps - 1 else t + h
            after, problem = None, None
            try:
                after, too_large = runge_kutta(t, y, h, end)
            except LimitError:
                raise
            except Exception as e:
                if not blew_up(e):
                    raise
                problem, too_large = e, True
            y = careful_step(t, y, h, end, after, problem) if too_large else after
            largest = [max(top, abs(v)) for top, v in zip(largest, items(y))]
            ts.append(t0 + (t1 - t0) * (i + 1) / steps)
            ys.append(y)
        clean_ys = [[clean(v) for v in state] for state in ys] if system else [clean(v) for v in ys]
        return {"t": ts, "y": clean_ys}

    return {
        "quadratic": _quadratic,
        "root": _root,
        "linear": _linear,
        "diff": _diff,
        "integrate": _integrate,
        "ode": _ode,
    }


def gauss_solve(E, name, A, B):
    """Solve A X = B (B has one or more columns) by Gaussian elimination with partial
    pivoting. A and B are fresh copies and are modified. Used by solve.linear and matrix.inverse.
    Entries that are all Fractions are solved exactly."""
    n = len(A)
    exact = isinstance(A[0][0], Fraction)
    if not exact and not all(cmath.isfinite(v) for row in A for v in row):
        raise E(f"{name}(): every entry of the matrix must be a finite number.")
    outcome = "it has no inverse" if name.endswith("inverse") else "there is no unique solution"
    biggest = max((abs(v) for row in A for v in row), default=0)
    if biggest == 0:
        raise E(f"{name}(): the matrix is all zeros, so {outcome}.")
    units = [1] * n
    finite = all(cmath.isfinite(v) for row in B for v in row)
    if not exact:
        # Rows and columns can have very different sizes (ohms next to picofarads). Scale each one by a
        # power of 2 so that its largest entry is about 1; otherwise a small one looks like a zero.
        for r in range(n):
            k = 1 - math.frexp(max(abs(v) for v in A[r]))[1]
            A[r], B[r] = [scaled(v, k) for v in A[r]], [scaled(v, k) for v in B[r]]
        for c in range(n):
            units[c] = 1 - math.frexp(max(abs(A[r][c]) for r in range(n)))[1]
            for r in range(n):
                A[r][c] = scaled(A[r][c], units[c])
    tiny = 0 if exact else n * 1e-13
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[pivot][col]) <= tiny:
            raise E(f"{name}(): the matrix is singular (some rows depend on the others), "
                    f"so {outcome}.")
        A[col], A[pivot] = A[pivot], A[col]
        B[col], B[pivot] = B[pivot], B[col]
        check_time()
        for r in range(col + 1, n):
            factor = A[r][col] / A[col][col]
            if factor:
                A[r] = [a - factor * p for a, p in zip(A[r], A[col])]
                B[r] = [b - factor * p for b, p in zip(B[r], B[col])]
    X = [None] * n
    for r in range(n - 1, -1, -1):
        check_time()
        X[r] = [(B[r][k] - sum(A[r][c] * X[c][k] for c in range(r + 1, n))) / A[r][r]
                for k in range(len(B[r]))]
    if not exact:
        X = [[scaled(v, units[r]) for v in row] for r, row in enumerate(X)]
        if finite and not all(cmath.isfinite(v) for row in X for v in row):  # an entry like 1e-320 counts as 0
            raise E(f"{name}(): the matrix is singular, or so close to it that {outcome}.")
    return X


def solve_as_written(E, name, A, B):
    """gauss_solve without any rounding, for a small matrix of ordinary decimals such as 0.25 (taken as they
    are written). [[1, 1], [1, 1.0000000000001]] looks singular after rounding, but it is not.
    None when that is not possible: calculated numbers (1 / 3) are rounded already, so then an exact
    answer would be no better, and a singular matrix might not look singular."""
    values = [v for row in A + B for v in row]
    if len(A) > 12 or not all(check.is_real(v) and (isinstance(v, int) or math.isfinite(v) and float(f"{v:.14g}") == v)
                              for v in values):
        return None
    X = gauss_solve(E, name, [[as_written(v) for v in row] for row in A], [[as_written(v) for v in row] for row in B])
    try:
        return [[float(v) for v in row] for row in X]
    except OverflowError:
        return None


def power_of_2(v):
    """The k for which v is between 2^(k - 1) and 2^k (without its sign)."""
    return v.bit_length() if isinstance(v, int) else math.frexp(v)[1]


def as_written(v):
    """A finite number as an exact fraction, a float as its shortest decimal text: 0.1 is 1/10, not
    the float's binary value 0.1000000000000000055."""
    return Fraction(repr(v)) if isinstance(v, float) else Fraction(v)


def scaled(v, k):
    """v times 2^k (exact; inf when that is too large for a number)."""
    if isinstance(v, complex):
        return complex(scaled(v.real, k), scaled(v.imag, k))
    try:
        return math.ldexp(v, k)
    except OverflowError:
        return math.copysign(math.inf, v)
