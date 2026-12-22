# branlang/cli.py - the command line: `python branlang.py`, `python -m branlang` and the `branlang` command.
#   run(source) runs BranLang source code; main() reads the command line; ide_main() starts the web IDE.
import os
import sys
from .lexer import Lexer, LexerError
from .parser_ast import Parser, ParserError
from .interpreter import Interpreter, InterpreterError
from .vm import Compiler, VM, VMError
from .common import BranError, allow_deep_recursion, describe, MEMORY_MESSAGE, RECURSION_MESSAGE

ENGINES = ('ast', 'vm')
# Default engine; override with --ast / --vm or the BRANLANG_ENGINE env var.
DEFAULT_ENGINE = os.environ.get('BRANLANG_ENGINE', 'vm')

def run(source_code, stdin_text=None, engine=None, disassemble=False):
    engine = engine or DEFAULT_ENGINE
    if engine not in ENGINES:
        raise ValueError(f"Unknown engine '{engine}' (expected one of {ENGINES})")
    from . import stdlib
    stdlib.reset_run_state()
    allow_deep_recursion()  # parsing and compiling a long or deeply nested expression recurses too
    try:
        lexer = Lexer(source_code)
        tokens = lexer.get_tokens()
        parser = Parser(tokens)
        ast = parser.parse()
        if engine == 'vm' or disassemble:
            script = Compiler().compile(ast)
            if disassemble:
                from .bytecode import disassemble as dis
                dis(script); return
            VM(script, stdin_text=stdin_text).run()
        else:
            Interpreter(stdin_text=stdin_text).interpret(ast)
    except RecursionError:
        e = InterpreterError(RECURSION_MESSAGE)
        print(f"BranLang Error: {e}", file=sys.stderr); raise e
    except (LexerError, ParserError, InterpreterError, VMError) as e:
        print(describe(e), file=sys.stderr)
        raise

def run_file(filename, stdin_text=None, engine=None, disassemble=False):
    try:
        with open(filename, 'r', encoding='utf-8-sig') as f:  # -sig: Notepad may add a BOM
            source_code = f.read()
    except FileNotFoundError:
        print(f"Error: File not found '{filename}'", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError) as e:
        from .natives import file_problem
        print(f"Error: Cannot run '{filename}': {file_problem(e, filename)}", file=sys.stderr)
        sys.exit(1)
    run(source_code, stdin_text=stdin_text, engine=engine, disassemble=disassemble)

def main(argv=None):
    """`python branlang.py ...`, `python -m branlang ...` and the `branlang` command: run a file, or start
    the REPL without one."""
    try:
        try:
            _main(argv)
        finally:  # so a closed pipe is noticed here
            for stream in (sys.stdout, sys.stderr):
                if stream is not None: stream.flush()  # (None: started with it closed, e.g. `>&-`)
    except BrokenPipeError:  # the reader left, e.g. `branlang file.bl | head`
        for stream in (sys.stdout, sys.stderr):
            try:
                if stream is not None: stream.flush()
            except BrokenPipeError:  # Python flushes it once more on exit: let that go nowhere
                os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
        sys.exit(1)


def _main(argv):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (['--version'], ['-V']):
        from .version import VERSION
        print(f"BranLang {VERSION}")
        sys.exit(0)
    engine = None
    for flag in ('--ast', '--vm'):
        if flag in args:
            engine = flag[2:]
            args.remove(flag)
    disassemble = '--dis' in args
    if disassemble:
        args.remove('--dis')
    if not args and not disassemble:
        from . import repl
        repl.main(engine or DEFAULT_ENGINE)  # no file: interactive prompt
        sys.exit(0)
    if len(args) != 1:
        from .extensions import INSTALLED
        prog = "branlang" if INSTALLED else "python branlang.py"
        print(f"Usage: {prog} [--vm | --ast] [--dis] [<filename.bl>]  (default: --vm; no file starts the REPL)\n"
              f"       {prog} --version")
        sys.exit(1)
    filename = args[0]
    stdin_text = None
    if not sys.stdin.isatty():
        piped = sys.stdin.read()
        if piped is not None:
            stdin_text = piped
    try:
        run_file(filename, stdin_text=stdin_text, engine=engine, disassemble=disassemble)
    except BranError:
        sys.exit(1)  # run() has already printed the BranLang error
    except MemoryError:
        print(MEMORY_MESSAGE, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:  # Ctrl+C
        print("\nStopped.", file=sys.stderr)
        sys.exit(130)
    except BrokenPipeError:
        raise  # main() ends quietly
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)


def ide_main():
    """The `branlang-ide` command: the web IDE (branlang/app.py), which needs `pip install "branlang[ide]"`."""
    try:
        import flask, dotenv, requests  # noqa: F401
    except ImportError as e:
        print(f"The BranLang web IDE needs the Python package '{e.name}'. Install the IDE extras with:\n"
              '    pip install "branlang[ide]"', file=sys.stderr)
        sys.exit(1)
    from . import app  # an installed app.py reads .env (GOOGLE_API_KEY) from the current folder only
    app.main()


if __name__ == '__main__':
    main()
