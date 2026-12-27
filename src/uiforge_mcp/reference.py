"""Full reference for the model, served by the guide tool (clients cut long server instructions)."""

TOPICS = {
    "index": """\
Topics: animation, design, export, fills, geometry, layers, program, reuse, review, shader, style, text. Call guide(topic) for one, guide("all") for everything. Tool docstrings hold the per-tool details.
""",
    "fills": """\
Fill: a color, or a gradient/pattern object:
  {"type":"linear","angle":90,"stops":[[0,"#3b82f6"],[1,"#1d4ed8"]]}   (angle 0 = left->right, 90 = top->bottom)
  {"type":"radial","cx":0.5,"cy":0.5,"r":0.5,"stops":[...]}            (cx/cy/r relative to the element box)
  {"type":"conic","from":135,"to":405,"stops":[...]}                   (sweep around the box centre; angles as in add_arc)
  {"type":"mesh","points":[[0,0,"#7c3aed"],[1,0.2,"$accent"],[0.5,1,"#0b1020",2]],"smooth":2}   (freeform gradient: x, y, colour, weight)
  {"type":"stripes"|"dots"|"grid","color":"#fff@0.08","color2":"transparent","size":8,"angle":45}
  {"type":"carbon","color":"#2a2d33","color2":"#0d0e10","size":4}      (carbon-fibre weave)
  {"type":"brushed","color":"#9aa3ad","color2":"#5c646e","angle":0,"amount":0.5}   (brushed metal)
  {"type":"hex","color":"#fff@0.1","size":16,"line_width":1}           (honeycomb lines)
  {"type":"clouds","color":"#fff@0.3","color2":"transparent","size":48,"octaves":4,"seed":1,"contrast":1.5}
  {"type":"image","path":"C:/textures/metal.png","fit":"cover"|"stretch"|"tile","scale":1}   (your own texture)
  Gradients take "space":"oklab" for vivid, even blends between distant hues (default "srgb").
  A list of fills stacks them bottom to top (Figma fill stack): [gradient, {"type":"stripes",...}, "#fff@0.1"].
  Image fill also takes "zoom" (>= 1) and "focus" [fx, fy] to frame a photo inside any shape.
Ready materials (39 built-in, Cook-Torrance GGX PBR with perspective HDR studio IBL & ACES filmic tone mapping):
  style {"material": "gold"} or {"material": {"name": "wood", "color": "$primary", "scale": 1, "seed": 2,
  "t": 0, "shine": 0.5}} adds a procedural albedo+bump shader plus physical surface lighting; explicit style keys override it.
  Metals: gold, silver, chrome, bronze, copper, steel, iron, radial_metal, hammered_gold, rust.
  Stone & Gems: stone, runic_stone, marble, obsidian, jade, gem, ruby, emerald, lava, ice.
  Organic & Craft: wood, leather, paper, aged_parchment, fabric, carbon_twill, wax_seal, enamel.
  Modern & Sci-Fi: glass, liquid_glass, hologram, energy_shield, foil_holographic, neon, plastic,
  candy_gloss, clay_3d, rubber, jelly.
  Animate lava / jelly / hologram / runic_stone / energy_shield / foil_holographic with "style.material.t",
  or sweep a highlight across any lit material with "style.material.shine" (0..1).
  From scratch: write a shader fill (guide("shader")), pair with style.pbr or style.light, or save custom materials with
  set_theme(materials={"dark_oak": {"material": "wood", "color": "#4a2c18", "scale": 2}, ...}).
Images: add_image takes crop, cutout (removes a flat background), zoom / focus (pan and zoom), animated
  GIF / APNG / WebP or sheet {"cols", "rows", "count"} with frame (keyframe "frame" to play it). Images move
  with sub-pixel precision, so slow pans and slides stay smooth.
""",
    "program": """\
The drawing language of batch - nothing here is a fixed preset, build what the design needs:
  {"op":"let","g":16,"w":"(canvas.width - g*4) / 3"}            variables; a later op uses them by name
  {"op":"repeat","count":3,"as":"i","do":[{"op":"add_rect","id":"card_{i}","x":"g + i*(w+g)","y":80,"width":"w","height":120}]}
  {"op":"repeat","over":[{"name":"Ada","hp":70}],"as":"row","do":[{"op":"add_text","text":"{row.name}","x":20,"y":"i*30"}]}
    over also takes the name of a list in let or in set_binding data; i and n (the count, unless you defined n yourself) are there too.
  "when":"i % 2 == 0" on any op. Limit: 5000 operations.
Numbers accept expressions: "panel.right + 12", "prev.bottom + 8", "canvas.cx - 60", "50% - g", "$space-md * 2".
  <name>.left right top bottom cx cy width height - of an element id, a composite / group id, a frame (frame.inner.left)
  or prev (what the last op drew). Use ids with _ instead of -. % refers to "in", else the canvas
  (across its width; down its height for y, height, cy, ry and the y of points); "50%" alone works for every number.
  Any other value takes "=": "blur":"=g/2", "fill":"=where(i == sel, '$primary', '$surface')".
  "{expr}" fills ids and texts from variables; {hp}-style live data placeholders stay as they are.
  Functions: min max abs round floor ceil sqrt clamp lerp where int str pct format_num concat upper lower,
  and sin cos in DEGREES (0 = right, clockwise): ring of 8 -> "cx":"400 + cos(i*45 - 90)*160", "cy":"300 + sin(i*45 - 90)*160".
Several canvases: any op may carry "canvas"; create_canvas, set_theme, define, scatter, path_ops, update_canvas work too.
Your own parts: define("component", "quest_card", {"params":{"title":"Quest","tone":"$primary"}, "build":[ops]}) then
  {"op":"quest_card","id":"q1","x":20,"y":20,"width":320,"height":96,"title":"Lost sword"}. The build is laid out inside that
  box, so it re-flows at any size; its ids are private (q1_title outside). define kinds: component, frame, style, icon.
Open a built-in part: batch(ops, explain=true) returns the plain operations behind it - change them and define() the result.
add_element {"type": ..} stores any raw element. get_library lists your parts; copy_library brings them from another project.
Other kinds: define("frame", name, {"build":[ops], "inner":[left,top,right,bottom]}) -> add_frame(preset=name);
  define("style", name, {"base":"minimal", "colors":{..}, "numbers":{"radius-md":14}, "styles":{"button":{..},"panel":{..}}, "corner":"round"})
  -> set_theme(style_preset=name); define("icon", name, {"d":"M4 12h16","mode":"stroke"}) or {"svg": markup or file} on 24 x 24.
  define(kind, name) without a spec removes it.
Mistakes: unknown names come back under "warnings" / "ignored_arguments" with the likely spelling; keep own data in "meta".
""",
    "shader": """\
Shader fill (a fill object):
  {"type":"shader","code":"...","params":{...}} - your own per-pixel formula when no preset fits (plasma,
    energy, hologram scanlines, marble, wood, rust, ripples, scales, cracks, warped patterns...). Write plain
    statements that end by assigning r, g, b (0..1), optionally a (alpha) and height (0..1 surface bump fed
    into style.light for physically lit grain / cracks / pores). Inputs: x, y (units from box top-left),
    u, v (0..1 across box), w, h (box size), px (pixels per unit), pi, d (signed distance inward from the
    shape edge in units), edge (0 at border -> 1 inside). Functions: sin cos tan asin acos atan atan2 sqrt
    abs exp log pow floor ceil round fract mod min max sign clamp mix step smoothstep length hypot where,
    noise(x,y[,seed]), fbm(x,y,octaves[,seed]), ridged(x,y,octaves[,seed]), turbulence(x,y,octaves[,seed]),
    voronoi(x,y[,seed]), rand(x,y[,seed]). No if/loops: use where(). Compiled to fused CUDA on GPU.
    params: numbers become names; colour strings ("$primary", "#ff8800") become name_r name_g name_b name_a.
    Animate any param with set_keyframes, property "style.fill.params.<name>" (e.g. a time param t).
    Example (energy core): {"type":"shader","params":{"c":"#38bdf8","t":0},"code":
      "d = length(u-0.5, v-0.5)*2; n = fbm(x/30+t, y/30, 4); k = clamp(1-d+n*0.4); r = c_r*k+k*k*0.6; g = c_g*k+k*k*0.6; b = c_b*k; a = smoothstep(1, 0.7, d)"}
  Loops on one line: "for i in range(5): a = a + noise(x/9 + i, y/9)". A picture as input: {"type":"shader","image":"C:/tex.png",
    "code":"r = tex_r(u, v + 0.02*sin(x/20)); g = tex_g(u, v); b = tex_b(u, v)"}.
  style {"fill":"none","backdrop_shader":{"code":...}} reads what is drawn beneath the element through tex_*(u, v):
    water, heat haze, magnifier, CRT, pixelation.
""",
    "style": """\
Style object (every key optional; `style` may also be a theme style name, or {"use":"name", ...overrides}):
  fill, opacity, noise: 0-1, blur: px (softens the whole element: light blooms, haze),
  stroke {color, width, align: inside|center|outside, offset, join: miter|round|bevel, miter_limit, dash: [on, off],
    dash_offset} - or a list of strokes for double outlines. Polygons/paths default to sharp miter corners,
  blend: normal|add|screen|multiply|overlay|soft-light|hard-light|color-dodge|color-burn|darken|lighten|difference|
    erase (cuts a hole through what is already on the same layer: windows, notches, cut-out lettering),
  shadow {color, blur, dx, dy, spread, knockout}, glow {color, blur, strength, spread},
  inner_shadow {color, blur, dx, dy}, inner_glow {color, blur}, bevel {size, highlight, shadow},
  pbr {metallic, roughness, clearcoat, clearcoat_roughness, ior, anisotropy, brush_angle ("radial" or deg),
    sss, emissive, wear, profile: round|chamfer|machined|dome|facet|engraved|flat, bevel_size, bevel_depth,
    crown, bump_strength, ao, env, env_rotation, studio: bright|warm|dark|sunset|cyberpunk, env_map (path to
    equirectangular .hdr/.png/.jpg panorama), exposure, angle, altitude, shine} - full linear-HDR
    Cook-Torrance GGX PBR + perspective HDRI + ACES filmic tone mapping (also works on merged layers),
  light {angle, altitude, size, depth, profile: round|chisel|machined|pillow|engraved, highlight, shadow,
    gloss, env, env_rotation, anisotropy, brush_angle, fresnel, bump_strength, shine, soften} - stylized 2.5D
    surface bevel lighting (angle = where the light comes from; 225 = top-left; shine = 0..1 sheen sweep),
  mask: a fill spec whose alpha fades the element out (e.g. a linear gradient from opaque to "#000@0");
    mask_mode "luminance" uses its brightness instead. An element's clip_mode "luminance" masks it by the
    brightness of the clip target instead of its shape.
  adjust {brightness, contrast, saturation, exposure, temperature, shadows, highlights: -1..1, hue: degrees,
    tint: color, invert}.
  blur and backdrop_blur take a number or a progressive blur {radius, angle, start, end} (sharp -> soft).
  backdrop_blur blurs what is beneath (frosted glass); glass {refraction, depth, dispersion, frost, light,
    intensity} bends, splits and rim-lights what is beneath (glass buttons, liquid-glass panels).
  noise: 0..1, or {mode: mono | duo | multi, amount, size, colors: [c1, c2], density} (film grain, speckle).
    A plain number gets finer on dark surfaces by itself; the object form applies its amount exactly.
  texture: number or {amount, size, seed} roughens the edges (worn, stamped, torn, hand-cut looks).
  A fill list entry may carry its own blend: [gradient, {"type": "radial", ..., "blend": "overlay"}].
  shadow / glow / inner_shadow / inner_glow also accept a list for stacked effects.
""",
    "design": """\
Shapes like a design tool: boolean_elements merges / subtracts / intersects / excludes filled shapes into one
exact vector outline (strokes and shadows follow the cut; prefer it to blend "erase" for holes); add_rect
smoothing 0..1 gives Figma-style smoothed "squircle" corners; arrange_elements(wrap=true) flows items onto new
lines; set_theme(modes={...}, mode=...) switches every $token between light / dark / team / seasonal sets.
export_svg writes an editable vector SVG for Figma, Penpot, Illustrator and the web.
style.feather: px softens only the edge (soft light spots, fog, beams).
style.backdrop_blur: px blurs whatever is already drawn beneath the shape (frosted glass panels; give
  its shadow "knockout": true so the shadow does not show through the glass);
stroke.sides ["top", "bottom"...] strokes only some edges of a rect (tab underlines, dividers);
add_text max_lines + max_width truncates with "...", decoration "underline" | "strikethrough";
canvas_version saves / restores named versions of a canvas (plus action="diff" and "visual_diff" Before|After|Diff heatmap).
make_palette(base) builds a 50-950 colour scale (even perceived lightness, same hue, WCAG text contrast per
step, matching accent hues) and can add it to the theme or a mode. restyle swaps a colour or font across
every canvas and theme style at once (Figma "selection colours"), or sets props on matching elements.
path_ops: flatten (any shape -> plain path), offset (grow / shrink a shape: inner panels, even rims),
outline_stroke (a stroke or line -> filled shape that can take gradients, effects and booleans), simplify;
on text, flatten turns the glyphs into an editable path. find_elements selects matching objects (same look,
colour, font, text). restyle replace_text finds and replaces copy. canvas_version diff / visual_diff compares versions.
Tokens: set_theme(numbers={"space-md": 16}) then "$space-md" in any number (radius, width, gap, size,
blur...; not x / y), per mode too; set_theme(tokens=<W3C DTCG json | DESIGN.md | .css>) imports Tokens Studio,
Penpot, DESIGN.md or CSS custom-property tokens; export_theme("dtcg"|"design.md"|"css") writes them.
Element "note" adds a designer note (shown in specs and as a web tooltip).
Zero-math layout: add_split (px/%/fr tracks -> named regions), add_grid (2D grid with col_span & label headroom),
add_stack (row/column flex with justify, height:"fill"/flex, spacer), and "in": "<frame>.inner_box" in batch.
Live auto layout: arrange_elements(..., container=id, live=true) keeps re-flowing on every change (a
button hugs its label, lists re-flow); children take layout_size {width / height: "fill" | number, min_*,
max_*}, span [cols, rows] in grids, absolute true. Components: add_instance variant {prop: value} (states
named "prop=value"), hide / show [ids], slots {placeholder: canvas}. vectorize_image turns a picture into
editable vector paths. Lines take start_cap / end_cap (arrow, triangle, circle, square, diamond, bar),
taper, width_profile and wiggle. Fills also take {"type": "diamond", ...}.
""",
    "layers": """\
Layers (create_layer): a canvas is a stack of layers, bottom to top; new elements go to the active layer.
A layer has its own opacity, blend mode and style - layer styles (shadow, glow, stroke, light, blur, adjust,
mask, perspective...) apply to everything on the layer as one merged shape. style.perspective
({"rotate_y": 24, "rotate_x": -8, "visor_curve": 0.18}) renders 3D diegetic panels and curved-visor HUDs.
clip=true confines a layer to the pixels of the layer below: that is how you paint shading and highlights
freely on top of a base shape (dark soft shapes on a multiply layer, light ones on a screen or overlay layer).
export_layers / export_psd give the stack back as separate images or an editable PSD.
""",
    "geometry": """\
Angles (add_arc, add_ticks, conic): degrees, 0 = 3 o'clock, clockwise. A classic gauge sweeps 135 -> 405.
Any element takes rotation (degrees clockwise) and origin [x, y] as the pivot (default: its centre) -
e.g. a needle pivoting on the gauge hub. Shapes and text take skew (degrees) for slanted, italic looks.
Any element also takes scale / scale_x / scale_y and flip_x / flip_y (mirror; lighting stays put) - set
them with update_element or as extra keys in batch add ops. Text takes arc {cx, cy, radius} to run along
a circle. Paths take fill_rule "nonzero" | "evenodd".
""",
    "text": """\
add_text: size (px, default 24), font (list_fonts; 10 bundled + system + the workspace fonts folder),
weight 100-900 or "bold"..., anchor ("top-left", "center", "middle-left", "bottom-right", "baseline-left"...;
"center" is optically centred on capital height), align for multi-line text.
max_width wraps lines; fit_width shrinks the size until the text fits; max_lines (with max_width) cuts the
text and ends it with "..."; decoration "underline" | "strikethrough"; letter_spacing (px); line_height;
uppercase true or "tr" (Turkish i -> I-dot rules); case upper | lower | title | tr-upper | small-caps;
italic; skew; stroke = outline behind the glyphs. list "bullet" | "number", paragraph_spacing, indent;
features ["tnum", "smcp", "ss01"...] (OpenType; warns when the font lacks one); axes {"wdth": 75, ...};
trim true (box hugs cap height to baseline). Colour emoji are drawn in colour.
arc {cx, cy, radius, angle, side: outer|inner} sets text on a circle; path {"d": svg path} or {"points"}
runs it along any path (Latin, Greek, Cyrillic).
lang ("ar", "he", "hi", "th", "ja", "zh-Hans", "zh-Hant", "ko", "tr"...): Arabic, Hebrew, Indic, Thai and
CJK are shaped with HarfBuzz and fall back to bundled Noto / system fonts. Always set lang for Han text.
{placeholders} in text are filled from canvas vars, template rows and string tables (set_strings; render
any export with language=...; "pseudo", "pseudo-long", "pseudo-rtl" stress-test layouts).
measure_text gives the real size before you place text; exports refuse text no font can draw.
Mixed styles: add_rich_text(spans=[{"text":"Damage "},{"text":"+42","weight":700,"color":"$success"},{"icon":"sword"}]) sets
  words and icons on one baseline and wraps at max_width. Equal texts: "fit_group":"rows" gives them one common size.
Data: add_chart(kind line | area | bar | donut | spark, data [12, 18] or [{"name":"2026","values":[..],"color":"$accent"}],
  labels one per value, title) and add_table(columns ["Name", {"title":"Score","key":"score","width":90,"align":"right"}],
  rows as lists or objects; a cell may be {"text":"%96","color":"$danger","weight":700}) compute axes, labels and alignment.
  Both, and add_rich_text, are drawn again (not stretched) by resize_canvas(reflow=true).
Fonts with small capitals (Cinzel): Turkish "i" keeps its dot when the canvas has Turkish letters, or with "lang":"tr".
""",
    "reuse": """\
Reuse and import: add_instance places another canvas as a live component (edit once, every copy follows);
duplicate_element with count / rotate / pivot makes linear and radial arrays; add_svg imports SVG markup
or a .svg file as editable paths (logos, icons from any set, art you write as SVG).
""",
    "review": """\
Checking: qa_screen(canvas, test_data={...}, simulate="deuteranopia", check_pseudo_long=True) runs a one-call
full visual + WCAG + colorblind + pseudo-long (+100%) QA composite sheet. review_canvas finds clipped shadows
at the canvas edge, low text & widget contrast (including 3D perspective layers), tiny text, missing glyphs,
blurry half-pixel rects, broken layers/animations, binding-vs-animation conflicts, safe-area violations, and
design lint (near-aligned edges, too many radii/strokes/sizes, hard-coded colours instead of tokens).
canvas_version(action="visual_diff") renders a Before | After | Diff Heatmap with pixel-delta metrics.
inspect_pixels reads exact colours. view_image shows a reference image from disk with its dominant palette.
fit_canvas trims or grows the canvas to the painted area.
review_canvas ignore=["alignment", "contrast:watermark"] silences deliberate choices; its "composition" part states facts
  (empty share, strongest parts, type sizes, gaps), not a grade.
compare_to(canvas, image) measures a canvas against a reference picture. verify_export(canvas, "web" | "wpf") really runs
  the export and compares it. get_notes returns what the user pinned in the Studio; resolve_note when done.
""",
    "animation": """\
Animation: create_animation, then set_keyframes per (target, property). Any numeric or color property can be
keyframed (x, width, rotation, radius, end_angle, style.glow.blur, style.fill, ...) plus the helpers dx, dy
(move), scale / scale_x / scale_y (around the pivot) and opacity. Check motion with preview_animation (a
filmstrip of frames) and export with export_animation (sprite sheet, frames, GIF/APNG/WebP, Lottie JSON,
dotLottie v2 .lottie with state machine, MP4/WebM, or keyframe JSON). Eases include spring ("spring-out").
Animation frames render in parallel.
property "motion" travels along a path: values 0..1, path {"d": "M 0 0 C ...", "rotate": true}.
export_animation motion_blur 4-8 averages sub-frames (camera shutter) for fast spins and swipes.
Lottie: plain shapes and text become vector shape layers; effects move as pictures; animated glow /
shape becomes one picture per frame (the result lists which).
Interactions & Data Binding:
  set_interaction(canvas, id, trigger, action, ..., sfx="ui_click") - triggers load, hover, leave, press,
  release, click, key:<Key>, end:<animation>; actions play / stop / set_state / clear_state / toggle_state /
  set_data (data={...}) / reset_data / navigate / overlay / back / url. Runs in export_web / export_react
  (with arrow-key & Gamepad API focus navigation) and generates controller code in export_screen / export_project
  (Unity, Godot, Roblox).
  set_binding(canvas, data={"hp": 75, "max_hp": 100}, target="hp_bar", property="width",
  expr="clamp(hp / max_hp, 0, 1) * 240") - reactive variables & expressions (min, max, abs, round, floor, ceil,
  sqrt, clamp, mix, lerp, where, int, float, str, pct, format_num, concat, upper, lower; $token & #hex@alpha
  auto-resolve) for bars, colours, visibility and {placeholders}; test live with preview(canvas, data={"hp": 15});
  exported to Web, React props & engines.
  live_preview("start") launches a local browser studio (127.0.0.1 SSE) that auto-reloads on every edit.
export_animation "mp4" / "webm" writes video (needs ffmpeg); repeat plays a loop several times.
Springs with your own feel: ease {"spring":{"stiffness":180,"damping":12,"mass":1}} (lower damping swings longer).
Shape morphing: keyframe "d" of a path between two SVG paths (menu -> cross, play -> pause).
Whole parts: set_interaction(id="play") with the id of add_button (a group) makes all of it clickable, label included.
Logic: set_interaction data {"hp":"=max(hp - 10, 0)"} calculates, when="gold >= 50" is a condition, triggers "timer:2" and
  "change:hp" react to time and data. All of it runs in web, React, Godot and Unity UI Toolkit; other engines keep a part of it.
  Exports name what stays static under "unsupported_bindings" and "unsupported_interactions".
""",
    "export": """\
Which export to use:
  export_project multi-screen project with deduplicated shared fonts/, tokens/ & screen router (engine:
                 godot | unity | unity-ugui | unreal | roblox | web | react | wpf | avalonia | winui | qt-qml | imgui;
                 supports single_file=True for web & scaffold=True for Tailwind v4 Vite React).
  export_asset   one engine-ready sprite (engine: unity | unreal | roblox | godot | generic) with 9-slice
                 borders (nine_slice: "auto") and a .uiforge.json; write_engine_helpers adds the importer.
  export_pbr_maps  real-time engine PBR texture map set (beauty, albedo, tangent normal OpenGL/DirectX,
                 roughness, metallic, ao, height, packed ORM, emissive) + Godot 4 CanvasTexture .tres.
  export_png     PNG / WebP / JPG / ICO at scales [1, 2], exact sizes, or preset "ios" | "android" | "web"
                 for whole density sets; trim, ids / group, state, language.
  export_svg     editable vector SVG for Figma, Penpot, Illustrator, web; image_scale & image_format="auto"|"webp"|"png".
  export_pdf     vector PDF, one page per canvas (print, client review, kit books); text as outlines.
  export_web     a working website: HTML / CSS pages with live text, links, overlays, hover CSS, CSS animations,
                 smart-animate page transitions; layout "fit" or "responsive" (pins), single_file=True (1 self-contained
                 HTML), shared_state=True (sessionStorage across screens), image_format="auto"|"webp"|"png".
  export_layers  one image per layer or group (+ layout JSON with positions and pivots); format png | webp |
                 jpg | svg (one layered SVG). For engine-animated parts (needles, fills, glows).
  export_react   React components (JSX or TypeScript TSX via typescript=true; css="css" | "tailwind";
                 scaffold=True for a runnable Tailwind v4 Vite project; image_format="auto"|"webp"|"png") with
                 data props, onNavigate, onSfx & gamepad navigation.
  export_psd     layered Photoshop file with PackBits RLE compression (opens in Photopea, Krita, GIMP).
  export_atlas   many canvases packed into one texture + metadata (format: json | texturepacker | godot | unity | css).
  export_animation  sprite sheet, frames, GIF / APNG / WebP, Lottie JSON, dotLottie v2 (.lottie with
                 manifest version "2", a/<id>.json animations & s/<id>.json interactive State Machine;
                 pass animation="all" to bundle all animations), MP4 / WebM video, or engine tween JSON.
  export_screen  a whole screen with native text and interactive widgets (Input, Scroll, Slider, Toggle, Dropdown):
                 Game engines: "godot" (.tscn + _controller.gd), "roblox" (LocalScript), "unity" (UXML + USS
                 + Controller.cs), "unity-ugui" (C# Canvas/InputField/ScrollRect builder), "unreal" (UE 5.5-5.8
                 UMG WidgetBlueprint Python builder script).
                 C# / .NET & C++ desktop: "wpf" (.xaml + .xaml.cs + ViewModel), "avalonia" (.axaml), "winui"
                 (WinUI 3 .xaml), "qt-qml" (C++ Qt 6 .qml), "imgui" (C++17 Dear ImGui _ui.hpp).
  add_frame      parametric AAA frame builder (9 presets: rpg_gold, royal_ornate, fantasy_parchment,
                 scifi_hud, cyber_tech, glass_card, medieval_iron, luxury_minimal, cartoon_thick) returning
                 editable vector ids + safe inner_box.
  add_icon       142 pure-MIT built-in vector icons (HUD, RPG, controls, status, social, UI); see uiforge://icons.
  add_input / add_scroll / add_slider / add_toggle / add_dropdown
                 first-class native interactive widgets rendered on canvas and exported natively to Web/React,
                 Godot, Unity, Unreal UMG, Roblox, WPF, Avalonia, WinUI, Qt QML & ImGui.
  import_screenshot  OpenCV screenshot analyzer reconstructing an editable canvas + theme palette tokens.
  set_theme(quality=..., style_preset=..., environment=...):
                 quality: "simple" | "standard" | "advanced" | "aaa" (modulates SS, PBR shading, noise & frame detail).
                 style_preset: "kids" | "cartoon" | "stylized" | "minimal" | "web_saas" | "scifi" |
                 "dark_fantasy" | "realistic" | "photorealistic" (seeds matching palette, styles, frame & studio).
                 environment: custom Radiance .hdr & OpenEXR .exr IBL maps for the workspace or canvas.
  make_variations  2-8 alternative directions of a canvas (palette, shape, type) + a comparison sheet.
  export_theme("design.md") / set_theme(tokens="DESIGN.md" | "tokens.css" | DTCG JSON): DESIGN.md, CSS & DTCG token sync.
  export_spec / export_theme / export_prototype / export_bitmap_font: developer spec, design tokens
                 (CSS, USS, C#, GDScript, Luau, JSON with modes), clickable HTML prototype, BMFont.
Relative paths go to the workspace exports folder; absolute paths are used as given.
""",
}

CHEATSHEET = """\
# uiforge-mcp Compact Cheatsheet (Read Once Instead of 30 Tool Schemas)

## 1. Core Workflow
1. `set_theme(style_preset=..., quality=..., colors={...}, styles={...}, numbers={...})`
   - `style_preset`: kids | cartoon | stylized | minimal | web_saas | scifi | dark_fantasy | realistic | photorealistic
   - `quality`: simple | standard | advanced | aaa
   - All composite widgets automatically inherit active theme fonts & colors and guarantee WCAG >= 4.5:1!
2. `create_canvas(name, width, height, background=..., preview_background=..., preset=...)`
   - HUD tip: omit `background` (transparent for engine export & `preview(background="game")`) and pass `preview_background` for mockup/web backdrop!
3. Build whole screens atomically with `batch(canvas, operations=[...])` (auto-compact summary for >15 ops returning top-level `frames`, `splits`, `warnings`).
4. Verify in ONE call with `qa_screen(canvas, test_data={...})` (WCAG + pseudo-long + colorblind + test_data composite sheet!) or `preview` + `review_canvas`.
5. Export with `export_project` (multi-screen Godot/Unity/Web/React + router), `export_web(single_file=True)`, `export_react(scaffold=True)`, `export_screen`, `export_pbr_maps`, `export_animation`.

## 1b. Drawing language (details: `guide("program")`)
- `let`, `repeat` (`count` / `over`), `when`, expressions in numbers (`"panel.right + g"`, `"prev.bottom + 8"`, `"50% - g"`), `"canvas"` per op.
- Own building blocks: `define("component"|"frame"|"style"|"icon", name, spec)`, then use the name like a built-in one; `batch(..., explain=True)` opens built-in parts.
- Buttons follow theme style `button`, slots / cards / secondary buttons follow `panel` (or your `slot`, `card`, `tab`): change those styles to restyle every part.
- `add_rich_text`, `add_chart`, `add_table`, `transform_elements`, `import_html`.

## 2. Primitives & High-Level Game UI Composites (standalone OR `{"op": "..."}` in `batch`)
- `add_rect`: `x, y, width, height, radius=0, corner="round"|"cut", smoothing=0..1, fill, stroke, style, clip, id, group, layer`
- `add_ellipse`: `cx, cy, rx, ry=rx, fill, stroke, style, id, group, layer`
- `add_line`: `points=[[x1,y1],[x2,y2],...], width=2, color, dash, start_cap, end_cap` *(uses `points`, NOT x1/y1)*
- `add_polygon`: `cx, cy, radius, sides` OR `points=[[x,y],...], fill, stroke, style, rotation, origin=[ox,oy]`
- `add_arc`: `cx, cy, radius, start_angle, end_angle, thickness=6, color, dash, cap="butt"|"round"` *(0°=3 o'clock, CW; gauges 135->405)*
- `add_ticks`: `cx, cy, radius, start_angle, end_angle, count, major_every=0, length=8, major_length, labels=[...]` *(360° closed ring: `count=48, major_every=6`)*
- `add_path`: `d="M ...", x=0, y=0, scale=1, fill, stroke, style`
- `boolean_elements`: standalone `op="union"|"subtract"|"intersect"|"exclude"`, optional `layer`; inside `batch` use `"operation"` (or `"op_type"`/`"boolean_op"`) since `"op"` is the batch op name!
- `add_text`: `text, x, y, size=24, font="Inter", weight=400..900, anchor` (`top-left|top|top-center|center|bottom|left|right|...`), `align, color, max_width, fit_width, max_lines, letter_spacing, case, features, lang, no_l10n=False` *(set `no_l10n=True` on keycaps/serial codes so `pseudo-long` won't stretch them)*
- `add_icon`: `name, x, y, size=28, color="#f8fafc", stroke_width=2, filled=None, style` *(stores true absolute x/y; see `uiforge://icons`)*
- `add_frame`: `x, y, width, height, preset="auto"|rpg_gold|royal_ornate|fantasy_parchment|scifi_hud|cyber_tech|glass_card|medieval_iron|luxury_minimal|cartoon_thick, title, accent, material, id_prefix` -> `inner_box`
- `add_button`: `x, y, width, height, label, icon, keycap, variant="primary"|"secondary"|"ghost"|"danger"|"gold", corner, link, sfx="ui_click", states="auto", id` *(auto WCAG >= 5.2:1 across gradient stops, `$token`-aware, `no_l10n` keycaps, adapts cleanly to narrow widths)*
- `add_progress_bar`: `x, y, width, height, value=75, max_value=100, label, show_value=True, color, low_color, low_threshold=0.3, bind_value, bind_max, corner, id` *(numeric `bind_max` like `"100"` acts as literal max without polluting `data`)*
- `add_gauge`: `cx, cy, radius=90, value=65, min_value=0, max_value=100, style="radial"|"semi"|"segmented", unit="", label, redline=0.8, ticks=8, bind_value, id` *(one-call AAA dial + ticks + conic arc + needle + spun metal hub + live bindings!)*
- `add_slot`: `x, y, width=180, height=74, icon, label, sublabel, keycap, badge, rarity="common"|"uncommon"|"rare"|"epic"|"legendary"|"exotic", selected=False, cooldown=0, bind_cooldown, layout="horizontal"|"square", click_toggle=True, id` *(renders both `keycap` & `badge`, `sublabel` in both layouts, cooldown behind text)*
- `add_tabs`: `x, y, items=[{"label","icon","link"}|str], width, height=42, active=0, gap=10, variant="cut"|"pill"|"underline", id`
- `add_stat_card`: `x, y, label, value, subvalue, icon, accent, badge, width, height, compact=False, id` *(`compact=True` builds an auto-width hug pill with optional inline `subvalue`; preserves `{placeholder}` case & renders `subvalue` cleanly!)*

## 3. Native Interactive Widgets (Web/React, Godot, Unity, Unreal UMG, Roblox, WPF/Avalonia/WinUI, Qt QML, ImGui)
- `add_input`: `x, y, width=240, height=42, placeholder, value, input_type, label, label_color, text_color, bind, max_length`
- `add_dropdown`: `x, y, width=220, height=40, options=[...], selected=0|"str", label, label_color, text_color, bind`
- `add_slider`: `x, y, width=220, height=28, min=0, max=100, value=50, step=1, label, label_color, show_value=True, fill_color, bind`
- `add_toggle`: `x, y, width=52, height=28, checked=False, variant="switch"|"checkbox", label, label_color, on_color, off_color, bind`
- `add_scroll`: `x, y, width=280, height=220, items=[{"title","subtitle","badge"}|str], direction, item_height=38, gap=8, badge_color`
- **Label geometry:** `input`, `dropdown`, `slider` draw `label` ~22px **ABOVE `y`**; `toggle` draws `label` to the **RIGHT** (`label_color` defaults to `text_color`).

## 4. Zero-Math Flex, Grid & Split Layout (`in`, `add_stack`, `add_grid`, `add_split`)
- Any `add_*` op in `batch` accepts `"in": "<frame>.inner_box"` (or a split region name!) with relative `x`/`y`, `"width": "fill"|"50%"`, `"x": "center"`.
- `add_split`: `x, y, width, height, direction="row"|"column", sizes=["27%", "1fr", "27%"], gap=20, names=["left","center","right"], children=[...]|{name:[...]}` *(divides screens with zero pixel math & registers named boxes!)*
- `add_grid`: `x, y, width, height, cols=2, gap=16, equal_rows=False, in_box, children=[{"op":"add_slot", "col_span":1, ...}]`
- `add_stack`: `x, y, direction="column"|"row", gap=12, width, height, align="start"|"center"|"end"|"stretch", justify="start"|"center"|"end"|"space-between"|"space-around", in_box, children=[...]`
  - Supports `"height": "fill"` / `"flex": 1` (e.g. `add_scroll` fills remaining frame height!) and `{"op": "spacer"}` to push trailing controls to the far edge!

## 5. Layers, 3D Perspective, Bindings, Interactions & Shared State
- `create_layer(..., style={"perspective": {"rotate_y": 20, "rotate_x": -6, "visor_curve": 0}})`: `visor_curve: 0` exports as live CSS 3D keeping all bindings/widgets live; `review_canvas` accurately projects 3D text WCAG contrast!
- `set_binding(canvas, data={...}, target, property, expr)`:
  - Expression helpers: `min`, `max`, `abs`, `round`, `floor`, `ceil`, `sqrt`, `clamp`, `mix`, `lerp`, `where`, `int`, `float`, `str`, `pct`, `format_num(n, dec=0)`, `concat(a, b, ...)`, `upper(s)`, `lower(s)`.
  - `$token` and `#rrggbb@alpha` literals in `expr` auto-resolve to valid CSS/rgba (Web/React) and 8-digit hex (Godot `Color.html`).
- `set_interaction(canvas, id, trigger, action, ...)`:
  - Actions: `play`, `stop`, `set_state`, `clear_state`, `toggle_state` (element-scoped on element triggers!), `set_data` (`data={...}`), `reset_data`, `navigate`, `overlay`, `back`, `url`.
  - `remove=True` cleanly deletes matching rules without requiring `target`/`state`.
- **Animations & Keyframes:** `create_animation(canvas, name, duration, loop=False, fps=30)` -> `set_keyframes(canvas, animation, target, property, keyframes=[[0, 0.55], [0.28, 1.0, "back-out"]], pivot=[cx, cy], stagger=0)` *(target is element `id` or `"group:<name>"`; properties: `dx`, `dy`, `scale`, `scale_x`, `scale_y`, `rotation`, `opacity`, `width`, `end_angle`, `style.glow.blur`, `style.fill`, `motion`; eases: `linear`, `quad-out`, `cubic-out`, `expo-out`, `back-out`, `spring-out`, `sine-in-out`)*.
- Read `uiforge://materials` before picking PBR backgrounds (`text_safe: true` vs glossy `obsidian`/`chrome`).

## 6. QA & Exports
- Phone version: `resize_canvas(canvas, 390, reflow=True)` on a duplicate; `export_web(layout="responsive")` ships both layouts.
- Which web layout: `"fit"` scales one game screen to the window (pages taller than 2.2 x their width scroll instead); `"responsive"` for sites and dashboards. `shared_state=False` starts from the default data on every reload.
- Elements a binding hides at export time are still exported and appear when the data changes.
- Hand-written code between `uiforge:keep` and `uiforge:end` survives the next `export_screen`.
- `qa_screen(canvas, test_data={...}, simulate="deuteranopia", check_pseudo_long=True)` -> 1-call full visual + WCAG + pseudo-long QA sheet!
- `export_project(canvases, engine="godot"|"unity"|"unity-ugui"|"unreal"|"roblox"|"web"|"react"|"wpf"|"avalonia"|"winui"|"qt-qml"|"imgui", out_dir, single_file=False, scaffold=False)` -> multi-screen project with deduplicated shared `fonts/`, `tokens/` & router (`UIManager.gd` with auto-attached `*_controller.gd` scripts / `UiScreenRouter.cs` / runnable Tailwind v4 Vite `App.tsx`)!
- `export_web(canvases, out_dir, layout="fit"|"responsive", single_file=False, shared_state=True, image_format="auto")` -> pure CSS gradients, live clipped bars & conic arcs, shared `sessionStorage` state, or compact single-file HTML (auto WebP compression for heavy PBR frames)!
- `export_react(canvases, out_dir, css="css"|"tailwind", typescript=True, scaffold=False, image_format="auto")` -> `.tsx` + `.d.ts` + runnable Tailwind v4 Vite starter (`@tailwindcss/vite` + `@import "tailwindcss";`)!
- `export_screen`, `export_pbr_maps`, `export_spec`, `export_svg(image_format="auto")`, `export_animation(format="dotlottie"|"lottie"|"gif"|"mp4"|"json")`.
"""
