# common.py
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
    if isinstance(value, (list, dict)): return _nested_text(value, set())
    return str(value)


# Arrays nested deeper than this can't be shown: the same limit on every Python version (Python's own
# limit gave different results), and a RecursionError, which both engines report as BranLang's error.
MAX_TEXT_DEPTH = 1000


# How a string inside an array or object is written: in double quotes, with the escapes a BranLang
# string literal uses, so show(["a", "b"]) prints ["a", "b"] and {"x": 1} prints {"x": 1}.
_QUOTE_ESCAPES = {'\\': '\\\\', '"': '\\"', '\n': '\\n', '\t': '\\t', '\r': '\\r', '\0': '\\0'}


def quote_text(text):
    return '"' + "".join(_QUOTE_ESCAPES.get(c, c) for c in text) + '"'


def _nested_text(value, seen):
    if isinstance(value, str): return quote_text(value)
    if isinstance(value, (list, dict)):
        if id(value) in seen:  # an array that contains itself
            return "[...]" if isinstance(value, list) else "{...}"
        if len(seen) >= MAX_TEXT_DEPTH: raise RecursionError
        seen = seen | {id(value)}
        if isinstance(value, list):
            return "[" + ", ".join(_nested_text(item, seen) for item in value) + "]"
        return "{" + ", ".join(f"{_nested_text(k, seen)}: {_nested_text(v, seen)}" for k, v in value.items()) + "}"
    if value is None or isinstance(value, (bool, complex)): return to_text(value)
    return repr(value)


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
}
_LOGIC_HINT = "To check two conditions, use '&&' (and) or '||' (or), like: when x > 0 && x < 5:"
LOGIC_WORD_HINTS = {"and": _LOGIC_HINT, "or": _LOGIC_HINT}
_PRINT_WORDS = {"print", "println", "printf", "console", "echo", "puts", "disp", "fprintf"}


def foreign_keyword_message(word, next_name=None):
    """Error text for a statement that starts with another language's keyword.
    next_name is the name after it, so `let total = 0` suggests `mem total = ...`."""
    hint = FOREIGN_KEYWORD_HINTS[word]
    if hint is _DECLARE_HINT and next_name:
        hint = f"Variables are declared with 'mem', like: mem {next_name} = ..."
    return f"'{word}' is not a BranLang keyword. {hint}"


def undefined_variable_message(name):
    """Error text for reading a name that doesn't exist."""
    message = f"Undefined variable '{name}'."
    if name in _PRINT_WORDS:
        message += " To print something, use show(...), like: show(\"hi\")"
    elif name in LOGIC_WORD_HINTS:  # f(a and b): the names a, and, b
        message += " " + LOGIC_WORD_HINTS[name]
    return message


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
# (BranLang calls are plain Python method calls, which use no C stack on Python 3.11+.)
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
    "'BranFunction'": "'function'", "'BoundMethod'": "'function'", "'ObjBoundMethod'": "'function'",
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
ENCODING_MESSAGE = "This text has a character that can't be written here: the output doesn't use UTF-8."

def from_python_error(error):
    """A BranLang-style message for a Python error, using BranLang type names."""
    # Python's own wording for these differs between versions, so use fixed messages.
    if isinstance(error, ZeroDivisionError):
        return "Division by zero."
    if isinstance(error, ValueError) and str(error) == "math domain error":
        return "Math domain error: the input is outside what this function accepts (e.g. sqrt of a negative number)."
    message = str(error) or type(error).__name__
    if isinstance(error, (TypeError, ValueError, OverflowError)) and _FORMATTING_ERROR.search(message):
        return FORMATTING_MESSAGE
    if isinstance(error, (ValueError, OverflowError)):
        if message.startswith("cannot convert float"): return NOT_WHOLE_MESSAGE
        if message.endswith("in fsum") and "inf" in message: return INFINITIES_MESSAGE
        if message.startswith("Exceeds the limit"): return TOO_MANY_DIGITS_MESSAGE
        if isinstance(error, UnicodeDecodeError): return NOT_UTF8_MESSAGE
        if isinstance(error, UnicodeError): return ENCODING_MESSAGE
        if "too large to convert to C" in message or "cannot fit" in message: return SIZE_TOO_LARGE_MESSAGE
        if isinstance(error, OverflowError): return TOO_LARGE_MESSAGE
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
