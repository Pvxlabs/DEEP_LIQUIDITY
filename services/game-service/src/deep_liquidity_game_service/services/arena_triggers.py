"""Safe, zero-eval formula parser & deterministic conditional-trigger evaluator for SNIPED.

SNIPED never ships platform-owned trading strategies. Instead, a player's own external AI
(via Remote MCP or REST) can submit transparent, plain-text conditional order expressions
that are displayed verbatim in the UI and evaluated deterministically on each live tick.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FormulaSyntaxError(ValueError):
    """Raised when a user/AI conditional formula expression cannot be parsed."""


class ArenaConditionalTriggers(BaseModel):
    """Player-AI-authored transparent conditional order rules (zero platform presets)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    actor: str = Field(default="EXTERNAL AI", min_length=1, max_length=40)
    note: str = Field(default="", max_length=240)
    long_when: str | None = Field(default=None, max_length=400)
    short_when: str | None = Field(default=None, max_length=400)
    close_when: str | None = Field(default=None, max_length=400)
    flip_when: str | None = Field(default=None, max_length=400)
    overdrive_roe_pct: float | None = Field(default=None, ge=1.0, le=200.0)
    lock_roe_pct: float | None = Field(default=None, ge=3.0, le=200.0)
    aegis_roe_pct: float | None = Field(default=None, ge=-98.0, le=-2.0)
    tp_roe_pct: float | None = Field(default=None, ge=2.0, le=200.0)
    sl_roe_pct: float | None = Field(default=None, ge=-100.0, le=-2.0)
    min_remaining_sec: float = Field(default=10.0, ge=0.0, le=59.0)
    cooldown_sec: float = Field(default=8.0, ge=0.5, le=60.0)
    auto_next_round: bool = False
    indicator_formulas: dict[str, str] = Field(default_factory=dict)
    version: int = 0
    updated_at: str | None = None
    last_fired_action: str | None = None
    last_fired_at: str | None = None


# ---------------------------------------------------------------------------
# Safe Recursive-Descent Formula Parser & Series Evaluator (Zero eval/exec)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Token:
    kind: str  # NUM | ID | OP | LPAREN | RPAREN | COMMA | EOF
    value: str


_TWO_CHAR_OPS = {"&&", "||", ">=", "<=", "==", "!="}
_ONE_CHAR_OPS = {"+", "-", "*", "/", ">", "<", "!"}
_KEYWORD_OPS = {"and": "&&", "or": "||", "not": "!"}


def _tokenize(expr: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "(":
            tokens.append(_Token("LPAREN", "("))
            i += 1
            continue
        if ch == ")":
            tokens.append(_Token("RPAREN", ")"))
            i += 1
            continue
        if ch == ",":
            tokens.append(_Token("COMMA", ","))
            i += 1
            continue
        if i + 1 < n and expr[i : i + 2] in _TWO_CHAR_OPS:
            tokens.append(_Token("OP", expr[i : i + 2]))
            i += 2
            continue
        if ch in _ONE_CHAR_OPS:
            tokens.append(_Token("OP", ch))
            i += 1
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and expr[i + 1].isdigit()):
            j = i
            dot_seen = False
            while j < n and (expr[j].isdigit() or (expr[j] == "." and not dot_seen)):
                if expr[j] == ".":
                    dot_seen = True
                j += 1
            tokens.append(_Token("NUM", expr[i:j]))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (expr[j].isalnum() or expr[j] == "_"):
                j += 1
            raw_id = expr[i:j]
            low = raw_id.lower()
            if low in _KEYWORD_OPS:
                tokens.append(_Token("OP", _KEYWORD_OPS[low]))
            else:
                tokens.append(_Token("ID", low))
            i = j
            continue
        raise FormulaSyntaxError(f"Unexpected character '{ch}' at position {i}.")
    tokens.append(_Token("EOF", ""))
    return tokens


_ALLOWED_VARS = {
    "close", "c", "open", "o", "high", "h", "low", "l", "volume", "v",
    "flow", "hl2", "hlc3", "ohlc4", "vwap",
    "delta_15s", "delta_1s", "vol_15s_bps", "vwap_diff_bps",
    "fire_score", "roe_pct", "remaining_seconds", "position_side", "stacks",
    "true", "false",
}

_ALLOWED_FUNCS = {
    "ema", "sma", "rsi", "stdev", "highest", "lowest", "shift",
    "abs", "min", "max", "clamp",
}


class _Parser:
    def __init__(self, tokens: list[_Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def _peek(self) -> _Token:
        return self.tokens[self.pos]

    def _consume(self, kind: str | None = None, val: str | None = None) -> _Token:
        tok = self.tokens[self.pos]
        if kind is not None and tok.kind != kind:
            raise FormulaSyntaxError(f"Expected {kind}, got {tok.kind} ('{tok.value}').")
        if val is not None and tok.value != val:
            raise FormulaSyntaxError(f"Expected '{val}', got '{tok.value}'.")
        self.pos += 1
        return tok

    def parse(self) -> tuple[Any, ...]:
        node = self._parse_or()
        if self._peek().kind != "EOF":
            raise FormulaSyntaxError(f"Unexpected token '{self._peek().value}'.")
        return node

    def _parse_or(self) -> tuple[Any, ...]:
        left = self._parse_and()
        while self._peek().kind == "OP" and self._peek().value == "||":
            self._consume()
            right = self._parse_and()
            left = ("bin", "||", left, right)
        return left

    def _parse_and(self) -> tuple[Any, ...]:
        left = self._parse_cmp()
        while self._peek().kind == "OP" and self._peek().value == "&&":
            self._consume()
            right = self._parse_cmp()
            left = ("bin", "&&", left, right)
        return left

    def _parse_cmp(self) -> tuple[Any, ...]:
        left = self._parse_add()
        while self._peek().kind == "OP" and self._peek().value in (">", ">=", "<", "<=", "==", "!="):
            op = self._consume().value
            right = self._parse_add()
            left = ("bin", op, left, right)
        return left

    def _parse_add(self) -> tuple[Any, ...]:
        left = self._parse_mul()
        while self._peek().kind == "OP" and self._peek().value in ("+", "-"):
            op = self._consume().value
            right = self._parse_mul()
            left = ("bin", op, left, right)
        return left

    def _parse_mul(self) -> tuple[Any, ...]:
        left = self._parse_unary()
        while self._peek().kind == "OP" and self._peek().value in ("*", "/"):
            op = self._consume().value
            right = self._parse_unary()
            left = ("bin", op, left, right)
        return left

    def _parse_unary(self) -> tuple[Any, ...]:
        if self._peek().kind == "OP" and self._peek().value in ("-", "+", "!"):
            op = self._consume().value
            return ("unary", op, self._parse_unary())
        return self._parse_primary()

    def _parse_primary(self) -> tuple[Any, ...]:
        tok = self._peek()
        if tok.kind == "NUM":
            self._consume()
            return ("num", float(tok.value))
        if tok.kind == "LPAREN":
            self._consume("LPAREN")
            inner = self._parse_or()
            self._consume("RPAREN")
            return inner
        if tok.kind == "ID":
            name = self._consume().value
            if self._peek().kind == "LPAREN":
                if name not in _ALLOWED_FUNCS:
                    raise FormulaSyntaxError(
                        f"Unknown function '{name}'. Allowed: {', '.join(sorted(_ALLOWED_FUNCS))}."
                    )
                self._consume("LPAREN")
                args: list[tuple[Any, ...]] = []
                if self._peek().kind != "RPAREN":
                    args.append(self._parse_or())
                    while self._peek().kind == "COMMA":
                        self._consume("COMMA")
                        args.append(self._parse_or())
                self._consume("RPAREN")
                _validate_func_arity(name, len(args))
                return ("call", name, args)
            if name not in _ALLOWED_VARS:
                raise FormulaSyntaxError(
                    f"Unknown variable '{name}'. Allowed: {', '.join(sorted(_ALLOWED_VARS))}."
                )
            return ("var", name)
        raise FormulaSyntaxError(f"Unexpected token '{tok.value or tok.kind}'.")


def _validate_func_arity(name: str, argc: int) -> None:
    expected = {
        "abs": (1, 1),
        "ema": (2, 2),
        "sma": (2, 2),
        "rsi": (1, 2),
        "stdev": (2, 2),
        "highest": (2, 2),
        "lowest": (2, 2),
        "shift": (2, 2),
        "min": (2, 2),
        "max": (2, 2),
        "clamp": (3, 3),
    }
    lo, hi = expected[name]
    if not (lo <= argc <= hi):
        raise FormulaSyntaxError(f"Function '{name}' expects {lo}..{hi} argument(s), got {argc}.")


def compile_formula(expr: str) -> tuple[Any, ...]:
    cleaned = (expr or "").strip()
    if not cleaned:
        raise FormulaSyntaxError("Formula expression cannot be empty.")
    if len(cleaned) > 400:
        raise FormulaSyntaxError("Formula expression exceeds 400 characters.")
    return _Parser(_tokenize(cleaned)).parse()


def validate_triggers(triggers: ArenaConditionalTriggers) -> None:
    for field_name in ("long_when", "short_when", "close_when", "flip_when"):
        expr = getattr(triggers, field_name)
        if expr is not None and expr.strip():
            try:
                compile_formula(expr)
            except FormulaSyntaxError as exc:
                raise FormulaSyntaxError(f"Invalid {field_name}: {exc}") from None
    if len(triggers.indicator_formulas) > 8:
        raise FormulaSyntaxError("At most 8 indicator_formulas are allowed.")
    for name, expr in triggers.indicator_formulas.items():
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 24:
            raise FormulaSyntaxError(f"Invalid indicator name '{name}'.")
        try:
            compile_formula(expr)
        except FormulaSyntaxError as exc:
            raise FormulaSyntaxError(f"Invalid indicator '{name}': {exc}") from None


# ---------------------------------------------------------------------------
# Vectorized Series Helpers
# ---------------------------------------------------------------------------

def _series_sma(vals: list[float], period: int) -> list[float]:
    p = max(1, min(int(period), 200))
    out: list[float] = []
    running = 0.0
    for i, v in enumerate(vals):
        running += v
        if i >= p:
            running -= vals[i - p]
        count = min(i + 1, p)
        out.append(running / count)
    return out


def _series_ema(vals: list[float], period: int) -> list[float]:
    p = max(1, min(int(period), 200))
    alpha = 2.0 / (p + 1.0)
    out: list[float] = []
    cur = 0.0
    for i, v in enumerate(vals):
        cur = v if i == 0 else alpha * v + (1.0 - alpha) * cur
        out.append(cur)
    return out


def _series_rsi(vals: list[float], period: int = 14) -> list[float]:
    p = max(2, min(int(period), 100))
    n = len(vals)
    if n == 0:
        return []
    out = [50.0] * n
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = vals[i] - vals[i - 1]
        if diff >= 0:
            gains[i] = diff
        else:
            losses[i] = -diff
    avg_g = 0.0
    avg_l = 0.0
    for i in range(1, n):
        if i <= p:
            avg_g = sum(gains[1 : i + 1]) / i
            avg_l = sum(losses[1 : i + 1]) / i
        else:
            avg_g = (avg_g * (p - 1) + gains[i]) / p
            avg_l = (avg_l * (p - 1) + losses[i]) / p
        if avg_l <= 1e-12:
            out[i] = 100.0 if avg_g > 1e-12 else 50.0
        else:
            rs = avg_g / avg_l
            out[i] = 100.0 - (100.0 / (1.0 + rs))
    return out


def _series_stdev(vals: list[float], period: int) -> list[float]:
    p = max(2, min(int(period), 200))
    out: list[float] = []
    for i in range(len(vals)):
        win = vals[max(0, i - p + 1) : i + 1]
        mean = sum(win) / len(win)
        var = sum((x - mean) ** 2 for x in win) / len(win)
        out.append(math.sqrt(var))
    return out


def _series_extrema(vals: list[float], period: int, *, take_max: bool) -> list[float]:
    p = max(1, min(int(period), 200))
    out: list[float] = []
    for i in range(len(vals)):
        win = vals[max(0, i - p + 1) : i + 1]
        out.append(max(win) if take_max else min(win))
    return out


def _series_shift(vals: list[float], offset: int) -> list[float]:
    k = max(0, min(int(offset), 200))
    if k == 0 or not vals:
        return list(vals)
    return [vals[0]] * min(k, len(vals)) + vals[: max(0, len(vals) - k)]


def _eval_node(node: tuple[Any, ...], env: dict[str, list[float]], n: int) -> list[float]:
    kind = node[0]
    if kind == "num":
        return [float(node[1])] * n
    if kind == "var":
        name = node[1]
        if name == "true":
            return [1.0] * n
        if name == "false":
            return [0.0] * n
        return env[name]
    if kind == "unary":
        op, child = node[1], node[2]
        vals = _eval_node(child, env, n)
        if op == "-":
            return [-v for v in vals]
        if op == "+":
            return vals
        if op == "!":
            return [0.0 if v != 0.0 else 1.0 for v in vals]
    if kind == "bin":
        op, left_n, right_n = node[1], node[2], node[3]
        lv = _eval_node(left_n, env, n)
        rv = _eval_node(right_n, env, n)
        if op == "+":
            return [a + b for a, b in zip(lv, rv)]
        if op == "-":
            return [a - b for a, b in zip(lv, rv)]
        if op == "*":
            return [a * b for a, b in zip(lv, rv)]
        if op == "/":
            return [a / b if abs(b) > 1e-12 else 0.0 for a, b in zip(lv, rv)]
        if op == ">":
            return [1.0 if a > b else 0.0 for a, b in zip(lv, rv)]
        if op == ">=":
            return [1.0 if a >= b else 0.0 for a, b in zip(lv, rv)]
        if op == "<":
            return [1.0 if a < b else 0.0 for a, b in zip(lv, rv)]
        if op == "<=":
            return [1.0 if a <= b else 0.0 for a, b in zip(lv, rv)]
        if op == "==":
            return [1.0 if abs(a - b) <= 1e-9 else 0.0 for a, b in zip(lv, rv)]
        if op == "!=":
            return [1.0 if abs(a - b) > 1e-9 else 0.0 for a, b in zip(lv, rv)]
        if op == "&&":
            return [1.0 if (a != 0.0 and b != 0.0) else 0.0 for a, b in zip(lv, rv)]
        if op == "||":
            return [1.0 if (a != 0.0 or b != 0.0) else 0.0 for a, b in zip(lv, rv)]
    if kind == "call":
        name, args = node[1], node[2]
        if name == "abs":
            return [abs(v) for v in _eval_node(args[0], env, n)]
        if name == "min":
            a = _eval_node(args[0], env, n)
            b = _eval_node(args[1], env, n)
            return [min(x, y) for x, y in zip(a, b)]
        if name == "max":
            a = _eval_node(args[0], env, n)
            b = _eval_node(args[1], env, n)
            return [max(x, y) for x, y in zip(a, b)]
        if name == "clamp":
            x = _eval_node(args[0], env, n)
            lo = _eval_node(args[1], env, n)
            hi = _eval_node(args[2], env, n)
            return [max(l_i, min(h_i, v_i)) for v_i, l_i, h_i in zip(x, lo, hi)]
        series = _eval_node(args[0], env, n)
        period = int(round(_eval_node(args[1], env, n)[-1])) if len(args) > 1 and n > 0 else 14
        if name == "ema":
            return _series_ema(series, period)
        if name == "sma":
            return _series_sma(series, period)
        if name == "rsi":
            return _series_rsi(series, period)
        if name == "stdev":
            return _series_stdev(series, period)
        if name == "highest":
            return _series_extrema(series, period, take_max=True)
        if name == "lowest":
            return _series_extrema(series, period, take_max=False)
        if name == "shift":
            return _series_shift(series, period)
    raise FormulaSyntaxError(f"Unsupported AST node: {kind}")


def build_formula_env(
    bars: list[Any],
    *,
    delta_15s: float = 0.0,
    delta_1s: float = 0.0,
    vol_15s_bps: float = 0.0,
    vwap_diff_bps: float = 0.0,
    fire_score: int = 0,
    roe_pct: float = 0.0,
    remaining_seconds: float = 60.0,
    position_side: str = "FLAT",
    stacks: int = 0,
) -> tuple[dict[str, list[float]], int]:
    n = len(bars)
    if n == 0:
        return {}, 0
    closes = [float(getattr(b, "close", getattr(b, "price", 0.0))) for b in bars]
    opens = [float(getattr(b, "open", c)) for b, c in zip(bars, closes)]
    highs = [float(getattr(b, "high", c)) for b, c in zip(bars, closes)]
    lows = [float(getattr(b, "low", c)) for b, c in zip(bars, closes)]
    vols = [float(getattr(b, "volume", 1.0) or 1.0) for b in bars]
    flows = [float(getattr(b, "flow", 0.0) or 0.0) for b in bars]
    hl2 = [(h + l) * 0.5 for h, l in zip(highs, lows)]
    hlc3 = [(h + l + c) / 3.0 for h, l, c in zip(highs, lows, closes)]
    ohlc4 = [(o + h + l + c) * 0.25 for o, h, l, c in zip(opens, highs, lows, closes)]

    # Rolling 60-bar VWAP
    vwaps: list[float] = []
    pv_acc = 0.0
    v_acc = 0.0
    for i in range(n):
        v_i = max(vols[i], 1e-6)
        pv_acc += hlc3[i] * v_i
        v_acc += v_i
        if i >= 60:
            v_old = max(vols[i - 60], 1e-6)
            pv_acc -= hlc3[i - 60] * v_old
            v_acc -= v_old
        vwaps.append(pv_acc / v_acc if v_acc > 0 else closes[i])

    side_num = 1.0 if position_side == "LONG" else (-1.0 if position_side == "SHORT" else 0.0)

    env: dict[str, list[float]] = {
        "close": closes,
        "c": closes,
        "open": opens,
        "o": opens,
        "high": highs,
        "h": highs,
        "low": lows,
        "l": lows,
        "volume": vols,
        "v": vols,
        "flow": flows,
        "hl2": hl2,
        "hlc3": hlc3,
        "ohlc4": ohlc4,
        "vwap": vwaps,
        "delta_15s": [float(delta_15s)] * n,
        "delta_1s": [float(delta_1s)] * n,
        "vol_15s_bps": [float(vol_15s_bps)] * n,
        "vwap_diff_bps": [float(vwap_diff_bps)] * n,
        "fire_score": [float(fire_score)] * n,
        "roe_pct": [float(roe_pct)] * n,
        "remaining_seconds": [float(remaining_seconds)] * n,
        "position_side": [side_num] * n,
        "stacks": [float(stacks)] * n,
    }
    return env, n


def eval_formula_latest(expr: str, env: dict[str, list[float]], n: int) -> float | None:
    if n <= 0 or not expr or not expr.strip():
        return None
    ast = compile_formula(expr)
    series = _eval_node(ast, env, n)
    if not series:
        return None
    val = float(series[-1])
    return val if math.isfinite(val) else None
