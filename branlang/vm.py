# vm.py - stack-based virtual machine that runs compiled BranLang bytecode
import copy
import threading

from .natives import (make_builtins, call_string_method, is_untouched_builtin, type_name, not_callable_message, string_index_message,
                     MEMBER_ACCESS_MESSAGE, MEMBER_ASSIGN_MESSAGE)
from . import stdlib
from .common import BranError, VMError, CompileError, VMThrown, LimitError, PYTHON_RUNTIME_ERRORS, from_python_error, note_location
from .common import undefined_variable_message, undeclared_assignment_message, to_text, MAX_FRAMES, RECURSION_MESSAGE
from .common import allow_deep_recursion
from .bytecode import Op, NativeFunction, Closure, Upvalue, UNSET
from .compiler import Compiler

__all__ = ['VM', 'VMError', 'CompileError', 'Compiler']

# Opcode values unpacked into locals at the top of VM._execute (same order as there).
_OPCODE_VALUES = tuple(int(Op[name]) for name in (
    'ADD', 'AND', 'ASK', 'BUILD_LIST', 'BUILD_MAP', 'CALL', 'COALESCE', 'CONST',
    'DEFINE_CONST', 'DEFINE_GLOBAL', 'DIV', 'EQ', 'FALSE', 'FOR_ITER', 'GET_GLOBAL',
    'GET_INDEX', 'GET_ITER', 'GET_LOCAL', 'GT', 'GTE', 'HALT', 'IMPORT', 'JUMP',
    'JUMP_IF_FALSE', 'LOOP', 'LT', 'LTE', 'MOD', 'MUL', 'NE', 'NEGATE', 'NULL', 'OR', 'POP',
    'POP_TRY', 'POW', 'PRINT_N', 'RAISE', 'RANGE_COND', 'RETURN', 'SETUP_TRY', 'SET_GLOBAL',
    'SET_INDEX', 'SET_LOCAL', 'SUB', 'TRUE', 'CLOSURE', 'GET_UPVALUE', 'SET_UPVALUE',
    'CLOSE_UPVALUE', 'CLOSE_FROM', 'CLASS', 'INHERIT', 'METHOD', 'GET_SUPER', 'DUP2', 'THROW', 'NOT',
    'GET_DYNAMIC', 'SET_DYNAMIC', 'IMPORT_VALUE', 'FOR_RANGE', 'FOR_STEP', 'IMPORT_SCOPED', 'SET_CONST_FLAG'))


class CallFrame:
    __slots__ = ('closure', 'function', 'ip', 'base')

    def __init__(self, closure, base):
        self.closure, self.function, self.ip, self.base = closure, closure.function, 0, base


class TryHandler:
    __slots__ = ('frame_count', 'stack_len', 'handler_ip')

    def __init__(self, frame_count, stack_len, handler_ip):
        self.frame_count, self.stack_len, self.handler_ip = frame_count, stack_len, handler_ip


# VMs currently running, innermost last. Operator overloading is triggered by
# Python operators inside the dispatch loop, so the instance needs a way back
# into the VM that is executing it.
# Each thread has its own list: the web IDE's full mode can run several programs at once, each in a thread.
# A thread that an extension starts has none, until VM.on_this_thread gives it a VM of its own.
class _ActiveVMs(threading.local):
    def __init__(self):
        self.stack = []


_ACTIVE = _ActiveVMs()
_threads_lock = threading.Lock()  # for VM.thread_calls

BINARY_DUNDERS = {
    '__add__': ('+', '__radd__'), '__sub__': ('-', '__rsub__'), '__mul__': ('*', '__rmul__'),
    '__div__': ('/', '__rdiv__'), '__mod__': ('%', None), '__pow__': ('**', None),
    '__lt__': ('<', None), '__gt__': ('>', None), '__le__': ('<=', None), '__ge__': ('>=', None),
}


class ObjClass:
    bran_type = "class"

    def __init__(self, name, vm):
        self.name, self.methods, self.superclass = name, {}, None
        self.vm = vm  # the VM that made it, for calls from a thread where no VM is running
        self.statics = {}  # static methods, called on the class itself

    def __repr__(self):
        return f"<class {self.name}>"


class ObjBoundMethod:
    """A method looked up on an instance (or via super), remembering its receiver."""
    __slots__ = ('receiver', 'method')
    bran_type = "function"

    def __init__(self, receiver, method):
        self.receiver, self.method = receiver, method

    def __repr__(self):
        return f"<fn {self.method.function.name}>"


class ObjInstance:
    """An instance of a BranLang class. Python operators on it dispatch to the
    class's __add__, __eq__, __str__, ... methods, run by the active VM."""
    __slots__ = ('klass', 'fields')

    @property
    def bran_type(self):
        return self.klass.name

    def __init__(self, klass):
        self.klass, self.fields = klass, {}

    def _call(self, name, args):
        method = self.klass.methods[name]
        if _ACTIVE.stack:
            return _ACTIVE.stack[-1].call_method(self, method, args)
        return self.klass.vm.on_this_thread(lambda vm: vm.call_method(self, method, args))

    def bran_len(self):
        """len(instance), via the class's __len__ method (used by the len() builtin)."""
        if '__len__' not in self.klass.methods:
            raise VMError(f"len() needs a __len__ method, but class '{self.klass.name}' has none.")
        n = self._call('__len__', [])
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise VMError(f"__len__ of class '{self.klass.name}' must return a non-negative int, "
                          f"but returned {type_name(n)} '{to_text(n)}'.")
        return n

    def _binary(self, name, other):
        if name in self.klass.methods:
            return self._call(name, [other])
        symbol, reflected = BINARY_DUNDERS[name]
        if reflected and isinstance(other, ObjInstance) and reflected in other.klass.methods:
            return other._call(reflected, [self])
        raise VMError(f"Unsupported operand for {symbol}: '{self.klass.name}' instance has no {name} method.")

    def _reflected(self, name, other):
        symbol = {'__radd__': '+', '__rsub__': '-', '__rmul__': '*', '__rdiv__': '/'}[name]
        if name in self.klass.methods:
            return self._call(name, [other])
        raise VMError(f"Unsupported operand for {symbol}: '{self.klass.name}' instance has no {name} method.")

    def __add__(self, other): return self._binary('__add__', other)
    def __sub__(self, other): return self._binary('__sub__', other)
    def __mul__(self, other): return self._binary('__mul__', other)
    def __truediv__(self, other): return self._binary('__div__', other)
    def __mod__(self, other): return self._binary('__mod__', other)
    def __pow__(self, other): return self._binary('__pow__', other)
    def __lt__(self, other): return self._binary('__lt__', other)
    def __gt__(self, other): return self._binary('__gt__', other)
    def __le__(self, other): return self._binary('__le__', other)
    def __ge__(self, other): return self._binary('__ge__', other)
    def __radd__(self, other): return self._reflected('__radd__', other)
    def __rsub__(self, other): return self._reflected('__rsub__', other)
    def __rmul__(self, other): return self._reflected('__rmul__', other)
    def __rtruediv__(self, other): return self._reflected('__rdiv__', other)

    def __neg__(self):
        if '__neg__' in self.klass.methods:
            return self._call('__neg__', [])
        raise VMError(f"Unsupported operand for unary -: '{self.klass.name}' instance has no __neg__ method.")

    def __eq__(self, other):
        if '__eq__' in self.klass.methods:
            return self._call('__eq__', [other])
        return self is other

    def __ne__(self, other):
        if '__ne__' in self.klass.methods:
            return self._call('__ne__', [other])
        if '__eq__' in self.klass.methods:
            return not self._call('__eq__', [other])
        return self is not other

    __hash__ = object.__hash__

    def __str__(self):
        if '__str__' in self.klass.methods:
            return to_text(self._call('__str__', []))
        return f"<{self.klass.name} instance>"

    __repr__ = __str__


def _is_private(key):
    return key.startswith('_') and not (key.startswith('__') and key.endswith('__'))


class InputState:
    """stdin handling shared with imported modules. None => interactive (input())."""
    def __init__(self, stdin_text):
        self.interactive = stdin_text is None
        self.lines = stdin_text.splitlines() if stdin_text is not None else []
        self.index = 0

    def read(self, prompt):
        if self.interactive:
            try: return input(prompt)
            except EOFError: raise VMError("No more input available.") from None
        if self.index >= len(self.lines):
            raise VMError("No more input available.")
        line = self.lines[self.index]
        self.index += 1
        return line


class BoundMethod:
    """A string method looked up with `text.name`, called later with arguments."""
    def __init__(self, obj, method_name):
        self.obj, self.method_name = obj, method_name

    def __repr__(self):  # what show() prints: the same as for other built-in functions
        return f"<builtin fn {self.method_name}>"

    def __call__(self, args):
        return call_string_method(VMError, self.obj, self.method_name, args)


def _call_value(fn, args):
    """Call hook for map/filter/reduce: run fn in the VM that is executing them."""
    return _ACTIVE.stack[-1].call_value(fn, args)


def _is_callable(value):
    return isinstance(value, (Closure, ObjBoundMethod, NativeFunction, BoundMethod, ObjClass))


BUILTINS = make_builtins(VMError, _call_value, _is_callable)


class VM:
    def __init__(self, script, stdin_text=None, input_state=None, module_cache=None):
        self.globals = {}
        self.const_globals = set()
        script = Closure(script, (), self.globals, self.const_globals)
        self.stack = [script]  # slot 0 of the script frame holds the script itself
        self.frames = [CallFrame(script, 0)]
        self.open_upvalues = {}  # stack slot -> open Upvalue pointing at it
        self.handlers = []
        self.input = input_state or InputState(stdin_text)
        self.module_cache = module_cache if module_cache is not None else {}
        self.safe_limits = stdlib.limits()  # for on_this_thread
        self.limits = stdlib.run_ticker()  # safe-mode time limit and/or live-run Stop, else None
        self.thread_calls = [0]  # calls running now in threads that extensions started (on_this_thread)
        for name, fn in BUILTINS.items():
            self.globals[name] = NativeFunction(name, fn, builtin_name=name)
            self.const_globals.add(name)

    def reset(self, script):
        """Prepare to run another script with the same globals (used by the REPL)."""
        script = Closure(script, (), self.globals, self.const_globals)
        self.stack = [script]
        self.frames = [CallFrame(script, 0)]
        self.open_upvalues = {}
        self.handlers = []

    def run(self):
        allow_deep_recursion()  # calls made from Python (map, ...) nest Python frames; see common.py
        _ACTIVE.stack.append(self)
        try:
            self._run_frames(0)
        finally:
            _ACTIVE.stack.pop()

    def call_from_module(self, callee, args):
        """ctx.call of the modules and extensions this VM loaded: run callee in the VM that is executing
        them or, in a thread the extension started itself, in a VM made for that thread."""
        if _ACTIVE.stack:
            return _ACTIVE.stack[-1].call_value(callee, args)
        return self.on_this_thread(lambda vm: vm.call_value(callee, args))

    def on_this_thread(self, run):
        """run(vm) with a VM for this thread, where none is running yet. This VM may be running in its own
        thread, so its stack and frames must not be touched: the new VM has its own, and shares the program's
        globals, input, imported files, time limit and Stop. (A captured variable knows its VM's stack.)"""
        vm = copy.copy(self)
        vm.reset(self.frames[0].function)
        with _threads_lock:
            if self.thread_calls[0] >= MAX_FRAMES:  # functions and threads that call each other without end
                raise VMError(RECURSION_MESSAGE)
            self.thread_calls[0] += 1
        _ACTIVE.stack.append(vm)
        try:
            with stdlib.in_safe_mode_of(self.safe_limits):
                return run(vm)
        finally:
            _ACTIVE.stack.pop()
            with _threads_lock: self.thread_calls[0] -= 1

    def call_value(self, callee, args):
        """Call any BranLang callable from Python and return its result (used by
        map/filter/reduce). A closure runs to completion in a nested _run_frames;
        an error it doesn't catch itself propagates as a Python exception, and the
        caller's _run_frames unwinds the leftover frames to its own try handler."""
        if callee.__class__ is Closure:
            return self.call_method(callee, callee, args)  # slot 0 holds the callee
        if isinstance(callee, ObjBoundMethod):
            return self.call_method(callee.receiver, callee.method, args)
        if isinstance(callee, ObjClass):
            instance = ObjInstance(callee)
            init = callee.methods.get('init')
            if init is None:
                if args: raise VMError(f"Expected 0 arguments but got {len(args)}.")
                return instance
            return self.call_method(instance, init, args)
        return callee(list(args))  # NativeFunction or string BoundMethod

    def call_method(self, receiver, closure, args):
        """Call a BranLang method from Python (operator overloading, __str__)."""
        if len(args) != closure.function.arity:
            raise VMError(f"Expected {closure.function.arity} arguments but got {len(args)}.")
        if len(self.frames) >= MAX_FRAMES:
            raise VMError(RECURSION_MESSAGE)
        if self.limits is not None: self.limits.tick()
        base = len(self.stack)
        self.stack.append(receiver)
        self.stack.extend(args)
        stop_depth = len(self.frames)
        self.frames.append(CallFrame(closure, base))
        try:
            return self._run_frames(stop_depth)
        except BranError:
            # Drop the failed call's frames and stack, so a Python caller that
            # catches the error (e.g. plot.func skipping a bad point) can carry on.
            del self.frames[stop_depth:]
            self._close_upvalues(base)
            del self.stack[base:]
            raise

    def _run_frames(self, stop_depth):
        """Execute until the frame count drops back to stop_depth (0: until HALT),
        sending errors to try handlers opened above stop_depth."""
        while True:
            try:
                return self._execute(stop_depth)
            except BranError as e:
                if self.frames:
                    frame = self.frames[-1]
                    note_location(e, frame.function.chunk.line_at(max(frame.ip - 1, 0)), frame.function.file)
                if not self.handlers or self.handlers[-1].frame_count <= stop_depth or isinstance(e, LimitError):
                    raise  # (a safe-mode limit is never caught by try/catch)
                # Unwind to the innermost try block and jump to its catch handler.
                handler = self.handlers.pop()
                del self.frames[handler.frame_count:]
                self._close_upvalues(handler.stack_len)
                del self.stack[handler.stack_len:]
                self.stack.append(e.value if isinstance(e, VMThrown) else str(e))
                self.frames[-1].ip = handler.handler_ip

    def _execute(self, stop_depth=0):
        # Opcodes as plain-int locals: much faster to compare than IntEnum members.
        (ADD, AND, ASK, BUILD_LIST, BUILD_MAP, CALL, COALESCE, CONST, DEFINE_CONST,
        DEFINE_GLOBAL, DIV, EQ, FALSE, FOR_ITER, GET_GLOBAL, GET_INDEX, GET_ITER, GET_LOCAL,
        GT, GTE, HALT, IMPORT, JUMP, JUMP_IF_FALSE, LOOP, LT, LTE, MOD, MUL, NE, NEGATE, NULL,
        OR, POP, POP_TRY, POW, PRINT_N, RAISE, RANGE_COND, RETURN, SETUP_TRY, SET_GLOBAL,
        SET_INDEX, SET_LOCAL, SUB, TRUE, CLOSURE, GET_UPVALUE, SET_UPVALUE,
        CLOSE_UPVALUE, CLOSE_FROM, CLASS, INHERIT, METHOD, GET_SUPER, DUP2, THROW, NOT,
        GET_DYNAMIC, SET_DYNAMIC, IMPORT_VALUE, FOR_RANGE, FOR_STEP, IMPORT_SCOPED, SET_CONST_FLAG) = _OPCODE_VALUES
        # Everything the loop touches is a local: attribute and global lookups cost
        # time on every instruction. These are the VM's own lists, dicts and sets
        # (changed in place, never replaced while a program runs; globals_/consts_ change with the frame). In particular push/pop are
        # bound to this exact stack list: nothing may assign a new list to self.stack while
        # _execute runs (only reset() does, between REPL inputs), or push/pop would act on the old one.
        stack, frames = self.stack, self.frames
        push, pop = stack.append, stack.pop
        handlers = self.handlers
        get_member, set_member = self._get_member, self._set_member
        Module = stdlib.Module
        frame = frames[-1]
        code, constants = frame.function.chunk.code, frame.function.chunk.constants
        base, ip = frame.base, frame.ip
        upvalues = frame.closure.upvalues
        # The globals of the program or imported file the running function comes from.
        globals_, consts_ = frame.closure.globals, frame.closure.consts
        open_upvalues = self.open_upvalues
        limits = self.limits

        try:
            while True:
                op = code[ip]
                ip += 1

                # The tests below are ordered by how often each instruction runs in the
                # benchmarks (benchmarks/*.bl, docs/BENCHMARKS.md): the most common first.
                if op == GET_LOCAL:
                    push(stack[base + code[ip]]); ip += 1
                elif op == POP:
                    pop()
                elif op == CONST:
                    push(constants[(code[ip] << 8) | code[ip + 1]]); ip += 2
                elif op == GET_GLOBAL:
                    name = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    try:
                        push(globals_[name])
                    except KeyError:
                        raise VMError(undefined_variable_message(name)) from None
                elif op == ADD:
                    b = pop(); a = stack[-1]
                    stack[-1] = to_text(a) + to_text(b) if isinstance(a, str) or isinstance(b, str) else a + b
                elif op == JUMP_IF_FALSE:
                    if not stack[-1]: ip += 2 + ((code[ip] << 8) | code[ip + 1])
                    else: ip += 2
                elif op == SET_LOCAL:
                    stack[base + code[ip]] = stack[-1]; ip += 1
                elif op == FOR_RANGE:
                    slot = base + code[ip]
                    i, end, step = stack[slot], stack[slot + 1], stack[slot + 2]
                    if (step > 0 and i <= end) or (step < 0 and i >= end):  # as RANGE_COND did
                        push(i); ip += 3
                    else:
                        ip += 3 + ((code[ip + 1] << 8) | code[ip + 2])
                elif op == FOR_STEP:
                    slot = base + code[ip]
                    a, b = stack[slot], stack[slot + 2]
                    # the counter plus the step, exactly as ADD computes it
                    stack[slot] = to_text(a) + to_text(b) if isinstance(a, str) or isinstance(b, str) else a + b
                    ip += 3 - ((code[ip + 1] << 8) | code[ip + 2])
                    if limits is not None: limits.tick()
                elif op == LOOP:
                    ip += 2 - ((code[ip] << 8) | code[ip + 1])
                    if limits is not None: limits.tick()

                elif op == CALL:
                    call_ip = ip - 1
                    argc = code[ip]; ip += 1
                    callee = stack[-1 - argc]
                    if callee.__class__ is not Closure:
                        if isinstance(callee, (NativeFunction, BoundMethod)):
                            args = stack[len(stack) - argc:]
                            del stack[len(stack) - argc - 1:]
                            push(callee(args))
                            continue
                        if isinstance(callee, ObjBoundMethod):
                            stack[-1 - argc] = callee.receiver
                            callee = callee.method
                        elif isinstance(callee, ObjClass):
                            stack[-1 - argc] = ObjInstance(callee)
                            init = callee.methods.get('init')
                            if init is None:
                                if argc:
                                    raise VMError(f"Expected 0 arguments but got {argc}.")
                                continue
                            callee = init
                        else:
                            name = frame.function.chunk.call_names.get(call_ip, 'expression')
                            raise VMError(not_callable_message(name, callee))
                    function = callee.function
                    if argc != function.arity:
                        raise VMError(f"Expected {function.arity} arguments but got {argc}.")
                    if len(frames) >= MAX_FRAMES:
                        raise VMError(RECURSION_MESSAGE)
                    if limits is not None: limits.tick()
                    frame.ip = ip
                    frame = CallFrame(callee, len(stack) - argc - 1)
                    frames.append(frame)
                    ip = 0
                    chunk = function.chunk
                    code, constants, base, upvalues = chunk.code, chunk.constants, frame.base, callee.upvalues
                    globals_, consts_ = callee.globals, callee.consts
                elif op == RETURN:
                    result = pop()
                    frames.pop()
                    if open_upvalues:
                        self._close_upvalues(frame.base)
                    del stack[frame.base:]
                    # Drop try handlers that belonged to the frame we just left.
                    while handlers and handlers[-1].frame_count > len(frames):
                        handlers.pop()
                    if len(frames) == stop_depth:
                        return result
                    push(result)
                    frame = frames[-1]
                    chunk = frame.function.chunk
                    code, constants, base, ip = chunk.code, chunk.constants, frame.base, frame.ip
                    upvalues = frame.closure.upvalues
                    globals_, consts_ = frame.closure.globals, frame.closure.consts

                elif op == GET_INDEX:
                    # Inline fast paths for the common cases; keep them in step with _get_member
                    # (tests/member_rules.bl and member_rules_classes.bl). Anything else (and every error)
                    # goes through _get_member, which has the full rules and messages.
                    key = pop(); obj = stack[-1]
                    cls = obj.__class__
                    if cls is list and key.__class__ is int and 0 <= key < len(obj):
                        stack[-1] = obj[key]
                    elif cls is dict and key.__class__ is str:
                        stack[-1] = obj.get(key)
                    elif cls is Module and key.__class__ is str and key in obj:  # math.sin, ...
                        stack[-1] = obj[key]
                    elif (cls is ObjInstance and key.__class__ is str and key in obj.fields
                          and (key[:1] != '_' or frame.function.in_class)):
                        stack[-1] = obj.fields[key]
                    else:
                        stack[-1] = get_member(obj, key, frame.function.in_class)
                elif op == MUL:
                    b = pop(); stack[-1] = stack[-1] * b
                elif op == SUB:
                    b = pop(); stack[-1] = stack[-1] - b
                elif op == LT:
                    b = pop(); stack[-1] = stack[-1] < b
                elif op == GT:
                    b = pop(); stack[-1] = stack[-1] > b
                elif op == EQ:
                    b = pop(); stack[-1] = stack[-1] == b
                elif op == LTE:
                    b = pop(); stack[-1] = stack[-1] <= b
                elif op == GTE:
                    b = pop(); stack[-1] = stack[-1] >= b
                elif op == NE:
                    b = pop(); stack[-1] = stack[-1] != b
                elif op == MOD:
                    b = pop(); stack[-1] = stack[-1] % b
                elif op == DIV:
                    b = pop()
                    if b.__class__ in (int, float, bool) and b == 0: raise VMError("Division by zero.")
                    stack[-1] = stack[-1] / b
                elif op == SET_GLOBAL:
                    name = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    if name not in globals_:
                        raise VMError(undeclared_assignment_message(name))
                    if name in consts_:
                        raise VMError(f"Cannot assign to constant '{name}'.")
                    globals_[name] = stack[-1]
                elif op == SET_INDEX:
                    # Inline fast paths as in GET_INDEX; keep them in step with _set_member.
                    value = pop(); key = pop(); obj = stack[-1]
                    cls = obj.__class__
                    if cls is list and key.__class__ is int and 0 <= key < len(obj):
                        obj[key] = value
                    elif cls is dict and key.__class__ is str:
                        obj[key] = value
                    elif cls is ObjInstance and key.__class__ is str and key[:1] != '_':
                        obj.fields[key] = value
                    else:
                        set_member(obj, key, value, frame.function.in_class)
                    stack[-1] = value
                elif op == JUMP:
                    ip += 2 + ((code[ip] << 8) | code[ip + 1])
                elif op == GET_UPVALUE:
                    up = upvalues[code[ip]]; ip += 1
                    push(up.stack[up.slot] if up.is_open else up.value)
                elif op == SET_UPVALUE:
                    up = upvalues[code[ip]]; ip += 1
                    if up.is_open: up.stack[up.slot] = stack[-1]
                    else: up.value = stack[-1]
                elif op == FOR_ITER:
                    offset = (code[ip] << 8) | code[ip + 1]; ip += 2
                    try:
                        push(next(stack[-1]))
                    except StopIteration:
                        ip += offset
                elif op == NOT:
                    stack[-1] = not stack[-1]  # same truth rule as JUMP_IF_FALSE
                elif op == NEGATE:
                    stack[-1] = -stack[-1]
                elif op == AND:
                    b = pop(); stack[-1] = bool(stack[-1] and b)
                elif op == OR:
                    b = pop(); stack[-1] = bool(stack[-1] or b)
                elif op == COALESCE:
                    b = pop()
                    if stack[-1] is None: stack[-1] = b
                elif op == POW:
                    b = pop(); stack[-1] = stack[-1] ** b
                elif op == NULL: push(None)
                elif op == TRUE: push(True)
                elif op == FALSE: push(False)

                elif op == BUILD_LIST:
                    count = (code[ip] << 8) | code[ip + 1]; ip += 2
                    items = stack[len(stack) - count:]
                    del stack[len(stack) - count:]
                    push(items)
                elif op == BUILD_MAP:
                    count = (code[ip] << 8) | code[ip + 1]; ip += 2
                    items = stack[len(stack) - 2 * count:]
                    del stack[len(stack) - 2 * count:]
                    push({items[i]: items[i + 1] for i in range(0, len(items), 2)})
                elif op == DUP2:
                    stack.extend(stack[-2:])
                elif op == DEFINE_GLOBAL or op == DEFINE_CONST:
                    name = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    globals_[name] = pop()
                    if op == DEFINE_CONST: consts_.add(name)
                    else: consts_.discard(name)
                elif op == CLOSURE:
                    function = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    captured = []
                    for _ in range(function.upvalue_count):
                        is_local, index = code[ip], code[ip + 1]; ip += 2
                        captured.append(self._capture_upvalue(base + index) if is_local else upvalues[index])
                    push(Closure(function, captured, globals_, consts_))
                elif op == GET_DYNAMIC:
                    dyn = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    name = dyn.name
                    for cand in dyn.candidates:
                        value = self._load(cand.is_local, cand.index, base, upvalues)
                        if value is UNSET: continue
                        if cand.is_namespace:
                            if name not in value[0]: continue
                            value = value[0][name]
                        push(value)
                        break
                    else:  # no enclosing declaration has run yet: the global
                        if name not in globals_:
                            raise VMError(undefined_variable_message(name))
                        push(globals_[name])
                elif op == SET_DYNAMIC:
                    dyn = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    name = dyn.name
                    for cand in dyn.candidates:
                        current = self._load(cand.is_local, cand.index, base, upvalues)
                        if current is UNSET: continue
                        if cand.is_namespace:
                            values, consts = current
                            if name not in values: continue
                            if name in consts: raise VMError(f"Cannot assign to constant '{name}'.")
                            values[name] = stack[-1]
                            break
                        const = cand.const
                        if const is None:
                            flags = self._load(cand.const_at[0], cand.const_at[1], base, upvalues)
                            const = flags is not UNSET and name in flags
                        if const: raise VMError(f"Cannot assign to constant '{name}'.")
                        self._store(cand.is_local, cand.index, base, upvalues, stack[-1])
                        break
                    else:
                        if name not in globals_:
                            raise VMError(undeclared_assignment_message(name))
                        if name in consts_:
                            raise VMError(f"Cannot assign to constant '{name}'.")
                        globals_[name] = stack[-1]
                elif op == CLOSE_UPVALUE:
                    self._close_upvalues(len(stack) - 1)
                    pop()
                elif op == CLOSE_FROM:
                    slot = code[ip]; ip += 1
                    if open_upvalues: self._close_upvalues(base + slot)
                elif op == RANGE_COND:
                    # Reserved: the compiler no longer emits RANGE_COND (FOR_RANGE replaced it). The branch
                    # stays so the opcode number is never reused and older bytecode would still run.
                    step = pop(); end = pop(); i = stack[-1]
                    stack[-1] = (step > 0 and i <= end) or (step < 0 and i >= end)
                elif op == GET_ITER:
                    obj = stack[-1]
                    if isinstance(obj, list): stack[-1] = iter(obj)
                    elif isinstance(obj, dict): stack[-1] = iter(list(obj))  # keys at the start; the body may add more
                    elif isinstance(obj, ObjInstance): stack[-1] = self._iter_instance(obj)
                    else: raise VMError("ForEach only works on arrays and objects.")

                elif op == PRINT_N:
                    count = code[ip]; ip += 1
                    values = stack[len(stack) - count:]
                    del stack[len(stack) - count:]
                    print(*[to_text(v) for v in values])
                elif op == SETUP_TRY:
                    offset = (code[ip] << 8) | code[ip + 1]; ip += 2
                    handlers.append(TryHandler(len(frames), len(stack), ip + offset))
                elif op == POP_TRY:
                    handlers.pop()
                elif op == THROW:
                    raise VMThrown(pop())
                elif op == RAISE:
                    raise VMError(str(pop()))
                elif op == CLASS:
                    push(ObjClass(constants[(code[ip] << 8) | code[ip + 1]], self)); ip += 2
                elif op == INHERIT:
                    klass = pop(); superclass = stack[-1]
                    if not isinstance(superclass, ObjClass):
                        raise VMError(f"Class '{klass.name}' can only inherit from a class.")
                    klass.methods.update(superclass.methods)
                    klass.statics.update(superclass.statics)
                    klass.superclass = superclass
                elif op == METHOD:
                    name = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    method = pop()
                    if method.function.is_static: stack[-1].statics[name] = method
                    else: stack[-1].methods[name] = method
                elif op == GET_SUPER:
                    name = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    superclass = pop(); instance = pop()
                    method = superclass.methods.get(name)
                    if method is None:
                        raise VMError(f"Superclass '{superclass.name}' has no method '{name}'.")
                    push(ObjBoundMethod(instance, method))
                elif op == ASK:
                    kind = code[ip]; ip += 1
                    push(self._ask(pop(), kind))
                elif op == IMPORT:
                    filename = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    self._import(filename, globals_, consts_)
                elif op == IMPORT_SCOPED:
                    scoped = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    module_globals, module_consts = self._file_exports(scoped.filename)
                    # Copies, as in the AST interpreter.
                    values = {name: value for name, value in module_globals.items() if not is_untouched_builtin(name, value)}
                    consts = {name for name in module_consts if name in values}
                    stack[base + scoped.slot] = (values, consts)
                    for name, slot, flags_slot in scoped.replaced:
                        if name in values:
                            stack[base + slot] = values[name]
                            if flags_slot >= 0: self._set_const_flag(base + flags_slot, name, name in consts)
                elif op == SET_CONST_FLAG:
                    slot, name, flag = code[ip], constants[(code[ip + 1] << 8) | code[ip + 2]], code[ip + 3]; ip += 4
                    self._set_const_flag(base + slot, name, flag)
                elif op == IMPORT_VALUE:
                    filename = constants[(code[ip] << 8) | code[ip + 1]]; ip += 2
                    if stdlib.is_module(filename):
                        push(self._module(filename))
                    else:  # a bare name that is no module: as at the top level (usually "Module not found")
                        self._import(filename, globals_, consts_)
                        push(None)
                elif op == HALT:
                    return
                else:
                    raise VMError(f"Unknown opcode {op}")
        except BranError:
            frame.ip = ip  # lets _run_frames report the line of the error
            raise
        except PYTHON_RUNTIME_ERRORS as e:
            frame.ip = ip
            raise VMError(from_python_error(e)) from None
        except RecursionError:  # Python's limit, deep inside calls made from Python: same error as MAX_FRAMES
            frame.ip = ip
            raise VMError(RECURSION_MESSAGE) from None

    # ---- helpers -----------------------------------------------------
    def _load(self, is_local, index, base, upvalues):
        if is_local: return self.stack[base + index]
        up = upvalues[index]
        return up.stack[up.slot] if up.is_open else up.value  # maybe another VM's stack (on_this_thread)

    def _set_const_flag(self, slot, name, is_const):
        flags = self.stack[slot]
        if flags is UNSET: flags = self.stack[slot] = set()  # a new set each time the block starts
        if is_const: flags.add(name)
        else: flags.discard(name)

    def _store(self, is_local, index, base, upvalues, value):
        if is_local:
            self.stack[base + index] = value
            return
        up = upvalues[index]
        if up.is_open: up.stack[up.slot] = value
        else: up.value = value

    def _capture_upvalue(self, slot):
        up = self.open_upvalues.get(slot)
        if up is None:
            up = self.open_upvalues[slot] = Upvalue(self.stack, slot)
        return up

    def _close_upvalues(self, from_slot):
        """Move captured values at stack slots >= from_slot into their upvalues."""
        for slot in [s for s in self.open_upvalues if s >= from_slot]:
            up = self.open_upvalues.pop(slot)
            up.value, up.is_open = self.stack[slot], False

    @staticmethod
    def _get_member(obj, key, in_class):
        # GET_INDEX in _execute has inline fast paths for the common cases; keep them in step.
        if isinstance(obj, ObjInstance):
            if not isinstance(key, str): raise VMError("Property name must be a string.")
            if not in_class and _is_private(key):
                raise VMError(f"Cannot access private property '{key}' outside of a class.")
            if key in obj.fields: return obj.fields[key]
            method = obj.klass.methods.get(key)
            if method is not None: return ObjBoundMethod(obj, method)
            if key in obj.klass.statics:
                raise VMError(f"'{key}' is a static method of class '{obj.klass.name}'; "
                              f"call it on the class: {obj.klass.name}.{key}(...)")
            raise VMError(f"'{obj.klass.name}' instance has no property '{key}'.")
        if isinstance(obj, list):
            if not isinstance(key, int): raise VMError("Array index must be an integer.")
            if not (0 <= key < len(obj)): raise VMError(f"Array index out of bounds: {to_text(key)}")
            return obj[key]
        if isinstance(obj, dict):
            if not isinstance(key, str): raise VMError("Object key must be a string.")
            if isinstance(obj, stdlib.Module) and key not in obj:
                raise VMError(obj.missing_member_message(key))
            return obj.get(key)
        if isinstance(obj, str):
            if not isinstance(key, str): raise VMError(string_index_message(key))
            return BoundMethod(obj, key)
        if isinstance(obj, ObjClass):
            if key in obj.statics:
                if not in_class and _is_private(key):
                    raise VMError(f"Cannot access private static method '{key}' outside of a class.")
                return obj.statics[key]
            raise VMError(f"Use 'new {obj.name}(...)' to create an instance before accessing '{key}'.")
        raise VMError(MEMBER_ACCESS_MESSAGE)

    @staticmethod
    def _set_member(obj, key, value, in_class):
        # SET_INDEX in _execute has inline fast paths for the common cases; keep them in step.
        if isinstance(obj, ObjInstance):
            if not isinstance(key, str): raise VMError("Property name must be a string.")
            if not in_class and _is_private(key):
                raise VMError(f"Cannot access private property '{key}' outside of a class.")
            obj.fields[key] = value
        elif isinstance(obj, dict):
            if not isinstance(key, str): raise VMError("Object key must be a string.")
            obj[key] = value
        elif isinstance(obj, list):
            if not isinstance(key, int): raise VMError("Array index must be an integer.")
            if not (0 <= key < len(obj)): raise VMError(f"Array index out of bounds: {to_text(key)}")
            obj[key] = value
        else:
            raise VMError(MEMBER_ASSIGN_MESSAGE)

    def _iter_instance(self, obj):
        """Iterator for `for item in instance`, from the class's __iter__ method."""
        method = obj.klass.methods.get('__iter__')
        if method is None:
            raise VMError(f"Cannot loop over a '{obj.klass.name}' instance: its class has no __iter__ method.")
        items = self.call_method(obj, method, [])
        if isinstance(items, list): return iter(items)
        if isinstance(items, dict): return iter(list(items))
        raise VMError(f"__iter__ of class '{obj.klass.name}' must return an array or object, "
                      f"but returned {type_name(items)}.")

    def _ask(self, prompt, kind):
        text = self.input.read(to_text(prompt) if prompt is not None else "")
        try:
            if kind == 1: return int(text)
            if kind == 2: return float(text)
            return text
        except ValueError:
            type_name = {1: 'int', 2: 'float'}.get(kind, 'string')
            raise VMError(f"Invalid {type_name} input: '{text}'")

    def _module(self, filename):
        members = stdlib.load_module(filename, VMError, self.call_from_module, _is_callable)
        return stdlib.Module(filename, {
            key: NativeFunction(f"{filename}.{key}", value) if callable(value) else value
            for key, value in members.items()})

    def _import(self, filename, globals_, consts_):
        """`import` at the top level of the program or imported file whose globals these are."""
        if stdlib.is_module(filename):  # import "math" or an extension: one global object named math
            globals_[filename] = self._module(filename)
            consts_.add(filename)
            return
        # Copies, as in the AST interpreter: the file's own functions keep using the file's globals.
        module_globals, module_consts = self._file_exports(filename)
        for name, value in module_globals.items():
            if is_untouched_builtin(name, value): continue
            globals_[name] = value
            if name in module_consts: consts_.add(name)
            else: consts_.discard(name)

    def _file_exports(self, filename):
        """(globals, names of constant globals) of a .bl file, run once per importing VM."""
        exports = self.module_cache.get(filename)
        if exports is None:
            from .lexer import Lexer
            from .parser_ast import Parser
            source = stdlib.read_import_file(filename, VMError)  # also $BRANLANG_HOME/libs
            try:
                script = Compiler().compile(Parser(Lexer(source).get_tokens(), file=filename).parse())
                # Its own cache, as in the AST interpreter: a file that two files import runs once for each.
                module_vm = VM(script, input_state=self.input)
                module_vm.limits = self.limits  # (a thread that an extension started has none of its own)
                module_vm.run()
            except BranError as e:
                raise note_location(e, file=filename)
            exports = (module_vm.globals, module_vm.const_globals)
            self.module_cache[filename] = exports
        return exports
