"""Live data in every export: one meaning of an expression, and nothing dropped without saying so."""
import json
import re
import shutil
import subprocess

import pytest

from uiforge_mcp import bindgen
from uiforge_mcp import server as s
from uiforge_mcp.store import Store


@pytest.fixture()
def hud(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    s.create_canvas("hud", 400, 200)
    s.batch("hud", [
        {"op": "add_rect", "id": "bar", "x": 20, "y": 20, "width": 200, "height": 20, "fill": "#ff0000"},
        {"op": "add_text", "id": "name", "text": "HP {hp}", "x": 20, "y": 60, "size": 20, "color": "#ffffff"},
        {"op": "add_text", "id": "gold", "text": "0", "x": 20, "y": 100, "size": 20, "color": "#ffffff"},
        {"op": "add_button", "id": "hit", "x": 240, "y": 100, "label": "Hit"},
        {"op": "add_dropdown", "id": "lang", "x": 240, "y": 20, "width": 140, "options": ["Türkçe"]},
        {"op": "add_toggle", "id": "snd", "x": 240, "y": 160, "label": "Işık"}])
    s.set_binding("hud", data={"hp": 70, "gold": 1500, "open": True}, target="bar", property="width", expr="hp / 100 * 200")
    s.set_binding("hud", target="gold", property="text", expr="concat('$', format_num(gold))")
    s.set_interaction("hud", "group:hit", "click", "set_data", data={"hp": "=max(hp - 10, 0)", "open": "=not open"}, when="hp > 0")
    yield tmp_path
    s.set_store(None)


def test_every_engine_updates_text_and_names_what_it_cannot(hud):
    marks = {"wpf": "gold.Text = E.S(", "avalonia": "gold.Text = E.S(", "winui": "gold.Text = E.S(", "unity": ".text = E.S(",
             "unity-ugui": ".text = E.S(", "roblox": ".Text = E.S(", "qt-qml": "root.gold", "imgui": "uifx::S("}
    for engine, mark in marks.items():
        out = s.export_screen("hud", engine, out_dir=str(hud / engine))
        code = "".join(p.read_text(encoding="utf-8") for p in (hud / engine).iterdir() if p.suffix in (".cs", ".luau", ".qml", ".hpp"))
        assert mark in code, engine
        assert "HP " in code and (engine == "imgui") == ("bar.width" in str(out.get("unsupported_bindings"))), engine
    assert len(s.export_screen("hud", "unreal", out_dir=str(hud / "ue"))["unsupported_bindings"]) == 3


def test_scale_of_a_bound_bar_uses_the_width_it_was_cut_with(hud):
    s.export_screen("hud", "wpf", out_dir=str(hud / "w"))
    code = (hud / "w" / "Hud.xaml.cs").read_text(encoding="utf-8")
    assert float(re.search(r"bar\.Width = Math\.Max\(0, E\.N\(.*\) \* ([\d.]+)\);", code)[1]) == pytest.approx(1, abs=0.03)


def test_wpf_controls_keep_their_design_and_fonts(hud):
    s.export_screen("hud", "wpf", out_dir=str(hud / "w"))
    xaml = (hud / "w" / "Hud.xaml").read_text(encoding="utf-8")
    assert "ComboBox.Template" in xaml and "CheckBox.Template" in xaml and 'FontFamily="./#Inter' in xaml


def test_computed_values_and_conditions_reach_the_engines(hud):
    s.export_screen("hud", "wpf", out_dir=str(hud / "w"))
    assert 'if (E.B(E.Gt(this["hp"], 0.0)))' in (hud / "w" / "HudViewModel.cs").read_text(encoding="utf-8")
    s.export_screen("hud", "godot", out_dir=str(hud / "g"))
    gd = (hud / "g" / "hud_controller.gd").read_text(encoding="utf-8")
    assert '"max(hp - 10, 0)": func(): return' in gd and 'if rule.has("when") and not _exprs' in gd
    s.export_web(["hud"], out_dir=str(hud / "web"), single_file=True)
    page = (hud / "web" / "index.html").read_text(encoding="utf-8")
    assert '"js": "Math.max(' in page and '<html lang="tr"' in page and 'role="button"' in page


def test_rules_an_engine_leaves_out_are_named(hud):
    s.set_interaction("hud", "canvas", "timer:2", "set_data", data={"hp": 50})
    left = {e: s.export_screen("hud", e, out_dir=str(hud / e)).get("unsupported_interactions") for e in ("godot", "unity", "wpf", "roblox")}
    assert left["godot"] is None and left["unity"] is None
    assert left["wpf"] == ["canvas timer:2 -> set_data"]
    assert len(left["roblox"]) >= 2


def test_interaction_mistakes_are_refused(hud):
    with pytest.raises(ValueError):
        s.set_interaction("hud", "canvas", "timer:0", "set_data", data={"hp": 1})
    with pytest.raises(ValueError):
        s.set_interaction("hud", "canvas", "load", "set_data", data={"hp": "=nope + 1"})
    with pytest.raises(ValueError):
        s.set_interaction("hud", "canvas", "load", "set_data", data={"hp": 1}, when="__import__('os')")


def test_hand_written_code_survives_the_next_export(hud):
    s.export_screen("hud", "godot", out_dir=str(hud / "g"))
    path = hud / "g" / "hud_controller.gd"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("\n\n# uiforge:end", "\nfunc mine() -> int: return 7\n# uiforge:end"), encoding="utf-8")
    assert s.export_screen("hud", "godot", out_dir=str(hud / "g"))["kept_code"] == ["hud_controller.gd"]
    assert path.read_text(encoding="utf-8").count("func mine()") == 1


def test_imgui_floats_are_valid_cpp(hud):
    s.export_screen("hud", "imgui", out_dir=str(hud / "i"))
    code = (hud / "i" / "hud_ui.hpp").read_text(encoding="utf-8")
    assert not re.search(r"(?<![\w.])\d+f\b", code)


CASES = ["a + b", "sin(30) * 2", "round(cos(a * 8), 4)", "a / z", "a // 2", "b % 4", "not t", "a < b or t", "1 < a < 10", "where(a > 5, 'x', 'y')", "clamp(b)",
         "round(2.345, 2)", "pct(a, 30)", "format_num(1234567.891, 2)", "concat(n, ' ', a)", "min(a, b, 1)", "n == 'Ada'"]


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_web_expressions_mean_the_same_as_python(tmp_path):
    from uiforge_mcp.binding import eval_expr, js_expr
    data = {"a": 7.5, "b": -3, "z": 0, "t": True, "n": "Ada"}
    js = "const d=" + json.dumps(data) + ";console.log(JSON.stringify([" + ",".join(js_expr(e) for e in CASES) + "]))"
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30).stdout)
    for expr, value in zip(CASES, got):
        want = eval_expr(expr, data)
        assert value == (pytest.approx(want) if isinstance(want, float) else want), expr


def test_runtimes_offer_every_function_the_emitter_calls():
    names = {*bindgen._FN.values(), *bindgen._BIN.values(), *bindgen._CMP.values(), "Neg", "Not", "And", "Or"}
    for n in names:
        assert f"object {n}(" in bindgen.CS_RUNTIME, n
        assert f"V {n}(" in bindgen.CPP_RUNTIME, n
        assert f"function E.{n}(" in bindgen.LUAU_RUNTIME, n
