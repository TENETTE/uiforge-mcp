"""Regression tests for all 11 Round-3 blind-AI bug fixes & papercuts (v0.17.1):
1. export_react(..., css="tailwind", scaffold=True) wires Tailwind v4 (@tailwindcss/vite + @import "tailwindcss")
   + stateTargets in uiforge-runtime.d.ts + src/ paths + safe TS prop keys.
2. export_project(engine="godot") attaches *_controller.gd to .tscn root, binds group: clicks to largest hitbox
   (not tiny icon), and deduplicates shared fonts without copying .ttf into each screens/<id>/.
3. add_stack accurately measures nested add_grid height (including widget label headroom) with zero overlap.
4. add_progress_bar(bind_max="100") treats numeric bind_max as literal max without polluting canvas.data,
   and set_binding(data={bad_key: None}) cleanly deletes legacy/non-identifier keys.
5. batch boolean_elements accepts "operation", "op_type", and "boolean_op" aliases.
6. add_gauge(style="semi") places value & unit cleanly below the hub with zero collision; radial ticks clean.
7. Small text / add_scroll subtitles never clip trailing glyphs at any scale (0.3x..2x).
8. add_stat_card preserves {placeholder} case in label and renders subvalue on a dedicated muted secondary line.
9. Built-in composites pass WCAG AA out-of-the-box (including danger buttons & dark theme muted tokens)
   and emit live $token references without token-lint noise.
10. qa_screen(check_pseudo_long=True) skips hardware keycaps (no_l10n=True); add_slot renders keycap+badge,
    sublabel in square layout, and cooldown behind text; narrow add_button(width=112) avoids label/keycap overlap.
11. P2: export_theme("css") deduplicates normalized CSS vars; add_split snaps to integer pixels (no subpixel warn);
    batch compact mode strips cumulative data/bindings bloat; single_file HTML & SVG auto-compress heavy PBR rasters.
"""

from __future__ import annotations

import json

import pytest

from uiforge_mcp import server as s, tools_delivery as td
from uiforge_mcp.store import Store


@pytest.fixture()
def ws(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    yield tmp_path
    s.set_store(None)


def test_01_react_tailwind_scaffold_dts_and_paths(ws, tmp_path):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("hud_tw", 960, 540, background="#070b14")
    s.add_button("hud_tw", 40, 40, 180, 44, label="Launch", id="btn_go")
    # Also ensure even if a canvas had a legacy non-identifier data key, TS props stay syntactically valid
    c = s.store().get("hud_tw")
    c.setdefault("data", {})["hp"] = 85
    c["data"]["100"] = 100
    s.store().save_canvas(c)

    out = tmp_path / "react_tw"
    res = s.export_react(["hud_tw"], out_dir=str(out), css="tailwind", typescript=True, scaffold=True)

    pkg = json.loads((out / "package.json").read_text(encoding="utf-8"))
    assert "tailwindcss" in pkg["devDependencies"]
    assert "@tailwindcss/vite" in pkg["devDependencies"]

    vite_cfg = (out / "vite.config.ts").read_text(encoding="utf-8")
    assert "@tailwindcss/vite" in vite_cfg and "tailwindcss()" in vite_cfg

    styles = (out / "src" / "styles.css").read_text(encoding="utf-8")
    assert styles.startswith('@import "tailwindcss";')
    assert "@layer base" in styles

    main_tsx = (out / "src" / "main.tsx").read_text(encoding="utf-8")
    assert "import './styles.css';" in main_tsx

    dts = (out / "src" / "uiforge-runtime.d.ts").read_text(encoding="utf-8")
    assert "stateTargets?: Record<string, string[]>;" in dts

    tsx = (out / "src" / "HudTw.tsx").read_text(encoding="utf-8")
    assert '"100"?: any;' in tsx and "  hp?: any;" in tsx

    assert res["components"] == ["src/HudTw.tsx"]
    assert "./src/HudTw" in res["usage"]
    assert res["run"] == "npm install && npm run dev"


def test_02_godot_project_script_attach_hitbox_and_dedup_fonts(ws, tmp_path):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("gd_hud", 1280, 720, background="#070b14")
    s.create_canvas("gd_hangar", 1280, 720, background="#070b14")
    s.add_tabs("gd_hud", 40, 20, items=[
        {"label": "Cockpit", "icon": "crosshair", "link": "gd_hud"},
        {"label": "Hangar", "icon": "wrench", "link": "gd_hangar"},
    ], height=48, active=0, id="hud_tabs")
    s.add_button("gd_hangar", 40, 20, 180, 48, label="Back", icon="arrow_left", link="back", id="btn_back")

    out = tmp_path / "godot_proj"
    res = td.export_project(["gd_hud", "gd_hangar"], engine="godot", out_dir=str(out))

    hud_dir = out / "screens" / "gd_hud"
    hangar_dir = out / "screens" / "gd_hangar"
    hud_tscn = (hud_dir / "gd_hud.tscn").read_text(encoding="utf-8")
    hud_ctrl = (hud_dir / "gd_hud_controller.gd").read_text(encoding="utf-8")

    # 1. Controller script attached directly to root Control node in .tscn
    assert 'type="Script" path="res://ui/generated/screens/gd_hud/gd_hud_controller.gd"' in hud_tscn
    assert 'script = ExtResource(' in hud_tscn

    # 2. group:hud_tabs_1 binds click to hud_tabs_1_bg (the full button body), NOT the tiny icon piece!
    assert 'get_node_or_null("hud_tabs_1_bg")' in hud_ctrl
    assert 'get_node_or_null("hud_tabs_1")' not in hud_ctrl

    # 3. Fonts live ONLY in root/fonts/, NOT duplicated into screens/<id>/, and .tscn points to shared res://.../fonts/
    assert res["shared_fonts"]
    assert list((out / "fonts").glob("*.ttf"))
    assert not list(hud_dir.glob("*.ttf"))
    assert not list(hangar_dir.glob("*.ttf"))
    assert 'path="res://ui/generated/fonts/' in hud_tscn


def test_03_stack_nested_grid_height_and_no_overlap(ws):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("nest_scr", 1000, 800, background="#070b14")
    s.batch("nest_scr", [
        {"op": "add_stack", "x": 40, "y": 40, "width": 600, "direction": "column", "gap": 16, "align": "stretch",
         "children": [
             {"op": "add_grid", "cols": 2, "gap": 16, "children": [
                 {"op": "add_input", "id": "g_in1", "label": "Callsign", "value": "KESTREL"},
                 {"op": "add_dropdown", "id": "g_dd1", "label": "Region", "options": ["EU", "US"]},
                 {"op": "add_dropdown", "id": "g_dd2", "label": "Quality", "options": ["Ultra", "High"]},
                 {"op": "add_dropdown", "id": "g_dd3", "label": "Display", "options": ["Borderless", "Fullscreen"]},
             ]},
             {"op": "add_slider", "id": "after_grid_sl", "label": "Master Audio", "value": 80},
             {"op": "add_button", "id": "after_grid_btn", "label": "Apply"},
         ]},
    ])
    c = s.store().get("nest_scr")
    by_id = {e["id"]: e for e in c["elements"]}
    row2_bottom = by_id["g_dd2"]["y"] + by_id["g_dd2"].get("height", 40)
    # Slider has 22px top label headroom above its y, so after_grid_sl.y - 22 must be strictly below row2_bottom!
    assert by_id["after_grid_sl"]["y"] - 22 >= row2_bottom + 14
    assert by_id["after_grid_btn_bg"]["y"] >= by_id["after_grid_sl"]["y"] + by_id["after_grid_sl"].get("height", 28) + 14


def test_04_progress_bar_numeric_bind_max_and_set_binding_cleanup(ws):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("bar_scr", 600, 300, background="#070b14")
    s.add_progress_bar("bar_scr", 40, 80, 300, 18, value=84, label="Hull",
                       bind_value="hull", bind_max="100", id="hp")
    c = s.store().get("bar_scr")
    assert c["data"] == {"hull": 84}
    assert "100" not in c["data"]
    val_el = next(e for e in c["elements"] if e["id"] == "hp_value")
    assert val_el["text"] == "{hull} / 100"

    # Also verify set_binding can always delete a pre-existing non-identifier key via None
    c["data"]["100"] = 100
    s.store().save_canvas(c)
    res = td.set_binding("bar_scr", data={"100": None})
    assert "100" not in res["data"]
    assert res["data"]["hull"] == 84


def test_05_batch_boolean_elements_aliases(ws):
    s.create_canvas("bool_scr", 400, 400, background="#070b14")
    for idx, key in enumerate(("operation", "op_type", "boolean_op")):
        s.batch("bool_scr", [
            {"op": "add_rect", "id": f"a_{idx}", "x": 20, "y": 20, "width": 80, "height": 80, "fill": "#38bdf8"},
            {"op": "add_rect", "id": f"b_{idx}", "x": 40, "y": 40, "width": 40, "height": 40, "fill": "#ffffff"},
            {"op": "boolean_elements", "ids": [f"a_{idx}", f"b_{idx}"], key: "subtract", "id": f"res_{idx}"},
        ])
    c = s.store().get("bool_scr")
    by_id = {e["id"]: e for e in c["elements"]}
    for idx in range(3):
        assert by_id[f"res_{idx}"]["op"] == "subtract"


def test_06_semi_gauge_no_hub_collision_and_qa_clean(ws):
    s.set_theme(style_preset="scifi", quality="advanced")
    s.create_canvas("gauge_scr", 600, 400, background="#070b14")
    s.add_gauge("gauge_scr", 180, 200, radius=110, value=54, max_value=100,
                style="semi", unit="C", label="CORE HEAT", bind_value="heat", id="g_semi")
    s.add_gauge("gauge_scr", 430, 200, radius=110, value=482, max_value=800,
                style="radial", unit="KM/H", label="AIRSPEED", bind_value="spd", id="g_rad")
    c = s.store().get("gauge_scr")
    by_id = {e["id"]: e for e in c["elements"]}
    hub = by_id["g_semi_hub"]
    val = by_id["g_semi_val"]
    unit = by_id["g_semi_unit"]
    # Value sits cleanly below hub bottom, and unit sits cleanly below value
    assert val["y"] > hub["cy"] + hub["ry"] + 8
    assert unit["y"] >= val["y"] + 16
    qa = json.loads(s.qa_screen("gauge_scr", check_pseudo_long=True)[1])
    assert qa["ok"] is True, f"Gauge QA failed: {qa}"


def test_07_scroll_subtitle_no_trailing_clipping_at_all_scales(ws):
    s.create_canvas("scr_clip", 600, 260, background="#070b14")
    s.add_scroll("scr_clip", 20, 20, 540, 200, item_height=50, size=13, items=[
        {"title": "Cryo-Flux Capacitor", "subtitle": "Supercooled focusing coil", "badge": "+18%"},
    ], id="sc1")
    c = s.store().get("scr_clip")
    sub_el = {
        "id": "sub_probe", "type": "text", "text": "Supercooled focusing coil",
        "x": 40, "y": 64, "anchor": "middle-left", "size": 10.66, "font": "Inter", "weight": 400,
        "style": {"fill": "#cbd5e1"},
    }
    for sc in (0.3, 0.5, 1.0, 2.0):
        r = s.store().renderer(c, sc)
        img, _, _, _ = r._render_plain(sub_el, clip_region=False)
        bb = img.getchannel("A").getbbox()
        assert bb is not None
        assert img.width - bb[2] >= 1, f"Subtitle right edge clipped at scale={sc}: img={img.size}, bbox={bb}"


def test_08_stat_card_preserves_placeholder_case_and_subvalue_line(ws):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("card_scr", 600, 300, background="#070b14")
    s.add_stat_card("card_scr", 40, 40, width=320, label="{selected_tier_str} module",
                    value="SOLARIS RAIL", subvalue="ORBITAL RAILCANNON", icon="cpu", id="mod_card")
    td.set_binding("card_scr", data={"selected_tier_str": "EXOTIC"})
    c = s.store().get("card_scr")
    by_id = {e["id"]: e for e in c["elements"]}
    assert by_id["mod_card_label"]["text"] == "{selected_tier_str} MODULE"
    assert by_id["mod_card_val"]["text"] == "SOLARIS RAIL"
    assert "mod_card_sub" in by_id and by_id["mod_card_sub"]["text"] == "ORBITAL RAILCANNON"
    assert by_id["mod_card_sub"]["y"] > by_id["mod_card_val"]["y"] + 16
    r = s.store().renderer(c, 1.0)
    assert r.text_of(by_id["mod_card_label"]) == "EXOTIC MODULE"


def test_09_composites_wcag_aa_and_tokens_clean_out_of_box(ws):
    # Even with a dim muted color (#64748b) and bright danger (#f43f5e), composites auto-ensure WCAG AA & use $tokens!
    s.set_theme(
        style_preset="scifi", quality="advanced",
        colors={"bg": "#070b14", "surface": "#101726", "primary": "#22d3ee", "accent": "#f59e0b",
                "text": "#f1f5f9", "muted": "#64748b", "danger": "#f43f5e", "success": "#4ade80"},
    )
    s.create_canvas("wcag_scr", 1280, 720, background="#070b14")
    s.batch("wcag_scr", [
        {"op": "add_button", "id": "b_pri", "x": 40, "y": 40, "width": 160, "height": 44, "label": "Launch", "variant": "primary"},
        {"op": "add_button", "id": "b_dan", "x": 220, "y": 40, "width": 160, "height": 44, "label": "Reset", "variant": "danger"},
        {"op": "add_button", "id": "b_gld", "x": 400, "y": 40, "width": 160, "height": 44, "label": "Overclock", "variant": "gold"},
        {"op": "add_button", "id": "b_sec", "x": 580, "y": 40, "width": 160, "height": 44, "label": "Reload", "variant": "secondary", "keycap": "R"},
        {"op": "add_progress_bar", "id": "bar_hp", "x": 40, "y": 140, "width": 300, "height": 18, "value": 80, "label": "Hull Integrity"},
        {"op": "add_stat_card", "id": "st_1", "x": 40, "y": 210, "width": 280, "label": "Diagnostics", "value": "NOMINAL", "subvalue": "99.4%"},
        {"op": "add_slot", "id": "sl_1", "x": 40, "y": 330, "width": 220, "height": 78, "icon": "bolt",
         "label": "Ion Pulse", "sublabel": "SHIELD EMP", "keycap": "2", "badge": "x3", "rarity": "epic", "cooldown": 0.4},
    ])
    rev = s.review_canvas("wcag_scr")
    assert rev["ok"] is True, f"Composites failed review_canvas: {rev}"
    assert rev["wcag"]["aa_pass"] is True
    # Verify $token references are used on composite elements
    c = s.store().get("wcag_scr")
    by_id = {e["id"]: e for e in c["elements"]}
    assert by_id["b_sec_label"]["style"]["fill"] == "$text"
    assert by_id["bar_hp_value"]["style"]["fill"] == "$text"
    assert by_id["st_1_val"]["style"]["fill"] == "$text"


def test_10_pseudo_long_keycaps_slot_badge_sublabel_zorder_and_narrow_button(ws):
    s.set_theme(style_preset="scifi", quality="standard")
    s.create_canvas("qa_scr", 1280, 720, background="#070b14")
    s.batch("qa_scr", [
        {"op": "add_button", "id": "b_narrow", "x": 40, "y": 40, "width": 112, "height": 42,
         "label": "Repair", "icon": "wrench", "keycap": "R", "variant": "secondary"},
        {"op": "add_button", "id": "b_tab", "x": 180, "y": 40, "width": 220, "height": 44,
         "label": "Hangar", "keycap": "TAB", "variant": "secondary"},
        {"op": "add_slot", "id": "sl_wide", "x": 40, "y": 140, "width": 240, "height": 82,
         "icon": "bolt", "label": "Ion Pulse", "sublabel": "SHIELD EMP", "keycap": "2", "badge": "EMP",
         "rarity": "epic", "cooldown": 0.45},
        {"op": "add_slot", "id": "sl_sq", "x": 320, "y": 140, "width": 150, "height": 130, "layout": "square",
         "icon": "crosshair", "label": "Solaris", "sublabel": "EXOTIC", "keycap": "1", "badge": "MK4",
         "rarity": "exotic"},
    ])
    c = s.store().get("qa_scr")
    ids = [e["id"] for e in c["elements"]]
    by_id = {e["id"]: e for e in c["elements"]}

    # Keycaps tagged no_l10n=True -> qa_screen(check_pseudo_long=True) passes!
    assert by_id["b_tab_keytxt"].get("no_l10n") is True
    assert by_id["sl_wide_tag_txt"].get("no_l10n") is True
    qa = json.loads(s.qa_screen("qa_scr", check_pseudo_long=True)[1])
    assert qa["pseudo_long_overflows"] == [], f"Keycaps should not overflow pseudo-long: {qa['pseudo_long_overflows']}"
    assert qa["ok"] is True

    # add_slot renders BOTH keycap AND badge in both layouts, AND sublabel in square layout!
    assert "sl_wide_tag_txt" in by_id and "sl_wide_bdg_txt" in by_id
    assert "sl_sq_tag_txt" in by_id and "sl_sq_bdg_txt" in by_id and "sl_sq_sub" in by_id

    # Cooldown overlay sits BEHIND label & sublabel in z-order!
    assert ids.index("sl_wide_cd") < ids.index("sl_wide_label")
    assert ids.index("sl_wide_cd") < ids.index("sl_wide_sub")

    # Narrow button (width=112) has zero overlap between label and keycap!
    r = s.store().renderer(c, 1.0)
    lbl_box = r.element_box(by_id["b_narrow_label"])
    kc_box = r.element_box(by_id["b_narrow_keycap"])
    assert lbl_box[2] <= kc_box[0], f"Narrow button label {lbl_box} overlapped keycap {kc_box}"


def test_11_p2_theme_css_dedup_split_integers_compact_batch_and_webp_compression(ws, tmp_path):
    # 1. export_theme("css") deduplicates radius_lg vs radius-lg
    s.set_theme(
        colors={"primary": "#22d3ee", "bg_dark": "#070b14", "bg-dark": "#070b14"},
        numbers={"radius_lg": 14, "radius-lg": 14, "space_md": 16, "space-md": 16},
    )
    css_res = td.export_theme("css", path=str(tmp_path / "tokens.css"))
    css_txt = (tmp_path / "tokens.css").read_text(encoding="utf-8")
    assert css_txt.count("--radius-lg:") == 1
    assert css_txt.count("--space-md:") == 1
    assert css_txt.count("--color-bg-dark:") == 1

    # 2. add_split produces whole integer boxes -> child frames get zero subpixel warnings
    s.create_canvas("p2_scr", 1920, 1080, background="#070b14")
    sp_res = s.add_split("p2_scr", x=40, y=100, width=1840, height=920,
                         sizes=["27%", "1fr", "27%"], gap=20, names=["left", "mid", "right"],
                         children={
                             "left": [{"op": "add_frame", "preset": "scifi_hud", "x": 0, "y": 0, "width": "fill", "height": "fill", "id_prefix": "lf"}],
                             "mid": [{"op": "add_frame", "preset": "scifi_hud", "x": 0, "y": 0, "width": "fill", "height": "fill", "id_prefix": "mf"}],
                             "right": [{"op": "add_frame", "preset": "scifi_hud", "x": 0, "y": 0, "width": "fill", "height": "fill", "id_prefix": "rf"}],
                         })
    for bx in sp_res["boxes"].values():
        assert all(float(v).is_integer() for v in bx), f"Non-integer split box: {bx}"
    rev = s.review_canvas("p2_scr")
    assert not any(i["check"] == "subpixel" for i in rev["issues"])

    # 3. batch compact mode does NOT echo cumulative data/bindings dicts on set_binding ops
    ops = [{"op": "add_text", "id": f"t_{i}", "x": 20, "y": 20 + i * 20, "text": "{v}", "size": 14, "color": "#fff"} for i in range(15)]
    ops += [
        {"op": "set_binding", "data": {"v": 42, "extra": "big"}, "target": "t_0", "property": "text", "expr": "str(v)"},
        {"op": "set_binding", "target": "t_1", "property": "text", "expr": "str(v)"},
    ]
    bres = s.batch("p2_scr", ops, compact=True)
    sb_entries = [r for r in bres["results"] if isinstance(r, dict) and r.get("op") == "set_binding"]
    assert len(sb_entries) == 2
    assert all("data" not in e and "bindings" not in e and e["data_keys"] == 2 for e in sb_entries)

    # 4. Large PBR raster frame auto-compresses to WebP in single_file HTML & SVG (massive size savings vs PNG!)
    s.create_canvas("pbr_big", 1200, 800, background="#070b14")
    s.add_rect("pbr_big", 20, 20, 1160, 760, radius=12, style={"material": "carbon_twill"})
    sf_png_dir = tmp_path / "sf_png"
    s.export_web(["pbr_big"], out_dir=str(sf_png_dir), single_file=True, image_scale=2, image_format="png")
    png_html = (sf_png_dir / "index.html").read_text(encoding="utf-8")

    sf_dir = tmp_path / "sf_webp"
    s.export_web(["pbr_big"], out_dir=str(sf_dir), single_file=True, image_scale=2)
    sf_html = (sf_dir / "index.html").read_text(encoding="utf-8")
    assert "data:image/webp;base64," in sf_html
    assert len(sf_html) < len(png_html) * 0.45

    svg_path = tmp_path / "pbr_big.svg"
    s.export_svg("pbr_big", path=str(svg_path), image_scale=2)
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "data:image/webp;base64," in svg_txt
    assert len(svg_txt) < len(png_html) * 0.45
