# lexer.py
from enum import Enum
from .common import LexerError

class TokenType(Enum):
    MEM, CONST, SHOW, FN, RETURN, WHEN, OTHERWISE, LOOP, FOR, FROM, TO, STEP, IMPORT, TRY, CATCH, NULL, BREAK, CONTINUE = 'MEM','CONST','SHOW','FN','RETURN','WHEN','OTHERWISE','LOOP','FOR','FROM','TO','STEP','IMPORT','TRY','CATCH','NULL','BREAK','CONTINUE'
    ASK, ASKINT, ASKFLOAT = 'ASK', 'ASKINT', 'ASKFLOAT'
    TRUE, FALSE, IN = 'TRUE', 'FALSE', 'IN'
    CLASS, NEW, SELF, SUPER, STATIC = 'CLASS', 'NEW', 'SELF', 'SUPER', 'STATIC'
    THROW = 'THROW'
    NOT = '!'  # also the keyword `not`
    ID, NUMBER, STRING = 'ID', 'NUMBER', 'STRING'
    PLUS, MINUS, MUL, DIV, MOD, POW = '+', '-', '*', '/', '%', '**'
    EQ, NE, LT, GT, LTE, GTE, SHOW_SHORTHAND = '==', '!=', '<', '>', '<=', '>=', '>'
    AND, OR, ASSIGN, NULL_COALESCE = '&&', '||', '=', '??'
    ARROW = '=>'
    PLUS_ASSIGN, MINUS_ASSIGN, MUL_ASSIGN, DIV_ASSIGN, MOD_ASSIGN, POW_ASSIGN = '+=', '-=', '*=', '/=', '%=', '**='
    TEMPLATE = 'TEMPLATE'  # a string with {expression} parts; value is a list of parts
    LPAREN, RPAREN, COLON, COMMA, NEWLINE = '(', ')', ':', ',', 'NEWLINE'
    LBRACKET, RBRACKET = '[', ']'
    LBRACE, RBRACE, DOT = '{', '}', '.'
    INDENT, DEDENT, EOF = 'INDENT', 'DEDENT', 'EOF'

class Token:
    after_tab = False  # True for the tokens of a line indented with a tab (for a clearer error)
    def __init__(self, type, value=None, line=0, col=0): self.type, self.value, self.line, self.col = type, value, line, col
    def __repr__(self): return f"Token({self.type.name}, {repr(self.value)})"

KEYWORDS = {
    'mem': TokenType.MEM, 'const': TokenType.CONST, 'show': TokenType.SHOW, 'fn': TokenType.FN, 'return': TokenType.RETURN, 'break': TokenType.BREAK, 'continue': TokenType.CONTINUE,
    'when': TokenType.WHEN, 'otherwise': TokenType.OTHERWISE, 'loop': TokenType.LOOP,
    'for': TokenType.FOR, 'from': TokenType.FROM, 'to': TokenType.TO, 'step': TokenType.STEP, 'import': TokenType.IMPORT,
    'try': TokenType.TRY, 'catch': TokenType.CATCH, 'ask': TokenType.ASK, 'askInt': TokenType.ASKINT, 'askFloat': TokenType.ASKFLOAT, 'null': TokenType.NULL,
    'true': TokenType.TRUE, 'false': TokenType.FALSE, 'in': TokenType.IN,
    'class': TokenType.CLASS, 'new': TokenType.NEW, 'self': TokenType.SELF, 'super': TokenType.SUPER, 'static': TokenType.STATIC,
    'not': TokenType.NOT,
    'throw': TokenType.THROW, 'yeet': TokenType.THROW,  # yeet: the Gen Z spelling of throw
}

# Escape sequences allowed in strings. \{ and \} give literal braces.
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '"': '"', '\\': '\\', '{': '{', '}': '}'}

# What to type instead of a character that BranLang doesn't use.
_QUOTES_HINT = 'Text goes in straight double quotes, like: "hello"'
CHARACTER_HINTS = {
    **dict.fromkeys("'`\u2018\u2019\u201c\u201d\u201e\u00ab\u00bb", _QUOTES_HINT),
    '?': "To choose between two values, use a 'when' block, like: when x > 0: and 'otherwise:' below it.",
    ';': "Lines don't end with ';' in BranLang: leave it out.",
    '^': "For powers, use '**', like: x ** 2",
    '&': "For 'and', use '&&'.", '|': "For 'or', use '||'.",
    '\u00d7': "To multiply, use '*'.", '\u00b7': "To multiply, use '*'.", '\u00f7': "To divide, use '/'.",
    '\u2212': "For minus, use the '-' key.", '\u2013': "For minus, use the '-' key.",
    '\u2264': "Use '<='.", '\u2265': "Use '>='.", '\u2260': "Use '!='.",
    '\u00b2': "For powers, use '**', like: x ** 2", '\u00b3': "For powers, use '**', like: x ** 3",
    '\u00a0': "It is a special space, often copied from a web page: replace it with an ordinary one.",
}

# Two- and three-character operators, longest first.
OPERATORS = [
    ('**=', TokenType.POW_ASSIGN), ('**', TokenType.POW),
    ('+=', TokenType.PLUS_ASSIGN), ('-=', TokenType.MINUS_ASSIGN), ('*=', TokenType.MUL_ASSIGN),
    ('/=', TokenType.DIV_ASSIGN), ('%=', TokenType.MOD_ASSIGN),
    ('==', TokenType.EQ), ('=>', TokenType.ARROW), ('!=', TokenType.NE), ('<=', TokenType.LTE), ('>=', TokenType.GTE),
    ('&&', TokenType.AND), ('||', TokenType.OR), ('??', TokenType.NULL_COALESCE),
]

class Lexer:
    def __init__(self, text):
        self.text, self.pos, self.line, self.col = text, 0, 1, 1
        self.current_char = self.text[self.pos] if self.pos < len(self.text) else None
        self.indent_stack = [0]
        self.long_text_line = None  # where a text that goes over several lines starts, if there was one
        if self.current_char == '\n': self.line += 1  # advance() counts a line on reaching its '\n'

    def advance(self):
        self.pos += 1
        if self.pos > len(self.text) - 1: self.current_char = None
        else:
            self.current_char = self.text[self.pos]
            if self.current_char == '\n': self.line += 1; self.col = 0
            else: self.col += 1

    def peek(self):
        peek_pos = self.pos + 1
        if peek_pos > len(self.text) - 1: return None
        return self.text[peek_pos]

    def char_at(self, offset):
        i = self.pos + offset
        return self.text[i] if i < len(self.text) else ''

    def number(self):
        """Numbers: 42, 3.14, .5, scientific notation (2e-6, 6.02E23) and
        underscores between digits for readability (1_000_000)."""
        result, is_float = '', False
        line, col = self.line, self.col
        while self.current_char is not None and (self.current_char.isdecimal() or self.current_char == '.'
                                                 or (self.current_char == '_' and self.char_at(1).isdecimal() and result)):
            if self.current_char == '.':
                if is_float: break
                is_float = True
            if self.current_char != '_': result += self.current_char
            self.advance()
        # Exponent: e or E, an optional sign, then digits. ("2e" alone is not an exponent.)
        if self.current_char in ('e', 'E') and (self.char_at(1).isdecimal() or
                                                (self.char_at(1) in '+-' and self.char_at(2).isdecimal())):
            result += 'e'; self.advance()
            if self.current_char in '+-': result += self.current_char; self.advance()
            while self.current_char is not None and self.current_char.isdecimal():
                result += self.current_char; self.advance()
            is_float = True
        if is_float: return float(result)
        try: return int(result)
        except ValueError:  # Python's limit on the digits it converts
            raise LexerError(f"This whole number has too many digits (the most is 4300) at line {line}:{col}") from None

    def string(self):
        """Read a string literal. Returns a plain str, or a list of parts when the
        string contains {expression} interpolations: each part is either a str or
        a tuple (expression source, line, col)."""
        start_line, start_col = self.line, self.col
        self.advance()
        parts, text = [], ''
        while True:
            c = self.current_char
            if c is None:
                hint = "Its closing '\"' is missing."
                if self.long_text_line is not None:  # a quote missing further up pairs up all later ones wrongly
                    hint = f"A '\"' is missing, maybe on line {self.long_text_line}: the text that starts there goes over several lines."
                raise LexerError(f"Unterminated string starting at line {start_line}:{start_col}. {hint}")
            if c == '"':
                if self.line > start_line and self.long_text_line is None: self.long_text_line = start_line
                self.advance(); break
            if c == '\\':
                line, col = self.line, self.col
                self.advance(); e = self.current_char
                if e is None or e not in ESCAPES:
                    raise LexerError(f"Unknown escape sequence '\\{e or ''}' at line {line}:{col}")
                text += ESCAPES[e]; self.advance(); continue
            if c == '{':
                line, col = self.line, self.col
                self.advance()
                source = self.interpolation_source(line, col)
                if not source.strip(): raise LexerError(f"Empty {{}} in string at line {line}:{col}")
                if text: parts.append(text); text = ''
                parts.append((source.strip(), line, col))
                continue
            text += c; self.advance()
        if not parts: return text
        if text: parts.append(text)
        return parts

    def interpolation_source(self, line, col):
        """Collect the source of an {expression} up to its closing brace. Braces
        and string literals inside the expression are allowed."""
        source, depth = '', 0
        while True:
            c = self.current_char
            if c is None: raise LexerError(f"Unclosed '{{' in string at line {line}:{col}")
            if c == '"':
                source += c; self.advance()
                while self.current_char is not None and self.current_char != '"':
                    if self.current_char == '\\': source += self.current_char; self.advance()
                    if self.current_char is None: break
                    source += self.current_char; self.advance()
                if self.current_char is None: raise LexerError(f"Unclosed '{{' in string at line {line}:{col}")
                source += '"'; self.advance(); continue
            if c == '{': depth += 1
            elif c == '}':
                if depth == 0: self.advance(); return source
                depth -= 1
            source += c; self.advance()

    def identifier(self):
        result = ''
        while self.current_char is not None and (self.current_char.isalnum() or self.current_char == '_'): result += self.current_char; self.advance()
        return result

    def match_operator(self, tokens):
        for text, token_type in OPERATORS:
            if self.text.startswith(text, self.pos):
                tokens.append(Token(token_type, text, self.line, self.col))
                for _ in text: self.advance()
                return True
        return False

    def get_tokens(self):
        tokens, tab_lines = [], set()
        open_brackets = []  # the '[' and '{' that are open, to know when a line is inside an array
        while self.current_char is not None:
            if self.col == 1:
                if self.current_char == '\n': self.advance(); continue
                current_indent = 0
                while self.current_char == ' ': current_indent += 1; self.advance()
                if self.current_char == '\t':
                    tab_lines.add(self.line)
                    after = 0
                    while self.char_at(after) and self.char_at(after) in ' \t\r': after += 1
                    if self.char_at(after) in ('\n', '#') or (self.char_at(after) + self.char_at(after + 1)) == '//':
                        for _ in range(after): self.advance()  # a blank or comment-only line, as below
                # Blank and comment-only lines (# or //) are skipped entirely:
                # they don't affect indentation or emit NEWLINE tokens.
                is_comment = self.current_char == '#' or (self.current_char == '/' and self.peek() == '/')
                if is_comment or self.current_char in ('\n', '\r'):
                    while self.current_char is not None and self.current_char != '\n': self.advance()
                    if self.current_char == '\n': self.advance()
                    continue
                # Inside [...] the lines of an array may start at any column.
                if self.current_char is not None and '[' not in open_brackets:
                    levels = list(self.indent_stack)
                    if current_indent > self.indent_stack[-1]: self.indent_stack.append(current_indent); tokens.append(Token(TokenType.INDENT, None, self.line))
                    while current_indent < self.indent_stack[-1]: self.indent_stack.pop(); tokens.append(Token(TokenType.DEDENT, None, self.line))
                    if current_indent != self.indent_stack[-1]: raise LexerError(
                        f"Indentation error at line {self.line}: this line starts with {current_indent} space{'s' if current_indent != 1 else ''}, "
                        f"but the lines above it start with {' or '.join(map(str, levels))}. Lines of the same block start at the same column.")
            if self.current_char is None: break
            if self.col == 1 and self.current_char == '>':
                tokens.append(Token(TokenType.SHOW_SHORTHAND, '>', self.line, self.col)); self.advance(); continue
            if self.current_char in ' \t\r': self.advance(); continue
            if self.current_char == '#':
                while self.current_char is not None and self.current_char != '\n': self.advance()
                continue
            if self.current_char == '/' and self.peek() == '/':
                while self.current_char is not None and self.current_char != '\n': self.advance()
                continue

            # A token's line is taken before reading it: reading a word that ends the line moves on to the
            # '\n', and advance() counts the next line there (so `break` alone on line 2 said line 3).
            start_line = self.line
            if self.current_char.isdecimal() or (self.current_char == '.' and self.peek() and self.peek().isdecimal()): tokens.append(Token(TokenType.NUMBER, self.number(), start_line, self.col))
            elif self.current_char.isalpha() or self.current_char == '_':
                id_str = self.identifier()
                # After '.', a word is a member name even if it is a keyword (e.g. plot.show()).
                after_dot = bool(tokens) and tokens[-1].type == TokenType.DOT
                token_type = TokenType.ID if after_dot else KEYWORDS.get(id_str, TokenType.ID); tokens.append(Token(token_type, id_str if token_type == TokenType.ID else None, start_line, self.col))
            elif self.current_char == '"':
                line, col = self.line, self.col; value = self.string()
                tokens.append(Token(TokenType.TEMPLATE if isinstance(value, list) else TokenType.STRING, value, line, col))
            elif self.current_char == '\n':
                # advance() counts a line on reaching '\n', so this newline ends line self.line - 1.
                tokens.append(Token(TokenType.NEWLINE, '\n', max(self.line - 1, 1), self.col)); self.advance()
            elif self.match_operator(tokens): pass
            elif self.current_char in ('{', '}', '.', '[', ']', '+', '-', '*', '/', '%', '<', '>', '=', '(', ')', ':', ',', '!'):
                if self.current_char in '[{': open_brackets.append(self.current_char)
                elif self.current_char in ']}' and open_brackets: open_brackets.pop()
                tokens.append(Token(TokenType(self.current_char), self.current_char, self.line, self.col)); self.advance()
            else:
                hint = CHARACTER_HINTS.get(self.current_char, "")
                if self.long_text_line is not None:  # a missing quote turns the text after it into code
                    hint = (f"Maybe a '\"' is missing on line {self.long_text_line}: the text that starts there "
                            f"goes over several lines. {hint}").rstrip()
                raise LexerError(f"Unexpected character '{self.current_char}' at line {self.line}:{self.col}" + (f". {hint}" if hint else ""))
        for token in tokens:
            if token.line in tab_lines: token.after_tab = True
        last_line = tokens[-1].line if tokens else 1  # so "the end of the program" has a line in errors
        while len(self.indent_stack) > 1: self.indent_stack.pop(); tokens.append(Token(TokenType.DEDENT, None, last_line))
        tokens.append(Token(TokenType.EOF, None, last_line))
        return tokens