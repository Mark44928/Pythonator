# Pythonator

[![CI](https://github.com/Mark44928/Pythonator/actions/workflows/ci.yml/badge.svg)](https://github.com/Mark44928/Pythonator/actions/workflows/ci.yml)
[![Pages](https://github.com/Mark44928/Pythonator/actions/workflows/pages.yml/badge.svg)](https://github.com/Mark44928/Pythonator/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Dependency-free Python rewrite of Plusalator — Qalculate-style calculator REPL and `--eval` CLI. Pure stdlib.**

Implicit multiplication, percent postfix, factorial, hex/bin/oct, user functions, constants, angle units, memory, plots, and more. No `eval()`. No dependencies.

<!-- screenshots -->

## Screenshots

![Pythonator docs (live site)](docs/screenshot-web.png)

![Pythonator REPL](docs/screenshot-term.png)

## Quick start

```bash
git clone https://github.com/Mark44928/Pythonator.git
cd Pythonator
bash install.sh
pythonator
```

Or without installing:

```bash
python -m pythonator
```

Headless:

```bash
pythonator --eval "2+3*4"
pythonator --eval "sqrt(16)"
pythonator --eval "200+10%"
pythonator --convert 5 km mi
```

## Screenshots

<img src="docs/screenshot-cli.png" width="640" alt="Pythonator CLI screenshot">

| REPL and stats | Hex/scientific modes + memory | Multi-curve plot |
|---|---|---|
| ![Pythonator REPL](docs/screenshot-repl.png) | ![Pythonator modes](docs/screenshot-modes.png) | ![Pythonator plot](docs/screenshot-plot.png) |

## Related Mark44928 projects

- [Plusalator](https://github.com/Mark44928/Plusalator) — the original C++17 implementation
- [CalculaHTML](https://github.com/Mark44928/CalculaHTML) — offline browser calculator
- [Solvamath](https://github.com/Mark44928/Solvamath) — terminal math puzzle game
- [plusafetch](https://github.com/Mark44928/plusafetch) — fast C++23 system fetch
- [Greenit](https://github.com/Mark44928/Greenit) · [Bluney](https://github.com/Mark44928/Bluney) · [Yellen](https://github.com/Mark44928/Yellen) — theme families
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)

## License

MIT.

---

<div align="center">
<img width="100%" src="https://api.star-history.com/svg?repos=Mark44928/Pythonator&type=Date" alt="Star history" />
</div>
