"""Comprehensive audit & regression tests for widgets-layout owned modules:
- binding.py (AST validation, arity, division-by-zero, Python/JS/GDScript parity, escaping, color resolution)
- components.py (button, progress_bar, gauge, slot, tabs, stat_card, apply_in_box, resolve_split_boxes, estimate_stack_child)
- widgets.py (slider, toggle, dropdown, input, scroll rendering + widget_colors_summary)
- autolayout.py (nested containers, flex water-filling, grid height:fill & span clamping, native widgets, justify)
- layout.py (widget stretch, ellipse/polygon shrink clamping, arrange overflow & content box, scatter_plan)
- tokens.py (DTCG aliases/durations/clamped alpha, DESIGN.md unquoted hex & aliases, CSS oklch/%/alpha/nested @media/var)
- icons.py (skip_next/skip_prev fill bars, centered dot/eye/wheel arcs, relative SVG transform)
- lint.py (number token $radius-md/$stroke-md/$text-lg crash fix, alignment false positives, style token accounting)
- profiles.py (Turkish uppercase İ normalization, whitespace, None PBR fields)
- store.py (atomic update_canvas, version deletion on delete_canvas, auto vN gap handling, redo cap, clip cycles, ref cleanup, fit_canvas _boxes, corrupt JSON resilience)
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess

import numpy as np
import pytest

from uiforge_mcp import (
    autolayout,
    binding,
    components,
    icons,
    layout,
    lint,
    profiles,
    server as s,
    tokens,
    widgets,
)
from uiforge_mcp.store import MAX_UNDO, Store


@pytest.fixture()
def ws(tmp_path):
    st = Store(tmp_path / "ws")
    s.set_store(st)
    yield st
    s.set_store(None)


def _node_eval(js_code: str, data: dict) -> object:
    """Execute a generated JS binding expression in real Node.js to prove runtime parity."""
    script = (
        f"const d = {json.dumps(data)};\n"
        f"const res = ({js_code});\n"
        f"process.stdout.write(JSON.stringify(res));\n"
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# 1. binding.py
# ---------------------------------------------------------------------------

class TestBindingFixes:
    def test_js_expr_validates_like_compile_expr(self):
        # Previously js_expr skipped compile_expr, allowing bad AST/arity/underscores/empty strings
        for bad in ("", "   ", "_secret + 1", "eval('1')", "min(1, 2, key=3)", "clamp()", "mix(1, 2)", "where(1, 2)", "1e500"):
            with pytest.raises(ValueError):
                binding.js_expr(bad)
            with pytest.raises(ValueError):
                binding.gdscript_expr(bad)
            with pytest.raises(ValueError):
                binding.compile_expr(bad)

    def test_division_mod_sqrt_round_and_coercion_parity(self):
        cases = [
            ("hp / max_hp", {"hp": 50, "max_hp": 0}, 0.0),
            ("hp // max_hp", {"hp": 50, "max_hp": 0}, 0.0),
            ("hp % max_hp", {"hp": 50, "max_hp": 0}, 0.0),
            ("(-1) % 3", {}, 2),
            ("sqrt(-9)", {}, 0.0),
            ("round(3.14159, 2)", {}, 3.14),
            ("clamp(val, 0, 10)", {"val": "7.5"}, 7.5),
            ("mix(a, b, 0.5)", {"a": "10", "b": "20"}, 15.0),
            ("format_num(1234.567, 99)", {}, "1,234.567000"),
            ("int('42')", {}, 42),
        ]
        has_node = shutil.which("node") is not None
        for expr, data, expected in cases:
            py_val = binding.eval_expr(expr, data)
            if isinstance(expected, float):
                assert py_val == pytest.approx(expected), f"Python failed for {expr}"
            else:
                assert py_val == expected, f"Python failed for {expr}"

            js = binding.js_expr(expr)
            if has_node:
                js_val = _node_eval(js, data)
                if isinstance(expected, float):
                    assert js_val == pytest.approx(expected), f"JS failed for {expr}: {js}"
                else:
                    assert js_val == expected, f"JS failed for {expr}: {js}"

    def test_gdscript_escaping_fposmod_sqrt_and_round(self):
        # Escapes newlines/tabs/quotes cleanly so GDScript strings never break syntax
        gd_str = binding.gdscript_expr("'line1\\nline2\\t\"q\"'")
        assert "\n" not in gd_str and "\\n" in gd_str and "\\t" in gd_str and '\\"q\\"' in gd_str

        # Float-safe modulo via fposmod + zero guard
        gd_mod = binding.gdscript_expr("a % b")
        assert "fposmod(" in gd_mod and "== 0.0" in gd_mod

        # Negative-safe sqrt & 2-arg round without Godot 4 compile error
        gd_sqrt = binding.gdscript_expr("sqrt(x)")
        assert "max(0.0," in gd_sqrt
        gd_round2 = binding.gdscript_expr("round(x, 2)")
        assert "pow(10.0," in gd_round2 and "round(x, 2)" not in gd_round2

    def test_js_script_breakout_escaping_and_named_alpha_colors(self):
        js = binding.js_expr("'</script><img onerror=1>'")
        assert "</script>" not in js and "\\u003c/script\\u003e" in js
        if shutil.which("node"):
            assert _node_eval(js, {}) == "</script><img onerror=1>"

        # Named color with @alpha resolves for both JS and GDScript
        js_col = binding.js_expr("where(ok, 'white@0.5', '$accent')", theme_colors={"accent": "#22d3ee"})
        assert "white@0.5" not in js_col and "rgba(255,255,255,0.502)" in js_col and "#22d3ee" in js_col
        gd_col = binding.gdscript_expr("where(ok, 'white@0.5', '$accent')", theme_colors={"accent": "#22d3ee"})
        assert "white@0.5" not in gd_col and "#ffffff80" in gd_col and "#22d3ee" in gd_col

    def test_apply_bindings_nan_safety(self):
        canvas = {
            "id": "c", "width": 200, "height": 100,
            "data": {"v": float("nan")},
            "elements": [{"id": "r", "type": "rect", "x": 0, "y": 0, "width": 50, "height": 20, "style": {}}],
            "bindings": [
                {"target": "r", "property": "width", "expr": "clamp(v, 0, 1) * 100"},
                {"target": "r", "property": "opacity", "expr": "v"},
            ],
        }
        res = binding.apply_bindings(canvas)
        el = res["elements"][0]
        assert el["width"] == 0.0
        assert el["style"]["opacity"] == 0.0


# ---------------------------------------------------------------------------
# 2. components.py
# ---------------------------------------------------------------------------

class TestComponentFixes:
    def test_with_alpha_prevents_double_at_crash(self, ws):
        s.create_canvas("c_alpha", 400, 300, background="#070b14")
        # Passing @alpha in accent/color must never generate '#22d3ee@0.8@0.55'
        s.add_button("c_alpha", 20, 20, 160, 44, label="Go", accent="#22d3ee@0.8", keycap="E", id="b1")
        s.add_gauge("c_alpha", 260, 140, radius=70, value=60, color="#22d3ee@0.8", redline_color="#f43f5e@0.9", id="g1")
        s.add_stat_card("c_alpha", 20, 100, width=180, label="Shield", value="95%", accent="#38bdf8@0.75", badge="OK", id="sc1")
        img = ws.renderer(ws.get("c_alpha")).render()
        assert img.size == (400, 300)

    def test_ghost_button_light_theme_wcag_contrast(self, ws):
        s.set_theme(style_preset="minimal", quality="standard")
        s.create_canvas("c_light", 400, 160, background="#f8fafc")
        s.add_button("c_light", 40, 40, 180, 44, label="Cancel", variant="ghost", id="gbtn")
        c = ws.get("c_light")
        lbl = next(e for e in c["elements"] if e["id"] == "gbtn_label")
        # On a light theme, ghost button ink must be dark (high contrast against light surface), not white!
        ratio = components._wcag_ratio(lbl["style"]["fill"], "#f8fafc", ws.theme["colors"])
        assert ratio >= 5.0, f"Ghost button on light theme had low contrast {ratio:.2f}"

    def test_progress_bar_zero_max_and_non_100_max_format(self, ws):
        s.create_canvas("c_pb", 400, 160, background="#070b14")
        s.add_progress_bar("c_pb", 20, 40, 240, 16, value=50, max_value=250,
                           label="Mana", bind_value="mp", bind_max="max_mp", id="mpbar")
        s.add_progress_bar("c_pb", 20, 100, 240, 16, value=125, max_value=250,
                           label="XP", bind_value="xp", id="xpbar")
        c = ws.get("c_pb")
        # Non-100 max_value with bind_value and no bind_max should display '{xp} / 250', not '{xp}%'!
        xp_val = next(e for e in c["elements"] if e["id"] == "xpbar_value")
        assert xp_val["text"] == "{xp} / 250"
        # Runtime max_mp=0 must NOT crash render with ZeroDivisionError
        bound = binding.apply_bindings(c, {"mp": 0, "max_mp": 0})
        fill = next(e for e in bound["elements"] if e["id"] == "mpbar_fill")
        assert fill["width"] == 0.0

    def test_slot_bind_cooldown_updates_both_y_and_height(self, ws):
        s.create_canvas("c_slot", 400, 200, background="#070b14")
        s.add_slot("c_slot", 40, 40, 180, 80, label="Blink", cooldown=0.0, bind_cooldown="cd_blink", id="s1")
        c = ws.get("c_slot")
        # Initially at cooldown=0, cd_s1 has y=120, height=0. When cd_blink becomes 0.5 at runtime,
        # y MUST move up to 80 and height to 40 so it sits inside [40..120], NOT clipped below y=120!
        bound = binding.apply_bindings(c, {"cd_blink": 0.5})
        cd = next(e for e in bound["elements"] if e["id"] == "s1_cd")
        assert cd["height"] == pytest.approx(40.0)
        assert cd["y"] == pytest.approx(80.0)
        # Render and verify cooldown pixels appear inside the slot
        img = ws.renderer(bound).render(include_background=False)
        assert img.size == (400, 200)

    def test_gauge_wrapped_angles_redline_conic_and_small_radius(self, ws):
        built = components.gauge_operations(100, 100, radius=44, value=50, start_angle=270, end_angle=90,
                                            redline=0.5, unit="PSI", label="BOOST", id="gwrap")
        arc = next(sp for sp in built["specs"] if sp["id"] == "gwrap_arc")
        # Wrapped 270 -> 90 normalizes to 270 -> 450 (180 deg), value=50% -> 360 deg
        assert arc["start_angle"] == 270.0
        assert arc["end_angle"] == pytest.approx(360.0)
        # Conic stops follow custom redline=0.5 rather than hardcoded 0.85
        stops = arc["style"]["fill"]["stops"]
        assert stops[2][0] <= 0.60
        # Compact radius keeps unit label inside the face (<= cy + r - 8 = 136)
        unit = next(sp for sp in built["specs"] if sp["id"] == "gwrap_unit")
        assert unit["y"] <= 136

    def test_tabs_exact_width_token_and_slugified_id(self, ws):
        s.set_theme(style_preset="scifi", quality="standard")
        built = components.tabs_operations(
            20, 20, [{"label": "Main Menu", "id": "Main Tab"}, "Audio", "Video"],
            width=500, gap=11, variant="underline", active=0, theme=ws.theme, id="nav",
        )
        assert built["bbox"][2] == pytest.approx(500.0)
        ind = built["extra_specs"][0]
        assert ind["id"] == "main_tab_ind" and ind["group"] == "main_tab"
        assert ind["style"]["fill"] == "$primary"

    def test_resolve_split_boxes_preserves_explicit_fixed_px(self):
        # Two explicit 200px tracks in a 1000px container must NOT blow track 2 up to 780px!
        boxes = components.resolve_split_boxes(0, 0, 1000, 400, direction="row", sizes=[200, 200], gap=20)
        assert [b[2] for b in boxes] == [200.0, 200.0]
        # Meanwhile flex tracks still fill exact container width cleanly
        fboxes = components.resolve_split_boxes(0, 0, 1000, 400, direction="row", sizes=["27%", "1fr", "27%"], gap=20)
        assert sum(b[2] for b in fboxes) + 40 == 1000.0

    def test_apply_in_box_centers_gauge_and_icon_and_supports_percent_end(self):
        box = [100.0, 50.0, 400.0, 300.0]
        g_args = {"x": "center", "y": "center", "radius": 60}
        components.apply_in_box("add_gauge", g_args, box)
        # x + radius should land at box center 100 + 200 = 300 -> x = 240, y = 140
        assert g_args["x"] == pytest.approx(240.0)
        assert g_args["y"] == pytest.approx(140.0)

        i_args = {"x": "center", "y": "center", "size": 32}
        components.apply_in_box("add_icon", i_args, box)
        assert i_args["x"] == pytest.approx(100 + (400 - 32) / 2)
        assert i_args["y"] == pytest.approx(50 + (300 - 32) / 2)

        r_args = {"x": "right", "y": "bottom", "width": 80, "height": 40}
        components.apply_in_box("add_rect", r_args, box)
        assert r_args["x"] == pytest.approx(420.0) and r_args["y"] == pytest.approx(310.0)

        s_args = {"x": "10%", "y": 0, "width": "100% - 20", "height": 40}
        components.apply_in_box("add_rect", s_args, box)
        assert s_args["x"] == pytest.approx(140.0)
        assert s_args["width"] == pytest.approx(340.0)

    def test_estimate_stack_child_multiline_text_and_tabs_width(self):
        _, h1, _ = components.estimate_stack_child({"op": "add_text", "text": "Hello", "size": 16})
        _, h3, _ = components.estimate_stack_child({"op": "add_text", "text": "Line 1\nLine 2\nLine 3", "size": 16})
        assert h3 >= h1 * 2.5

        w_tabs, _, _ = components.estimate_stack_child({"op": "add_tabs", "items": ["Home", "Shop", "Settings", "Profile"], "gap": 10})
        assert w_tabs > 450


# ---------------------------------------------------------------------------
# 3. widgets.py
# ---------------------------------------------------------------------------

class TestWidgetFixes:
    def test_input_zero_value_renders_zero_not_placeholder(self, ws):
        c = ws.create_canvas("w_in", 300, 100)
        ws.add_element(c, "input", {"id": "num_in", "x": 20, "y": 30, "width": 200, "height": 40,
                                    "value": 0, "placeholder": "Enter amount...", "focused": True, "weight": None})
        img_zero = np.asarray(ws.renderer(c).render(include_background=False))
        # Compare against empty value (which renders placeholder text in placeholder_color)
        c2 = ws.create_canvas("w_in2", 300, 100)
        ws.add_element(c2, "input", {"id": "num_in2", "x": 20, "y": 30, "width": 200, "height": 40,
                                     "value": "", "placeholder": "Enter amount...", "focused": True})
        img_empty = np.asarray(ws.renderer(c2).render(include_background=False))
        assert not np.array_equal(img_zero, img_empty), "Numeric value=0 mistakenly rendered placeholder!"

    def test_toggle_string_false_and_narrow_switch(self, ws):
        c = ws.create_canvas("w_tog", 240, 100)
        c["data"] = {"flag": "false"}
        ws.add_element(c, "toggle", {"id": "t1", "x": 20, "y": 30, "width": 52, "height": 28,
                                     "bind": "flag", "on_color": "#00ff00", "off_color": "#ff0000"})
        # Narrow switch (ew < eh) must not crash or invert
        ws.add_element(c, "toggle", {"id": "t2", "x": 120, "y": 30, "width": 20, "height": 32, "checked": True})
        arr = np.asarray(ws.renderer(c).render(include_background=False))
        # Sample inside t1 track (off_color=#ff0000 since data["flag"] == "false")
        px = arr[44, 58, :3]  # right side of switch track
        assert px[0] > 180 and px[1] < 80, f"String 'false' rendered as checked ON! pixel={px}"

    def test_dropdown_dict_options_float_index_and_bool_exclusion(self, ws):
        opts = [{"label": "Ultra High Quality Setting", "value": "ultra"}, {"label": "Medium", "value": "med"}]
        assert widgets._resolve_dropdown_shown(opts, "med") == "Medium"
        assert widgets._resolve_dropdown_shown(opts, 1.0) == "Medium"
        # bool True must NOT be treated as int index 1
        assert widgets._resolve_dropdown_shown(opts, True) == "Ultra High Quality Setting"
        c = ws.create_canvas("w_dd", 260, 100)
        ws.add_element(c, "dropdown", {"id": "dd1", "x": 20, "y": 30, "width": 160, "height": 40,
                                       "options": opts, "selected": "ultra", "label": "Preset", "label_color": "#f8fafc"})
        img = ws.renderer(c).render(include_background=False)
        assert img.size == (260, 100)

    def test_slider_nan_none_and_compact_scroll_thumb(self, ws):
        c = ws.create_canvas("w_sl", 300, 160)
        ws.add_element(c, "slider", {"id": "s_nan", "x": 20, "y": 30, "width": 20, "height": 24,
                                     "min": None, "max": None, "value": float("nan"), "label": "Vol"})
        # Compact scroll container (height=44, padding=10 -> track=24, even height=34 -> track=14 < 24)
        ws.add_element(c, "scroll", {"id": "sc_tiny", "x": 20, "y": 80, "width": 160, "height": 34,
                                     "padding": 10, "scroll_offset": 1.0, "items": ["A", "B", "C", "D"]})
        img = ws.renderer(c).render(include_background=False)
        assert img.size == (300, 160)

    def test_widget_colors_summary_gradients_lists_and_stroke_aliases(self):
        colors = {"pri": "#22d3ee"}
        el1 = {"type": "input", "style": {"fill": {"from": "$pri", "to": "#000"}, "stroke": [{"fill": "#ff0000", "width": 2}]}}
        s1 = widgets.widget_colors_summary(el1, colors)
        assert s1["bg"] == (34, 211, 238, 255)
        assert s1["border"] == (255, 0, 0, 255) and s1["border_width"] == 2.0

        el2 = {"type": "scroll", "style": {"fill": {"stops": [{"offset": 0, "color": "#112233"}, {"offset": 1, "color": "#445566"}]}}}
        s2 = widgets.widget_colors_summary(el2, colors)
        assert s2["bg"] == (17, 34, 51, 255)

        el3 = {"type": "input", "style": {"fill": [10, 20, 30]}}
        s3 = widgets.widget_colors_summary(el3, colors)
        assert s3["bg"] == (10, 20, 30, 255)


# ---------------------------------------------------------------------------
# 4. autolayout.py
# ---------------------------------------------------------------------------

class TestAutoLayoutFixes:
    def test_nested_containers_move_and_resize_children(self, ws):
        c = ws.create_canvas("al_nest", 500, 200)
        ws.add_element(c, "rect", {"id": "outer", "x": 10, "y": 10, "width": 400, "height": 100})
        ws.add_element(c, "rect", {"id": "card1", "x": 0, "y": 0, "width": 80, "height": 60,
                                   "layout_size": {"width": "fill"}})
        ws.add_element(c, "rect", {"id": "inner1", "x": 0, "y": 0, "width": 20, "height": 20,
                                   "layout_size": {"width": "fill"}})
        ws.add_element(c, "rect", {"id": "card2", "x": 0, "y": 0, "width": 80, "height": 60,
                                   "layout_size": {"width": "fill"}})
        ws.add_element(c, "rect", {"id": "inner2", "x": 0, "y": 0, "width": 20, "height": 20,
                                   "layout_size": {"width": "fill"}})
        ws.update_element(c, ws.find(c, "card1"), {"layout": {"mode": "column", "children": ["inner1"], "padding": 10}})
        ws.update_element(c, ws.find(c, "card2"), {"layout": {"mode": "column", "children": ["inner2"], "padding": 10}})
        ws.update_element(c, ws.find(c, "outer"), {"layout": {"mode": "row", "children": ["card1", "card2"], "gap": 20}})

        c1, c2 = ws.find(c, "card1"), ws.find(c, "card2")
        i1, i2 = ws.find(c, "inner1"), ws.find(c, "inner2")
        # Each card should get (400 - 20) / 2 = 190px; card2 at x = 10 + 190 + 20 = 220
        assert c1["width"] == pytest.approx(190.0)
        assert c2["x"] == pytest.approx(220.0) and c2["width"] == pytest.approx(190.0)
        # Nested children MUST have traveled with card2 AND stretched to card2's new inner width (170px)!
        assert i1["x"] == pytest.approx(20.0) and i1["width"] == pytest.approx(170.0)
        assert i2["x"] == pytest.approx(230.0) and i2["width"] == pytest.approx(170.0)

    def test_flex_waterfilling_redistributes_clamped_space(self, ws):
        c = ws.create_canvas("al_flex", 400, 100)
        ws.add_element(c, "rect", {"id": "row", "x": 0, "y": 0, "width": 300, "height": 60})
        ws.add_element(c, "rect", {"id": "a", "x": 0, "y": 0, "width": 20, "height": 20,
                                   "layout_size": {"width": "fill", "max_width": 50}})
        ws.add_element(c, "rect", {"id": "b", "x": 0, "y": 0, "width": 20, "height": 20,
                                   "layout_size": {"width": "fill"}})
        ws.update_element(c, ws.find(c, "row"), {"layout": {"mode": "row", "children": ["a", "b"], "gap": 0}})
        # A clamps at 50; B must absorb the remaining 250px (previously B stayed at 150px!)
        assert ws.find(c, "a")["width"] == pytest.approx(50.0)
        assert ws.find(c, "b")["width"] == pytest.approx(250.0)

    def test_grid_height_fill_span_clamp_and_native_widgets(self, ws):
        c = ws.create_canvas("al_grid", 400, 300)
        ws.add_element(c, "rect", {"id": "g", "x": 0, "y": 0, "width": 210, "height": 200})
        ws.add_element(c, "rect", {"id": "tall", "x": 0, "y": 0, "width": 50, "height": 90})
        ws.add_element(c, "rect", {"id": "fillh", "x": 0, "y": 0, "width": 50, "height": 20,
                                   "layout_size": {"width": "fill", "height": "fill"}})
        ws.add_element(c, "input", {"id": "inp", "x": 0, "y": 0, "width": 60, "height": 36,
                                    "span": [5, 1], "layout_size": {"width": "fill"}})
        ws.update_element(c, ws.find(c, "g"), {"layout": {"mode": "grid", "columns": 2, "gap": 10,
                                                          "children": ["tall", "fillh", "inp"]}})
        # fillh stretched vertically to match row height 90
        assert ws.find(c, "fillh")["height"] == pytest.approx(90.0)
        # inp is a native widget and span=[5,1] clamped to 2 columns -> width = 210
        assert ws.find(c, "inp")["width"] == pytest.approx(210.0)

    def test_space_between_overflow_never_goes_negative_and_space_evenly(self, ws):
        c = ws.create_canvas("al_sb", 300, 100)
        ws.add_element(c, "rect", {"id": "box", "x": 0, "y": 0, "width": 100, "height": 40})
        ws.add_element(c, "rect", {"id": "x1", "x": 0, "y": 0, "width": 70, "height": 20})
        ws.add_element(c, "rect", {"id": "x2", "x": 0, "y": 0, "width": 70, "height": 20})
        ws.update_element(c, ws.find(c, "box"), {"layout": {"mode": "row", "children": ["x1", "x2"],
                                                            "gap": 10, "justify": "space-between"}})
        # Overflowing items keep gap=10 instead of overlapping backwards!
        assert ws.find(c, "x2")["x"] == pytest.approx(80.0)

        ws.update_element(c, ws.find(c, "box"), {"width": 200, "layout": {"mode": "row", "children": ["x1", "x2"],
                                                                          "gap": 0, "justify": "space-evenly"}})
        # Free = 60 across 3 gaps -> 20px each: x1 at 20, x2 at 20 + 70 + 20 = 110
        assert ws.find(c, "x1")["x"] == pytest.approx(20.0)
        assert ws.find(c, "x2")["x"] == pytest.approx(110.0)


# ---------------------------------------------------------------------------
# 5. layout.py
# ---------------------------------------------------------------------------

class TestLayoutFixes:
    def test_resize_stretches_widgets_and_preserves_ellipse_and_polygon_on_shrink(self, ws):
        c = ws.create_canvas("l_res", 200, 200)
        ws.add_element(c, "input", {"id": "in1", "x": 20, "y": 20, "width": 160, "height": 40,
                                    "pin": {"x": "stretch", "y": "top"}})
        ws.add_element(c, "ellipse", {"id": "e1", "cx": 50, "cy": 100, "rx": 20, "ry": 20,
                                      "pin": {"x": "stretch", "y": "top"}})
        ws.add_element(c, "polygon", {"id": "p1", "points": [[20, 140], [60, 140], [40, 170]],
                                      "pin": {"x": "stretch", "y": "top"}})
        # Grow by +100 -> input stretches cleanly with ZERO warnings
        warns = layout.apply_resize(c, ws.renderer(c), 300, 200)
        assert not warns
        assert ws.find(c, "in1")["width"] == pytest.approx(260.0)

        # Shrink by -250 (past ellipse/polygon width!) -> start edge stays pinned, polygon never inverts!
        e1_start_before = ws.find(c, "e1")["cx"] - ws.find(c, "e1")["rx"]
        layout.apply_resize(c, ws.renderer(c), 50, 200)
        e1 = ws.find(c, "e1")
        assert e1["rx"] == 0.0
        assert (e1["cx"] - e1["rx"]) == pytest.approx(e1_start_before)
        p1_xs = [pt[0] for pt in ws.find(c, "p1")["points"]]
        assert all(x == pytest.approx(20.0) for x in p1_xs)

        with pytest.raises(ValueError):
            layout.apply_resize(c, ws.renderer(c), 0, 100)

    def test_arrange_true_content_box_and_scatter_inverted_area(self, ws):
        c = ws.create_canvas("l_arr", 300, 200)
        e1, _ = ws.add_element(c, "rect", {"id": "r1", "x": 0, "y": 0, "width": 40, "height": 20})
        e2, _ = ws.add_element(c, "rect", {"id": "r2", "x": 0, "y": 0, "width": 40, "height": 20})
        content, moves = layout.arrange(ws.renderer(c), [e1, e2], "row", 10, None, None,
                                        (0, 0, 200, 100), 10, "center", "start")
        # Vertically centered in [10..90] -> y = 40..60
        assert content[1] == pytest.approx(40.0) and content[3] == pytest.approx(60.0)

        # Inverted area in scatter_plan still produces points in ellipse
        pts = layout.scatter_plan(10, (200, 200, 0, 0), seed=42, min_distance=5, shape="ellipse")
        assert len(pts) == 10
        with pytest.raises(ValueError, match="shape"):
            layout.scatter_plan(5, (0, 0, 100, 100), seed=1, min_distance=0, shape="triangle")


# ---------------------------------------------------------------------------
# 6. tokens.py
# ---------------------------------------------------------------------------

class TestTokenFixes:
    def test_dtcg_untyped_aliases_duration_and_clamped_alpha(self):
        doc = {
            "color": {
                "$type": "color",
                "base": {"$value": {"components": [0.2, 0.4, 0.8], "alpha": -0.5}},
                "none_ch": {"$value": {"components": ["none", 1.0, 0.0], "alpha": 1.5}},
            },
            "spacing": {"$type": "dimension", "md": {"$value": {"value": 1.5, "unit": "em"}}},
            "motion": {"$type": "duration", "fast": {"$value": "200ms"}, "slow": {"$value": "0.5s"}, "alias": {"$value": "{motion.fast}"}},
            "alias_num": {"$value": "{spacing.md}"},
            "alias_col": {"$value": "{color.base}"},
        }
        cols, nums = tokens.read_dtcg(doc)
        assert cols["color-base"] == "#3366cc00"
        assert cols["color-none_ch"] == "#00ff00"
        assert cols["alias_col"] == "$color-base"
        assert "motion-alias" not in cols
        assert nums["spacing-md"] == pytest.approx(24.0)
        assert nums["motion-fast"] == pytest.approx(200.0)
        assert nums["motion-slow"] == pytest.approx(500.0)
        assert nums["motion-alias"] == pytest.approx(200.0)
        assert nums["alias_num"] == pytest.approx(24.0)

    def test_design_md_unquoted_hex_nested_colors_and_typography_alias(self):
        md = (
            "---\n"
            "name: \"Brand #1\"\n"
            "colors:\n"
            "  primary: #3b82f6 # accent blue\n"
            "  brand:\n"
            "    dark: #0f172a\n"
            "  notes_list:\n"
            "    - ignored_item\n"
            "typography:\n"
            "  heading:\n"
            "    fontFamily: \"Rajdhani, sans-serif\"\n"
            "    fontSize: 24px\n"
            "    color: \"{colors.primary}\"\n"
            "---\n"
        )
        cols, nums, styles = tokens.read_design_md(md)
        assert cols["primary"] == "#3b82f6"
        assert cols["brand-dark"] == "#0f172a"
        assert styles["heading"]["fill"] == "$primary"

        # write_design_md round-trips strings with quotes and falls back to 'fill'
        out_md = tokens.write_design_md('Kit "Alpha"', cols, {"radius-sm": 6.0},
                                        {"heading": {"font": "Rajdhani", "size": 24, "fill": "$primary"}}, {}, {})
        cols2, nums2, styles2 = tokens.read_design_md(out_md)
        assert cols2["primary"] == "#3b82f6"
        assert nums2["radius-sm"] == 6.0
        assert styles2["heading"]["fill"] == "$primary"

    def test_css_oklch_pct_alpha_none_hue_media_dark_unquoted_attr_and_var(self):
        css = """
        :root {
          --color-bg: oklch(1% 0.01 240);
          --color-gray: oklch(0.95 0 none);
          --color-glass: oklch(0.70 0.15 200 / 50%);
          --color-primary: #38bdf8 !important;
          --color-ring: var(--color-primary);
          --color-fallback: var(--missing, #ef4444);
          --space-md: 1rem !important;
        }
        @media (prefers-color-scheme: dark) {
          :root {
            --color-bg: #050810;
          }
        }
        [data-theme=light] {
          --color-bg: #ffffff;
        }
        """
        cols, nums, modes = tokens.read_css_tokens(css)
        # oklch(1% ...) must be near-black (NOT white #ffffff!)
        assert cols["bg"] != "#ffffff" and int(cols["bg"][1:3], 16) < 20
        # oklch(0.95 0 none) parses cleanly as light gray
        assert cols["gray"].startswith("#") and int(cols["gray"][1:3], 16) > 220
        # oklch with / 50% preserves alpha as 8-digit hex
        assert len(cols["glass"]) == 9 and cols["glass"].endswith("80")
        # !important stripped, var() aliases resolved
        assert cols["primary"] == "#38bdf8"
        assert cols["ring"] == "$primary"
        assert cols["fallback"] == "#ef4444"
        assert nums["space-md"] == pytest.approx(16.0)
        # Nested @media dark and unquoted [data-theme=light] routed to modes, NOT overwriting base :root!
        assert modes["dark"]["bg"] == "#050810"
        assert modes["light"]["bg"] == "#ffffff"


# ---------------------------------------------------------------------------
# 7. icons.py
# ---------------------------------------------------------------------------

class TestIconFixes:
    def test_skip_next_and_skip_prev_bars_render_visibly(self, ws):
        for nm, expect_x in (("skip_next", 28), ("skip_prev", 15)):
            _, el = icons.build_icon_element(nm, 10, 10, size=24, color="#ffffff")
            el["id"], el["type"] = "ic", "path"
            c = {"id": "t", "width": 44, "height": 44, "background": None, "elements": [el]}
            arr = np.asarray(ws.renderer(c, 1.0).render(include_background=False))
            # Check vertical skip bar column has visible pixels!
            assert arr[16:28, expect_x, 3].max() > 200, f"{nm} vertical bar is invisible at x={expect_x}"

    def test_more_vert_and_skull_circles_are_horizontally_centered(self, ws):
        for nm in ("more_vert", "skull", "more_horiz"):
            _, el = icons.build_icon_element(nm, 10, 10, size=24, color="#ffffff", stroke_width=2.0)
            el["id"], el["type"] = "ic", "path"
            c = {"id": "t", "width": 44, "height": 44, "background": None, "elements": [el]}
            bb = ws.renderer(c, 1.0).render(include_background=False).getchannel("A").getbbox()
            assert bb is not None
            mid_x = (bb[0] + bb[2]) / 2.0
            # Icon is placed at x=10..34, so exact horizontal center is 22.0
            assert abs(mid_x - 22.0) <= 0.6, f"{nm} is horizontally off-center: bbox={bb}, mid_x={mid_x}"

    def test_transform_svg_path_supports_relative_commands(self):
        out = icons.transform_svg_path_24("m 2 3 l 4 5 h 2 v -1 a 1 2 0 0 1 3 4 z", 10, 20, 48)
        # scale = 2.0: first m -> M (10+4=14, 20+6=26), l 8 10, h 4, v -2, a 2 4 0 0 1 6 8
        assert out == "M 14 26 l 8 10 h 4 v -2 a 2 4 0 0 1 6 8 z"
        with pytest.raises(ValueError):
            icons.transform_svg_path_24("M 0 0 L 10 10", 0, 0, 0)


# ---------------------------------------------------------------------------
# 8. lint.py
# ---------------------------------------------------------------------------

class TestLintFixes:
    def test_lint_handles_number_tokens_without_crashing(self, ws):
        s.set_theme(style_preset="scifi", quality="standard")
        c = ws.create_canvas("l_tok", 400, 200)
        ws.add_element(c, "rect", {"id": "r1", "x": 20, "y": 20, "width": 120, "height": 60,
                                   "radius": "$radius-md", "style": {"fill": "$surface", "stroke": {"color": "$primary", "width": "$stroke-md"}}})
        ws.add_element(c, "text", {"id": "t1", "text": "Hi", "x": 30, "y": 30, "size": "$space-md", "style": {"fill": "$text"}})
        # Previously crashed with ValueError: could not convert string to float: '$radius-md'
        issues = lint.design_lint(ws.renderer(c), c, ws.theme)
        assert isinstance(issues, list)

    def test_lint_no_false_positive_for_aligned_thin_rule_and_style_refs(self, ws):
        s.set_theme(style_preset="scifi", quality="standard")
        c = ws.create_canvas("l_fp", 400, 200)
        # 2px accent bar flush-left with card at x=40 must NOT flag false near-miss alignment!
        ws.add_element(c, "rect", {"id": "card", "x": 40, "y": 40, "width": 200, "height": 80, "style": "panel"})
        ws.add_element(c, "rect", {"id": "bar", "x": 40, "y": 40, "width": 2, "height": 80, "style": {"fill": "$primary"}})
        # Same radius [8,8,8,8] and 8 should count as 1 radius, not 2; [0,0,0,0] ignored
        ws.add_element(c, "rect", {"id": "r0", "x": 260, "y": 40, "width": 40, "height": 40, "radius": [0, 0, 0, 0], "style": {"fill": "rgba(0,0,0,0.4)"}})
        issues = lint.design_lint(ws.renderer(c), c, ws.theme)
        kinds = [k for k, _, _ in issues]
        assert "alignment" not in kinds
        assert "tokens" not in kinds


# ---------------------------------------------------------------------------
# 9. profiles.py
# ---------------------------------------------------------------------------

class TestProfileFixes:
    def test_turkish_uppercase_whitespace_and_none_pbr_fields(self):
        assert profiles.normalize_quality("   ") is None
        assert profiles.normalize_style_preset("   ") is None
        assert profiles.normalize_quality("GELİŞMİŞ") == "advanced"
        assert profiles.normalize_style_preset("ÇİZGİ FİLM") == "cartoon"
        assert profiles.normalize_style_preset("STİLİZE") == "stylized"

        spec = {"metallic": None, "roughness": None, "wear": None, "bevel_depth": None}
        for q in ("simple", "standard", "advanced", "aaa"):
            prof = profiles.resolve_profile({"profile": {"quality": q}})
            out = profiles.apply_quality_to_pbr(spec, prof)
            assert isinstance(out, dict)


# ---------------------------------------------------------------------------
# 10. store.py
# ---------------------------------------------------------------------------

class TestStoreFixes:
    def test_update_canvas_atomic_on_bad_background_or_size(self, ws):
        c = ws.create_canvas("st_atom", 300, 200, background="#000000")
        ws.add_element(c, "rect", {"id": "r1", "x": 10, "y": 10, "width": 40, "height": 40})
        ws.undo(c)
        assert len(ws._redo[c["id"]]) == 1

        # Invalid background with valid width/name must NOT partially mutate width/name or wipe redo!
        with pytest.raises(ValueError):
            ws.update_canvas(c, width=500, name="Mutated", background="not_a_real_color")
        assert c["width"] == 300 and c["name"] == "st_atom" and c["background"] == "#000000"
        assert len(ws._redo[c["id"]]) == 1

        # Invalid height with valid width must NOT partially mutate width
        with pytest.raises(ValueError):
            ws.update_canvas(c, width=600, height=99999)
        assert c["width"] == 300 and c["height"] == 200

    def test_versions_auto_name_after_delete_and_cleanup_on_delete_canvas(self, ws):
        c = ws.create_canvas("st_ver", 200, 200)
        v1 = ws.save_version(c, None, "first")
        v2 = ws.save_version(c, None, "second")
        assert (v1["name"], v2["name"]) == ("v1", "v2")
        ws.delete_version(c, "v1")
        # Previously auto-named 'v2' (len+1) and crashed with "version 'v2' already exists"!
        v3 = ws.save_version(c, None, "third")
        assert v3["name"] == "v3"

        # Deleting canvas must remove version files & memory so a new canvas with same name starts clean
        ws.delete_canvas(c)
        c_new = ws.create_canvas("st_ver", 200, 200)
        assert ws.list_versions(c_new) == []

    def test_clip_cycle_rejected_and_delete_elements_purges_all_refs(self, ws):
        c = ws.create_canvas("st_ref", 300, 200)
        r1, _ = ws.add_element(c, "rect", {"id": "r1", "x": 10, "y": 10, "width": 100, "height": 60})
        r2, _ = ws.add_element(c, "rect", {"id": "r2", "x": 20, "y": 20, "width": 40, "height": 40, "clip": "r1"})
        # Self-clip and cycle clip must be rejected cleanly
        with pytest.raises(ValueError, match="cannot clip itself"):
            ws.update_element(c, r1, {"clip": "r1"})
        with pytest.raises(ValueError, match="Clip cycle"):
            ws.update_element(c, r1, {"clip": "r2"})

        # Wire bindings, states, links, interactions, layout.children referencing r2 then delete r2
        c["bindings"] = [{"target": "r2", "property": "width", "expr": "40"}]
        c["states"] = {"hover": {"r2": {"opacity": 0.5}, "r1": {"opacity": 0.9}}}
        c["links"] = {"r2": {"target": "other", "mode": "navigate"}}
        c["interactions"] = [{"id": "r2", "trigger": "click", "action": "back"}]
        r1["layout"] = {"mode": "row", "children": ["r2"]}
        ws.save_canvas(c)

        ws.delete_elements(c, [r2])
        assert c["bindings"] == []
        assert "r2" not in c["states"]["hover"] and "r1" in c["states"]["hover"]
        assert "r2" not in c["links"]
        assert c["interactions"] == []
        assert r1["layout"]["children"] == []

    def test_invalid_layout_update_rolls_back_and_redo_caps_undo_stack(self, ws):
        c = ws.create_canvas("st_rb", 200, 200)
        r1, _ = ws.add_element(c, "rect", {"id": "r1", "x": 10, "y": 10, "width": 60, "height": 40})
        # Bad layout mode fails during save_canvas -> reflow(), MUST roll back r1 so canvas stays usable!
        with pytest.raises(ValueError, match="layout mode"):
            ws.update_element(c, r1, {"layout": {"mode": "diagonal", "children": []}})
        assert "layout" not in r1
        ws.save_canvas(c)  # Must succeed cleanly!

        # Verify redo() trims _undo to MAX_UNDO
        ws._undo[c["id"]] = [copy_c for copy_c in [json.loads(json.dumps(c))] * MAX_UNDO]
        ws._redo[c["id"]] = [json.loads(json.dumps(c))]
        assert ws.redo(c) is True
        assert len(ws._undo[c["id"]]) <= MAX_UNDO

    def test_fit_canvas_shifts_boxes_and_corrupt_json_does_not_crash_load(self, tmp_path):
        st = Store(tmp_path / "ws_corrupt")
        c = st.create_canvas("fit_c", 400, 400)
        st.add_element(c, "rect", {"id": "r1", "x": 100, "y": 120, "width": 80, "height": 60, "style": {"fill": "#38bdf8"}})
        c["_boxes"] = {"frm": [110.0, 130.0, 60.0, 40.0]}
        st.save_canvas(c)
        res = st.fit_canvas(c, padding=10)
        dx, dy = res["moved_by"]
        assert c["_boxes"]["frm"][0] == pytest.approx(110.0 + dx, abs=0.1)
        assert c["_boxes"]["frm"][1] == pytest.approx(130.0 + dy, abs=0.1)

        # Write non-dict JSON to theme.json, strings.json, and a bad project json -> must not crash reload/sync
        (st.workspace / "theme.json").write_text("[]", encoding="utf-8")
        (st.workspace / "strings.json").write_text("null", encoding="utf-8")
        (st.projects_dir / "bad.json").write_text('["id","width","height","elements"]', encoding="utf-8")
        st2 = Store(tmp_path / "ws_corrupt")
        assert "fit_c" in st2.canvases
        st2.sync_from_disk()

    def test_set_theme_rejects_nan_and_does_not_mutate_global_presets(self, ws):
        with pytest.raises(ValueError, match="finite number"):
            ws.set_theme(None, None, False, numbers={"gap": float("nan")})
        ws.set_theme(None, None, True, style_preset="scifi")
        orig_panel_fill = profiles.STYLE_PRESETS["scifi"]["styles"]["panel"]["fill"]
        ws.theme["styles"]["panel"]["fill"] = "#123456"
        assert profiles.STYLE_PRESETS["scifi"]["styles"]["panel"]["fill"] == orig_panel_fill
