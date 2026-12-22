# natives.py - built-in functions shared by the AST interpreter and the VM.
# Each engine passes in its own error class so try/catch catches these errors,
# plus two hooks so map/filter/reduce can call back into the running engine:
#   call(fn, args)     runs the BranLang callable fn and returns its result
#   is_callable(value) says whether call() can run value
import math
import os

from . import stdlib
from .common import to_text
from .stdlib._complex import Complex as stdlib_complex


def type_name(value):
    """The BranLang type of a value, as returned by type()."""
    if value is None: return "null"
    if isinstance(value, bool): return "bool"
    if isinstance(value, int): return "int"
    if isinstance(value, float): return "float"
    if isinstance(value, complex): return "complex"
    if isinstance(value, str): return "string"
    if isinstance(value, list): return "array"
    if isinstance(value, dict): return "object"
    # VM values (closures, classes, instances) say what they are.
    bran_type = getattr(value, 'bran_type', None)
    if bran_type is not None: return bran_type
    if callable(value): return "function"
    return "unknown"


def not_callable_message(name, value):
    """Error for calling something that isn't a function, e.g. a misspelled name."""
    if value is None:
        return f"'{name}' is null, so it can't be called. Is the name spelled right?"
    return f"'{name}' is {type_name(value)}, not a function, so it can't be called."


def string_index_message(key):
    """Error for text[key] when key isn't a method name, e.g. "abc"[0]."""
    return f"A string can't be indexed with {type_name(key)}: use a method name, like text.upper()."


MEMBER_ACCESS_MESSAGE = "Can only access members of arrays, objects, strings and class instances."
MEMBER_ASSIGN_MESSAGE = "Can only assign to members of arrays, objects and class instances."


def is_untouched_builtin(name, value):
    """Whether a global of an imported file is just the built-in every file starts with. Importing
    skips these, so `import "file.bl"` doesn't undo the program's own `mem max = 5`."""
    return getattr(value, 'builtin_name', None) == name


def call_string_method(Error, text, name, args):
    """text.upper(), text.split(","), ... (both engines call this)."""
    def need_text(value, usage):
        if not isinstance(value, str): raise Error(f"{name}() {usage}, not {type_name(value)}.")
        return value
    if name == "upper": return text.upper()
    if name == "lower": return text.lower()
    if name == "trim": return text.strip()
    if name == "contains":
        if not args: raise Error("contains() requires one argument.")
        return need_text(args[0], "takes the text to look for") in text
    if name == "split":
        separator = args[0] if args else " "
        if separator is None: return text.split()  # null: at any run of spaces
        if need_text(separator, "takes the text to cut at") == "":
            raise Error("split() needs at least one character to cut at.")
        return text.split(separator)
    if name == "replace":
        if len(args) != 2: raise Error("replace() requires two arguments.")
        return text.replace(need_text(args[0], "takes two texts: old and new"),
                            need_text(args[1], "takes two texts: old and new"))
    raise Error(f"String has no method named '{name}'.")


def file_problem(error, path):
    """Why a file can't be read or written, in fixed words (Python's differ between systems)."""
    if isinstance(error, IsADirectoryError) or os.path.isdir(path): return "it is a folder, not a file."
    if isinstance(error, UnicodeEncodeError): return "the text has a character that can't be saved."
    if isinstance(error, UnicodeError): return "it is not a UTF-8 text file."
    if isinstance(error, PermissionError): return "permission denied."
    if isinstance(error, ValueError): return "this is not a valid file name."
    if isinstance(error, FileNotFoundError): return "the folder it should be in doesn't exist."
    return "the file can't be used."


def make_builtins(Error, call, is_callable):
    def is_number(v): return isinstance(v, (int, float)) and not isinstance(v, bool)

    def _len(args):
        if len(args) != 1: raise Error("len() takes exactly one argument.")
        if isinstance(args[0], (list, str, dict)): return len(args[0])
        # VM class instances: bran_len() calls the class's __len__ method.
        bran_len = getattr(args[0], 'bran_len', None)
        if bran_len is not None: return bran_len()
        raise Error("len() only works on arrays, strings, and objects.")

    def _push(args):
        if len(args) != 2: raise Error("push() takes two arguments: an array and an item.")
        if not isinstance(args[0], list): raise Error("First argument to push() must be an array.")
        args[0].append(args[1])

    def _pop(args):
        if len(args) != 1: raise Error("pop() takes exactly one argument.")
        if not isinstance(args[0], list): raise Error("Argument to pop() must be an array.")
        if not args[0]: raise Error("Cannot pop from an empty array.")
        return args[0].pop()

    def _read_file(args):
        if stdlib.is_safe_mode(): raise Error(stdlib.blocked_message("read_file()"))
        if len(args) != 1 or not isinstance(args[0], str): raise Error("read_file() takes one string argument: a filepath.")
        try:
            with open(args[0], 'r', encoding='utf-8') as f: return f.read()
        except FileNotFoundError: raise Error(f"File not found: '{args[0]}'")
        except (OSError, ValueError) as e:
            raise Error(f"Error reading file '{args[0]}': {file_problem(e, args[0])}") from None

    def _write_file(args):
        if stdlib.is_safe_mode(): raise Error(stdlib.blocked_message("write_file()"))
        if len(args) != 2 or not isinstance(args[0], str): raise Error("write_file() takes two arguments: a filepath and content.")
        text = to_text(args[1])  # before opening, so a value that has no text doesn't empty the file
        try:
            with open(args[0], 'w', encoding='utf-8') as f: f.write(text)
        except (OSError, ValueError) as e:
            raise Error(f"Error writing to file '{args[0]}': {file_problem(e, args[0])}") from None

    # ---- type conversion ---------------------------------------------
    def _str(args):
        if len(args) != 1: raise Error("str() takes exactly one argument.")
        return to_text(args[0])  # true/null, 4+3j: BranLang's spelling

    def _int(args):
        if len(args) != 1: raise Error("int() takes exactly one argument.")
        v = args[0]
        if is_number(v) or isinstance(v, bool):
            if isinstance(v, float) and not math.isfinite(v): raise Error(f"Cannot convert float '{v}' to int.")
            return int(v)
        if isinstance(v, str):
            try: return int(v.strip())
            except ValueError: pass
            try: return int(float(v.strip()))
            except (ValueError, OverflowError): pass
        raise Error(f"Cannot convert {type_name(v)} '{to_text(v)}' to int.")

    def _float(args):
        if len(args) != 1: raise Error("float() takes exactly one argument.")
        v = args[0]
        if is_number(v) or isinstance(v, bool): return float(v)
        if isinstance(v, str):
            try: return float(v.strip())
            except ValueError: pass
        raise Error(f"Cannot convert {type_name(v)} '{to_text(v)}' to float.")

    def _type(args):
        if len(args) != 1: raise Error("type() takes exactly one argument.")
        return type_name(args[0])

    # ---- numbers -------------------------------------------------------
    def _abs(args):
        if len(args) != 1 or not (is_number(args[0]) or isinstance(args[0], complex)):
            raise Error("abs() takes one number.")
        return abs(args[0])  # for a complex number: its magnitude

    # ---- arrays --------------------------------------------------------
    def _range(args):
        if not 1 <= len(args) <= 3 or not all(isinstance(a, int) and not isinstance(a, bool) for a in args):
            raise Error("range() takes 1 to 3 whole numbers: range(end), range(start, end) or range(start, end, step).")
        if len(args) == 3 and args[2] == 0: raise Error("range() step cannot be 0.")
        return list(range(*args))

    def _sort(args):
        if len(args) != 1 or not isinstance(args[0], list): raise Error("sort() takes one array.")
        try: return sorted(args[0])
        except TypeError: raise Error("sort() can only sort arrays whose items can be compared (e.g. all numbers or all strings).")

    def _reverse(args):
        if len(args) != 1 or not isinstance(args[0], (list, str)): raise Error("reverse() takes one array or string.")
        return args[0][::-1]

    def _join(args):
        if not 1 <= len(args) <= 2 or not isinstance(args[0], list): raise Error("join() takes an array and an optional separator string.")
        sep = args[1] if len(args) == 2 else ""
        if not isinstance(sep, str): raise Error("join() separator must be a string.")
        return sep.join(to_text(item) for item in args[0])

    # ---- higher-order (call back into the engine) -----------------------
    def check_higher_order(name, args, usage):
        # Accept the function first too (map(fn, array), as in Python and JavaScript).
        if len(args) >= 2 and is_callable(args[0]) and isinstance(args[1], list):
            args[0], args[1] = args[1], args[0]
        if len(args) != len(usage): raise Error(f"{name}() takes {len(usage)} arguments: {', '.join(usage)}.")
        if not isinstance(args[0], list): raise Error(f"First argument to {name}() must be an array, not {type_name(args[0])}.")
        if not is_callable(args[1]): raise Error(f"Second argument to {name}() must be a function, not {type_name(args[1])}.")

    def _map(args):
        check_higher_order("map", args, ("an array", "a function"))
        return [call(args[1], [item]) for item in list(args[0])]

    def _filter(args):
        check_higher_order("filter", args, ("an array", "a function"))
        return [item for item in list(args[0]) if call(args[1], [item])]

    def _reduce(args):
        check_higher_order("reduce", args, ("an array", "a function", "an initial value"))
        acc = args[2]
        for item in list(args[0]): acc = call(args[1], [acc, item])
        return acc

    # ---- Gen Z built-ins -------------------------------------------------
    def _vibe(args):
        """vibe(...) prints its values, like show(...)."""
        print(*[to_text(a) for a in args])

    def _vibecheck(args):
        """vibecheck(condition, message): throw message when condition is false (an assert)."""
        if not 1 <= len(args) <= 2: raise Error("vibecheck() takes a condition and an optional message.")
        if not args[0]:
            raise Error(to_text(args[1]) if len(args) == 2 else "vibe check failed")
        return True

    # ---- math ------------------------------------------------------------
    # Wrong argument counts get fixed BranLang text here: indexing a short args list
    # would raise a Python IndexError (a traceback), and an empty max() gives Python's
    # own message, which differs between Python versions.
    def need_number(name, value, allowed=(int, float)):
        if not isinstance(value, allowed): raise Error(f"{name}() takes numbers, not {type_name(value)}.")

    def _sqrt(args):
        if len(args) != 1: raise Error("sqrt() takes exactly one argument.")
        need_number("sqrt", args[0])
        return math.sqrt(args[0])

    def _pow(args):
        if len(args) != 2: raise Error("pow() takes two arguments: a base and an exponent.")
        need_number("pow", args[0]); need_number("pow", args[1])
        return math.pow(args[0], args[1])

    def _round(args):
        if not 1 <= len(args) <= 2: raise Error("round() takes a number and an optional number of decimal places.")
        value, places = args[0], args[1] if len(args) > 1 else None
        need_number("round", value, (int, float, complex))
        if places is not None and not isinstance(places, int):
            raise Error(f"round() needs a whole number of decimal places, not {type_name(places)}.")
        if isinstance(value, complex): value = stdlib_complex(value)  # e.g. (-8) ** 0.5
        if len(args) == 1:  # the nearest whole number; infinity, nan and complex numbers have none and stay as they are
            if isinstance(value, float) and not math.isfinite(value): return value
            if isinstance(value, complex): return round(value, 0)
        return round(value, places)

    def extreme(name, pick, args):
        values = args[0] if len(args) == 1 and isinstance(args[0], list) else args
        if not values:
            raise Error(f"{name}() needs at least one value: {name}(a, b, ...) or {name}(array).")
        return pick(values)

    return {
        "vibe": _vibe, "vibecheck": _vibecheck,
        "sqrt": _sqrt,
        "pow": _pow,
        "max": lambda args: extreme("max", max, args),
        "min": lambda args: extreme("min", min, args),
        "round": _round,
        "abs": _abs,
        "len": _len, "push": _push, "pop": _pop,
        "read_file": _read_file, "write_file": _write_file,
        "str": _str, "int": _int, "float": _float, "type": _type,
        "range": _range, "sort": _sort, "reverse": _reverse, "join": _join,
        "map": _map, "filter": _filter, "reduce": _reduce,
    }
