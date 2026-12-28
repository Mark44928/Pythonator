"""Textual TUI edition for Pythonator — an optional extra over the stdlib engine.

The core (engine, REPL, ``--eval``) never imports Textual. This module
soft-imports it so ``python -m pythonator --tui`` prints a clean install hint
instead of a traceback when Textual is absent. Every calculation goes through
``pythonator/engine.py`` — the TUI adds no math of its own.
"""

import sys
from typing import ClassVar

from . import __version__
from .engine import (
    Context,
    EngineError,
    eval_statements,
    format_value,
    split_statements,
)
from .theme import get_theme

MISSING_TEXTUAL_MESSAGE = "TUI requires Textual — pip install textual or pkg-independent venv"

try:
    from rich.text import Text
    from textual import on
    from textual.app import App, ComposeResult
    from textual.binding import Binding, BindingType
    from textual.containers import Horizontal
    from textual.widgets import Footer, Input, RichLog, Static

    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False


def run(angle="rad", radix=10, theme_name="greenit", fluffless=False):
    """Launch the calculator screen; exit 1 with an install hint without Textual."""
    if not HAVE_TEXTUAL:
        print(MISSING_TEXTUAL_MESSAGE, file=sys.stderr)
        raise SystemExit(1)
    PythonatorApp(angle=angle, radix=radix, theme_name=theme_name, fluffless=fluffless).run()


if HAVE_TEXTUAL:

    def hex_color(rgb):
        return "#{:02x}{:02x}{:02x}".format(*rgb)

    class PythonatorApp(App):
        """Expression calculator screen sharing one engine Context with the REPL."""

        TITLE = f"Pythonator {__version__}"
        ENABLE_COMMAND_PALETTE = False
        IDLE_RESULT = "type an expression, press enter to calculate"

        CSS = """
        Screen {
            background: $surface;
        }
        #title {
            height: 2;
            content-align: center middle;
            color: $py-accent;
            text-style: bold;
            border-bottom: solid $py-rule;
        }
        #history {
            height: 1fr;
            border: round $py-rule;
            padding: 1 2;
            background: $surface;
        }
        #result {
            height: 3;
            border: round $py-rule;
            content-align: center middle;
            color: $py-result;
            text-style: bold;
            margin-top: 1;
            background: $panel;
        }
        #promptline {
            height: 3;
            border: round $py-rule;
            padding: 0 1;
            margin-top: 1;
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
        }
        #hint {
            height: 1;
            content-align: center middle;
            color: $py-hint;
        }
        .fluffless #title, .fluffless #hint, .fluffless Footer {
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
        }
        .fluffless #prompt {
            color: $text;
            text-style: none;
        }
        """

        BINDINGS: ClassVar[list[BindingType]] = [
            Binding("up", "recall_previous", "previous expression"),
            Binding("down", "recall_next", "next expression"),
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
            variables = super().get_css_variables()
            variables.update({
                "py-prompt": hex_color(self.py_theme.prompt),
                "py-result": hex_color(self.py_theme.result),
                "py-error": hex_color(self.py_theme.error),
                "py-hint": hex_color(self.py_theme.hint),
                "py-rule": hex_color(self.py_theme.rule),
                "py-accent": hex_color(self.py_theme.accent),
            })
            return variables

        def compose(self) -> ComposeResult:
            yield Static(f"Pythonator {__version__}", id="title")
            yield RichLog(id="history", markup=False, wrap=True, min_width=0)
            yield Static(self.IDLE_RESULT, id="result")
            with Horizontal(id="promptline"):
                yield Static(">" if self.fluffless else "⟨ py ⟩ ➤", id="prompt")
                yield Input(placeholder="" if self.fluffless else "expression — enter to evaluate", id="input")
            yield Static("enter calculate · ↑↓ history · ctrl+l clear · ctrl+q quit", id="hint")
            yield Footer()

        def on_mount(self):
            if self.fluffless:
                self.add_class("fluffless")
            self.query_one("#input", Input).focus()

        @on(Input.Submitted)
        def on_input_submitted(self, message):
            text = message.value.strip()
            self.query_one("#input", Input).value = ""
            self._recall = None
            if not text:
                return
            self.history_lines.append(text)
            self._log(text, self.py_theme.hint)
            try:
                results = eval_statements(text, self.context)
            except EngineError as exc:
                self._show_error(text, exc)
                return
            value = None
            for item in reversed(results):
                if item is not None:
                    value = item
                    break
            if value is not None:
                rendered = f"= {format_value(value, self.context.radix)}"
                self._log(rendered, self.py_theme.result)
                style = "" if self.fluffless else f"bold {hex_color(self.py_theme.result)}"
                self.query_one("#result", Static).update(Text(rendered, style=style))

        def _log(self, content, rgb):
            style = "" if self.fluffless else hex_color(rgb)
            self.query_one("#history", RichLog).write(Text(content, style=style))

        def _show_error(self, text, exc):
            # Mirrors the REPL: a caret under the offending token for single
            # statements; runtime errors carry no column and print no caret.
            column = exc.column if len(split_statements(text)) == 1 else None
            if column:
                self._log(" " * (column - 1) + "^", self.py_theme.error)
            self._log(str(exc), self.py_theme.error)
            style = "" if self.fluffless else f"bold {hex_color(self.py_theme.error)}"
            self.query_one("#result", Static).update(Text(str(exc), style=style))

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

        def action_clear_display(self):
            # Clears the screen only; the session context (variables, ans)
            # survives, exactly like the REPL's clear command.
            self.query_one("#history", RichLog).clear()
            self.query_one("#result", Static).update(self.IDLE_RESULT)