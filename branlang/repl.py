# repl.py - interactive BranLang prompt: python branlang.py (no file)
import sys
from .lexer import Lexer, Token, TokenType
from .parser_ast import Parser, Block, FnCall, VarAccess
from .common import BranError, LexerError, ParserError, MEMORY_MESSAGE, NOT_UTF8_MESSAGE, allow_deep_recursion, describe, to_text

PROMPT, CONTINUE_PROMPT = "bran> ", "...   "
def help_text():
    from .extensions import INSTALLED
    return HELP.replace("{command}", "branlang" if INSTALLED else "python branlang.py")


HELP = """Type a line of BranLang and press Enter. Some things to try:
  2 + 3 * 4                    the value of an expression is shown
  mem r = 2.5                  make a variable
  show("area:", 3.14 * r ** 2)
  import "math"                then math.sin(1), math.pi, ...
A line that ends in ':' starts a block: indent the next lines, and finish with an empty line.
To run a file, leave the prompt first (exit), then: {command} my_file.bl
Tutorial and reference: docs/TUTORIAL.md and docs/LANGUAGE.md, or https://github.com/Brayowekesa/branlang"""
ECHO = "__repl_echo"  # built-in the REPL adds to print the value of an expression
OPENERS = {TokenType.LPAREN: ")", TokenType.LBRACKET: "]", TokenType.LBRACE: "}"}
CLOSERS = {TokenType.RPAREN, TokenType.RBRACKET, TokenType.RBRACE}


def echo(args):
    """Print a value typed at the prompt (nothing for null, like Python)."""
    if args and args[0] is not None:
        print(to_text(args[0]))


def echo_call(expr):
    node = FnCall(VarAccess(Token(TokenType.ID, ECHO)), [expr])
    node.line, node.file = getattr(expr, 'line', 1), None
    return node


def parse_input(source):
    """Parse REPL input. A bare expression (`1 + 2`, `x`) or a trailing function
    call (`sort(nums)`) is wrapped so its value is printed."""
    tokens = Lexer(source).get_tokens()
    try:
        tree = Parser(tokens).parse()
    except ParserError as error:
        # Statements reject standalone expressions; at the prompt they show their value.
        parser = Parser(tokens)
        try:
            parser.skip_newlines()
            expr = parser.expression()
            parser.skip_newlines()
        except (BranError, RecursionError):
            raise error
        if parser.current_token.type != TokenType.EOF:
            raise error
        expr.line = 1
        return Block([echo_call(expr)])
    if tree.statements and isinstance(tree.statements[-1], FnCall):
        tree.statements[-1] = echo_call(tree.statements[-1])
    return tree


def needs_more(source):
    """What an input needs on its next lines: the sign that closes an open [ or { or string. "" when it is complete.
    Also "" after an open (: what is inside it can't go on to the next line, so the parser says what is wrong."""
    try:
        tokens = Lexer(source).get_tokens()
    except LexerError as e:
        return '"' if str(e).startswith("Unterminated string") else "}" if str(e).startswith("Unclosed '{'") else ""
    waiting = []
    for token in tokens:
        if token.type in OPENERS: waiting.append(OPENERS[token.type])
        elif token.type in CLOSERS:
            if not waiting: return ""  # one too many: an error, whatever comes next
            waiting.pop()
    return waiting[-1] if waiting and waiting[-1] != ")" else ""


def opens_block(line):
    """Whether a line ends in ':' (not counting a comment after it), so an indented block follows."""
    try:
        tokens = [t for t in Lexer(line).get_tokens()
                  if t.type not in (TokenType.NEWLINE, TokenType.DEDENT, TokenType.EOF)]
    except LexerError:
        return False
    return bool(tokens) and tokens[-1].type == TokenType.COLON


class Session:
    """Keeps variables, functions and classes between inputs."""
    def __init__(self, engine='vm'):
        self.engine = engine
        allow_deep_recursion()  # as in cli.run
        if engine == 'vm':
            from .vm import VM, Compiler
            from .bytecode import NativeFunction
            self.compile = lambda tree: Compiler().compile(tree)
            self.vm = VM(self.compile(Block([])))
            self.vm.globals[ECHO] = NativeFunction(ECHO, echo)
        else:
            from .interpreter import Interpreter, BuiltInFunction
            self.interpreter = Interpreter()
            self.interpreter.globals.define(ECHO, BuiltInFunction(ECHO, echo), is_constant=True)

    def defines(self, name):
        return name in (self.vm.globals if self.engine == 'vm' else self.interpreter.globals.values)

    def execute(self, source):
        tree = parse_input(source + "\n")  # so that a mistake is at "the end of the line", not of "the program"
        if self.engine == 'vm':
            self.vm.reset(self.compile(tree))
            self.vm.run()
        else:
            self.interpreter.interpret(tree)


def read_input(interactive):
    """Read one complete input (several lines for blocks). Returns None at end of input."""
    def read(prompt):
        if interactive:
            return input(prompt)
        line = sys.stdin.readline()
        if not line:
            raise EOFError
        return line.rstrip('\n')

    lines = [read(PROMPT)]
    # A line ending in ':' opens a block: keep reading until an empty line.
    in_block = opens_block(lines[0])
    while True:
        source = '\n'.join(lines)
        if not in_block and not needs_more(source):
            return source
        try:
            line = read(CONTINUE_PROMPT)
        except EOFError:
            return source
        if not line.strip():
            sign = needs_more(source)
            if in_block and not sign:
                return source
            if interactive and sign:  # or a forgotten ] would swallow every next line, also exit
                print(f"(Still waiting for {sign} to finish this. Type it, or press Ctrl+C to start again.)")
        lines.append(line)


def main(engine='vm'):
    if sys.stdin is None: return  # started with it closed (`<&-`)
    interactive = sys.stdin.isatty()
    if interactive:
        try:
            import readline  # noqa: F401  (arrow keys and history, where available)
        except ImportError:
            pass
        from .version import VERSION
        print(f"BranLang {VERSION} REPL ({engine} engine). Blocks end with an empty line. Type help for help, exit to quit.")
    session = Session(engine)
    while True:
        try:
            source = read_input(interactive)
        except EOFError:
            if interactive: print()
            return
        except KeyboardInterrupt:
            print("\n(cancelled)")
            continue
        except UnicodeDecodeError:
            print(f"BranLang Error: {NOT_UTF8_MESSAGE}", file=sys.stderr)
            if interactive: continue
            sys.exit(1)  # a file or pipe: where the next line starts is not known
        if not source.strip():
            continue
        if source.strip() in ('exit', 'quit') or (source.strip() in ('exit()', 'quit()')
                                                  and not session.defines(source.strip()[:-2])):
            return
        if source.strip() in ('help', 'help()') and not session.defines('help'):
            print(help_text())
            continue
        try:
            session.execute(source)
        except BranError as e:
            print(describe(e), file=sys.stderr)
        except RecursionError:
            print("BranLang Error: Maximum recursion depth exceeded.", file=sys.stderr)
        except MemoryError:
            print(MEMORY_MESSAGE, file=sys.stderr)
        except KeyboardInterrupt:
            print("\n(interrupted)")
        for stream in (sys.stdout, sys.stderr):
            if stream is not None: stream.flush()  # (None: started with it closed, e.g. `>&-`)
