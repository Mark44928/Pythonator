"""Headless smoke test for the Pythonator Textual TUI edition.

Runs under unittest with asyncio.run (fleet convention: one asyncio.run per
test method, `async with app.run_test()` pilots the app). Expected strings are
computed through pythonator.engine itself, never hardcoded, so the test stays
honest if the engine's formatting changes. Without Textual the TUI tests skip
with a printed notice and the soft-import guard tests still run, keeping
`make check` green on stdlib-only installs.
"""

import asyncio
import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import textual  # noqa: F401
    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False

import pythonator.tui as tui_module
from pythonator.engine import Context, EngineError, eval_statements, format_value
from pythonator.tui import MISSING_TEXTUAL_MESSAGE
from pythonator.tui import run as tui_run

if HAVE_TEXTUAL:
    from textual.messages import ExitApp
    from textual.widgets import Input

    from pythonator.tui import PythonatorApp


def engine_result(expressions):
    """Display text for one or more expressions, computed by the engine.

    Expressions share one Context, mirroring how the REPL (and the TUI) keep
    variables and `ans` across lines.
    """
    context = Context()
    rendered = []
    for expression in expressions:
        results = eval_statements(expression, context)
        value = None
        for item in reversed(results):
            if item is not None:
                value = item
                break
        if value is not None:
            rendered.append(f"= {format_value(value, context.radix)}")
    return rendered


def engine_error(expression):
    """The engine's error text (and caret column) for a failing expression."""
    context = Context()
    try:
        eval_statements(expression, context)
    except EngineError as exc:
        return str(exc), exc.column
    raise AssertionError(f"{expression!r} unexpectedly evaluated")


def log_lines(app):
    return [strip.text for strip in app.query_one("#history").lines]


def result_text(app):
    return str(app.query_one("#result").renderable)


async def type_expression(pilot, expression):
    """Put an expression in the input and submit it with Enter."""
    app = pilot.app
    app.query_one("#input", Input).value = expression
    await pilot.press("enter")
    await pilot.pause()


class TuiSmokeTests(unittest.TestCase):
    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_eval_shows_engine_result(self):
        expected = engine_result(["2+3*4"])[0]

        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                await type_expression(pilot, "2+3*4")
                self.assertEqual(result_text(pilot.app), expected)
                lines = log_lines(pilot.app)
                # One echo + one result line per submit: Enter must evaluate
                # exactly once (Input consumes it; no double binding).
                self.assertEqual(lines.count("2+3*4"), 1, lines)
                self.assertEqual(lines.count(expected), 1, lines)
                self.assertEqual(lines, ["2+3*4", expected])

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_variables_and_functions_persist_like_repl(self):
        expected = engine_result(["x=5", "2x", "f(y)=y^2+1", "f(3)"])

        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                for expression in ("x=5", "2x", "f(y)=y^2+1", "f(3)"):
                    await type_expression(pilot, expression)
                lines = log_lines(pilot.app)
                for value in expected:
                    self.assertIn(value, lines)
                # The last line is f(3): implicit multiplication and user
                # functions need the shared Context a fresh one would break.
                self.assertEqual(lines[-1], expected[-1])
                self.assertEqual(result_text(pilot.app), expected[-1])

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_invalid_expression_shows_engine_error(self):
        message, column = engine_error("2 + @")
        runtime_message, runtime_column = engine_error("1/0")
        self.assertIsNone(runtime_column)

        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                await type_expression(pilot, "2 + @")
                self.assertEqual(result_text(pilot.app), message)
                lines = log_lines(pilot.app)
                self.assertIn(message, lines)
                caret = " " * (column - 1) + "^"
                self.assertIn(caret, lines)
                self.assertLess(lines.index("2 + @"), lines.index(caret))
                self.assertLess(lines.index(caret), lines.index(message))

                await type_expression(pilot, "1/0")
                lines = log_lines(pilot.app)
                self.assertIn(runtime_message, lines)
                self.assertEqual(result_text(pilot.app), runtime_message)
                # Runtime errors carry no column: no caret after this echo.
                tail = lines[lines.index("1/0"):]
                self.assertFalse([line for line in tail if line.strip() == "^"], lines)

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_history_accumulates_in_order(self):
        expressions = ["1+1", "2*2", "3^2"]
        expected = engine_result(expressions)

        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                for expression in expressions:
                    await type_expression(pilot, expression)
                lines = log_lines(pilot.app)
                self.assertEqual(lines, [item for pair in zip(expressions, expected) for item in pair])
                positions = [lines.index(value) for value in expected]
                self.assertEqual(positions, sorted(positions))

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_quit_binding_exits(self):
        seen = []

        async def scenario():
            app = PythonatorApp()
            async with app.run_test(size=(100, 30), message_hook=seen.append) as pilot:
                await pilot.pause()
                await pilot.press("ctrl+q")
                await pilot.pause()
            self.assertTrue(
                any(isinstance(message, ExitApp) for message in seen),
                f"ctrl+q did not quit: {seen}",
            )

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_clear_binding_empties_history(self):
        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                await type_expression(pilot, "1+1")
                self.assertTrue(log_lines(pilot.app))
                await pilot.press("ctrl+l")
                await pilot.pause()
                self.assertEqual(log_lines(pilot.app), [])
                self.assertEqual(result_text(pilot.app), PythonatorApp.IDLE_RESULT)

        asyncio.run(scenario())

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_up_down_recall_from_history(self):
        async def scenario():
            async with PythonatorApp().run_test(size=(100, 30)) as pilot:
                app = pilot.app
                await pilot.pause()
                await type_expression(pilot, "1+1")
                await type_expression(pilot, "2*2")
                field = app.query_one("#input", Input)
                await pilot.press("up")
                await pilot.pause()
                self.assertEqual(field.value, "2*2")
                await pilot.press("up")
                await pilot.pause()
                self.assertEqual(field.value, "1+1")
                await pilot.press("down")
                await pilot.pause()
                self.assertEqual(field.value, "2*2")
                await pilot.press("down")
                await pilot.pause()
                self.assertEqual(field.value, "")

        asyncio.run(scenario())

    def test_soft_import_guard_without_textual(self):
        # A stub textual.py that raises on import shadows the real package via
        # PYTHONPATH, so `--tui` must take the guard path end to end.
        with tempfile.TemporaryDirectory() as work:
            stub = pathlib.Path(work) / "textual.py"
            stub.write_text("raise ImportError('simulated: textual not installed')\n")
            env = os.environ.copy()
            env["PYTHONPATH"] = work + os.pathsep + env.get("PYTHONPATH", "")
            env["XDG_CONFIG_HOME"] = work
            env.pop("FORCE_COLOR", None)
            result = subprocess.run(
                [sys.executable, "-m", "pythonator", "--tui"],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(MISSING_TEXTUAL_MESSAGE, result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_guard_message_and_exit_code_direct(self):
        original = tui_module.HAVE_TEXTUAL
        stderr = io.StringIO()
        try:
            tui_module.HAVE_TEXTUAL = False
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
                tui_run()
        finally:
            tui_module.HAVE_TEXTUAL = original
        self.assertEqual(caught.exception.code, 1)
        self.assertIn(MISSING_TEXTUAL_MESSAGE, stderr.getvalue())


if __name__ == "__main__":
    if not HAVE_TEXTUAL:
        print("tui-smoke: Textual is not installed — TUI tests skipped "
              "(pip install 'pythonator[tui]'); core stays stdlib-only")
    unittest.main()