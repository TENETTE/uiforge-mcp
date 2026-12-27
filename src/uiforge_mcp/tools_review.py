"""Working together: compare with a reference, verify real exports, notes from people, HTML import, transforms."""

from __future__ import annotations

import html
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image as PILImage
from PIL import ImageDraw

from . import effects as fxlib
from .render import shift_element
from .server import Image, _atomic_canvas_op, _label_font, _maybe_json, _png_bytes, _round, store, tool
from .store import Store, named_workspace, shared_workspace, slugify

__all__ = ["compare_to", "verify_export", "add_note", "get_notes", "resolve_note", "import_html", "transform_elements",
           "copy_library"]


def _lab(img: PILImage.Image) -> np.ndarray:
    rgb = np.asarray(img.convert("RGB"), dtype=np.float64)
    return np.asarray(fxlib.encode_space(rgb, "oklab"), dtype=np.float64)


def _palette(img: PILImage.Image, count: int = 6) -> list[dict]:
    small = img.convert("RGB").resize((160, max(1, round(160 * img.height / img.width))))
    q = small.quantize(count, method=PILImage.Quantize.MEDIANCUT)
    pal, total = q.getpalette() or [], small.width * small.height
    rows = sorted(q.getcolors() or [], reverse=True)
    return [{"color": "#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]), "share": round(n / total, 3)} for n, i in rows]


def _detail(lab: np.ndarray) -> float:
    """Average edge strength: how busy a picture is."""
    gy, gx = np.gradient(lab[..., 0])
    return float(np.hypot(gx, gy).mean())


def _difference(ours: PILImage.Image, other: PILImage.Image, unit: float) -> tuple[dict, PILImage.Image]:
    """Measured differences of two equally sized pictures plus a sheet: ours | other | where they differ."""
    a, b = _lab(ours), _lab(other)
    delta = np.sqrt(((a - b) ** 2).sum(-1))
    rows, cols = 6, 8
    h, w = delta.shape
    cells = []
    for r in range(rows):
        for c in range(cols):
            y0, y1, x0, x1 = h * r // rows, h * (r + 1) // rows, w * c // cols, w * (c + 1) // cols
            cells.append((float(delta[y0:y1, x0:x1].mean()), [x0, y0, x1 - x0, y1 - y0]))
    worst = [{"region_xywh": [_round(v / unit) for v in box], "difference": round(d, 3)}
             for d, box in sorted(cells, key=lambda t: -t[0])[:4] if d > 0.03]
    report = {
        "difference": round(float(delta.mean()), 4), "largest_differences": worst,
        "brightness": {"ours": round(float(a[..., 0].mean()), 3), "other": round(float(b[..., 0].mean()), 3)},
        "colourfulness": {"ours": round(float(np.hypot(a[..., 1], a[..., 2]).mean()), 3),
                          "other": round(float(np.hypot(b[..., 1], b[..., 2]).mean()), 3)},
        "detail": {"ours": round(_detail(a), 4), "other": round(_detail(b), 4)},
        "palette": {"ours": _palette(ours), "other": _palette(other)},
    }
    heat = np.clip(delta / 0.35, 0, 1)
    warm = np.stack([heat * 255, heat * 90, 40 + heat * 20], -1).astype(np.uint8)
    k = min(1.0, 620 / ours.width)
    tiles = [im.convert("RGB").resize((max(1, round(ours.width * k)), max(1, round(ours.height * k))), PILImage.LANCZOS)
             for im in (ours, other, PILImage.fromarray(warm))]
    tw, th = tiles[0].size
    sheet = PILImage.new("RGB", (tw * 3 + 40, th + 34), (14, 17, 24))
    draw = ImageDraw.Draw(sheet)
    for i, (tile, name) in enumerate(zip(tiles, ("CANVAS", "OTHER", "DIFFERENCE"))):
        sheet.paste(tile, (10 + i * (tw + 10), 26))
        draw.text((10 + i * (tw + 10), 6), name, fill=(226, 232, 240), font=_label_font(13))
    return report, sheet


def _canvas_picture(c: dict, state: str | None = None) -> tuple[PILImage.Image, float]:
    unit = min(1.0, 1280 / max(c["width"], c["height"]))
    view = dict(c, background=c.get("background") or c.get("preview_background") or "#0b0f17")
    return store().renderer(view, unit, state=state).render(include_background=True).convert("RGB"), unit


@tool
def compare_to(canvas: str, image: str, state: str | None = None):
    """Put a canvas next to a reference picture (a screenshot, moodboard or an engine capture) and measure the gap.

    Returns a sheet - canvas | reference | where they differ - plus numbers: brightness, colourfulness, detail,
    palettes with shares and the regions that differ most. Use it to match a direction (light, weight, density),
    not to copy a protected design. There is no score to maximise: decide which differences are wanted.
    """
    c = store().get(canvas)
    path = Path(image).expanduser()
    if not path.is_file():
        raise ValueError(f"image not found: {path.resolve()} - use an absolute path")
    ours, unit = _canvas_picture(c, state)
    with PILImage.open(path) as im:
        other = im.convert("RGB")
    note = None
    if abs(other.width / other.height - ours.width / ours.height) > 0.02:
        note = "the reference has another aspect ratio and was centre-cropped"
    k = max(ours.width / other.width, ours.height / other.height)
    big = other.resize((max(ours.width, round(other.width * k)), max(ours.height, round(other.height * k))), PILImage.LANCZOS)
    left, top = (big.width - ours.width) // 2, (big.height - ours.height) // 2
    report, sheet = _difference(ours, big.crop((left, top, left + ours.width, top + ours.height)), unit)
    if note:
        report["note"] = note
    return [Image(data=_png_bytes(sheet), format="png"), json.dumps({"canvas": c["id"], **report}, ensure_ascii=False)]


# ------------------------------------------------------------------ real engines

def _run(cmd: list[str], timeout: float, cwd: Path | None = None) -> subprocess.CompletedProcess:
    # stdin must be closed: this process talks MCP over its own stdin.
    return subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def _browser() -> str:
    from .studio_ui import _find_chromium_app_browser
    exe = _find_chromium_app_browser()
    if not exe:
        raise ValueError("this needs Edge, Chrome or Chromium installed")
    return exe


def _headless(page: Path, work: Path, width: int, height: int, *extra: str) -> subprocess.CompletedProcess:
    """Open a local page in a throw-away browser profile that cannot reach the network."""
    res = _run([_browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--hide-scrollbars",
                 "--force-device-scale-factor=1", "--host-resolver-rules=MAP * ~NOTFOUND", "--allow-file-access-from-files",
                 f"--user-data-dir={work / 'profile'}", f"--window-size={width},{height}", "--virtual-time-budget=3000",
                 *extra, page.resolve().as_uri()], 60)
    if res.returncode:
        raise ValueError(f"the browser could not open the page (exit code {res.returncode}): {res.stderr.strip()[-600:]}")
    return res


_WPF_PROJECT = """<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net{v}-windows</TargetFramework>
<UseWPF>true</UseWPF><Nullable>disable</Nullable></PropertyGroup><ItemGroup><Resource Include="*.png;*.ttf;*.otf"/></ItemGroup></Project>"""
_WPF_MAIN = """using System; using System.IO; using System.Windows; using System.Windows.Controls; using System.Windows.Media; using System.Windows.Media.Imaging;
static class Shot {{ [STAThread] static void Main() {{ var v = new Border {{ Child = new UIForge.Views.{cls}() }}; var size = new Size({w}, {h});
v.Measure(size); v.Arrange(new Rect(size)); v.UpdateLayout(); var b = new RenderTargetBitmap({w}, {h}, 96, 96, PixelFormats.Pbgra32); b.Render(v);
var e = new PngBitmapEncoder(); e.Frames.Add(BitmapFrame.Create(b)); using (var f = File.Create("shot.png")) e.Save(f); }} }}"""


@tool
def verify_export(canvas: str, engine: str = "web"):
    """Really run an export and compare the result with the canvas, instead of trusting the generated files.

    engine "web": the exported page is opened in the installed Edge / Chrome (offline, throw-away profile).
    engine "wpf": the exported C# project is compiled with the installed .NET SDK and its window is rendered.
    Returns the picture pair, the measured difference and compiler messages. Other engines must be checked in their editor.
    """
    from .tools_delivery import export_screen
    st = store()
    c = st.get(canvas)
    engine = str(engine).lower()
    if engine not in ("web", "wpf"):
        raise ValueError("engine must be 'web' or 'wpf'")
    ours, unit = _canvas_picture(c)
    w, h = int(c["width"]), int(c["height"])
    with tempfile.TemporaryDirectory(prefix="uiforge-verify-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        messages: list[str] = []
        shot = work / "shot.png"
        if engine == "web":
            from .server import export_web
            export_web([c["id"]], out_dir=str(work / "site"), layout="fit")
            # browser windows are at least 500 px wide; a narrower page sits in the middle
            res = _headless(work / "site" / "index.html", work, max(w, 500), h, f"--screenshot={shot}")
        else:
            dotnet = shutil.which("dotnet")
            sdks = _run([dotnet, "--list-sdks"], 30).stdout if dotnet else ""
            versions = sorted({m[1] for m in re.finditer(r"^(\d+)\.0\.", sdks, re.M)}, key=int)
            if not versions:
                raise ValueError("engine 'wpf' needs the .NET SDK (dotnet)")
            out = export_screen(c["id"], "wpf", out_dir=str(work / "app"))
            cls = next(Path(f).stem for f in out["files"] if f.endswith(".xaml"))
            app = work / "app"
            (app / "app.csproj").write_text(_WPF_PROJECT.replace("{v}", f"{versions[-1]}.0"), encoding="utf-8")
            (app / "Shot.cs").write_text(_WPF_MAIN.format(cls=cls, w=w, h=h), encoding="utf-8")
            res = _run([dotnet, "build", "-v", "q", "--nologo", "-o", str(work / "bin")], 120, app)
            messages = sorted({re.sub(r"\s*\[[^\]]*\]$", "", ln).rsplit("app\\", 1)[-1] for ln in res.stdout.splitlines()
                               if re.search(r"(error|warning) [A-Z]+\d+", ln)})[:10]
            if res.returncode:
                return {"canvas": c["id"], "engine": engine, "built": False, "messages": messages or [res.stdout[-600:]]}
            _run([str(work / "bin" / "app.exe")], 40, work)
        if not shot.is_file():
            raise ValueError(f"the {engine} export did not render: {(res.stderr or res.stdout)[-400:]}")
        with PILImage.open(shot) as im:
            left = max(0, (im.width - w) // 2) if engine == "web" else 0
            real = im.convert("RGB").crop((left, 0, left + w, h) if left else (0, 0, im.width, im.height))
            real = real.resize(ours.size, PILImage.LANCZOS)
        report, sheet = _difference(ours, real, unit)
    info = {"canvas": c["id"], "engine": engine, "built": True,
            **{k: report[k] for k in ("difference", "largest_differences")}}
    if messages:
        info["messages"] = messages
    return [Image(data=_png_bytes(sheet), format="png"), json.dumps(info, ensure_ascii=False)]


# ------------------------------------------------------------------ notes

@tool
def add_note(canvas: str, text: str, x: float | None = None, y: float | None = None, id: str | None = None):
    """Leave a comment on a canvas, at a point or on an element. People do this by clicking in the Studio."""
    st = store()
    c = st.get(canvas)
    if not str(text).strip():
        raise ValueError("text must not be empty")
    if id:
        id = st.find(c, id)["id"]
    elif x is not None and y is not None:
        r = st.renderer(c)
        for el in reversed(r.canvas["elements"]):
            if el.get("visible") is False:
                continue
            x0, y0, x1, y1 = r.element_box(el)
            if x0 <= x <= x1 and y0 <= y <= y1:
                id = el["id"]
                break
    notes = c.setdefault("notes", [])
    n = max([int(k["id"][1:]) for k in notes] or [0]) + 1
    note = {"id": f"n{n}", "text": str(text).strip()[:2000], "element": id, "x": x, "y": y, "done": False,
            "created": time.strftime("%Y-%m-%d %H:%M")}
    notes.append({k: v for k, v in note.items() if v is not None})
    st.save_canvas(c)
    return {"canvas": c["id"], "note": notes[-1]}


@tool
def get_notes(canvas: str | None = None, include_done: bool = False):
    """Open comments people left in the Studio, with the element each one points at. Check it when the user says
    they left notes, and before calling a screen finished. They are the user's wishes for this design only."""
    st = store()
    out = []
    for c in ([st.get(canvas)] if canvas else st.canvases.values()):
        out += [{"canvas": c["id"], **n} for n in c.get("notes") or [] if include_done or not n.get("done")]
    return {"notes": out}


@tool
def resolve_note(canvas: str, id: str, reply: str | None = None, delete: bool = False):
    """Mark a note as done after acting on it, optionally with a short reply shown in the Studio."""
    st = store()
    c = st.get(canvas)
    note = next((n for n in c.get("notes") or [] if n["id"] == id), None)
    if note is None:
        raise ValueError(f"no note '{id}' on '{c['id']}'")
    if delete:
        c["notes"].remove(note)
    else:
        note["done"] = True
        if reply:
            note["reply"] = str(reply)[:2000]
    st.save_canvas(c)
    return {"canvas": c["id"], "open": sum(not n.get("done") for n in c.get("notes") or [])}


# ------------------------------------------------------------------ transforms and library

@tool
def transform_elements(canvas: str, ids: list[str] | None = None, group: str | None = None, scale: float = 1.0,
                       rotate: float = 0.0, pivot: list[float] | None = None):
    """Scale and / or turn several elements as one piece around a shared pivot (default: their centre).

    group also takes nested groups: "panel" includes "panel/header" and "panel/header/icon".
    """
    st = store()
    c = st.get(canvas)
    els = st.select(c, _maybe_json(ids), group)
    if not 0.01 <= float(scale) <= 100:
        raise ValueError("scale must be between 0.01 and 100")
    r = st.renderer(c)
    boxes = {e["id"]: r.element_box(e) for e in els}
    if pivot is None:
        xs = [v for b in boxes.values() for v in (b[0], b[2])]
        ys = [v for b in boxes.values() for v in (b[1], b[3])]
        pivot = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2]
    px, py = (float(v) for v in _maybe_json(pivot))
    a = math.radians(float(rotate))
    with _atomic_canvas_op(st, c):
        for el in els:
            b = boxes[el["id"]]
            own = el.get("origin") or [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]
            dx, dy = (float(own[0]) - px) * float(scale), (float(own[1]) - py) * float(scale)
            nx, ny = px + dx * math.cos(a) - dy * math.sin(a), py + dx * math.sin(a) + dy * math.cos(a)
            shift_element(el, nx - float(own[0]), ny - float(own[1]))
            el["origin"] = [round(nx, 3), round(ny, 3)]
            if rotate:
                el["rotation"] = round(float(el.get("rotation") or 0) + float(rotate), 4)
            if scale != 1:
                el["scale_x"] = round(float(el.get("scale_x", el.get("scale", 1)) or 1) * float(scale), 5)
                el["scale_y"] = round(float(el.get("scale_y", el.get("scale", 1)) or 1) * float(scale), 5)
    return {"canvas": c["id"], "transformed": [e["id"] for e in els], "pivot": [_round(px), _round(py)]}


@tool
def copy_library(source: str, names: list[str] | None = None, theme: bool = False, replace: bool = False):
    """Bring components, frames, styles and icons of another project into this one (nothing is shared automatically).

    source: a workspace folder, a library.json file, or the name of a workspace under ~/UIForge/workspaces.
    names: only these definitions (default all). theme=true also copies theme entries this project lacks.
    replace: overwrite definitions of the same name instead of keeping this project's own.
    """
    st = store()
    path = Path(source).expanduser()
    if path.name == "library.json":
        path = path.parent
    if not path.is_dir():
        path = shared_workspace() if source == "shared" else named_workspace(source)
    if not (path / "library.json").is_file() and not (theme and (path / "theme.json").is_file()):
        known = sorted(p.parent.name for p in (shared_workspace() / "workspaces").glob("*/library.json"))
        raise ValueError(f"no library in {path}. Projects with one: {', '.join(known) or '(none)'}")
    src = Store.__new__(Store)
    src.library = json.loads((path / "library.json").read_text(encoding="utf-8")) if (path / "library.json").is_file() else {}
    wanted = {slugify(n) for n in _maybe_json(names) or []}
    copied, kept = [], []
    for section, entries in src.library.items():
        mine = st.library.setdefault(section, {})
        for name, value in entries.items():
            if wanted and slugify(name) not in wanted:
                continue
            if name in mine and mine[name] != value and not replace:
                kept.append(name)
            else:
                mine[name] = value
                copied.append(name)
    st.save_library()
    if theme and (path / "theme.json").is_file():
        other = json.loads((path / "theme.json").read_text(encoding="utf-8"))
        for section in ("colors", "styles", "numbers", "materials"):
            st.theme[section] = {**(other.get(section) or {}), **(st.theme.get(section) or {})}
        st.save_theme()
    out: dict[str, Any] = {"copied": copied}
    if kept:
        out["kept_own_version"] = kept
    return out


# ------------------------------------------------------------------ HTML import

_COLLECT = r"""<style>html{scrollbar-width:none!important}</style><script>addEventListener('load',()=>setTimeout(()=>{const out=[];const vis=(e,s)=>s.visibility!=='hidden'&&s.display!=='none'&&+s.opacity>0;
const walk=e=>{const s=getComputedStyle(e);if(!vis(e,s))return;const r=e.getBoundingClientRect(),tag=e.tagName.toLowerCase();
if(r.width>0&&r.height>0){const b={t:'box',tag,x:r.left+scrollX,y:r.top+scrollY,w:r.width,h:r.height,bg:s.backgroundColor,img:s.backgroundImage,rad:parseFloat(s.borderTopLeftRadius)||0,
bw:parseFloat(s.borderTopWidth)||0,bb:parseFloat(s.borderBottomWidth)||0,bc:s.borderTopWidth!=='0px'?s.borderTopColor:s.borderBottomColor,sh:s.boxShadow,op:+s.opacity};
if(tag==='img')b.src=e.currentSrc||e.src;if(tag==='svg'){b.svg=e.outerHTML;b.color=s.color}
if(['input','textarea','select'].includes(tag)){b.kind=tag;b.type=e.type;b.value=e.value;b.ph=e.placeholder||'';b.checked=e.checked;b.opts=tag==='select'?[...e.options].map(o=>o.text):null;b.color=s.color;b.size=parseFloat(s.fontSize);b.min=e.min;b.max=e.max}out.push(b)}
if(tag==='svg'||tag==='select')return;for(const n of e.childNodes){if(n.nodeType===1)walk(n);else if(n.nodeType===3&&n.textContent.trim()){const g=document.createRange();g.selectNodeContents(n);
const lines=[];let cur=null;const str=n.textContent;for(let i=0;i<str.length;i++){g.setStart(n,i);g.setEnd(n,i+1);const q=g.getClientRects()[0];if(!q)continue;if(!cur||Math.abs(q.top-cur.y)>q.height*0.5){cur={x:q.left,y:q.top,r:q.right,h:q.height,s:''};lines.push(cur)}cur.s+=str[i];cur.r=Math.max(cur.r,q.right)}
for(const l of lines){const v=l.s.replace(/\s+/g,' ').trim();if(v)out.push({t:'text',s:v,x:l.x+scrollX,y:l.y+scrollY,w:l.r-l.x,h:l.h,color:s.color,size:parseFloat(s.fontSize),weight:+s.fontWeight||400,font:s.fontFamily.split(',')[0].replace(/["']/g,''),
it:s.fontStyle==='italic',up:s.textTransform==='uppercase',ls:parseFloat(s.letterSpacing)||0})}}}};
walk(document.body);const d=document.createElement('pre');d.id='uiforge-collect';d.textContent=JSON.stringify({bg:[getComputedStyle(document.body).backgroundColor,getComputedStyle(document.documentElement).backgroundColor],h:document.documentElement.scrollHeight,items:out});document.body.innerHTML='';document.body.appendChild(d)},300))</script>"""


def _css_color(text: str) -> str | None:
    m = re.match(r"rgba?\(([^)]+)\)", text or "")
    if not m:
        return None
    v = [float(p) for p in re.split(r"[ ,/]+", m[1].strip())]
    alpha = v[3] if len(v) > 3 else 1.0
    return None if alpha <= 0.003 else "#%02x%02x%02x" % tuple(round(p) for p in v[:3]) + ("" if alpha >= 0.999 else f"@{alpha:.3g}")


def _css_fill(box: dict) -> Any:
    m = re.match(r"linear-gradient\((?:(-?[\d.]+)deg,\s*)?(.+)\)$", box.get("img") or "")
    if m:
        stops = [[c, p] for c, p in re.findall(r"(rgba?\([^)]+\))\s*([\d.]+%)?", m[2])]
        n = len(stops)
        if n >= 2:
            return {"type": "linear", "angle": float(m[1] or 180) - 90,
                    "stops": [[float(p[:-1]) / 100 if p else i / (n - 1), _css_color(c) or "#000000@0"] for i, (c, p) in enumerate(stops)]}
    return _css_color(box.get("bg") or "")


@tool
def import_html(source: str, canvas: str, width: int = 1280, height: int = 800):
    """Turn a web page into an editable canvas: boxes, gradients, borders, shadows, texts, images, SVG icons and form
    controls at the positions a real browser computed. source: path of a local .html file (its relative CSS and
    images are used) or HTML markup. Runs in the installed Edge / Chrome without network access.
    """
    st = store()
    text = str(source).strip()
    if text.startswith("<"):
        base, markup = None, text
    else:
        path = Path(text).expanduser()
        if not path.is_file():
            raise ValueError(f"HTML file not found: {path.resolve()} (web addresses are not fetched - save the page first)")
        base, markup = path.resolve().parent, path.read_text(encoding="utf-8", errors="replace")
    with tempfile.TemporaryDirectory(prefix="uiforge-html-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        head = f'<base href="{html.escape(base.as_uri())}/">' if base else ""
        page = work / "page.html"
        start = "" if markup[:15].lower().startswith("<!doctype") else "<!doctype html>"
        body = re.sub(r"(<head[^>]*>)", lambda m: m[1] + head, markup, count=1) if re.search(r"<head[^>]*>", markup) else head + markup
        page.write_text(start + body + _COLLECT, encoding="utf-8")
        dump = _headless(page, work, int(width), int(height), "--dump-dom").stdout
    m = re.search(r'<pre id="uiforge-collect">(.*?)</pre>', dump, re.S)
    if not m:
        raise ValueError("the browser could not lay out this page")
    data = json.loads(html.unescape(m[1]))
    items = data["items"][:3000]
    total = min(16384, max(int(height), int(math.ceil(data["h"]))))
    c = st.create_canvas(canvas, int(width), total, next(filter(None, map(_css_color, data["bg"])), "#ffffff"))
    notes: set[str] = set()
    fonts = {str(f["family"]).lower() for f in st.fonts.families(True)}
    try:
        with _atomic_canvas_op(st, c):
            for b in items:
                x, y, w, h = (round(float(b[k]), 2) for k in ("x", "y", "w", "h"))
                if x >= width or y >= total or x + w <= 0 or y + h <= 0:
                    continue
                if b["t"] == "text":
                    props = {"text": b["s"], "x": x, "y": round(y + h / 2, 2), "anchor": "middle-left", "size": b["size"],
                             "weight": b["weight"], "style": {"fill": _css_color(b["color"]) or "#000000"}, "fit_width": max(8, w + 1)}
                    if b["font"].lower() in fonts:
                        props["font"] = b["font"]
                    else:
                        notes.add(f"font '{b['font']}' is not installed; Inter is used")
                    props.update({k: v for k, v in (("italic", b["it"]), ("case", "upper" if b["up"] else None),
                                                    ("letter_spacing", b["ls"])) if v})
                    st.add_element(c, "text", props, checkpoint=False, _save=False)
                    continue
                style: dict[str, Any] = {"fill": _css_fill(b) or "none"}
                edge = _css_color(b.get("bc") or "")
                if edge and (b["bw"] or b["bb"]):
                    style["stroke"] = {"color": edge, "width": b["bw"] or b["bb"], "align": "inside",
                                       **({} if b["bw"] else {"sides": ["bottom"]})}
                sh = re.match(r"(rgba?\([^)]+\)) (-?[\d.]+)px (-?[\d.]+)px ([\d.]+)px", b.get("sh") or "")
                if sh and _css_color(sh[1]):
                    style["shadow"] = {"color": _css_color(sh[1]), "dx": float(sh[2]), "dy": float(sh[3]), "blur": float(sh[4])}
                if b["op"] < 1:
                    style["opacity"] = b["op"]
                rad = min(b["rad"], w / 2, h / 2)
                box = {"x": x, "y": y, "width": w, "height": h}
                if b.get("kind"):
                    ink = {"text_color": _css_color(b["color"]) or "#000000", "size": b["size"]}
                    if b["type"] in ("checkbox", "radio"):
                        st.add_element(c, "toggle", {**box, "variant": "checkbox", "checked": bool(b["checked"])}, checkpoint=False, _save=False)
                    elif b["type"] == "range":
                        lo, hi = float(b["min"] or 0), float(b["max"] or 100)
                        st.add_element(c, "slider", {**box, "min": lo, "max": hi, "value": float(b["value"] or lo)}, checkpoint=False, _save=False)
                    elif b["kind"] == "select":
                        st.add_element(c, "dropdown", {**box, "radius": rad, "options": b["opts"] or ["-"], "style": style, **ink}, checkpoint=False, _save=False)
                    else:
                        kind = b["type"] if b["type"] in ("password", "number", "email", "search") else "text"
                        st.add_element(c, "input", {**box, "radius": rad, "value": b["value"], "placeholder": b["ph"], "input_type": kind,
                                                    "style": style, **ink}, checkpoint=False, _save=False)
                    continue
                if b.get("svg"):
                    from . import svgimport
                    try:
                        shapes, _, _ = svgimport.convert(b["svg"], x, y, w, h, _css_color(b["color"]) or "#000000", 1.0)
                        for shape in shapes:
                            st.add_element(c, "path", shape, checkpoint=False, _save=False)
                    except ValueError as exc:
                        notes.add(f"an SVG was skipped: {exc}")
                    continue
                if b.get("src"):
                    src = re.sub(r"^file:/+", "" if re.match(r"^file:/+[A-Za-z]:", b["src"]) else "/", b["src"])
                    from urllib.parse import unquote
                    file = Path(unquote(src))
                    if b["src"].startswith("file:") and file.is_file() and file.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                        st.add_element(c, "image", {**box, "path": str(file), "fit": "cover", "radius": rad}, checkpoint=False, _save=False)
                    else:
                        notes.add(f"image not embedded: {b['src'][:80]}")
                    continue
                if style["fill"] != "none" or "stroke" in style or "shadow" in style:
                    if x <= 0 and y <= 0 and w >= width and h >= total and isinstance(style["fill"], str):
                        c["background"] = style["fill"]
                        continue
                    st.add_element(c, "rect", {**box, "radius": rad, "style": style}, checkpoint=False, _save=False)
    except Exception:
        st.delete_canvas(c)
        raise
    out = {"canvas": c["id"], "width": c["width"], "height": c["height"], "elements": len(c["elements"])}
    if notes:
        out["notes"] = sorted(notes)[:12]
    return out
