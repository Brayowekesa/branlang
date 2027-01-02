<!-- Every example on this page is run on both engines by tests/check_language_examples.py, and the output box
after it must be exactly what it prints. The charts are checked too. The rules are at the top of that file. -->

# Learn BranLang in 11 short lessons

This tutorial is for you if you have never written a program before. You start by printing one line. By the end
you have written a small engineering project: you take real measurements, fit a model to them, predict something
useful and draw a chart.

Each lesson takes about ten minutes. Type the examples yourself instead of copying them, because that is how
they stick. Then change a number and run them again. You can't break anything.

1. [Your first program](#1-your-first-program)
2. [Numbers and variables](#2-numbers-and-variables)
3. [Text](#3-text)
4. [Making decisions](#4-making-decisions)
5. [Repeating things](#5-repeating-things)
6. [Functions](#6-functions)
7. [Arrays and objects](#7-arrays-and-objects)
8. [When things go wrong](#8-when-things-go-wrong)
9. [Modules: math, stats and solve](#9-modules-math-stats-and-solve)
10. [Drawing charts](#10-drawing-charts)
11. [Project: when is it safe to touch?](#11-project-when-is-it-safe-to-touch)

The [answers to the exercises](#answers) are at the end. Try each exercise before you look.

## 1. Your first program

A program is a list of instructions. The computer follows them from top to bottom.

### Getting ready

BranLang needs Python 3.11 or newer. You can get it at [python.org](https://www.python.org/downloads/).

You also need a **terminal**. That is a window where you type commands and press Enter to run them. On Windows,
open the Start menu and type "Terminal" or "PowerShell". On a Mac, open the "Terminal" app.

Now get BranLang:

1. Open [BranLang on GitHub](https://github.com/Brayowekesa/branlang), press the green **Code** button and choose
   **Download ZIP**. Unpack the file. (If you know git, `git clone` works too.)
2. Find the folder that contains the file `requirements.txt`. It is usually called `branlang-master`. (There is a
   smaller folder called `branlang` inside it. That is not the one.) In this tutorial we call it the
   **BranLang folder**.
3. In the terminal, go to that folder. Type `cd` and a space, then drag the folder onto the terminal window, and
   press Enter.
4. Install what the web editor needs. You do this only once:

```bash
pip install -r requirements.txt
```

If the terminal does not know `pip` or `python`, which is common on a Mac, type `python3 -m pip` instead of `pip`, and
`python3` instead of `python`.

If it says `externally-managed-environment`, which is common on Linux and on a Mac with Homebrew, your computer wants a
separate place for the packages of each project. Make one, switch it on, and install again:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then type the `source` line again each time you open a new terminal, after step 3.

Run all the commands below in the BranLang folder. When you open a new terminal, do step 3 again first.

### Running a program

There are two ways to run a BranLang program. Pick one.

**In the browser.** This is the easiest way. Start the web IDE:

```bash
python app.py
```

The terminal shows a red warning about a "development server". That is normal: it is only for people who put a web site
on the internet. Leave the terminal open, because the IDE stops when you close it. Open http://127.0.0.1:5000 in your browser. The
editor already holds a small sample program. Click in it, select everything (Ctrl+A, or ⌘+A on a Mac) and delete it.
Then type your own program and press **RUN**. The output appears on the same page.

The **Tab** key in this editor adds spaces. Look at the line under the editor: if it says that Tab asks the AI, someone
has set up an AI helper, and Tab lets it finish your code. Then don't press it, because you want to learn it yourself.

**In a terminal.** Write your program in a plain text editor, such as Notepad or VS Code. Save it in the BranLang
folder, in a file whose name ends in `.bl`, such as `hello.bl`. (In Notepad, choose "All files" when you save, or the
file becomes `hello.bl.txt`.) Then run the file:

```bash
python branlang.py hello.bl
```

You can also install BranLang as a command, from the BranLang folder:

```bash
pip install ".[ide]"
```

After that, `branlang-ide` starts the web IDE, and `branlang hello.bl` runs a file in the folder you are in.

### Your first lines

Here is a whole program. In this tutorial, the first box is the program and the box below it is what it prints.

```branlang
show("Hello!")
```
```output
Hello!
```

`show` prints what is between the brackets. Text goes inside double quotes. The quotes tell BranLang where the
text starts and ends, so they are not printed.

You can give `show` several things, with commas between them. It prints them on one line:

```branlang
show("Hello!")
show("Two plus three is", 2 + 3)
```
```output
Hello!
Two plus three is 5
```

`2 + 3` has no quotes, so BranLang works it out. With quotes, `"2 + 3"` would be printed as it is.

A line that starts with `//` is a comment. BranLang skips it. Comments are notes for people:

```branlang
// My first program
show("Hello!")   // a comment can also follow an instruction
```
```output
Hello!
```

### Common mistakes

If BranLang can't follow an instruction, it stops and prints an error. Everyone gets errors, all the time. Read
the line number first, then look at that line.

BranLang reads your whole program before it starts. So one missing bracket, even on the last line, stops all of it,
and nothing is printed except the error.

**Forgetting the quotes.** BranLang then thinks `Hello` is the name of something:

<!-- check: error -->
```branlang
show(Hello)
```
```output
BranLang Error (line 1): Undefined variable 'Hello'. If it is text, put it in double quotes: "Hello". A class or function must be defined first.
```

**Forgetting the last bracket:**

<!-- check: error -->
```branlang
show("Hello!"
show("Goodbye!")
```
```output
BranLang Error (line 1): Expected ')', but found the end of the line.
```

**Using a word from another language.** The error tells you the BranLang word:

<!-- check: error -->
```branlang
print("Hello!")
```
```output
BranLang Error (line 1): Undefined variable 'print'. To print something, use show(...), like: show("hi")
```

### Exercises

1. Write a program that prints your name on one line and your town on the next.
2. Print the number of seconds in a day. Let BranLang do the multiplication.

[Answers](#answers-1)

## 2. Numbers and variables

BranLang is a good calculator:

```branlang
show(7 + 2, 7 - 2, 7 * 2, 7 / 2)
show(2 + 3 * 4, (2 + 3) * 4)
show(5 ** 2)
```
```output
9 5 14 3.5
14 20
25
```

`*` is times, `/` is divide and `**` is "to the power of". As in school, `*` and `/` come before `+` and `-`,
and brackets come first of all.

A **variable** is a name for a value. You create one with `mem`, short for memory:

```branlang
mem length = 5
mem width = 3
mem area = length * width
show("The area is", area, "square metres")
```
```output
The area is 15 square metres
```

Good names make a program easy to read. A name can have letters, digits and `_`, but no spaces, and it can't start
with a digit. `beam_length` is a good name.

BranLang's own words can't be names either. `show` and `mem` are two of them, and so are short words like `to`,
`from`, `in`, `step` and `new`. If a good name gives a strange error, check the list of
[reserved words](LANGUAGE.md#reserved-words).

A variable can change. Use `mem` only the first time:

```branlang
mem water = 100
water = water - 30
show(water)
water += 5
show(water)
```
```output
70
75
```

`water = water - 30` means "work out `water - 30`, then store it in `water`". `water += 5` is a short way to write
`water = water + 5`. There are also `-=`, `*=` and `/=`.

Some values should never change. Use `const` for those:

```branlang
const GRAVITY = 9.81
mem mass = 12
show("Weight:", mass * GRAVITY, "newtons")
```
```output
Weight: 117.72 newtons
```

Calculations with decimals can leave tiny leftovers. `round(x, 2)` keeps two digits after the point:

```branlang
mem third = 10 / 3
show(third)
show(round(third, 2))
show(0.1 + 0.2, round(0.1 + 0.2, 2))
show(round(third))
```
```output
3.3333333333333335
3.33
0.30000000000000004 0.3
3
```

Without the second number, as on the last line, `round` gives a whole number.

Big and small numbers have a short form. `11e9` is 11 followed by nine zeros, and `5e-3` is 0.005.

### Common mistakes

**Forgetting `mem`** the first time you use a name:

<!-- check: error -->
```branlang
speed = 20
```
```output
BranLang Error (line 1): Undefined variable 'speed'. Declare it first with: mem speed = ...
```

**Spelling a name in two ways.** Capital letters count, so `Speed` and `speed` are different names:

<!-- check: error -->
```branlang
mem speed = 20
show(Speed)
```
```output
BranLang Error (line 2): Undefined variable 'Speed'. Did you mean 'speed'? Capital letters matter.
```

**The square of a negative number.** This one gives no error. As in school, -3² is -9: the power comes first, then the
minus. To square the negative number itself, put it in brackets:

```branlang
mem x = 3
show(-x ** 2)
show((-x) ** 2)
```
```output
-9
9
```

### Exercises

1. A room is 4.2 m long, 3.5 m wide and 2.5 m high. Store the three sizes in variables. Print the floor area and
   the volume.
2. A heater has a resistance of 8 ohms and runs on 12 volts. The current is volts / ohms, and the power is
   volts * current. Print both.

[Answers](#answers-2)

## 3. Text

Text is a value too, so it can go in a variable. To put a value inside a text, write its name between `{` and `}`:

```branlang
mem part = "bolt"
mem count = 12
show("I need {count} of this part: {part}")
show("Double that is {count * 2}")
```
```output
I need 12 of this part: bolt
Double that is 24
```

Any calculation can go between the braces. This is the easiest way to print a result with its unit:

```branlang
mem force = 250
mem area = 0.03
show("Pressure: {round(force / area, 1)} Pa")
```
```output
Pressure: 8333.3 Pa
```

`+` joins two texts. Texts also come with tools of their own, which you use with a dot:

```branlang
mem name = "steel" + " " + "plate"
show(name)
show(name.upper())
show(name.replace("steel", "copper"))
show(name.contains("plate"), len(name))
```
```output
steel plate
STEEL PLATE
copper plate
true 11
```

`contains` answers a question, so it gives `true` or `false`. Lesson 4 uses those. `len` gives the length: the number
of letters, counting the space.

A program can ask the person who runs it a question. `ask` gives you their answer as text. `askInt` gives a whole
number, and `askFloat` gives a decimal number. In the terminal, BranLang waits while you type. In the web IDE,
write the answers in the **Input** box before you press RUN, one on each line. With the answers `Ada` and `2.5`:

<!-- check: stdin Ada\n2.5 -->
```branlang
mem name = ask("Your name? ")
mem length = askFloat("Length in metres? ")
show("Thanks, {name}. That is {length * 100} cm.")
```
```output
Thanks, Ada. That is 250.0 cm.
```

`\t` inside a text is a tab. It lines up the columns of a small table, as long as the values are short:

```branlang
show("load\tforce")
show("{5}\t{round(5 * 9.81, 1)}")
show("{120}\t{round(120 * 9.81, 1)}")
```
```output
load	force
5	49.1
120	1177.2
```

### Common mistakes

**Mixing up numbers and text.** `"5"` with quotes is text, not a number. Multiplying it repeats it:

```branlang
mem size = "5"
show(size * 3)
show(float(size) * 3)
```
```output
555
15.0
```

`float("5")` turns the text into a decimal number, and `int("5")` turns it into a whole number. Subtracting from a
text doesn't work at all:

<!-- check: error -->
```branlang
mem size = "5"
show(size - 1)
```
```output
BranLang Error (line 2): Can't use '-' between string and int. To turn text into a number, use int(...) or float(...).
```

### Exercises

1. Store the temperature 25 in a variable `celsius`. Print a sentence that gives it in Fahrenheit too. The formula
   is F = C * 9 / 5 + 32.
2. Store your name in a variable. Print it in capital letters, and print how many letters it has.

[Answers](#answers-3)

## 4. Making decisions

`when` runs some lines only if something is true:

```branlang
mem pressure = 8.5
when pressure > 8:
    show("Warning: the pressure is high.")
    show("Open the valve.")
show("Check finished.")
```
```output
Warning: the pressure is high.
Open the valve.
Check finished.
```

Look at the shape. The `when` line ends with a colon `:`. The lines that belong to it start with spaces. Together
they are a **block**. The first line without the spaces is outside the block, so it always runs.

How you type the spaces depends on where you write your program:

- **In the web IDE, the editor adds them for you.** After a line that ends in `:`, press Enter, and the cursor is
  already two spaces in. Don't add more. The editor keeps this up for the next lines, because it can't know when your
  block ends. So when the block is finished, *you* go back to the left: press **Shift+Tab** once, or Backspace twice,
  and then type the next line. (Later you will put blocks inside blocks. Each Shift+Tab leaves one of them.)
- **In another text editor**, type the spaces yourself with the space bar. BranLang does not accept tabs.

This tutorial uses four spaces and the web IDE uses two. Both work, as long as all the lines of a block match.

So make this a habit: **before you type a line, look where the cursor is.** In the example above, go back to the left
before `show("Check finished.")`. If you forget, that line ends up inside the block. You won't notice at first,
because the output is the same. To check, change the pressure to 5 and run the program again. It must still print
`Check finished.`, and nothing else. If it prints nothing at all, the last line is inside the block. (The web IDE then
says "Your program ran without printing anything.")

`otherwise` says what to do if it was not true. `otherwise when` tests something else. BranLang goes down the
list and runs only the first part that fits. Both words belong at the left edge, exactly under their `when`, so go
back to the left before you type them:

```branlang
mem temperature = 17
when temperature > 25:
    show("Turn on the fan.")
otherwise when temperature < 18:
    show("Turn on the heater.")
otherwise:
    show("Just right.")
```
```output
Turn on the heater.
```

These are the comparisons:

| Write | Means |
| --- | --- |
| `a > b`, `a < b` | more than, less than |
| `a >= b`, `a <= b` | at least, at most |
| `a == b` | equal (two equals signs) |
| `a != b` | not equal |

A comparison gives `true` or `false`. Combine them with `&&` (and), `||` (or) and `not`:

```branlang
mem speed = 60
mem door_open = false
show(speed > 50)
when speed > 50 && speed < 100:
    show("Normal speed.")
when not door_open:
    show("Safe to run.")
```
```output
true
Normal speed.
Safe to run.
```

### Common mistakes

**Forgetting the colon** at the end of the `when` line. In the web IDE you can notice this before you run the program,
because the cursor doesn't move in by itself on the next line:

<!-- check: error -->
```branlang
mem level = 3
when level > 2
    show("High")
```
```output
BranLang Error (line 2): Expected ':', but found the end of the line.
```

**Forgetting the spaces** in front of the lines that belong to the `when`:

<!-- check: error -->
```branlang
mem level = 3
when level > 2:
show("High")
```
```output
BranLang Error (line 3): Expected an indented block after ':', but found 'show'. Start each line of the block with spaces (four is usual).
```

**Writing `=` when you mean `==`.** `level = 5` *stores* 5 in `level`. It doesn't ask a question:

<!-- check: error -->
```branlang
mem level = 3
when level = 5:
    show("The tank is full")
```
```output
BranLang Error (line 2): A single '=' stores a value, so it can't be used as a condition. To compare, use '==', like: when x == 3:
```

To compare, write `when level == 5:`.

**Checking a range the way you write it in maths.** `2 < level < 5` is an error:

<!-- check: error -->
```branlang
mem level = 9
when 2 < level < 5:
    show("Between 2 and 5")
```
```output
BranLang Error (line 2): Comparisons can't be chained. Join two comparisons with '&&' (and), like: a < b && b < c
```

Write two comparisons with `&&` (and) between them: `when level > 2 && level < 5:`.

### Exercises

1. A 12 V battery is full at 12.6 V or more, and fine at 12.0 V or more. Below that it needs charging. Write a
   program that stores a voltage and prints the right message. Try it with 12.7, 12.2 and 11.8.
2. A lift may move when the door is closed and the load is at most 630 kg. Store both facts in variables, and print
   "Going up" or "Not moving".

[Answers](#answers-4)

## 5. Repeating things

Computers don't mind boring work. A `for` loop repeats its lines and counts for you:

```branlang
for i from 1 to 4:
    show("Step {i}")
show("Done")
```
```output
Step 1
Step 2
Step 3
Step 4
Done
```

`i` is a variable that is 1 the first time, then 2, 3 and 4. The last number is included.

A loop has a block too. Go back to the left before `show("Done")`. If `Done` appears four times, that line is inside
the loop.

Add `step` to count in bigger or smaller jumps:

```branlang
for angle from 0 to 90 step 30:
    show("{angle} degrees")
```
```output
0 degrees
30 degrees
60 degrees
90 degrees
```

A loop often collects a result. Create the variable *before* the loop, and change it inside. This one adds up 10 + 20 + 30 + 40 + 50:

```branlang
mem total = 0
for i from 1 to 5:
    total += i * 10
show("Total: {total}")
```
```output
Total: 150
```

Sometimes you don't know how many times to repeat. `loop` goes on for as long as something is true. Here a battery
loses a fifth of its charge every hour, until it is at 20% or less. The brackets are needed:

```branlang
mem charge = 100
mem hours = 0
loop (charge > 20):
    charge = charge * 0.8
    hours += 1
show("After {hours} hours the battery is at {round(charge, 1)}%")
```
```output
After 8 hours the battery is at 16.8%
```

`break` leaves a loop early, and `continue` skips to the next time around. Here there are blocks inside a block:
both `when` lines and `show(n)` start in the same place. Nothing in a block can run after `break` or `continue`, so the
web IDE goes back one step to the left by itself after them. Look at the cursor before you type:

```branlang
for n from 1 to 10:
    when n == 2:
        continue
    when n == 5:
        break
    show(n)
```
```output
1
3
4
```

### Common mistakes

**Creating a variable inside the loop and using it after.** A variable made inside an indented part disappears when
that part ends:

<!-- check: error -->
```branlang
for i from 1 to 3:
    mem square = i * i
show(square)
```
```output
BranLang Error (line 3): Undefined variable 'square'. Create it with mem (or fn) before this line. A name made inside a block ends with that block.
```

Put `mem square = 0` before the loop, and write `square = i * i` inside it.

**Writing `mem` again inside the loop.** `mem` always makes a new variable. So this makes a new `total` each time
around, and the one outside stays 0:

```branlang
mem total = 0
for i from 1 to 3:
    mem total = total + i
show(total)
```
```output
0
```

Write `total = total + i` or `total += i`, without `mem`, to change the variable you already have.

**Counting down without saying so.** `for i from 5 to 1:` does nothing at all, because counting up from 5 never
gets to 1. Write `for i from 5 to 1 step -1:`.

**A loop that never ends.** If nothing inside `loop (charge > 20):` changes `charge`, it runs for ever. Press the
**Stop** button in the web IDE. In a terminal, press Ctrl+C, and BranLang prints `Stopped.`

### Exercises

1. Add up all the whole numbers from 1 to 100.
2. Print a table of Celsius and Fahrenheit for 0, 25, 50, 75 and 100 degrees Celsius.

[Answers](#answers-5)

## 6. Functions

A **function** is a piece of a program with a name. You write it once and use it as often as you like:

```branlang
fn circle_area(radius):
    return 3.14159 * radius ** 2

show(circle_area(1))
show(circle_area(2.5))
```
```output
3.14159
19.6349375
```

`fn` starts the function. `radius` is its input. `return` ends the function and gives back the answer. Nothing
happens until you **call** the function: `circle_area(1)` runs it with `radius` set to 1.

`return` ends its block, just like `break`, so after it the web IDE goes back one step to the left by itself. The
lines that call the function start at the left edge.

A function can have several inputs, and the answer can go in a variable:

```branlang
fn pipe_flow(diameter, speed):
    mem area = 3.14159 * diameter ** 2 / 4
    return area * speed

mem flow = pipe_flow(0.1, 2)
show("{round(flow * 1000, 1)} litres per second")
```
```output
15.7 litres per second
```

`area` was made inside the function, so it exists only there. The rest of the program doesn't see it.

A function can make decisions, and call other functions:

```branlang
fn larger(a, b):
    when a > b:
        return a
    return b

fn largest_of_three(a, b, c):
    return larger(larger(a, b), c)

show(largest_of_three(4, 9, 7))
```
```output
9
```

A short function can be written on one line, with `=>` and no name. You will use this form a lot in lessons 9
and 10, where you hand a formula to another function:

```branlang
mem square = fn(x) => x * x
show(square(7))
```
```output
49
```

### Common mistakes

**Giving the wrong number of inputs:**

<!-- check: error -->
```branlang
fn rectangle(width, height):
    return width * height
show(rectangle(3))
```
```output
BranLang Error (line 3): Expected 2 arguments but got 1.
```

**Forgetting `return`.** The function does its work but gives nothing back. BranLang calls "nothing" `null`:

```branlang
fn rectangle(width, height):
    mem area = width * height
show(rectangle(3, 2))
```
```output
null
```

**Writing the names of the inputs in a call.** The inputs go by their order, not by their names. `height=5` inside a
call stores 5 in a variable called `height`, or is an error if there is none. Write only the values, in the right order:
`rectangle(3, 5)`.

**Calling a function above the place where it is written.** Put your functions at the top of the program.

### Exercises

1. Write a function `cylinder_volume(radius, height)`. Use it for a tank with a radius of 0.5 m and a height of 2 m.
   Print the answer in litres, rounded. One cubic metre is 1000 litres.
2. Write a function `grade(score)` that returns `"pass"` for 50 or more and `"try again"` for less. Call it for 72
   and for 38.

[Answers](#answers-6)

## 7. Arrays and objects

An **array** is a list of values in one variable:

```branlang
mem readings = [20.5, 21, 23.5, 22]
show(readings)
show(readings[0])
show("There are {len(readings)} readings")
```
```output
[20.5, 21, 23.5, 22]
20.5
There are 4 readings
```

`readings[0]` is the *first* value. Counting starts at 0, so the last of four values is `readings[3]`.

You can change a value, and `push` adds one at the end:

```branlang
mem readings = [20.5, 21]
readings[0] = 19
push(readings, 24)
show(readings)
show(max(readings), min(readings), sort([3, 1, 2]))
```
```output
[19, 21, 24]
24 19 [1, 2, 3]
```

**One array with two names.** `mem b = a` doesn't copy the array: both names mean the same one, so a change to `b` is a
change to `a`. For a copy, add an empty array:

```branlang
mem a = [1, 2]
mem same = a
mem copy = a + []
push(same, 3)
show(a, copy)
```
```output
[1, 2, 3] [1, 2]
```

A `for` loop with `in` goes through an array, one value at a time:

```branlang
mem loads = [120, 80, 200]
mem total = 0
for load in loads:
    total += load
show("Total load: {total} kg")
```
```output
Total load: 400 kg
```

`map` makes a new array by doing the same thing to every value. `filter` keeps the values that pass a test. This
is where the one-line functions from lesson 6 are handy:

```branlang
mem metres = [1, 2.5, 4]
show(map(metres, fn(m) => m * 100))
show(filter(metres, fn(m) => m > 2))
```
```output
[100, 250.0, 400]
[2.5, 4]
```

An **object** keeps several facts about one thing. Each fact has a name:

```branlang
mem pump = {"name": "P1", "power": 750, "running": true}
show(pump.name)
pump.power = 800
pump.room = "cellar"
show(pump)
```
```output
P1
{"name": "P1", "power": 800, "running": true, "room": "cellar"}
```

A `for` loop goes through the names in an object. `forces[name]`, with square brackets, gives the value that belongs to
the name:

```branlang
mem forces = {"F1": 120, "F2": 80}
for name in forces:
    show("{name}: {forces[name]} N")
```
```output
F1: 120 N
F2: 80 N
```

**A table of results.** Collect the rows in an array, and `show_table` prints them in straight columns, here with 1 decimal:

```branlang
mem rows = []
for t from 0 to 3:
    push(rows, [t, 15 * t - 4.905 * t ** 2, 15 - 9.81 * t])
show_table(["time (s)", "height (m)", "speed (m/s)"], rows, 1)
```
```output
time (s)  height (m)  speed (m/s)
--------  ----------  -----------
       0         0.0         15.0
       1        10.1          5.2
       2        10.4         -4.6
       3         0.9        -14.4
```

You can put objects in an array. That gives you a small table:

```branlang
mem parts = []
push(parts, {"name": "bolt", "mass": 0.02, "count": 40})
push(parts, {"name": "plate", "mass": 1.5, "count": 2})
for part in parts:
    show("{part.name}: {part.mass * part.count} kg")
```
```output
bolt: 0.8 kg
plate: 3.0 kg
```

### Common mistakes

**Going past the end.** Three values have the positions 0, 1 and 2:

<!-- check: error -->
```branlang
mem sizes = [10, 20, 30]
show(sizes[3])
```
```output
BranLang Error (line 2): Array index out of bounds: 3. The array has 3 items: numbers 0 to 2.
```

**Calculating with a whole array.** `2 * a` repeats the array, and `a + b` puts one array behind the other. You get no
error. To multiply every value, use `map`. To add two arrays value by value, use the `matrix` module:

```branlang
import "matrix"
mem force = [3, 0, 4]
show("Wrong: {2 * force}")
show("Right: {map(force, fn(f) => 2 * f)}")
show("Sum:   {matrix.add(force, [1, 1, 1])}")
```
```output
Wrong: [3, 0, 4, 3, 0, 4]
Right: [6, 0, 8]
Sum:   [4, 1, 5]
```

**Misspelling a name in an object.** This gives `null` instead of an error, so check the spelling when you see
`null`:

```branlang
mem pump = {"power": 750}
show(pump.pwoer)
```
```output
null
```

**Forgetting a comma in a long array.** An array can go over several lines, but every value except the last still needs
its comma. Here the comma after `18` is missing:

<!-- check: error -->
```branlang
mem temperatures = [
    18
    21,
    25
]
```
```output
BranLang Error (line 3): Expected ',' or ']' in the array that starts on line 1, but found the number 21.
```

### Exercises

1. Store the temperatures 18, 21, 25, 19 and 22 in an array. With a loop, count how many are above 20.
2. Make an array of three objects, each with the `name` and `price` of something you would buy. Print the total
   price.

[Answers](#answers-7)

## 8. When things go wrong

An error message has three parts: the words `BranLang Error`, the line number, and what went wrong.

<!-- check: error -->
```branlang
mem distance = 100
mem time = 0
show("Speed:")
show(distance / time)
```
```output
Speed:
BranLang Error (line 4): Division by zero.
```

The program ran until line 4, and then it stopped. To find a mistake, look at the line in the message, then at the
lines before it. Here line 4 is fine, but line 2 is suspicious. If you are not sure what a variable holds, print
it with `show`.

Sometimes you *expect* that something can go wrong, and you don't want the program to stop. Put the risky lines
under `try`, and what to do about it under `catch`:

```branlang
mem distance = 100
mem time = 0
try:
    show(distance / time)
catch problem:
    show("No speed: {problem}")
show("The program goes on.")
```
```output
No speed: Division by zero.
The program goes on.
```

`problem` is a variable that holds the error message. You can choose its name.

This is useful for data from the outside world, because it is often messy:

```branlang
mem raw = ["12.5", "13.1", "broken", "12.9"]
mem good = []
for text in raw:
    try:
        push(good, float(text))
    catch problem:
        show("Skipped: {problem}")
show(good)
```
```output
Skipped: Cannot convert string 'broken' to float.
[12.5, 13.1, 12.9]
```

You can also make your own errors, with `throw`. Do this when a function gets an input that makes no sense. A clear
error is better than a wrong answer:

```branlang
fn beam_weight(length):
    when length <= 0:
        throw "The length must be more than 0, not {length}"
    return length * 25

show(beam_weight(4))
try:
    show(beam_weight(-2))
catch problem:
    show("Error: {problem}")
```
```output
100
Error: The length must be more than 0, not -2
```

### Common mistakes

**Hiding every error.** Don't put your whole program under `try`. If you catch an error and print nothing, you will
never find out what went wrong. Catch only what you expect, and always show the message.

### Exercises

1. Write a function `safe_divide(a, b)` that returns `a / b`, or `null` if the division fails. Try it with 10 and 4,
   and with 10 and 0.
2. `sqrt(x)` gives the square root of x: `sqrt(9)` is 3.0. Write a function `square_side(area)` that returns the side
   of a square with that area. A negative area makes no sense, so throw your own error for it. Call the function with
   49 and with -4, and catch the error.

[Answers](#answers-8)

## 9. Modules: math, stats and solve

A **module** is a box of extra functions. `import` opens the box, and then you use what is inside with a dot. Put
your imports at the top of the program.

**`math`** has the functions on a scientific calculator:

```branlang
import "math"
show(math.pi)
show(math.sqrt(2))
show(math.sin(math.radians(30)))
show(math.log10(1000), math.round_up(2.1))
```
```output
3.141592653589793
1.4142135623730951
0.5
3.0 3
```

`math.interpolate(xs, ys, x)` reads a value between two lines of a table, such as a steam table.

It also has **random numbers**: `math.random_int(1, 6)` rolls a die, `math.random()` gives a number from 0 to 1, and
`math.random(18, 25)` one from 18 to 25:

```branlang
import "math"
math.random_seed(1)
show(math.random_int(1, 6), math.random_int(1, 6), math.random_int(1, 6))
show(round(math.random(), 3), round(math.random(18, 25), 1))
```
```output
2 5 1
0.255 21.5
```

`math.random_seed(1)` makes the program get the same numbers every time, which helps when you look for a mistake or hand
in a report. Leave that line out, and every run gives new numbers.

**`stats`** describes data:

```branlang
import "stats"
mem lengths = [10.1, 9.8, 10.0, 10.3, 9.8]
show("Average: {round(stats.average(lengths), 2)}")
show("Middle:  {stats.middle(lengths)}")
show("Spread:  {round(stats.spread(lengths), 3)}")
```
```output
Average: 10.0
Middle:  10.0
Spread:  0.19
```

A small spread means that the values are close together. For a few measurements in a lab, teachers usually want the
version that divides by n - 1 (on a calculator: s or σn-1): write `stats.spread(lengths, true)`.

`stats.best_fit` finds the straight line that comes closest to your points. It returns an object with the `slope`
and the `intercept` (where the line starts, at x = 0):

```branlang
import "stats"
mem force = [0, 10, 20, 30]
mem stretch = [0.1, 4.9, 10.2, 14.8]
mem line = stats.best_fit(force, stretch)
show("stretch = {round(line.slope, 3)} * force + {round(line.intercept, 3)}")
show("At 25 N: {round(line.slope * 25 + line.intercept, 1)} mm")
```
```output
stretch = 0.494 * force + 0.09
At 25 N: 12.4 mm
```

If your points lie on a curve, `stats.fit_polynomial(x, y, 2)` finds the best parabola, and `stats.fit_formula` fits a
formula of your own. The [README](../README.md#math-and-engineering) has an example of both.

**`solve`** solves equations. `solve.zero` finds where a function is 0. For example, a ball is thrown up at 15 m/s.
Its height after t seconds is `15 * t - 4.905 * t ** 2`. When does it land?

```branlang
import "solve"
mem height = fn(t) => 15 * t - 4.905 * t ** 2
mem landing = solve.zero(height, 1, 10)
show("It lands after {round(landing, 2)} seconds")
```
```output
It lands after 3.06 seconds
```

The 1 and the 10 say where to look: between 1 and 10 seconds. The height is above 0 at one end and below 0 at the
other, so it must be 0 somewhere between them.

`solve.system` finds the unknowns in several equations. Take 2x + y = 5 and x - y = 1. The first input holds the
numbers in front of x and y, with one small array for each equation: `[2, 1]` for 2x + 1y, and `[1, -1]` for 1x - 1y.
An array of arrays like this is a table with rows. The second input holds the right-hand sides, 5 and 1.

`solve.area` finds the area under a curve, here under x² from 0 to 3:

```branlang
import "solve"
show(solve.system([[2, 1], [1, -1]], [5, 1]))
show(solve.area(fn(x) => x ** 2, 0, 3))
```
```output
[2.0, 1.0]
9.0
```

So x = 2 and y = 1, and the area is 9.

There are more modules. `eng` converts units, `matrix` does matrices, and `plot` draws charts, which is the next
lesson. To see every function, open the **Cheat sheet** in the web IDE, or the
[language reference](LANGUAGE.md#built-in-functions-and-modules).

### Common mistakes

**Forgetting the import:**

<!-- check: error -->
```branlang
show(math.sqrt(2))
```
```output
BranLang Error (line 1): Undefined variable 'math'. To use the math module, first write: import "math"
```

**Misspelling a function.** BranLang often guesses what you meant:

<!-- check: error -->
```branlang
import "stats"
show(stats.averge([1, 2, 3]))
```
```output
BranLang Error (line 2): Module 'stats' has no member 'averge'. Did you mean 'average'?
```

**Using degrees for sine and cosine.** They work in radians. You get no error, only a wrong answer, so convert with
`math.radians`:

```branlang
import "math"
show("Wrong: {round(math.sin(90), 3)}")
show("Right: {round(math.sin(math.radians(90)), 3)}")
```
```output
Wrong: 0.894
Right: 1.0
```

### Exercises

1. A 5 m ladder leans against a wall at an angle of 75 degrees to the ground. How high does it reach? The height is
   the length times the sine of the angle.
2. A cube-shaped tank must hold 20 cubic metres. Use `solve.zero` to find the length of its side. In other words,
   where is x³ - 20 equal to 0?

[Answers](#answers-9)

## 10. Drawing charts

The `plot` module draws charts. `plot.line` takes the x values and the y values. `plot.show()` finishes the chart:

<!-- check: chart images/tutorial-line.svg -->
```branlang
import "plot"
mem hours = [0, 1, 2, 3, 4, 5]
mem level = [2.0, 2.6, 3.1, 3.3, 3.0, 2.4]
plot.line(hours, level)
plot.name("Water level in the tank")
plot.xlabel("time (hours)")
plot.ylabel("level (m)")
plot.show()
```
```output
Plot saved to /home/you/branlang/plot1.svg
```

![A line chart: the water level rises from 2 m to 3.3 m in three hours, then falls](images/tutorial-line.svg)

In a terminal, BranLang saves the chart as a file and prints where it is, in your own folder. Open the file in your
web browser. A second chart in the same program becomes `plot2.svg`. The next time you run a program, it starts at
`plot1.svg` again and replaces the old file. To keep a chart, give it a name of its own: write
`plot.save("tank.svg")` instead of `plot.show()`.

In the web IDE, the chart appears under the output. Instead of the line above, you see "Your program ran and drew the
charts below."

Give every chart a name, and give both axes a label with the unit. Without them, nobody knows what the chart says.

`plot.graph` draws a formula. Give it a function, and the x values where it starts and ends. `plot.points` draws
dots, which are best for measurements. Everything you draw before `plot.show()` lands on the same chart, so you can
compare. The text at the end of each line becomes the legend:

<!-- check: chart images/tutorial-compare.svg -->
```branlang
import "plot"
plot.points([0, 1, 2, 3], [0.2, 4.8, 19.9, 43.8], "measured")
plot.graph(fn(t) => 4.905 * t ** 2, 0, 3, "formula")
plot.name("A falling stone")
plot.xlabel("time (s)")
plot.ylabel("distance fallen (m)")
plot.show()
```
```output
Plot saved to /home/you/branlang/plot1.svg
```

![Four measured points lie almost exactly on the curve of the formula](images/tutorial-compare.svg)

`plot.bars` compares things that have names. This line draws a bar for each room:
`plot.bars(["Kitchen", "Hall", "Office"], [320, 90, 210])`.

`plot.histogram` shows how often values occur, for example when you measure the same thing many times. This line gives one
bar for each mark from 1 to 5: `plot.histogram([3, 4, 4, 5, 2, 4, 3, 5, 4, 1])`. For numbers with decimals, each bar
counts the values in one step, such as 5.8 to 5.85. `plot.histogram(data, 20)` makes 20 bars.

Are your measurements in a spreadsheet? The cookbook shows how to
[read them from a file](COOKBOOK.md#16-measurements-from-a-spreadsheet).

When the numbers cover a wide range, such as 10 to 100000, `plot.log_x()` or `plot.log_y()` gives every factor of 10 the
same space on that axis. The [low-pass filter in the cookbook](COOKBOOK.md#3-a-low-pass-filter) uses it.

### Common mistakes

**Different numbers of x and y values.** Every point needs both:

<!-- check: error -->
```branlang
import "plot"
plot.line([1, 2, 3], [5, 6])
```
```output
BranLang Error (line 2): plot.line(): x has 3 values but y has 2; they must be the same length.
```

**Forgetting `plot.show()`.** The program runs without an error, but there is no chart.

### Exercises

1. A ball is thrown up at 15 m/s. Draw its height, `15 * t - 4.905 * t ** 2`, from t = 0 to t = 3. Add a name and
   labels.
2. Draw a bar chart of the hours you slept on the last three nights.

[Answers](#answers-10)

## 11. Project: when is it safe to touch?

A steel part comes out of an oven. It is too hot to touch, and the workshop is at 20 °C. Someone measured its
temperature every five minutes for half an hour, but one reading failed. The question is: **when is the part at
40 °C, so that you can pick it up?**

You will use something from every lesson. Work in small steps, and run each step before you start the next one.
Real programs are written that way too.

### Step 1: clean the data

The readings are text, because they came from a logger, and one of them is not a number. Lesson 8 showed what to
do:

```branlang
mem raw = ["180", "141", "112", "sensor error", "73", "60", "51"]

mem times = []
mem temps = []
for i in range(len(raw)):
    try:
        push(temps, float(raw[i]))
        push(times, i * 5)
    catch problem:
        show("Skipped the reading at {i * 5} minutes: {problem}")
show(times)
show(temps)
```
```output
Skipped the reading at 15 minutes: Cannot convert string 'sensor error' to float.
[0, 5, 10, 20, 25, 30]
[180.0, 141.0, 112.0, 73.0, 60.0, 51.0]
```

`range(7)` gives the positions 0 to 6, so `i * 5` is the time in minutes. If `float` fails, the lines after it are
skipped, so `times` and `temps` stay the same length.

### Step 2: find the pattern

A hot thing cools quickly at first, and then more and more slowly. This is Newton's law of cooling:

temperature = room + (start - room) * e^(-k * time)

The number k says how fast this part cools. We need to find it. Here is the trick: take the logarithm of
(temperature - room). If the law is right, the results lie on a straight line, and the slope of that line is -k.
Lesson 9 showed how to find the best straight line:

```branlang
import "math"
import "stats"

mem room = 20
mem times = [0, 5, 10, 20, 25, 30]
mem temps = [180, 141, 112, 73, 60, 51]

mem logs = map(temps, fn(T) => math.log(T - room))
mem line = stats.best_fit(times, logs)
mem k = -line.slope
mem start = room + math.exp(line.intercept)
show("k = {round(k, 4)} per minute")
show("start = {round(start, 1)} C")
show("fit = {round(line.r2, 4)} (1 is perfect)")
```
```output
k = 0.0549 per minute
start = 179.4 C
fit = 0.9999 (1 is perfect)
```

`math.exp` undoes the logarithm. The line gives a start of almost 180 °C, which is what was measured, and the fit is
very close to 1. The law works for this part.

### Step 3: answer the question

Now write the law as a function. The part is ready where `model(t) - 40` is 0, so `solve.zero` can find the time:

```branlang
import "math"
import "solve"

mem room = 20
mem start = 179.4
mem k = 0.0549

fn model(t):
    return room + (start - room) * math.exp(-k * t)

show("After 15 minutes: {round(model(15), 1)} C")
mem ready = solve.zero(fn(t) => model(t) - 40, 0, 200)
show("Safe after {round(ready, 1)} minutes")
```
```output
After 15 minutes: 90.0 C
Safe after 37.8 minutes
```

The first line of the output fills in the reading that failed.

Always check an answer in another way. With pen and paper, the law gives time = ln((start - room) / (40 - room)) / k
= ln(159.4 / 20) / 0.0549 = 37.8 minutes. That is the same.

### The whole program

Put the steps together, and end with a chart. The first lines hold everything you might want to change:

<!-- check: chart images/tutorial-project.svg -->
```branlang
// When is a hot steel part safe to touch?
import "math"
import "stats"
import "solve"
import "plot"

mem room = 20          // workshop temperature (C)
mem safe = 40          // safe to touch (C)
mem minutes = 5        // time between two readings
mem raw = ["180", "141", "112", "sensor error", "73", "60", "51"]

// Turn the readings into numbers, and skip the broken ones
fn clean(raw):
    mem data = {"times": [], "temps": []}
    for i in range(len(raw)):
        try:
            push(data.temps, float(raw[i]))
            push(data.times, i * minutes)
        catch problem:
            show("Skipped the reading at {i * minutes} minutes: {problem}")
    return data

// Fit Newton's law of cooling, and return it as a function of time
fn fit_cooling(data):
    when len(data.temps) < 2:
        throw "At least 2 good readings are needed"
    mem logs = map(data.temps, fn(T) => math.log(T - room))
    mem line = stats.best_fit(data.times, logs)
    show("Cooling rate k = {round(-line.slope, 4)} per minute, fit {round(line.r2, 4)}")
    return fn(t) => room + math.exp(line.intercept + line.slope * t)

mem data = clean(raw)
mem model = fit_cooling(data)
mem ready = solve.zero(fn(t) => model(t) - safe, 0, 200)
show("Safe to touch after {round(ready, 1)} minutes")

for t from 0 to 60 step 15:
    mem note = "hot"
    when model(t) <= safe:
        note = "safe"
    show("  {t} min: {round(model(t), 1)} C, {note}")

plot.points(data.times, data.temps, "measured")
plot.graph(model, 0, 60, "model")
plot.graph(fn(t) => safe, 0, 60, "safe to touch")
plot.name("Cooling of a steel part")
plot.xlabel("time (minutes)")
plot.ylabel("temperature (C)")
plot.show()
```
```output
Skipped the reading at 15 minutes: Cannot convert string 'sensor error' to float.
Cooling rate k = 0.0549 per minute, fit 0.9999
Safe to touch after 37.8 minutes
  0 min: 179.4 C, hot
  15 min: 89.9 C, hot
  30 min: 50.7 C, hot
  45 min: 33.5 C, safe
  60 min: 25.9 C, safe
Plot saved to /home/you/branlang/plot1.svg
```

![The measured points lie on the cooling curve, which crosses the 40 degree line after about 38 minutes](images/tutorial-project.svg)

At 15 minutes this says 89.9 °C, and step 3 said 90.0 °C. That is because step 3 used rounded numbers for `start` and
`k`, and the whole program uses all the digits. A difference of 0.1 °C doesn't matter here.

The answer is about 38 minutes. You measured, cleaned, modelled, predicted and checked. That is engineering, and
you programmed it yourself.

### Exercises

1. On a hot day the workshop is at 30 °C. Take the same part, with a start of 179.4 °C and k = 0.0549. How long does
   it take to reach 40 °C now? Guess first: longer or shorter?
2. Make the project your own. Pour a hot drink, and measure its temperature every few minutes. Put your numbers in
   `raw`, the temperature of your room in `room`, the time between two readings in `minutes`, and 55 in `safe`. When
   is it at 55 °C, good to drink? (There is no answer for this one at the end. It is yours.)

[Answers](#answers-11)

## Where to go next

- The [cookbook](COOKBOOK.md) has sixteen complete programs for real engineering problems, each with its output and a
  short explanation. Find one close to your own problem and change the numbers.
- The web IDE has an **Examples** menu with bigger programs: a bending beam, a baseball with air drag, an electric
  circuit, heat loss through a wall and more. The same files are in the [examples](../examples) folder.
- The [language reference](LANGUAGE.md) explains every part of the language. Classes, which this tutorial left out,
  are there too.
- BranLang also has optional Gen Z names. `vibe(...)` does the same as `show(...)`, and `yeet` does the same as
  `throw`. You never need them, but they are fun. See [Gen Z mode](LANGUAGE.md#gen-z-mode).

## Answers

There is more than one right answer. If yours prints the same result, it is good.

### Answers 1

```branlang
show("Ada Lovelace")
show("London")
```
```output
Ada Lovelace
London
```

```branlang
show("Seconds in a day:", 24 * 60 * 60)
```
```output
Seconds in a day: 86400
```

### Answers 2

```branlang
mem length = 4.2
mem width = 3.5
mem height = 2.5
mem area = length * width
show("Floor area:", round(area, 2), "square metres")
show("Volume:", round(area * height, 2), "cubic metres")
```
```output
Floor area: 14.7 square metres
Volume: 36.75 cubic metres
```

```branlang
mem volts = 12
mem ohms = 8
mem current = volts / ohms
show("Current:", current, "amps")
show("Power:", volts * current, "watts")
```
```output
Current: 1.5 amps
Power: 18.0 watts
```

### Answers 3

```branlang
mem celsius = 25
show("{celsius} C is {celsius * 9 / 5 + 32} F")
```
```output
25 C is 77.0 F
```

```branlang
mem name = "Ada"
show(name.upper())
show("It has {len(name)} letters")
```
```output
ADA
It has 3 letters
```

### Answers 4

```branlang
mem voltage = 12.2
when voltage >= 12.6:
    show("The battery is full.")
otherwise when voltage >= 12.0:
    show("The battery is fine.")
otherwise:
    show("Charge the battery.")
```
```output
The battery is fine.
```

```branlang
mem door_closed = true
mem load = 700
when door_closed && load <= 630:
    show("Going up")
otherwise:
    show("Not moving")
```
```output
Not moving
```

### Answers 5

```branlang
mem total = 0
for n from 1 to 100:
    total += n
show(total)
```
```output
5050
```

```branlang
for celsius from 0 to 100 step 25:
    show("{celsius} C = {celsius * 9 / 5 + 32} F")
```
```output
0 C = 32.0 F
25 C = 77.0 F
50 C = 122.0 F
75 C = 167.0 F
100 C = 212.0 F
```

### Answers 6

```branlang
fn cylinder_volume(radius, height):
    return 3.14159 * radius ** 2 * height

mem litres = cylinder_volume(0.5, 2) * 1000
show("The tank holds {round(litres, 1)} litres")
```
```output
The tank holds 1570.8 litres
```

```branlang
fn grade(score):
    when score >= 50:
        return "pass"
    return "try again"

show(grade(72))
show(grade(38))
```
```output
pass
try again
```

### Answers 7

```branlang
mem temperatures = [18, 21, 25, 19, 22]
mem warm = 0
for t in temperatures:
    when t > 20:
        warm += 1
show("{warm} temperatures are above 20")
```
```output
3 temperatures are above 20
```

```branlang
mem basket = []
push(basket, {"name": "bread", "price": 2.5})
push(basket, {"name": "cheese", "price": 4})
push(basket, {"name": "apples", "price": 3.2})
mem total = 0
for item in basket:
    total += item.price
show("Total: {round(total, 2)}")
```
```output
Total: 9.7
```

### Answers 8

```branlang
fn safe_divide(a, b):
    try:
        return a / b
    catch problem:
        return null

show(safe_divide(10, 4))
show(safe_divide(10, 0))
```
```output
2.5
null
```

```branlang
fn square_side(area):
    when area < 0:
        throw "An area can't be negative: {area}"
    return sqrt(area)

for area in [49, -4]:
    try:
        show(square_side(area))
    catch problem:
        show(problem)
```
```output
7.0
An area can't be negative: -4
```

### Answers 9

```branlang
import "math"
mem height = 5 * math.sin(math.radians(75))
show("The ladder reaches {round(height, 2)} m")
```
```output
The ladder reaches 4.83 m
```

```branlang
import "solve"
mem side = solve.zero(fn(x) => x ** 3 - 20, 0, 10)
show("Each side is {round(side, 3)} m")
```
```output
Each side is 2.714 m
```

### Answers 10

```branlang
import "plot"
plot.graph(fn(t) => 15 * t - 4.905 * t ** 2, 0, 3)
plot.name("A ball thrown up at 15 m/s")
plot.xlabel("time (s)")
plot.ylabel("height (m)")
plot.show()
```
```output
Plot saved to /home/you/branlang/plot1.svg
```

```branlang
import "plot"
plot.bars(["Monday", "Tuesday", "Wednesday"], [7.5, 6, 8])
plot.name("Hours of sleep")
plot.ylabel("hours")
plot.show()
```
```output
Plot saved to /home/you/branlang/plot1.svg
```

### Answers 11

Longer. The part gets closer and closer to 30 °C but never colder, so the last degrees above it take a long time.
In step 3, change `room` to 30:

```branlang
import "math"
import "solve"

mem room = 30
mem start = 179.4
mem k = 0.0549

fn model(t):
    return room + (start - room) * math.exp(-k * t)

mem ready = solve.zero(fn(t) => model(t) - 40, 0, 200)
show("Safe after {round(ready, 1)} minutes")
```
```output
Safe after 49.3 minutes
```
