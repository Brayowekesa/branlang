# BranLang for Visual Studio Code

Editor support for [BranLang](https://github.com/Brayowekesa/branlang), the plain-English language for math,
engineering and plotting. It works on every file ending in `.bl`.

- **Syntax highlighting**: keywords (`mem`, `fn`, `when`, `otherwise`, `loop`, `for ... from ... to`, `try`/`catch`,
  `throw` and its Gen Z spelling `yeet`, ...), comments (`//` and `#`), numbers (`1_000`, `2.5e-3`), strings with
  escapes (`\n`, `\{`), the expressions inside `{...}` in a string, operators, function definitions and calls,
  classes, built-in functions (`len`, `map`, `range`, ...) and modules (`import "plot"`, `plot.show()`).
- **Editing**: `Ctrl+/` comments lines with `//`, brackets and quotes close themselves, the next line is
  indented after a line that ends with `:` (and after `return`, `break`, `continue` or `throw` it goes back a
  level), and blocks fold by indentation.
- **Snippets**: type the prefix and press Tab.

| Prefix | Inserts |
| --- | --- |
| `mem`, `const` | a variable or a constant |
| `show` | `show(...)` |
| `fn`, `lambda` | a function, or `fn(x) => expression` |
| `when`, `whenotherwise`, `whenchain` | `when`, with `otherwise` and `otherwise when` branches |
| `for`, `forstep`, `forin`, `loop` | `for i from 1 to 10:`, with `step`, `for item in items:`, `loop (n < 10):` |
| `try`, `throw` | `try`/`catch`, `throw "message"` |
| `class`, `classchild`, `new` | a class with `init` and a method, a class with a parent, `new Name(...)` |
| `import`, `plot`, `plotline` | `import "module"`, a function chart, a line chart through points |

The extension has no code to run, no npm dependencies and no build step: it is only the files in this folder.

## Install

The extension needs VS Code 1.75 or newer. Pick one of these.

### Copy the folder (no tools needed)

Copy this folder into your VS Code extensions folder, named `branlang-<version>` (the version is in
`package.json`), then restart VS Code:

```bash
# macOS and Linux
cp -r editors/vscode ~/.vscode/extensions/branlang-0.5.0
```

```powershell
# Windows (PowerShell)
Copy-Item -Recurse editors\vscode "$env:USERPROFILE\.vscode\extensions\branlang-0.5.0"
```

To update it, delete the old `branlang-*` folder and copy the new one.

### Install a .vsix file

If you have a `branlang-<version>.vsix` package, install it from the command line:

```bash
code --install-extension branlang-0.5.0.vsix
```

or in VS Code: Extensions view, `...` menu, **Install from VSIX...**.

To build the `.vsix` yourself (optional; this needs Node.js and downloads the packaging tool once):

```bash
cd editors/vscode
npx @vscode/vsce package
```

`vsce` may ask you to confirm a missing licence file; answer `y`.

## For BranLang developers

The keyword, built-in and module lists in `syntaxes/branlang.tmLanguage.json` and the `version` in
`package.json` are generated from the language itself (`lexer.py`, `natives.py`, `stdlib.MODULE_NAMES`, the
bundled extensions and `version.py`). After changing any of those, or after editing the grammar by hand, run
from the repository root:

```bash
python tools/gen_vscode_grammar.py
```

`tests/check_vscode.py` (part of `python run_tests.py`) fails when the grammar is out of date, when a lexer
keyword is not highlighted, when a regular expression does not compile, when sample lines are highlighted
wrongly, or when a snippet is not valid BranLang.
