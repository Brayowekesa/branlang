# control: control-system simulation

`import "control"` adds transfer functions, block diagrams, step and impulse responses, PID controllers,
poles and zeros, stability and Bode data. It is pure computation (Python standard library only), so it
needs no setting and works in the web IDE. It is part of BranLang Engineering (roadmap M5).

```branlang
import "control"
import "plot"

mem plant = control.transfer_function([1], [1, 2, 1])        // 1 / (s^2 + 2s + 1)
mem controller = control.pid(3, 1.5, 1, 10)                   // PID with a derivative filter
mem system = control.closed_loop(control.series(controller, plant))

mem result = control.step_response(system, 15)
show(control.step_summary(result))
plot.line(result.t, result.y, "closed loop")
plot.show()
```

## Systems

A system is a transfer function G(s) = num(s) / den(s). Coefficients go highest power of s first:
`[1, 2, 1]` means s^2 + 2s + 1. The result is an object with `num`, `den` and `text`
(for example `"1 / (s^2 + 2s + 1)"`). Wherever a system is expected you can also give a plain number (a gain).

| Call | What it does |
|---|---|
| `control.transfer_function(num, den)` (`control.tf`) | A system from coefficient arrays. |
| `control.first_order(k, tau)` | k / (tau s + 1). |
| `control.second_order(wn, zeta, k)` | k wn^2 / (s^2 + 2 zeta wn s + wn^2); `k` is optional (1). |
| `control.describe(sys)` | The system as readable text. |
| `control.series(a, b, ...)` | Systems one after the other (multiplied). |
| `control.parallel(a, b, ...)` | Systems side by side, outputs added. |
| `control.closed_loop(g, h, sign)` (`control.feedback`) | g / (1 + g h). `h` defaults to 1 (unity feedback); `sign` 1 gives positive feedback. |
| `control.pid(kp, ki, kd, N)` (`control.pid_controller`) | kp + ki/s + kd s. With `N` the derivative becomes kd N s / (s + N). |

A PID with a derivative term and no `N` has more zeros than poles. You can still put it in a loop and
look at its poles or Bode data, but the controller alone cannot be simulated. Give `N` (about 10 times
the loop's speed, e.g. 10) when you want to simulate it.

Block diagrams multiply polynomials and do not cancel common factors, so `control.series(a, b)` with a
pole of `a` equal to a zero of `b` keeps both.

## Analysis

| Call | What it does |
|---|---|
| `control.poles(sys)` / `control.zeros(sys)` | Roots of the denominator / numerator, largest real part first. Complex ones are complex numbers (like `math.j`). |
| `control.stable(sys)` (`control.is_stable`) | `true` when every pole has a negative real part. Poles on the imaginary axis count as not stable. |
| `control.steady_state_gain(sys)` (`control.dc_gain`) | G(0): where a *stable* system's step response settles. An error for a pole at s = 0. |

## Time responses

All of them return arrays you can give straight to `plot.line`. `steps` is optional (default 500); the
result has `steps + 1` points from t = 0 to `t_end`.

| Call | What it does |
|---|---|
| `control.step_response(sys, t_end, steps)` (`control.step`) | Response to a unit step: `{t, y}`. |
| `control.impulse_response(sys, t_end, steps)` (`control.impulse`) | Response to a unit impulse: `{t, y}`. If the system has a direct feedthrough (as many zeros as poles), the spike at t = 0 is left out. |
| `control.simulate(sys, input, t_end, steps)` (`control.response`) | Response to any input: a function `fn(t) => ...`, a number, or an array with one value per time point (then `steps` comes from its length). Gives `{t, u, y}`. |
| `control.step_summary(result)` (`control.step_info`) | Numbers that describe a step response (below). |

How it works: the system is written in state-space form (controllable canonical form) and stepped
exactly with a matrix exponential. The input is taken to change in straight lines between the time
points. Steps and impulses are therefore exact, and fast or stiff systems do not blow up. A system with
more zeros than poles (improper) is refused with an error.

`control.step_summary(result)` gives an object with:

- `final_value`: the last value of `y`. Simulate long enough for the response to settle.
- `rise_time`: time to go from 10% to 90% of the way from the start to the final value.
- `settling_time`: the time after which `y` stays within 2% of the final value.
- `overshoot`: how far the peak goes past the final value, in percent of the final value (0 if it never does).
- `peak`, `peak_time`: the highest value and when it happens (refined between the time points).

For a second-order system with zeta = 0.5 the overshoot is about 16.3%.

## Frequency response

`control.frequency_response(sys, w_min, w_max, points)` (`control.bode`) gives `{w, magnitude_db, phase_deg}`
at `points` frequencies (default 200), spaced evenly on a log scale from `w_min` to `w_max` (rad/s).
The phase is unwrapped: it is added up from each pole and zero, so it does not jump by 360 degrees.
To draw a Bode plot, call `plot.log_x()` for a logarithmic frequency axis (see `examples/bode_damping.bl`).

## Stability margins

`control.stability_margins(sys)` (`control.margin`) says how far a feedback loop is from becoming unstable. `sys` is the
open loop: controller times plant, before you close it with `control.closed_loop`.

```branlang
import "control"
mem open = control.transfer_function([1], [1, 3, 2, 0])   // 1 / (s (s + 1) (s + 2))
mem m = control.stability_margins(open)
show(m.gain_margin, m.phase_margin)   // 6.0 53.41078618
show(m.stable)                        // true
```

- `gain_margin`, `gain_margin_db`: the gain can grow by this factor before the loop becomes unstable. `null` when no gain does
  that. Less than 1 means: below this factor of today's gain the loop changes between stable and unstable.
- `phase_margin`: how many degrees of extra delay the loop can take. `null` when the gain is never 1.
- `w_phase_180`, `w_gain_1`: the frequencies (rad/s) where the two are measured: where the phase is -180 degrees, and where
  the gain is 1.
- `stable`: whether the closed loop is stable with today's gain. Look here first: for a system that crosses more than once,
  the numbers are for the crossing that is nearest to the limit.

As a rule of thumb, aim for a gain margin of at least 2 (6 dB) and a phase margin of 45 to 60 degrees.

## Examples and tests

- `examples/pid_tuning.bl`: P, PI and PID control of a slow plant, with step summaries and a plot.
- `examples/bode_damping.bl`: Bode magnitude and phase for three damping ratios.
- `examples/stability_margins.bl`: how much gain a loop can take, and what happens close to the limit.
- `tests/*.bl` with `.out` / `.err`: golden tests for both engines.
- `tests/check_control.py`: numerical checks against textbook results (run with `python extensions/control/tests/check_control.py`).
