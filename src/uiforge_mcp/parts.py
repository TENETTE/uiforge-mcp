"""Composites made of plain elements: text with mixed styles, charts and tables. Everything stays editable and
every exporter already knows how to write it."""

from __future__ import annotations

import math
import re
from typing import Any

from .components import _skin, _theme_font, _tok, _with_alpha
from .icons import build_icon_element
from .render import TextLayout, resolve_style
from .store import slugify

SERIES = ("$primary", "$accent", "$success", "$danger", "$muted")
# "₺62.480", "%8,4", "+12", "1.5 kg": text that reads as a number and belongs on the right of its column
_NUMBER = re.compile(r"\s*[^\w\s]*\s*\d[\d.,\s]*\s*(?:[^\w\s]+|[A-Za-z]{1,3})?\s*")
_SPAN_KEYS = {"text", "icon", "color", "size", "weight", "font", "italic", "decoration", "features", "letter_spacing"}


def _measure(st, props: dict) -> TextLayout:
    return TextLayout({k: v for k, v in props.items() if v is not None}, resolve_style(props.get("style"), st.theme), st.fonts, 4.0)


def rich_text(st, args: dict, base: str) -> list[dict]:
    """Words of all spans set on common baselines, wrapped at max_width and aligned as one paragraph."""
    spans = args.get("spans")
    if not isinstance(spans, list) or not spans or not all(isinstance(s, dict) for s in spans):
        raise ValueError('spans must be a list like [{"text": "Can "}, {"text": "75", "weight": 700, "color": "$danger"}, {"icon": "heart"}]')
    size, color = float(args.get("size") or 24), args.get("color") or _tok(st.theme.get("colors") or {}, "text", "#ffffff")
    max_width = args.get("max_width")
    lines: list[list[dict]] = [[]]
    cursor = 0.0
    for n, span in enumerate(spans):
        extra = set(span) - _SPAN_KEYS
        if extra:
            raise ValueError(f"span {n}: unknown keys {', '.join(sorted(extra))}. Use {', '.join(sorted(_SPAN_KEYS))}")
        look = {"font": args.get("font"), "weight": args.get("weight"), "size": size, "color": color,
                **{k: v for k, v in span.items() if k not in ("text", "icon")}}
        if span.get("icon"):
            side = float(look["size"])
            if max_width and cursor + side > float(max_width) and lines[-1]:
                lines.append([])
                cursor = 0.0
            lines[-1].append({"icon": span["icon"], "x": cursor, "w": side, "look": look, "span": n})
            cursor += side
            continue
        probe = {k: v for k, v in look.items() if k != "color"}
        for k, piece in enumerate(str(span.get("text") or "").split("\n")):
            if k:
                lines.append([])
                cursor = 0.0
            words = [w + " " for w in piece.split(" ")]
            words[-1] = words[-1][:-1]
            for word in filter(None, words):
                layout = _measure(st, {**probe, "text": word})
                bare = layout._width(word.rstrip()) / 4.0
                width = layout._width(word) / 4.0
                if max_width and cursor + bare > float(max_width) and lines[-1]:
                    lines.append([])
                    cursor = 0.0
                last = lines[-1][-1] if lines[-1] else None
                if last and last.get("text") is not None and last["span"] == n:
                    last["text"] += word  # keep one element per span and line
                    last["w"] = _measure(st, {**probe, "text": last["text"]})._width(last["text"]) / 4.0
                    cursor = last["x"] + last["w"]
                else:
                    lines[-1].append({"text": word, "x": cursor, "w": width, "look": look, "span": n})
                    cursor += width
    widths = [max((p["x"] + p["w"] for p in line), default=0.0) for line in lines]
    block = float(max_width) if max_width else max(widths)
    align = str(args.get("align") or "left")
    if align not in ("left", "center", "right"):
        raise ValueError("align must be left, center or right")
    out, y, group = [], float(args["y"]), args.get("group") or base
    for i, line in enumerate(lines):
        tall = max([float(p["look"]["size"]) for p in line] or [size])
        baseline = y + tall * 0.95
        shift = {"left": 0.0, "center": (block - widths[i]) / 2, "right": block - widths[i]}[align]
        for part in line:
            x = float(args["x"]) + shift + part["x"]
            common = {"id": f"{base}_{len(out) + 1}", "group": group, "layer": args.get("layer")}
            if "icon" in part:
                side = part["w"]
                _, el = build_icon_element(part["icon"], x + side * 0.08, baseline - side * 0.8, size=side * 0.84,
                                           color=part["look"]["color"], **{k: v for k, v in common.items() if v})
                out.append({"type": "path", **el})
            elif part["text"].strip():
                text = part["text"].rstrip()
                lead = len(text) - len(text.lstrip())
                if lead:
                    x += _measure(st, {**{k: v for k, v in part["look"].items() if k != "color"}, "text": " "})._width(" " * lead) / 4.0
                out.append({"type": "text", **common, "text": text.lstrip(), "x": round(x, 2), "y": round(baseline, 2),
                            "anchor": "baseline-left", **part["look"]})
        y += tall * float(args.get("line_height") or 1.3)
    return out


def _nice_step(span: float, count: int) -> float:
    raw = max(span, 1e-9) / max(1, count)
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw - 1e-12)


def _short(v: float) -> str:
    for limit, unit in ((1e9, "B"), (1e6, "M"), (1e4, "K")):
        if abs(v) >= limit:
            return f"{v / (1e3 if unit == 'K' else limit):.3g}{unit}"
    return f"{v:.6g}"


def chart(st, args: dict, base: str, style_preset: str) -> list[dict]:
    kind = str(args.get("kind") or "line")
    if kind not in ("line", "area", "bar", "donut", "spark"):
        raise ValueError("chart kind must be line, area, bar, donut or spark")
    raw = args.get("data")
    if not isinstance(raw, list) or not raw:
        raise ValueError("data must be a list of numbers, or a list of series [{\"name\": \"2026\", \"values\": [..]}]")
    series = raw if isinstance(raw[0], dict) else [{"values": raw}]
    for item in series:
        if not isinstance(item.get("values"), list) or not item["values"]:
            raise ValueError("every series needs values: [numbers]")
        item["values"] = [float(v) for v in item["values"]]
    tc = st.theme.get("colors") or {}
    x, y = float(args["x"]), float(args["y"])
    w, h = float(args.get("width") or 360), float(args.get("height") or 200)
    palette = [c for c in SERIES if c[1:] in tc] or ["#38bdf8", "#818cf8", "#22c55e", "#f43f5e", "#94a3b8"]
    colors = [s.get("color") or palette[i % len(palette)] for i, s in enumerate(series)]
    text, muted = _tok(tc, "text", "#f8fafc"), _tok(tc, "muted", "#94a3b8")
    font = _theme_font(st.theme if _skin(st.theme, "body") else None, "body", style_preset)
    common = {"group": args.get("group") or base, "layer": args.get("layer")}
    labels = [str(v) for v in (args.get("labels") or [])]
    out: list[dict] = []

    def add(etype: str, name: str, **props: Any) -> None:
        out.append({"type": etype, "id": f"{base}_{name}", **common, **props})

    if kind == "donut":
        values = [max(0.0, v) for v in series[0]["values"]]
        total = sum(values) or 1.0
        keys = [f"{label}  {v / total * 100:.0f}%" for label, v in zip(labels, values)]
        side = max((_measure(st, {"text": k, "size": 13, "font": font}).lines[0][1] / 4.0 for k in keys), default=-38.0) + 38
        rad = min(h, w - side) / 2
        below = rad < min(h, w) * 0.3  # too narrow for a legend beside the ring
        rad = min(h, w) / 2 if below else rad
        cx, cy, thick, at = x + rad, y + rad, rad * 0.34, -90.0
        for i, v in enumerate(values):
            sweep = v / total * 360
            gap = min(1.6, sweep / 4) if len(values) > 1 else 0
            if sweep > 0:
                add("arc", f"slice{i}", cx=cx, cy=cy, radius=rad - thick / 2, start_angle=at + gap, end_angle=at + sweep - gap,
                    thickness=thick, cap="butt", style={"fill": palette[i % len(palette)] if i < len(palette) else _with_alpha(palette[i % len(palette)], 0.5)})
            at += sweep
        if args.get("title"):
            add("text", "title", text=str(args["title"]), x=cx, y=cy, anchor="center", size=max(13, min(24, rad * 0.2)), weight=700, font=font,
                color=text, fit_width=(rad - thick) * 1.6)
        lx = x if below else x + rad * 2 + 19
        for i, key in enumerate(keys):
            ly = y + rad * 2 + 24 + i * 24 if below else y + rad - (len(keys) - 1) * 12 + i * 24
            add("ellipse", f"key{i}", cx=lx + 5, cy=ly, rx=5, ry=5, style={"fill": palette[i % len(palette)]})
            add("text", f"label{i}", text=key, x=lx + 19, y=ly, anchor="middle-left", size=13,
                font=font, color=text)
        return out

    if args.get("title"):
        add("text", "title", text=str(args["title"]), x=x, y=y, anchor="top-left", size=16, weight=700, font=font, color=text, fit_width=w)
        y, h = y + 30, h - 30
    every = [v for s in series for v in s["values"]]
    lo, hi = min(every), max(every)
    if kind == "spark":
        px, py, pw, ph = x, y + 3, w, h - 6
    else:
        lo = min(0.0, lo) if kind != "line" or lo > 0 and lo < (hi - lo) else lo
        step = _nice_step(hi - lo or abs(hi) or 1.0, 4)
        lo, hi = math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step
        hi = hi if hi > lo else lo + step
        ticks = [lo + step * i for i in range(int(round((hi - lo) / step)) + 1)]
        names = [_short(t) for t in ticks]
        left = max(len(n) for n in names) * 7.2 + 10
        legend = 24 if len(series) > 1 and any(s.get("name") for s in series) else 0
        px, py, pw, ph = x + left, y + 8 + legend, w - left - 4, h - 8 - legend - (24 if labels else 6)
        for i, (t, n) in enumerate(zip(ticks, names)):
            ty = round(py + ph - (t - lo) / (hi - lo) * ph, 1)
            add("line", f"grid{i}", points=[[px, ty], [px + pw, ty]], width=1, color=_with_alpha(text, 0.22 if abs(t) < 1e-9 else 0.10))
            add("text", f"tick{i}", text=n, x=px - 8, y=ty, anchor="middle-right", size=12, font=font, color=muted, features=["tnum"])
        lx = px
        for i, s in enumerate(series if legend else []):
            name = str(s.get("name") or f"{i + 1}")
            add("ellipse", f"key{i}", cx=lx + 5, cy=y + 8, rx=5, ry=5, style={"fill": colors[i]})
            add("text", f"name{i}", text=name, x=lx + 16, y=y + 8, anchor="middle-left", size=12, font=font, color=text)
            lx += 16 + _measure(st, {"text": name, "size": 12, "font": font}).lines[0][1] / 4.0 + 18
    span = (hi - lo) or 1.0
    count = max(len(s["values"]) for s in series)
    band = pw / max(1, count)

    def at_y(v: float) -> float:
        return round(py + ph - (v - lo) / span * ph, 2)

    def at_x(i: int) -> float:
        return round(px + band * (i + 0.5), 2) if kind == "bar" else round(px + pw * i / max(1, count - 1), 2)

    for si, s in enumerate(series):
        vals, col = s["values"], colors[si]
        if kind == "bar":
            bw = min(48.0, band * 0.68 / len(series))
            for i, v in enumerate(vals):
                bx = at_x(i) - bw * len(series) / 2 + bw * si
                top, zero = at_y(max(v, 0.0)), at_y(min(max(0.0, lo), hi) if v >= 0 else v)
                add("rect", f"bar{si}_{i}", x=round(bx + 1, 2), y=min(top, zero), width=round(bw - 2, 2), height=max(1.0, abs(zero - top)),
                    radius=[min(5, bw / 4)] * 2 + [0, 0] if v >= 0 else [0, 0] + [min(5, bw / 4)] * 2, style={"fill": col})
            continue
        pts = [[at_x(i), at_y(v)] for i, v in enumerate(vals)]
        if len(pts) == 1:
            pts.append([px + pw, pts[0][1]])
        if kind in ("area", "spark"):
            floor = py + ph + (3 if kind == "spark" else 0)
            d = f"M{pts[0][0]} {floor} L" + " L".join(f"{a} {b}" for a, b in pts) + f" L{pts[-1][0]} {floor} Z"
            add("path", f"area{si}", d=d, closed=True, style={"fill": {"type": "linear", "angle": 90,
                                                                        "stops": [[0, _with_alpha(col, 0.38)], [1, _with_alpha(col, 0.02)]]}})
        add("line", f"line{si}", points=pts, width=2.5, cap="round", join="round", color=col)
        add("ellipse", f"last{si}", cx=pts[-1][0], cy=pts[-1][1], rx=4, ry=4,
            style={"fill": col, "stroke": {"color": _tok(tc, "bg", "#0b0f17"), "width": 2, "align": "outside"}})
    if kind != "spark" and labels:
        skip = max(1, math.ceil(max(len(v) for v in labels) * 7.5 / max(1.0, band)))
        for i, label in enumerate(labels[:count]):
            if i % skip == 0:
                add("text", f"x{i}", text=label, x=at_x(i), y=py + ph + 16, anchor="center", size=12, font=font, color=muted)
    return out


def table(st, args: dict, base: str, style_preset: str) -> list[dict]:
    columns = args.get("columns")
    rows = args.get("rows")
    if not isinstance(columns, list) or not columns or not isinstance(rows, list):
        raise ValueError('table needs columns: ["Name", {"title": "Score", "width": 80, "align": "right"}] and rows: [[...], ...]')
    cols = [c if isinstance(c, dict) else {"title": str(c)} for c in columns]
    tc = st.theme.get("colors") or {}
    x, y, w = float(args["x"]), float(args["y"]), float(args.get("width") or 480)
    rh, head = float(args.get("row_height") or 40), float(args.get("header_height") or 36)
    text, muted = _tok(tc, "text", "#f8fafc"), _tok(tc, "muted", "#94a3b8")
    font = _theme_font(st.theme if _skin(st.theme, "body") else None, "body", style_preset)
    common = {"group": args.get("group") or base, "layer": args.get("layer")}
    room = w - sum(float(c["width"]) for c in cols if c.get("width"))
    free = [i for i, c in enumerate(cols) if not c.get("width")]
    share = max(40.0, room / len(free)) if free else 0.0

    def need(i: int) -> float:
        texts = [str(cols[i].get("title") or "")]
        for row in rows:
            cells = [row.get(cols[i].get("key") or cols[i].get("title"), "")] if isinstance(row, dict) else list(row)[i:i + 1]
            texts += [str(v.get("text", "") if isinstance(v, dict) else v) for v in cells]
        return max(_measure(st, {"text": t or " ", "size": 14, "weight": 600 if i == 0 else 400, "font": font}).lines[0][1] / 4.0
                   for t in texts) + pad * 2

    pad = 14.0 if share >= 90 else 8.0
    widths = {i: share for i in free}
    wants = {i: need(i) for i in free}
    if free and max(wants.values()) > share:  # equal columns would squeeze a long one: give each what its texts need
        total = sum(wants.values())
        spare = max(0.0, room - total) / len(free)
        widths = {i: want * min(1.0, room / total) + spare for i, want in wants.items()}
    edges = [x]
    for i, c in enumerate(cols):
        edges.append(edges[-1] + float(c.get("width") or widths[i]))
    h = head + rh * len(rows)
    out = [{"type": "rect", "id": f"{base}_bg", **common, "x": x, "y": y, "width": w, "height": h,
            "radius": (st.theme.get("numbers") or {}).get("radius-md", 10),
            "style": _skin(st.theme, "table", "panel") or {"fill": "#0f172a", "stroke": {"color": "#ffffff@0.14", "width": 1}}}]

    def values(row: Any) -> list:
        return [row.get(c.get("key") or c.get("title"), "") for c in cols] if isinstance(row, dict) else list(row)

    def numeral(v: Any) -> bool:
        v = v.get("text") if isinstance(v, dict) else v
        return isinstance(v, (int, float)) and not isinstance(v, bool) or bool(_NUMBER.fullmatch(str(v)))

    filled = [[v for r in rows if i < len(values(r)) and (v := values(r)[i]) not in ("", None, "-", "–")] for i in range(len(cols))]
    numeric = [bool(vs) and all(map(numeral, vs)) for vs in filled]

    def cell(name: str, value: Any, i: int, cy: float, header: bool) -> None:
        c = cols[i]
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        own = value if isinstance(value, dict) else {}
        value = own.get("text", "") if own else value
        align = c.get("align") or ("right" if numeric[i] else "left")
        tx = {"left": edges[i] + pad, "right": edges[i + 1] - pad, "center": (edges[i] + edges[i + 1]) / 2}[align]
        out.append({"type": "text", "id": name, **common, "text": _short(value) if number and abs(value) >= 1e6 else str(value),
                    "x": round(tx, 2), "y": round(cy, 2), "anchor": {"left": "middle-left", "right": "middle-right", "center": "center"}[align],
                    "size": 12 if header else 14, "weight": own.get("weight") or (600 if header or i == 0 else 400), "font": font,
                    "color": own.get("color") or (muted if header else text),
                    "fit_width": edges[i + 1] - edges[i] - pad * 2, "min_size": 8, "fit_group": f"{base}_{'head' if header else 'cells'}", **({"features": ["tnum"]} if numeric[i] and not header else {})})

    for i, c in enumerate(cols):
        cell(f"{base}_h{i}", c.get("title") or "", i, y + head / 2, True)
    for r, row in enumerate(rows):
        top = y + head + rh * r
        out.append({"type": "line", "id": f"{base}_rule{r}", **common, "points": [[x + 1, top], [x + w - 1, top]], "width": 1,
                    "color": _with_alpha(text, 0.10), "_decor": True})
        cells = values(row)
        if r == args.get("selected"):
            out.append({"type": "rect", "id": f"{base}_sel", **common, "x": x + 1, "y": top, "width": w - 2, "height": rh, "_decor": True,
                        "style": {"fill": _with_alpha(_tok(tc, "primary", "#38bdf8"), 0.16)}})
        for i, value in enumerate(cells[:len(cols)]):
            cell(f"{base}_r{r}c{i}", value, i, top + rh / 2, False)
    return out


BUILDERS = {"add_rich_text": ("rich", lambda st, a, b, sp: rich_text(st, a, b)), "add_chart": ("chart", chart), "add_table": ("table", table)}


def base_id(args: dict, name: str) -> str | None:
    return slugify(args["id"], name) if args.get("id") else None
