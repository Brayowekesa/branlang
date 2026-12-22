# serial: serial/USB instruments with SCPI commands

`import "serial"` lets a BranLang program talk to instruments on a serial or USB port: multimeters,
power supplies, oscilloscopes, data loggers, microcontroller boards. Most lab instruments speak
**SCPI**: you send a line of text such as `MEAS:VOLT:DC?` and the instrument answers with a line such as
`+4.998123E+00`. It is part of BranLang Engineering (roadmap M5).

Simulated instruments come with it, so you can learn and test without any hardware:

```branlang
import "serial"

mem dmm = serial.connect("sim")                       // a simulated multimeter
show(serial.identify(dmm))                            // BranLang Instruments,SIM-DMM 100,000001,0.1.0
show(serial.ask(dmm, "MEAS:VOLT:DC?"))                // +4.999378E+00   (the reply, as text)
show(serial.ask_number(dmm, "MEAS:VOLT:DC?"))         // 4.996537        (the reply, as a number)
serial.close(dmm)
```

## Functions

Every function takes the device first. Short aliases are in brackets.

| Call | What it does |
|---|---|
| `serial.connect(target, options)` | Open a device (see below). `options` is optional. |
| `serial.close(device)` | Close it. Using a closed device is an error; closing twice is fine. |
| `serial.write(device, text)` (`serial.send`) | Send one line; the line ending is added for you. |
| `serial.read_line(device)` (`serial.readline`) | The next line the device sends. An error if nothing comes within the timeout. |
| `serial.ask(device, command)` (`serial.query`) | Send a command and return the reply line. |
| `serial.ask_number(device, command)` (`serial.query_number`) | The same, with the reply turned into a number. |
| `serial.identify(device)` (`serial.idn`) | The answer to `*IDN?`: maker, model, serial number, firmware version. |
| `serial.ports()` | The real serial ports on this computer, like `["COM3"]` (empty without pyserial). |
| `serial.instruments` | The simulated instruments: `["multimeter", "power_supply", "echo"]`. |

A device is an object you can print and read fields from: `kind` (`"multimeter"`, ... or `"port"` for a
real one), `target`, `simulated`, `baud`, `timeout` and `open`.

### Options

`serial.connect("COM3", {"baud": 115200, "timeout": 2, "newline": "\r\n"})`

| Option | Default | Meaning |
|---|---|---|
| `baud` | 9600 | Speed. It must match the instrument's setting (often 9600 or 115200). |
| `timeout` | 1 | Seconds to wait for a reply before giving up with an error. |
| `newline` | `"\n"` | The line ending. Some instruments want `"\r\n"`; check the manual. |
| `seed` | 0 | Simulators only: the same seed gives the same readings. |

## Simulated instruments

| Target | What it is |
|---|---|
| `"sim"` or `"sim:multimeter"` | A multimeter on a 5 V circuit with a 1 kOhm resistor. `MEAS:VOLT:DC?`, `MEAS:CURR:DC?`, `MEAS:RES?`; `CONF:VOLT:DC` / `CONF:CURR:DC` / `CONF:RES` then `READ?`; `CONF?`. |
| `"sim:power_supply"` | A 30 V / 3 A supply driving a 10 Ohm load. `VOLT 5`, `CURR 0.5` (current limit), `OUTP ON` / `OUTP OFF`, `VOLT?`, `CURR?`, `OUTP?`, `MEAS:VOLT?`, `MEAS:CURR?`. Above the current limit it switches to constant current. |
| `"sim:echo"` | A loopback plug: every line you write comes back from `read_line`. |

Both instruments also know the common commands `*IDN?`, `*RST` (reset), `*CLS` (clear errors), `*OPC?` and
`SYST:ERR?`. Long forms (`MEASure:VOLTage:DC?`) and small letters work too. Like a real instrument, a
wrong command sends **no reply** (so `serial.ask` ends with a timeout error) and leaves an error in the
instrument, which you read with `SYST:ERR?`, for example `-113,"Undefined header"`. `0,"No error"` means
the queue is empty.

## Using a real instrument

1. Install pyserial once: `pip install pyserial`. (The simulators do not need it.)
2. Plug the instrument in and find its port: `show(serial.ports())`.
   - **Windows:** `COM3`, `COM4`, ... (also shown in Device Manager under "Ports (COM & LPT)").
   - **Linux:** `/dev/ttyUSB0` (USB-serial adapters) or `/dev/ttyACM0` (many boards and USB instruments).
     If you get "Could not open", add yourself to the `dialout` group: `sudo usermod -aG dialout $USER`, then log in again.
   - **macOS:** `/dev/tty.usbserial-XXXX` or `/dev/tty.usbmodemXXXX`.
3. Set the same baud rate and line ending as the instrument (see its manual or front-panel menu).

```
import "serial"
mem dmm = serial.connect("COM3", {"baud": 9600, "timeout": 2})
show(serial.identify(dmm))
show(serial.ask_number(dmm, "MEAS:VOLT:DC?"))
serial.close(dmm)
```

With pyserial installed, `"loop://"` is a loopback port in memory, handy for trying the real-port code
path without hardware. Network URLs such as `socket://` are refused: this extension only talks to serial
ports. Instruments that only speak USBTMC/VISA or LAN need a different extension.

Real ports are turned off in the web playground (safe mode): there the whole extension is refused
because it uses hardware, and `serial.connect` also refuses real ports itself. Run BranLang on your own
computer to use an instrument.

## Examples and tests

- `examples/multimeter_log.bl`: 20 readings from the multimeter, average, spread and a plot.
- `examples/power_supply_sweep.bl`: a voltage sweep into a load, showing the current limit.
- `tests/*.bl` with `.out` / `.err`: golden tests for both engines (`python branpkg.py test serial`).
- `tests/check_serial.py`: the real-port code path with pyserial's `loop://`, the missing-pyserial message
  and safe mode (`python extensions/serial/tests/check_serial.py`).
