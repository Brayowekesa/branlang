# Changelog

Version rules are in [ROADMAP.md](ROADMAP.md) ("Milestones").

## Unreleased

## v0.8.0 (2027-01-01), fewer traps for beginners

**Nine changes to the language and the web IDE. The first six can change a program that ran before.**

- **`-x ** 2` is `-(x ** 2)`**, as in school, Python and MATLAB. For `x = 3` it was 9 and is now -9, so a formula such as
  `math.exp(-x ** 2)` gives the right answer. Write `(-x) ** 2` to square the negative number. `2 ** -1` is still `0.5`.
- **Comparisons can't be chained.** `2 < x < 5` compared the answer of `2 < x` with 5, so it was always true. Now it is an
  error that says to write `2 < x && x < 5`. This counts for all of `<`, `>`, `<=`, `>=`, `==` and `!=`, so
  `a == b == c` is an error too. Comparing the answer of a comparison still works with brackets: `(a < b) == c`.
- **`&&` and `||` stop early**, as in most languages: when the left side decides the answer, the right side is not worked
  out. `i < len(a) && a[i] > 0` no longer reads past the end of the array. A function call, `ask()` or assignment on the
  right side now only happens when it is needed. The answer is still always `true` or `false`.
- **`=` as a condition is an error.** `when x = 3:` silently stored 3 in `x` and then ran its block. Now `when` and
  `loop` say: "A single '=' stores a value, so it can't be used as a condition. To compare, use '=='". This also counts
  inside brackets and next to `&&`, `||`, `not` and `??`. Storing a value and comparing it still works:
  `loop ((line = next_line()) != null):`. So do `+=`, `-=` and the others, as in `loop (n -= 1):`.
- **`round(x)` gives a whole number**: `round(3.2)` is `3`, not `3.0`. `round(x, digits)` is unchanged, also
  `round(3.2, 0)`, which is `3.0`. Infinity, nan and complex numbers stay as they were.
- **A missing comma is an error.** With `x = 7`, `[2 x, 3]` was quietly `[2, 7, 3]`, and `max(1 2)` was `max(1, 2)`. Now an
  array, a function call, `new` and a text method say "Expected ',' or ']', but found ...". A comma too many, as in
  `[1, 2,]`, is still fine. `[[1, 2] [3, 4]]` and `a[0, 1]` were errors already and now say what to write.
- **Arrays can go over several lines**, indented as you like, with comments, empty lines and a comma after the last
  value. A comma that is missing at the end of a line is an error.
- **Empty lines after a `:`** are allowed before the block. A line with only a tab, or a tab and a comment, now counts
  as empty everywhere; before, it ended the block.
- **Tab in the web IDE indents** when the AI autocomplete is off or has no API key (it gave an error message). With a
  key, Tab still asks the AI. The line under the editor says which one it does.

**A walk through BranLang as a beginner.** [docs/BEGINNER_AUDIT.md](docs/BEGINNER_AUDIT.md) lists every place where a
first-year student following the README and the tutorial gets stuck, what was done about it and what is left.
This part changes no program that ran before; only error texts, documents and the command line changed.

- **Error messages say what to write instead**, on both engines. Quotes copied from a web page, `'text'`, a missing `"`,
  `;`, `^`, `x++`, `2x`, `3,5`, `x is 5`, `=>` for `>=`, `{ }` blocks, `return` without a value, names with spaces or
  that start with a digit, and lines with the wrong indentation all get a hint.
- **Names that don't exist**: "Did you mean 'radius'?", also for a wrong capital letter (`Show`, `True`); `sin` and
  `math.sin` without the import say to write `import "math"`.
- **Arrays**: `a[3]` past the end tells how many items there are; `a.push(4)`, `a.length` and `a(0)` tell the BranLang way.
- **Operators on the wrong kind of value** use plain words: "Can't use '-' between string and int. To turn text into a
  number, use int(...) or float(...)." instead of "Unsupported operand type(s) for -: 'string' and 'int'". A program that
  compares the text of a caught error with the old words needs the new ones.
- **Command line**: `--help`; an unknown option and a missing file say what to do; a program that doesn't ask for input no
  longer waits when its input is a pipe that stays open (an editor's Run button); `help` at the prompt.
- **Web IDE**: a port that is in use gives a plain message that says how to choose another.
- **README and tutorial**: first steps that work on macOS and Linux systems that refuse `pip install`, the right Python
  version, imports in every example, and the traps that give no error (`mem` inside a loop, counting down).

**Random programs on both engines.** `tests/check_parity_fuzz.py` makes 7,000 random programs, runs each on the VM and on
the AST interpreter and compares output and error text. The test run always uses the same programs; `--random` makes new
ones, and a difference is made as small as possible before it is shown. It found these differences, now fixed:

- `show(items, add(2))`, where `add` changes `items`: the AST interpreter wrote `items` as it was before the call. Now both
  engines work out all values first, as the VM did.
- `for i from [1] to [5]:` gave Python's own error text on the AST interpreter, and could change the array.
- A `__str__` that returns `self` stopped at a depth that depended on the engine.
- The text of instances inside each other (`__str__`): the VM stopped at about 770 levels, the AST interpreter at 999.
- A file imported inside a function: the VM didn't count the calls already running towards the limit on nested calls.
- `null / z` with a complex `z` of 0 is "Division by zero." on the VM too.

**A last check before the release.** The math, statistics, matrix, solver, unit and control results were compared with
scientific libraries, and the installed package was used like a new user would. Fixed:

- **The web IDE works without internet.** Its editor with colours is loaded from the internet; when that failed, nothing on
  the page worked, not even Run. Now a plain text editor takes its place, with the same keys, examples and cheat sheet.
- **`solve.quadratic` with decimals** gives one root where there is one: `0.1x² - 1.54x + 5.929` has the root 7.7, but
  rounding noise made it two complex ones. Numbers now count as they are written (0.1 is exactly 1/10).
- **`matrix.det` with decimals** is exact in the same way, so a singular matrix gives 0 and not a number like 6.9e-18.
- `matrix.identity` and `matrix.zeros` refuse a size that can't fit in memory at once, instead of filling the memory first.
- Charts: values that differ only by rounding noise get normal axis labels, and a very narrow range no longer gives
  "Division by zero". `plot.save` explains a file that can't be written in BranLang's words, not the system's.
- **Python 3.14** is supported and tested. There, `sqrt(-1)` and the like showed Python's own new error text.
- **Windows**: the tests now run there (and on macOS) for every change. Fixed on the way: a slow upload to a shared web
  IDE gets its "took too long" answer, and functions that call themselves through `map` stop at the same depth on both
  engines.
- Error texts: "Expected 1 argument" (not "1 arguments"), and a huge number is shortened (`1e400`, not all its digits).

**Whole numbers from a division work as an array index**: `a[4 / 2]` is `a[2]`. It was an error, because `/` always gives a
decimal. `a[1.5]` is still one, and says to use `round(...)`.

**Curve fitting** in `stats`: `stats.fit_polynomial(x, y, degree)`, and `stats.fit_formula(f, x, y, start)` for the constants
of a formula of your own. Both give the uncertainty of each constant and `r2`. `stats.predict(fit, x)` gives a fitted line
or polynomial at any x.

**Histograms:** `plot.histogram(data)` draws how often values occur, with steps of round numbers or, for a few different
whole numbers such as marks or dice, one bar for each. `plot.histogram(data, 20)` makes 20 bars, and a curve can go on top.

**Stability margins:** `control.stability_margins(sys)` (also `control.margin`) in the `control` extension (now 0.2.0) gives
the gain margin, the phase margin and whether the closed loop is stable.

**AI autocomplete works again with the default settings.** Google switched `gemini-1.5-flash` off in September 2025, so every
completion failed. The default is now `gemini-flash-latest`, Google's name for its newest Flash model. The AI is also told
the rules of BranLang, and an error says what is wrong: the key, the model's name or too many requests.

**Hints for names from Python and MATLAB:** `plot.hist`, `plot.legend`, `plot.xlim`, `plot.subplot`, `math.pow` and others
say what to write here, and a name that lives in another module says so: `math.mean` is `stats.mean`.
The same for functions and methods: `input`, `enumerate`, `isinstance`, `append`, `text.toUpperCase()`, `array.contains(2)`.

**Measurements from a spreadsheet.** The `daq` extension (now 0.2.0) reads CSV files the way spreadsheets and instruments
write them: with commas, semicolons or tabs, `20,5` for 20.5, text in quotes, and files saved by Excel or older Windows
programs. The new `daq.load_table(file)` (also `daq.read_table`) gives one array per column, with text and empty cells
too, `daq.full_rows(table)` leaves out the rows with an empty cell, and `daq.load_csv` no longer insists that the first column is called `t`. The example `spring_from_file.bl` finds the
stiffness of a spring from such a file.

**Stop and the time limit** also work while a value is written as text. `a = [a, a]`, 40 times, has a text of a million
million characters, and the Stop button could not end a program that was showing it. The same goes for one long
calculation: `matrix.times`, `matrix.inverse`, `solve.system`, eigenvalues, Fourier transforms and polynomial fits. In the
playground, what a program printed before it was stopped now stays on the page.

**Web IDE:** a program that prints without end no longer makes the page slower until Stop does nothing. The page keeps
the last 150,000 characters and says how many were printed. On a phone, the columns of `show_table` stay
under each other, and the box for the answers to `ask()` is called Input instead of STDIN. `/run` on your own computer keeps the output of two runs at
once apart and never shows Python's own error text. A wrong `BRANLANG_PORT` or `BRANLANG_HOST` gets a plain message.

**Installing with `branpkg`** never costs the copy that is already there. `install --force` deleted it first, so a full
disk, or installing an extension from its own installed folder, lost it. `remove` on a link only removes the link, and
an `extension.json` that Notepad saved with a byte order mark works.

**REPL:** `exit()` and `quit()` leave it, like `exit`. A forgotten `)` gives its error at once, where every next line
disappeared into the open bracket before. An empty line inside an open `[` or `"` says what is still missing.

**Eigenvalues and eigenvectors**: `matrix.eigenvalues(A)` and `matrix.eigenvectors(A)`, also complex ones.

**Frequencies in a signal:** `stats.spectrum(readings, rate)`, a fast Fourier transform for any number of readings, and
`math.fft` and `math.inverse_fft` for the transform itself.

**Tables of results:** `show_table(["x", "y"], rows)` prints straight columns, and `show_table(names, rows, 2)` gives
decimals 2 places. `round(-0.0004, 2)` is `0.0` now, not `-0.0`.

**Interpolation** in a table of values: `math.interpolate(xs, ys, x)`, and `math.interpolate_grid(...)` for a table with two
inputs.

**Random numbers**, in the `math` module: `math.random()` (from 0 to 1) and `math.random(low, high)`,
`math.random_int(1, 6)` (whole numbers, both ends included), `math.random_normal(mean, spread)` for noise and tolerances,
`math.random_pick(list)`, `math.random_shuffle(list)`, and `math.random_seed(n)` to get the same numbers every time, on
every computer. `import "random"` says where they are.

**More units** for `eng.convert`: area, volume, density, flow, force, torque, rotation (`rpm`), frequency, voltage,
current and resistance, and more pressure, energy and power units (`MPa`, `GPa`, `MJ`, `MW`, `BTU`, ...). `"m²"`, `"kΩ"`,
`"N·m"` and `"lb-ft"` are understood. Where a capital letter changes the meaning, as in `mW` and `MW`, it counts.

**Logarithmic chart axes:** `plot.log_x()` and `plot.log_y()`, for frequency responses, decay and other data that covers a
wide range.

**A cookbook of real engineering programs.** [docs/COOKBOOK.md](docs/COOKBOOK.md) has fifteen worked problems (circuits,
a truss, a column, pipes and pumps, a heating rod, cruise control, finding frequencies, lab data, fitting a parabola),
each with its output, its chart and why it works. Six of them are new in `examples/` and in the web IDE's Examples menu.
Their answers were checked against scientific libraries. Writing them showed two things to fix:

- `solve.area` of a function that uses `solve.slope`, such as the length of a curve, is about 20 times faster. It tried to
  get more digits than the slope has.
- The legend of a chart no longer hides a line that is drawn from a few points. When there is something in every corner,
  it goes to the middle of a side.

**A second round of hard tests**, before the release: thousands of problems compared with scientific libraries, damaged
programs, attacks on the web playground, and 60 programs written as a first-year student would. Fixed:

- **`solve.ode` gave wrong answers without a warning** when something changes fast within one step: `y' = -1000 y` ended at
  2e245 instead of 0. Such a step is now split inside, and when that is not enough there is an error.
  `f` is never asked for a time after the end, so it may be a table that stops there.
- **Very large, very small and nearly equal numbers** in `stats`, `matrix`, `solve`, `math` and `eng`: for example
  `stats.std` of numbers near 1e-200 was 0, and `solve.linear` called a matrix with 1 and 1.0000000000001 singular.
  `solve.root` no longer takes a jump for a root, and `solve.diff` is more exact for large x.
- **`control`**: right digits for very fast and very slow poles together, no jump of 360 degrees in the phase of a Bode plot,
  and a very slow system counts as stable.
- **Python errors that could still be seen**: `"%(x)s" % object`, a name too long for a file, a `__str__` that changes the
  object being shown, a full disk, a closed pipe, a terminal without UTF-8 and a damaged `extension.json`.
- **Differences between the engines**: an error in the question of `ask()`, a file imported inside a function that another
  file's `map` calls, files that import themselves, and the texts of `monitor` errors.
- Errors for code nested too deeply give the line. The web IDE answers a request that is not a JSON object with a clear 400.
- [DEPLOY.md](DEPLOY.md): a public playground needs a proxy in front that reads the request headers first.

Error messages that students met on the way say more:

- Habits from Python and MATLAB: `f"..."`, `{x:.2f}`, `fn f(x, g=9.81)`, `mem a = 1, b = 2`, `for i in 1:5`,
  `for name, value in ...`, `[2 * x for x in a]`, `a[0:3]`, `sum(a)`, `math.ln(x)`, `raise`, `"a" if x > 2 else "b"`,
  `x ? a : b`, `x in list`, `3 + 4j`, `z.real`, `__init__`, `self` in the brackets, `pass` and `assert`.
- `round([1.25, 2], 1)`, `math.sin(list)` and the like show how to do it for every item with `map`.
- `class B extends A:` and `class B < A:` say to write `class B(A):`.
- "Undefined variable" says where the name should have been made.
- An error in a built-in module names the function you typed: `solve.zero()`, not its other name `solve.root()`.
- Reading a member of something that has none says what it is: "..., not of null. An object gives null for a name it
  doesn't have."
- `a * b` and `a - b` with two arrays point to the `matrix` module, and `range(0, 10, 0.5)` to `math.linspace`.
- `import "maths"` asks "Did you mean 'math'?", and `wehn x > 5:` asks "Did you mean 'when' at the start of the line?".
- After a missing `"`, an error about a strange character further down names the line where the text starts.

The cheat sheet and the tutorial now say when to use `stats.spread(data, true)` (divides by n - 1, for lab measurements).

**Classes on the AST interpreter.** `--ast` now runs classes too: constructors, inheritance, `super`, static methods,
private properties and all special methods. Both engines share the code for instances (`branlang/objects.py`), and the
rules checked before a program starts (`return` in `init`, `self` outside a method, ...) moved from the compiler to the
parser. The random programs use classes as well, and no feature is VM-only any more.

Tests: `tests/early_stop.bl`, `tests/syntax_errors.bl`, `tests/not_operator.bl`, `tests/line_layout.bl`,
`tests/class_*.bl`, `tests/parity_fuzz_finds.bl`, `tests/beginner_hints.bl`, `tests/check_parity_fuzz.py`,
`tests/check_readme.py` (runs the programs in the READMEs), `tests/check_command_line.py`, `tests/check_cli.py`,
`tests/check_ide_editor.py`, `tests/exact_decimals.bl`,
`tests/check_language_examples.py` (the cookbook).

## v0.7.0 (2026-12-22), a tutorial, clearer errors, better numbers, and ready for PyPI

**Tutorial and examples.** New: [docs/TUTORIAL.md](docs/TUTORIAL.md), 11 short lessons that take a complete beginner
from "hello" to a small engineering project, with common mistakes, exercises and answers. The tests run every example
in it on both engines, and its output, errors and charts must match. Five new examples, also in the web IDE's Examples
menu: beam bending, the best launch angle with air drag, a unit converter, heat loss through a wall, and tuning a PID
controller for an oven.

**Fixes for extensions and the web IDE.** Programs that import the same extension at the same moment (several runs
in the web IDE's full mode) no longer sometimes fail with "has no build(ctx) function". When an extension's code
raises a Python error while a program runs (a missing package, a `KeyError`, ...), the program gets a BranLang error
with a line number that `try`/`catch` can catch, never a Python traceback, on both engines. The web IDE's editor now
colours BranLang as BranLang instead of Python: `//` comments are comments, and `mem`, `fn`, `when`, `show` and every
other keyword and built-in function have their colours. The word lists come from the lexer and `natives.py`. Pressing
Enter in front of a line no longer moves that line into the block above, a new line after `return` goes one block out,
and Shift+Tab unindents. Running out of memory, or stopping a program with Ctrl+C, gives a BranLang message in the CLI,
not a Python traceback. On a shared server (safe mode) the Examples menu leaves out programs that cannot run there.

**Clearer errors.** Syntax errors say in plain words what was expected and what was found, always with the right line:
`Expected ')', but found the end of the line.` instead of `Expected token RPAREN, but got NEWLINE (at Token(...))`.
Errors from built-ins, operators and files no longer show Python's wording. The command line and the REPL handle
folders, files that are not UTF-8 text and closed pipes (`| head`) without a traceback.

**Engine fixes**, the same on both engines: imported files share the program's input for `ask()`, a syntax error in an
imported file can be caught with `try`/`catch`, and an import no longer resets your own variable named like a built-in
(`max`). Long expressions (a sum of 600 terms, 200 nested brackets) work. `write_file` keeps the old file if the new
value cannot be written. Two programs running at once in the web IDE's full mode no longer disturb each other's `map`
and `reduce`. An extension can call BranLang functions from several threads. In the REPL, `fn f(x): // note` opens a
block.

**Engines: the last two scope differences from v0.6.0 are gone.** `import "file.bl"` inside a function or block
now puts the file's names in that block on the VM too, as on the AST interpreter (the VM put them in the
program's globals). **This can change a program that ran before on the VM:** after `import "file.bl"` inside a `try`,
`when`, loop or function, the file's names are gone when that block ends. Import at the top level if you need them
later. A name declared both with `mem` and with `const` in one block is now constant on the VM
exactly while it is on the AST interpreter, also when a function assigns to it. Two new opcodes, appended after
the others: 63 `IMPORT_SCOPED` and 64 `SET_CONST_FLAG`. Tests: `tests/scope_rules.bl` (with
`tests/modules/scope_limits.bl`).

**Better numbers**, checked against numpy, scipy and closed forms:
- `solve.diff` is right for fast waves (up to about a million radians per second) and for points close to where a
  function ends or blows up (1/x and log near 0). For ordinary, rounded and measured functions it gives what it gave before.
- `solve.integrate` is right for waves and pulses that lined up with its points, and for most narrow peaks:
  `solve.integrate(fn(x) => math.sin(32 * x) ** 2, 0, 2 * math.pi)` gives 3.14159265359 (it gave 0.0). When the area does
  not exist (1/x across 0), or f changes too often to follow (from roughly a thousand waves, or 250 on/off pulses), it
  gives an error. Staircases like `math.floor(x)` are closer than before, but can still be slightly off.
- `solve`, `matrix` and `stats` work with very large, very small and very mixed sizes. The `stats` functions that put
  the data in order refuse nan, which gave an answer that depended on where the nan stood.
- `control`: responses of fast and slow systems, repeated poles, and the rise time of systems that jump at the start.
- `plot`: tick labels that were all the same (times in seconds since 1970, ranges like 1.00001 to 1.00002) are now different.
- `modbus`: a TCP connection recovers after an answer that stops halfway. A device that never stops sending old
  answers no longer keeps a request waiting past its timeout. `daq`: very small signals keep their digits.

**Ready for PyPI: one `branlang` package.** BranLang's Python code is now one package, `branlang/`
(`branlang/vm.py`, `branlang/stdlib/`, ...), instead of 18 top-level modules with generic names (`app`, `common`,
`vm`, `stdlib`, ...) that could clash with other packages. The wheel installs only `branlang` (the bundled
extensions, the IDE page and the examples are data inside it, in `branlang/_data/`). New: `python -m branlang file.bl`,
`branlang.__version__`, and `from branlang import run` for Python code. Nothing changes for programs: the language,
its output and its error messages are the same on both engines. The checkout commands `python branlang.py`,
`python app.py`, `python branpkg.py` and `python run_tests.py` work as before, and so do the installed commands
`branlang`, `branpkg` and `branlang-ide`. Extensions now import `from branlang import stdlib` and
`from branlang.common import to_text`; user extensions written for the old names (`import stdlib`, `from common import ...`)
still load: inside their own code those names give the same modules, and nowhere else in Python do the old names exist. For hosting, the gunicorn target is now `branlang.app:app` (`app:app` still
works from a checkout). A publish workflow (`.github/workflows/publish.yml`) uploads a GitHub Release to PyPI with
Trusted Publishing from a protected `pypi` environment, with no tokens in the repository (a manual run only builds
and checks); [docs/RELEASING.md](docs/RELEASING.md) has the owner's one-time
PyPI setup and the release steps. `tests/check_packaging.py` now also checks the sdist (complete, never `.env`) and
builds the wheel from it. Approved by the project owner (decision log, 2026-12-21).

**Printing:** text inside arrays and objects now prints in double quotes, the way it is written in BranLang:
`show({"x": 1, "name": "Ada"})` prints `{"x": 1, "name": "Ada"}` and `show(["a", "b"])` prints `["a", "b"]`
(before: Python's `{'x': 1, 'name': 'Ada'}`). A quote, backslash or new line inside the text is written
`\"`, `\\` or `\n`. Same on both engines, and the same for `str()`, `join` and `{...}` in strings.
Text on its own prints as before, without quotes. Approved by the project owner (decision log, 2026-12-21).

## v0.6.0 (2026-12-21), PLC and MQTT, VS Code, pip install and a faster VM

**`plc`** (roadmap M5 item 6, PLC links): a Siemens S7 client (S7comm over ISO-on-TCP) written in plain Python.
`plc.connect` (an address, with rack and slot in the options, or `"sim"`), `read` / `write` with Siemens-style addresses
(`DB1.DBD4`, `M0.1`, `IW64`, `Q0.3`) and the types bool, byte, int, word, dint, dword and real, `read_bytes` /
`write_bytes`, named tags (`tag`, `read_tags`, `write_tags`), `step` for the simulator and `close` (alias
`disconnect`). S7 error codes become plain-English errors. Every request has a deadline and the IDE's Stop button
ends a wait, so a device that stops answering cannot hang a program. The simulated S7-1200 runs a tank program.
It uses the network and hardware, so it is off in the web IDE's safe mode.

**`mqtt`** (roadmap M5 item 6, IoT): an MQTT 3.1.1 client written in plain Python (no paho-mqtt).
`mqtt.connect` (a broker address, or `"sim"`), `publish` with QoS 0 or 1 and retained messages, `subscribe` and
`unsubscribe` with `+` and `#` wildcards, `receive` (waits, and the IDE's Stop button ends the wait), `messages`,
`latest` (the last value per topic, for `monitor.watch`) and `matches`. Payloads come back as numbers,
true/false or JSON when they are one. The simulated broker has a tank and pump on it (`plant/tank/level`,
`plant/pump/set`, ...). It uses the network, so it is off in the web IDE's safe mode. Not yet: TLS, QoS 2,
MQTT 5, last will. Plain-English aliases: `send`, `listen`, `disconnect`.

**VS Code support** (`editors/vscode/`): syntax highlighting for `.bl` files, comment and bracket handling,
indentation after `:`, 4-space indents, and 20 snippets. The keyword, built-in and module lists are generated from
the lexer and stdlib (`python tools/gen_vscode_grammar.py`), and `tests/check_vscode.py` checks they are up to date.

**pip install**: `pip install .` (or `pip install ".[ide]"` for the web IDE) installs the commands `branlang`,
`branpkg` and `branlang-ide`. The core still has no dependencies. Extensions, the IDE page and the examples are
installed with it, and `tests/check_packaging.py` builds the wheel and tries it in a fresh virtual environment.

**Faster VM**: the bytecode VM is now 1.5–2.2x faster than the AST interpreter (it was 0.8–1.5x), 25–54% faster
than in v0.5.0. Numbered `for` loops use two new opcodes (61 `FOR_RANGE`, 62 `FOR_STEP`, added at the end; 52
`RANGE_COND` is kept but no longer emitted). Behaviour is unchanged on both engines. Benchmarks are in
`benchmarks/`, timed with `python tools/bench.py`; results in [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

**Examples:** `extensions/plc/examples/`, `extensions/mqtt/examples/tank_over_mqtt.bl`.

**Tests:** `extensions/plc/tests/` and `extensions/mqtt/tests/` (golden tests with the simulators, plus
`check_plc.py` and `check_mqtt.py` against local test servers), `tests/check_vscode.py`,
`tests/check_packaging.py`, `tests/check_bench.py`, and `tests/member_rules.bl` / `member_rules_classes.bl`
(array, object, module and class member rules, which the VM's fast paths must keep).

**Docs:** `docs/TEST_RESULTS.md` holds a fresh-environment run of v0.5.0 on Python 3.11–3.13.

**License:** BranLang is now released under the MIT license (`LICENSE`), also in the package metadata.

**Web IDE fixes (found by a review of v0.5.0):**
- **Plot size (safe mode):** a 9-line program with huge plots made the server hold hundreds of MB per run. Plots
  are now kept until they add up to 2,000,000 characters of drawing (`BRANLANG_PLOT_LIMIT`), then left out with
  one note; error messages are cut at 10,000 characters; and the server never reads more from a worker than a run
  within its limits can produce.
- **Run slots (safe mode):** a visitor who never read the streamed reply kept a run slot for ever, so two of them
  locked everyone out. The slot is now given back when the program ends (at the latest after the time limit plus
  2 s). Replies are sent in 64 KB pieces: a visitor who stops reading is cut off after 15 s
  (`BRANLANG_SEND_TIMEOUT`), and one who reads very slowly after 60 s more than the time limit
  (`BRANLANG_SEND_TIME_LIMIT`); such a cut-off reply now shows as broken. A request must arrive within 20 s
  (`BRANLANG_UPLOAD_TIME_LIMIT`). One visitor (an IPv4 address or IPv6 /64) can have at most 4 runs open at once
  (`BRANLANG_OPEN_PER_VISITOR`) and everyone together 6 (`BRANLANG_MAX_OPEN`), and the per-minute limit is checked
  before the request is read, so slow visitors cannot hold all server threads.
- **Stop (full mode):** Stop now ends any program at its next loop step or function call, on both engines (before,
  only programs that call `monitor.add` or `monitor.watch`), so a stopped program no longer runs on and uses memory.
  `daq.record` in real time now ends its wait on Stop, and at the safe-mode time limit, like `monitor.watch`.
- **Local IDE (full mode):** the IDE now answers only requests for this computer's own address (`Host`) sent by
  its own page (`Origin`). Before, a web page could use DNS rebinding or a cross-site request to run programs that
  read and write your files. Requests from other computers are refused too (they matter only when full mode was
  forced on another address) unless `BRANLANG_ALLOW_REMOTE=1`. `BRANLANG_ALLOWED_HOSTS` allows more names.

**Tests:** `tests/check_server_limits.py` reproduces each of the four and checks the fix.

**Engine fixes (the VM and the AST interpreter now agree; found by the same review):**
- **Built-ins:** `sqrt()`, `pow(2)` and `round()` with a missing argument showed a Python traceback; they now
  give a BranLang error that `try`/`catch` can catch. `max()` and `min()` with no values gave Python's own
  message, which changes between Python versions; they now give fixed text.
- **Objects in loops:** adding keys to an object inside `for key in obj` crashed both engines with a Python
  traceback. The loop now goes through the keys the object had when it started.
- **Recursion depth:** the AST interpreter stopped at about 140 calls deep. Both engines now allow 999 calls
  running inside each other, as the VM did, and give the same catchable error at the next one (code nested many
  blocks deep can stop a little earlier on the AST interpreter). Recursion through `map`, `filter` or `reduce` on
  the VM used to stop at about 250 calls with an error `try`/`catch` couldn't catch. Showing an array nested more
  than 1,000 levels deep is now the same catchable error on every Python version.
- **`break` and `continue` outside a loop:** the AST interpreter crashed with a Python traceback at the top
  level, and in a function it silently left the loop of the code that called the function, where the VM
  refused to run. Both are now an error before the program starts, with the right line number (a word that
  ended a line, like a lone `break`, used to report the next line).
- **`return` outside a function:** the AST interpreter's error had no line number; it now has one, as on the VM.
- **Error text:** reading or setting a member of a number gave different messages on the two engines; showing
  a string method like `"abc".upper` printed a Python object with a memory address (it now shows
  `<builtin fn upper>`); and `"abc"[0]` returned that object (it is now an error).

- **Variable scope (the owner's decision: the VM follows the AST interpreter):** a function looks names up
  when it runs, in the blocks around its definition and then its own file's variables. On the VM, an inner
  function couldn't call one defined after it, or use a variable its block declared on a later line (it
  looked for a global instead), and the functions of an imported `.bl` file used the importing program's
  variables instead of the file's own. `import "math"` inside a function or block is now a constant of that
  block, as on the AST interpreter. A file imported by two files now runs once for each on the VM too, each
  with its own variables (the VM used to share one copy). Still different: `import "file.bl"` inside a
  function or block puts the file's names in the program's globals on the VM, where the AST interpreter keeps
  them in the block; and a name declared both with `mem` and with `const` in one block can be constant on
  one engine and not on the other when a function assigns to it.

**Tests:** `tests/engine_parity.bl`, `tests/scope_rules.bl` (with `tests/modules/scope_counter.bl`),
`tests/break_outside_loop.bl`, `tests/continue_in_function.bl` and `tests/return_outside_function.bl`.

## v0.5.0 (2026-12-12), live charts: the monitor extension

Roadmap M5 item 5. The core language is unchanged.

**`monitor`**: live charts of values that change over time. `monitor.chart(title, options)` makes a chart (up to
8 channels, a unit, a fixed range, high and low alarm limits per channel, a scrolling time window);
`monitor.add(chart, t, value)` adds values and `monitor.watch(chart, source, options)` samples functions of t, in
virtual or real time. `monitor.alarms`, `monitor.latest` and `monitor.data` (a daq-style recording) read it back,
`monitor.text` gives a one-line status with a sparkline (`monitor.sparkline` for any array), and `monitor.show` /
`monitor.save` give the finished chart as an SVG picture drawn by the plot module. It has no capabilities, so it
works in the web playground too. Plain-English aliases: `create`, `push`, `last`, `recording`, `status`.

**Web IDE live run:** the Run button now uses `/run_live`, which streams the program's output and its `monitor`
charts while it runs (in safe mode too, with the same limits, plus a cap on live updates). A new **■ Stop** button
(or Esc) stops the program: in safe mode the worker process is killed at once; in full mode `monitor.add` and
`monitor.watch` end the program with "The program was stopped." `/run` is unchanged.

**Examples:** `examples/live_monitor.bl` (a tank whose pump gets stuck, charted live, in the Examples menu) and
`extensions/monitor/examples/sensor_status.bl`.

**Tests:** `tests/check_live_run.py` (streaming in both modes, Stop, safe-mode limits while streaming, the
endpoint's refusals and run slots) and `extensions/monitor/tests/` (golden tests on both engines, and
`check_monitor.py` for live updates, Stop and real time).

## v0.4.0 (2026-12-08), hardware extensions: daq, serial and modbus

Roadmap M5 items 1–3. The core language is unchanged. Each extension has a simulator, so everything works and is
tested with no hardware attached; real devices need only a port or address (and `pip install pyserial` for
serial lines). All three are turned off in the web IDE's safe mode, as they use files, the network or hardware.

**`daq`** (data acquisition): simulated signals (sine, square, ramp, step, noise, temperature), recording one or
several channels from signals or any BranLang function (so `sensor`, `serial` and `modbus` readings plug in
through a lambda), virtual or real time, summary statistics, smoothing, decimating, resampling, threshold
crossings, CSV save/load and a live logger.

**`serial`**: serial/USB instruments with SCPI-style commands: connect, write, read_line, ask, ask_number,
identify, ports. Simulated multimeter, power supply (with a 10 Ω load and current limit) and echo device, with
SCPI error queues.

**`modbus`**: a Modbus TCP and RTU client written in plain Python (no pymodbus): read and write holding and input
registers, coils and discrete inputs, 32-bit float and signed helpers, 40001-style address conversion, and
Modbus exceptions in plain English. The simulator is a water tank with a pump, valve and level control.

**Example:** `examples/plant_monitor.bl` records a Modbus tank and a serial multimeter together with `daq`.

**Tests:** each extension's Python checks (`extensions/*/tests/check_*.py`) now run in `run_tests.py`, including
`control`'s textbook-value checks, a real Modbus TCP client against a local test server, and RTU CRC vectors.

## v0.3.0 (2026-12-08), extensions, branpkg and control systems

Roadmap M4 is done, and the first BranLang Engineering extension, `control`, is here. The core language is
unchanged; extensions are loaded with the same `import "name"` as the built-in modules.

**Extensions.** An extension is a folder with `extension.json` (name, version, what it may touch, Python packages
it needs, cheat-sheet entries) and `extension.py`. `import "name"` looks in the built-in modules first, then the
bundled `extensions/` folder, then your own `~/.branlang/extensions/`. A missing Python package gives the exact
`pip install` command. See [docs/EXTENSIONS.md](docs/EXTENSIONS.md).

**Safe by default.** Extensions say whether they use files, the network or hardware. In the web IDE's safe mode
those are blocked unless the server owner allows them (`BRANLANG_ALLOW_CAPABILITIES`), and only bundled
extensions load.

**branpkg.** `python branpkg.py install <folder | git URL | file.bl>`, `list`, `info`, `remove`, `new <name>`
(a ready-to-edit extension from the template) and `test`. Installing never runs package code.
`import "utils.bl"` also finds libraries installed with branpkg.

**`control` extension.** Transfer functions, first- and second-order systems, series / parallel / closed-loop
block diagrams, PID controllers, step, impulse and custom-input responses, poles, zeros, stability, steady-state
gain, rise time / overshoot / settling time, and frequency (Bode) response. Checked against textbook values.

**`sensor` extension.** A simulated sensor with repeatable readings: the template for new extensions.

## v0.2.0 (2026-12-06), safe web IDE for hosting

Roadmap M3 is done: the web IDE can be hosted for other people by following [DEPLOY.md](DEPLOY.md). The language
itself is unchanged from v0.1.0.

**Shared-server protection** (safe mode only; `python app.py` on your own computer works as before): a limit on
programs running at once ("busy, try again" after a short wait), per-visitor limits on runs and autocompletes,
a 1 MB request limit, and AI autocomplete off unless `BRANLANG_AUTOCOMPLETE=1` (it spends your Gemini quota).
Behind a reverse proxy, `BRANLANG_PROXY_COUNT` lets visitors be told apart.

**Hosting.** A `Dockerfile` that runs the IDE with gunicorn as a user with no rights and never copies `.env` into
the image, `requirements-deploy.txt`, and a step-by-step [DEPLOY.md](DEPLOY.md).

## v0.1.0 (2026-12-06), first release

The first versioned release of BranLang Core. The language surface is frozen here: later changes to syntax or
keywords need an entry in the roadmap's decision log.

**Language.** `mem`/`const`; `when` / `otherwise when` / `otherwise`; `for ... from ... to ... step`, `for ... in`,
`loop (...)`; `break`/`continue`; functions, closures and lambdas (`fn(x) => x * 2`); classes with inheritance,
`static` methods and operator methods; `try`/`catch`/`throw` (alias `yeet`); string escapes and `{expr}`
interpolation; compound assignment; scientific notation and `_` in numbers; `not` (also `!`), `&&`, `||`, `??`.
Values print as `true`, `false` and `null`.

**Two engines** with identical behaviour: the bytecode VM (default) and the AST interpreter (`--ast`).

**Standard library.** `math` (with complex numbers), `solve`, `stats`, `matrix`, `plot` (SVG charts), `eng`
(constants, circuits, units) and `genz`, with plain-English names for their functions.

**Friendly errors.** Every error has a line number (and file name for imports), with no Python tracebacks. Words
from other languages (`let`, `if`, `else`, `while`, `def`, `print`) get a hint with the BranLang word to use.

**Tools.** REPL (`python branlang.py`), web IDE (`python app.py`) with examples, cheat sheet and chart download,
and a safe mode for running it where others can reach it. Language reference in [docs/LANGUAGE.md](docs/LANGUAGE.md).
Tests run on Python 3.11, 3.12 and 3.13 on every push.
