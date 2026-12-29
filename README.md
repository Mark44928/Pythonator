# Pythonator

[![CI](https://github.com/Mark44928/Pythonator/actions/workflows/ci.yml/badge.svg)](https://github.com/Mark44928/Pythonator/actions/workflows/ci.yml)
[![Pages](https://github.com/Mark44928/Pythonator/actions/workflows/pages.yml/badge.svg)](https://github.com/Mark44928/Pythonator/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A dependency-free Python rewrite of Plusalator: a Qalculate-style calculator REPL and `--eval` CLI, built on the standard library alone.**

It covers implicit multiplication, percent postfix, factorial, hex/bin/oct, user functions, constants, angle units, memory, statistics (`mean`, `median`, `variance`, `stddev`, `sum`), base conversion (`from_base`), unit conversion, plots and tab completion. There is no `eval()` call and no third-party dependency.

![Pythonator REPL](docs/screenshot-term.png)

## Quick start

```bash
git clone https://github.com/Mark44928/Pythonator.git
cd Pythonator
bash install.sh
pythonator
```

Or skip the install:

```bash
python -m pythonator
```

Headless:

```bash
pythonator --eval "2+3*4"
pythonator --eval "sqrt(16)"
pythonator --eval "200+10%"
pythonator --eval "mean(2, 4, 4, 4, 5)"
pythonator --eval "log(8, 2)"
pythonator --eval "from_base(1010, 2)"
pythonator --convert 5 km mi
pythonator --list-functions
```

## REPL conveniences

- **Tab completion** for built-in functions, variable names and commands.
- **Persistent history** between sessions: ↑/↓ search by prefix, → accepts the ghost suggestion.
- **Help topics**: `help commands`, `help functions`, `help units`, `help examples`.
- **Errors point at the token**: on a syntax error a caret `^` marks the offending character.
- Integers past 2^53 print in scientific notation, so the output never claims precision the stored double does not have.

## TUI edition

One focused Textual screen: a scrollable history of expressions and results, a large result line and an expression input. It ships as an **optional extra**. The engine, REPL and `--eval` stay pure stdlib, and the TUI soft-imports Textual, so a missing install prints a clean hint instead of a traceback.

```bash
pip install 'pythonator[tui]'   # installs Textual (textual>=1.0)
pythonator --tui                 # or: python -m pythonator --tui
```

The TUI runs the same engine as the REPL, so variables, user functions, `ans`, implicit multiplication, percent, angle/mode and the saved theme all behave identically. REPL-only commands (`help`, `units`, `plot`, `table`, memory, tab completion, persistent history) are out of scope here. Type an expression and press Enter.

| Key | Action |
|---|---|
| `Enter` | evaluate the expression |
| `↑` / `↓` | recall the previous / next expression from this session's history |
| `Ctrl+L` | clear the history display (variables and `ans` are kept) |
| `Ctrl+Q` | quit |

`tests/tui_smoke.py` drives the app headlessly and runs as part of `make check`. When Textual is not installed it skips with a notice, so the suite stays green on stdlib-only machines.

## Screenshots

<img src="docs/screenshot-cli.png" width="640" alt="Pythonator CLI screenshot">

| REPL and stats | Hex/scientific modes + memory | Multi-curve plot |
|---|---|---|
| ![Pythonator REPL](docs/screenshot-repl.png) | ![Pythonator modes](docs/screenshot-modes.png) | ![Pythonator plot](docs/screenshot-plot.png) |

## Related Mark44928 projects

- [Plusalator](https://github.com/Mark44928/Plusalator): the original C++17 implementation
- [CalculaHTML](https://github.com/Mark44928/CalculaHTML): offline browser calculator
- [Solvamath](https://github.com/Mark44928/Solvamath): terminal math puzzle game
- [plusafetch](https://github.com/Mark44928/plusafetch): fast C++23 system fetch
- [Greenit](https://github.com/Mark44928/Greenit) · [Bluney](https://github.com/Mark44928/Bluney) · [Yellen](https://github.com/Mark44928/Yellen): theme families
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)

## License

MIT.

---

<div align="center">
<img width="100%" src="https://api.star-history.com/svg?repos=Mark44928/Pythonator&type=Date" alt="Star history" />
</div>
