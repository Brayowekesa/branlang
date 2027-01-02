# common.py
import difflib
import re
class BranError(Exception): pass
class LexerError(BranError): pass
class ParserError(BranError): pass
class InterpreterError(BranError): pass
class VMError(BranError): pass
class CompileError(VMError): pass

class LimitError(BranError):
    """A safe-mode limit (the web playground's time limit) stopped the program.
    try/catch cannot catch it, and it is shown without a line number so both
    engines report it with exactly the same text."""

def to_text(value):
    """How BranLang writes a value: show(), str(), "text" + value, interpolation, join().
    BranLang words, not Python's: true / false / null (not True / False / None),
    also inside arrays and objects. Strings inside arrays and objects keep their quotes."""
    if isinstance(value, str): return value
    if value is None: return "null"
    if isinstance(value, bool): return "true" if value else "false"
    if isinstance(value, complex):
        from .stdlib._complex import format_complex
        return format_complex(value)
    if isinstance(value, (list, dict)):
        from .stdlib import run_ticker
        return _nested_text(value, set(), run_ticker())
    # An instance: its __str__ method. Not with str(value), which goes through C code with a depth limit of its own.
    instance_text = getattr(value, 'bran_text', None)
    return str(value) if instance_text is None else instance_text()


# Arrays nested deeper than this can't be shown: the same limit on every Python version (Python's own
# limit gave different results), and a RecursionError, which both engines report as BranLang's error.
MAX_TEXT_DEPTH = 1000


# How a string inside an array or object is written: in double quotes, with the escapes a BranLang
# string literal uses, so show(["a", "b"]) prints ["a", "b"] and {"x": 1} prints {"x": 1}.
_QUOTE_ESCAPES = {'\\': '\\\\', '"': '\\"', '\n': '\\n', '\t': '\\t', '\r': '\\r', '\0': '\\0'}


def quote_text(text):
    return '"' + "".join(_QUOTE_ESCAPES.get(c, c) for c in text) + '"'


def _nested_text(value, seen, ticker):
    if isinstance(value, str): return quote_text(value)
    if isinstance(value, (list, dict)):
        if id(value) in seen:  # an array that contains itself
            return "[...]" if isinstance(value, list) else "{...}"
        if len(seen) >= MAX_TEXT_DEPTH: raise RecursionError
        # The time limit and the Stop button: a = [a, a], 40 times, has a text of a million million characters.
        if ticker is not None: ticker.tick()
        seen = seen | {id(value)}
        # Lists, not generators, for the same reason as bran_text above.
        if isinstance(value, list):
            return "[" + ", ".join([_nested_text(item, seen, ticker) for item in value]) + "]"
        # list(...): a __str__ method may add names to the object while it is being written.
        return "{" + ", ".join([f"{_nested_text(k, seen, ticker)}: {_nested_text(v, seen, ticker)}" for k, v in list(value.items())]) + "}"
    return to_text(value)


class Thrown:
    """Mixin for errors raised by a `throw` statement. `value` is what was thrown
    (catch receives it unchanged); the message is its text, fixed at throw time."""
    def __init__(self, value):
        super().__init__(to_text(value))
        self.value = value

class InterpreterThrown(Thrown, InterpreterError): pass
class VMThrown(Thrown, VMError): pass

# ---- hints for people coming from other languages -----------------------
# Words from Python, JavaScript or MATLAB that are not BranLang. The parser and
# both engines use these to point at the BranLang way instead of a bare error.
_DECLARE_HINT = "Variables are declared with 'mem', like: mem x = 5"
FOREIGN_KEYWORD_HINTS = {
    "let": _DECLARE_HINT, "var": _DECLARE_HINT, "val": _DECLARE_HINT,
    "if": "Conditions use 'when', like: when x > 0:",
    "elif": "Use 'otherwise when', like: otherwise when x < 0:",
    "elseif": "Use 'otherwise when', like: otherwise when x < 0:",
    "else": "Use 'otherwise', like: otherwise:",
    "while": "Loops with a condition use 'loop', like: loop (x < 5):",
    "def": "Functions start with 'fn', like: fn area(r):",
    "function": "Functions start with 'fn', like: fn area(r):",
    "func": "Functions start with 'fn', like: fn area(r):",
    "pass": "A block needs a line that does something. Leave the block out for now, or write: show(\"to do\")",
    "raise": "To stop with an error, use 'throw', like: throw \"The load is too big\"",
}
# Functions that are easy to expect without a module: they are in stats.
_STATS_WORDS = {"sum", "mean", "average", "median", "std", "variance", "percentile"}
_LOGIC_HINT = "To check two conditions, use '&&' (and) or '||' (or), like: when x > 0 && x < 5:"
LOGIC_WORD_HINTS = {"and": _LOGIC_HINT, "or": _LOGIC_HINT,
                    "is": "To compare two values, use '==', like: when x == 5:",
                    "mod": "For the remainder of a division, use '%', like: 10 % 3"}
# Functions of Python, JavaScript or MATLAB that have another name here, or are not needed.
_OTHER_FUNCTIONS = {
    **dict.fromkeys(("input", "prompt", "readline"), "To ask for something, use ask(...), like: mem name = ask(\"Name? \")"),
    **dict.fromkeys(("keys", "values", "items"), "To go through the names in an object, use: for name in object:"),
    **dict.fromkeys(("enumerate", "zip"), "To count along with an array, use: for i from 0 to len(array) - 1:"),
    **dict.fromkeys(("isinstance", "typeof"), "To see what a value is, use type(...), like: type(x) == \"int\""),
    **dict.fromkeys(("exit", "quit"), "A program ends after its last line. To stop earlier, use 'throw', like: throw \"No data\""),
    **dict.fromkeys(("append", "add"), "To add an item to an array, use: push(array, item)"),
    **dict.fromkeys(("length", "size", "count", "numel"), "For the number of items, use: len(array)"),
    "number": "To turn text into a number, use float(...) or int(...).",
    "string": "To turn a value into text, use str(...).",
    "format": "To write a value in a text, use { }, like: \"x = {round(x, 2)} m\"",
    "contains": "To look for a text in another, use: text.contains(\"abc\")",
    "sorted": "Did you mean 'sort'?", "reversed": "Did you mean 'reverse'?",
}
_OTHER_NULLS = {"None", "nil", "undefined", "NULL"}
_PRINT_WORDS = {"print", "println", "printf", "console", "echo", "puts", "disp", "fprintf"}


def foreign_keyword_message(word, next_name=None):
    """Error text for a statement that starts with another language's keyword.
    next_name is the name after it, so `let total = 0` suggests `mem total = ...`."""
    hint = FOREIGN_KEYWORD_HINTS[word]
    if hint is _DECLARE_HINT and next_name:
        hint = f"Variables are declared with 'mem', like: mem {next_name} = ..."
    return f"'{word}' is not a BranLang keyword. {hint}"


def argument_count_message(expected, got):
    """Error for calling a function or class with the wrong number of arguments."""
    return f"Expected {expected} argument{'' if expected == 1 else 's'} but got {got}."


def undefined_variable_message(name, known=()):
    """Error text for reading a name that doesn't exist. `known` has the global names of the program or
    imported file (built-ins included) with their values, the same on both engines, for "Did you mean"."""
    message = f"Undefined variable '{name}'."
    if name in _PRINT_WORDS:
        return message + " To print something, use show(...), like: show(\"hi\")"
    if name == "assert":
        return message + " To stop when something is wrong, use 'when' and 'throw', like: when x < 0: and below it throw \"x is negative\""
    if name in LOGIC_WORD_HINTS:  # f(a and b): the names a, and, b
        return message + " " + LOGIC_WORD_HINTS[name]
    if name in _OTHER_NULLS: return message + " Did you mean 'null'?"
    from . import stdlib
    if stdlib.is_module(name): return message + f" To use the {name} module, first write: import \"{name}\""
    words = sorted({word for word in known if not word.startswith("_")} | {"show", "ask", "true", "false", "null"})
    for word in words:
        if word.lower() == name.lower(): return message + f" Did you mean '{word}'? Capital letters matter."
    home = "math" if name in stdlib.math_names() and (len(name) > 1 or name == "e") else "stats" if name in _STATS_WORDS else None
    if home:
        module = known[home] if home in known else None
        if isinstance(module[0] if isinstance(module, tuple) else module, stdlib.Module):  # the AST engine keeps (value, is constant)
            return message + f" It is in the {home} module: {home}.{name}"
        return message + f" It is in the {home} module: write import \"{home}\" first, then {home}.{name}"
    if len(name) > 2:
        close = difflib.get_close_matches(name, words, n=1, cutoff=0.75)
        if name in _OTHER_FUNCTIONS:  # a name the program made itself is more likely: `count` for its `counts`
            def made_here(word):
                value = known[word] if word in known else None
                value = value[0] if isinstance(value, tuple) else value
                return word in known and getattr(value, "builtin_name", None) != word
            close = difflib.get_close_matches(name, [word for word in words if made_here(word)], n=1, cutoff=0.85)
            if not close: return message + " " + _OTHER_FUNCTIONS[name]
        if close: return message + f" Did you mean '{close[0]}'?"
    if name[0].isupper() and len(name) > 2 and name.isalpha():  # Re, R1 and T_hot are variables, not text
        return message + f" If it is text, put it in double quotes: \"{name}\". A class or function must be defined first."
    return message + " Create it with mem (or fn) before this line. A name made inside a block ends with that block."


def undeclared_assignment_message(name):
    """Error text for `x = value` when x was never declared with mem."""
    return f"Undefined variable '{name}'. Declare it first with: mem {name} = ..."


# ---- limits shared by both engines ----------------------------------------
# Function calls that can be running at once, counting the main program: the VM's
# frame limit, which the AST interpreter counts the same way, so deep recursion
# stops at the same depth with the same error on both engines.
MAX_FRAMES = 1000
RECURSION_MESSAGE = "Maximum recursion depth exceeded."
MEMORY_MESSAGE = "BranLang Error: The program used too much memory and was stopped."

# Python's own recursion limit must not stop a program first: one BranLang call takes about
# 10 Python frames in the AST interpreter, and a VM call made from Python (map, filter, reduce,
# operator methods) a few, so Python's default limit of 1000 stopped them at about 100 to 250
# calls. With this limit MAX_FRAMES is what stops deep recursion, with the same catchable error.
# (BranLang calls are plain Python method calls, which use no C stack on Python 3.11+. So the engines write
# callee.__call__(args): callee(args) goes through C, and Python 3.13 on Windows allows only 3,000 such steps.)
# On Python 3.12+ C code (comparing or sorting deeply nested arrays) has its own fixed limit, so a
# high limit here is safe. On 3.11 the same limit also guards that C code, which runs out of a 1 MB
# thread stack (and crashes) at about 13,000 levels, so 3.11 gets a limit just below that: enough for
# MAX_FRAMES calls of ordinary code (about 10 frames each), less for code nested many blocks deep.
import sys as _sys
PYTHON_RECURSION_LIMIT = 50_000 if _sys.version_info >= (3, 12) else 12_000

def allow_deep_recursion():
    import sys
    if sys.getrecursionlimit() < PYTHON_RECURSION_LIMIT:
        sys.setrecursionlimit(PYTHON_RECURSION_LIMIT)

# ---- error locations and messages ---------------------------------------
# Python errors that BranLang code can trigger (e.g. "a" - 1, 5 % 0, sqrt(-1)).
# Both engines turn them into BranLang errors, so try/catch can handle them.
PYTHON_RUNTIME_ERRORS = (TypeError, ValueError, ZeroDivisionError, OverflowError)

_PYTHON_TYPE_NAMES = {
    "'str'": "'string'", "'list'": "'array'", "'dict'": "'object'", "'NoneType'": "'null'",
    "'Closure'": "'function'", "'NativeFunction'": "'function'", "'BuiltInFunction'": "'function'",
    "'BranFunction'": "'function'", "'BoundMethod'": "'function'", "'ObjBoundMethod'": "'function'", "'InstanceMethod'": "'function'",
    "'ObjClass'": "'class'", "'ObjInstance'": "'instance'", "'Module'": "'object'",
}

# "text" % value is Python's string formatting, whose errors speak of Python's format strings.
_FORMATTING_ERROR = re.compile(r"string formatting|format string|incomplete format|unsupported format character"
                               r"|format requires|^%.* (format|requires|arg)")
FORMATTING_MESSAGE = "The % operator gives the remainder of dividing two numbers; it doesn't work on this text."
TOO_LARGE_MESSAGE = "A number is too large for this calculation (decimal numbers go up to about 1.8e308)."
SIZE_TOO_LARGE_MESSAGE = "This number is too large to use as a size or a count."
NOT_WHOLE_MESSAGE = "Infinity and NaN (not a number) can't be turned into a whole number."
INFINITIES_MESSAGE = "Infinity and -infinity can't be added up: the sum has no value."
TOO_MANY_DIGITS_MESSAGE = "This whole number has too many digits to be turned into text or back (the most is 4300)."
NOT_UTF8_MESSAGE = "This text can't be read, because it is not UTF-8 text."
FILE_NAME_MESSAGE = "This is not a valid file name: it contains a null character."
UNHASHABLE_MESSAGE = "An array or an object can't be used here, where a name or a number is needed."
ENCODING_MESSAGE = "This text has a character that can't be written here: the output doesn't use UTF-8."

# What Python says when an operator doesn't fit its values, e.g. "a" - 1, [1] + 1, "a" < 1, -"a".
_OPERAND_ERROR = re.compile(r"unsupported operand type\(s\) for (?P<op>\S+?)(?: or pow\(\))?: '(?P<a>[^']+)' and '(?P<b>[^']+)'$")
_COMPARE_ERROR = re.compile(r"'(?P<op>[<>]=?)' not supported between instances of '(?P<a>[^']+)' and '(?P<b>[^']+)'$")
_CONCATENATE_ERROR = re.compile(r"can only concatenate (?P<a>\w+) \(not \"(?P<b>[^\"]+)\"\) to \w+$")
# Python 3.14 says more, e.g. "expected a nonnegative input, got -1.0" or "expected a number in range from ...".
_DOMAIN_ERROR = re.compile(r"math domain error$|expected an? [a-z]+ (?:input|in range|between|or)\b")
_NEGATE_ERROR = re.compile(r"bad operand type for unary (?P<op>\S+): '(?P<a>[^']+)'$")
REPEAT_MESSAGE = ("Text and arrays can only be repeated a whole number of times. "
                  "To turn text into a number, use int(...) or float(...). "
                  "To multiply every item of an array, use map, like: map(a, fn(x) => x * 2.5)")
TIMES_ARRAY_MESSAGE = ("Can't multiply by an array with '*'. For matrices and vectors, use the matrix module: "
                       "matrix.times(a, b) or matrix.dot(u, v).")


def _bran_type(python_name):
    return _PYTHON_TYPE_NAMES.get(f"'{python_name}'", python_name).strip("'")


def _operand_message(text):
    """The BranLang wording for an operator used on values it doesn't work on, or None."""
    if text.startswith("can't multiply sequence by non-int"):
        return TIMES_ARRAY_MESSAGE if text.endswith("'list'") else REPEAT_MESSAGE
    match = _NEGATE_ERROR.match(text)
    if match:
        kinds = [_bran_type(match["a"])]
        message = f"Can't use '{match['op']}' in front of {kinds[0]}."
    else:
        match = _COMPARE_ERROR.match(text) or _OPERAND_ERROR.match(text) or _CONCATENATE_ERROR.match(text)
        if match is None: return None
        kinds = [_bran_type(match["a"]), _bran_type(match["b"])]
        op = match.groupdict().get("op", "+")
        if match.re is _COMPARE_ERROR: message = f"Can't compare {kinds[0]} and {kinds[1]} with '{op}'."
        else: message = f"Can't use '{op}' between {kinds[0]} and {kinds[1]}."
    if kinds == ["array", "array"] and op == "-":
        return message + " For matrices and vectors, use the matrix module: matrix.sub(a, b)."
    others = [kind for kind in kinds if kind not in ("int", "float", "bool", "complex")]
    if others == ["string"]: message += " To turn text into a number, use int(...) or float(...)."
    elif others == ["function", "function"] and match.re is not _COMPARE_ERROR:
        message += f" Make a new function that calls both, like: fn(x) => f(x) {op} g(x)"
    elif "null" in others: message += " null means there is no value."
    elif others == ["array"] and match.re is not _COMPARE_ERROR:
        message += " To change every item of an array, use map, like: map(a, fn(x) => x + 1)"
    return message


def from_python_error(error):
    """A BranLang-style message for a Python error, using BranLang type names."""
    # Python's own wording for these differs between versions, so use fixed messages.
    if isinstance(error, ZeroDivisionError):
        return "Division by zero."
    if isinstance(error, ValueError) and _DOMAIN_ERROR.match(str(error)):
        return "Math domain error: the input is outside what this function accepts (e.g. sqrt of a negative number)."
    message = str(error) or type(error).__name__
    if isinstance(error, (TypeError, ValueError, OverflowError)) and _FORMATTING_ERROR.search(message):
        return FORMATTING_MESSAGE
    if isinstance(error, (ValueError, OverflowError)):
        if message.startswith("cannot convert float"): return NOT_WHOLE_MESSAGE
        if message.endswith("in fsum") and "inf" in message: return INFINITIES_MESSAGE
        if message.startswith("Exceeds the limit"): return TOO_MANY_DIGITS_MESSAGE
        if message.startswith("embedded null"): return FILE_NAME_MESSAGE  # a file function of an extension
        if isinstance(error, UnicodeDecodeError): return NOT_UTF8_MESSAGE
        if isinstance(error, UnicodeError): return ENCODING_MESSAGE
        if "too large to convert to C" in message or "cannot fit" in message: return SIZE_TOO_LARGE_MESSAGE
        if isinstance(error, OverflowError): return TOO_LARGE_MESSAGE
    if isinstance(error, TypeError):
        if "unhashable type" in message: return UNHASHABLE_MESSAGE  # Python 3.14 words it differently
        operand_message = _operand_message(message)
        if operand_message is not None: return operand_message
    for python_name, bran_name in _PYTHON_TYPE_NAMES.items():
        message = message.replace(python_name, bran_name)
    if isinstance(error, TypeError):
        # Type names without quotes, e.g. 'can only concatenate list (not "int") to list'.
        # (Only for TypeError: other messages can quote the user's own text.)
        for quoted_python, quoted_bran in _PYTHON_TYPE_NAMES.items():
            python_name, bran_name = quoted_python[1:-1], quoted_bran[1:-1]
            message = re.sub(rf'\b{python_name}\b', bran_name, message)
    return message[0].upper() + message[1:]

def note_location(error, line=None, file=None):
    """Record where an error happened. The innermost location wins: values already set are kept.
    (An imported file's error without a line keeps none: the line of the import is in another file.)"""
    if line and getattr(error, 'line', None) is None and getattr(error, 'file', None) is None: error.line = line
    if file and getattr(error, 'file', None) is None: error.file = file
    return error

def describe(error):
    """The text shown for an uncaught error, e.g. 'BranLang Error (line 3): Division by zero.'"""
    line, file = getattr(error, 'line', None), getattr(error, 'file', None)
    if isinstance(error, LimitError):
        line = file = None  # the place where a limit is noticed differs between the engines
    where =" in ".join(part for part in (f"line {line}" if line else "", file or "") if part)
    from . import stdlib
    if stdlib.genz_enabled():  # import "genz": same information, more drama
        return f"bruh moment 💀 ({where}): {error}" if where else f"bruh moment 💀: {error}"
    return f"BranLang Error ({where}): {error}" if where else f"BranLang Error: {error}"
