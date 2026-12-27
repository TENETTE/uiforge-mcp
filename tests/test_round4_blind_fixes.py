"""Regression tests for all 14 Round-4 Blind AI Game-UI Test bugs & default shrunk MCP schemas."""

from __future__ import annotations

import json
import re
import zipfile

import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import server as s
from uiforge_mcp import tools_delivery as td
from uiforge_mcp.render import parse_anchor
from uiforge_mcp.store import Store


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("UIFORGE_MCP_DIR", str(tmp_path))
    s.set_store(Store(tmp_path))
    s.set_export_sandbox(False)
    s.configure_server("full")
    yield tmp_path
    s.set_store(None)
    s.configure_server("full")


def test_01_default_shrunk_mcp_schemas_preserve_all_params(ws):
    st = s.tool_stats()
    assert st["compact"] is True
    assert st["registered_tools"] >= 108
    # Default shrunk schema is dramatically smaller than raw verbose (~41K tokens)
    assert st["estimated_tokens"] < 21000
    # Ensure parameter literally named "title" on add_frame was NOT stripped
    frame_params = s.mcp._tool_manager._tools["add_frame"].parameters
    assert "title" in frame_params["properties"]
    assert "title" not in frame_params["properties"]["canvas"]
    assert "additionalProperties" not in json.dumps(frame_params)


def test_02_react_tsx_custom_css_props_cast_as_cssproperties(ws, tmp_path):
    s.create_canvas("opt_scr", 600, 320, background="#111827")
    s.add_slider("opt_scr", 40, 80, width=300, value=75, label="Volume", bind="vol", fill_color="#f59e0b", id="sl_vol")
    s.add_toggle("opt_scr", 40, 150, checked=True, variant="switch", label="Shake", bind="shake", id="tg_shk")
    out = tmp_path / "react_out"
    s.export_react(["opt_scr"], str(out), css="tailwind", typescript=True, scaffold=True)
    tsx = (out / "src" / "OptScr.tsx").read_text(encoding="utf-8")
    assert "type CSSProperties" in tsx
    assert "as CSSProperties" in tsx
    # No uncast CSS custom property style object
    for m in re.finditer(r'style=\{\{[^}]*"--[^}]*\}\}', tsx):
        raise AssertionError(f"Uncast CSS custom property found in TSX: {m.group(0)}")


def test_03_web_cooldown_side_stroke_rect_stays_live_css_div(ws, tmp_path):
    s.create_canvas("hud_cd", 400, 200, background="#0f172a")
    s.add_slot("hud_cd", 40, 40, width=100, height=100, layout="square", label="Slash",
               icon="sword", keycap="1", cooldown=0.0, bind_cooldown="cd_slash", id="slot_1")
    out = tmp_path / "web_cd"
    s.export_web(["hud_cd"], str(out), single_file=True)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<div class="el box" id="slot_1_cd"' in html
    assert '<img class="el" id="slot_1_cd"' not in html
    assert "border-top:" in html


def test_04_godot_color_rect_cooldown_pivot_delta_rot_links_and_uimanager_sync(ws, tmp_path):
    s.set_theme(style_preset="dark_fantasy", quality="standard")
    s.create_canvas("hud", 640, 360, background="#0d0a0c")
    s.add_progress_bar("hud", 30, 60, width=200, height=18, value=75, max_value=100,
                       label="HP", color="#dc2626", low_color="#ff3b30", bind_value="hp", bind_max="100", id="hp_bar")
    s.add_gauge("hud", cx=480, cy=200, radius=75, value=68, style="semi", unit="RAGE", bind_value="rage", id="rage_g")
    s.add_slot("hud", 30, 120, width=100, height=100, layout="square", label="Slash",
               cooldown=0.0, bind_cooldown="cd_slash", id="slot_1")
    s.add_button("hud", 30, 260, width=180, height=44, label="Settings", link="settings", id="btn_go")

    s.create_canvas("settings", 640, 360, background="#0d0a0c")
    s.add_button("settings", 40, 260, width=180, height=44, label="Back", link="hud", id="btn_back")

    out = tmp_path / "godot_proj"
    s.export_project(["hud", "settings"], engine="godot", out_dir=str(out))

    hud_tscn = (out / "screens" / "hud" / "hud.tscn").read_text(encoding="utf-8")
    hud_gd = (out / "screens" / "hud" / "hud_controller.gd").read_text(encoding="utf-8")
    set_gd = (out / "screens" / "settings" / "settings_controller.gd").read_text(encoding="utf-8")
    mgr_gd = (out / "UIManager.gd").read_text(encoding="utf-8")

    # 1. Zero-height cooldown rect exists in .tscn as native ColorRect
    assert '[node name="slot_1_cd" type="ColorRect"' in hud_tscn
    # 2. Color-bound progress bar fill is native ColorRect & controller sets .color directly
    assert '[node name="hp_bar_fill" type="ColorRect"' in hud_tscn
    assert "if b_hp_bar_fill is ColorRect: b_hp_bar_fill.color = Color.html(" in hud_gd
    # 3. Gauge needle has pivot_offset in .tscn and subtracts baked base rotation in controller
    assert "pivot_offset = Vector2(" in hud_tscn
    assert re.search(r"b_rage_g_needle\.rotation_degrees = float\(.+\) - 302\.4", hud_gd)
    # 4. canvas.links (add_button(link=...)) are wired to click navigation handlers
    assert "btn_back" in set_gd and '"target": "hud"' in set_gd
    assert "btn_go" in hud_gd and '"target": "settings"' in hud_gd
    # 5. UIManager.gd persists active screen data back into shared_data before freeing
    assert "shared_data.merge(_active.data, true)" in mgr_gd


def test_05_wpf_button_wraps_full_tab_bg_and_wires_links(ws, tmp_path):
    s.create_canvas("scr_a", 640, 360, background="#111827")
    s.add_tabs("scr_a", 20, 20, items=[
        {"label": "Combat", "icon": "sword", "link": "scr_b"},
        {"label": "Settings", "icon": "settings"},
    ], active=1, id="nav_tabs")
    s.add_button("scr_a", 40, 260, width=180, height=44, label="Return", link="scr_b", id="btn_ret")
    out = tmp_path / "wpf_out"
    s.export_screen("scr_a", engine="wpf", out_dir=str(out))
    xaml = (out / "ScrA.xaml").read_text(encoding="utf-8")
    vm = (out / "ScrAViewModel.cs").read_text(encoding="utf-8")
    # Button must wrap nav_tabs_0_bg (wide tab bg), NOT tiny icon node
    assert '<Image x:Name="nav_tabs_0_bg"' in xaml
    m_btn = re.search(r'<Button[^>]*Width="([\d.]+)"[^>]*Command="\{Binding NavTabs0Command\}"[^>]*>\s*<Image x:Name="nav_tabs_0_bg"', xaml)
    assert m_btn is not None and float(m_btn.group(1)) > 80.0
    # Canvas link on btn_ret gets a command in ViewModel and Button wrapper in XAML
    assert "BtnRet" in vm and 'NavigateRequested?.Invoke("scr_b"' in vm


def test_06_pbr_maps_apply_3d_layer_perspective_matching_beauty(ws, tmp_path):
    s.create_canvas("pbr3d", 480, 360, background="#000000@0")
    s.create_layer("pbr3d", "tilted", style={"perspective": {"rotate_y": -24, "rotate_x": 8, "fov": 60, "visor_curve": 0}})
    s.add_frame("pbr3d", 140, 60, 220, 220, preset="medieval_iron", material="iron", title="MAP", id_prefix="mm", layer="tilted")
    out = tmp_path / "pbr_out"
    td.export_pbr_maps("pbr3d", out_dir=str(out), engine="godot")
    beauty = np.asarray(Image.open(out / "pbr3d_beauty.png").convert("RGBA"))
    albedo = np.asarray(Image.open(out / "pbr3d_albedo.png").convert("RGBA"))
    normal = np.asarray(Image.open(out / "pbr3d_normal.png").convert("RGB"))
    # Compare perspective silhouette bounding boxes between beauty, albedo, and non-flat normal pixels
    b_alpha = beauty[:, :, 3] > 20
    a_alpha = albedo[:, :, 3] > 20
    n_nonflat = (np.abs(normal.astype(int) - np.array([128, 128, 255])).sum(axis=-1)) > 12
    assert a_alpha.sum() > 5000 and n_nonflat.sum() > 2000
    # Normal map non-flat pixels must overlap tilted albedo silhouette, NOT flat unrotated edges outside it!
    overlap_ratio = (n_nonflat & a_alpha).sum() / max(1, n_nonflat.sum())
    assert overlap_ratio > 0.90
    # Perspective tilt narrows right edge relative to left edge on albedo just like beauty
    b_cols = np.where(b_alpha.any(axis=0))[0]
    a_cols = np.where(a_alpha.any(axis=0))[0]
    assert abs(int(b_cols[0]) - int(a_cols[0])) <= 18
    assert abs(int(b_cols[-1]) - int(a_cols[-1])) <= 18


def test_07_dotlottie_state_machine_ignores_unrelated_ui_interactions(ws, tmp_path):
    s.create_canvas("anim_hud", 320, 180, background="#0f172a")
    s.create_canvas("other", 320, 180, background="#0f172a")
    s.add_rect("anim_hud", 20, 20, 100, 40, fill="#38bdf8", id="box1")
    s.create_animation("anim_hud", "intro", 0.5, loop=False)
    s.set_keyframes("anim_hud", "intro", "box1", "opacity", [[0, 0], [0.5, 1]])
    s.create_animation("anim_hud", "idle", 1.0, loop=True)
    s.set_keyframes("anim_hud", "idle", "box1", "dy", [[0, 0], [0.5, -4], [1.0, 0]])
    # Unrelated non-animation interactions (set_data, navigate, toggle_state)
    s.set_state("anim_hud", "selected", "box1", {"style": {"opacity": 0.8}})
    s.set_interaction("anim_hud", "box1", "click", "set_data", data={"hp": 50})
    s.set_interaction("anim_hud", "box1", "click", "toggle_state", state="selected")
    s.set_interaction("anim_hud", "box1", "click", "navigate", target="other")
    # Real animation chaining interaction
    s.set_interaction("anim_hud", "canvas", "end:intro", "play", animation="idle")

    out = tmp_path / "hud.lottie"
    s.export_animation("anim_hud", animation="all", format="dotlottie", path=str(out))
    with zipfile.ZipFile(out) as zf:
        sm = json.loads(zf.read("s/anim_hud_sm.json").decode("utf-8"))
    # Must NOT have bogus is_idle_0 / is_idle_1 / is_idle_2 toggle inputs from set_data/toggle_state/navigate!
    in_names = [i["name"] for i in sm.get("inputs", [])]
    assert not any(nm.startswith("is_idle_") for nm in in_names), f"Bogus state machine inputs: {in_names}"
    assert "done_intro" in in_names


def test_08_widget_label_color_scroll_theme_badge_and_external_label_wcag(ws):
    s.set_theme(colors={"bg": "#0d0a0c", "accent": "#e5a33e", "primary": "#d8a44a", "text": "#f7f0e2"})
    s.create_canvas("parch", 600, 400, background="#e8dcc4")
    # Input with pale default label on bright parchment MUST be flagged by review_canvas!
    s.add_input("parch", 40, 60, width=240, height=40, value="Valerius", label="Hero Name",
                text_color="#f8fafc", style={"fill": "#1c1410"}, id="inp_bad")
    rep_bad = s.review_canvas("parch")
    assert any(i["check"] == "contrast" and "inp_bad" in i.get("ids", []) and "external label" in i["message"]
               for i in rep_bad["issues"])

    # Setting explicit dark label_color fixes external label contrast cleanly!
    s.update_element("parch", "inp_bad", {"label_color": "#2a1b10"})
    s.add_dropdown("parch", 320, 60, width=220, height=40, options=["Ultra", "High"],
                   label="Quality", label_color="#2a1b10", text_color="#f8fafc", style={"fill": "#1c1410"}, id="dd_ok")
    s.add_scroll("parch", 40, 140, width=500, height=200,
                 items=[{"title": "Slash", "subtitle": "Primary", "badge": "KEY 1"}], id="sc_list")
    rep_ok = s.review_canvas("parch")
    assert not any(i["check"] == "contrast" and "inp_bad" in i.get("ids", []) for i in rep_ok["issues"])
    assert not any(i["check"] == "contrast" and "dd_ok" in i.get("ids", []) for i in rep_ok["issues"])

    # Verify scroll badge renders with theme accent gold (#e5a33e), NOT hardcoded cyan (#38bdf8)!
    img = np.asarray(s.store().renderer(s.store().get("parch")).render())
    # Sample right side of first scroll item row where "KEY 1" badge sits
    badge_patch = img[150:190, 440:525, :3]
    # Gold accent has R > B, whereas cyan (#38bdf8) has B >> R
    bright = badge_patch[badge_patch.max(axis=-1) > 150]
    assert len(bright) > 0 and float(bright[:, 0].mean()) > float(bright[:, 2].mean())


def test_09_compact_stat_card_subvalue_stack_hug_gauge_iron_anchor_and_boolean_layer(ws):
    # 1. Single-word anchors map intuitively to centered edges
    assert parse_anchor("top") == ("center", "top")
    assert parse_anchor("bottom") == ("center", "bottom")
    assert parse_anchor("left") == ("left", "middle")
    assert parse_anchor("right") == ("right", "middle")

    s.set_theme(style_preset="dark_fantasy", quality="standard")
    s.create_canvas("misc", 800, 480, background="#0d0a0c")
    s.create_layer("misc", "crest_layer")
    # 2. Compact stat_card with subvalue inside row add_stack hugs content without width=140 crush!
    s.batch("misc", [
        {"op": "add_stack", "x": 20, "y": 20, "direction": "row", "gap": 12, "children": [
            {"op": "add_stat_card", "id": "pill_gold", "compact": True, "icon": "coin",
             "label": "GOLD", "value": "14,820", "subvalue": "+240"},
            {"op": "add_stat_card", "id": "pill_lv", "compact": True, "icon": "crown",
             "label": "LEVEL", "value": "LV 42"},
        ]},
        # 3. Compact semi gauge thins tick labels so adjacent numbers don't collide
        {"op": "add_gauge", "id": "sm_g", "cx": 140, "cy": 220, "radius": 52, "value": 68, "style": "semi", "ticks": 4},
        # 4. medieval_iron frame renders dark title plate behind title for WCAG AA contrast
        {"op": "add_frame", "id_prefix": "iron_f", "x": 260, "y": 110, "width": 260, "height": 220,
         "preset": "medieval_iron", "title": "SANCTUM"},
        # 5. boolean_elements accepts explicit layer parameter
        {"op": "add_polygon", "id": "b_outer", "cx": 640, "cy": 200, "radius": 32, "sides": 6, "fill": "#d8a44a"},
        {"op": "add_ellipse", "id": "b_inner", "cx": 640, "cy": 200, "rx": 12, "ry": 12, "fill": "#000000"},
        {"op": "boolean_elements", "id": "b_crest", "ids": ["b_outer", "b_inner"], "operation": "subtract", "layer": "crest_layer"},
    ])
    c = s.store().get("misc")
    by_id = {e["id"]: e for e in c["elements"]}
    assert "pill_gold_sub" in by_id
    assert by_id["pill_gold_bg"]["width"] > 180
    assert by_id["pill_lv_bg"]["x"] >= by_id["pill_gold_bg"]["x"] + by_id["pill_gold_bg"]["width"] + 10
    assert "iron_f_title_plate" in by_id
    assert by_id["b_crest"]["layer"] == "crest_layer"
    # Verify medieval_iron title passes WCAG review cleanly
    rep = s.review_canvas("misc")
    assert not any(i["check"] == "contrast" and "iron_f_title" in i.get("ids", []) for i in rep["issues"])
