# bytecode.py - opcodes, chunks and runtime function objects for the BranLang VM
import bisect
from enum import IntEnum


class Op(IntEnum):
    # Literals / stack
    CONST = 0          # u16 constant index
    NULL = 1
    TRUE = 2
    FALSE = 3
    POP = 4
    # Arithmetic / comparison / logic (pop 2, push 1)
    ADD = 5
    SUB = 6
    MUL = 7
    DIV = 8
    MOD = 9
    POW = 10
    EQ = 11
    NE = 12
    LT = 13
    GT = 14
    LTE = 15
    GTE = 16
    AND = 17            # reserved: && and || are compiled to jumps, so that they can stop early
    OR = 18             # reserved
    COALESCE = 19
    NEGATE = 20
    # Variables
    DEFINE_GLOBAL = 21  # u16 name constant
    DEFINE_CONST = 22   # u16 name constant
    GET_GLOBAL = 23     # u16 name constant
    SET_GLOBAL = 24     # u16 name constant
    GET_LOCAL = 25      # u8 slot
    SET_LOCAL = 26      # u8 slot
    # Control flow
    JUMP = 27           # u16 forward offset
    JUMP_IF_FALSE = 28  # u16 forward offset (does not pop the condition)
    LOOP = 29           # u16 backward offset
    RANGE_COND = 30     # pop i, end, step -> push bool
    GET_ITER = 31
    FOR_ITER = 32       # u16 forward offset to jump to when exhausted
    SETUP_TRY = 33      # u16 forward offset to the catch handler
    POP_TRY = 34
    RAISE = 35          # pop message, raise a runtime error
    # Functions
    CALL = 36           # u8 argument count
    RETURN = 37
    # Data structures
    BUILD_LIST = 38     # u16 item count
    BUILD_MAP = 39      # u16 pair count
    GET_INDEX = 40
    SET_INDEX = 41
    # I/O and modules
    PRINT_N = 42        # u8 value count
    ASK = 43            # u8 kind: 0 = string, 1 = int, 2 = float
    IMPORT = 44         # u16 filename constant
    HALT = 45
    # Closures
    CLOSURE = 46        # u16 function constant, then (is_local u8, index u8) per upvalue
    GET_UPVALUE = 47    # u8 upvalue index
    SET_UPVALUE = 48    # u8 upvalue index
    CLOSE_UPVALUE = 49  # move the captured local on top of the stack into its upvalue, pop it
    CLOSE_FROM = 50     # u8 slot: close upvalues for this slot and above (before break/continue)
    # Classes
    CLASS = 51          # u16 name constant: push a new class
    INHERIT = 52        # pop subclass, copy methods from the superclass below it
    METHOD = 53         # u16 name constant: pop a closure, add it to the class below it
    GET_SUPER = 54      # u16 name constant: pop superclass and instance, push bound method
    DUP2 = 55           # duplicate the top two values (obj, key) for compound assignment
    # Errors
    THROW = 56          # pop a value and throw it (catch receives the value itself)
    # Logic
    NOT = 57            # replace the top value with true when it is false-like, else false
    # Names a nested function looks up while it runs (see Compiler.hoist_names)
    GET_DYNAMIC = 58    # u16 DynamicName constant: push the first set candidate, else the global
    SET_DYNAMIC = 59    # u16 DynamicName constant: assign to the first set candidate, else the global
    IMPORT_VALUE = 60   # u16 name constant: push the module `import "name"` loads (inside a block)
    # Counting loops (for i from a to b step s), fused for speed (docs/BENCHMARKS.md). The counter,
    # end and step are three neighbouring local slots: counter, counter + 1, counter + 2.
    FOR_RANGE = 61      # u8 counter slot, u16 forward offset: push the counter (the loop variable)
                        # while it has not passed the end, else jump out of the loop
    FOR_STEP = 62       # u8 counter slot, u16 backward offset: add the step to the counter and
                        # jump back to the FOR_RANGE (a loop iteration, like LOOP)
    IMPORT_SCOPED = 63  # u16 ScopedImport constant: `import "file.bl"` inside a block
    SET_CONST_FLAG = 64 # u8 slot, u16 name constant, u8 0/1: mark the name constant or not in that set


# Size in bytes of each opcode's operand (opcodes not listed take none).
OPERAND_SIZE = {
    Op.CONST: 2, Op.DEFINE_GLOBAL: 2, Op.DEFINE_CONST: 2, Op.GET_GLOBAL: 2, Op.SET_GLOBAL: 2,
    Op.GET_LOCAL: 1, Op.SET_LOCAL: 1,
    Op.JUMP: 2, Op.JUMP_IF_FALSE: 2, Op.LOOP: 2, Op.FOR_ITER: 2, Op.SETUP_TRY: 2,
    Op.CALL: 1, Op.BUILD_LIST: 2, Op.BUILD_MAP: 2, Op.PRINT_N: 1, Op.ASK: 1, Op.IMPORT: 2,
    Op.CLOSURE: 2, Op.GET_UPVALUE: 1, Op.SET_UPVALUE: 1, Op.CLOSE_FROM: 1,
    Op.CLASS: 2, Op.METHOD: 2, Op.GET_SUPER: 2,
    Op.GET_DYNAMIC: 2, Op.SET_DYNAMIC: 2, Op.IMPORT_VALUE: 2,
    Op.FOR_RANGE: 3, Op.FOR_STEP: 3, Op.IMPORT_SCOPED: 2, Op.SET_CONST_FLAG: 4,
}

ASK_KINDS = {None: 0, 'int': 1, 'float': 2}


class _Unset:
    """The value of a local whose declaration hasn't run yet (see Compiler.hoist_names)."""
    __slots__ = ()

    def __repr__(self):
        return "<unset>"


UNSET = _Unset()


class Candidate:
    """One place where a name may be found while a function runs (see DynamicName).
    is_local: index is a local slot of the running function, else one of its upvalues.
    is_namespace: the place holds (values, constants) of a file imported inside a block.
    const: whether the variable is constant, or None when that is kept in another place, const_at
    ((is_local, index) of a hidden local holding the set of constant names, see Compiler.changing_consts)."""
    __slots__ = ('is_local', 'index', 'is_namespace', 'const', 'const_at')

    def __init__(self, is_local, index, is_namespace, const, const_at):
        self.is_local, self.index, self.is_namespace = is_local, index, is_namespace
        self.const, self.const_at = const, const_at

    def __repr__(self):
        where = ('local ' if self.is_local else 'upvalue ') + str(self.index)
        return where + (' (import)' if self.is_namespace else '')


class DynamicName:
    """How a function finds a name while it runs, as the AST interpreter does: the first candidate
    (innermost first) that has the name: a variable whose declaration has run (not UNSET), or a file
    imported inside a block that defines it. After the last one, the global if global_fallback."""
    __slots__ = ('name', 'candidates', 'global_fallback')

    def __init__(self, name, candidates, global_fallback):
        self.name, self.candidates, self.global_fallback = name, candidates, global_fallback

    def __repr__(self):
        return f"<dynamic {self.name}: {', '.join(map(repr, self.candidates))}{', then global' if self.global_fallback else ''}>"


class ScopedImport:
    """`import "file.bl"` inside a block: the file's names go into the namespace local at `slot`, and
    replace the block's locals of the same name ((name, slot, constants set slot or -1) in `replaced`)."""
    __slots__ = ('filename', 'slot', 'replaced')

    def __init__(self, filename, slot, replaced):
        self.filename, self.slot, self.replaced = filename, slot, replaced

    def __repr__(self):
        return f"<import {self.filename!r} into local {self.slot}>"


class Chunk:
    def __init__(self):
        self.code = bytearray()
        self.constants = []
        self._constant_index = {}
        self.call_names = {}  # bytecode offset of a CALL -> callee name, for error messages
        # Source lines: code from line_offsets[i] up to the next offset belongs to line_numbers[i].
        self.line_offsets, self.line_numbers = [], []

    def mark_line(self, line):
        offset = len(self.code)
        if self.line_offsets and self.line_offsets[-1] == offset:
            self.line_numbers[-1] = line
        else:
            self.line_offsets.append(offset); self.line_numbers.append(line)

    def line_at(self, offset):
        i = bisect.bisect_right(self.line_offsets, offset) - 1
        return self.line_numbers[i] if i >= 0 else None

    def write(self, byte):
        self.code.append(byte)

    def finish(self):
        """Called by the compiler when the function is complete. The VM reads code[ip] for every
        instruction, and indexing a tuple is faster than indexing a bytearray (docs/BENCHMARKS.md)."""
        self.code = tuple(self.code)

    def add_constant(self, value):
        # Key on type as well as value so 1, 1.0 and True stay distinct constants.
        if isinstance(value, (str, int, float, bool)) or value is None:
            key = (type(value), value)
            if key in self._constant_index:
                return self._constant_index[key]
            self._constant_index[key] = len(self.constants)
        self.constants.append(value)
        return len(self.constants) - 1


class ObjFunction:
    """Compiled code for a function. At runtime it is always wrapped in a Closure."""
    def __init__(self, name, arity=0):
        self.name = name
        self.arity = arity
        self.upvalue_count = 0
        self.in_class = False  # compiled inside a class body: may use private _properties
        self.file = None  # source file, for error messages (None for the main script)
        self.is_static = False  # a 'static fn' method: METHOD stores it on the class itself
        self.chunk = Chunk()

    def __repr__(self):
        return f"<fn {self.name}>"


class Upvalue:
    """A variable captured by a closure. While the variable's scope is alive the
    upvalue is 'open' and points at its slot in the VM's stack; when the scope ends the value
    is moved into the upvalue ('closed') so the closure keeps it."""
    __slots__ = ('stack', 'slot', 'value', 'is_open')

    def __init__(self, stack, slot):
        self.stack, self.slot, self.value, self.is_open = stack, slot, None, True


class Closure:
    # globals/consts: the global variables (and the names of the constant ones) of the program or
    # imported file that made the closure. Its code uses them wherever it is called from.
    __slots__ = ('function', 'upvalues', 'globals', 'consts')
    bran_type = "function"

    def __init__(self, function, upvalues=(), globals=None, consts=None):
        self.function, self.upvalues = function, list(upvalues)
        self.globals, self.consts = globals, consts

    def __repr__(self):
        return f"<fn {self.function.name}>"


class NativeFunction:
    def __init__(self, name, fn, builtin_name=None):
        self.name, self.fn, self.builtin_name = name, fn, builtin_name

    def __call__(self, args):
        return self.fn(args)

    def __repr__(self):
        return f"<builtin fn {self.name}>"


def disassemble(function, out=print):
    """Print a human-readable listing of a function's bytecode (and nested functions)."""
    chunk = function.chunk
    out(f"== {function.name} ==")
    code, ip = chunk.code, 0
    nested = []
    while ip < len(code):
        op = Op(code[ip])
        size = OPERAND_SIZE.get(op, 0)
        operand = int.from_bytes(code[ip + 1:ip + 1 + size], 'big') if size else None
        line = f"{ip:04d}  {op.name:<14}"
        if op == Op.CLOSURE:
            fn = chunk.constants[operand]
            nested.append(fn)
            captures = [('local' if code[ip + 3 + 2 * k] else 'upvalue') + f' {code[ip + 4 + 2 * k]}'
                        for k in range(fn.upvalue_count)]
            out(f"{line}{operand:>4}  {fn!r}" + (f"  captures: {', '.join(captures)}" if captures else ""))
            ip += 1 + size + 2 * fn.upvalue_count
            continue
        if op in (Op.CONST, Op.DEFINE_GLOBAL, Op.DEFINE_CONST, Op.GET_GLOBAL, Op.SET_GLOBAL, Op.IMPORT,
                  Op.CLASS, Op.METHOD, Op.GET_SUPER, Op.GET_DYNAMIC, Op.SET_DYNAMIC, Op.IMPORT_VALUE,
                  Op.IMPORT_SCOPED):
            value = chunk.constants[operand]
            line += f"{operand:>4}  {value!r}"
            if isinstance(value, ObjFunction):
                nested.append(value)
        elif op == Op.SET_CONST_FLAG:
            line += f"{code[ip + 1]:>4}  {chunk.constants[(code[ip + 2] << 8) | code[ip + 3]]!r} {bool(code[ip + 4])}"
        elif op in (Op.JUMP, Op.JUMP_IF_FALSE, Op.FOR_ITER, Op.SETUP_TRY):
            line += f"{operand:>4}  -> {ip + 1 + size + operand:04d}"
        elif op == Op.LOOP:
            line += f"{operand:>4}  -> {ip + 1 + size - operand:04d}"
        elif op in (Op.FOR_RANGE, Op.FOR_STEP):
            slot, offset = code[ip + 1], (code[ip + 2] << 8) | code[ip + 3]
            target = ip + 1 + size + offset if op == Op.FOR_RANGE else ip + 1 + size - offset
            line += f"{slot:>4}  -> {target:04d}"
        elif size:
            line += f"{operand:>4}"
        out(line.rstrip())
        ip += 1 + size
    for fn in nested:
        out("")
        disassemble(fn, out)
