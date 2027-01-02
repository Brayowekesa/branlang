<!-- Source of docs/LANGUAGE.md. Edit this file, then run: python tools/gen_language_doc.py
     The {{...}} markers are filled in by the generator.

     Every ```branlang block is run by tests/check_language_examples.py on both engines and must finish
     without an error. An ```output block right after it gives the exact text it must print.
     An HTML comment line just before a block changes how it is checked:
       check: vm-only      run it on the VM only (nothing needs this now: both engines have every feature)
       check: error        it must stop with an error; the ```output block after it is the error text
       check: stdin TEXT   feed TEXT to ask() (\n starts a new line)
       check: file NAME    do not run this block; save it as NAME next to the other blocks of this page
       check: skip         do not run this block
       check: chart FILE   the first chart it draws must be FILE (an SVG, relative to docs/) -->
# The BranLang Language Reference

BranLang is a small, friendly language for math, engineering and plotting. This page describes every
statement, operator and built-in function. Every example on this page is run by the test suite, so what you
read here is what BranLang does today.

BranLang is **not** Python or JavaScript. It has no `if`, `else`, `while`, `def`, `let` or `print`:
use `when`, `otherwise`, `loop`, `fn`, `mem` and `show`.

## Contents

{{CONTENTS}}

## Running a program

BranLang files end in `.bl`.

```bash
python branlang.py hello.bl          # run a file (bytecode VM, the default engine)
python branlang.py --ast hello.bl    # run it on the AST interpreter instead
python branlang.py                   # interactive prompt (REPL)
python app.py                        # web IDE at http://127.0.0.1:5000
```

The two engines behave the same.

```branlang
show("Hello, world!")
```
```output
Hello, world!
```

## Program layout

### Statements and lines

One statement per line. A statement is a declaration (`mem`, `const`, `fn`, `class`), an assignment,
a function call, or a control statement such as `when` or `for`. A bare value on its own line, like `1 + 2`,
is an error: write `show(1 + 2)` to print it.

### Blocks and indentation

A line that starts a block ends with a colon `:`, and the lines inside the block are indented with spaces.
Use the same indentation for every line of a block (four spaces is usual). The block ends where the
indentation goes back.

```branlang
mem temperature = 30
when temperature > 25:
    show("It is warm.")
    show("Drink water.")
show("This line is outside the block.")
```
```output
It is warm.
Drink water.
This line is outside the block.
```

### Comments

A comment starts with `//` or `#` and runs to the end of the line. Comments can be on a line of their own
or after code, and they do not affect indentation.

```branlang
// This is a comment.
# So is this.
mem g = 9.81   // metres per second squared
show(g)        # prints 9.81
```
```output
9.81
```

## Values and types

| Type | Examples | `type(x)` gives |
| --- | --- | --- |
| Whole number | `42`, `-7`, `1_000_000` | `"int"` |
| Decimal number | `3.14`, `.5`, `2e-6`, `6.02E23` | `"float"` |
| Complex number | `4 + 3 * math.j` (needs `import "math"`) | `"complex"` |
| Text | `"hello"` | `"string"` |
| True or false | `true`, `false` | `"bool"` |
| Nothing | `null` | `"null"` |
| Array (a list) | `[1, 2, 3]` | `"array"` |
| Object (named values) | `{"name": "Ada", "age": 36}` | `"object"` |
| Function | `fn(x) => x * 2`, `len` | `"function"` |
| Class and instance | `Dog`, `new Dog("Rex")` | `"class"`, `"Dog"` |

```branlang
show(type(42), type(3.14), type("hi"), type(true), type(null))
show(type([1, 2]), type({"a": 1}), type(len))
```
```output
int float string bool null
array object function
```

`show` prints `true`, `false` and `null` the way you write them, also inside arrays and objects, and prints
the text items of an array or object in double quotes, the way you write them (with `\"`, `\\` and `\n` for
a quote, a backslash and a new line inside them):

```branlang
show(true, false, null, [1, "two", null], {"ok": true})
```
```output
true false null [1, "two", null] {"ok": true}
```

### Numbers

Whole numbers and decimal numbers mix freely. Write big numbers with `_` between digits to make them easy
to read, and use scientific notation (`e` or `E`, then an optional sign and the exponent) for very large or
very small values. A number with an exponent is always a decimal number.

```branlang
mem population = 8_100_000_000
mem capacitor = 100e-6
mem avogadro = 6.02E23
show(population, capacitor, avogadro, 1.5e+2)
show(7 / 2, 6 / 2, 7 % 3, 2 ** 10)
```
```output
8100000000 0.0001 6.02e+23 150.0
3.5 3.0 1 1024
```

`/` always gives a decimal number (`6 / 2` is `3.0`). `int(x)` gives a whole number by
dropping the decimals, and `round(x)` gives the nearest whole number (`round(2.7)` is `3`). `round(x, 2)`
keeps two decimals. A number exactly in the middle goes to the even one: `round(2.5)` is `2`.
Dividing by zero is an error.

### Truth values

`true` and `false` are the two truth values. A condition (in `when`, `loop`, `filter`, ...) also accepts
other values: `false`, `null`, `0`, `0.0`, `""` (empty text), `[]` (empty array) and `{}` (empty object)
count as false, and everything else counts as true.

```branlang
mem items = []
when items:
    show("there are items")
otherwise:
    show("the list is empty")
```
```output
the list is empty
```

## Variables

### Declaring a variable with `mem`

`mem name = value` creates a variable. A variable must be declared with `mem` before it can be used or
changed. Names are made of letters, digits and `_`, and do not start with a digit. Names are case-sensitive.

```branlang
mem width = 4
mem height = 2.5
mem area = width * height
show("area:", area)
```
```output
area: 10.0
```

### Constants with `const`

`const NAME = value` creates a variable that can never be changed. Changing it is an error.

```branlang
const SPEED_OF_SOUND = 343
show(SPEED_OF_SOUND * 2)
```
```output
686
```

<!-- check: error -->
```branlang
const LIMIT = 3
LIMIT = 4
```
```output
BranLang Error (line 2): Cannot assign to constant 'LIMIT'.
```

### Assignment

`name = value` changes a variable that already exists. Assigning to a name that was never declared is an
error that tells you to use `mem`.

```branlang
mem count = 1
count = count + 1
show(count)
```
```output
2
```

<!-- check: error -->
```branlang
total = 5
```
```output
BranLang Error (line 1): Undefined variable 'total'. Declare it first with: mem total = ...
```

An assignment also gives the assigned value, so `a = b = 0` sets both.

### Compound assignment

These shorten "change a variable using its own value". They work on variables, object properties and
array items.

| Write | Means |
| --- | --- |
| `x += y` | `x = x + y` (also joins text: `s += "!"`) |
| `x -= y` | `x = x - y` |
| `x *= y` | `x = x * y` |
| `x /= y` | `x = x / y` |
| `x %= y` | `x = x % y` |
| `x **= y` | `x = x ** y` |

There is no `^=`, `++` or `--`.

```branlang
mem score = 10
score += 5
score *= 2
score -= 1
show(score)
mem label = "v"
label += "2"
show(label)
mem stock = {"apples": 3}
stock.apples += 2
mem cells = [1, 2, 3]
cells[1] **= 3
show(stock, cells)
```
```output
29
v2
{"apples": 5} [1, 8, 3]
```

### Scope

A variable declared with `mem` inside a block (a `when`, a loop, a function) belongs to that block and
disappears when the block ends. Declaring a name that already exists outside the block makes a new,
separate variable inside it. Assigning without `mem` changes the outer variable.

```branlang
mem level = 1
when true:
    mem level = 2
    show("inside:", level)
show("outside:", level)
when true:
    level = 3
show("after assignment:", level)
```
```output
inside: 2
outside: 1
after assignment: 3
```

A function looks names up each time it runs: first in the blocks around the place where it was defined,
innermost first, then in the variables of its own file. So a function can use a variable, or call a
function, that the same block declares on a later line, as long as that line has run by then:

```branlang
mem unit = "m"
fn report():
    fn label(value):
        return str(value) + " " + unit
    show(label(5))
    mem unit = "cm"
    show(label(5))
    fn twice(n):
        return half(n) * 4
    fn half(n):
        return n / 2
    show(twice(3))
report()
```
```output
5 m
5 cm
6.0
```

## Text (strings)

Text is written in double quotes: `"hello"`. Join pieces with `+`; when one side of `+` is text, the other
side is turned into text.

```branlang
mem name = "Ada"
show("Hello, " + name + "!")
show("Answer: " + 42)
```
```output
Hello, Ada!
Answer: 42
```

### Escapes

A backslash starts an escape. Any other character after a backslash is an error.

| Escape | Gives |
| --- | --- |
| `\n` | new line |
| `\t` | tab |
| `\r` | carriage return |
| `\0` | the zero character |
| `\"` | a double quote |
| `\\` | a backslash |
| `\{` and `\}` | literal braces (not interpolation) |

```branlang
show("Line one\nLine two")
show("Tab:\there, a \"quote\", a back\\slash and \{braces\}")
```
```output
Line one
Line two
Tab:	here, a "quote", a back\slash and {braces}
```

### Interpolation

Any expression inside `{` and `}` in a string is worked out and put into the text.

```branlang
mem item = "bolt"
mem price = 0.25
mem count = 12
show("{count} x {item} = {price * count} dollars")
show("Shout: {item.upper()}, length {len(item)}")
```
```output
12 x bolt = 3.0 dollars
Shout: BOLT, length 4
```

### Text methods

Call these on any text with a dot. Text also works with `len`, `reverse` and `str`.

```branlang
mem line = "  red,green,blue  "
mem clean = line.trim()
show(clean.upper(), clean.lower())
show(clean.split(","), clean.contains("green"), clean.replace(",", " / "))
show(len("hello"), reverse("hello"), str(3.5) + "!")
```
```output
RED,GREEN,BLUE red,green,blue
["red", "green", "blue"] true red / green / blue
5 olleh 3.5!
```

## Arrays

An array is an ordered list of values in square brackets. Items can be of any type,
including other arrays. Positions (indexes) start at 0. Reading or writing past the end is an error.
A division always gives a decimal, and one that is a whole number works as a position: `a[4 / 2]` is `a[2]`. `a[1.5]` is
an error. `mem b = a` gives the same array a second name; `mem b = a + []` makes a copy.

```branlang
mem primes = [2, 3, 5, 7]
show(primes[0], primes[3], len(primes))
primes[0] = 1
push(primes, 11)
show(primes)
mem last = pop(primes)
show(last, primes)
show([1, 2] + [3])
mem grid = [[1, 2], [3, 4]]
grid[1][0] = 30
show(grid, grid[1][0])
```
```output
2 7 4
[1, 3, 5, 7, 11]
11 [1, 3, 5, 7]
[1, 2, 3]
[[1, 2], [30, 4]] 30
```

A long array can go over several lines, indented as you like. Lines can end only between values, and each value
except the last needs a comma after it, also at the end of a line. A comma after the last value is allowed.

```branlang
mem beams = [
    ["steel", 200],   // material, stiffness in GPa
    ["aluminium", 69],
    ["oak", 11],
]
for beam in beams:
    show("{beam[0]}: {beam[1]} GPa")
```
```output
steel: 200 GPa
aluminium: 69 GPa
oak: 11 GPa
```

A missing comma is an error, so a forgotten `*` can't turn into an extra value:

<!-- check: error -->
```branlang
mem x = 7
show([2 x, 3])
```
```output
BranLang Error (line 2): Expected ',' or ']', but found the name 'x'. A number can't be followed by a name. To multiply, use '*', like: 2 * x
```

## Objects

An object holds named values. Keys are text in double quotes. Read and write a value with a dot
(`point.x`) or with brackets (`point["x"]`); brackets also take a key held in a variable. Assigning to a
new key adds it. Reading a key that is not there gives `null`.

```branlang
mem point = {"x": 3, "y": 4}
show(point.x, point["y"])
point.x = 6
point["z"] = 0
mem key = "y"
show(point[key], point, point.missing)
show(len(point))
```
```output
3 4
4 {"x": 6, "y": 4, "z": 0} null
3
```

A long object can be written over several indented lines:

```branlang
mem motor = {
    "name": "M1",
    "rpm": 1450,
    "rated": {"volts": 400, "amps": 7.5}
}
show(motor.rated.volts)
```
```output
400
```

## Operators

### Arithmetic

| Operator | Meaning | Example | Result |
| --- | --- | --- | --- |
| `+` | add (or join text and arrays) | `2 + 3` | `5` |
| `-` | subtract | `2 - 3` | `-1` |
| `*` | multiply | `2 * 3` | `6` |
| `/` | divide (always a decimal) | `7 / 2` | `3.5` |
| `%` | remainder (has the sign of the right side) | `-7 % 3` | `2` |
| `**` | power | `2 ** 3` | `8` |
| `-x` | negative | `-(2 + 3)` | `-5` |

### Comparison

`==` (equal), `!=` (not equal), `<`, `>`, `<=`, `>=`. They give `true` or `false`. `==` compares arrays and
objects by their contents, `1 == 1.0` is true, and text compares in alphabetical (character) order.

```branlang
show(1 == 1.0, [1, 2] == [1, 2], "apple" < "banana", 5 != 4)
```
```output
true true true true
```

Comparisons can't be chained as in maths. `2 < x < 5` is an error; write `2 < x && x < 5`:

<!-- check: error -->
```branlang
mem x = 9
show(2 < x < 5)
```
```output
BranLang Error (line 2): Comparisons can't be chained. Join two comparisons with '&&' (and), like: a < b && b < c
```

To compare the answer of a comparison with something, put it in brackets: `(x > 2) == true`.

### Logic

| Operator | Meaning |
| --- | --- |
| `not a` (or `!a`) | not: `true` when `a` is false-like (`false`, `null`, `0`, `""`, `[]`) |
| `a && b` | and: `true` when both are true |
| `a \|\| b` | or: `true` when either is true |
| `a ?? b` | `a`, unless `a` is `null`; then `b` |

`&&` and `||` always give `true` or `false`. They stop early: when the left side already decides the answer, the right
side is not worked out at all. So the left side can protect the right one, as in `i < len(a) && a[i] > 0`, which never
reads `a[i]` when `i` is too large. `??` always works out both sides. `not` applies to the whole comparison after it, as in English:
`not x == 5` means `not (x == 5)`.

```branlang
mem speed = 80
show(speed > 50 && speed < 100, speed < 10 || speed > 200)
mem done = false
show(not done, not speed > 100, !true)
mem nickname = null
show(nickname ?? "no nickname")
mem a = [3, 4]
mem i = 2
show(i < len(a) && a[i] > 0, i >= len(a) || a[i] == 0)
```
```output
true false
true true false
no nickname
false true
```

### Precedence

From the tightest-binding (worked out first) to the loosest:

| Level | Operators | Groups |
| --- | --- | --- |
| 1 | `f(x)` call, `a[i]` index, `a.b` member | left to right |
| 2 | `**` | right to left: `2 ** 3 ** 2` is `2 ** 9` |
| 3 | `-x`, `+x` | |
| 4 | `*`, `/`, `%` | left to right |
| 5 | `+`, `-` | left to right |
| 6 | `==`, `!=`, `<`, `>`, `<=`, `>=` | only one, without brackets |
| 7 | `not`, `!` | |
| 8 | `&&` | left to right |
| 9 | `\|\|` | left to right |
| 10 | `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `**=` | right to left |
| 11 | `??` | right to left |

Two things to watch for:

- A power comes before a minus sign, as in school: `-2 ** 2` is `-(2 ** 2) = -4`. Write `(-2) ** 2` for `4`. A minus
  in the exponent needs no brackets: `2 ** -1` is `0.5`.
- `??` is looser than `=`, so put it in brackets when you assign: `x = (a ?? b)`. (In a declaration,
  `mem x = a ?? b` works as expected.)

```branlang
show(1 + 2 * 3, (1 + 2) * 3, 2 ** 3 ** 2, -2 ** 2, (-2) ** 2, 2 ** -1)
mem name = "Ada"
name = (null ?? "Bran")
show(name)
```
```output
7 9 512 -4 4 0.5
Bran
```

## Conditions: `when`, `otherwise when`, `otherwise`

`when` runs its block if the condition is true. Any number of `otherwise when` branches can follow, and an
optional `otherwise` runs when none of the conditions were true. Brackets around a condition are allowed
but not needed. Empty lines between the `:` and the block are fine.

```branlang
mem temperature = 12
when temperature > 25:
    show("hot")
otherwise when temperature > 15:
    show("mild")
otherwise when (temperature > 5):
    show("cool")
otherwise:
    show("cold")
```
```output
cool
```

Compare with `==`. A single `=` stores a value, so it is an error as the condition of a `when` or `loop`:

<!-- check: error -->
```branlang
mem level = 3
when level = 5:
    show("full")
```
```output
BranLang Error (line 2): A single '=' stores a value, so it can't be used as a condition. To compare, use '==', like: when x == 3:
```

Storing a value and comparing it in one condition is allowed, with brackets around the `=`:
`loop ((line = next_line()) != null):`.

## Loops

### Counting: `for i from a to b`

Counts from `a` to `b`, **including** `b`. Add `step` to count by another amount; a negative step counts
down, and a decimal step works too. If the step goes the wrong way, as in `for i from 5 to 1:`, or is 0, the block
never runs.

```branlang
for i from 1 to 3:
    show("i =", i)
for t from 0 to 1 step 0.5:
    show("t =", t)
for n from 3 to 1 step -1:
    show(n)
```
```output
i = 1
i = 2
i = 3
t = 0
t = 0.5
t = 1.0
3
2
1
```

### Over items: `for x in items`

Goes through the items of an array in order. On an object it goes through the keys it has when the loop
starts, so the loop can add keys without changing which ones it visits.

```branlang
for colour in ["red", "green"]:
    show(colour)
mem ages = {"Ada": 36, "Alan": 41}
for person in ages:
    show(person, "is", ages[person])
    ages[person + " next year"] = ages[person] + 1
show(ages)
```
```output
red
green
Ada is 36
Alan is 41
{"Ada": 36, "Alan": 41, "Ada next year": 37, "Alan next year": 42}
```

### While a condition holds: `loop (condition):`

Repeats its block while the condition is true. The brackets are required.

```branlang
mem n = 1
loop (n < 100):
    n *= 3
show(n)
```
```output
243
```

### `break` and `continue`

`break` leaves the innermost loop at once. `continue` skips the rest of this pass and starts the next one.
Both work in every kind of loop. Outside a loop they are an error, found before the program starts. A loop
around a function's definition or call doesn't count: `break` can't leave a function.

```branlang
for i from 1 to 10:
    when i % 2 == 0:
        continue
    when i > 7:
        break
    show(i)
```
```output
1
3
5
7
```

## Functions

### Defining and calling: `fn` and `return`

`fn name(parameters):` defines a function. `return value` ends it and gives back the value; a function
that ends without `return` gives `null`. `return` always needs a value (write `return null` for none).
Calling a function with the wrong number of arguments is an error. A function must be defined before the
line that first calls it runs.

```branlang
fn area(radius):
    return 3.14159 * radius ** 2

fn greet(name, greeting):
    show(greeting + ", " + name)

show(area(2))
greet("Ada", "Hello")
show(greet("Bran", "Hi"))
```
```output
12.56636
Hello, Ada
Hi, Bran
null
```

Functions can call themselves (recursion). Up to 999 calls can be running inside each other; one more
stops with "Maximum recursion depth exceeded.", which `try`/`catch` can catch.

```branlang
fn factorial(n):
    when n <= 1:
        return 1
    return n * factorial(n - 1)
show(factorial(10))
```
```output
3628800
```

### Functions are values

A function can be stored in a variable, an array or an object, passed to another function, and returned
from one. Built-in functions are values too.

```branlang
fn double(x):
    return x * 2
mem f = double
mem tools = {"twice": double, "size": len}
show(f(5), tools.twice(7), tools.size("abc"))
show(map([1, 2, 3], double))
```
```output
10 14 3
[2, 4, 6]
```

### Anonymous functions (lambdas): `fn(x) => expression`

`fn(parameters) => expression` makes a function without a name whose body is one expression, which is its
return value. Use a named `fn` for a body of several lines.

```branlang
mem square = fn(x) => x * x
mem add = fn(a, b) => a + b
show(square(4), add(2, 3), (fn() => 42)())
show(map([1, 2, 3, 4], fn(x) => x * 10))
show(filter([1, 2, 3, 4], fn(x) => x % 2 == 0))
show(reduce([1, 2, 3, 4], fn(total, x) => total + x, 0))
```
```output
16 5 42
[10, 20, 30, 40]
[2, 4]
10
```

### Closures

A function defined inside another function (named or anonymous) keeps the variables around it, and can
keep changing them after the outer function has returned. A loop variable is captured separately for each
pass of the loop.

```branlang
fn make_counter():
    mem count = 0
    fn next():
        count += 1
        return count
    return next

mem counter = make_counter()
counter()
counter()
show(counter())

mem make_adder = fn(n) => fn(x) => x + n
show(make_adder(10)(5))

mem steps = []
for i from 1 to 3:
    push(steps, fn() => i * 100)
show(steps[0](), steps[2]())
```
```output
3
15
100 300
```

## Classes

### Defining a class: `class`, `init`, `self`, `new`

A class groups data and the functions (methods) that work on it. Inside the class body, only methods
(`fn ...`) are allowed. `init` is the constructor: `new Name(arguments)` makes an instance and calls `init`
with the arguments. Inside a method, `self` is the instance; it is not written as a parameter. Properties
are created by assigning to `self.name`.

```branlang
class Tank:
    fn init(capacity):
        self.capacity = capacity
        self.level = 0
    fn fill(amount):
        self.level = min(self.level + amount, self.capacity)
        return self
    fn percent():
        return 100 * self.level / self.capacity

mem tank = new Tank(200)
tank.fill(50).fill(100)
show(tank.level, tank.percent(), type(tank), type(Tank))
```
```output
150 75.0 Tank class
```

### Inheritance and `super`

`class Child(Parent):` inherits every method of `Parent`. A method with the same name replaces the
parent's; `super.method(...)` calls the parent's version.

```branlang
class Animal:
    fn init(name):
        self.name = name
    fn speak():
        return self.name + " makes a sound"

class Dog(Animal):
    fn init(name, breed):
        super.init(name)
        self.breed = breed
    fn speak():
        return super.speak() + ": woof"

mem rex = new Dog("Rex", "collie")
show(rex.speak(), rex.breed)
```
```output
Rex makes a sound: woof collie
```

### Private properties

A property whose name starts with `_` is private: only code inside a class can read or change it.

```branlang
class Account:
    fn init():
        self._balance = 0
    fn deposit(amount):
        self._balance += amount
    fn balance():
        return self._balance

mem account = new Account()
account.deposit(40)
show(account.balance())
try:
    show(account._balance)
catch e:
    show("error:", e)
```
```output
40
error: Cannot access private property '_balance' outside of a class.
```

### Static methods: `static fn`

`static fn` declares a method that belongs to the class itself, not to an instance. Call it on the class
name. Static methods have no `self` or `super`, are inherited by subclasses, and cannot be called on an
instance.

```branlang
class Convert:
    static fn c_to_f(c):
        return c * 9 / 5 + 32

class Convert2(Convert):
    static fn f_to_c(f):
        return (f - 32) * 5 / 9

show(Convert.c_to_f(100), Convert2.c_to_f(0), Convert2.f_to_c(212))
```
```output
212.0 32.0 100.0
```

### Special methods (operator overloading)

A class can define methods with special names that BranLang calls for you:

| Method | Used for |
| --- | --- |
| `__str__()` | `show(obj)`, `"" + obj` and `"{obj}"` |
| `__add__(other)`, `__sub__`, `__mul__`, `__div__`, `__mod__`, `__pow__` | `obj + other`, `-`, `*`, `/`, `%`, `**` |
| `__radd__(other)`, `__rsub__`, `__rmul__`, `__rdiv__` | the same, when the instance is on the right: `2 * obj` |
| `__neg__()` | `-obj` |
| `__eq__(other)`, `__ne__`, `__lt__`, `__gt__`, `__le__`, `__ge__` | `==`, `!=`, `<`, `>`, `<=`, `>=` |
| `__len__()` | `len(obj)`; must return a whole number that is 0 or more |
| `__iter__()` | `for item in obj`; returns an array (or an object, to loop over its keys) |

```branlang
class Vec:
    fn init(x, y):
        self.x = x
        self.y = y
    fn __add__(other):
        return new Vec(self.x + other.x, self.y + other.y)
    fn __rmul__(k):
        return new Vec(k * self.x, k * self.y)
    fn __eq__(other):
        return self.x == other.x && self.y == other.y
    fn __str__():
        return "Vec({self.x}, {self.y})"

mem a = new Vec(1, 2)
mem b = new Vec(3, 4)
show(a + b, 2 * a, a == new Vec(1, 2))
show("a is {a}")

class Playlist:
    fn init(songs):
        self.songs = songs
    fn __len__():
        return len(self.songs)
    fn __iter__():
        return self.songs

mem mix = new Playlist(["intro", "outro"])
show(len(mix))
for song in mix:
    show(song)
```
```output
Vec(4, 6) Vec(2, 4) true
a is Vec(1, 2)
2
intro
outro
```

## Errors: `try`, `catch`, `throw`

### Catching errors: `try` and `catch`

If anything in the `try` block fails, the program jumps to the `catch` block, and the name after `catch`
holds the error. Errors from BranLang itself (dividing by zero, a bad conversion, a missing variable, ...)
arrive as their message text.

```branlang
try:
    mem ratio = 10 / 0
    show("not printed")
catch e:
    show("caught:", e)
try:
    int("abc")
catch problem:
    show(problem)
```
```output
caught: Division by zero.
Cannot convert string 'abc' to int.
```

### Raising your own errors: `throw`

`throw value` stops the current work with an error. Any value can be thrown: text, a number, an object.
`catch` receives it unchanged. `yeet` is another spelling of `throw` (Gen Z mode), and
`vibecheck(condition, "message")` throws the message when the condition is false.

```branlang
fn check_age(age):
    when age < 0:
        throw "Age cannot be negative: {age}"
    return age

try:
    check_age(-5)
catch e:
    show("caught:", e)

try:
    throw {"code": 404, "reason": "not found"}
catch e:
    show(e.code, e.reason)

try:
    yeet "same as throw"
catch e:
    show(e)
```
```output
caught: Age cannot be negative: -5
404 not found
same as throw
```

### Uncaught errors

An error that nothing catches stops the program and prints `BranLang Error`, the line number and the
message. You never see a Python traceback.

<!-- check: error -->
```branlang
mem values = [1, 2, 3]
show(values[0])
show(values[5])
```
```output
BranLang Error (line 3): Array index out of bounds: 5. The array has 3 items: numbers 0 to 2.
```

If you type a word from another language, the error names the BranLang word to use:

| You typed | Use instead |
| --- | --- |
| `let x = 0`, `var x = 0` | `mem x = 0` |
| `if` / `elif` / `else` | `when` / `otherwise when` / `otherwise` |
| `while x < 5:` | `loop (x < 5):` |
| `def`, `function` | `fn` |
| `print(...)`, `console.log(...)` | `show(...)` |

<!-- check: error -->
```branlang
if 2 > 1:
    show("yes")
```
```output
BranLang Error (line 1): 'if' is not a BranLang keyword. Conditions use 'when', like: when x > 0:
```

## Modules: `import`

### Built-in modules: `import "name"`

`import "name"`, without `.bl`, loads a built-in module. It creates one constant named after the module,
and you use its members with a dot. Inside a function or a block, that constant belongs to the block. The built-in modules are: {{MODULES}}. Their members are listed in
[Built-in functions and modules](#built-in-functions-and-modules).

```branlang
import "math"
import "stats"
show(math.sqrt(16), math.round_down(math.pi))
show(stats.average([2, 4, 9]))
```
```output
4.0 3
5.0
```

Reading a member that a module does not have is an error that suggests the closest name.

### Extensions: `import "name"`

Extensions add more modules, for example for instruments or control systems. They are loaded the same way
and work the same way as built-in modules. `import "name"` looks for a built-in module first, then for an
extension that comes with BranLang (in the `extensions` folder), then for one you installed with
`python branpkg.py install` (in `~/.branlang/extensions`). The `sensor` extension, a simulated sensor, comes
with BranLang:

```branlang
import "sensor"
mem probe = sensor.simulated("temperature", 7)
show(sensor.read(probe), sensor.unit(probe))
```
```output
21.88 C
```

An extension that uses files, the network or hardware is turned off in the web playground (safe mode), and
importing it there is an error that `try`/`catch` can catch. `import "name"` with a name that is neither a
module nor an extension is an error that lists the ones that are available. Writing and installing
extensions is explained in [EXTENSIONS.md](EXTENSIONS.md); the bundled ones are listed in
[Built-in functions and modules](#built-in-functions-and-modules).

### Your own files: `import "file.bl"`

`import "file.bl"` runs another BranLang file and makes its variables, constants and functions available.
The file's functions keep using the file's own variables; your program gets a copy of each one. Imported
inside a function or a block, the file's names belong to that block, like its own variables.
The path is relative to the folder you run BranLang from; if the file is not there, BranLang also looks in
`~/.branlang/libs` (where `python branpkg.py install file.bl` puts libraries). A program runs a file only
once, however many times it imports it; a file that another imported file also imports runs again there,
with its own variables. For example, with this file saved as `shapes.bl`:

<!-- check: file shapes.bl -->
```branlang
const PI = 3.14159

fn circle_area(r):
    return PI * r * r
```

another program can use it:

```branlang
import "shapes.bl"
show(circle_area(2), PI)
```
```output
12.56636 3.14159
```

## Input and output

### Printing: `show`

`show(a, b, ...)` prints its values on one line, separated by spaces, then starts a new line.
`show()` prints an empty line. `vibe(...)` does the same (Gen Z mode). As a shortcut, a line that starts
with `>` prints the values after it.

```branlang
show("x =", 3, "y =", 4)
show()
> "short form", 1 + 1
```
```output
x = 3 y = 4

short form 2
```

### Asking the user: `ask`, `askInt`, `askFloat`

`ask(prompt)` shows the prompt and returns the line the user types, as text. `askInt` and `askFloat` turn
the answer into a whole or decimal number, and give an error (which `try`/`catch` can catch) if it is not
one. In the web IDE, the lines of the Input box are the answers.

<!-- check: stdin Ada\n3 -->
```branlang
mem name = ask("Your name? ")
mem boxes = askInt("How many boxes? ")
show("Thanks {name}, {boxes * 12} items.")
```
```output
Thanks Ada, 36 items.
```

### Files: `read_file` and `write_file`

`write_file(path, text)` replaces the file with the text, and `read_file(path)` gives a file's contents as
text. Paths are relative to the folder you run BranLang from.

```branlang
write_file("notes.txt", "line 1\nline 2")
mem text = read_file("notes.txt")
show(text.split("\n"))
```
```output
["line 1", "line 2"]
```

## Reserved words

These words are part of the language and cannot be used as variable or function names:

{{KEYWORDS}}

After a dot, any word can be a member name, so `plot.show()` works.

## Built-in functions and modules

This part is generated from the cheat sheet (`branlang/stdlib/reference.py`), the same list the web IDE shows.
Built-ins and text methods are always available; module members need `import "name"` first.

{{REFERENCE}}
