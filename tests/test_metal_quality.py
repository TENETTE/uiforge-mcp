"""Metal on thin shapes: smooth bevels on slanted edges, and highlights that stay the colour of the metal."""

import math

import numpy as np
import pytest
from PIL import Image

from uiforge_mcp import effects, pbr
from uiforge_mcp.frames import frame_operations
from uiforge_mcp.materials import _MATERIALS


@pytest.mark.parametrize("degrees", [0, 3, 8, 20, 30])
def test_edge_distance_has_no_stairs(degrees):
    w, h, sub, a = 240, 140, 8, math.radians(degrees)
    yy, xx = np.mgrid[0:h * sub, 0:w * sub] / sub + 0.5 / sub
    inside = (yy - 20) * math.cos(a) - xx * math.sin(a) > 0
    mask = np.uint8(np.round(inside.reshape(h, sub, w, sub).mean((1, 3)) * 255))
    y, x = np.mgrid[0:h, 0:w] + 0.5
    true = (y - 20) * math.cos(a) - x * math.sin(a)
    band = (true > 1.5) & (true < 8) & (x > 12) & (x < w - 12) & (y < h - 12)
    gy, gx = np.gradient(effects.distance_field(mask))
    angle = np.degrees(np.arctan2(gx, gy))[band]
    assert np.ptp(angle) < 14  # was 27 with whole-pixel distances


@pytest.mark.parametrize("name", ["gold", "bronze", "copper"])
def test_thin_coloured_metal_does_not_burn_to_white(name):
    size = (400, 240)
    fill, mask = Image.new("RGBA", size, _MATERIALS[name]["color"]), Image.new("L", size, 255)
    out = np.asarray(pbr.shade_pbr(fill, mask, _MATERIALS[name]["pbr"], 1.0)).astype(int)
    rail = out[2:8, 40:360, :3]  # the top moulding of a frame
    assert (rail[..., 0] - rail[..., 2]).mean() > 60
    assert (rail.min(-1) > 225).mean() < 0.02


def test_only_relief_materials_get_a_finer_ornament_bevel():
    def ornament(material):
        ops, _ = frame_operations(0, 0, 400, 260, "royal_ornate", material=material)
        return next(o for o in ops if o["id"].endswith("scroll_0"))["style"]

    assert ornament("gold")["pbr"] == {"bevel_size": 2.5}
    assert ornament({"name": "gold", "color": "#ffcc55"})["pbr"] == {"bevel_size": 2.5}
    assert "pbr" not in ornament("neon")
