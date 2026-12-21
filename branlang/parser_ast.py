# parser_ast.py
from .lexer import Lexer, TokenType, Token
from .common import ParserError, BranError, note_location, FOREIGN_KEYWORD_HINTS, foreign_keyword_message

class AST: pass
class BinOp(AST):
    def __init__(self, left, op, right): self.left, self.op, self.right = left, op, right
class UnaryOp(AST):
    def __init__(self, op, expr): self.op, self.expr = op, expr
class Number(AST):
    def __init__(self, token): self.token, self.value = token, token.value
class String(AST):
    def __init__(self, token): self.token, self.value = token, token.value
class Boolean(AST):
    def __init__(self, token): self.token, self.value = token, token.type == TokenType.TRUE
class Block(AST): 
    def __init__(self, statements): self.statements = statements
class NullNode(AST):
    def __init__(self, token): self.token = token
class VarDecl(AST): 
    def __init__(self, name_node, expr): self.name_node, self.expr = name_node, expr
class ConstDecl(AST):
    def __init__(self, name_node, expr): self.name_node, self.expr = name_node, expr
class VarAssign(AST):
    def __init__(self, name_node, expr): self.name_node, self.expr = name_node, expr
class VarAccess(AST):
    def __init__(self, token): self.token, self.name = token, token.value
class Show(AST):
    def __init__(self, expressions): self.expressions = expressions
class When(AST):
    def __init__(self, condition, true_block, false_block): self.condition, self.true_block, self.false_block = condition, true_block, false_block
class Loop(AST):
    def __init__(self, condition, body): self.condition, self.body = condition, body
class FnDef(AST):
    is_static = False  # set for 'static fn' methods in a class body
    def __init__(self, name_node, params, body): self.name_node, self.params, self.body = name_node, params, body
class FnCall(AST):
    def __init__(self, callee, args): self.callee, self.args = callee, args
class Return(AST):
    def __init__(self, expr): self.expr = expr
class Ask(AST): 
    def __init__(self, prompt, numeric_type=None): self.prompt, self.numeric_type = prompt, numeric_type
class ArrayLiteral(AST): 
    def __init__(self, elements): self.elements = elements
class IndexAccess(AST): 
    def __init__(self, callee, index): self.callee, self.index = callee, index
class ObjectLiteral(AST): 
    def __init__(self, pairs): self.pairs = pairs
class MemberAccess(AST): 
    def __init__(self, callee, member): self.callee, self.member = callee, member
class MemberAssign(AST): 
    def __init__(self, callee, member, value): self.callee, self.member, self.value = callee, member, value
class MemberCompoundAssign(AST):
    # obj.key op= value; obj and key are evaluated only once
    def __init__(self, callee, member, op, value): self.callee, self.member, self.op, self.value = callee, member, op, value
class For(AST): 
    def __init__(self, var_name_node, start, end, step, body): self.var_name_node, self.start, self.end, self.step, self.body = var_name_node, start, end, step, body
class ForEach(AST): 
    def __init__(self, var_name_node, iterable, body): self.var_name_node, self.iterable, self.body = var_name_node, iterable, body
class ImportNode(AST): 
    def __init__(self, filename_token): self.filename_token, self.filename = filename_token, filename_token.value
class TryCatch(AST):
    def __init__(self, try_block, error_var_node, catch_block):
        self.try_block, self.error_var_node, self.catch_block = try_block, error_var_node, catch_block
class BreakNode(AST): pass
class ClassDef(AST):
    def __init__(self, name_node, superclass, methods): self.name_node, self.superclass, self.methods = name_node, superclass, methods
class SelfNode(AST):
    def __init__(self, token): self.token = token
class SuperAccess(AST):
    def __init__(self, token, method): self.token, self.method = token, method
class ContinueNode(AST): pass
class Throw(AST):
    def __init__(self, expr): self.expr = expr
class Lambda(AST):
    # fn(params) => expression. Shaped like FnDef (body is `return expression`)
    # so both engines can treat it as an anonymous function definition.
    def __init__(self, token, params, expr):
        self.name_node = VarAccess(Token(TokenType.ID, '<lambda>', token.line, token.col))
        self.params, self.expr = params, expr
        body = Return(expr)
        body.line, body.file = token.line, None  # errors in the body report the lambda's own line
        self.body = Block([body])

COMPOUND_OPS = {
    TokenType.PLUS_ASSIGN: TokenType.PLUS, TokenType.MINUS_ASSIGN: TokenType.MINUS,
    TokenType.MUL_ASSIGN: TokenType.MUL, TokenType.DIV_ASSIGN: TokenType.DIV,
    TokenType.MOD_ASSIGN: TokenType.MOD, TokenType.POW_ASSIGN: TokenType.POW,
}

class Parser:
    def __init__(self, tokens, file=None):
        self.tokens, self.pos = tokens, 0; self.current_token = self.tokens[self.pos]
        self.file = file  # source file name, reported with runtime errors (None for the main script)
        self.in_class_body = False  # 'static fn' is only allowed directly in a class body
        self.loop_depth = 0  # loops around the statement being parsed, inside the current function
    def error(self, message):
        raise note_location(ParserError(f"{message} (at {self.current_token})"), self.current_token.line, self.file)
    def advance(self):
        self.pos += 1
        if self.pos < len(self.tokens):
            self.current_token = self.tokens[self.pos]
        else:
            self.current_token = Token(TokenType.EOF)

    def peek_type(self):
        return self.tokens[self.pos + 1].type if self.pos + 1 < len(self.tokens) else TokenType.EOF

    def eat(self, token_type):
        if self.current_token.type == token_type: self.advance()
        else: self.error(f"Expected token {token_type.name}, but got {self.current_token.type.name}")

    def skip_newlines(self):
        while self.current_token.type == TokenType.NEWLINE: self.advance()

    def parse(self):
        self.skip_newlines(); statements = []
        while self.current_token.type != TokenType.EOF:
            statements.append(self.statement()); self.skip_newlines()
        return Block(statements)
    def block(self):
        self.eat(TokenType.COLON); self.eat(TokenType.NEWLINE);
        if self.current_token.type != TokenType.INDENT: self.error("Expected an indented block.")
        self.eat(TokenType.INDENT); self.skip_newlines()
        statements = []
        while self.current_token.type != TokenType.DEDENT and self.current_token.type != TokenType.EOF:
            statements.append(self.statement()); self.skip_newlines()
        if self.current_token.type == TokenType.DEDENT: self.eat(TokenType.DEDENT)
        return Block(statements)
    def statement(self):
        line = self.current_token.line
        node = self._statement()
        node.line, node.file = line, self.file  # used to report where runtime errors happen
        return node
    def _statement(self):
        token_type = self.current_token.type
        if token_type == TokenType.IMPORT: return self.import_statement()
        if token_type == TokenType.MEM: return self.mem_declaration()
        if token_type == TokenType.CONST: return self.const_declaration()
        if token_type == TokenType.SHOW_SHORTHAND:
            self.eat(TokenType.SHOW_SHORTHAND)
            exprs = [self.expression()]
            while self.current_token.type == TokenType.COMMA:
                self.eat(TokenType.COMMA)
                exprs.append(self.expression())
            return Show(exprs)
        if token_type == TokenType.SHOW: return self.show_statement()
        if token_type == TokenType.WHEN: return self.when_statement()
        if token_type == TokenType.LOOP: return self.loop_statement()
        if token_type == TokenType.FOR: return self.for_statement()
        if token_type == TokenType.TRY: return self.try_statement()
        if token_type in (TokenType.BREAK, TokenType.CONTINUE): return self.break_or_continue()
        if token_type == TokenType.FN and self.peek_type() != TokenType.LPAREN: return self.fn_definition()
        if token_type == TokenType.CLASS: return self.class_definition()
        if token_type == TokenType.STATIC: return self.static_method()
        if token_type == TokenType.RETURN: self.eat(TokenType.RETURN); return Return(self.expression())
        if token_type == TokenType.THROW: self.eat(TokenType.THROW); return Throw(self.expression())
        start = self.pos
        try:
            expr = self.expression()
        except ParserError:
            self.foreign_keyword_hint(start)
            raise
        # `while (x < 5):` parses as a call followed by ':', which is never valid.
        if isinstance(expr, FnCall) and self.current_token.type == TokenType.COLON:
            self.foreign_keyword_hint(start)
        if isinstance(expr, (VarAssign, MemberAssign, MemberCompoundAssign, FnCall)): return expr
        self.foreign_keyword_hint(start)
        self.error("Invalid statement. Standalone expressions are not allowed.")

    def foreign_keyword_hint(self, start):
        """A statement that failed to parse and starts with `if`, `let`, `while`, `def`...
        gets an error that names the BranLang word to use instead."""
        token = self.tokens[start]
        if token.type == TokenType.ID and token.value in FOREIGN_KEYWORD_HINTS:
            after = self.tokens[start + 1] if start + 1 < len(self.tokens) else None
            next_name = after.value if after is not None and after.type == TokenType.ID else None
            raise note_location(ParserError(foreign_keyword_message(token.value, next_name)), token.line, self.file)

    def break_or_continue(self):
        # Checked here, before anything runs, so both engines give the same error. Like the VM, a
        # loop in the code that calls a function doesn't count: break can't leave a function.
        token = self.current_token; self.advance()
        word = 'break' if token.type == TokenType.BREAK else 'continue'
        if self.loop_depth == 0:
            raise note_location(ParserError(f"'{word}' used outside of a loop."), token.line, self.file)
        return BreakNode() if word == 'break' else ContinueNode()

    def loop_body(self):
        self.loop_depth += 1
        try: return self.block()
        finally: self.loop_depth -= 1

    def try_statement(self):
        self.eat(TokenType.TRY)
        try_block = self.block()
        self.skip_newlines()
        self.eat(TokenType.CATCH)
        if self.current_token.type != TokenType.ID: self.error("Expected an identifier for the error variable after 'catch'")
        error_var_node = VarAccess(self.current_token)
        self.eat(TokenType.ID); catch_block = self.block(); return TryCatch(try_block, error_var_node, catch_block)

    def import_statement(self):
        self.eat(TokenType.IMPORT)
        self.skip_newlines()
        if self.current_token.type != TokenType.STRING:
            self.error("Expected a string after 'import'")
        filename_token = self.current_token
        self.eat(TokenType.STRING)
        return ImportNode(filename_token)

    def mem_declaration(self): self.eat(TokenType.MEM); name_node = VarAccess(self.current_token); self.eat(TokenType.ID); self.eat(TokenType.ASSIGN); expr = self.expression(); return VarDecl(name_node, expr)
    def const_declaration(self):
        self.eat(TokenType.CONST)
        name_node = VarAccess(self.current_token)
        self.eat(TokenType.ID); self.eat(TokenType.ASSIGN)
        expr = self.expression()
        return ConstDecl(name_node, expr)
    def show_statement(self):
        self.eat(TokenType.SHOW); expressions = []
        if self.current_token.type != TokenType.LPAREN: self.error("Expected '(' after 'show'")
        self.eat(TokenType.LPAREN)
        if self.current_token.type != TokenType.RPAREN:
            expressions.append(self.expression())
            while self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA); expressions.append(self.expression())
        self.eat(TokenType.RPAREN); return Show(expressions)
    def when_statement(self):
        self.eat(TokenType.WHEN); condition = self.expression(); true_block = self.block()
        false_block = None; self.skip_newlines()
        if self.current_token.type == TokenType.OTHERWISE:
            self.advance()
            if self.current_token.type == TokenType.WHEN: false_block = self.when_statement()
            else: false_block = self.block()
        return When(condition, true_block, false_block)
    def loop_statement(self): self.eat(TokenType.LOOP); self.eat(TokenType.LPAREN); condition = self.expression(); self.eat(TokenType.RPAREN); body = self.loop_body(); return Loop(condition, body)
    def for_statement(self):
        self.eat(TokenType.FOR); var_name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        if self.current_token.type == TokenType.IN:
            self.eat(TokenType.IN); iterable = self.expression(); body = self.loop_body(); return ForEach(var_name_node, iterable, body)
        elif self.current_token.type == TokenType.FROM:
            self.eat(TokenType.FROM); start = self.expression(); self.eat(TokenType.TO); end = self.expression(); step = Number(Token(TokenType.NUMBER, 1))
            if self.current_token.type == TokenType.STEP: self.eat(TokenType.STEP); step = self.expression()
            body = self.loop_body(); return For(var_name_node, start, end, step, body)
        else: self.error("Expected 'in' or 'from' after for loop variable.")
    def class_definition(self):
        self.eat(TokenType.CLASS)
        name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        superclass = None
        if self.current_token.type == TokenType.LPAREN:
            self.eat(TokenType.LPAREN)
            superclass = VarAccess(self.current_token); self.eat(TokenType.ID)
            self.eat(TokenType.RPAREN)
        outer, self.in_class_body = self.in_class_body, True
        body = self.block()
        self.in_class_body = outer
        for stmt in body.statements:
            if not isinstance(stmt, FnDef):
                raise ParserError(f"Only methods (fn ...) are allowed in the body of class '{name_node.name}'.")
        return ClassDef(name_node, superclass, body.statements)
    def static_method(self):
        if not self.in_class_body: self.error("'static' can only be used on methods inside a class body")
        self.eat(TokenType.STATIC)
        if self.current_token.type != TokenType.FN: self.error("Expected 'fn' after 'static'")
        node = self.fn_definition(); node.is_static = True
        return node
    def fn_definition(self):
        self.eat(TokenType.FN); name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        params = self.fn_params()
        outer, self.in_class_body = self.in_class_body, False  # 'static' isn't allowed inside a method body
        outer_loops, self.loop_depth = self.loop_depth, 0  # a loop around the definition doesn't count
        body = self.block()
        self.in_class_body, self.loop_depth = outer, outer_loops
        return FnDef(name_node, params, body)
    def fn_params(self):
        self.eat(TokenType.LPAREN); params = []
        if self.current_token.type == TokenType.ID:
            params.append(VarAccess(self.current_token)); self.eat(TokenType.ID)
            while self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA); params.append(VarAccess(self.current_token)); self.eat(TokenType.ID)
        self.eat(TokenType.RPAREN); return params
    def lambda_expression(self):
        token = self.current_token; self.eat(TokenType.FN)
        params = self.fn_params()
        if self.current_token.type != TokenType.ARROW: self.error("Expected '=>' after the parameters of an anonymous function.")
        self.eat(TokenType.ARROW)
        node = Lambda(token, params, self.expression())
        node.body.statements[0].file = self.file
        return node
    def expression(self): return self.coalesce()
    def coalesce(self):
        node = self.assignment()
        if self.current_token.type == TokenType.NULL_COALESCE:
            op = self.current_token; self.eat(TokenType.NULL_COALESCE); node = BinOp(node, op, self.coalesce())
        return node
    def assignment(self):
        left = self.logic_or() # assignment has higher precedence than coalesce
        if self.current_token.type == TokenType.ASSIGN:
            self.eat(TokenType.ASSIGN); right = self.assignment()
            if isinstance(left, VarAccess): return VarAssign(left, right)
            if isinstance(left, MemberAccess): return MemberAssign(left.callee, left.member, right)
            self.error("Invalid assignment target.")
        if self.current_token.type in COMPOUND_OPS:
            tok = self.current_token; self.advance()
            op = Token(COMPOUND_OPS[tok.type], tok.value[:-1], tok.line, tok.col)
            right = self.assignment()
            if isinstance(left, VarAccess): return VarAssign(left, BinOp(left, op, right))
            if isinstance(left, MemberAccess): return MemberCompoundAssign(left.callee, left.member, op, right)
            self.error(f"Invalid target for '{tok.value}'.")
        return left
    def logic_or(self):
        node = self.logic_and()
        while self.current_token.type == TokenType.OR: op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.logic_and())
        return node
    def logic_and(self):
        node = self.logic_not()
        while self.current_token.type == TokenType.AND: op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.logic_not())
        return node
    def logic_not(self):
        # `not x == 5` means not (x == 5), as in English. `!` is the same operator.
        if self.current_token.type == TokenType.NOT: op = self.current_token; self.eat(op.type); return UnaryOp(op, self.logic_not())
        return self.comparison()
    def comparison(self):
        node = self.term()
        while self.current_token.type in (TokenType.EQ, TokenType.NE, TokenType.LT, TokenType.GT, TokenType.LTE, TokenType.GTE):
            op = self.current_token
            self.eat(op.type)
            node = BinOp(node, op, self.term())
        return node

    def term(self):
        node = self.factor()
        while self.current_token.type in (TokenType.PLUS, TokenType.MINUS): op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.factor())
        return node
    def factor(self):
        node = self.power()
        while self.current_token.type in (TokenType.MUL, TokenType.DIV, TokenType.MOD): op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.power())
        return node
    def power(self):
        node = self.unary()
        if self.current_token.type == TokenType.POW: op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.power())
        return node
    def unary(self):
        if self.current_token.type in (TokenType.PLUS, TokenType.MINUS): op = self.current_token; self.eat(op.type); return UnaryOp(op, self.unary())
        return self.call()
    def call(self):
        node = self.primary()
        while True:
            if self.current_token.type == TokenType.LPAREN:
                node = FnCall(callee=node, args=self.call_arguments())
            elif self.current_token.type == TokenType.LBRACKET:
                self.eat(TokenType.LBRACKET); index_expr = self.expression(); self.eat(TokenType.RBRACKET)
                node = MemberAccess(callee=node, member=index_expr)
            elif self.current_token.type == TokenType.DOT:
                self.eat(TokenType.DOT); member_token = self.current_token; self.eat(TokenType.ID)
                member_as_string_node = String(Token(TokenType.STRING, member_token.value))
                node = MemberAccess(callee=node, member=member_as_string_node)
            else: break
        return node
    def call_arguments(self):
        self.eat(TokenType.LPAREN); args = []
        if self.current_token.type != TokenType.RPAREN:
            while self.current_token.type != TokenType.RPAREN:
                if self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA) # Skip extra/trailing commas
                else: args.append(self.expression())
                if self.current_token.type == TokenType.RPAREN: break # Handle trailing comma
        self.eat(TokenType.RPAREN)
        return args
    def primary(self):
        token = self.current_token
        if token.type == TokenType.FN: return self.lambda_expression()
        if token.type == TokenType.SELF: self.advance(); return SelfNode(token)
        if token.type == TokenType.SUPER:
            self.advance(); self.eat(TokenType.DOT)
            method_token = self.current_token; self.eat(TokenType.ID)
            return SuperAccess(token, method_token.value)
        if token.type == TokenType.NEW:
            # 'new' Name(args) or 'new' module.Name(args); further postfix ops apply to the instance.
            self.advance()
            target = VarAccess(self.current_token); self.eat(TokenType.ID)
            while self.current_token.type == TokenType.DOT:
                self.eat(TokenType.DOT); member_token = self.current_token; self.eat(TokenType.ID)
                target = MemberAccess(target, String(Token(TokenType.STRING, member_token.value)))
            if self.current_token.type != TokenType.LPAREN: self.error("Expected '(' after the class name in 'new'.")
            return FnCall(callee=target, args=self.call_arguments())
        if token.type == TokenType.LBRACE:
            self.eat(TokenType.LBRACE)
            pairs = {}
            self.skip_newlines()
            # Handle optional indentation for multi-line objects
            is_indented = self.current_token.type == TokenType.INDENT
            if is_indented: self.eat(TokenType.INDENT)
            
            if self.current_token.type != TokenType.RBRACE:
                while True:
                    self.skip_newlines()
                    key_token = self.current_token; self.eat(TokenType.STRING); self.eat(TokenType.COLON)
                    value_node = self.expression(); pairs[key_token.value] = value_node
                    self.skip_newlines()
                    if self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA)
                    elif self.current_token.type == TokenType.RBRACE or (is_indented and self.current_token.type == TokenType.DEDENT): break
                    else: self.error("Expected comma or '}' after object value")
            
            self.skip_newlines()
            if is_indented: self.eat(TokenType.DEDENT)
            self.eat(TokenType.RBRACE)
            return ObjectLiteral(pairs)
        if token.type == TokenType.LBRACKET:
            self.eat(TokenType.LBRACKET); elements = []
            self.skip_newlines()
            if self.current_token.type != TokenType.RBRACKET:
                while self.current_token.type != TokenType.RBRACKET:
                    if self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA) # Skip extra/trailing commas
                    else: elements.append(self.expression())
                    if self.current_token.type == TokenType.RBRACKET: break # Handle trailing comma
            self.eat(TokenType.RBRACKET); return ArrayLiteral(elements)
        if token.type == TokenType.NUMBER: self.advance(); return Number(token)
        if token.type in (TokenType.TRUE, TokenType.FALSE): self.advance(); return Boolean(token)
        if token.type == TokenType.STRING: self.advance(); return String(token)
        if token.type == TokenType.TEMPLATE: self.advance(); return self.template(token)
        if token.type == TokenType.NULL: self.advance(); return NullNode(token)
        if token.type == TokenType.ID:
            self.advance()
            return VarAccess(token) # Use the original token, not the new self.current_token
        if token.type == TokenType.LPAREN:
            self.eat(TokenType.LPAREN); node = self.expression(); self.eat(TokenType.RPAREN); return node
        if token.type in (TokenType.ASK, TokenType.ASKINT, TokenType.ASKFLOAT):
            ask_type = token.type; self.eat(ask_type); self.eat(TokenType.LPAREN)
            if self.current_token.type == TokenType.RPAREN: prompt = String(Token(TokenType.STRING, ''))
            else: prompt = self.expression()
            self.eat(TokenType.RPAREN)
            num_type = 'int' if ask_type == TokenType.ASKINT else 'float' if ask_type == TokenType.ASKFLOAT else None
            return Ask(prompt, numeric_type=num_type)
        self.error(f"Unexpected token in expression: {token.type.name}")
    def template(self, token):
        """Turn "a {x} b" into "" + "a " + x + " b"; + with a string converts the other side."""
        plus = Token(TokenType.PLUS, '+', token.line, token.col)
        node = String(Token(TokenType.STRING, ''))
        for part in token.value:
            if isinstance(part, str):
                node = BinOp(node, plus, String(Token(TokenType.STRING, part)))
                continue
            source, line, col = part
            try:
                sub = Parser(Lexer(source).get_tokens())
                expr = sub.expression(); sub.skip_newlines()
                if sub.current_token.type != TokenType.EOF: sub.error("Unexpected extra input")
            except BranError as e:
                raise ParserError(f"In {{{source}}} at line {line}:{col}: {e}")
            node = BinOp(node, plus, expr)
        return node


def callee_label(node):
    """How a called expression reads in error messages: square, math.sine, self.update, ..."""
    if isinstance(node, VarAccess): return node.name
    if isinstance(node, SelfNode): return "self"
    if isinstance(node, MemberAccess) and isinstance(node.member, String):
        return f"{callee_label(node.callee)}.{node.member.value}"
    if isinstance(node, MemberAccess): return f"{callee_label(node.callee)}[...]"
    return "expression"
