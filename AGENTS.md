# Pythonator

Python rewrite of Plusalator using only the standard library.

## Invariants

- Core is stdlib-only. The engine, REPL, and `--eval` machine interface use the Python standard library only — no third-party imports on those paths.
- The Textual TUI is an optional extra, not a core dependency. `pythonator/tui.py` imports Textual inside a `try/except ImportError` soft-import guard; `python -m pythonator --tui` prints a clean "install Textual" message and exits non-zero when Textual is absent, and importing `pythonator` or running the REPL never requires Textual.
- Declare the extra in `pyproject.toml` under `[project.optional-dependencies] tui = ["textual>=1.0"]` (house pattern). Keep the core install dependency-free.
- No `eval()` or `exec()` in the engine. Parsing and evaluation are explicit.
- `python -m pythonator --eval "2+3*4"` is the machine interface and must stay stable.
- The TUI calls the existing engine (`eval_statements`/`format_value`); it never reimplements math and never changes engine output, so `tests/test_parity.py` stays green. Live preview uses a scratch copy of the context; only Enter commits state.
- `make check` must run the test suite, a headless CLI smoke test, and the TUI smoke test.
- New numeric functions belong in `pythonator/engine.py`; CLI-only commands belong in `pythonator/__main__.py`.
- `tests/test_parity.py` always checks the shared expression corpus; when `PLUSALATOR_BIN` (or `../Plusalator/plusalator`) exists, it also compares the C++ engine directly.

## Commands

```bash
make check
python -m unittest discover -s tests -q
python -m pythonator --eval "2+3*4"
python -m pythonator --tui          # optional Textual TUI (needs the 'tui' extra)
python tests/tui_smoke.py           # headless TUI smoke test
```

## TUI smoke test

`tests/tui_smoke.py` drives the Textual app headlessly (`async with app.run_test()`) under `unittest` + `asyncio.run`, asserting the engine-computed result, error text, history order, live preview, ghost completion, REPL commands/theme/angle/memory, quit/clear/reset/theme/angle bindings, fluffless toggling, and the soft-import guard. `make check` runs it via `make tui-smoke`. When Textual is not importable the test prints a skip notice and exits 0, so `make check` stays green on stdlib-only installs; with Textual present it runs for real.

TUI commands reuse the existing engine and the helper functions in `pythonator/__main__.py` (`help_text`, `parse_numbers`, `prime_factors`, `explain_text`, `parse_table_spec`, `parse_plot_spec`, `plot_expression`) rather than adding new calculator behavior; theme switching calls `refresh_css()` and updates the `py-*` CSS variables.