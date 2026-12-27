"""Components, frames, styles and icons a project defines for itself (workspace library.json)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import profiles
from .icons import ICON_NAMES
from .store import slugify

KINDS = ("component", "frame", "style", "icon")
_STYLE_KEYS = {"base", "label", "colors", "numbers", "styles", "default_quality", "frame_preset", "studio",
               "corner", "materials"}


def section(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    return kind + "s"


def _icon(spec: dict) -> dict:
    """{"d", "mode", "tags"} on a 24 x 24 grid, from a path or from SVG markup / an .svg file."""
    if spec.get("svg"):
        from . import svgimport
        text = str(spec["svg"]).strip()
        if not text.startswith("<"):
            path = Path(text).expanduser()
            if not path.is_file():
                raise ValueError(f"SVG file not found: {path}")
            text = path.read_text(encoding="utf-8", errors="replace")
        shapes, _, _ = svgimport.convert(text, 0.0, 0.0, 24.0, 24.0, "#ffffff", 2.0)
        if not shapes:
            raise ValueError("the SVG has no drawable shapes")
        stroked = sum("stroke" in s["style"] for s in shapes)
        return {"d": " ".join(s["d"] for s in shapes), "mode": "stroke" if stroked * 2 > len(shapes) else "fill",
                "tags": str(spec.get("tags") or "custom")}
    if not spec.get("d"):
        raise ValueError("an icon needs 'd' (SVG path on a 24 x 24 grid) or 'svg' (markup or a file path)")
    mode = str(spec.get("mode") or "stroke")
    if mode not in ("stroke", "fill"):
        raise ValueError("icon mode must be 'stroke' or 'fill'")
    return {"d": str(spec["d"]), "mode": mode, "tags": str(spec.get("tags") or "custom")}


def _style(name: str, spec: dict) -> dict:
    unknown = set(spec) - _STYLE_KEYS
    if unknown:
        raise ValueError(f"style has unknown keys: {', '.join(sorted(unknown))}. Use {', '.join(sorted(_STYLE_KEYS))}")
    base_name = profiles.normalize_style_preset(spec.get("base") or "minimal")
    base = profiles.STYLE_PRESETS[base_name]
    out = {"base": base_name, "label": str(spec.get("label") or name)}
    for key in ("colors", "numbers", "styles"):
        out[key] = {**base[key], **(spec.get(key) or {})}
    for key in ("default_quality", "frame_preset", "studio"):
        out[key] = spec.get(key) or base[key]
    profiles.normalize_quality(out["default_quality"])
    if spec.get("corner"):
        out["corner"] = str(spec["corner"])
    return out


def _component(kind: str, spec: dict) -> dict:
    build = spec.get("build")
    if not isinstance(build, list) or not build or not all(isinstance(o, dict) and o.get("op") for o in build):
        raise ValueError(f"{kind} needs build: a non-empty list of batch operations")
    params = spec.get("params") or {}
    if not isinstance(params, dict) or not all(str(k).isidentifier() for k in params):
        raise ValueError("params must be an object of plain names and default values")
    out = {"params": params, "build": build, "note": str(spec.get("note") or "")}
    if spec.get("inner") is not None:
        out["inner"] = spec["inner"]
    elif kind == "frame":
        raise ValueError("a frame needs inner: [left, top, right, bottom] insets of its content area")
    return out


_EXAMPLES = {
    "component": '{"params": {"title": "A"}, "build": [{"op": "add_rect", "x": 0, "y": 0, "width": "100%", "height": "100%"}]}',
    "frame": '{"build": [...batch operations], "inner": [16, 40, 16, 16]}',
    "style": '{"base": "minimal", "colors": {"primary": "#8a4b2a"}, "styles": {"button": {"fill": "$primary"}}}',
    "icon": '{"d": "M4 12h16", "mode": "stroke"}'}


def define(store, kind: str, name: str, spec: dict | None) -> dict:
    """Save (or with spec=None remove) one definition and return a short summary."""
    key = section(kind)
    ident = re.sub(r"[^\w]+", "_", slugify(name, kind))
    if spec is None:
        if store.library.get(key, {}).pop(ident, None) is None:
            raise ValueError(f"no {kind} '{ident}'. Defined: {', '.join(sorted(store.library.get(key, {}))) or '(none)'}")
        store.save_library()
        return {"removed": ident, "kind": kind}
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object")
    if not spec:
        raise ValueError(f'spec is empty. Example: {_EXAMPLES.get(kind, "")} - without spec the definition is removed')
    if kind in ("component", "frame") and ident.startswith("add_"):
        raise ValueError("a component name must not start with add_")
    if kind == "icon" and ident in ICON_NAMES:
        raise ValueError(f"'{ident}' is a built-in icon - pick another name")
    if kind == "style" and ident in profiles.STYLE_PRESETS:
        raise ValueError(f"'{ident}' is a built-in style - pick another name (base it on this one)")
    value: Any = (_icon(spec) if kind == "icon" else _style(ident, spec) if kind == "style"
                  else _component(kind, spec))
    store.library.setdefault(key, {})[ident] = value
    store.save_library()
    use = {"component": f'batch op {{"op": "{ident}", "x": .., "y": .., ...}}', "frame": f'add_frame(preset="{ident}")',
           "style": f'set_theme(style_preset="{ident}")', "icon": f'add_icon("{ident}")'}[kind]
    out = {"defined": ident, "kind": kind, "use": use}
    if kind in ("component", "frame"):
        out["params"] = value["params"]
    return out


def import_icons(store, folder: str, prefix: str = "") -> dict:
    """Define every .svg of a folder as an icon."""
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise ValueError(f"folder not found: {root}")
    icons, skipped = store.library.setdefault("icons", {}), {}
    names = []
    for path in sorted(root.glob("*.svg")):
        name = re.sub(r"[^\w]+", "_", slugify(prefix + path.stem, "icon"))
        try:
            icons[name] = _icon({"svg": str(path)})
            names.append(name)
        except ValueError as exc:
            skipped[path.name] = str(exc)
    if not names:
        raise ValueError(f"no usable .svg files in {root}")
    licenses = [p.name for p in root.iterdir() if p.stem.lower() in ("license", "licence", "copying", "ofl")]
    store.save_library()
    out = {"icons": names, "license_files": licenses}
    if not licenses:
        out["note"] = "no license file in the folder - check that you may ship these icons"
    if skipped:
        out["skipped"] = skipped
    return out
