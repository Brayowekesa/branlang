# branlang.py - runs BranLang from a checkout: python branlang.py [--vm | --ast] [--dis] [file.bl]
# (no file starts the REPL). The code is in the branlang/ package (branlang/cli.py). This launcher is not
# installed by pip, which gives the `branlang` command and `python -m branlang` instead.
# `import branlang` below finds the branlang/ package folder next to this file, not this file: a package
# folder wins over a module of the same name.
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if not sys.path or os.path.abspath(sys.path[0] or os.curdir) != _HERE:
    sys.path.insert(0, _HERE)

from branlang.cli import main  # noqa: E402

if __name__ == '__main__':
    main()
