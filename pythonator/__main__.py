import argparse
import json
import math
import os
import pathlib
import statistics
import sys
import tempfile

from . import __version__
from .engine import (
    BUILTIN_FUNCTIONS,
    FUNCTION_DEF,
    RESERVED,
    UNIT_TABLE,
    VARIABLE_ASSIGN,
    Context,
    EngineError,
    convert_unit,
    eval_node,
    eval_statements,
    format_ast,
    format_number,
    format_value,
    is_finite,
    parse_expression,
    split_statements,
)
from .lineedit import LineEditor
from .theme import color, get_theme, theme_names

BANNER = r"""
 ____        _   _                       _
|  _ \ _   _| |_| |__   ___  _ __   __ _| |_ ___  _ __
| |_) | | | | __| '_ \ / _ \| '_ \ / _` | __/ _ \| '__|
|  __/| |_| | |_| | | | (_) | | | | (_| | || (_) | |
|_|    \__, |\__|_| |_|\___/|_| |_|\__,_|\__\___/|_|
       |___/
"""

FLUFFLESS = False

def color_enabled():
    if FLUFFLESS:
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return sys.stdout.isatty() and os.environ.get("TERM", "") != "dumb"

def paint(value, text, bold=False, dim=False, italic=False):
    if not color_enabled():
        return text
    return color(value, text, bold=bold, dim=dim, italic=italic)

def config_path():
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = pathlib.Path(xdg).expanduser() if xdg else pathlib.Path.home() / ".config"
    return base / "pythonator" / "config.json"

def history_path():
    xdg = os.environ.get("XDG_STATE_HOME")
    base = pathlib.Path(xdg).expanduser() if xdg else pathlib.Path.home() / ".local" / "state"
    return base / "pythonator" / "history"

def load_config():
    path = config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        return {"theme": "greenit", "angle": "rad", "mode": "dec", "fluffless": False}
    # A corrupted or hand-edited config must not steer the engine: unknown
    # angle/mode values silently became "radians/decimal" only by luck, so
    # normalize anything outside the known sets back to the default.
    config = dict(data)
    if config.get("angle") not in ("rad", "deg", "grad"):
        config["angle"] = "rad"
    if config.get("mode") not in ("dec", "hex", "bin", "sci"):
        config["mode"] = "dec"
    if config.get("theme") not in theme_names():
        config["theme"] = "greenit"
    config["fluffless"] = config.get("fluffless") is True
    return config

def save_config(config):
    path = config_path()
    payload = json.dumps(config, indent=2) + "\n"
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="pythonator_config_", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp, path)
    except OSError:
        pass
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)

def last_result(results):
    for value in reversed(results):
        if value is not None:
            return value
    return None

def json_result(value):
    if isinstance(value, complex):
        if value.imag == 0:
            return value.real if is_finite(value) else None
        return {"real": value.real, "imag": value.imag} if is_finite(value) else None
    return value if value is not None and is_finite(value) else None

def radix_for_mode(mode):
    return {"hex": 16, "bin": 2, "sci": 0}.get(mode, 10)

def mode_for_radix(radix):
    return "hex" if radix == 16 else "bin" if radix == 2 else "sci" if radix == 0 else "dec"

def eval_cli(expression, angle="rad", mode="dec"):
    context = Context()
    context.angle = angle
    context.radix = radix_for_mode(mode)
    return last_result(eval_statements(expression, context))

def parse_numbers(arguments):
    cleaned = arguments.replace(",", " ").replace(";", " ").split()
    values = []
    for token in cleaned:
        try:
            value = float(token)
        except ValueError as exc:
            raise EngineError(f"invalid number {token!r}") from exc
        if not math.isfinite(value):
            raise EngineError(f"{token!r} is not finite")
        values.append(value)
    return values

def prime_factors(n):
    n = int(abs(n))
    factors = []
    divisor = 2
    while divisor * divisor <= n:
        while n % divisor == 0:
            factors.append(divisor)
            n //= divisor
        divisor += 1 if divisor == 2 else 2
    if n > 1:
        factors.append(n)
    return factors

def explain_text(rest, context):
    function = FUNCTION_DEF.match(rest)
    if function:
        name, raw_params, body = function.groups()
        params = [part.strip() for part in raw_params.split(",") if part.strip()]
        return (
            f"function {name.lower()}({', '.join(params)}) =\n"
            + format_ast(parse_expression(body))
        )
    assignment = VARIABLE_ASSIGN.match(rest)
    if assignment and not rest.startswith("("):
        name, body = assignment.groups()
        return f"variable {name} =\n" + format_ast(parse_expression(body))
    node = parse_expression(rest)
    tree = format_ast(node)
    try:
        value = eval_node(node, context)
    except EngineError as exc:
        return tree + f"\n# {exc}"
    return tree + f"\n= {format_value(value, context.radix)}"

def parse_table_spec(rest):
    tokens = rest.split()
    candidates = []
    if len(tokens) >= 3:
        try:
            candidates.append((" ".join(tokens[:-2]), float(tokens[-2]), float(tokens[-1])))
        except ValueError:
            pass
    if len(tokens) >= 2:
        try:
            candidates.append((" ".join(tokens[:-1]), -10.0, float(tokens[-1])))
        except ValueError:
            pass
    candidates.append((rest, -10.0, 10.0))
    for expression, minimum, maximum in candidates:
        if not expression:
            continue
        try:
            parse_expression(expression)
        except EngineError:
            continue
        if not maximum > minimum:
            raise EngineError("table needs xmax > xmin")
        return expression, minimum, maximum
    raise EngineError("table takes an expression and optional xmin xmax")

def split_top_level(text, separator=","):
    parts, current, depth = [], "", 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")" and depth > 0:
            depth -= 1
        if char == separator and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return [part.strip() for part in parts if part.strip()]

def parse_plot_spec(rest):
    tokens = rest.split()
    candidates = []
    if len(tokens) >= 3:
        try:
            candidates.append((" ".join(tokens[:-2]), float(tokens[-2]), float(tokens[-1])))
        except ValueError:
            pass
    candidates.append((rest, -10.0, 10.0))
    for expression, minimum, maximum in candidates:
        funcs = split_top_level(expression)
        if not funcs:
            continue
        if len(funcs) > 3:
            raise EngineError("plot supports at most 3 expressions")
        try:
            for func in funcs:
                parse_expression(func)
        except EngineError:
            continue
        if not maximum > minimum:
            raise EngineError("plot needs xmax > xmin")
        return funcs, minimum, maximum
    raise EngineError("plot takes an expression and optional xmin xmax")

def plot_expression(expressions, minimum, maximum, context):
    width = 57
    height = 17
    series = []
    old_x = context.vars.get("x")
    try:
        for expr in expressions:
            values = []
            for column in range(width):
                x = minimum + (maximum - minimum) * column / (width - 1)
                context.vars["x"] = x
                try:
                    value = eval_node(parse_expression(expr), context)
                    if isinstance(value, complex):
                        value = value.real if value.imag == 0 else None
                    if value is not None and not math.isfinite(value):
                        value = None
                    values.append(value)
                except EngineError:
                    values.append(None)
            series.append(values)
    finally:
        if old_x is None:
            context.vars.pop("x", None)
        else:
            context.vars["x"] = old_x
    finite = [value for values in series for value in values if value is not None]
    if not finite:
        raise EngineError(f"no real values in [{minimum}, {maximum}]")
    y_min, y_max = min(finite), max(finite)
    if y_min == y_max:
        y_min -= 1
        y_max += 1
    pad = (y_max - y_min) * 0.08
    y_min -= pad
    y_max += pad
    grid = [[" "] * width for _ in range(height)]
    marks = ("█", "+", "*")
    for index, values in enumerate(series):
        for column, value in enumerate(values):
            if value is None:
                continue
            row = round((y_max - value) / (y_max - y_min) * (height - 1))
            row = max(0, min(height - 1, row))
            grid[row][column] = marks[index]
    for row in grid:
        print("".join(row).rstrip())
    print(f"x {format_number(minimum)} … {format_number(maximum)}   y {format_number(y_min)} … {format_number(y_max)}")
    for index, expr in enumerate(expressions):
        print(f"  {marks[index]}  {expr}")

def help_text(version):
    return f"""Pythonator {version} — a dependency-free Python calculator REPL
Usage:
  pythonator
  pythonator --tui              Textual TUI edition (optional 'tui' extra)
  pythonator --fluffless        plain REPL/TUI without rich visuals
  pythonator --eval "2+3*4"
  pythonator --eval "sqrt(16)" --json
  pythonator --convert 5 km mi

Commands:
{COMMANDS_HELP}
Tip: press Tab to complete function, variable and command names.
More help: help commands · help functions · help units · help examples
"""

COMMANDS_HELP = """  help [topic]         show help; topics: commands, functions, units, examples
  vars                  list variables
  funcs                 list user functions
  reset                 clear user variables and functions
  del <name>            delete a variable or function
  theme [name]          list themes or set the active theme
  fluffless on|off      plain output without colours, banner, rules or TUI chrome
  angle rad|deg|grad    set the angle unit
  mode dec|hex|bin|sci  set the output radix
  ms [expr]             store in memory
  mr                    recall memory
  m+ [expr] / m- [expr] add to / subtract from memory
  mc                    clear memory
  explain <expr>          show the parsed expression tree
  stats <n...>          count/min/max/sum/mean/median/stddev
  units <v> <from> <to> convert length, mass, speed, volume, area, data, time, energy, pressure, angle, temperature
  primes [n]            list primes up to n
  factorize <n>         prime factorization of n
  table <expr> [a b]     evaluate f(x) across a range
  plot <expr> [a b]      ASCII plot across a range
  version               show version
  exit, quit, q          leave Pythonator
"""

FUNCTION_GROUPS = (
    ("Trigonometry", ("sin", "cos", "tan", "asin", "acos", "atan", "atan2", "asinh", "acosh", "atanh"),
     "arguments and results follow the `angle` command (rad, deg, grad); atan2(y, x)"),
    ("Logarithms and exponents", ("log", "log2", "ln", "exp", "pow", "modpow"),
     "log(x) is base 10, log(x, base) any base, ln is natural; modpow(base, exponent, modulus)"),
    ("Rounding, integers and number theory", ("floor", "ceil", "round", "abs", "sign", "mod", "floordiv", "ceildiv", "gcd", "lcm", "isprime", "nextprime", "prevprime", "divcount", "totient", "from_base"),
     "round(x) or round(x, digits); from_base(digits, radix) reads a 0-9 digit string in radix 2-10, e.g. from_base(1010, 2) = 10"),
    ("Combinatorics", ("fact", "ncr", "npr"), "factorial, combinations, permutations"),
    ("Statistics", ("min", "max", "mean", "median", "sum", "variance", "stddev", "clamp", "normpdf", "normcdf", "binompdf", "binomcdf", "poissonpdf", "poissoncdf", "logistic", "erf"),
     "mean/median/variance/stddev accept any number of values; variance and stddev are population measures"),
    ("Complex numbers", ("arg", "re", "im", "conj", "hypot"), "use the constant i, e.g. sqrt(-4) = 2i"),
    ("Matrices", ("det2", "det3"), "small determinants, rows first"),
)

UNIT_CATEGORY_NAMES = {
    0: "length", 1: "mass", 2: "speed", 3: "volume", 4: "area",
    5: "data", 6: "time", 7: "energy", 8: "pressure", 9: "angle",
}

def functions_help():
    covered = set()
    lines = ["Built-in functions:"]
    for title, names, note in FUNCTION_GROUPS:
        covered.update(names)
        lines.append(f"  {title}:")
        lines.append("    " + ", ".join(sorted(names)))
        lines.append(f"    {note}")
    extra = sorted(BUILTIN_FUNCTIONS - covered)
    if extra:
        lines.append("  Other:")
        lines.append("    " + ", ".join(extra))
    return "\n".join(lines) + "\n"

def units_help():
    lines = ["Unit conversion: units <value> <from> <to>, or pythonator --convert <value> <from> <to>", "Units by category:"]
    groups = {}
    for unit, (category, _) in UNIT_TABLE.items():
        groups.setdefault(category, []).append(unit)
    for category in sorted(groups):
        lines.append(f"  {UNIT_CATEGORY_NAMES[category]}: " + " ".join(sorted(groups[category])))
    lines.append("  temperature: c celsius f fahrenheit k kelvin")
    return "\n".join(lines) + "\n"

EXAMPLES_HELP = """Examples:
  2+3*4                  14
  200+10%                220 (postfix percent)
  5!                     120
  0x1f  0b1011  0o17     hexadecimal, binary, octal literals
  1_000*2                underscores group digits
  f(x)=x^2+1; f(3)       user functions
  x=4; 2x                variables and implicit multiplication
  sqrt(-4)               2i
  angle deg; sin(30)     0.5 (angle command sets the unit)
  mean(2, 4, 4, 4, 5)    3.8
  from_base(1010, 2)     10
  log(8, 2)              3 (log with an explicit base)
  units 5 km mi          or: pythonator --convert 5 km mi
  plot sin(x), cos(x)    ASCII plot
"""

HELP_TOPICS = {
    "commands": COMMANDS_HELP,
    "functions": functions_help(),
    "units": units_help(),
    "examples": EXAMPLES_HELP,
}

COMMAND_NAMES = (
    "help", "version", "about", "clear", "tea", "vars", "funcs", "reset", "del",
    "theme", "fluffless", "angle", "mode", "ms", "mr", "mc", "m+", "m-", "stats", "units",
    "primes", "factorize", "table", "plot", "explain", "exit", "quit", "q",
)

BANNER_GRADIENT = (
    (139, 244, 255),
    (95, 216, 255),
    (98, 184, 255),
    (126, 156, 255),
    (169, 139, 250),
    (236, 140, 224),
    (255, 178, 156),
)

def banner_rows():
    rows = [row.rstrip() for row in BANNER.strip("\n").splitlines()]
    return [row for row in rows if row]

def banner_color(t):
    t = max(0.0, min(1.0, t))
    pos = t * (len(BANNER_GRADIENT) - 1)
    index = min(len(BANNER_GRADIENT) - 1, int(pos))
    if index == len(BANNER_GRADIENT) - 1:
        return BANNER_GRADIENT[index]
    frac = pos - index
    start, end = BANNER_GRADIENT[index], BANNER_GRADIENT[index + 1]
    return tuple(round(start[i] * (1 - frac) + end[i] * frac) for i in range(3))

def print_banner(theme):
    rows = banner_rows()
    count = len(rows)
    width = max((len(row) for row in rows), default=0)
    enabled = color_enabled()
    for row_index, row in enumerate(rows):
        if not enabled:
            print(row)
            continue
        vertical = row_index / (count - 1) if count > 1 else 0.0
        line = []
        for column, char in enumerate(row):
            if char == " ":
                line.append(char)
                continue
            horizontal = column / (width - 1) if width > 1 else 0.0
            t = horizontal * 0.78 + vertical * 0.22
            line.append(color(banner_color(t), char, bold=True))
        print("".join(line))

def rule_line(theme, context):
    status = f"{theme.name} · {len(context.vars)} vars {len(context.functions)} funcs"
    if context.angle != "rad":
        status += f" · {context.angle}"
    if context.radix != 10:
        status += f" · {mode_for_radix(context.radix)}"
    if context.has_memory:
        status += " · M"
    try:
        width = os.get_terminal_size().columns
    except OSError:
        width = 80
    cells = max(0, width - len(status) - 2)
    parts = []
    for index in range(cells):
        f = 1.0 - abs(2.0 * index / (cells - 1) - 1.0) if cells > 1 else 1.0
        mixed = tuple(round(theme.hint[i] * (1 - f) + theme.accent[i] * f) for i in range(3))
        parts.append(paint(mixed, "─"))
    print("".join(parts) + "  " + paint(theme.hint, status, dim=True))

def prompt_text(theme, error_flash):
    if FLUFFLESS:
        return "> "
    bracket = paint(theme.accent, "⟨", bold=True)
    name = paint(theme.hint, "py", italic=True)
    close = paint(theme.accent, "⟩")
    accent = (255, 100, 140) if error_flash else theme.accent
    arrow = paint(accent, "➤", bold=True)
    return f"{bracket} {name} {close} {arrow} "

def transient_prompt(theme):
    if FLUFFLESS:
        return ""
    return (
        paint(theme.hint, "⟨", dim=True)
        + " "
        + paint(theme.hint, "··", dim=True)
        + " "
        + paint(theme.hint, "⟩", dim=True)
        + " "
        + paint(theme.hint, "➤", bold=True, dim=True)
        + " "
    )

def print_transient(theme, line):
    if FLUFFLESS:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        return
    text = paint(theme.hint, "⟨ ·· ⟩ ➤ " + line, dim=True)
    sys.stdout.write("\r\033[K" + text + "\n")
    sys.stdout.flush()

def print_error(theme, line, error, column=None):
    print(paint(theme.prompt, line))
    if column:
        print(" " * (column - 1) + paint(theme.error, "^"))
    print(paint(theme.error, str(error)))

def run_repl(config=None):
    global FLUFFLESS
    if config is None:
        config = load_config()
    FLUFFLESS = bool(config.get("fluffless") or os.environ.get("PYTHONATOR_FLUFFLESS") == "1")
    theme = get_theme(config.get("theme", "greenit"))
    context = Context()
    context.angle = config.get("angle", "rad")
    context.radix = radix_for_mode(config.get("mode", "dec"))
    editor = LineEditor(history_path())
    def completion_candidates():
        return sorted(set(BUILTIN_FUNCTIONS) | set(context.vars) | set(COMMAND_NAMES))
    editor.completions = completion_candidates
    error_flash = False
    if not FLUFFLESS:
        print_banner(theme)
        print(
            paint(theme.hint, "Tip: type ")
            + paint(theme.prompt, "help", bold=True)
            + paint(theme.hint, " for commands, or enter an expression to calculate.")
        )
    while True:
        if not FLUFFLESS:
            rule_line(theme, context)
        editor.transient_prompt = transient_prompt(theme)
        line = editor.edit(prompt_text(theme, error_flash))
        error_flash = False
        if line is None:
            break
        if not isinstance(line, str) or not line.strip():
            continue
        print_transient(theme, line)
        stripped = line.strip()
        command, _, rest = stripped.partition(" ")
        command = command.lower()
        rest = rest.strip()
        if command in ("exit", "quit", "q"):
            break
        if command == "help":
            if not rest:
                print(help_text(__version__), end="")
            elif rest.lower() in HELP_TOPICS:
                print(HELP_TOPICS[rest.lower()], end="")
            else:
                print(paint(theme.error, f"unknown help topic {rest!r}; topics: " + ", ".join(sorted(HELP_TOPICS))))
            continue
        if command == "version" or command == "about":
            print(paint(theme.prompt, f"pythonator {__version__}", bold=True))
            continue
        if command == "clear":
            if not FLUFFLESS:
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()
                print_banner(theme)
                print(
                    paint(theme.hint, "Tip: type ")
                    + paint(theme.prompt, "help", bold=True)
                    + paint(theme.hint, " for commands, or enter an expression to calculate.")
                )
            continue
        if command == "tea":
            print(paint(theme.prompt, "HTTP 418 — I'm a teapot. The calculator declines to brew."))
            continue
        if command == "vars":
            for name, value in sorted(context.vars.items()):
                if name != "ans":
                    print(paint(theme.hint, f"{name:<10}") + paint(theme.result, format_number(value)))
            continue
        if command == "funcs":
            for name, (params, _) in sorted(context.functions.items()):
                print(paint(theme.prompt, f"{name}({', '.join(params)})"))
            continue
        if command == "reset":
            context.reset()
            print(paint(theme.prompt, "reset"))
            continue
        if command == "del":
            if not rest:
                print(paint(theme.error, "del <name>"))
            else:
                if rest in RESERVED:
                    print(paint(theme.error, f"{rest} is built in and cannot be deleted"))
                else:
                    hit = context.vars.pop(rest, None) is not None
                    hit = context.functions.pop(rest, None) is not None or hit
                    if hit:
                        print(paint(theme.hint, f"deleted {rest}"))
                    else:
                        print(paint(theme.error, f"no such variable or function: {rest}"))
            continue
        if command == "fluffless":
            if rest.lower() in ("on", "true", "1"):
                FLUFFLESS = True
                config["fluffless"] = True
                save_config(config)
                print("fluffless on")
            elif rest.lower() in ("off", "false", "0"):
                FLUFFLESS = False
                config["fluffless"] = False
                save_config(config)
                print("fluffless off")
            else:
                print("fluffless " + ("on" if FLUFFLESS else "off"))
            continue
        if command == "theme":
            if not rest:
                for name in theme_names():
                    swatch = get_theme(name)
                    print(paint(swatch.accent, "●", bold=True) + " " + name)
            elif rest in theme_names():
                theme = get_theme(rest)
                config["theme"] = rest
                save_config(config)
                print(paint(theme.prompt, f"theme {rest}"))
            else:
                print(paint(theme.error, f"unknown theme: {rest}"))
            continue
        if command == "angle":
            if rest in ("rad", "deg", "grad"):
                context.angle = rest
                config["angle"] = rest
                save_config(config)
                print(paint(theme.prompt, f"angle {rest}"))
            else:
                print(paint(theme.hint, f"angle is {context.angle}"))
            continue
        if command == "mode":
            if rest in ("dec", "hex", "bin", "sci"):
                context.radix = radix_for_mode(rest)
                config["mode"] = rest
                save_config(config)
                print(paint(theme.prompt, f"mode {rest}"))
            else:
                print(paint(theme.hint, f"mode is {mode_for_radix(context.radix)}"))
            continue
        if command in ("ms", "m+", "m-"):
            try:
                if rest:
                    value = last_result(eval_statements(rest, context))
                    if value is None:
                        value = context.vars.get("ans", 0.0)
                else:
                    value = context.vars.get("ans", 0.0)
                if command == "ms":
                    context.memory = value
                elif command == "m+":
                    context.memory += value
                else:
                    context.memory -= value
                context.has_memory = True
                print(paint(theme.prompt, "memory ") + paint(theme.result, format_value(context.memory, context.radix)))
            except EngineError as exc:
                print(paint(theme.error, str(exc)))
            continue
        if command == "mr":
            context.vars["ans"] = context.memory
            print(paint(theme.hint, "memory ") + paint(theme.result, format_value(context.memory, context.radix)))
            continue
        if command == "mc":
            context.memory = 0.0
            context.has_memory = False
            print(paint(theme.prompt, "memory cleared"))
            continue
        if command == "stats":
            try:
                values = parse_numbers(rest)
                if not values:
                    raise EngineError("stats needs numbers")
                for label, value in (
                    ("count", len(values)),
                    ("min", min(values)),
                    ("max", max(values)),
                    ("sum", math.fsum(values)),
                    ("mean", statistics.fmean(values)),
                    ("median", statistics.median(values)),
                    ("stddev", statistics.pstdev(values)),
                ):
                    text = str(value) if label == "count" else format_number(value)
                    print(paint(theme.hint, f"{label:<7}") + paint(theme.result, text))
            except EngineError as exc:
                print(paint(theme.error, str(exc)))
            except OverflowError:
                print(paint(theme.error, "number too large"))
            continue
        if command == "units":
            parts = rest.split()
            if len(parts) != 3:
                print(paint(theme.error, "units <value> <from> <to>"))
                continue
            try:
                value = float(parts[0])
                if not math.isfinite(value):
                    raise EngineError("value must be finite")
                result = convert_unit(value, parts[1], parts[2])
                print(paint(theme.result, f"{format_number(value)} {parts[1]} = {format_number(result)} {parts[2]}"))
            except ValueError:
                print(paint(theme.error, "units <value> <from> <to>"))
            except EngineError as exc:
                print(paint(theme.error, str(exc)))
            continue
        if command == "primes":
            try:
                n = int(float(rest or "100"))
            except (ValueError, OverflowError):
                print(paint(theme.error, "primes [n]"))
                continue
            if n < 2:
                print(paint(theme.error, "primes needs n >= 2"))
                continue
            if n > 1000:
                print(paint(theme.hint, "note: only primes up to 1000 are listed"))
                n = 1000
            primes = [value for value in range(2, n + 1) if all(value % d for d in range(2, int(math.sqrt(value)) + 1))]
            print(paint(theme.result, " ".join(str(value) for value in primes)))
            continue
        if command == "factorize":
            try:
                value = float(rest)
                if not math.isfinite(value):
                    raise ValueError(rest)
                if value != math.floor(value):
                    print(paint(theme.error, "factorize expects an integer"))
                    continue
                n = int(value)
            except (ValueError, OverflowError):
                print(paint(theme.error, "factorize <n>"))
                continue
            if n == 0:
                print(paint(theme.error, "factorize expects n != 0"))
                continue
            if abs(n) > 10**12:
                print(paint(theme.error, "factorize supports |n| <= 10^12"))
                continue
            factors = prime_factors(n)
            if not factors:
                factors = [1]
            print(paint(theme.result, f"{n} = " + " × ".join(str(factor) for factor in factors)))
            continue
        if command == "table":
            try:
                expression, minimum, maximum = parse_table_spec(rest)
                old_x = context.vars.get("x")
                try:
                    for index in range(16):
                        x = minimum + (maximum - minimum) * index / 15
                        context.vars["x"] = x
                        value = eval_node(parse_expression(expression), context)
                        print(paint(theme.hint, f"{format_number(x):>12}") + " " + paint(theme.result, f"{format_number(value):>18}"))
                finally:
                    if old_x is None:
                        context.vars.pop("x", None)
                    else:
                        context.vars["x"] = old_x
            except EngineError as exc:
                print(paint(theme.error, str(exc)))
            continue
        if command == "explain":
            if not rest:
                print(paint(theme.error, "explain <expr>"))
            else:
                try:
                    print(explain_text(rest, context))
                except EngineError as exc:
                    print(paint(theme.error, str(exc)))
            continue
        if command == "plot":
            try:
                expressions, minimum, maximum = parse_plot_spec(rest)
                plot_expression(expressions, minimum, maximum, context)
            except (EngineError, ValueError) as exc:
                print(paint(theme.error, str(exc)))
            continue
        try:
            results = eval_statements(line, context)
            value = last_result(results)
            if value is not None:
                print(paint(theme.result, "= " + format_value(value, context.radix)))
        except EngineError as exc:
            error_flash = True
            column = exc.column if len(split_statements(line)) == 1 else None
            print_error(theme, line, exc, column)
    save_config(config)
    print()

def launch_tui(config):
    # Imported lazily so the CLI never requires Textual at parse time; the
    # soft-import guard and its install hint live in tui.run().
    from .tui import run
    return run(
        angle=config.get("angle", "rad"),
        radix=radix_for_mode(config.get("mode", "dec")),
        theme_name=config.get("theme", "greenit"),
        fluffless=bool(config.get("fluffless")),
    )

def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--eval", dest="expression")
    parser.add_argument("--convert", nargs=3, metavar=("VALUE", "FROM", "TO"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--help", "-h", action="store_true")
    parser.add_argument("--version", "-V", "-v", action="store_true")
    parser.add_argument("--list-functions", action="store_true", help="list built-in functions and exit")
    parser.add_argument("--tui", action="store_true", help="launch the Textual TUI (optional extra)")
    parser.add_argument("--fluffless", action="store_true", help="plain REPL/TUI without rich visuals")
    args, unknown = parser.parse_known_args(argv)
    if args.help:
        print(help_text(__version__), end="")
        return 0
    if args.version:
        print(f"pythonator {__version__}")
        return 0
    if args.list_functions:
        print("built-in functions: " + ", ".join(sorted(BUILTIN_FUNCTIONS)))
        return 0
    if unknown:
        print(f"pythonator: unknown option: {unknown[0]}", file=sys.stderr)
        return 2
    if args.fluffless:
        config = load_config()
        config["fluffless"] = True
        if args.tui:
            return launch_tui(config)
        return run_repl(config)
    if args.tui:
        return launch_tui(load_config())
    if args.convert:
        config = load_config()
        theme = get_theme(config.get("theme", "greenit"))
        raw, source, target = args.convert
        try:
            value = float(raw)
            if not math.isfinite(value):
                raise EngineError("value must be finite")
            result = convert_unit(value, source, target)
        except ValueError:
            print("pythonator: --convert needs a numeric value", file=sys.stderr)
            return 2
        except EngineError as exc:
            print(f"pythonator: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({"value": float(raw), "from": source, "to": target, "result": json_result(result)}, separators=(",", ":")))
        else:
            text = f"{format_number(float(raw))} {source} = {format_number(result)} {target}"
            print(paint(theme.result, text) if color_enabled() else text)
        return 0
    if args.expression is not None:
        config = load_config()
        theme = get_theme(config.get("theme", "greenit"))
        mode = config.get("mode", "dec")
        try:
            result = eval_cli(args.expression, config.get("angle", "rad"), mode)
            if args.json:
                finit = json_result(result)
                print(json.dumps({"expression": args.expression, "result": finit}, separators=(",", ":")))
            elif result is not None:
                text = format_value(result, radix_for_mode(mode))
                print(paint(theme.result, text) if color_enabled() else text)
            return 0
        except EngineError as exc:
            if args.json:
                print(json.dumps({"expression": args.expression, "error": str(exc)}, separators=(",", ":")))
                return 0
            print(args.expression)
            if exc.column is not None and len(split_statements(args.expression)) == 1:
                print(" " * (exc.column - 1) + "^")
            print(str(exc))
            return 0
    if args.json:
        print("--json requires --eval <expr> or --convert <value> <from> <to>", file=sys.stderr)
        return 2
    return run_repl()

if __name__ == "__main__":
    raise SystemExit(main())
