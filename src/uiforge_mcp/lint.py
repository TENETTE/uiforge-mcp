"""Design lint for review_canvas: the small inconsistencies that make a kit look unpolished.

Near-miss alignment (edges 0.5-2 units apart), too many corner radii / stroke widths / text sizes, and hard-coded
colours where the theme has tokens. All findings are "info": they are judgement calls, not errors.
"""

from __future__ import annotations

from typing import Any

from .colors import parse_color
from .render import _stroke_specs, resolve_style


def _colors_in(value: Any, out: list[str]) -> None:
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key in ("fill", "color", "stroke", "stops", "colors", "from", "to"):
            if key in value:
                _colors_in(value[key], out)
    elif isinstance(value, list):
        for item in value:
            _colors_in(item, out)


def _is_utility_shade(col: str) -> bool:
    """True for translucent pure black/white shading overlays (not brand colors)."""
    c_low = col.strip().lower()
    if "@" in c_low and c_low.split("@", 1)[0].strip() in ("#000", "#000000", "#fff", "#ffffff", "black", "white"):
        return True
    if c_low.startswith(("#", "rgb", "hsl")):
        try:
            r, g, b, a = parse_color(c_low, {})
            if a < 255 and ((r == 0 and g == 0 and b == 0) or (r == 255 and g == 255 and b == 255)):
                return True
        except ValueError:
            pass
    return False


def _norm_radius(rad: Any) -> float | tuple[float, ...] | None:
    if rad is None or rad is False:
        return None
    if isinstance(rad, (list, tuple)):
        vals = tuple(round(float(v), 2) for v in rad)
        if not vals or all(v <= 0 for v in vals):
            return None
        return vals[0] if len(set(vals)) == 1 else vals
    v = round(float(rad), 2)
    return v if v > 0 else None


def design_lint(r, canvas: dict, theme: dict) -> list[tuple[str, str, list[str] | None]]:
    found: list[tuple[str, str, list[str] | None]] = []
    W, H = float(canvas["width"]), float(canvas["height"])
    elements = [e for e in canvas["elements"] if e.get("visible", True) and not e.get("_decor")]

    # Compare matching edge kinds (start/end/center) separately so thin 1-3px bars
    # or 1px hairline gaps between adjacent elements do not trigger false positives.
    buckets: dict[tuple[str, str], list[tuple[float, str]]] = {
        ("x", "start"): [], ("x", "end"): [], ("x", "center"): [],
        ("y", "start"): [], ("y", "end"): [], ("y", "center"): [],
    }
    for el in elements:
        try:
            x0, y0, x1, y1 = r.element_box(el)
        except ValueError:
            continue
        if x1 - x0 >= W * 0.9 and y1 - y0 >= H * 0.9:
            continue
        eid = el["id"]
        buckets[("x", "start")].append((x0, eid))
        buckets[("x", "end")].append((x1, eid))
        buckets[("x", "center")].append(((x0 + x1) / 2, eid))
        buckets[("y", "start")].append((y0, eid))
        buckets[("y", "end")].append((y1, eid))
        buckets[("y", "center")].append(((y0 + y1) / 2, eid))

    misses: list[tuple[float, str, str, float, float, str]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    for (axis, _kind), items in buckets.items():
        items.sort()
        for (a, ida), (b, idb) in zip(items, items[1:]):
            if ida != idb and 0.5 <= b - a <= 2.0:
                pkey = (axis, min(ida, idb), max(ida, idb))
                if pkey not in seen_pairs:
                    seen_pairs.add(pkey)
                    misses.append((b - a, axis, ida, a, b, idb))
    if misses:
        misses.sort()
        text = "; ".join(f"{ida} {axis}={a:g} vs {idb} {axis}={b:g}" for _, axis, ida, a, b, idb in misses[:6])
        ids = sorted({m[2] for m in misses[:6]} | {m[5] for m in misses[:6]})
        found.append(("alignment", f"edges or centres that almost line up (0.5-2 units apart): {text}. "
                                   "Snap them with align_elements or exact coordinates.", ids))

    radii, widths, sizes = set(), set(), set()
    raw, tokenised = [], 0
    for el in elements:
        el_num = r._nums(el) if hasattr(r, "_nums") else el
        st_resolved = resolve_style(el.get("style"), theme)
        st = r._nums(st_resolved) if hasattr(r, "_nums") else st_resolved
        if el["type"] == "rect" and el_num.get("radius"):
            try:
                nr = _norm_radius(el_num["radius"])
                if nr is not None:
                    radii.add(nr)
            except (TypeError, ValueError):
                pass
        try:
            for sp in _stroke_specs(st, {}):
                widths.add(round(sp["width"], 2))
        except (TypeError, ValueError):
            pass
        if el["type"] == "text":
            try:
                sizes.add(float(el_num.get("size") or st.get("size") or 24))
            except (TypeError, ValueError):
                pass
        raw_style = el.get("style")
        if isinstance(raw_style, str) and raw_style.strip():
            tokenised += 1
        elif isinstance(raw_style, dict) and raw_style.get("use"):
            tokenised += 1
        found_colors: list[str] = []
        _colors_in(raw_style if isinstance(raw_style, dict) else None, found_colors)
        for col in found_colors:
            c_low = col.strip().lower()
            if c_low.startswith("$"):
                tokenised += 1
            elif c_low in ("none", "transparent", ""):
                continue
            elif _is_utility_shade(col):
                continue
            else:
                raw.append(el["id"])
    if len(radii) > 4:
        found.append(("consistency", f"{len(radii)} different corner radii ({', '.join(str(v) for v in sorted(radii, key=str)[:8])}) - "
                                     "a kit usually uses 2-3 (small / medium / large)", None))
    if len(widths) > 4:
        found.append(("consistency", f"{len(widths)} different stroke widths ({', '.join(f'{v:g}' for v in sorted(widths))}) - "
                                     "pick 2-3 and reuse them", None))
    if len(sizes) > 6:
        found.append(("consistency", f"{len(sizes)} different text sizes ({', '.join(f'{v:g}' for v in sorted(sizes))}) - "
                                     "a type scale of 4-6 sizes reads cleaner", None))
    if len(theme.get("colors", {})) >= 3 and raw and len(raw) > tokenised:
        found.append(("tokens", f"{len(raw)} colours are hard-coded although the theme has tokens - use $tokens so "
                                "theme modes and restyle reach them", sorted(set(raw))[:20]))
    return found
