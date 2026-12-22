# monitor: live charts

Watch values change while your program runs: a tank level, a temperature, a motor speed. In the web IDE
each chart draws itself as the values come in, with alarm limits and the newest values underneath. From the
command line you get a one-line status with a sparkline, and the finished chart as a picture.

```branlang
import "monitor"
mem tank = monitor.chart("Tank level", {"unit": "%", "high": 80, "low": 20})
for i from 0 to 20:
    monitor.add(tank, i * 0.5, 50 + 2 * i)
show(monitor.text(tank))   // Tank level: value ▁▁▂▂▂▃▃▄▄▄▅▅▅▆▆▇▇▇██ 90 % HIGH
monitor.show(tank)         // (the whole chart: plot1.svg, or under the output in the web IDE)
```

The extension uses only Python's standard library and declares no capabilities: it only draws numbers it is
given, so it also works in the web playground (safe mode). Open the **Live tank monitor** example in the
web IDE to see it move.

## Making a chart

`monitor.chart(title, options)` gives a new chart. All options are optional:

| Option | Meaning | Default |
| --- | --- | --- |
| `names` | the channels, like `["level", "setpoint"]` (up to 8) | `["value"]` |
| `unit` | written on the axis and after each value, like `"%"` or `"V"` | none |
| `min`, `max` | a fixed range for the live view (otherwise it follows the values) | automatic |
| `high`, `low` | alarm limits: a number for every channel, or an object like `{"level": 85}` | none |
| `window` | seconds of history the live view shows; older values scroll off the left | everything |
| `keep` | how many points the chart keeps (older ones are forgotten), 10 to 1,000,000 | 10,000 |

A chart is a plain object (`chart.title`, `chart.names`, `chart.unit`), so `show(chart)` works too.

## Adding values

`monitor.add(chart, t, value)` adds the values at time `t` (seconds). For a chart with one channel, the value is
a number; with several, give an array in channel order or an object by name:

```
mem room = monitor.chart("Room", {"names": ["temp", "humidity"], "high": {"temp": 25}})
monitor.add(room, 0, [21.5, 40])
monitor.add(room, 1, {"temp": 21.7, "humidity": 41})
```

Time can't go backwards (the same time twice is fine). Every value must be a finite number.

`monitor.watch(chart, source, options)` does the loop for you: it asks the source for a value at each time and
adds it. A source is a function of `t`, or an object with one per channel:

```
import "monitor"
import "sensor"
mem probe = sensor.simulated("temperature", 7)
mem room = monitor.chart("Room temperature", {"unit": "C", "high": 22})
monitor.watch(room, fn(t) => sensor.read(probe), {"rate": 1, "duration": 30, "real_time": true})
```

Options: `rate` (samples per second, default 1), and either `duration` (seconds) or `samples`; `real_time: true`
waits between samples, as a real instrument would (by default it does not wait); `start` is the first time
(default: just after the chart's last point, so you can call watch again to continue). It gives back the samples
as a recording `{t, names, channels, values, rate}`, the same shape `daq.record` gives, so `daq.summary`,
`daq.smooth` and `daq.crossings` work on it.

Any extension's readings fit in through a function of `t`: `fn(t) => modbus.read_registers(tank, 0, 1)[0]`,
`fn(t) => serial.ask_number(meter, "MEAS:VOLT?")`, `fn(t) => daq.value(signal, t)`.

## Reading a chart

| Call | Gives |
| --- | --- |
| `monitor.latest(chart, name)` | the newest value of a channel (default: the first) |
| `monitor.data(chart)` | everything the chart keeps, as a recording `{t, names, channels, values, rate}` |
| `monitor.alarms(chart)` | each time a channel went past a limit: `{t, name, kind, value, limit}`, with kind `"high"` or `"low"` |
| `monitor.text(chart)` | a one-line status: a sparkline of the last 20 values and the newest value of each channel, with `HIGH` or `LOW` while in alarm |
| `monitor.sparkline(values, width)` | a tiny text chart of any array of numbers, like `▁▃▅▇█`; `width` averages it into that many characters |

An alarm is recorded once when a channel goes past a limit; it can be recorded again after the channel has come
back inside its limits. `monitor.clear(chart)` forgets every value and alarm.

## Pictures

`monitor.show(chart)` draws the whole chart (every channel, and each limit as a flat line) with the plot module:
from the command line it is saved as `plot1.svg`, `plot2.svg`, ...; in the web IDE it appears under the output
with Download buttons, and replaces the live chart. `monitor.save(chart, "tank.svg")` saves it under a name you
choose (in the web playground the chart is shown instead, as files are turned off there).

## In the web IDE

The Run button streams the program's output and its charts while it runs. Each live chart shows:

- the channels as coloured lines (a legend when there are several), the time axis in seconds;
- the `high` and `low` limits as dashed red lines;
- the newest time and values underneath, in red with `HIGH` or `LOW` while a channel is past a limit;
- a **Download PNG** button.

Updates are sent in batches (at most every 0.05 s), so a fast loop does not slow the page down. **■ Stop** (or
Esc) stops the program: `monitor.add` and `monitor.watch` end it with "The program was stopped." In the web
playground (safe mode) the 5-second time limit still applies, also to `real_time` watching, and a program that
sends a very large number of updates gets a note and its charts stop moving (the finished pictures still appear).

## Tests

`tests/*.bl` run on both engines (`python run_tests.py`); `tests/check_monitor.py` checks the live updates, Stop
and real time. Run them alone with `python branpkg.py test monitor`.
