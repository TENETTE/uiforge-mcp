"""Own look instead of a preset: a dashboard and its phone version, and a skill wheel, drawn with the batch language.

    python examples/demo_open_design.py   ->  examples/dashboard.png, examples/dashboard_phone.png, examples/skill_wheel.png
"""
import tempfile
from pathlib import Path

from uiforge_mcp import server as ui
from uiforge_mcp.store import Store
from uiforge_mcp.tools_workflow import resize_canvas

OUT = Path(__file__).parent
ui.set_store(Store(Path(tempfile.mkdtemp()) / "ws"))


def save(canvas: str, name: str) -> None:
    ui.export_png(canvas, path=str(OUT / name), include_background=True)


# ---- 1. a light dashboard: own theme, computed chart, donut and table
ui.set_theme(colors={"bg": "#f6f2ec", "surface": "#ffffff", "primary": "#8a4b2a", "accent": "#2e7f6d", "text": "#221a14",
                     "muted": "#6d6058", "success": "#1f7a4d", "danger": "#b3261e"},
             numbers={"radius-md": 14},
             styles={"panel": {"fill": "$surface", "stroke": {"color": "#e5dcd0", "width": 1}}, "body": {"font": "Inter", "size": 14}})
ui.create_canvas("dashboard", 1280, 760, background="$bg")
ui.batch("dashboard", [
    {"op": "add_text", "text": "Roast & Co. - today", "x": 32, "y": 40, "size": 28, "weight": 700, "color": "$text"},
    {"op": "let", "g": 16, "w": "(canvas.width - 64 - 3*g) / 4"},
    {"op": "repeat", "as": "k", "over": [{"n": "Revenue", "v": "$18,432", "s": "+8.4% on yesterday"},
                                         {"n": "Cups sold", "v": "1,962", "s": "+5.1% on yesterday"},
                                         {"n": "Average order", "v": "$9.40", "s": "-2.0% on yesterday"},
                                         {"n": "Best seller", "v": "Latte", "s": "412 sold"}],
     "do": [{"op": "add_stat_card", "id": "card_{i}", "x": "32 + i*(w+g)", "y": 88, "width": "w", "height": 96,
             "label": "{k.n}", "value": "{k.v}", "subvalue": "{k.s}"}]},
    {"op": "add_rect", "id": "left", "x": 32, "y": 204, "width": "2*w + g + 120", "height": 300, "radius": 14, "style": "panel"},
    {"op": "add_chart", "id": "sales", "kind": "area", "title": "Revenue by hour", "x": "left.left + 20", "y": "left.top + 20",
     "width": "left.width - 40", "height": 260, "data": [300, 980, 1520, 1390, 1180, 1740, 1960, 1420, 1210, 1380, 1890, 1670, 1090, 690],
     "labels": [f"{h:02d}" for h in range(7, 21)]},
    {"op": "add_rect", "id": "right", "x": "left.right + g", "y": 204, "width": "canvas.width - 32 - left.right - g", "height": 300,
     "radius": 14, "style": "panel"},
    {"op": "add_chart", "id": "mix", "kind": "donut", "title": "Mix", "x": "right.left + 24", "y": "right.top + 40", "width": "right.width - 48",
     "height": 220, "data": [31, 22, 19, 14, 14], "labels": ["Latte", "Filter", "Americano", "Mocha", "Pastry"]},
    {"op": "add_table", "id": "shops", "x": 32, "y": 524, "width": "canvas.width - 64", "columns": ["Shop", "Revenue", "Cups", "Goal", "Manager"],
     "rows": [["Harbour", "$6,248", "684", {"text": "108%", "color": "$success"}, "Ada Lind"],
              ["Old Town", "$5,120", "548", {"text": "102%", "color": "$success"}, "Jonas Weber"],
              ["Station", "$4,011", "421", {"text": "96%", "color": "$danger"}, "Mia Costa"],
              ["Park", "$3,053", "309", {"text": "88%", "color": "$danger"}, "Noah Berg"]]},
])
save("dashboard", "dashboard.png")
ui.duplicate_canvas("dashboard", "phone")
resize_canvas("phone", 390, reflow=True)
save("phone", "dashboard_phone.png")

# ---- 2. a skill wheel: loops, sin / cos and a component of its own
ui.define("component", "skill_node", {
    "params": {"tone": "#ff7a59", "icon": "flame", "open": True},
    "build": [{"op": "add_ellipse", "id": "disc", "cx": "50%", "cy": "50%", "rx": "50%", "ry": "50%",
               "style": {"fill": "=where(open, tone, '#1b1838')", "stroke": {"color": "=where(open, '#ffffff', '#4b4675')", "width": 2}}},
              {"op": "add_icon", "id": "mark", "name": "=where(open, icon, 'lock')", "x": 13, "y": 13, "size": 26,
               "color": "=where(open, '#ffffff', '#7d78a8')"}]})
ui.create_canvas("wheel", 760, 760, background={"type": "radial", "cx": 0.5, "cy": 0.5, "r": 0.75, "stops": ["#1d1647", "#0a0820"]})
ui.batch("wheel", [
    {"op": "repeat", "as": "b", "over": [{"tone": "#ff7a59", "icon": "flame", "at": -90}, {"tone": "#4fb3ff", "icon": "shield", "at": 30},
                                         {"tone": "#b482ff", "icon": "bolt", "at": 150}],
     "do": [{"op": "add_arc", "id": "rim_{i}", "cx": 380, "cy": 380, "radius": 330, "start_angle": "b.at - 56", "end_angle": "b.at + 56",
             "thickness": 4, "color": "{b.tone}", "cap": "round"},
            {"op": "add_arc", "id": "field_{i}", "cx": 380, "cy": 380, "radius": 206, "start_angle": "b.at - 56", "end_angle": "b.at + 56",
             "thickness": 236, "color": "{b.tone}@0.10"},
            {"op": "let", "branch": "=i"},
            {"op": "repeat", "count": 3, "as": "k", "do": [
                {"op": "let", "r": "120 + k*85", "start": "where(k == 0, 40, 120)", "a": "b.at + where(k == 0, 0, where(k == 1, -22, 18))"},
                {"op": "add_line", "id": "link_{branch}_{k}", "width": 4, "color": "{b.tone}@0.7",
                 "points": [["380 + cos(b.at)*start", "380 + sin(b.at)*start"], ["380 + cos(a)*r", "380 + sin(a)*r"]]},
                {"op": "skill_node", "id": "node_{branch}_{k}", "x": "380 + cos(a)*r - 26", "y": "380 + sin(a)*r - 26", "width": 52, "height": 52,
                 "tone": "{b.tone}", "icon": "{b.icon}", "open": "=k < 2 - (branch % 2)"}]}]},
    {"op": "add_ellipse", "id": "hub", "cx": 380, "cy": 380, "rx": 58, "ry": 58,
     "style": {"fill": "#120e30", "stroke": {"color": {"type": "conic", "from": -90, "stops": ["#ff7a59", "#4fb3ff", "#b482ff", "#ff7a59"]}, "width": 8}}},
    {"op": "add_text", "id": "level", "text": "24", "x": 380, "y": 374, "anchor": "center", "size": 36, "weight": 700, "color": "#ffffff"},
    {"op": "add_text", "id": "level_name", "text": "LEVEL", "x": 380, "y": 402, "anchor": "center", "size": 12, "weight": 600, "letter_spacing": 2,
     "color": "#b9b3e6"},
])
save("wheel", "skill_wheel.png")
