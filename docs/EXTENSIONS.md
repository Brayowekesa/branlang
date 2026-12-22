# BranLang Extensions

Extensions add modules to BranLang without changing the language: instruments, Modbus, sensors, control
systems and so on. A program loads one exactly like a built-in module:

```branlang
import "sensor"
mem probe = sensor.simulated("temperature", 7)
show(sensor.read(probe), sensor.unit(probe))     # 21.88 C
```

This guide covers using extensions, writing one, testing it and installing it. How the loader works inside is
in [ARCHITECTURE.md](../ARCHITECTURE.md) section 6.

## Where `import "name"` looks

`import "name"` (without `.bl`) looks in this order and uses the first match:

1. the built-in modules: `math`, `solve`, `stats`, `matrix`, `plot`, `eng`, `genz`;
2. extensions that come with BranLang, in the `extensions/` folder of the BranLang repository (inside the
   `branlang` package, in `branlang/_data/extensions/`, when BranLang is installed with pip);
3. extensions you installed, in `~/.branlang/extensions/` (set `BRANLANG_HOME` to use another folder than `~/.branlang`).

So an installed extension can never replace a built-in module or a bundled extension. Folders whose names start
with `_` or `.` are ignored. If nothing matches, the error lists what is available.

`import "file.bl"` still runs a BranLang file next to your program. If the file is not there, BranLang also looks
in `~/.branlang/libs/`, where `python branpkg.py install file.bl` puts libraries.

## Managing extensions: `branpkg`

With BranLang installed by pip, the command is `branpkg` (for example `branpkg list`); in a checkout of the
repository it is `python branpkg.py`, as below.

```bash
python branpkg.py list                            # bundled and installed extensions and libraries
python branpkg.py info sensor                     # details and functions of one extension
python branpkg.py install path/to/my_device       # install from a folder
python branpkg.py install https://github.com/someone/branlang-modbus.git   # or from git (https:// or git@)
python branpkg.py install shapes.bl               # install a .bl library
python branpkg.py install path/to/my_device --force   # replace an installed one
python branpkg.py remove my_device                # remove an installed extension (or: remove shapes.bl)
python branpkg.py new my_device                   # start a new extension from the template, in ./my_device
python branpkg.py new my_device --dir ~/projects  # ... in ~/projects/my_device
python branpkg.py test my_device                  # run its tests on both engines, and its examples
python branpkg.py --help
```

`install` checks the manifest and copies the folder; it never runs code from the package. A git URL is cloned
with `git clone --depth 1` into a temporary folder first (git must be installed). Only `https://` and `git@`
URLs are accepted. If the extension needs Python packages that are missing, `install` prints the
`pip install ...` command to run; it does not install them itself. Names of built-in modules and bundled
extensions are refused, and so are packages that contain symbolic links.

## Writing an extension

Start from the template:

```bash
python branpkg.py new my_device
```

This copies `extensions/sensor/` (a simulated sensor) and renames it. An extension is a folder named after it:

```
my_device/
  extension.json      the manifest
  extension.py        def build(ctx): ...
  tests/              golden tests: *.bl with *.out (or *.err for an expected error)
  examples/           programs that must run without errors
```

### The name

Small letters, digits and `_`, starting with a letter (`^[a-z][a-z0-9_]*$`), and the same as the folder name.
It cannot be the name of a built-in module, a keyword or a built-in function.

### `extension.json`

```json
{
  "name": "my_device",
  "version": "0.1.0",
  "description": "One line about what it does.",
  "capabilities": [],
  "requires": [],
  "aliases": {"measure": "read"},
  "reference": [
    {"call": "my_device.read(device)", "about": "The next reading.", "aka": ["my_device.measure(device)"]}
  ]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | The extension's name, as above. |
| `version` | yes | A version number in quotes, like `"0.1.0"`. |
| `description` | no | One line, shown by `branpkg list` and in the cheat sheet. |
| `capabilities` | no | What it can reach: any of `"files"`, `"network"`, `"hardware"`. Empty for pure computation. |
| `requires` | no | Python packages it needs, by pip name. When the import name differs, write `"pip name:import name"`, like `"pyserial:serial"`. |
| `aliases` | no | Extra names for members, `{"plain_name": "member"}`, like the stdlib's plain-English names. |
| `reference` | no | Cheat-sheet entries: `call` (starts with `name.`), `about` (one short line), optional `aka` (other names). |

When something is wrong, BranLang says exactly what, for example
`extension.json of the 'my_device' extension: unknown capability 'internet'. Capabilities are: files, network, hardware.`

### `extension.py`

It has the same contract as a stdlib module:

```python
def build(ctx):
    def read(args):
        if len(args) != 1:
            raise ctx.Error("my_device.read(device) takes one device.")
        ...
        return 21.5

    return {"read": read, "max_rate": 100}
```

- `build(ctx)` returns a dict of members: values (numbers, text, lists, dicts) or Python functions. A function
  takes one argument, the list of the BranLang arguments.
- `ctx.Error("message")` is the error to raise: `try`/`catch` can catch it, and the message should be plain
  English. Never let a raw Python exception reach the user; check the arguments yourself.
- `ctx.call(fn, args)` calls a BranLang function value (for callbacks; also from a thread the extension starts, but the web IDE's page does not get what such a thread shows or plots), `ctx.is_callable(v)` checks for one.
- `ctx.extension_dir` is the extension's folder (for data files that ship with it).
- `ctx.safe_mode` is true when the program runs in the web playground's safe mode.
- The folder is loaded as a Python package with its own unique name, so `extension.py` can use helper files
  next to it with relative imports (`from . import _helpers`). Two extensions never clash.
- Use only the Python standard library, plus the packages listed in `requires`. BranLang checks that those
  are installed before it runs `extension.py`, and otherwise tells the user the `pip install` command.
- If importing or building fails with a Python error, the user sees
  `The 'my_device' extension failed to load: its extension.py raised a Python KeyError. ...`
  Run `python branpkg.py test my_device` to find the problem.
- If a member raises a Python error that BranLang has no words for (an `ImportError`, `KeyError`, `OSError`, ...)
  while the program runs, the user sees `my_device.read() failed: the code of the 'my_device' extension raised a
  Python KeyError. ...` with the line number, and `try`/`catch` can catch it. Catch such errors yourself and raise
  `ctx.Error` with a message that says what to do.

Both engines (the VM and the AST interpreter) load the extension the same way, so an extension works in both
without doing anything special.

**Using BranLang's own Python modules.** BranLang's code is one Python package, `branlang`. An extension that
needs more than `ctx` imports from it:

```python
from branlang import stdlib                   # stdlib.emit_live, stdlib.is_safe_mode, stdlib.sleep_until, ...
from branlang.common import BranError, to_text  # to_text(value): a value as BranLang prints it
from branlang.stdlib import plot              # a stdlib module's Python code
```

Extensions written for BranLang 0.6 and earlier, when these were top-level modules, import the old names
(`import stdlib`, `from common import to_text`, `from natives import type_name`, `import extensions`, ...).
Those still work in an extension installed in `~/.branlang/extensions`: inside the extension's own files
(`extension.py`, its helper files, and imports done later inside its functions), an old name gives the same
module as its `branlang.` name (one copy, so state and classes are shared), even if something else with that
name is installed. Nothing outside the extension sees the old names. The limits: only `import` statements and
`__import__()` in the extension's files are mapped, not `importlib.import_module("stdlib")` or code run with
`exec()`; a helper file of your own called like an old name (`common.py`) must be imported relatively
(`from . import common`), since `import common` means BranLang's. New extensions should use the `branlang.` names.

**Live updates in the web IDE.** An extension can update the page while the program runs, the way `monitor`
draws its charts: `stdlib.emit_live(event)` (`from branlang import stdlib`) sends a dict that `json.dumps` can write (it does nothing and
returns `False` outside the IDE's live run, so the CLI is unaffected). Send updates in batches, register a
function that sends the last batch with `stdlib.on_live_finish(flush)`, and in long-running members check
`stdlib.stop_requested()` and then `raise stdlib.LimitError(stdlib.STOPPED_MESSAGE)`, so the IDE's Stop button
works. To wait in real time, call `stdlib.sleep_until(time.monotonic() + seconds)`: it ends the wait on Stop and at
the web playground's time limit. (Loops and BranLang function calls are already stopped by the engines.) The page draws only the events it knows (today `{"type": "monitor", ...}`); feed other extensions'
values into `monitor` with a function of t, like `monitor.watch(chart, fn(t) => my_device.read(d), options)`.

### Capabilities and safe mode

The web playground runs programs in safe mode (ARCHITECTURE.md section 7). There:

- only extensions that come with BranLang are loaded, never ones from `~/.branlang`;
- an extension that declares a capability is refused, with an error that `try`/`catch` can catch:
  `The 'serial' extension uses hardware, which is turned off in the web playground (safe mode).`
  The person running the server can allow capabilities with `BRANLANG_ALLOW_CAPABILITIES`, a comma list such as
  `BRANLANG_ALLOW_CAPABILITIES=network`. It is empty by default.

On your own computer (the CLI and the REPL) every capability is allowed.

Declare every capability the extension can use. An extension that reads files declares `"files"`, one that
opens sockets declares `"network"`, and one that talks to serial ports, USB or PLCs declares `"hardware"`.

### A real device: keep the simulator

Every hardware extension also ships a simulated backend, so its tests and examples run in CI and in the web
playground with no hardware attached. The template shows the shape: a real serial thermometer would

1. declare `"capabilities": ["hardware"]` and `"requires": ["pyserial:serial"]` in `extension.json`;
2. import `serial` inside the function that opens the port;
3. keep the simulator, for example `my_device.connect("sim")` for the fake device and
   `my_device.connect("/dev/ttyUSB0")` for the real one, and refuse real devices when `ctx.safe_mode` is true.

## Testing an extension

Tests work exactly like BranLang's own tests in `tests/`:

- `tests/<name>.bl` is run, and its output must equal `tests/<name>.out`;
- with `tests/<name>.err` instead, the program must stop with an error whose text contains the `.err` file;
- `tests/<name>.in` is fed to `ask()`;
- a first line containing `vm-only` skips the test on the AST engine.

Tests and examples run with the extension's folder as the current folder. Every member (and alias) in the
`reference` list should be used in at least one test; for bundled extensions `tests/check_reference.py` checks this.

```bash
python branpkg.py test path/to/my_device     # both engines, and every examples/*.bl
```

`branpkg test` finds the extension under test first, even if another copy is installed. Bundled extensions
(in `extensions/`) are also tested by `python run_tests.py` and `python run_tests.py --ast`, and their
`reference` entries appear in the web IDE's cheat sheet and in [LANGUAGE.md](LANGUAGE.md).

## Checklist

1. `python branpkg.py new my_device`, then edit `extension.json` and `extension.py`.
2. Plain-English names and error messages; Gen Z names only as extra `aliases`.
3. A `reference` entry for every member, a test that uses each one, and at least one example.
4. The right `capabilities`, and a simulator for anything that needs hardware.
5. `python branpkg.py test my_device` passes; then `python branpkg.py install my_device`.
