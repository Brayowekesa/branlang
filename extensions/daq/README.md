# daq: data acquisition

Sample signals, record them, clean them up, and save them as CSV files.

```branlang
import "daq"
mem room = daq.signal("temperature", {"seed": 3})
mem rec = daq.record(room, {"rate": 2, "duration": 60})   // 120 samples, at once
mem s = daq.summary(rec)
show("mean {round(s.mean, 2)} C, max {round(s.max, 2)} C")
daq.save_csv(rec, "room.csv")
```

The extension uses only Python's standard library. It declares the `files` capability (for the CSV
functions), so the web playground's safe mode does not load it.

## Sources

A **source** is anything daq can ask for a value at time `t` (in seconds):

- a simulated signal, `daq.signal(kind, options)`;
- any BranLang function of `t`, such as `fn(t) => 2 * t` or `fn(t) => sensor.read(probe)`.

The second kind is how other extensions feed daq: wrap their read function in a lambda. daq never
imports them itself.

`daq.signal(kind, options)` makes a simulated signal. `daq.kinds` lists the kinds:

| Kind | Value at time t |
| --- | --- |
| `"sine"` | offset + amplitude sin(2 pi frequency t) |
| `"square"` | offset + amplitude for the first half of each period, offset - amplitude for the second |
| `"ramp"` | offset + amplitude t (rises by amplitude every second) |
| `"step"` | offset before `delay` seconds, offset + amplitude from then on |
| `"noise"` | offset + random noise whose size (standard deviation) is the amplitude |
| `"temperature"` | a slow wave around 20 C: offset 20, amplitude 2, frequency 0.01 Hz, noise 0.2 |

Options, all optional: `amplitude` (default 1), `frequency` in Hz (1), `offset` (0), `noise` (0, the size
of random noise added to any kind), `seed` (0) and `delay` (1 s, for `"step"`). The noise depends only on
the seed and the time, so the same seed always gives the same values, on every computer.

`daq.value(source, t)` (also `daq.read`) gives one value of a source.

## Recording

```
mem rec = daq.record(source, {"rate": 10, "duration": 2})   // 20 samples at t = 0, 0.1, ... 1.9
mem rec = daq.record(source, {"samples": 5})                // 5 samples, rate 1 per second
mem rec = daq.record({"temp": a, "pressure": b}, {"rate": 1, "samples": 60})   // two channels
```

`daq.acquire` is another name for `daq.record`. A recording is an object:

| Field | Meaning |
| --- | --- |
| `rec.t` | the sample times, in seconds |
| `rec.names` | the channel names (`["value"]` for a single source) |
| `rec.channels` | an object with one array per channel: `rec.channels.temp` |
| `rec.values` | the first channel (the only one for a single source) |
| `rec.rate` | samples per second |

`daq.channel(rec, "temp")` gives one channel as an array.

**Virtual time.** By default nothing waits: the source is simply asked for its value at each sample time,
so a ten-minute recording takes no time at all and always gives the same result. Add `"real_time": true`
to wait for each sample time, for sources that read something live. In the web IDE a program may run for
at most 5 seconds, so keep real-time recordings short there.

## Processing

`data` is a recording or an array of numbers. With a recording, the optional `name` picks the channel
(default: the first).

| Call | Gives |
| --- | --- |
| `daq.average(data, name)` (also `daq.mean`) | the mean |
| `daq.summary(data, name)` (also `daq.summarize`) | `{count, min, max, mean, std}`; std divides by n, like `stats.std` |
| `daq.smooth(data, window)` (also `daq.moving_average`) | the average of the last `window` samples at each point; a recording gives a recording |
| `daq.decimate(data, factor)` (also `daq.downsample`) | every `factor`-th sample; the rate is divided by `factor` |
| `daq.resample(rec, rate)` | the recording at a new rate, by straight lines between samples |
| `daq.crossings(data, level, name)` (also `daq.threshold`) | each crossing of `level`: `{t, direction}` with direction `"up"` or `"down"` |

## Files

| Call | Does |
| --- | --- |
| `daq.save_csv(rec, "data.csv")` (also `daq.write_csv`) | writes the header `t,<channels>` and one row per sample; gives the row count |
| `daq.load_csv("data.csv")` (also `daq.read_csv`) | reads a file of numbers as a recording: the first column is the time, whatever its name (the rate comes from the first two times) |
| `daq.load_table("data.csv")` (also `daq.read_table`) | reads any CSV file as an object with one array per column, also text and empty cells |
| `daq.logger("log.csv", ["temp", "pressure"])` | starts a log file (overwriting it) and gives a logger |
| `daq.log(logger, t, [21.5, 101.3])` | appends one row at once, so nothing is lost if the program stops |

Numbers are written with every digit, so a saved recording loads back exactly. In the web playground's
safe mode all five refuse with "Saving files is turned off in the web playground (safe mode)." (or
"Reading files ...").

**Files from a spreadsheet or an instrument** work too. The first line must name the columns. Values may be separated by
commas, semicolons or tabs; with semicolons or tabs, `20,5` is read as 20.5. `daq.load_table` gives the columns:

```
mem table = daq.load_table("springs.csv")      // mass (kg),length (m),note
show(table["mass (kg)"])                       // [0.1, 0.2, 0.3]
show(table.note)                               // ["first", null, "bent"]
```

A column is an array of numbers, with `null` for an empty cell. When one of its cells is text, the whole column is text.
Charts and fits need numbers everywhere: `daq.full_rows(table, ["mass (kg)", "length (m)"])` leaves out each row where one of
these columns is empty. Without the names it looks at all columns.

## Mistakes

Every mistake is a BranLang error with plain-English text, so `try`/`catch` can catch it, for example
`daq.record(): say how long to record: {"rate": 10, "duration": 2} or {"samples": 20}.`

## Examples and tests

- `examples/temperature_alarm.bl`: record a noisy temperature, smooth it, find when it passes a limit, plot it.
- `examples/spring_from_file.bl`: read measurements from a spreadsheet's CSV file, skip a missing value and find the stiffness of a spring.
- `examples/sensor_sources.bl`: record two `sensor` extension devices through lambdas.
- `python branpkg.py test extensions/daq` runs the golden tests on both engines and the examples.
- `python extensions/daq/tests/check_daq.py` checks the maths, CSV round trips, real-time waiting and safe mode.
