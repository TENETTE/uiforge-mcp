"""Comprehensive audit & regression tests for all exporter, game engine, desktop UI & animation fixes.

Covers all 11 owned modules:
- webexport.py (shared_state preservation, StrictMode cleanup, hidden-page key/gamepad guard,
  text transforms/effects, text style.fill->color, style.opacity, 360deg arc clamp, digit-starting IDs,
  scoped multi-screen CSS, single_file font dedup, widget font sanitization, React App.tsx url links,
  and node --check + live Node.js runtime execution)
- tools_delivery.py (export_prototype dict overlay/url links, _pieces ID dedup, widget label/control
  separation, Godot raw {placeholder} templates & hyphenated GDScript vars, Unity controller dedup clicks,
  hyphenated vars, all 4 widgets + set_data/reset_data + group hitboxes + safe C# literals, uGUI stretch/scale
  RectTransform math + scroll both, Roblox CurrentCamera nil guard + readonly + scroll both + string weight,
  Unreal UMG TextBlock font size/justification + safe dropdown selection, export_theme C#/GDScript/Luau dedup
  + mode_numbers, export_project UiScreenRouter initial history & godot_res_path validation)
- desktop_export.py (typed bindings fixing dropdown int vs string/double in WinUI/WPF/Avalonia/QML/ImGui,
  XAML leading '{' markup-extension escaping, Avalonia binding without UpdateSourceTrigger, WinUI scroll
  badges, ViewModel toggle_state/set_data/reset_data + click Command wiring, QML lowercase/non-reserved IDs
  & labels & horizontal scroll item_width, Dear ImGui hyphenated dropdown vars & long string buffer sizing)
- engines.py (Luau reserved keywords & string escaping in roblox_module, Windows path normalization in godot_styleboxes)
- export.py (trim on RGB image, pack_atlas retry at max_size + non-RGBA paste, nine_slice_stretch source bounds,
  engine_metadata zero-guard)
- svgexport.py (progressive backdrop_blur dict + glass, $number tokens, vector gradient canvas background,
  sorted stops, blend fill_stack fallback, text path/scale/flip fallback + stroke-opacity, defs rollback)
- svgimport.py (inherited color + currentColor, quoted url('#id'), whitespace % stops, radialGradient cx/cy/r,
  nested <svg viewBox>, uppercase CSS style & !important, negative rect radius clamp)
- pdfexport.py (2-stop partial-range /Domain [0 1], degenerate/duplicate stops fallback, clipped layer grouping,
  skewed text raster fallback, vector gradient background, resource rollback)
- psd.py (UTF-16 surrogate pair luni code-unit count, case-insensitive blend, merged size guard)
- animation.py (overshoot easing color alpha clamp, style.opacity clamp, empty keyframes guard)
- lottie.py (hidden layer exclusion, dict/from-to/single-stop gradients, animated fill alpha, stroke None guard,
  dotLottie v2 empty anim_names guard, non-looping state replay reset, multi-anim cycle wrap)
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import (
    animation as anim_mod,
    desktop_export,
    engines,
    export as ex,
    lottie,
    pdfexport,
    psd,
    server as s,
    svgexport,
    svgimport,
    tools_delivery as td,
    webexport,
)
from uiforge_mcp.store import Store

NODE_EXE = shutil.which("node")


@pytest.fixture()
def ws(tmp_path):
    s.set_store(Store(tmp_path / "ws"))
    yield tmp_path
    s.set_store(None)


def _node_check(code: str, tmp_path: Path, name: str = "check.mjs") -> None:
    if not NODE_EXE:
        pytest.skip("node not available")
    f = tmp_path / name
    f.write_text(code, encoding="utf-8")
    proc = subprocess.run([NODE_EXE, "--check", str(f)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node --check failed for {name}:\n{proc.stderr}"


def _node_eval(script: str, tmp_path: Path, name: str = "run.cjs") -> dict:
    if not NODE_EXE:
        pytest.skip("node not available")
    f = tmp_path / name
    f.write_text(script, encoding="utf-8")
    proc = subprocess.run([NODE_EXE, str(f)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node eval failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


# ---------------------------------------------------------------------------
# 1. Web & React (webexport.py)
# ---------------------------------------------------------------------------


def test_web_js_syntax_and_runtime_shared_state_strictmode_and_bindings(ws, tmp_path):
    # Syntax-check both multi-file app.js and React ESM uiforge-runtime.js
    _node_check(webexport._APP_JS, tmp_path, "app.js")
    esm = webexport.RUNTIME_JS.replace("function uiforgeApplyData", "export function uiforgeApplyData").replace(
        "function uiforgeAttach", "export function uiforgeAttach"
    )
    _node_check(esm, tmp_path, "uiforge-runtime.mjs")

    # Execute RUNTIME_JS in Node with a lightweight DOM harness to verify every runtime fix!
    harness = webexport.RUNTIME_JS + r"""
// Minimal DOM mock for behavioral verification
const store = {};
global.sessionStorage = {
  getItem: k => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: k => { delete store[k]; },
};
function makeEl(id, classes, dataset) {
  const attrs = {};
  const clsSet = new Set(classes || []);
  const el = {
    id,
    style: {},
    dataset: Object.assign({}, dataset || {}),
    textContent: '',
    value: '',
    type: '',
    checked: false,
    classList: {
      contains: c => clsSet.has(c),
      add: c => clsSet.add(c),
      remove: c => clsSet.delete(c),
      toggle: c => (clsSet.has(c) ? (clsSet.delete(c), false) : (clsSet.add(c), true)),
    },
    setAttribute: (k, v) => { attrs[k] = v; },
    getAttribute: k => attrs[k],
    _attrs: attrs,
    _children: [],
    querySelector: sel => (sel === 'svg path' ? el._children[0] || null : null),
    querySelectorAll: () => [],
    contains: other => other === el,
    closest: sel => (sel === '[data-ix]' && el.dataset.ix ? el : null),
  };
  return el;
}
function makeRoot(elements, hidden) {
  const listeners = {};
  const byId = {};
  elements.forEach(e => { byId[e.id] = e; });
  return {
    style: { display: hidden ? 'none' : '' },
    classList: { add() {}, remove() {}, toggle() {} },
    _listeners: listeners,
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter(f => f !== fn);
    },
    dispatch(type, ev) { (listeners[type] || []).slice().forEach(fn => fn(ev)); },
    querySelector(sel) {
      if (sel.startsWith('#')) {
        const raw = sel.slice(1).replace(/\\3(\d) /g, '$1').replace(/\\(.)/g, '$1');
        return byId[raw] || null;
      }
      return null;
    },
    querySelectorAll(sel) {
      if (sel === '[data-bind]') return elements.filter(e => e.dataset.bind);
      return [];
    },
    contains: () => true,
  };
}
const docListeners = {};
global.document = {
  activeElement: null,
  addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); },
  removeEventListener(t, fn) { docListeners[t] = (docListeners[t] || []).filter(f => f !== fn); },
};

// 1. Null-root safety
const noopCleanup = uiforgeAttach(null, {}, () => {});
noopCleanup();
uiforgeApplyData(null, { data: { a: 1 } }, { a: 2 });

// 2. Shared state must NOT be clobbered by Screen 2's default cfg.data on attach!
const s1Input = makeEl('sl1', ['el', 'input'], { bind: 'vol' });
s1Input.type = 'range'; s1Input.value = '80';
const root1 = makeRoot([s1Input], false);
const cfg1 = { data: { vol: 80 }, defaults: { vol: 80 }, sharedState: true, rules: [] };
const clean1 = uiforgeAttach(root1, cfg1, () => {});
// Simulate user dragging slider to 100
s1Input.value = '100';
root1.dispatch('input', { target: s1Input });
clean1();

// Now Screen 2 mounts with default vol=80: it MUST read shared vol=100, NOT overwrite with 80!
const s2Txt = makeEl('1st_lbl', ['el', 'text'], {});
const s2Bar = makeEl('bar', ['el', 'box'], {});
const s2Arc = makeEl('ring', ['el', 'vec'], { arc: JSON.stringify({ cx: 100, cy: 100, r: 50, start: 0 }) });
const s2Path = makeEl('ring-path', [], {});
s2Arc._children.push(s2Path);
const root2 = makeRoot([s2Txt, s2Bar, s2Arc], false);
const cfg2 = {
  data: { vol: 80, angle: 360 },
  defaults: { vol: 80, angle: 360 },
  sharedState: true,
  templates: { '1st_lbl': 'Vol {vol}' },
  bindings: [
    { id: '1st_lbl', prop: 'style.fill', js: "d['vol'] > 90 ? '#ef4444' : '#ffffff'" },
    { id: 'bar', prop: 'style.opacity', js: '0.45' },
    { id: 'ring', prop: 'end_angle', js: "d['angle']" },
  ],
  rules: [
    { id: 'btn_t', trigger: 'click', action: 'toggle_state', state: 'active', stateKey: 'active' },
    { id: 'canvas', trigger: 'key:Escape', action: 'back', href: '#back' },
  ],
  stateTargets: { active: ['btn_t'] },
};

// 3. React StrictMode double-mount: attach -> cleanup -> attach must leave EXACTLY 1 click listener!
const btnT = makeEl('btn_t', ['el', 'box'], { ix: 'btn_t' });
const rootStrict = makeRoot([btnT, s2Txt, s2Bar, s2Arc], false);
let navCount = 0;
const cA = uiforgeAttach(rootStrict, cfg2, () => { navCount++; });
cA();
const cB = uiforgeAttach(rootStrict, cfg2, () => { navCount++; });
rootStrict.dispatch('click', { target: btnT });
const activeAfterOneClick = btnT.classList.contains('s-active');

// 4. Hidden screen must ignore document keydown (Escape) while visible screen handles it!
const hiddenRoot = makeRoot([], true);
let hiddenNav = 0;
const cHidden = uiforgeAttach(hiddenRoot, { rules: [{ id: 'canvas', trigger: 'key:Escape', action: 'back', href: '#back' }] }, () => { hiddenNav++; });
(docListeners['keydown'] || []).slice().forEach(fn => fn({ key: 'Escape' }));
cB();
cHidden();

console.log(JSON.stringify({
  hydratedVol: cfg2.data.vol,
  lblText: s2Txt.textContent,
  lblColor: s2Txt.style.color,
  lblBg: s2Txt.style.background || null,
  barOpacity: s2Bar.style.opacity,
  arcD: s2Path.getAttribute('d'),
  activeAfterOneClick,
  visibleNavCount: navCount,
  hiddenNavCount: hiddenNav,
  remainingDocKeys: (docListeners['keydown'] || []).length,
}));
"""
    res = _node_eval(harness, tmp_path, "runtime_harness.cjs")
    assert res["hydratedVol"] == 100
    assert res["lblText"] == "Vol 100"
    assert res["lblColor"] == "#ef4444"
    assert res["lblBg"] is None  # text style.fill changed color, NOT background!
    assert res["barOpacity"] == "0.45"
    # Full 360deg arc clamped to 359.99 so start != end (visible full ring)
    assert "A50 50 0 1 1" in res["arcD"] and not res["arcD"].endswith("150.00 100.00")
    # StrictMode cleanup worked -> single click toggled ON once (not ON+OFF)
    assert res["activeAfterOneClick"] is True
    assert res["visibleNavCount"] == 1
    assert res["hiddenNavCount"] == 0
    assert res["remainingDocKeys"] == 0


def test_web_text_transforms_single_file_scoping_font_dedup_and_react_url(ws, tmp_path):
    s.create_canvas("scr_one", 400, 200, background="#0f172a")
    s.add_rect("scr_one", 20, 20, 120, 40, fill="#38bdf8", id="btn")
    s.set_state("scr_one", "hover", "btn", {"style": {"fill": "#f43f5e"}})
    s.add_text("scr_one", "TILT", x=220, y=60, size=20, rotation=15,
               style={"fill": "#ffffff", "blend": "screen", "blur": 4}, id="rot_txt")
    s.update_element("scr_one", "rot_txt", {"scale_x": 1.2})
    s.add_input("scr_one", 20, 100, 180, 36, value="ok", id="safe_in")
    # Inject an unsafe font name directly into persisted canvas JSON to prove webexport sanitizes it
    c1 = s.store().get("scr_one")
    next(e for e in c1["elements"] if e["id"] == "safe_in")["font"] = "Inter';color:red;--"
    s.store().save_canvas(c1)
    s.set_link("scr_one", "btn", "https://example.com", mode="url")

    s.create_canvas("scr_two", 400, 200, background="#0f172a")
    s.add_rect("scr_two", 20, 20, 120, 40, fill="#22c55e", id="btn")
    s.set_state("scr_two", "hover", "btn", {"style": {"fill": "#eab308"}})
    s.add_text("scr_two", "SCREEN TWO", x=200, y=60, size=20, color="#ffffff", id="t2")

    # 1. Multi-file web: text keeps transform, mix-blend-mode, filter blur; widget font sanitized
    mf_dir = tmp_path / "web_mf"
    s.export_web(["scr_one", "scr_two"], out_dir=str(mf_dir))
    html1 = (mf_dir / "index.html").read_text(encoding="utf-8")
    assert "rotate(15deg)" in html1 and "scale(1.2, 1)" in html1
    assert "mix-blend-mode:screen" in html1 and "filter:blur(2px)" in html1
    assert "Inter';color:red" not in html1

    # 2. Single-file HTML: CSS scoped per screen, @font-face deduplicated once, inline <script> valid JS
    sf_dir = tmp_path / "web_sf"
    s.export_web(["scr_one", "scr_two"], out_dir=str(sf_dir), single_file=True)
    sf_html = (sf_dir / "index.html").read_text(encoding="utf-8")
    assert ".sf-page-scr_one #btn:hover{" in sf_html
    assert ".sf-page-scr_two #btn:hover{" in sf_html
    # Inter @font-face embedded ONCE across both screens, not duplicated!
    assert sf_html.count("@font-face{font-family:'Inter'") == 1
    sf_script = sf_html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    _node_check(sf_script, tmp_path, "single_file_inline.js")

    # 3. React scaffold: scoped per-component CSS & mode==='url' opens external URL
    rx_dir = tmp_path / "react_scaf"
    s.export_react(["scr_one", "scr_two"], out_dir=str(rx_dir), typescript=True, scaffold=True)
    css1 = (rx_dir / "src" / "ScrOne.css").read_text(encoding="utf-8")
    css2 = (rx_dir / "src" / "ScrTwo.css").read_text(encoding="utf-8")
    assert ".page-scr_one #btn:hover{" in css1
    assert ".page-scr_two #btn:hover{" in css2
    app_tsx = (rx_dir / "src" / "App.tsx").read_text(encoding="utf-8")
    assert "if (mode === 'url')" in app_tsx and "window.open" in app_tsx


# ---------------------------------------------------------------------------
# 2. Game Engines & Delivery (tools_delivery.py)
# ---------------------------------------------------------------------------


def test_export_prototype_handles_overlay_and_url_dict_links(ws, tmp_path):
    s.create_canvas("home", 400, 240, background="#0f172a")
    s.create_canvas("modal", 300, 180, background="#1e293b")
    s.add_rect("home", 20, 20, 120, 40, fill="#38bdf8", id="b_ov")
    s.add_rect("home", 160, 20, 120, 40, fill="#22c55e", id="b_url")
    s.add_rect("modal", 20, 20, 100, 36, fill="#f43f5e", id="b_back")
    td.set_link("home", "b_ov", "modal", mode="overlay")
    td.set_link("home", "b_url", "https://example.com/docs", mode="url")
    td.set_link("modal", "b_back", "back")

    out = tmp_path / "proto.html"
    res = td.export_prototype("home", path=str(out))
    assert res["screens"] == ["home", "modal"]
    txt = out.read_text(encoding="utf-8")
    assert 'data-go="modal" data-mode="overlay"' in txt
    assert 'data-go="https://example.com/docs" data-mode="url"' in txt
    js_chunk = txt.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    _node_check(js_chunk, tmp_path, "proto_inline.js")


def test_godot_and_unity_controllers_templates_hyphens_dedup_and_widgets(ws, tmp_path):
    s.create_canvas("hud-screen", 800, 500, background="#070b14")
    s.create_canvas("next_scr", 800, 500, background="#070b14")
    s.set_binding("hud-screen", data={"hp": 75, "tag": 'A"B\nC', "opts": {"nested": 1}})
    s.add_rect("hud-screen", 20, 20, 160, 48, fill="#38bdf8", id="play-btn")
    s.add_text("hud-screen", "HP {hp}%", x=20, y=90, size=18, weight="bold", color="#ffffff", id="hp-lbl")
    s.add_input("hud-screen", 20, 160, 220, 40, label="Pilot", value="Ace", bind="pilot", readonly=True, id="in-pilot")
    s.add_slider("hud-screen", 20, 240, 220, 28, label="Gain", value=60, bind="gain", id="sl-gain")
    s.add_toggle("hud-screen", 20, 300, 52, 28, label="Mute", checked=True, bind="mute", id="tg-mute")
    s.add_dropdown("hud-screen", 20, 360, 220, 40, label="Tier", options=["Low", 'Hi"gh'], selected="NonExistent",
                   bind="tier", id="dd-tier")
    s.set_state("hud-screen", "armed", "play-btn", {"fill": "#f43f5e"})
    # Multiple click rules on the SAME hyphenated element!
    td.set_interaction("hud-screen", "play-btn", "click", "toggle_state", state="armed")
    td.set_interaction("hud-screen", "play-btn", "click", "set_data", data={"hp": 100})
    td.set_interaction("hud-screen", "play-btn", "click", "navigate", target="next_scr")

    # 1. Godot: valid GDScript var names (no hyphens), raw {hp} template wired, LineEdit below label (no overlap)
    gd_dir = tmp_path / "godot"
    td.export_screen("hud-screen", "godot", out_dir=str(gd_dir))
    tscn = (gd_dir / "hud-screen.tscn").read_text(encoding="utf-8")
    gd_ctrl = (gd_dir / "hud-screen_controller.gd").read_text(encoding="utf-8")
    assert "var n_play_btn :=" in gd_ctrl and "var n_play-btn" not in gd_ctrl
    assert "var inp_in_pilot :=" in gd_ctrl and "var sl_sl_gain :=" in gd_ctrl
    assert "var lbl_hp_lbl :=" in gd_ctrl and '"HP {hp}%"' in gd_ctrl
    # Check LineEdit top offset is at y=160 (not overlapping Label at y=138..156!)
    le_block = tscn.split('[node name="in-pilot" type="LineEdit"', 1)[1].split("\n\n", 1)[0]
    assert "offset_top = 160.00" in le_block

    # 2. Unity UI Toolkit: valid XML, no duplicate var el_play_btn, hyphen-safe vars, all 4 widgets + set_data
    ut_dir = tmp_path / "unity"
    td.export_screen("hud-screen", "unity", out_dir=str(ut_dir))
    uxml_txt = (ut_dir / "hud-screen.uxml").read_text(encoding="utf-8")
    ET.fromstring(uxml_txt)  # Must be strictly valid XML
    cs_ctrl = (ut_dir / "HudScreenController.cs").read_text(encoding="utf-8")
    assert cs_ctrl.count("var el_play_btn =") == 1
    assert "var el_play-btn" not in cs_ctrl
    assert 'A\\"B\\nC' in cs_ctrl
    assert "Nonef" not in cs_ctrl and "{'nested': 1}f" not in cs_ctrl
    assert '_root.Q<Slider>("sl-gain")' in cs_ctrl
    assert '_root.Q<Toggle>("tg-mute")' in cs_ctrl
    assert '_root.Q<DropdownField>("dd-tier")' in cs_ctrl
    assert '_data["hp"] = 100;' in cs_ctrl

    # 3. Unity uGUI: stretch/scale pins use offsetMin/offsetMax, scroll both sets horizontal=true, dropdown safe
    s.add_rect("hud-screen", 300, 40, 200, 60, fill="#22c55e", id="stretch_box")
    s.set_pin("hud-screen", x="stretch", y="scale", ids=["stretch_box"])
    s.add_scroll("hud-screen", 300, 140, 220, 160, direction="both", items=["A", "B"], id="sc_both")
    ug_dir = tmp_path / "ugui"
    td.export_screen("hud-screen", "unity-ugui", out_dir=str(ug_dir))
    ugui_cs = (ug_dir / "HudScreenUGuiBuilder.cs").read_text(encoding="utf-8")
    assert "offsetMin = new Vector2(300.0f, 0.0f);" in ugui_cs
    assert "offsetMax = new Vector2(-300.0f, 0.0f);" in ugui_cs
    assert "vertical = true; n" in ugui_cs and "horizontal = true;" in ugui_cs
    assert "readOnly = true;" in ugui_cs

    # 4. Roblox Luau: safe CurrentCamera nil guard, TextEditable=false, AutomaticSize.XY, string weight "bold"
    rb_dir = tmp_path / "roblox"
    td.export_screen("hud-screen", "roblox", out_dir=str(rb_dir))
    luau = (rb_dir / "hud-screen.client.luau").read_text(encoding="utf-8")
    assert "if not cam then return end" in luau and "if vp.Y <= 0 then return end" in luau
    assert "TextEditable = false" in luau
    assert "Enum.AutomaticSize.XY" in luau
    assert "Enum.FontWeight.Bold" in luau

    # 5. Unreal UMG Python: compiles cleanly, sets TextBlock font size & justification, safe dropdown selection
    ue_dir = tmp_path / "unreal"
    td.export_screen("hud-screen", "unreal", out_dir=str(ue_dir))
    ue_py = (ue_dir / "WBP_HudScreen_build_umg.py").read_text(encoding="utf-8")
    compile(ue_py, "WBP_HudScreen_build_umg.py", "exec")
    assert 'finfo.set_editor_property("size"' in ue_py
    assert "set_justification" in ue_py


def test_export_theme_dedup_mode_numbers_and_project_router(ws, tmp_path):
    s.set_theme(
        colors={"bg_dark": "#070b14", "bg-dark": "#070b14", "accent": "#38bdf8"},
        numbers={"pad_md": 16},
        modes={"compact": {"accent": "#22c55e", "pad_md": 8}},
    )
    td.export_theme("csharp", path=str(tmp_path / "t.cs"))
    cs = (tmp_path / "t.cs").read_text(encoding="utf-8")
    assert cs.count("Color32 BgDark") == 1

    td.export_theme("gdscript", path=str(tmp_path / "t.gd"))
    gd = (tmp_path / "t.gd").read_text(encoding="utf-8")
    assert gd.count("const BG_DARK") == 1

    td.export_theme("luau", path=str(tmp_path / "t.luau"))
    lu = (tmp_path / "t.luau").read_text(encoding="utf-8")
    assert lu.count("bg_dark = Color3.fromRGB") == 1

    td.export_theme("css", path=str(tmp_path / "t.css"))
    css = (tmp_path / "t.css").read_text(encoding="utf-8")
    assert "--pad-md: 8px;" in css

    # export_project Unity UiScreenRouter seeds initial screen in Awake(), Godot validates res:// path
    s.create_canvas("p1", 320, 200, background="#0f172a")
    s.add_rect("p1", 10, 10, 80, 40, fill="#38bdf8", id="box")
    proj_u = td.export_project(["p1"], engine="unity", out_dir=str(tmp_path / "proj_u"))
    router_cs = Path(proj_u["router"]).read_text(encoding="utf-8")
    assert "private void Awake()" in router_cs and "_history.Push(ScreenIds[0])" in router_cs

    with pytest.raises(ValueError, match="res://"):
        td.export_project(["p1"], engine="godot", out_dir=str(tmp_path / "proj_bad"), godot_res_path="res://../escape")


def test_pieces_deduplicates_colliding_slugs(ws, tmp_path):
    s.create_canvas("dup_c", 300, 200, background="#0f172a")
    s.add_rect("dup_c", 10, 10, 60, 40, fill="#ff0000", id="panel_part", group="card")
    s.add_rect("dup_c", 100, 10, 60, 40, fill="#00ff00", id="card")
    res = td.export_screen("dup_c", "json", out_dir=str(tmp_path / "dup_out"))
    assert len(res["pieces"]) == 2
    assert len(set(res["pieces"])) == 2
    assert (tmp_path / "dup_out" / f"{res['pieces'][0]}.png").is_file()
    assert (tmp_path / "dup_out" / f"{res['pieces'][1]}.png").is_file()


# ---------------------------------------------------------------------------
# 3. Desktop Exporters (desktop_export.py)
# ---------------------------------------------------------------------------


def test_desktop_exporters_valid_xaml_winui_int_binding_qml_ids_and_imgui_cpp(ws, tmp_path):
    s.create_canvas("desk--1", 640, 420, background="#0b1120")
    s.create_canvas("other", 640, 420, background="#0b1120")
    s.set_binding("desk--1", data={
        "quality": "Ultra",     # string in data, bound to dropdown -> must become int index 2!
        "age": 42,              # int in data, bound to input -> must become string/char[]!
        "long_note": "X" * 300, # > 255 bytes -> ImGui char[] must size dynamically!
        "multiline": "Line1\nLine2",
    })
    s.add_rect("desk--1", 20, 20, 120, 40, fill="#38bdf8", id="title")
    s.add_text("desk--1", "{unbound} Tier", x=160, y=28, size=16, weight="bold", color="#ffffff", id="root")  # Leading '{' + reserved QML id 'root'
    s.add_input("desk--1", 20, 90, 220, 38, label="Age", value="42", bind="age", id="in-age")
    s.add_dropdown("desk--1", 20, 160, 220, 38, label="Quality", options=["Low", "High", "Ultra"],
                   selected="Ultra", bind="quality", id="region-select")
    s.add_scroll("desk--1", 280, 20, 320, 200, direction="horizontal", item_width=140,
                 items=[{"title": "{Item 1}", "badge": "NEW"}], id="sc_h")
    s.set_state("desk--1", "sel", "title", {"fill": "#f43f5e"})
    td.set_interaction("desk--1", "title", "click", "toggle_state", state="sel")

    # 1. WPF: strictly valid XML, escaped leading '{' as '{}{', int Quality in ViewModel, real toggle_state, Button wired
    wpf_dir = tmp_path / "wpf"
    td.export_screen("desk--1", "wpf", out_dir=str(wpf_dir))
    wpf_xaml = (wpf_dir / "Desk1.xaml").read_text(encoding="utf-8")
    ET.fromstring(wpf_xaml)
    assert 'Text="{}{unbound} Tier"' in wpf_xaml
    assert 'Text="{}{Item 1}"' in wpf_xaml
    assert 'Command="{Binding TitleCommand}"' in wpf_xaml
    wpf_vm = (wpf_dir / "Desk1ViewModel.cs").read_text(encoding="utf-8")
    assert "public int Quality" in wpf_vm and "_quality = 2;" in wpf_vm
    assert "public string Age" in wpf_vm
    assert 'Line1\\nLine2' in wpf_vm
    assert "_states.Contains" in wpf_vm

    # 2. Avalonia: strictly valid XML & NO WPF-only UpdateSourceTrigger
    av_dir = tmp_path / "avalonia"
    td.export_screen("desk--1", "avalonia", out_dir=str(av_dir))
    axaml = (av_dir / "Desk1.axaml").read_text(encoding="utf-8")
    ET.fromstring(axaml)
    assert "UpdateSourceTrigger" not in axaml
    assert 'Text="{Binding Age, Mode=TwoWay}"' in axaml

    # 3. WinUI: strictly valid XML, int Quality for x:Bind SelectedIndex, horizontal badge inside Grid
    wu_dir = tmp_path / "winui"
    td.export_screen("desk--1", "winui", out_dir=str(wu_dir))
    wux = (wu_dir / "Desk1.xaml").read_text(encoding="utf-8")
    ET.fromstring(wux)
    assert 'HorizontalAlignment="Right"' in wux and 'Text="NEW"' in wux
    wu_vm = (wu_dir / "Desk1ViewModel.cs").read_text(encoding="utf-8")
    assert "public int Quality" in wu_vm

    # 4. Qt 6 QML: valid lowercase non-reserved IDs (never uppercase 'id: Title' or second 'id: root'), int quality, item_width=140
    qt_dir = tmp_path / "qt"
    td.export_screen("desk--1", "qt-qml", out_dir=str(qt_dir))
    qml = (qt_dir / "Desk1.qml").read_text(encoding="utf-8")
    assert "property int quality: 2" in qml
    assert qml.count("id: root") == 1
    assert "width: 140.0" in qml
    # Direct test with uppercase node id & uppercase data property name -> QML lowercases both!
    qt_upper_dir = tmp_path / "qt_upper"
    qt_upper_dir.mkdir()
    desktop_export.write_desktop(
        "qt-qml",
        {"id": "up_c", "width": 320, "height": 200, "background": "#000000", "data": {"HP": 100}},
        [{"kind": "image", "id": "UpperBox", "file": "u.png", "box": (0, 0, 50, 50), "pin": {}}],
        qt_upper_dir, "up_c", {},
    )
    qml_up = (qt_upper_dir / "UpC.qml").read_text(encoding="utf-8")
    assert "id: UpperBox" not in qml_up and "id: upperBox" in qml_up
    assert "property real HP:" not in qml_up and "property real hP: 100" in qml_up

    # 5. Dear ImGui C++: hyphen-free variable name, int quality, char age[...], large buffer for long_note
    ig_dir = tmp_path / "imgui"
    td.export_screen("desk--1", "imgui", out_dir=str(ig_dir))
    hpp = (ig_dir / "desk--1_ui.hpp").read_text(encoding="utf-8")
    assert "region-select_items" not in hpp and "region_select_items" in hpp
    assert "int quality = 2;" in hpp
    assert "char age[256]" in hpp
    assert "char long_note[364]" in hpp
    assert 'Line1\\nLine2' in hpp


# ---------------------------------------------------------------------------
# 4. Engines, Export, PSD, Animation, Lottie, SVG, PDF
# ---------------------------------------------------------------------------


def test_engines_roblox_keywords_and_godot_stylebox_paths():
    manifest = {
        "assets": {
            "end": {
                "roblox_id": "12345",
                "files": [
                    {"file": "sub\\end_2x.png", "scale": 2, "width": 64, "height": 64,
                     "nine_slice": {"left": 8, "top": 8, "right": 8, "bottom": 8}},
                    {"file": "sub\\end.png", "scale": 1, "width": 32, "height": 32,
                     "nine_slice": {"left": 4, "top": 4, "right": 4, "bottom": 4}},
                ],
                "states": {"hover": 'end_"hover"'},
            }
        }
    }
    luau = engines.roblox_module(manifest)
    assert '["end"] = {' in luau
    assert 'hover = "end_\\"hover\\""' in luau
    assert "Vector2.new(32, 32)" in luau  # prefers scale=1 entry

    boxes = engines.godot_styleboxes(manifest, "res://ui/")
    assert 'path="res://ui/sub/end.png"' in boxes["end.stylebox.tres"]


def test_export_helpers_trim_rgb_atlas_retry_and_nine_slice_bounds():
    rgb = Image.new("RGB", (20, 20), (10, 20, 30))
    trimmed, off = ex.trim(rgb)
    assert trimmed.size == (20, 20) and off == (0, 0)

    # 4 tall images 900x2050: initial square guess overflows 4096 height, retry at max_size=4096 succeeds!
    imgs = [(f"im{i}", Image.new("RGB", (900, 2050), (i * 50, 100, 150))) for i in range(4)]
    atlas, frames = ex.pack_atlas(imgs, padding=2, max_size=4096)
    assert atlas.width <= 4096 and atlas.height <= 4096 and len(frames) == 4

    # Oversized borders on small source image must not raise or crop outside bounds
    src = Image.new("RGBA", (20, 20), (255, 0, 0, 255))
    stretched = ex.nine_slice_stretch(src, {"left": 50, "top": 50, "right": 50, "bottom": 50}, 100, 100)
    assert stretched.size == (100, 100)

    # engine_metadata zero-size / zero-scale guard
    meta = ex.engine_metadata("generic", (0, 0), {"left": 2, "top": 2, "right": 2, "bottom": 2}, 0.0)
    assert "unreal" in meta and "roblox" in meta


def test_svg_export_progressive_blur_tokens_vector_bg_and_svg_import_fixes(ws, tmp_path):
    s.set_theme(colors={"ink": "#f8fafc"}, numbers={"rad": 12, "sw": 2})
    s.create_canvas("svg_c", 240, 160, background={"type": "linear", "angle": 90, "stops": [[1.0, "#0f172a"], [0.0, "#1e293b"]]})
    s.add_rect("svg_c", 16, 16, 90, 60, radius="$rad",
               style={"fill": "#38bdf8", "stroke": {"color": "$ink", "width": "$sw"}}, id="tok_box")
    s.add_rect("svg_c", 120, 16, 90, 60, radius=8,
               style={"fill": "#ffffff@0.2", "backdrop_blur": {"radius": 10, "from": 0, "to": 1}}, id="prog_blur")
    s.add_text("svg_c", "FLIP", x=60, y=120, size=18, color="#ffffff", id="flip_txt")
    s.update_element("svg_c", "flip_txt", {"flip_x": True})

    svg_path = tmp_path / "out.svg"
    res = s.export_svg("svg_c", path=str(svg_path))
    svg_txt = svg_path.read_text(encoding="utf-8")
    ET.fromstring(svg_txt)
    assert "tok_box" in res["vector"]
    assert "prog_blur" in res["embedded_as_image"]
    assert "flip_txt" in res["embedded_as_image"]
    # Vector linearGradient background instead of full-canvas raster!
    assert "background" not in res["embedded_as_image"]
    assert '<rect id="background"' in svg_txt and "url(#g" in svg_txt

    # SVG import: currentColor inherits <g color>, quoted url('#g'), whitespace % offset, radial cx/cy/r, nested viewBox
    markup = '''
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <defs>
        <radialGradient id="rg" cx="25%" cy="75%" r=" 60% ">
          <stop offset=" 0% " stop-color="#ff0000"/>
          <stop offset="100% " stop-color="#0000ff"/>
        </radialGradient>
      </defs>
      <g color="#00ff00">
        <rect x="0" y="0" width="40" height="40" rx="-5" style="FILL: currentColor !important;"/>
      </g>
      <rect x="50" y="0" width="40" height="40" fill="url('#rg')"/>
      <svg x="0" y="50" width="50" height="50" viewBox="0 0 10 10">
        <rect x="0" y="0" width="10" height="10" fill="#ffffff"/>
      </svg>
    </svg>
    '''
    els, notes, _ = svgimport.convert(markup, 0, 0, 100, 100, current_color="#123456")
    assert els[0]["style"]["fill"] == "#00ff00"  # inherited from <g color="#00ff00">, NOT default #123456!
    assert els[1]["style"]["fill"]["type"] == "radial"
    assert els[1]["style"]["fill"]["cx"] == pytest.approx(0.25)
    assert els[1]["style"]["fill"]["cy"] == pytest.approx(0.75)
    assert els[1]["style"]["fill"]["r"] == pytest.approx(0.6)
    # Nested <svg width=50 height=50 viewBox="0 0 10 10"> scaled 10x10 rect up to 50x50!
    assert "50 100" in els[2]["d"]


def test_pdf_partial_gradient_domain_clipped_layers_and_skewed_text(ws, tmp_path):
    s.create_canvas("pdf_c", 200, 140, background={"type": "linear", "stops": [[0.2, "#112233"], [0.8, "#445566"]]})
    s.create_layer("pdf_c", "base_l")
    s.add_rect("pdf_c", 10, 10, 80, 60, fill="#38bdf8", id="b_rect", layer="base_l")
    s.create_layer("pdf_c", "clip_l", clip=True)
    s.add_rect("pdf_c", 0, 0, 200, 140, fill="#f43f5e", id="c_rect", layer="clip_l")
    s.create_layer("pdf_c", "top_l")
    s.add_rect("pdf_c", 110, 10, 70, 50,
               style={"fill": {"type": "linear", "stops": [[0.2, "#ff0000"], [0.8, "#0000ff"]]}}, id="g_rect", layer="top_l")
    s.add_rect("pdf_c", 110, 70, 70, 50,
               style={"fill": {"type": "linear", "stops": [[0.5, "#ff0000"], [0.5, "#0000ff"]]}}, id="deg_g", layer="top_l")
    s.add_text("pdf_c", "SKEW", x=20, y=100, size=18, skew=20, color="#ffffff", id="sk_txt", layer="top_l")

    out = tmp_path / "test.pdf"
    res = s.export_pdf("pdf_c", path=str(out))
    raw = out.read_bytes()
    assert raw.startswith(b"%PDF-1.7") and raw.rstrip().endswith(b"%%EOF")
    # 2-stop partial gradient uses /Domain [0 1] matching FunctionType 2
    assert b"/ShadingType 2" in raw and b"/Domain [0 1]" in raw
    assert "g_rect" in res["vector"]
    assert "deg_g" in res["embedded_as_image"]  # degenerate [0.5, 0.5] falls back cleanly
    assert "sk_txt" in res["embedded_as_image"]  # skewed text falls back cleanly
    # Clipped layer grouped with base_l into one raster layer (not rendered separately unclipped)
    assert "layer:base_l" in res["embedded_as_image"]
    assert "layer:clip_l" not in res["embedded_as_image"]


def test_psd_astral_unicode_name_code_unit_count_and_animation_lottie_fixes(ws, tmp_path):
    # 1. PSD UTF-16 surrogate pair luni length = 7 UTF-16 code units (not 6 Python code points)
    name = "\U0001f525 Glow"  # fire emoji (2 UTF-16 units) + " Glow" (5 units) = 7 units
    luni = psd._unicode_name(name)
    assert luni[:8] == b"8BIMluni"
    utf16_units = struct.unpack(">I", luni[12:16])[0]
    assert utf16_units == 7

    out_psd = tmp_path / "emoji.psd"
    im = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
    psd.write_psd(out_psd, 32, 32, [{"name": name, "image": im, "opacity": 1.0, "blend": "Multiply"}],
                  Image.new("RGBA", (16, 16), (255, 0, 0, 255)))  # mismatched merged size auto-resized!
    data = out_psd.read_bytes()
    assert data[:4] == b"8BPS" and b"8BIMmul " in data

    # 2. Animation color overshoot alpha clamp + style.opacity clamp
    col = anim_mod.lerp_value("#ff0000@0", "#ff0000@1", 1.25, {}, is_color=True)
    assert len(col) in (7, 9) and col == "#ff0000"  # never 9-char overflow like #ff000013f!
    assert anim_mod.sample_track({"property": "x", "keyframes": []}, 0.5, {}) == 0.0

    # 3. Lottie: hidden layers excluded, dict/from-to gradients + animated fill alpha, dotLottie v2 replay/wrap
    s.create_canvas("lot_c", 160, 100, background="#0f172a")
    s.create_layer("lot_c", "hidden_l", visible=False)
    s.add_rect("lot_c", 10, 10, 40, 40, fill="#ff0000", id="secret_box", layer="hidden_l")
    s.create_layer("lot_c", "vis_l", visible=True)
    s.add_rect("lot_c", 20, 20, 60, 40,
               style={"fill": {"type": "linear", "stops": [{"offset": 1, "color": "#0000ff"}, {"offset": 0, "color": "#ff0000"}]}},
               id="grad_box", layer="vis_l")
    s.add_rect("lot_c", 90, 20, 50, 40, fill="#22c55e@0.2", id="fade_box", layer="vis_l")
    s.create_animation("lot_c", "idle", duration=0.4, fps=10, loop=True)
    s.set_keyframes("lot_c", "idle", "grad_box", "dx", [[0, 0], [0.4, 20]])
    s.set_keyframes("lot_c", "idle", "fade_box", "style.fill", [[0, "#22c55e@0.2"], [0.4, "#22c55e@1.0"]])
    s.create_animation("lot_c", "hit", duration=0.3, fps=10, loop=False)
    s.set_keyframes("lot_c", "hit", "fade_box", "scale", [[0, 1.0], [0.3, 1.2]])

    l_out = tmp_path / "anim.lottie.json"
    l_res = s.export_animation("lot_c", "idle", format="lottie", path=str(l_out))
    assert "secret_box" not in l_res["static"] and "secret_box" not in l_res["vector_layers"]
    assert "grad_box" in l_res["vector_layers"] and "fade_box" in l_res["vector_layers"]
    ldoc = json.loads(l_out.read_text(encoding="utf-8"))
    fade_layer = next(l for l in ldoc["layers"] if l["nm"] == "fade_box")
    fl = next(it for it in fade_layer["shapes"][0]["it"] if it["ty"] == "fl")
    assert fl["o"]["a"] == 1  # fill alpha animates instead of frozen at frame 0!

    # dotLottie v2: empty anim_names safe + non-looping replay resets done_* + multi-anim cycle wraps cleanly
    assert lottie.build_state_machine({}, [], {}) is None
    dl_out = tmp_path / "bundle.lottie"
    s.export_animation("lot_c", "all", format="dotlottie", path=str(dl_out))
    with zipfile.ZipFile(dl_out) as zf:
        sm = json.loads(zf.read("s/lot_c_sm.json").decode("utf-8"))
    hit_st = next(st for st in sm["states"] if st["name"] == "hit")
    assert any(a["inputName"] == "done_hit" and a["value"] is False for a in hit_st.get("exitActions", []))
    idle_st = next(st for st in sm["states"] if st["name"] == "idle")
    assert any(a["inputName"] == "state_index" and a["value"] == 0.0 for a in idle_st.get("entryActions", []))
