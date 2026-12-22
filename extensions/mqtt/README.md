# mqtt: talk to IoT devices through a broker

MQTT is the most common way for sensors, gateways and small controllers to share values over a network.
Devices do not talk to each other directly: each one connects to a **broker**, **publishes** messages on
**topics** (like `plant/tank/level`), and **subscribes** to the topics it wants to hear about.

This extension is an MQTT 3.1.1 **client**. It comes with a **simulated broker** that has a small plant on it,
so you can practise without a network or any devices.

```branlang
import "mqtt"
mem client = mqtt.connect("sim")
mqtt.subscribe(client, "plant/#")
show(mqtt.receive(client).topic)              // plant/status   (a retained message)
mqtt.publish(client, "plant/pump/set", "on")  // switch the simulated pump on
mqtt.step(client, 10)                         // let the simulated plant run for 10 seconds
show(mqtt.latest(client, "plant/tank/level")) # 58.0
mqtt.close(client)
```

It uses only Python's standard library. It declares the `network` capability, so it is turned off in the web
IDE's safe mode (the playground on a shared server).

## Connecting

```
mem sim    = mqtt.connect("sim")                                       // the simulated broker
mem broker = mqtt.connect("192.168.0.20")                              // port 1883
mem other  = mqtt.connect("mqtt://broker.local:1884", {"client_id": "lab-pc", "timeout": 2})
mem secure = mqtt.connect("192.168.0.20", {"username": "lab", "password": "secret"})
```

| Option | Default | Meaning |
| --- | --- | --- |
| `client_id` | `"branlang-"` and 8 random letters (`"branlang"` on the simulator) | The name the broker knows this client by. Two clients with the same id push each other off the broker. |
| `username`, `password` | none | For brokers that need a login. A password needs a username too. |
| `keepalive` | 60 | Seconds; while an mqtt call runs, the client sends a small "ping" when it has been quiet for half this time, so the broker knows it is still there. A program that makes no mqtt call for 1.5 times this long (a long `wait`, say) is dropped by the broker; raise it or set 0 to turn it off. |
| `timeout` | 5 | Seconds to wait for the broker to answer a connection, a subscription or a QoS 1 message. |
| `seed` | 0 | Simulator only: another seed gives other noise on the temperature. |

Not supported yet: TLS (`mqtts://`, port 8883), MQTT over WebSockets, QoS 2, MQTT 5 and "last will" messages.
The connection uses a clean session, so the broker keeps nothing for the client between connections.

## Topics, filters and wildcards

A topic is text with levels split by `/`, like `building/2/room-14/temperature`. When you **subscribe** you
give a **filter**, which may use two wildcards:

- `+` matches exactly one level: `building/+/room-14/temperature`
- `#` matches all the levels that follow, and must be last: `building/2/#` (it also matches `building/2`)

`mqtt.matches(filter, topic)` tells you whether a filter matches a topic. Topics that start with `$` (like the
broker's own `$SYS/...` statistics) are only matched by filters that start with `$` too.

## Sending and receiving

`mqtt.publish(client, topic, message, options)` (also `mqtt.send`) sends a message. Text is sent as it is;
a number or true/false as its text; an array or object as JSON. `null` sends an empty message.

| Option | Meaning |
| --- | --- |
| `qos` | 0 (the default): sent once, no answer. 1: the broker confirms it, and `publish` waits for that. |
| `retain` | `true`: the broker keeps this message and gives it to everyone who subscribes later. Publish `null` with `retain` to remove it. |

`mqtt.subscribe(client, filter, qos)` (also `mqtt.listen`) starts receiving; it gives the QoS the broker
granted. `mqtt.unsubscribe(client, filter)` stops. Messages wait in the client until you take them:

- `mqtt.receive(client, seconds)` gives the next message, waiting up to `seconds` (default 1); `null` if none came.
- `mqtt.messages(client)` gives all the waiting messages as an array, without waiting.
- `mqtt.latest(client, topic)` gives the value of the last message seen on that topic (or `null`), and leaves the
  messages waiting. Without a topic it gives an object of every topic's last value.

A message is an object:

| Field | Meaning |
| --- | --- |
| `topic` | The topic it was published on. |
| `payload` | The message as text. |
| `value` | The message as a value: a number (`"21.5"` gives 21.5), true/false, an object or array (JSON), or else the text. |
| `qos` | 0 or 1. |
| `retain` | `true` if the broker kept it from before you subscribed. |

The client keeps at most 10000 waiting messages; when more arrive, the oldest are dropped and the client's
`dropped` field counts them. Take messages often, or subscribe to fewer topics.

In the web IDE, the Stop button also ends a `mqtt.receive` that is waiting.

## The simulated broker

`mqtt.connect("sim")` gives a broker inside BranLang with a water tank and a pump on it. It publishes these
topics, all retained, so you get their values as soon as you subscribe:

| Topic | Message |
| --- | --- |
| `plant/status` | `online` |
| `plant/tank/level` | the level in %, every simulated second (starts at 40) |
| `plant/tank/temperature` | the water temperature in C, every simulated second |
| `plant/pump/state` | `on` or `off`, at the start and whenever it changes |

Publish `on` or `off` to `plant/pump/set` to switch the pump. The pump fills 2 % a second, and 0.2 % a second
is used. Time moves only when you call `mqtt.step(client, seconds)`, or while `mqtt.receive` waits (one simulated
second at a time), so a program runs the same way every time. Your own messages go through the simulated broker
too, so you receive them if you subscribed to their topic.

## Charting a topic live

Feed an MQTT topic into a `monitor` chart: `examples/tank_over_mqtt.bl` switches the pump from the level and
charts it. With a real broker the loop is the same without `mqtt.step`, for example:

```
mqtt.subscribe(client, "plant/tank/level")
monitor.watch(chart, fn(t) => mqtt.latest(client, "plant/tank/level"), {"rate": 2, "duration": 60, "real_time": true})
```

## Tests

`tests/*.bl` run on both engines with the simulator. `tests/check_mqtt.py` checks the protocol against a small
MQTT broker it starts on this computer: QoS 0 and 1, retained messages, wildcards, keepalive pings, refused
logins and subscriptions, the broker going away, the Stop button, and safe mode.
