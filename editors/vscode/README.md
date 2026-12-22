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

The extension needs VS Code 1.75 or newer.

### Install a .vsix file (recommended)

Install a `branlang-<version>.vsix` package from the command line:

```bash
code --install-extension branlang-0.7.0.vsix
```

or in VS Code: Extensions view, `...` menu, **Install from VSIX...**.

To build the `.vsix` yourself (this needs Node.js and downloads the packaging tool once; nothing else in BranLang
needs it):

```bash
cd editors/vscode
npx @vscode/vsce package
```

`vsce` may ask you to confirm a missing licence file; answer `y`.

### Copy the folder (no tools needed)

Copy this folder into your VS Code extensions folder. VS Code names extension folders
`<publisher>.<name>-<version>`, so call it `branlang.branlang-<version>` (the version is in `package.json`):

```bash
# macOS and Linux
cp -r editors/vscode ~/.vscode/extensions/branlang.branlang-0.7.0
```

```powershell
# Windows (PowerShell)
Copy-Item -Recurse editors\vscode "$env:USERPROFILE\.vscode\extensions\branlang.branlang-0.7.0"
```

Then restart VS Code, or run **Developer: Reload Window** from the Command Palette. Since version 1.74, VS Code
keeps a list of installed extensions (`extensions.json` in that folder), so a copied folder may only show up after a
reload. To update it, delete the old `branlang.branlang-*` folder and copy the new one.

## Indentation: spaces only

BranLang counts only spaces as indentation; a tab at the start of a line is an error. The extension therefore sets
`editor.insertSpaces` (with `editor.tabSize` 4 and `editor.detectIndentation` off) for `.bl` files, so the Tab key and
the snippets insert spaces. If you override these settings for BranLang, keep `insertSpaces` on.

## For BranLang developers

The keyword, built-in and module lists in `syntaxes/branlang.tmLanguage.json` and the `version` in
`package.json` are generated from the language itself (`branlang/lexer.py`, `branlang/natives.py`,
`stdlib.MODULE_NAMES`, the bundled extensions and `branlang/version.py`). After changing any of those, or after editing the grammar by hand, run
from the repository root:

```bash
python tools/gen_vscode_grammar.py
```

`tests/check_vscode.py` (part of `python run_tests.py`) fails when the grammar is out of date, when a lexer
keyword is not highlighted, when a regular expression does not compile, when sample lines are highlighted
wrongly, or when a snippet is not valid BranLang.
