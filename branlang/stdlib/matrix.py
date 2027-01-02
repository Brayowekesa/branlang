# stdlib/matrix.py - `import "matrix"`: matrices (arrays of rows) and vectors (arrays).
#
#   import "matrix"
#   mem A = [[1, 2], [3, 4]]
#   show(matrix.det(A))                   # -2
#   show(matrix.mul(A, [1, 1]))           # [3, 7]   (matrix times vector)
#   show(matrix.inverse(A))               # [[-2.0, 1.0], [1.5, -0.5]]
#
# No function changes its inputs: each returns a new array. Entries may be real or
# complex numbers. Float results are rounded to 12 significant digits.
import math
from fractions import Fraction

from . import _check as check
from . import _eigen
from . import check_time
from ._complex import clean
from .solve import as_written, gauss_solve, solve_as_written


MAX_EIGEN = 100            # rows of a matrix for its eigenvalues
MAX_ENTRIES = 100_000_000  # of matrix.identity and matrix.zeros


def shape_text(m):
    return f"{len(m)}x{len(m[0])}"


def build(ctx):
    E = ctx.Error

    def is_matrix(v):
        return isinstance(v, list) and len(v) > 0 and all(isinstance(row, list) for row in v)

    def as_matrix(full, m, what="the matrix"):
        if not is_matrix(m):
            what = "the argument" if what == "the matrix" else what
            if isinstance(m, list) and m and check.is_scalar(m[0]):
                raise E(f"{full}(): {what} must be a matrix (an array of rows like [[1, 2], [3, 4]]), "
                        "but it is a vector (a flat array).")
            raise E(f"{full}(): {what} must be a matrix (an array of rows like [[1, 2], [3, 4]]), "
                    f"not {check.show_value(m) if not isinstance(m, list) else 'an empty or mixed array'}.")
        width = len(m[0])
        if width == 0:
            raise E(f"{full}(): {what} has empty rows.")
        for i, row in enumerate(m):
            if len(row) != width:
                raise E(f"{full}(): {what} is ragged: row 0 has {width} values but row {i} has {len(row)}. "
                        "Every row must have the same length.")
            for j, v in enumerate(row):
                if not check.is_scalar(v):
                    raise E(f"{full}(): every entry of {what} must be a number, but row {i}, column {j} "
                            f"is {check.show_value(v)}.")
        return [list(row) for row in m]

    def as_vector(full, v, what="the vector"):
        if not isinstance(v, list) or not v or isinstance(v[0], list):
            what = "the argument" if what == "the vector" else what
            kind = "a matrix" if is_matrix(v) else ("an empty array" if v == [] else check.show_value(v))
            raise E(f"{full}(): {what} must be a vector (a flat array of numbers like [1, 2, 3]), not {kind}.")
        for i, x in enumerate(v):
            if not check.is_scalar(x):
                raise E(f"{full}(): every item of {what} must be a number, but item {i} is {check.show_value(x)}.")
        return list(v)

    def as_either(full, v, what):
        """('matrix', rows) or ('vector', items)."""
        if is_matrix(v):
            return "matrix", as_matrix(full, v, what)
        return "vector", as_vector(full, v, what)

    def as_square(full, m):
        m = as_matrix(full, m)
        if len(m) != len(m[0]):
            raise E(f"{full}(): the matrix must be square (as many rows as columns), but it is {shape_text(m)}.")
        return m

    def tidy(m):
        return [[clean(v) for v in row] for row in m]

    def size_arg(full, v, what):
        return check.integer(E, full, v, what, minimum=1)

    def check_size(full, rows, cols):
        if rows * cols > MAX_ENTRIES:  # said at once, instead of filling the computer's memory first
            raise E(f"{full}(): the matrix is too large; it can have at most {MAX_ENTRIES} entries (rows times columns).")

    def _identity(args):
        full = "matrix.identity"
        check.count(E, full, args, 1, "one whole number n (the size)")
        n = size_arg(full, args[0], "n")
        check_size(full, n, n)
        return [[1 if r == c else 0 for c in range(n)] for r in range(n)]

    def _zeros(args):
        full = "matrix.zeros"
        check.count(E, full, args, (1, 2), "the number of rows and columns: matrix.zeros(rows, cols)")
        rows = size_arg(full, args[0], "rows")
        cols = size_arg(full, args[1], "cols") if len(args) == 2 else rows
        check_size(full, rows, cols)
        return [[0] * cols for _ in range(rows)]

    def elementwise(name, op):
        full = f"matrix.{name}"

        def run(args):
            check.count(E, full, args, 2, "two matrices (or two vectors) of the same shape")
            kind_a, a = as_either(full, args[0], "the first argument")
            kind_b, b = as_either(full, args[1], "the second argument")
            if kind_a != kind_b:
                raise E(f"{full}(): cannot combine a {kind_a} with a {kind_b}; both must be matrices or both vectors.")
            if kind_a == "vector":
                if len(a) != len(b):
                    raise E(f"{full}(): the vectors have different lengths ({len(a)} and {len(b)}).")
                return [clean(op(x, y)) for x, y in zip(a, b)]
            if len(a) != len(b) or len(a[0]) != len(b[0]):
                raise E(f"{full}(): the matrices have different shapes ({shape_text(a)} and {shape_text(b)}).")
            return tidy([[op(x, y) for x, y in zip(ra, rb)] for ra, rb in zip(a, b)])
        return run

    def _scale(args):
        full = "matrix.scale"
        check.count(E, full, args, 2, "a matrix (or vector) and a number: matrix.scale(m, k)")
        kind, m = as_either(full, args[0], "the first argument")
        k = check.scalar(E, full, args[1], "k (the scale factor)")
        if kind == "vector":
            return [clean(x * k) for x in m]
        return tidy([[x * k for x in row] for row in m])

    def total(products):
        """Their sum without rounding on the way, so 1e16 + 1 - 1e16 is 1 (and the same on every Python version)."""
        products = list(products)
        if any(isinstance(p, float) for p in products) and all(check.is_real(p) for p in products):
            try:
                return math.fsum(products)
            except (OverflowError, ValueError):  # a sum that is too large, or inf - inf
                pass
        return sum(products)

    def _mul(args):
        full = "matrix.mul"
        check.count(E, full, args, 2, "two arguments: matrix.mul(A, B) or matrix.mul(A, vector)")
        if check.is_scalar(args[0]) or check.is_scalar(args[1]):
            m, k = (args[1], args[0]) if check.is_scalar(args[0]) else (args[0], args[1])
            return _scale([m, k])
        kind_a, a = as_either(full, args[0], "the first argument")
        kind_b, b = as_either(full, args[1], "the second argument")
        if kind_a == "vector" and kind_b == "vector":
            raise E(f"{full}(): both arguments are vectors. Use matrix.dot(a, b) for the dot product "
                    "or matrix.cross(a, b) for the cross product.")
        if kind_a == "matrix" and kind_b == "matrix":
            if len(a[0]) != len(b):
                raise E(f"{full}(): cannot multiply a {shape_text(a)} matrix by a {shape_text(b)} matrix: "
                        f"the first one's columns ({len(a[0])}) must equal the second one's rows ({len(b)}).")
            cols, product = list(zip(*b)), []
            for row in a:
                check_time()
                product.append([clean(total(x * y for x, y in zip(row, col))) for col in cols])
            return product
        if kind_a == "matrix":  # matrix times column vector
            if len(a[0]) != len(b):
                raise E(f"{full}(): cannot multiply a {shape_text(a)} matrix by a vector of length {len(b)}: "
                        f"the vector needs {len(a[0])} values (one per column).")
            return [clean(total(x * y for x, y in zip(row, b))) for row in a]
        if len(a) != len(b):  # row vector times matrix
            raise E(f"{full}(): cannot multiply a vector of length {len(a)} by a {shape_text(b)} matrix: "
                    f"the vector needs {len(b)} values (one per row).")
        return [clean(total(x * y for x, y in zip(a, col))) for col in zip(*b)]

    def _transpose(args):
        full = "matrix.transpose"
        check.count(E, full, args, 1, "one matrix")
        m = as_matrix(full, args[0])
        return [list(col) for col in zip(*m)]

    def _det(args):
        full = "matrix.det"
        check.count(E, full, args, 1, "one square matrix")
        m = as_square(full, args[0])
        n = len(m)
        if all(isinstance(v, int) for row in m for v in row):
            return bareiss_det(m)
        exact = None
        if n <= 12 and all(check.is_real(v) and math.isfinite(v) for row in m for v in row):
            # Exact too, with the numbers as they are written (0.1 is 1/10), so a singular matrix gives 0, not 6.7e-16.
            exact = exact_det([[as_written(v) for v in row] for row in m])
            if all(isinstance(v, int) or float(f"{v:.14g}") == v for row in m for v in row):
                return exact
            # Calculated numbers (1 / 3) are rounded: when a row is twice another one, rounding them as well gives 0.
        sign, result = 1, 1
        for col in range(n):
            pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
            if m[pivot][col] == 0:
                return 0.0
            if pivot != col:
                m[col], m[pivot] = m[pivot], m[col]
                sign = -sign
            check_time()
            result *= m[col][col]
            for r in range(col + 1, n):
                factor = m[r][col] / m[col][col]
                m[r] = [a - factor * p for a, p in zip(m[r], m[col])]
        return clean(sign * result) if exact is None else exact

    def exact_det(m):
        """The determinant of a matrix of fractions, as a float."""
        whole, divide_by = [], 1
        for row in m:
            k = math.lcm(*(v.denominator for v in row))
            whole.append([int(v * k) for v in row])
            divide_by *= k
        result = Fraction(bareiss_det(whole), divide_by)
        try:
            return clean(float(result))
        except OverflowError:
            return math.inf if result > 0 else -math.inf

    def bareiss_det(m):
        """Exact determinant of an integer matrix (fraction-free elimination)."""
        n, sign, prev = len(m), 1, 1
        for k in range(n - 1):
            if m[k][k] == 0:
                swap = next((r for r in range(k + 1, n) if m[r][k] != 0), None)
                if swap is None:
                    return 0
                m[k], m[swap] = m[swap], m[k]
                sign = -sign
            for i in range(k + 1, n):
                check_time()
                for j in range(k + 1, n):
                    m[i][j] = (m[i][j] * m[k][k] - m[i][k] * m[k][j]) // prev
            prev = m[k][k]
        return sign * m[n - 1][n - 1]

    def _inverse(args):
        full = "matrix.inverse"
        check.count(E, full, args, 1, "one square matrix")
        m = as_square(full, args[0])
        n = len(m)
        if all(isinstance(v, int) for row in m for v in row) and n <= 12:
            # Exact arithmetic for integer matrices, so [[4, 7], [2, 6]] gives 0.6, not 0.6000000000000001.
            m = [[Fraction(v) for v in row] for row in m]
            identity = [[Fraction(int(r == c)) for c in range(n)] for r in range(n)]
            inverse = gauss_solve(E, full, m, identity)
            return [[float(v) for v in row] for row in inverse]
        identity = [[float(r == c) for c in range(n)] for r in range(n)]
        return tidy(solve_as_written(E, full, m, identity) or gauss_solve(E, full, m, identity))

    def eigen(name, args):
        full = f"matrix.{name}"
        check.count(E, full, args, 1, "one square matrix")
        m = as_square(full, args[0])
        if len(m) > MAX_EIGEN:
            raise E(f"{full}(): the matrix is too large; it can have at most {MAX_EIGEN} rows, but it has {len(m)}.")
        try:
            m = [[v if isinstance(v, complex) else float(v) for v in row] for row in m]
            finite = all(math.isfinite(abs(v)) for row in m for v in row)
        except OverflowError:
            finite = False
        if not finite:
            raise E(f"{full}(): every entry must be an ordinary number, not infinity, nan or one larger than 1.8e308.")
        pairs = _eigen.eigen(m)
        if pairs is None:
            raise E(f"{full}(): could not find the eigenvalues of this matrix.")
        return pairs

    def _eigenvalues(args):
        return [value for value, _ in eigen("eigenvalues", args)]

    def _eigenvectors(args):
        return [vector for _, vector in eigen("eigenvectors", args)]

    def two_vectors(full, args, usage):
        check.count(E, full, args, 2, usage)
        a = as_vector(full, args[0], "the first vector")
        b = as_vector(full, args[1], "the second vector")
        return a, b

    def _dot(args):
        full = "matrix.dot"
        a, b = two_vectors(full, args, "two vectors of the same length")
        if len(a) != len(b):
            raise E(f"{full}(): the vectors have different lengths ({len(a)} and {len(b)}).")
        return clean(total(x * y for x, y in zip(a, b)))

    def _cross(args):
        full = "matrix.cross"
        a, b = two_vectors(full, args, "two vectors with 3 values each")
        if len(a) != 3 or len(b) != 3:
            raise E(f"{full}(): the cross product needs two 3-value vectors [x, y, z], "
                    f"but got lengths {len(a)} and {len(b)}.")
        return [clean(a[1] * b[2] - a[2] * b[1]), clean(a[2] * b[0] - a[0] * b[2]), clean(a[0] * b[1] - a[1] * b[0])]

    def _norm(args):
        full = "matrix.norm"
        check.count(E, full, args, 1, "one vector")
        v = as_vector(full, args[0])
        return clean(math.hypot(*(abs(x) for x in v)))

    def _shape(args):
        full = "matrix.shape"
        check.count(E, full, args, 1, "one matrix or vector")
        v = args[0]
        if v == []:
            return [0]
        kind, m = as_either(full, v, "the argument")
        return [len(m), len(m[0])] if kind == "matrix" else [len(m)]

    return {
        "identity": _identity, "zeros": _zeros,
        "add": elementwise("add", lambda x, y: x + y),
        "sub": elementwise("sub", lambda x, y: x - y),
        "scale": _scale, "mul": _mul, "transpose": _transpose,
        "det": _det, "inverse": _inverse,
        "eigenvalues": _eigenvalues, "eigenvectors": _eigenvectors,
        "dot": _dot, "cross": _cross, "norm": _norm, "shape": _shape,
    }
