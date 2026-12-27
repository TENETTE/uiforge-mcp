"""Every wrong result a first-time user ran into while drawing four real screens."""

import inspect
import json
import re

import numpy as np
import pytest

from uiforge_mcp import server as s
from uiforge_mcp import tools_design, tools_workflow
from uiforge_mcp.store import Store
from uiforge_mcp.tools_delivery import export_screen, set_binding, set_interaction


@pytest.fixture(autouse=True)
def store(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    yield
    s.set_store(None)


def el(canvas, eid):
    return next(e for e in s.store().get(canvas)["elements"] if e["id"] == eid)


def page(tmp_path, *canvases, **kw):
    s.export_web(list(canvases), out_dir=str(tmp_path / "web"), single_file=True, **kw)
    return (tmp_path / "web" / "index.html").read_text(encoding="utf-8")


@pytest.fixture
def hud():
    s.create_canvas("hud", 400, 300, background="#101418")
    s.batch("hud", [{"op": "add_rect", "id": "warn", "x": 10, "y": 10, "width": 200, "height": 40, "fill": "#ff0000"},
                    {"op": "add_icon", "id": "ico", "name": "warning", "x": 20, "y": 80, "size": 40},
                    {"op": "add_rect", "id": "bar", "x": 10, "y": 60, "width": 200, "height": 10, "fill": "#00ff00"},
                    {"op": "add_button", "id": "hit", "x": 10, "y": 160, "width": 180, "height": 50, "label": "Hit"},
                    {"op": "add_text", "id": "hp", "text": "{hp}", "x": 390, "y": 20, "anchor": "middle-right", "size": 30}])
    for target in ("warn", "ico"):
        set_binding("hud", target=target, property="opacity", expr="where(hp < 25, 1, 0)", data={"hp": 100, "mana": 0})
    set_binding("hud", target="bar", property="width", expr="mana * 2")


@pytest.mark.parametrize("engine", ["godot", "unity", "unity-ugui", "wpf", "avalonia", "winui", "roblox", "qt-qml"])
def test_what_a_binding_hides_now_is_still_exported(hud, tmp_path, engine):
    res = export_screen("hud", engine, out_dir=str(tmp_path / engine))
    assert {"warn", "ico", "bar"} <= set(res["pieces"])
    assert "unsupported_bindings" not in res


def test_engines_without_live_opacity_say_what_is_missing(hud, tmp_path):
    left = export_screen("hud", "imgui", out_dir=str(tmp_path / "i"))["unsupported_bindings"]
    assert any(line.startswith("warn.opacity keeps it hidden") for line in left)


def test_hidden_web_elements_can_appear(hud, tmp_path):
    out = page(tmp_path, "hud")
    assert '<g id="ico-svg">' in out  # no opacity baked into the drawing
    assert re.search(r'id="ico" style="[^"]*opacity:0"', out) and re.search(r'id="warn" style="[^"]*opacity:0"', out)


def test_the_whole_button_is_clickable(hud, tmp_path):
    rule = set_interaction("hud", "hit", "click", "set_data", data={"hp": "=max(hp - 90, 0)"})["interactions"][0]
    assert rule["id"] == "group:hit"
    assert re.search(r'class="g g-hit" data-ix="group:hit"', page(tmp_path, "hud"))
    set_interaction("hud", "hit", "click", "set_data", data={"hp": 1}, remove=False)
    set_interaction("hud", "hit_bg", "click", "set_data", data={"hp": 2})
    assert re.search(r'id="hit_label" style="[^"]*pointer-events:none', page(tmp_path, "hud"))


def test_live_text_keeps_its_right_edge(hud, tmp_path):
    assert re.search(r'id="hp" style="left:390px;[^"]*translate:-100% 0', page(tmp_path, "hud"))


def test_an_element_name_cannot_hijack_a_gradient(tmp_path):
    s.create_canvas("c", 400, 300)
    s.batch("c", [{"op": "add_rect", "id": "g1", "x": 0, "y": 0, "width": 80, "height": 40},
                  {"op": "add_chart", "id": "ch", "kind": "area", "x": 20, "y": 60, "width": 340, "height": 200, "data": [1, 4, 2]}])
    out = page(tmp_path, "c")
    ids = re.findall(r'\bid="([^"]+)"', out)
    assert len(ids) == len(set(ids))


def test_shapes_name_the_arguments_they_do_not_read():
    s.create_canvas("c", 300, 300)
    got = s.batch("c", [{"op": "add_line", "id": "l", "points": [[1, 1], [90, 9]], "stroke": {"color": "#f00", "width": 6}},
                        {"op": "add_arc", "id": "a", "cx": 50, "cy": 50, "radius": 30, "start_angle": 0, "end_angle": 90, "width": 30},
                        {"op": "add_rect", "id": "ok", "x": 1, "y": 1, "width": 9, "height": 9, "radius": 2, "corner": "cut"}])["warnings"]
    assert sorted(got, reverse=True) == ["l: add_line ignored stroke (use color and width)", "a: add_arc ignored width (use thickness)"]


def test_percentages_use_the_right_side_everywhere():
    s.create_canvas("c", 400, 300)
    s.define("component", "tri", {"build": [{"op": "add_polygon", "id": "p", "points": [[0, 0], ["100%", 0], ["100% - 0", "100%"]]}]})
    s.batch("c", [{"op": "tri", "id": "t", "x": 20, "y": 50, "width": 200, "height": 50},
                  {"op": "add_ellipse", "id": "e", "cx": 100, "cy": 100, "rx": "10%", "ry": "10%"},
                  {"op": "add_ellipse", "id": "o", "cx": "200 + cos(90)*50", "cy": "150 + sin(90)*50", "rx": 4, "ry": 4}])
    assert el("c", "t_p")["points"] == [[20, 50], [220, 50], [220, 100]]
    assert (el("c", "e")["rx"], el("c", "e")["ry"]) == (40, 30)
    assert (el("c", "o")["cx"], el("c", "o")["cy"]) == (pytest.approx(200), pytest.approx(200))


CHART = {"op": "add_chart", "id": "ch", "kind": "area", "title": "Sales", "x": 40, "y": 40, "width": 900, "height": 260,
         "data": [3, 9, 15, 13, 11, 17, 19, 14, 12, 13, 18, 16], "labels": [f"{h:02d}:00" for h in range(8, 20)]}


def test_phone_layout_draws_charts_tables_and_texts_again(tmp_path):
    s.create_canvas("d", 1200, 700, background="#ffffff")
    s.batch("d", [CHART, {"op": "add_chart", "id": "dn", "kind": "donut", "x": 40, "y": 340, "width": 600, "height": 250,
                          "data": [3, 2, 1], "labels": ["Espresso", "Filter", "Tea"]},
                  {"op": "add_rich_text", "id": "rt", "x": 700, "y": 400, "size": 18, "max_width": 460,
                   "spans": [{"text": "A long sentence that has to wrap on a phone, "}, {"text": "with bold", "weight": 700}, {"text": " words inside it."}]}])
    page(tmp_path, "d", layout="responsive")
    tools_workflow.resize_canvas("d", 390, reflow=True)
    c = s.store().get("d")
    r = s.store().renderer(c)
    boxes = {e["id"]: r.element_box(e) for e in c["elements"]}
    assert all(b[0] >= 0 and b[2] <= 390 for b in boxes.values()), boxes
    line = el("d", "ch_line0")["points"]
    area = [float(v) for v in re.findall(r"[-\d.]+", el("d", "ch_area0")["d"])][::2]
    assert (min(area), max(area)) == (line[0][0], line[-1][0])  # fill and line move together
    ring = max(boxes[i][2] for i in boxes if i.startswith("dn_slice"))
    assert min(boxes[i][0] for i in boxes if i.startswith("dn_key")) >= ring or boxes["dn_key0"][1] > boxes["dn_slice0"][3]
    text = "".join(e["text"] + " " for e in c["elements"] if e["id"].startswith("rt_"))
    assert "inside it." in text and "with bold" in text


def test_charts_have_a_heading_and_tables_align_text_numbers():
    s.create_canvas("c", 1000, 600)
    s.batch("c", [CHART, {"op": "add_table", "id": "t", "x": 0, "y": 320, "columns": ["Shop", "Total", "Goal"],
                          "rows": [["Ada", "₺62.480", {"text": "%96", "color": "#ff0000"}], ["Bo", "₺1.200", "%108"]]}])
    assert el("c", "ch_title")["text"] == "Sales"
    assert [el("c", f"t_r0c{i}")["anchor"] for i in range(3)] == ["middle-left", "middle-right", "middle-right"]
    assert el("c", "t_r0c2")["text"] == "%96" and el("c", "t_r0c2")["style"]["fill"] == "#ff0000"


def test_a_custom_theme_gets_no_scifi_card():
    s.set_theme(colors={"surface": "#ffffff", "text": "#221a14"}, styles={"panel": {"fill": "$surface"}, "body": {"font": "Inter"}})
    s.create_canvas("c", 400, 300)
    s.add_stat_card("c", 10, 10, label="Sales", value="₺143", id="k")
    s.add_stat_card("c", 10, 120, label="Sales", value="₺143", id="r", radius=22)
    assert el("c", "k_bg").get("corner") in (None, "round") and el("c", "k_val")["font"] == "Inter"
    assert el("c", "r_bg")["radius"] == 22


def test_glow_of_a_transparent_outline_stays_outside():
    s.create_canvas("c", 120, 120, background="#000000")
    s.add_rect("c", 20, 20, 80, 80, fill="#00000000", stroke={"color": "#dca94a", "width": 3}, style={"glow": {"color": "#dca94a@0.8", "blur": 12}})
    img = np.asarray(s.store().renderer(s.store().get("c")).render(include_background=True).convert("RGB"))
    assert img[60, 60].max() < 12 and img[60, 16].max() > 15


def test_turkish_i_keeps_its_dot_in_small_capitals():
    def top(text, **kw):
        s.create_canvas("t", 200, 80, background="#000000")
        s.add_text("t", text, 10, 40, size=40, font="Cinzel", color="#ffffff", anchor="middle-left")
        for key, value in kw.items():
            el("t", s.store().get("t")["elements"][0]["id"])[key] = value
        img = np.asarray(s.store().renderer(s.store().get("t")).render(include_background=True).convert("L"))
        s.delete_canvas("t")
        return int(np.nonzero(img.max(1) > 100)[0][0])

    assert top("i", lang="tr") < top("i") - 4


def test_long_pages_scroll_and_guides_are_reachable(tmp_path):
    s.create_canvas("tall", 390, 1800)
    assert "tall=h>w*2.2" in page(tmp_path, "tall")
    assert "add_chart" in tools_design.guide("cheatsheet") and "inner" in tools_design.guide("program")
    with pytest.raises(ValueError, match="spec is empty"):
        s.define("style", "empty", {})
    assert "mode" in inspect.signature(s.update_canvas).parameters


@pytest.mark.parametrize("size", [(400, 300), (390, 1500), (640, 360)])
def test_verify_export_compares_narrow_and_tall_pages(size):
    from uiforge_mcp.studio_ui import _find_chromium_app_browser
    from uiforge_mcp.tools_review import verify_export
    if not _find_chromium_app_browser():
        pytest.skip("no Chromium browser")
    s.create_canvas("n", *size, background="#101418")
    s.add_rect("n", 10, 20, 120, 60, fill="#22d3ee")
    assert json.loads(verify_export("n", "web")[1])["difference"] < 0.005


def test_phone_title_keeps_its_side_and_long_cells_fit():
    s.create_canvas("d", 1200, 500, background="#ffffff")
    s.batch("d", [{"op": "add_text", "id": "h", "text": "A title of some width", "x": 32, "y": 40, "size": 24},
                  {"op": "add_table", "id": "t", "x": 32, "y": 90, "width": 1100, "columns": ["Shop", "Revenue", "Cups", "Goal", "Manager"],
                   "rows": [["Old Town", "$5,120", "548", "102%", "Jonas Weberling"], ["Park", "$3,053", "309", "88%", "Noah Berg"]]}])
    tools_workflow.resize_canvas("d", 390, reflow=True)
    r = s.store().renderer(s.store().get("d"))
    assert r.element_box(el("d", "h"))[0] < 24
    assert r.element_box(el("d", "t_r0c4"))[2] <= r.element_box(el("d", "t_bg"))[2] - 4
