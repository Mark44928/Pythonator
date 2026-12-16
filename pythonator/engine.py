import cmath
import math
import re
import statistics
from dataclasses import dataclass


class EngineError(Exception):
    """Evaluation or parse error; optional column points at the offending token."""

    def __init__(self, message, column=None):
        super().__init__(message)
        self.column = column

@dataclass(frozen=True)
class Num:
    value: float

@dataclass(frozen=True)
class Var:
    name: str

@dataclass(frozen=True)
class Unary:
    op: str
    expr: object

@dataclass(frozen=True)
class Binary:
    op: str
    left: object
    right: object

@dataclass(frozen=True)
class Call:
    name: str
    args: tuple

NUMBER = re.compile(r"0x[0-9a-fA-F_]+|0b[01_]+|0o[0-7_]+|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
OPS = "+-*/^%!(),="

# Parser recursion guard: parentheses, calls, unary chains and implicit
# multiplication nest Python frames (~2 per level); beyond this depth the
# interpreter would raise RecursionError and crash the REPL instead of
# reporting a clean error.
MAX_PARSE_DEPTH = 200

def tokenize_with_offsets(text):
    out = []
    offsets = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        for kind, pattern in (("number", NUMBER), ("name", NAME)):
            match = pattern.match(text, i)
            if match:
                out.append((kind, match.group(0)))
                offsets.append(i)
                i = match.end()
                break
        else:
            if text[i] in OPS:
                out.append(("op", text[i]))
                offsets.append(i)
                i += 1
            else:
                raise EngineError(f"unexpected character {text[i]!r}", column=i + 1)
    return out, offsets

def tokenize(text):
    return tokenize_with_offsets(text)[0]

class Parser:
    def __init__(self, tokens, offsets=None):
        self.tokens = tokens
        self.offsets = offsets or []
        self.pos = 0
        self.depth = 0

    def column_at(self, index):
        if not self.offsets:
            return None
        if index >= len(self.offsets):
            return self.offsets[-1] + 1
        return self.offsets[index] + 1

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def advance(self):
        token = self.peek()
        self.pos += 1
        return token

    def parse(self):
        if not self.tokens:
            raise EngineError("empty expression")
        node = self.parse_expression(0)
        if self.peek() is not None:
            value = self.peek()[1]
            raise EngineError(f"unexpected token {value!r}", column=self.column_at(self.pos))
        return node

    def parse_expression(self, rbp):
        self.depth += 1
        if self.depth > MAX_PARSE_DEPTH:
            raise EngineError("expression nested too deeply", column=self.column_at(self.pos))
        try:
            return self._parse_expression(rbp)
        finally:
            self.depth -= 1

    def _parse_expression(self, rbp):
        token = self.peek()
        if token is None:
            raise EngineError("unexpected end of expression", column=self.column_at(self.pos))
        node = self.nud(token)
        while True:
            token = self.peek()
            if token is None:
                break
            kind, value = token
            if kind == "op" and value in "!%":
                if 35 <= rbp:
                    break
                self.advance()
                node = Unary(value, node)
                continue
            implicit = (
                kind == "name" or (kind == "op" and value == "(") or
                (kind == "number" and not isinstance(node, Num))
            )
            if implicit:
                lbp = 20
            elif kind == "op" and value in "+-*/^":
                lbp = {"+" : 10, "-" : 10, "*" : 20, "/" : 20, "^" : 30}[value]
            else:
                break
            if lbp <= rbp:
                break
            if not implicit:
                self.advance()
            if implicit:
                node = Binary("*", node, self.parse_expression(lbp + 1))
            else:
                rhs_rbp = lbp - 1 if value == "^" else lbp + 1
                node = Binary(value, node, self.parse_expression(rhs_rbp))
        return node

    def nud(self, token):
        kind, value = token
        if kind == "number":
            index = self.pos
            self.advance()
            try:
                return Num(parse_number(value))
            except EngineError as exc:
                raise EngineError(str(exc), column=self.column_at(index)) from exc
        if kind == "name":
            self.advance()
            if self.peek() and self.peek() == ("op", "("):
                self.advance()
                args = []
                if not (self.peek() and self.peek() == ("op", ")")):
                    while True:
                        args.append(self.parse_expression(0))
                        if self.peek() == ("op", ","):
                            self.advance()
                            continue
                        break
                if not self.peek() or self.peek() != ("op", ")"):
                    raise EngineError("missing )", column=self.column_at(self.pos))
                self.advance()
                return Call(value.lower(), tuple(args))
            return Var(value)
        if kind == "op":
            if value == "(":
                self.advance()
                node = self.parse_expression(0)
                if not self.peek() or self.peek() != ("op", ")"):
                    raise EngineError("missing )", column=self.column_at(self.pos))
                self.advance()
                return node
            if value == "-":
                self.advance()
                return Unary("-", self.parse_expression(15))
            if value == "+":
                self.advance()
                return self.parse_expression(15)
        raise EngineError(f"unexpected token {value!r}", column=self.column_at(self.pos))

def parse_number(text):
    cleaned = text.replace("_", "")
    try:
        if cleaned.startswith("0x"):
            return float(int(cleaned, 16))
        if cleaned.startswith("0b"):
            return float(int(cleaned, 2))
        if cleaned.startswith("0o"):
            return float(int(cleaned, 8))
        return float(cleaned)
    except (ValueError, OverflowError) as exc:
        raise EngineError(f"invalid number {text!r}") from exc

CONSTANTS = {
    "pi": math.pi,
    "tau": math.tau,
    "phi": (1 + math.sqrt(5)) / 2,
    "grav": 9.80665,
    "G": 6.67430e-11,
    "kB": 1.380649e-23,
    "R": 8.314462618,
    "NA": 6.02214076e23,
    "c": 299792458.0,
    "h": 6.62607015e-34,
    "hbar": 1.054571817e-34,
    "sigma": 5.670374419e-8,
    "eps0": 8.8541878128e-12,
    "mu0": 1.25663706212e-6,
    "u": 1.66053906660e-27,
    "m_e": 9.1093837015e-31,
    "m_p": 1.67262192369e-27,
    "e": math.e,
    "i": 1j,
}
BUILTIN_FUNCTIONS = {
    "sqrt", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan",
    "asinh", "acosh", "atanh", "log", "log2", "ln", "exp", "abs",
    "floor", "ceil", "round", "sign", "isprime", "nextprime", "prevprime",
    "min", "max", "clamp", "gcd", "lcm", "pow", "mod", "hypot",
    "ncr", "npr", "fact", "arg", "re", "im", "conj",
    "normpdf", "normcdf", "binompdf", "binomcdf", "poissonpdf", "poissoncdf",
    "logistic", "erf", "det2", "det3", "divcount", "totient",
    "modpow", "floordiv", "ceildiv", "atan2", "from_base",
    "sum", "mean", "median", "variance", "stddev",
}
RESERVED = set(CONSTANTS) | BUILTIN_FUNCTIONS | {"ans"}

# Conversion factors against one base unit per category; temperature is special.
UNIT_TABLE = {
    "m": (0, 1.0), "km": (0, 1000.0), "cm": (0, 0.01), "mm": (0, 0.001),
    "mi": (0, 1609.344), "yd": (0, 0.9144), "ft": (0, 0.3048), "in": (0, 0.0254),
    "nmi": (0, 1852.0),
    "kg": (1, 1.0), "g": (1, 0.001), "mg": (1, 1e-6), "lb": (1, 0.45359237),
    "oz": (1, 0.028349523125), "st": (1, 6.35029318), "tonne": (1, 1000.0),
    "m/s": (2, 1.0), "km/h": (2, 0.2777777777777778), "mph": (2, 0.44704),
    "kn": (2, 0.5144444444444445),
    "l": (3, 1.0), "ml": (3, 0.001), "m3": (3, 1000.0), "gal": (3, 3.785411784),
    "qt": (3, 0.946352946), "pt": (3, 0.473176473), "cup": (3, 0.2365882365),
    "floz": (3, 0.0295735295625),
    "m2": (4, 1.0), "km2": (4, 1e6), "ha": (4, 10000.0), "acre": (4, 4046.8564224),
    "ft2": (4, 0.09290304), "in2": (4, 0.00064516),
    "b": (5, 1.0), "kb": (5, 1000.0), "mb": (5, 1e6), "gb": (5, 1e9),
    "tb": (5, 1e12), "kib": (5, 1024.0), "mib": (5, 1048576.0),
    "gib": (5, 1073741824.0), "tib": (5, 1099511627776.0),
    "s": (6, 1.0), "min": (6, 60.0), "h": (6, 3600.0), "day": (6, 86400.0),
    "week": (6, 604800.0),
    "j": (7, 1.0), "kj": (7, 1000.0), "cal": (7, 4.184), "kcal": (7, 4184.0),
    "wh": (7, 3600.0), "kwh": (7, 3600000.0),
    "pa": (8, 1.0), "kpa": (8, 1000.0), "bar": (8, 100000.0), "atm": (8, 101325.0),
    "psi": (8, 6894.757293168), "mmhg": (8, 133.322387415),
    "rad": (9, 1.0), "deg": (9, math.pi / 180), "grad": (9, math.pi / 200),
}
_TEMP = {"c": "c", "celsius": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}

def convert_unit(value, source, target):
    source = source.lower()
    target = target.lower()
    if (source not in _TEMP and source not in UNIT_TABLE) or (target not in _TEMP and target not in UNIT_TABLE):
        raise EngineError("unknown unit")
    if source == target:
        return value
    if source in _TEMP or target in _TEMP:
        if source not in _TEMP or target not in _TEMP:
            raise EngineError("temperature units cannot mix with other categories")
        celsius = value if _TEMP[source] == "c" else (value - 32) * 5 / 9 if _TEMP[source] == "f" else value - 273.15
        if celsius < -273.15:
            raise EngineError("temperature is below absolute zero")
        kind = _TEMP[target]
        return celsius if kind == "c" else celsius * 9 / 5 + 32 if kind == "f" else celsius + 273.15
    source_category, source_factor = UNIT_TABLE[source]
    target_category, target_factor = UNIT_TABLE[target]
    if source_category != target_category:
        raise EngineError("units belong to different categories")
    return value * source_factor / target_factor

def is_finite(value):
    if isinstance(value, complex):
        return math.isfinite(value.real) and math.isfinite(value.imag)
    return math.isfinite(value)

def is_real(value):
    return not isinstance(value, complex) or value.imag == 0

def finite_real(value, label="argument"):
    if not is_real(value) or not is_finite(value):
        raise EngineError(f"{label} must be a finite real number")
    return value.real if isinstance(value, complex) else value

def is_prime(number):
    if isinstance(number, complex) or not math.isfinite(number) or number > 1e12:
        raise EngineError("isprime out of range")
    if number != math.floor(number):
        raise EngineError("isprime expects an integer")
    n = math.floor(abs(number))
    if n < 2:
        return 0.0
    if n == 2:
        return 1.0
    if n % 2 == 0:
        return 0.0
    d = 3
    while d <= n // d:
        if n % d == 0:
            return 0.0
        d += 2
    return 1.0

def next_prime(number):
    if isinstance(number, complex) or not math.isfinite(number) or number > 1e12:
        raise EngineError("nextprime out of range")
    n = math.floor(abs(number)) + 1
    if n <= 2:
        return 2.0
    if n % 2 == 0:
        n += 1
    while not is_prime(n):
        n += 2
        if n > 1e12:
            raise EngineError("nextprime out of range")
    return float(n)

def prev_prime(number):
    if isinstance(number, complex) or not math.isfinite(number) or number > 1e12:
        raise EngineError("prevprime out of range")
    if number < 2:
        raise EngineError("prevprime: no prime strictly before argument")
    n = math.ceil(number) - 1
    if n < 2:
        raise EngineError("prevprime: no prime strictly before argument")
    if n == 2:
        return 2.0
    if n % 2 == 0:
        n -= 1
    while not is_prime(n):
        n -= 2
        if n < 2:
            raise EngineError("prevprime: no prime strictly before argument")
    return float(n)

class Context:
    def __init__(self):
        self.vars = dict(CONSTANTS)
        self.vars["ans"] = 0.0
        self.functions = {}
        self.angle = "rad"
        self.radix = 10
        self.memory = 0.0
        self.has_memory = False
        self.depth = 0

    def reset(self):
        self.vars = dict(CONSTANTS)
        self.vars["ans"] = 0.0
        self.functions = {}
        self.depth = 0

    def get(self, name):
        if name in self.vars:
            return self.vars[name]
        raise EngineError(f"unknown variable {name!r}")

    def set_var(self, name, value):
        if name in CONSTANTS:
            raise EngineError(f"{name} is a built-in constant")
        if name in BUILTIN_FUNCTIONS:
            raise EngineError(f"{name} is a built-in function")
        self.vars[name] = value

    def set_function(self, name, params, body):
        name = name.lower()
        if name in CONSTANTS:
            raise EngineError(f"{name} is a built-in constant")
        if name in BUILTIN_FUNCTIONS:
            raise EngineError(f"{name} is a built-in function")
        self.functions[name] = (params, body)

def factorial(value):
    if isinstance(value, complex) or not math.isfinite(value) or value < 0 or value != math.floor(value) or value > 170:
        raise EngineError("factorial argument must be a non-negative integer <= 170")
    n = math.floor(value)
    result = 1
    for item in range(2, n + 1):
        result *= item
    return float(result)

def _whole(value, label, maximum=10**12):
    number = finite_real(value, label)
    if number < 0 or number > maximum or number != math.floor(number):
        raise EngineError(f"{label} must be a non-negative integer <= {maximum}")
    return int(number)

def _divcount(number):
    n = _whole(number, "divcount argument")
    if n == 0:
        return float("inf")
    count = 0
    d = 1
    while d <= n // d:
        if n % d == 0:
            count += 2 if d * d != n else 1
        d += 1
    return float(count)

def _totient(number):
    n = _whole(number, "totient argument", 10**9)
    if n <= 1:
        return 1.0 if n == 1 else 0.0
    result = n
    factor = 2
    rest = n
    while factor * factor <= rest:
        if rest % factor == 0:
            result -= result // factor
            while rest % factor == 0:
                rest //= factor
        factor += 1 if factor == 2 else 2
    if rest > 1:
        result -= result // rest
    return float(result)

def _modpow(base, exponent, modulus):
    base_value = finite_real(base, "modpow base")
    # Reject fractions instead of int()-truncating them: modpow(7.5, 3, 9)
    # silently computing 7**3 mod 9 produces a plausible wrong answer.
    if base_value != math.floor(base_value) or abs(base_value) > 10**15:
        raise EngineError("modpow base must be an integer with |base| <= 10^15")
    base_i = int(base_value)
    exp_i = _whole(exponent, "modpow exponent", 10**12)
    mod_i = _whole(modulus, "modpow modulus", 10**15)
    if mod_i == 0:
        raise EngineError("modpow modulus cannot be zero")
    return float(pow(base_i, exp_i, mod_i))

def _from_base(digits, radix):
    number = finite_real(digits, "from_base digits")
    if number < 0 or number > 10**15 or number != math.floor(number):
        raise EngineError("from_base digits must be a non-negative integer <= 10^15")
    radix_value = finite_real(radix, "from_base radix")
    if radix_value != math.floor(radix_value) or not 2 <= radix_value <= 10:
        raise EngineError("from_base radix must be an integer between 2 and 10")
    base = int(radix_value)
    value = 0
    for char in str(int(number)):
        digit = int(char)
        if digit >= base:
            raise EngineError(f"from_base: digit {digit} is invalid in base {base}")
        value = value * base + digit
    return float(value)

def _log_comb(n, r):
    try:
        return math.lgamma(n + 1) - math.lgamma(r + 1) - math.lgamma(n - r + 1)
    except (OverflowError, ValueError):
        return math.inf

def _log_perm(n, r):
    try:
        return math.lgamma(n + 1) - math.lgamma(n - r + 1)
    except (OverflowError, ValueError):
        return math.inf

def _log_result_fits(log_value):
    return math.isfinite(log_value) and log_value <= math.log(1.7976931348623157e308)

def to_angle(value, mode):
    return math.degrees(value) if mode == "deg" else math.degrees(value) * (10 / 9) if mode == "grad" else value

def from_angle(value, mode):
    return math.radians(value) if mode == "deg" else math.radians(value) * 0.9 if mode == "grad" else value

def format_ast(node):
    lines = []

    def walk(item, prefix="", is_last=True):
        branch = "└─ " if is_last else "├─ "
        if isinstance(item, Num):
            lines.append(f"{prefix}{branch}Num {format_number(item.value)}")
            return
        if isinstance(item, Var):
            lines.append(f"{prefix}{branch}Var {item.name}")
            return
        if isinstance(item, Unary):
            label = {"-": "Negate", "!": "Factorial", "%": "Percent"}.get(item.op, item.op)
            lines.append(f"{prefix}{branch}{label}")
            child_prefix = prefix + ("   " if is_last else "│  ")
            walk(item.expr, child_prefix, True)
            return
        if isinstance(item, Binary):
            lines.append(f"{prefix}{branch}Binary {item.op}")
            child_prefix = prefix + ("   " if is_last else "│  ")
            walk(item.left, child_prefix, False)
            walk(item.right, child_prefix, True)
            return
        if isinstance(item, Call):
            lines.append(f"{prefix}{branch}Call {item.name}(")
            child_prefix = prefix + ("   " if is_last else "│  ")
            for index, arg in enumerate(item.args):
                walk(arg, child_prefix, index == len(item.args) - 1)
            return
        lines.append(f"{prefix}{branch}Unknown")

    lines.append("Expression")
    walk(node, "", True)
    return "\n".join(lines)

def eval_node(node, ctx):
    if isinstance(node, Num):
        return node.value
    if isinstance(node, Var):
        return ctx.get(node.name)
    if isinstance(node, Unary):
        value = eval_node(node.expr, ctx)
        if node.op == "-":
            return -value
        if node.op == "!":
            return factorial(value)
        if node.op == "%":
            return value / 100.0
    if isinstance(node, Binary):
        left = eval_node(node.left, ctx)
        if node.op in ("+", "-") and isinstance(node.right, Unary) and node.right.op == "%":
            amount = left * eval_node(node.right.expr, ctx) / 100.0
            return left + amount if node.op == "+" else left - amount
        right = eval_node(node.right, ctx)
        if node.op == "+":
            return left + right
        if node.op == "-":
            return left - right
        if node.op == "*":
            return left * right
        if node.op == "/":
            if right == 0:
                raise EngineError("division by zero")
            return left / right
        if node.op == "^":
            try:
                result = left ** right
            except OverflowError as exc:
                raise EngineError("power overflow") from exc
            except ValueError as exc:
                raise EngineError(str(exc)) from exc
            except ZeroDivisionError as exc:
                raise EngineError("division by zero") from exc
            if not is_finite(result):
                raise EngineError("power overflow")
            return result
    if isinstance(node, Call):
        return call_function(node, ctx)
    raise EngineError("invalid expression")

def call_function(node, ctx):
    try:
        return _call_function(node, ctx)
    except EngineError:
        raise
    except (ValueError, OverflowError) as exc:
        raise EngineError(str(exc)) from exc
    except RecursionError as exc:
        raise EngineError("recursion too deep") from exc

def _call_function(node, ctx):
    values = [eval_node(arg, ctx) for arg in node.args]
    name = node.name.lower()
    if name in ctx.functions:
        params, body = ctx.functions[name]
        if len(values) != len(params):
            raise EngineError(f"{name} expects {len(params)} argument(s)")
        if ctx.depth >= 64:
            raise EngineError("recursion too deep")
        saved = {param: ctx.vars.get(param) for param in params}
        ctx.depth += 1
        try:
            for param, value in zip(params, values):
                # Bind params directly (not set_var) so names like "pi" can
                # shadow built-ins inside the function body, matching the
                # C++ engine's local-frame semantics.
                ctx.vars[param] = value
            return eval_node(body, ctx)
        finally:
            ctx.depth -= 1
            for param in params:
                if saved[param] is None:
                    ctx.vars.pop(param, None)
                else:
                    ctx.vars[param] = saved[param]
    if len(values) == 0:
        raise EngineError(f"{name} expects at least one argument")
    # Exact-arity builtins: the C++ engine rejects extra arguments
    # (sin(1,2) is an error there); silently ignoring them here made
    # typos produce plausible wrong answers. Variadic (min/max/sum/mean/
    # median/variance/stddev/gcd/lcm) and flexible (log, round) names are
    # exempt — they validate their own counts below.
    _UNARY = {
        "sqrt", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan",
        "asinh", "acosh", "atanh", "log2", "ln", "exp", "abs", "floor",
        "ceil", "sign", "isprime", "nextprime", "prevprime", "fact",
        "arg", "re", "im", "conj", "logistic", "erf", "divcount", "totient",
    }
    _BINARY = {
        "pow", "mod", "hypot", "ncr", "npr", "atan2", "floordiv",
        "ceildiv", "from_base",
    }
    if name in _UNARY and len(values) != 1:
        raise EngineError(f"{name} expects 1 argument")
    if name in _BINARY and len(values) != 2:
        raise EngineError(f"{name} expects 2 arguments")
    first = values[0]
    if is_real(first) and isinstance(first, complex):
        # Arithmetic can produce complex values with a zero imaginary part;
        # built-ins that use math.* must receive a plain float.
        first = first.real
    if name == "sqrt": return cmath.sqrt(first)
    if name == "cbrt":
        if not is_real(first):
            return cmath.exp(cmath.log(first) / 3)
        return math.copysign(abs(first) ** (1 / 3), first)
    if name == "sin": return cmath.sin(first) if not is_real(first) else math.sin(from_angle(first, ctx.angle))
    if name == "cos": return cmath.cos(first) if not is_real(first) else math.cos(from_angle(first, ctx.angle))
    if name == "tan": return cmath.tan(first) if not is_real(first) else math.tan(from_angle(first, ctx.angle))
    if name == "asin":
        if not is_real(first): return cmath.asin(first)
        return to_angle(math.asin(first), ctx.angle) if -1 <= first <= 1 else _math_error("asin out of [-1, 1]")
    if name == "acos":
        if not is_real(first): return cmath.acos(first)
        return to_angle(math.acos(first), ctx.angle) if -1 <= first <= 1 else _math_error("acos out of [-1, 1]")
    if name == "atan": return cmath.atan(first) if not is_real(first) else to_angle(math.atan(first), ctx.angle)
    if name == "atan2":
        y = finite_real(first, "atan2 argument")
        x = finite_real(values[1], "atan2 argument")
        return to_angle(math.atan2(y, x), ctx.angle)
    if name == "asinh": return cmath.asinh(first) if not is_real(first) else math.asinh(first)
    if name == "acosh":
        if not is_real(first): return cmath.acosh(first)
        return math.acosh(first) if first >= 1 else _math_error("acosh of value less than 1")
    if name == "atanh":
        if not is_real(first): return cmath.atanh(first)
        return math.atanh(first) if -1 < first < 1 else _math_error("atanh out of (-1, 1)")
    if name == "log":
        if not is_real(first):
            if len(values) > 1:
                raise EngineError("log base needs a real argument")
            return cmath.log10(first)
        if len(values) > 1:
            if len(values) != 2:
                raise EngineError("log takes x, or x and a base")
            base = finite_real(values[1], "log base")
            if first <= 0:
                return _math_error("log of non-positive number")
            if base <= 0 or base == 1:
                raise EngineError("log base must be positive and not 1")
            return math.log(first) / math.log(base)
        return math.log10(first) if first > 0 else _math_error("log of non-positive number")
    if name == "log2":
        if not is_real(first): return cmath.log(first, 2)
        return math.log2(first) if first > 0 else _math_error("log2 of non-positive number")
    if name == "ln":
        if not is_real(first): return cmath.log(first)
        return math.log(first) if first > 0 else _math_error("ln of non-positive number")
    if name == "exp":
        try:
            return cmath.exp(first) if not is_real(first) else math.exp(first)
        except OverflowError as exc:
            raise EngineError("exp overflow") from exc
    if name == "abs": return abs(first)
    if name in ("floor", "ceil", "round"):
        value = finite_real(first, name)
        if name == "floor":
            return math.floor(value)
        if name == "ceil":
            return math.ceil(value)
        if len(values) > 1:
            if len(values) != 2:
                raise EngineError("round takes x, or x and a digit count")
            digits = finite_real(values[1], "round digits")
            if digits != math.floor(digits) or abs(digits) > 100:
                raise EngineError("round digits must be an integer with |digits| <= 100")
            return round(value, int(digits))
        return round(value)
    if name == "sign":
        if not is_real(first):
            return first / abs(first) if first != 0 else 0j
        return math.copysign(1.0, first) if first != 0 else 0.0
    if name == "arg": return cmath.phase(first)
    if name == "re": return first.real if isinstance(first, complex) else first
    if name == "im": return first.imag if isinstance(first, complex) else 0.0
    if name == "conj": return first.conjugate() if isinstance(first, complex) else first
    if name == "isprime":
        return is_prime(finite_real(first, "isprime argument"))
    if name == "nextprime":
        return next_prime(finite_real(first, "nextprime argument"))
    if name == "prevprime":
        return prev_prime(finite_real(first, "prevprime argument"))
    if name == "min":
        return min(finite_real(value, "min argument") for value in values)
    if name == "max":
        return max(finite_real(value, "max argument") for value in values)
    if name in ("sum", "mean", "median", "variance", "stddev"):
        data = [finite_real(value, f"{name} argument") for value in values]
        if name == "sum":
            return math.fsum(data)
        if name == "mean":
            return statistics.fmean(data)
        if name == "median":
            return float(statistics.median(data))
        if name == "variance":
            return statistics.pvariance(data)
        return statistics.pstdev(data)
    if name == "clamp":
        if len(values) != 3:
            raise EngineError("clamp expects 3 arguments")
        low, high = finite_real(values[1], "clamp argument"), finite_real(values[2], "clamp argument")
        return min(max(finite_real(first, "clamp argument"), low), high)
    if name == "gcd":
        # Variadic like the C++ engine; the old 2-arg form silently dropped
        # extras and truncated fractions via int().
        result = 0
        for value in values:
            result = math.gcd(result, _whole(value, "gcd argument"))
        return float(result)
    if name == "lcm":
        result = 1
        zero = False
        for value in values:
            item = _whole(value, "lcm argument")
            if item == 0:
                zero = True
                continue
            result = result // math.gcd(result, item) * item
        if zero:
            return 0.0
        try:
            return float(result)
        except OverflowError as exc:
            raise EngineError("lcm result too large") from exc
    if name == "pow":
        try:
            result = first ** values[1]
        except OverflowError as exc:
            raise EngineError("power overflow") from exc
        except ZeroDivisionError as exc:
            raise EngineError("division by zero") from exc
        if not is_finite(result):
            raise EngineError("power overflow")
        return result
    if name == "mod":
        a = finite_real(first, "mod argument")
        b = finite_real(values[1], "mod argument")
        if b == 0:
            raise EngineError("mod expects a non-zero divisor")
        return a - b * math.floor(a / b)
    if name == "hypot":
        return math.hypot(finite_real(first, "hypot argument"), finite_real(values[1], "hypot argument"))
    if name == "ncr":
        first = finite_real(first, "ncr argument")
        second = finite_real(values[1], "ncr argument")
        # _whole rejects fractions (int() silently truncated ncr(5.9,2.9) to
        # ncr(5,2)) and caps magnitude, matching the C++ engine's integer
        # requirement; out-of-range r keeps the established 0.0 result.
        n = _whole(first, "ncr argument")
        r = _whole(second, "ncr argument")
        if not (0 <= r <= n):
            return 0.0
        if r == 0 or r == n:
            return 1.0
        if r == 1 or r == n - 1:
            return float(n)
        # Reject before math.comb allocates a big integer: the float result is
        # all this API can return, so anything past its range is unusable.
        if not _log_result_fits(_log_comb(n, r)):
            raise EngineError("ncr result too large")
        try:
            return float(math.comb(n, r))
        except OverflowError as exc:
            raise EngineError("ncr result too large") from exc
    if name == "npr":
        first = finite_real(first, "npr argument")
        second = finite_real(values[1], "npr argument")
        n = _whole(first, "npr argument")
        r = _whole(second, "npr argument")
        if not (0 <= r <= n):
            return 0.0
        if r == 0:
            return 1.0
        if r == 1:
            return float(n)
        if not _log_result_fits(_log_perm(n, r)):
            raise EngineError("npr result too large")
        try:
            return float(math.perm(n, r))
        except OverflowError as exc:
            raise EngineError("npr result too large") from exc
    if name == "fact": return factorial(first)
    if name == "normpdf":
        if len(values) != 3:
            raise EngineError("normpdf expects x, mean and stddev")
        x, mu, sd = (finite_real(value, "normpdf argument") for value in values)
        if sd <= 0:
            raise EngineError("normpdf stddev must be positive")
        z = (x - mu) / sd
        return math.exp(-0.5 * z * z) / (sd * math.sqrt(2 * math.pi))
    if name == "normcdf":
        if len(values) != 3:
            raise EngineError("normcdf expects x, mean and stddev")
        x, mu, sd = (finite_real(value, "normcdf argument") for value in values)
        if sd <= 0:
            raise EngineError("normcdf stddev must be positive")
        return 0.5 * (1 + math.erf((x - mu) / (sd * math.sqrt(2))))
    if name == "binompdf":
        if len(values) != 3:
            raise EngineError("binompdf expects k, n and p")
        k = _whole(values[0], "binompdf k", 10**6)
        n = _whole(values[1], "binompdf n", 10**6)
        p = finite_real(values[2], "binompdf p")
        if p < 0 or p > 1 or k > n:
            raise EngineError("binompdf requires 0 <= p <= 1 and 0 <= k <= n")
        if p == 0:
            return 1.0 if k == 0 else 0.0
        if p == 1:
            return 1.0 if k == n else 0.0
        log_term = (math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
                    + k * math.log(p) + (n - k) * math.log1p(-p))
        return math.exp(log_term) if log_term > -745 else 0.0
    if name == "binomcdf":
        if len(values) != 3:
            raise EngineError("binomcdf expects k, n and p")
        k = _whole(values[0], "binomcdf k", 10**6)
        n = _whole(values[1], "binomcdf n", 10**6)
        p = finite_real(values[2], "binomcdf p")
        if p < 0 or p > 1 or k > n:
            raise EngineError("binomcdf requires 0 <= p <= 1 and 0 <= k <= n")
        if p == 0:
            return 1.0
        if p == 1:
            return 1.0 if k == n else 0.0
        term = math.exp(n * math.log1p(-p))
        total = term
        ratio = p / (1 - p)
        for index in range(1, k + 1):
            term *= (n - index + 1) / index * ratio
            total += term
        return min(1.0, max(0.0, total))
    if name == "poissonpdf":
        if len(values) != 2:
            raise EngineError("poissonpdf expects k and lambda")
        k = _whole(values[0], "poissonpdf k", 10**6)
        lam = finite_real(values[1], "poissonpdf lambda")
        if lam <= 0:
            raise EngineError("poissonpdf lambda must be positive")
        log_term = k * math.log(lam) - lam - math.lgamma(k + 1)
        return math.exp(log_term) if log_term > -745 else 0.0
    if name == "poissoncdf":
        if len(values) != 2:
            raise EngineError("poissoncdf expects k and lambda")
        k = _whole(values[0], "poissoncdf k", 10**6)
        lam = finite_real(values[1], "poissoncdf lambda")
        if lam <= 0:
            raise EngineError("poissoncdf lambda must be positive")
        term = math.exp(-lam)
        total = term
        for index in range(1, k + 1):
            term *= lam / index
            total += term
        return min(1.0, max(0.0, total))
    if name == "logistic":
        x = finite_real(first, "logistic argument")
        # Branch on sign so very negative x saturates to 0 instead of
        # overflowing exp() ("math range error" from logistic(-1000)).
        if x >= 0:
            return 1 / (1 + math.exp(-x))
        exp_x = math.exp(x)
        return exp_x / (1 + exp_x)
    if name == "erf":
        return math.erf(finite_real(first, "erf argument"))
    if name == "det2":
        if len(values) != 4:
            raise EngineError("det2 expects a, b, c, d")
        a, b, c, d = (finite_real(value, "det2 argument") for value in values)
        return a * d - b * c
    if name == "det3":
        if len(values) != 9:
            raise EngineError("det3 expects nine entries, rows first")
        m = [finite_real(value, "det3 argument") for value in values]
        return (m[0] * m[4] * m[8] + m[1] * m[5] * m[6] + m[2] * m[3] * m[7] -
                m[2] * m[4] * m[6] - m[1] * m[3] * m[8] - m[0] * m[5] * m[7])
    if name == "divcount":
        return _divcount(first)
    if name == "totient":
        return _totient(first)
    if name == "from_base":
        return _from_base(first, values[1])
    if name == "modpow":
        if len(values) != 3:
            raise EngineError("modpow expects base, exponent and modulus")
        return _modpow(values[0], values[1], values[2])
    if name == "floordiv":
        if len(values) != 2:
            raise EngineError("floordiv expects dividend and divisor")
        a, b = (finite_real(value, "floordiv argument") for value in values)
        if b == 0:
            raise EngineError("floordiv by zero")
        return math.floor(a / b)
    if name == "ceildiv":
        if len(values) != 2:
            raise EngineError("ceildiv expects dividend and divisor")
        a, b = (finite_real(value, "ceildiv argument") for value in values)
        if b == 0:
            raise EngineError("ceildiv by zero")
        return math.ceil(a / b)
    if name in ctx.vars:
        if len(values) != 1:
            raise EngineError(
                f"{name} is a variable, not a function; "
                f"variable calls take exactly one argument, like {name}(2+1)"
            )
        return ctx.get(name) * values[0]
    raise EngineError(f"unknown function {name!r}")

def _math_error(message):
    raise EngineError(message)

def split_statements(text):
    parts = []
    chunks = re.split(r";|\n", text)
    for chunk in chunks:
        value = chunk.strip()
        if value:
            parts.append(value)
    return parts

FUNCTION_DEF = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)\s*=\s*(.+)$")
VARIABLE_ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")

def parse_expression(text):
    tokens, offsets = tokenize_with_offsets(text)
    try:
        return Parser(tokens, offsets).parse()
    except RecursionError as exc:
        raise EngineError("expression nested too deeply") from exc

def eval_statements(text, ctx):
    results = []
    for statement in split_statements(text):
        function = FUNCTION_DEF.match(statement)
        if function:
            name, raw_params, body = function.groups()
            params = [part.strip() for part in raw_params.split(",") if part.strip()]
            for param in params:
                if not NAME.fullmatch(param):
                    raise EngineError(f"invalid parameter {param!r}")
            if len(set(params)) != len(params):
                raise EngineError(f"duplicate parameter in {name}")
            ctx.set_function(name.lower(), tuple(params), parse_expression(body))
            results.append(None)
            continue
        assignment = VARIABLE_ASSIGN.match(statement)
        if assignment and not statement.startswith("("):
            name, expr = assignment.groups()
            value = eval_node(parse_expression(expr), ctx)
            ctx.set_var(name, value)
            results.append(value)
            ctx.vars["ans"] = value
            continue
        value = eval_node(parse_expression(statement), ctx)
        ctx.vars["ans"] = value
        results.append(value)
    return results

def format_complex(value):
    if value.imag == 0:
        return format_number(value.real)
    re = format_number(value.real)
    im = format_number(abs(value.imag))
    if im == "1":
        im = ""
    sign = "-" if value.imag < 0 else "+"
    if value.real == 0:
        return ("-" if value.imag < 0 else "") + im + "i"
    return re + sign + im + "i"

# Integers up to 2**53 are exactly representable as IEEE 754 doubles, so a
# full-digit rendering is lossless there. Above that, printing every digit
# would claim precision the stored float does not have (e.g. 9199999999999999000
# is really stored as ...998976), so large integers switch to scientific form.
EXACT_INT_LIMIT = 2 ** 53

def format_number(value):
    if isinstance(value, complex):
        return format_complex(value)
    if math.isnan(value):
        return "nan"
    if value == math.inf:
        return "inf"
    if value == -math.inf:
        return "-inf"
    if value == 0:
        return "0"
    if value == math.floor(value) and abs(value) <= EXACT_INT_LIMIT:
        return str(int(value))
    text = format(value, ".12g")
    if "e" not in text and "E" not in text:
        return text.rstrip("0").rstrip(".") if "." in text else text
    return text.replace("e+0", "e").replace("e-0", "e-")

def format_value(value, radix=10):
    if isinstance(value, complex):
        if value.imag != 0:
            return format_complex(value)
        value = value.real
    if not math.isfinite(value):
        return format_number(value)
    if radix in (16, 2) and value == math.floor(value) and abs(value) <= EXACT_INT_LIMIT:
        negative = value < 0
        number = int(abs(value))
        if radix == 16:
            text = format(number, "x")
            return ("-" if negative else "") + "0x" + text
        return ("-" if negative else "") + "0b" + format(number, "b")
    if radix == 0:
        return format(value, ".6e")
    return format_number(value)
