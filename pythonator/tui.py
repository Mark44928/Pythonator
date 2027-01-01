"""Textual TUI edition for Pythonator — an optional extra over the stdlib engine.

The core (engine, REPL, ``--eval``) never imports Textual. This module
soft-imports it so ``python -m pythonator --tui`` prints a clean install hint
instead of a traceback when Textual is absent. Every calculation goes through
``pythonator/engine.py`` — the TUI adds no math of its own.
"""

import contextlib
import io
import math
import re
import statistics
import sys
from typing import ClassVar

from . import __version__
from .engine import (
    BUILTIN_FUNCTIONS,
    RESERVED,
    Context,
    EngineError,
    convert_unit,
    eval_node,
    eval_statements,
    format_number,
    format_value,
    parse_expression,
    split_statements,
)
from .theme import get_theme, theme_names

MISSING_TEXTUAL_MESSAGE = "TUI requires Textual — pip install textual or pkg-independent venv"

try:
    from rich.text import Text
    from textual import on
    from textual.app import App, ComposeResult
    from textual.binding import Binding, BindingType
    from textual.containers import Horizontal
    from textual.suggester import Suggester
    from textual.widgets import Footer, Input, RichLog, Static

    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False

TUI_COMMANDS = (
    "help", "version", "about", "clear", "tea", "vars", "funcs", "reset", "del",
    "theme", "fluffless", "angle", "mode", "ms", "mr", "mc", "m+", "m-", "stats",
    "units", "primes", "factorize", "table", "plot", "explain", "exit", "quit", "q",
)


def _last_value(results):
    for item in reversed(results):
        if item is not None:
            return item
    return None


def _mode_name(radix):
    return "hex" if radix == 16 else "bin" if radix == 2 else "sci" if radix == 0 else "dec"


def run(angle="rad", radix=10, theme_name="greenit", fluffless=False):
    """Launch the calculator screen; exit 1 with an install hint without Textual."""
    if not HAVE_TEXTUAL:
        print(MISSING_TEXTUAL_MESSAGE, file=sys.stderr)
        raise SystemExit(1)
    PythonatorApp(angle=angle, radix=radix, theme_name=theme_name, fluffless=fluffless).run()


if HAVE_TEXTUAL:

    def hex_color(rgb):
        return "#{:02x}{:02x}{:02x}".format(*rgb)

    def _shade(rgb, factor):
        return tuple(max(0, min(255, round(channel * factor))) for channel in rgb)

    def _mix(first, second, amount):
        return tuple(round(first[i] * (1 - amount) + second[i] * amount) for i in range(3))

    class PythonatorSuggester(Suggester):
        """Complete the identifier at the end of the input from the live session."""

        def __init__(self, candidates):
            super().__init__(use_cache=False, case_sensitive=True)
            self._candidates = candidates

        async def get_suggestion(self, value):
            match = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", value)
            if not match:
                return None
            prefix = match.group(0)
            for candidate in self._candidates():
                if candidate.startswith(prefix) and len(candidate) > len(prefix):
                    return value[: match.start()] + candidate
            return None

    class PythonatorApp(App):
        """Expression calculator screen sharing one engine Context with the REPL."""

        TITLE = f"Pythonator {__version__}"
        ENABLE_COMMAND_PALETTE = False
        IDLE_RESULT = "type an expression, press enter to calculate"

        CSS = """
        Screen {
            background: $py-bg;
            color: $py-text;
        }
        #banner {
            height: 6;
            content-align: center middle;
            background: $py-panel;
            border-bottom: solid $py-line;
        }
        #status {
            height: 1;
            background: $py-panel;
            color: $py-hint;
            padding: 0 1;
            content-align: center middle;
        }
        #history {
            height: 1fr;
            border: round $py-line;
            padding: 1 2;
            background: $py-panel;
            scrollbar-size-vertical: 1;
        }
        #result {
            height: 3;
            border: round $py-line;
            content-align: center middle;
            color: $py-result;
            text-style: bold;
            margin-top: 1;
            background: $py-bg;
        }
        #result.error {
            color: $py-error;
            border: round $py-error;
        }
        #promptline {
            height: 3;
            border: round $py-line;
            padding: 0 1;
            margin-top: 1;
            background: $py-panel;
        }
        #prompt {
            width: auto;
            content-align: left middle;
            color: $py-accent;
            text-style: bold;
            margin-right: 1;
        }
        #input {
            width: 1fr;
            border: none;
            background: transparent;
            color: $py-text;
        }
        #preview {
            height: 1;
            padding: 0 2;
            color: $py-hint;
            text-style: italic;
        }
        #hint {
            height: 1;
            content-align: center middle;
            color: $py-hint;
        }
        Footer {
            background: $py-panel;
            color: $py-hint;
        }
        .fluffless #banner, .fluffless #status, .fluffless #preview,
        .fluffless #hint, .fluffless Footer {
            display: none;
        }
        .fluffless #history {
            border: none;
            padding: 0;
            background: transparent;
        }
        .fluffless #result {
            border: none;
            height: 2;
            background: transparent;
            color: $text;
            text-style: none;
        }
        .fluffless #promptline {
            border: none;
            padding: 0;
            margin-top: 0;
            height: 2;
            background: transparent;
        }
        .fluffless #prompt {
            color: $text;
            text-style: none;
        }
        """

        BINDINGS: ClassVar[list[BindingType]] = [
            Binding("up", "recall_previous", "previous expression"),
            Binding("down", "recall_next", "next expression"),
            Binding("ctrl+t", "cycle_theme", "theme"),
            Binding("ctrl+g", "cycle_angle", "angle"),
            Binding("ctrl+r", "reset_context", "reset"),
            Binding("ctrl+l", "clear_display", "clear history"),
            Binding("ctrl+q", "quit", "quit"),
        ]

        def __init__(self, angle="rad", radix=10, theme_name="greenit", fluffless=False):
            # App.__init__ builds the stylesheet via get_css_variables(), so
            # the theme must exist before super().__init__() runs.
            self.py_theme = get_theme(theme_name)
            self.fluffless = bool(fluffless)
            self.context = Context()
            self.context.angle = angle
            self.context.radix = radix
            super().__init__()
            self.history_lines = []
            self._recall = None

        def get_css_variables(self):
            # Textual keys CSS variables without the "$" that CSS references
            # carry, so the names here must match the bare form.
            theme = self.py_theme
            bg = _shade(theme.rule, 0.58)
            panel = _mix(bg, theme.accent, 0.10)
            line = _mix(theme.rule, theme.accent, 0.45)
            variables = super().get_css_variables()
            variables.update({
                "py-prompt": hex_color(theme.prompt),
                "py-result": hex_color(theme.result),
                "py-error": hex_color(theme.error),
                "py-hint": hex_color(theme.hint),
                "py-rule": hex_color(theme.rule),
                "py-accent": hex_color(theme.accent),
                "py-bg": hex_color(bg),
                "py-panel": hex_color(panel),
                "py-line": hex_color(line),
                "py-text": hex_color(theme.result),
            })
            return variables

        def compose(self) -> ComposeResult:
            yield Static(id="banner")
            yield Static(id="status")
            yield RichLog(id="history", markup=False, wrap=True, min_width=0)
            yield Static(self.IDLE_RESULT, id="result")
            with Horizontal(id="promptline"):
                yield Static(">" if self.fluffless else "⟨ py ⟩ ➤", id="prompt")
                yield Input(
                    placeholder="" if self.fluffless else "expression — enter to evaluate",
                    id="input",
                    suggester=PythonatorSuggester(self.completion_candidates),
                )
            yield Static(id="preview")
            yield Static("enter calculate · ↑↓ history · → accept hint · ctrl+t theme · ctrl+g angle · ctrl+r reset", id="hint")
            yield Footer()

        def on_mount(self):
            if self.fluffless:
                self.add_class("fluffless")
            self._update_banner()
            self._update_status()
            self._clear_preview()
            self.query_one("#input", Input).focus()

        def completion_candidates(self):
            from . import __main__ as cli

            return sorted(
                set(BUILTIN_FUNCTIONS)
                | set(self.context.vars)
                | set(self.context.functions)
                | set(cli.COMMAND_NAMES)
            )

        def _update_banner(self):
            from . import __main__ as cli

            rows = cli.banner_rows()
            if not rows:
                return
            width = max((len(row) for row in rows), default=0)
            rendered = Text()
            for row_index, row in enumerate(rows):
                if row_index:
                    rendered.append("\n")
                vertical = row_index / (len(rows) - 1) if len(rows) > 1 else 0.0
                for column, char in enumerate(row):
                    if char == " ":
                        rendered.append(char)
                        continue
                    horizontal = column / (width - 1) if width > 1 else 0.0
                    r, g, b = cli.banner_color(horizontal * 0.78 + vertical * 0.22)
                    rendered.append(char, style=f"bold #{r:02x}{g:02x}{b:02x}")
            self.query_one("#banner", Static).update(rendered)

        def _status_text(self):
            theme = self.py_theme
            user_vars = sum(
                1 for name in self.context.vars if name not in RESERVED and name != "ans"
            )
            memory = (
                f"memory {format_number(self.context.memory)}"
                if self.context.has_memory
                else "memory —"
            )
            return Text.assemble(
                (f" {theme.name} ", f"bold {hex_color(theme.accent)}"),
                (" · ", hex_color(theme.hint)),
                (f"angle {self.context.angle}", hex_color(theme.prompt)),
                (" · ", hex_color(theme.hint)),
                (f"mode {_mode_name(self.context.radix)}", hex_color(theme.prompt)),
                (" · ", hex_color(theme.hint)),
                (f"{user_vars} vars", hex_color(theme.hint)),
                (" · ", hex_color(theme.hint)),
                (f"{len(self.context.functions)} funcs", hex_color(theme.hint)),
                (" · ", hex_color(theme.hint)),
                (memory, hex_color(theme.hint)),
            )

        def _update_status(self):
            self.query_one("#status", Static).update(self._status_text())

        def _update_preview(self):
            preview = self.query_one("#preview", Static)
            text = self.query_one("#input", Input).value.strip()
            if not text:
                preview.update("")
                return
            scratch = Context()
            scratch.vars = dict(self.context.vars)
            scratch.functions = dict(self.context.functions)
            scratch.angle = self.context.angle
            scratch.radix = self.context.radix
            scratch.memory = self.context.memory
            scratch.has_memory = self.context.has_memory
            try:
                value = _last_value(eval_statements(text, scratch))
            except EngineError:
                preview.update("")
                return
            if value is None:
                preview.update("")
                return
            rendered = f"= {format_value(value, self.context.radix)}"
            style = "" if self.fluffless else f"italic {hex_color(self.py_theme.hint)}"
            preview.update(Text(f"preview  {rendered}", style=style))

        def _clear_preview(self):
            self.query_one("#preview", Static).update("")

        def _set_result(self, content, error=False):
            result = self.query_one("#result", Static)
            result.update(content)
            if error:
                result.add_class("error")
            else:
                result.remove_class("error")

        @on(Input.Changed)
        def on_input_changed(self, event):
            self._update_preview()

        @on(Input.Submitted)
        def on_input_submitted(self, message):
            text = message.value.strip()
            self.query_one("#input", Input).value = ""
            self._recall = None
            self._clear_preview()
            if not text:
                return
            self.history_lines.append(text)
            self._log(text, self.py_theme.hint)
            command, _, rest = text.partition(" ")
            command = command.lower()
            if command in TUI_COMMANDS:
                self._run_command(command, rest.strip(), text)
                self._update_status()
                return
            try:
                results = eval_statements(text, self.context)
            except EngineError as exc:
                self._show_error(text, exc)
                self._update_status()
                return
            rendered = []
            for item in results:
                if item is not None:
                    rendered.append(f"= {format_value(item, self.context.radix)}")
            if rendered:
                for line in rendered:
                    self._log(line, self.py_theme.result)
                self._set_result(rendered[-1])
            self._update_status()

        def _run_command(self, command, rest, original):
            from . import __main__ as cli

            if command in ("exit", "quit", "q"):
                self.exit()
                return
            if command == "help":
                if not rest:
                    self._log_block(cli.help_text(__version__), self.py_theme.hint)
                elif rest.lower() in cli.HELP_TOPICS:
                    self._log_block(cli.HELP_TOPICS[rest.lower()], self.py_theme.hint)
                else:
                    self._command_error(
                        f"unknown help topic {rest!r}; topics: " + ", ".join(sorted(cli.HELP_TOPICS))
                    )
                return
            if command in ("version", "about"):
                self._log(f"pythonator {__version__}", self.py_theme.prompt)
                return
            if command == "clear":
                self.action_clear_display()
                return
            if command == "tea":
                self._log("HTTP 418 — I'm a teapot. The calculator declines to brew.", self.py_theme.prompt)
                return
            if command == "vars":
                items = [(name, value) for name, value in sorted(self.context.vars.items()) if name != "ans"]
                if not items:
                    self._log("(no variables)", self.py_theme.hint)
                for name, value in items:
                    self._log(f"{name:<10} {format_value(value, self.context.radix)}", self.py_theme.result)
                return
            if command == "funcs":
                if not self.context.functions:
                    self._log("(no functions)", self.py_theme.hint)
                for name, (params, _) in sorted(self.context.functions.items()):
                    self._log(f"{name}({', '.join(params)})", self.py_theme.prompt)
                return
            if command == "reset":
                self.context.reset()
                self._log("context reset", self.py_theme.prompt)
                self._set_result(self.IDLE_RESULT)
                return
            if command == "del":
                if not rest:
                    self._command_error("del <name>")
                elif rest in RESERVED:
                    self._command_error(f"{rest} is built in and cannot be deleted")
                else:
                    hit = self.context.vars.pop(rest, None) is not None
                    hit = self.context.functions.pop(rest, None) is not None or hit
                    if hit:
                        self._log(f"deleted {rest}", self.py_theme.hint)
                    else:
                        self._command_error(f"no such variable or function: {rest}")
                return
            if command == "fluffless":
                state = rest.lower()
                if state in ("on", "true", "1"):
                    self.fluffless = True
                elif state in ("off", "false", "0"):
                    self.fluffless = False
                elif state:
                    self._command_error("fluffless on|off")
                    return
                if self.fluffless:
                    self.add_class("fluffless")
                else:
                    self.remove_class("fluffless")
                self._log("fluffless " + ("enabled" if self.fluffless else "disabled"), self.py_theme.hint)
                return
            if command == "theme":
                if not rest:
                    for name in theme_names():
                        swatch = get_theme(name)
                        self._log(f"● {name}", swatch.accent)
                elif rest in theme_names():
                    self.py_theme = get_theme(rest)
                    self.refresh_css()
                    self._log(f"theme set to {rest}", self.py_theme.prompt)
                else:
                    self._command_error(f"unknown theme: {rest}")
                return
            if command == "angle":
                if rest in ("rad", "deg", "grad"):
                    self.context.angle = rest
                    self._log(f"angle set to {rest}", self.py_theme.prompt)
                else:
                    self._log(f"angle is {self.context.angle}", self.py_theme.hint)
                return
            if command == "mode":
                if rest in ("dec", "hex", "bin", "sci"):
                    self.context.radix = {"hex": 16, "bin": 2, "sci": 0}.get(rest, 10)
                    self._log(f"mode set to {rest}", self.py_theme.prompt)
                else:
                    self._log(f"mode is {_mode_name(self.context.radix)}", self.py_theme.hint)
                return
            if command in ("ms", "m+", "m-"):
                try:
                    if rest:
                        value = _last_value(eval_statements(rest, self.context))
                        if value is None:
                            value = self.context.vars.get("ans", 0.0)
                    else:
                        value = self.context.vars.get("ans", 0.0)
                    if command == "ms":
                        self.context.memory = value
                    elif command == "m+":
                        self.context.memory += value
                    else:
                        self.context.memory -= value
                    self.context.has_memory = True
                    self._log(
                        f"memory {format_value(self.context.memory, self.context.radix)}",
                        self.py_theme.result,
                    )
                except EngineError as exc:
                    self._command_error(str(exc))
                return
            if command == "mr":
                self.context.vars["ans"] = self.context.memory
                self._log(
                    f"memory {format_value(self.context.memory, self.context.radix)}",
                    self.py_theme.result,
                )
                return
            if command == "mc":
                self.context.memory = 0.0
                self.context.has_memory = False
                self._log("memory cleared", self.py_theme.prompt)
                return
            if command == "stats":
                try:
                    values = cli.parse_numbers(rest)
                    if not values:
                        raise EngineError("stats needs numbers")
                    rows = (
                        ("count", len(values)),
                        ("min", min(values)),
                        ("max", max(values)),
                        ("sum", math.fsum(values)),
                        ("mean", statistics.fmean(values)),
                        ("median", statistics.median(values)),
                        ("stddev", statistics.pstdev(values)),
                    )
                    for label, value in rows:
                        text = str(value) if label == "count" else format_number(value)
                        self._log(f"{label:<7} {text}", self.py_theme.result)
                except EngineError as exc:
                    self._command_error(str(exc))
                except OverflowError:
                    self._command_error("number too large")
                return
            if command == "units":
                parts = rest.split()
                if len(parts) != 3:
                    self._command_error("units <value> <from> <to>")
                    return
                try:
                    value = float(parts[0])
                    if not math.isfinite(value):
                        raise EngineError("value must be finite")
                    result = convert_unit(value, parts[1], parts[2])
                    self._log(
                        f"{format_number(value)} {parts[1]} = {format_number(result)} {parts[2]}",
                        self.py_theme.result,
                    )
                except ValueError:
                    self._command_error("units <value> <from> <to>")
                except EngineError as exc:
                    self._command_error(str(exc))
                return
            if command == "primes":
                try:
                    n = int(float(rest or "100"))
                except (ValueError, OverflowError):
                    self._command_error("primes [n]")
                    return
                if n < 2:
                    self._command_error("primes needs n >= 2")
                    return
                if n > 1000:
                    self._log("note: only primes up to 1000 are listed", self.py_theme.hint)
                    n = 1000
                primes = [
                    value for value in range(2, n + 1)
                    if all(value % d for d in range(2, int(math.sqrt(value)) + 1))
                ]
                self._log(" ".join(str(value) for value in primes), self.py_theme.result)
                return
            if command == "factorize":
                try:
                    value = float(rest)
                    if not math.isfinite(value):
                        raise ValueError(rest)
                    if value != math.floor(value):
                        self._command_error("factorize expects an integer")
                        return
                    n = int(value)
                except (ValueError, OverflowError):
                    self._command_error("factorize <n>")
                    return
                if n == 0:
                    self._command_error("factorize expects n != 0")
                    return
                if abs(n) > 10**12:
                    self._command_error("factorize supports |n| <= 10^12")
                    return
                factors = cli.prime_factors(n)
                if not factors:
                    factors = [1]
                self._log(
                    f"{n} = " + " × ".join(str(factor) for factor in factors),
                    self.py_theme.result,
                )
                return
            if command == "table":
                try:
                    expression, minimum, maximum = cli.parse_table_spec(rest)
                    old_x = self.context.vars.get("x")
                    try:
                        for index in range(16):
                            x = minimum + (maximum - minimum) * index / 15
                            self.context.vars["x"] = x
                            value = eval_node(parse_expression(expression), self.context)
                            self._log(
                                f"{format_number(x):>12} {format_number(value):>18}",
                                self.py_theme.result,
                            )
                    finally:
                        if old_x is None:
                            self.context.vars.pop("x", None)
                        else:
                            self.context.vars["x"] = old_x
                except EngineError as exc:
                    self._command_error(str(exc))
                return
            if command == "explain":
                if not rest:
                    self._command_error("explain <expr>")
                    return
                try:
                    self._log_block(cli.explain_text(rest, self.context), self.py_theme.hint)
                except EngineError as exc:
                    self._command_error(str(exc))
                return
            if command == "plot":
                try:
                    expressions, minimum, maximum = cli.parse_plot_spec(rest)
                    buffer = io.StringIO()
                    with contextlib.redirect_stdout(buffer):
                        cli.plot_expression(expressions, minimum, maximum, self.context)
                    self._log_block(buffer.getvalue(), self.py_theme.result)
                except (EngineError, ValueError) as exc:
                    self._command_error(str(exc))
                return

        def _log(self, content, rgb):
            style = "" if self.fluffless else hex_color(rgb)
            self.query_one("#history", RichLog).write(Text(content, style=style))

        def _log_block(self, content, rgb):
            lines = str(content).rstrip("\n").splitlines()
            for line in lines or [""]:
                self._log(line, rgb)

        def _command_error(self, content):
            self._log(content, self.py_theme.error)
            self._set_result(content, error=True)

        def _show_error(self, text, exc):
            # Mirrors the REPL: a caret under the offending token for single
            # statements; runtime errors carry no column and print no caret.
            column = exc.column if len(split_statements(text)) == 1 else None
            if column:
                self._log(" " * (column - 1) + "^", self.py_theme.error)
            self._log(str(exc), self.py_theme.error)
            self._set_result(str(exc), error=True)

        def action_recall_previous(self):
            if not self.history_lines:
                return
            if self._recall is None:
                self._recall = len(self.history_lines) - 1
            else:
                self._recall = max(0, self._recall - 1)
            self.query_one("#input", Input).value = self.history_lines[self._recall]

        def action_recall_next(self):
            if self._recall is None:
                return
            self._recall += 1
            if self._recall >= len(self.history_lines):
                self._recall = None
                self.query_one("#input", Input).value = ""
            else:
                self.query_one("#input", Input).value = self.history_lines[self._recall]

        def action_cycle_theme(self):
            names = theme_names()
            index = names.index(self.py_theme.name) if self.py_theme.name in names else 0
            self.py_theme = get_theme(names[(index + 1) % len(names)])
            self.refresh_css()
            self._log(f"theme set to {self.py_theme.name}", self.py_theme.prompt)
            self._update_status()

        def action_cycle_angle(self):
            angles = ("rad", "deg", "grad")
            index = angles.index(self.context.angle) if self.context.angle in angles else 0
            self.context.angle = angles[(index + 1) % len(angles)]
            self._log(f"angle set to {self.context.angle}", self.py_theme.prompt)
            self._update_status()

        def action_reset_context(self):
            self.context.reset()
            self._log("context reset", self.py_theme.prompt)
            self._set_result(self.IDLE_RESULT)
            self._update_status()

        def action_clear_display(self):
            # Clears the screen only; the session context (variables, ans)
            # survives, exactly like the REPL's clear command.
            self.query_one("#history", RichLog).clear()
            self._set_result(self.IDLE_RESULT)
            self._clear_preview()
