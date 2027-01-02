# tests/check_parity_fuzz.py - random programs must do exactly the same on both engines.
# run_tests.py runs it as one extra test, always with the same programs. To look for new differences, run:
#   python tests/check_parity_fuzz.py --random              new programs each time (it prints the seed)
#   python tests/check_parity_fuzz.py --seed 7 --count 50000
#   python tests/check_parity_fuzz.py --seed 7 --only 123   print program 123 of seed 7 and what each engine does
#
# Each program is made from the features both engines have: variables (mem, const), functions, closures and lambdas,
# loops, arrays, objects, text and its methods, built-ins, classes, imports of modules and files (also
# inside blocks), ask(), throw and try/catch, calls without end, and the modules math (also its random numbers), solve,
# stats, matrix, eng and plot (the charts are compared, never written), also with functions that fail. The names come from
# a small pool, so they are often shadowed, used too early,
# used after their block, or wrong on purpose. Some programs are typed into the REPL, one statement at a time.
# A program is run on the VM and on the AST interpreter, and the output, the error text and whether it failed are compared.
# A program that differs is made as small as possible before it is shown: add it to tests/ when the difference is fixed.
import argparse
import contextlib
import io
import multiprocessing
import os
import random
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from branlang import cli, repl, stdlib  # noqa: E402
from branlang.common import BranError, describe  # noqa: E402

NORMAL_SEED, NORMAL_COUNT = 2026, 7000  # what run_tests.py runs
SECONDS_PER_PROGRAM = 1  # a program that takes longer (it can't on purpose, but numbers can grow) is left out
VARIABLES = ["a", "b", "c", "d", "n", "x", "y", "z"]
FUNCTIONS = ["f", "g", "h"]
ODD_NAMES = ["len", "max", "math", "total", "f2"]  # built-ins, a module that may not be imported, and wrong names
KEYS = ["k", "v", "name"]
TEXTS = ["", "a", "hi there", "3", "2.5", "b,c", "Q", "\\n", "\\\"q\\\"", "\\{x\\}", "é"]
NUMBERS = ["0", "1", "2", "3", "7", "10", "0.5", "2.0", "1e3", "2.5"]
FILES = ["m0.bl", "m1.bl"]  # m0.bl may import m1.bl
MODULES = ["math", "solve", "stats", "matrix", "eng", "plot", "plot"]
UNITS = ["m", "km", "mi", "ft", "kg", "lb", "C", "F", "K", "L", "gal", "Pa", "bar", "psi", "rpm", "m2", "N", "h", "s", "M", "", "parsecs"]
CLASSES = ["A", "B", "C", "D"]
METHODS = ["m", "get", "k", "_p"]  # k is also a property that many objects have; _p is private
# The special methods, with how many values each takes and what it should return.
SPECIAL_METHODS = {"__str__": (0, "text"), "__len__": (0, "number"), "__iter__": (0, "array"), "__neg__": (0, None),
                   **{f"__{name}__": (1, None) for name in ("add", "sub", "mul", "div", "mod", "pow", "radd", "rsub", "rmul", "rdiv")},
                   **{f"__{name}__": (1, "bool") for name in ("eq", "ne", "lt", "gt", "le", "ge")}}
KINDS = ["number", "number", "number", "array", "array", "object", "text", "bool", "function", "instance", "instance"]


# What every file to import starts with: ways to call a function of the program from the file.
THROUGH = """fn through(f, x):
    return map([x], f)
class Through:
    fn init(f):
        self.f = f
    fn __str__():
        return "through " + self.f(0)
"""

# Differences that were found and need the room to recurse that this check gives (others are in parity_fuzz_finds.bl).
FOUND_BEFORE = ["""
mem n = 0
class Box:
    fn __str__():
        n += 1
        return join([{"inside": self}], "")
try:
    show(new Box())
catch e:
    show(e, n)
""", """
mem n = 0
fn deeper(x):
    n += 1
    return map([x], deeper)
try:
    deeper(1)
catch e:
    show(e, n)
"""]


class ClassMade:
    """What the maker knows of a class: how many values its constructor and each method take."""
    def __init__(self, name, parent):
        self.name, self.parent = name, parent
        self.init = parent.init if parent else 0
        self.methods = dict(parent.methods) if parent else {}
        self.statics = dict(parent.statics) if parent else {}


class Maker:
    """Makes one random program that mostly works: it keeps track of which names exist in which block and what they
    hold, and goes wrong on purpose only now and then. A statement is one text; the lines of its blocks are indented."""
    def __init__(self, rng, in_file=False):
        self.rng = rng
        self.in_file = in_file
        self.counters = 0
        self.budget = rng.randint(3, 8) if in_file else rng.randint(6, 40)  # about how many statements it has
        self.scopes = [{}]  # the names of each open block: name -> what it holds ("number", ..., or a function's arity)
        self.classes = {}  # name -> ClassMade
        self.in_method = None  # the ClassMade whose method is being made: self is an instance of it
        self.has_classes = rng.random() < 0.5
        self.functions_open = []  # the names of the functions around the statement being made
        self.slips = rng.choice([0, 0, 0.005, 0.02, 0.08])  # how often it goes wrong on purpose
        self.guarded = rng.choice([20, 75, 90, 97])  # percent of its statements in a try, so an error doesn't end it
        self.modules = rng.sample(MODULES, rng.choice([0, 0, 1, 2, 3]))  # imported by its first statements
        self.figures = 0  # charts are slow to draw, so a program has only a few

    def pick(self, *choices): return self.rng.choice(choices)

    def chance(self, percent): return self.rng.random() * 100 < percent

    def slip(self): return self.rng.random() < self.slips

    # ---- names -------------------------------------------------------------
    def holds(self, name):
        for scope in reversed(self.scopes):
            if name in scope: return scope[name]
        return None

    def named(self, kind):
        """A name that holds this kind of value now, or None."""
        if self.slip(): return self.rng.choice(VARIABLES + FUNCTIONS + ODD_NAMES)
        if self.functions_open and self.chance(4): return self.rng.choice(VARIABLES)  # maybe declared later on
        names = [name for name in VARIABLES + FUNCTIONS if self.kind_of(self.holds(name)) == kind]
        return self.rng.choice(names) if names else None

    @staticmethod
    def kind_of(held): return "function" if isinstance(held, int) else held

    def declare(self, name, kind): self.scopes[-1][name] = kind

    # ---- values ------------------------------------------------------------
    def value(self, kind=None, depth=2):
        """An expression that gives this kind of value (or any kind)."""
        if kind is None or self.slip(): kind = self.rng.choice(KINDS)
        if kind == "instance" and not self.classes: kind = "object"
        if depth > 0 and self.modules and kind in ("number", "array", "object") and self.chance(12): return self.from_module(depth - 1)
        if depth <= 0 or self.chance(30):
            name = self.named(kind)
            if name and self.chance(75): return name
            return getattr(self, "simple_" + kind)()
        return getattr(self, "make_" + kind)(depth - 1)

    def simple_number(self): return self.rng.choice(NUMBERS)

    def simple_array(self): return self.pick("[1, 2, 3]", "[]", "[4, 2.5]", '["b", "a"]', "[[1, 2], [3, 4]]")

    def simple_object(self): return self.pick('{"k": 1}', '{"k": 2, "v": [1]}', "{}")

    def simple_text(self): return '"' + self.rng.choice(TEXTS) + '"'

    def simple_bool(self): return self.pick("true", "false")

    def simple_function(self): return "fn(x) => x"

    def simple_instance(self):
        if self.in_method and self.chance(50): return "self"
        return self.new_instance(0)

    def make_instance(self, depth): return self.pick(self.new_instance(depth), self.on_instance(depth))

    def new_instance(self, depth):
        made = self.a_class()
        if made is self.in_method and not self.slip(): return "self"  # or making one could go on without end
        return f"new {made.name}({self.arguments(made.init, depth)})"

    def a_class(self): return self.rng.choice(list(self.classes.values()))

    def arguments(self, count, depth):
        return ", ".join(self.value("number", depth) for _ in range(count + self.slip()))

    def an_instance(self):
        if self.in_method and self.chance(50): return "self"
        return self.named("instance") or self.simple_instance()

    def on_instance(self, depth):
        """Something done with an instance or a class: a method call, an operator, a property."""
        made, instance = self.a_class(), self.an_instance()
        if instance == "self" and self.in_method: made = self.in_method
        roll = self.rng.random()
        if roll < 0.40 and made.methods and not (self.in_method and not self.slip()):
            name = self.rng.choice(list(made.methods))
            special = name.startswith("__")
            if not special or self.chance(20): return f"{instance}.{name}({self.arguments(made.methods[name], depth)})"
        if roll < 0.50 and made.statics:
            name = self.rng.choice(list(made.statics))
            return f"{made.name}.{name}({self.arguments(made.statics[name], depth)})"
        if roll < 0.70: return f"{instance}.{self.pick('k', 'k', 'v', '_p', 'm')}"
        if self.in_method and not self.slip(): return f"{instance}.k"  # an operator could call this same method
        if roll < 0.90:
            both = [instance, self.pick(self.value("number", 0), self.an_instance(), self.value(None, 0))]
            self.rng.shuffle(both)
            return f"({both[0]} {self.pick('+', '+', '-', '*', '/', '%', '**', '==', '!=', '<', '>', '<=', '>=')} {both[1]})"
        return self.pick(f"len({instance})", f"(-{instance})", f'"{{{instance}}}"', f"str({instance})", f"type({instance})",
                         f"[{instance}] == [{instance}]", f"sort([{instance}, {instance}])", f"map([1, 2], {made.name})",
                         f"{instance}[{self.simple_text()}]", f"{made.name}.{self.pick('m', 'make', '_p')}", made.name)

    def may_fail(self, arity, depth):
        """A function that takes this many values and may throw or give something odd for some of them."""
        if self.chance(40): return self.function(arity, depth)
        names = ["x", "y"][:arity]
        first = self.simple_number()
        return f"fn({', '.join(names)}) => " + self.pick(
            f"x / (x - {first})", "sqrt(x - 1)", "1 / 0", f"vibecheck(x < {first}, {self.value(None, 0)})", "null", '"text"', "[x]",
            f"x * {first} - 1", f"x - {first}", f"(x > {first} && missing)", f"{self.call(0)} + x")

    def from_module(self, depth):
        """Something from a module that the program has imported."""
        module = self.pick(*self.modules)
        if self.slip(): module = self.rng.choice(MODULES)
        number, array = lambda: self.value("number", depth), lambda: self.value("array", depth)
        numbers = lambda: self.pick("[1, 2, 4, 3]", "[2, 2, 5.5]", "[0.1, 10]", "range(1, 5)", array())
        table = lambda: self.pick("[[1, 2], [3, 4]]", "[[2, 0], [0, 2]]", "[[1, 2], [2, 4]]", "[[1, 2, 3], [4, 5, 6]]", "[1, 2]", array())
        function = lambda: self.may_fail(1, depth)
        if module == "math" and self.chance(35):
            return "math." + self.pick(
                f"random_pick({array()})", f"random_shuffle({array()})", f"interpolate({numbers()}, {numbers()}, {self.pick(number(), number(), numbers())})",
                f"interpolate([0, 1, 5], {self.pick('[2, 4, 3]', array())}, {number()})",
                f"interpolate_grid([0, 2], {self.pick('[1, 4]', numbers())}, {table()}, {number()}, {number()})",
                f"{self.pick('fft', 'inverse_fft')}({self.pick(numbers(), f'map({numbers()}, {function()})')})")
        if module == "math":
            return "math." + self.pick(
                "random()", f"random({number()}, {number()})", f"random_int({number()}, {number()})", "random_int(1, 6)",
                f"random_normal({number()}, {number()})", f"random_seed({self.pick('1', '2', number())})",
                f"{self.pick('sin', 'cos', 'sqrt', 'exp', 'log', 'log10', 'cbrt', 'round_up', 'csqrt', 'mag', 're')}({number()})",
                f"clamp({number()}, 1, {number()})", f"linspace({number()}, {number()}, 3)", f"factorial({self.pick('3', '5', '-1', '2.5')})",
                f"gcd({number()}, 6)", f"complex({number()}, {number()})", "j", "inf", f"atan2({number()}, 2)", "nothing")
        if module == "solve":
            return "solve." + self.pick(
                f"zero({function()}, 0, {number()})", f"root({function()}, {number()})", f"area({function()}, 0, {number()})",
                f"slope({function()}, {number()})", f"simulate({self.may_fail(2, depth)}, {self.pick('1', '[1, 0]', number())}, 0, 1, 4)",
                f"diff({function()}, 1)", f"roots({number()}, {number()}, {number()})", f"system({table()}, {numbers()})")
        if module == "stats" and self.chance(35):
            formula = self.may_fail(2, 1) if self.chance(50) else f"fn(x, a) => {self.pick('a * x', 'a + x', 'x ** a', f'a * x + {self.call(0)}', '(a = x)')}"
            points = self.pick("[1, 2, 4, 3], [2, 5.5, 17, 9]", f"[1, 2, 4], map([1, 2, 4], {function()})", f"{numbers()}, {numbers()}")
            fit = self.pick(f"fit_polynomial({points}, {self.pick('1', '1', '2', number())})",
                            f"fit_formula({formula}, [1, 2, 3], {self.pick('[2, 4, 6.5]', '[1, 1, 1]', array())}, [{self.pick('1', number())}])")
            return "stats." + self.pick(fit, fit, f"predict(stats.{fit}, {self.pick(number(), numbers())})",
                                        f"predict({self.value('object', 0)}, {number()})", f"spectrum({numbers()}, {number()})")
        if module == "stats":
            return "stats." + self.pick(
                f"{self.pick('average', 'mean', 'middle', 'mode', 'spread', 'sum', 'min', 'max', 'range', 'variance')}({numbers()})",
                f"spread({numbers()}, true)", f"best_fit({numbers()}, {numbers()})", f"correlation({numbers()}, {numbers()})",
                f"percentile({numbers()}, {number()})", f"average(map({numbers()}, {function()}))")
        if module == "matrix":
            return "matrix." + self.pick(
                f"{self.pick('times', 'mul', 'add', 'sub', 'dot')}({table()}, {table()})", f"{self.pick('inverse', 'det', 'flip', 'size', 'length')}({table()})",
                f"{self.pick('eigenvalues', 'eigenvectors')}({self.pick('[[2, 1], [1, 3]]', '[[0, 1], [-4, 0]]', table(), f'map([[1, 2], [3, 4]], fn(r) => map(r, {function()}))')})",
                f"identity({self.pick('1', '2', '2.5')})", f"scale({table()}, {number()})", f"zeros(2, {self.pick('1', '-1', '2')})",
                f"map({table()}, {function()})", f"times(map({table()}, {function()}), {table()})")
        if module == "eng":
            units = [f'"{self.rng.choice(UNITS)}"' for _ in range(2)]
            if self.slip(): units[0] = self.value(None, 0)
            return "eng." + self.pick(
                f"convert({number()}, {units[0]}, {units[1]})", f"convert({number()}, {units[0]}, {units[1]})", f"convert({self.value(None, 0)}, \"km\", \"mi\")",
                f"parallel({number()}, {number()})", f"current({number()}, {number()})", f"db({number()})", f"from_db({number()})", "gravity")
        return "plot." + self.pick(f"line({numbers()}, {numbers()})", f"bars({numbers()}, {numbers()})", f"graph({function()}, 1, 0)",
                                   f"name({self.value(None, 0)})", "log_x()", "log_y()", "clear()")

    def make_number(self, depth):
        number = lambda: self.value("number", depth)
        roll = self.rng.random()
        if roll < 0.35:
            operator = self.pick("+", "+", "-", "-", "*", "/", "%", "**")
            right = self.pick("2", "3", "0.5", "-1", "0") if operator in ("**", "*") else number()
            code = f"{number()} {operator} {right}"
            return f"({code})" if self.chance(60) else code
        if roll < 0.55: return self.call(depth)
        if roll < 0.65: return f"{self.value('array', 0)}[{self.pick('0', '0', '1', number(), f'{number()} / 2')}]"
        if roll < 0.70: return f"{self.value('object', 0)}.k"
        if roll < 0.75: return f"({self.name_to_set('number')} = {number()})"
        if roll < 0.78: return f"(-{number()})"
        if roll < 0.82: return f"({self.value(None, depth)} ?? {number()})"
        if roll < 0.86: return f"reduce({self.value('array', depth)}, {self.function(2, depth)}, {number()})"
        if roll < 0.88: return self.pick("askInt()", 'askFloat("? ")')
        if roll < 0.89 and self.classes: return self.on_instance(depth)
        if roll < 0.90 and ("math" in self.modules or self.chance(20)): return "math." + self.pick("pi", f"sin({number()})", f"floor({number()})", "sine(1)")
        return self.pick(f"len({self.value(self.pick('array', 'text', 'object'), depth)})", f"int({number()})", f"float({number()})",
                         f"abs({number()})", f"round({number()})", f"round({number()}, {self.pick('0', '1', '2')})", f"round(-{number()} / 1000, {self.pick('1', '2')})",
                         f"max({number()}, {number()})", f"min({number()}, {number()}, 5)", f"sqrt({number()})",
                         f"pow({number()}, 2)", f"pop({self.value('array', 0)})", f"int({self.value('text', depth)})")

    def make_array(self, depth):
        array = lambda: self.value("array", depth)
        return self.rng.choice([
            lambda: "[" + ", ".join(self.value(None if self.chance(30) else "number", depth) for _ in range(self.rng.randint(1, 4)))
                    + self.pick("", "", ",") + "]",
            lambda: f"map({array()}, {self.function(1, depth)})", lambda: f"map({self.function(1, depth)}, {array()})",
            lambda: f"filter({array()}, {self.function(1, depth)})", lambda: f"sort({array()})", lambda: f"reverse({array()})",
            lambda: f"range({self.pick('2', '3', '4', self.value('number', 0))})", lambda: "range(4, 0, -1)",
            lambda: f"({array()} + {array()})", lambda: f"{self.value('text', depth)}.split({self.pick(self.simple_text(), self.simple_text(), 'null', '')})",
            lambda: f"map({array()}, {self.value('text', 0)}.{self.pick('split', 'contains', 'upper', 'replace')})"])()

    def make_object(self, depth):
        return "{" + ", ".join(f'"{key}": {self.value(None if self.chance(50) else "number", depth)}'
                               for key in self.rng.sample(KEYS, self.rng.randint(1, 3))) + "}"

    def make_text(self, depth):
        text = lambda: self.value("text", depth)
        return self.rng.choice([
            lambda: '"' + self.pick("", "v=", "<") + "{" + self.value(None, depth) + "}" + self.pick("", "!", " {x}", ">") + '"',
            lambda: f"({text()} + {self.value(None, depth)})", lambda: f"str({self.value(None, depth)})",
            lambda: f"join({self.value('array', depth)}, {self.simple_text()})", lambda: f"{text()}.upper()",
            lambda: f"{text()}.replace({self.simple_text()}, {text()})", lambda: f"{text()}.{self.pick('trim', 'lower')}()", lambda: f"reverse({text()})",
            lambda: f"{text()}.{self.pick('trim', 'lower', 'upper', 'contains', 'replace', 'length', 'split')}({self.value(None, 0) if self.chance(30) else ''})",
            lambda: f"type({self.value(None, depth)})", lambda: self.pick('ask("? ")', f"ask({self.an_instance() if self.classes and self.chance(70) else self.value(None, 0)})"), lambda: f"({text()} * {self.pick('2', '0')})"])()

    def make_bool(self, depth):
        roll = self.rng.random()
        if roll < 0.45: return f"({self.value('number', depth)} {self.pick('<', '>', '<=', '>=', '==', '!=')} {self.value('number', depth)})"
        if self.slip(): return f"{self.value('number', 0)} < {self.value('number', 0)} {self.pick('<', '==')} 5"  # an error
        if roll < 0.60: return f"({self.value(None, depth)} {self.pick('==', '!=')} {self.value(None, depth)})"
        if roll < 0.80: return f"({self.value(None, depth)} {self.pick('&&', '||')} {self.value('bool', depth)})"
        if roll < 0.95: return f"({self.pick('not ', '!')}{self.value(None, depth)})"
        return f"{self.value('text', depth)}.contains({self.simple_text()})"

    def make_function(self, depth): return "(" + self.function(self.pick(0, 1, 1, 2), depth) + ")"

    def function(self, arity, depth):
        """A function that takes this many values: a name or a new one, fn(x) => ..."""
        names = [name for name in FUNCTIONS + VARIABLES if self.holds(name) == arity and isinstance(self.holds(name), int)]
        if names and self.chance(30): return self.rng.choice(names)
        if self.slip(): arity += 1
        parameters = self.rng.sample(VARIABLES, arity)
        self.scopes.append({name: "number" for name in parameters})
        self.functions_open.append(None)
        result = self.value(None if self.chance(30) else "number", depth)
        self.functions_open.pop()
        self.scopes.pop()
        return f"fn({', '.join(parameters)}) => {result}"

    def call(self, depth):
        """A call of a function that exists. One that is being made is left out, or it could call itself without end."""
        names = [name for name in FUNCTIONS + VARIABLES if isinstance(self.holds(name), int)
                 and (name not in self.functions_open or self.slip())]
        if not names: return self.simple_number()
        name = self.rng.choice(names)
        count = self.holds(name) + self.slip()
        return f"{name}({', '.join(self.value('number', depth) for _ in range(count))})"

    def name_to_set(self, kind): return self.named(kind) or self.rng.choice(VARIABLES)

    # ---- statements --------------------------------------------------------
    def block(self, depth, names=(), first=(), last=(), loop=False, count=None):
        """The indented lines of a block in which these names (name, kind) exist."""
        self.scopes.append(dict(names))
        lines = list(first)
        for _ in range(count or self.pick(1, 1, 2, 2, 3, 4)): lines.append(self.statement(depth - 1, loop))
        lines += [line() for line in last]
        self.scopes.pop()
        return "\n".join("    " + line for text in lines for line in text.split("\n"))

    def statement(self, depth=3, loop=False):
        self.budget -= 1
        kinds = ["show"] * 7 + ["mem"] * 7 + ["const"] + ["set"] * 4 + ["change"] * 3 + ["member"] * 4 + ["call"] * 3
        if self.chance(15): kinds += ["throw"] * 3
        if loop: kinds += ["leave"] * 3
        if self.functions_open: kinds += ["return"] * 2
        if depth > 0 and self.budget > 0:
            kinds += ["fn"] * 6 + ["counter"] * 2 + ["when"] * 4 + ["for"] * 3 + ["forin"] * 3 + ["loop"] * 2 + ["try"] * 6
            if self.has_classes: kinds += ["class"] * (4 if len(self.classes) < 2 else 1)
        if self.classes: kinds += ["property"] * 3 + ["use"] * 4
        kinds += ["import"] * 2
        if self.modules: kinds += ["module"] * 3
        if depth > 0 and self.budget > 0:
            kinds += ["closures", "escape"] + ["through"] * (not self.in_file)
            if not self.functions_open and not loop: kinds += ["endless"]
        if self.slip() and self.chance(20): kinds = ["return", "leave", "throw"]  # also where they aren't allowed
        return getattr(self, "do_" + self.rng.choice(kinds))(depth, loop)

    def do_show(self, depth, loop):
        return f"{self.pick('show', 'show', 'show', 'vibe')}({', '.join(self.value() for _ in range(self.pick(1, 1, 2, 3)))})"

    def do_mem(self, depth, loop, word="mem"):
        name, kind = self.rng.choice(VARIABLES), self.rng.choice(KINDS)
        if kind == "function":
            arity = self.pick(0, 1, 1, 2)
            code = f"{word} {name} = {self.function(arity, 2)}"
            self.declare(name, arity)
        else:
            code = f"{word} {name} = {self.value(kind)}"
            self.declare(name, kind)
        return code

    def do_const(self, depth, loop): return self.do_mem(depth, loop, "const")

    def do_set(self, depth, loop):
        kind = self.rng.choice(KINDS[:-1])
        return f"{self.name_to_set(kind)} = {self.value(kind)}"

    def do_change(self, depth, loop):
        operator = self.pick("+=", "+=", "-=", "*=", "/=", "%=", "**=")
        value = self.pick("2", "0.5", "3") if operator in ("*=", "**=") else self.value("number", 1)
        target = self.pick(self.name_to_set("number"), self.place())
        if self.chance(20): return f"{self.name_to_set('text')} += {self.value(None, 1)}"
        return f"{target} {operator} {value}"

    def place(self):
        """An array item or object property."""
        if self.chance(50): return f"{self.name_to_set('array')}[{self.pick('0', '0', '1', '2 / 2', self.value('number', 1))}]"
        return self.name_to_set("object") + self.pick(".k", ".v", '["name"]', f"[{self.simple_text()}]")

    def do_member(self, depth, loop):
        if self.chance(35): return f"push({self.name_to_set('array')}, {self.value(None, 1)})"
        return f"{self.place()} = {self.value(None if self.chance(40) else 'number')}"

    def do_call(self, depth, loop):
        if self.chance(15):  # results in straight columns, most of the time with as many names as columns
            cells = lambda: f"[{self.value('number', 1)}, {self.value(None, 1)}]"
            names, rows = '["x", "y"]', f"[{cells()}, {cells()}]"
            if self.chance(30): rows = f"map({self.value('array', 1)}, fn(x) => [x, {self.value(None, 1)}])"
            if self.chance(15): names = self.value(None, 0)
            if self.chance(15): rows = self.value("array", 1)
            return f"show_table({names}, {rows}{self.pick('', '', ', 2', ', 0', f', {self.value(None, 0)}')})"
        code = self.call(2)
        if not code.endswith(")"): code = f"push({self.name_to_set('array')}, {code})"
        return self.pick(code, f"map({self.value('array', 1)}, {self.function(1, 2)})", f"vibecheck({self.value('bool')}, {self.value('text', 1)})")

    def do_module(self, depth, loop):
        if "plot" in self.modules and self.chance(40): return self.chart()
        return f"show({self.from_module(1)})"

    def chart(self):
        """A chart, with logarithmic axes now and then. What goes wrong is shown, and the rest is still drawn."""
        if self.figures >= 3: return "plot.clear()"
        self.figures += 1
        function = lambda: self.may_fail(1, 1)
        drawn = lambda: self.pick(f"graph({function()}, {self.pick('0', '1', '-1')}, {self.pick('3', '10')})",
                                  f"{self.pick('line', 'points')}([1, 2, 30], {self.pick('[5, 50, 500]', '[1, 0, -2]', f'map([1, 2, 3], {function()})')})",
                                  f"bars([\"a\", \"b\"], {self.pick('[1, 200]', '[-1, 2.5]', self.value('array', 1))})")
        calls = [self.pick("log_x()", "log_y()", "log_y()", f"name({self.value('text', 0)})", f"xlabel({self.value('text', 0)})",
                           f"grid({self.value(None, 0)})") for _ in range(self.pick(0, 1, 1, 2))]
        calls += [drawn() for _ in range(self.pick(1, 1, 2))]
        if self.chance(10): calls.append(self.pick("log_x()", "log_y()", "clear()"))
        return "\n".join(f"try:\n    plot.{call}\ncatch e:\n    show(\"caught\", e)" for call in calls + ["show()"])

    def do_through(self, depth, loop):
        """A function that imports a file, called by the program and by the map and the class of another file (see THROUGH)."""
        name, caught = self.rng.choice(FUNCTIONS), self.rng.choice(VARIABLES)
        files = self.rng.sample(FILES, 2) if self.chance(80) else [self.rng.choice(FILES)] * 2
        calls = [f"show({name}(1))", f"show(through({name}, 2))", f"show(new Through({name}))", f"show(map([3], {name}))"]
        body = [f'import "{files[0]}"', f"fn {name}(x):", f'    import "{files[1]}"', f"    return {self.value(None, 1)}", *self.rng.sample(calls, self.pick(2, 3, 4))]
        return "try:\n" + "\n".join("    " + line for line in body) + f'\ncatch {caught}:\n    show("caught", {caught})'

    def do_closures(self, depth, loop):
        """Functions made in a loop and in its try and catch blocks, called after it."""
        name, item, caught = self.rng.sample(VARIABLES, 3)
        self.declare(name, "array")
        self.scopes += [{item: "number"}, {}]
        in_try = [f"push({name}, fn() => {self.pick(item, f'({item} += 1)', f'[{item}, {self.value(None, 1)}]')})",
                  f"when {item} {self.pick('==', '>', '<')} 2:\n    {self.pick('throw ' + self.value(None, 1), 'break', 'continue', f'{item} += 5')}"]
        self.rng.shuffle(in_try)
        self.scopes[-1] = {caught: "text"}
        in_catch = [f"push({name}, fn() => {self.pick(caught, f'[{item}, {caught}]', f'({caught} = [{caught}])')})"]
        if self.chance(50): in_catch.append(self.pick("break", "continue", f"{caught} = {self.value(None, 1)}", f"throw {caught}"))
        del self.scopes[-2:]
        indented = lambda texts: "\n".join("        " + line for text in texts for line in text.split("\n"))
        head = self.pick(f"for {item} from 1 to 3:", f"for {item} in [3, 2, 1]:")
        whole = f"{head}\n    try:\n{indented(in_try)}\n    catch {caught}:\n{indented(in_catch)}"
        if self.chance(50): whole = "try:\n" + "\n".join("    " + line for line in whole.split("\n")) + f"\ncatch {caught}:\n    show(\"caught\", {caught})"
        return f"mem {name} = []\n{whole}\nfor {item} in {name}:\n    show({item}(), {item}())"

    def do_escape(self, depth, loop):
        """A function that leaves loops in loops and try blocks in try blocks in every way there is."""
        name, outer, inner, caught = self.rng.choice(FUNCTIONS), *self.rng.sample(VARIABLES, 3)
        known, self.scopes = self.scopes, self.scopes + [{outer: "number", inner: "number"}]
        leave = lambda: self.pick("break", "continue", f"return [{outer}, {inner}]", f"throw {self.value(None, 1)}", f"throw {outer}",
                                  f"return {self.value('number', 1)}", f"show({inner})", "return 1 / 0")
        when = lambda: f"when {self.pick(outer, inner)} {self.pick('==', '>', '<')} {self.pick('1', '2')}:"
        lines = [f"fn {name}():", f"    for {outer} from 1 to 3:", "        try:", f"            for {inner} in [1, 2, 3]:", "                try:",
                 f"                    {when()}", f"                        {leave()}", f"                    show({outer}, {inner})",
                 f"                catch {caught}:", f"                    show(\"inner\", {caught})", f"                    {when()}", f"                        {leave()}",
                 f"            {when()}".replace(inner, outer), f"                {leave()}".replace(inner, outer),
                 f"        catch {caught}:", f"            show(\"outer\", {caught}, type({caught}))", f"            {leave()}".replace(inner, outer),
                 f"    return {self.value('number', 1)}"]
        self.scopes = known
        self.declare(name, 0)
        return "\n".join(lines) + "\n" + self.do_try(1, loop, f"    show({name}())")

    def do_endless(self, depth, loop):
        """Calls without end, of each kind, and how many there were."""
        count, caught = self.rng.sample(VARIABLES, 2)
        self.declare(count, "number")
        step = f"{count} += 1"
        code, start = self.pick(
            (f"fn f(x):\n    {step}\n    return f(x + 1)", "f(1)"),
            (f"fn f(x):\n    {step}\n    for i in [1]:\n        try:\n            return [f(x)]\n        catch e:\n            throw e", "f(1)"),
            (f"fn g(x):\n    {step}\n    return f(x)\nfn f(x):\n    return map([x], g)", "f(1)"),
            (f"mem f = fn(x) => [({step}), reduce([x], fn(a, b) => f(a), 0)]", "f(1)"),
            (f"fn f(x):\n    {step}\n    return sort([new E(), new E()])\nclass E:\n    fn __lt__(x):\n        return f(x)", "f(1)"),
            (f"class E:\n    fn m():\n        {step}\n        return self.m()", "new E().m()"),
            (f"class E:\n    fn init():\n        {step}\n        self.k = new E()", "new E()"),
            (f"class E:\n    fn __str__():\n        {step}\n        return \"{{self}}\"", "str(new E())"),
            (f"class E:\n    fn __str__():\n        {step}\n        return self", '"{new E()}"'),
            (f"class E:\n    fn __add__(x):\n        {step}\n        return self + x", "new E() + 1"),
            (f"class E:\n    fn __eq__(x):\n        {step}\n        return [self] == [x]", "new E() == 1"),
            (f"class F:\n    fn m():\n        {step}\n        return self.m()\nclass E(F):\n    fn m():\n        return super.m()", "new E().m()"))
        code = code.replace("catch e", f"catch {caught}").replace("throw e", f"throw {caught}")
        # sort, == and + go through Python's C code, whose own limit (the same message) can come first on some systems.
        counted = "" if any(word in code for word in ("__lt__", "__eq__", "__add__")) else f", {count}"
        return f"mem {count} = 0\n{code}\ntry:\n    show({start})\ncatch {caught}:\n    show({caught}{counted})"

    def do_throw(self, depth, loop): return self.pick("throw ", "yeet ") + self.value()

    def do_return(self, depth, loop):
        if self.functions_open and self.functions_open[-1] == "init" and not self.slip(): return self.do_show(depth, loop)
        return "return " + self.value(None if self.chance(40) else "number")

    def do_leave(self, depth, loop): return self.pick("break", "continue")

    def do_import(self, depth, loop):
        if self.chance(40) or self.in_file: return f'import "{self.pick("math", "math", "stats", "solve")}"' if self.in_file != "m0.bl" or self.chance(60) else 'import "m1.bl"'
        if self.slip(): return 'import "none"'
        return f'import "{self.rng.choice(FILES)}"'

    def do_fn(self, depth, loop):
        name = self.rng.choice(FUNCTIONS) if self.chance(90) else self.rng.choice(VARIABLES)
        parameters = self.rng.sample(VARIABLES, self.pick(0, 1, 1, 2))
        self.declare(name, len(parameters))
        self.functions_open.append(name)
        last = [lambda: "return " + self.value("number")] if self.chance(70) else []
        body = self.block(depth, [(parameter, "number") for parameter in parameters], last=last)
        self.functions_open.pop()
        return f"fn {name}({', '.join(parameters)}):\n{body}"

    def do_property(self, depth, loop):
        target = f"{self.an_instance()}.{self.pick('k', 'k', 'v', '_p', 'm')}"
        return f"{target} {self.pick('=', '=', '+=', '*=')} {self.value('number')}"

    def do_use(self, depth, loop):
        if depth > 0 and not self.in_method and self.chance(20):
            name = self.rng.choice(VARIABLES)
            return f"for {name} in {self.an_instance()}:\n" + self.block(depth, [(name, "number")], loop=True, count=1)
        return f"show({self.on_instance(1)})"

    def class_and_uses(self):
        """A class, an instance of it, and things done with it, each on its own so that an error ends only that one."""
        lines = [self.do_class(2, False)]
        made = list(self.classes.values())[-1]
        name = self.rng.choice(VARIABLES)
        lines.append(f"mem {name} = null\n" + self.do_try(2, False, f"    {name} = new {made.name}({self.arguments(made.init, 1)})"))
        self.declare(name, "instance")
        calls = [f"{name}.{method}({self.arguments(count, 0)})" for method, count in made.methods.items()]
        calls += [f"{made.name}.{method}({self.arguments(count, 0)})" for method, count in made.statics.items()]
        used = [f"show({call})" for call in calls if self.chance(60)]
        used += [self.pick(f"show({name}.k, {name}.v)", f"{name}._p += 1", f"{name}.k = {self.value('number', 1)}",
                           f"show({name} == {name}, {name} != 0)", f"show(1 / {name})",
                           f"{made.name} = {made.name}\nshow({made.name})", f"show({name} + 1, 1 + {name})",
                           f"for i in {name}:\n    show(i)", f'show("{{{name}}}", len({name}))') for _ in range(self.pick(1, 2, 3))]
        lines += ["try:\n" + "\n".join("    " + line for line in use.split("\n")) + '\ncatch e:\n    show("caught", e)'
                  for use in used]
        return "\n".join(lines)

    def do_class(self, depth, loop):
        name = self.rng.choice(CLASSES)
        parents = [made for made in self.classes.values() if made.name != name or self.slip()]
        parent = self.rng.choice(parents) if parents and self.chance(50) else None
        made = ClassMade(name, parent)
        code = f"class {name}{'(' + parent.name + ')' if parent else ''}:"
        if self.slip(): code = f"class {name}({self.pick('x', 'len', 'Z', name)}):"
        chosen = (["init"] if self.chance(70) else []) + self.rng.sample(METHODS, self.pick(0, 1, 2)) \
            + self.rng.sample(sorted(SPECIAL_METHODS), self.pick(0, 1, 2, 3)) + self.rng.sample(["make", "_s"], self.pick(0, 0, 1))
        if not chosen or self.slip(): chosen.append(self.pick("m", "init"))
        for method in chosen:
            code += "\n" + "\n".join("    " + line for line in self.method(made, method, depth).split("\n"))
        self.classes.pop(name, None)  # so that the newest is the last
        self.classes[name] = made
        return code

    def method(self, made, name, depth):
        count, result = SPECIAL_METHODS.get(name, (self.pick(0, 1, 1, 2), "number"))
        if name == "init" and made.parent: count = self.pick(made.parent.init, count)
        is_static = name in ("make", "_s") or self.slip()
        parameters = self.rng.sample(VARIABLES, count + (name != "init" and self.slip()))
        outer, self.in_method = self.in_method, None if is_static and not self.slip() else made
        outer_functions, self.functions_open = self.functions_open, self.functions_open + [name]
        outer_functions_known, first, last = self.scopes, [], []
        # The functions around it are left out, as they could call this method again without end.
        self.scopes = [{known: kind for known, kind in scope.items() if not isinstance(kind, int)} for scope in self.scopes]
        self.scopes.append({parameter: "number" for parameter in parameters})
        if made.parent and (self.chance(60) or self.slip()) and not is_static:
            to_call = [("init", made.parent.init)] if name == "init" else \
                [(name, made.parent.methods[name])] if name in made.parent.methods else []
            for called, needed in to_call: first.append(f"mem c = super.{called}({self.arguments(needed, 0)})")
        if name == "init" and not is_static:
            first += [f"self.{key} = {self.value('number', 1)}" for key in self.rng.sample(["k", "v", "_p"], self.pick(1, 2))]
        elif not self.slip(): last.append(lambda: "return " + self.value(result or self.pick("number", "instance"), 1))
        if self.slip(): last.append(lambda: "return 1")
        body = self.block(min(depth, 2), [(parameter, "number") for parameter in parameters], first=first, last=last,
                          count=self.pick(1, 1, 2))
        self.scopes, self.functions_open, self.in_method = outer_functions_known, outer_functions, outer
        if name == "init": made.init = count
        else: (made.statics if is_static else made.methods)[name] = count
        if name in SPECIAL_METHODS and self.chance(12):  # gives or throws something odd
            body = "    " + self.pick("return ", "return ", "throw ") + self.pick("self", "null", "[self]", "-1", '{"k": self}', '"odd"', "2.5", "true", "[]", "[3, 4]")
        return f"{'static ' if is_static else ''}fn {name}({', '.join(parameters)}):\n{body}"

    def do_counter(self, depth, loop):
        """Closures that share a variable, or a function that calls itself and ends."""
        name, inner, variable = self.rng.choice(FUNCTIONS), self.rng.choice(FUNCTIONS), self.rng.choice(VARIABLES)
        self.functions_open.append(name)
        if self.chance(40):
            body = self.block(depth, [(variable, "number")], count=1,
                              first=[f"when {variable} < 1:\n    return {self.simple_number()}"],
                              last=[lambda: f"return {variable} + {name}({variable} - 1)"])
            code = f"fn {name}({variable}):\n{body}"
            arity = 1
        else:
            body = self.block(depth, [(variable, "number")], count=self.pick(1, 2), first=[
                f"mem {variable} = {self.simple_number()}", f"fn {inner}():\n    {variable} += 1\n    return {variable}"],
                last=[lambda: f"return {inner}"])
            code = f"fn {name}():\n{body}\nmem {variable} = {name}()\nshow({variable}(), {variable}())"
            arity = 0
            self.declare(variable, 0)
        self.functions_open.pop()
        self.declare(name, arity)
        return code

    def condition(self):
        code = self.value("bool") if self.chance(85) else self.value(self.pick("array", "text", "object"))
        return code[1:-1] if code[0] == "(" and code[-1] == ")" and code.count("(") == 1 and " = " not in code else code

    def do_when(self, depth, loop):
        code = f"when {self.condition()}:\n" + self.block(depth, loop=loop)
        if self.chance(30): code += f"\notherwise when {self.condition()}:\n" + self.block(depth, loop=loop)
        if self.chance(50): code += "\notherwise:\n" + self.block(depth, loop=loop)
        return code

    def do_for(self, depth, loop):
        numbers = self.pick("0 to 2", "1 to 3", "3 to 1 step -1", "0 to 1 step 0.5", "1 to 3 step 2", "2 to 0", "1 to 2 step 0",
                            f"{self.simple_number()} to 3", "0 to len([1, 2])")
        if self.slip(): numbers = f"{self.value(None, 1)} to {self.value(None, 1)}"
        name = self.rng.choice(VARIABLES)
        return f"for {name} from {numbers}:\n" + self.block(depth, [(name, "number")], loop=True)

    def do_forin(self, depth, loop):
        name = self.rng.choice(VARIABLES)
        if self.chance(25): items, kind = self.value("object"), "text"
        else: items, kind = f"reverse({self.value('array')})", "number"  # a copy: the loop may add to the array
        if self.slip(): items = self.value()
        return f"for {name} in {items}:\n" + self.block(depth, [(name, kind)], loop=True)

    def do_loop(self, depth, loop):
        self.counters += 1
        counter = f"i{self.counters}"  # only changed here, so the loop ends
        condition = f"{counter} < {self.pick('2', '3', '4')}" + (f" && {self.value('bool', 1)}" if self.chance(20) else "")
        return f"mem {counter} = 0\nloop ({condition}):\n" + self.block(depth, first=[f"{counter} += 1"], loop=True)

    def do_try(self, depth, loop, body=None):
        name = self.rng.choice(VARIABLES)
        return ("try:\n" + (body or self.block(depth, loop=loop)) + f"\ncatch {name}:\n"
                + self.block(depth, [(name, "text")], first=[f'show("caught", {name})'], loop=loop, count=self.pick(1, 1, 2)))

    def program(self):
        statements = []
        modules, self.modules = self.modules, []  # not in these statements: an error here would end the program
        if not self.in_file or self.chance(30):  # some names to start with
            for name in self.rng.sample(VARIABLES, 5 + self.pick(0, 1, 2)):
                kind = self.rng.choice(KINDS[:-1])
                statements.append(f"{self.pick('mem', 'mem', 'mem', 'mem', 'const')} {name} = {self.value(kind, 1)}")
                self.declare(name, kind)
        if self.chance(50): statements.insert(0, 'import "math"')
        self.modules = modules
        statements[:0] = [f'import "{module}"' for module in dict.fromkeys(self.modules)]
        if "math" in self.modules and self.chance(70): statements.insert(1, f"math.random_seed({self.pick(1, 2, 3)})")
        if self.has_classes:
            for _ in range(self.pick(1, 2, 3, 4)): statements.append(self.class_and_uses())
        for _ in self.modules: statements.append(self.do_try(1, False, "\n".join("    " + line for line in self.do_module(1, False).split("\n"))))
        while self.budget > 0:
            if self.chance(35): statements.append(self.pick(self.do_fn, self.do_fn, self.do_counter, self.do_mem)(3, False))
            elif self.chance(self.guarded): statements.append(self.do_try(3, False))
            else: statements.append(self.statement())
        return "\n".join(statements) + "\n"


def make(seed, number):
    """Program `number` of a seed: (source, files it can import, typed into the REPL?)."""
    rng = random.Random(f"{seed}/{number}")
    source = Maker(rng).program()
    files = {}
    for name in FILES:
        if any(f'"{name}"' in text for text in [source, *files.values()]): files[name] = THROUGH + Maker(rng, in_file=name).program()
    return source, files, rng.random() < 0.3


# ---- running ---------------------------------------------------------------
INPUT = "5\nword\n2.5\n\n7\n"


class TooSlow(Exception): pass


def same_random_numbers():
    """Stands in for stdlib.random_numbers: a program that sets no seed gets the same numbers on both engines too."""
    if getattr(stdlib._local, "random", None) is None: stdlib._local.random = random.Random(1)
    return stdlib._local.random


stdlib.random_numbers = same_random_numbers


def run(program, engine):
    """What a program does on an engine: (output and errors, how it ended). Raises TooSlow."""
    source, files, typed = program
    for name, text in files.items(): Path(name).write_text(text, encoding="utf-8")
    output, errors = io.StringIO(), io.StringIO()
    deadline, stopped = time.monotonic() + SECONDS_PER_PROGRAM, []

    class Stop:  # stands in for the web IDE's Stop button
        def is_set(self):
            if time.monotonic() > deadline: stopped.append(True)
            return bool(stopped)

    ended = "finished"
    with (contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), stdlib.capture_live(lambda event: None, Stop()),
          stdlib.capture_figures() as figures):
        try:
            if typed: type_in(source, engine)
            else: cli.run(source, stdin_text=INPUT, engine=engine)
        except BranError: ended = "stopped with an error"
        except Exception: ended = "PYTHON ERROR\n" + traceback.format_exc()  # never allowed, on either engine
    if stopped: raise TooSlow
    charts = "".join(f"--- chart ---\n{figure}\n" for figure in figures)
    return output.getvalue() + charts + "--- errors ---\n" + errors.getvalue(), ended


def type_in(source, engine):
    """The REPL: every statement of the program is one input, and it goes on after an error."""
    stdlib.reset_run_state()
    session = repl.Session(engine)
    keyboard, sys.stdin = sys.stdin, io.StringIO(INPUT)
    try:
        for statement in statements_of(source):
            try: session.execute(statement)
            except BranError as error: print(describe(error))
    finally: sys.stdin = keyboard


def statements_of(source):
    """The top-level statements: a line and the indented lines, catch and otherwise that belong to it."""
    found = []
    for line in source.splitlines():
        if found and line.startswith((" ", "catch", "otherwise")): found[-1] += "\n" + line
        else: found.append(line)
    return found


def difference(program):
    """What the two engines do, if it isn't the same: [vm, ast], else None. TooSlow programs count as the same."""
    try: results = [run(program, "vm"), run(program, "ast")]
    except TooSlow: return None
    if results[0] == results[1] and "PYTHON ERROR" not in results[0][1]: return None
    return results


def smaller(program):
    """The program with everything taken out that the difference doesn't need."""
    source, files, typed = program
    if typed and difference((source, files, False)): typed = False
    deadline = time.monotonic() + 10  # seconds

    def shrink(text, build):
        lines, size = text.splitlines(), None
        while size != len("\n".join(lines)) and time.monotonic() < deadline:
            size, i = len("\n".join(lines)), 0
            while i < len(lines):
                indent = len(lines[i]) - len(lines[i].lstrip())
                end = i + 1
                while end < len(lines) and len(lines[end]) - len(lines[end].lstrip()) > indent: end += 1
                # Leave out the statement with its block, or only the line, or only the line around the block.
                for tried in (lines[:i] + lines[end:], lines[:i] + [line[4:] for line in lines[i + 1:end]] + lines[end:],
                              lines[:i] + lines[i + 1:]):
                    if len(tried) < len(lines) and difference(build("\n".join(tried) + "\n")):
                        lines = tried
                        break
                else: i += 1
        return "\n".join(lines) + "\n"

    source = shrink(source, lambda text: (text, files, typed))
    for name in list(files):
        others = {key: text for key, text in files.items() if key != name}
        if f'"{name}"' not in source: files = others
        else: files = {**others, name: shrink(files[name], lambda text: (source, {**others, name: text}, typed))}
    return source, files, typed


def shown(program, results):
    source, files, typed = program
    lines = ["----- program" + (" (typed into the REPL)" if typed else ""), source.rstrip()]
    for name, text in files.items(): lines += [f"----- {name}", text.rstrip()]
    for engine, (output, ended) in zip(("vm", "ast"), results): lines += [f"===== {engine}: {ended}", output.rstrip()]
    return "\n".join(lines)


def with_room_to_recurse(work):
    """work() in a thread with a big stack and no low limit from Python. On Python 3.11 a program that calls itself
    through map without end can meet Python's limit before BranLang's (common.py), at a depth that depends on the
    engine. This check is about BranLang's own limit, which is the same on both."""
    results = []
    threading.stack_size((255 if os.name == "nt" else 512) * 1024 * 1024)  # Windows allows less than 256 MB
    sys.setrecursionlimit(200_000)
    thread = threading.Thread(target=lambda: results.append(work()))
    thread.start()
    thread.join()
    if not results: raise SystemExit("The check itself failed (see the error above).")
    return results[0]


@contextlib.contextmanager
def own_folder():
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        try: yield
        finally: os.chdir(here)  # Windows can't remove the folder a process is in


def look_for_differences(job):
    """What is found in some of the programs of a seed, as texts (at most `most`)."""
    return with_room_to_recurse(lambda: _look_for_differences(*job))


def _look_for_differences(seed, numbers, most):
    found = []
    with own_folder():
        for source in FOUND_BEFORE if numbers and numbers[0] == 0 else []:
            if difference((source, {}, False)): found.append("\n########## A difference is back\n" + shown((source, {}, False), difference((source, {}, False))))
        for number in numbers:
            program = make(seed, number)
            if not difference(program): continue
            program = smaller(program)
            found.append(f"\n########## The engines differ: seed {seed}, program {number}\n" + shown(program, difference(program)))
            if len(found) >= most: break
    return found


def main():
    parser = argparse.ArgumentParser(description="Runs random programs on both engines and compares what they do.")
    parser.add_argument("--seed", type=int, default=NORMAL_SEED)
    parser.add_argument("--random", action="store_true", help="a new seed")
    parser.add_argument("--count", type=int, default=NORMAL_COUNT)
    parser.add_argument("--only", type=int, help="show this one program and what each engine does")
    parser.add_argument("--most", type=int, default=2, help="how many differences each process looks for")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="processes to use")
    options = parser.parse_args()
    seed = random.SystemRandom().randrange(10 ** 9) if options.random else options.seed
    if options.only is not None:
        with own_folder():
            program = make(seed, options.only)
            print(with_room_to_recurse(lambda: shown(program, [run(program, "vm"), run(program, "ast")])))
            return with_room_to_recurse(lambda: 1 if difference(program) else 0)
    started = time.monotonic()
    jobs = [(seed, range(first, options.count, options.jobs), options.most) for first in range(options.jobs)]
    if options.jobs == 1: found = look_for_differences(jobs[0])
    else:
        with multiprocessing.get_context("spawn").Pool(options.jobs) as pool:
            found = [text for texts in pool.map(look_for_differences, jobs) for text in texts]
    if found:
        print("\n".join(found))
        print(f"\nParity check failed: {len(found)} differences found (seed {seed}).")
        return 1
    print(f"Parity check passed: {options.count} random programs do the same on both engines "
          f"(seed {seed}, {time.monotonic() - started:.0f} s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
