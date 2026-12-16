import math
import unittest

from pythonator.__main__ import functions_help, parse_plot_spec, parse_table_spec, units_help
from pythonator.engine import (
    BUILTIN_FUNCTIONS,
    UNIT_TABLE,
    Context,
    EngineError,
    convert_unit,
    eval_statements,
    format_ast,
    format_number,
    format_value,
    parse_expression,
)


class EngineTests(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(self.evaluate("2+3*4"), 14)
        self.assertEqual(self.evaluate("(2+3)*4"), 20)
        self.assertEqual(self.evaluate("-2^2"), -4)
        self.assertEqual(self.evaluate("2^3^2"), 512)

    def test_percent_and_factorial(self):
        self.assertEqual(self.evaluate("200+10%"), 220)
        self.assertEqual(self.evaluate("5!"), 120)
        self.assertEqual(self.evaluate("fact(6)"), 720)

    def test_variables_and_implicit_multiplication(self):
        self.assertEqual(self.evaluate("x=4; 2x"), 8)
        self.assertEqual(self.evaluate("y=3; y(2+1)"), 9)

    def test_variable_call_fallback_takes_a_single_argument(self):
        # A variable used with parentheses acts as an implicit multiplier, but
        # only for one argument; multiple arguments are an error, not a product.
        self.assertEqual(self.evaluate("x=2; x(3)"), 6)
        with self.assertRaises(EngineError) as caught:
            self.evaluate("x=2; x(3, 4)")
        self.assertIn("variable", str(caught.exception))

    def test_set_function_lowercases_name(self):
        ctx = Context()
        ctx.set_function("MyFn", (), parse_expression("7"))
        self.assertIn("myfn", ctx.functions)
        self.assertEqual(eval_statements("myfn()", ctx)[-1], 7.0)
        with self.assertRaises(EngineError):
            ctx.set_function("SQRT", (), parse_expression("1"))
        with self.assertRaises(EngineError):
            ctx.set_function("Pi", (), parse_expression("1"))

    def test_format_number_uses_scientific_notation_above_two_to_the_53(self):
        # Integers up to 2**53 are exact as doubles and print in full; beyond
        # that, full digits would claim precision the float does not have.
        self.assertEqual(format_number(float(2 ** 53)), "9007199254740992")
        self.assertEqual(format_number(9199999999999999000.0), "9.2e+18")
        self.assertEqual(format_number(12345678901234567.0), "1.23456789012e+16")
        self.assertNotIn("0x", format_value(9199999999999999000.0, 16))
        self.assertEqual(format_value(float(2 ** 53), 16), "0x20000000000000")

    def test_syntax_errors_carry_column(self):
        with self.assertRaises(EngineError) as caught:
            parse_expression("1 + @")
        self.assertEqual(caught.exception.column, 5)
        with self.assertRaises(EngineError) as caught:
            parse_expression("2 3")
        self.assertEqual(caught.exception.column, 3)
        with self.assertRaises(EngineError) as caught:
            parse_expression("max(1,2")
        self.assertEqual(caught.exception.column, 7)
        # Runtime errors have no known source position.
        with self.assertRaises(EngineError) as caught:
            self.evaluate("1/0")
        self.assertIsNone(caught.exception.column)

    def test_statistics_and_base_conversion_functions(self):
        self.assertAlmostEqual(self.evaluate("atan2(1, 1)"), math.pi / 4, places=12)
        self.assertEqual(self.evaluate("sum(1, 2, 3)"), 6)
        self.assertEqual(self.evaluate("mean(2, 4, 4, 4, 5)"), 3.8)
        self.assertEqual(self.evaluate("median(1, 2, 3, 4)"), 2.5)
        self.assertAlmostEqual(self.evaluate("variance(1, 2, 3)"), 2 / 3, places=12)
        self.assertAlmostEqual(self.evaluate("stddev(1, 2, 3)"), math.sqrt(2 / 3), places=12)
        self.assertEqual(self.evaluate("from_base(1010, 2)"), 10)
        self.assertEqual(self.evaluate("from_base(777, 8)"), 511)
        self.assertEqual(self.evaluate("from_base(123, 10)"), 123)
        ctx = Context()
        ctx.angle = "deg"
        self.assertEqual(eval_statements("atan2(1, 1)", ctx)[-1], 45.0)
        with self.assertRaises(EngineError):
            self.evaluate("atan2(1)")
        with self.assertRaises(EngineError):
            self.evaluate("from_base(12, 2)")
        with self.assertRaises(EngineError):
            self.evaluate("from_base(1010, 1)")
        with self.assertRaises(EngineError):
            self.evaluate("from_base(1.5, 2)")
        with self.assertRaises(EngineError):
            self.evaluate("mean(1i)")

    def test_log_with_base_and_round_with_digits(self):
        self.assertEqual(self.evaluate("log(8, 2)"), 3)
        self.assertEqual(self.evaluate("log(100)"), 2)
        self.assertEqual(self.evaluate("log(9, 3)"), 2)
        self.assertEqual(self.evaluate("round(3.14159, 2)"), 3.14)
        self.assertEqual(self.evaluate("round(1234.5678, -2)"), 1200.0)
        self.assertEqual(self.evaluate("round(2.5)"), 2)
        with self.assertRaises(EngineError):
            self.evaluate("log(8, 1)")
        with self.assertRaises(EngineError):
            self.evaluate("log(8, 0)")
        with self.assertRaises(EngineError):
            self.evaluate("log(-8, 2)")
        with self.assertRaises(EngineError):
            self.evaluate("round(1.5, 0.5)")

    def test_deep_nesting_reports_error_instead_of_crashing(self):
        # Regression: deep parens/unary chains/pow towers exhausted Python's
        # recursion limit and crashed with a RecursionError traceback instead
        # of a clean EngineError.
        for text in ("(" * 300 + "1" + ")" * 300,
                     "-" * 300 + "1",
                     "2^1^" * 300 + "2"):
            with self.assertRaises(EngineError, msg=text[:24]) as caught:
                self.evaluate(text)
            self.assertIn("nested too deeply", str(caught.exception))
        # Modest nesting still works.
        self.assertEqual(self.evaluate("(" * 50 + "1" + ")" * 50), 1)

    def test_modpow_rejects_fractional_base(self):
        # Regression: int() truncated the base silently, so modpow(7.5, 3, 9)
        # computed 7**3 mod 9 and returned a plausible wrong answer.
        with self.assertRaises(EngineError):
            self.evaluate("modpow(7.5, 3, 9)")
        with self.assertRaises(EngineError):
            self.evaluate("modpow(1e16, 3, 9)")
        self.assertEqual(self.evaluate("modpow(-2, 3, 7)"), 6)
        self.assertEqual(self.evaluate("modpow(7, 3, 9)"), 1)

    def test_from_base_radix_range_message(self):
        for text in ("from_base(1010, 0)", "from_base(1010, 1)",
                     "from_base(1010, 11)", "from_base(1010, 1.5)"):
            with self.assertRaises(EngineError, msg=text) as caught:
                self.evaluate(text)
            self.assertIn("between 2 and 10", str(caught.exception))

    def test_convert_unit_validates_unknown_units(self):
        # A unit compared with itself used to skip validation entirely.
        with self.assertRaises(EngineError):
            convert_unit(5, "zzz", "zzz")
        self.assertEqual(convert_unit(5, "km", "km"), 5)
        self.assertEqual(convert_unit(100, "c", "celsius"), 100)

    def test_help_covers_every_builtin_and_unit(self):
        covered = functions_help()
        for name in BUILTIN_FUNCTIONS:
            self.assertIn(name, covered)
        units = units_help()
        for unit in UNIT_TABLE:
            self.assertIn(unit, units)
        for word in ("celsius", "fahrenheit", "kelvin"):
            self.assertIn(word, units)

    def test_user_functions(self):
        self.assertEqual(self.evaluate("f(x)=x^2+1; f(3)"), 10)
        self.assertEqual(self.evaluate("g(x, y)=x+y; g(2, 3)"), 5)

    def test_functions(self):
        self.assertEqual(self.evaluate("sqrt(16)"), 4)
        self.assertEqual(self.evaluate("min(3, 1, 2)"), 1)
        self.assertEqual(self.evaluate("max(3, 1, 2)"), 3)
        self.assertEqual(self.evaluate("clamp(8, 0, 5)"), 5)
        self.assertEqual(self.evaluate("isprime(7)"), 1)
        self.assertEqual(self.evaluate("isprime(8)"), 0)
        self.assertEqual(self.evaluate("ncr(5, 2)"), 10)
        with self.assertRaises(EngineError):
            self.evaluate("ncr(1e20, 1000000)")
        with self.assertRaises(EngineError):
            self.evaluate("npr(1e9, 1000000)")
        root = self.evaluate("(-8)^0.5")
        self.assertAlmostEqual(root.real, 0, places=12)
        self.assertAlmostEqual(root.imag, math.sqrt(8), places=12)
        root = self.evaluate("pow(-8, 0.5)")
        self.assertAlmostEqual(root.real, 0, places=12)
        self.assertAlmostEqual(root.imag, math.sqrt(8), places=12)
        with self.assertRaises(EngineError):
            self.evaluate("pow(0, -1)")

    def test_constants(self):
        self.assertAlmostEqual(self.evaluate("pi*2"), 6.283185307179586, places=12)

    def test_unknown_variable(self):
        with self.assertRaises(EngineError):
            self.evaluate("no_such_variable")

    def test_reset_preserves_settings_and_memory(self):
        ctx = Context()
        ctx.radix = 16
        ctx.memory = 42.0
        ctx.has_memory = True
        ctx.set_var("x", 9)
        ctx.reset()
        assert ctx.radix == 16
        assert ctx.memory == 42.0
        assert ctx.has_memory is True
        assert "x" not in ctx.vars

    def test_plot_spec(self):
        funcs, low, high = parse_plot_spec("sin(x), cos(x) -6.28 6.28")
        self.assertEqual(funcs, ["sin(x)", "cos(x)"])
        self.assertEqual((low, high), (-6.28, 6.28))
        funcs, low, high = parse_plot_spec("sin(x)")
        self.assertEqual(funcs, ["sin(x)"])
        self.assertEqual((low, high), (-10.0, 10.0))
        funcs, low, high = parse_plot_spec("max(x, 0)")
        self.assertEqual(funcs, ["max(x, 0)"])
        self.assertEqual((low, high), (-10.0, 10.0))
        funcs, low, high = parse_plot_spec("x + 1")
        self.assertEqual(funcs, ["x + 1"])
        self.assertEqual((low, high), (-10.0, 10.0))
        expression, low, high = parse_table_spec("x^2 -5 5")
        self.assertEqual((expression, low, high), ("x^2", -5.0, 5.0))
        expression, low, high = parse_table_spec("x + 1")
        self.assertEqual((expression, low, high), ("x + 1", -10.0, 10.0))

    def test_unit_conversion(self):
        self.assertAlmostEqual(convert_unit(1, "km", "m"), 1000.0)
        self.assertAlmostEqual(convert_unit(100, "c", "f"), 212.0)
        self.assertAlmostEqual(convert_unit(32, "fahrenheit", "celsius"), 0.0)
        self.assertAlmostEqual(convert_unit(1, "gb", "mib"), 1000.0 * 1000 * 1000 / 1048576)
        with self.assertRaises(EngineError):
            convert_unit(1, "km", "kg")
        with self.assertRaises(EngineError):
            convert_unit(1, "km", "zzz")
        with self.assertRaises(EngineError):
            convert_unit(-300, "c", "k")

    def test_explain_tree(self):
        tree = format_ast(parse_expression("2+3*4"))
        self.assertIn("Binary +", tree)
        self.assertIn("Binary *", tree)
        self.assertEqual(tree.count("Binary"), 2)
        self.assertIn("Num 4", tree)

    def test_complex_numbers(self):
        self.assertEqual(self.evaluate("i*i"), -1)
        self.assertEqual(self.evaluate("sqrt(-1)"), 1j)
        self.assertEqual(self.evaluate("abs(3+4i)"), 5)
        self.assertAlmostEqual(self.evaluate("arg(i)"), math.pi / 2, places=12)
        self.assertEqual(self.evaluate("conj(2+3i)"), 2 - 3j)
        self.assertEqual(self.evaluate("re(2+3i)"), 2)
        self.assertEqual(self.evaluate("im(2+3i)"), 3)

    def test_distribution_and_linear_algebra_functions(self):
        self.assertAlmostEqual(self.evaluate("normpdf(0,0,1)"), math.exp(0) / math.sqrt(2 * math.pi), places=12)
        self.assertAlmostEqual(self.evaluate("normcdf(0,0,1)"), 0.5, places=12)
        self.assertAlmostEqual(self.evaluate("binompdf(2,3,0.5)"), 0.375, places=12)
        self.assertAlmostEqual(self.evaluate("binomcdf(2,3,0.5)"), 0.875, places=12)
        self.assertEqual(self.evaluate("binompdf(0,10,0)"), 1)
        self.assertEqual(self.evaluate("binompdf(10,10,1)"), 1)
        self.assertEqual(self.evaluate("binomcdf(9,10,1)"), 0)
        with self.assertRaises(EngineError):
            self.evaluate("binompdf(1, 1000001, 0.5)")
        self.assertAlmostEqual(self.evaluate("poissonpdf(0,2)"), math.exp(-2), places=12)
        self.assertEqual(self.evaluate("det2(1,2,3,4)"), -2)
        self.assertEqual(self.evaluate("det3(1,2,3,0,1,4,5,6,0)"), 1)
        self.assertEqual(self.evaluate("modpow(7, 3, 9)"), 1)
        self.assertEqual(self.evaluate("divcount(12)"), 6)
        self.assertEqual(self.evaluate("totient(18)"), 6)
        self.assertEqual(self.evaluate("floordiv(13,4)"), 3)
        self.assertEqual(self.evaluate("ceildiv(13,4)"), 4)
        with self.assertRaises(EngineError):
            self.evaluate("normpdf(0,0,0)")
        with self.assertRaises(EngineError):
            self.evaluate("binompdf(4,3,0.5)")

    def test_real_valued_complex_arguments_to_builtins(self):
        self.assertAlmostEqual(self.evaluate("cbrt(i*i)"), -1)
        self.assertAlmostEqual(self.evaluate("sin(i*i)"), -0.8414709848078965, places=12)
        self.assertAlmostEqual(self.evaluate("exp(i*i)"), math.exp(-1), places=12)
        self.assertAlmostEqual(self.evaluate("atan(i*i)"), -math.pi / 4, places=12)
        self.assertAlmostEqual(self.evaluate("asin(i*i)"), -math.pi / 2, places=12)
        self.assertEqual(self.evaluate("round(i*i)"), -1)
        with self.assertRaises(EngineError):
            self.evaluate("log(i*i)")
        with self.assertRaises(EngineError):
            self.evaluate("asin(2+0i)")
        with self.assertRaises(EngineError):
            self.evaluate("atan(i)")
        with self.assertRaises(EngineError):
            self.evaluate("mod(3.5, 1e-308)")

    def test_radix_formatting(self):
        self.assertEqual(format_value(255, 16), "0xff")
        self.assertEqual(format_value(5, 2), "0b101")
        self.assertEqual(format_value(-10, 16), "-0xa")
        self.assertIn("e", format_value(1234, 0))
        self.assertEqual(format_value(1234.5, 16), "1234.5")

    def test_number_number_implicit_multiplication_is_rejected(self):
        for text in ("1 000", "1.2.3"):
            with self.assertRaises(EngineError):
                self.evaluate(text)

    def test_prime_helpers_reject_non_integers_and_negatives(self):
        with self.assertRaises(EngineError):
            self.evaluate("isprime(2.5)")
        with self.assertRaises(EngineError):
            self.evaluate("prevprime(-5)")
        self.assertEqual(self.evaluate("isprime(-7)"), 1)
        self.assertEqual(self.evaluate("prevprime(2.5)"), 2)

    def test_integer_functions_reject_fractions_and_extra_args(self):
        # Regression: int() truncation made ncr(5.9,2.9) silently mean
        # ncr(5,2); extra args to unary/binary builtins were dropped.
        for text in ("ncr(5.9,2)", "npr(5,2.5)", "gcd(12.9,8)", "lcm(4.5,6)",
                     "sin(1,2)", "sqrt(4,9)", "hypot(3,4,5)", "mod(10,3,2)"):
            with self.assertRaises(EngineError, msg=text):
                self.evaluate(text)
        self.assertEqual(self.evaluate("gcd(12,18,30)"), 6)
        self.assertEqual(self.evaluate("lcm(4,6,8)"), 24)
        self.assertEqual(self.evaluate("gcd(12)"), 12)

    def test_logistic_saturates_instead_of_overflowing(self):
        self.assertEqual(self.evaluate("logistic(-1000)"), 0.0)
        self.assertEqual(self.evaluate("logistic(1000)"), 1.0)
        self.assertAlmostEqual(self.evaluate("logistic(0)"), 0.5)

    def evaluate(self, text):
        ctx = Context()
        results = eval_statements(text, ctx)
        for value in reversed(results):
            if value is not None:
                return value
        self.fail("no result")

if __name__ == "__main__":
    unittest.main()
