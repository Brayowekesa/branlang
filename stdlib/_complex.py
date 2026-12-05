# stdlib/_complex.py - the complex number type used by BranLang (math.j, math.complex, ...)
# and the rounding that hides floating-point noise. Not a module users import: the
# leading underscore keeps it out of MODULE_NAMES. natives.py uses it too.
import math


def clean(x, digits=12):
    """Round a float (or both parts of a complex) to `digits` significant digits,
    so 8.999999999999998 becomes 9.0. Ints, inf and nan are returned unchanged."""
    if isinstance(x, bool) or isinstance(x, int):
        return x
    if isinstance(x, float):
        if not math.isfinite(x):
            return x
        return float(f"{x:.{digits}g}") + 0.0  # + 0.0 turns -0.0 into 0.0
    if isinstance(x, complex):
        # A part that is tiny next to the other one is rounding noise: exp(j*pi) is -1+0j.
        size = abs(x) if math.isfinite(abs(x)) else 0
        re = 0.0 if abs(x.real) < 1e-14 * size else x.real
        im = 0.0 if abs(x.imag) < 1e-14 * size else x.imag
        return Complex(clean(re, digits), clean(im, digits))
    return x


def format_part(x):
    """A float without a pointless '.0': 4.0 -> '4', 2.5 -> '2.5'."""
    if x == 0:
        return "0"  # also turns -0.0 into 0
    if math.isfinite(x) and x == int(x) and abs(x) < 1e16:
        return str(int(x))
    return repr(x)


def format_complex(z):
    """'4+3j', '2-1j', '0+1j', '-0.5+0.25j' (no parentheses, unlike Python)."""
    re, im = format_part(z.real), format_part(z.imag)
    if im.startswith("-"):
        return f"{re}-{im[1:]}j"
    return f"{re}+{im}j"


def _wrap(op):
    def method(self, *args):
        result = op(self, *args)
        if result is NotImplemented:
            return result
        return Complex(result)
    return method


class Complex(complex):
    """A complex number that prints as 4+3j and stays a Complex through arithmetic
    with ints, floats and other complex numbers (in either order)."""
    __slots__ = ()

    __add__ = _wrap(complex.__add__)
    __radd__ = _wrap(complex.__radd__)
    __sub__ = _wrap(complex.__sub__)
    __rsub__ = _wrap(complex.__rsub__)
    __mul__ = _wrap(complex.__mul__)
    __rmul__ = _wrap(complex.__rmul__)
    __truediv__ = _wrap(complex.__truediv__)
    __rtruediv__ = _wrap(complex.__rtruediv__)
    __pow__ = _wrap(complex.__pow__)
    __rpow__ = _wrap(complex.__rpow__)
    __neg__ = _wrap(complex.__neg__)
    __pos__ = _wrap(complex.__pos__)

    def _no_order(self, other):
        raise TypeError("Complex numbers have no order, so <, >, <= and >= don't work on them. "
                        "Compare their sizes instead: math.mag(z).")

    __lt__ = __gt__ = __le__ = __ge__ = _no_order

    def __round__(self, digits=None):  # round(z, 2) rounds both parts
        return Complex(round(self.real, digits or 0), round(self.imag, digits or 0))

    def conjugate(self):
        return Complex(complex.conjugate(self))

    def __str__(self):
        return format_complex(self)

    __repr__ = __str__  # used when printed inside an array or object


# Python error messages name the type: "'<' not supported between instances of 'complex' and 'int'".
Complex.__name__ = Complex.__qualname__ = "complex"
