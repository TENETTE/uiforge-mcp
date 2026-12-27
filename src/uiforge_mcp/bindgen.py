"""Data bindings for engines: one expression emitter plus a small runtime with the same functions per language.

C# (WPF, Avalonia, WinUI, Unity), C++ (Dear ImGui) and Luau (Roblox) all call Add, Where, Clamp, FormatNum...;
QML uses JavaScript. What an engine cannot update at runtime is listed by ``unsupported``, never dropped silently.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from typing import Any

from .binding import _resolve_color_literal, apply_bindings, compile_expr, js_expr

_FN = {"min": "Min", "max": "Max", "abs": "Abs", "round": "Round", "floor": "Floor", "ceil": "Ceil", "sqrt": "Sqrt", "sin": "Sin", "cos": "Cos",
       "clamp": "Clamp", "mix": "Lerp", "lerp": "Lerp", "where": "Where", "int": "Int", "float": "Float", "str": "Str",
       "pct": "Pct", "format_num": "FormatNum", "concat": "Concat", "upper": "Upper", "lower": "Lower"}
_BIN = {ast.Add: "Add", ast.Sub: "Sub", ast.Mult: "Mul", ast.Div: "Div", ast.FloorDiv: "FloorDiv", ast.Mod: "Mod",
        ast.Pow: "Pow"}
_CMP = {ast.Lt: "Lt", ast.Gt: "Gt", ast.LtE: "Le", ast.GtE: "Ge", ast.Eq: "Eq", ast.NotEq: "Ne"}
_PLACEHOLDER = re.compile(r"\{([A-Za-z_]\w*)\}")


def quote(text: Any) -> str:
    """A double-quoted literal valid in C#, C++, Luau and JavaScript."""
    out = str(text).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + out.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t") + '"'


def call_expr(expr: str, name: Callable[[str], str], prefix: str, colors: dict | None = None) -> str:
    """The expression as nested runtime calls, e.g. ``E.Mul(Get("hp"), 2.0)``."""
    compile_expr(expr)

    def call(fn: str, *args: str) -> str:
        return f"{prefix}{fn}({', '.join(args)})"

    def emit(n: ast.AST) -> str:
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool):
                return "true" if n.value else "false"
            if isinstance(n.value, str):
                return quote(_resolve_color_literal(n.value, colors, "js"))
            return repr(float(n.value))
        if isinstance(n, ast.Name):
            return name(n.id)
        if isinstance(n, ast.UnaryOp):
            inner = emit(n.operand)
            return inner if isinstance(n.op, ast.UAdd) else call("Not" if isinstance(n.op, ast.Not) else "Neg", inner)
        if isinstance(n, ast.BoolOp):
            return call("And" if isinstance(n.op, ast.And) else "Or", *map(emit, n.values))
        if isinstance(n, ast.BinOp):
            return call(_BIN[type(n.op)], emit(n.left), emit(n.right))
        if isinstance(n, ast.Compare):
            items = [n.left, *n.comparators]
            parts = [call(_CMP[type(op)], emit(a), emit(b)) for op, a, b in zip(n.ops, items, items[1:])]
            return parts[0] if len(parts) == 1 else call("And", *parts)
        if isinstance(n, ast.IfExp):
            return call("Where", emit(n.test), emit(n.body), emit(n.orelse))
        if isinstance(n, ast.Call):
            args = [emit(a) for a in n.args]
            if n.func.id == "clamp":
                args += ["0.0", "1.0"][len(args) - 1:]
            if n.func.id in ("round", "format_num") and len(args) == 1:
                args.append("0.0")
            if n.func.id == "pct" and len(args) == 1:
                args.append("100.0")
            return call(_FN[n.func.id], *args)
        raise ValueError(f"cannot translate binding expr: {expr}")

    return emit(ast.parse(str(expr).strip(), mode="eval").body)


def text_template(text: str, name: Callable[[str], str], prefix: str, known: set[str]) -> str | None:
    """Code for a text with {live} placeholders, or None when it has none."""
    parts, last = [], 0
    for m in _PLACEHOLDER.finditer(text):
        if m[1] in known:
            parts += [quote(text[last:m.start()]), name(m[1])]
            last = m.end()
    if not parts:
        return None
    return f"{prefix}Concat({', '.join([*parts, quote(text[last:])])})"


def rules(c: dict, nodes: list[dict]) -> list[dict]:
    """Every runtime rule: {"node", "el", "prop", "expr" | "template"} for exported nodes of a canvas."""
    by_id = {n["id"]: n for n in nodes}
    raw = {e["id"]: e for e in c.get("elements", [])}
    els = {e["id"]: e for e in apply_bindings(c).get("elements", [])}  # pieces are cut with the current data applied
    bound = {(b["target"], b["property"]) for b in c.get("bindings") or []}
    out = []
    for node in nodes:
        text = str(raw.get(node["id"], {}).get("text") or "")
        if node["kind"] == "text" and _PLACEHOLDER.search(text) and (node["id"], "text") not in bound:
            out.append({"node": node, "el": els[node["id"]], "prop": "text", "template": text})
    for b in c.get("bindings") or []:
        out.append({"node": by_id.get(b["target"]), "el": els.get(b["target"], {}), "target": b["target"],
                    "prop": str(b["property"]), "expr": str(b["expr"])})
    return out


def geometry(rule: dict) -> dict[str, float]:
    """How an element's own numbers map to its exported piece (which includes shadows and strokes)."""
    x0, y0, x1, y1 = rule["node"]["box"]
    el, w, h = rule["el"], max(1.0, x1 - x0), max(1.0, y1 - y0)
    ew, eh = float(el.get("width") or 0), float(el.get("height") or 0)
    ox, oy = el.get("origin") or [float(el.get("x", x0)) + ew / 2 if ew else (x0 + x1) / 2,
                                  float(el.get("y", y0)) + eh / 2 if eh else (y0 + y1) / 2]
    return {"dx": x0 - float(el.get("x", x0)), "dy": y0 - float(el.get("y", y0)),
            "sx": w / ew if ew else 1.0, "sy": h / eh if eh else 1.0, "angle": float(el.get("rotation") or 0),
            "px": (float(ox) - x0) / w, "py": (float(oy) - y0) / h}


SUPPORTED = {
    "godot": {"text", "width", "height", "x", "y", "rotation", "opacity", "style.opacity", "visible", "fill", "style.fill",
              "color", "style.color"},
    "json": None,  # the layout file carries every rule for a custom runtime
    "dotnet": {"text", "width", "height", "x", "y", "rotation", "opacity", "style.opacity", "visible"},
    "unity": {"text", "width", "height", "x", "y", "rotation", "opacity", "style.opacity", "visible"},
    "roblox": {"text", "width", "height", "x", "y", "rotation", "opacity", "style.opacity", "visible"},
    "qt-qml": {"text", "width", "height", "x", "y", "rotation", "opacity", "style.opacity", "visible"},
    "imgui": {"text", "x", "y", "visible"},
    "unreal": set(),
}
_TEXT_COLOR = {"fill", "style.fill", "color", "style.color"}


def engine_key(engine: str) -> str:
    return {"wpf": "dotnet", "avalonia": "dotnet", "winui": "dotnet", "unity-ugui": "unity"}.get(engine, engine)


def supported(rule: dict, engine: str) -> bool:
    key = engine_key(engine)
    allowed = SUPPORTED.get(key)
    if allowed is None:
        return True
    if rule["node"] is None:
        return False
    if rule["prop"] in _TEXT_COLOR and rule["node"]["kind"] == "text":
        return key in ("dotnet", "unity", "roblox", "qt-qml", "godot")
    return rule["prop"] in allowed


def unsupported(c: dict, nodes: list[dict], engine: str) -> list[str]:
    """Readable list of the bindings this export leaves static."""
    out = []
    els = {e["id"]: e for e in apply_bindings(c).get("elements", [])}
    for r in rules(c, nodes):
        if not supported(r, engine):
            el = els.get(r.get("target") or "", {})
            style = el.get("style") if isinstance(el.get("style"), dict) else {}
            gone = r["node"] is None and (el.get("visible") is False or float(style.get("opacity", 1) or 0) <= 0)
            why = "keeps it hidden, so the element is missing from this export" if gone else "is baked into a picture" if r["node"] is None and SUPPORTED.get(engine_key(engine)) else (
                "cannot change at runtime in this export")
            out.append(f"{r.get('target') or r['node']['id']}.{r['prop']} {why}")
    return out


_LINKS = {"navigate", "overlay", "back", "url"}
_RULES = {  # engine: (trigger kinds, actions) its generated code carries out
    "godot": ({"click", "key", "timer", "change", "load"}, None),
    "unity": ({"click", "timer", "change", "load"}, None),
    "wpf": ({"click"}, None), "avalonia": ({"click"}, None), "winui": ({"click"}, None),
    "qt-qml": ({"click"}, _LINKS), "imgui": ({"click"}, _LINKS),
}


def unsupported_rules(c: dict, engine: str) -> list[str]:
    """Interaction rules an engine export does not carry out (they stay listed in the .screen.json file)."""
    if engine == "json":
        return []
    triggers, actions = _RULES.get(engine, (set(), set()))
    return [f"{r['id']} {r['trigger']} -> {r['action']}" for r in c.get("interactions") or []
            if r["trigger"].split(":")[0] not in triggers or (actions is not None and r["action"] not in actions)
            or r["action"] in ("play", "stop")]


def code(rule: dict, name: Callable[[str], str], prefix: str, data: dict, colors: dict | None) -> str:
    if "template" in rule:
        return text_template(rule["template"], name, prefix, set(data)) or quote(rule["template"])
    return call_expr(rule["expr"], name, prefix, colors)


def qml_code(rule: dict, props: dict[str, str], data: dict, colors: dict | None) -> str:
    def prop(m: re.Match) -> str:
        return f"root.{props.get(m[1], m[1])}"

    if "template" in rule:
        parts, last, text = [], 0, rule["template"]
        for m in _PLACEHOLDER.finditer(text):
            if m[1] in data:
                parts += [quote(text[last:m.start()]), f"root.{props.get(m[1], m[1])}"]
                last = m.end()
        return " + ".join([*parts, quote(text[last:])])
    js = js_expr(rule["expr"], colors)
    js = re.sub(r"\.toLocaleString\('en-US',\{minimumFractionDigits:(.+?),maximumFractionDigits:\1\}\)",
                r".toLocaleString(Qt.locale('en_US'),'f',\1)", js)
    return re.sub(r'd\["(\w+)"\]', prop, js)


CS_RUNTIME = '''// UiForgeExpr.cs - generated by uiforge-mcp. Runtime for data-bound expressions (shared by every exported screen).
using System;
using System.Globalization;
using System.Linq;

namespace UIForge.Runtime
{
    public static class E
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        public static double N(object v)
        {
            if (v == null) return 0;
            if (v is bool b) return b ? 1 : 0;
            if (v is string s) { double r; return double.TryParse(s, NumberStyles.Float, Inv, out r) ? r : 0; }
            return Convert.ToDouble(v, Inv);
        }
        public static bool B(object v) { var s = v as string; return s != null ? s.Length > 0 : N(v) != 0; }
        public static string S(object v)
        {
            if (v == null) return "";
            if (v is bool b) return b ? "true" : "false";
            return v as string ?? N(v).ToString("0.######", Inv);
        }
        static bool Same(object a, object b) { return a is string || b is string ? S(a) == S(b) : N(a) == N(b); }
        public static object Add(object a, object b) { return a is string || b is string ? (object)(S(a) + S(b)) : N(a) + N(b); }
        public static object Sub(object a, object b) { return N(a) - N(b); }
        public static object Mul(object a, object b) { return N(a) * N(b); }
        public static object Div(object a, object b) { return N(b) == 0 ? 0 : N(a) / N(b); }
        public static object FloorDiv(object a, object b) { return N(b) == 0 ? 0 : Math.Floor(N(a) / N(b)); }
        public static object Mod(object a, object b) { var d = N(b); return d == 0 ? 0 : (N(a) % d + d) % d; }
        public static object Pow(object a, object b) { return Math.Pow(N(a), N(b)); }
        public static object Neg(object a) { return -N(a); }
        public static object Not(object a) { return !B(a); }
        public static object And(params object[] v) { return v.All(B); }
        public static object Or(params object[] v) { return v.Any(B); }
        public static object Lt(object a, object b) { return N(a) < N(b); }
        public static object Gt(object a, object b) { return N(a) > N(b); }
        public static object Le(object a, object b) { return N(a) <= N(b); }
        public static object Ge(object a, object b) { return N(a) >= N(b); }
        public static object Eq(object a, object b) { return Same(a, b); }
        public static object Ne(object a, object b) { return !Same(a, b); }
        public static object Where(object c, object a, object b) { return B(c) ? a : b; }
        public static object Min(params object[] v) { return v.Min(x => N(x)); }
        public static object Max(params object[] v) { return v.Max(x => N(x)); }
        public static object Abs(object a) { return Math.Abs(N(a)); }
        public static object Round(object a, object d) { var p = Math.Pow(10, (int)N(d)); return Math.Floor(N(a) * p + 0.5) / p; }
        public static object Floor(object a) { return Math.Floor(N(a)); }
        public static object Ceil(object a) { return Math.Ceiling(N(a)); }
        public static object Sqrt(object a) { return Math.Sqrt(Math.Max(0, N(a))); }
        public static object Sin(object a) { return Math.Sin(N(a) * Math.PI / 180); }
        public static object Cos(object a) { return Math.Cos(N(a) * Math.PI / 180); }
        public static object Clamp(object v, object lo, object hi) { return Math.Max(N(lo), Math.Min(N(hi), N(v))); }
        public static object Lerp(object a, object b, object t) { return N(a) + (N(b) - N(a)) * N(t); }
        public static object Int(object a) { return Math.Truncate(N(a)); }
        public static object Float(object a) { return N(a); }
        public static object Str(object a) { return S(a); }
        public static object Pct(object a, object hi) { return S(Round(100 * N(a) / Math.Max(1e-9, N(hi)), 0)) + "%"; }
        public static object FormatNum(object a, object d) { return N(a).ToString("N" + Math.Max(0, Math.Min(6, (int)N(d))), Inv); }
        public static object Concat(params object[] v) { return string.Concat(v.Select(S)); }
        public static object Upper(object a) { return S(a).ToUpperInvariant(); }
        public static object Lower(object a) { return S(a).ToLowerInvariant(); }
    }
}
'''

CPP_RUNTIME = '''// uiforge_expr.hpp - generated by uiforge-mcp. Runtime for data-bound expressions (C++17).
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <initializer_list>
#include <string>

namespace uifx {
struct V {
    double n = 0; std::string s; bool text = false;
    V(double v) : n(v) {}
    V(float v) : n(v) {}
    V(int v) : n(v) {}
    V(bool v) : n(v ? 1 : 0) {}
    V(const char* v) : s(v ? v : ""), text(true) {}
    V(std::string v) : s(std::move(v)), text(true) {}
};
inline double N(const V& v) { return v.text ? std::strtod(v.s.c_str(), nullptr) : v.n; }
inline bool B(const V& v) { return v.text ? !v.s.empty() : v.n != 0; }
inline std::string Fixed(double v, int d) { char b[64]; std::snprintf(b, sizeof b, "%.*f", d, v); return b; }
inline std::string S(const V& v) {
    if (v.text) return v.s;
    std::string r = Fixed(v.n, 6);
    r.erase(r.find_last_not_of('0') + 1);
    if (!r.empty() && r.back() == '.') r.pop_back();
    return r;
}
inline V Add(const V& a, const V& b) { return a.text || b.text ? V(S(a) + S(b)) : V(N(a) + N(b)); }
inline V Sub(const V& a, const V& b) { return N(a) - N(b); }
inline V Mul(const V& a, const V& b) { return N(a) * N(b); }
inline V Div(const V& a, const V& b) { return N(b) == 0 ? 0.0 : N(a) / N(b); }
inline V FloorDiv(const V& a, const V& b) { return N(b) == 0 ? 0.0 : std::floor(N(a) / N(b)); }
inline V Mod(const V& a, const V& b) { double d = N(b); return d == 0 ? 0.0 : std::fmod(std::fmod(N(a), d) + d, d); }
inline V Pow(const V& a, const V& b) { return std::pow(N(a), N(b)); }
inline V Neg(const V& a) { return -N(a); }
inline V Not(const V& a) { return !B(a); }
template <class... T> V And(const T&... v) { return (B(V(v)) && ...); }
template <class... T> V Or(const T&... v) { return (B(V(v)) || ...); }
inline V Lt(const V& a, const V& b) { return N(a) < N(b); }
inline V Gt(const V& a, const V& b) { return N(a) > N(b); }
inline V Le(const V& a, const V& b) { return N(a) <= N(b); }
inline V Ge(const V& a, const V& b) { return N(a) >= N(b); }
inline V Eq(const V& a, const V& b) { return a.text || b.text ? S(a) == S(b) : N(a) == N(b); }
inline V Ne(const V& a, const V& b) { return !B(Eq(a, b)); }
inline V Where(const V& c, const V& a, const V& b) { return B(c) ? a : b; }
template <class... T> V Min(const T&... v) { return std::min({N(V(v))...}); }
template <class... T> V Max(const T&... v) { return std::max({N(V(v))...}); }
inline V Abs(const V& a) { return std::fabs(N(a)); }
inline V Round(const V& a, const V& d) { double p = std::pow(10.0, (int)N(d)); return std::floor(N(a) * p + 0.5) / p; }
inline V Floor(const V& a) { return std::floor(N(a)); }
inline V Ceil(const V& a) { return std::ceil(N(a)); }
inline V Sqrt(const V& a) { return std::sqrt(std::max(0.0, N(a))); }
inline V Sin(const V& a) { return std::sin(N(a) * 0.017453292519943295); }
inline V Cos(const V& a) { return std::cos(N(a) * 0.017453292519943295); }
inline V Clamp(const V& v, const V& lo, const V& hi) { return std::max(N(lo), std::min(N(hi), N(v))); }
inline V Lerp(const V& a, const V& b, const V& t) { return N(a) + (N(b) - N(a)) * N(t); }
inline V Int(const V& a) { return std::trunc(N(a)); }
inline V Float(const V& a) { return N(a); }
inline V Str(const V& a) { return S(a); }
inline V Pct(const V& a, const V& hi) { return S(Round(100 * N(a) / std::max(1e-9, N(hi)), 0.0)) + "%"; }
inline V FormatNum(const V& a, const V& d) {
    std::string r = Fixed(N(a), std::max(0, std::min(6, (int)N(d))));
    size_t dot = r.find('.'), start = r[0] == '-' ? 1 : 0;
    for (size_t i = dot == std::string::npos ? r.size() : dot; i > start + 3;) r.insert(i -= 3, ",");
    return r;
}
template <class... T> V Concat(const T&... v) { return (std::string() + ... + S(V(v))); }
inline std::string Case(std::string r, bool up) {
    for (char& c : r) if (up ? c >= 'a' && c <= 'z' : c >= 'A' && c <= 'Z') c ^= 32;
    return r;
}
inline V Upper(const V& a) { return Case(S(a), true); }
inline V Lower(const V& a) { return Case(S(a), false); }
}  // namespace uifx
'''

LUAU_RUNTIME = '''local E = {}
function E.N(v) if v == true then return 1 end return tonumber(v) or 0 end
function E.B(v) if type(v) == "boolean" then return v end if type(v) == "string" then return v ~= "" end return E.N(v) ~= 0 end
function E.S(v)
	if type(v) ~= "number" then return if v == nil then "" else tostring(v) end
	if v % 1 == 0 then return string.format("%d", v) end
	return (string.gsub(string.gsub(string.format("%.6f", v), "0+$", ""), "%.$", ""))
end
local N, B, S = E.N, E.B, E.S
local function same(a, b) if type(a) == "string" or type(b) == "string" then return S(a) == S(b) end return N(a) == N(b) end
function E.Add(a, b) if type(a) == "string" or type(b) == "string" then return S(a) .. S(b) end return N(a) + N(b) end
function E.Sub(a, b) return N(a) - N(b) end
function E.Mul(a, b) return N(a) * N(b) end
function E.Div(a, b) return if N(b) == 0 then 0 else N(a) / N(b) end
function E.FloorDiv(a, b) return if N(b) == 0 then 0 else math.floor(N(a) / N(b)) end
function E.Mod(a, b) return if N(b) == 0 then 0 else N(a) % N(b) end
function E.Pow(a, b) return N(a) ^ N(b) end
function E.Neg(a) return -N(a) end
function E.Not(a) return not B(a) end
function E.And(...) for _, v in { ... } do if not B(v) then return false end end return true end
function E.Or(...) for _, v in { ... } do if B(v) then return true end end return false end
function E.Lt(a, b) return N(a) < N(b) end
function E.Gt(a, b) return N(a) > N(b) end
function E.Le(a, b) return N(a) <= N(b) end
function E.Ge(a, b) return N(a) >= N(b) end
function E.Eq(a, b) return same(a, b) end
function E.Ne(a, b) return not same(a, b) end
function E.Where(c, a, b) if B(c) then return a end return b end
function E.Min(first, ...) local r = N(first) for _, v in { ... } do r = math.min(r, N(v)) end return r end
function E.Max(first, ...) local r = N(first) for _, v in { ... } do r = math.max(r, N(v)) end return r end
function E.Abs(a) return math.abs(N(a)) end
function E.Round(a, d) local p = 10 ^ N(d) return math.floor(N(a) * p + 0.5) / p end
function E.Floor(a) return math.floor(N(a)) end
function E.Ceil(a) return math.ceil(N(a)) end
function E.Sqrt(a) return math.sqrt(math.max(0, N(a))) end
function E.Sin(a) return math.sin(math.rad(N(a))) end
function E.Cos(a) return math.cos(math.rad(N(a))) end
function E.Clamp(v, lo, hi) return math.max(N(lo), math.min(N(hi), N(v))) end
function E.Lerp(a, b, t) return N(a) + (N(b) - N(a)) * N(t) end
function E.Int(a) return (math.modf(N(a))) end
function E.Float(a) return N(a) end
function E.Str(a) return S(a) end
function E.Pct(a, hi) return S(E.Round(100 * N(a) / math.max(1e-9, N(hi)), 0)) .. "%" end
function E.FormatNum(a, d)
	local whole, rest = string.match(string.format("%." .. math.clamp(N(d), 0, 6) .. "f", N(a)), "^(-?%d+)(.*)$")
	local n = 1
	while n > 0 do whole, n = string.gsub(whole, "^(-?%d+)(%d%d%d)", "%1,%2") end
	return whole .. rest
end
function E.Concat(...) local r = "" for i = 1, select("#", ...) do r ..= S((select(i, ...))) end return r end
function E.Upper(a) return string.upper(S(a)) end
function E.Lower(a) return string.lower(S(a)) end
'''
