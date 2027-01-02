# natives.py - built-in functions shared by the AST interpreter and the VM.
# Each engine passes in its own error class so try/catch catches these errors,
# plus two hooks so map/filter/reduce can call back into the running engine:
#   call(fn, args)     runs the BranLang callable fn and returns its result
#   is_callable(value) says whether call() can run value
import math
import os
import unicodedata

from . import stdlib
from .common import to_text, quote_text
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


def a_type(value):
    """A value's type in a sentence: "an int", "a string", "null"."""
    kind = type_name(value)
    if kind == "null": return kind
    return ("an " if kind[0] in "aeio" else "a ") + kind


def not_callable_message(name, value):
    """Error for calling something that isn't a function, e.g. a misspelled name.
    name is None when the called value has no name, like 3(x + 1)."""
    what = f"'{name}'" if name else "This value"
    if value is None:
        if name and name.endswith((".keys", ".values", ".items")):
            return f"{what} is null, so it can't be called. To go through the names in an object, use: for name in object:"
        return f"{what} is null, so it can't be called. Is the name spelled right?"
    message = f"{what} is {a_type(value)}, not a function, so it can't be called."
    if isinstance(value, (int, float, complex)) and not isinstance(value, bool):
        message += " Use it without ( )." if name else " To multiply, use '*', like: 3 * (x + 1)"
    elif isinstance(value, list):
        message += " To read an item, use square brackets, like: a[0]"
    return message


def not_iterable_message(value):
    """Error for `for x in value:` when value isn't an array or object."""
    message = f"A 'for ... in' loop goes over an array or an object, not {a_type(value)}."
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        message += " To count, use: for i from 1 to 10:"
    return message


# Names people from other languages try on an array (a.push(4), a.length) -> the BranLang way.
_ARRAY_MEMBER_HINTS = {
    **dict.fromkeys(("push", "append", "add"), "To add an item, use: push(array, item)"),
    **dict.fromkeys(("length", "len", "size", "count"), "For the number of items, use: len(array)"),
    "pop": "To take off the last item, use: pop(array)",
    "sort": "To sort, use: sort(array)", "sorted": "To sort, use: sort(array)",
    "reverse": "To reverse, use: reverse(array)", "join": "To join the items, use: join(array, \", \")",
    "map": "Use: map(array, fn(x) => x * 2)", "filter": "Use: filter(array, fn(x) => x > 0)",
    "reduce": "Use: reduce(array, fn(a, b) => a + b, 0)",
    **dict.fromkeys(("contains", "includes", "has"), "To look for an item, use: len(filter(array, fn(x) => x == item)) > 0"),
    **dict.fromkeys(("max", "min"), "Use: max(array) or min(array)"),
    **dict.fromkeys(("sum", "mean", "average"), "It is in the stats module, like: stats.sum(array)"),
    "slice": "For a part of an array, use: map(range(start, end), fn(i) => array[i])",
}

# The same for a text: "abc".toUpperCase() -> upper.
_TEXT_METHOD_HINTS = {
    **dict.fromkeys(("toUpperCase", "toUpper", "uppercase"), "Did you mean 'upper'?"),
    **dict.fromkeys(("toLowerCase", "toLower", "lowercase"), "Did you mean 'lower'?"),
    "strip": "Did you mean 'trim'?", "replaceAll": "Did you mean 'replace'?",
    **dict.fromkeys(("includes", "find", "index", "indexOf", "startswith", "startsWith"), "To look for a text inside it, use: text.contains(\"abc\")"),
    **dict.fromkeys(("length", "len", "size"), "For the length of a text, use len(text)."),
    **dict.fromkeys(("ljust", "rjust", "center", "padEnd", "padStart"), "To line up columns, use: show_table([\"x\", \"y\"], rows)"),
    "format": "To put values into a text, write them in { }, like: \"x = {round(x, 2)} m\"",
    "join": "To join the items of an array, use: join(array, \", \")",
}


def text_width(text):
    """How many columns a text takes in a terminal: 2 for a Chinese or Japanese character or an emoji, 0 for an accent
    that is a character of its own."""
    if text.isascii(): return len(text)
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf") else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in text)


def array_index(array, key, error):
    """The item number for array[key], when key is not simply the int of one of its items: a decimal that is a whole
    number counts (a[4 / 2] is a[2]), anything else is an error."""
    if isinstance(key, float) and key.is_integer():
        key = int(key)
        if 0 <= key < len(array): return key
    raise error(array_index_message(array, key))


def array_index_message(array, key):
    """Error for array[key] when key is not the number of one of its items."""
    if isinstance(key, str):
        hint = _ARRAY_MEMBER_HINTS.get(key, "The first item is array[0].")
        return f"Array index must be an integer, not the text {quote_text(key)}. {hint}"
    if isinstance(key, float):
        hint = " To round it, use round(...)." if math.isfinite(key) else ""
        return f"Array index must be a whole number, not {to_text(key)}.{hint}"
    if not isinstance(key, int):
        return f"Array index must be an integer, not {a_type(key)}."
    count = len(array)
    if count == 0: return f"Array index out of bounds: {to_text(key)}. The array is empty."
    items = "1 item: number 0" if count == 1 else f"{count} items: numbers 0 to {count - 1}"
    last = " The last one is array[len(array) - 1]." if key < 0 else ""
    return f"Array index out of bounds: {to_text(key)}. The array has {items}.{last}"


def string_index_message(key):
    """Error for text[key] when key isn't a method name, e.g. "abc"[0]."""
    return f"A string can't be indexed with {type_name(key)}: use a method name, like text.upper()."


def _null_hint(value):
    return " An object gives null for a name it doesn't have." if value is None else ""


def member_access_message(value):
    """Error for value.name or value[key] when value has no members, e.g. null.name."""
    hint = " The parts of a complex number are math.re(z) and math.im(z)." if isinstance(value, complex) else _null_hint(value)
    return ("Can only access members of arrays, objects, strings and class instances, "
            f"not of {a_type(value)}.{hint}")


def member_assign_message(value):
    """Error for value.name = ... or value[key] = ... when value has no members that can be set."""
    return ("Can only assign to members of arrays, objects and class instances, "
            f"not of {a_type(value)}.{_null_hint(value)}")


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
    hint = _TEXT_METHOD_HINTS.get(name, "A text has: upper, lower, trim, contains, split and replace.")
    raise Error(f"String has no method named '{name}'. {hint}")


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
            hint = (" For steps like 0.5, use math.linspace(start, stop, n), or a loop: for t from 0 to 10 step 0.5:"
                    if any(isinstance(a, float) for a in args) else "")
            raise Error("range() takes 1 to 3 whole numbers: range(end), range(start, end) or range(start, end, step)." + hint)
        if len(args) == 3 and args[2] == 0: raise Error("range() step cannot be 0.")
        return list(range(*args))

    def _sort(args):
        if len(args) != 1 or not isinstance(args[0], list):
            hint = (" To sort by something else, sort pairs that start with it, like: sort(map(items, fn(x) => [abs(x), x]))"
                    if len(args) == 2 and isinstance(args[0], list) and is_callable(args[1]) else "")
            raise Error(f"sort() takes one array.{hint}")
        try: return sorted(args[0])
        except TypeError: raise Error("sort() can only sort arrays whose items can be compared (e.g. all numbers or all strings).")

    def _reverse(args):
        if len(args) != 1 or not isinstance(args[0], (list, str)): raise Error("reverse() takes one array or string.")
        return args[0][::-1]

    def _join(args):
        if not 1 <= len(args) <= 2 or not isinstance(args[0], list): raise Error("join() takes an array and an optional separator string.")
        sep = args[1] if len(args) == 2 else ""
        if not isinstance(sep, str): raise Error("join() separator must be a string.")
        return sep.join([to_text(item) for item in args[0]])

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
        if not isinstance(value, allowed):
            example = {"round": "fn(x) => round(x, 2)", "pow": "fn(x) => pow(x, 2)"}.get(name, name)
            hint = f" For every item of an array, use map, like: map(items, {example})" if isinstance(value, list) else ""
            raise Error(f"{name}() takes numbers, not {type_name(value)}.{hint}")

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
        result = round(value, places)
        return result + 0.0 if isinstance(result, float) else result  # round(-0.0004, 2) is 0.0, not -0.0

    def extreme(name, pick, args):
        values = args[0] if len(args) == 1 and isinstance(args[0], list) else args
        if not values:
            raise Error(f"{name}() needs at least one value: {name}(a, b, ...) or {name}(array).")
        return pick(values)

    # ---- tables ------------------------------------------------------------
    def _show_table(args):
        usage = 'show_table(["x", "y"], [[1, 2], [3, 4]])'
        if not 2 <= len(args) <= 3:
            raise Error(f"show_table() takes the names of the columns, the rows, and an optional number of decimals: {usage}.")
        headers, rows, places = args[0], args[1], args[2] if len(args) == 3 else None
        if not isinstance(headers, list) or not headers:
            raise Error(f"show_table(): the names of the columns must be an array, not "
                        f"{'an empty one' if headers == [] else a_type(headers)}, like: {usage}")
        if not isinstance(rows, list):
            raise Error(f"show_table(): the rows must be an array of arrays, not {a_type(rows)}, like: {usage}")
        if places is not None and (not isinstance(places, int) or isinstance(places, bool) or not 0 <= places <= 15):
            raise Error("show_table(): the number of decimals must be a whole number from 0 to 15.")
        for i, row in enumerate(rows):
            if not isinstance(row, list):
                raise Error(f"show_table(): every row must be an array, but row {i} is {a_type(row)}, like: {usage}")
            if len(row) != len(headers):
                raise Error(f"show_table(): every row needs {len(headers)} value{'s' * (len(headers) != 1)}, one for each "
                            f"column, but row {i} has {len(row)}.")

        def cell(value):
            if value is None: return ""
            if places is not None and isinstance(value, float) and math.isfinite(value):
                value = round(value, places) + 0.0
                return f"{value:.{places}f}" if abs(value) < 1e15 else to_text(value)
            if places is not None and isinstance(value, complex): value = round(value, places)
            return " ".join(to_text(value).replace("\t", " ").splitlines())

        lines = [[cell(v) for v in row] for row in rows]
        names = [cell(name) for name in headers]
        columns = []
        for k, name in enumerate(names):
            values = [row[k] for row in rows if row[k] is not None]
            right = bool(values) and all(is_number(v) or isinstance(v, complex) for v in values)
            texts = [name, *(line[k] for line in lines)]
            width = max(map(text_width, texts))
            texts.insert(1, "-" * width)
            spaces = [" " * (width - text_width(text)) for text in texts]
            columns.append([space + text if right else text + space for text, space in zip(texts, spaces)])
        for line in zip(*columns):
            print("  ".join(line).rstrip())

    return {
        "show_table": _show_table,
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
