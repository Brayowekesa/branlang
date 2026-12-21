# branlang - the BranLang language: lexer, parser, both engines, built-ins, stdlib, the extension loader,
# branpkg, the REPL and the web IDE, all in this one package (ARCHITECTURE.md section 2).
#
#   python -m branlang file.bl      run a program (the `branlang` command does the same)
#   from branlang import run        run BranLang source code from Python: run('show(1 + 2)')
#
# Importing the package is cheap: run, run_file, main and ide_main load the engines on first use.
from .version import VERSION as __version__

_CLI_NAMES = ("run", "run_file", "main", "ide_main", "ENGINES", "DEFAULT_ENGINE")


def __getattr__(name):
    if name in _CLI_NAMES:
        from . import cli
        return getattr(cli, name)
    raise AttributeError(f"module 'branlang' has no attribute '{name}'")
