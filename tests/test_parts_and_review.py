"""Rich text, charts, tables, reflow, new paint and motion, comparison, notes and imports."""
import json

import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import animation as anim
from uiforge_mcp import server as s
from uiforge_mcp.store import Store


@pytest.fixture()
def c(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    s.create_canvas("c", 800, 600, background="#101018")
    yield "c"
    s.set_store(None)


def els(canvas="c"):
    return s.store().get(canvas)["elements"]


def test_rich_text_sets_spans_on_one_baseline_and_wraps(c):
    out = s.add_rich_text(c, 20, 20, [{"text": "Can "}, {"text": "75", "size": 40, "weight": 700}, {"icon": "heart"}, {"text": " kaldı"}])
    texts = [e for e in els() if e["type"] == "text"]
    assert [t["text"] for t in texts] == ["Can", "75", "kaldı"] and len({t["y"] for t in texts}) == 1
    assert texts[0]["x"] < texts[1]["x"] < texts[2]["x"] and out["bbox"][2] > 100
    s.add_rich_text(c, 20, 200, [{"text": "bir iki üç dört beş altı yedi sekiz"}], size=20, max_width=120, id="w")
    assert len([e for e in els() if e["id"].startswith("w_")]) >= 3
    with pytest.raises(ValueError, match="unknown keys"):
        s.add_rich_text(c, 0, 0, [{"text": "a", "colr": "#fff"}])


def test_charts_scale_real_numbers(c):
    s.add_chart(c, 0, 0, [10, 20, -5], kind="bar", labels=["a", "b", "c"], id="b")
    bars = {e["id"]: e for e in els() if e["id"].startswith("b_bar")}
    assert bars["b_bar0_1"]["height"] == pytest.approx(2 * bars["b_bar0_0"]["height"], rel=0.01)
    assert bars["b_bar0_2"]["y"] == pytest.approx(bars["b_bar0_0"]["y"] + bars["b_bar0_0"]["height"], abs=0.1)
    for kind in ("line", "area", "donut", "spark"):
        s.add_chart(c, 400, 0, [{"name": "x", "values": [3]}, {"name": "y", "values": [1, 2, 3]}], kind=kind)
    with pytest.raises(ValueError):
        s.add_chart(c, 0, 0, [], kind="bar")


def test_table_aligns_numbers_right(c):
    s.add_table(c, 0, 0, ["Ad", {"title": "Puan", "key": "p"}], [["Ada", 12], ["Can", 9]], id="t", selected=1)
    by_id = {e["id"]: e for e in els()}
    assert by_id["t_r0c1"]["anchor"] == "middle-right" and by_id["t_r0c0"]["anchor"] == "middle-left" and "t_sel" in by_id


def test_narrow_reflow_keeps_everything_on_the_page(c):
    s.batch(c, [{"op": "add_text", "text": "Başlık", "x": 40, "y": 20, "size": 30},
                {"op": "repeat", "count": 3, "as": "i", "do": [
                    {"op": "add_stat_card", "id": "k{i}", "x": "40 + i*250", "y": 80, "width": 230, "label": "Kart", "value": "{i}"}]},
                {"op": "add_frame", "id_prefix": "f", "x": 40, "y": 200, "width": 720, "height": 300, "preset": "glass_card"},
                {"op": "add_scroll", "id": "list", "x": 70, "y": 260, "width": 660, "height": 200, "items": ["a", "b"]}])
    before = {e["id"] for e in els()}
    out = s.resize_canvas(c, 390, reflow=True)
    st = s.store()
    r = st.renderer(st.get(c))
    boxes = {e["id"]: r.element_box(e) for e in r.canvas["elements"]}
    assert set(boxes) == before and out["height"] > 600
    assert all(b[0] >= -1 and b[2] <= 391 for b in boxes.values()), {k: b for k, b in boxes.items() if b[2] > 391 or b[0] < -1}
    frame = boxes[next(k for k in boxes if k.startswith("f_"))]
    assert frame[1] < boxes["list"][1] and boxes["list"][3] < frame[3]
    assert boxes["k0_bg"][3] <= boxes["k1_bg"][1]  # cards stack
    s.undo(c)
    assert s.store().get(c)["width"] == 800


def test_responsive_page_carries_a_phone_layout(c, tmp_path):
    s.add_button(c, 500, 40, label="Go")
    for single in (True, False):
        s.export_web([c], out_dir=str(tmp_path / str(single)), layout="responsive", single_file=single)
        page = (tmp_path / str(single) / "index.html").read_text(encoding="utf-8")
        assert "@media (max-width:" in page and "} @media" not in page.replace("}@media", "")


def test_mesh_shader_texture_loop_and_backdrop(c, tmp_path):
    pic = tmp_path / "p.png"
    Image.new("RGB", (8, 8), (255, 0, 0)).save(pic)
    s.batch(c, [
        {"op": "add_rect", "x": 0, "y": 0, "width": 100, "height": 100, "fill": {"type": "mesh", "points": [[0, 0, "#ff0000"], [1, 1, "#0000ff"]]}},
        {"op": "add_rect", "x": 200, "y": 0, "width": 100, "height": 100, "fill": {
            "type": "shader", "image": str(pic), "code": "s = 0\nfor i in range(4): s = s + 0.25\nr = tex_r(u, v) * s; g = 0; b = 0"}},
        {"op": "add_rect", "x": 200, "y": 200, "width": 100, "height": 100, "fill": "#00ff00"},
        {"op": "add_rect", "x": 200, "y": 200, "width": 50, "height": 100, "style": {"fill": "none",
            "backdrop_shader": {"code": "r = tex_g(u, v); g = 0; b = 0"}}}])
    st = s.store()
    px = np.asarray(st.renderer(st.get(c)).render(include_background=True).convert("RGB")).astype(int)
    assert px[5, 5][0] > 180 and px[95, 95][2] > 180
    assert px[50, 250][0] > 240 and px[250, 220][0] > 240 and px[250, 220][1] < 20 and px[250, 280][1] > 240
    for bad in ({"type": "mesh", "points": [[0, 0, "#fff"]]}, {"type": "shader", "code": "r = tex_r(u, v); g = 0; b = 0"},
                {"type": "shader", "code": "for i in range(999): r = 1\ng = 0; b = 0"}):
        with pytest.raises(ValueError):
            s.add_rect(c, 0, 0, 9, 9, fill=bad)


def test_springs_and_path_morphing():
    soft = {"spring": {"stiffness": 180, "damping": 8}}
    values = [anim.ease(soft, t / 50) for t in range(51)]
    assert values[0] == 0 and values[-1] == 1 and max(values) > 1.2 and abs(values[45] - 1) < 0.05
    assert max(anim.ease({"spring": {"stiffness": 100, "damping": 40}}, t / 50) for t in range(51)) <= 1.0001
    with pytest.raises(ValueError):
        anim.parse_ease({"spring": {"stifness": 1}})
    a, b = "M0 0 L10 0 L10 10 L0 10 Z", "M0 0 L20 0 L20 20 L0 20 Z"
    assert anim.morph_path(a, b, 0) == a and anim.morph_path(a, b, 1) == b
    nums = [float(v) for v in anim.morph_path(a, b, 0.5).replace("M", " ").replace("L", " ").replace("Z", " ").split()]
    assert max(nums) == pytest.approx(15, abs=0.2) and min(nums) == pytest.approx(0, abs=0.2)


def test_comparison_measures_and_points_at_the_difference(c, tmp_path):
    s.add_rect(c, 0, 0, 100, 100, fill="#ffffff")
    path = tmp_path / "ref.png"
    s.export_png(c, path=str(path), include_background=True)
    same = json.loads(s.compare_to(c, str(path))[1])
    assert same["difference"] < 0.002 and same["largest_differences"] == []
    s.add_rect(c, 600, 450, 200, 150, fill="#ff0000")
    worst = json.loads(s.compare_to(c, str(path))[1])["largest_differences"][0]["region_xywh"]
    assert worst[0] >= 600 and worst[1] >= 400


def test_notes_survive_undo_and_name_the_element(c):
    s.add_rect(c, 10, 10, 50, 50, id="box")
    s.add_rect(c, 200, 10, 50, 50, id="other")
    assert s.add_note(c, "daha büyük", x=20, y=20)["note"]["element"] == "box"
    s.undo(c)
    assert s.get_notes()["notes"][0]["text"] == "daha büyük"
    assert s.resolve_note(c, "n1", reply="tamam")["open"] == 0 and s.get_notes()["notes"] == []


def test_groups_nest_and_transform_as_one_piece(c):
    s.batch(c, [{"op": "add_rect", "id": "a", "x": 100, "y": 100, "width": 100, "height": 100, "group": "panel"},
                {"op": "add_rect", "id": "b", "x": 180, "y": 180, "width": 20, "height": 20, "group": "panel/icon"}])
    s.transform_elements(c, group="panel", scale=2, pivot=[100, 100])
    st = s.store()
    r = st.renderer(st.get(c))
    boxes = {e["id"]: [round(v) for v in r.element_box(e)] for e in r.canvas["elements"]}
    assert boxes == {"a": [100, 100, 300, 300], "b": [260, 260, 300, 300]}


def test_review_can_be_told_what_is_on_purpose(c):
    s.add_text(c, "gizli", 20, 20, id="wm", color="#15151f")
    assert any(i["check"] == "contrast" for i in s.review_canvas(c)["issues"])
    out = s.review_canvas(c, ignore=["contrast:wm"])
    assert not any(i["check"] == "contrast" for i in out["issues"]) and 0 <= out["composition"]["empty_share"] <= 1


def test_live_list_uses_bound_rows(c, tmp_path):
    s.set_binding(c, data={"bag": [{"title": "Kılıç", "badge": "x1"}, {"title": "İksir"}]})
    s.batch(c, [{"op": "add_scroll", "id": "l", "x": 0, "y": 0, "bind": "bag"},
                {"op": "repeat", "over": "bag", "as": "row", "do": [{"op": "add_text", "id": "r{i}", "text": "{row.title}", "x": 400, "y": "i*30"}]}])
    assert [e["text"] for e in els() if e["type"] == "text"] == ["Kılıç", "İksir"]
    s.export_web([c], out_dir=str(tmp_path / "w"))
    page = (tmp_path / "w" / "index.html").read_text(encoding="utf-8")
    assert 'data-list="bag"' in page and page.count('class="scroll-item"') == 2
    s.export_screen(c, "wpf", out_dir=str(tmp_path / "x"))
    assert "Kılıç" in (tmp_path / "x" / "C.xaml").read_text(encoding="utf-8")


def test_library_moves_between_projects_only_on_request(c, tmp_path):
    s.define("component", "tag", {"build": [{"op": "add_rect", "x": 0, "y": 0, "width": "100%", "height": 20}]})
    folder = s.store().workspace
    s.set_store(Store(tmp_path / "other"))
    assert s.get_library().get("components") is None
    assert s.copy_library(str(folder))["copied"] == ["tag"]
    with pytest.raises(ValueError, match="no library"):
        s.copy_library(str(tmp_path / "nothing"))


def test_svg_use_and_text_are_imported(c):
    out = s.add_svg(c, '<svg viewBox="0 0 100 50"><defs><rect id="q" width="10" height="10"/></defs><use href="#q" x="20"/>'
                       '<text x="50" y="30" font-size="10" text-anchor="middle" fill="#ff0000">Merhaba</text></svg>', 0, 0, 200, 100)
    text = next(e for e in els() if e["type"] == "text")
    assert len(out["ids"]) == 2 and text["text"] == "Merhaba" and text["size"] == 20 and text["x"] == 100


def test_html_import_places_what_the_browser_laid_out(c):
    from uiforge_mcp.studio_ui import _find_chromium_app_browser
    if not _find_chromium_app_browser():
        pytest.skip("no Chromium browser")
    s.import_html('<body style="margin:0;background:#fff"><div style="position:absolute;left:30px;top:40px;width:200px;height:80px;'
                  'background:#123456;border-radius:12px"><p style="margin:10px;color:#fff">Selam</p></div></body>', "page", 600, 400)
    box = next(e for e in els("page") if e["type"] == "rect")
    assert (box["x"], box["y"], box["width"], box["height"], box["radius"]) == (30, 40, 200, 80, 12)
    assert box["style"]["fill"] == "#123456" and next(e for e in els("page") if e["type"] == "text")["text"] == "Selam"
