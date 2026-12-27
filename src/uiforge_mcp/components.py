"""High-level composite game & app UI builders (add_button, add_progress_bar) and container-relative
layout helpers (`in: "<frame>.inner_box"` and `add_stack`) for zero-math atomic screen assembly.
"""

from __future__ import annotations

import copy
import json
import math
import re
from functools import lru_cache
from typing import Any

from .colors import parse_color
from .icons import build_icon_element
from .store import slugify


def _rel_lum(bg_color: str, theme_colors: dict | None = None) -> float:
    r, g, b, _ = parse_color(bg_color, theme_colors or {})

    def _lin(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _with_alpha(color_ref: str, alpha: float) -> str:
    """Safely apply '@alpha' to a color string without creating invalid double-'@' tokens."""
    s = str(color_ref or "#ffffff").strip()
    a = max(0.0, min(1.0, float(alpha)))
    if "@" in s:
        base, _, prev = s.rpartition("@")
        try:
            a = max(0.0, min(1.0, float(prev) * a))
            s = base.strip()
        except ValueError:
            pass
    return f"{s}@{round(a, 3):g}"


def _wcag_ratio(c1: str, c2: str, theme_colors: dict | None = None) -> float:
    l1, l2 = _rel_lum(c1, theme_colors), _rel_lum(c2, theme_colors)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _contrast_ink(bg_color: str, theme_colors: dict | None = None) -> str:
    """Choose crisp high-contrast ink (#060b14 or #f8fafc) maximizing WCAG contrast ratio."""
    try:
        r_dark = _wcag_ratio("#060b14", bg_color, theme_colors)
        r_light = _wcag_ratio("#f8fafc", bg_color, theme_colors)
        return "#060b14" if r_dark >= r_light else "#f8fafc"
    except Exception:
        return "#f8fafc"


def _theme_font(theme: dict | None, role: str, style_preset: str, explicit: str | None = None) -> str:
    """Resolve explicit font -> active theme style font -> style_preset default."""
    if explicit:
        return str(explicit)
    if isinstance(theme, dict):
        styles = theme.get("styles") or {}
        st_role = styles.get(role) or styles.get("title" if role == "heading" else "body") or {}
        if isinstance(st_role, dict) and st_role.get("font"):
            return str(st_role["font"])
    sp = str(style_preset or "scifi").lower()
    if role in ("title", "heading", "button"):
        return (
            "Rajdhani" if sp == "scifi" else
            "Cinzel" if sp == "dark_fantasy" else
            "Barlow Condensed" if sp == "realistic" else
            "Fredoka" if sp in ("kids", "cartoon") else
            "Inter"
        )
    return "JetBrains Mono" if role == "mono" else "Inter"


def _mix_hex(c1: str, c2: str, t: float, theme_colors: dict | None = None) -> str:
    try:
        r1, g1, b1, _ = parse_color(c1, theme_colors or {})
        r2, g2, b2, _ = parse_color(c2, theme_colors or {})
        r = int(round(r1 + (r2 - r1) * t))
        g = int(round(g1 + (g2 - g1) * t))
        b = int(round(b1 + (b2 - b1) * t))
        return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"
    except Exception:
        return c1


_TURKISH = re.compile("[ğĞşŞıİ]")


def _upper_keep_placeholders(text: str, theme: dict | None = None) -> str:
    """Uppercase static label copy (i -> İ in Turkish) while preserving {placeholder} variable names verbatim."""
    from .render import _tr_upper
    lang = str((theme or {}).get("language") or ("tr" if _TURKISH.search(str(text)) else ""))
    up = _tr_upper if lang.lower().startswith(("tr", "az")) else str.upper
    return re.sub(r"(\{[^{}]+\})|([^{}]+)", lambda m: m.group(1) if m.group(1) else up(m.group(2)), str(text))


def _skin(theme: dict | None, *roles: str) -> dict | None:
    """The first of the named styles the active theme defines, e.g. {"use": "panel"}; None without one."""
    styles = (theme or {}).get("styles") or {}
    return next(({"use": r} for r in roles if isinstance(styles.get(r), dict)), None)


def _tinted(theme: dict, role: str, color: str) -> dict:
    """The theme style ``role`` with its main colour replaced (danger buttons, custom accents)."""
    deeper = _mix_hex(color, "#000000", 0.3, theme.get("colors"))
    out = json.loads(json.dumps(theme["styles"][role]).replace("$primary", color).replace("$accent", deeper))
    material = out.get("material")
    if material:
        out["material"] = {**(material if isinstance(material, dict) else {"name": material}), "color": color}
        out["pbr"] = {**(out.get("pbr") or {}), "roughness": 0.6}  # a strong tint needs calm highlights behind text
    return out


@lru_cache(maxsize=256)
def _tones_cached(key: str, width: int, height: int) -> tuple[str, ...]:
    import numpy as np

    from .render import Renderer
    style, theme = json.loads(key)
    theme = {"styles": {}, "colors": {}, **theme}
    style = {k: v for k, v in style.items() if k not in ("shadow", "glow")}
    probe = {"id": "_", "width": width, "height": height, "background": theme["colors"].get("bg") or "#0b0f17",
             "profile": theme.get("profile"), "elements": [
                 {"id": "r", "type": "rect", "x": 0, "y": 0, "width": width, "height": height, "style": style}]}
    img = Renderer(probe, theme, None).render(include_background=True).convert("RGB")
    img = img.crop((width // 12, height // 5, width - width // 12, height - height // 5))
    px = np.asarray(img, dtype=np.float32).reshape(-1, 3)
    order = np.argsort(px @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32))
    cut = max(1, len(px) // 5)
    parts = (px[order[:cut]], px[order[-cut:]], px)
    return tuple("#%02x%02x%02x" % tuple(int(v) for v in part.mean(0)) for part in parts)


def _tones(theme: dict, style: dict, width: float = 96, height: float = 40) -> tuple[str, ...]:
    """Darkest, brightest and average colour of a painted surface, whatever its fill or material is."""
    if "use" in style:
        style = {**copy.deepcopy(theme["styles"][style["use"]]), **{k: v for k, v in style.items() if k != "use"}}
    parts = {k: theme[k] for k in ("styles", "colors", "materials", "numbers", "environment", "profile") if theme.get(k)}
    return _tones_cached(json.dumps([style, parts], sort_keys=True, default=str), max(8, round(width)), max(8, round(height)))


def _ink_on(tones: tuple[str, ...], preferred: str, tc: dict, min_ratio: float = 5.2) -> str:
    """``preferred`` when it is readable on every tone, else the plain ink with the best worst case."""
    def worst(ink: str) -> float:
        return min(_wcag_ratio(ink, tone, tc) for tone in tones)

    if worst(preferred) >= min_ratio:
        return preferred
    return max(("#f8fafc", "#060b14"), key=worst)


def _corner_of(theme: dict | None, sp: str) -> str:
    own = (((theme or {}).get("profile") or {}).get("definition") or {}).get("corner")
    return own or ("cut" if sp in ("scifi", "realistic") else "round")


def _radius_of(theme: dict | None, height: float, fallback: float) -> float:
    """Theme radius-md, never rounder than a pill."""
    value = ((theme or {}).get("numbers") or {}).get("radius-md")
    return fallback if value is None else round(min(float(value), height / 2))


def _panel(theme: dict, roles: tuple[str, ...], edge: str | None = None) -> dict:
    """Surface of a small part (slot, card, secondary button) in the theme's panel style, scaled down."""
    out = _skin(theme, *roles)
    base = theme["styles"][out["use"]]
    if edge:
        stroke = base.get("stroke")
        stroke = stroke if isinstance(stroke, dict) else {"width": 1.5, "align": "inside"}
        out["stroke"] = {**stroke, "color": edge, "width": max(1.5, float(stroke.get("width") or 1.5))}
    shadow = base.get("shadow")
    if isinstance(shadow, dict) and float(shadow.get("blur") or 0) > 12:
        out["shadow"] = {**shadow, "blur": 10, "dy": 3}
    return out


def _chip(theme: dict | None, tc: dict, edge: str) -> tuple[dict, str]:
    """Style and ink of a small badge or keycap."""
    if _skin(theme, "panel") and "bg" in tc:
        return ({"fill": "$bg", "stroke": {"color": edge, "width": 1, "align": "inside"}},
                _safe_fg(_tok(tc, "text", "#f8fafc"), "$bg", tc))
    return {"fill": "#090d16@0.92", "stroke": {"color": edge, "width": 1, "align": "inside"}}, "#f8fafc"


def _number_font(theme: dict | None, sp: str) -> str:
    """Technical styles read numbers in a mono face, the others keep their own voice."""
    return "JetBrains Mono" if sp in ("scifi", "realistic", "web_saas") or not _skin(theme, "body") else (
        _theme_font(theme, "body", sp))


def _tok(tc: dict, key: str, fallback: str) -> str:
    """Prefer a live $token reference when defined in the active theme so restyle/modes reach widgets."""
    return f"${key}" if (tc and key in tc) else fallback


def _safe_fg(preferred: str, bg_ref: str, tc: dict | None = None, min_ratio: float = 5.0) -> str:
    """Ensure foreground text color meets WCAG AA contrast (>= min_ratio) on bg_ref while keeping $tokens."""
    tc_map = tc or {}
    try:
        if _wcag_ratio(preferred, bg_ref, tc_map) >= min_ratio:
            return preferred
        target = "#f8fafc" if _wcag_ratio("#f8fafc", bg_ref, tc_map) >= _wcag_ratio("#060b14", bg_ref, tc_map) else "#060b14"
        for step in (0.25, 0.45, 0.65, 0.85, 1.0):
            cand = _mix_hex(preferred, target, step, tc_map)
            if _wcag_ratio(cand, bg_ref, tc_map) >= min_ratio:
                return cand
        return target
    except Exception:
        return preferred


def _validate_ident(name: str, param: str) -> str:
    s = str(name).strip()
    if not s.isidentifier() or s.startswith("_"):
        raise ValueError(f"{param} '{name}' must be a plain identifier (letters, digits, _)")
    return s


def button_operations(
    x: float,
    y: float,
    width: float,
    height: float,
    label: str,
    *,
    icon: str | None = None,
    keycap: str | None = None,
    variant: str = "primary",
    corner: str | None = None,
    radius: float | None = None,
    accent: str | None = None,
    font: str | None = None,
    size: float | None = None,
    states: str | bool = "auto",
    style_preset: str = "scifi",
    quality: str = "advanced",
    theme_colors: dict | None = None,
    theme: dict | None = None,
    id: str | None = None,
    group: str | None = None,
    layer: str | None = None,
) -> dict[str, Any]:
    """Generate editable vector specs + automatic hover/pressed/focused/disabled states for one button."""
    ix, iy = round(float(x)), round(float(y))
    iw, ih = max(48, round(float(width))), max(28, round(float(height)))
    var = str(variant or "primary").lower().strip()
    sp = str(style_preset or "scifi").lower()
    base = slugify(id, "btn") if id else "btn"
    grp = group or base
    tc = theme_colors or {}

    if corner is None:
        eff_corner = _corner_of(theme, sp)
    else:
        eff_corner = str(corner).lower()
    if radius is None:
        eff_rad = min(14, max(6, round(ih * 0.24))) if eff_corner == "cut" else (
            min(16, round(ih * 0.35)) if sp in ("kids", "cartoon") else min(12, max(6, round(ih * 0.22)))
        )
    else:
        eff_rad = round(float(radius))
    if radius is None:
        eff_rad = _radius_of(theme, ih, eff_rad)

    acc_ref = accent or (
        _tok(tc, "danger", "#be123c") if var == "danger" else
        "#f59e0b" if var == "gold" else
        _tok(tc, "primary", "#22d3ee" if sp == "scifi" else "#3b82f6")
    )
    acc = acc_ref
    if var in ("primary", "danger", "gold"):
        # Pick ink maximizing WCAG contrast and guarantee EVERY gradient stop behind the label stays >= 5.2:1
        text_col = _contrast_ink(acc, tc)
        if text_col == "#f8fafc":
            hi_mix, lo_mix = 0.08, 0.34
            acc_hi = _mix_hex(acc, "#ffffff", hi_mix, tc)
            if _wcag_ratio("#f8fafc", acc_hi, tc) < 5.2:
                for step in (0.14, 0.26, 0.38, 0.50, 0.62, 0.74):
                    cand = _mix_hex(acc, "#060b14", step, tc)
                    cand_hi = _mix_hex(cand, "#ffffff", hi_mix, tc)
                    if _wcag_ratio("#f8fafc", cand_hi, tc) >= 5.2:
                        acc = cand
                        acc_hi = cand_hi
                        break
            acc_lo = _mix_hex(acc, "#060b14", lo_mix, tc)
            if "text" in tc and _wcag_ratio("$text", acc_hi, tc) >= 5.2:
                text_col = "$text"
        else:
            hi_mix, lo_mix = 0.22, 0.14
            acc_lo = _mix_hex(acc, "#060b14", lo_mix, tc)
            if _wcag_ratio("#060b14", acc_lo, tc) < 5.2:
                for step in (0.14, 0.26, 0.38, 0.50, 0.62):
                    cand = _mix_hex(acc, "#ffffff", step, tc)
                    cand_lo = _mix_hex(cand, "#060b14", lo_mix, tc)
                    if _wcag_ratio("#060b14", cand_lo, tc) >= 5.2:
                        acc = cand
                        acc_lo = cand_lo
                        break
            acc_hi = _mix_hex(acc, "#ffffff", hi_mix, tc)
        body_fill: Any = {"type": "linear", "angle": 90, "stops": [[0, acc_hi], [0.55, acc], [1, acc_lo]]}
        stroke_col = _with_alpha(acc_hi, 0.85)
        hover_fill: Any = {"type": "linear", "angle": 90, "stops": [[0, _mix_hex(acc, "#ffffff", 0.22, tc)], [1, acc]]}
        press_fill: Any = {"type": "linear", "angle": 90, "stops": [[0, acc_lo], [1, _mix_hex(acc, "#020617", 0.55, tc)]]}
        glow_col = _with_alpha(acc_ref, 0.55)
    else:
        if var == "ghost":
            bg_theme = tc.get("bg") or tc.get("surface") or "#060b14"
            try:
                is_light_bg = _rel_lum(bg_theme, tc) > 0.45
            except Exception:
                is_light_bg = False
            if is_light_bg:
                body_fill = "#0f172a@0.08"
                stroke_col = _with_alpha(acc_ref, 0.65)
                eff_bg = _mix_hex(bg_theme, "#0f172a", 0.08, tc)
                text_col = _safe_fg(_tok(tc, "text", "#0f172a"), eff_bg, tc, 5.2)
                hover_fill = _with_alpha(acc_ref, 0.14)
                press_fill = _with_alpha(acc_ref, 0.24)
            else:
                body_fill = "#0f172a@0.35"
                stroke_col = _with_alpha(acc_ref, 0.55)
                text_col = _safe_fg(_tok(tc, "text", "#f8fafc"), "#0f172a", tc, 5.2)
                hover_fill = _with_alpha(acc_ref, 0.18)
                press_fill = _with_alpha(acc_ref, 0.28)
            glow_col = _with_alpha(acc_ref, 0.45)
        else:  # secondary
            body_fill = {"type": "linear", "angle": 180, "stops": [[0, "#17253d@0.95"], [1, "#0b1322@0.98"]]}
            stroke_col = _with_alpha(acc_ref, 0.62)
            text_col = _safe_fg(_tok(tc, "text", "#f8fafc"), "#17253d", tc, 5.2)
            hover_fill = {"type": "linear", "angle": 180, "stops": [[0, "#1e3252@0.98"], [1, "#101b30@0.98"]]}
            press_fill = {"type": "linear", "angle": 180, "stops": [[0, "#0b1322"], [1, "#060b14"]]}
            glow_col = _with_alpha(acc_ref, 0.55)

    body_style: dict[str, Any] = {
        "fill": body_fill,
        "stroke": {"color": stroke_col, "width": 1.5, "align": "inside"},
        "shadow": {"color": "#000000@0.48", "blur": 14, "dy": 5},
    }
    if quality in ("advanced", "aaa") and var in ("primary", "danger", "gold"):
        body_style["bevel"] = {"size": 1.5}
    if sp == "cartoon" or sp == "kids":
        body_style["stroke"] = {"color": "#020617", "width": 3, "align": "outside"}

    # A theme that says what a button or panel looks like decides; the look above is only the fallback.
    skinned = var != "ghost" and bool(_skin(theme, "button" if var != "secondary" else "panel"))
    if skinned:
        if var == "secondary":
            body_style = _panel(theme, ("button_secondary", "panel"), _with_alpha(acc_ref, 0.62))
        elif var == "primary" and not accent:
            body_style = {"use": "button"}
        else:
            for shade in (0.0, 0.2, 0.35, 0.5):  # a mid tone reads with neither dark nor light ink
                body_style = _tinted(theme, "button", _mix_hex(acc_ref, "#000000", shade, tc) if shade else acc_ref)
                tones = _tones(theme, body_style, iw, ih)
                if max(min(_wcag_ratio(ink, t, tc) for t in tones) for ink in ("#f8fafc", "#060b14")) >= 5.2:
                    break
        text_col = _ink_on(_tones(theme, body_style, iw, ih), _tok(tc, "text", "#f8fafc"), tc)

    body_id = f"{base}_bg"
    lbl_id = f"{base}_label"
    specs: list[dict[str, Any]] = [{
        "type": "rect", "id": body_id, "group": grp, "layer": layer,
        "x": ix, "y": iy, "width": iw, "height": ih,
        "radius": eff_rad, "corner": eff_corner,
        "style": body_style,
    }]

    # Optional keycap badge on the right (adapts cleanly on narrow widths like 100-140px)
    narrow = iw <= 145
    kc_w = 0
    kc_pad_r = 8 if narrow else 12
    if keycap:
        kc_txt = str(keycap).upper()
        kc_h = max(20, min(26, ih - 12))
        raw_kc_w = max(22 if narrow else 30, round(len(kc_txt) * (7.5 if narrow else 9.0) + (10 if narrow else 16)))
        kc_w = min(raw_kc_w, max(20, iw // 2 - kc_pad_r))
        kc_x = ix + iw - kc_w - kc_pad_r
        kc_y = round(iy + (ih - kc_h) * 0.5)
        kc_bg = "#090d16@0.90"
        kc_bd = "#060b14@0.65" if text_col == "#060b14" else _with_alpha(acc_ref, 0.6)
        kc_ink = "#f8fafc"
        specs.append({
            "type": "rect", "id": f"{base}_keycap", "group": grp, "layer": layer, "_decor": True,
            "x": kc_x, "y": kc_y, "width": kc_w, "height": kc_h, "radius": 4,
            "style": {"fill": kc_bg, "stroke": {"color": kc_bd, "width": 1, "align": "inside"}},
        })
        specs.append({
            "type": "text", "id": f"{base}_keytxt", "group": grp, "layer": layer, "no_l10n": True,
            "text": kc_txt, "x": round(kc_x + kc_w * 0.5), "y": round(kc_y + kc_h * 0.5),
            "anchor": "center", "size": 12, "weight": 700, "font": "JetBrains Mono",
            "color": kc_ink, "fit_width": max(14, kc_w - 6),
        })

    # Icon + label placement with guaranteed non-overlapping bounds
    fsize = round(float(size)) if size is not None else max(13, min(20, round(ih * 0.34)))
    eff_font = _theme_font(theme, "button", sp, font)
    txt_str = _upper_keep_placeholders(label, theme) if sp in ("scifi", "realistic") else str(label)
    ico_sz = max(14, min(26, round(ih * 0.44)))
    if narrow and keycap and icon:
        ico_sz = min(ico_sz, max(14, round(iw * 0.14)))
    pad_l = 10 if narrow else 16
    ico_gap = 6 if narrow else 10
    content_right = (ix + iw - kc_w - kc_pad_r - (6 if narrow else 8)) if keycap else (ix + iw - pad_l)

    if icon:
        ico_x = ix + pad_l
        ico_y = round(iy + (ih - ico_sz) * 0.5)
        _, ico_el = build_icon_element(
            icon, ico_x, ico_y, size=ico_sz, color=text_col,
            stroke_width=2.0, id=f"{base}_icon", group=grp, layer=layer,
        )
        ico_el["type"] = "path"
        specs.append(ico_el)
        lbl_x = ico_x + ico_sz + ico_gap
        lbl_anchor = "middle-left"
        max_w = max(16, content_right - lbl_x)
    elif keycap:
        lbl_x = ix + pad_l
        lbl_anchor = "middle-left"
        max_w = max(16, content_right - lbl_x)
    else:
        lbl_x = round(ix + iw * 0.5)
        lbl_anchor = "center"
        max_w = max(24, iw - pad_l * 2)

    specs.append({
        "type": "text", "id": lbl_id, "group": grp, "layer": layer,
        "text": txt_str, "x": lbl_x, "y": round(iy + ih * 0.5),
        "anchor": lbl_anchor, "size": fsize, "weight": 700, "font": eff_font,
        "letter_spacing": (0.8 if narrow else 1.6) if sp in ("scifi", "realistic") else 0.4,
        "color": text_col, "fit_width": max_w,
    })

    state_rules: list[tuple[str, str, dict]] = []
    if states == "auto" or states is True:
        lit = {"adjust": {"brightness": 0.07}} if skinned else {"fill": hover_fill}
        dim = {"adjust": {"brightness": -0.08}} if skinned else {"fill": press_fill}
        state_rules = [
            ("hover", body_id, {"style": {**lit, "glow": {"color": glow_col, "blur": 14}}}),
            ("pressed", body_id, {"style": {**dim, "shadow": {"color": "#000000@0.3", "blur": 6, "dy": 2}}}),
            ("focused", body_id, {"style": {"stroke": {"color": _tok(tc, "text", "#ffffff"), "width": 2, "align": "inside"},
                                            "glow": {"color": glow_col, "blur": 10}}}),
            ("disabled", body_id, {"style": {"opacity": 0.45}}),
            ("disabled", lbl_id, {"style": {"opacity": 0.45}}),
        ]

    return {
        "specs": specs,
        "states": state_rules,
        "group": grp,
        "body_id": body_id,
        "label_id": lbl_id,
        "bbox": [ix, iy, iw, ih],
    }


def progress_bar_operations(
    x: float,
    y: float,
    width: float,
    height: float = 16,
    *,
    value: float = 75.0,
    max_value: float = 100.0,
    label: str | None = None,
    show_value: bool = True,
    value_format: str | None = None,
    color: str | None = None,
    track_color: str | None = None,
    low_color: str | None = None,
    low_threshold: float = 0.3,
    bind_value: str | None = None,
    bind_max: str | int | float | None = None,
    corner: str = "round",
    radius: float | None = None,
    font: str | None = None,
    style_preset: str = "scifi",
    id: str | None = None,
    group: str | None = None,
    layer: str | None = None,
    theme_colors: dict | None = None,
    theme: dict | None = None,
) -> dict[str, Any]:
    """Generate editable track + clipped fill + label + live readout + auto data bindings for a bar."""
    ix, iy = round(float(x)), round(float(y))
    iw, ih = max(24, round(float(width))), max(6, round(float(height)))
    hi = max(1e-6, float(max_value))
    val = float(value)

    # Validate bind_value / bind_max: numeric bind_max like "100" becomes literal max_value instead of invalid data key!
    bv_var: str | None = _validate_ident(bind_value, "bind_value") if bind_value else None
    bm_var: str | None = None
    explicit_num_max = False
    if bind_max is not None and str(bind_max).strip() != "":
        raw_bm = str(bind_max).strip()
        try:
            num_bm = float(raw_bm)
            hi = max(1e-6, num_bm)
            explicit_num_max = True
        except ValueError:
            bm_var = _validate_ident(raw_bm, "bind_max")

    frac = max(0.0, min(1.0, val / hi))
    base = slugify(id, "bar") if id else "bar"
    grp = group or base
    tc = theme_colors or (theme.get("colors", {}) if isinstance(theme, dict) else {})
    eff_font = _theme_font(theme, "title", style_preset, font)
    surf_ref = tc.get("surface") or "#0f172a"
    lbl_col = _safe_fg(_tok(tc, "muted", "#cbd5e1"), surf_ref, tc, 6.5)
    val_col = _safe_fg(_tok(tc, "text", "#f8fafc"), surf_ref, tc, 6.5)
    col = color or _tok(tc, "primary", _tok(tc, "accent", "#22d3ee"))
    low_c = low_color or _tok(tc, "danger", "#fb6b84")
    col_hi = _mix_hex(col, "#ffffff", 0.25, tc)
    eff_corner = str(corner or "round").lower()
    eff_rad = round(float(radius)) if radius is not None else (min(6, ih // 2) if eff_corner == "cut" else round(ih * 0.5))

    track_id = f"{base}_track"
    fill_id = f"{base}_fill"
    fill_w = max(0, round(iw * frac))
    fill_paint: Any = low_c if (low_threshold > 0 and frac < low_threshold) else {
        "type": "linear", "angle": 0, "stops": [[0, col], [1, col_hi]],
    }

    track_style: dict[str, Any] = {
        "fill": track_color or "#0b1322@0.92",
        "stroke": {"color": "#ffffff@0.14", "width": 1, "align": "inside"},
        "inner_shadow": {"color": "#000000@0.72", "blur": 6, "dy": 2},
    }
    if _skin(theme, "panel") and "text" in tc:
        edge = theme["styles"]["panel"].get("stroke")
        outlined = isinstance(edge, dict) and edge.get("align") == "outside"
        track_style = {"fill": track_color or "$text@0.14",
                       "stroke": dict(edge) if outlined else {"color": "$text@0.16", "width": 1, "align": "inside"}}
        if style_preset in ("dark_fantasy", "realistic", "photorealistic", "stylized"):
            track_style["inner_shadow"] = {"color": "#000000@0.6", "blur": 6, "dy": 2}
    specs: list[dict[str, Any]] = [
        {
            "type": "rect", "id": track_id, "group": grp, "layer": layer,
            "x": ix, "y": iy, "width": iw, "height": ih,
            "radius": eff_rad, "corner": eff_corner,
            "style": track_style,
        },
        {
            "type": "rect", "id": fill_id, "group": grp, "layer": layer, "clip": track_id,
            "x": ix, "y": iy, "width": fill_w, "height": ih, "_decor": True,
            "style": {"fill": fill_paint},
        },
    ]

    if label:
        lbl_fit = max(24, round(iw * 0.62)) if show_value else iw
        specs.append({
            "type": "text", "id": f"{base}_label", "group": grp, "layer": layer,
            "text": _upper_keep_placeholders(label, theme), "x": ix, "y": iy - 6, "anchor": "bottom-left",
            "size": 13, "weight": 700, "font": eff_font, "letter_spacing": 1.6, "color": lbl_col,
            "fit_width": lbl_fit,
        })
    if show_value:
        m_str = f"{int(round(hi))}" if abs(hi - round(hi)) < 1e-4 else f"{hi:.1f}"
        if value_format:
            vtxt = str(value_format)
        elif bv_var and bm_var:
            vtxt = f"{{{bv_var}}} / {{{bm_var}}}"
        elif bv_var and (explicit_num_max or abs(hi - 100.0) > 1e-4):
            vtxt = f"{{{bv_var}}} / {m_str}"
        elif bv_var:
            vtxt = f"{{{bv_var}}}%"
        else:
            v_str = f"{int(round(val))}" if abs(val - round(val)) < 1e-4 else f"{val:.1f}"
            vtxt = f"{v_str} / {m_str}"
        specs.append({
            "type": "text", "id": f"{base}_value", "group": grp, "layer": layer, "no_l10n": True,
            "text": vtxt, "x": ix + iw, "y": iy - 6, "anchor": "bottom-right",
            "size": 13, "weight": 600, "font": _number_font(theme, style_preset), "color": val_col,
        })

    data_defaults: dict[str, Any] = {}
    bindings: list[dict[str, str]] = []
    if bv_var:
        data_defaults[bv_var] = int(round(val)) if abs(val - round(val)) < 1e-4 else val
        denom = f"max(1e-9, {bm_var})" if bm_var else f"{hi:g}"
        if bm_var:
            data_defaults[bm_var] = int(round(hi)) if abs(hi - round(hi)) < 1e-4 else hi
        bindings.append({
            "target": fill_id, "property": "width",
            "expr": f"clamp({bv_var} / {denom}, 0, 1) * {iw}",
        })
        if low_threshold > 0:
            bindings.append({
                "target": fill_id, "property": "style.fill",
                "expr": f"where(({bv_var} / {denom}) < {low_threshold:g}, '{low_c}', '{col}')",
            })

    return {
        "specs": specs,
        "bindings": bindings,
        "data_defaults": data_defaults,
        "group": grp,
        "track_id": track_id,
        "fill_id": fill_id,
        "bbox": [ix, iy - (20 if (label or show_value) else 0), iw, ih + (20 if (label or show_value) else 0)],
    }


def resolve_in_box(canvas: dict, ref: str, frame_boxes: dict[str, list[float]]) -> list[float]:
    """Resolve an `in` reference like 'armory_frm.inner_box', 'armory_frm', or an element id to [x, y, w, h]."""
    raw = str(ref).strip()
    key = raw[:-10] if raw.endswith(".inner_box") else raw
    if key in frame_boxes:
        return [float(v) for v in frame_boxes[key]]
    persisted = canvas.get("_boxes") or {}
    if key in persisted:
        return [float(v) for v in persisted[key]]
    for el in canvas.get("elements", []):
        if el.get("id") == key:
            if "width" in el and "height" in el:
                return [float(el.get("x", 0)), float(el.get("y", 0)), float(el["width"]), float(el["height"])]
            if "cx" in el and "rx" in el:
                rx, ry = float(el["rx"]), float(el.get("ry", el["rx"]))
                return [float(el["cx"]) - rx, float(el["cy"]) - ry, rx * 2, ry * 2]
    known = sorted(set(frame_boxes) | set(persisted))
    hint = f" Known frame boxes: {', '.join(known)}" if known else ""
    raise ValueError(f"Unknown container reference in='{ref}'.{hint}")


def _resolve_span(val: Any, total: float, offset: float = 0.0) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().lower()
    if s in ("fill", "100%"):
        return max(8.0, total - offset)
    m = re.fullmatch(r"(?:fill|100%)\s*-\s*(\d+(?:\.\d+)?)", s)
    if m:
        return max(8.0, total - offset - float(m.group(1)))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)%", s)
    if m:
        return max(8.0, total * float(m.group(1)) / 100.0)
    return float(val)


def _resolve_coord(val: Any, total: float) -> tuple[float, str | None]:
    """Resolve a container-relative x/y value; returns (offset_px, alignment_keyword_or_None)."""
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("center", "middle"):
            return 0.0, "center"
        if s in ("right", "bottom", "end"):
            return 0.0, "end"
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)%", s)
        if m:
            return total * float(m.group(1)) / 100.0, None
    return float(val), None


def apply_in_box(op: str, op_args: dict[str, Any], box: list[float]) -> None:
    """Mutate op_args in-place to translate container-relative coordinates & fill/% sizes into canvas pixels."""
    bx, by, bw, bh = box
    rel_x = 0.0
    rel_y = 0.0
    align_x: str | None = None
    align_y: str | None = None

    if "x" in op_args:
        rel_x, align_x = _resolve_coord(op_args["x"], bw)
    if "y" in op_args:
        rel_y, align_y = _resolve_coord(op_args["y"], bh)

    if "width" in op_args and op_args["width"] is not None:
        op_args["width"] = round(_resolve_span(op_args["width"], bw, 0.0 if align_x else rel_x), 2)
    if "height" in op_args and op_args["height"] is not None:
        op_args["height"] = round(_resolve_span(op_args["height"], bh, 0.0 if align_y else rel_y), 2)

    if op in ("add_ellipse", "add_arc", "add_ticks") or ("cx" in op_args or "cy" in op_args):
        if "cx" in op_args:
            cx_off, cx_al = _resolve_coord(op_args["cx"], bw)
            op_args["cx"] = round(bx + (bw * 0.5 if cx_al == "center" else bw if cx_al == "end" else cx_off), 2)
        if "cy" in op_args:
            cy_off, cy_al = _resolve_coord(op_args["cy"], bh)
            op_args["cy"] = round(by + (bh * 0.5 if cy_al == "center" else bh if cy_al == "end" else cy_off), 2)
    elif op == "add_line" and op_args.get("points"):
        op_args["points"] = [[round(bx + float(p[0]), 2), round(by + float(p[1]), 2)] for p in op_args["points"]]
    elif op == "add_polygon" and op_args.get("points"):
        op_args["points"] = [[round(bx + float(p[0]), 2), round(by + float(p[1]), 2)] for p in op_args["points"]]
    else:
        if op == "add_gauge":
            w = h = float(op_args.get("radius", 90) or 90) * 2.0
        elif op == "add_icon":
            w = h = float(op_args.get("size", 28) or 28)
        else:
            w = float(op_args.get("width", 0) or 0)
            h = float(op_args.get("height", 0) or 0)
        if align_x == "center":
            if op == "add_text":
                op_args["x"] = round(bx + bw * 0.5, 2)
                op_args.setdefault("anchor", "center")
            else:
                op_args["x"] = round(bx + max(0.0, (bw - w) * 0.5), 2)
        elif align_x == "end":
            op_args["x"] = round(bx + max(0.0, bw - w), 2)
        else:
            op_args["x"] = round(bx + rel_x, 2)
        if align_y == "center":
            if op == "add_text":
                op_args["y"] = round(by + bh * 0.5, 2)
                op_args.setdefault("anchor", "center")
            else:
                op_args["y"] = round(by + max(0.0, (bh - h) * 0.5), 2)
        elif align_y == "end":
            op_args["y"] = round(by + max(0.0, bh - h), 2)
        else:
            op_args["y"] = round(by + rel_y, 2)

    if op_args.get("origin") and isinstance(op_args["origin"], list) and len(op_args["origin"]) == 2:
        op_args["origin"] = [round(bx + float(op_args["origin"][0]), 2), round(by + float(op_args["origin"][1]), 2)]


def resolve_split_boxes(
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    direction: str = "row",
    sizes: list[Any] | None = None,
    gap: float = 20.0,
    padding: float = 0.0,
) -> list[list[float]]:
    """Split a container rect into proportional tracks supporting px numbers, '27%' and '1fr'/'2fr'."""
    d = str(direction or "row").lower()
    if d not in ("row", "column"):
        raise ValueError("add_split direction must be 'row' or 'column'")
    tracks = list(sizes or ["1fr", "1fr"])
    if not tracks:
        raise ValueError("add_split requires at least one size track")
    ix, iy = float(x) + float(padding), float(y) + float(padding)
    iw = max(16.0, float(width) - float(padding) * 2.0)
    ih = max(16.0, float(height) - float(padding) * 2.0)
    g = max(0.0, float(gap))
    total_main = iw if d == "row" else ih
    avail = max(1.0, total_main - g * max(0, len(tracks) - 1))

    fixed_px: list[float | None] = []
    fr_weights: list[float] = []
    fixed_sum = 0.0
    for tok in tracks:
        if isinstance(tok, (int, float)):
            v = max(8.0, float(tok))
            fixed_px.append(v)
            fr_weights.append(0.0)
            fixed_sum += v
        else:
            s = str(tok).strip().lower()
            m_pct = re.fullmatch(r"(\d+(?:\.\d+)?)%", s)
            m_fr = re.fullmatch(r"(\d+(?:\.\d+)?)fr", s)
            if m_pct:
                v = max(8.0, avail * float(m_pct.group(1)) / 100.0)
                fixed_px.append(v)
                fr_weights.append(0.0)
                fixed_sum += v
            elif m_fr:
                fixed_px.append(None)
                fr_weights.append(max(0.01, float(m_fr.group(1))))
            elif s in ("auto", "fill"):
                fixed_px.append(None)
                fr_weights.append(1.0)
            else:
                v = max(8.0, float(s.rstrip("px")))
                fixed_px.append(v)
                fr_weights.append(0.0)
                fixed_sum += v

    rem = max(0.0, avail - fixed_sum)
    total_fr = sum(fr_weights) or 1.0
    raw_spans = [
        fp if fp is not None else max(8.0, rem * (fw / total_fr))
        for fp, fw in zip(fixed_px, fr_weights)
    ]
    # Snap every split track to whole integer pixels so child frames never trigger subpixel warnings
    resolved = [max(8, int(round(s))) for s in raw_spans]
    int_gap = int(round(g))
    int_total = int(round(total_main))
    diff = int_total - (sum(resolved) + int_gap * max(0, len(resolved) - 1))
    if diff != 0 and resolved:
        # Absorb rounding remainder into the last flex track (or last track only for sub-track rounding drift,
        # never distorting explicit fixed-pixel tracks like [200, 200] inside a 1000px container).
        flex_indices = [i for i, fw in enumerate(fr_weights) if fw > 0]
        if flex_indices and fixed_sum <= avail + 1e-6:
            adj_i = flex_indices[-1]
            if resolved[adj_i] + diff >= 8:
                resolved[adj_i] += diff
        elif not flex_indices and abs(diff) <= len(resolved):
            adj_i = len(resolved) - 1
            if resolved[adj_i] + diff >= 8:
                resolved[adj_i] += diff

    boxes: list[list[float]] = []
    cur = int(round(ix if d == "row" else iy))
    fix_x, fix_y = int(round(ix)), int(round(iy))
    fix_w, fix_h = int(round(iw)), int(round(ih))
    for span in resolved:
        if d == "row":
            boxes.append([float(cur), float(fix_y), float(span), float(fix_h)])
        else:
            boxes.append([float(fix_x), float(cur), float(fix_w), float(span)])
        cur += span + int_gap
    return boxes


RARITY_COLORS: dict[str, tuple[str, str]] = {
    "common": ("#64748b", "#94a3b8"),
    "uncommon": ("#22c55e", "#4ade80"),
    "rare": ("#38bdf8", "#7dd3fc"),
    "epic": ("#a855f7", "#c084fc"),
    "legendary": ("#f59e0b", "#fbbf24"),
    "exotic": ("#f43f5e", "#fb7185"),
}


def gauge_operations(
    cx: float,
    cy: float,
    radius: float = 90.0,
    *,
    value: float = 65.0,
    min_value: float = 0.0,
    max_value: float = 100.0,
    start_angle: float | None = None,
    end_angle: float | None = None,
    style: str = "radial",
    unit: str = "",
    label: str | None = None,
    redline: float = 0.8,
    ticks: int = 8,
    minor_per_major: int = 4,
    color: str | None = None,
    redline_color: str | None = None,
    bind_value: str | None = None,
    style_preset: str = "scifi",
    theme: dict | None = None,
    id: str | None = None,
    group: str | None = None,
    layer: str | None = None,
) -> dict[str, Any]:
    """Generate a complete AAA radial/semi/segmented dial gauge with ticks, needle, hub & live bindings."""
    import math
    icx, icy = round(float(cx)), round(float(cy))
    r = max(42.0, float(radius))
    gstyle = str(style or "radial").lower()
    a0 = float(start_angle) if start_angle is not None else (180.0 if gstyle == "semi" else 135.0)
    a1 = float(end_angle) if end_angle is not None else (360.0 if gstyle == "semi" else 405.0)
    while a1 <= a0:
        a1 += 360.0
    span = max(30.0, a1 - a0)
    lo, hi = float(min_value), max(float(min_value) + 1e-6, float(max_value))
    val = float(value)
    frac = max(0.0, min(1.0, (val - lo) / (hi - lo)))
    val_angle = round(a0 + span * frac, 2)

    base = slugify(id, "gauge") if id else "gauge"
    grp = group or base
    tc = (theme.get("colors", {}) if isinstance(theme, dict) else {})
    acc = color or _tok(tc, "primary", "#22d3ee")
    acc2 = _tok(tc, "accent", "#f59e0b")
    red_c = redline_color or _tok(tc, "danger", "#f43f5e")
    themed = bool(_skin(theme, "panel")) and "surface" in tc
    face_ref = "$surface" if themed else "#090f1a"
    txt_c = _safe_fg(_tok(tc, "text", "#f8fafc"), face_ref, tc, 6.5)
    mut_c = _safe_fg(_tok(tc, "muted", "#cbd5e1"), face_ref, tc, 6.5)
    title_font = _theme_font(theme, "title", style_preset)

    arc_r = round(r * 0.86, 1)
    arc_thick = max(6.0, round(r * 0.085, 1))
    specs: list[dict[str, Any]] = [
        {
            "type": "ellipse", "id": f"{base}_face", "group": grp, "layer": layer, "_decor": True,
            "cx": icx, "cy": icy, "rx": round(r), "ry": round(r),
            "style": {
                "fill": {"type": "radial", "cx": 0.5, "cy": 0.42, "r": 0.85,
                         "stops": [[0, "#141e30"], [0.75, "#090f1a"], [1, "#05080f"]]},
                "stroke": {"color": "#ffffff@0.22", "width": 2.0, "align": "inside"},
                "shadow": {"color": "#000000@0.65", "blur": 20, "dy": 8},
                "inner_shadow": {"color": "#000000@0.85", "blur": 14, "dy": 4},
            },
        },
        {
            "type": "arc", "id": f"{base}_track", "group": grp, "layer": layer, "_decor": True,
            "cx": icx, "cy": icy, "radius": arc_r, "start_angle": a0, "end_angle": a1,
            "thickness": arc_thick, "cap": "butt" if gstyle == "segmented" else "round",
            **({"dash": [8, 4]} if gstyle == "segmented" else {}),
            "style": {"fill": "#ffffff@0.10"},
        },
    ]

    if themed:
        light = _rel_lum("$surface", tc) > 0.45
        edge = theme["styles"]["panel"].get("stroke")
        specs[0]["style"] = {
            "fill": "$surface", "stroke": edge if isinstance(edge, dict) else {"color": "$text@0.2", "width": 2, "align": "inside"},
            "shadow": {"color": "#000000@0.25" if light else "#000000@0.6", "blur": 16, "dy": 6},
            "inner_shadow": {"color": "#000000@0.12" if light else "#000000@0.7", "blur": 14, "dy": 4},
        }
        specs[1]["style"] = {"fill": "$text@0.12"}

    rl = float(redline)
    if 0.0 < rl < 1.0:
        rl_start = round(a0 + span * rl, 2)
        specs.append({
            "type": "arc", "id": f"{base}_redline", "group": grp, "layer": layer, "_decor": True,
            "cx": icx, "cy": icy, "radius": round(arc_r - arc_thick * 0.9, 1),
            "start_angle": rl_start, "end_angle": a1, "thickness": max(3.0, round(arc_thick * 0.42, 1)),
            "style": {"fill": red_c},
        })

    arc_id = f"{base}_arc"
    if 0.0 < rl < 1.0:
        rl_mid = max(0.08, min(rl - 0.05, round(rl * 0.78, 3)))
        rl_end = min(0.98, max(rl_mid + 0.05, round(rl + 0.05, 3)))
        arc_paint: Any = {"type": "conic", "from": a0, "to": a1, "stops": [[0, acc], [rl_mid, acc2], [rl_end, red_c]]}
    else:
        arc_paint = acc
    specs.append({
        "type": "arc", "id": arc_id, "group": grp, "layer": layer,
        "cx": icx, "cy": icy, "radius": arc_r, "start_angle": a0, "end_angle": val_angle,
        "thickness": arc_thick, "cap": "butt" if gstyle == "segmented" else "round",
        **({"dash": [8, 4]} if gstyle == "segmented" else {}),
        "style": {"fill": arc_paint, "glow": {"color": _with_alpha(acc, 0.45), "blur": 10}},
    })

    major_n = max(2, int(ticks))
    sub_n = max(1, int(minor_per_major))
    raw_lbls = [
        f"{int(round(lo + (hi - lo) * i / major_n))}"
        if abs((lo + (hi - lo) * i / major_n) - round(lo + (hi - lo) * i / major_n)) < 1e-4
        else f"{lo + (hi - lo) * i / major_n:.1f}"
        for i in range(major_n + 1)
    ]
    tick_r = round(r * 0.78, 1)
    maj_len = max(7.0, round(r * 0.095, 1))
    lbl_sz = max(12, round(r * 0.12))
    lbl_r = round(max(r * 0.48, tick_r - maj_len - lbl_sz * 0.85), 1)
    # On compact gauges, thin intermediate tick labels when arc chord spacing would cause collisions
    arc_len_per_lbl = (math.radians(abs(span)) * lbl_r) / max(1, major_n)
    max_lbl_chars = max((len(s) for s in raw_lbls), default=2)
    min_spacing = max(24.0, max_lbl_chars * lbl_sz * 0.72 + 6.0)
    if arc_len_per_lbl < min_spacing and major_n >= 4:
        step_skip = max(2, int(math.ceil(min_spacing / max(1.0, arc_len_per_lbl))))
        lbl_list = [raw_lbls[i] if (i == 0 or i == major_n or i % step_skip == 0) else "" for i in range(major_n + 1)]
    else:
        lbl_list = raw_lbls
    ticks_op = {
        "cx": icx, "cy": icy, "radius": tick_r,
        "start_angle": a0, "end_angle": a1,
        "count": major_n * sub_n + 1, "major_every": sub_n,
        "length": max(4.0, round(r * 0.05, 1)), "width": 1.2,
        "major_length": maj_len, "major_width": 2.0,
        "color": _with_alpha(txt_c, 0.45), "major_color": txt_c,
        "labels": lbl_list, "label_size": lbl_sz,
        "label_radius": lbl_r,
        "label_font": title_font, "label_weight": 700, "label_color": txt_c,
        "label_no_l10n": True,
        "id": f"{base}_ticks", "group": grp, "layer": layer,
    }

    needle_id = f"{base}_needle"
    hub_r = max(8.0, round(r * 0.115, 1))
    if gstyle != "segmented":
        n_len = round(r * 0.72, 1)
        tail = round(r * 0.14, 1)
        specs.append({
            "type": "polygon", "id": needle_id, "group": grp, "layer": layer,
            "origin": [icx, icy], "rotation": val_angle,
            "points": [
                [round(icx - tail, 1), round(icy - 2.6, 1)],
                [round(icx + n_len, 1), round(icy - 1.0, 1)],
                [round(icx + n_len, 1), round(icy + 1.0, 1)],
                [round(icx - tail, 1), round(icy + 2.6, 1)],
            ],
            "style": {"fill": red_c, "glow": {"color": _with_alpha(red_c, 0.6), "blur": 8}},
        })
        specs.append({
            "type": "ellipse", "id": f"{base}_hub", "group": grp, "layer": layer, "_decor": True,
            "cx": icx, "cy": icy, "rx": hub_r, "ry": hub_r,
            "style": {"material": "radial_metal", "stroke": {"color": "#000000@0.65", "width": 1.2}},
        })

    # Place value & unit cleanly BELOW the hub while clamping inside the face even on compact radii
    if gstyle == "semi":
        val_sz = max(12 if r < 64 else 16, min(28, round(r * 0.25)))
        val_y = round(icy + max(hub_r + val_sz * 0.72 + (2.0 if r < 64 else 4.0), r * 0.34))
        unit_y = min(round(icy + r - 8), round(val_y + max(13 if r < 64 else 16, round(val_sz * 0.86))))
    else:
        val_sz = max(12 if r < 64 else 16, min(30, round(r * 0.25)))
        val_y = round(icy + max(hub_r + val_sz * 0.72 + 2.0, r * 0.35))
        unit_y = min(round(icy + r - 8), round(val_y + max(13 if r < 64 else 17, round(val_sz * 0.88))))
    bv_var = _validate_ident(bind_value, "bind_value") if bind_value else None
    val_txt = f"{{{bv_var}}}" if bv_var else (f"{int(round(val))}" if abs(val - round(val)) < 1e-4 else f"{val:.1f}")
    specs.append({
        "type": "text", "id": f"{base}_val", "group": grp, "layer": layer, "no_l10n": True,
        "text": val_txt, "x": icx, "y": val_y, "anchor": "center",
        "size": val_sz, "weight": 700, "font": "JetBrains Mono",
        "color": txt_c,
    })
    if unit or label:
        sub = f"{unit}  {label}".strip() if (unit and label) else (unit or str(label))
        specs.append({
            "type": "text", "id": f"{base}_unit", "group": grp, "layer": layer,
            "text": _upper_keep_placeholders(sub, theme), "x": icx, "y": unit_y,
            "anchor": "center", "size": 12, "weight": 700, "font": title_font,
            "letter_spacing": 1.4, "color": mut_c, "fit_width": round(r * 1.15),
        })

    data_defaults: dict[str, Any] = {}
    bindings: list[dict[str, str]] = []
    if bv_var:
        data_defaults[bv_var] = int(round(val)) if abs(val - round(val)) < 1e-4 else val
        angle_expr = f"{a0:g} + clamp(({bv_var} - {lo:g}) / {hi - lo:g}, 0, 1) * {span:g}"
        bindings.append({"target": arc_id, "property": "end_angle", "expr": angle_expr})
        if gstyle != "segmented":
            bindings.append({"target": needle_id, "property": "rotation", "expr": angle_expr})

    _ = math.pi
    return {
        "specs": specs,
        "ticks_op": ticks_op,
        "bindings": bindings,
        "data_defaults": data_defaults,
        "group": grp,
        "arc_id": arc_id,
        "needle_id": needle_id if gstyle != "segmented" else None,
        "bbox": [round(icx - r, 2), round(icy - r, 2), round(r * 2, 2), round(r * 2, 2)],
    }


def slot_operations(
    x: float,
    y: float,
    width: float = 180.0,
    height: float = 74.0,
    *,
    icon: str | None = None,
    label: str = "Ability",
    sublabel: str | None = None,
    keycap: str | None = None,
    badge: str | None = None,
    rarity: str = "common",
    selected: bool = False,
    cooldown: float = 0.0,
    bind_cooldown: str | None = None,
    layout: str = "auto",
    states: str | bool = "auto",
    click_toggle: bool = True,
    style_preset: str = "scifi",
    theme: dict | None = None,
    id: str | None = None,
    group: str | None = None,
    layer: str | None = None,
) -> dict[str, Any]:
    """Generate an AAA game ability / inventory / hardpoint slot with rarity accents, keycap & cooldown."""
    ix, iy = round(float(x)), round(float(y))
    iw, ih = max(64, round(float(width))), max(52, round(float(height)))
    base = slugify(id, "slot") if id else "slot"
    grp = group or base
    tc = (theme.get("colors", {}) if isinstance(theme, dict) else {})
    r_key = str(rarity or "common").lower()
    r_col, r_hi = RARITY_COLORS.get(r_key, (_tok(tc, "primary", "#38bdf8"), _tok(tc, "accent", "#7dd3fc")))
    cd_bg_ref = _mix_hex("#121c2f", r_col, 0.22, tc)
    txt_c = _safe_fg(_tok(tc, "text", "#f8fafc"), cd_bg_ref, tc, 6.8)
    mut_c = _safe_fg(_tok(tc, "muted", "#cbd5e1"), cd_bg_ref, tc, 6.8)
    title_font = _theme_font(theme, "title", style_preset)
    sp = str(style_preset or "scifi").lower()
    corner = _corner_of(theme, sp)
    rad = _radius_of(theme, ih, 8 if corner == "cut" else 10)
    skin = _skin(theme, "slot", "panel")

    bg_id = f"{base}_bg"
    border_c = r_hi if selected else _with_alpha(r_col, 0.68)
    bg_style: dict[str, Any] = {
        "fill": {"type": "linear", "angle": 180, "stops": [[0, "#121c2f@0.95"], [1, "#080e1a@0.98"]]},
        "stroke": {"color": border_c, "width": 2.0 if selected else 1.5, "align": "inside"},
        "shadow": {"color": "#000000@0.5", "blur": 12, "dy": 4},
    }
    if skin:
        bg_style = _panel(theme, ("slot", "panel"), r_hi if selected else _with_alpha(r_col, 0.8))
        if sp in ("dark_fantasy", "realistic", "photorealistic", "stylized"):
            bg_style["inner_shadow"] = {"color": "#000000@0.7", "blur": 14, "dy": 4}  # the item sits in a recess
        tones = _tones(theme, bg_style, iw, ih)
        tones += tuple(_mix_hex(t, r_col, 0.3, tc) for t in tones)  # the rarity light behind the text
        txt_c = _ink_on(tones, _tok(tc, "text", "#f8fafc"), tc)
        mut_c = _ink_on(tones, _tok(tc, "muted", "#cbd5e1"), tc, 7.0)
        looks = (r_hi, _mix_hex(r_hi, "#ffffff", 0.4, tc), _mix_hex(r_col, "#060b14", 0.35, tc))
        r_hi = next((h for h in looks if min(_wcag_ratio(h, t, tc) for t in tones) >= 3),
                    max(looks, key=lambda h: min(_wcag_ratio(h, t, tc) for t in tones)))
    if selected:
        bg_style["glow"] = {"color": _with_alpha(r_col, 0.45), "blur": 12}

    specs: list[dict[str, Any]] = [{
        "type": "rect", "id": bg_id, "group": grp, "layer": layer,
        "x": ix, "y": iy, "width": iw, "height": ih, "radius": rad, "corner": corner,
        "style": bg_style,
    }]

    # Cooldown sweep sits BEHIND icon/label/sublabel (between bg and foreground text) so copy stays razor-sharp
    cd_id = f"{base}_cd"
    data_defaults: dict[str, Any] = {}
    bindings: list[dict[str, str]] = []
    cd_frac = max(0.0, min(1.0, float(cooldown or 0.0)))
    bcd_var = _validate_ident(bind_cooldown, "bind_cooldown") if bind_cooldown else None
    if cd_frac > 0 or bcd_var:
        cd_h = round(ih * cd_frac)
        specs.append({
            "type": "rect", "id": cd_id, "group": grp, "layer": layer, "clip": bg_id, "_decor": True,
            "x": ix, "y": iy + ih - cd_h, "width": iw, "height": max(0, cd_h),
            "style": {
                "fill": _with_alpha(r_col, 0.16),
                "stroke": {"color": _with_alpha(r_hi, 0.75), "width": 1.5, "align": "inside", "sides": ["top"]},
            },
        })
        if bcd_var:
            data_defaults[bcd_var] = cd_frac
            bindings.append({"target": cd_id, "property": "y", "expr": f"{iy + ih} - clamp({bcd_var}, 0, 1) * {ih}"})
            bindings.append({"target": cd_id, "property": "height", "expr": f"clamp({bcd_var}, 0, 1) * {ih}"})

    if skin:  # rarity lights the slot from below
        specs.append({
            "type": "rect", "id": f"{base}_rar", "group": grp, "layer": layer, "clip": bg_id, "_decor": True,
            "x": ix, "y": iy, "width": iw, "height": ih,
            "style": {"fill": {"type": "radial", "cx": 0.5, "cy": 1.0, "r": 0.9,
                               "stops": [[0, _with_alpha(r_col, 0.24)], [1, _with_alpha(r_col, 0.0)]]}},
        })
    else:
        specs.append({
            "type": "rect", "id": f"{base}_rar", "group": grp, "layer": layer, "_decor": True,
            "x": ix + 4, "y": iy + 8, "width": 3, "height": max(16, ih - 16), "radius": 2,
            "style": {"fill": r_col},
        })

    lay_mode = str(layout or "auto").lower()
    if lay_mode == "auto":
        lay_mode = "square" if iw < ih * 1.45 else "horizontal"
    kc_str = str(keycap).upper() if keycap else ""
    bdg_str = str(badge).upper() if badge else ""
    kc_w = max(24, round(len(kc_str) * 8.5 + 12)) if kc_str else 0
    bdg_w = max(30, round(len(bdg_str) * 7.8 + 12)) if bdg_str else 0
    if lay_mode == "square" and kc_str and bdg_str:
        # Ensure top-left badge and top-right keycap never overlap on narrow square slots
        max_pair = max(44, iw - 22)
        if kc_w + bdg_w > max_pair:
            kc_w = max(20, min(kc_w, round(max_pair * 0.45)))
            bdg_w = max(22, max_pair - kc_w)

    if lay_mode == "square":
        if icon:
            isz = max(20, min(36 if not sublabel else 30, round(min(iw, ih) * (0.36 if sublabel else 0.42)))) if not skin else (
                max(20, round(min(iw, ih) * (0.38 if sublabel else 0.48))))
            ico_y = round(iy + ih * (0.20 if sublabel else 0.24))
            _, ico_el = build_icon_element(icon, round(ix + (iw - isz) * 0.5), ico_y,
                                           size=isz, color=r_hi, stroke_width=2.0,
                                           id=f"{base}_icon", group=grp, layer=layer)
            ico_el["type"] = "path"
            specs.append(ico_el)
        specs.append({
            "type": "text", "id": f"{base}_label", "group": grp, "layer": layer,
            "text": _upper_keep_placeholders(label, theme) if sp in ("scifi", "realistic") else str(label),
            "x": round(ix + iw * 0.5), "y": round(iy + ih - (28 if sublabel else 14)), "anchor": "center",
            "size": 12, "weight": 700, "font": title_font, "color": txt_c, "fit_width": max(16, iw - 14),
            "fit_group": f"slot {iw}x{ih}",
        })
        if sublabel:
            specs.append({
                "type": "text", "id": f"{base}_sub", "group": grp, "layer": layer,
                "text": str(sublabel), "x": round(ix + iw * 0.5), "y": round(iy + ih - 12), "anchor": "center",
                "size": 12, "weight": 500, "font": _number_font(theme, sp), "color": mut_c, "fit_width": max(16, iw - 14),
            })
    else:
        lbl_x = ix + 16
        if icon:
            isz = max(18, min(28, round(ih * 0.40)))
            _, ico_el = build_icon_element(icon, ix + 15, round(iy + (ih - isz) * 0.5),
                                           size=isz, color=r_hi, stroke_width=2.0,
                                           id=f"{base}_icon", group=grp, layer=layer)
            ico_el["type"] = "path"
            specs.append(ico_el)
            lbl_x = ix + 15 + isz + 12
        right_reserve = max(kc_w, bdg_w)
        right_pad = (right_reserve + 18) if right_reserve else 14
        max_w = max(16, iw - (lbl_x - ix) - right_pad)
        lbl_y = round(iy + ih * (0.37 if sublabel else 0.50))
        specs.append({
            "type": "text", "id": f"{base}_label", "group": grp, "layer": layer,
            "text": _upper_keep_placeholders(label, theme) if sp in ("scifi", "realistic") else str(label),
            "x": lbl_x, "y": lbl_y, "anchor": "middle-left",
            "size": 14, "weight": 700, "font": title_font, "letter_spacing": 1.0,
            "color": txt_c, "fit_width": max_w, "fit_group": f"slot {iw}x{ih}",
        })
        if sublabel:
            specs.append({
                "type": "text", "id": f"{base}_sub", "group": grp, "layer": layer,
                "text": str(sublabel), "x": lbl_x, "y": round(iy + ih * 0.68), "anchor": "middle-left",
                "size": 12, "weight": 500, "font": _number_font(theme, sp), "color": mut_c, "fit_width": max_w,
            })

    if kc_str:
        kh = 22
        kx = ix + iw - kc_w - 8
        ky = iy + 8
        specs.append({
            "type": "rect", "id": f"{base}_tag_bg", "group": grp, "layer": layer, "_decor": True,
            "x": kx, "y": ky, "width": kc_w, "height": kh, "radius": 4,
            "style": _chip(theme, tc, _with_alpha(r_col, 0.55))[0],
        })
        specs.append({
            "type": "text", "id": f"{base}_tag_txt", "group": grp, "layer": layer, "no_l10n": True,
            "text": kc_str, "x": round(kx + kc_w * 0.5), "y": round(ky + kh * 0.5),
            "anchor": "center", "size": 12, "weight": 700, "font": "JetBrains Mono", "color": _chip(theme, tc, r_col)[1],
            "fit_width": max(14, kc_w - 6),
        })

    if bdg_str:
        bh = 20
        if kc_str and lay_mode == "square":
            bx, by = ix + 10, iy + 8
        elif kc_str:
            bx, by = ix + iw - bdg_w - 8, iy + ih - bh - 8
        else:
            bx, by = ix + iw - bdg_w - 8, iy + 8
        specs.append({
            "type": "rect", "id": f"{base}_bdg_bg", "group": grp, "layer": layer, "_decor": True,
            "x": bx, "y": by, "width": bdg_w, "height": bh, "radius": 4,
            "style": _chip(theme, tc, _with_alpha(r_hi, 0.65))[0],
        })
        specs.append({
            "type": "text", "id": f"{base}_bdg_txt", "group": grp, "layer": layer, "no_l10n": True,
            "text": bdg_str, "x": round(bx + bdg_w * 0.5), "y": round(by + bh * 0.5),
            "anchor": "center", "size": 12, "weight": 700, "font": "JetBrains Mono", "color": _chip(theme, tc, r_col)[1],
            "fit_width": max(14, bdg_w - 6),
        })

    state_rules: list[tuple[str, str, dict]] = []
    if states == "auto" or states is True:
        state_rules = [
            ("hover", bg_id, {"style": {"stroke": {"color": r_hi, "width": 2, "align": "inside"},
                                        "glow": {"color": _with_alpha(r_col, 0.5), "blur": 12}}}),
            ("selected", bg_id, {"style": {**({} if skin else {
                "fill": {"type": "linear", "angle": 180, "stops": [[0, "#1c2d4a@0.98"], [1, "#0d1729@0.98"]]}}),
                                           "stroke": {"color": r_hi, "width": 2.2, "align": "inside"},
                                           "glow": {"color": _with_alpha(r_col, 0.65), "blur": 16}}}),
            ("focused", bg_id, {"style": {"stroke": {"color": _tok(tc, "text", "#ffffff"), "width": 2, "align": "inside"}}}),
            ("disabled", bg_id, {"style": {"opacity": 0.45}}),
        ]

    interactions: list[dict[str, Any]] = []
    if click_toggle:
        interactions.append({"id": f"group:{grp}", "trigger": "click", "action": "toggle_state", "state": "selected"})

    return {
        "specs": specs,
        "states": state_rules,
        "interactions": interactions,
        "bindings": bindings,
        "data_defaults": data_defaults,
        "group": grp,
        "body_id": bg_id,
        "bbox": [ix, iy, iw, ih],
    }


def tabs_operations(
    x: float,
    y: float,
    items: list[dict | str],
    *,
    width: float | None = None,
    height: float = 42.0,
    active: int = 0,
    gap: float = 10.0,
    variant: str = "auto",
    style_preset: str = "scifi",
    quality: str = "advanced",
    theme: dict | None = None,
    id: str | None = None,
    layer: str | None = None,
) -> dict[str, Any]:
    """Generate a row of themed navigation tab buttons with isolated per-tab groups & links."""
    if not items:
        raise ValueError("add_tabs requires a non-empty items list")
    ix, iy = round(float(x)), round(float(y))
    ih = max(32, round(float(height)))
    g = max(0.0, float(gap))
    base = slugify(id, "tabs") if id else "tabs"
    n = len(items)
    int_gap = round(g)
    tab_widths: list[int] | None = None
    if width is not None:
        req_w = round(float(width))
        per = max(48.0, (req_w - int_gap * max(0, n - 1)) / n)
        tab_widths = [max(48, round(per)) for _ in range(n)]
        diff = req_w - (sum(tab_widths) + int_gap * max(0, n - 1))
        if diff != 0 and abs(diff) <= n and tab_widths[-1] + diff >= 48:
            tab_widths[-1] += diff
    var = str(variant or "auto").lower()
    corner = "cut" if var == "cut" or (var == "auto" and _corner_of(theme, style_preset) == "cut") else "round"
    tc = (theme.get("colors", {}) if isinstance(theme, dict) else {})
    acc = _tok(tc, "primary", "#22d3ee")

    button_calls: list[dict[str, Any]] = []
    extra_specs: list[dict[str, Any]] = []
    cur_x = float(ix)
    for i, raw in enumerate(items):
        if isinstance(raw, str):
            lbl, ico, lnk, tid = raw, None, None, f"{base}_{i}"
        else:
            lbl = str(raw.get("label") or raw.get("title") or f"Tab {i + 1}")
            ico = raw.get("icon")
            lnk = raw.get("link") or raw.get("target")
            tid = slugify(raw["id"], f"{base}_{i}") if raw.get("id") else f"{base}_{i}"
        is_act = (i == int(active))
        w = tab_widths[i] if tab_widths is not None else round(max(116.0, len(lbl) * 10.5 + (48.0 if ico else 32.0)))
        btn_var = "primary" if (is_act and var != "underline") else ("ghost" if var == "underline" else "secondary")
        button_calls.append({
            "x": round(cur_x), "y": iy, "width": w, "height": ih,
            "label": lbl, "icon": ico, "variant": btn_var, "corner": corner,
            "link": lnk if not is_act else None, "sfx": "ui_click" if lnk and not is_act else None,
            "id": tid, "layer": layer,
        })
        if is_act and var == "underline":
            extra_specs.append({
                "type": "rect", "id": f"{tid}_ind", "group": tid, "layer": layer, "_decor": True,
                "x": round(cur_x + 8), "y": iy + ih - 3, "width": max(16, w - 16), "height": 3, "radius": 2,
                "style": {"fill": acc, "glow": {"color": _with_alpha(acc, 0.6), "blur": 8}},
            })
        cur_x += w + (int_gap if tab_widths is not None else g)
    step_g = int_gap if tab_widths is not None else g
    total_w = round(cur_x - step_g - ix, 2)
    return {
        "button_calls": button_calls,
        "extra_specs": extra_specs,
        "bbox": [ix, iy, total_w, ih],
    }


def stat_card_operations(
    x: float,
    y: float,
    *,
    width: float | None = None,
    height: float | None = None,
    label: str = "METRIC",
    value: str = "100",
    subvalue: str | None = None,
    icon: str | None = None,
    accent: str | None = None,
    badge: str | None = None,
    compact: bool = False,
    style_preset: str = "scifi",
    theme: dict | None = None,
    id: str | None = None,
    group: str | None = None,
    layer: str | None = None,
) -> dict[str, Any]:
    """Generate a telemetry KPI stat card or an auto-sized hug badge pill."""
    ix, iy = round(float(x)), round(float(y))
    base = slugify(id, "stat") if id else "stat"
    grp = group or base
    tc = (theme.get("colors", {}) if isinstance(theme, dict) else {})
    acc = accent or _tok(tc, "primary", "#22d3ee")
    txt_c = _safe_fg(_tok(tc, "text", "#f8fafc"), "#111b2e", tc, 6.5)
    mut_c = _safe_fg(_tok(tc, "muted", "#cbd5e1"), "#111b2e", tc, 6.5)
    title_font = _theme_font(theme, "title", style_preset)
    sp = str(style_preset or "scifi").lower()
    corner = _corner_of(theme, sp)
    skin = _skin(theme, "card", "panel")
    num_font = _number_font(theme, sp)
    if skin:
        skin = _panel(theme, ("card", "panel"), _with_alpha(acc, 0.6) if sp in ("scifi", "dark_fantasy") else None)
        tones = _tones(theme, skin)
        txt_c = _ink_on(tones, _tok(tc, "text", "#f8fafc"), tc)
        mut_c = _ink_on(tones, _tok(tc, "muted", "#cbd5e1"), tc, 4.6)

    specs: list[dict[str, Any]] = []
    if compact:
        # Auto-fit hug pill (e.g. "14,850 CR" or "ALT 42.8K") with optional inline muted subvalue
        txt = f"{label}  {value}".strip() if label else str(value)
        sub_s = str(subvalue).strip() if subvalue else ""
        ih = max(24, round(float(height))) if height is not None else 36
        sub_w_est = (round(len(sub_s) * 7.8 + 14) if sub_s else 0)
        est_w = round(len(txt) * 9.5 + (38 if icon else 26) + sub_w_est)
        iw = max(64, round(float(width))) if width is not None else max(88, est_w)
        specs.append({
            "type": "rect", "id": f"{base}_bg", "group": grp, "layer": layer,
            "x": ix, "y": iy, "width": iw, "height": ih, "radius": 8 if corner == "cut" else round(ih * 0.5),
            "corner": corner,
            "style": skin or {"fill": "#0b1322@0.94",
                              "stroke": {"color": _with_alpha(acc, 0.65), "width": 1.5, "align": "inside"}},
        })
        tx = ix + 14
        if icon:
            _, ico_el = build_icon_element(icon, ix + 10, round(iy + (ih - 16) * 0.5),
                                           size=16, color=acc, stroke_width=2.0,
                                           id=f"{base}_icon", group=grp, layer=layer)
            ico_el["type"] = "path"
            specs.append(ico_el)
            tx = ix + 34
        if sub_s:
            sub_reserve = min(round(iw * 0.42), max(40, sub_w_est))
            val_fit = max(16, iw - (tx - ix) - sub_reserve - 12)
            specs.append({
                "type": "text", "id": f"{base}_val", "group": grp, "layer": layer,
                "text": txt, "x": tx, "y": round(iy + ih * 0.5),
                "anchor": "middle-left",
                "size": 13, "weight": 700, "font": num_font,
                "color": txt_c, "fit_width": val_fit,
            })
            specs.append({
                "type": "text", "id": f"{base}_sub", "group": grp, "layer": layer,
                "text": sub_s, "x": ix + iw - 12, "y": round(iy + ih * 0.5),
                "anchor": "middle-right",
                "size": 12, "weight": 500, "font": num_font,
                "color": mut_c, "fit_width": max(16, sub_reserve - 6),
            })
        else:
            specs.append({
                "type": "text", "id": f"{base}_val", "group": grp, "layer": layer,
                "text": txt, "x": tx if icon else round(ix + iw * 0.5), "y": round(iy + ih * 0.5),
                "anchor": "middle-left" if icon else "center",
                "size": 13, "weight": 700, "font": num_font,
                "color": txt_c, "fit_width": max(16, iw - (tx - ix) - 10 if icon else iw - 18),
            })
    else:
        iw = max(100, round(float(width))) if width is not None else 250
        ih = max(52, round(float(height))) if height is not None else (84 if subvalue else 74)
        specs.append({
            "type": "rect", "id": f"{base}_bg", "group": grp, "layer": layer,
            "x": ix, "y": iy, "width": iw, "height": ih, "radius": _radius_of(theme, ih, 8 if corner == "cut" else 10),
            "corner": corner,
            "style": skin or {
                "fill": {"type": "linear", "angle": 180, "stops": [[0, "#111b2e@0.94"], [1, "#080d18@0.97"]]},
                "stroke": {"color": _with_alpha(acc, 0.42), "width": 1.2, "align": "inside"},
            },
        })
        if not skin or sp == "scifi":
            specs.append({
            "type": "rect", "id": f"{base}_accent", "group": grp, "layer": layer, "_decor": True,
            "x": ix + 4, "y": iy + 10, "width": 3, "height": max(16, ih - 20), "radius": 2,
            "style": {"fill": acc},
            })
        tx = ix + 18
        if icon:
            isz = max(18, min(26, round(ih * 0.34)))
            _, ico_el = build_icon_element(icon, ix + 16, round(iy + (ih - isz) * 0.5),
                                           size=isz, color=acc, stroke_width=2.0,
                                           id=f"{base}_icon", group=grp, layer=layer)
            ico_el["type"] = "path"
            specs.append(ico_el)
            tx = ix + 16 + isz + 12
        bw = max(36, round(len(str(badge)) * 8.0 + 14)) if badge else 0
        max_w = max(16, iw - (tx - ix) - 14)
        lbl_max_w = max(16, max_w - (bw + 8 if bw else 0))
        specs.append({
            "type": "text", "id": f"{base}_label", "group": grp, "layer": layer,
            "text": _upper_keep_placeholders(label, theme), "x": tx,
            "y": round(iy + ih * (0.21 if subvalue else 0.30)), "anchor": "middle-left",
            "size": 12, "weight": 700, "font": title_font, "letter_spacing": 1.4,
            "color": mut_c, "fit_width": lbl_max_w,
        })
        specs.append({
            "type": "text", "id": f"{base}_val", "group": grp, "layer": layer,
            "text": str(value), "x": tx,
            "y": round(iy + ih * (0.53 if subvalue else 0.67)), "anchor": "middle-left",
            "size": (18 if (subvalue and ih < 82) else 20), "weight": 700, "font": num_font,
            "color": txt_c, "fit_width": max_w,
        })
        if subvalue:
            specs.append({
                "type": "text", "id": f"{base}_sub", "group": grp, "layer": layer,
                "text": str(subvalue), "x": tx, "y": round(iy + ih * 0.82), "anchor": "middle-left",
                "size": 12, "weight": 500, "font": num_font,
                "color": mut_c, "fit_width": max_w,
            })
        if badge:
            bx = ix + iw - bw - 10
            by = iy + 10
            specs.append({
                "type": "rect", "id": f"{base}_bdg", "group": grp, "layer": layer, "_decor": True,
                "x": bx, "y": by, "width": bw, "height": 20, "radius": 4,
                "style": _chip(theme, tc, _with_alpha(acc, 0.55))[0],
            })
            specs.append({
                "type": "text", "id": f"{base}_bdg_txt", "group": grp, "layer": layer, "no_l10n": True,
                "text": _upper_keep_placeholders(badge, theme), "x": round(bx + bw * 0.5), "y": round(by + 10),
                "anchor": "center", "size": 12, "weight": 700, "font": num_font, "color": _chip(theme, tc, acc)[1],
                "fit_width": max(14, bw - 6),
            })

    return {
        "specs": specs,
        "group": grp,
        "body_id": f"{base}_bg",
        "bbox": [ix, iy, iw, ih],
    }


def _num_or(val: Any, fallback: float) -> float:
    if val is None or isinstance(val, bool):
        return fallback
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(str(val).strip())
    except ValueError:
        return fallback


def estimate_stack_child(child: dict[str, Any], default_w: float | None = None) -> tuple[float, float, float]:
    """Return (width, height, top_headroom) for a child op inside add_stack or add_grid."""
    op = str(child.get("op", ""))
    top_pad = 0.0
    if op == "spacer":
        return _num_or(child.get("width"), 0.0), _num_or(child.get("height"), 0.0), 0.0
    if op in ("add_input", "add_dropdown"):
        w = _num_or(child.get("width"), default_w or 240.0)
        h = _num_or(child.get("height"), 42.0 if op == "add_input" else 40.0)
        if child.get("label"):
            top_pad = 22.0
    elif op == "add_slider":
        w = _num_or(child.get("width"), default_w or 240.0)
        h = _num_or(child.get("height"), 28.0)
        if child.get("label"):
            top_pad = 22.0
    elif op == "add_toggle":
        w = _num_or(child.get("width"), 52.0)
        h = _num_or(child.get("height"), 28.0)
    elif op == "add_progress_bar":
        w = _num_or(child.get("width"), default_w or 240.0)
        h = _num_or(child.get("height"), 16.0)
        if child.get("label") or child.get("show_value", True):
            top_pad = 20.0
    elif op == "add_button":
        w = _num_or(child.get("width"), default_w or 180.0)
        h = _num_or(child.get("height"), 44.0)
    elif op == "add_slot":
        w = _num_or(child.get("width"), default_w or 180.0)
        h = _num_or(child.get("height"), 74.0)
    elif op == "add_stat_card":
        compact = bool(child.get("compact"))
        has_sub = bool(child.get("subvalue"))
        if compact and child.get("width") is None:
            lbl_s = str(child.get("label", "METRIC") or "")
            val_s = str(child.get("value", "100") or "")
            sub_s = str(child.get("subvalue") or "").strip()
            txt_s = f"{lbl_s}  {val_s}".strip() if lbl_s else val_s
            sub_w = round(len(sub_s) * 7.8 + 14) if sub_s else 0
            w = float(max(88, round(len(txt_s) * 9.5 + (38 if child.get("icon") else 26) + sub_w)))
        else:
            w = _num_or(child.get("width"), 140.0 if compact else (default_w or 250.0))
        h = _num_or(child.get("height"), 36.0 if compact else (84.0 if has_sub else 74.0))
    elif op == "add_tabs":
        if child.get("width") is not None:
            w = _num_or(child.get("width"), default_w or 360.0)
        elif isinstance(child.get("items"), list) and child["items"]:
            t_gap = _num_or(child.get("gap"), 10.0)
            est = 0.0
            for raw_t in child["items"]:
                if isinstance(raw_t, str):
                    lbl_t, has_ico = raw_t, False
                elif isinstance(raw_t, dict):
                    lbl_t = str(raw_t.get("label") or raw_t.get("title") or "Tab")
                    has_ico = bool(raw_t.get("icon"))
                else:
                    lbl_t, has_ico = str(raw_t), False
                est += round(max(116.0, len(lbl_t) * 10.5 + (48.0 if has_ico else 32.0)))
            w = est + t_gap * max(0, len(child["items"]) - 1)
        else:
            w = default_w or 360.0
        h = _num_or(child.get("height"), 42.0)
    elif op == "add_gauge":
        rad = _num_or(child.get("radius"), 90.0)
        w, h = rad * 2.0, rad * 2.0
    elif op == "add_text":
        sz = _num_or(child.get("size"), 18.0)
        raw_txt = str(child.get("text", ""))
        lines = raw_txt.split("\n") or [""]
        longest = max((len(ln) for ln in lines), default=0)
        w = _num_or(child.get("max_width") or child.get("fit_width"), default_w or max(60.0, longest * sz * 0.58))
        lh = _num_or(child.get("line_height"), 1.3)
        mw = child.get("max_width")
        if mw is not None and _num_or(mw, 0.0) > 0:
            mw_f = _num_or(mw, 0.0)
            char_w = max(1.0, sz * 0.58)
            n_lines = sum(max(1, int(math.ceil(max(1, len(ln)) * char_w / mw_f))) for ln in lines)
        else:
            n_lines = len(lines)
        h = max(sz * lh * n_lines, 18.0)
    elif op == "add_icon":
        sz = _num_or(child.get("size"), 28.0)
        w, h = sz, sz
    elif op == "add_scroll":
        w = _num_or(child.get("width"), default_w or 280.0)
        h = _num_or(child.get("height"), 200.0)
    elif op == "add_grid":
        w = _num_or(child.get("width"), default_w or 400.0)
        explicit_h = child.get("height")
        if isinstance(explicit_h, (int, float)):
            h = float(explicit_h)
        else:
            cols = max(1, int(child.get("cols", 2) or 2))
            gap = _num_or(child.get("gap"), 16.0)
            col_gap = _num_or(child.get("col_gap"), gap)
            row_gap = _num_or(child.get("row_gap"), gap)
            pad = _num_or(child.get("padding"), 0.0)
            inner_w = max(16.0, w - pad * 2.0)
            cell_w = max(16.0, (inner_w - col_gap * max(0, cols - 1)) / cols)
            g_children = child.get("children") or []
            rows_h: list[float] = []
            cur_r: list[tuple[float, float]] = []
            col_c = 0
            for raw_gc in g_children:
                if not isinstance(raw_gc, dict):
                    continue
                span = max(1, min(cols, int(raw_gc.get("col_span", 1) or 1)))
                if col_c + span > cols and cur_r:
                    rows_h.append(max(tp for _, tp in cur_r) + max(ch_ for ch_, _ in cur_r))
                    cur_r = []
                    col_c = 0
                span_w = cell_w * span + col_gap * (span - 1)
                _, ch_h, ch_tp = estimate_stack_child(raw_gc, span_w)
                cur_r.append((ch_h, ch_tp))
                col_c += span
                if col_c >= cols:
                    rows_h.append(max(tp for _, tp in cur_r) + max(ch_ for ch_, _ in cur_r))
                    cur_r = []
                    col_c = 0
            if cur_r:
                rows_h.append(max(tp for _, tp in cur_r) + max(ch_ for ch_, _ in cur_r))
            h = (sum(rows_h) + row_gap * max(0, len(rows_h) - 1) + pad * 2.0) if rows_h else 40.0
    elif op == "add_stack":
        w = _num_or(child.get("width"), default_w or 320.0)
        explicit_h = child.get("height")
        if isinstance(explicit_h, (int, float)):
            h = float(explicit_h)
        else:
            s_dir = str(child.get("direction", "column")).lower()
            s_gap = _num_or(child.get("gap"), 12.0)
            s_pad = _num_or(child.get("padding"), 0.0)
            s_children = [sc for sc in (child.get("children") or []) if isinstance(sc, dict)]
            if not s_children:
                h = 40.0
            elif s_dir == "row":
                h = max(estimate_stack_child(sc, None)[1] + estimate_stack_child(sc, None)[2] for sc in s_children) + s_pad * 2.0
            else:
                inner_w = max(16.0, w - s_pad * 2.0)
                h = sum(estimate_stack_child(sc, inner_w)[1] + estimate_stack_child(sc, inner_w)[2] for sc in s_children) + s_gap * max(0, len(s_children) - 1) + s_pad * 2.0
    elif op in ("add_split", "add_frame"):
        w = _num_or(child.get("width"), default_w or 400.0)
        h = _num_or(child.get("height"), 200.0)
    else:
        w = _num_or(child.get("width"), default_w or 120.0)
        h = _num_or(child.get("height"), 40.0)
    return w, h, top_pad
