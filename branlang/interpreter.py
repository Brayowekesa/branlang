# interpreter.py
from .lexer import Lexer, TokenType
from .parser_ast import Parser, VarAccess, MemberAccess
from .common import InterpreterError, BranError, InterpreterThrown, PYTHON_RUNTIME_ERRORS, from_python_error, note_location
from .common import undefined_variable_message, undeclared_assignment_message, to_text, MAX_FRAMES, RECURSION_MESSAGE
from .common import allow_deep_recursion
from .natives import make_builtins, not_callable_message, string_index_message, MEMBER_ACCESS_MESSAGE, MEMBER_ASSIGN_MESSAGE
from .parser_ast import callee_label
from . import stdlib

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
        raise InterpreterError(undefined_variable_message(name))

class Callable:
    def __call__(self, interpreter, arguments): raise NotImplementedError
class BranFunction(Callable):
    def __init__(self, declaration, closure): self.declaration, self.closure = declaration, closure
    def __call__(self, interpreter, arguments):
        env = Environment(enclosing=self.closure)
        if len(self.declaration.params) != len(arguments): raise InterpreterError(f"Expected {len(self.declaration.params)} arguments but got {len(arguments)}.")
        # The VM's frame limit, counted the same way (the main program is the first frame).
        if interpreter._calls[0] + 1 >= MAX_FRAMES: raise InterpreterError(RECURSION_MESSAGE)
        for param, arg_val in zip(self.declaration.params, arguments):
            env.define(param.name, arg_val)
        if interpreter._limits is not None: interpreter._limits.tick()  # safe mode: time limit
        interpreter._depth += 1; interpreter._calls[0] += 1
        try:
            interpreter.execute_block(self.declaration.body, env)
        except ReturnValue as ret: return ret.value
        except RecursionError:  # same error as the VM's frame limit, so try/catch can handle it
            raise InterpreterError(RECURSION_MESSAGE) from None
        finally:
            interpreter._depth -= 1; interpreter._calls[0] -= 1
        return None
    def __repr__(self): return f"<fn {self.declaration.name_node.name}>"
class BuiltInFunction(Callable):
    def __init__(self, name, function): self.name, self.function = name, function
    def __call__(self, interpreter, arguments): return self.function(arguments)
    def __repr__(self): return f"<builtin fn {self.name}>"
class BoundMethod(Callable):
    def __init__(self, obj, method_name):
        self.obj, self.method_name = obj, method_name
    def __call__(self, interpreter, arguments):
        # This is where we'll dispatch to the actual string methods
        return interpreter._call_string_method(self.obj, self.method_name, arguments)
    def __repr__(self): return f"<builtin fn {self.method_name}>"  # as in the VM

class Interpreter:
    def __init__(self, stdin_text=None):
        self.globals = Environment()
        self._module_cache = {}
        self._interactive_mode = stdin_text is None
        self._stdin_lines = stdin_text.splitlines() if stdin_text is not None else []
        self._stdin_index = 0
        self._limits = stdlib.run_ticker()  # safe-mode time limit and/or live-run Stop, else None
        self._depth = 0  # BranLang function calls running now on this interpreter (for `return`)
        self._calls = [0]  # the same, shared with the interpreters of imported files (for MAX_FRAMES)
        self._define_builtins()
    def _define_builtins(self):
        call = lambda fn, args: fn.__call__(self, args)  # hook for map/filter/reduce and stdlib modules
        is_callable = lambda value: isinstance(value, Callable)
        self._hooks = (call, is_callable)
        for name, fn in make_builtins(InterpreterError, call, is_callable).items():
            self.globals.define(name, BuiltInFunction(name, fn), is_constant=True)
    def interpret(self, tree):
        allow_deep_recursion()  # so MAX_FRAMES, not Python's limit, stops deep recursion
        try: return self.execute_block(tree, self.globals)
        except ReturnValue: raise InterpreterError("Return statement used outside of a function.")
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
        if type(node).__name__ in ('ClassDef', 'SelfNode', 'SuperAccess'):
            raise InterpreterError("Classes are only supported by the VM engine (run without --ast).")
        raise InterpreterError(f'No visit_{type(node).__name__} method')
    def visit_Block(self, node): return self.execute_block(node, Environment(enclosing=self.globals))
    def visit_BinOp(self, node):
        return self._binary(node.op.type, self.visit(node.left), self.visit(node.right))
    def _binary(self, op, left, right):
        if op == TokenType.PLUS:
            if isinstance(left, str) or isinstance(right, str): return to_text(left) + to_text(right)
            if isinstance(left, list) and isinstance(right, list): return left + right
            return left + right
        if op == TokenType.MINUS: return left - right
        if op == TokenType.MUL: return left * right
        if op == TokenType.DIV:
            if right == 0: raise InterpreterError("Division by zero.")
            return left / right
        if op == TokenType.MOD: return left % right
        if op == TokenType.POW: return left ** right
        if op == TokenType.EQ: return left == right
        if op == TokenType.NE: return left != right
        if op == TokenType.LT: return left < right
        if op == TokenType.GT: return left > right
        if op == TokenType.LTE: return left <= right
        if op == TokenType.GTE: return left >= right
        if op == TokenType.AND: return bool(left and right)
        if op == TokenType.OR: return bool(left or right)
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
        return self._get_member(self.visit(node.callee), self.visit(node.member))
    def _get_member(self, callee, key):
        if isinstance(callee, list):
            if not isinstance(key, int): raise InterpreterError("Array index must be an integer.")
            if not (0 <= key < len(callee)): raise InterpreterError(f"Array index out of bounds: {key}")
            return callee[key]
        if isinstance(callee, dict):
            if not isinstance(key, str): raise InterpreterError("Object key must be a string.")
            if isinstance(callee, stdlib.Module) and key not in callee:
                raise InterpreterError(callee.missing_member_message(key))
            return callee.get(key)
        if isinstance(callee, str):
            if not isinstance(key, str): raise InterpreterError(string_index_message(key))
            return BoundMethod(callee, key)
        raise InterpreterError(MEMBER_ACCESS_MESSAGE)
    def visit_MemberAssign(self, node):
        callee = self.visit(node.callee); key = self.visit(node.member)
        return self._set_member(callee, key, self.visit(node.value))
    def visit_MemberCompoundAssign(self, node):
        callee = self.visit(node.callee); key = self.visit(node.member)
        current = self._get_member(callee, key)
        return self._set_member(callee, key, self._binary(node.op.type, current, self.visit(node.value)))
    def _set_member(self, callee, key, value):
        if isinstance(callee, dict):
            if not isinstance(key, str): raise InterpreterError("Object key must be a string.")
            callee[key] = value; return value
        if isinstance(callee, list):
            if not isinstance(key, int): raise InterpreterError("Array index must be an integer.")
            if not (0 <= key < len(callee)): raise InterpreterError(f"Array index out of bounds: {key}")
            callee[key] = value; return value
        raise InterpreterError(MEMBER_ASSIGN_MESSAGE)
    def visit_ForEach(self, node):
        iterable = self.visit(node.iterable)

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
            raise InterpreterError("ForEach only works on arrays and objects.")

    def visit_Show(self, node): print(*[to_text(self.visit(expr)) for expr in node.expressions])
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
            except ContinueException: i += step; continue
            except BreakException: break
            i += step
    def visit_Lambda(self, node): return BranFunction(node, self.globals)  # fn(params) => expr
    def visit_FnDef(self, node):
        function = BranFunction(node, self.globals); self.globals.define(node.name_node.name, function)
    def _call_string_method(self, string_obj, method_name, args):
        if method_name == "upper": return string_obj.upper()
        if method_name == "lower": return string_obj.lower()
        if method_name == "trim": return string_obj.strip()
        if method_name == "contains":
            if not args: raise InterpreterError("contains() requires one argument.")
            return args[0] in string_obj
        if method_name == "split": return string_obj.split(args[0] if args else " ")
        if method_name == "replace":
            if len(args) != 2: raise InterpreterError("replace() requires two arguments.")
            return string_obj.replace(args[0], args[1])
        raise InterpreterError(f"String has no method named '{method_name}'.")
    def visit_FnCall(self, node):
        callee = self.visit(node.callee); arguments = [self.visit(arg) for arg in node.args]
        # .__call__(...) rather than callee(...): a plain Python method call doesn't use C stack
        # on Python 3.11+, so deep BranLang recursion can't overflow it.
        if isinstance(callee, Callable): return callee.__call__(self, arguments)
        raise InterpreterError(not_callable_message(callee_label(node.callee), callee))
    def visit_TryCatch(self, node):
        try:
            return self.visit(node.try_block)
        except InterpreterError as e:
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
            path = stdlib.import_file_path(filename, InterpreterError)  # also $BRANLANG_HOME/libs
            try:
                with open(path, 'r', encoding='utf-8') as f: code = f.read()
            except FileNotFoundError: raise InterpreterError(f"Module not found: '{filename}'")
            
            module_interpreter = Interpreter()
            module_interpreter._calls = self._calls  # calls through the module (e.g. its map) count too
            # Use the same stdin context for the module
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
            self.globals.define(name, value, is_constant=is_const)
    def visit_Return(self, node):
        # Checked before the value, as the VM does, so the error has the line of the return.
        if self._depth == 0: raise InterpreterError("Return statement used outside of a function.")
        raise ReturnValue(self.visit(node.expr))
    def visit_Ask(self, node):
        prompt_text = self.visit(node.prompt) if node.prompt else ""

        if self._interactive_mode:
            user_input = input(prompt_text)
        else:
            if self._stdin_index >= len(self._stdin_lines):
                raise InterpreterError("No more input available.")
            user_input = self._stdin_lines[self._stdin_index]
            self._stdin_index += 1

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
