# compiler.py - compiles the BranLang AST into bytecode for the VM
from .parser_ast import *
from .lexer import TokenType
from .common import CompileError, note_location
from .bytecode import Op, ObjFunction, ASK_KINDS, UNSET, DynamicName, Candidate, ScopedImport
from .stdlib import looks_like_module_name, is_module

BINARY_OPS = {
    TokenType.PLUS: Op.ADD, TokenType.MINUS: Op.SUB, TokenType.MUL: Op.MUL,
    TokenType.DIV: Op.DIV, TokenType.MOD: Op.MOD, TokenType.POW: Op.POW,
    TokenType.EQ: Op.EQ, TokenType.NE: Op.NE, TokenType.LT: Op.LT, TokenType.GT: Op.GT,
    TokenType.LTE: Op.LTE, TokenType.GTE: Op.GTE,
    # Like the AST interpreter, &&, || and ?? evaluate both operands.
    TokenType.AND: Op.AND, TokenType.OR: Op.OR, TokenType.NULL_COALESCE: Op.COALESCE,
}

# Nodes that leave nothing on the stack; any other statement is an expression
# whose value is popped.
STATEMENT_NODES = (VarDecl, ConstDecl, Show, When, Loop, For, ForEach, FnDef, Return,
                   BreakNode, ContinueNode, ImportNode, TryCatch, Block, ClassDef, Throw)

MAX_LOCALS = 256
MAX_U16 = 0xFFFF


class Local:
    def __init__(self, name, depth, is_const=False, declared=True):
        self.name, self.depth, self.is_const = name, depth, is_const
        self.captured = False  # set when a nested function closes over this local
        # False for a local made early (hoisted) because a nested function defined before its
        # declaration uses it; its slot holds UNSET until the declaration runs.
        self.declared = declared
        # 'ns': a hidden local for `import "file.bl"` inside a block. It holds (values, constants)
        # of the file, as the AST interpreter puts the file's names in the block (UNSET before).
        self.is_namespace = False
        # Slot of the block's hidden local holding the set of its names that are constant now, for a name
        # whose constness changes while the block runs (declared with mem and const, or replaceable by an import).
        self.const_slot = None


def is_file_import(stmt):
    return isinstance(stmt, ImportNode) and not declared_name(stmt)


def declared_name(stmt):
    """The name a statement declares in its block, or None."""
    if isinstance(stmt, (VarDecl, ConstDecl, FnDef, ClassDef)):
        return stmt.name_node.name
    if isinstance(stmt, ImportNode) and looks_like_module_name(stmt.filename) and is_module(stmt.filename):
        return stmt.filename  # inside a block, `import "math"` declares a local constant `math`
    return None


def _ast_children(node):
    for value in vars(node).values():
        if isinstance(value, AST):
            yield value
        elif isinstance(value, list):
            yield from (item for item in value if isinstance(item, AST))
        elif isinstance(value, dict):
            yield from (item for item in value.values() if isinstance(item, AST))


def names_used_in_functions(node, cache, inside=False):
    """Names read or assigned inside the functions (fn, lambdas, methods) nested in node."""
    key = (id(node), inside)
    if key in cache:
        return cache[key]
    inside = inside or isinstance(node, (FnDef, Lambda, ClassDef))
    names = {node.name} if inside and isinstance(node, VarAccess) else set()
    for child in _ast_children(node):
        names |= names_used_in_functions(child, cache, inside)
    cache[key] = names
    return names


class UpvalueRef:
    def __init__(self, index, is_local, is_const):
        # is_local: `index` is a local slot of the enclosing function;
        # otherwise it is an index into the enclosing function's own upvalues.
        self.index, self.is_local, self.is_const = index, is_local, is_const


class ClassContext:
    def __init__(self, name, has_superclass):
        self.name, self.has_superclass = name, has_superclass


class LoopContext:
    def __init__(self, locals_count, try_depth, continue_target=None):
        self.locals_count = locals_count      # locals that exist outside the loop body
        self.try_depth = try_depth            # try blocks open outside the loop
        self.continue_target = continue_target  # backward target, or None to patch forward
        self.break_jumps = []
        self.continue_jumps = []


class Compiler:
    def __init__(self, name="<script>", arity=0, enclosing=None, kind='function'):
        # kind: 'script', 'function', 'method', 'init' (a class constructor) or
        # 'static' (a static method: called on the class, has no 'self')
        self.function = ObjFunction(name, arity)
        self.function.is_static = kind == 'static'
        self.enclosing = enclosing
        self.is_script = enclosing is None
        self.kind = 'script' if self.is_script else kind
        self.scope_depth = 0 if self.is_script else 1
        # Classes being compiled, innermost last; shared by nested compilers.
        self.classes = enclosing.classes if enclosing else []
        self.function.in_class = bool(self.classes)
        # Slot 0 holds the callee; in methods it is the instance, named 'self'.
        self.locals = [Local("self" if self.kind in ('method', 'init') else "", self.scope_depth)]
        self.upvalues = []
        self.loops = []
        self.try_depth = 0
        self.name_cache = enclosing.name_cache if enclosing else {}  # for names_used_in_functions
        self.pending_const_slots = {}  # (scope depth, name) -> hidden const-flag slot (changing_consts)
        self.namespace_slots = {}  # id of an `import "file.bl"` statement in a block -> its namespace slot
        self.current_line = None  # line of the statement being compiled

    # ---- entry point -------------------------------------------------
    def compile(self, node):
        self.visit(node)
        self.emit(Op.HALT)
        self.chunk.finish()
        return self.function

    # ---- emit helpers ------------------------------------------------
    @property
    def chunk(self):
        return self.function.chunk

    def emit(self, *data):
        for byte in data:
            self.chunk.write(byte)

    def emit_u16(self, op, value):
        if value > MAX_U16:
            raise CompileError("Too many constants or items in one function.")
        self.emit(op, (value >> 8) & 0xFF, value & 0xFF)

    def emit_constant(self, value):
        self.emit_u16(Op.CONST, self.chunk.add_constant(value))

    def name_constant(self, name):
        return self.chunk.add_constant(name)

    def emit_jump(self, op):
        self.emit(op)
        return self.emit_jump_offset()

    def emit_jump_offset(self):
        """Emit a u16 forward offset to fill in later with patch_jump."""
        self.emit(0xFF, 0xFF)
        return len(self.chunk.code) - 2

    def patch_jump(self, offset):
        jump = len(self.chunk.code) - offset - 2
        if jump > MAX_U16:
            raise CompileError("Too much code to jump over.")
        self.chunk.code[offset] = (jump >> 8) & 0xFF
        self.chunk.code[offset + 1] = jump & 0xFF

    def emit_loop(self, loop_start, op=Op.LOOP, slot=None):
        """Emit a backward jump to loop_start: LOOP, or FOR_STEP with its counter slot first."""
        size = 3 if slot is None else 4  # the whole instruction, operands included
        offset = len(self.chunk.code) - loop_start + size
        if offset > MAX_U16:
            raise CompileError("Loop body too large.")
        prefix = (op,) if slot is None else (op, slot)
        self.emit(*prefix, (offset >> 8) & 0xFF, offset & 0xFF)

    def emit_raise(self, message):
        self.emit_constant(message)
        self.emit(Op.RAISE)

    # ---- scopes and locals -------------------------------------------
    def begin_scope(self):
        self.scope_depth += 1

    def end_scope(self):
        self.pending_const_slots = {key: slot for key, slot in self.pending_const_slots.items()
                                    if key[0] < self.scope_depth}
        self.scope_depth -= 1
        while self.locals and self.locals[-1].depth > self.scope_depth:
            self.emit(Op.CLOSE_UPVALUE if self.locals[-1].captured else Op.POP)
            self.locals.pop()

    def own_candidates(self, name, for_child):
        """The locals of this function where `name` may be found, innermost first: (candidates, complete).
        A file imported inside a block (a namespace local) may have the name, so the search goes on past
        it; so it does past a hoisted local, which may still be unset when a nested function runs (as in
        the AST interpreter, where it doesn't exist yet). complete: the last candidate is always set.
        Code in this function itself (for_child False) runs in the order it is written (a block that runs
        again starts with new locals), so it skips hoisted locals and namespaces not declared yet."""
        # Within one scope the block's own locals come before its imports: the import copied its values
        # into the locals it found, and a local declared after it is newer (as a parameter or loop
        # variable redeclared after it, whose slot is below the namespace). So a namespace waits until
        # the search leaves its scope.
        candidates, waiting = [], []
        for i in range(len(self.locals) - 1, -1, -1):
            local = self.locals[i]
            if waiting and local.depth < waiting[0][1]:
                candidates += [candidate for candidate, _ in waiting]
                waiting = []
            if local.is_namespace:
                if local.declared or for_child:
                    waiting.append((Candidate(True, i, True, False, None), local.depth))
                continue
            if local.name != name or not (local.declared or for_child):
                continue
            const = None if local.const_slot is not None else local.is_const
            comp = (True, local.const_slot) if local.const_slot is not None else None
            candidates.append(Candidate(True, i, False, const, comp))
            if local.declared:
                return candidates, True
        candidates += [candidate for candidate, _ in waiting]
        return candidates, False

    def capture(self, candidate):
        """The candidate of the enclosing function as one of this function's upvalues."""
        enclosing = self.enclosing
        if candidate.is_local:
            enclosing.locals[candidate.index].captured = True
        index = self.add_upvalue(candidate.index, candidate.is_local, bool(candidate.const))
        comp = None
        if candidate.const_at is not None:
            comp_local, comp_index = candidate.const_at
            if comp_local:
                enclosing.locals[comp_index].captured = True
            comp = (False, self.add_upvalue(comp_index, comp_local, False))
        return Candidate(False, index, candidate.is_namespace, candidate.const, comp)

    def candidates(self, name, for_child=False):
        """Where `name` is found, for code in this function (or, for_child, in a function nested in it)."""
        found, complete = self.own_candidates(name, for_child)
        if not complete and self.enclosing is not None:
            outer, complete = self.enclosing.candidates(name, for_child=True)
            found += [self.capture(candidate) for candidate in outer]
        return found, complete

    def dynamic_name(self, name, found, complete):
        return self.chunk.add_constant(DynamicName(name, tuple(found), not complete))

    def hoist_names(self, statements):
        """Names this block declares that a function nested in it uses before the declaration,
        e.g. an inner fn calling one defined after it, or a lambda in `mem f = fn() => f()`.
        In the AST interpreter such a function finds the name once its declaration has run,
        because it looks names up while it runs. So the VM makes these locals when the block
        starts (holding UNSET), and the function looks them up with GET_DYNAMIC."""
        declared_here = [declared_name(stmt) for stmt in statements]
        later = set(name for name in declared_here if name)
        seen = set()
        hoisted = []
        for stmt, own in zip(statements, declared_here):
            for name in sorted(names_used_in_functions(stmt, self.name_cache) & later):
                if (name in later and name not in seen and name not in hoisted
                        and not (name == own and isinstance(stmt, (FnDef, ClassDef)))  # declared before its body
                        and self.find_in_current_scope(name) == -1):
                    hoisted.append(name)
            if own:
                seen.add(own)
        return hoisted

    def changing_consts(self, statements):
        """Names of this block whose constness can change while it runs, so it is kept in a hidden
        local: names declared both with mem (or fn, class, a parameter...) and with const, and, when
        the block imports a file, every name the block has before that import (the file may replace
        it, constant or not)."""
        kinds = {}
        for i in range(len(self.locals) - 1, 0, -1):
            local = self.locals[i]
            if local.depth < self.scope_depth: break
            if not local.is_namespace and not local.name.startswith(" "):
                kinds.setdefault(local.name, set()).add(local.is_const)
        before_import = set(kinds)
        last_import = max((k for k, stmt in enumerate(statements) if is_file_import(stmt)), default=-1)
        for k, stmt in enumerate(statements):
            name = declared_name(stmt)
            if name:
                kinds.setdefault(name, set()).add(isinstance(stmt, (ConstDecl, ImportNode)))
                if k < last_import:
                    before_import.add(name)
        changing = {name for name, seen in kinds.items() if len(seen) > 1}
        if last_import >= 0:
            changing |= before_import
        return sorted(changing)

    def set_const_flag(self, slot, is_const):
        """After a declaration: record its constness in the name's hidden local, if it has one."""
        local = self.locals[slot]
        if local.const_slot is not None:
            name = self.name_constant(local.name)
            self.emit(Op.SET_CONST_FLAG, local.const_slot, (name >> 8) & 0xFF, name & 0xFF, int(is_const))

    def add_upvalue(self, index, is_local, is_const):
        for i, up in enumerate(self.upvalues):
            if up.index == index and up.is_local == is_local:
                return i
        if len(self.upvalues) >= 256:
            raise CompileError("Too many captured variables in one function.")
        self.upvalues.append(UpvalueRef(index, is_local, is_const))
        self.function.upvalue_count = len(self.upvalues)
        return len(self.upvalues) - 1

    def declare_variable(self, name, is_const=False):
        """Bind the value on top of the stack to `name` in the current scope."""
        if self.scope_depth == 0:
            op = Op.DEFINE_CONST if is_const else Op.DEFINE_GLOBAL
            self.emit_u16(op, self.name_constant(name))
            return
        # Re-declaring in the same scope overwrites, as in the interpreter (also a hoisted local).
        slot = self.find_in_current_scope(name)
        if slot != -1:
            self.locals[slot].is_const = is_const
            self.locals[slot].declared = True
            self.emit(Op.SET_LOCAL, slot, Op.POP)
        else:
            slot = self.add_local(name, is_const)
        self.set_const_flag(slot, is_const)

    def add_local(self, name, is_const=False):
        if len(self.locals) >= MAX_LOCALS:
            raise CompileError("Too many local variables in one function.")
        local = Local(name, self.scope_depth, is_const)
        local.const_slot = self.pending_const_slots.get((self.scope_depth, name))
        self.locals.append(local)
        return len(self.locals) - 1

    def find_in_current_scope(self, name):
        for i in range(len(self.locals) - 1, 0, -1):
            local = self.locals[i]
            if local.depth < self.scope_depth:
                break
            if local.name == name:
                return i
        return -1

    # ---- dispatch ----------------------------------------------------
    def visit(self, node):
        visitor = getattr(self, f'visit_{type(node).__name__}', None)
        if visitor is None:
            raise CompileError(f"The VM cannot compile {type(node).__name__} yet.")
        visitor(node)

    def statement(self, node):
        line, outer_line = getattr(node, 'line', None), self.current_line
        self.function.file = self.function.file or getattr(node, 'file', None)
        if line:
            self.current_line = line
            self.chunk.mark_line(line)
        try:
            self.visit(node)
        except CompileError as e:
            raise note_location(e, line, getattr(node, 'file', None))
        if not isinstance(node, STATEMENT_NODES):
            self.emit(Op.POP)
        if line:
            # Code after this statement (e.g. the end of an enclosing loop) belongs to the enclosing one.
            self.current_line = outer_line
            self.chunk.mark_line(outer_line)

    def visit_Block(self, node):
        if self.scope_depth > 0:  # (script globals are looked up by name while running anyway)
            self.start_block(node.statements)
        for stmt in node.statements:
            self.statement(stmt)

    def start_block(self, statements):
        """Hidden and early locals a block needs before its first statement (all are popped at its end)."""
        for stmt in statements:
            if is_file_import(stmt):  # namespaces first: the block's own names are found before them
                self.emit_constant(UNSET)
                self.namespace_slots[id(stmt)] = self.add_local(" import " + stmt.filename)
                self.locals[-1].is_namespace, self.locals[-1].declared = True, False
        changing = self.changing_consts(statements)
        if changing:  # one hidden local: the set of those names that are constant now (UNSET: none)
            self.emit_constant(UNSET)
            flags = self.add_local(" constants")
            for name in changing:
                self.pending_const_slots[(self.scope_depth, name)] = flags
                existing = self.find_in_current_scope(name)
                if existing != -1:
                    self.locals[existing].const_slot = flags
                    if self.locals[existing].is_const:
                        self.set_const_flag(existing, True)
        for name in self.hoist_names(statements):
            # Constant if its declarations are (when they differ, its const flag slot decides).
            is_const = any(declared_name(stmt) == name and isinstance(stmt, (ConstDecl, ImportNode))
                           for stmt in statements)
            self.emit_constant(UNSET)
            self.add_local(name, is_const)  # gets its const flag slot from pending_const_slots, if any
            self.locals[-1].declared = False

    def scoped_block(self, node):
        self.begin_scope()
        self.visit(node)
        self.end_scope()

    # ---- literals and expressions -----------------------------------
    def visit_Number(self, node): self.emit_constant(node.value)
    def visit_String(self, node): self.emit_constant(node.value)
    def visit_Boolean(self, node): self.emit(Op.TRUE if node.value else Op.FALSE)
    def visit_NullNode(self, node): self.emit(Op.NULL)

    def visit_BinOp(self, node):
        self.visit(node.left)
        self.visit(node.right)
        op = BINARY_OPS.get(node.op.type)
        if op is None:
            raise CompileError(f"Unknown binary operator {node.op.type.name}")
        self.emit(op)

    def visit_UnaryOp(self, node):
        self.visit(node.expr)
        if node.op.type == TokenType.MINUS:
            self.emit(Op.NEGATE)
        elif node.op.type == TokenType.NOT:
            self.emit(Op.NOT)

    def visit_ArrayLiteral(self, node):
        for element in node.elements:
            self.visit(element)
        self.emit_u16(Op.BUILD_LIST, len(node.elements))

    def visit_ObjectLiteral(self, node):
        for key, value in node.pairs.items():
            self.emit_constant(key)
            self.visit(value)
        self.emit_u16(Op.BUILD_MAP, len(node.pairs))

    def visit_MemberAccess(self, node):
        self.visit(node.callee)
        self.visit(node.member)
        self.emit(Op.GET_INDEX)

    visit_IndexAccess = visit_MemberAccess

    def visit_MemberAssign(self, node):
        self.visit(node.callee)
        self.visit(node.member)
        self.visit(node.value)
        self.emit(Op.SET_INDEX)

    def visit_MemberCompoundAssign(self, node):
        # obj, key -> obj, key, obj, key -> obj, key, current -> obj, key, new -> SET_INDEX
        self.visit(node.callee)
        self.visit(node.member)
        self.emit(Op.DUP2, Op.GET_INDEX)
        self.visit(node.value)
        self.emit(BINARY_OPS[node.op.type])
        self.emit(Op.SET_INDEX)

    def visit_Ask(self, node):
        self.visit(node.prompt)
        self.emit(Op.ASK, ASK_KINDS[node.numeric_type])

    # ---- variables ---------------------------------------------------
    def visit_VarDecl(self, node):
        self.visit(node.expr)
        self.declare_variable(node.name_node.name)

    def visit_ConstDecl(self, node):
        self.visit(node.expr)
        self.declare_variable(node.name_node.name, is_const=True)

    def visit_VarAccess(self, node):
        self.load_variable(node.name)

    def load_variable(self, name):
        found, complete = self.candidates(name)
        if not found:
            self.emit_u16(Op.GET_GLOBAL, self.name_constant(name))
        elif complete and len(found) == 1:  # one place, always set: found at compile time
            self.emit(Op.GET_LOCAL if found[0].is_local else Op.GET_UPVALUE, found[0].index)
        else:
            self.emit_u16(Op.GET_DYNAMIC, self.dynamic_name(name, found, complete))

    def visit_VarAssign(self, node):
        name = node.name_node.name
        self.visit(node.expr)
        found, complete = self.candidates(name)
        if not found:
            self.emit_u16(Op.SET_GLOBAL, self.name_constant(name))
        elif complete and len(found) == 1 and found[0].const is not None:
            if found[0].const:
                self.emit(Op.POP)
                self.emit_raise(f"Cannot assign to constant '{name}'.")
                self.emit(Op.NULL)  # keeps the stack balanced; never reached
            else:
                self.emit(Op.SET_LOCAL if found[0].is_local else Op.SET_UPVALUE, found[0].index)
        else:  # several places, or constness known only while running
            self.emit_u16(Op.SET_DYNAMIC, self.dynamic_name(name, found, complete))

    # ---- statements --------------------------------------------------
    def visit_Show(self, node):
        if len(node.expressions) > 255:
            raise CompileError("show() takes at most 255 values.")
        for expr in node.expressions:
            self.visit(expr)
        self.emit(Op.PRINT_N, len(node.expressions))

    def visit_When(self, node):
        self.visit(node.condition)
        then_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        self.emit(Op.POP)
        self.scoped_block(node.true_block)
        else_jump = self.emit_jump(Op.JUMP)
        self.patch_jump(then_jump)
        self.emit(Op.POP)
        if node.false_block is not None:
            if isinstance(node.false_block, When):
                self.visit(node.false_block)  # 'otherwise when' chain
            else:
                self.scoped_block(node.false_block)
        self.patch_jump(else_jump)

    def loop_body(self, body, ctx):
        self.loops.append(ctx)
        self.scoped_block(body)
        self.loops.pop()

    def visit_Loop(self, node):
        loop_start = len(self.chunk.code)
        self.visit(node.condition)
        exit_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        self.emit(Op.POP)
        ctx = LoopContext(len(self.locals), self.try_depth, continue_target=loop_start)
        self.loop_body(node.body, ctx)
        self.emit_loop(loop_start)
        self.patch_jump(exit_jump)
        self.emit(Op.POP)
        for jump in ctx.break_jumps:
            self.patch_jump(jump)

    def visit_For(self, node):
        # Hidden locals hold the counter, end and step, each evaluated once, in three neighbouring
        # slots (FOR_RANGE and FOR_STEP find end and step after the counter).
        # The loop variable is a fresh copy of the counter each iteration, so
        # assigning to it in the body doesn't change the iteration (as in the interpreter).
        self.begin_scope()
        self.visit(node.start); counter = self.add_local(" counter")
        self.visit(node.end); self.add_local(" end")
        self.visit(node.step); self.add_local(" step")

        loop_start = len(self.chunk.code)
        self.emit(Op.FOR_RANGE, counter)  # pushes the loop variable, or jumps out when done
        exit_jump = self.emit_jump_offset()

        ctx = LoopContext(len(self.locals), self.try_depth)
        self.loops.append(ctx)
        self.begin_scope()
        self.add_local(node.var_name_node.name)
        self.visit(node.body)
        self.end_scope()
        self.loops.pop()

        for jump in ctx.continue_jumps:
            self.patch_jump(jump)
        self.emit_loop(loop_start, Op.FOR_STEP, counter)

        self.patch_jump(exit_jump)
        for jump in ctx.break_jumps:
            self.patch_jump(jump)
        self.end_scope()

    def visit_ForEach(self, node):
        self.begin_scope()
        self.visit(node.iterable)
        self.emit(Op.GET_ITER)
        self.add_local(" iter")

        loop_start = len(self.chunk.code)
        exit_jump = self.emit_jump(Op.FOR_ITER)  # pushes the next item, or jumps when done

        ctx = LoopContext(len(self.locals), self.try_depth, continue_target=loop_start)
        self.loops.append(ctx)
        self.begin_scope()
        self.add_local(node.var_name_node.name)
        self.visit(node.body)
        self.end_scope()
        self.loops.pop()

        self.emit_loop(loop_start)
        self.patch_jump(exit_jump)
        for jump in ctx.break_jumps:
            self.patch_jump(jump)
        self.end_scope()  # pops the iterator

    def unwind_to_loop(self, ctx):
        """Pop the body's locals and close try blocks before break/continue jumps."""
        for _ in range(self.try_depth - ctx.try_depth):
            self.emit(Op.POP_TRY)
        count = len(self.locals) - ctx.locals_count
        if count:
            # A closure later in the body may capture one of these locals (not
            # known yet at this point), so close their upvalues before popping.
            self.emit(Op.CLOSE_FROM, ctx.locals_count)
            for _ in range(count):
                self.emit(Op.POP)

    def visit_BreakNode(self, node):
        if not self.loops:
            raise CompileError("'break' used outside of a loop.")
        ctx = self.loops[-1]
        self.unwind_to_loop(ctx)
        ctx.break_jumps.append(self.emit_jump(Op.JUMP))

    def visit_ContinueNode(self, node):
        if not self.loops:
            raise CompileError("'continue' used outside of a loop.")
        ctx = self.loops[-1]
        self.unwind_to_loop(ctx)
        if ctx.continue_target is not None:
            self.emit_loop(ctx.continue_target)
        else:
            ctx.continue_jumps.append(self.emit_jump(Op.JUMP))

    def visit_TryCatch(self, node):
        handler_jump = self.emit_jump(Op.SETUP_TRY)
        self.try_depth += 1
        self.scoped_block(node.try_block)
        self.try_depth -= 1
        self.emit(Op.POP_TRY)
        end_jump = self.emit_jump(Op.JUMP)

        # The VM jumps here with the error message pushed on the stack.
        self.patch_jump(handler_jump)
        self.begin_scope()
        self.add_local(node.error_var_node.name)
        self.visit(node.catch_block)
        self.end_scope()
        self.patch_jump(end_jump)

    def visit_Throw(self, node):
        self.visit(node.expr)
        self.emit(Op.THROW)

    def visit_ImportNode(self, node):
        if self.scope_depth > 0 and declared_name(node):
            # Inside a block, as in the AST interpreter, the module is a local constant of the block.
            self.emit_u16(Op.IMPORT_VALUE, self.name_constant(node.filename))
            self.declare_variable(node.filename, is_const=True)
            return
        if self.scope_depth > 0:
            # Inside a block the file's names belong to the block, as in the AST interpreter: they go
            # into the block's namespace local, and replace the block's own locals of the same name.
            replaced = []
            for i in range(len(self.locals) - 1, 0, -1):
                local = self.locals[i]
                if local.depth < self.scope_depth: break
                if local.declared and not local.is_namespace and not local.name.startswith(" "):
                    replaced.append((local.name, i, -1 if local.const_slot is None else local.const_slot))
            slot = self.namespace_slots[id(node)]
            self.locals[slot].declared = True
            self.emit_u16(Op.IMPORT_SCOPED, self.chunk.add_constant(ScopedImport(node.filename, slot, tuple(replaced))))
            return
        self.emit_u16(Op.IMPORT, self.name_constant(node.filename))

    # ---- functions ---------------------------------------------------
    def visit_FnDef(self, node):
        name = node.name_node.name
        # Declare the local before compiling the body, so a nested function can
        # call itself (recursion) through an upvalue. Globals are found by name.
        redeclared = self.scope_depth > 0 and self.find_in_current_scope(name) != -1
        if self.scope_depth > 0 and not redeclared:
            self.add_local(name)
        elif redeclared:
            # A hoisted local: the body can use the name for recursion, which runs only after
            # the declaration below has set it.
            self.locals[self.find_in_current_scope(name)].declared = True

        self.compile_function(node, 'function')

        if self.scope_depth == 0:
            self.emit_u16(Op.DEFINE_GLOBAL, self.name_constant(name))
        elif redeclared:
            self.declare_variable(name)  # overwrite the existing local of the same name

    def visit_Lambda(self, node):
        # fn(params) => expr: push the closure as a value; no name is bound.
        self.compile_function(node, 'function')

    def compile_function(self, node, kind):
        """Compile a function or method body and emit a CLOSURE that pushes it."""
        if len(node.params) > 255:
            raise CompileError("A function can take at most 255 parameters.")
        fn_compiler = Compiler(node.name_node.name, len(node.params), enclosing=self, kind=kind)
        for param in node.params:
            fn_compiler.add_local(param.name)
        fn_compiler.visit(node.body)
        if kind == 'init':
            fn_compiler.emit(Op.GET_LOCAL, 0, Op.RETURN)  # a constructor returns the instance
        else:
            fn_compiler.emit(Op.NULL, Op.RETURN)  # implicit 'return null'
        fn_compiler.chunk.finish()

        self.emit_u16(Op.CLOSURE, self.chunk.add_constant(fn_compiler.function))
        for up in fn_compiler.upvalues:
            self.emit(1 if up.is_local else 0, up.index)

    # ---- classes -----------------------------------------------------
    def visit_ClassDef(self, node):
        name = node.name_node.name
        redeclared = self.scope_depth > 0 and self.find_in_current_scope(name) != -1
        if self.scope_depth > 0 and not redeclared:
            self.add_local(name)
        self.emit_u16(Op.CLASS, self.name_constant(name))
        if self.scope_depth == 0:
            self.emit_u16(Op.DEFINE_GLOBAL, self.name_constant(name))
        elif redeclared:
            self.declare_variable(name)

        superclass = node.superclass
        self.classes.append(ClassContext(name, superclass is not None))
        if superclass is not None:
            if superclass.name == name:
                raise CompileError(f"Class '{name}' can't inherit from itself.")
            # A hidden scope holds the superclass as 'super' for the methods to capture.
            self.begin_scope()
            self.load_variable(superclass.name)
            self.add_local("super")
            self.load_variable(name)
            self.emit(Op.INHERIT)

        self.load_variable(name)
        seen = set()
        for method in node.methods:
            method_name = method.name_node.name
            if method_name in seen:
                raise CompileError(f"Method '{method_name}' is defined twice in class '{name}'.")
            seen.add(method_name)
            if method.is_static:
                if method_name == 'init':
                    raise CompileError(f"The constructor 'init' of class '{name}' cannot be static.")
                kind = 'static'
            else:
                kind = 'init' if method_name == 'init' else 'method'
            self.compile_function(method, kind)
            self.emit_u16(Op.METHOD, self.name_constant(method_name))
        self.emit(Op.POP)

        if superclass is not None:
            self.end_scope()
        self.classes.pop()

    def check_not_static(self, keyword):
        """Reject self/super whose nearest enclosing method is a static method."""
        compiler = self
        while compiler is not None and compiler.kind not in ('method', 'init', 'static'):
            compiler = compiler.enclosing
        if compiler is not None and compiler.kind == 'static':
            raise CompileError(f"Cannot use '{keyword}' in static method '{compiler.function.name}'; "
                               f"static methods have no instance.")

    def visit_SelfNode(self, node):
        if not self.classes:
            raise CompileError("Cannot use 'self' outside of a class method.")
        self.check_not_static('self')
        self.load_variable("self")

    def visit_SuperAccess(self, node):
        if not self.classes:
            raise CompileError("Cannot use 'super' outside of a class method.")
        self.check_not_static('super')
        if not self.classes[-1].has_superclass:
            raise CompileError(f"Cannot use 'super' in class '{self.classes[-1].name}', which has no superclass.")
        self.load_variable("self")
        self.load_variable("super")
        self.emit_u16(Op.GET_SUPER, self.name_constant(node.method))

    def visit_FnCall(self, node):
        if len(node.args) > 255:
            raise CompileError("A call can pass at most 255 arguments.")
        self.visit(node.callee)
        for arg in node.args:
            self.visit(arg)
        self.chunk.call_names[len(self.chunk.code)] = callee_label(node.callee)
        self.emit(Op.CALL, len(node.args))

    def visit_Return(self, node):
        if self.is_script:
            # The interpreter only fails when the return is actually reached.
            self.emit_raise("Return statement used outside of a function.")
            return
        if self.kind == 'init':
            raise CompileError("Cannot return a value from 'init'; it always returns the new instance.")
        self.visit(node.expr)
        self.emit(Op.RETURN)
