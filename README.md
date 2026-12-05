# BranLang™ 🚀

 <!-- Optional: Add a screenshot of your IDE here -->

Welcome to the official repository for **BranLang™**, a dynamic, interpreted programming language built from the ground up in Python. BranLang is designed to be simple, readable, and powerful, incorporating modern features like arrays and objects with an intuitive, unique syntax.

This project includes not only the language interpreter but also a full-featured, AI-powered web IDE for writing and running BranLang code directly in your browser.

## ✨ Features

BranLang is a fully-featured scripting language that supports:

*   **Clean Syntax:** Indentation-based blocks and intuitive keywords make for readable and elegant code.
*   **Rich Data Types:**
    *   Numbers (Integers and Floats)
    *   Strings
    *   Booleans (`true`, `false`)
*   **Powerful Data Structures:**
    *   **Arrays (Lists):** `mem my_list = [1, "two", 3.0]`
    *   **Objects (Dictionaries):** `mem user = {"name": "Alex", "score": 100}`
*   **Modern Control Flow:**
    *   `when/otherwise when/otherwise` for clean conditional logic.
    *   `loop (condition)` for `while`-style loops.
    *   `for i from 1 to 10` for classic counting loops.
    *   `for item in my_list` for easy iteration over arrays.
*   **First-Class Functions:** Define functions with `fn`, accept parameters, and `return` values.
*   **Closures:** Nested functions capture and update variables from the scope they were defined in.
*   **Errors:** `try`/`catch` and `throw` with any value (see [Errors](#errors-try-catch-and-throw)).
*   **Classes:** `class`, `new`, `self`, inheritance with `super`, private `_properties` and operator overloading (see below).
*   **Strings:** escape sequences (`\n`, `\t`, `\"`, `\\`) and interpolation: `"Hello {name}, next year you'll be {age + 1}"`.
*   **Compound assignment:** `+=`, `-=`, `*=`, `/=`, `%=`, `**=` on variables, object properties and array items.
*   **Built-in Standard Library:** math, type conversion, arrays and I/O (see [Built-in functions](#built-in-functions)).
*   **Plotting:** line, scatter, bar and function charts as SVG with `import "plot"` (see [Plotting](#plotting)).
*   **AI-Augmented Web IDE:**
    *   A beautiful web-based editor with syntax highlighting.
    *   AI-powered code completion (press `Tab` to complete your code) using Google Gemini.
    *   Light and Dark mode support.

## 🕹️ The BranLang™ Playground (Web IDE)

The easiest way to get started with BranLang is through its web-based IDE.

### Prerequisites

*   Python 3.x
*   Optional: a Google AI API key, only for AI code completion (Tab). Everything else works without one.

### Running the IDE

1.  **Clone the Repository:**
    ```bash
    git clone https://github.com/Brayowekesa/branlang.git
    cd branlang
    ```

2.  **Install Dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

3.  **Optional: set up your API key** (skip this if you don't need AI completion):
    *   Create a file named `.env` in the root of the project directory.
    *   Add your Google AI API key to this file:
      ```
      GOOGLE_API_KEY="YourGoogleApiKeyGoesHere"

      # Optional: Specify a different Gemini model (defaults to gemini-pro)
      # GEMINI_MODEL="gemini-1.5-pro-latest"
      ```

4.  **Run the Web Server:**
    ```bash
    python app.py
    ```

5.  **Open Your Browser:** Navigate to **`http://127.0.0.1:5000`**. You should now see the BranLang IDE, ready for you to code!

### `requirements.txt`
```text
Flask==3.0.0
python-dotenv==1.0.0
requests>=2.31
```
The language itself needs no packages; these are only for the web IDE.

## Running BranLang Files

```bash
python branlang.py my_program.bl          # compile to bytecode and run on the VM (default)
python branlang.py --ast my_program.bl    # tree-walking AST interpreter
python branlang.py --dis my_program.bl    # print the compiled bytecode instead of running
```

Set `BRANLANG_ENGINE=ast` to make the AST interpreter the default (this also applies to the web IDE).

The bytecode engine lives in `bytecode.py` (opcodes and chunks), `compiler.py` (AST → bytecode)
and `vm.py` (stack-based VM). It supports everything the AST interpreter does, including
closures (nested functions that capture and update variables of the scope they were defined in),
and produces identical output on the whole test suite.

## Interactive prompt (REPL)

Run `python branlang.py` with no file (add `--ast` for the interpreter):

```
bran> mem nums = [3, 1, 2]
bran> sort(nums)
[1, 2, 3]
bran> fn square(x):
...       return x * x
...
bran> square(7)
49
```

*   Variables, functions and classes persist between inputs.
*   An expression on its own (or a function call) prints its value, unless it is `null`.
*   A line ending in `:` starts a block; finish it with an empty line. Open brackets also continue the input.
*   Errors are reported and the session carries on. Type `exit` (or press Ctrl-D) to quit.

## Error messages

Uncaught errors say where they happened, including inside imported modules:

```
BranLang Error (line 6): Division by zero.
BranLang Error (line 2 in my_utils.bl): Undefined variable 'x'.
```

Mistakes such as `"a" - 1` or `5 % 0` are ordinary BranLang errors, so `try`/`catch` can handle them.

## Strings

```
mem name = "Bran"
show("Hello {name}!\nYou have {len(name)} letters.")   # any expression works inside {}
show("Literal braces: \{like this\}")
```

*   Escapes: `\n` newline, `\t` tab, `\r`, `\0`, `\"` quote, `\\` backslash, `\{` and `\}` literal braces.
*   Each `{...}` is converted the same way as `"" + value`; class instances use their `__str__` method.
*   String methods: `text.upper()`, `.lower()`, `.trim()`, `.contains(s)`, `.split(sep)`, `.replace(a, b)`.

## Anonymous functions

```
mem double = fn(x) => x * 2
mem make_adder = fn(n) => fn(x) => x + n   # captures n
show(double(4), make_adder(10)(5))         # 8 15
show(map([1, 2, 3], fn(x) => x * x))       # [1, 4, 9]
```

`fn(params) => expression` is a function value whose body is a single expression (its return value).
Like named functions, it captures the variables around it. Use a named `fn name(...):` for multi-line bodies.

## Built-in functions

| Group | Functions |
| --- | --- |
| Math | `sqrt(x)`, `pow(x, y)`, `abs(x)`, `round(x, digits)`, `max(...)`, `min(...)` |
| Types | `str(x)`, `int(x)`, `float(x)`, `type(x)` (`"int"`, `"float"`, `"string"`, `"bool"`, `"null"`, `"array"`, `"object"`, `"function"`, `"class"`, or the class name for an instance) |
| Arrays | `len(x)`, `push(arr, item)`, `pop(arr)`, `range(end)` / `range(start, end, step)` (end not included), `sort(arr)`, `reverse(arr or string)`, `join(arr, sep)` |
| Higher-order | `map(arr, f)`, `filter(arr, f)` (items where `f(item)` is truthy), `reduce(arr, f, initial)` (`f(acc, item)`, left to right) |
| Files | `read_file(path)`, `write_file(path, content)` |

`sort` and `reverse` return a new array and leave the original unchanged. `int("3.7")` gives `3`;
converting text that isn't a number raises an error you can `catch`.

## Plotting

Draw charts with the built-in `plot` module. No extra installs are needed.

```
import "plot"
plot.func(fn(x) => x * x - 2, -3, 3, "x² - 2")   # draw a function from x = -3 to 3
plot.scatter([1, 2, 3], [0.5, 2.1, 6.8], "measured")
plot.title("My first plot")
plot.show()
```

*   On the command line, `plot.show()` saves the chart as `plot1.svg` (then `plot2.svg`, ...) and prints where it went. Open the file in any web browser.
    In the web IDE the chart appears below the output.
*   Draw: `plot.line(x, y)`, `plot.scatter(x, y)`, `plot.bar(labels, values)`, `plot.func(f, xmin, xmax)`.
    Each takes an optional last argument, a label for the legend. Several calls draw on the same chart in different colours.
*   Decorate: `plot.title(text)`, `plot.xlabel(text)`, `plot.ylabel(text)`, `plot.grid(false)` to hide the grid.
*   Finish: `plot.show()`, or `plot.save("chart.svg")` to choose the file name. Both start a new, empty chart.
    `plot.clear()` throws away the current chart.
*   `plot.func` skips points where the function fails or gives no number (like `1 / x` at 0), leaving a gap.

## Errors: try, catch and throw

```
fn check_age(age):
  when age < 0:
    throw "Age cannot be negative: {age}"
  return age

try:
  check_age(-5)
catch e:
  show("caught:", e)      # caught: Age cannot be negative: -5
```

*   `throw` accepts any value: a string, a number, an object (`throw {"code": 404}`) or a class instance.
    `catch e` receives the thrown value unchanged, so `e.code` works.
*   Errors raised by the language itself (division by zero, `int("abc")`, ...) arrive as message strings.
*   A `throw` nobody catches stops the program with `BranLang Error: <value>` (instances use `__str__`).

## Classes

```
class Vec:
  fn init(x, y):          # constructor; called by new Vec(...)
    self.x = x
    self.y = y
  fn __add__(other):      # operator overloading
    return new Vec(self.x + other.x, self.y + other.y)
  fn __str__():           # used by show() and string concatenation
    return "Vec({self.x}, {self.y})"

class Vec3(Vec):          # inheritance
  fn init(x, y, z):
    super.init(x, y)
    self.z = z

show(new Vec(1, 2) + new Vec(3, 4))   # Vec(4, 6)
```

*   Methods are declared with `fn` inside the class and use `self` implicitly (no `self` parameter).
*   `init` is the constructor; it always returns the new instance.
*   Properties starting with a single `_` are private: they can only be read or written by code inside a class.
*   Overloadable operators: `__add__`, `__sub__`, `__mul__`, `__div__`, `__mod__`, `__pow__`, `__neg__`,
    `__eq__`, `__ne__`, `__lt__`, `__gt__`, `__le__`, `__ge__`, `__str__`, plus `__radd__`, `__rsub__`,
    `__rmul__` and `__rdiv__` for when the instance is on the right (e.g. `2 * v`).
*   `static fn name(...)` declares a static method, called on the class: `Math2.square(3)`. Static methods
    have no `self`/`super` (a compile-time error), are inherited by subclasses (`Sub.square(3)`), follow the
    same `_private` rule, and can only be called on the class: `obj.square(3)` is an error.
*   `len(obj)` calls the class's `__len__()`, which must return a non-negative int.
*   `for item in obj` loops over what the class's `__iter__()` returns (an array, or an object's keys).
*   Classes are only supported by the VM engine (the default), not by `--ast`.

## Running the Tests

Each `tests/<name>.bl` is run and its output compared with `tests/<name>.out`
(`<name>.in` supplies input, `<name>.err` marks an expected error):

```bash
python run_tests.py        # bytecode VM
python run_tests.py --ast  # AST interpreter (skips tests marked `// vm-only` on their first line)
```
