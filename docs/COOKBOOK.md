<!-- Every program on this page is run on both engines by tests/check_language_examples.py, and the output box
after it must be exactly what it prints. The charts are checked too, and so are the copies in examples/.
The rules are at the top of that file. -->

# BranLang cookbook

Sixteen complete programs for first- and second-year engineering and math. Find one that is close to your problem,
copy it, and change the numbers at the top. Every program runs as it is, and the box below it shows what it prints.

New to BranLang? Start with the [tutorial](TUTORIAL.md). The programs marked *in the web IDE* are also in its
**Examples** menu, and in the [examples](../examples) folder.

| | |
| --- | --- |
| **Circuits** | [Node voltages](#1-node-voltages), [Switching on an RLC circuit](#2-switching-on-an-rlc-circuit), [A low-pass filter](#3-a-low-pass-filter) |
| **Mechanics and structures** | [Forces in a truss](#4-forces-in-a-truss), [Natural frequencies](#5-natural-frequencies), [Choosing a column](#6-choosing-a-column) |
| **Heat and fluids** | [Pressure drop in a pipe](#7-pressure-drop-in-a-pipe), [A rod heating up](#8-a-rod-heating-up), [Pump and pipe together](#9-pump-and-pipe-together) |
| **Control and signals** | [Cruise control](#10-cruise-control), [Finding the frequencies in a signal](#11-finding-the-frequencies-in-a-signal) |
| **Statistics and lab data** | [A result with its uncertainty](#12-a-result-with-its-uncertainty), [Tolerances by random trials](#13-tolerances-by-random-trials), [Measurements from a spreadsheet](#16-measurements-from-a-spreadsheet) |
| **Calculus and matrices** | [Two equations that are not linear](#14-two-equations-that-are-not-linear), [Fitting a parabola](#15-fitting-a-parabola) |

## 1. Node voltages

**Problem:** two batteries feed a network of six resistors. What is the voltage at each of the three nodes?

```branlang
// Node voltages: 12 V - R1 - A - R3 - B - R5 - C - R6 - 9 V, with R2 from A and R4 from B to ground
import "solve"

mem V1 = 12     // volts
mem V2 = 9
mem R1 = 100    // ohms
mem R2 = 220
mem R3 = 330
mem R4 = 470
mem R5 = 150
mem R6 = 100

// One row per node: the currents that leave the node add up to 0
mem G = [
    [1/R1 + 1/R2 + 1/R3, -1/R3, 0],
    [-1/R3, 1/R3 + 1/R4 + 1/R5, -1/R5],
    [0, -1/R5, 1/R5 + 1/R6],
]
mem sources = [V1/R1, 0, V2/R6]
mem v = solve.system(G, sources)

show("A: {round(v[0], 3)} V")
show("B: {round(v[1], 3)} V")
show("C: {round(v[2], 3)} V")
show("The 12 V battery gives {round((V1 - v[0]) / R1 * 1000, 2)} mA")
```
```output
A: 7.959 V
B: 6.565 V
C: 8.026 V
The 12 V battery gives 40.41 mA
```

**Why it works:** Kirchhoff's current law gives one linear equation per node, and `solve.system(A, b)` finds the
voltages that satisfy all of them at once.

## 2. Switching on an RLC circuit

**Problem:** a resistor, an inductor and a capacitor in series are connected to 10 V. How does the capacitor voltage
rise, and how much does it overshoot?

<!-- check: chart images/cookbook-rlc.svg -->
```branlang
// Switching on a series RLC circuit, with three different resistors
import "math"
import "solve"
import "plot"

mem L = 0.1       // henry
mem C = 100e-6    // farad
mem V = 10        // volts, switched on at t = 0

for R in [10, 63.25, 200]:
    // The state s is [capacitor voltage, current]. This gives how fast each one changes.
    fn change(t, s):
        return [s[1] / C, (V - R * s[1] - s[0]) / L]
    mem run = solve.simulate(change, [0, 0], [0, 0.06], 600)
    mem volts = map(run.y, fn(s) => s[0])
    mem damping = R / 2 * math.sqrt(C / L)
    show("{R} ohm: damping {round(damping, 2)}, highest voltage {round(max(volts), 2)} V")
    plot.line(run.t, volts, "{R} ohm")

plot.name("Switching on a series RLC circuit")
plot.xlabel("time (s)")
plot.ylabel("capacitor voltage (V)")
plot.show()
```
```output
10 ohm: damping 0.16, highest voltage 16.05 V
63.25 ohm: damping 1.0, highest voltage 10.0 V
200 ohm: damping 3.16, highest voltage 9.53 V
Plot saved to /home/you/branlang/plot1.svg
```

![The capacitor voltage for three resistors](images/cookbook-rlc.svg)

**Why it works:** a second-order circuit is two first-order equations, one for the voltage and one for the current.
`solve.simulate` steps both forward in time. Damping below 1 overshoots, and above 1 creeps up slowly.

## 3. A low-pass filter

**Problem:** a resistor and a capacitor make a filter. Where is the cut-off frequency, and how much does it weaken
higher frequencies?

<!-- check: chart images/cookbook-filter.svg -->
```branlang
// RC low-pass filter: gain and phase
import "math"
import "eng"
import "plot"

mem R = 1600      // ohms
mem C = 100e-9    // farad

fn gain(f):
    mem w = 2 * math.pi * f
    return 1 / (1 + math.j * w * R * C)
fn gain_db(f):
    return eng.db_voltage(math.mag(gain(f)))

show("Cut-off frequency: {round(1 / (2 * math.pi * R * C), 1)} Hz")
for f in [100, 1000, 10000, 100000]:
    show("{f} Hz: {round(gain_db(f), 2)} dB, {round(math.phase_deg(gain(f)), 1)} degrees")

plot.log_x()   // every factor of 10 gets the same width
plot.graph(gain_db, 10, 100000)
plot.name("RC low-pass filter")
plot.xlabel("frequency (Hz)")
plot.ylabel("gain (dB)")
plot.show()
```
```output
Cut-off frequency: 994.7 Hz
100 Hz: -0.04 dB, -5.7 degrees
1000 Hz: -3.03 dB, -45.2 degrees
10000 Hz: -20.09 dB, -84.3 degrees
100000 Hz: -40.05 dB, -89.4 degrees
Plot saved to /home/you/branlang/plot1.svg
```

![The gain of the filter falls by 20 dB for every factor of 10 above the cut-off](images/cookbook-filter.svg)

**Why it works:** with the imaginary unit `math.j`, a capacitor is a resistor of `1 / (j w C)` ohms, so the filter is a
plain voltage divider. The size of the complex answer is the gain, and its angle is the phase.

## 4. Forces in a truss

**Problem:** a triangular truss carries 10 kN down and 4 kN to the right at its top. Which members are pulled, which
are pushed, and what do the supports carry? *In the web IDE: "Forces in a truss".*

<!-- check: example truss.bl -->
```branlang
// Forces in a truss
// A triangle of three bars with a load at the top: which bars are pulled, which are pushed, and what do the supports carry?
import "math"
import "solve"

// The joints: A is fixed, B stands on a roller, C is the top (metres)
mem A = [0, 0]
mem B = [4, 0]
mem C = [2, 3]
mem right = 4     // load on C (kN)
mem down = 10

// The direction from p to q, as [x, y] with length 1
fn direction(p, q):
    mem d = math.hypot(q[0] - p[0], q[1] - p[1])
    return [(q[0] - p[0]) / d, (q[1] - p[1]) / d]
mem ab = direction(A, B)
mem ac = direction(A, C)
mem bc = direction(B, C)

// At every joint the forces add up to 0, sideways (x) and up (y).
// The unknowns: forces in AB, AC and BC, then the supports Ax, Ay and By
mem equations = [
    [ab[0], ac[0], 0, 1, 0, 0],       // A, x
    [ab[1], ac[1], 0, 0, 1, 0],       // A, y
    [-ab[0], 0, bc[0], 0, 0, 0],      // B, x
    [-ab[1], 0, bc[1], 0, 0, 1],      // B, y
    [0, -ac[0], -bc[0], 0, 0, 0],     // C, x
    [0, -ac[1], -bc[1], 0, 0, 0],     // C, y
]
mem F = solve.system(equations, [0, 0, 0, 0, -right, down])

mem names = ["AB", "AC", "BC"]
for i from 0 to 2:
    mem kind = "pulled (tension)"
    when F[i] < 0:
        kind = "pushed (compression)"
    show("{names[i]}: {round(abs(F[i]), 2)} kN, {kind}")
show("Support A: {round(F[3], 2)} kN sideways, {round(F[4], 2)} kN up")
show("Support B: {round(F[5], 2)} kN up")
```
```output
AB: 5.33 kN, pulled (tension)
AC: 2.4 kN, pushed (compression)
BC: 9.61 kN, pushed (compression)
Support A: -4.0 kN sideways, 2.0 kN up
Support B: 8.0 kN up
```

**Why it works:** three joints give six equations for six unknowns, so `solve.system` finds them all. The supports
carry 2 + 8 = 10 kN together, the same as the load, which is a quick check.

## 5. Natural frequencies

**Problem:** two masses hang between two walls on three springs. At which frequencies do they vibrate on their own?

```branlang
// Two masses on three springs: wall - k1 - m1 - k2 - m2 - k3 - wall
import "math"
import "matrix"

mem m1 = 2       // kg
mem m2 = 1
mem k1 = 100     // N/m
mem k2 = 50
mem k3 = 100

// Newton's second law for each mass, divided by that mass: acceleration = -A * position
mem A = [
    [(k1 + k2) / m1, -k2 / m1],
    [-k2 / m2, (k2 + k3) / m2],
]

mem squares = matrix.eigenvalues(A)
mem shapes = matrix.eigenvectors(A)
for i in range(len(squares)):
    mem way = "the same way"
    when shapes[i][0] * shapes[i][1] < 0:
        way = "opposite ways"
    show("{round(sqrt(squares[i]) / (2 * math.pi), 3)} Hz: the masses move {way}")
```
```output
1.243 Hz: the masses move the same way
2.038 Hz: the masses move opposite ways
```

**Why it works:** when every mass swings as `sin(w t)`, its acceleration is `-w ** 2` times its position. So `w ** 2` is an
eigenvalue of `A`, and its eigenvector says how far each mass moves. For three masses, make `A` a 3 by 3 matrix.

## 6. Choosing a column

**Problem:** a steel pipe, 3 m high, must carry 60 kN without buckling, with a safety factor of 2.5. Which pipe from
the shop's list is the lightest?

```branlang
// The lightest steel pipe that does not buckle
import "math"

mem E = 200e9        // stiffness of steel (Pa)
mem load = 60000     // N
mem height = 3       // m
mem safety = 2.5

mem pipes = [
    {"name": "60 x 4", "outer": 60.3, "wall": 4},
    {"name": "76 x 3", "outer": 76.1, "wall": 3},
    {"name": "76 x 4", "outer": 76.1, "wall": 4},
    {"name": "89 x 3", "outer": 88.9, "wall": 3},
    {"name": "89 x 4", "outer": 88.9, "wall": 4},
]
mem best = null
mem best_weight = math.inf
for pipe in pipes:
    mem D = pipe.outer / 1000
    mem d = D - 2 * pipe.wall / 1000
    mem I = math.pi * (D ** 4 - d ** 4) / 64              // resistance to bending
    mem weight = 7850 * math.pi * (D ** 2 - d ** 2) / 4   // kg per metre
    mem limit = math.pi ** 2 * E * I / height ** 2        // Euler's buckling load
    mem verdict = "too weak"
    when limit >= safety * load:
        verdict = "OK"
        when weight < best_weight:
            best = pipe
            best_weight = weight
    show("{pipe.name}: buckles at {round(limit / 1000)} kN, {round(weight, 2)} kg/m, {verdict}")
when best == null:
    show("None of these pipes is strong enough.")
otherwise:
    show("Choose {best.name}")
```
```output
60 x 4: buckles at 62 kN, 5.55 kg/m, too weak
76 x 3: buckles at 101 kN, 5.41 kg/m, too weak
76 x 4: buckles at 130 kN, 7.11 kg/m, too weak
89 x 3: buckles at 164 kN, 6.36 kg/m, OK
89 x 4: buckles at 211 kN, 8.38 kg/m, OK
Choose 89 x 3
```

**Why it works:** each pipe is an object with a name and sizes, and the loop remembers the lightest one that passes.
The wider, thinner 89 x 3 beats the heavier 76 x 4, because width counts far more against buckling.

## 7. Pressure drop in a pipe

**Problem:** how much pressure does water lose in 120 m of 50 mm steel pipe, and how strong must the pump be?
*In the web IDE: "Pressure drop in a pipe".*

<!-- check: example pipe_flow.bl -->
```branlang
// Pressure drop in a pipe
// Water through a long steel pipe: is the flow smooth or turbulent, how much pressure is lost, and how much power does that take?
import "math"
import "solve"
import "eng"

mem D = 0.05           // inside diameter (m)
mem L = 120            // length (m)
mem rough = 0.000045   // roughness of steel (m)
mem density = 998      // water at 20 C (kg/m3)
mem viscosity = 0.001  // (Pa s)

// The friction factor. In turbulent flow it is on both sides of Colebrook's equation, so look for the zero.
fn friction(Re):
    when Re < 2300:
        return 64 / Re
    fn colebrook(f):
        return 1 / sqrt(f) + 2 * math.log10(rough / (3.7 * D) + 2.51 / (Re * sqrt(f)))
    return solve.zero(colebrook, 0.005, 0.1)

for litres in [0.05, 1, 2, 4]:
    mem flow = litres / 1000                  // m3/s
    mem speed = flow / (math.pi * D ** 2 / 4)
    mem Re = density * speed * D / viscosity  // the Reynolds number
    mem kind = "turbulent"
    when Re < 2300:
        kind = "smooth"
    mem drop = friction(Re) * L / D * density * speed ** 2 / 2
    show("{litres} litres per second: {round(speed, 2)} m/s, {kind} (Re = {round(Re)})")
    show("    loses {round(eng.convert(drop, "Pa", "bar"), 4)} bar, which takes {round(drop * flow, 1)} W")
```
```output
0.05 litres per second: 0.03 m/s, smooth (Re = 1271)
    loses 0.0004 bar, which takes 0.0 W
1 litres per second: 0.51 m/s, turbulent (Re = 25414)
    loses 0.0824 bar, which takes 8.2 W
2 litres per second: 1.02 m/s, turbulent (Re = 50828)
    loses 0.2943 bar, which takes 58.9 W
4 litres per second: 2.04 m/s, turbulent (Re = 101655)
    loses 1.0833 bar, which takes 433.3 W
```

**Why it works:** Colebrook's equation cannot be rearranged to give the friction factor, but `solve.zero` only needs to
know where the two sides meet. Twice the flow takes about seven times the power.

## 8. A rod heating up

**Problem:** one end of a cold aluminium rod is suddenly held at 100 degrees. How does the heat move along it?
*In the web IDE: "A rod heating up".*

<!-- check: example rod_heating.bl -->
<!-- check: chart images/cookbook-rod.svg -->
```branlang
// A rod heating up
// One end of a cold aluminium rod is held at 100 degrees: cut the rod into pieces and follow the heat from piece to piece.
import "math"
import "plot"

mem length = 0.5       // m
mem alpha = 0.000097   // how fast heat spreads in aluminium (m2/s)
mem n = 20             // number of pieces
mem dx = length / n
mem dt = 1             // time step (s)

// The steps must be small enough, or the answer swings wildly: r may be at most 0.5
mem r = alpha * dt / dx ** 2
vibecheck(r <= 0.5, "Use a smaller dt or fewer pieces")

mem T = map(range(n + 1), fn(i) => 20)   // the rod starts at 20 degrees
T[0] = 100                               // the hot end; the other end is kept at 20
mem x = math.linspace(0, length, n + 1)

mem seconds = 0
for stop in [30, 120, 600, 3000]:
    loop (seconds < stop):
        // Every piece moves towards the average of its neighbours
        mem later = [T[0]]
        for i from 1 to n - 1:
            push(later, T[i] + r * (T[i - 1] - 2 * T[i] + T[i + 1]))
        push(later, T[n])
        T = later
        seconds += dt
    show("After {stop} s the middle is {round(T[int(n / 2)], 1)} degrees")
    plot.line(x, T, "after {stop} s")

plot.name("An aluminium rod heating up")
plot.xlabel("distance from the hot end (m)")
plot.ylabel("temperature (degrees C)")
plot.show()
```
```output
After 30 s the middle is 20.1 degrees
After 120 s the middle is 28.2 degrees
After 600 s the middle is 54.9 degrees
After 3000 s the middle is 60.0 degrees
Plot saved to /home/you/branlang/plot1.svg
```

![The temperature along the rod at four moments](images/cookbook-rod.svg)

**Why it works:** this is the finite-difference method for the heat equation. In the end the temperature falls in a
straight line from 100 to 20, so the middle ends at 60.

## 9. Pump and pipe together

**Problem:** the maker gives a pump's pressure height at a few flows. Where does it run when it is connected to your
pipes?

<!-- check: chart images/cookbook-pump.svg -->
```branlang
// Where a pump and a pipe system meet
import "solve"
import "plot"

// From the pump's data sheet: flow (m3/h), height (m) and efficiency (%)
mem flow = [0, 10, 20, 30, 40, 50]
mem height = [38, 37.1, 34.2, 29.5, 22.8, 14.1]
mem efficiency = [0, 38, 60, 70, 66, 50]

// A value between two rows of a table, along a straight line
fn lookup(xs, ys, x):
    for i from 1 to len(xs) - 1:
        when x <= xs[i]:
            mem part = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
            return ys[i - 1] + part * (ys[i] - ys[i - 1])
    throw "{x} is not in the table"

// The pipes need 12 m to lift the water, plus friction that grows with the square of the flow
fn needed(Q):
    return 12 + 0.011 * Q ** 2

mem Q = solve.zero(fn(q) => lookup(flow, height, q) - needed(q), 0, 50)
mem H = needed(Q)
mem eff = lookup(flow, efficiency, Q)
mem power = 1000 * 9.81 * (Q / 3600) * H / (eff / 100)
show("It runs at {round(Q, 1)} m3/h and {round(H, 1)} m")
show("Efficiency {round(eff)} %, so the motor must give {round(power / 1000, 2)} kW")

plot.line(flow, height, "pump")
plot.graph(needed, 0, 50, "pipes")
plot.points([Q], [H], "working point")
plot.xlabel("flow (m3/h)")
plot.ylabel("height (m)")
plot.show()
```
```output
It runs at 35.5 m3/h and 25.8 m
Efficiency 68 %, so the motor must give 3.68 kW
Plot saved to /home/you/branlang/plot1.svg
```

![The pump curve and the pipe curve cross at the working point](images/cookbook-pump.svg)

**Why it works:** the pump settles where it gives exactly what the pipes need, and that is a zero of the difference.
`lookup` is useful for any table, such as steam tables.

## 10. Cruise control

**Problem:** a controller holds a 1200 kg car at its set speed. What does the integral part of a PI controller do, and
how much is too much?

<!-- check: chart images/cookbook-cruise.svg -->
```branlang
// Cruise control: a car, 1200 dv/dt = force - 60 v, with a PI controller
import "control"
import "plot"

mem car = control.transfer_function([1], [1200, 60])
for ki in [0, 40, 400]:
    mem controller = control.pid(600, ki, 0)
    mem system = control.closed_loop(control.series(controller, car))
    mem answer = control.step_response(system, 60)
    mem info = control.step_summary(answer)
    show("ki = {ki}: reaches {round(100 * info.final_value, 1)} % of the set speed, overshoot {round(info.overshoot, 1)} %")
    plot.line(answer.t, answer.y, "ki = {ki}")

plot.name("Cruise control")
plot.xlabel("time (s)")
plot.ylabel("speed / set speed")
plot.show()
```
```output
ki = 0: reaches 90.9 % of the set speed, overshoot 0.0 %
ki = 40: reaches 100.1 % of the set speed, overshoot 1.6 %
ki = 400: reaches 100.0 % of the set speed, overshoot 28.8 %
Plot saved to /home/you/branlang/plot1.svg
```

![The speed for three controllers](images/cookbook-cruise.svg)

**Why it works:** the `control` extension works with transfer functions: `[1200, 60]` stands for `1200 s + 60`. Without the
integral part the car stays 9 % too slow. Too much of it overshoots.

## 11. Finding the frequencies in a signal

**Problem:** a vibration sensor gives 1000 readings per second for half a second. Which frequencies are in the signal, and
how strong are they? *In the web IDE: "Finding the frequencies in a signal".*

<!-- check: example find_frequencies.bl -->
<!-- check: chart images/cookbook-frequencies.svg -->
```branlang
// Finding the frequencies in a signal
// 500 noisy readings from a vibrating machine: a Fourier transform finds which frequencies are hidden in them, and how strong they are.
import "math"
import "stats"
import "plot"

mem rate = 1000    // readings per second
mem count = 500    // number of readings

// Made-up readings: two vibrations, and noise as large as the weaker one. Put your own measurements here.
math.random_seed(1)
fn reading(i):
    mem t = i / rate
    return 2 * math.sin(2 * math.pi * 12 * t) + 0.8 * math.cos(2 * math.pi * 46 * t) + math.random_normal(0, 0.8)
mem signal = map(range(count), reading)

mem found = stats.spectrum(signal, rate)
for i in range(len(found.strengths)):
    when found.strengths[i] > 0.4:
        show("{found.frequencies[i]} Hz with strength {round(found.strengths[i], 2)}")

plot.line(found.frequencies, found.strengths)
plot.name("The frequencies in the signal")
plot.xlabel("frequency (Hz)")
plot.ylabel("strength")
plot.show()
```
```output
12.0 Hz with strength 2.03
46.0 Hz with strength 0.84
Plot saved to /home/you/branlang/plot1.svg
```

![Two peaks, at 12 Hz and 46 Hz, high above the noise](images/cookbook-frequencies.svg)

**Why it works:** `stats.spectrum` is a fast Fourier transform. Noise has a little of every frequency, but a vibration has all
its strength at one. Two limits to know: half a second of readings tells frequencies 2 Hz apart (1 / 0.5 s), and nothing above
half the rate, here 500 Hz, can be seen.

## 12. A result with its uncertainty

**Problem:** you timed 20 swings of a pendulum ten times, and one reading looks wrong. What is *g*, and how sure
are you?

```branlang
// g from a pendulum, with its uncertainty
import "math"
import "stats"

mem times = [35.9, 35.8, 36.0, 35.7, 35.9, 41.2, 35.8, 36.1, 35.9, 35.8]   // 20 swings (s)
mem length = 0.8             // m
mem length_error = 0.002     // m

// Leave out readings more than 2.5 standard deviations from the average
mem middle = stats.average(times)
mem spread = stats.spread(times, true)     // true: the version for a sample (n - 1)
mem good = filter(times, fn(t) => abs(t - middle) < 2.5 * spread)
show("Used {len(good)} of {len(times)} readings")

mem average = stats.average(good)
mem error = stats.spread(good, true) / sqrt(len(good))
show("20 swings take {round(average, 2)} +/- {round(error, 2)} s")

mem T = average / 20
mem g = 4 * math.pi ** 2 * length / T ** 2
// g depends on the square of the time, so the relative error of the time counts twice
mem relative = math.hypot(length_error / length, 2 * error / average)
show("g = {round(g, 2)} +/- {round(g * relative, 2)} m/s2")
```
```output
Used 9 of 10 readings
20 swings take 35.88 +/- 0.04 s
g = 9.81 +/- 0.03 m/s2
```

**Why it works:** the uncertainty of an average is the standard deviation divided by the square root of the number of
readings. Independent relative errors add up like the sides of a right triangle, which is what `math.hypot` does.

## 13. Tolerances by random trials

**Problem:** a voltage divider is made with 5 % resistors. How far off can its output be in practice?
*In the web IDE: "Tolerances by random trials".*

<!-- check: example tolerance.bl -->
<!-- check: chart images/cookbook-tolerance.svg -->
```branlang
// Tolerances by random trials
// Build 2000 voltage dividers from random 5 % resistors on the computer, and see how far off their outputs are.
import "math"
import "stats"
import "plot"

math.random_seed(1)   // the same random numbers every time; leave this line out to get new ones

// A part that may be up to `percent` off, both ways
fn part(value, percent):
    return value * (1 + math.random(-percent, percent) / 100)

mem outputs = []
for i from 1 to 2000:
    mem r1 = part(1000, 5)
    mem r2 = part(2000, 5)
    push(outputs, 9 * r2 / (r1 + r2))

show("Average: {round(stats.average(outputs), 2)} V")
show("95 % are between {round(stats.percentile(outputs, 2.5), 2)} and {round(stats.percentile(outputs, 97.5), 2)} V")
show("The worst possible: {round(9 * 1900 / (1050 + 1900), 2)} to {round(9 * 2100 / (950 + 2100), 2)} V")

// How often did each output occur?
plot.histogram(outputs)
plot.name("2000 voltage dividers with 5 % resistors")
plot.xlabel("output (V)")
plot.ylabel("how many")
plot.show()
```
```output
Average: 6.0 V
95 % are between 5.84 and 6.15 V
The worst possible: 5.8 to 6.2 V
Plot saved to /home/you/branlang/plot1.svg
```

![Most outputs are close to 6 V, and few are near the limits](images/cookbook-tolerance.svg)

**Why it works:** trying many random cases (the Monte Carlo method) shows what is likely, while the worst case shows
only what is possible. `math.random(-5, 5)` makes every error from -5 to 5 % equally likely; for errors that are mostly
small, use `math.random_normal`.

## 14. Two equations that are not linear

**Problem:** where does the circle x² + y² = 4 meet the curve y = eˣ - 1?

```branlang
// Newton's method for two equations with two unknowns
import "math"
import "solve"

mem x = 1     // a first guess
mem y = 1
for turn from 1 to 20:
    // How far off each equation is
    mem off = [x ** 2 + y ** 2 - 4, math.exp(x) - 1 - y]
    // How fast each one changes with x and with y
    mem slopes = [
        [2 * x, 2 * y],
        [math.exp(x), -1],
    ]
    mem move = solve.system(slopes, off)
    x -= move[0]
    y -= move[1]
    show("{turn}: x = {round(x, 8)}, y = {round(y, 8)}")
    when math.hypot(move[0], move[1]) < 0.00000001:
        break
```
```output
1: x = 1.07576569, y = 1.92423431
2: x = 1.00947079, y = 1.73784486
3: x = 1.00418858, y = 1.72965323
4: x = 1.00416874, y = 1.72963729
5: x = 1.00416874, y = 1.72963729
```

**Why it works:** near the guess the curves are almost straight lines, and for straight lines `solve.system` gives the
answer. Each round roughly doubles the number of correct digits. Another first guess can find the other crossing.

## 15. Fitting a parabola

**Problem:** your measurements lie on a curve, so a straight line (`stats.best_fit`) will not do. Which parabola fits
best? *In the web IDE: "Fitting a parabola".*

<!-- check: example parabola_fit.bl -->
<!-- check: chart images/cookbook-parabola.svg -->
```branlang
// Fitting a parabola
// Measurements that lie on a curve: find the parabola a x^2 + b x + c with the smallest squared errors.
import "matrix"
import "solve"
import "plot"

mem x = [0, 1, 2, 3, 4, 5]
mem y = [2.1, 7.7, 13.6, 27.2, 40.9, 61.1]

// One row per measurement: [x^2, x, 1]. For a cubic, add x ** 3 in front.
mem A = map(x, fn(v) => [v ** 2, v, 1])
mem At = matrix.transpose(A)
mem c = solve.system(matrix.times(At, A), matrix.times(At, y))
show("y = {round(c[0], 3)} x^2 + {round(c[1], 3)} x + {round(c[2], 3)}")

fn model(v):
    return c[0] * v ** 2 + c[1] * v + c[2]
for i in range(len(x)):
    show("x = {x[i]}: measured {y[i]}, fitted {round(model(x[i]), 1)}")

plot.points(x, y, "measured")
plot.graph(model, 0, 5, "fitted")
plot.name("The best parabola")
plot.xlabel("x")
plot.ylabel("y")
plot.show()
```
```output
y = 1.861 x^2 + 2.359 x + 2.479
x = 0: measured 2.1, fitted 2.5
x = 1: measured 7.7, fitted 6.7
x = 2: measured 13.6, fitted 14.6
x = 3: measured 27.2, fitted 26.3
x = 4: measured 40.9, fitted 41.7
x = 5: measured 61.1, fitted 60.8
Plot saved to /home/you/branlang/plot1.svg
```

![The measurements and the parabola through them](images/cookbook-parabola.svg)

**Why it works:** these are the normal equations of least squares. They find the numbers that make the sum of the squared
errors as small as possible, for any formula that is a sum of known terms. `stats.fit_polynomial(x, y, 2)` does all of this
in one line, and `stats.fit_formula` fits formulas that are not such a sum, like `a * math.exp(b * x)`.

## 16. Measurements from a spreadsheet

**Problem:** the lab measurements are in a spreadsheet, and one cell is empty. Find the stiffness of the spring. *This runs on
your own computer, not in a shared web playground, where programs can't read files.*

In Excel, LibreOffice or Google Sheets, give every column a name in the first row, save or download the sheet as **CSV**,
and put the file in the folder where you run BranLang.

<!-- check: chart images/cookbook-spring.svg -->
```branlang
// A spring, measured in the lab
// Read measurements that were typed into a spreadsheet and saved as CSV, and find the stiffness of the spring.
import "daq"
import "stats"
import "plot"

// Your own file goes here. This one is written first, so that the example runs everywhere.
write_file("example_spring.csv", "mass (kg);length (cm);note\n0,1;12,1;\n0,2;14,0;\n0,3;;forgot to measure\n0,4;18,2;\n0,5;20,1;\n")
mem table = daq.load_table("example_spring.csv")

// One length was not measured: leave out the rows where one of these two columns is empty
mem full = daq.full_rows(table, ["mass (kg)", "length (cm)"])
show("{len(full.note)} of {len(table.note)} rows are complete")
mem force = map(full["mass (kg)"], fn(m) => m * 9.81)
mem length = map(full["length (cm)"], fn(cm) => cm / 100)

// Hooke's law: force = stiffness * length - a constant, so the slope of the line is the stiffness
mem line = stats.best_fit(length, force)
show_table(["length (m)", "force (N)"], map(range(len(force)), fn(i) => [length[i], force[i]]), 3)
show("stiffness: {round(line.slope, 1)} N/m (r2 = {round(line.r2, 4)})")

plot.scatter(length, force, "measured")
plot.func(fn(x) => line.slope * x + line.intercept, min(length), max(length), "best line")
plot.name("Stiffness of a spring")
plot.xlabel("length (m)")
plot.ylabel("force (N)")
plot.show()
```
```output
4 of 5 rows are complete
length (m)  force (N)
----------  ---------
     0.121      0.981
     0.140      1.962
     0.182      3.924
     0.201      4.905
stiffness: 48.5 N/m (r2 = 0.9996)
Plot saved to /home/you/branlang/plot1.svg
```

![The measured points lie on a straight line](images/cookbook-spring.svg)

**Why it works:** `daq.load_table` gives one array for each column, and `null` for an empty cell. It reads commas, semicolons
and tabs, and also numbers such as `0,25`. For your own file, leave out the `write_file` line and change the names of the
file and the columns. `show(table)` prints what was read. [All about daq](../extensions/daq/README.md).
