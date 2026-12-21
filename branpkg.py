# branpkg.py - the BranLang package tool from a checkout: python branpkg.py install / list / info / remove /
# new / test (see python branpkg.py --help). The code is in the branlang/ package (branlang/branpkg.py).
# This launcher is not installed by pip, which gives the `branpkg` command instead.
# `import branpkg` here gives branlang.branpkg itself.
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if not sys.path or os.path.abspath(sys.path[0] or os.curdir) != _HERE:
    sys.path.insert(0, _HERE)

from branlang import branpkg as _branpkg  # noqa: E402

if __name__ == '__main__':
    sys.exit(_branpkg.main(sys.argv[1:]))
else:
    sys.modules[__name__] = _branpkg
