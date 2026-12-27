"""Every property name the engine reads, so a misspelled one is reported instead of silently ignored."""

from __future__ import annotations

import difflib
from collections.abc import Iterable

STYLE_KEYS = frozenset("""
    use fill stroke shadow glow inner_shadow inner_glow bevel light pbr glass blur backdrop_blur backdrop_shader feather mask
    mask_mode adjust opacity blend noise texture material perspective pixel_art
    font weight size letter_spacing line_height uppercase italic case features axes paragraph_spacing indent trim
""".split())

ELEMENT_KEYS = frozenset("""
    id type style meta note group layer clip clip_mode visible opacity origin rotation skew scale scale_x scale_y
    flip_x flip_y dx dy motion bind export pin layout layout_size container
    x y width height cx cy rx ry radius corner smoothing sides inner_radius point_rotation corner_radius points d
    fill_rule cap join closed dash dash_offset start_cap end_cap cap_size taper width_profile wiggle pass_vars
    start_angle end_angle thickness count length major_every major_length major_width skip_every label_radius
    text size font weight italic anchor align max_width fit_width fit_group min_size line_height letter_spacing
    uppercase case lang max_lines decoration features axes paragraph_spacing indent list trim path no_l10n arc spans
    fit crop zoom focus cutout sheet frame tint source animation time background vars state variant hide show slots
    colors op children runs fill stroke color every span
    value min max step label show_value track_color fill_color thumb_color text_color label_color track_height
    thumb_radius checked on_color off_color options selected placeholder placeholder_color padding input_type
    max_length readonly focused items direction gap item_height item_width content_height content_width
    scroll_offset show_scrollbar scrollbar_color scrollbar_track scrollbar_width item_fill item_color
    subtitle_color badge_color
""".split())


# Names from CSS, SVG and other tools that people and models reach for first.
_ALIASES = {"colour": "color", "background": "fill", "bg": "fill", "border": "stroke", "border_radius": "radius",
            "borderRadius": "radius", "corner_radius": "radius", "w": "width", "h": "height", "font_size": "size",
            "fontSize": "size", "font_family": "font", "fontFamily": "font", "font_weight": "weight", "content": "text",
            "left": "x", "top": "y", "r": "radius", "alpha": "opacity", "z_index": "position", "title": "label"}


def unknown_keys(given: Iterable[str], known: Iterable[str]) -> list[str]:
    """Messages such as "raduis (did you mean radius?)"; keys starting with "_" are internal."""
    known = set(known)
    out = []
    for key in given:
        if key in known or str(key).startswith("_"):
            continue
        alias = _ALIASES.get(str(key))
        near = [alias] if alias in known else difflib.get_close_matches(str(key), known, 1, 0.7)
        if not near and alias == "color" and "fill" in known:
            near = ["fill"]
        out.append(f"{key} (did you mean {near[0]}?)" if near else str(key))
    return out


def element_problems(el: dict) -> list[str]:
    """Properties and style keys of an element that nothing will ever read."""
    out = []
    bad = unknown_keys(el, ELEMENT_KEYS)
    if bad:
        out.append(f"{el.get('id')}: ignored unknown properties: {', '.join(bad)}. Keep own data under 'meta'.")
    style = el.get("style")
    if isinstance(style, dict):
        bad = unknown_keys(style, STYLE_KEYS)
        if bad:
            out.append(f"{el.get('id')}: ignored unknown style keys: {', '.join(bad)}")
    return out
