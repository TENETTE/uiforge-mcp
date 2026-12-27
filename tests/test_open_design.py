"""The drawing language, user-defined building blocks and honest feedback about mistakes."""
import json

import pytest

from uiforge_mcp import server as s
from uiforge_mcp.store import Store


@pytest.fixture()
def c(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    s.create_canvas("c", 800, 600)
    yield "c"
    s.set_store(None)


def el(eid, canvas="c"):
    st = s.store()
    return st.find(st.get(canvas), eid)


def test_misspelled_names_are_reported(c):
    out = s.batch(c, [{"op": "add_rect", "id": "r", "x": 1, "y": 1, "width": 9, "height": 9, "raduis": 4,
                       "style": {"shadw": {"blur": 3}}},
                      {"op": "add_button", "x": 50, "y": 50, "lable": "Go"}])
    text = " ".join(out["warnings"])
    assert "raduis (did you mean radius?)" in text and "shadw (did you mean shadow?)" in text
    assert "lable (did you mean label?)" in text
    assert "spanz" in str(s.update_element(c, "r", {"spanz": 1}))
    s.add_rect(c, 0, 0, 9, 9, id="clean")
    assert "warnings" not in s.update_element(c, "clean", {"meta": {"spanz": 1}})


def test_tool_arguments_the_sdk_would_drop_are_reported(c):
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    args = {"canvas": c, "x": 0, "y": 0, "width": 9, "height": 9, "colour": "#fff"}
    res = anyio.run(lambda: s.mcp.call_tool("add_rect", args))
    assert "colour (did you mean fill?)" in str(res)
    assert "ignored_arguments" not in str(anyio.run(lambda: s.mcp.call_tool("list_canvases", {})))


def test_composites_without_ids_can_repeat(c):
    ops = [{"op": "add_button", "x": 0, "y": 0}, {"op": "add_slot", "x": 0, "y": 60},
           {"op": "add_progress_bar", "x": 0, "y": 200}, {"op": "add_gauge", "cx": 500, "cy": 200},
           {"op": "add_tabs", "x": 0, "y": 300, "items": ["a", "b"]}, {"op": "add_stat_card", "x": 0, "y": 400},
           {"op": "add_frame", "x": 300, "y": 300, "width": 200, "height": 200}]
    out = s.batch(c, ops * 2)
    groups = {e.get("group") for e in s.store().get(c)["elements"]}
    assert {"btn", "btn2", "slot", "slot2", "rpg_gold", "rpg_gold2"} <= groups
    assert set(out["frames"]) == {"rpg_gold", "rpg_gold2"}


def test_batch_reports_every_mistake_and_changes_nothing(c):
    before = json.dumps(s.store().get(c))
    with pytest.raises(ValueError) as err:
        s.batch(c, [{"op": "add_rect", "x": 1, "y": 1, "width": 5, "height": 5}, {"op": "add_rect", "x": 1},
                    {"op": "add_rekt"}, {"op": "create_canvas", "name": "new", "width": 5, "height": 5},
                    {"op": "set_theme", "colors": {"primary": "#123456"}}, {"op": "add_text", "x": 0, "y": 0}])
    text = str(err.value)
    assert "operation 1" in text and "did you mean 'add_rect'" in text and "operation 5" in text
    assert json.dumps(s.store().get(c)) == before
    assert set(s.store().canvases) == {"c"} and s.store().theme["colors"] == {}


def test_batch_can_draw_on_several_canvases(c):
    s.batch(c, [{"op": "create_canvas", "name": "d", "width": 50, "height": 50},
                {"op": "add_rect", "canvas": "d", "id": "r", "x": 1, "y": 1, "width": 5, "height": 5}])
    assert el("r", "d") and s.store().get(c)["elements"] == []


def test_variables_loops_conditions_and_relative_sizes(c):
    s.set_theme(numbers={"space": 10})
    s.batch(c, [
        {"op": "let", "g": 16, "w": "g * 5"},
        {"op": "add_rect", "id": "panel", "x": 100, "y": 50, "width": "50% - g", "height": 300},
        {"op": "repeat", "count": 3, "as": "i", "do": [
            {"op": "add_rect", "id": "s{i}", "x": "panel.left + i * (w + $space)", "y": "panel.bottom - 80",
             "width": "w", "height": 70, "style": {"opacity": "=1 - i / 4"}},
            {"op": "add_text", "id": "t{i}", "when": "i > 0", "text": "{i + 1}. {hp}", "x": "s0.right", "y": 10}]},
        {"op": "add_rect", "id": "after", "x": "prev.right + 5", "y": "canvas.bottom - 20", "width": "25%", "height": 9},
    ])
    assert el("panel")["width"] == 384
    assert [el(f"s{i}")["x"] for i in range(3)] == [100, 190, 280] and el("s2")["y"] == 270
    assert el("s2")["style"]["opacity"] == 0.5
    assert el("t1")["text"] == "2. {hp}" and el("t1")["x"] == 180  # live {hp} placeholder stays
    assert el("after")["y"] == 580 and el("after")["width"] == 200
    with pytest.raises(ValueError, match="no element"):
        s.batch(c, [{"op": "add_rect", "x": "nope.right", "y": 0, "width": 5, "height": 5}])


def test_let_tells_measures_from_words(c):
    s.batch(c, [{"op": "add_frame", "id_prefix": "f", "x": 0, "y": 0, "width": 400, "height": 300},
                {"op": "let", "n": 4, "w": "(f.inner.width - 30) / n", "title": "Kayıp kılıç (nadir)", "copy": "n"},
                {"op": "add_text", "id": "t", "text": "{title} {copy}", "x": 0, "y": 0},
                {"op": "add_rect", "id": "r", "x": 0, "y": 0, "width": "w", "height": 5}])
    inner = s.store().get(c)["_boxes"]["f"]
    assert el("t")["text"] == "Kayıp kılıç (nadir) 4" and el("r")["width"] == pytest.approx((inner[2] - 30) / 4)


def test_repeat_keeps_the_authors_n(c):
    s.batch(c, [{"op": "let", "n": 2}, {"op": "repeat", "count": 4, "as": "i", "do": [
        {"op": "add_rect", "id": "q{i}", "x": "i % n * 10", "y": "i // n * 10", "width": 5, "height": 5}]}])
    assert (el("q3")["x"], el("q3")["y"]) == (10, 10)


def test_repeat_over_rows_inside_a_stack(c):
    s.batch(c, [{"op": "add_stack", "x": 0, "y": 0, "width": 200, "gap": 10, "children": [
        {"op": "repeat", "over": [{"n": "Kılıç"}, {"n": "Kalkan"}], "as": "row", "do": [
            {"op": "add_button", "id": "b{i}", "label": "{row.n}", "height": 40}]}]}])
    assert el("b1_label")["text"] == "KALKAN" and el("b1_bg")["y"] == 50


def test_component_follows_its_size_and_keeps_ids_private(c):
    s.define("component", "quest", {
        "params": {"title": "Görev", "tone": "#ff0000"},
        "build": [{"op": "add_rect", "id": "bg", "x": 0, "y": 0, "width": "100%", "height": "100%", "fill": "{tone}"},
                  {"op": "add_rect", "id": "dot", "x": "100% - 20", "y": 5, "width": 10, "height": 10, "clip": "bg"},
                  {"op": "add_text", "id": "t", "text": "{title}", "x": "8", "y": "bg.cy - 6"}]})
    out = s.batch(c, [{"op": "quest", "id": "a", "x": 10, "y": 20, "width": 300, "height": 60},
                      {"op": "quest", "x": "a.right + 10", "y": 20, "width": 100, "height": 60, "title": "Av", "tne": 1}])
    assert el("a_dot")["x"] == 290 and el("a_dot")["clip"] == "a_bg" and el("a_t")["text"] == "Görev"
    assert el("quest_bg")["x"] == 320 and el("quest_dot")["x"] == 400 and el("quest_t")["text"] == "Av"
    assert "tne" in str(out["warnings"])
    assert Store(s.store().workspace).library["components"]["quest"]  # saved with the project
    s.define("component", "loop", {"build": [{"op": "loop"}]})
    with pytest.raises(ValueError, match="nests deeper"):
        s.batch(c, [{"op": "loop"}])


def test_own_frame_style_and_icon_work_like_built_in_ones(c, tmp_path):
    s.define("frame", "plank", {"inner": [12, 30, 12, 12], "build": [
        {"op": "add_rect", "id": "b", "x": 0, "y": 0, "width": "100%", "height": "100%", "style": {"material": "wood"}}]})
    assert s.add_frame(c, 10, 10, 200, 100, preset="plank")["inner_box"] == [22, 40, 176, 58]
    s.define("style", "brutalist", {"base": "minimal", "colors": {"primary": "#ff00ff"}, "corner": "cut",
                                    "styles": {"button": {"fill": "$primary", "stroke": {"color": "#000", "width": 4}}}})
    assert s.set_theme(style_preset="brutalist")["profile"]["style_preset"] == "brutalist"
    s.define("icon", "anchor", {"d": "M12 3 V21", "mode": "stroke"})
    folder = tmp_path / "icons"
    folder.mkdir()
    (folder / "leaf.svg").write_text('<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="12"/></svg>', encoding="utf-8")
    got = s.define("icon", "my_", folder=str(folder))
    assert got["icons"] == ["my_leaf"] and "license" in got["note"]
    s.batch(c, [{"op": "add_icon", "name": "anchor", "x": 0, "y": 0}, {"op": "add_button", "x": 0, "y": 200, "icon": "my_leaf"}])
    with pytest.raises(ValueError, match="define"):
        s.add_icon(c, "nope_nope", 0, 0)
    s.define("icon", "anchor")
    assert s.get_library()["icons"] == ["my_leaf"]


def test_explain_gives_editable_operations_and_draws_nothing(c):
    ops = s.batch(c, [{"op": "add_button", "id": "ok", "x": 0, "y": 0, "label": "Tamam", "icon": "check"}], explain=True)["operations"]
    assert s.store().get(c)["elements"] == [] and {"add_rect", "add_path", "add_text", "set_state"} <= {o["op"] for o in ops}
    s.batch(c, ops)
    assert el("ok_label")["text"] == "TAMAM" and "hover" in s.store().get(c)["states"]


def test_png_without_background_says_so(c):
    s.update_canvas(c, background="#112233")
    assert "include_background" in str(s.export_png(c)["warnings"])
    assert "warnings" not in s.export_png(c, include_background=True)


@pytest.mark.parametrize("preset", ["kids", "cartoon", "stylized", "minimal", "web_saas", "scifi", "dark_fantasy",
                                    "realistic", "photorealistic"])
def test_every_style_is_readable_and_uses_its_own_look(c, preset):
    s.set_theme(style_preset=preset)
    s.update_canvas(c, background="$bg")
    s.batch(c, [{"op": "add_button", "id": "b", "x": 10, "y": 10, "label": "Oyna"},
                {"op": "add_button", "id": "d", "x": 10, "y": 70, "label": "Sıfırla", "variant": "danger"},
                {"op": "add_slot", "id": "s", "x": 220, "y": 10, "width": 96, "height": 96, "layout": "square",
                 "icon": "gem", "rarity": "legendary", "label": "Esya"},
                {"op": "add_stat_card", "id": "k", "x": 340, "y": 10, "label": "Gelir", "value": "10", "badge": "+1"},
                {"op": "add_progress_bar", "id": "p", "x": 10, "y": 160, "label": "Can"},
                {"op": "add_toggle", "id": "t", "x": 10, "y": 220, "label": "Ses"},
                {"op": "add_input", "id": "i", "x": 10, "y": 290, "label": "Ad", "placeholder": "Ad yaz"}])
    assert el("b_bg")["style"] == {"use": "button"} and el("s_bg")["style"]["use"] == "panel"
    bad = [i for i in s.review_canvas(c)["issues"] if i["check"] in ("contrast", "tokens")]
    assert not bad, bad
    assert el("k_label")["text"] == "GELİR"  # Turkish recognised by the other labels


def test_own_button_style_reaches_every_button(c):
    s.set_theme(colors={"primary": "#123456", "text": "#ffffff", "surface": "#222222", "bg": "#000000"},
                styles={"button": {"fill": "$primary"}, "panel": {"fill": "$surface"}, "slot": {"fill": "#ffffff"}})
    s.batch(c, [{"op": "add_button", "id": "a", "x": 0, "y": 0, "accent": "#ffee00"},
                {"op": "add_slot", "id": "s", "x": 0, "y": 60, "label": "Bir"}])
    assert el("a_bg")["style"]["fill"] == "#ffee00" and el("a_label")["style"]["fill"] == "#060b14"
    assert el("s_bg")["style"]["use"] == "slot" and el("s_label")["style"]["fill"] == "#060b14"


def test_equal_slots_share_one_text_size(c):
    s.batch(c, [{"op": "add_slot", "id": "a", "x": 0, "y": 0, "width": 90, "height": 90, "layout": "square", "label": "Ok"},
                {"op": "add_slot", "id": "b", "x": 100, "y": 0, "width": 90, "height": 90, "layout": "square",
                 "label": "Ejder Mücevheri Kolyesi"}])
    st = s.store()
    r = st.renderer(st.get(c))
    from uiforge_mcp.render import TextLayout, resolve_style
    sizes = {round(TextLayout(e, resolve_style(e["style"], st.theme), st.fonts, 4.0).size, 1)
             for e in r.canvas["elements"] if e["id"].endswith("_label")}
    assert len(sizes) == 1 and sizes.pop() < 12
