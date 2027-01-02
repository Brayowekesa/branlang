# parser_ast.py
import difflib
from .lexer import Lexer, TokenType, Token, KEYWORDS
from .common import (ParserError, BranError, note_location, quote_text, FOREIGN_KEYWORD_HINTS, LOGIC_WORD_HINTS,
                     RECURSION_MESSAGE, foreign_keyword_message)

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
    in_class = False  # inside a class body, where private _properties may be used (the same in the two below)
    def __init__(self, callee, member): self.callee, self.member = callee, member
class MemberAssign(AST): 
    in_class = False
    def __init__(self, callee, member, value): self.callee, self.member, self.value = callee, member, value
class MemberCompoundAssign(AST):
    in_class = False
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

# ---- token names in error messages ----
_KEYWORD_WORDS = {}  # token type -> the word people type (the first spelling: throw, not yeet)
for _word, _type in KEYWORDS.items(): _KEYWORD_WORDS.setdefault(_type, _word)
_TYPE_WORDS = {
    TokenType.ID: "a name", TokenType.NUMBER: "a number", TokenType.STRING: "text in double quotes",
    TokenType.TEMPLATE: "text in double quotes", TokenType.NEWLINE: "the end of the line",
    TokenType.INDENT: "an indented block", TokenType.DEDENT: "the end of the block",
    TokenType.EOF: "the end of the program",
}
# The keywords that start a statement, for "Did you mean 'when'?".
_STATEMENT_WORDS = ("mem", "const", "when", "otherwise", "loop", "for", "fn", "return", "import", "class", "try", "catch", "throw")
_LINE_STARTS = (TokenType.NEWLINE, TokenType.INDENT, TokenType.DEDENT)
# Words that start a statement, never a value: in an array they mean that its ']' is missing.
_NEVER_VALUES = (TokenType.MEM, TokenType.CONST, TokenType.SHOW, TokenType.WHEN, TokenType.OTHERWISE, TokenType.LOOP,
                 TokenType.FOR, TokenType.TRY, TokenType.CATCH, TokenType.CLASS, TokenType.STATIC, TokenType.RETURN,
                 TokenType.THROW, TokenType.IMPORT, TokenType.BREAK, TokenType.CONTINUE)


def token_type_text(token_type):
    """What an error message calls a kind of token: "')'", "a name", "the end of the line"."""
    if token_type in _TYPE_WORDS: return _TYPE_WORDS[token_type]
    return f"'{_KEYWORD_WORDS.get(token_type, token_type.value)}'"


def token_text(token):
    """What an error message calls the token it found: "the name 'x'", "the number 5", "')'"."""
    if token.type == TokenType.ID: return f"the name '{token.value}'"
    if token.type == TokenType.NUMBER: return f"the number {token.value}"
    if token.type == TokenType.STRING:
        text = token.value if len(token.value) <= 20 else token.value[:17] + "..."
        return f"the text {quote_text(text)}"
    if token.type == TokenType.NOT and token.value: return f"'{token.value}'"
    return token_type_text(token.type)


_ARITHMETIC = (TokenType.PLUS, TokenType.MINUS, TokenType.MUL, TokenType.DIV, TokenType.POW)
_COUNT_MESSAGE = "A 'for ... in' loop goes over an array or an object. To count, use: for i from 1 to 10:"
# For `mem a, b = f()`, as in Python.
_PICK_HINT = "To take values out of an array, pick them by number, like:"
_PART_HINT = "To take a part of an array, use map, like: map(range(0, 3), fn(i) => a[i])"
_ONE_LINE_IF_HINT = ("There is no 'if ... else' inside a line. Store one value first, and change it in a 'when' block, like: "
                     "when x > 2: and below it word = \"high\"")
_COMPARISONS = (TokenType.EQ, TokenType.NE, TokenType.LT, TokenType.GT, TokenType.LTE, TokenType.GTE)


class ClassRuleError(ParserError):
    """Something that classes don't allow, like 'self' outside of a method."""


class Parser:
    def __init__(self, tokens, file=None):
        self.tokens, self.pos = tokens, 0; self.current_token = self.tokens[self.pos]
        self.file = file  # source file name, reported with runtime errors (None for the main script)
        self.in_class_body = False  # 'static fn' is only allowed directly in a class body
        self.end_text = token_type_text(TokenType.EOF)  # what error messages call the end of the tokens
        self.in_function = False  # whether the statement being parsed is in a function (for an error's hint)
        self.classes = []  # the classes around the code being parsed, innermost last: (name, whether it has a superclass)
        self.method = None  # the method around it, also from inside a function in that method: (name, is it static)
        self.in_condition = False  # whether the condition of a `when` or `loop` is being parsed (for an error's hint)
        self.in_init = False  # whether the function being parsed is itself a constructor
        self.loop_depth = 0  # loops around the statement being parsed, inside the current function
    def error(self, message):
        raise note_location(ParserError(message), self.current_token.line, self.file)
    def expected(self, what, hint=""):
        """Error: what should come here, and what was found instead, in plain words."""
        found = self.end_text if self.current_token.type == TokenType.EOF else token_text(self.current_token)
        hint = self.mistake_hint(what) or hint
        self.error(f"Expected {what}, but found {found}." + (f" {hint}" if hint else ""))
    def mistake_hint(self, what):
        """What to write instead, for common slips that show up as an unexpected token ("" if it isn't one)."""
        def kind(offset):
            at = self.pos + offset
            return self.tokens[at].type if 0 <= at < len(self.tokens) else None
        token, before = self.current_token, kind(-1)
        if token.type == TokenType.ID and token.value in LOGIC_WORD_HINTS: return LOGIC_WORD_HINTS[token.value]
        previous = self.tokens[self.pos - 1] if self.pos > 0 else None
        if before in (TokenType.STRING, TokenType.TEMPLATE) and token.line > previous.line and token.type != TokenType.EOF \
                and token.type not in _LINE_STARTS:
            return f"The text that starts on line {previous.line} only ends on this line: is its closing '\"' missing?"
        word = self.misspelled_keyword()
        if word: return f"Did you mean '{word}' at the start of the line?"
        if token.type in (TokenType.STRING, TokenType.TEMPLATE) and before == TokenType.ID and previous.value in ("f", "F"):
            return "A text needs no 'f' in front of it: \"x = {x}\" already fills in the value of x."
        if before == TokenType.ID and previous.value == "lambda":
            return "A function without a name starts with 'fn', like: fn(x) => x * 2"
        if token.type == TokenType.IN or token.type == TokenType.NOT and kind(1) == TokenType.IN:
            return "'in' only belongs in a loop, like: for x in items: To find out whether an array has a value, count it, " \
                   "like: len(filter(items, fn(x) => x == 5)) > 0"
        if token.type == TokenType.ID and token.value == "if" and before not in _LINE_STARTS:  # "a" if x > 2 else "b"
            return _ONE_LINE_IF_HINT
        if before == TokenType.NUMBER and token.type == TokenType.ID and token.value in ("i", "j"):
            return "A complex number is written with math.j, like: 3 + 2 * math.j (after import \"math\")"
        if before == TokenType.NUMBER and token.type == TokenType.ID:
            return "A number can't be followed by a name. To multiply, use '*', like: 2 * x"
        if token.type == TokenType.COMMA and what == token_type_text(TokenType.NEWLINE):
            start = self.pos
            while start > 0 and self.tokens[start - 1].type not in _LINE_STARTS: start -= 1
            if self.tokens[start].type == TokenType.RETURN:
                return "To return several values, put them in an array, like: return [1, 2]"
            another = kind(1) == TokenType.ID and kind(2) == TokenType.ASSIGN
            if another and self.tokens[start].type in (TokenType.MEM, TokenType.CONST):  # mem a = 1, b = 2
                return f"Make one variable on each line, like: {_KEYWORD_WORDS[self.tokens[start].type]} {self.tokens[self.pos + 1].value} = 1"
            if another and start == self.pos - 1:  # a, b = f()
                return f"Change one variable on each line, like: {previous.value} = 1. {_PICK_HINT} {previous.value} = result[0]"
        if before == TokenType.NUMBER and token.type == TokenType.COMMA and kind(1) == TokenType.NUMBER \
                and what == token_type_text(TokenType.NEWLINE):
            return "Decimal numbers are written with a point, like 3.5, and big numbers without commas, like 1000 or 1_000."
        if token.type == TokenType.ARROW:
            if self.in_condition and kind(-2) != TokenType.COMMA or before == TokenType.NUMBER \
                    or before == TokenType.ID and what == token_type_text(TokenType.COLON):
                return "For 'greater than or equal to', use '>='."
            return "A function without a name starts with 'fn', like: fn(x) => x * 2"
        if token.type == TokenType.LBRACE and what != "a value":
            return "Blocks don't use { }: end the line with ':' and indent the lines of the block."
        if what == "a value":
            if token.type == TokenType.DIV and kind(1) == TokenType.MUL: return "Comments start with // or #, like: // a note"
            if before == kind(-2) and before in (TokenType.PLUS, TokenType.MINUS):
                sign = before.value
                return f"There is no '{sign}{sign}' in BranLang. To change a number by 1, use '{sign}=', like: x {sign}= 1"
            if before == TokenType.RETURN: return "Like: return x (or return null to leave the function without a value)"
            if token.type == TokenType.NEWLINE and kind(1) == TokenType.INDENT and before in _ARITHMETIC:
                return "A calculation can't go on to the next line. Make it shorter by storing a part of it in a variable first."
            if token.type == TokenType.FROM: return 'To use a module, write its name after import, like: import "math"'
        if what == token_type_text(TokenType.ASSIGN) and kind(-2) in (TokenType.MEM, TokenType.CONST):
            name = previous.value
            if token.type in (TokenType.LBRACKET, TokenType.DOT):
                return f"To change an item or a property, leave out '{_KEYWORD_WORDS[kind(-2)]}', like: " \
                       + (f"{name}[0] = 5" if token.type == TokenType.LBRACKET else f"{name}.size = 5")
            if token.type == TokenType.COMMA:
                at = 1
                while kind(at) in (TokenType.ID, TokenType.COMMA): at += 1
                from_array = kind(at) == TokenType.ASSIGN and kind(at + 1) in (TokenType.ID, TokenType.LBRACKET)
                return f"Make one variable on each line, like: mem {name} = 1" \
                       + (f". {_PICK_HINT} mem {name} = result[0]" if from_array else "")
            if token.type == TokenType.ID: return f"A name can't have spaces in it; use '_', like: {name}_{token.value}"
            if token.type == TokenType.EQ: return f"To store a value, use a single '=', like: mem {name} = 5"
            return f"Give it a value, like: mem {name} = {token.value if token.type == TokenType.NUMBER else 0}"
        if what == token_type_text(TokenType.ID) and token.type == TokenType.LBRACKET and before in (TokenType.MEM, TokenType.CONST):
            return f"Make one variable on each line. {_PICK_HINT} mem a = result[0]"
        if what == token_type_text(TokenType.ID) and token.type == TokenType.NUMBER:
            return "A name starts with a letter, like: x2"
        return ""
    def misspelled_keyword(self):
        """The keyword that the line's first word is a slip of, as in `wehn x > 5:` or `retunr [1, 2]`, or None."""
        start = self.pos
        while start > 0 and self.tokens[start - 1].type not in _LINE_STARTS: start -= 1
        first, second = self.tokens[start], self.tokens[min(start + 1, len(self.tokens) - 1)]
        # An error further along the line is only the keyword's fault before a ':' or in a list.
        if first.type != TokenType.ID or start == self.pos or not (
                start + 1 == self.pos or self.current_token.type == TokenType.COLON or second.type == TokenType.LBRACKET):
            return None
        for word in _STATEMENT_WORDS:  # the same letters in another order, like "mme" and "fro"
            if sorted(word) == sorted(first.value.lower()): return word
        close = difflib.get_close_matches(first.value.lower(), _STATEMENT_WORDS, n=1, cutoff=0.75)
        return close[0] if close else None
    def class_rule_error(self, message, line=None):
        raise note_location(ClassRuleError(message), line or self.current_token.line, self.file)
    def check_in_method(self, keyword):
        """'self' and 'super' need an instance: they are allowed in methods that aren't static."""
        if not self.classes: self.class_rule_error(f"Cannot use '{keyword}' outside of a class method.")
        if self.method is None: return  # directly in the class body, where class_definition refuses it
        name, is_static = self.method
        if is_static:
            self.class_rule_error(f"Cannot use '{keyword}' in static method '{name}'; static methods have no instance.")
        class_name, has_superclass = self.classes[-1]
        if keyword == "super" and not has_superclass:
            self.class_rule_error(f"Cannot use 'super' in class '{class_name}', which has no superclass.")
    def in_this_class(self, node):
        """Mark a member node as code of a class, which may use private _properties."""
        if self.classes: node.in_class = True
        return node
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
        elif token_type == TokenType.ID and self.current_token.type in _KEYWORD_WORDS:
            word = _KEYWORD_WORDS[self.current_token.type]
            before = self.tokens[self.pos - 1].type if self.pos > 0 else None
            if word == "self" and before in (TokenType.MEM, TokenType.CONST):
                self.error(f"A property of 'self' is set without '{_KEYWORD_WORDS[before]}', like: self.size = 5")
            self.error(f"Expected a name, but found '{word}', which is a reserved word of BranLang. "
                       f"Choose another name, like: my_{word}")
        else: self.expected(token_type_text(token_type))

    def skip_newlines(self):
        while self.current_token.type == TokenType.NEWLINE: self.advance()

    def parse(self):
        self.skip_newlines(); statements = []
        while self.current_token.type != TokenType.EOF:
            statements.append(self.statement()); self.skip_newlines()
        return Block(statements)
    def block(self):
        self.eat(TokenType.COLON)
        if self.current_token.type not in (TokenType.NEWLINE, TokenType.EOF):
            self.expected("the end of the line after ':'", "Write the block on the next lines, indented with spaces.")
        self.skip_newlines()  # the end of the line, and any empty lines before the block
        if self.current_token.type != TokenType.INDENT:
            if self.current_token.after_tab:
                self.error("Expected an indented block after ':', but this line starts with a tab. "
                           "Indent with spaces (four is usual), not tabs.")
            self.expected("an indented block after ':'", "Start each line of the block with spaces (four is usual).")
        self.eat(TokenType.INDENT); self.skip_newlines()
        statements = []
        while self.current_token.type != TokenType.DEDENT and self.current_token.type != TokenType.EOF:
            statements.append(self.statement()); self.skip_newlines()
        if self.current_token.type == TokenType.DEDENT: self.eat(TokenType.DEDENT)
        return Block(statements)
    def statement(self):
        line = self.current_token.line
        try: node = self._statement()
        except RecursionError:  # e.g. thousands of brackets inside each other
            raise note_location(ParserError(RECURSION_MESSAGE), line, self.file) from None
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
        if token_type == TokenType.RETURN: return self.return_statement()
        if token_type == TokenType.THROW: self.eat(TokenType.THROW); return Throw(self.expression())
        if token_type in (TokenType.OTHERWISE, TokenType.CATCH):
            self.extra_text_error(self.pos)
            word, opener = ("otherwise", "when") if token_type == TokenType.OTHERWISE else ("catch", "try")
            self.error(f"'{word}' has no '{opener}' that it belongs to. It must come right after the block of "
                       f"a '{opener}', and start at the same column as that '{opener}'.")
        start = self.pos
        try:
            expr = self.expression()
        except ParserError:
            self.foreign_keyword_hint(start)
            self.extra_text_error(start)
            raise
        # `while (x < 5):` parses as a call followed by ':', which is never valid.
        if isinstance(expr, FnCall) and self.current_token.type == TokenType.COLON:
            self.foreign_keyword_hint(start)
        if isinstance(expr, (VarAssign, MemberAssign, MemberCompoundAssign, FnCall)): return expr
        self.foreign_keyword_hint(start)
        self.extra_text_error(start)
        if self.current_token.type not in _LINE_STARTS + (TokenType.EOF,): self.expected("the end of the line")
        message = "A value on its own does nothing. To print it, use show(...), like: show(1 + 2)"
        if self.in_function and not self.in_init: message += ". To give it back from the function, use return, like: return 1 + 2"
        if isinstance(expr, Ask): message = 'Keep the answer in a variable, like: mem name = ask("Your name? ")'
        raise note_location(ParserError(message), self.tokens[start].line, self.file)

    def extra_text_error(self, start):
        """Something left over after a complete statement: `mem x = 5 cm` or `show((1 + 2)))`."""
        if start > 0 and self.tokens[start - 1].type not in _LINE_STARTS:
            self.pos, self.current_token = start, self.tokens[start]
            self.expected("the end of the line")

    def foreign_keyword_hint(self, start):
        """A statement that failed to parse and starts with `if`, `let`, `while`, `def`...
        gets an error that names the BranLang word to use instead."""
        token = self.tokens[start]
        if token.type == TokenType.ID and token.value in FOREIGN_KEYWORD_HINTS:
            after = self.tokens[start + 1] if start + 1 < len(self.tokens) else None
            next_name = after.value if after is not None and after.type == TokenType.ID else None
            if token.value == "if" and start > 0 and self.tokens[start - 1].type not in _LINE_STARTS:  # mem w = "a" if x > 2 else "b"
                raise note_location(ParserError(_ONE_LINE_IF_HINT), token.line, self.file)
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
        if self.current_token.type != TokenType.ID: self.expected("a name for the error after 'catch'", "Like: catch e:")
        error_var_node = VarAccess(self.current_token)
        self.eat(TokenType.ID); catch_block = self.block(); return TryCatch(try_block, error_var_node, catch_block)

    def import_statement(self):
        self.eat(TokenType.IMPORT)
        self.skip_newlines()
        if self.current_token.type != TokenType.STRING:
            self.expected("a name in double quotes after 'import'", 'Like: import "math"')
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
        if self.current_token.type != TokenType.LPAREN: self.expected("'(' after 'show'", 'Like: show("hi")')
        self.eat(TokenType.LPAREN)
        if self.current_token.type != TokenType.RPAREN:
            expressions.append(self.expression())
            while self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA); expressions.append(self.expression())
        self.eat(TokenType.RPAREN); return Show(expressions)
    def condition(self, example, end):
        """The condition of a `when` or `loop`. `when x = 3:` would change x, so '=' is refused where its value is
        the condition itself; `loop ((line = next()) != null):` compares it, and is fine."""
        line = self.current_token.line
        outer, self.in_condition = self.in_condition, True
        node = self.expression()
        if self.current_token.type != end: self.expected(token_type_text(end))
        self.in_condition = outer
        if stores_value(node):
            raise note_location(ParserError("A single '=' stores a value, so it can't be used as a condition. "
                                            f"To compare, use '==', like: {example}"), line, self.file)
        return node
    def when_statement(self):
        self.eat(TokenType.WHEN); condition = self.condition("when x == 3:", TokenType.COLON); true_block = self.block()
        false_block = None; self.skip_newlines()
        if self.current_token.type == TokenType.OTHERWISE:
            self.advance()
            if self.current_token.type == TokenType.WHEN:
                # A block with just this `when`, so an error in its condition reports its own line.
                false_block = Block([self.statement()])
            else:
                if self.current_token.type not in (TokenType.COLON, *_LINE_STARTS, TokenType.EOF):
                    self.expected("':' after 'otherwise'", "To check another condition, write: otherwise when x < 3:")
                false_block = self.block()
        return When(condition, true_block, false_block)
    def loop_statement(self):
        self.eat(TokenType.LOOP)
        if self.current_token.type != TokenType.LPAREN: self.expected("'(' after 'loop'", "Like: loop (x < 5):")
        self.eat(TokenType.LPAREN); condition = self.condition("loop (x == 3):", TokenType.RPAREN); self.eat(TokenType.RPAREN); body = self.loop_body(); return Loop(condition, body)
    def for_statement(self):
        self.eat(TokenType.FOR); var_name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        if self.current_token.type == TokenType.IN:
            self.eat(TokenType.IN)
            # `for i in 0..5:`, where the lexer reads 0. and .5, and `for i in 1:5:`
            if self.current_token.type == TokenType.NUMBER and (
                    self.peek_type() in (TokenType.DOT, TokenType.NUMBER) or self.peek_type() == TokenType.COLON
                    and self.tokens[self.pos + 2].type not in (TokenType.NEWLINE, TokenType.EOF)):
                self.error(_COUNT_MESSAGE)
            iterable = self.expression()
            if self.current_token.type == TokenType.TO: self.error(_COUNT_MESSAGE)
            body = self.loop_body(); return ForEach(var_name_node, iterable, body)
        elif self.current_token.type == TokenType.FROM:
            self.eat(TokenType.FROM); start = self.expression(); self.eat(TokenType.TO); end = self.expression(); step = Number(Token(TokenType.NUMBER, 1))
            if self.current_token.type == TokenType.STEP: self.eat(TokenType.STEP); step = self.expression()
            body = self.loop_body(); return For(var_name_node, start, end, step, body)
        elif self.current_token.type == TokenType.COMMA:  # for name, value in things:
            self.expected("'in' or 'from' after the loop variable",
                          "A loop has one variable. For the names in an object: for name in things: and then things[name]. "
                          "For the positions in an array: for i in range(len(items)): and then items[i].")
        else: self.expected("'in' or 'from' after the loop variable", "Like: for i from 1 to 10: or for item in items:")
    def return_statement(self):
        if self.in_init:
            self.class_rule_error("Cannot return a value from 'init'; it always returns the new instance.")
        self.eat(TokenType.RETURN); return Return(self.expression())
    def class_definition(self):
        self.eat(TokenType.CLASS)
        name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        superclass = None
        if self.current_token.type == TokenType.LPAREN:
            self.eat(TokenType.LPAREN)
            superclass = VarAccess(self.current_token); self.eat(TokenType.ID)
            if superclass.name == name_node.name:
                self.class_rule_error(f"Class '{superclass.name}' can't inherit from itself.")
            if self.current_token.type == TokenType.COMMA: self.expected("')'", "A class can only have one parent class.")
            self.eat(TokenType.RPAREN)
        elif self.current_token.type not in (TokenType.COLON, TokenType.NEWLINE, TokenType.EOF):
            self.expected("':'", f"To build a class on another one, write that one in brackets, like: class {name_node.name}(Parent):")
        outer, self.in_class_body = self.in_class_body, True
        self.classes.append((name_node.name, superclass is not None))
        body = self.block()
        self.classes.pop()
        self.in_class_body = outer
        seen = set()
        for stmt in body.statements:
            if not isinstance(stmt, FnDef):
                raise note_location(ParserError(
                    f"Only methods (fn ...) are allowed in the body of class '{name_node.name}'."), stmt.line, self.file)
            name = stmt.name_node.name
            if name in seen: self.class_rule_error(f"Method '{name}' is defined twice in class '{name_node.name}'.", stmt.line)
            if name == "init" and stmt.is_static:
                self.class_rule_error(f"The constructor 'init' of class '{name_node.name}' cannot be static.", stmt.line)
            seen.add(name)
        return ClassDef(name_node, superclass, body.statements)
    def static_method(self):
        if not self.in_class_body: self.error("'static' can only be used on methods inside a class body.")
        self.eat(TokenType.STATIC)
        if self.current_token.type != TokenType.FN: self.expected("'fn' after 'static'")
        return self.fn_definition(is_static=True)
    def fn_definition(self, is_static=False):
        self.eat(TokenType.FN); name_node = VarAccess(self.current_token); self.eat(TokenType.ID)
        params = self.fn_params()
        if self.current_token.type == TokenType.ARROW:
            self.error("Expected ':', but found '=>'. A function with a name has a block: end this line with ':' "
                       "and write the next line indented, like: return x * 2")
        if self.current_token.type == TokenType.ASSIGN:
            self.expected("':'", f"A function that fits on one line is written like: mem {name_node.name} = fn(x) => x * 2")
        outer, self.in_class_body = self.in_class_body, False  # 'static' isn't allowed inside a method body
        outer_loops, self.loop_depth = self.loop_depth, 0  # a loop around the definition doesn't count
        outer_function, self.in_function = self.in_function, True
        outer_method, outer_init = self.method, self.in_init
        if outer: self.method = (name_node.name, is_static)  # directly in a class body
        self.in_init = outer and name_node.name == "init" and not is_static
        body = self.block()
        self.in_class_body, self.loop_depth, self.in_function = outer, outer_loops, outer_function
        self.method, self.in_init = outer_method, outer_init
        node = FnDef(name_node, params, body)
        node.is_static = is_static
        return node
    def fn_params(self):
        self.eat(TokenType.LPAREN); params = []
        if self.current_token.type == TokenType.SELF:
            self.expected("')' or the name of an input", "Leave 'self' out of the brackets: a method knows it already, like: fn init(size):")
        if self.current_token.type == TokenType.ID:
            params.append(VarAccess(self.current_token)); self.eat(TokenType.ID)
            while self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA); params.append(VarAccess(self.current_token)); self.eat(TokenType.ID)
        if self.current_token.type == TokenType.ASSIGN:
            self.expected("')'", "An input can't have a value of its own here: leave out the '=' and give the value in every call.")
        self.eat(TokenType.RPAREN); return params
    def lambda_expression(self):
        token = self.current_token; self.eat(TokenType.FN)
        params = self.fn_params()
        if self.current_token.type != TokenType.ARROW: self.expected("'=>' after the parameters of an anonymous function", "Like: fn(x) => x * 2")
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
            if isinstance(left, MemberAccess): return self.in_this_class(MemberAssign(left.callee, left.member, right))
            self.error("Only a variable, an object property or an array item can be given a value with '='. "
                       "To compare two values, use '=='.")
        if self.current_token.type in COMPOUND_OPS:
            tok = self.current_token; self.advance()
            op = Token(COMPOUND_OPS[tok.type], tok.value[:-1], tok.line, tok.col)
            right = self.assignment()
            if isinstance(left, VarAccess): return VarAssign(left, BinOp(left, op, right))
            if isinstance(left, MemberAccess): return self.in_this_class(MemberCompoundAssign(left.callee, left.member, op, right))
            self.error(f"Only a variable, an object property or an array item can be changed with '{tok.value}'.")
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
        if self.current_token.type in _COMPARISONS:
            op = self.current_token
            self.eat(op.type)
            node = BinOp(node, op, self.term())
            if self.current_token.type in _COMPARISONS: self.chained_comparison_error(op, self.current_token)
        return node
    def chained_comparison_error(self, first, second):
        """2 < x < 5 would compare the answer of 2 < x with 5. (Brackets say that this is wanted.)"""
        message = ("Comparisons can't be chained. Join two comparisons with '&&' (and), "
                   f"like: a {first.value} b && b {second.value} c")
        if second.type in (TokenType.EQ, TokenType.NE):
            message += f". To compare the answer of the first one, use brackets, like: (a {first.value} b) {second.value} c"
        self.error(message)

    def term(self):
        node = self.factor()
        while self.current_token.type in (TokenType.PLUS, TokenType.MINUS): op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.factor())
        return node
    def factor(self):
        node = self.unary()
        while self.current_token.type in (TokenType.MUL, TokenType.DIV, TokenType.MOD): op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.unary())
        return node
    def unary(self):
        """A sign in front is worked out after a power, as in school: -x ** 2 is -(x ** 2)."""
        if self.current_token.type in (TokenType.PLUS, TokenType.MINUS): op = self.current_token; self.eat(op.type); return UnaryOp(op, self.unary())
        return self.power()
    def power(self):
        node = self.call()
        if self.current_token.type == TokenType.POW: op = self.current_token; self.eat(op.type); node = BinOp(node, op, self.unary())  # 2 ** -1
        return node
    def call(self):
        node = self.primary()
        while True:
            if self.current_token.type == TokenType.LPAREN:
                node = FnCall(callee=node, args=self.call_arguments())
            elif self.current_token.type == TokenType.LBRACKET:
                self.eat(TokenType.LBRACKET)
                if self.current_token.type == TokenType.COLON: self.expected("a value", _PART_HINT)  # a[:3]
                index_expr = self.expression()
                if self.current_token.type == TokenType.COLON: self.expected("']'", _PART_HINT)
                if self.current_token.type == TokenType.COMMA:
                    self.expected("']'", "Put a comma between two arrays, like: [[1, 2], [3, 4]]" if isinstance(node, (ArrayLiteral, Number))
                                  else "To pick an item from a row, use two pairs of brackets, like: a[0][1]")
                self.eat(TokenType.RBRACKET)
                node = self.in_this_class(MemberAccess(callee=node, member=index_expr))
            elif self.current_token.type == TokenType.DOT:
                self.eat(TokenType.DOT); member_token = self.current_token; self.eat(TokenType.ID)
                member_as_string_node = String(Token(TokenType.STRING, member_token.value))
                node = self.in_this_class(MemberAccess(callee=node, member=member_as_string_node))
            else: break
        return node
    def call_arguments(self):
        self.eat(TokenType.LPAREN); args = []
        if self.current_token.type != TokenType.RPAREN:
            while self.current_token.type != TokenType.RPAREN:
                if self.current_token.type in _LINE_STARTS + (TokenType.EOF,): self.expected("')'")
                if self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA); continue  # Skip extra/trailing commas
                args.append(self.expression())
                if self.current_token.type not in _LINE_STARTS + (TokenType.EOF, TokenType.COMMA, TokenType.RPAREN):
                    self.expected("',' or ')'")
        self.eat(TokenType.RPAREN)
        return args
    def primary(self):
        token = self.current_token
        if token.type == TokenType.FN: return self.lambda_expression()
        if token.type == TokenType.SELF: self.check_in_method("self"); self.advance(); return SelfNode(token)
        if token.type == TokenType.SUPER:
            self.check_in_method("super"); self.advance(); self.eat(TokenType.DOT)
            method_token = self.current_token; self.eat(TokenType.ID)
            return SuperAccess(token, method_token.value)
        if token.type == TokenType.NEW:
            # 'new' Name(args) or 'new' module.Name(args); further postfix ops apply to the instance.
            self.advance()
            target = VarAccess(self.current_token); self.eat(TokenType.ID)
            while self.current_token.type == TokenType.DOT:
                self.eat(TokenType.DOT); member_token = self.current_token; self.eat(TokenType.ID)
                target = self.in_this_class(MemberAccess(target, String(Token(TokenType.STRING, member_token.value))))
            if self.current_token.type != TokenType.LPAREN: self.expected("'(' after the class name", "Like: new Dog()")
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
                    if is_indented and self.current_token.type == TokenType.DEDENT and self.peek_type() == TokenType.RBRACE:
                        self.advance()  # a comma after the last value: say that '}' was found, not the end of a block
                    self.object_line_error(is_indented)
                    key_token = self.current_token
                    if key_token.type != TokenType.STRING:
                        self.expected("a key in double quotes in an object", 'Like: {"x": 1}')
                    self.eat(TokenType.STRING); self.eat(TokenType.COLON)
                    value_node = self.expression(); pairs[key_token.value] = value_node
                    self.skip_newlines()
                    if self.current_token.type == TokenType.COMMA: self.eat(TokenType.COMMA)
                    elif self.current_token.type == TokenType.RBRACE or (is_indented and self.current_token.type == TokenType.DEDENT): break
                    else:
                        self.object_line_error(is_indented)
                        self.expected("',' or '}' after the value in an object")
            
            self.skip_newlines()
            if is_indented:
                if self.current_token.type == TokenType.RBRACE:
                    self.error("The '}' of an object with indented lines must be on its own line, "
                               "at the same column as the line that has the '{'.")
                self.eat(TokenType.DEDENT)
            self.eat(TokenType.RBRACE)
            return ObjectLiteral(pairs)
        if token.type == TokenType.LBRACKET:
            self.eat(TokenType.LBRACKET); elements = []
            self.skip_newlines()
            while self.current_token.type != TokenType.RBRACKET:
                where = f" in the array that starts on line {token.line}" if self.current_token.line != token.line else ""
                if self.current_token.type == TokenType.EOF: self.expected("']'" + where)
                if self.current_token.type == TokenType.COMMA: self.advance(); self.skip_newlines(); continue  # extra commas are skipped
                if self.current_token.type in _NEVER_VALUES: self.expected("a value or ']'" + where)
                elements.append(self.expression())
                if self.current_token.type == TokenType.NEWLINE:
                    # The end of a line doesn't separate values: without the comma, a ']' may be what is missing.
                    self.skip_newlines()
                    if self.current_token.type not in (TokenType.COMMA, TokenType.RBRACKET):
                        self.expected(f"',' or ']' in the array that starts on line {token.line}")
                elif self.current_token.type not in (TokenType.COMMA, TokenType.RBRACKET, TokenType.EOF):
                    self.expected("',' or ']'" + where, "To make an array from another one, use map, like: map(a, fn(x) => x * 2)"
                                  if self.current_token.type == TokenType.FOR else "")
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
            start = self.pos
            self.eat(TokenType.LPAREN); node = self.expression()
            if self.current_token.type == TokenType.COMMA:
                if start > 1 and self.tokens[start - 1].type == TokenType.MOD \
                        and self.tokens[start - 2].type in (TokenType.STRING, TokenType.TEMPLATE):  # "%.2f m" % (a, b)
                    self.expected("')'", 'To put values into a text, write them in { }, like: "x = {round(x, 2)} m"')
                self.expected("')'", "An array is written with square brackets, like: [1, 2, 3]")
            self.eat(TokenType.RPAREN); return node
        if token.type in (TokenType.ASK, TokenType.ASKINT, TokenType.ASKFLOAT):
            ask_type = token.type; self.eat(ask_type); self.eat(TokenType.LPAREN)
            if self.current_token.type == TokenType.RPAREN: prompt = String(Token(TokenType.STRING, ''))
            else: prompt = self.expression()
            if self.current_token.type == TokenType.COMMA:
                word = _KEYWORD_WORDS[ask_type]
                self.expected("')'", f'{word} only takes the question, like: {word}("How many? ")'
                              + (". For a number, use askInt or askFloat." if word == "ask" else ""))
            self.eat(TokenType.RPAREN)
            num_type = 'int' if ask_type == TokenType.ASKINT else 'float' if ask_type == TokenType.ASKFLOAT else None
            return Ask(prompt, numeric_type=num_type)
        if token.type == TokenType.INDENT:
            if all(t.type == TokenType.NEWLINE for t in self.tokens[:self.pos]):
                self.error("The first line of a program can't be indented. Remove the spaces at its start.")
            self.error("This line is indented, but no block starts here. Give it the same indentation as the line before it.")
        self.expected("a value")
    def object_line_error(self, is_indented):
        """An error if the next line of an object {...} starts at another column than it must."""
        if self.current_token.type not in (TokenType.INDENT, TokenType.DEDENT): return
        if is_indented: self.error("The indented lines of an object must all start at the same column.")
        self.error("The next lines of an object must start at the same column as the line that has the '{'. "
                   "To indent them, end that line right after the '{', and put the '}' on its own line.")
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
                tokens = Lexer(source).get_tokens()
                for t in tokens:  # lines of the program: a lambda in {...} records its own
                    t.line += line - 1
                    if t.type == TokenType.TEMPLATE:
                        t.value = [p if isinstance(p, str) else (p[0], p[1] + line - 1, p[2]) for p in t.value]
                sub = Parser(tokens, file=self.file)
                sub.end_text = "the closing '}'"
                sub.classes, sub.method = self.classes, self.method
                expr = sub.expression(); sub.skip_newlines()
                if sub.current_token.type != TokenType.EOF:
                    sub.expected("the closing '}'", "BranLang has no format codes like ':.2f'. To round a number, use round, "
                                 "like: {round(x, 2)}" if sub.current_token.type == TokenType.COLON else "")
            except ClassRuleError: raise
            except BranError as e:
                raise ParserError(f"In {{{source}}} at line {line}:{col}: {e}")
            node = BinOp(node, plus, expr)
        return node


def stores_value(node):
    """Whether a condition's truth is the value that a plain '=' stores: x = 3, not (x = 3), y > 1 && (x = 3)."""
    if isinstance(node, MemberAssign): return True
    if isinstance(node, VarAssign):  # x += 1 is parsed as x = x + 1, with the same node for both x
        return not (isinstance(node.expr, BinOp) and node.expr.left is node.name_node)
    if isinstance(node, UnaryOp): return node.op.type == TokenType.NOT and stores_value(node.expr)
    if isinstance(node, BinOp) and node.op.type in (TokenType.AND, TokenType.OR, TokenType.NULL_COALESCE):
        return stores_value(node.left) or stores_value(node.right)
    return False


def callee_label(node):
    """How a called expression reads in error messages: square, math.sine, self.update, ...
    None when it has no name, like the 3 of 3(x + 1)."""
    label = _label(node)
    return None if label == "..." else label


def _label(node):
    if isinstance(node, VarAccess): return node.name
    if isinstance(node, SelfNode): return "self"
    if isinstance(node, MemberAccess) and isinstance(node.member, String):
        return f"{_label(node.callee)}.{node.member.value}"
    if isinstance(node, MemberAccess): return f"{_label(node.callee)}[...]"
    return "..."
