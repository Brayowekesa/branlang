# interpreter.py
import copy
import threading
from .lexer import Lexer, TokenType
from .parser_ast import Parser, VarAccess, MemberAccess
from .common import InterpreterError, BranError, InterpreterThrown, PYTHON_RUNTIME_ERRORS, from_python_error, note_location
from .common import undefined_variable_message, undeclared_assignment_message, to_text, MAX_FRAMES, RECURSION_MESSAGE
from .common import allow_deep_recursion, argument_count_message, LimitError, FORMATTING_MESSAGE
from .natives import make_builtins, call_string_method, is_untouched_builtin, not_callable_message, not_iterable_message, array_index, string_index_message, member_access_message, member_assign_message
from .parser_ast import callee_label
from . import objects, stdlib
from .objects import ObjClass, ObjInstance
from .stdlib._complex import Complex

class ReturnValue(Exception):
    def __init__(self, value): self.value = value
class BreakException(Exception): pass
class ContinueException(Exception): pass
class Environment:
    def __init__(self, enclosing=None):
        self.values, self.enclosing = {}, enclosing
    def define(self, name, value, is_constant=False):
        self.values[name] = (value, is_constant)
    def assign(self, name, value):
        if name in self.values:
            _, is_constant = self.values[name]
            if is_constant: raise InterpreterError(f"Cannot assign to constant '{name}'.")
            self.values[name] = (value, False); return
        if self.enclosing is not None: self.enclosing.assign(name, value); return
        raise InterpreterError(undeclared_assignment_message(name))
    def get(self, name):
        if name in self.values:
            val, _ = self.values[name]; return val
        if self.enclosing is not None: return self.enclosing.get(name)
        raise InterpreterError(undefined_variable_message(name, self.values))

class Callable:
    def __call__(self, interpreter, arguments): raise NotImplementedError
class BranFunction(Callable):
    def __init__(self, declaration, closure, is_init=False):
        self.declaration, self.closure, self.is_init = declaration, closure, is_init
    def __call__(self, interpreter, arguments, receiver=None):
        """receiver: the instance, for a method (but not a static one)."""
        env = Environment(enclosing=self.closure)
        if len(self.declaration.params) != len(arguments): raise InterpreterError(argument_count_message(len(self.declaration.params), len(arguments)))
        # The VM's frame limit, counted the same way (the main program is the first frame).
        if interpreter._calls[0] + 1 >= MAX_FRAMES: raise InterpreterError(RECURSION_MESSAGE)
        for param, arg_val in zip(self.declaration.params, arguments):
            env.define(param.name, arg_val)
        if receiver is not None: env.define('self', receiver)
        if interpreter._limits is not None: interpreter._limits.tick()  # safe mode: time limit
        interpreter._depth += 1; interpreter._calls[0] += 1
        try:
            interpreter.execute_block(self.declaration.body, env)
        except ReturnValue as ret: return ret.value
        except RecursionError:  # same error as the VM's frame limit, so try/catch can handle it
            raise InterpreterError(RECURSION_MESSAGE) from None
        finally:
            interpreter._depth -= 1; interpreter._calls[0] -= 1
        return receiver if self.is_init else None  # a constructor returns the instance
    def __repr__(self): return f"<fn {self.declaration.name_node.name}>"
class BuiltInFunction(Callable):
    def __init__(self, name, function, builtin_name=None):
        self.name, self.function, self.builtin_name = name, function, builtin_name
    def __call__(self, interpreter, arguments): return self.function(arguments)
    def __repr__(self): return f"<builtin fn {self.name}>"
class BoundMethod(Callable):
    def __init__(self, obj, method_name):
        self.obj, self.method_name = obj, method_name
    def __call__(self, interpreter, arguments):
        # This is where we'll dispatch to the actual string methods
        return interpreter._call_string_method(self.obj, self.method_name, arguments)
    def __repr__(self): return f"<builtin fn {self.method_name}>"  # as in the VM

class InstanceMethod(Callable):
    """A method looked up on an instance (or with super), remembering the instance."""
    def __init__(self, receiver, method): self.receiver, self.method = receiver, method
    def __call__(self, interpreter, arguments): return self.method.__call__(interpreter, arguments, self.receiver)
    def __repr__(self): return repr(self.method)

def call_value(interpreter, callee, arguments):
    """Call a function, a method or a class, which makes an instance."""
    # .__call__(...) rather than callee(...): a plain Python method call doesn't use C stack
    # on Python 3.11+, so deep BranLang recursion can't overflow it.
    if not isinstance(callee, ObjClass): return callee.__call__(interpreter, arguments)
    instance = ObjInstance(callee)
    init = callee.methods.get('init')
    if init is not None: return init.__call__(interpreter, arguments, instance)
    if arguments: raise InterpreterError(objects.no_constructor_message(callee, len(arguments)))
    return instance

class _ThreadState(threading.local):
    """What a program's interpreters are doing in the current thread (see Interpreter._call_hook)."""
    running = None      # the interpreter of the program or imported file being run in this thread
    interpreter = None  # the interpreter made for this thread, if an extension started it

_threads_lock = threading.Lock()  # for Interpreter._thread_calls

class Interpreter:
    Error = InterpreterError  # for the classes it makes (objects.py)
    def __init__(self, stdin_text=None):
        self.globals = Environment()
        self._module_cache = {}
        self._interactive_mode = stdin_text is None
        self._stdin_lines = stdin_text.splitlines() if stdin_text is not None else []
        self._stdin_index = [0]  # shared with the interpreters of imported files
        self._safe_limits = stdlib.limits()  # for _call_hook
        self._limits = stdlib.run_ticker()  # safe-mode time limit and/or live-run Stop, else None
        self._depth = 0  # BranLang function calls running now on this interpreter (for `return`)
        self._calls = [0]  # the same, shared with the interpreters of imported files (for MAX_FRAMES)
        self._imports = 0  # files being imported around this one (files that import each other never end)
        self._thread = _ThreadState()
        self._thread_calls = [0]  # calls running now in threads that extensions started
        self._define_builtins()
    def _define_builtins(self):
        call = self._call_hook  # for map/filter/reduce and stdlib modules
        is_callable = lambda value: isinstance(value, (Callable, ObjClass))
        self._hooks = (call, is_callable)
        for name, fn in make_builtins(InterpreterError, call, is_callable).items():
            self.globals.define(name, BuiltInFunction(name, fn, builtin_name=name), is_constant=True)
    def _call_hook(self, fn, args):
        """Call a BranLang function from Python code (map, ctx.call of an extension, ...). As on the VM, the
        interpreter that is running calls it: the map of an imported file may be used by the program later on,
        and a function of the program must still find the files that the program has imported. In a thread that an
        extension started itself, the call gets an interpreter of its own: this one may be running in the
        program's thread, and an interpreter runs one thing at a time (self.globals follows it)."""
        state = self._thread
        if state.interpreter is not None: return call_value(state.interpreter, fn, args)
        if state.running is not None: return call_value(state.running, fn, args)
        interpreter = copy.copy(self)  # shares the program's variables, input, imported files and limits
        interpreter._depth, interpreter._calls = 0, [0]
        with _threads_lock:
            if self._thread_calls[0] >= MAX_FRAMES:  # functions and threads that call each other without end
                raise InterpreterError(RECURSION_MESSAGE)
            self._thread_calls[0] += 1
        state.interpreter = interpreter
        try:
            with stdlib.in_safe_mode_of(self._safe_limits): return call_value(interpreter, fn, args)
        finally:
            state.interpreter = None
            with _threads_lock: self._thread_calls[0] -= 1
    def call_method_of(self, instance, method, args):
        """An instance's __add__, __str__, ... for objects.py."""
        state = self._thread
        if state.interpreter is None and state.running is not None:  # the usual case, with few Python calls: see MAX_FRAMES
            return method.__call__(state.running, args, instance)
        return self._call_hook(InstanceMethod(instance, method), args)
    def interpret(self, tree):
        allow_deep_recursion()  # so MAX_FRAMES, not Python's limit, stops deep recursion
        outer, self._thread.running = self._thread.running, self
        try: return self.execute_block(tree, self.globals)
        except ReturnValue: raise InterpreterError("Return statement used outside of a function.")
        finally: self._thread.running = outer
    def execute_block(self, block_node, environment):
        previous_env = self.globals; self.globals = environment; last_value = None
        try:
            for statement in block_node.statements:
                try:
                    last_value = self.visit(statement)
                except BranError as e:
                    raise note_location(e, getattr(statement, 'line', None), getattr(statement, 'file', None))
                except PYTHON_RUNTIME_ERRORS as e:
                    raise note_location(InterpreterError(from_python_error(e)), getattr(statement, 'line', None),
                                        getattr(statement, 'file', None)) from None
                except RecursionError:  # e.g. showing a too deeply nested array: catchable, as on the VM
                    raise note_location(InterpreterError(RECURSION_MESSAGE), getattr(statement, 'line', None),
                                        getattr(statement, 'file', None)) from None
        finally: self.globals = previous_env
        return last_value
    def visit(self, node):
        method_name = f'visit_{type(node).__name__}'; visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)
    def generic_visit(self, node):
        raise InterpreterError(f'No visit_{type(node).__name__} method')
    def visit_Block(self, node): return self.execute_block(node, Environment(enclosing=self.globals))
    def visit_BinOp(self, node):
        # && and || only work out their right side when the left side doesn't decide the answer.
        if node.op.type == TokenType.AND: return bool(self.visit(node.right)) if self.visit(node.left) else False
        if node.op.type == TokenType.OR: return True if self.visit(node.left) else bool(self.visit(node.right))
        return self._binary(node.op.type, self.visit(node.left), self.visit(node.right))
    def _binary(self, op, left, right):
        if op == TokenType.PLUS:
            if isinstance(left, str) or isinstance(right, str): return to_text(left) + to_text(right)
            if isinstance(left, list) and isinstance(right, list): return left + right
            return left + right
        if op == TokenType.MINUS: return left - right
        if op == TokenType.MUL: return left * right
        if op == TokenType.DIV:
            if right.__class__ in (int, float, bool, Complex, complex) and right == 0: raise InterpreterError("Division by zero.")
            return left / right
        if op == TokenType.MOD:
            try: return left % right
            except KeyError: raise InterpreterError(FORMATTING_MESSAGE) from None  # "%(x)s" % {"a": 1}
        if op == TokenType.POW: return left ** right
        if op == TokenType.EQ: return left == right
        if op == TokenType.NE: return left != right
        if op == TokenType.LT: return left < right
        if op == TokenType.GT: return left > right
        if op == TokenType.LTE: return left <= right
        if op == TokenType.GTE: return left >= right
        if op == TokenType.NULL_COALESCE: return left if left is not None else right
    def visit_UnaryOp(self, node):
        val = self.visit(node.expr)
        if node.op.type == TokenType.NOT: return not val  # same truth rule as `when`
        return -val if node.op.type == TokenType.MINUS else val
    def visit_Number(self, node): return node.value
    def visit_String(self, node): return node.value
    def visit_Boolean(self, node): return node.value
    def visit_NullNode(self, node): return None
    def visit_VarDecl(self, node): val = self.visit(node.expr); self.globals.define(node.name_node.name, val); return val
    def visit_ConstDecl(self, node):
        val = self.visit(node.expr)
        self.globals.define(node.name_node.name, val, is_constant=True); return val
    def visit_VarAssign(self, node): val = self.visit(node.expr); self.globals.assign(node.name_node.name, val); return val
    def visit_VarAccess(self, node): return self.globals.get(node.name)
    def visit_ArrayLiteral(self, node): return [self.visit(elem) for elem in node.elements]
    def visit_ObjectLiteral(self, node): return {key: self.visit(value_node) for key, value_node in node.pairs.items()}
    def visit_MemberAccess(self, node):
        return self._get_member(self.visit(node.callee), self.visit(node.member), node.in_class)
    def _get_member(self, callee, key, in_class):
        if isinstance(callee, (ObjInstance, ObjClass)): return objects.get_member(callee, key, in_class)
        if isinstance(callee, list):
            if not isinstance(key, int) or not (0 <= key < len(callee)): key = array_index(callee, key, InterpreterError)
            return callee[key]
        if isinstance(callee, dict):
            if not isinstance(key, str): raise InterpreterError("Object key must be a string.")
            if isinstance(callee, stdlib.Module) and key not in callee:
                raise InterpreterError(callee.missing_member_message(key))
            return callee.get(key)
        if isinstance(callee, str):
            if not isinstance(key, str): raise InterpreterError(string_index_message(key))
            return BoundMethod(callee, key)
        raise InterpreterError(member_access_message(callee))
    def visit_MemberAssign(self, node):
        callee = self.visit(node.callee); key = self.visit(node.member)
        return self._set_member(callee, key, self.visit(node.value), node.in_class)
    def visit_MemberCompoundAssign(self, node):
        callee = self.visit(node.callee); key = self.visit(node.member)
        current = self._get_member(callee, key, node.in_class)
        return self._set_member(callee, key, self._binary(node.op.type, current, self.visit(node.value)), node.in_class)
    def _set_member(self, callee, key, value, in_class):
        if isinstance(callee, ObjInstance): objects.set_property(callee, key, value, in_class); return value
        if isinstance(callee, dict):
            if not isinstance(key, str): raise InterpreterError("Object key must be a string.")
            callee[key] = value; return value
        if isinstance(callee, list):
            if not isinstance(key, int) or not (0 <= key < len(callee)): key = array_index(callee, key, InterpreterError)
            callee[key] = value; return value
        raise InterpreterError(member_assign_message(callee))
    def visit_ForEach(self, node):
        iterable = self.visit(node.iterable)
        if isinstance(iterable, ObjInstance): iterable = objects.items_of(iterable)

        if isinstance(iterable, list):
            for item in iterable:
                if self._limits is not None: self._limits.tick()
                try:
                    env = Environment(enclosing=self.globals)
                    env.define(node.var_name_node.name, item)
                    self.execute_block(node.body, env)
                except ContinueException: continue
                except BreakException: break

        elif isinstance(iterable, dict):
            # iterate over the keys the object has when the loop starts (the body may add keys)
            for key in list(iterable.keys()):
                if self._limits is not None: self._limits.tick()
                try:
                    env = Environment(enclosing=self.globals)
                    env.define(node.var_name_node.name, key)
                    self.execute_block(node.body, env)
                except ContinueException: continue
                except BreakException: break

        else:
            raise InterpreterError(not_iterable_message(iterable))

    def visit_Show(self, node):
        values = [self.visit(expr) for expr in node.expressions]  # all of them before any becomes text, as on the VM
        print(*[to_text(value) for value in values])
    def visit_When(self, node):
        if self.visit(node.condition): return self.visit(node.true_block)
        elif node.false_block: return self.visit(node.false_block)
    def visit_Loop(self, node):
        while self.visit(node.condition):
            if self._limits is not None: self._limits.tick()
            try: self.visit(node.body)
            except ContinueException: continue
            except BreakException: break
    def visit_For(self, node):
        start, end, step, var_name = self.visit(node.start), self.visit(node.end), self.visit(node.step), node.var_name_node.name
        i = start
        # Create a new environment for each iteration to ensure proper scoping
        while (step > 0 and i <= end) or (step < 0 and i >= end):
            if self._limits is not None: self._limits.tick()
            try:
                env = Environment(enclosing=self.globals)
                env.define(var_name, i)
                self.execute_block(node.body, env)
            except ContinueException: pass
            except BreakException: break
            i = self._binary(TokenType.PLUS, i, step)  # not i += step, which changes an array in place
    def visit_Lambda(self, node): return BranFunction(node, self.globals)  # fn(params) => expr
    def visit_FnDef(self, node):
        function = BranFunction(node, self.globals); self.globals.define(node.name_node.name, function)
    def visit_ClassDef(self, node):
        name = node.name_node.name
        klass = ObjClass(name, self, InstanceMethod)
        self.globals.define(name, klass)  # before the superclass is looked up, as on the VM
        closure = self.globals
        if node.superclass is not None:
            superclass = self.visit(node.superclass)
            klass.inherit(superclass)
            closure = Environment(enclosing=self.globals)
            closure.define('super', superclass)  # 'super' and 'self' are keywords, so no variable has these names
        for method in node.methods:
            method_name = method.name_node.name
            function = BranFunction(method, closure, is_init=method_name == 'init')
            (klass.statics if method.is_static else klass.methods)[method_name] = function
    def visit_SelfNode(self, node): return self.globals.get('self')
    def visit_SuperAccess(self, node):
        return self.globals.get('super').method_for_super(self.globals.get('self'), node.method)
    def _call_string_method(self, string_obj, method_name, args):
        return call_string_method(InterpreterError, string_obj, method_name, args)
    def visit_FnCall(self, node):
        callee = self.visit(node.callee); arguments = [self.visit(arg) for arg in node.args]
        if isinstance(callee, (Callable, ObjClass)): return call_value(self, callee, arguments)
        raise InterpreterError(not_callable_message(callee_label(node.callee), callee))
    def visit_TryCatch(self, node):
        try:
            return self.visit(node.try_block)
        except BranError as e:  # also a syntax error in an imported file, as on the VM
            if isinstance(e, LimitError): raise
            catch_env = Environment(enclosing=self.globals)
            # A thrown value reaches catch unchanged; built-in errors arrive as their message.
            caught = e.value if isinstance(e, InterpreterThrown) else str(e)
            catch_env.define(node.error_var_node.name, caught)
            return self.execute_block(node.catch_block, catch_env)
    def visit_Throw(self, node): raise InterpreterThrown(self.visit(node.expr))
    def visit_BreakNode(self, node): raise BreakException()
    def visit_ContinueNode(self, node): raise ContinueException()
    def visit_ImportNode(self, node):
        filename = node.filename
        if stdlib.is_module(filename):  # import "math" or an extension: one global object named math
            members = stdlib.load_module(filename, InterpreterError, *self._hooks)
            module = stdlib.Module(filename, {key: BuiltInFunction(f"{filename}.{key}", value) if callable(value) else value
                                              for key, value in members.items()})
            self.globals.define(filename, module, is_constant=True)
            return
        if filename in self._module_cache:
            env = self._module_cache[filename]
        else:
            if self._imports >= MAX_FRAMES: raise InterpreterError(RECURSION_MESSAGE)  # e.g. a file that imports itself
            code = stdlib.read_import_file(filename, InterpreterError)  # also $BRANLANG_HOME/libs
            module_interpreter = Interpreter()
            module_interpreter._imports = self._imports + 1
            module_interpreter._calls = self._calls  # calls through the module (e.g. its map) count too
            module_interpreter._thread, module_interpreter._thread_calls = self._thread, self._thread_calls
            module_interpreter._limits = self._limits  # (a thread that an extension started has none of its own)
            # Use the same stdin context for the module
            module_interpreter._interactive_mode = self._interactive_mode
            module_interpreter._stdin_lines = self._stdin_lines
            module_interpreter._stdin_index = self._stdin_index
            
            try:
                lexer = Lexer(code); tokens = lexer.get_tokens(); parser = Parser(tokens, file=filename); ast = parser.parse()
                module_interpreter.interpret(ast)
            except BranError as e:
                raise note_location(e, file=filename)
            env = module_interpreter.globals
            self._module_cache[filename] = env
        for name, (value, is_const) in env.values.items():
            if is_untouched_builtin(name, value): continue
            self.globals.define(name, value, is_constant=is_const)
    def visit_Return(self, node):
        # Checked before the value, as the VM does, so the error has the line of the return.
        if self._depth == 0: raise InterpreterError("Return statement used outside of a function.")
        raise ReturnValue(self.visit(node.expr))
    def visit_Ask(self, node):
        prompt = self.visit(node.prompt)
        prompt = "" if prompt is None else to_text(prompt)  # also when it isn't shown: a __str__ method may fail

        if self._interactive_mode:
            try: user_input = input(prompt)
            except EOFError: raise InterpreterError("No more input available.") from None
        else:
            if self._stdin_index[0] >= len(self._stdin_lines):
                raise InterpreterError("No more input available.")
            user_input = self._stdin_lines[self._stdin_index[0]]
            self._stdin_index[0] += 1

        try:
            if node.numeric_type == "int":
                return int(user_input)
            elif node.numeric_type == "float":
                return float(user_input)
            else:
                return user_input
        except Exception:
            # Instead of crashing, raise so try/catch can handle it
            raise InterpreterError(
                f"Invalid {node.numeric_type or 'string'} input: '{user_input}'"
            )
