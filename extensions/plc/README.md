# plc: talk to Siemens S7 PLCs

Siemens S7 PLCs (S7-300, S7-400, S7-1200, S7-1500) speak **S7comm**, over ISO-on-TCP on port 102. This
extension is an S7 **client**: your BranLang program reads and writes the PLC's memory by the same addresses
you see in TIA Portal or STEP 7, like `DB1.DBD4` or `M0.1`. It comes with a **simulated S7 PLC** that runs a
small water tank program, so you can practise without any hardware.

```branlang
import "plc"
mem cpu = plc.connect("sim")
show(plc.read(cpu, "DB1.DBD12", "real"))   # 40.0   (the tank level in %)
plc.write(cpu, "M0.0", true)               # switch on automatic level control
plc.step(cpu, 10)                          # let the simulated PLC run for 10 seconds
show(plc.read(cpu, "Q0.0"))                # true   (the PLC opened the inlet valve)
plc.close(cpu)
```

## Addresses

An address names a memory area, a byte number and a size. Byte numbers start at 0.

| Address | Means | Size |
| --- | --- | --- |
| `DB1.DBX0.0` | data block 1, byte 0, bit 0 | one bit |
| `DB1.DBB2` | data block 1, byte 2 | 1 byte |
| `DB1.DBW2` | data block 1, bytes 2-3 (a word) | 2 bytes |
| `DB1.DBD4` | data block 1, bytes 4-7 (a double word) | 4 bytes |
| `M0.1`, `MB10`, `MW10`, `MD10` | merkers (flags): bit, byte, word, double word | 1 bit, 1, 2, 4 bytes |
| `I0.0`, `IB0`, `IW64`, `ID0` | inputs (the process image of the input modules) | |
| `Q0.3`, `QB0`, `QW0`, `QD0` | outputs (the process image of the output modules) | |

Lower case, a leading `%` as in TIA Portal (`%MW10`) and an `X` for bits (`MX0.1`) also work. The English
letters are used: `I` and `Q`, not the German `E` and `A`. Timers, counters and peripheral addresses (`PIW`)
are not supported.

## Types

| Type | Size | Values |
| --- | --- | --- |
| `"bool"` | one bit | true or false |
| `"byte"` | 1 byte | 0 to 255 |
| `"int"` | 2 bytes | -32768 to 32767 |
| `"word"` | 2 bytes | 0 to 65535 |
| `"dint"` | 4 bytes | -2147483648 to 2147483647 |
| `"dword"` | 4 bytes | 0 to 4294967295 |
| `"real"` | 4 bytes | a 32-bit floating point number (also `"float"`) |

The type must fit the address: a `real` needs a `D` address, an `int` a `W` address. A bit address is a `bool`
and a `B` address is a `byte` unless you say otherwise; for `W` and `D` addresses you always say the type,
because the same bytes mean different numbers (`plc.read(cpu, "DB1.DBD12")` asks which one you mean). S7 PLCs
store numbers big-endian (the high byte first), and this extension does that for you. Reals come back rounded
to the 7 digits a 32-bit float holds, so 0.1 reads as 0.1.

Writing a bit changes only that bit: the PLC writes it alone, so the other bits of the byte are safe even
while the PLC program changes them.

## Reading and writing

```
mem level = plc.read(cpu, "DB1.DBD12", "real")
plc.write(cpu, "DB1.DBD0", 75.5, "real")
plc.write(cpu, "MW10", -20, "int")
plc.write(cpu, "M0.0", true)
show(plc.read_bytes(cpu, "DB1.DBB0", 12))     # the raw bytes, numbers 0 to 255
plc.write_bytes(cpu, "DB2.DBB0", [1, 2, 3])
```

## Tags

A tag gives a name to an address and its type. `plc.read_tags` reads a whole list of tags with as few
requests as possible (up to 20 values each), and gives an object of values by name:

```
mem tags = [plc.tag("level", "DB1.DBD12", "real"), plc.tag("inlet", "Q0.0"), plc.tag("auto", "M0.0")]
mem now = plc.read_tags(cpu, tags)
show(now.level, now.inlet)
plc.write_tags(cpu, tags, {"auto": true})       # write some of them, by name
show(plc.read(cpu, tags[0]))                     # a tag also works in plc.read and plc.write
```

## Connecting

```
mem sim    = plc.connect("sim")                                    # the simulated PLC
mem s71500 = plc.connect("192.168.0.1")                            # rack 0, slot 1
mem s7300  = plc.connect("192.168.0.2", {"rack": 0, "slot": 2, "timeout": 5})
```

| Option | Default | Meaning |
| --- | --- | --- |
| `rack` | 0 | The rack of the CPU (0 to 7). |
| `slot` | 1 | The slot of the CPU: 1 for an S7-1200/1500, 2 for an S7-300; for an S7-400 see the hardware configuration. |
| `timeout` | 2 | Seconds to wait for the PLC. |
| `put_get` | true | Simulator only: `false` makes the simulated PLC refuse reads and writes like a CPU with PUT/GET access switched off. |

A target can be `"host"`, `"host:port"` (port 102 by default) or `"s7://host:port"`. The device is an object
you can look at: `show(cpu)` prints its kind, target, rack, slot, the PDU size the PLC agreed to (the biggest
message it takes: 240 bytes on many CPUs, 480 or 960 on newer ones) and whether it is open. Longer reads and
writes are split into several requests by themselves. Call `plc.close(cpu)` (also `plc.disconnect`) when you
are done. BranLang has no hook at the end of a program to close connections for you: they close when the
program's process ends (the command line) or when Python frees them, so in the REPL and the web IDE close each
device yourself.

`timeout` is the longest one request may take, from sending it to the end of the answer: a PLC that answers
too slowly, a byte at a time, or with endless pieces of an answer cannot make the program wait longer, and the
web IDE's Stop button ends the wait at once. When a request gets no proper answer (a timeout, a lost
connection, an answer that does not follow the protocol), the connection is out of step, so the extension
closes it and the device's `open` becomes false; the error ends with "connect again with plc.connect(...)".
Errors the PLC answers with properly, such as "address out of range", keep the connection open.

**Connecting to a real S7-1200 or S7-1500.** These CPUs only answer S7comm requests when you allow it in TIA
Portal, and only for data blocks with fixed addresses:

1. In the CPU's properties, go to *Protection & Security > Connection mechanisms* and tick *Permit access with
   PUT/GET communication from remote partner*.
2. In each data block you want to read, open *Properties > Attributes* and switch off *Optimized block access*,
   then compile. The DB now shows an *Offset* column: those are the byte numbers to use (`DB1.DBD4` is offset 4.0).
3. Download to the PLC, check that your computer can reach it (`ping 192.168.0.1`), and start by **reading** one
   value you know. Only write once reading works, and never write to a running machine without knowing what the
   address does.

S7-300 and S7-400 CPUs need none of this; use their rack and slot.

## Errors

Everything that goes wrong is a normal BranLang error that `try`/`catch` can catch, in plain English:

```
The PLC answered 'address out of range' for DB1.DBD40: it is past the end of data block DB1. On an S7-1200/1500 this also happens when the data block uses optimized block access: switch that off in the block's properties.
The PLC answered 'object does not exist' for DB3.DBW0: there is no data block DB3 in the PLC.
The PLC refused the request: PUT/GET access is not enabled on the PLC. In TIA Portal, open the CPU's properties, go to Protection & Security > Connection mechanisms, tick 'Permit access with PUT/GET communication from remote partner', and download to the PLC.
The PLC at 192.168.0.1:102 did not accept the connection for rack 0, slot 3. Check the rack and slot: rack 0, slot 1 for an S7-1200/1500; rack 0, slot 2 for an S7-300.
The PLC at 192.168.0.1:102 did not answer within 2 seconds.
```

## The simulated PLC

`plc.connect("sim")` is a simulated S7-1200 (rack 0, slot 1, PDU size 480) running a program that controls a
1000 L water tank with an inlet valve, an outlet pump and a heater. It answers the same S7 messages as a real
PLC. Time only moves when you call `plc.step(cpu, seconds)` (one second by default); the PLC scans its program
every 0.1 s, so `plc.step(cpu, 0.5)` runs five scan cycles; other times are rounded to the nearest cycle,
halves up (`plc.step(cpu, 0.25)` runs three, `plc.step(cpu, 0.04)` none). The same program always prints the same values.

| Address | Type | Meaning |
| --- | --- | --- |
| `I0.0` | bool | low level switch: the level is at or below 10 % |
| `I0.1` | bool | high level switch: the level is at or above 90 % |
| `IW64` | int | level from the analog input: 0 to 27648 for 0 to 100 % |
| `IW66` | int | temperature from the analog input: 0 to 27648 for 0 to 100 C |
| `Q0.0` | bool | inlet valve (20 L/s) |
| `Q0.1` | bool | outlet pump (12 L/s) |
| `Q0.2` | bool | heater (0.2 C/s) |
| `Q0.3` | bool | alarm lamp (high or low level) |
| `M0.0` | bool | HMI: automatic level control |
| `M0.1` | bool | HMI: drain (run the outlet pump) |
| `M0.2` | bool | HMI: heating on (the thermostat keeps the temperature setpoint) |
| `M0.3` | bool | HMI: open the inlet valve by hand (when automatic is off) |
| `DB1.DBD0` | real | high level setpoint, % (80.0): automatic control closes the inlet here |
| `DB1.DBD4` | real | low level setpoint, % (60.0): automatic control opens the inlet here |
| `DB1.DBD8` | real | temperature setpoint, C (40.0) |
| `DB1.DBD12` | real | level, % (starts at 40.0) |
| `DB1.DBD16` | real | temperature, C (starts at 15.0) |
| `DB1.DBD20` | real | volume, L |
| `DB1.DBW24` | int | how many times the inlet valve opened |
| `DB1.DBD28` | dint | scan cycles so far (tenths of a second) |
| `DB1.DBX32.0` | bool | high level alarm |
| `DB1.DBX32.1` | bool | low level alarm |
| `DB2` | | 64 bytes of free memory (`DB2.DBB0` to `DB2.DBB63`) to practise writing |

The program, every scan: the inlet valve opens when the level is at or below the low setpoint and closes at the
high setpoint (in automatic mode), or follows `M0.3` (by hand); the high level switch always closes it. The
outlet pump runs while `M0.1` is on and the low level switch is off. The heater keeps the temperature between
the setpoint minus 0.5 C and the setpoint while `M0.2` is on, and never heats an almost empty tank. The tank
slowly cools towards 15 C.

The memory is as big as it is on a small PLC: inputs `I0` to `I127`, outputs `Q0` to `Q127`, merkers `M0` to
`M255`, `DB1` 40 bytes and `DB2` 64 bytes; other data blocks do not exist. As in a real PLC, the program writes
its outputs (`Q0.0` to `Q0.3`), the inputs it uses (`I0.0`, `I0.1`, `IW64`, `IW66`) and the measured values in `DB1` again every scan, so writing those from BranLang only
lasts until the next scan; an HMI writes merkers and setpoints instead.

See `examples/tank_control.bl` (automatic control, plotted) and `examples/plc_tags.bl` (tags, the thermostat
and a live chart with `monitor`).

## All functions

| Function | Does |
| --- | --- |
| `plc.connect(target, options)` | Connect to `"sim"` or a PLC's address; gives a device. |
| `plc.close(device)` | Close it (also `plc.disconnect`). |
| `plc.read(device, address, type)` | One value; the type can be left out for bits and bytes. address can be a tag. |
| `plc.write(device, address, value, type)` | Write one value. address can be a tag. |
| `plc.read_bytes(device, address, count)` | count raw bytes from a first byte, as an array. |
| `plc.write_bytes(device, address, values)` | Write an array of raw bytes. |
| `plc.tag(name, address, type)` | A named address with its type. |
| `plc.read_tags(device, tags)` | Read many tags at once; gives an object of values by name. |
| `plc.write_tags(device, tags, values)` | Write tags by name from an object. |
| `plc.step(device, seconds)` | Run the simulated PLC; gives the simulated time in seconds. |

## What is supported

The extension uses the S7comm functions Setup Communication, Read Var and Write Var, which every S7 CPU with
S7comm (PUT/GET) access understands. It does not list or upload blocks, read the CPU state or diagnostics, use
timers or counters, log in to a password-protected CPU, or speak the newer S7comm-plus protocol (S7-1200/1500
access without PUT/GET). The protocol is written with the Python standard library; nothing needs to be installed.

## Safety

The extension declares the `network` and `hardware` capabilities, so the web playground (safe mode) does not load
it unless the server allows them; even then only the simulated PLC can be used. On your own computer, a program
can write to real machines: test with the simulator first.
