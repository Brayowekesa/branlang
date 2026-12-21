# tests/check_language_doc.py - docs/LANGUAGE.md must match what its generator writes now.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_language_doc.py
#
# It fails when docs/language_template.md, branlang/stdlib/reference.py, stdlib.ALIASES, MODULE_NAMES or the
# lexer's keywords changed but docs/LANGUAGE.md was not regenerated. Fix: python tools/gen_language_doc.py
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import gen_language_doc  # noqa: E402

if __name__ == "__main__":
    sys.exit(gen_language_doc.main(["--check"]))
