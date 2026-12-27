"""Comprehensive audit & regression tests for render, PBR, materials, shaders, effects,
frames, geometry, GPU/WebGPU, text shaping, fonts, and colors.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import (
    colors,
    effects,
    fonts,
    frames,
    geometry,
    gpu,
    gpu_wgpu,
    materials,
    pbr,
    render,
    shader,
    shaping,
)
from uiforge_mcp import server as s
from uiforge_mcp.store import Store


@pytest.fixture()
def ws(tmp_path):
    render.clear_render_cache()
    s.set_store(Store(tmp_path / "ws"))
    yield tmp_path
    gpu.select_backend("auto")
    s.set_store(None)


# ---------------------------------------------------------------------------
# 1. colors.py
# ---------------------------------------------------------------------------

def test_colors_chained_alpha_percent_hue_units_and_validation():
    # Chained @alpha (produced by frames/materials when accent/color already carries @alpha)
    assert colors.parse_color("#ff00ff@0.8@0.5") == (255, 0, 255, 102)
    assert colors.parse_color("$pri@0.5@0.5", {"pri": "#22d3ee"}) == (34, 211, 238, 64)
    assert colors.parse_color("#ffffff@50%") == (255, 255, 255, 128)

    # Percentage alpha > 100% must clamp to 255, never wrap into 1/255
    assert colors.parse_color("rgba(255, 0, 0, 120%)") == (255, 0, 0, 255)
    assert colors.parse_color("hsla(0, 100%, 50%, 150%)") == (255, 0, 0, 255)
    assert colors.parse_color("rgb(100% 0% 50% / 50%)") == (255, 0, 128, 128)

    # CSS Color 4 hue units: turn, grad, rad
    assert colors.parse_color("hsl(0.5turn, 100%, 50%)") == (0, 255, 255, 255)
    assert colors.parse_color("hsl(200grad, 100%, 50%)") == (0, 255, 255, 255)
    assert colors.parse_color(f"hsl({math.pi:.8f}rad, 100%, 50%)") == (0, 255, 255, 255)

    # Reject non-finite values and bools cleanly
    for bad in (
        "#fff@nan",
        "#fff@inf",
        "rgb(nan, 0, 0)",
        "rgba(255, 0, 0, nan)",
        "hsl(inf, 50%, 50%)",
        [float("nan"), 0, 0],
        [255, 0, 0, float("inf")],
        [True, 0, 0],
    ):
        with pytest.raises(ValueError):
            colors.parse_color(bad)

    # to_hex clamps out-of-range channel values
    assert colors.to_hex((300, -5, 128, 255)) == "#ff0080"
    assert colors.to_hex((0, 255, 0, 128)) == "#00ff0080"


# ---------------------------------------------------------------------------
# 2. fonts.py
# ---------------------------------------------------------------------------

def test_fonts_parse_weight_rescan_direct_path_and_missing_glyphs(tmp_path):
    assert fonts.parse_weight("semi_bold") == 600
    assert fonts.parse_weight("extra_bold") == 800
    assert fonts.parse_weight("99999") == 1000
    assert fonts.parse_weight("0") == 1
    for bad in (True, False, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            fonts.parse_weight(bad)

    # Direct file path resolution probes variable weight axis
    fl = fonts.FontLibrary(tmp_path)
    inter_path, inter_vw, _ = fl.resolve("Inter", 700)
    assert inter_path is not None
    direct_path, direct_vw, direct_faux = fl.resolve(inter_path, 700, italic=False)
    assert direct_path == inter_path
    assert direct_vw == inter_vw
    assert direct_faux is False

    # rescan_user must not duplicate entries and must drop deleted user fonts
    import shutil
    dst_font = tmp_path / "CustomCopy.ttf"
    shutil.copy2(inter_path, dst_font)
    fl.rescan_user()
    count_once = len(fl._index["inter"])
    fl.rescan_user()
    assert len(fl._index["inter"]) == count_once
    dst_font.unlink()
    fl.rescan_user()
    assert all(e["path"] != str(dst_font) for e in fl._index["inter"])

    # missing_glyphs skips Unicode format/control chars (ZWSP, ZWJ, soft hyphen, LRM)
    pil_font = fonts.load_font(inter_path, 24, 400)
    assert fonts.missing_glyphs(pil_font, "Hello\u200b\u200d\u00ad\u200eWorld") == []


# ---------------------------------------------------------------------------
# 3. shaping.py
# ---------------------------------------------------------------------------

def test_shaping_lang_norm_bidi_l1_script_split_zwj_and_draw_color_clip():
    # BCP-47 region tag normalization
    assert shaping.norm_lang("zh-Hant-TW") == "zh-hant"
    assert shaping.norm_lang("zh-Hans-SG") == "zh-hans"
    assert shaping.norm_lang("ja-JP") == "ja"
    assert shaping.norm_lang("ko-KR") == "ko"

    # UAX #9 Rule L1: trailing whitespace in LTR paragraph after RTL resets to base level 0
    lvls = shaping._levels("Hello \u0645\u0631\u062d\u0628\u0627   ")
    assert lvls[0] == 0
    assert lvls[-1] == 0 and lvls[-2] == 0 and lvls[-3] == 0

    # Script segmentation separates Latin + Devanagari cleanly
    sr = shaping._script_runs("HP 100 \u0938\u094d\u0935\u093e\u0938\u094d\u0925\u094d\u092f")
    assert sr[0] == "Latn" and sr[-1] == "Deva"

    # ZWJ cluster must not split immediately after \u200d during emergency wrap
    fl = fonts.FontLibrary()
    p, vw, _ = fl.resolve("Inter", 400)
    chain = shaping.fallback_chain(fl, p, vw, 400, 24.0, None)
    st = shaping.ShapedText(list(chain), None, 0.0)
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    parts = st._split_long(family, 5.0)
    assert parts == [family]

    # Emoji after Latin still picks color font when available
    if any(f.color and 0x2600 in f.cmap for f in chain):
        picks = st._pick("Hi \u2600\ufe0f")
        assert chain[picks[3]].color is True

    # draw_color must safely clip negative destination offsets without ValueError
    canvas_img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    st.draw_color(canvas_img, "\U0001f525", x=-12.0, baseline=6.0, size_px=36.0)
    assert canvas_img.size == (32, 32)


# ---------------------------------------------------------------------------
# 4. geometry.py
# ---------------------------------------------------------------------------

def test_geometry_compact_svg_arc_flags_post_z_radii_and_dash():
    # Compact SVG arc flags without spaces/commas (standard SVGO/Figma/Lucide paths)
    sp_compact = geometry.parse_svg_path("M 0 10 a 5,5 0 0110,0", res=4.0)
    sp_spaced = geometry.parse_svg_path("M 0 10 a 5 5 0 0 1 10 0", res=4.0)
    assert len(sp_compact) == 1 and len(sp_compact[0][0]) == len(sp_spaced[0][0])
    assert sp_compact[0][0][-1] == pytest.approx((10.0, 10.0), abs=1e-4)

    sp_abs = geometry.parse_svg_path("M 0 0 A10 10 0 1020 0", res=4.0)
    assert sp_abs[0][0][-1] == pytest.approx((20.0, 0.0), abs=1e-4)

    sp_neg = geometry.parse_svg_path("M 10 10 a4 4 0 00-4 4", res=4.0)
    assert sp_neg[0][0][-1] == pytest.approx((6.0, 14.0), abs=1e-4)

    # Drawing command right after Z without explicit M must resume from start (0, 0)
    subs = geometry.parse_svg_path("M 0 0 L 10 0 L 10 10 Z L 20 20", res=4.0)
    assert len(subs) == 2
    assert subs[0][1] is True
    assert subs[1][1] is False
    assert subs[1][0][0] == (0.0, 0.0) and subs[1][0][-1] == (20.0, 20.0)

    # CSS proportional border-radius clamping
    assert geometry.normalize_radii([36, 0, 0, 0], 100, 40) == pytest.approx([36.0, 0.0, 0.0, 0.0])
    assert geometry.normalize_radii([30, 30, 0, 0], 40, 40) == pytest.approx([20.0, 20.0, 0.0, 0.0])
    assert geometry.normalize_radii(30, 100, 40) == pytest.approx([20.0, 20.0, 20.0, 20.0])
    # Asymmetric squircle must stay within box bounds
    sq_pts = geometry.rect_path(0, 0, 100, 40, radius=[36, 0, 0, 0], smoothing=0.6)
    xs, ys = [p[0] for p in sq_pts], [p[1] for p in sq_pts]
    assert min(xs) >= -1e-6 and max(xs) <= 100 + 1e-6
    assert min(ys) >= -1e-6 and max(ys) <= 40 + 1e-6

    # dash_polyline edge cases
    assert geometry.dash_polyline([], False, [4, 4]) == []
    assert geometry.dash_polyline([(0, 0)], False, [4, 4]) == []
    assert geometry.dash_polyline([(0, 0), (10, 0)], False, []) == [[(0, 0), (10, 0)]]


# ---------------------------------------------------------------------------
# 5. gpu.py, shader.py, gpu_wgpu.py
# ---------------------------------------------------------------------------

def test_gpu_shader_edge_cases_and_three_way_backend_parity():
    # Forced CPU mode skips WebGPU probe in info()
    gpu.select_backend("cpu")
    try:
        inf = gpu.info()
        assert inf["gpu"] is False and inf["backend"] == "cpu"
        assert inf["wgpu"].get("disabled") is True
    finally:
        gpu.select_backend("auto")

    # Zero-sized shader evaluation must not ZeroDivisionError
    z_rgba, z_h = shader.evaluate_surface(
        {"code": "r = u; g = v; b = 0; height = u"}, (0, 10), (0, 0, 0, 10), 1.0, {}, want_height=True
    )
    assert z_rgba.shape == (10, 0, 4) and z_h.shape == (10, 0)

    # Chained comparisons rejected cleanly at validation time
    with pytest.raises(ValueError, match="chained comparisons"):
        shader.compile_code("r = 0 < u < 1; g = 0; b = 0")

    # Complex parity shader: chained assignment, negative **, asin/acos clamp, 2-arg clamp, bitwise &, height < -0.5 at (0,0)
    code = (
        "dx = u - 0.5; "
        "sq = dx ** 2; "
        "cu = dx ** 3; "
        "band = (u > 0.2) & (u < 0.8); "
        "m = clamp(asin(u * 2.0 - 0.5) * 0.3 + 0.5, 0.1); "
        "r = g = clamp(sq * 4.0 + band * 0.2); "
        "b = clamp(0.5 + cu * 4.0 + m * 0.2); "
        "height = u * 2.0 - 1.0"
    )
    spec = {"code": code}
    sz = (256, 256)
    box = (0.0, 0.0, 256.0, 256.0)

    gpu.select_backend("cpu")
    cpu_rgba, cpu_h = shader.evaluate_surface(spec, sz, box, 1.0, {}, want_height=True)
    assert cpu_h is not None and cpu_h[0, 0] == 0.0 and cpu_h[0, -1] > 0.95
    # Verify negative dx ** 2 is symmetric (left edge matches right edge!)
    assert abs(float(cpu_rgba[128, 2, 0]) - float(cpu_rgba[128, 253, 0])) < 1.5

    if gpu._cupy() is not None:
        gpu.select_backend("cuda")
        cu_rgba, cu_h = shader.evaluate_surface(spec, sz, box, 1.0, {}, want_height=True)
        assert cu_h is not None
        assert np.max(np.abs(cu_rgba - cpu_rgba)) < 0.5
        assert np.max(np.abs(cu_h - cpu_h)) < 1e-4

    if gpu_wgpu.available():
        gpu.select_backend("wgpu")
        wg_rgba, wg_h = shader.evaluate_surface(spec, sz, box, 1.0, {}, want_height=True)
        assert wg_h is not None, "WebGPU must NOT drop height map when height[0,0] < -0.5"
        assert np.max(np.abs(wg_rgba - cpu_rgba)) < 0.5
        assert np.max(np.abs(wg_h - cpu_h)) < 1e-4

        # NaN sanitization parity on WebGPU
        nan_rgba, _ = shader.evaluate_surface({"code": "r = 0 / 0; g = 0.5; b = 1"}, sz, box, 1.0, {})
        assert np.isfinite(nan_rgba).all() and float(nan_rgba[..., 0].max()) == 0.0

    gpu.select_backend("auto")


# ---------------------------------------------------------------------------
# 6. pbr.py
# ---------------------------------------------------------------------------

def _make_zip_exr(path: Path, w: int = 32, h: int = 16, compress: bool = True) -> None:
    hdr = bytearray(struct.pack("<II", 20000630, 2))

    def attr(name: str, typ: str, val: bytes) -> bytes:
        return name.encode() + b"\x00" + typ.encode() + b"\x00" + struct.pack("<I", len(val)) + val

    ch = b""
    for cname in ("B", "G", "R"):
        ch += cname.encode() + b"\x00" + struct.pack("<iB3sii", 2, 0, b"\x00\x00\x00", 1, 1)
    ch += b"\x00"
    hdr += attr("channels", "chlist", ch)
    hdr += attr("compression", "compression", bytes([3]))  # ZIP (16-line blocks)
    hdr += attr("dataWindow", "box2i", struct.pack("<iiii", 0, 0, w - 1, h - 1))
    hdr += attr("displayWindow", "box2i", struct.pack("<iiii", 0, 0, w - 1, h - 1))
    hdr += attr("lineOrder", "lineOrder", bytes([0]))
    hdr += b"\x00"

    raw_rows = bytearray()
    for y in range(h):
        b_row = np.full(w, 2.5 if y < h // 2 else 0.2, dtype=np.float32)
        g_row = np.full(w, 1.0, dtype=np.float32)
        r_row = np.full(w, 0.4 if y < h // 2 else 1.8, dtype=np.float32)
        raw_rows += b_row.tobytes() + g_row.tobytes() + r_row.tobytes()

    if compress:
        # Apply OpenEXR de-interleave + delta predictor then zlib
        src = np.frombuffer(bytes(raw_rows), dtype=np.uint8)
        inter = np.concatenate([src[0::2], src[1::2]])
        pred = inter.astype(np.int32)
        enc = np.empty_like(inter)
        enc[0] = inter[0]
        enc[1:] = (pred[1:] - pred[:-1] + 128) & 0xFF
        payload = zlib.compress(enc.tobytes())
    else:
        # OpenEXR spec allows storing an incompressible block raw (csize == expected)
        payload = bytes(raw_rows)

    data_start = len(hdr) + 8
    hdr += struct.pack("<Q", data_start)
    hdr += struct.pack("<iI", 0, len(payload)) + payload
    path.write_bytes(bytes(hdr))


def test_pbr_cpu_wgpu_exact_parity_hdr_exr_and_edge_cases(tmp_path):
    fill = Image.new("RGBA", (260, 260), (220, 175, 65, 255))
    mask = Image.new("L", (260, 260), 255)
    for spec in (
        {"metallic": 0.95, "roughness": 0.2, "bevel_size": 8.0, "profile": "machined", "studio": "warm", "clearcoat": 0.5},
        {"metallic": 0.0, "roughness": 0.3, "bevel_size": 6.0, "profile": "round", "env": 0.0, "clearcoat": 0.8},
    ):
        gpu.select_backend("cpu")
        p_cpu = np.asarray(pbr.shade_pbr(fill, mask, spec, 1.0), dtype=np.int16)
        if gpu_wgpu.available():
            gpu.select_backend("wgpu")
            p_wg = np.asarray(pbr.shade_pbr(fill, mask, spec, 1.0), dtype=np.int16)
            assert int(np.abs(p_cpu - p_wg).max()) <= 3, f"CPU vs WGPU PBR diverged: max={np.abs(p_cpu - p_wg).max()}"
            assert float(np.abs(p_cpu - p_wg).mean()) < 0.5
    gpu.select_backend("auto")

    # Clamped metallic & 1px mask must not crash
    f1 = Image.new("RGBA", (1, 16), (200, 120, 40, 255))
    m1 = Image.new("L", (1, 16), 255)
    out1 = pbr.shade_pbr(f1, m1, {"metallic": 2.5, "roughness": 0.2}, 1.0)
    assert out1.size == (1, 16)
    fields = pbr.compute_pbr_fields(f1, m1, {"metallic": 2.5}, 1.0)
    assert float(fields["metallic"].max()) == 1.0

    # HDR decoder: CRLF header + (+Y / -X) orientation + malformed cnt=0 safe bailout
    hdr_crlf = tmp_path / "flip.hdr"
    header = b"#?RADIANCE\r\nFORMAT=32-bit_rle_rgbe\r\n\r\n+Y 2 -X 2\n"
    # Row 0 (bottom due to +Y): bright red at col 0 (right due to -X), dark at col 1
    body = bytes([200, 0, 0, 130, 10, 10, 10, 128, 0, 0, 200, 130, 10, 10, 10, 128])
    hdr_crlf.write_bytes(header + body)
    dec = pbr._decode_rgbe_hdr(hdr_crlf)
    assert dec is not None and dec.shape == (2, 2, 3)
    # Bottom-right (row 1, col 1 after +Y and -X flips) should be the red pixel
    assert dec[1, 1, 0] > dec[1, 1, 2] * 5 and dec[0, 1, 2] > dec[0, 1, 0] * 5

    # Malformed RLE with cnt=0 must return None immediately (no infinite loop!)
    bad_hdr = tmp_path / "bad_rle.hdr"
    bad_hdr.write_bytes(b"#?RADIANCE\n\n-Y 1 +X 4\n" + bytes([2, 2, 0, 4, 0, 0, 0, 0]))
    assert pbr._decode_rgbe_hdr(bad_hdr) is None

    # ZIP EXR (vectorized predictor) AND raw-fallback block inside ZIP EXR
    z_exr = tmp_path / "zip.exr"
    _make_zip_exr(z_exr, compress=True)
    dz = pbr._decode_exr(z_exr)
    assert dz is not None and dz.shape == (16, 32, 3)
    assert dz[2, 5, 2] == pytest.approx(2.5, abs=1e-4) and dz[12, 5, 0] == pytest.approx(1.8, abs=1e-4)

    raw_exr = tmp_path / "zip_raw_fallback.exr"
    _make_zip_exr(raw_exr, compress=False)
    dr = pbr._decode_exr(raw_exr)
    assert dr is not None and np.allclose(dz, dr, atol=1e-4)

    # Equirectangular mip horizontal seam test & per-pixel roughness sampling
    env_png = tmp_path / "seam.png"
    arr = np.zeros((32, 64, 3), dtype=np.uint8)
    arr[:, :32, 0] = 255  # bright left half
    arr[:, 32:, 2] = 255  # bright right half
    Image.fromarray(arr, "RGB").save(env_png)
    mips = pbr._load_env_map(str(env_png), env_png.stat().st_mtime_ns)
    # At the wrap boundary (x=0 vs x=-1) blurred mip should transition smoothly across the seam!
    seam_diff = np.abs(mips[2][:, 0, :] - mips[2][:, -1, :]).mean()
    assert seam_diff < 0.35

    rx = np.zeros((16, 16), dtype=np.float32)
    ry = np.zeros((16, 16), dtype=np.float32)
    rz = np.ones((16, 16), dtype=np.float32)
    rough_var = np.linspace(0.05, 0.95, 16, dtype=np.float32)[None, :].repeat(16, axis=0)
    sampled = pbr._sample_env_map(str(env_png), rx, ry, rz, rough_var, 0.0)
    assert sampled.shape == (16, 16, 3) and np.isfinite(sampled).all()


# ---------------------------------------------------------------------------
# 7. materials.py & render.py resolve_style material override merge
# ---------------------------------------------------------------------------

def test_materials_wax_neon_gaussian_rings_color_forms_and_pbr_merge():
    # Neon tube must peak near d = 4.5 and drop back down toward outer edge d = 0 (not flat plateau!)
    neon = materials.expand("neon")
    w, h = 80, 80
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    sdf = np.minimum(np.minimum(xs, w - 1 - xs), np.minimum(ys, h - 1 - ys))
    rgba_n, _ = shader.evaluate_surface(neon["fill"], (w, h), (0, 0, w, h), 1.0, {}, sdf=sdf)
    edge_px = float(rgba_n[40, 0, :3].mean())
    tube_px = float(rgba_n[40, 5, :3].mean())
    assert tube_px > edge_px + 30.0, f"Neon tube should peak at d~4.5 ({tube_px}) > outer edge d=0 ({edge_px})"

    # Wax seal stamp must be a ring at rr=cr, NOT a filled disc at center rr=0!
    wax = materials.expand("wax_seal")
    _, wax_h = shader.evaluate_surface(wax["fill"], (120, 120), (0, 0, 120, 120), 1.0, {}, sdf=None, want_height=True)
    assert wax_h is not None
    center_h = float(wax_h[60, 60])
    # cr = 120 * 0.27 = 32.4 -> ring sits around x = 60 + 32 = 92
    ring_h = float(wax_h[60, 92])
    assert ring_h > center_h + 0.15, f"Wax stamp should be a raised ring ({ring_h}) > flat center ({center_h})"

    # List RGB color & @alpha color on glow materials must work cleanly
    n_list = materials.expand({"name": "neon", "color": [0, 255, 128]})
    assert n_list["fill"]["params"]["c"] == "#00ff80"
    n_alpha = materials.expand({"name": "neon", "color": "#ff00ff@0.8"})
    assert colors.parse_color(n_alpha["glow"][0]["color"])[3] > 0

    # resolve_style & custom theme materials preserve base PBR defaults on partial override!
    theme = {"materials": {"matte_gold": {"material": "gold", "pbr": {"roughness": 0.45}}}}
    st1 = render.resolve_style({"material": "gold", "pbr": {"roughness": 0.45}}, {})
    assert st1["pbr"]["roughness"] == 0.45
    assert st1["pbr"]["metallic"] == pytest.approx(0.98)
    assert st1["pbr"]["studio"] == "warm"

    st2 = render.resolve_style({"material": "matte_gold"}, theme)
    assert st2["pbr"]["roughness"] == 0.45 and st2["pbr"]["metallic"] == pytest.approx(0.98)

    # scale=0 on custom material must clamp to >= 0.05 (no ZeroDivisionError)
    st3 = materials.expand({"name": "matte_gold", "scale": 0}, theme)
    assert st3["fill"]["params"]["sc"] >= 0.05


# ---------------------------------------------------------------------------
# 8. effects.py
# ---------------------------------------------------------------------------

def test_effects_glass_premul_frost_bilinear_1px_emboss_and_perspective(monkeypatch):
    # Frosted glass over semi-transparent dark backdrop must NOT blow out RGB due to double un-premult!
    backdrop = Image.new("RGBA", (80, 80), (40, 60, 80, 90))
    mask = Image.new("L", (80, 80), 0)
    mask.paste(255, (10, 10, 70, 70))
    out = effects.glass(backdrop, mask, {"refraction": 0.6, "depth": 10, "frost": 4.0, "intensity": 0.0, "dispersion": 0.3}, 1.0, {})
    center = np.asarray(out)[40, 40]
    assert abs(int(center[0]) - 40) < 12 and abs(int(center[1]) - 60) < 12 and abs(int(center[2]) - 80) < 12
    assert abs(int(center[3]) - 90) < 10

    # _bilinear on 1px wide / 1px tall / 1x1 arrays
    for shape in ((1, 1, 4), (1, 8, 4), (8, 1, 4)):
        arr = np.full(shape, 123.0, dtype=np.float32)
        xs = np.zeros((shape[0], shape[1]), dtype=np.float32)
        ys = np.zeros((shape[0], shape[1]), dtype=np.float32)
        res = effects._bilinear(arr, xs, ys)
        assert res.shape == shape and np.allclose(res, 123.0)

    # emboss with gloss_size=0 and 1px mask must not crash
    m1 = Image.new("L", (1, 20), 255)
    e1 = effects.emboss(m1, {"profile": "machined", "gloss": 1.0, "gloss_size": 0}, {}, 1.0)
    assert e1.size == (1, 20)

    # negative scalar noise and extreme exposure must not crash
    img = Image.new("RGBA", (16, 16), (100, 100, 100, 255))
    assert effects.apply_noise(img, -0.5, 1, 1.0, {}).size == (16, 16)
    assert effects.adjust(img, {"exposure": 100.0}, {}).size == (16, 16)

    # perspective_warp NumPy fallback and project_box_perspective visor_curve accuracy
    src = Image.new("RGBA", (200, 120), (0, 0, 0, 0))
    src.paste((255, 255, 255, 255), (40, 25, 160, 95))
    spec = {"visor_curve": 0.35, "rotate_y": 18, "rotate_x": -6}
    warped_cv = effects.perspective_warp(src, spec)
    bb_actual = warped_cv.getchannel("A").getbbox()
    assert bb_actual is not None
    bb_proj = effects.project_box_perspective((40.0, 25.0, 160.0, 95.0), (0.0, 0.0, 200.0, 120.0), spec)
    for a, p in zip(bb_actual, bb_proj):
        assert abs(a - p) < 4.5, f"project_box_perspective {bb_proj} vs actual warped bbox {bb_actual}"

    # Verify NumPy fallback produces valid result closely matching OpenCV
    monkeypatch.setattr(effects, "cv2", None)
    warped_np = effects.perspective_warp(src, spec)
    diff = np.abs(np.asarray(warped_cv, dtype=np.int16) - np.asarray(warped_np, dtype=np.int16)).mean()
    assert diff < 3.5


# ---------------------------------------------------------------------------
# 9. frames.py
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("preset", frames.FRAME_PRESETS)
def test_frames_compact_sizes_no_crash_valid_inner_and_alpha_accent(ws, preset):
    # Minimum allowed size (48x36) and compact badge size (96x52) with & without title must render cleanly!
    for w, h, title in ((48, 36, None), (96, 52, "HUD")):
        ops, inner = frames.frame_operations(10, 10, w, h, preset=preset, title=title, accent="#22d3ee@0.85")
        assert len(inner) == 4
        ix, iy, iw, ih = inner
        assert iw >= 0 and ih >= 0
        assert ix >= 10 and iy >= 10 and ix + iw <= 10 + w + 0.01 and iy + ih <= 10 + h + 0.01

        cname = f"fr_{preset}_{w}_{h}_{bool(title)}"
        s.create_canvas(cname, int(w + 40), int(h + 40), background="#050810")
        c = s.store().get(cname)
        c["elements"].extend(ops)
        s.store().save_canvas(c)
        rendered = s.store().renderer(c, 1.0).render()
        assert rendered.size == (w + 40, h + 40)

    # The corner ornament is one closed shape, mirrored on its diagonal
    d = frames._filigree_corner_path(0, 0, 1, 1, 20)
    nums = [float(v) for v in d.replace(",", " ").split() if v not in "MLCZ"]
    pts = list(zip(nums[::2], nums[1::2]))
    assert d.endswith("Z") and all((y, x) in pts for x, y in pts)


# ---------------------------------------------------------------------------
# 10. render.py
# ---------------------------------------------------------------------------

def test_render_text_arc_path_fit_pbr_maps_boolean_miter_and_cache(ws):
    fl = s.store().fonts
    # Empty text on arc / path must not crash
    t_empty_path = render.TextLayout(
        {"id": "ep", "text": "", "size": 16, "path": {"points": [[0, 50], [100, 50]]}}, {}, fl, 1.0
    )
    assert t_empty_path.box_px == (0.0, 50.0, 0.0, 50.0)
    t_empty_arc = render.TextLayout(
        {"id": "ea", "text": "", "size": 16, "arc": {"cx": 50, "cy": 50, "radius": 40}}, {}, fl, 1.0
    )
    assert len(t_empty_arc.box_px) == 4

    # Arc radius smaller than cap height raises clear ValueError instead of scattering glyphs
    with pytest.raises(ValueError, match="arc radius is too small"):
        render.TextLayout(
            {"id": "tiny", "text": "A", "size": 40, "anchor": "top-center",
             "arc": {"cx": 50, "cy": 50, "radius": 8, "side": "outer"}},
            {}, fl, 1.0,
        )

    # Looping path revisiting the final segment earlier must NOT shoot glyphs off-path
    loop_pts = [[0, 0], [100, 0], [100, 100], [0, 100], [0, 0], [100, 0]]
    t_loop = render.TextLayout(
        {"id": "lp", "text": "AB", "size": 14, "path": {"points": loop_pts, "start": 220}}, {}, fl, 1.0
    )
    # Distance 220 is along the bottom edge y=100, NOT the top edge y=0!
    assert t_loop.arc is not None and abs(t_loop.arc[0][2] - 100.0) < 25.0

    # fit_width converges cleanly even from large initial size (120 -> <= 12)
    t_fit = render.TextLayout(
        {"id": "fw", "text": "LONGHEADLINE", "size": 120, "fit_width": 60, "min_size": 6}, {}, fl, 1.0
    )
    assert t_fit.block_w <= 62.0

    # shift_element shifts text.path.points too
    el_path_txt = {"id": "pt", "type": "text", "text": "HI", "x": 0, "y": 0, "path": {"points": [[10, 20], [80, 20]]}}
    render.shift_element(el_path_txt, 15, -5)
    assert el_path_txt["path"]["points"] == [[25.0, 15.0], [95.0, 15.0]]

    # render_pbr_maps: matte element drawn over gold PBR must overwrite metallic & roughness cleanly!
    s.create_canvas("pbr_ov", 120, 120)
    s.add_rect("pbr_ov", 10, 10, 100, 100, radius=8, id="gold_bg", style={"material": "gold"})
    s.add_rect("pbr_ov", 35, 35, 50, 50, radius=4, id="matte_top", style={"fill": "#1e293b"})
    maps = s.store().renderer(s.store().get("pbr_ov")).render_pbr_maps()
    met = np.asarray(maps["metallic"])
    rough = np.asarray(maps["roughness"])
    assert int(met[18, 18]) > 200, "Gold border should be metallic"
    assert int(met[60, 60]) < 15, "Matte overlay on gold must NOT inherit gold metallic=250"
    assert int(rough[60, 60]) > 180, "Matte overlay on gold should stamp matte roughness"

    # Scaled element with clip_mode="luminance" and $number tokens
    s.create_canvas("scl", 120, 40)
    c = s.store().get("scl")
    c["numbers"] = {"w": 100}
    c["elements"] = [
        {"id": "mask_el", "type": "rect", "x": 10, "y": 5, "width": 100, "height": 30, "visible": False,
         "style": {"fill": {"type": "linear", "angle": 0, "stops": [[0, "#ffffff"], [1, "#000000"]]}}},
        {"id": "scaled_el", "type": "rect", "x": 35, "y": 10, "width": 50, "height": 20, "scale_x": 2.0,
         "clip": "mask_el", "clip_mode": "luminance", "style": {"fill": "#22c55e"}},
    ]
    img_s = np.asarray(s.store().renderer(c).render(include_background=False))
    assert int(img_s[20, 15, 3]) > 200 and int(img_s[20, 105, 3]) < 40

    # Boolean outer miter stroke is not clipped, duplicate line endpoints produce valid arrowhead
    s.create_canvas("misc", 140, 140)
    c2 = s.store().get("misc")
    c2["elements"] = [
        {"id": "tri_bool", "type": "boolean", "op": "union",
         "children": [
             {"id": "p1", "type": "polygon", "points": [[70, 20], [110, 100], [30, 100]]},
             {"id": "p2", "type": "rect", "x": 55, "y": 70, "width": 30, "height": 30},
         ],
         "style": {"fill": "#3b82f6", "stroke": {"color": "#ffffff", "width": 6, "align": "outside", "join": "miter"}}},
        {"id": "dup_arrow", "type": "line", "points": [[20, 120], [20, 120], [120, 120], [120, 120]],
         "width": 3, "end_cap": "triangle", "style": {"fill": "#f59e0b"}},
    ]
    out_m = np.asarray(s.store().renderer(c2).render(include_background=False))
    # Sharp outer miter apex above y=20 must be drawn (not clipped at y=14)
    assert out_m[10:18, 68:73, 3].max() > 200
    # Arrowhead at (120, 120) must be drawn despite duplicate endpoints
    assert out_m[114:127, 112:122, 3].max() > 200

    # Ticks & path validation guards
    with pytest.raises(ValueError, match="every"):
        render.vector_geometry({"type": "ticks", "cx": 50, "cy": 50, "radius": 40, "every": -1}, 1.0)
    with pytest.raises(ValueError, match="scale"):
        render.vector_geometry({"type": "path", "d": "M 0 0 L 10 10", "scale": 0}, 1.0)
