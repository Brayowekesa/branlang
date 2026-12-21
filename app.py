# app.py - starts the BranLang web IDE from a checkout: python app.py (http://127.0.0.1:5000).
# The code is in the branlang/ package (branlang/app.py). This launcher is not installed by pip, which gives
# the `branlang-ide` command instead. `import app` or `from app import app` here gives branlang.app itself.
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if not sys.path or os.path.abspath(sys.path[0] or os.curdir) != _HERE:
    sys.path.insert(0, _HERE)

from branlang import app as _app  # noqa: E402

if __name__ == '__main__':
    _app.main()
else:
    sys.modules[__name__] = _app
