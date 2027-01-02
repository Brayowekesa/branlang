# stdlib/_fourier.py - the fast Fourier transform, for the math and stats modules. Not a module users import.
import cmath
import math

from . import check_time
from ._complex import Complex, clean


def fft(values, sign=-1):
    """The discrete Fourier transform of any number of values: sum of values[i] * exp(sign * 2 pi j * k * i / n)."""
    n = len(values)
    if n & (n - 1) == 0:
        return halves([complex(v) for v in values], [cmath.exp(sign * 2j * math.pi * k / n) for k in range(n // 2)])
    # Not a power of two: Bluestein's method writes the sum as a convolution, which a longer power of two can do.
    size = 1 << (2 * n - 1).bit_length()
    turn = [cmath.exp(sign * 1j * math.pi * (k * k % (2 * n)) / n) for k in range(n)]
    a = [v * w for v, w in zip(values, turn)] + [0j] * (size - n)
    b = [0j] * size
    for k, w in enumerate(turn):
        b[k] = b[-k] = w.conjugate()
    product = [x * y for x, y in zip(fft(a), fft(b))]
    return [v / size * w for v, w in zip(fft(product, 1), turn)]


def halves(values, turns):
    """The transform of a power of two of values: those of the even and the odd ones, put together."""
    n = len(values)
    if n == 1:
        return values
    if n >= 1024:
        check_time()
    even, odd = halves(values[::2], turns[::2]), halves(values[1::2], turns[::2])
    odd = [w * v for w, v in zip(turns, odd)]
    return [a + b for a, b in zip(even, odd)] + [a - b for a, b in zip(even, odd)]


def tidy(values):
    """Without the rounding noise: a part that is tiny next to the largest value is 0."""
    noise = 1e-14 * max(map(abs, values))
    return [Complex(*(clean(part) if abs(part) > noise else 0.0 for part in (v.real, v.imag))) for v in values]
