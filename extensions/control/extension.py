# extensions/control/extension.py - `import "control"`: control-system simulation.
#
#   import "control"
#   mem plant = control.transfer_function([1], [1, 2, 1])     # 1 / (s^2 + 2s + 1)
#   mem loop = control.closed_loop(control.series(control.pid(2, 1, 0), plant))
#   mem r = control.step(loop, 10)                             # {t: [...], y: [...]}
#   show(control.step_info(r))
#
# Pure computation with the Python standard library only (BranLang Engineering, roadmap M5).
# Systems are transfer functions G(s) = num(s) / den(s), stored as BranLang objects
# {"num": [...], "den": [...], "text": "..."} with coefficients in descending powers of s.
#
# Time responses convert G(s) to state space (controllable canonical form) and step it
# exactly: the matrix exponential gives the discrete-time update, with the input held
# linear between samples (first-order hold). That is exact for steps and impulses, and
# stable for stiff systems, unlike a fixed-step ODE solver.
import cmath
import math
from fractions import Fraction

from branlang.stdlib import _check as check
from branlang.stdlib._complex import Complex, clean
from branlang.stdlib.solve import as_written

MAX_STEPS = 100_000
MAX_POINTS = 10_000
MAX_ORDER = 50


def build(ctx):
    E = ctx.Error
    fmt = check.fmt
    show_value = check.show_value

    # ---- transfer function values ------------------------------------------
    def strip(poly):
        """Drop leading zeros; the zero polynomial stays [0]."""
        i = 0
        while i < len(poly) - 1 and poly[i] == 0:
            i += 1
        return poly[i:]

    def coefficients(name, v, what):
        if isinstance(v, list):
            if not v:
                raise E(f"{name}(): the {what} is empty; give at least one coefficient, e.g. [1].")
            for i, item in enumerate(v):
                if not check.is_real(item) or not math.isfinite(item):
                    raise E(f"{name}(): the {what} must contain only finite numbers, "
                            f"but item {i} is {show_value(item) if not check.is_real(item) else fmt(item)}.")
            return strip(list(v))
        if check.is_real(v) and math.isfinite(v):
            return [v]
        raise E(f"{name}(): the {what} must be an array of coefficients (highest power of s first, "
                f"e.g. [1, 2, 1] for s^2 + 2s + 1), not {show_value(v)}.")

    def poly_text(p):
        """[1, 3, 2] -> 's^2 + 3s + 2', [2] -> '2', [-1, 0, 0.5] -> '-s^2 + 0.5'."""
        n = len(p) - 1
        terms = []
        for i, c in enumerate(p):
            power = n - i
            if c == 0:
                continue
            size = abs(c)
            if power == 0:
                body = fmt(size)
            else:
                var = "s" if power == 1 else f"s^{power}"
                body = var if size == 1 else f"{fmt(size)}{var}"
            if not terms:
                terms.append(("-" if c < 0 else "") + body)
            else:
                terms.append(("- " if c < 0 else "+ ") + body)
        return " ".join(terms) if terms else "0"

    def system_text(num, den):
        top, bottom = poly_text(num), poly_text(den)
        if bottom == "1":
            return top
        if len([c for c in num if c != 0]) > 1:
            top = f"({top})"
        if len([c for c in den if c != 0]) > 1 or (len(den) == 1 and den[0] < 0):
            bottom = f"({bottom})"
        return f"{top} / {bottom}"

    def make(num, den):
        num = strip([clean(c) for c in num])
        den = strip([clean(c) for c in den])
        return {"num": num, "den": den, "text": system_text(num, den)}

    def system(name, v, what="the system"):
        """A transfer function object (or a plain number, a static gain) -> (num, den)."""
        if check.is_real(v) and math.isfinite(v):
            return [v], [1]
        if isinstance(v, dict) and "num" in v and "den" in v:
            num = coefficients(name, v["num"], f"numerator of {what}")
            den = coefficients(name, v["den"], f"denominator of {what}")
            if den == [0]:
                raise E(f"{name}(): the denominator of {what} is 0, so it is not a valid system.")
            order = max(len(num), len(den)) - 1
            if order > MAX_ORDER:
                raise E(f"{name}(): {what} has order {order}; this module handles at most {MAX_ORDER}.")
            return num, den
        raise E(f"{name}(): {what} must be a transfer function made with control.tf(num, den) "
                f"(or a number for a plain gain), not {show_value(v)}.")

    # ---- polynomial helpers ------------------------------------------------
    def padd(a, b):
        n = max(len(a), len(b))
        a = [0] * (n - len(a)) + list(a)
        b = [0] * (n - len(b)) + list(b)
        return [x + y for x, y in zip(a, b)]

    def pmul(a, b):
        out = [0] * (len(a) + len(b) - 1)
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                out[i + j] += x * y
        return out

    def peval(p, s):
        v = 0
        for c in p:
            v = v * s + c
        return v

    def root_size(p):
        """The k for which 2^k is about the size of the largest root of p (descending coefficients): in
        units of 2^k no coefficient is much larger than the leading one. 0 when every root is 0."""
        lead = math.log2(abs(p[0]))
        return round(max(((math.log2(abs(c)) - lead) / i for i, c in enumerate(p) if i and c != 0), default=0))

    def rescale(p, k, first=0):
        """The coefficients of p after s = 2^k s', divided by 2^(k first), 2^(k (first + 1)), ..."""
        return [math.ldexp(c, -k * (first + i)) for i, c in enumerate(p)]

    def poly_roots(p):
        """All roots of a real polynomial (descending coefficients), as Python complex numbers.
        Aberth's method, then Newton polishing; clusters of a multiple root are averaged."""
        p = [float(c) for c in strip(list(p))]
        zeros_at_origin = 0
        while len(p) > 1 and p[-1] == 0:
            p.pop()
            zeros_at_origin += 1
        n = len(p) - 1
        roots = []
        if n == 1:
            roots = [complex(-p[1] / p[0])]
        elif n >= 2:
            # Work in s' = s / 2^k, so that slow systems (poles near 0.001) and fast ones are solved alike.
            size = root_size(p)
            a = [c / p[0] for c in rescale(p, size)]
            d = [c * (n - i) for i, c in enumerate(a[:-1])]  # derivative
            radius = 1 + max(abs(c) for c in a[1:])            # Cauchy bound
            # A smaller, tighter starting circle: the geometric mean of the roots' sizes.
            start = abs(a[-1]) ** (1.0 / n)
            start = min(max(start, 1e-3), radius)
            z = [start * cmath.exp(1j * (2 * math.pi * k / n + 0.4)) for k in range(n)]
            for _ in range(800):
                biggest = 0.0
                for k in range(n):
                    pk, dk = peval(a, z[k]), peval(d, z[k])
                    if pk == 0:
                        continue
                    ratio = pk / dk if dk != 0 else complex(1e-3, 1e-3)
                    spread = sum(1 / (z[k] - z[j]) for j in range(n) if j != k and z[k] != z[j])
                    denom = 1 - ratio * spread
                    w = ratio / denom if denom != 0 else ratio
                    z[k] -= w
                    biggest = max(biggest, abs(w) / max(1.0, abs(z[k])))
                if biggest < 1e-15:
                    break
            roots = [r * 2.0 ** size for r in cluster(a, z)]
        return roots + [0j] * zeros_at_origin

    def derivative(p):
        n = len(p) - 1
        return [c * (n - i) for i, c in enumerate(p[:-1])] or [0.0]

    def cluster(a, z):
        """Floating point finds a root of multiplicity m as m roots spread around it (about
        1e-8 apart for a double root). Group such clusters and refine each one as a simple
        root of the (m-1)th derivative, which gives the multiple root to full accuracy."""
        out, used = [], [False] * len(z)
        # The higher the multiplicity the wider the spread, so wide groups are tried first.
        for i, radius in [(i, radius) for radius in (3e-2, 1e-2, 1e-3) for i in range(len(z))]:
            zi = z[i]
            if used[i]:
                continue
            group = [i]
            for j in range(len(z)):
                if j != i and not used[j] and abs(z[j] - zi) <= radius * abs(zi):
                    group.append(j)
            if len(group) > 1:
                m = len(group)
                derivs = [a]
                for _ in range(m):
                    derivs.append(derivative(derivs[-1]))
                r = sum(z[j] for j in group) / m
                for _ in range(20):  # Newton on the (m-1)th derivative
                    top, slope = peval(derivs[m - 1], r), peval(derivs[m], r)
                    if slope == 0:
                        break
                    step = top / slope
                    r -= step
                    if abs(step) <= 1e-16 * max(1.0, abs(r)):
                        break

                def small(p):
                    size = sum(abs(c) * abs(r) ** (len(p) - 1 - k) for k, c in enumerate(p))
                    return abs(peval(p, r)) <= 1e-12 * size

                if all(small(derivs[j]) for j in range(m)):  # really a multiple root
                    for j in group:
                        used[j] = True
                    out.extend([r] * m)
        return out + [zi for i, zi in enumerate(z) if not used[i]]

    def tidy_roots(roots):
        """Real roots as floats, complex ones as BranLang complex numbers in exact conjugate
        pairs; sorted by real part (largest first), then imaginary part (largest first)."""
        tidy = []
        for r in roots:
            size = max(1.0, abs(r))
            if abs(r.imag) <= 1e-9 * size:
                tidy.append(complex(r.real, 0.0))
            else:
                tidy.append(r)
        # Pair each root with positive imaginary part with its partner, and use exact conjugates.
        pos = [r for r in tidy if r.imag > 0]
        neg = [r for r in tidy if r.imag < 0]
        paired = []
        for r in pos:
            partner = min(neg, key=lambda q: abs(q - r.conjugate()), default=None)
            if partner is None or abs(partner - r.conjugate()) > 1e-6 * max(1.0, abs(r)):
                paired.append(r)  # cannot happen for real coefficients; keep the root as found
                continue
            neg.remove(partner)
            r = complex((r.real + partner.real) / 2, (r.imag - partner.imag) / 2)
            paired.extend([r, r.conjugate()])
        paired.extend(neg)
        paired.extend(r for r in tidy if r.imag == 0)
        paired.sort(key=lambda r: (-round(r.real, 9), -r.imag))
        result = []
        for r in paired:
            if r.imag == 0:
                result.append(clean(r.real, 10))
            else:
                result.append(Complex(clean(complex(r.real, r.imag), 10)))
        return result

    # ---- state space and exact stepping ------------------------------------
    def state_space(name, num, den, what="the system"):
        """Controllable canonical form (A, B, C, D) of a proper transfer function."""
        if len(num) > len(den):
            raise E(f"{name}(): {what} has a numerator of higher degree ({len(num) - 1}) than its "
                    f"denominator ({len(den) - 1}), so it is improper and cannot be simulated "
                    "(its response would contain impulses). For a PID controller, add a derivative "
                    "filter: control.pid(kp, ki, kd, 10).")
        n = len(den) - 1
        lead = den[0]
        a = [c / lead for c in den]
        b = [0.0] * (len(den) - len(num)) + [c / lead for c in num]
        D = b[0]
        r = [b[i] - D * a[i] for i in range(n + 1)]  # r[0] = 0
        A = [[0.0] * n for _ in range(n)]
        for i in range(n - 1):
            A[i][i + 1] = 1.0
        if n:
            A[n - 1] = [-a[n - j] for j in range(n)]
        B = [0.0] * n
        if n:
            B[n - 1] = 1.0
        C = [r[n - j] for j in range(n)]
        return A, B, C, D

    def matmul(X, Y):
        m = len(Y[0]) if Y else 0
        return [[sum(X[i][k] * Y[k][j] for k in range(len(Y))) for j in range(m)] for i in range(len(X))]

    def expm(M):
        """Matrix exponential: scaling and squaring with a Taylor series."""
        n = len(M)
        norm = max(sum(abs(v) for v in row) for row in M) if n else 0.0
        squarings = 0
        while norm > 0.5:
            norm /= 2
            squarings += 1
        scale = 2.0 ** squarings
        X = [[v / scale for v in row] for row in M]
        # Without the 1s of the identity matrix until the end: in e^X of a system with very fast and very slow
        # parts they would hide the digits of the slow ones.
        result = [[0.0] * n for _ in range(n)]
        term = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
        for k in range(1, 30):
            term = matmul(term, X)
            term = [[v / k for v in row] for row in term]
            result = [[r + t for r, t in zip(rr, tr)] for rr, tr in zip(result, term)]
            if max((abs(v) for row in term for v in row), default=0.0) < 1e-18:
                break
        for _ in range(squarings):  # (1 + R)^2 = 1 + (2 R + R^2)
            result = [[2 * r + s for r, s in zip(rr, sr)] for rr, sr in zip(result, matmul(result, result))]
        return [[v + 1.0 if i == j else v for j, v in enumerate(row)] for i, row in enumerate(result)]

    def discretise(A, B, h):
        """Phi = e^(A h), G0 = integral of e^(A s) B ds, G1 = integral of e^(A (h - s)) B s ds,
        all over [0, h], from one exponential of an augmented matrix."""
        n = len(A)
        M = [[0.0] * (n + 2) for _ in range(n + 2)]
        for i in range(n):
            for j in range(n):
                M[i][j] = A[i][j] * h
            M[i][n] = B[i] * h
        M[n][n + 1] = 1.0
        X = expm(M)
        Phi = [row[:n] for row in X[:n]]
        G0 = [X[i][n] for i in range(n)]
        G1 = [X[i][n + 1] * h for i in range(n)]  # undo the time scaling of the second integral
        return Phi, G0, G1

    def simulate(name, num, den, t_end, steps, inputs, impulse=False):
        """Outputs y at t = 0, h, ..., t_end for input samples `inputs` (linear between them).
        With impulse, the state starts at B, as a unit impulse at t = 0 leaves it."""
        # Time runs in units of the system's fastest time constant: otherwise the numbers in A differ by
        # many powers of ten for a fast system (1000^6 for six poles near 1000), and the result is noise.
        size = root_size(den)
        num, den = rescale(num, size, len(den) - len(num)), rescale(den, size)
        unit = 2.0 ** size
        A, B, C, D = state_space(name, num, den)
        n = len(A)
        h = t_end / steps * unit
        gain = unit if impulse else 1.0  # an impulse is shorter, so higher, in the faster time
        x = list(B) if impulse else [0.0] * n
        ys = []
        if n:
            Phi, G0, G1 = discretise(A, B, h)
        for k in range(steps + 1):
            u = inputs[k]
            y = (sum(c * xi for c, xi in zip(C, x)) + D * u) * gain
            if not math.isfinite(y):
                raise E(f"{name}(): the response grew too large to compute (it passed 1e308 near "
                        f"t = {fmt(clean(t_end * k / steps, 6))}); the system is unstable. Try a shorter time.")
            ys.append(clean(y))
            if k < steps and n:
                du = (inputs[k + 1] - u) / h
                x = [sum(Phi[i][j] * x[j] for j in range(n)) + G0[i] * u + G1[i] * du
                     for i in range(n)]
        ts = [clean(t_end * k / steps) for k in range(steps + 1)]
        return ts, ys

    def time_args(name, args, start):
        t_end = check.real(E, name, args[start], "t_end (the end time)")
        if not math.isfinite(t_end) or t_end <= 0:
            raise E(f"{name}(): t_end (the end time) must be a positive number, but it is {fmt(t_end)}.")
        steps = 500
        if len(args) > start + 1:
            steps = check.integer(E, name, args[start + 1], "steps", minimum=1)
            if steps > MAX_STEPS:
                raise E(f"{name}(): steps is too large ({fmt(steps)}); use at most {MAX_STEPS}.")
        return t_end, steps

    # ---- members -------------------------------------------------------------
    def _tf(args):
        name = "control.tf"
        check.count(E, name, args, 2, "two arrays: control.tf(num, den), e.g. control.tf([1], [1, 2, 1]) "
                                      "for 1 / (s^2 + 2s + 1)")
        num = coefficients(name, args[0], "numerator")
        den = coefficients(name, args[1], "denominator")
        if den == [0]:
            raise E(f"{name}(): the denominator is 0, so this is not a valid transfer function.")
        if len(den) - 1 > MAX_ORDER:
            raise E(f"{name}(): the denominator has degree {len(den) - 1}; this module handles at most {MAX_ORDER}.")
        return make(num, den)

    def _first_order(args):
        name = "control.first_order"
        check.count(E, name, args, 2, "a gain and a time constant: control.first_order(k, tau) "
                                      "for k / (tau s + 1)")
        k = check.real(E, name, args[0], "k (the gain)")
        tau = check.real(E, name, args[1], "tau (the time constant)")
        if not tau > 0:
            raise E(f"{name}(): tau (the time constant) must be greater than 0, but it is {fmt(tau)}.")
        return make([k], [tau, 1])

    def _second_order(args):
        name = "control.second_order"
        check.count(E, name, args, (2, 3), "control.second_order(wn, zeta) or control.second_order(wn, zeta, k) "
                                           "for k wn^2 / (s^2 + 2 zeta wn s + wn^2)")
        wn = check.real(E, name, args[0], "wn (the natural frequency)")
        zeta = check.real(E, name, args[1], "zeta (the damping ratio)")
        k = check.real(E, name, args[2], "k (the gain)") if len(args) == 3 else 1
        if not wn > 0:
            raise E(f"{name}(): wn (the natural frequency) must be greater than 0, but it is {fmt(wn)}.")
        return make([k * wn * wn], [1, 2 * zeta * wn, wn * wn])

    def _describe(args):
        name = "control.describe"
        check.count(E, name, args, 1, "one system: control.describe(sys)")
        num, den = system(name, args[0])
        return system_text(strip([clean(c) for c in num]), strip([clean(c) for c in den]))

    def _series(args):
        name = "control.series"
        if len(args) < 2:
            raise E(f"{name}() takes two or more systems, one after the other: control.series(a, b), "
                    f"but got {check.plural(len(args), 'argument')}.")
        num, den = [1], [1]
        for i, v in enumerate(args):
            n, d = system(name, v, f"system {i + 1}")
            num, den = pmul(num, n), pmul(den, d)
        return make(num, den)

    def _parallel(args):
        name = "control.parallel"
        if len(args) < 2:
            raise E(f"{name}() takes two or more systems whose outputs are added: control.parallel(a, b), "
                    f"but got {check.plural(len(args), 'argument')}.")
        num, den = [0], [1]
        for i, v in enumerate(args):
            n, d = system(name, v, f"system {i + 1}")
            num, den = padd(pmul(num, d), pmul(n, den)), pmul(den, d)
        return make(num, den)

    def _feedback(args):
        name = "control.feedback"
        check.count(E, name, args, (1, 3), "control.feedback(g), control.feedback(g, h) or "
                                           "control.feedback(g, h, sign) (sign -1 = negative feedback, the default)")
        ng, dg = system(name, args[0], "g (the forward path)")
        nh, dh = system(name, args[1], "h (the feedback path)") if len(args) > 1 else ([1], [1])
        sign = -1
        if len(args) == 3:
            sign = args[2]
            if sign not in (1, -1) or isinstance(sign, bool):
                raise E(f"{name}(): sign must be -1 (negative feedback) or 1 (positive feedback), "
                        f"not {show_value(sign) if not check.is_real(sign) else fmt(sign)}.")
        num = pmul(ng, dh)
        loop = pmul(ng, nh)
        den = padd(pmul(dg, dh), [c * -sign for c in loop])
        if strip([clean(c) for c in den]) == [0]:
            raise E(f"{name}(): 1 + g*h is 0 for every s, so the closed loop is not defined.")
        return make(num, den)

    def _pid(args):
        name = "control.pid"
        check.count(E, name, args, (3, 4), "control.pid(kp, ki, kd) or control.pid(kp, ki, kd, N) "
                                           "where N is the derivative filter (e.g. 10)")
        kp = check.real(E, name, args[0], "kp")
        ki = check.real(E, name, args[1], "ki")
        kd = check.real(E, name, args[2], "kd")
        N = None
        if len(args) == 4:
            N = check.real(E, name, args[3], "N (the derivative filter)")
            if not N > 0:
                raise E(f"{name}(): N (the derivative filter) must be greater than 0, but it is {fmt(N)}.")
        if kd == 0 or N is None:
            # kp + ki/s + kd s
            if ki == 0:
                return make([kd, kp], [1])
            return make([kd, kp, ki], [1, 0])
        # kp + ki/s + kd N s / (s + N)
        if ki == 0:
            return make([kp + kd * N, kp * N], [1, N])
        return make([kp + kd * N, kp * N + ki, ki * N], [1, N, 0])

    def _poles(args):
        name = "control.poles"
        check.count(E, name, args, 1, "one system: control.poles(sys)")
        num, den = system(name, args[0])
        return tidy_roots(poly_roots(den))

    def _zeros(args):
        name = "control.zeros"
        check.count(E, name, args, 1, "one system: control.zeros(sys)")
        num, den = system(name, args[0])
        if num == [0]:
            raise E(f"{name}(): the numerator is 0 (the system is always 0), so its zeros are not defined.")
        return tidy_roots(poly_roots(num))

    def _is_stable(args):
        name = "control.is_stable"
        check.count(E, name, args, 1, "one system: control.is_stable(sys)")
        num, den = system(name, args[0])
        for p in poly_roots(den):
            if not p.real < -1e-9 * abs(p):
                return False
        return True

    def _dc_gain(args):
        name = "control.dc_gain"
        check.count(E, name, args, 1, "one system: control.dc_gain(sys)")
        num, den = system(name, args[0])
        if den[-1] == 0:
            if num[-1] == 0:
                raise E(f"{name}(): both the numerator and the denominator are 0 at s = 0; cancel the "
                        "common factor s first.")
            raise E(f"{name}(): the system has a pole at s = 0 (an integrator), so its DC gain is infinite.")
        return clean(num[-1] / den[-1])

    def _step(args):
        name = "control.step"
        check.count(E, name, args, (2, 3), "control.step(sys, t_end) or control.step(sys, t_end, steps)")
        num, den = system(name, args[0])
        t_end, steps = time_args(name, args, 1)
        ts, ys = simulate(name, num, den, t_end, steps, [1.0] * (steps + 1))
        return {"t": ts, "y": ys}

    def _impulse(args):
        name = "control.impulse"
        check.count(E, name, args, (2, 3), "control.impulse(sys, t_end) or control.impulse(sys, t_end, steps)")
        num, den = system(name, args[0])
        state_space(name, num, den)  # an improper system is refused before the times are checked
        t_end, steps = time_args(name, args, 1)
        # A unit impulse sets the state to B at t = 0+; any direct feedthrough D adds a spike
        # at t = 0 that cannot be drawn, so it is left out (as most textbooks and tools do).
        ts, ys = simulate(name, num, den, t_end, steps, [0.0] * (steps + 1), impulse=True)
        return {"t": ts, "y": ys}

    def _response(args):
        name = "control.response"
        check.count(E, name, args, (3, 4), "control.response(sys, input, t_end) or "
                                           "control.response(sys, input, t_end, steps), where input is a "
                                           "function of t, a number, or an array of values")
        num, den = system(name, args[0])
        t_end, steps = time_args(name, args, 2)
        u = args[1]
        if isinstance(u, list):
            values = check.real_list(E, name, u, "the input array", min_len=2)
            if len(args) == 4 and len(values) != steps + 1:
                raise E(f"{name}(): the input array has {len(values)} values, but {steps} steps need "
                        f"{steps + 1} (one for each time, from 0 to t_end).")
            steps = len(values) - 1
            if steps > MAX_STEPS:
                raise E(f"{name}(): the input array is too long ({len(values)} values); use at most {MAX_STEPS + 1}.")
            inputs = [float(v) for v in values]
        elif check.is_real(u):
            inputs = [float(u)] * (steps + 1)
        elif ctx.is_callable(u):
            inputs = [check.call_real(E, ctx, name, u, [clean(t_end * k / steps)], "input")
                      for k in range(steps + 1)]
        else:
            raise E(f"{name}(): the input must be a function of t (e.g. fn(t) => math.sin(t)), a number, "
                    f"or an array of values, not {show_value(u)}.")
        for v in inputs:
            if not math.isfinite(v):
                raise E(f"{name}(): the input values must be finite numbers.")
        ts, ys = simulate(name, num, den, t_end, steps, inputs)
        return {"t": ts, "u": [clean(v) for v in inputs], "y": ys}

    def _step_info(args):
        name = "control.step_info"
        check.count(E, name, args, 1, "one result from control.step: control.step_info(result)")
        r = args[0]
        if not (isinstance(r, dict) and isinstance(r.get("t"), list) and isinstance(r.get("y"), list)):
            raise E(f"{name}(): give it the result of control.step(sys, t_end) (an object with t and y), "
                    f"not {show_value(r)}.")
        t = check.real_list(E, name, r["t"], "t", min_len=3)
        y = check.real_list(E, name, r["y"], "y", min_len=3)
        if len(t) != len(y):
            raise E(f"{name}(): t and y must have the same length, but t has {len(t)} values and y has {len(y)}.")
        final = y[-1]
        if final == 0 or not math.isfinite(final):
            raise E(f"{name}(): the final value is {fmt(final)}, so rise time, overshoot and settling "
                    "time are not defined. Is the system stable, with a DC gain that is not 0?")
        sign = 1 if final > 0 else -1
        v = [sign * yi for yi in y]   # work with a positive final value
        f = sign * final
        start = v[0]

        falling = f < start  # e.g. (s + 0.5) / (s + 1) jumps to 1, then falls to 0.5

        def crossing(level):
            for k in range(1, len(v)):
                if (v[k] <= level) if falling else (v[k] >= level):
                    if v[k] == v[k - 1]:
                        return t[k]
                    return t[k - 1] + (level - v[k - 1]) * (t[k] - t[k - 1]) / (v[k] - v[k - 1])
            return None

        t10 = crossing(start + 0.1 * (f - start))
        t90 = crossing(start + 0.9 * (f - start))
        rise = t90 - t10 if t10 is not None and t90 is not None else None
        if abs(f - start) <= 1e-3 * f:
            rise = None  # it ends where it started, so nothing rises or falls

        band = 0.02 * f
        last_out = None
        for k in range(len(v) - 1, -1, -1):
            if abs(v[k] - f) > band:
                last_out = k
                break
        if last_out is None:
            settling = t[0]
        else:
            k = last_out
            edge = f + band if v[k] > f else f - band
            if v[k + 1] == v[k]:
                settling = t[k + 1]
            else:
                settling = t[k] + (edge - v[k]) * (t[k + 1] - t[k]) / (v[k + 1] - v[k])

        # The peak, refined with a parabola through the highest sample and its neighbours.
        k = max(range(len(v)), key=lambda i: v[i])
        peak, peak_time = v[k], t[k]
        if 0 < k < len(v) - 1:
            a, b, c = v[k - 1], v[k], v[k + 1]
            curve = a - 2 * b + c
            if curve < 0 and abs(t[k + 1] - t[k] - (t[k] - t[k - 1])) <= 1e-9 * abs(t[k + 1] - t[k - 1]):
                shift = 0.5 * (a - c) / curve
                peak = b - 0.25 * (a - c) * shift
                peak_time = t[k] + shift * (t[k + 1] - t[k])
        overshoot = max(0.0, (peak - f) / f * 100)
        return {
            "rise_time": clean(rise, 10) if rise is not None else None,
            "settling_time": clean(settling, 10),
            "overshoot": clean(overshoot, 10),
            "peak": clean(sign * peak, 10),
            "peak_time": clean(peak_time, 10),
            "final_value": clean(final, 10),
        }

    def _bode(args):
        name = "control.bode"
        check.count(E, name, args, (3, 4), "control.bode(sys, w_min, w_max) or "
                                           "control.bode(sys, w_min, w_max, points)")
        num, den = system(name, args[0])
        w_min = check.real(E, name, args[1], "w_min (the lowest frequency, rad/s)")
        w_max = check.real(E, name, args[2], "w_max (the highest frequency, rad/s)")
        if not (math.isfinite(w_min) and math.isfinite(w_max) and 0 < w_min < w_max):
            raise E(f"{name}(): the frequencies must satisfy 0 < w_min < w_max, but w_min is {fmt(w_min)} "
                    f"and w_max is {fmt(w_max)}.")
        points = 200
        if len(args) == 4:
            points = check.integer(E, name, args[3], "points", minimum=2)
            if points > MAX_POINTS:
                raise E(f"{name}(): points is too large ({fmt(points)}); use at most {MAX_POINTS}.")
        if num == [0]:
            raise E(f"{name}(): the system is always 0, so its gain in dB is minus infinity.")
        lo, hi = math.log10(w_min), math.log10(w_max)
        ws = [10 ** (lo + (hi - lo) * k / (points - 1)) for k in range(points)]
        ws[0], ws[-1] = float(w_min), float(w_max)
        zs, ps = poly_roots(num), poly_roots(den)
        gain_sign = (num[0] > 0) == (den[0] > 0)
        mags, phases = [], []

        def angle(r, w):
            """The phase of (jw - r) in degrees, continuous in w: for a complex root in the right half plane
            atan2 alone jumps from -180 to 180 where w passes the root. (A calculated real root can have an imaginary
            part of 1e-17, which doesn't count.)"""
            degrees = math.degrees(math.atan2(w - r.imag, -r.real))
            return degrees - 360 if r.real > 0 and w >= r.imag > 1e-9 * abs(r) else degrees

        for w in ws:
            s = complex(0, w)
            top, bottom = peval(num, s), peval(den, s)
            if bottom == 0:
                raise E(f"{name}(): the system has a pole at s = j{fmt(clean(w))}, where the gain is infinite. "
                        "Choose a frequency range that does not hit it exactly.")
            if top == 0:
                raise E(f"{name}(): the system has a zero at s = j{fmt(clean(w))}, where the gain is minus "
                        "infinity in dB. Choose a frequency range that does not hit it exactly.")
            mags.append(clean(20 * math.log10(abs(top / bottom)), 10))
            # Phase from each zero and pole separately, so it is continuous (unwrapped).
            phase = 0.0 if gain_sign else -180.0
            for z in zs:
                phase += angle(z, w)
            for p in ps:
                phase -= angle(p, w)
            phases.append(clean(phase, 10))
        return {"w": [clean(w) for w in ws], "magnitude_db": mags, "phase_deg": phases}

    def crossings(p):
        """The w >= 0 where p is 0; p[m] is the (exact) coefficient of w^(2m)."""
        largest = max(map(abs, p), default=0)
        if not largest:  # 0 everywhere, so nothing crosses
            return []
        squares = poly_roots([float(c / largest) for c in reversed(p)])
        return [math.sqrt(x.real) for x in squares if x.real > 0 and abs(x.imag) <= 1e-9 * abs(x)]

    def _margin(args):
        """Gain and phase margin from the exact crossings, so that no narrow one is missed between two frequencies."""
        name = "control.margin"
        check.count(E, name, args, 1, "one open-loop system: control.margin(sys)")
        num, den = system(name, args[0])
        if num == [0]:
            raise E(f"{name}(): the system is always 0, so it has no margins.")
        # s = 2^k s' makes the poles about 1 in size; lowest power first, with s replaced by -s in the second of a pair.
        k = root_size(den) or root_size(num)
        n, d = ([as_written(c) * Fraction(2) ** (k * i) for i, c in enumerate(reversed(p))] for p in (num, den))
        n_, d_ = ([-c if i % 2 else c for i, c in enumerate(p)] for p in (n, d))
        nd, nn, dd = pmul(n, d_), pmul(n, n_), pmul(d, d_)
        def on_axis(p, first):  # p(jw): the real (first = 0) or imaginary (first = 1, divided by w) part in powers of w^2
            return [-c if m % 2 else c for m, c in enumerate(p[first::2])]
        real, imaginary = on_axis(nd, 0), on_axis(nd, 1)
        size = len(nn) - len(dd)
        equal = on_axis([a - b for a, b in zip(nn + [0] * -size, dd + [0] * size)], 0)  # |num|^2 - |den|^2

        def response(w):
            top, bottom = (peval([float(c) for c in reversed(p)], complex(0, w)) for p in (n, d))
            return top / bottom if bottom else None

        gains, phases = [], []
        for w in [0.0] + crossings(imaginary):  # where the phase is -180 degrees
            terms = [float(c) * w ** (2 * m) for m, c in enumerate(real)]
            g = response(w)
            if g is not None and sum(terms) < -1e-9 * sum(map(abs, terms)):
                gains.append((1 / abs(g), w))
        for w in crossings(equal):  # where the gain is 1
            g = response(w)
            if g is not None:
                phases.append((math.degrees(cmath.phase(-g)), w))
        gain, gain_w = min(gains, key=lambda found: abs(math.log(found[0])), default=(None, None))
        phase, phase_w = min(phases, key=lambda found: abs(found[0]), default=(None, None))
        def tidy(v, scale=1.0):
            return None if v is None else clean(v * scale, 10)
        closed = strip(padd(num, den))
        return {"gain_margin": tidy(gain), "gain_margin_db": None if gain is None else clean(20 * math.log10(gain), 10),
                "phase_margin": tidy(phase), "w_phase_180": tidy(gain_w, 2.0 ** k), "w_gain_1": tidy(phase_w, 2.0 ** k),
                "stable": closed != [0] and all(p.real < -1e-9 * abs(p) for p in poly_roots(closed))}

    return {
        "tf": _tf,
        "first_order": _first_order,
        "second_order": _second_order,
        "describe": _describe,
        "series": _series,
        "parallel": _parallel,
        "feedback": _feedback,
        "pid": _pid,
        "poles": _poles,
        "zeros": _zeros,
        "is_stable": _is_stable,
        "dc_gain": _dc_gain,
        "step": _step,
        "impulse": _impulse,
        "response": _response,
        "step_info": _step_info,
        "bode": _bode,
        "margin": _margin,
    }
