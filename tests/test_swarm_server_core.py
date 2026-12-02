"""Comprehensive unit & regression tests for server-core audit fixes and improvements:
- True atomic batch() & multi-step tool rollback (in-memory, on-disk, undo/redo stacks) + 1-step undo
- update_canvas / create_canvas / import_screenshot atomicity & preview_background validation
- _prepare_update non-mutation on failed update_element
- Composite widgets inheriting theme/canvas profile (style_preset & quality) and theme fonts
- add_grid equal_rows headroom math, explicit width with in_box, non-rect child props
- add_stack multi-line text & toggle realized bounds, top-center text alignment, row top_pad, integer flex
- add_split strict region validation (rejecting unknown keys & extra region lists)
- batch validation parity for widgets, instances, and malformed operations
- _static_plan animation rendering for initially-hidden animated elements, non-normal blend & transitive clips
- review_canvas number tokens, theme modes, hidden layers, state+binding precedence & group track conflicts
- qa_screen aspect-ratio preservation on small/wide/portrait canvases & preview_background/state support
- canvas_version visual_diff small-canvas header spacing & clean diff output
- add_ticks count=1 guard, delete_canvas instance slot protection, export_atlas/asset/animation validations
- tool_stats active state & case-insensitive env var, qa_screen readOnlyHint, activity_log canvas_hint, docs accuracy
"""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image as PILImage

from uiforge_mcp import core, icons, frames, reference, server as s, tools_delivery as td
from uiforge_mcp.store import Store


@pytest.fixture()
def ws(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    s.set_export_sandbox(None)
    yield tmp_path
    s.set_export_sandbox(None)
    s.configure_server("full")
    s.set_store(None)


def test_01_batch_atomic_rollback_across_checkpointing_subops(ws):
    s.create_canvas("bat_rb", 400, 300, background="#0f172a")
    s.add_rect("bat_rb", 10, 10, 50, 50, fill="#38bdf8", id="seed")
    st = s.store()
    c_before = json.loads((st.projects_dir / "bat_rb.json").read_text(encoding="utf-8"))
    undo_len_before = len(st._undo.get("bat_rb", []))

    # Batch mixes mutators that internally call checkpoint()/save_canvas(), then fails on final op
    with pytest.raises(ValueError, match="operation 6"):
        s.batch("bat_rb", [
            {"op": "add_rect", "id": "leaked_rect", "x": 80, "y": 10, "width": 60, "height": 40, "fill": "#22c55e"},
            {"op": "set_binding", "data": {"hp": 75}, "target": "leaked_rect", "property": "width", "expr": "hp"},
            {"op": "set_state", "state": "hover", "id": "leaked_rect", "props": {"fill": "#4ade80"}},
            {"op": "set_pin", "ids": ["leaked_rect"], "x": "right", "y": "bottom"},
            {"op": "align_elements", "ids": ["seed", "leaked_rect"], "align": "top"},
            {"op": "create_animation", "name": "pulse", "duration": 0.5},
            {"op": "nonexistent_op_boom"},
        ])

    c = st.get("bat_rb")
    assert [e["id"] for e in c["elements"]] == ["seed"]
    assert not c.get("data") and not c.get("bindings") and not c.get("states") and not c.get("animations")
    assert len(st._undo.get("bat_rb", [])) == undo_len_before
    # Verify disk file also rolled back cleanly
    c_disk = json.loads((st.projects_dir / "bat_rb.json").read_text(encoding="utf-8"))
    assert c_disk == c_before


def test_02_batch_single_step_undo_with_checkpointing_subops(ws):
    s.create_canvas("bat_u1", 400, 300, background="#0f172a")
    s.add_rect("bat_u1", 10, 10, 50, 50, fill="#38bdf8", id="seed")

    s.batch("bat_u1", [
        {"op": "add_rect", "id": "r2", "x": 80, "y": 40, "width": 80, "height": 40, "fill": "#22c55e"},
        {"op": "set_binding", "data": {"hp": 90}, "target": "r2", "property": "width", "expr": "hp"},
        {"op": "set_state", "state": "hover", "id": "r2", "props": {"fill": "#4ade80"}},
        {"op": "set_pin", "ids": ["r2"], "x": "right", "y": "top"},
        {"op": "align_elements", "ids": ["seed", "r2"], "align": "top"},
        {"op": "create_animation", "name": "intro", "duration": 0.4},
    ])

    st = s.store()
    assert len(st.get("bat_u1")["elements"]) == 2
    # ONE single undo must revert the ENTIRE batch!
    u = s.undo("bat_u1")
    assert u["undone"] is True and u["elements"] == ["seed"]
    c = st.get("bat_u1")
    assert not c.get("data") and not c.get("bindings") and not c.get("states") and not c.get("animations")
    assert c["elements"][0]["y"] == 10


def test_03_standalone_composite_align_stagger_and_screenshot_rollback(ws, tmp_path):
    s.create_canvas("st_rb", 400, 300, background="#0f172a")
    s.add_rect("st_rb", 20, 20, 60, 40, fill="#38bdf8", id="a", group="g1")
    s.add_rect("st_rb", 120, 40, 60, 40, fill="#f43f5e", id="b", group="g1")
    st = s.store()

    # 1. Pre-occupy "btn1_label" so add_button adds btn1_bg (saved to disk!) then fails on btn1_label
    s.add_rect("st_rb", 200, 20, 10, 10, fill="#ffffff", id="btn1_label")
    disk_before = json.loads((st.projects_dir / "st_rb.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="already used"):
        s.add_button("st_rb", 20, 100, 160, 44, label="Play", id="btn1")
    disk_after = json.loads((st.projects_dir / "st_rb.json").read_text(encoding="utf-8"))
    assert [e["id"] for e in st.get("st_rb")["elements"]] == ["a", "b", "btn1_label"]
    assert disk_after == disk_before

    # 2. align_elements invalid relative_to must NOT leak an undo checkpoint or destroy redo
    s.add_rect("st_rb", 260, 20, 20, 20, fill="#fbbf24", id="tmp_r")
    s.undo("st_rb")
    undo_before = len(st._undo.get("st_rb", []))
    redo_before = len(st._redo.get("st_rb", []))
    assert redo_before == 1
    with pytest.raises(ValueError, match="not found"):
        s.align_elements("st_rb", ["a", "b"], align="left", relative_to="no_such_el")
    assert len(st._undo.get("st_rb", [])) == undo_before
    assert len(st._redo.get("st_rb", [])) == redo_before

    # 3. align_elements valid align + invalid distribute must roll back the align shift
    a_y_before = st.find(st.get("st_rb"), "a")["y"]
    with pytest.raises(ValueError, match="distribute must be"):
        s.align_elements("st_rb", ["a", "b"], align="bottom", distribute="diagonal")
    assert st.find(st.get("st_rb"), "a")["y"] == a_y_before

    # 4. set_keyframes with stagger on existing group track creates ONE undo step and rolls back cleanly
    s.create_animation("st_rb", "fade", duration=1.0)
    s.set_keyframes("st_rb", "fade", "group:g1", "opacity", [[0, 0], [0.5, 1]])
    u_len = len(st._undo.get("st_rb", []))
    s.set_keyframes("st_rb", "fade", "group:g1", "opacity", [[0, 0], [0.4, 1]], stagger=0.1)
    assert len(st._undo.get("st_rb", [])) == u_len + 1
    s.undo("st_rb")
    tracks = st.get("st_rb")["animations"]["fade"]["tracks"]
    assert len(tracks) == 1 and tracks[0]["target"] == "group:g1"

    # 5. import_screenshot failure mid-element-creation deletes the orphan canvas
    img_p = tmp_path / "tiny.png"
    PILImage.new("RGB", (80, 60), (15, 23, 42)).save(img_p)
    orig_add = st.add_element

    def boom_add(canvas, etype, props, checkpoint=True):
        raise ValueError("injected shape error")

    from uiforge_mcp import screenshot as ss_mod
    orig_analyze = ss_mod.analyze_screenshot
    ss_mod.analyze_screenshot = lambda *a, **kw: {
        "width": 80, "height": 60, "background": "#0f172a", "palette": ["#0f172a"],
        "token_map": {}, "shapes": [{"type": "rect", "x": 0, "y": 0, "width": 20, "height": 20}],
        "texts": [], "layout_groups": [], "ocr_engine": "off",
    }
    st.add_element = boom_add
    try:
        with pytest.raises(ValueError, match="injected shape error"):
            s.import_screenshot(str(img_p), canvas="orphan_ss", extract_theme=False)
    finally:
        st.add_element = orig_add
        ss_mod.analyze_screenshot = orig_analyze
    assert "orphan_ss" not in st.canvases
    assert not (st.projects_dir / "orphan_ss.json").exists()


def test_04_update_and_create_canvas_atomicity_and_validation(ws):
    s.set_theme(colors={"bg": "#0f172a"}, modes={"light": {"bg": "#f8fafc"}})
    # create_canvas rejects invalid preview_background and leaves no orphan canvas
    with pytest.raises(ValueError):
        s.create_canvas("bad_pb", 200, 100, preview_background="not_a_color_xyz")
    assert "bad_pb" not in s.store().canvases

    # create_canvas with width=0 + preset must reject 0 rather than silently using preset size
    with pytest.raises(ValueError):
        s.create_canvas("zero_w", width=0, height=0, preset="1080p")

    s.create_canvas("upd_c", 300, 200, background="#0f172a")
    s.add_rect("upd_c", 10, 10, 40, 40, fill="#38bdf8", id="el1")
    st = s.store()
    before_disk = json.loads((st.projects_dir / "upd_c.json").read_text(encoding="utf-8"))

    # Partial update that fails late on invalid safe_area must roll back focus_order, mode, width & preview_background
    with pytest.raises(ValueError, match="safe_area"):
        s.update_canvas("upd_c", width=500, mode="light", focus_order=["el1"],
                        preview_background="#111827", safe_area=[10, 20])
    c = st.get("upd_c")
    assert c["width"] == 300
    assert "mode" not in c and "focus_order" not in c and "preview_background" not in c
    assert json.loads((st.projects_dir / "upd_c.json").read_text(encoding="utf-8")) == before_disk

    # Invalid preview_background in update_canvas rejected cleanly
    with pytest.raises(ValueError):
        s.update_canvas("upd_c", preview_background="definitely_invalid_color")

    # Valid update returns mode, focus_order, preview_background and ONE undo reverts all of them
    res = s.update_canvas("upd_c", width=420, mode="light", focus_order=["el1"], preview_background="#1e293b")
    assert res["mode"] == "light" and res["focus_order"] == ["el1"] and res["preview_background"] == "#1e293b"
    got = s.get_canvas("upd_c")
    assert got["mode"] == "light" and got["focus_order"] == ["el1"] and got["preview_background"] == "#1e293b"

    s.undo("upd_c")
    c_undone = st.get("upd_c")
    assert c_undone["width"] == 300
    assert "mode" not in c_undone and "focus_order" not in c_undone and "preview_background" not in c_undone


def test_05_prepare_update_does_not_mutate_element_on_failed_update(ws):
    s.set_theme(styles={"panel": {"fill": "#1e293b", "stroke": {"color": "#38bdf8", "width": 1}}})
    s.create_canvas("mut_c", 200, 120)
    s.add_rect("mut_c", 10, 10, 100, 60, style="panel", id="card")
    el = s.store().find(s.store().get("mut_c"), "card")
    assert el["style"] == "panel"

    with pytest.raises(ValueError):
        s.update_element("mut_c", "card", {"fill": "not_a_real_color_xyz"})
    # Must remain exact string "panel", never mutated to {"use": "panel"}!
    assert el["style"] == "panel"


def test_06_composites_inherit_active_theme_and_canvas_profile(ws):
    s.set_theme(style_preset="kids", quality="simple")
    s.create_canvas("kids_ui", 900, 500, background="#fff7ed")
    s.add_stat_card("kids_ui", 20, 20, width=240, label="Stars", value="42", id="st_kids")
    s.add_slot("kids_ui", 280, 20, width=180, height=74, label="Jump", id="sl_kids")
    s.add_progress_bar("kids_ui", 20, 140, width=240, height=18, label="Energy", value=80, id="pb_kids")
    s.add_gauge("kids_ui", 620, 140, radius=90, value=70, label="Fun", id="g_kids")
    s.add_tabs("kids_ui", 20, 220, items=["Play", "Shop"], id="tb_kids")

    c = s.store().get("kids_ui")
    by_id = {e["id"]: e for e in c["elements"]}
    # kids preset uses rounded corners + Fredoka font (NOT sci-fi cut corners or hardcoded Rajdhani!)
    assert by_id["st_kids_bg"].get("corner") != "cut"
    assert by_id["st_kids_label"]["font"] == "Fredoka"
    assert by_id["sl_kids_bg"].get("corner") != "cut"
    assert by_id["pb_kids_label"]["font"] == "Fredoka"
    assert by_id["g_kids_unit"]["font"] == "Fredoka"
    assert by_id["tb_kids_0_label"]["font"] == "Fredoka"

    # Per-canvas style_preset override ("dark_fantasy" -> Cinzel) overrides theme ("kids")
    s.create_canvas("rpg_ui", 600, 300, background="#0b0912")
    s.update_canvas("rpg_ui", style_preset="dark_fantasy", quality="aaa")
    s.add_progress_bar("rpg_ui", 30, 60, width=240, height=18, label="Mana", value=60, id="pb_rpg")
    # Also ensure standalone add_progress_bar uses theme/preset font, not hardcoded Rajdhani
    by_rpg = {e["id"]: e for e in s.store().get("rpg_ui")["elements"]}
    assert by_rpg["pb_rpg_label"]["font"] != "Rajdhani"


def test_07_add_grid_equal_rows_headroom_in_box_width_and_icon_props(ws):
    s.create_canvas("grid_c", 800, 500, background="#070b14")
    # 1. equal_rows=True with labeled inputs (22px headroom each) must NOT double-count row_top
    res = s.add_grid(
        "grid_c", x=20, y=20, width=500, height=220, cols=2, gap=16, equal_rows=True,
        children=[
            {"op": "add_input", "id": "i1", "label": "Name", "value": "A"},
            {"op": "add_input", "id": "i2", "label": "Role", "value": "B"},
            {"op": "add_input", "id": "i3", "label": "Rank", "value": "C"},
            {"op": "add_input", "id": "i4", "label": "Squad", "value": "D"},
        ],
    )
    by_id = {e["id"]: e for e in s.store().get("grid_c")["elements"]}
    row2_bottom = by_id["i3"]["y"] + by_id["i3"]["height"]
    assert row2_bottom <= 20 + 220 + 1.0, f"equal_rows overflowed container height: {row2_bottom}"
    assert res["bbox"][3] <= 220 + 1.0

    # 2. Explicit width with in_box must NOT be overwritten by "fill"
    s.add_frame("grid_c", 20, 260, 700, 200, preset="scifi_hud", id_prefix="frm")
    gres = s.add_grid(
        "grid_c", in_box="frm.inner_box", width=260, cols=2, gap=10,
        children=[
            {"op": "add_icon", "name": "star", "id": "ic_s"},
            {"op": "add_rect", "id": "g_r", "height": 32, "fill": "#38bdf8"},
        ],
    )
    assert gres["bbox"][2] == pytest.approx(260.0, abs=1.0)
    by_id = {e["id"]: e for e in s.store().get("grid_c")["elements"]}
    assert "width" not in by_id["ic_s"]


def test_08_add_stack_multiline_text_toggle_center_align_and_integer_flex(ws):
    s.create_canvas("stk_c", 800, 600, background="#070b14")
    # 1. Column stack: wrapped multi-line add_text + align="center" text must never overlap neighbors
    s.add_stack(
        "stk_c", x=20, y=20, width=300, direction="column", gap=12, align="center",
        children=[
            {"op": "add_rect", "id": "top_r", "width": 200, "height": 30, "fill": "#1e293b"},
            {"op": "add_text", "id": "mid_txt", "text": "Centered Heading", "size": 24, "color": "#ffffff"},
            {"op": "add_text", "id": "wrap_txt",
             "text": "This is a long wrapped description that definitely spans multiple lines inside the column.",
             "size": 16, "max_width": 180, "color": "#cbd5e1"},
            {"op": "add_rect", "id": "bot_r", "width": 200, "height": 30, "fill": "#38bdf8"},
        ],
    )
    st = s.store()
    c = st.get("stk_c")
    r = st.renderer(c, 1.0)
    by_id = {e["id"]: e for e in c["elements"]}
    top_box = r.element_box(by_id["top_r"])
    mid_box = r.element_box(by_id["mid_txt"])
    wrap_box = r.element_box(by_id["wrap_txt"])
    bot_box = r.element_box(by_id["bot_r"])
    assert by_id["mid_txt"]["anchor"] == "top-center"
    assert mid_box[1] >= top_box[3] + 8, f"Centered text collided with element above: {top_box} vs {mid_box}"
    assert bot_box[1] >= wrap_box[3] + 8, f"Wrapped text collided with element below: {wrap_box} vs {bot_box}"

    # 2. Row stack: labeled toggle realized width avoids collision; align="center" respects input label top_pad
    s.add_stack(
        "stk_c", x=20, y=300, width=700, height=90, direction="row", gap=16, align="center",
        children=[
            {"op": "add_toggle", "id": "tg_v", "label": "Enable V-Sync", "checked": True},
            {"op": "add_input", "id": "in_v", "label": "Callsign", "width": 180, "value": "NOVA"},
        ],
    )
    c = st.get("stk_c")
    r = st.renderer(c, 1.0)
    by_id = {e["id"]: e for e in c["elements"]}
    tg_box = r.element_box(by_id["tg_v"])
    in_box = r.element_box(by_id["in_v"])
    assert in_box[0] >= tg_box[2] + 12, f"Row sibling overlapped toggle label: {tg_box} vs {in_box}"
    assert in_box[1] >= 300 - 0.5, f"Row-centered labeled input clipped above stack top: {in_box}"

    # 3. 3-way flex split of 400px snaps to whole integer pixels (no subpixel lint warnings)
    s.create_canvas("flex_int", 500, 500, background="#070b14")
    s.add_stack(
        "flex_int", x=20, y=20, width=200, height=400, direction="column", gap=10, align="stretch",
        children=[
            {"op": "add_rect", "id": "f1", "height": "fill", "fill": "#1e293b"},
            {"op": "add_rect", "id": "f2", "height": "fill", "fill": "#1e293b"},
            {"op": "add_rect", "id": "f3", "height": "fill", "fill": "#1e293b"},
        ],
    )
    rev = s.review_canvas("flex_int")
    assert not any(i["check"] == "subpixel" for i in rev["issues"])


def test_09_add_split_rejects_unknown_region_keys_and_overflow_lists(ws):
    s.create_canvas("sp_err", 800, 400, background="#070b14")
    with pytest.raises(ValueError, match="typo"):
        s.add_split(
            "sp_err", x=0, y=0, width=800, height=400, sizes=["1fr", "1fr"], names=["left", "right"],
            children={"left": [{"op": "add_rect", "width": 40, "height": 40}], "typo": [{"op": "add_rect", "width": 40, "height": 40}]},
        )
    assert s.store().get("sp_err")["elements"] == []

    with pytest.raises(ValueError, match="3 child region"):
        s.add_split(
            "sp_err", x=0, y=0, width=800, height=400, sizes=["1fr", "1fr"],
            children=[
                [{"op": "add_rect", "width": 40, "height": 40}],
                [{"op": "add_rect", "width": 40, "height": 40}],
                [{"op": "add_rect", "width": 40, "height": 40}],
            ],
        )


def test_10_batch_validates_widgets_instances_and_malformed_ops(ws):
    s.create_canvas("src_comp", 40, 40, background="#38bdf8")
    s.create_canvas("val_c", 400, 300, background="#070b14")
    bad_ops = [
        ("add_slider", {"op": "add_slider", "x": 10, "y": 10, "min": 100, "max": 50}, "greater than min"),
        ("add_toggle", {"op": "add_toggle", "x": 10, "y": 10, "variant": "radio"}, "switch"),
        ("add_input", {"op": "add_input", "x": 10, "y": 10, "input_type": "color"}, "input_type"),
        ("add_scroll", {"op": "add_scroll", "x": 10, "y": 10, "direction": "diagonal"}, "direction"),
        ("add_instance", {"op": "add_instance", "source": "src_comp", "x": 10, "y": 10, "fit": "tile"}, "fit must be"),
        ("missing_op", {"x": 10, "y": 10}, "missing 'op'"),
        ("non_dict", "not_an_object", "must be an object"),
    ]
    for label, op_item, pattern in bad_ops:
        with pytest.raises(ValueError, match=pattern):
            s.batch("val_c", [op_item])
    assert s.store().get("val_c")["elements"] == []


def test_11_static_plan_hidden_animated_elements_blend_modes_and_transitive_clip(ws):
    # 1. Element starting visible=False animated to visible=True at t=0.5
    s.create_canvas("an_vis", 120, 120, background="#000000")
    s.add_rect("an_vis", 0, 0, 40, 40, fill="#334155", id="bg_static")
    s.add_rect("an_vis", 40, 40, 50, 50, fill="#22d3ee", id="flash")
    s.update_element("an_vis", "flash", {"visible": False})
    s.create_animation("an_vis", "pop", duration=1.0)
    s.set_keyframes("an_vis", "pop", "flash", "visible", [[0.0, False], [0.5, True]])
    c = s.store().get("an_vis")
    anim = c["animations"]["pop"]
    multi_imgs, _ = s._poses(c, anim, [0.0, 0.75], scale=1.0)
    ref_img, _ = s._pose(c, anim, 0.75, scale=1.0, plan=None)
    assert np.array_equal(np.asarray(multi_imgs[1]), np.asarray(ref_img))
    # Verify flash actually painted cyan at (60, 60)
    assert multi_imgs[1].getpixel((60, 60))[2] > 200

    # 2. Static element with blend="multiply" above moving element must match reference render
    s.create_canvas("an_bl", 120, 120, background="#ffffff")
    s.add_rect("an_bl", 10, 20, 60, 60, fill="#22d3ee", id="mover")
    s.add_rect("an_bl", 30, 20, 60, 60, fill="#f43f5e", style={"blend": "multiply"}, id="tint")
    s.create_animation("an_bl", "slide", duration=1.0)
    s.set_keyframes("an_bl", "slide", "mover", "dx", [[0.0, 0], [1.0, 40]])
    c2 = s.store().get("an_bl")
    anim2 = c2["animations"]["slide"]
    assert s._static_plan(c2, anim2, 1.0, True, None) is None
    m2, _ = s._poses(c2, anim2, [0.0, 0.5], scale=1.0)
    r2, _ = s._pose(c2, anim2, 0.5, scale=1.0, plan=None)
    assert np.array_equal(np.asarray(m2[1]), np.asarray(r2))

    # 3. Transitive clip where clipped element appears BEFORE moving clip target
    s.create_canvas("an_clip", 120, 120, background="#0f172a")
    s.add_rect("an_clip", 5, 5, 20, 20, fill="#334155", id="static_bg")
    s.add_rect("an_clip", 20, 20, 60, 60, fill="#ffffff", id="mask_shape")
    s.add_rect("an_clip", 20, 20, 60, 60, fill="#f59e0b", clip="mask_shape", id="fill_shape")
    s.reorder_element("an_clip", "mask_shape", "front")  # mask_shape now AFTER fill_shape
    s.create_animation("an_clip", "mv", duration=1.0)
    s.set_keyframes("an_clip", "mv", "mask_shape", "dx", [[0.0, 0], [1.0, 30]])
    c3 = s.store().get("an_clip")
    anim3 = c3["animations"]["mv"]
    m3, _ = s._poses(c3, anim3, [0.0, 1.0], scale=1.0)
    r3, _ = s._pose(c3, anim3, 1.0, scale=1.0, plan=None)
    assert np.array_equal(np.asarray(m3[1]), np.asarray(r3))


def test_12_review_canvas_number_tokens_modes_hidden_layers_state_and_group_conflicts(ws):
    # 1. $number tokens on rect & text must not crash review_canvas
    s.set_theme(
        colors={"bg": "#0f172a", "surface": "#1e293b", "text": "#f8fafc"},
        numbers={"btn-w": 200, "btn-h": 48, "font-lg": 20, "op-full": 1},
        modes={"light": {"bg": "#f8fafc", "surface": "#ffffff", "text": "#0f172a"}},
    )
    s.create_canvas("tok_rev", 320, 140, background="$bg")
    s.add_rect("tok_rev", 40, 30, "$btn-w", "$btn-h", fill="$surface", style={"opacity": "$op-full"}, id="box")
    s.add_text("tok_rev", "READY", x=140, y=54, anchor="center", size="$font-lg", color="$text", id="lbl")
    rev = s.review_canvas("tok_rev")
    assert rev["ok"] is True

    # 2. Mode-resolved widget contrast: in light mode, dark text on white input passes WCAG!
    s.create_canvas("mode_w", 320, 140, background="$bg")
    s.update_canvas("mode_w", mode="light")
    s.add_input("mode_w", 20, 40, 240, 40, value="Pilot", text_color="$text", fill="$surface", id="inp_m")
    rev_m = s.review_canvas("mode_w")
    assert rev_m["ok"] is True and rev_m["wcag"]["aa_pass"] is True

    # 3. Hidden layer elements must not trigger offcanvas/safe_area warnings
    s.create_canvas("hid_l", 300, 200, background="#0f172a")
    s.update_canvas("hid_l", safe_area=[30, 30, 30, 30])
    s.create_layer("hid_l", "hidden_draft", visible=False)
    s.add_rect("hid_l", 2, 2, 20, 20, fill="#38bdf8", id="in_safe_margin")
    s.add_rect("hid_l", -100, -100, 20, 20, fill="#f43f5e", id="off_hidden")
    rev_h = s.review_canvas("hid_l")
    checks_h = {i["check"] for i in rev_h["issues"]}
    assert "safe_area" not in checks_h and "offcanvas" not in checks_h

    # 4. State overrides on a bound element must be preserved during review_canvas(state="hover")
    s.create_canvas("st_bnd", 300, 120, background="#0f172a")
    s.add_rect("st_bnd", 20, 20, 240, 60, fill="#0f172a", id="panel")
    s.add_text("st_bnd", "HELLO", x=140, y=50, anchor="center", size=20, color="#ffffff", id="txt")
    td.set_binding("st_bnd", data={"on": 1}, target="panel", property="style.fill", expr="where(on, '#0f172a', '#1e293b')")
    # Hover state turns panel pure white -> white text on white panel (1.0:1 invisible!) MUST fail contrast!
    s.set_state("st_bnd", "hover", "panel", {"fill": "#ffffff"})
    assert s.review_canvas("st_bnd")["ok"] is True
    rev_hov = s.review_canvas("st_bnd", state="hover")
    assert any(i["check"] == "contrast" and "txt" in (i.get("ids") or []) for i in rev_hov["issues"])
    assert rev_hov["wcag"]["min_ratio"] < 1.1

    # 5. Group animation track conflicting with element binding is detected
    s.create_canvas("grp_cf", 240, 120, background="#0f172a")
    s.add_rect("grp_cf", 20, 20, 120, 40, fill="#38bdf8", id="bar", group="hud_g")
    td.set_binding("grp_cf", data={"hp": 50}, target="bar", property="opacity", expr="hp / 100")
    s.create_animation("grp_cf", "blink", duration=1.0)
    s.set_keyframes("grp_cf", "blink", "group:hud_g", "opacity", [[0, 1], [1, 0.2]])
    rev_cf = s.review_canvas("grp_cf")
    assert any(i["check"] == "binding_animation_conflict" and "bar" in (i.get("ids") or []) for i in rev_cf["issues"])


def test_13_qa_screen_aspect_ratio_and_preview_background_contrast(ws):
    # 1. Small 64x64 icon must not be stretched into 120x80
    s.create_canvas("ico_sq", 64, 64, background="#0f172a")
    s.add_icon("ico_sq", "star", 16, 16, size=32, color="#fbbf24")
    qa_sq = s.qa_screen("ico_sq", check_pseudo_long=False, simulate="none")
    img_sq = PILImage.open(io.BytesIO(qa_sq[0].data))
    # Single tile: cell_w=max(128, 160)=160, th=128 -> width=160+28=188, height=128+24+28=180 (not distorted!)
    assert img_sq.size == (188, 180)

    # 2. Tall portrait phone canvas (390x844) must stay bounded in height (not 1750px+)
    s.create_canvas("phone_v", preset="iphone", background="#0f172a")
    s.add_rect("phone_v", 40, 100, 310, 60, fill="#1e293b")
    qa_ph = s.qa_screen("phone_v", simulate="deuteranopia", check_pseudo_long=True)
    img_ph = PILImage.open(io.BytesIO(qa_ph[0].data))
    assert img_ph.height <= 1250

    # 3. Transparent canvas with light preview_background + dark text passes qa_screen WCAG check!
    s.create_canvas("light_hud", 400, 120, preview_background="#f8fafc")
    s.add_text("light_hud", "SCORE 1200", x=40, y=40, size=22, color="#0f172a", id="sc_txt")
    qa_lt = json.loads(s.qa_screen("light_hud", check_pseudo_long=False, simulate="none")[1])
    assert qa_lt["ok"] is True, f"Light preview_background text should pass WCAG: {qa_lt}"

    # 4. Malformed non-dict test_data raises clean ValueError
    with pytest.raises(ValueError, match="test_data"):
        s.qa_screen("light_hud", test_data=["bad"])


def test_14_canvas_version_small_canvas_visual_diff_and_clean_diff(ws):
    s.create_canvas("ico_v", 64, 64, background="#0f172a")
    s.add_rect("ico_v", 8, 8, 48, 48, fill="#38bdf8", id="sq")
    s.canvas_version("ico_v", "save", "v1")
    # Add and delete a temporary element (increments internal counters only)
    s.add_rect("ico_v", 0, 0, 10, 10, fill="#ffffff", id="tmp")
    s.delete_elements("ico_v", ids=["tmp"])
    diff = s.canvas_version("ico_v", "diff", "v1")
    assert diff["canvas_changed"] == []

    # Visual diff on small 64x64 icon keeps headers readable (>= 160px per panel column)
    s.update_element("ico_v", "sq", {"fill": "#f43f5e"})
    vd = s.canvas_version("ico_v", "visual_diff", "v1")
    meta = json.loads(vd[0])
    img = PILImage.open(io.BytesIO(vd[1].data))
    assert meta["size"] == [64, 64]
    assert img.width >= 160 * 3 + 12 * 4


def test_15_ticks_slots_delete_exports_and_input_validation(ws, tmp_path):
    # 1. add_ticks rejects count < 2 cleanly upfront (no ZeroDivisionError) & negative major_every
    s.create_canvas("tk_c", 200, 200, background="#0f172a")
    with pytest.raises(ValueError, match="count >= 2"):
        s.add_ticks("tk_c", 100, 100, 70, 135, 405, count=1, labels=["0"], color="#ffffff")
    with pytest.raises(ValueError, match="count >= 2"):
        s.add_ticks("tk_c", 100, 100, 70, 135, 405, count=0)
    with pytest.raises(ValueError, match="major_every"):
        s.add_ticks("tk_c", 100, 100, 70, 135, 405, count=5, major_every=-1)
    t2 = s.add_ticks("tk_c", 100, 100, 70, 135, 405, count=2, labels=["0", "1"], color="#ffffff")
    assert len(t2["created"]) >= 3

    # 2. delete_canvas protects canvases referenced via add_instance slots
    s.create_canvas("gem_slot", 32, 32, background="#22d3ee")
    s.create_canvas("card_src", 80, 80, background="#1e293b")
    s.add_rect("card_src", 24, 24, 32, 32, fill="#0f172a", id="icon_slot")
    s.create_canvas("host_scr", 200, 200, background="#0f172a")
    s.add_instance("host_scr", "card_src", 20, 20, slots={"icon_slot": "gem_slot"})
    with pytest.raises(ValueError, match="host_scr"):
        s.delete_canvas("gem_slot")

    # 3. export_atlas validation, JSON string canvases, and duplicate deduplication
    with pytest.raises(ValueError, match="scale must be"):
        s.export_atlas(["gem_slot"], scale=0)
    with pytest.raises(ValueError, match="padding"):
        s.export_atlas(["gem_slot"], padding=-2)
    with pytest.raises(ValueError, match="max_size"):
        s.export_atlas(["gem_slot"], max_size=8)
    at_res = s.export_atlas('["gem_slot", "gem_slot"]', path=str(tmp_path / "at.png"))
    assert list(at_res["frames"].keys()) == ["gem_slot"]

    # 4. export_asset rejects negative nine_slice borders
    with pytest.raises(ValueError, match=">= 0"):
        s.export_asset("card_src", out_dir=str(tmp_path / "ea"),
                       nine_slice={"left": -5, "top": 5, "right": 5, "bottom": 5})

    # 5. export_animation rejects out-of-range fps
    s.create_animation("tk_c", "spin", duration=0.5)
    with pytest.raises(ValueError, match="fps must be"):
        s.export_animation("tk_c", "spin", format="spritesheet", fps=0)
    with pytest.raises(ValueError, match="fps must be"):
        s.export_animation("tk_c", "spin", format="spritesheet", fps=240)

    # 6. inspect_pixels, preview & preview_animation reject malformed points/region, accept JSON strings
    with pytest.raises(ValueError, match=r"\[x, y\]"):
        s.inspect_pixels("tk_c", [[10]])
    with pytest.raises(ValueError, match=r"\[x, y, width, height\]"):
        s.preview("tk_c", region=[0, 0, 50])
    with pytest.raises(ValueError, match=r"\[x, y, width, height\]"):
        s.preview_animation("tk_c", "spin", region=[0, 0, 50])
    ok_prev = s.preview("tk_c", region="[0, 0, 100, 100]")
    assert len(ok_prev) == 2

    # 7. set_theme(tokens="missing.css") raises clean ValueError
    with pytest.raises(ValueError, match="CSS token file not found"):
        s.set_theme(tokens=str(tmp_path / "missing.css"))


def test_16_tool_stats_annotations_activity_log_sandbox_and_docs_accuracy(ws, tmp_path, monkeypatch):
    # 1. tool_stats defaults to compact shrunk schemas and respects explicit opt-out
    s.configure_server("core")
    st_now = s.tool_stats()
    assert st_now["toolset"] == "core" and st_now["compact"] is True
    s.configure_server("full")

    monkeypatch.setenv("UIFORGE_MCP_COMPACT_TOOLS", "0")
    s._ACTIVE_COMPACT = None
    assert s.tool_stats()["compact"] is False
    monkeypatch.delenv("UIFORGE_MCP_COMPACT_TOOLS", raising=False)
    s._ACTIVE_COMPACT = None
    assert s.tool_stats()["compact"] is True
    s.configure_server("full")

    # 2. qa_screen has readOnlyHint=True
    tools = {t.name: t for t in asyncio.run(s.mcp.list_tools())}
    if tools["qa_screen"].annotations is not None:
        assert tools["qa_screen"].annotations.model_dump(by_alias=True)["readOnlyHint"] is True

    # 3. Non-canvas tools do NOT record bogus canvas_hint in activity_log
    core.activity_log.clear()
    guide_wrapper = s._ALL_TOOLS["guide"]["wrapper"]
    guide_wrapper("fills")
    entries = core.activity_log.list(limit=5)
    assert entries[0]["operation"] == "guide" and entries[0]["canvas"] is None

    # 4. Export sandbox blocks escapes on export_atlas, contact_sheet & canvas_version visual_diff
    s.create_canvas("sb_c", 64, 64, background="#0f172a")
    s.add_rect("sb_c", 8, 8, 48, 48, fill="#38bdf8", id="r")
    s.canvas_version("sb_c", "save", "v1")
    s.update_element("sb_c", "r", {"fill": "#f43f5e"})
    s.set_export_sandbox(True)
    with pytest.raises(ValueError, match="Export sandbox active"):
        s.export_atlas(["sb_c"], path=str(tmp_path / "escape_atlas.png"))
    with pytest.raises(ValueError, match="Export sandbox active"):
        s.contact_sheet(["sb_c"], save_path=str(tmp_path / "escape_cs.png"))
    with pytest.raises(ValueError, match="Export sandbox active"):
        s.canvas_version("sb_c", "visual_diff", "v1", out_path=str(tmp_path / "escape_diff.png"))

    # 5. Documentation accuracy across INSTRUCTIONS, reference.py & SKILL.md
    for preset in frames.FRAME_PRESETS:
        assert preset in s.INSTRUCTIONS
    assert "Unreal UMG" in s.INSTRUCTIONS
    assert f"{len(icons.ICON_NAMES)}" in s.INSTRUCTIONS
    assert "qa_screen" in reference.TOPICS["review"]
    assert "visual_diff" in reference.TOPICS["review"]
    assert "set_data" in reference.TOPICS["animation"] and "reset_data" in reference.TOPICS["animation"]
    assert "export_project" in reference.TOPICS["export"]
    assert f"{len(icons.ICON_NAMES)}" in reference.TOPICS["export"]
    skill_md = (Path(__file__).resolve().parents[1] / "skill" / "uiforge-mcp" / "SKILL.md").read_text(encoding="utf-8")
    assert "export_project" in skill_md and "set_data" in skill_md and "reset_data" in skill_md
