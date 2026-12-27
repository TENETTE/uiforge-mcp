"""Styles and frames keep their look, and stay different from each other.

Each picture is reduced to a small colour grid, so fonts or drivers may differ slightly while a real change fails.
After an intended change: UIFORGE_UPDATE_VISUALS=1 pytest tests/test_visual_baseline.py, then look at the pictures.
"""
import itertools
import json
import os
from pathlib import Path

import numpy as np
import pytest

from uiforge_mcp import effects, gpu
from uiforge_mcp import server as s
from uiforge_mcp.frames import FRAME_PRESETS
from uiforge_mcp.profiles import STYLE_PRESETS
from uiforge_mcp.store import Store

FILE = Path(__file__).with_name("visual_baseline.json")
KIT = [{"op": "add_button", "id": "b", "x": 12, "y": 12, "width": 150, "height": 48, "label": "Play", "icon": "play"},
       {"op": "add_button", "id": "b2", "x": 12, "y": 72, "width": 150, "height": 44, "label": "Options", "variant": "secondary"},
       {"op": "add_slot", "id": "s", "x": 180, "y": 12, "width": 96, "height": 96, "icon": "gem", "rarity": "epic", "label": "Gem"},
       {"op": "add_progress_bar", "id": "p", "x": 12, "y": 150, "width": 264, "height": 18, "label": "HP"},
       {"op": "add_stat_card", "id": "c", "x": 292, "y": 12, "width": 176, "height": 96, "label": "Gold", "value": "120", "icon": "coin"},
       {"op": "add_input", "id": "i", "x": 292, "y": 140, "width": 176, "height": 38, "placeholder": "Name"}]


@pytest.fixture(autouse=True)
def cpu():
    gpu.select_backend("cpu")
    yield
    gpu.select_backend(None)
    s.set_store(None)


def grid(canvas: str) -> list:
    st = s.store()
    img = st.renderer(st.get(canvas)).render(include_background=True).convert("RGB").resize((24, 10), 4)
    return np.asarray(effects.encode_space(np.asarray(img, dtype=np.float64), "oklab")).round(3).tolist()


def draw(tmp_path) -> dict:
    out = {}
    for name in STYLE_PRESETS:
        s.set_store(Store(tmp_path / name))
        s.set_theme(style_preset=name)
        s.create_canvas("k", 480, 200, background="$bg")
        s.batch("k", KIT)
        out[f"style:{name}"] = grid("k")
    s.set_store(Store(tmp_path / "frames"))
    for name in FRAME_PRESETS:
        s.create_canvas(name, 480, 200, background="#15121c")
        s.add_frame(name, 12, 12, 456, 176, preset=name)
        out[f"frame:{name}"] = grid(name)
    return out


def test_looks_match_the_approved_baseline_and_differ_from_each_other(tmp_path):
    now = draw(tmp_path)
    if os.environ.get("UIFORGE_UPDATE_VISUALS"):
        FILE.write_text(json.dumps(now, separators=(",", ":")), encoding="utf-8")
    base = json.loads(FILE.read_text(encoding="utf-8"))
    changed = {k: round(float(np.abs(np.array(now[k]) - np.array(base[k])).mean()), 4) for k in now}
    assert {k: v for k, v in changed.items() if v > 0.015} == {}
    for a, b in itertools.combinations([k for k in now if k.startswith("style:")], 2):
        assert float(np.abs(np.array(now[a]) - np.array(now[b])).mean()) > 0.012, f"{a} and {b} look the same"
