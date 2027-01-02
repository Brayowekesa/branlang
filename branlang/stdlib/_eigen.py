# stdlib/_eigen.py - eigenvalues and eigenvectors, for the matrix module. Not a module users import.
import cmath
import math

from . import check_time
from ._complex import clean
from .solve import as_written

EPS = 2.0 ** -52


def eigen(m):
    """[(value, vector), ...], sorted by value; None when the search does not settle (not seen with ordinary numbers)."""
    n = len(m)
    size = max(abs(v) for row in m for v in row)
    if size == 0:
        return [(0.0, [float(i == k) for i in range(n)]) for k in range(n)]
    shift = math.frexp(size)[1]  # numbers near 1, so that no square is too large or too small
    a = [[v * 2.0 ** -shift if abs(shift) < 1000 else v / size for v in row] for row in m]
    back = 2.0 ** shift if abs(shift) < 1000 else size
    if all(a[i][j] == a[j][i].conjugate() for i in range(n) for j in range(i + 1)):
        pairs = symmetric(a)
    elif n == 2 and not any(isinstance(v, complex) for row in m for v in row):
        pairs = two_by_two(m, 1 / back)
    else:
        pairs = general(a)
    if pairs is None:
        return None
    real = not any(isinstance(v, complex) for row in m for v in row)
    top = max(abs(value) for value, _ in pairs)
    tiny = [k for k in range(n) if abs(complex(pairs[k][0]).real) < 4 * n * EPS * top]
    if real and n <= 12 and tiny:
        # Next to the largest eigenvalue, a tiny one of a singular matrix is rounding noise: it is exactly 0.
        # The others are small, but real: 0, 5 and 1e16.
        tiny = sorted(tiny, key=lambda k: abs(pairs[k][0]))[:zeros(m, len(tiny))]
    result = []
    for k, (value, vector) in enumerate(pairs):
        value = complex(value)
        value = complex(0.0 if k in tiny or value.imag and abs(value.real) < 4 * n * EPS * top else value.real,
                        0.0 if abs(value.imag) < 4 * n * EPS * top else value.imag)
        if value.imag == 0:
            value = value.real
        result.append((clean(value * back), tidy(vector, real and isinstance(value, float))))
    return sorted(result, key=lambda pair: (complex(pair[0]).real, complex(pair[0]).imag))


def zeros(m, enough):
    """How many eigenvalues are 0, exactly, with the numbers as they are written; counting stops at `enough`."""
    m, n, power = [[as_written(v) for v in row] for row in m], len(m), 1
    while True:
        rows, lost = m, n
        while rows and rows[0]:
            pivot = next((row for row in rows if row[0]), None)
            if pivot is not None:
                lost -= 1
                rows = [[v - row[0] / pivot[0] * p for v, p in zip(row, pivot)] for row in rows if row is not pivot]
            rows = [row[1:] for row in rows]
        if lost in (0, n) or lost >= enough or power >= n:
            return lost
        # A matrix such as [[0, 1], [0, 0]] has more of them than it loses directions; its powers lose them all.
        m, power = [[sum(a * b for a, b in zip(row, column)) for column in zip(*m)] for row in m], power * 2


def added(values):
    """The sum, rounded after every step. (Python's sum() rounds complex numbers differently from version to version.)"""
    total = 0
    for v in values:
        total += v
    return total


def tidy(vector, real):
    """The same direction with length 1 and its largest part positive (and real)."""
    largest = max(vector, key=lambda v: round(abs(v), 9))
    factor = abs(largest) / largest / math.hypot(*map(abs, vector))
    vector = [v * factor for v in vector]
    if real:  # the QR method works with complex numbers, and leaves parts such as 1e-17j
        vector = [complex(v).real for v in vector]
        length = math.hypot(*vector)
        return [clean(v / length) if abs(v) > 1e-15 else 0.0 for v in vector]
    vector = [complex(*(part if abs(part) > 1e-14 else 0.0 for part in (complex(v).real, complex(v).imag))) for v in vector]
    if all(complex(v).imag == 0 for v in vector):
        return [complex(v).real for v in vector]
    return [clean(complex(v)) for v in vector]


def symmetric(a):
    """Jacobi's method: turn the matrix until only the diagonal is left. Accurate also for small eigenvalues."""
    n = len(a)
    a = [row[:] for row in a]
    real = not any(isinstance(v, complex) for row in a for v in row)
    vectors = [[float(i == j) for j in range(n)] for i in range(n)]  # the rows become the eigenvectors
    for _ in range(60):
        rest = math.hypot(*(abs(a[i][j]) for i in range(n) for j in range(i)))
        if rest < 1e-300 or rest <= 1e-17 * math.hypot(*(abs(a[i][i]) for i in range(n))):
            break
        for p in range(n - 1):
            check_time()
            for q in range(p + 1, n):
                off = a[p][q]
                length = abs(off)
                if length < 1e-300:
                    continue
                first, last = a[p][p].real, a[q][q].real
                theta = (last - first) / (2 * length)
                t = math.copysign(1, theta) / (abs(theta) + math.hypot(theta, 1))
                c = 1 / math.hypot(t, 1)
                s = t * c
                phase = off / length
                sp, cp = s * phase, c * phase
                row_p, row_q = a[p], a[q]
                a[p] = [c * u - sp * v for u, v in zip(row_p, row_q)]
                a[q] = [s * u + cp * v for u, v in zip(row_p, row_q)]
                # The columns p and q are the mirror image of these rows.
                for row, u, v in zip(a, a[p], a[q]):
                    row[p], row[q] = (u, v) if real else (u.conjugate(), v.conjugate())
                a[p][p], a[q][q] = first - t * length, last + t * length
                a[p][q] = a[q][p] = 0.0
                if not real:
                    sp, cp = sp.conjugate(), cp.conjugate()
                row_p, row_q = vectors[p], vectors[q]
                vectors[p] = [c * u - sp * v for u, v in zip(row_p, row_q)]
                vectors[q] = [s * u + cp * v for u, v in zip(row_p, row_q)]
    return [(a[k][k].real, vectors[k]) for k in range(n)]


def two_by_two(m, k):
    """Exactly, so that a double eigenvalue (critical damping) stays one and doesn't become -1+1e-8j and -1-1e-8j."""
    (a, b), (c, d) = ([as_written(v) for v in row] for row in m)
    middle, inside = (a + d) / 2, ((a - d) / 2) ** 2 + b * c
    scale = max(abs(v) for v in (a, b, c, d))
    root = cmath.sqrt(float(inside / scale ** 2))
    pairs = []
    large = float(middle / scale) + (root if middle >= 0 else -root)  # of the matrix divided by its largest entry
    if root.imag or not large:
        small = large.conjugate()
    else:  # not middle - root, which loses the digits of a small value
        small = float((a * d - b * c) / scale ** 2) / large
    for value in (small, large):
        first = [float(b / scale), value - float(a / scale)]
        second = [value - float(d / scale), float(c / scale)]
        vector = max(first, second, key=lambda v: abs(v[0]) + abs(v[1]))
        pairs.append((value * float(scale) * k, vector))
    return pairs


def general(a):
    """The QR method on complex numbers: a = Q T Q*, with an upper triangle T."""
    n = len(a)
    t = [[complex(v) for v in row] for row in a]
    q = [[complex(i == j) for j in range(n)] for i in range(n)]
    hessenberg(t, q)
    high, rounds = n - 1, 0
    while high > 0:
        low = high
        while low > 0:
            near = abs(t[low][low]) + abs(t[low - 1][low - 1]) or 1.0
            if abs(t[low][low - 1]) <= EPS * near:
                t[low][low - 1] = 0j
                break
            low -= 1
        if low == high:
            high, rounds = high - 1, 0
            continue
        rounds += 1
        if rounds > 300:
            return None
        if rounds % 12 == 0:  # an unusual shift, to get out of a circle
            shift = t[high][high] + abs(t[high][high - 1])
        else:  # the eigenvalue of the last 2x2 part that is closest to its corner
            p, r = t[high - 1][high - 1], t[high][high]
            half = (p - r) / 2
            root = cmath.sqrt(half * half + t[high - 1][high] * t[high][high - 1])
            other = half + root if abs(half + root) >= abs(half - root) else half - root
            shift = r - t[high - 1][high] * t[high][high - 1] / other if other else r
        qr_step(t, q, low, high, shift)
    return [(t[k][k], column(t, q, k)) for k in range(n)]


def hessenberg(t, q):
    """Make everything below the first line under the diagonal zero (Householder reflections)."""
    n = len(t)
    for k in range(n - 2):
        check_time()
        mirror = [t[i][k] for i in range(k + 1, n)]
        length = math.hypot(*map(abs, mirror))
        if length == 0 or not any(mirror[1:]):
            continue
        mirror[0] += length * (mirror[0] / abs(mirror[0]) if mirror[0] else 1)
        norm = math.hypot(*map(abs, mirror))
        mirror = [v / norm for v in mirror]
        for j in range(n):
            shared = 2 * added(v.conjugate() * t[k + 1 + i][j] for i, v in enumerate(mirror))
            for i, v in enumerate(mirror):
                t[k + 1 + i][j] -= shared * v
        for m in (t, q):
            for row in m:
                shared = 2 * added(row[k + 1 + i] * v for i, v in enumerate(mirror))
                for i, v in enumerate(mirror):
                    row[k + 1 + i] -= shared * v.conjugate()
        for i in range(k + 2, n):
            t[i][k] = 0j


def qr_step(t, q, low, high, shift):
    n = len(t)
    check_time()
    for k in range(low, high + 1):
        t[k][k] -= shift
    turns = []
    for k in range(low, high):
        x, y = t[k][k], t[k + 1][k]
        size = math.hypot(abs(x), abs(y))
        c, s = (x / size, y / size) if size else (1 + 0j, 0j)
        turns.append((c, s))
        upper, lower = t[k], t[k + 1]
        for j in range(k, n):
            u, v = upper[j], lower[j]
            upper[j], lower[j] = c.conjugate() * u + s.conjugate() * v, c * v - s * u
    for k, (c, s) in zip(range(low, high), turns):
        for i in range(min(k + 2, high + 1)):
            u, v = t[i][k], t[i][k + 1]
            t[i][k], t[i][k + 1] = u * c + v * s, v * c.conjugate() - u * s.conjugate()
        for row in q:
            u, v = row[k], row[k + 1]
            row[k], row[k + 1] = u * c + v * s, v * c.conjugate() - u * s.conjugate()
    for k in range(low, high + 1):
        t[k][k] += shift


def column(t, q, k):
    """The eigenvector of the k-th value on the diagonal of the triangle, turned back to the given matrix."""
    n = len(t)
    check_time()
    small = EPS * max(abs(v) for row in t for v in row)
    x = [0j] * n
    x[k] = 1 + 0j
    for i in reversed(range(k)):
        gap = t[k][k] - t[i][i]
        if abs(gap) < small:  # equal eigenvalues
            gap = small
        x[i] = added(t[i][j] * x[j] for j in range(i + 1, k + 1)) / gap
        if abs(x[i]) > 1e100:
            x = [v / 1e100 for v in x]
    return [added(row[j] * x[j] for j in range(k + 1)) for row in q]
