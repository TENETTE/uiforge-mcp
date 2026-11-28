"""Comprehensive unit & regression tests for Studio UI, MCP App, Live Studio, CLI,
Core facade, Design tools, Workflow tools, Screenshot import, Vectorizer, and Viewing."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import subprocess
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from uiforge_mcp import cli, core, live, screenshot, server as srv, studio_app, studio_ui, tools_design as td, tools_workflow as tw, vectorize, viewing
from uiforge_mcp.store import Store


def _http(url: str, data: bytes | dict | None = None, method: str | None = None,
          headers: dict[str, str] | None = None, timeout: float = 15.0) -> tuple[int, bytes, str]:
    body: bytes | None = None
    hdrs = dict(headers or {})
    if isinstance(data, dict):
        body = json.dumps(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(data, bytes):
        body = data
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "")


@pytest.fixture
def ws(tmp_path):
    st = Store(workspace=tmp_path / "ws", persist=True)
    srv.set_store(st)
    core.activity_log.clear()
    core.set_mode("mcp")
    yield st
    core.set_mode("mcp")
    srv.set_store(None)


# ---------------------------------------------------------------------------
# 1. core.py — animation playback, binding/state order, hidden layers, normalize
# ---------------------------------------------------------------------------

def test_core_render_view_animation_playback_and_nan_guard(ws):
    srv.create_canvas("anim_c", 200, 120, background="#0b0e14")
    srv.set_theme(colors={"accent": "#38bdf8"})
    srv.add_rect("anim_c", 20, 30, 40, 40, id="box", fill="#ef4444")
    srv.create_animation("anim_c", "slide", duration=1.0)
    srv.set_keyframes("anim_c", "slide", "box", "dx", [[0, 0], [1.0, 100]])
    srv.set_keyframes("anim_c", "slide", "box", "style.fill", [[0, "#ef4444"], [1.0, "$accent"]])

    img0, _, rows0 = core.render_view(ws, "anim_c", animation="slide", t=0.0)
    img1, _, rows1 = core.render_view(ws, "anim_c", animation="slide", t=1.0)

    assert rows0[0]["bbox_xywh"][0] == pytest.approx(20.0, abs=1.0)
    assert rows1[0]["bbox_xywh"][0] == pytest.approx(120.0, abs=1.0)
    assert float(np.abs(np.asarray(img0, dtype=np.int16) - np.asarray(img1, dtype=np.int16)).mean()) > 1.0

    with pytest.raises(ValueError, match="finite"):
        core.render_view(ws, "anim_c", animation="slide", t=float("nan"))


def test_core_render_view_hide_layers_filters_rows_and_ids(ws):
    srv.create_canvas("ly_c", 200, 120, background="#0b0e14")
    srv.add_rect("ly_c", 10, 10, 50, 50, id="base_r", fill="#38bdf8")
    srv.create_layer("ly_c", "overlay")
    srv.add_rect("ly_c", 80, 10, 50, 50, id="ov_r", fill="#f59e0b", layer="overlay")

    _, _, rows_all = core.render_view(ws, "ly_c", show_ids=True)
    _, _, rows_hid = core.render_view(ws, "ly_c", hide_layers=["overlay"], show_ids=True)
    assert {r["id"] for r in rows_all} == {"base_r", "ov_r"}
    assert {r["id"] for r in rows_hid} == {"base_r"}


def test_core_normalize_result_and_operation_categories():
    res = core._normalize_result({"p": Path("/tmp/a.png"), "items": (1, Path("/tmp/b.txt"))})
    assert res["p"].endswith("a.png") and isinstance(res["items"], list)
    ops = core.list_operations()
    by_name = {o["name"]: o["category"] for o in ops}
    assert by_name["live_preview"] == "inspect"
    assert by_name["open_studio"] == "inspect"
    assert not [o for o in ops if o["category"] == "other"]


# ---------------------------------------------------------------------------
# 2. studio_ui.py — HTTP validation, animation render, conflicts, swatch, listener cleanup
# ---------------------------------------------------------------------------

def test_studio_server_validation_animation_conflicts_and_cleanup(ws):
    srv.create_canvas("st_c", 240, 140, background="#0b0e14")
    srv.add_rect("st_c", 10, 20, 60, 40, id="hero", fill="#38bdf8")
    srv.set_binding("st_c", data={"hp": 80}, target="hero", property="opacity", expr="hp / 100")
    srv.create_animation("st_c", "fade", duration=1.0)
    srv.set_keyframes("st_c", "fade", "hero", "opacity", [[0, 1.0], [1.0, 0.2]])

    before_listeners = len(ws._listeners)
    studio = studio_ui.StudioServer(srv.store, port=0, mode="ui")
    info = studio.start()
    base = info["url"]
    try:
        assert len(ws._listeners) == before_listeners + 1

        # Animation render endpoint works (no TypeError)
        code, png, ctype = _http(base + "/api/render/st_c?anim=fade&t=0.5")
        assert code == 200 and ctype == "image/png" and png.startswith(b"\x89PNG")

        # Invalid query parameters return clean 400 (never drop connection)
        for bad_q in ("?t=abc", "?t=nan", "?t=inf", "?data=notjson", "?data=%5B1%2C2%5D"):
            code, _, _ = _http(base + "/api/render/st_c" + bad_q)
            assert code == 400, f"Expected 400 for {bad_q}, got {code}"

        # Non-object JSON body returns clean 400 (never unhandled AttributeError)
        code, body, _ = _http(base + "/api/op", data=b"[1, 2, 3]", headers={"Content-Type": "application/json"})
        assert code == 400 and json.loads(body)["ok"] is False

        # /api/canvas includes binding/animation conflicts
        code, body, _ = _http(base + "/api/canvas/st_c")
        assert code == 200
        cdata = json.loads(body)
        assert cdata["conflicts"] and any("hero.opacity" in c for c in cdata["conflicts"])

        # Empty and invalid screenshot uploads return 400 and leave zero stray files
        code, body, _ = _http(base + "/api/import_screenshot_upload", data={"image_base64": ""})
        assert code == 400
        code, body, _ = _http(
            base + "/api/import_screenshot_upload",
            data={"image_base64": base64.b64encode(b"not-an-image").decode("ascii"), "filename": "../bad?.png"},
        )
        assert code == 400
        imp_dir = ws.workspace / "imports"
        assert not (imp_dir.exists() and list(imp_dir.iterdir()))

        # Inspector null-removal works via /api/op update_element (matches studio.js fix)
        code, body, _ = _http(base + "/api/op", data={
            "op": "update_element",
            "args": {"canvas": "st_c", "id": "hero", "props": {"style": {
                "material": "gold", "stroke": {"color": "#fff", "width": 2},
                "perspective": {"rotate_y": 15, "rotate_x": 0, "visor_curve": 0},
            }}},
        })
        assert code == 200 and json.loads(body)["ok"]
        code, body, _ = _http(base + "/api/op", data={
            "op": "update_element",
            "args": {"canvas": "st_c", "id": "hero", "props": {"style": {
                "material": None, "stroke": None, "perspective": None,
            }}},
        })
        assert code == 200 and json.loads(body)["ok"]
        hero = ws.find(ws.get("st_c"), "hero")
        assert "material" not in hero["style"]
        assert "stroke" not in hero["style"]
        assert "perspective" not in hero["style"]

        # Material swatch cache respects HDRI environment changes (plastic inherits theme studio)
        srv.set_theme(environment={"studio": "bright"})
        code1, sw1, _ = _http(base + "/api/swatch/plastic")
        srv.set_theme(environment={"studio": "cyberpunk"})
        code2, sw2, _ = _http(base + "/api/swatch/plastic")
        assert code1 == 200 and code2 == 200 and sw1 != sw2
    finally:
        studio.stop()

    assert len(ws._listeners) == before_listeners


# ---------------------------------------------------------------------------
# 3. studio_app.py & live.py — JS syntax, XSS escaping, 404 details, animation, cleanup
# ---------------------------------------------------------------------------

def _check_inline_script_with_node(html: str, tmp_path: Path, name: str) -> None:
    m = re.search(r"<script>([\s\S]*?)</script>", html)
    assert m is not None, f"No <script> block in {name}"
    js_file = tmp_path / name
    js_file.write_text(m.group(1), encoding="utf-8")
    proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"node --check failed on {name}: {proc.stderr}"


def test_studio_app_and_live_js_syntax_xss_escaping_and_endpoints(ws, tmp_path):
    # Validate ALL three UI JS bundles with Node!
    studio_js = Path(studio_ui.__file__).parent / "ui_assets" / "studio.js"
    proc = subprocess.run(["node", "--check", str(studio_js)], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"studio.js syntax error: {proc.stderr}"
    _check_inline_script_with_node(studio_app.STUDIO_APP_HTML, tmp_path, "studio_app_inline.js")
    _check_inline_script_with_node(live._HTML, tmp_path, "live_inline.js")

    # Verify XSS escaping helpers and key protections exist in all 3 UIs
    assert "function esc(" in studio_app.STUDIO_APP_HTML and "${esc(el.note)}" in studio_app.STUDIO_APP_HTML
    assert "function esc(" in live._HTML and "${esc(el.note)}" in live._HTML
    js_src = studio_js.read_text(encoding="utf-8")
    assert "function esc(" in js_src and "function safeCssColor(" in js_src
    assert "function splitMediaResult(" in js_src
    assert "style.material = null" in js_src and "style.stroke = null" in js_src and "style.perspective = null" in js_src
    index_html = (Path(studio_ui.__file__).parent / "ui_assets" / "index.html").read_text(encoding="utf-8")
    assert 'id="exp-img"' in index_html and 'sandbox="allow-scripts allow-same-origin"' in index_html

    # Empty workspace studio_snapshot includes conflicts key
    empty_snap = studio_app.studio_snapshot(ws)
    assert empty_snap["conflicts"] == []

    # LiveStudio endpoint fixes + listener cleanup
    srv.create_canvas("lv_c", 200, 120, background="#0f172a")
    srv.add_rect("lv_c", 10, 10, 40, 40, id="r1", fill="#38bdf8")
    srv.create_animation("lv_c", "mv", duration=1.0)
    srv.set_keyframes("lv_c", "mv", "r1", "dx", [[0, 0], [1.0, 60]])

    before_listeners = len(ws._listeners)
    ls = live.LiveStudio(srv.store, port=0)
    info = ls.start("lv_c")
    base = info["url"]
    try:
        # Missing canvas returns 404 (not 200 with fallback canvas!)
        code, _, _ = _http(base + "/api/details/does_not_exist")
        assert code == 404
        # Valid animation render works
        code, png, _ = _http(base + "/api/render/lv_c?anim=mv&t=0.5")
        assert code == 200 and png.startswith(b"\x89PNG")
        # Bad query params return 400
        code, _, _ = _http(base + "/api/render/lv_c?t=notanumber")
        assert code == 400
        code, _, _ = _http(base + "/api/render/lv_c?data=123")
        assert code == 400
    finally:
        ls.stop()

    assert len(ws._listeners) == before_listeners


def test_studio_js_helpers_runtime_behavior_via_node():
    """Execute extracted pure helper logic from studio.js in Node to prove runtime correctness."""
    js_src = (Path(studio_ui.__file__).parent / "ui_assets" / "studio.js").read_text(encoding="utf-8")
    # Extract esc, safeCssColor, numRange, splitMediaResult
    start = js_src.index("function esc(")
    end = js_src.index("function announce(")
    helpers = js_src[start:end]
    probe = helpers + """
const assert = require('assert');
assert.strictEqual(esc('<img src=x onerror="1">'), '&lt;img src=x onerror=&quot;1&quot;&gt;');
assert.strictEqual(safeCssColor('#38bdf8'), '#38bdf8');
assert.strictEqual(safeCssColor('red; background:url(javascript:alert(1))'), 'transparent');
assert.deepStrictEqual(numRange(0.5), { min: 0, max: 1, step: 0.01 });
assert.deepStrictEqual(numRange(-25), { min: -100, max: 100, step: 1 });
// Order-agnostic media result parsing (make_variations returns [img, json], visual_diff returns [json, img])
const mv = splitMediaResult([{ image_data_uri: 'data:image/png;base64,AAA' }, JSON.stringify({ variations: [{ canvas: 'c_v1' }] })]);
assert.strictEqual(mv.img.image_data_uri, 'data:image/png;base64,AAA');
assert.strictEqual(mv.meta.variations[0].canvas, 'c_v1');
const vd = splitMediaResult([JSON.stringify({ changed_pct: 12.5 }), { image_data_uri: 'data:image/png;base64,BBB' }]);
assert.strictEqual(vd.meta.changed_pct, 12.5);
assert.strictEqual(vd.img.image_data_uri, 'data:image/png;base64,BBB');
console.log('JS_HELPERS_OK');
"""
    proc = subprocess.run(["node", "-e", probe], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"Node helper check failed: {proc.stderr}"
    assert "JS_HELPERS_OK" in proc.stdout


# ---------------------------------------------------------------------------
# 4. cli.py — TOML updates, quoting, scope validation, Bearer case, preflight checks
# ---------------------------------------------------------------------------

def test_cli_setup_toml_update_quoting_and_json_guard(tmp_path):
    # Invalid scope rejected
    with pytest.raises(ValueError, match="scope"):
        cli.client_config("claude", scope="global")

    # Brackets & spaces quoted in CLI commands
    spec_nv = cli.client_config("claude", gpu_arch="nvidia")
    assert '"uiforge-mcp[nvidia]"' in spec_nv["cli_command"]

    # Special server name quoted in Codex TOML header
    spec_dot = cli.client_config("codex", gpu_arch="cpu", server_name="my.uiforge")
    assert '[mcp_servers."my.uiforge"]' in spec_dot["toml"]

    # TOML writer handles commented-out header and updates existing section cleanly
    toml_path = tmp_path / "config.toml"
    toml_path.write_text('# [mcp_servers.uiforge]\n[model]\nname = "o3"\n', encoding="utf-8")
    spec1 = cli.client_config("codex", gpu_arch="cpu")
    spec1["path"] = str(toml_path)
    cli.write_client_config(spec1)
    txt1 = toml_path.read_text(encoding="utf-8")
    assert "\n[mcp_servers.uiforge]\n" in txt1 and '[model]' in txt1

    # Re-writing with nvidia updates existing section instead of skipping it!
    spec2 = cli.client_config("codex", gpu_arch="nvidia")
    spec2["path"] = str(toml_path)
    cli.write_client_config(spec2)
    txt2 = toml_path.read_text(encoding="utf-8")
    assert txt2.count("\n[mcp_servers.uiforge]\n") == 1
    assert "uiforge-mcp[nvidia]" in txt2 and '[model]' in txt2

    # JSON writer recovers cleanly when existing file contains a JSON list instead of dict
    json_path = tmp_path / "mcp.json"
    json_path.write_text("[]", encoding="utf-8")
    spec_j = cli.client_config("cursor", gpu_arch="cpu")
    spec_j["path"] = str(json_path)
    cli.write_client_config(spec_j)
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert "mcpServers" in loaded and "uiforge" in loaded["mcpServers"]


def test_cli_bearer_middleware_and_preflight_checks(monkeypatch):
    # Case-insensitive Bearer scheme (RFC 7235 / 6750)
    called = []

    async def dummy_app(scope, receive, send):
        called.append(scope)

    mw = cli.BearerAuthMiddleware(dummy_app, "secret123")
    responses = []

    async def fake_send(msg):
        responses.append(msg)

    asyncio.run(mw({"type": "http", "method": "POST", "headers": [(b"authorization", b"bearer secret123")]}, None, fake_send))
    assert len(called) == 1

    asyncio.run(mw({"type": "http", "method": "POST", "headers": [(b"authorization", b"Bearer wrong")]}, None, fake_send))
    assert responses[0]["status"] == 401

    # Combined mode fails preflight BEFORE starting StudioServer when binding 0.0.0.0 without auth token
    studio_started = []
    monkeypatch.setattr(studio_ui.StudioServer, "start", lambda self, *a, **k: studio_started.append(True))
    with pytest.raises(SystemExit) as excinfo:
        cli.cli_main(["combined", "--transport", "http", "--host", "0.0.0.0", "--no-browser"])
    assert excinfo.value.code == 2
    assert not studio_started

    # serve --mode ui honors --port when --ui-port is not specified
    captured = {}
    monkeypatch.setattr(cli, "_run_human_ui", lambda **kw: captured.update(kw))
    cli.cli_main(["serve", "--mode", "ui", "--port", "9123", "--no-browser"])
    assert captured["port"] == 9123 and captured["open_browser"] is False


# ---------------------------------------------------------------------------
# 5. tools_design.py & vectorize.py — restyle, find_elements, path_ops, variations, trace
# ---------------------------------------------------------------------------

def test_restyle_props_merge_material_safety_and_runs(ws):
    srv.set_theme(colors={"primary": "#38bdf8"})
    srv.create_canvas("ds_c", 300, 200, background="#0b0e14")
    srv.add_rect("ds_c", 10, 10, 100, 60, id="gold_btn", rotation=15,
                 style={"material": "gold", "fill": "#ffd700", "stroke": {"color": "#ffffff", "width": 2}})
    srv.add_text("ds_c", "Play Now", x=20, y=100, id="lbl_t", font="Inter", color="#ffd700")
    # Also attach runs list on a text element to verify list recursion in _refont / _recolour / replace_text
    c = ws.get("ds_c")
    ws.find(c, "lbl_t")["runs"] = [{"text": "Play Sub", "font": "Inter", "color": "#ffd700"}]
    ws.save_canvas(c)

    # replace_colors for #ffd700 must NOT corrupt style.material == "gold"!
    td.restyle(canvases="ds_c", replace_colors={"#ffd700": "$primary"}, replace_fonts={"inter": "Rajdhani"},
               replace_text={"Play": "Start"})
    btn = ws.find(ws.get("ds_c"), "gold_btn")
    assert btn["style"]["material"] == "gold"
    assert btn["style"]["fill"] == "$primary"
    lbl = ws.find(ws.get("ds_c"), "lbl_t")
    assert lbl["text"] == "Start Now" and lbl["font"] == "Rajdhani"
    assert lbl["runs"][0]["text"] == "Start Sub"
    assert lbl["runs"][0]["font"] == "Rajdhani"
    assert lbl["runs"][0]["color"] == "$primary"

    # props merges style key-by-key (preserves stroke/material) and pops None keys
    td.restyle(canvases=["ds_c"], where={"ids": ["gold_btn"]},
               props={"rotation": None, "style": {"opacity": 0.75}})
    btn = ws.find(ws.get("ds_c"), "gold_btn")
    assert "rotation" not in btn
    assert btn["style"]["opacity"] == 0.75
    assert btn["style"]["material"] == "gold"
    assert btn["style"]["stroke"]["width"] == 2

    # Forbid mutating id/type in restyle props
    with pytest.raises(ValueError, match="id and type"):
        td.restyle(canvases=["ds_c"], where={"ids": ["gold_btn"]}, props={"id": "hacked"})


def test_find_elements_order_independent_like_widget_labels_and_material_safety(ws):
    srv.create_canvas("fe_c", 400, 200, background="#0b0e14")
    srv.add_rect("fe_c", 10, 10, 80, 40, id="g1", style={"fill": {"type": "linear", "angle": 90, "stops": [[0, "#111"], [1, "#222"]]}})
    srv.add_rect("fe_c", 100, 10, 80, 40, id="g2", style={"fill": {"stops": [[0, "#111"], [1, "#222"]], "angle": 90, "type": "linear"}})
    srv.add_rect("fe_c", 200, 10, 80, 40, id="mat_gold", style={"material": "gold"})
    srv.add_input("fe_c", 10, 80, 200, 40, id="inp_callsign", label="Pilot Callsign", value="ACE")

    # Dict key order independence in like=
    res_like = td.find_elements("fe_c", like="g1")
    assert set(res_like["found"]["fe_c"]) == {"g1", "g2"}

    # text_contains matches widget label
    res_txt = td.find_elements("fe_c", text_contains="pilot")
    assert res_txt["found"]["fe_c"] == ["inp_callsign"]

    # color="#ffd700" does not false-match style.material="gold"
    res_col = td.find_elements("fe_c", color="#ffd700")
    assert res_col["count"] == 0


def test_path_ops_line_join_square_cap_iterative_rdp_and_nan(ws):
    srv.create_canvas("po_c", 200, 200, background="#0b0e14")
    srv.add_line("po_c", [[20, 20], [100, 20], [100, 100]], width=16, cap="square", id="l_miter", color="#38bdf8")
    srv.add_line("po_c", [[20, 20], [100, 20], [100, 100]], width=16, cap="butt", id="l_bevel", color="#38bdf8")

    td.path_ops("po_c", "l_miter", "outline_stroke", join="miter", new_id="p_miter")
    td.path_ops("po_c", "l_bevel", "outline_stroke", join="bevel", new_id="p_bevel")
    pm = ws.find(ws.get("po_c"), "p_miter")
    pb = ws.find(ws.get("po_c"), "p_bevel")
    assert pm["d"] != pb["d"]

    # Square cap extends beyond endpoint (20 -> 12), butt stays at 20
    r = ws.renderer(ws.get("po_c"))
    assert r.element_box(pm)[0] < r.element_box(pb)[0] - 4.0

    # Non-finite distance rejected cleanly
    with pytest.raises(ValueError, match="finite"):
        td.path_ops("po_c", "p_miter", "offset", distance=float("nan"))

    # Iterative _rdp handles 3000-point contour without RecursionError
    angles = np.linspace(0, 2 * np.pi, 3000, endpoint=False)
    circle_pts = [(100 + 50 * float(np.cos(a)), 100 + 50 * float(np.sin(a))) for a in angles]
    simp = td._rdp(circle_pts, 0.5)
    assert 8 <= len(simp) < 200

    # outline_stroke on rect with keep_original=False pops stroke cleanly (no stale None)
    srv.add_rect("po_c", 10, 120, 60, 40, id="sr", style={"fill": "#1e293b", "stroke": {"color": "#f59e0b", "width": 3}})
    td.path_ops("po_c", "sr", "outline_stroke", keep_original=False, new_id="sr_ring")
    sr = ws.find(ws.get("po_c"), "sr")
    assert "stroke" not in sr["style"]


def test_make_variations_atomic_precheck_and_token_ref_preservation(ws):
    srv.set_theme(colors={"primary": "#38bdf8"})
    srv.create_canvas("mv_c", 200, 120, background="#0b0e14")
    c = ws.get("mv_c")
    c["colors"] = {"alias_primary": "$primary"}
    ws.save_canvas(c)
    srv.add_rect("mv_c", 10, 10, 100, 50, id="r", radius=8,
                 style={"fill": "$alias_primary", "stroke": [{"color": "#fff", "width": 2}]})

    # Pre-create mv_c_v2 to force collision on the 2nd variation
    srv.create_canvas("mv_c_v2", 100, 100)
    with pytest.raises(ValueError, match="already exists"):
        td.make_variations("mv_c", count=3)
    # Atomic pre-check guarantees mv_c_v1 was NOT partially created!
    assert "mv_c_v1" not in ws.canvases

    # Delete collision and verify $ref preservation & multi-stroke list scaling
    ws.delete_canvas(ws.get("mv_c_v2"))
    td.make_variations("mv_c", count=2)
    v1 = ws.get("mv_c_v1")
    assert v1["colors"]["alias_primary"] == "$primary"
    assert isinstance(v1["elements"][0]["style"]["stroke"], list)


def test_vectorize_transparent_background_preserves_colors_and_pixel_art(ws, tmp_path):
    # 2-color icon on 80% transparent background with colors=2 must keep BOTH colors (not waste a slot on black!)
    img = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((10, 10, 35, 70), fill=(255, 60, 60, 255))
    d.rectangle((45, 10, 70, 70), fill=(60, 180, 255, 255))
    regions = vectorize.trace(img, colors=2, smooth=0)
    assert len(regions) == 2
    cols = [r[0][:3] for r in regions]
    assert any(r > 200 and b < 100 for r, g, b in cols)
    assert any(b > 200 and r < 100 for r, g, b in cols)

    # vectorize_image rejects non-positive width
    src = tmp_path / "icon.png"
    img.save(src)
    srv.create_canvas("vec_c", 100, 100)
    with pytest.raises(ValueError, match="positive"):
        td.vectorize_image("vec_c", str(src), width=0)
    with pytest.raises(ValueError, match="positive"):
        td.vectorize_image("vec_c", str(src), width=-50)


# ---------------------------------------------------------------------------
# 6. tools_workflow.py — resize, preview_resolutions, template, arrange, scatter, copy, bmfont
# ---------------------------------------------------------------------------

def test_workflow_resize_preview_and_template_guards(ws):
    srv.create_canvas("wf_c", 400, 240, background="#0b0e14")
    srv.add_text("wf_c", "{title}", x=20, y=30, id="lbl", color="#ffffff")

    with pytest.raises(ValueError, match="between 1 and 8192"):
        tw.resize_canvas("wf_c", width=-50, height=200)
    with pytest.raises(ValueError, match="between 1 and 8192"):
        tw.resize_canvas("wf_c", width=0, height=200)

    with pytest.raises(ValueError, match="between 1 and 8192"):
        tw.preview_resolutions("wf_c", sizes=[[0, 100]])

    # String guide is accepted cleanly without splitting into chars
    res_pr = tw.preview_resolutions("wf_c", sizes=[[320, 180]], guides="safe")
    assert json.loads(res_pr[1])["sizes"] == ["320x180"]

    # generate_from_template refuses to overwrite template itself and rejects duplicate names
    with pytest.raises(ValueError, match="cannot overwrite the template"):
        tw.generate_from_template("wf_c", [{"name": "wf_c", "title": "Oops"}])
    assert "wf_c" in ws.canvases

    with pytest.raises(ValueError, match="duplicate"):
        tw.generate_from_template("wf_c", [{"name": "dup", "title": "A"}, {"name": "dup", "title": "B"}])

    # name_prefix="card" + name="cardinal" becomes "card_cardinal" (not skipped due to prefix substring)
    gen = tw.generate_from_template("wf_c", [{"name": "cardinal", "title": "Bird"}], name_prefix="card")
    assert gen["canvases"] == ["card_cardinal"]


def test_workflow_arrange_scatter_copy_and_bmfont_fixes(ws, tmp_path):
    srv.create_canvas("arr_c", 500, 300, background="#0b0e14")
    srv.add_rect("arr_c", 10, 10, 260, 40, id="cont", fill="#1e293b")
    for i in range(4):
        srv.add_rect("arr_c", 0, 0, 60, 30, id=f"it{i}", fill="#38bdf8")

    # wrap + hug + max_width honors max_width
    res_w = tw.arrange_elements("arr_c", mode="row", ids=["it0", "it1", "it2", "it3"],
                                container="cont", padding=10, gap=10, wrap=True, hug=True, max_width=140)
    cont = ws.find(ws.get("arr_c"), "cont")
    assert cont["height"] >= 85  # 2 rows of 30 + 10 gap + 20 padding

    # wrap + justify="space-between" spreads items across line width (restore wide container)
    srv.update_element("arr_c", "cont", {"width": 260, "height": 120})
    tw.arrange_elements("arr_c", mode="row", ids=["it0", "it1"], container="cont",
                        padding=10, gap=10, wrap=True, justify="space-between")
    it0, it1 = ws.find(ws.get("arr_c"), "it0"), ws.find(ws.get("arr_c"), "it1")
    assert it1["x"] == pytest.approx(20.0 + 240.0 - 60.0, abs=0.5)  # pushed to right inner edge!

    # live=True excludes container itself and validates mode
    res_live = tw.arrange_elements("arr_c", mode="row", ids=["cont", "it0", "it1"], container="cont", live=True)
    assert "cont" not in res_live["layout"]["children"]
    with pytest.raises(ValueError, match="mode must be"):
        tw.arrange_elements("arr_c", mode="spiral", ids=["it0"], container="cont", live=True)

    # scatter: opacity=0 is honored (not treated as falsy), invalid shape & zero area rejected
    srv.add_rect("arr_c", 10, 10, 10, 10, id="dot", fill="#ffffff")
    with pytest.raises(ValueError, match="positive"):
        tw.scatter("arr_c", "dot", count=3, area=[0, 0, 0, 50])
    with pytest.raises(ValueError, match="shape must be"):
        tw.scatter("arr_c", "dot", count=3, area=[0, 0, 100, 100], shape="circle")
    sc = tw.scatter("arr_c", "dot", count=2, area=[20, 20, 100, 100], opacity=0, scale=[0.5], keep_source=True)
    for sid in sc["ids"]:
        el = ws.find(ws.get("arr_c"), sid)
        assert el["style"]["opacity"] == 0.0
        assert el["scale_x"] == 0.5

    # copy_elements: forward clip reference works and preserves order + remaps layout children
    srv.create_canvas("cp_src", 200, 200)
    srv.create_canvas("cp_dst", 200, 200)
    srv.add_rect("cp_src", 10, 10, 80, 80, id="mask_el", fill="#ffffff")
    srv.add_rect("cp_src", 10, 10, 80, 80, id="clipped_el", fill="#38bdf8", clip="mask_el")
    # Pass clipped_el BEFORE mask_el!
    cp = tw.copy_elements("cp_src", "cp_dst", ids=json.dumps(["clipped_el", "mask_el"]))
    assert cp["copied"] == ["clipped_el", "mask_el"]
    assert ws.find(ws.get("cp_dst"), "clipped_el")["clip"] == "mask_el"

    # export_bitmap_font with negative letter_spacing does not crash and returns json path
    bm = tw.export_bitmap_font("tight_num", "0123", size=28, letter_spacing=-10, out_dir=str(tmp_path / "bm"), preview_text="0123")
    bm_info = json.loads(bm[1])
    assert Path(bm_info["png"]).is_file() and Path(bm_info["fnt"]).is_file() and Path(bm_info["json"]).is_file()
    with pytest.raises(ValueError, match="positive"):
        tw.export_bitmap_font("bad_sz", "01", size=0)


# ---------------------------------------------------------------------------
# 7. screenshot.py & viewing.py — gradient tokens, float OCR conf, guide safety
# ---------------------------------------------------------------------------

def test_screenshot_gradient_binding_float_ocr_conf_and_corrupt_file(tmp_path, monkeypatch):
    # Gradient stops get bound to $ss_* tokens
    shapes = [{"style": {"fill": {"type": "linear", "angle": 90, "stops": [[0, "#102030"], [1, "#f0a020"]]}}}]
    bound = screenshot._bind_palette_tokens(shapes, [], {"ss_c1": "#102031", "ss_c2": "#f0a021"})
    assert bound == 2
    assert shapes[0]["style"]["fill"]["stops"] == [[0, "$ss_c1"], [1, "$ss_c2"]]

    # Empty patch returns safe fallback
    assert screenshot._estimate_fill_and_stroke(np.zeros((0, 0, 3), dtype=np.uint8)) == ("#1e293b", None)

    # Corrupt screenshot file raises clean ValueError
    bad_file = tmp_path / "corrupt.png"
    bad_file.write_bytes(b"not a png at all")
    with pytest.raises(ValueError, match="could not open screenshot"):
        screenshot.analyze_screenshot(bad_file)

    # pytesseract float confidence scores (e.g. "91.5") are kept instead of dropped
    fake_pt = types.ModuleType("pytesseract")
    fake_pt.Output = types.SimpleNamespace(DICT="dict")
    fake_pt.image_to_data = lambda rgb, output_type=None: {
        "text": ["PLAY", "BAD"],
        "conf": ["91.5", "12.3"],
        "block_num": [1, 1],
        "par_num": [1, 1],
        "line_num": [1, 2],
        "left": [10, 10],
        "top": [10, 50],
        "width": [60, 40],
        "height": [20, 20],
    }
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", None)
    monkeypatch.setitem(sys.modules, "pytesseract", fake_pt)
    texts, engine = screenshot._run_ocr(np.zeros((80, 120, 3), dtype=np.uint8), mode="auto")
    assert engine == "pytesseract" and len(texts) == 1 and texts[0]["text"] == "PLAY"


def test_viewing_guides_validation_small_scale_and_backdrop_safety(tmp_path):
    view = Image.new("RGBA", (64, 32), (0, 0, 0, 255))
    # Oversized safe_area at tiny scale never crashes Pillow ImageDraw.rectangle
    c = {"width": 100, "height": 50, "safe_area": [80, 40, 80, 40]}
    viewing.draw_guides(view, ["safe", "tv", "columns:24", "thirds", "center"], c, scale=0.1)

    for bad in ("grid:0", "grid:-4", "grid:abc", "columns:0", "columns:99", "columns:abc"):
        with pytest.raises(ValueError):
            viewing.draw_guides(view, [bad], c, scale=1.0)

    # Corrupt backdrop or non-positive size returns None cleanly
    corrupt = tmp_path / "bad.png"
    corrupt.write_bytes(b"garbage")
    assert viewing.image_backdrop(str(corrupt), (100, 100)) is None
    assert viewing.image_backdrop(str(corrupt), (0, 100)) is None
