# modbus: talk to PLCs and instruments

Modbus is the most common way to read and write values in PLCs, drives, power meters and sensors.
This extension is a Modbus **client** (the "master"): your BranLang program asks, the device answers.
It speaks **Modbus TCP** (over the network) and **Modbus RTU** (over an RS-485/RS-232 serial line), and it
comes with a **simulated device** so you can practise without any hardware.

```branlang
import "modbus"
mem tank = modbus.connect("sim")
show(modbus.read_inputs(tank, 0, 2))      # [400, 197]   (level 40.0 %, water 19.7 C)
modbus.write_coil(tank, 0, true)          # switch the pump on
modbus.step(tank, 10)                     # let the simulated tank run for 10 seconds
show(modbus.read_inputs(tank, 0)[0] / 10) # 54.0
modbus.close(tank)
```

## The four kinds of data

A Modbus device keeps its values in four tables. Each table has its own addresses, starting at 0.

| Table | Holds | You can | Read with | Write with | PLC numbers |
| --- | --- | --- | --- | --- | --- |
| Coils | on/off outputs (a pump, a valve, a relay) | read and write | `read_coils` | `write_coil`, `write_coils` | 00001-09999 |
| Discrete inputs | on/off inputs (a switch, an alarm contact) | only read | `read_discrete` | - | 10001-19999 |
| Input registers | measurements (a level, a temperature) | only read | `read_inputs` | - | 30001-39999 |
| Holding registers | settings and values (a setpoint, a speed) | read and write | `read_registers` | `write_register`, `write_registers` | 40001-49999 |

A register is one 16-bit whole number from 0 to 65535. Devices often send a scaled value (235 for 23.5 C, check
the device's manual), and use two registers for a 32-bit float: `modbus.to_float([r1, r2])` turns them into a
number, and `modbus.from_float(x)` gives the two registers to write. A register that holds a negative number
(a temperature below zero) is read with `modbus.to_signed(value)`: 65535 is -1.

## Addresses: 0-based, not 40001

Every function here takes the **0-based address that is sent in the Modbus message**. Manuals and PLC software
often print **register numbers** instead, which start at 1 and have the table in front: holding register
**40001** is address **0**, 40100 is address 99, input register 30001 is address 0, coil 1 is address 0.
`modbus.address_of(40001)` does the conversion for you (also `modbus.address`):

```
mem setpoint = modbus.read_registers(plc, modbus.address_of(40010))[0]   # address 9
```

If you read the wrong thing, try the address one lower or one higher: this "off by one" is the most common Modbus mistake.

## Connecting

```
mem sim  = modbus.connect("sim")                                  # the simulated tank
mem plc  = modbus.connect("192.168.0.10")                         # Modbus TCP, port 502
mem plc2 = modbus.connect("tcp://192.168.0.11:5020", {"unit": 1, "timeout": 2})
mem rtu  = modbus.connect("rtu:COM3", {"unit": 5, "baud": 19200, "parity": "E"})   # or "rtu:/dev/ttyUSB0"
```

| Option | Default | Meaning |
| --- | --- | --- |
| `unit` | 1 | The unit (slave) id of the device. On RTU every device on the line has its own; over TCP it is usually 1 (or 255), or the RTU device behind a gateway. 0 is a broadcast: writes only, no answer. |
| `timeout` | 1 | Seconds to wait for an answer. |
| `baud`, `parity`, `stopbits` | 9600, `"N"`, 1 | RTU only: must match the device's settings exactly. Parity is `"N"`, `"E"` or `"O"`. |
| `seed` | 0 | Simulator only: another seed gives other (repeatable) temperature noise. |

The device is an object you can look at: `show(plc)` prints its kind, target, unit and whether it is open. You can
change `plc.unit` to talk to another unit over the same connection (for example through a TCP-to-RTU gateway).
Call `modbus.close(plc)` (also `modbus.disconnect`) when you are done.

**Connecting to a real PLC**

1. Find the PLC's IP address and make sure your computer is on the same network (`ping 192.168.0.10`).
2. Enable the Modbus TCP server in the PLC software, and note the unit id and the register map (which
   addresses hold what, and their scaling).
3. Start by **reading** one register you know. Only write once reading works, and never write to a running
   machine without knowing what the register does.

For RTU you need a USB-to-RS-485 adapter and the Python package pyserial (`pip install pyserial`). If BranLang
says the device did not answer, check the unit id, the A/B wires, the baud rate and the parity first.

## Errors

Everything that goes wrong is a normal BranLang error that `try`/`catch` can catch, in plain English:

```
The device answered with Modbus exception 2: illegal data address (register 40101 does not exist on unit 1).
The Modbus device at 192.168.0.10:502 did not answer within 1 second.
The answer from the device on COM3 had a bad checksum (CRC), so it was ignored. Check the wiring, baud rate and parity.
```

Exception 1 means the device does not support that kind of request, 2 that the address does not exist, 3 that the
value is not allowed, 4 that the device failed while doing it.

## The simulated tank

`modbus.connect("sim")` is a small water tank with a pump, a drain valve and a level controller. Time only moves
when you call `modbus.step(tank, seconds)` (one second by default), so the same program always prints the same
values. It works in the web playground too, where real devices are turned off.

| Address | Holding registers (read/write) | Input registers (read only) | Coils (read/write) | Discrete inputs (read only) |
| --- | --- | --- | --- | --- |
| 0 | level setpoint, 0.1 % (750) | tank level, 0.1 % | pump on | high level alarm |
| 1 | pump speed, % (80) | water temperature, 0.1 C | drain valve open | low level alarm |
| 2 | high alarm level, 0.1 % (900) | outdoor temperature, 0.1 C, signed | automatic level control | pump running |
| 3 | low alarm level, 0.1 % (100) | seconds simulated | | |
| 4-5 | free memory | tank level in %, 32-bit float | | |

The tank has addresses 0 to 99 in each table; reading past them gives exception 2. Writing a setpoint above
1000 or a pump speed above 100 gives exception 3. The pump fills 2 % per second at full speed, 0.2 % per second is
always used, and the open drain valve empties 0.6 % per second instead. With automatic control on, the pump fills
the tank to the setpoint and starts again when the level is 5 % below it.

See `examples/tank_level.bl` (watch and plot the level) and `examples/read_plc.bl` (every kind of data).

## All functions

| Function | Does |
| --- | --- |
| `modbus.connect(target, options)` | Connect to `"sim"`, a TCP address or `"rtu:PORT"`; gives a device. |
| `modbus.close(device)` | Close it (also `modbus.disconnect`). |
| `modbus.read_registers(device, address, count)` | Holding registers (also `modbus.read_holding`). count is optional (default 1); always gives an array. |
| `modbus.read_inputs(device, address, count)` | Input registers (also `modbus.read_input_registers`). |
| `modbus.read_coils(device, address, count)` | Coils, as true/false. |
| `modbus.read_discrete(device, address, count)` | Discrete inputs, as true/false (also `modbus.read_discrete_inputs`). |
| `modbus.write_register(device, address, value)` | One holding register (also `modbus.write_holding`). |
| `modbus.write_registers(device, address, values)` | Several holding registers. |
| `modbus.write_coil(device, address, on)` | One coil. |
| `modbus.write_coils(device, address, values)` | Several coils. |
| `modbus.step(device, seconds)` | Run the simulated tank; gives the simulated time. |
| `modbus.to_float(registers, order)` / `modbus.from_float(x, order)` | 32-bit floats in two registers; order `"big"` (default) or `"little"`. |
| `modbus.to_signed(value)` | A register as a signed 16-bit number. |
| `modbus.address_of(number)` | 40001-style number to 0-based address (also `modbus.address`). |

## Safety

The extension declares the `network` and `hardware` capabilities, so the web playground (safe mode) does not load
it unless the server allows them; even then only the simulated device can be used. On your own computer, a
program can write to real machines: test with the simulator first.

The protocol is written with the Python standard library; only RTU over a real serial port needs pyserial.
