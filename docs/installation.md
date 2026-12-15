# Installation

## Standalone binary (no Python required)

Pre-built binaries are attached to every [GitHub Release](https://github.com/ColinMoldenhauer/juxt/releases).
Download the archive for your platform, extract it, and run — no Python or pip needed.

| Platform | File | Run |
|---|---|---|
| Windows (x86_64) | `juxt-windows-x86_64.zip` | Extract, then double-click `juxt\juxt.exe` or run it from a command prompt |
| Linux (x86_64) | `juxt-linux-x86_64.zip` | Extract, then `./juxt/juxt path/to/config.yaml` |
| Linux (arm64) | `juxt-linux-arm64.zip` | Extract, then `./juxt/juxt path/to/config.yaml` |
| macOS (Apple Silicon) | `juxt-macos-arm64.zip` | Extract, then `open juxt.app` |
| macOS (Intel) | `juxt-macos-x86_64.zip` | Extract, then `open juxt.app` |

**Linux only:** the binaries are built against glibc 2.35, so they run on Ubuntu 22.04,
Linux Mint 21, Debian 12 and anything newer. On older distros, install via pip instead.
Windows on ARM runs the x86_64 build under emulation.

**macOS only:** macOS Gatekeeper will block the unsigned app on first launch.
Right-click the app → Open → Open to bypass, or run once from the terminal:
```
xattr -cr juxt.app && open juxt.app
```

SSH support (remote image directories) is included in all binaries.

---

## Requirements (pip install)

- Python 3.10 or newer
- A working Qt installation is bundled with PySide6 — no separate Qt install needed

## Standard install

```bash
pip install juxt
```

This installs juxt and its three runtime dependencies: **PySide6** (the Qt GUI toolkit), **PyYAML** (config parsing) and **paramiko** (SSH, for [remote image directories](remote.md)).

## Optional: tesseract for reading tick labels

`:graph-autorange` reads the numbers at the ticks of a plot with [tesseract](https://github.com/tesseract-ocr/tesseract), which juxt looks for on `PATH` when the command runs. Nothing else needs it, and juxt says so when it is missing.

| Platform | Install |
|---|---|
| Debian / Ubuntu | `sudo apt install tesseract-ocr` |
| macOS | `brew install tesseract` |
| Windows | `choco install tesseract`, or the [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki); add its folder to `PATH` |
| conda | `conda install -c conda-forge tesseract` |

## Development install

Clone the repo and install in editable mode:

```bash
git clone https://github.com/ColinMoldenhauer/juxt
cd juxt
pip install -e ".[docs,test]"
```

The `docs` extra installs `mkdocs-material` and `mkdocs-include-markdown-plugin` so you can build the documentation locally:

```bash
mkdocs serve   # live-reloading local preview
mkdocs build   # build static site to site/
```

## Shell completion (bash / zsh)

Add one line to `~/.bashrc`:

```bash
eval "$(juxt --bash-completion)"
```

zsh can reuse the same function through `bashcompinit`:

```zsh
autoload -U bashcompinit && bashcompinit
eval "$(juxt --bash-completion)"
```

Use the `juxt` command itself, as above, and completion follows whichever juxt is on your `PATH` — pip install, standalone binary, or virtualenv. `pip install juxt` additionally installs `juxt-complete`, a helper that never imports Qt and so answers a Tab press in milliseconds; the completion function prefers it whenever it is on `PATH` and falls back to `juxt --complete-words` otherwise.

Completion covers the command-line options and the `PATH` argument — and paths complete with `{placeholders}` left in place, the same way the `:pattern` command bar inside the app does:

```
$ juxt plots/<TAB>
ASCAT/  SMAP/  SMOS/

$ juxt plots/{sensor}/2<TAB>          # every sensor directory at once
plots/{sensor}/2024-03-15.png  plots/{sensor}/2024-03-16.png
```

Braces need no quoting to stay braces (bash and zsh only expand them when they contain a comma or a range), but quote the template anyway once it has two or more placeholders and options follow it. Bash 5.1 takes an unquoted `a{b}/{c}` for the start of a new command and stops completing juxt after it, so `--sensor ⇥` does nothing. Completion works inside the open quote, so start with `juxt "plots/` and close the quote when the template is done.

Once the template is typed, `--NAME` pins complete as well: the placeholders are offered as flags, and `--sensor ` lists the values found on disk, narrowed by any pins already on the line (`--sensor SMOS --model ` shows only the models that exist for SMOS, and a pattern pin such as `--sensor 'S*'` narrows the same way). `Tab` on a pattern pin keeps the pattern and closes the word when it matches something, and does nothing when it matches nothing. It does not list the matches: bash would replace the pattern with the prefix they share. `--axis-h`, `--axis-v` and `--grid` complete placeholder names; `--grid-values` completes the values of the `--grid` axis. Looking values up scans the filesystem the way startup does, but it is cut off after 0.5 seconds (set `JUXT_COMPLETE_TIMEOUT` to change this), so a slow share costs a missed completion rather than a frozen prompt.

<!-- regenerate with scripts/record_demo.sh --scene completion -->
![Building a template with Tab, then pinning values](assets/demo-cli-completion.gif)

**ble.sh** users are covered too. ble.sh reimplements completion and reads a `{placeholder}` as a brace expansion, so the word it hands to a normal completion function has lost its braces and every candidate gets filtered away again. The snippet therefore also registers a native ble.sh hook, which sees the word as you typed it. Nothing extra to configure, but the `eval` line has to run after ble.sh is loaded.

Remote `host:/path` arguments are not completed at the shell — that needs a live SFTP session, so use `:pattern` inside the app instead.

If juxt lives in a virtualenv you do not activate, point `JUXT_COMPLETE` at its helper and the function will use it wherever you are:

```bash
export JUXT_COMPLETE=~/env/juxt/bin/juxt-complete
eval "$(juxt-complete --bash)"
```

When nothing usable is found — no juxt on `PATH`, or a version too old to know the flag — the function falls back to plain filename completion rather than swallowing the keypress.

## Debugging / logging

juxt uses Python's standard `logging` module. To enable diagnostic output, set the `JUXT_LOG_LEVEL` environment variable before launching:

```bash
JUXT_LOG_LEVEL=DEBUG juxt /path/to/plots/   # Linux / macOS
$env:JUXT_LOG_LEVEL="DEBUG"; juxt ...       # PowerShell
```

Valid values are `DEBUG`, `INFO`, `WARNING` (default), `ERROR`, and `CRITICAL`. To capture output to a file as well, set `JUXT_LOG_FILE`:

```bash
JUXT_LOG_LEVEL=DEBUG JUXT_LOG_FILE=juxt.log juxt /path/to/plots/
```

---

## Verifying the install

```bash
juxt --help
```

You should see the usage box. To open the bundled sample config immediately:

```bash
git clone https://github.com/ColinMoldenhauer/juxt
cd juxt
juxt examples/sample_config.yaml
```
