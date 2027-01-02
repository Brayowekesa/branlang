# Beginner audit

What happens when a first-year engineering student, who has never seen BranLang, follows the README and the tutorial.
Done on 2026-12-22 with v0.8.0, on Linux with Python 3.12. Not tried on Windows or macOS: notes about those come from the
documents and from how Python behaves there.

How it was done:

1. A fresh `git clone`, a new virtual environment, then every command in the README's Quickstart and Install sections
   and in lesson 1 of the tutorial.
2. Every program in `README.md`, `docs/`, the extensions' READMEs and `examples/` was run on both engines, and what it
   printed was compared with what the text says.
3. About 130 programs with typical beginner mistakes were run on both engines: habits from Python, JavaScript and MATLAB,
   typing slips, text copied from a web page, and forgetting a step.

Both engines gave the same output and the same errors in all three parts.

## Sticking points, in the order a beginner meets them

### Getting started

| # | What happened | Now |
|---|---|---|
| 1 | The README's first command after the clone was `pip install -r requirements.txt`. Ubuntu, Debian and Homebrew's Python refuse it (`externally-managed-environment`), although running a program needs no packages at all. | The Quickstart runs a program first, with nothing to install. The web IDE has its own step with a virtual environment. The tutorial says what to do when this error appears. |
| 2 | "Needs Python 3" and "Python 3.x", but it is 3.11 or newer. | Fixed in both places. |
| 3 | `python` isn't found on most Macs; only the tutorial said to use `python3`. | In the README too. |
| 4 | The web IDE prints a red "development server" warning, which looks like something went wrong. | README and tutorial say it is normal. The IDE also prints what to open and how to stop it. |
| 5 | Starting the IDE when port 5000 is taken (a second copy, or AirPlay on a Mac) said to use another port, but not how. | "Port 5000 is already in use ... choose another port by setting BRANLANG_PORT, for example to 5001." |
| 6 | `branlang --help` said `File not found '--help'`. | Shows help. Any other unknown option says so. |
| 7 | A wrong file name, or running from the wrong folder, only said `File not found`. | Suggests `hello.bl` for `hello`, notices a `hello.bl.txt` saved by Notepad, or says which folder is searched. |
| 8 | A program run by a tool that leaves the input open (some editors' Run button) waited for ever before its first line, even if it never asks for input. | Input is read when the program first asks for some. |
| 9 | `help` at the prompt was an undefined variable. | Shows what to type, and the start line mentions it. |

### First errors

The old message is on the left, for the mistake in brackets.

| # | What it said | What it says now (after the same start) |
|---|---|---|
| 10 | `Unexpected character '“'` (text copied from a web page, or `'text'`) | Text goes in straight double quotes, like: "hello" |
| 11 | `Unterminated string starting at line 2:8`, on a line that is right (a `"` is missing on line 1) | A '"' is missing, maybe on line 1 |
| 12 | `Undefined variable 'math'.` (no import), `Undefined variable 'sin'.` | To use the math module, first write: import "math" |
| 13 | `Undefined variable 'Show'.`, `'True'`, `'raduis'` | Did you mean 'show'? Capital letters matter. |
| 14 | `Undefined variable 'Hello'.` (no quotes) | If it is text, put it in double quotes; a class or function must be defined first |
| 15 | `Unsupported operand type(s) for -: 'string' and 'int'` | Can't use '-' between string and int. To turn text into a number, use int(...) or float(...). |
| 16 | `Array index out of bounds: 3` | The array has 3 items: numbers 0 to 2. |
| 17 | `Array index must be an integer.` for `a.push(4)`, `a.append(4)`, `a.length` | To add an item, use: push(array, item) |
| 18 | `'a' is array, not a function` (`a(0)`), `'expression' is int` (`3(x + 1)`) | To read an item, use square brackets; To multiply, use '*' |
| 19 | `Expected ')', but found the name 'x'` (`2x`), `Unexpected character '^'` (`x^2`) | To multiply, use '*'; For powers, use '**' |
| 20 | `Expected the end of the line, but found ','` (`3,5` or `1,000`) | Decimal numbers are written with a point |
| 21 | `Expected a value, but found the end of the line` (`x++`, or `return` alone) | There is no '++' ...; Like: return x |
| 22 | `A value on its own does nothing. To print it, use show(...)` for a function that forgot `return` | also: To give it back from the function, use return |
| 23 | `Expected ':', but found '=>'` (`x => 3`), `found the name 'is'`, `otherwise x > 2:` | use '>='; use '=='; write: otherwise when x < 3: |
| 24 | `Indentation error at line 4` | how many spaces the line has, and how many it should have |
| 25 | `ForEach only works on arrays and objects.` (`for i in 5:`) | To count, use: for i from 1 to 10: |
| 26 | `Expected '=', but found the name 'var'` (`mem my var = 5`), `mem x`, `mem 2x = 5`, `mem step = 5` | what a name may look like, and one that works |
| 27 | `;` at the end of a line, `{ }` blocks, `/* */`, `x => x * 2`, `from math import sin`, `&`, `×`, `≤` | the BranLang way for each |

### Documents

| # | What was wrong | Now |
|---|---|---|
| 28 | Three README examples in "Math and engineering" stopped with `Undefined variable` when copied on their own: the import was in an earlier box. | Every box is a whole program. |
| 29 | The serial README promised a reading of 4.999824; the simulated meter answers 4.996537 there. A monitor example lacked its import. | Fixed. |
| 30 | The README's examples table lacked `live_monitor.bl` and `plant_monitor.bl`; the default Gemini model was wrong. | Fixed. |
| 31 | No test ran the README's programs. | `tests/check_readme.py` runs them on both engines and compares what their comments say. |

### Traps that give no error

These programs run and quietly give a wrong or surprising answer. Changing them would change the language, so they are
only explained in the tutorial and the reference, and listed below as decisions for the project owner. The owner has since
decided on 32 and 35.

| # | Trap |
|---|---|
| 32 | `when 2 < x < 5:` was always true. **Fixed later:** it is an error that says to use `&&`. |
| 33 | `mem total = total + i` inside a loop makes a new variable each time, so the outer `total` stays 0. |
| 34 | `for i from 5 to 1:` and `step 0` do nothing. |
| 35 | `i < len(a) && a[i] > 0` still read `a[i]` when `i` was too large, because `&&` always worked out both sides. **Fixed later:** `&&` and `\|\|` stop early. |

## Not fixed: decisions for the project owner

Each of these changes what a program means, so it needs a decision-log entry (ROADMAP.md).

- **`for i from 5 to 1:`** (34): keep, or give an error for `step 0` only.
- **`x =+ 1`** stores 1, because it reads as `x = (+1)`. Could be an error.
- **`sort(a)` on its own line** does nothing visible, because it returns a sorted copy. Could be an error, like `1 + 2`
  on its own line.
- **`-x ** 2`** is `(-x) ** 2`, so 9 for `x = 3`, where school books, Python and MATLAB give -9. Formulas such as the bell curve
  `math.exp(-(t ** 2))` come out wrong without an error when the brackets are forgotten. Could follow the school rule. (Found
  2027-01-02; the tutorial and the reference warn about it.)
- **Characters of a text**: there is no way to get one. `"abc"[0]`, `for c in "abc":` and `split("")` are all errors.
- **`return` without a value** could mean `return null`.

Two smaller things that were left then are **fixed later**: an error in a built-in function with two names uses the one you typed
(`stats.average(...)` said `stats.mean()`), and `Undefined variable` says to create the name before that line.
