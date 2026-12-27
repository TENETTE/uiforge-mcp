"""Safe reactive data binding: canvas variables and expressions driving element properties.

A canvas can hold default ``data`` (e.g. {"hp": 75, "max_hp": 100, "name": "Aria"}) and ``bindings``
([{"target": "hp_bar", "property": "width", "expr": "clamp(hp / max_hp, 0, 1) * 240"}]).
Expressions are validated against a strict AST whitelist (arithmetic, comparisons and pure helpers only).
"""

from __future__ import annotations

import ast
import copy
import json
import math
import re
from functools import lru_cache
from typing import Any

MAX_EXPR = 400
MAX_POW_EXP = 64.0
MAX_STR_LEN = 4096
_NODES = (
    ast.Expression, ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.Call, ast.IfExp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or, ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.Eq, ast.NotEq,
)


def _safe_pow(base: Any, exp: Any) -> float:
    b = float(base)
    e = float(exp)
    if not (math.isfinite(b) and math.isfinite(e)):
        raise ValueError("power arguments must be finite numbers")
    if abs(e) > MAX_POW_EXP:
        raise ValueError(f"exponent {e:g} exceeds safety limit ({MAX_POW_EXP:g})")
    if abs(b) > 1e6 and abs(e) > 2.0:
        raise ValueError("power base/exponent exceeds safety limit")
    if b == 0.0 and e < 0.0:
        return 0.0
    res = b ** e
    if isinstance(res, complex) or not math.isfinite(float(res)):
        raise ValueError("power result is not a finite real number")
    return float(res)


def _safe_mul(a: Any, b: Any) -> Any:
    if isinstance(a, str) and isinstance(b, int):
        if b < 0 or len(a) * b > MAX_STR_LEN:
            raise ValueError(f"string repetition exceeds safety limit ({MAX_STR_LEN} chars)")
        return a * b
    if isinstance(b, str) and isinstance(a, int):
        if a < 0 or len(b) * a > MAX_STR_LEN:
            raise ValueError(f"string repetition exceeds safety limit ({MAX_STR_LEN} chars)")
        return a * b
    return a * b


def _safe_add(a: Any, b: Any) -> Any:
    if isinstance(a, str) and isinstance(b, str):
        if len(a) + len(b) > MAX_STR_LEN:
            raise ValueError(f"string concatenation exceeds safety limit ({MAX_STR_LEN} chars)")
        return a + b
    return a + b


def _safe_div(a: Any, b: Any) -> float:
    fa, fb = float(a), float(b)
    if not (math.isfinite(fa) and math.isfinite(fb)) or fb == 0.0:
        return 0.0
    res = fa / fb
    return res if math.isfinite(res) else 0.0


def _safe_floordiv(a: Any, b: Any) -> int | float:
    fa, fb = float(a), float(b)
    if not (math.isfinite(fa) and math.isfinite(fb)) or fb == 0.0:
        return 0.0
    if isinstance(a, int) and not isinstance(a, bool) and isinstance(b, int) and not isinstance(b, bool):
        return a // b
    res = math.floor(fa / fb)
    return float(res) if math.isfinite(res) else 0.0


def _safe_mod(a: Any, b: Any) -> int | float:
    fa, fb = float(a), float(b)
    if not (math.isfinite(fa) and math.isfinite(fb)) or fb == 0.0:
        return 0.0
    if isinstance(a, int) and not isinstance(a, bool) and isinstance(b, int) and not isinstance(b, bool):
        return a % b
    res = fa % fb
    return res if math.isfinite(res) else 0.0


class _SafeOps(ast.NodeTransformer):
    """Rewrite arithmetic ops into DoS-bounded and zero-division-safe helpers."""

    _MAP = {
        ast.Pow: "_safe_pow",
        ast.Mult: "_safe_mul",
        ast.Add: "_safe_add",
        ast.Div: "_safe_div",
        ast.FloorDiv: "_safe_floordiv",
        ast.Mod: "_safe_mod",
    }

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        node = self.generic_visit(node)
        helper = self._MAP.get(type(node.op))
        if helper:
            return ast.copy_location(
                ast.Call(func=ast.Name(id=helper, ctx=ast.Load()), args=[node.left, node.right], keywords=[]),
                node,
            )
        return node


def _safe_clamp(v: Any, lo: Any = 0.0, hi: Any = 1.0) -> float:
    fv, flo, fhi = float(v), float(lo), float(hi)
    if not math.isfinite(fv):
        return flo if math.isfinite(flo) else 0.0
    if flo > fhi:
        flo, fhi = fhi, flo
    return max(flo, min(fhi, fv))


def _safe_round(val: Any, ndigits: Any = None) -> int | float:
    n = float(val)
    if not math.isfinite(n):
        return 0
    if ndigits is None:
        return round(n)
    d = max(-6, min(6, int(ndigits)))
    return round(n, d)


def _format_num(val: Any, decimals: Any = 0) -> str:
    d = max(0, min(6, int(decimals)))
    n = float(val)
    if not math.isfinite(n):
        n = 0.0
    return f"{n:,.{d}f}" if d > 0 else f"{round(n):,}"


def _concat(*args: Any) -> str:
    out = "".join(str(a) for a in args)
    if len(out) > MAX_STR_LEN:
        raise ValueError(f"concat result exceeds safety limit ({MAX_STR_LEN} chars)")
    return out


FUNCS: dict[str, Any] = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": _safe_round,
    "floor": math.floor,
    "ceil": math.ceil,
    "sqrt": lambda x: math.sqrt(max(0.0, float(x))) if math.isfinite(float(x)) else 0.0,
    "sin": lambda deg: math.sin(math.radians(float(deg))),
    "cos": lambda deg: math.cos(math.radians(float(deg))),
    "clamp": _safe_clamp,
    "mix": lambda a, b, t: float(a) + (float(b) - float(a)) * float(t),
    "lerp": lambda a, b, t: float(a) + (float(b) - float(a)) * float(t),
    "where": lambda cond, a, b: a if cond else b,
    "int": lambda x: int(float(x)) if isinstance(x, str) else int(x),
    "float": float,
    "str": str,
    "pct": lambda v, hi=100.0: f"{round(100.0 * float(v) / max(1e-9, float(hi)))}%",
    "format_num": _format_num,
    "concat": _concat,
    "upper": lambda s: str(s).upper(),
    "lower": lambda s: str(s).lower(),
}

_FUNC_ARITY: dict[str, tuple[int, int | None]] = {
    "min": (2, None),
    "max": (2, None),
    "abs": (1, 1),
    "round": (1, 2),
    "floor": (1, 1),
    "ceil": (1, 1),
    "sqrt": (1, 1),
    "sin": (1, 1),
    "cos": (1, 1),
    "clamp": (1, 3),
    "mix": (3, 3),
    "lerp": (3, 3),
    "where": (3, 3),
    "int": (1, 1),
    "float": (1, 1),
    "str": (1, 1),
    "pct": (1, 2),
    "format_num": (1, 2),
    "concat": (0, None),
    "upper": (1, 1),
    "lower": (1, 1),
}


@lru_cache(maxsize=256)
def compile_expr(expr: str):
    """Validate and compile a binding expression. Rejects attributes, subscripts, imports and loops."""
    text = str(expr or "").strip()
    if not text:
        raise ValueError("binding expr must be a non-empty expression like 'clamp(hp / max_hp, 0, 1) * 240'")
    if len(text) > MAX_EXPR:
        raise ValueError(f"binding expr is over {MAX_EXPR} characters")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"binding expr syntax error: {exc.msg}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            raise ValueError(f"binding expr: '{type(node).__name__}' is not allowed - use plain variables, "
                             "arithmetic, comparisons and helpers like clamp(), where(), round(), pct()")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("binding expr: names cannot start with '_'")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS or node.keywords:
                raise ValueError(f"binding expr: unknown function. Available: {', '.join(sorted(FUNCS))}")
            lo_a, hi_a = _FUNC_ARITY[node.func.id]
            n_args = len(node.args)
            if n_args < lo_a or (hi_a is not None and n_args > hi_a):
                need = f"{lo_a}" if lo_a == hi_a else (f"{lo_a}..{hi_a}" if hi_a is not None else f">={lo_a}")
                raise ValueError(f"binding expr: {node.func.id}() expects {need} argument(s), got {n_args}")
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float, str, bool)):
                raise ValueError("binding expr: only numbers, strings and booleans are allowed")
            if isinstance(node.value, float) and not math.isfinite(node.value):
                raise ValueError("binding expr: numeric literals must be finite")
    safe_tree = ast.fix_missing_locations(_SafeOps().visit(tree))
    return compile(safe_tree, "<binding>", "eval")


def eval_expr(expr: str, data: dict[str, Any]) -> Any:
    """Evaluate a validated binding expression against ``data``."""
    code = compile_expr(expr)
    ns: dict[str, Any] = {
        "__builtins__": {},
        "_safe_pow": _safe_pow,
        "_safe_mul": _safe_mul,
        "_safe_add": _safe_add,
        "_safe_div": _safe_div,
        "_safe_floordiv": _safe_floordiv,
        "_safe_mod": _safe_mod,
    }
    ns.update(FUNCS)
    for k, v in (data or {}).items():
        if isinstance(k, str) and k.isidentifier() and not k.startswith("_") and k not in FUNCS:
            ns[k] = v
    try:
        return eval(code, ns)
    except Exception as exc:
        raise ValueError(f"binding expr '{expr}' failed: {exc}") from exc


def _set_nested(el: dict, prop: str, value: Any) -> None:
    parts = prop.split(".")
    node = el
    for i, key in enumerate(parts[:-1]):
        cur = node.get(key)
        if key == "style" and i == 0 and isinstance(cur, str):
            cur = {"use": cur}
        elif not isinstance(cur, dict):
            cur = {"color": cur} if isinstance(cur, str) else {}
        else:
            cur = dict(cur)
        node[key] = cur
        node = cur
    node[parts[-1]] = value


def awake(canvas: dict, props: set[str] | None = None) -> dict:
    """The canvas for an export with live bindings: what a binding hides or empties right now is drawn anyway,
    because the exported code shows it later. ``props`` limits this to what the target can change at runtime."""
    kinds = {str(b.get("property")) for b in canvas.get("bindings") or []} & {
        "opacity", "style.opacity", "visible", "width", "height", "text"}
    kinds = kinds if props is None else kinds & props
    if not kinds:
        return canvas
    shown = {b["target"] for b in canvas["bindings"] if b.get("property") == "visible"} if "visible" in kinds else set()
    return {**canvas, "_awake": sorted(kinds),
            "elements": [{**e, "visible": True} if e["id"] in shown else e for e in canvas["elements"]]}


def apply_bindings(canvas: dict, extra_data: dict[str, Any] | None = None) -> dict:
    """Return a copy of ``canvas`` with all data bindings applied (or the same dict if none exist)."""
    bindings = canvas.get("bindings") or []
    base_data = canvas.get("data") or {}
    if not bindings and not extra_data:
        return canvas
    merged = {**base_data, **(extra_data or {})}
    out = copy.deepcopy(canvas)
    if merged:
        out["data"] = merged
    if not bindings:
        return out
    by_id = {e["id"]: e for e in out.get("elements", [])}
    shown = out.get("_awake") or ()
    for rule in bindings:
        el = by_id.get(rule.get("target"))
        if el is None:
            continue
        prop = str(rule.get("property", ""))
        expr = str(rule.get("expr", ""))
        if not prop or not expr:
            continue
        val = eval_expr(expr, merged)
        if prop in shown and (prop in ("opacity", "style.opacity", "visible")
                              or prop == "text" and not str(val) or prop in ("width", "height") and float(val) <= 0.5):
            if "opacity" in prop:
                _set_nested(el, "style.opacity", 1.0)
            elif prop == "visible":
                el["visible"] = True
            continue  # an empty text or bar keeps its designed look; the runtime sets the live value
        if prop == "opacity":
            fv = float(val)
            _set_nested(el, "style.opacity", max(0.0, min(1.0, fv)) if math.isfinite(fv) else 0.0)
        elif prop == "visible":
            el["visible"] = bool(val)
        elif prop == "text":
            el["text"] = str(val)
        elif prop in ("width", "height"):
            fv = float(val)
            el[prop] = max(0.0, fv) if math.isfinite(fv) else 0.0
        else:
            _set_nested(el, prop, val)
    return out


def _resolve_color_literal(val: str, theme_colors: dict | None, target: str) -> str:
    """Resolve UIForge '$token' and 'color@alpha' colour literals for JS/CSS or Godot GDScript."""
    s = val.strip()
    if not s:
        return val
    looks_token = s.startswith("$") and len(s) > 1 and not any(ch.isspace() for ch in s)
    looks_alpha_col = bool(re.fullmatch(r"(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]+)@[0-9]*\.?[0-9]+", s))
    if not (looks_token or looks_alpha_col):
        return val
    try:
        from .colors import parse_color
        r, g, b, a = parse_color(s, theme_colors or {})
        if target == "gdscript":
            return f"#{r:02x}{g:02x}{b:02x}" if a == 255 else f"#{r:02x}{g:02x}{b:02x}{a:02x}"
        if a == 255:
            return f"#{r:02x}{g:02x}{b:02x}"
        alpha_s = f"{round(a / 255.0, 3):g}"
        return f"rgba({r},{g},{b},{alpha_s})"
    except Exception:
        return val


def _js_string(val: str) -> str:
    """Emit a safe JS string literal immune to HTML </script> breakout and Unicode line separators."""
    return (
        json.dumps(val)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _gd_string(val: str) -> str:
    """Emit a safe GDScript double-quoted string literal with control chars properly escaped."""
    escaped = (
        val.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def js_expr(expr: str, theme_colors: dict | None = None) -> str:
    """Translate a validated binding expression to a safe JavaScript expression for web/React runtime."""
    compile_expr(expr)
    tree = ast.parse(str(expr).strip(), mode="eval")

    def emit(n: ast.AST) -> str:
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool):
                return "true" if n.value else "false"
            if isinstance(n.value, str):
                return _js_string(_resolve_color_literal(n.value, theme_colors, "js"))
            return repr(float(n.value)) if isinstance(n.value, float) else str(n.value)
        if isinstance(n, ast.Name):
            return f"d[{json.dumps(n.id)}]"
        if isinstance(n, ast.UnaryOp):
            inner = emit(n.operand)
            if isinstance(n.op, ast.USub):
                return f"(-({inner}))"
            if isinstance(n.op, ast.UAdd):
                return f"(+({inner}))"
            if isinstance(n.op, ast.Not):
                return f"(!({inner}))"
        if isinstance(n, ast.BoolOp):
            op = " && " if isinstance(n.op, ast.And) else " || "
            return "(" + op.join(emit(v) for v in n.values) + ")"
        if isinstance(n, ast.BinOp):
            l, r = emit(n.left), emit(n.right)
            if isinstance(n.op, ast.Pow):
                return f"Math.pow({l},{r})"
            if isinstance(n.op, ast.Div):
                return f"((a,b)=>(b===0||!Number.isFinite(b)?0:a/b))(Number({l}),Number({r}))"
            if isinstance(n.op, ast.FloorDiv):
                return f"((a,b)=>(b===0||!Number.isFinite(b)?0:Math.floor(a/b)))(Number({l}),Number({r}))"
            if isinstance(n.op, ast.Mod):
                return f"((a,b)=>(b===0||!Number.isFinite(b)?0:((a%b)+b)%b))(Number({l}),Number({r}))"
            ops = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
            return f"(({l}){ops[type(n.op)]}({r}))"
        if isinstance(n, ast.Compare):
            ops = {ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">=", ast.Eq: "===", ast.NotEq: "!=="}
            parts = []
            left = emit(n.left)
            for op, comp in zip(n.ops, n.comparators):
                right = emit(comp)
                parts.append(f"(({left}){ops[type(op)]}({right}))")
                left = right
            return "(" + " && ".join(parts) + ")"
        if isinstance(n, ast.IfExp):
            return f"(({emit(n.test)})?({emit(n.body)}):({emit(n.orelse)}))"
        if isinstance(n, ast.Call):
            fn = n.func.id
            a = [emit(arg) for arg in n.args]
            if fn == "sqrt":
                return f"Math.sqrt(Math.max(0,Number({a[0]})))"
            if fn in ("sin", "cos"):
                return f"Math.{fn}(Number({a[0]})*Math.PI/180)"
            if fn == "round":
                if len(a) == 1:
                    return f"Math.round(Number({a[0]}))"
                return f"((v,p)=>Math.round(v*p)/p)(Number({a[0]}),Math.pow(10,Math.max(-6,Math.min(6,Math.trunc(Number({a[1]}))))))"
            if fn in ("min", "max", "abs", "floor", "ceil"):
                return f"Math.{fn}({','.join(a)})"
            if fn == "clamp":
                lo = a[1] if len(a) > 1 else "0"
                hi = a[2] if len(a) > 2 else "1"
                return f"Math.max(Number({lo}),Math.min(Number({hi}),Number({a[0]})))"
            if fn in ("mix", "lerp"):
                return f"(Number({a[0]})+(Number({a[1]})-Number({a[0]}))*Number({a[2]}))"
            if fn == "where":
                return f"(({a[0]})?({a[1]}):({a[2]}))"
            if fn == "int":
                return f"Math.trunc(Number({a[0]}))"
            if fn == "float":
                return f"Number({a[0]})"
            if fn == "str":
                return f"String({a[0]})"
            if fn == "pct":
                hi = a[1] if len(a) > 1 else "100"
                return f"(Math.round(100*Number({a[0]})/Math.max(1e-9,Number({hi})))+'%')"
            if fn == "format_num":
                dec = a[1] if len(a) > 1 else "0"
                d_expr = f"Math.min(6,Math.max(0,Math.trunc(Number({dec}))))"
                return f"(Number.isFinite(Number({a[0]}))?Number({a[0]}):0).toLocaleString('en-US',{{minimumFractionDigits:{d_expr},maximumFractionDigits:{d_expr}}})"
            if fn == "concat":
                return f"[{','.join(a)}].map(String).join('')"
            if fn == "upper":
                return f"String({a[0]}).toUpperCase()"
            if fn == "lower":
                return f"String({a[0]}).toLowerCase()"
        raise ValueError(f"cannot translate binding expr: {expr}")

    return emit(tree.body)


def gdscript_expr(expr: str, theme_colors: dict | None = None) -> str:
    """Translate a validated binding expression to a safe Godot 4 GDScript expression."""
    compile_expr(expr)
    tree = ast.parse(str(expr).strip(), mode="eval")

    def emit(n: ast.AST) -> str:
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool):
                return "true" if n.value else "false"
            if isinstance(n.value, str):
                return _gd_string(_resolve_color_literal(n.value, theme_colors, "gdscript"))
            return repr(float(n.value)) if isinstance(n.value, float) else str(n.value)
        if isinstance(n, ast.Name):
            return f'data.get("{n.id}", 0)'
        if isinstance(n, ast.UnaryOp):
            inner = emit(n.operand)
            if isinstance(n.op, ast.USub):
                return f"(-({inner}))"
            if isinstance(n.op, ast.UAdd):
                return f"(+({inner}))"
            if isinstance(n.op, ast.Not):
                return f"(not ({inner}))"
        if isinstance(n, ast.BoolOp):
            op = " and " if isinstance(n.op, ast.And) else " or "
            return "(" + op.join(emit(v) for v in n.values) + ")"
        if isinstance(n, ast.BinOp):
            l, r = emit(n.left), emit(n.right)
            if isinstance(n.op, ast.Pow):
                return f"pow(float({l}), float({r}))"
            if isinstance(n.op, ast.FloorDiv):
                return f"(0.0 if float({r}) == 0.0 else floor(float({l}) / float({r})))"
            if isinstance(n.op, ast.Div):
                return f"(0.0 if float({r}) == 0.0 else float({l}) / float({r}))"
            if isinstance(n.op, ast.Mod):
                return f"(0.0 if float({r}) == 0.0 else fposmod(float({l}), float({r})))"
            ops = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
            return f"(({l}) {ops[type(n.op)]} ({r}))"
        if isinstance(n, ast.Compare):
            ops = {ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
            parts = []
            left = emit(n.left)
            for op, comp in zip(n.ops, n.comparators):
                right = emit(comp)
                parts.append(f"(({left}) {ops[type(op)]} ({right}))")
                left = right
            return "(" + " and ".join(parts) + ")"
        if isinstance(n, ast.IfExp):
            return f"(({emit(n.body)}) if ({emit(n.test)}) else ({emit(n.orelse)}))"
        if isinstance(n, ast.Call):
            fn = n.func.id
            a = [emit(arg) for arg in n.args]
            if fn == "sqrt":
                return f"sqrt(max(0.0, float({a[0]})))"
            if fn in ("sin", "cos"):
                return f"{fn}(deg_to_rad(float({a[0]})))"
            if fn == "round":
                if len(a) == 1:
                    return f"round(float({a[0]}))"
                p_expr = f"pow(10.0, float(clampi(int({a[1]}), -6, 6)))"
                return f"(round(float({a[0]}) * {p_expr}) / {p_expr})"
            if fn in ("min", "max", "abs", "floor", "ceil"):
                return f"{fn}({', '.join(f'float({x})' for x in a)})"
            if fn == "clamp":
                lo = a[1] if len(a) > 1 else "0.0"
                hi = a[2] if len(a) > 2 else "1.0"
                return f"clampf(float({a[0]}), float({lo}), float({hi}))"
            if fn in ("mix", "lerp"):
                return f"lerpf(float({a[0]}), float({a[1]}), float({a[2]}))"
            if fn == "where":
                return f"(({a[1]}) if ({a[0]}) else ({a[2]}))"
            if fn == "int":
                return f"int({a[0]})"
            if fn == "float":
                return f"float({a[0]})"
            if fn == "str":
                return f"str({a[0]})"
            if fn == "pct":
                hi = a[1] if len(a) > 1 else "100.0"
                return f'(str(int(round(100.0 * float({a[0]}) / max(1e-9, float({hi}))))) + "%")'
            if fn == "format_num":
                dec = a[1] if len(a) > 1 else "0"
                return f"_fmt_num(float({a[0]}), clampi(int({dec}), 0, 6))"
            if fn == "concat":
                return "(" + " + ".join(f"str({x})" for x in a) + ")" if a else '""'
            if fn == "upper":
                return f"str({a[0]}).to_upper()"
            if fn == "lower":
                return f"str({a[0]}).to_lower()"
        raise ValueError(f"cannot translate binding expr to GDScript: {expr}")

    return emit(tree.body)
