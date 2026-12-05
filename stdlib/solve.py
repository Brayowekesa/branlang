# stdlib/solve.py - `import "solve"`: equations, roots, derivatives, integrals, ODEs.
#
#   import "solve"
#   show(solve.quadratic(1, -3, 2))                 # [1.0, 2.0]
#   show(solve.root(fn(x) => x * x - 2, 0, 2))      # 1.41421356237
#   show(solve.integrate(fn(x) => x ** 2, 0, 3))    # 9.0
#
# Results of approximate methods (root, diff, integrate, ode, linear) are rounded to
# 12 significant digits to hide floating-point noise.
import math

from stdlib import _check as check
from stdlib._complex import Complex, clean

MAX_ITERATIONS = 200


def build(ctx):
    E = ctx.Error
    fmt = check.fmt

    # ---- quadratic ----------------------------------------------------------
    def _quadratic(args):
        name = "solve.quadratic"
        check.count(E, name, args, 3, "three numbers: solve.quadratic(a, b, c) for a*x^2 + b*x + c = 0")
        a, b, c = (check.real(E, name, v, label) for v, label in zip(args, ("a", "b", "c")))
        if a == 0:
            if b == 0:
                raise E(f"{name}(): a and b are both 0, so there is no x to solve for.")
            raise E(f"{name}(): a is 0, so this is not a quadratic. "
                    f"The linear equation b*x + c = 0 has the single root x = -c/b = {fmt(clean(-c / b))}.")
        disc = b * b - 4 * a * c
        if disc == 0:
            return [clean(-b / (2 * a))]
        if disc > 0:
            # Numerically stable form: avoids cancellation when b*b is much larger than 4ac.
            q = -(b + math.copysign(math.sqrt(disc), b)) / 2
            return sorted([clean(q / a), clean(c / q)])
        re = clean(-b / (2 * a))
        im = clean(math.sqrt(-disc) / (2 * abs(a)))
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
        size = max(abs(fa), abs(fb))
        if abs(fa) < abs(fb):
            a, b, fa, fb = b, a, fb, fa
        c, fc, d = a, fa, a
        bisected = True
        for _ in range(MAX_ITERATIONS):
            if fb == 0 or abs(b - a) <= 4e-16 * max(1.0, abs(b)):
                break
            if fa != fc and fb != fc:  # inverse quadratic interpolation
                s = (a * fb * fc / ((fa - fb) * (fa - fc)) + b * fa * fc / ((fb - fa) * (fb - fc))
                     + c * fa * fb / ((fc - fa) * (fc - fb)))
            else:  # secant
                s = b - fb * (b - a) / (fb - fa)
            tol = 2e-16 * max(1.0, abs(b))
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
        if abs(fb) > 1e-6 * size:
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
        for _ in range(MAX_ITERATIONS):
            if f1 == 0:
                return x1
            if f1 == f0:
                raise E(f"{name}(): the function is flat near x = {fmt(x1)} (f(x) = {fmt(f1)}), so the "
                        "search cannot continue. Try another guess, or an interval: solve.root(f, a, b).")
            x2 = x1 - f1 * (x1 - x0) / (f1 - f0)
            if not math.isfinite(x2) or abs(x2) > 1e15 * max(1.0, abs(guess)):
                break
            x0, f0 = x1, f1
            x1 = x2
            f1 = check.call_real(E, ctx, name, f, [x1])
            if abs(x1 - x0) <= 1e-14 * max(1.0, abs(x1)):
                if abs(f1) <= 1e-9 * max(1.0, start_size):
                    return x1
                break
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
        x = gauss_solve(E, name, [list(row) for row in A], [[v] for v in b])
        return [clean(row[0]) for row in x]

    # ---- calculus -----------------------------------------------------------
    def _diff(args):
        name = "solve.diff"
        check.count(E, name, args, 2, "a function and a point: solve.diff(f, x)")
        f = check.function(E, ctx, name, args[0])
        x = check.real(E, name, args[1], "x")
        h = 1e-3 * max(1.0, abs(x))
        h = (x + h) - x  # make x + h exact in floating point
        fp1, fm1 = check.call_real(E, ctx, name, f, [x + h]), check.call_real(E, ctx, name, f, [x - h])
        fp2, fm2 = check.call_real(E, ctx, name, f, [x + 2 * h]), check.call_real(E, ctx, name, f, [x - 2 * h])
        # Five-point central difference: exact for polynomials up to degree 4.
        return clean((fm2 - 8 * fm1 + 8 * fp1 - fp2) / (12 * h), 10)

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
        total, scale = adaptive_simpson(lambda x: check.call_real(E, ctx, name, f, [x]), a, b)
        if abs(total) <= 1e-13 * scale:
            return 0.0  # e.g. sin over a full period: what is left is rounding noise
        return clean(total)

    def adaptive_simpson(f, a, b):
        pieces = 16
        xs = [a + (b - a) * i / (2 * pieces) for i in range(2 * pieces + 1)]
        ys = [f(x) for x in xs]
        # Tolerance relative to the size of the integrand (the integral itself may be 0).
        scale = sum(abs(y) for y in ys) / len(ys) * abs(b - a)
        tol = 1e-13 * scale if scale > 0 else 1e-300
        total = 0.0
        stack = []
        for i in range(pieces):
            x0, xm, x1 = xs[2 * i], xs[2 * i + 1], xs[2 * i + 2]
            y0, ym, y1 = ys[2 * i], ys[2 * i + 1], ys[2 * i + 2]
            stack.append((x0, xm, x1, y0, ym, y1, (x1 - x0) / 6 * (y0 + 4 * ym + y1), tol / pieces, 0))
        evaluations = 0
        while stack:
            x0, xm, x1, y0, ym, y1, whole, eps, depth = stack.pop()
            lm, rm = (x0 + xm) / 2, (xm + x1) / 2
            ylm, yrm = f(lm), f(rm)
            evaluations += 2
            left = (xm - x0) / 6 * (y0 + 4 * ylm + ym)
            right = (x1 - xm) / 6 * (ym + 4 * yrm + y1)
            error = left + right - whole
            if depth >= 40 or abs(error) <= 15 * eps or evaluations > 50000:
                total += left + right + error / 15  # Richardson extrapolation
            else:
                stack.append((x0, lm, xm, y0, ylm, ym, left, eps / 2, depth + 1))
                stack.append((xm, rm, x1, ym, yrm, y1, right, eps / 2, depth + 1))
        return total, scale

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
            raise E(f"{name}(): steps is too large ({steps}); use at most 1000000.")
        system = isinstance(y0, list)
        if system:
            y0 = check.real_list(E, name, y0, "y0")
        else:
            check.real(E, name, y0, "y0 (the starting value)")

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
                        raise E(f"{name}(): f(t, y) must return finite numbers, but {where} returned {result}.")
                return result
            if not check.is_real(result):
                raise E(f"{name}(): f(t, y) must return a number (dy/dt), but {where} returned "
                        f"{check.show_value(result)}.")
            if not math.isfinite(result):
                raise E(f"{name}(): {where} is {fmt(result)}; the solution blew up. Try a shorter time "
                        "span or more steps.")
            return result

        def add(y, k, factor):
            if system:
                return [yi + factor * ki for yi, ki in zip(y, k)]
            return y + factor * k

        h = (t1 - t0) / steps
        ts, ys = [t0], [y0]
        y = y0
        for i in range(steps):
            t = t0 + (t1 - t0) * i / steps
            k1 = rate(t, y)
            k2 = rate(t + h / 2, add(y, k1, h / 2))
            k3 = rate(t + h / 2, add(y, k2, h / 2))
            k4 = rate(t + h, add(y, k3, h))
            if system:
                y = [yi + h / 6 * (a + 2 * b + 2 * c + d) for yi, a, b, c, d in zip(y, k1, k2, k3, k4)]
            else:
                y = y + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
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
    pivoting. A and B are fresh copies and are modified. Used by solve.linear and matrix.inverse."""
    n = len(A)
    outcome = "it has no inverse" if name.endswith("inverse") else "there is no unique solution"
    biggest = max((abs(v) for row in A for v in row), default=0)
    if biggest == 0:
        raise E(f"{name}(): the matrix is all zeros, so {outcome}.")
    tiny = biggest * n * 1e-13
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[pivot][col]) <= tiny:
            raise E(f"{name}(): the matrix is singular (some rows depend on the others), "
                    f"so {outcome}.")
        A[col], A[pivot] = A[pivot], A[col]
        B[col], B[pivot] = B[pivot], B[col]
        for r in range(col + 1, n):
            factor = A[r][col] / A[col][col]
            if factor:
                A[r] = [a - factor * p for a, p in zip(A[r], A[col])]
                B[r] = [b - factor * p for b, p in zip(B[r], B[col])]
    X = [None] * n
    for r in range(n - 1, -1, -1):
        X[r] = [(B[r][k] - sum(A[r][c] * X[c][k] for c in range(r + 1, n))) / A[r][r]
                for k in range(len(B[r]))]
    return X
