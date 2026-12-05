# common.py
import re
class BranError(Exception): pass
class LexerError(BranError): pass
class ParserError(BranError): pass
class InterpreterError(BranError): pass
class VMError(BranError): pass
class CompileError(VMError): pass

class Thrown:
    """Mixin for errors raised by a `throw` statement. `value` is what was thrown
    (catch receives it unchanged); the message is its text, fixed at throw time."""
    def __init__(self, value):
        super().__init__(str(value))
        self.value = value

class InterpreterThrown(Thrown, InterpreterError): pass
class VMThrown(Thrown, VMError): pass

# ---- error locations and messages ---------------------------------------
# Python errors that BranLang code can trigger (e.g. "a" - 1, 5 % 0, sqrt(-1)).
# Both engines turn them into BranLang errors, so try/catch can handle them.
PYTHON_RUNTIME_ERRORS = (TypeError, ValueError, ZeroDivisionError, OverflowError)

_PYTHON_TYPE_NAMES = {
    "'str'": "'string'", "'list'": "'array'", "'dict'": "'object'", "'NoneType'": "'null'",
    "'Closure'": "'function'", "'NativeFunction'": "'function'", "'BuiltInFunction'": "'function'",
    "'BranFunction'": "'function'", "'BoundMethod'": "'function'", "'ObjBoundMethod'": "'function'",
    "'ObjClass'": "'class'", "'ObjInstance'": "'instance'",
}

def from_python_error(error):
    """A BranLang-style message for a Python error, using BranLang type names."""
    # Python's own wording for these differs between versions, so use fixed messages.
    if isinstance(error, ZeroDivisionError):
        return "Division by zero."
    if isinstance(error, ValueError) and str(error) == "math domain error":
        return "Math domain error: the input is outside what this function accepts (e.g. sqrt of a negative number)."
    message = str(error) or type(error).__name__
    for python_name, bran_name in _PYTHON_TYPE_NAMES.items():
        message = message.replace(python_name, bran_name)
    if isinstance(error, TypeError):
        # Type names without quotes, e.g. 'can only concatenate list (not "int") to list'.
        # (Only for TypeError: other messages can quote the user's own text.)
        for python_name, bran_name in (('str', 'string'), ('list', 'array'), ('dict', 'object'), ('NoneType', 'null')):
            message = re.sub(rf'\b{python_name}\b', bran_name, message)
    return message[0].upper() + message[1:]

def note_location(error, line=None, file=None):
    """Record where an error happened. The innermost location wins: values already set are kept."""
    if line and getattr(error, 'line', None) is None: error.line = line
    if file and getattr(error, 'file', None) is None: error.file = file
    return error

def describe(error):
    """The text shown for an uncaught error, e.g. 'BranLang Error (line 3): Division by zero.'"""
    line, file = getattr(error, 'line', None), getattr(error, 'file', None)
    where = " in ".join(part for part in (f"line {line}" if line else "", file or "") if part)
    import stdlib
    if stdlib.genz_enabled():  # import "genz": same information, more drama
        return f"bruh moment 💀 ({where}): {error}" if where else f"bruh moment 💀: {error}"
    return f"BranLang Error ({where}): {error}" if where else f"BranLang Error: {error}"
