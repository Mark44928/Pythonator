import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config_dir = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.config_dir.cleanup()

    def run_cli(self, *args, input_text=None, env_extra=None):
        env = os.environ.copy()
        env["XDG_CONFIG_HOME"] = self.config_dir.name
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-m", "pythonator", *args],
            cwd=ROOT,
            env=env,
            text=True,
            input=input_text,
            capture_output=True,
            check=False,
            timeout=20,
        )

    def test_eval(self):
        result = self.run_cli("--eval", "2+3*4")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "14")

    def test_json(self):
        result = self.run_cli("--json", "--eval", "sqrt(16)")
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["expression"], "sqrt(16)")
        self.assertEqual(payload["result"], 4.0)

    def test_complex_json(self):
        result = self.run_cli("--json", "--eval", "1+2i")
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["result"], {"real": 1.0, "imag": 2.0})

    def test_convert(self):
        result = self.run_cli("--convert", "5", "km", "mi")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.startswith("5 km = 3.10685596119 mi"), result.stdout)
        result = self.run_cli("--json", "--convert", "100", "c", "f")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["result"], 212.0)
        result = self.run_cli("--convert", "1", "km", "kg")
        self.assertEqual(result.returncode, 2)
        self.assertIn("different categories", result.stderr)

    def test_repl_banner_has_smooth_truecolor_gradient(self):
        result = self.run_cli(input_text="q\n", env_extra={"FORCE_COLOR": "1"})
        self.assertEqual(result.returncode, 0)
        colors = set(__import__("re").findall(r"38;2;(\d+);(\d+);(\d+)", result.stdout))
        self.assertGreater(len(colors), 50, result.stdout)

    def test_repl_units(self):
        result = self.run_cli(input_text="units 1 km m\nunits 1 km kg\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("1 km = 1000 m", result.stdout)
        self.assertIn("different categories", result.stdout)

    def test_error(self):
        result = self.run_cli("--eval", "1/0")
        self.assertEqual(result.returncode, 0)
        self.assertIn("division by zero", result.stdout)
        result = self.run_cli("--no-such-option")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown option", result.stderr)

    def test_eval_error_points_at_offending_token(self):
        result = self.run_cli("--eval", "2 + @")
        lines = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(lines[0], "2 + @")
        self.assertEqual(lines[1], "    ^")
        self.assertIn("unexpected character", lines[2])

    def test_runtime_error_has_no_caret(self):
        result = self.run_cli("--eval", "1/0")
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("^", result.stdout)
        self.assertIn("division by zero", result.stdout)

    def test_multi_statement_error_omits_caret(self):
        result = self.run_cli("--eval", "1; @")
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("^", result.stdout)
        self.assertIn("unexpected character", result.stdout)

    def test_eval_deep_nesting_is_graceful(self):
        result = self.run_cli("--eval", "(" * 300 + "1" + ")" * 300)
        self.assertEqual(result.returncode, 0)
        self.assertIn("nested too deeply", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_factorize_rejects_fractions(self):
        # Regression: int(float()) truncated 2.5 to 2 and printed "2 = 2".
        result = self.run_cli(input_text="factorize 2.5\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("factorize expects an integer", result.stdout)
        self.assertNotIn("2 = 2", result.stdout)

    def test_factorize_one_and_minus_one(self):
        # Regression: n=±1 has an empty factor list and printed "1 = ".
        result = self.run_cli(input_text="factorize 1\nfactorize -1\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("1 = 1", result.stdout)
        self.assertIn("-1 = 1", result.stdout)

    def test_primes_announces_cap(self):
        # Regression: asking for 1500 silently listed primes only up to 1000.
        result = self.run_cli(input_text="primes 1500\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("only primes up to 1000", result.stdout)
        self.assertIn("997", result.stdout)

    def test_plot_rejects_more_than_three_expressions(self):
        # Regression: a fourth expression was silently dropped.
        result = self.run_cli(input_text="plot x,x,x,x\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("at most 3 expressions", result.stdout)

    def test_units_rejects_non_finite(self):
        result = self.run_cli(input_text="units nan km mi\nunits inf km mi\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("value must be finite", result.stdout)
        self.assertNotIn("nan km = ", result.stdout)
        result = self.run_cli("--convert", "nan", "km", "mi")
        self.assertEqual(result.returncode, 2)
        self.assertIn("value must be finite", result.stderr)

    def test_stats_exact_sum_and_aligned_labels(self):
        # Regression: plain sum() lost the 1 in 1e100+1-1e100 on old Pythons,
        # and the 6-char label column glued values onto "median"/"stddev".
        result = self.run_cli(input_text="stats 1e100 1 -1e100\nstats 2 4 4 4 8\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("sum    1", result.stdout)
        self.assertIn("sum    22", result.stdout)
        self.assertIn("median 4", result.stdout)

    def test_invalid_config_angle_and_mode_are_normalized(self):
        with tempfile.TemporaryDirectory() as cfg:
            pathlib.Path(cfg, "pythonator").mkdir(parents=True)
            pathlib.Path(cfg, "pythonator", "config.json").write_text(
                '{"theme": "greenit", "angle": "banana", "mode": "weird"}')
            result = self.run_cli("--eval", "sin(pi/6)", env_extra={"XDG_CONFIG_HOME": cfg})
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "0.5")
            self.assertNotIn("Traceback", result.stderr)

    def test_invalid_config_theme_is_normalized(self):
        with tempfile.TemporaryDirectory() as cfg:
            pathlib.Path(cfg, "pythonator").mkdir(parents=True)
            pathlib.Path(cfg, "pythonator", "config.json").write_text(
                '{"theme": ["not", "a", "theme"], "angle": "rad", "mode": "dec"}')
            result = self.run_cli("--eval", "1+1", env_extra={"XDG_CONFIG_HOME": cfg})
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "2")
            self.assertNotIn("Traceback", result.stderr)

    def test_help_topics(self):
        result = self.run_cli(input_text="help units\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("length", result.stdout)
        self.assertIn("temperature", result.stdout)
        result = self.run_cli(input_text="help functions\nq\n")
        self.assertIn("atan2", result.stdout)
        self.assertIn("from_base", result.stdout)
        result = self.run_cli(input_text="help examples\nq\n")
        self.assertIn("mean(2, 4, 4, 4, 5)", result.stdout)
        result = self.run_cli(input_text="help nosuchtopic\nq\n")
        self.assertIn("unknown help topic", result.stdout)

    def test_list_functions_includes_new_names(self):
        result = self.run_cli("--list-functions")
        self.assertEqual(result.returncode, 0)
        for name in ("atan2", "mean", "median", "stddev", "variance", "sum", "from_base"):
            self.assertIn(name, result.stdout)

    def test_repl_rejects_non_finite_command_arguments(self):
        result = self.run_cli(input_text="primes 1e999\nfactorize 1e999\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("primes [n]", result.stdout)
        self.assertIn("factorize <n>", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_factorize_refuses_numbers_above_the_cap(self):
        result = self.run_cli(input_text="factorize 999999999999999\nq\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("factorize supports |n| <= 10^12", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

if __name__ == "__main__":
    unittest.main()
