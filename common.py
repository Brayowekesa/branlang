# common.py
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