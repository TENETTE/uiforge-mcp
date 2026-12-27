"""Re-flow a finished design to a narrower screen: parts keep their look, rows wrap, containers grow."""

from __future__ import annotations

import copy
from typing import Any

from .render import shift_element

Box = list[float]


class _Block:
    """One part that moves as a whole: a composite group or a single element, with the blocks lying on it."""

    def __init__(self, elements: list[dict], boxes: dict[str, Box]):
        self.elements = elements
        rects = [boxes[e["id"]] for e in elements]
        self.box = [min(b[0] for b in rects), min(b[1] for b in rects), max(b[2] for b in rects), max(b[3] for b in rects)]
        self.inside: list[_Block] = []
        self.redraw: Any = None  # charts, tables and rich text are laid out again instead of being stretched

    @property
    def width(self) -> float:
        return self.box[2] - self.box[0]

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]

    def holds(self, other: _Block) -> bool:
        a, b = self.box, other.box
        area = max(1.0, other.width * other.height)
        overlap = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        return self.width * self.height > area * 1.1 and overlap >= area * 0.85


def _redraw(store, canvas: dict, block: _Block, same_ids: bool) -> Any:
    """A function that draws the block's chart / table / rich text again for a new width and returns its height."""
    from .parts import BUILDERS
    first = next((e for e in block.elements if e.get("_part")), None)
    part = (first or {}).get("_part") or {}
    if part.get("op") not in BUILDERS or same_ids and part["op"] == "add_rich_text":
        return None
    name, build = BUILDERS[part["op"]]

    def draw(x: float, y: float, width: float) -> float:
        from .profiles import resolve_profile
        from .server import _prepare
        args = {**part["args"], "x": x, "y": y}
        wide = "max_width" if part["op"] == "add_rich_text" else "width"
        args[wide] = min(width, float(args.get(wide) or width)) if wide == "max_width" else width
        base = first["id"].rsplit("_", 1)[0]
        made = build(store, args, base, str(resolve_profile(store.theme, canvas).get("style_base") or "minimal"))
        old = {e["id"]: e for e in block.elements}
        fresh = []
        for item in made:
            before = old.pop(item["id"], None)
            if before is None and same_ids:
                continue
            el = {"type": item["type"], **_prepare(item["type"], {k: v for k, v in item.items() if k != "type"})}
            el.update({k: before[k] for k in ("style", "layer", "group", "clip", "font") if before and k in before})
            fresh.append({k: v for k, v in el.items() if v is not None})
        fresh[0]["_part"] = {"op": part["op"], "args": args}
        at = canvas["elements"].index(block.elements[0])
        gone = {id(e) for e in block.elements}
        head = [e for e in canvas["elements"][:at] if id(e) not in gone]
        canvas["elements"][:] = [*head, *fresh, *(e for e in canvas["elements"][at:] if id(e) not in gone)]
        r = store.renderer({**canvas, "elements": fresh, "bindings": []})
        return max(r.element_box(e)[3] for e in fresh) - y

    return draw


def _blocks(canvas: dict, boxes: dict[str, Box], store=None, same_ids: bool = False,
            owner: dict | None = None) -> list[_Block]:
    groups: dict[str, list[dict]] = {}
    for el in canvas["elements"]:
        if el["id"] in boxes:
            groups.setdefault(f"g:{el['group']}" if el.get("group") else f"e:{el['id']}", []).append(el)
    blocks = [_Block(els, boxes) for els in groups.values()]
    for block in blocks:
        block.redraw = _redraw(store, owner or canvas, block, same_ids) if store else None
    order = sorted(blocks, key=lambda b: b.width * b.height)
    top = []
    for i, block in enumerate(order):
        parent = next((p for p in order[i + 1:] if p.holds(block)), None)
        (parent.inside if parent else top).append(block)
    return top


def _rows(blocks: list[_Block]) -> list[list[_Block]]:
    """Rows from top to bottom, each from left to right."""
    rows: list[list[_Block]] = []
    for b in sorted(blocks, key=lambda b: b.box[1]):
        mid = (b.box[1] + b.box[3]) / 2
        row = next((r for r in rows if r[0].box[1] - 2 <= mid <= r[0].box[3] + 2 and b.height < r[0].height * 1.8), None)
        if row:
            row.append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b.box[0]) for r in rows]


def _fit_part(el: dict, box: Box, old: Box, new: Box) -> None:
    """Move and stretch one element of a block from the block's old box to its new one, by its own edges."""
    for axis, (near, far, pos, size) in enumerate(((0, 2, "x", "width"), (1, 3, "y", "height"))):
        whole, target = old[far] - old[near], new[far] - new[near]
        a, b = box[near] - old[near], old[far] - box[far]
        length, grow = box[far] - box[near], target - whole
        delta = new[near] - old[near]
        if abs(grow) > 0.5:
            if size in el and length >= whole * 0.6 and el.get("type") != "line":
                el[size] = max(1.0, float(el[size]) + grow)
            elif el.get("type") == "line" and length >= whole * 0.6:
                k = max(0.05, (length + grow) / length)
                first = min(float(p[axis]) for p in el["points"])
                el["points"] = [[first + (float(p[axis]) - first) * k if i == axis else float(p[i]) for i in (0, 1)]
                                for p in el["points"]]
            elif axis == 0 and el.get("type") == "text" and length + a + b > target:
                delta += 0 if a <= b else grow
                room = target - (a if a <= b else b) - min(a, b, 12)
                if length > room > 12:
                    el["fit_width"] = min(float(el.get("fit_width") or room), room)
            elif axis == 0 and el.get("type") == "text" and length >= whole - 6:  # a text on its own keeps its side
                side = str(el.get("anchor") or "left")
                delta += grow if side.endswith("right") else 0 if side.endswith("left") else grow / 2
            elif abs(a - b) <= 3:
                delta += grow / 2
            elif a > b:
                delta += grow
        shift_element(el, delta if axis == 0 else 0, delta if axis == 1 else 0)
        for key in ("max_width", "fit_width"):
            if axis == 0 and el.get(key) and grow < 0 and length >= whole * 0.6 and size not in el:
                el[key] = max(24.0, float(el[key]) + grow)


def _place(block: _Block, x: float, y: float, width: float, boxes: dict[str, Box]) -> float:
    """Put a block at x, y with a width; returns its new height (containers grow around their content)."""
    if block.redraw and abs(width - block.width) > 1:
        return block.redraw(x, y, width)
    height = block.height
    if block.inside:
        pads = [min(c.box[0] for c in block.inside) - block.box[0], block.box[2] - max(c.box[2] for c in block.inside)]
        side = max(8.0, min(24.0, *(p for p in pads)))
        top = min(c.box[1] for c in block.inside) - block.box[1]
        bottom = max(8.0, min(24.0, block.box[3] - max(c.box[3] for c in block.inside)))
        inner = _flow(block.inside, x + side, y + top, width - side * 2, boxes)
        height = top + inner + bottom
    for el in block.elements:
        _fit_part(el, boxes[el["id"]], block.box, [x, y, x + width, y + height])
    return height


def _flow(blocks: list[_Block], x0: float, y0: float, width: float, boxes: dict[str, Box]) -> float:
    x, y, row_h, last_bottom = x0, y0, 0.0, None
    for b, starts_row in ((b, i == 0) for row in _rows(blocks) for i, b in enumerate(row)):
        if starts_row:
            x = x0
        wide = b.width >= width * 0.55
        w = width if wide else b.width
        gap_x = 10.0
        gap_y = 16.0 if last_bottom is None else max(10.0, min(28.0, b.box[1] - last_bottom))
        if x > x0 and x + w > x0 + width + 0.5:
            x, y, row_h = x0, y + row_h + gap_y, 0.0
        elif x == x0 and row_h:
            y, row_h = y + row_h + gap_y, 0.0
        h = _place(b, x, y, w, boxes)
        row_h = max(row_h, h)
        last_bottom = b.box[3]
        x = x0 if wide else x + w + gap_x
        if wide:
            y, row_h = y, h
    return y + row_h - y0


def reflow(store, canvas: dict, width: float, margin: float = 20.0, same_ids: bool = False) -> dict:
    """A copy of ``canvas`` laid out for ``width`` units; its height follows the content.
    same_ids: only move and restyle elements that exist, as CSS for an existing page has to."""
    out = copy.deepcopy(canvas)
    r = store.renderer(canvas)
    boxes: dict[str, Box] = {}
    for el in r.canvas["elements"]:
        if el.get("visible") is False:
            continue
        x0, y0, x1, y1 = r.element_box(el)
        if x1 > x0 or y1 > y0:
            boxes[el["id"]] = [x0, y0, x1, y1]
    out["elements"] = [e for e in out["elements"] if e["id"] in boxes]
    for el in out["elements"]:
        el.pop("pin", None)
        el.pop("layout", None)
    full = [e["id"] for e in out["elements"] if boxes[e["id"]][2] - boxes[e["id"]][0] >= canvas["width"] * 0.97
            and boxes[e["id"]][3] - boxes[e["id"]][1] >= canvas["height"] * 0.97]
    parts: dict[str, Any] = {**out, "elements": [e for e in out["elements"] if e["id"] not in full]}
    top = _blocks(parts, boxes, store, same_ids, out)
    start = min([b.box[1] for b in top] or [0.0])
    height = _flow(top, margin, min(start, 32.0), width - margin * 2, boxes)
    out["width"], out["height"] = int(round(width)), int(round(min(start, 32.0) + height + margin))
    for el in out["elements"]:
        if el["id"] in full:  # backdrops cover the new page
            for key, value in (("x", 0), ("y", 0), ("width", out["width"]), ("height", out["height"])):
                if key in el:
                    el[key] = value
    return out


def rearrange(store, canvas: dict, mode: str) -> str:
    """Change the composition of a canvas in place: "mirror" its parts left to right or set them as one "column"."""
    r = store.renderer(canvas)
    boxes = {}
    for el in r.canvas["elements"]:
        b = list(r.element_box(el))
        if el.get("visible") is not False and not (b[2] - b[0] >= canvas["width"] * 0.97 and b[3] - b[1] >= canvas["height"] * 0.97):
            boxes[el["id"]] = b
    top = _blocks(canvas, boxes, store if mode != "mirror" else None)
    if len(top) < 2:
        return "same layout"
    if mode == "mirror":
        def move(block: _Block, dx: float) -> None:
            for el in block.elements:
                shift_element(el, dx, 0)
            for child in block.inside:
                move(child, dx)

        for block in top:
            move(block, canvas["width"] - block.box[2] - block.box[0])
        return "mirrored layout"
    width = canvas["width"] * 0.62
    height = _flow(top, (canvas["width"] - width) / 2, min(b.box[1] for b in top), width, boxes)
    canvas["height"] = int(max(canvas["height"], round(height + min(b.box[1] for b in top) * 2)))
    return "one centred column"
