# stdlib/_check.py - argument checks with friendly error messages, shared by the
# math, solve, stats and matrix modules. Every check takes the engine's error class
# `E` and the user-facing function name (e.g. "solve.root") for the message.
import math

from ..common import to_text
from ..natives import type_name


def is_real(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def is_scalar(v):
    """A real or complex number."""
    return is_real(v) or isinstance(v, complex)


def show_value(v):
    """A short description of a value for error messages: 'a string ("abc")', 'null'."""
    kind = type_name(v)
    if isinstance(v, str):
        text = v if len(v) <= 20 else v[:17] + "..."
        return f'a string ("{text}")'
    if v is None:
        return "null"
    if isinstance(v, (list, dict)):
        return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"
    if isinstance(v, bool):
        return f"a bool ({'true' if v else 'false'})"
    return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def count(E, name, args, allowed, usage):
    """Check the number of arguments. `allowed` is an int or a (min, max) pair."""
    lo, hi = (allowed, allowed) if isinstance(allowed, int) else allowed
    if not lo <= len(args) <= hi:
        raise E(f"{name}() takes {usage}, but got {plural(len(args), 'argument')}.")


def real(E, name, v, what="the argument"):
    if not is_real(v):
        if isinstance(v, complex):
            raise E(f"{name}(): {what} must be a real number, not a complex number ({to_text(v)}).")
        raise E(f"{name}(): {what} must be a number, not {show_value(v)}.")
    return v


def scalar(E, name, v, what="the argument"):
    if not is_scalar(v):
        raise E(f"{name}(): {what} must be a number, not {show_value(v)}.")
    return v


def integer(E, name, v, what="the argument", minimum=None):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if not (isinstance(v, int) and not isinstance(v, bool)):
        raise E(f"{name}(): {what} must be a whole number, not {show_value(v) if not is_real(v) else v}.")
    if minimum is not None and v < minimum:
        raise E(f"{name}(): {what} must be at least {minimum}, but it is {fmt(v)}.")
    return v


def real_list(E, name, v, what="data", min_len=1):
    """An array of real numbers with at least min_len items (returned as a new list)."""
    if not isinstance(v, list):
        raise E(f"{name}(): {what} must be an array of numbers, not {show_value(v)}.")
    if len(v) < min_len:
        if not v:
            raise E(f"{name}(): {what} is empty; it needs at least {plural(min_len, 'number')}.")
        raise E(f"{name}(): {what} needs at least {plural(min_len, 'number')}, but it has {len(v)}.")
    for i, item in enumerate(v):
        if not is_real(item):
            raise E(f"{name}(): {what} must contain only numbers, but item {i} is {show_value(item)}.")
    return list(v)


def function(E, ctx, name, v, what="the first argument"):
    if not ctx.is_callable(v):
        raise E(f"{name}(): {what} must be a function (e.g. fn(x) => x * x), not {show_value(v)}.")
    return v


def fmt(x):
    """A number for an error message: 2.0 -> '2', 0.1 -> '0.1'."""
    if isinstance(x, float) and math.isfinite(x) and x.is_integer() and abs(x) < 1e12:
        return str(int(x))
    if isinstance(x, float):
        return f"{x:.6g}"
    if isinstance(x, int) and abs(x) >= 10 ** 21:  # not all 400 digits of 10 ** 400
        power = int(math.log10(abs(x)))
        text = f"{x / 10 ** power:.6g}"
        return f"{text}e{power}" if abs(float(text)) < 10 else f"{'-' if x < 0 else ''}1e{power + 1}"
    return str(x)


def call_real(E, ctx, name, f, args, label="f"):
    """Call the user's function f with args; its result must be a finite real number."""
    result = ctx.call(f, list(args))
    shown = f"{label}({', '.join(fmt(a) for a in args)})"
    if not is_real(result):
        raise E(f"{name}(): {label} must return a number, but {shown} returned {show_value(result)}.")
    if not math.isfinite(result):
        raise E(f"{name}(): {shown} is {fmt(result)}; the function must give a finite number there.")
    return result
