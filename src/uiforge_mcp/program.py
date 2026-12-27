"""The drawing language of batch(): variables, loops, conditions, relative sizes and user-defined components.

Expressions are evaluated by the restricted evaluator of ``binding``; nothing here runs Python or JavaScript.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .binding import FUNCS, eval_expr

MAX_OPS = 5000
MAX_DEPTH = 8
NUMERIC_KEYS = frozenset("""
    x y width height cx cy rx ry radius inner_radius corner_radius size gap row_gap col_gap padding dx dy count cols
    rotation skew scale scale_x scale_y start_angle end_angle thickness length major_length major_width opacity
    max_width fit_width letter_spacing item_height item_width stroke_width points point_x point_y origin pivot sides
""".split())
_VERTICAL = frozenset({"y", "height", "cy", "ry", "dy", "point_y"})
_PLACED = frozenset({"x", "y", "cx", "cy", "width", "height"})  # the layout step reads "50%" and "right" here
_KEYWORD = re.compile(r"\s*(?:center|middle|right|bottom|end|fill|fill\s*-\s*[\d.]+|-?[\d.]+%)\s*")
_BARE_PERCENT = re.compile(r"\s*(-?\d+(?:\.\d+)?)%\s*")
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)%")
_NAME = re.compile(r"""('[^']*'|"[^"]*")|\$([A-Za-z][\w-]*)|([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)""")
_BRACES = re.compile(r"\{([^{}]+)\}")
_SIDES = {
    "left": lambda b: b[0], "top": lambda b: b[1], "right": lambda b: b[0] + b[2], "bottom": lambda b: b[1] + b[3],
    "cx": lambda b: b[0] + b[2] / 2, "cy": lambda b: b[1] + b[3] / 2, "width": lambda b: b[2], "height": lambda b: b[3],
}


class Scope:
    """Names visible to expressions: variables, canvas and element boxes, and theme numbers."""

    def __init__(self, canvas: dict, boxes: Callable[[str], list[float] | None], numbers: dict | None = None,
                 variables: dict | None = None, prefix: str | None = None):
        self.canvas = canvas
        self.boxes = boxes
        self.numbers = numbers or {}
        self.vars = dict(variables or {})
        self.prefix = prefix
        self.prev: list[float] | None = None

    def child(self, **variables: Any) -> Scope:
        out = Scope(self.canvas, self.boxes, self.numbers, {**self.vars, **variables}, self.prefix)
        out.prev = self.prev
        return out

    def box(self, name: str) -> list[float] | None:
        if name == "canvas":
            return [0.0, 0.0, float(self.canvas["width"]), float(self.canvas["height"])]
        if name == "prev":
            return self.prev
        return (self.boxes(f"{self.prefix}_{name}") if self.prefix else None) or self.boxes(name)

    def lookup(self, dotted: str) -> Any:
        head, _, tail = dotted.partition(".")
        if head in self.vars:
            value = self.vars[head]
            for part in tail.split("."):
                if not isinstance(value, dict) or part not in value:
                    raise ValueError(f"'{dotted}': '{part}' is not in {head}")
                value = value[part]
            return value
        name, _, side = dotted.rpartition(".")
        box = self.box(name)
        if box is None:
            raise ValueError(f"'{dotted}': no element, group or frame named '{name}' exists yet")
        if side not in _SIDES:
            raise ValueError(f"'{dotted}': use one of {', '.join(_SIDES)}")
        return _SIDES[side](box)

    def knows(self, name: str) -> bool:
        """Is this a variable, a function or the side of something already drawn (not just a word of a text)?"""
        head, _, side = name.rpartition(".")
        return name.split(".")[0] in self.vars or name in FUNCS or (side in _SIDES and bool(head) and self.box(head) is not None)

    def eval(self, text: str, total: float | None = None) -> Any:
        """Evaluate one expression; ``total`` is what a percentage refers to."""
        data = {k: v for k, v in self.vars.items() if isinstance(v, (int, float, str, bool))}
        if total is not None:
            text = _PERCENT.sub(lambda m: f"({float(m[1]) / 100 * total:g})", text)

        def name(m: re.Match) -> str:
            if m[1]:
                return m[1]
            if m[2]:
                if m[2] not in self.numbers:
                    raise ValueError(f"unknown theme number '${m[2]}'")
                value: Any = float(self.numbers[m[2]])
            else:
                value = self.lookup(m[3])
            key = f"ref{len(data)}"
            data[key] = value
            return key

        try:
            return eval_expr(_NAME.sub(name, text), data)
        except ValueError as exc:
            known = ", ".join(sorted(k for k in self.vars if k not in FUNCS)) or "none"
            raise ValueError(f"expression '{text}': {str(exc).replace('binding expr', 'expression')} "
                             f"(variables here: {known})") from exc

    def fill_braces(self, text: str) -> str:
        """Replace {expr} when it only uses variables; {live_data} placeholders of the design stay as they are."""
        def one(m: re.Match) -> str:
            names = set(re.findall(r"[A-Za-z_]\w*", re.sub(r"'[^']*'|\"[^\"]*\"", "", m[1])))
            roots = {n for n in names if n in self.vars}
            if not roots or not all(n in self.vars or n in FUNCS or f".{n}" in m[1] for n in names):
                return m[0]
            return _text(self.eval(m[1]))

        return _BRACES.sub(one, text)


def _text(value: Any) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def resolve(value: Any, scope: Scope, key: str | None = None, total: tuple[float, float] | None = None) -> Any:
    """Evaluate the expressions inside one operation argument."""
    if isinstance(value, str):
        if value.startswith("="):
            return scope.eval(value[1:])
        if key in NUMERIC_KEYS:
            text = value.strip()
            bare = _BARE_PERCENT.fullmatch(text)
            if bare and total is not None and key not in _PLACED:
                return float(bare[1]) / 100 * total[1 if key in _VERTICAL else 0]
            if not text or _is_number(text) or _KEYWORD.fullmatch(text) or re.fullmatch(r"\$[\w-]+", text):
                return value
            text = scope.fill_braces(text)
            if _is_number(text) or _KEYWORD.fullmatch(text) or (text.isidentifier() and text not in scope.vars):
                return text  # words such as "stretch" are values of the tool, not variables
            return scope.eval(text, None if total is None else total[1 if key in _VERTICAL else 0])
        return scope.fill_braces(value) if "{" in value else value
    if isinstance(value, dict):
        return {k: resolve(v, scope, k if key == "layout_size" else None) for k, v in value.items()}
    if key == "points" and isinstance(value, list):
        return [[resolve(v, scope, "point_y" if i else "point_x", total) for i, v in enumerate(p)] if isinstance(p, list)
                else resolve(p, scope, key, total) for p in value]
    if isinstance(value, list):
        nested = key if key in ("origin", "pivot", "radius") else None
        return [resolve(v, scope, nested, total) for v in value]
    return value


def loop_items(op: dict, scope: Scope, data: dict) -> list[dict]:
    """The variables of every pass of {"op": "repeat", "count" | "over", "as", "do"}."""
    name = str(op.get("as") or "i")
    if op.get("over") is not None:
        rows = op["over"]
        if isinstance(rows, str):
            rows = scope.vars.get(rows, data.get(rows))
        if not isinstance(rows, list):
            raise ValueError("repeat over needs a list, or the name of a list in let / set_binding data")
        extra = {} if "n" in scope.vars else {"n": len(rows)}  # never replace the author's own n
        return [{**extra, "i": i, name: row} for i, row in enumerate(rows)]
    count = op.get("count")
    count = int(scope.eval(count) if isinstance(count, str) else count or 0)
    if not 0 <= count <= MAX_OPS:
        raise ValueError(f"repeat count must be between 0 and {MAX_OPS}")
    extra = {} if "n" in scope.vars else {"n": count}
    return [{**extra, name: i} for i in range(count)]


def expand(ops: Any, scope: Scope, data: dict) -> list[dict]:
    """Unroll let / repeat / when in the children of a layout container and resolve their expressions."""
    out: list[dict] = []
    if not isinstance(ops, list):
        raise ValueError("children must be a list of operations")
    for raw in ops:
        if not isinstance(raw, dict):
            raise ValueError("every child must be an operation object")
        if raw.get("op") == "let":
            scope.vars.update(let(raw, scope))
        elif not allowed(raw, scope):
            continue
        elif raw.get("op") == "repeat":
            for variables in loop_items(raw, scope, data):
                out.extend(expand(raw.get("do"), scope.child(**variables), data))
        else:
            out.append(resolve_op(raw, scope, data))
        if len(out) > MAX_OPS:
            raise ValueError(f"more than {MAX_OPS} operations")
    return out


def let(op: dict, scope: Scope) -> dict:
    """New variables; a string is an expression when it can be one, else plain text."""
    out: dict = {}
    for key, value in op.items():
        if key in ("op", "when", "canvas"):
            continue
        if not key.isidentifier() or key in FUNCS or key in ("canvas", "prev"):
            raise ValueError(f"let: '{key}' cannot be a variable name")
        inner = scope.child(**out)
        if isinstance(value, str):
            names = re.findall(r"[A-Za-z_]\w*(?:\.\w+)*", value)
            is_expr = value.startswith("=") or bool(names) and all(inner.knows(n) for n in names)
            value = inner.eval(value.removeprefix("=")) if is_expr else inner.fill_braces(value)
        out[key] = value
    return out


def allowed(op: dict, scope: Scope) -> bool:
    cond = op.get("when")
    return True if cond is None else bool(scope.eval(cond) if isinstance(cond, str) else cond)


def resolve_op(op: dict, scope: Scope, data: dict, total: tuple[float, float] | None = None) -> dict:
    out = {}
    for key, value in op.items():
        if key == "when":
            continue
        if key == "children" and value:
            if isinstance(value, dict):
                out[key] = {k: expand(v, scope.child(), data) for k, v in value.items()}
            elif isinstance(value, list) and value and isinstance(value[0], list):
                out[key] = [expand(v, scope.child(), data) for v in value]
            else:
                out[key] = expand(value, scope.child(), data)
        elif key == "expr" and isinstance(value, str):
            out[key] = scope.fill_braces(value)
        else:
            out[key] = resolve(value, scope, key, total)
    return out
