# BranLang™ 🚀

![The BranLang IDE: lab data fitted with a straight line and charted](https://raw.githubusercontent.com/Brayowekesa/branlang/master/docs/images/ide-light.png)

**Version 0.8.0** (see [CHANGELOG.md](https://github.com/Brayowekesa/branlang/blob/master/CHANGELOG.md)).

Welcome to the official repository for **BranLang™**, a dynamic, interpreted programming language built from the ground up in Python. BranLang is designed to be simple, readable, and powerful, incorporating modern features like arrays and objects with an intuitive, unique syntax.

This project includes not only the language interpreter but also a full-featured, AI-powered web IDE for writing and running BranLang code directly in your browser.

## ⚡ Quickstart

**1. Get it** (you need [Python](https://www.python.org/downloads/) 3.11 or newer, and nothing else for the language itself):
```bash
git clone https://github.com/Brayowekesa/branlang.git
cd branlang
python branlang.py examples/engineering.bl   # run a program
python branlang.py                           # or try one line at a time; type exit to leave
```
No git? Press the green **Code** button on GitHub, choose **Download ZIP** and unpack it. If `python` isn't found (common on
macOS and Linux), type `python3` instead. To run your own program, save it as `my_file.bl` and type `python branlang.py my_file.bl`.

**Prefer a browser?** The web IDE needs three packages. Install them in a virtual environment (some systems refuse
`pip install` outside one, with `externally-managed-environment`):
```bash
python -m venv .venv
source .venv/bin/activate         # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                     # then open http://127.0.0.1:5000
```
Pick something from **📚 Examples** and press **RUN** (or Ctrl+Enter). The red "development server" warning in the terminal is
normal on your own computer. Next time, only the `activate` line and `python app.py` are needed.

**2. Try these.** Each one is the whole program:

Solve equations and do calculus:
```branlang
import "solve"
show(solve.roots(1, -5, 6))                       // [2.0, 3.0]
show(solve.area(fn(x) => x ** 2, 0, 3))           // 9.0
show(solve.system([[2, 1], [1, -1]], [5, 1]))     // [2.0, 1.0]   (2x + y = 5, x - y = 1)
```

AC circuits with complex numbers:
```branlang
import "math"
mem Z = 10 + math.j * 2 * math.pi * 50 * 0.2
show("Z = {round(Z, 2)} ohms, |Z| = {round(math.mag(Z), 2)}")   // Z = 10+62.83j ohms, |Z| = 63.62
```

Engineering helpers:
```branlang
import "eng"
show(eng.convert(100, "km/h", "mph"))   // 62.1371192237
show(eng.parallel(100, 220))            // 68.75   (two resistors in parallel)
show(eng.convert(98.6, "F", "C"))       // 37.0
```

Plot a graph:
```branlang
import "math"
import "plot"
plot.graph(fn(x) => math.sin(x), 0, 2 * math.pi, "sin")
plot.graph(fn(x) => math.cos(x), 0, 2 * math.pi, "cos")
plot.name("Waves")
plot.show()      // (in the IDE: drawn under the output. In the terminal: saved as plot1.svg, a picture any browser opens)
```
<img src="https://raw.githubusercontent.com/Brayowekesa/branlang/master/docs/images/waves.svg" alt="Sine and cosine chart" width="480">

Optional Gen Z mode:
<!-- check: error -->
```branlang
mem speed = 120
vibe("speed check:", speed)                  // (vibe prints, like show)
vibecheck(speed < 200, "way too fast fr")    // throws the message if the check fails
yeet "something broke"                        // yeet = throw
```

**3. New to programming?** The [tutorial](https://github.com/Brayowekesa/branlang/blob/master/docs/TUTORIAL.md) goes from "hello" to a small engineering project
in 11 short lessons, with exercises and answers.

**4. Stuck?** The [language reference](https://github.com/Brayowekesa/branlang/blob/master/docs/LANGUAGE.md) describes every statement, operator and built-in,
with an example for each. In the IDE, open **📖 Cheat sheet**. It lists every function in plain English, has a
search box, and clicking a function puts it into your code.

![Dark mode with the cheat sheet open](https://raw.githubusercontent.com/Brayowekesa/branlang/master/docs/images/ide-dark-cheatsheet.png)

## 📦 Install

You can use BranLang straight from a checkout (above), or install it with pip to get real commands
(Python 3.11 or newer; the language itself installs no other packages):

```bash
pip install branlang          # from PyPI
pip install "branlang[ide]"   # the same, plus Flask etc. for the web IDE
pip install .                 # from a checkout of this repository (or ".[ide]")
```
If `pip install branlang` says it cannot find a version, BranLang has not been published on PyPI yet:
install it from a checkout instead.

Everything is installed as one Python package, `branlang`, so it does not clash with other packages; a virtual
environment (`python -m venv .venv`) or `pipx install branlang` still keeps it tidy. Besides the commands below,
`python -m branlang my_program.bl` runs a program, and Python code can run BranLang with
`from branlang import run` (`run('show(1 + 2)')`).

The install adds these commands:

| Command | Same as | What it does |
|---|---|---|
| `branlang my_program.bl` (or `python -m branlang my_program.bl`) | `python branlang.py my_program.bl` | Runs a file on the VM; `--ast` uses the AST interpreter, `--dis` prints the bytecode. |
| `branlang` | `python branlang.py` | Starts the interactive prompt (REPL). |
| `branlang --version` | `python branlang.py --version` | Prints the BranLang version. |
| `branpkg list` (and `install`, `info`, `remove`, `new`, `test`) | `python branpkg.py ...` | Manages extensions and `.bl` libraries (see [Extensions and branpkg](https://github.com/Brayowekesa/branlang/blob/master/README.md#extensions-and-branpkg)). |
| `branlang-ide` | `python app.py` | Starts the web IDE at http://127.0.0.1:5000. Needs the `[ide]` extra; without it, it says how to install it. It reads `.env` (for `GOOGLE_API_KEY`) from the current folder. |

The bundled extensions (`import "control"`, `import "monitor"`, ...), the IDE's examples menu and the extension
template for `branpkg new` come with the install. Your own extensions and libraries still go in `~/.branlang`
(or `$BRANLANG_HOME`). `pip uninstall branlang` removes it again.

## ✨ Features

BranLang is a fully-featured scripting language that supports:

*   **Clean Syntax:** Indentation-based blocks and intuitive keywords make for readable and elegant code.
*   **Rich Data Types:**
    *   Numbers (Integers and Floats), including scientific notation (`100e-6`, `6.02E23`) and `1_000_000`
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
*   **Errors:** `try`/`catch` and `throw` with any value (see [Errors](https://github.com/Brayowekesa/branlang/blob/master/README.md#errors-try-catch-and-throw)).
*   **Classes:** `class`, `new`, `self`, inheritance with `super`, private `_properties` and operator overloading (see below).
*   **Strings:** escape sequences (`\n`, `\t`, `\"`, `\\`) and interpolation: `"Hello {name}, next year you'll be {age + 1}"`.
*   **Logic:** `not` (or `!`), `&&`, `||` and `??`: `when not done && tries < 3:`. `&&` and `||` stop early: in `i < len(a) && a[i] > 0`, `a[i]` is only read when `i < len(a)`. Values print the BranLang way: `true`, `false`, `null`.
*   **Compound assignment:** `+=`, `-=`, `*=`, `/=`, `%=`, `**=` on variables, object properties and array items.
*   **Built-in Standard Library:** math, type conversion, arrays and I/O (see [Built-in functions](https://github.com/Brayowekesa/branlang/blob/master/README.md#built-in-functions)).
*   **Plotting:** line, scatter, bar and function charts as SVG with `import "plot"` (see [Plotting](https://github.com/Brayowekesa/branlang/blob/master/README.md#plotting)).
*   **Math and engineering modules:** `math` (with complex numbers), `solve`, `stats` and `matrix` (see [Math and engineering](https://github.com/Brayowekesa/branlang/blob/master/README.md#math-and-engineering)).
*   **Engineering helpers:** constants, circuits, decibels and unit conversion with `import "eng"` (see [Engineering helpers](https://github.com/Brayowekesa/branlang/blob/master/README.md#engineering-helpers-eng)).
*   **Extensions:** more modules with `import "name"`, managed with `python branpkg.py` (see [Extensions and branpkg](https://github.com/Brayowekesa/branlang/blob/master/README.md#extensions-and-branpkg)).
*   **AI-Augmented Web IDE:**
    *   A beautiful web-based editor with syntax highlighting.
    *   A menu of ready-to-run examples, a searchable cheat sheet, and charts you can download as SVG or PNG.
    *   AI-powered code completion (press `Tab` to complete your code) using Google Gemini, when you add an API key.
    *   Light and Dark mode support.

## 🕹️ The BranLang™ Playground (Web IDE)

The easiest way to get started with BranLang is through its web-based IDE.

### Prerequisites

*   Python 3.11 or newer
*   Optional: a Google AI API key, only for AI code completion (Tab). Everything else works without one.

### Running the IDE

1.  **Clone the Repository:**
    ```bash
    git clone https://github.com/Brayowekesa/branlang.git
    cd branlang
    ```

2.  **Install Dependencies:**
    ```bash
    python -m venv .venv
    source .venv/bin/activate         # on Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    ```

3.  **Optional: set up your API key** (skip this if you don't need AI completion):
    *   Create a file named `.env` in the root of the project directory.
    *   Add your Google AI API key to this file:
      ```
      GOOGLE_API_KEY="YourGoogleApiKeyGoesHere"

      # Optional: Specify a different Gemini model (the default is gemini-flash-latest, the newest Flash model)
      # GEMINI_MODEL="name-of-the-model"
      ```

4.  **Run the Web Server:**
    ```bash
    python app.py
    ```

5.  **Open Your Browser:** Navigate to **`http://127.0.0.1:5000`**. You should now see the BranLang IDE, ready for you to code!
    If port 5000 is taken (on a Mac, AirPlay Receiver often uses it), choose another: `BRANLANG_PORT=5001 python app.py`
    (in Windows PowerShell: `$env:BRANLANG_PORT=5001; python app.py`).

### Safe mode

`python app.py` listens on `127.0.0.1` only, and there programs run with your own permissions, like on the
command line. Whenever the IDE could be reached by other people (`BRANLANG_HOST` set to another address such as
`0.0.0.0`, or the app served by `flask run`, gunicorn or another server) it switches to **safe mode**: each program
runs in a separate, limited process; `read_file`, `write_file` and importing `.bl` files give a catchable error;
`plot.save` shows the chart instead of writing a file; and a program is stopped after 5 seconds, 512 MB of memory
or 100,000 characters of output (the rest is cut off with a note). Plots are shown until they add up to
2,000,000 characters of drawing (`BRANLANG_PLOT_LIMIT`); later plots are left out with a note. `BRANLANG_SAFE_MODE=1` or `0` forces it on or off;
`BRANLANG_TIME_LIMIT`, `BRANLANG_MEMORY_LIMIT_MB` and `BRANLANG_OUTPUT_LIMIT` change the limits; `BRANLANG_PORT`
sets the port. The Flask debugger is off unless `FLASK_DEBUG=1`, and never runs on an address other than localhost.
Safe mode also limits how many programs run at once and how many runs one visitor can start per minute,
and turns AI autocomplete off (it would spend your Gemini quota) unless `BRANLANG_AUTOCOMPLETE=1`.
To host the IDE for other people, follow [DEPLOY.md](https://github.com/Brayowekesa/branlang/blob/master/DEPLOY.md): a ready Docker image runs it in safe mode as a
user with no rights.

On your own computer (full mode) the IDE answers only its own page at `http://127.0.0.1:5000` or
`http://localhost:5000`. Requests for any other host name, or sent by another web page, are refused, so a web site
you visit cannot use the IDE to read or change your files. Other computers are refused too. To open it under
another name, list that name in `BRANLANG_ALLOWED_HOSTS` (comma-separated). To let other computers in anyway, set
`BRANLANG_ALLOW_REMOTE=1` (they can then read and change your files too).

### Using the IDE

*   **Run:** press **▶ RUN**, or **Ctrl+Enter** (**⌘+Enter** on a Mac) from anywhere on the page.
    Text in the **Input** box is fed to `ask()` calls, one line each. Output appears while the program runs.
*   **■ Stop:** stops a running program (or press **Esc**). In safe mode it stops any program at once; on your own
    computer (full mode) it stops it at its next loop step or function call. Only one single, very long calculation
    (like `10 ** 10 ** 9`) runs to its end in the background first.
*   **Live charts:** charts made with the `monitor` extension draw themselves while the program runs, with alarm
    limits as dashed red lines and the newest values underneath (red while past a limit). Try the
    **Live tank monitor** example. Each live chart has a **Download PNG** button.
*   **📚 Examples:** pick a program from the menu above the editor to load it. If you have changed the
    code in the editor, the IDE asks before replacing it.
*   **Charts:** every `plot.show()` draws a chart under the output. Each has **Download SVG** and
    **Download PNG** buttons (`branlang-plot-1.svg`, `branlang-plot-1.png`, ...; the PNG is twice the size, for slides and reports).
*   **📖 Cheat sheet:** opens a side panel listing every built-in function and module function in plain English,
    with a search box (try `average`, `roots` or `chart`). Click an entry to put it into your code at the cursor;
    if it needs a module, the `import` line is added at the top for you. Press `Esc` to close it.
*   **Tab** indents, and **Shift+Tab** goes back. With a Google API key (see above), Tab asks the AI to finish your code instead.
*   The layout stacks the editor above the output on narrow windows and phones.

### Examples

All in the `examples/` folder, all in the IDE's Examples menu, and all runnable from the command line
(`python branlang.py examples/rc_circuit.bl`):

| Example | What it shows |
| --- | --- |
| `engineering.bl` | The full tour: equations, calculus, an AC circuit, force vectors, lab data and two charts |
| `rc_circuit.bl` | A capacitor charging through a resistor: `solve.simulate` compared with the exact formula |
| `ac_impedance.bl` | A series RLC circuit with complex numbers: impedance, phase, resonance and a frequency sweep chart |
| `projectile.bl` | A thrown ball with and without air drag (a system of equations), charting both paths |
| `damped_spring.bl` | A mass on a spring settling down for three amounts of damping |
| `lab_data.bl` | Measured points, `stats.best_fit`, a chart of the points with the fitted line, and a bar chart of the gaps |
| `genz_mode.bl` | The Gen Z layer: `vibe`, `vibecheck`, `yeet` with `try`/`catch`, `genz.rate` and `genz.hype` |
| `beam_bending.bl` | A wooden floor beam: bending moment, stress and sag from the textbook formulas, checked by simulation, for three beam depths |
| `best_launch_angle.bl` | A baseball with real air drag: tries many launch angles and finds the best one is no longer 45 degrees |
| `unit_converter.bl` | An American data sheet in metric units with `eng.convert`, extra units of your own, and where Celsius equals Fahrenheit |
| `wall_heat_loss.bl` | Heat loss through brick, insulation and plasterboard, with the temperature inside the wall |
| `truss.bl` | The forces in a triangular truss and its supports, from six equations at once |
| `pipe_flow.bl` | Pressure drop and pump power for water in a steel pipe, smooth and turbulent (Colebrook's equation with `solve.zero`) |
| `rod_heating.bl` | Heat moving along a metal rod, step by step (finite differences), charted at four moments |
| `find_frequencies.bl` | Which vibrations are hidden in 200 sensor readings: a Fourier transform with `stats.spectrum` |
| `tolerance.bl` | 2000 random voltage dividers: how far off 5 % resistors really are (Monte Carlo), with a bar chart |
| `parabola_fit.bl` | The best parabola through measurements (least squares with `matrix` and `solve.system`) |
| `oven_pid.bl` | Tuning a PID controller for an oven with the `control` extension: Ziegler-Nichols first, then by hand |
| `live_monitor.bl` | A water tank charted live while the program runs, with alarm limits (`monitor` extension) |
| `plant_monitor.bl` | A simulated tank read over Modbus and a simulated multimeter, recorded together (`modbus`, `serial`, `daq`) |

The [cookbook](https://github.com/Brayowekesa/branlang/blob/master/docs/COOKBOOK.md) has sixteen worked problems with their output and charts, six of them from
this list: circuits, structures, heat, fluids, control, signals, lab data and matrices.

To add your own, drop a `.bl` file in `examples/`. Its first comment line is the title shown in the menu and
the second is the short description. The test suite runs every example, so a broken one is caught.

The IDE's server also offers `GET /examples` (the list: `id`, `title`, `description`), `GET /examples/<id>`
(one example with its `code`) and `GET /reference` (the cheat sheet as JSON).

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

The bytecode engine lives in `branlang/bytecode.py` (opcodes and chunks), `branlang/compiler.py` (AST → bytecode)
and `branlang/vm.py` (stack-based VM). It supports everything the AST interpreter does, including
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
*   A line ending in `:` starts a block; finish it with an empty line. An open `[` or `{` also continues the input.
*   Errors are reported and the session carries on. Type `exit` or `exit()` (or press Ctrl-D) to quit.

## Editor support

`editors/vscode/` is a Visual Studio Code extension for `.bl` files: syntax highlighting (keywords, comments,
numbers, strings with their `{...}` expressions, built-in functions and modules), commenting with `Ctrl+/`,
auto-closing brackets, indentation after a line ending in `:`, and plain-English snippets (`fn`, `when`,
`for`, `forin`, `loop`, `try`, `class`, `plot`, ...), and it makes VS Code indent `.bl` files with spaces (BranLang
does not accept tabs). It has no build step and no dependencies. Install it from a `.vsix` file
(`code --install-extension branlang-0.8.0.vsix`), or copy the folder and reload VS Code:

```bash
cp -r editors/vscode ~/.vscode/extensions/branlang.branlang-0.8.0
```

Both ways are described in [editors/vscode/README.md](https://github.com/Brayowekesa/branlang/blob/master/editors/vscode/README.md). The grammar's keyword, built-in and module lists are
generated from the language by `python tools/gen_vscode_grammar.py`, and the tests fail if they fall behind.

## Error messages

Uncaught errors say where they happened, including inside imported modules:

```
BranLang Error (line 6): Division by zero.
BranLang Error (line 2 in my_utils.bl): Undefined variable 'x'. Create it with mem (or fn) before this line. A name made inside a block ends with that block.
```

Mistakes such as `"a" - 1` or `5 % 0` are ordinary BranLang errors, so `try`/`catch` can handle them.

If you type a word from another language, the error tells you the BranLang word to use instead:

| You typed | BranLang says |
|---|---|
| `let total = 0` (or `var`) | use `mem total = ...` |
| `x = 5` without declaring `x` | declare it first with `mem x = ...` |
| `if` / `elif` / `else` | use `when` / `otherwise when` / `otherwise` |
| `while x < 5:` | use `loop (x < 5):` |
| `def` / `function` | use `fn` |
| `print(...)` / `console.log(...)` | use `show(...)` |
| `Show(...)`, `True`, `raduis` | did you mean `show`, `true`, `radius`? |
| `sin(x)`, `math.sin(x)` without the import | first write `import "math"` |
| `x > 3 and x < 5`, `3 < x < 5`, `x is 5` | use `&&`: `x > 3 && x < 5`; use `==` |
| `x++`, `2x`, `x^2`, `3,5` | use `x += 1`, `2 * x`, `x ** 2`, `3.5` |
| `'text'`, `a.push(4)`, `a.length` | use `"text"`, `push(a, 4)`, `len(a)` |
| `f"{x:.2f}"`, `"%.2f" % (x, y)` | use `"{round(x, 2)}"`, without `f` and without format codes |
| `fn f(x, g=9.81):`, `fn f(x) = 2 * x` | give every value in the call; use `mem f = fn(x) => 2 * x` |
| `mem a = 1, b = 2`, `mem a, b = f()` | make one variable on each line |
| `for i in 1:5:`, `for name, f in forces:` | use `for i from 1 to 5:`; use `for name in forces:` and `forces[name]` |
| `[2 * x for x in a]`, `a[0:3]` | use `map(a, fn(x) => 2 * x)`, `map(range(0, 3), fn(i) => a[i])` |
| `sum(a)`, `math.ln(x)`, `raise "no"` | use `stats.sum(a)`, `math.log(x)`, `throw "no"` |

Some habits give no error, only another result: `mem n = 7 // 2` stores 7, because `//` starts a comment (use `math.floor(7 / 2)`);
`2 * a` and `a + b` repeat and join arrays (use `map`, `matrix.scale` or `matrix.add`); and `f(x=3)` stores 3 in your own
variable `x` and then passes it as the first value.

## Strings

```branlang
mem name = "Bran"
show("Hello {name}!\nYou have {len(name)} letters.")   # (any expression works inside { })
show("Literal braces: \{like this\}")
```

*   Escapes: `\n` newline, `\t` tab, `\r`, `\0`, `\"` quote, `\\` backslash, `\{` and `\}` literal braces.
*   Each `{...}` is converted the same way as `"" + value`; class instances use their `__str__` method.
*   String methods: `text.upper()`, `.lower()`, `.trim()`, `.contains(s)`, `.split(sep)`, `.replace(a, b)`.

## Anonymous functions

```branlang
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
| Types | `str(x)`, `int(x)`, `float(x)`, `type(x)` (`"int"`, `"float"`, `"complex"`, `"string"`, `"bool"`, `"null"`, `"array"`, `"object"`, `"function"`, `"class"`, or the class name for an instance) |
| Arrays | `len(x)`, `push(arr, item)`, `pop(arr)`, `range(end)` / `range(start, end, step)` (end not included), `sort(arr)`, `reverse(arr or string)`, `join(arr, sep)` |
| Higher-order (array and function in either order) | `map(arr, f)`, `filter(arr, f)` (items where `f(item)` is truthy), `reduce(arr, f, initial)` (`f(acc, item)`, left to right) |
| Output | `show_table(names, rows)` or `show_table(names, rows, decimals)`: rows in straight columns |
| Files | `read_file(path)`, `write_file(path, content)` |

`sort` and `reverse` return a new array and leave the original unchanged. `int("3.7")` gives `3`;
converting text that isn't a number raises an error you can `catch`.

`show_table` prints results in straight columns, here with 2 decimals:

```branlang
mem rows = []
for v from 10 to 30 step 10:
    push(rows, [v, v / 3.6, v ** 2 / 250])
show_table(["km/h", "m/s", "braking (m)"], rows, 2)
# km/h   m/s  braking (m)
# ----  ----  -----------
#   10  2.78         0.40
#   20  5.56         1.60
#   30  8.33         3.60
```

## Plotting

Draw charts with the built-in `plot` module. No extra installs are needed.

```branlang
import "plot"
plot.func(fn(x) => x * x - 2, -3, 3, "x² - 2")   # draw a function from x = -3 to 3
plot.scatter([1, 2, 3], [0.5, 2.1, 6.8], "measured")
plot.title("My first plot")
plot.show()
```

*   On the command line, `plot.show()` saves the chart as `plot1.svg` (then `plot2.svg`, ...) and prints where it went. Open the file in any web browser.
    In the web IDE the chart appears below the output.
*   Draw: `plot.line(x, y)`, `plot.scatter(x, y)`, `plot.bar(labels, values)`, `plot.func(f, xmin, xmax)`,
    and `plot.histogram(data)` for how often values occur (`plot.histogram(data, 20)` for 20 bars). Each takes an optional last argument, a label for the legend. Several calls draw on the same chart in different colours.
*   Decorate: `plot.title(text)`, `plot.xlabel(text)`, `plot.ylabel(text)`, `plot.grid(false)` to hide the grid.
*   Logarithmic axes: `plot.log_x()` and `plot.log_y()` space 1, 10, 100, ... evenly, for frequencies, decay and anything
    else that covers a wide range. They show only numbers above 0, and not bar charts or histograms. Call `plot.log_x()` before `plot.func`.
*   Finish: `plot.show()`, or `plot.save("chart.svg")` to choose the file name. Both start a new, empty chart.
    `plot.clear()` throws away the current chart.
*   `plot.func` skips points where the function fails or gives no number (like `1 / x` at 0), leaving a gap.

## Math and engineering

A full tour that uses every module (equations, calculus, an AC circuit, vectors, lab data and two charts)
is in `examples/engineering.bl`: run `python branlang.py examples/engineering.bl`.

These built-in modules make math and engineering problems short to write. Load one with
`import "name"` (no `.bl`); it becomes an object whose functions you call with a dot.
They are pure Python (no extra installs) and work on both engines.

```branlang
import "math"
import "solve"

show(math.sqrt(2), math.sin(math.pi / 6))            # 1.4142135623730951 0.5
show(solve.integrate(fn(x) => x ** 2, 0, 3))         # 9.0
```

**math** - angles are in **radians**; convert with `math.deg(r)` and `math.rad(d)`.

```branlang
import "math"
show(math.deg(math.atan(1)), math.linspace(0, 1, 5))  # 45.0 [0.0, 0.25, 0.5, 0.75, 1.0]
```

**Values between the lines of a table**, such as a steam table or a data sheet. `math.interpolate_grid` does the same for
a table with two inputs. An x outside the table is an error, not a guess.

```branlang
import "math"
mem temperature = [100, 110, 120, 130]               # C
mem pressure = [101.42, 143.38, 198.67, 270.28]      # kPa, saturated water
show(math.interpolate(temperature, pressure, 115))   # 171.025
show(round(math.interpolate(pressure, temperature, 150), 1))   # 111.2
```

**Random numbers** are in `math` too. With `math.random_seed` the program gets the same numbers every time; without it,
new ones. They are good for simulations and games, not for passwords or other secrets.

```branlang
import "math"
math.random_seed(1)
show(math.random_int(1, 6), math.random_int(1, 6))    # 2 5
show(round(math.random(), 3))                         # 0.847
show(round(math.random_normal(20, 0.5), 2))           # 20.03
```

**Complex numbers** - write them with `math.j` (or `math.complex(re, im)`); `+ - * / **` just work.

```branlang
import "math"
mem z = 4 + 3 * math.j
show(z * 2, math.mag(z), math.phase_deg(z))           # 8+6j 5.0 36.8698976458
show(math.polar(10, 30), round(z / 3, 2))              # 8.66025403784+5j 1.33+1j
```

**solve** - equations, roots, linear systems, derivatives, integrals and differential equations.

```branlang
import "solve"
show(solve.quadratic(1, 2, 5))                         # [-1+2j, -1-2j]
show(solve.root(fn(x) => x ** 3 - 2 * x - 5, 2, 3))    # 2.09455148154
show(solve.linear([[2, 1], [1, 3]], [3, 5]))           # [0.8, 1.4]   (2x + y = 3, x + 3y = 5)
show(solve.diff(fn(x) => x ** 3, 2))                   # 12.0

// Newton's cooling: dT/dt = -0.1 (T - 20), starting at 90 degrees, for 30 minutes
mem cooling = solve.ode(fn(t, T) => -0.1 * (T - 20), 90, 0, 30, 300)
show(cooling.y[300])                                   # 23.4850947866
```

For several equations at once, `y` has one row for each time: `map(result.y, fn(row) => row[0])` gives the first value at
every time, ready for a chart.

**stats** - `variance` and `std` are *population* statistics (divide by n); pass `true` as a
second argument for the *sample* versions (divide by n - 1).

```branlang
import "stats"
mem marks = [62, 75, 75, 81, 90]
show(stats.mean(marks), stats.median(marks), stats.std(marks))   # 76.6 75 9.13454979734
show(stats.fit_line([1, 2, 3, 4], [2.1, 3.9, 6.2, 7.8]))         # {"slope": 1.94, "intercept": 0.15, "r2": 0.995661375661}
```

For points on a curve, `stats.fit_polynomial(x, y, 2)` finds the best parabola (3 for a cubic, and so on), and
`stats.fit_formula` the best constants for a formula of your own, here Newton's law of cooling. Both also give the
`uncertainty` of each constant (its standard error) and `r2`, which is 1 for a perfect fit. The start values need to be roughly
right: from values far off, the search can end at constants that fit badly. Then `r2` is far below 1; try other start values.

```branlang
import "stats"
import "math"
mem t = [0, 1, 2, 3, 4, 5, 6]
mem T = [90.2, 74.1, 61.0, 51.8, 45.2, 39.5, 35.9]
mem curve = stats.fit_polynomial(t, T, 2)
show(map(curve.coefficients, fn(c) => round(c, 3)))        # [1.246, -16.332, 89.607]
show(round(stats.predict(curve, 2.5), 2))                  # 56.57

mem fit = stats.fit_formula(fn(t, room, start, k) => room + (start - room) * math.exp(-k * t), t, T, [20, 90, 0.1])
show(map(fit.constants, fn(c) => round(c, 3)))             # [24.075, 90.332, 0.289]
show(map(fit.uncertainty, fn(u) => round(u, 3)))           # [0.889, 0.287, 0.008]
```

**matrix** - a matrix is an array of rows, a vector is a plain array. Functions never change their inputs.

```branlang
import "matrix"
mem A = [[2, 1], [1, 3]]
show(matrix.det(A), matrix.inverse(A))                 # 5 [[0.6, -0.2], [-0.2, 0.4]]
show(matrix.mul(A, [1, 2]), matrix.cross([1, 0, 0], [0, 1, 0]))   # [4, 7] [0, 0, 1]
```

**Example: an AC circuit.** A 100 ohm resistor, 0.5 H inductor and 20 uF capacitor in series on 230 V, 50 Hz:

```branlang
import "math"
mem w = 2 * math.pi * 50
mem Z = 100 + math.j * w * 0.5 + 1 / (math.j * w * 20e-6)
mem I = 230 / Z
show("Z =", round(Z, 2), "ohm")                                        # Z = 100-2.08j ohm
show("I =", round(math.mag(I), 3), "A at", round(math.phase_deg(I), 2), "deg")   # I = 2.3 A at 1.19 deg
```

| Module | Functions |
| --- | --- |
| `math` | `pi`, `e`, `tau`, `inf`, `sqrt`, `cbrt`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2(y, x)`, `sinh`, `cosh`, `tanh`, `exp`, `log(x)` (natural) / `log(x, base)`, `log10`, `log2`, `floor`, `ceil`, `deg(rad)`, `rad(deg)`, `hypot(a, b, ...)`, `factorial(n)`, `gcd(a, b, ...)`, `lcm(a, b, ...)`, `linspace(start, stop, n)` (includes both ends), `clamp(x, low, high)`, `interpolate(xs, ys, x)`, `interpolate_grid(rows, columns, table, row, column)`, `fft(values)`, `inverse_fft(values)`, `random()` (0 to 1) / `random(low, high)`, `random_int(low, high)` (both ends included), `random_normal(mean, spread)`, `random_pick(list)`, `random_shuffle(list)`, `random_seed(n)` |
| complex (in `math`) | `j`, `complex(re, im)`, `re(z)`, `im(z)`, `mag(z)`, `phase(z)` (radians), `phase_deg(z)`, `polar(mag, angle_deg)`, `conj(z)`, `csqrt(x)` (square root that allows negatives); `exp`, `log`, `sin`, `cos`, `tan`, `sinh`, `cosh`, `tanh` also accept complex numbers |
| `solve` | `quadratic(a, b, c)` (array of real or complex roots), `root(f, a, b)` (root between a and b, where f changes sign) / `root(f, guess)`, `linear(A, b)` (solves A x = b), `diff(f, x)` (derivative), `integrate(f, a, b)`, `ode(f, y0, t0, t1, steps)` or `ode(f, y0, [t0, t1], steps)` (steps optional, default 100; dy/dt = f(t, y); returns `{"t": [...], "y": [...]}`; y0 may be an array for a system of equations; a step that is too large for a fast f is split inside) |
| `stats` | `sum`, `mean`, `median`, `mode` (smallest value on a tie), `variance(data)` / `variance(data, true)`, `std(data)` / `std(data, true)`, `min`, `max`, `range`, `percentile(data, p)` (p from 0 to 100), `correlation(x, y)`, `fit_line(x, y)` (least squares: `{"slope", "intercept", "r2"}`), `fit_polynomial(x, y, degree)`, `fit_formula(f, x, y, start)`, `predict(fit, x)`, `spectrum(readings, rate)` (`{"frequencies", "strengths"}`) |
| `matrix` | `identity(n)`, `zeros(rows, cols)`, `add(a, b)`, `sub(a, b)`, `scale(m, k)`, `mul(a, b)` (matrix x matrix, matrix x vector, vector x matrix), `transpose(m)`, `det(m)`, `inverse(m)`, `dot(u, v)`, `cross(u, v)` (3-vectors), `norm(v)` (length), `shape(m)`, `eigenvalues(m)`, `eigenvectors(m)` (one vector for each value, in the same order) |

*   **Rounding:** results of approximate methods (`root`, `diff`, `integrate`, `ode`, `linear`, `inverse`, stats,
    `sin`/`cos`/`tan`, `deg`, `polar`, ...) are rounded to 12 significant digits (`diff` to 10), which hides
    floating-point noise: `solve.integrate(fn(x) => x ** 2, 0, 3)` is `9.0`, not `8.999999999999998`.
*   **Complex numbers** print as `4+3j`; `type(z)` is `"complex"`, `abs(z)` is the magnitude and `round(z, 2)`
    rounds both parts. They cannot be compared with `<` or `>`. `math.sqrt(-4)` is an error; use `math.csqrt(-4)` (`0+2j`).
*   **Errors** are specific and can be caught, e.g. `solve.linear(): the matrix has 3 rows but b has 2 values.`
*   **Limits:** `integrate` needs finite limits and a function defined at both ends (it evaluates them);
    `ode` uses fixed-step RK4, so add steps for fast-changing solutions; `diff` gives the first derivative only.

## Engineering helpers (eng)

`import "eng"` gives physical constants, circuit formulas, decibels and unit conversion.
Results are rounded to 12 significant digits, like the other modules.

<!-- check: error -->
```branlang
import "eng"
import "math"
show(eng.parallel(100, 220), eng.series(100, 220))       # 68.75 320
show(eng.voltage_divider(12, 1000, 2000), eng.current(9, 450), eng.power(230, 2))   # 8.0 0.02 460
show(eng.convert(5, "km", "mi"), eng.convert(98.6, "F", "C"))   # 3.10685596119 37.0
show(eng.convert(3, "feet", "meters"), eng.db(2), eng.gravity)  # 0.9144 3.01029995664 9.80665
show(eng.convert(250, "MPa", "psi"), eng.convert(1500, "rpm", "rad/s"))   # 36259.4344326 157.079632679

// impedances work too: a resistor in parallel with a 0.5 H inductor at 50 Hz
mem Z = eng.parallel(100, math.j * 2 * math.pi * 50 * 0.5)
show(round(Z, 2), round(math.mag(Z), 2))                  # 71.16+45.3j 84.36

eng.convert(1, "km", "kg")   # stops with an error:
# BranLang Error (line 13): eng.convert(): can't convert km to kg: km is a length but kg is a mass.
```

| Group | Members |
| --- | --- |
| Constants (SI units) | `g` / `gravity` (9.80665 m/s²), `c` / `light_speed` (m/s), `h` / `planck` (J·s), `k_B` / `boltzmann` (J/K), `N_A` / `avogadro` (1/mol), `e_charge` / `electron_charge` (C), `eps0` (F/m), `mu0` (N/A²), `R` / `gas_constant` (J/(mol·K)), `G` (m³/(kg·s²)), `atm` (101325 Pa) |
| Circuits | `parallel(r1, r2, ...)` or `parallel([r1, r2, ...])`, `series(...)` (same forms), `voltage_divider(vin, r1, r2)` (voltage across r2), `current(volts, ohms)`, `voltage(amps, ohms)`, `resistance(volts, amps)`, `power(volts, amps)`. All but `power` accept complex impedances made with `math.j`. |
| Decibels | `db(power_ratio)` (10·log10), `db_voltage(ratio)` (20·log10), `from_db(db)` (back to a power ratio) |
| Units | `convert(value, "from", "to")`, `units()` (the table below, by kind) |

| Kind | Units for `eng.convert` |
| --- | --- |
| length | `m`, `cm`, `mm`, `km`, `in`, `ft`, `yd`, `mi`, `um` (µm), `nm` |
| area | `m2`, `cm2`, `mm2`, `km2`, `ha`, `in2`, `ft2`, `acre` |
| volume | `m3`, `L`, `mL`, `cm3`, `mm3`, `in3`, `ft3`, `gal` (US gallon), `gal_uk` |
| mass | `kg`, `g`, `mg`, `lb`, `oz`, `t` (tonne) |
| density | `kg/m3`, `g/cm3`, `lb/ft3` |
| time | `s`, `ms`, `us` (µs), `ns`, `min`, `h`, `day`, `week` |
| speed | `m/s`, `km/h`, `mph`, `knot`, `ft/s` |
| flow | `m3/s`, `m3/h`, `L/s`, `L/min`, `gpm` (US gallons per minute), `cfm` (cubic feet per minute) |
| temperature | `C`, `F`, `K` |
| force | `N`, `kN`, `MN`, `lbf`, `kgf` |
| torque | `Nm`, `kNm`, `lbf.ft`, `lbf.in` |
| pressure and stress | `Pa`, `hPa`, `kPa`, `MPa`, `GPa`, `bar`, `mbar`, `atm`, `psi`, `ksi`, `mmHg` |
| energy | `J`, `kJ`, `MJ`, `GJ`, `cal`, `kcal`, `Wh`, `kWh`, `MWh`, `eV`, `BTU` |
| power | `mW`, `W`, `kW`, `MW`, `GW`, `hp` (mechanical horsepower) |
| angle | `deg`, `rad` |
| rotation | `rpm`, `rev/s`, `rad/s`, `deg/s` |
| frequency | `Hz`, `kHz`, `MHz`, `GHz` |
| voltage, current | `mV`, `V`, `kV`; `uA` (µA), `mA`, `A` |
| resistance | `mohm`, `ohm`, `kohm`, `Mohm` |

*   Capital letters don't matter (`"KM"`, `"kwh"` and `"c"` work), except where they change the meaning: `mW` is a
    thousandth of a watt and `MW` a million, and `nm` is a length but `Nm` a torque. `"mpa"` is an error that asks for `"MPa"`.
*   You can also write `"m²"`, `"m^2"`, `"µm"`, `"kΩ"`, `"N·m"`, `"N/mm2"`, `"lb-ft"` and `"°C"`. Everyday words
    work too: `"meters"`, `"feet"`, `"inches"`, `"pounds"`, `"hours"`, `"celsius"`, `"fahrenheit"`, `"kelvin"`, `"kph"`, `"litres"`, `"newtons"`, ...
*   Temperatures convert properly (`100 C` is `212 F`, not a simple scale); a temperature below absolute zero is an error.
*   Mistakes give friendly errors: `I don't know the unit "mlie". Did you mean "mile"?`, or mixing kinds as above.
*   `cal` is the small calorie (4.184 J); food "Calories" are `kcal`.

## Extensions and branpkg

Extensions add modules on top of the core language (instruments, control systems, ...). They are loaded
like built-in modules, with `import "name"`. BranLang comes with these (each has a README in its folder):

| Extension | What it does | Uses |
|---|---|---|
| `control` | transfer functions, PID, step and Bode responses, stability | nothing |
| `daq` | simulated signals, recording several channels, smoothing, threshold crossings, CSV files from a spreadsheet or instrument | files |
| `serial` | serial/USB instruments with SCPI commands; simulated multimeter, power supply and echo | hardware |
| `modbus` | Modbus TCP and RTU client (registers and coils); a simulated water tank | network, hardware |
| `plc` | Siemens S7 client (S7comm, port 102): data blocks, merkers, inputs and outputs by address like `DB1.DBD4`, tags; a simulated S7 PLC with a tank | network, hardware |
| `mqtt` | MQTT 3.1.1 client for IoT brokers: publish, subscribe with wildcards, latest values; a simulated broker with a tank | network |
| `monitor` | live charts in the web IDE while the program runs, alarm limits, sparkline status text | nothing |
| `sensor` | a simulated sensor, and the template for writing your own | nothing |

Every hardware extension has a simulator (`connect("sim")`), so you can learn and test with no device attached;
for a real one, connect to its port or address instead (`pip install pyserial` for serial lines). Extensions that
use files, the network or hardware are turned off in the web IDE's safe mode.
`examples/plant_monitor.bl` records a Modbus tank and a serial multimeter together with `daq`, and
`examples/live_monitor.bl` charts a simulated tank live with `monitor`.

`monitor` in a few lines (in the web IDE the chart moves while the loop runs):

```branlang
import "monitor"
mem tank = monitor.chart("Tank level", {"unit": "%", "high": 80})
for i from 0 to 20:
    monitor.add(tank, i * 0.5, 50 + 2 * i)
show(monitor.text(tank))   # Tank level: value ▁▁▂▂▂▃▃▄▄▄▅▅▅▆▆▇▇▇██ 90 % HIGH
monitor.show(tank)         # (the whole chart as a picture)
```

`sensor` in a few lines:

```branlang
import "sensor"
mem probe = sensor.simulated("temperature", 7)
show(sensor.read(probe), sensor.unit(probe))   # 21.88 C
```

`branpkg` installs and manages extensions and `.bl` libraries in `~/.branlang` (or `$BRANLANG_HOME`):

```bash
python branpkg.py new my_device                 # a new extension, copied from the template
python branpkg.py test my_device                # run its tests on both engines, and its examples
python branpkg.py install ./my_device           # or a git URL (https:// or git@), or a file.bl
python branpkg.py list                          # bundled and installed extensions and libraries
python branpkg.py info my_device
python branpkg.py remove my_device
```

An extension that uses files, the network or hardware says so in its manifest, and is turned off in the web
playground's safe mode. How to write, test and install one: [docs/EXTENSIONS.md](https://github.com/Brayowekesa/branlang/blob/master/docs/EXTENSIONS.md).

## Friendly names

Many module functions also have a plain-English name. Both names always work; the docs and the
IDE's cheat sheet use the English one.

| Module | English name = original |
| --- | --- |
| `solve` | `roots` = `quadratic`, `zero` = `root`, `system` = `linear`, `slope` = `diff`, `area` = `integrate`, `simulate` = `ode` |
| `stats` | `average` = `mean`, `middle` = `median`, `most_common` = `mode`, `spread` = `std`, `best_fit` = `fit_line` |
| `matrix` | `times` = `mul`, `flip` = `transpose`, `size` = `shape`, `length` = `norm` |
| `plot` | `graph` = `func`, `points` = `scatter`, `bars` = `bar`, `name` = `title` |
| `math` | `degrees` = `deg`, `radians` = `rad`, `round_up` = `ceil`, `round_down` = `floor` |
| `eng` | `gravity` = `g`, `light_speed` = `c`, `planck` = `h`, `boltzmann` = `k_B`, `avogadro` = `N_A`, `electron_charge` = `e_charge`, `gas_constant` = `R` |

**Gen Z mode (optional).** `yeet` is another spelling of `throw`, `vibe(...)` prints like `show`, and
`vibecheck(condition, "message")` throws the message when the condition is false. `import "genz"` adds
`genz.rate(score)` (a 0-10 score becomes `"absolute W"`, `"valid"`, `"mid"`, `"kinda sus"` or `"L"`) and
`genz.hype()` (a random cheer), and makes uncaught errors read playfully (`bruh moment (line 3): ...`).

<!-- check: error -->
```branlang
import "genz"
vibecheck(len("abc") == 3, "length is off")
vibe(genz.rate(9.5))        # absolute W
yeet "no cap, this broke"   # stops the program with a playful error
```

## Errors: try, catch and throw

```branlang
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

```branlang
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
    have no `self`/`super` (an error before the program starts), are inherited by subclasses (`Sub.square(3)`), follow the
    same `_private` rule, and can only be called on the class: `obj.square(3)` is an error.
*   `len(obj)` calls the class's `__len__()`, which must return a non-negative int.
*   `for item in obj` loops over what the class's `__iter__()` returns (an array, or an object's keys).

## Running the Tests

Each `tests/<name>.bl` is run and its output compared with `tests/<name>.out`
(`<name>.in` supplies input, `<name>.err` marks an expected error):

```bash
python run_tests.py        # bytecode VM
python run_tests.py --ast  # AST interpreter
```

The suite also runs `tests/check_reference.py`, which fails if a built-in or module member (or one of
its plain-English names) is missing from the cheat sheet in `branlang/stdlib/reference.py`, or if a module member
is never used in any `tests/*.bl` file.
It also checks that `docs/LANGUAGE.md` is up to date with its generator (`tests/check_language_doc.py`) and
runs every example in it, in `docs/TUTORIAL.md` and in `docs/COOKBOOK.md` on both engines
(`tests/check_language_examples.py`). In the tutorial and the cookbook, every example must print exactly the output
shown, and the charts must be the ones the examples draw.
It also runs every program in `examples/` (in a temporary folder, so their charts don't litter the repo)
and fails if any of them stops with an error.
Bundled extensions are tested the same way: every `extensions/<name>/tests/*.bl` on both engines, and every
`extensions/<name>/examples/*.bl`; `tests/check_extensions.py` checks the extension loader and `branpkg`, and
`tests/check_live_run.py` checks the web IDE's live run (streamed output and charts, Stop, safe-mode limits).
`tests/check_packaging.py` builds the sdist and, from it, the wheel (`pyproject.toml`, `MANIFEST.in`), checks what is in
them (only the `branlang` package in the wheel, never `.env` in the sdist), installs the wheel into a fresh virtual
environment and runs the installed `branlang` and `branpkg` commands and `python -m branlang` there (it is skipped,
and passes, when setuptools is not installed). Publishing to PyPI is described in [docs/RELEASING.md](https://github.com/Brayowekesa/branlang/blob/master/docs/RELEASING.md).

`tests/check_bench.py` runs the benchmark programs in `benchmarks/` at a small size on both engines and
checks their answers. To time them, run `python tools/bench.py` (results in [docs/BENCHMARKS.md](https://github.com/Brayowekesa/branlang/blob/master/docs/BENCHMARKS.md)).

GitHub Actions runs all of this on Python 3.11, 3.12, 3.13 and 3.14 for every push and pull request.
The latest results from a completely fresh setup are in [docs/TEST_RESULTS.md](https://github.com/Brayowekesa/branlang/blob/master/docs/TEST_RESULTS.md).

## Project direction and contributing

- [docs/TUTORIAL.md](https://github.com/Brayowekesa/branlang/blob/master/docs/TUTORIAL.md): the tutorial for complete beginners, 11 lessons with exercises.
- [docs/COOKBOOK.md](https://github.com/Brayowekesa/branlang/blob/master/docs/COOKBOOK.md): sixteen complete engineering and math programs to copy and change.
- [docs/LANGUAGE.md](https://github.com/Brayowekesa/branlang/blob/master/docs/LANGUAGE.md): the language reference. Every statement, operator and built-in, with a
  working example for each. It is generated by `python tools/gen_language_doc.py` from `docs/language_template.md`
  (the hand-written part) and `branlang/stdlib/reference.py` (the built-ins); edit those, not LANGUAGE.md.
- [ROADMAP.md](https://github.com/Brayowekesa/branlang/blob/master/ROADMAP.md): the long-term plan. It covers **BranLang Core** (the language) and **BranLang Engineering**
  (extensions for instruments, Modbus, sensors, PLCs and IoT), the milestones, and a log of decisions.
- [ARCHITECTURE.md](https://github.com/Brayowekesa/branlang/blob/master/ARCHITECTURE.md): how the code is built, and the rules that must always hold.
- [AGENTS.md](https://github.com/Brayowekesa/branlang/blob/master/AGENTS.md): rules for AI coding assistants. Assistants must read the architecture and roadmap
  before changing anything, and must ask before changing the direction.

## License

BranLang is released under the [MIT license](https://github.com/Brayowekesa/branlang/blob/master/LICENSE).
