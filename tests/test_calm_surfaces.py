"""Hand-picked surfaces stay calm: fine grain on dark panels, no hot spot in glows, no rings from compression."""

import io

import cv2
import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import effects
from uiforge_mcp import server as s
from uiforge_mcp.frames import FRAME_PRESETS
from uiforge_mcp.profiles import STYLE_PRESETS
from uiforge_mcp.store import Store
from uiforge_mcp.svgexport import webp_bytes


@pytest.fixture(autouse=True)
def store(tmp_path):
    s.set_store(Store(tmp_path))
    yield
    s.set_store(None)


def surface(canvas: str, inset: int = 70) -> np.ndarray:
    img = s.store().renderer(s.store().get(canvas)).render(include_background=True).convert("RGB")
    return np.asarray(img, dtype=np.float32)[inset:-inset, inset:-inset]


def grain(a: np.ndarray) -> float:
    """Pixel-to-pixel roughness as a share of the brightness."""
    y = a.mean(-1)
    return float((y - cv2.GaussianBlur(y, (0, 0), 3)).std() / max(1.0, y.mean()))


@pytest.mark.parametrize("preset", FRAME_PRESETS)
def test_frame_beds_have_fine_grain(preset):
    s.create_canvas("c", 480, 320, background="#0a0a12")
    s.add_frame("c", 10, 10, 460, 300, preset=preset)
    assert grain(surface("c")) < 0.10  # royal_ornate was 0.20, medieval_iron 0.33


@pytest.mark.parametrize("style", STYLE_PRESETS)
def test_style_surfaces_have_fine_grain(style):
    s.set_theme(style_preset=style)
    for name in ("panel", "button"):
        s.create_canvas(name, 480, 320, background="$bg")
        s.add_rect(name, 0, 0, 480, 320, style=name)
        assert grain(surface(name)) < 0.10, name


def test_grain_object_keeps_the_exact_amount():
    dark = Image.new("RGBA", (200, 200), "#201830")
    plain, exact = (np.asarray(effects.apply_noise(dark, n, 1, 1.0, {}), dtype=float)[..., 2].std() for n in (0.05, {"amount": 0.05}))
    assert exact == pytest.approx(6.4, abs=0.3) and plain < exact / 2


@pytest.mark.parametrize("name", ["iron", "carbon_twill"])
def test_dark_materials_are_dark(name):
    s.create_canvas("m", 480, 320)
    s.add_rect("m", 0, 0, 480, 320, style={"material": name})
    assert surface("m").mean() < 115  # both are listed as dark, for light text


def test_small_webp_keeps_dark_gradients_exact():
    s.create_canvas("c", 480, 320, background="#0a0a12")
    s.add_frame("c", 10, 10, 460, 300, preset="royal_ornate")
    img = s.store().renderer(s.store().get("c")).render(include_background=True).convert("RGBA")
    back = Image.open(io.BytesIO(webp_bytes(img, 88))).convert("RGBA")
    assert np.array_equal(np.asarray(back), np.asarray(img))
