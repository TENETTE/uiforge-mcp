"""Native C# / .NET (WPF, Avalonia, WinUI 3) and C++ (Qt 6 QML, Dear ImGui) desktop UI exporters.

Emits clean, idiomatic, dependency-free source files wired to canvas data bindings, click/navigation
interactions, native text labels, native Input fields (TextBox / PasswordBox / TextField / InputText)
and native Scroll containers (ScrollViewer / ScrollView / BeginChild), alongside high-DPI PNG slices
for PBR, shader or filigree graphic groups.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from . import bindgen
from .colors import parse_color
from .widgets import live_items, widget_colors_summary

DESKTOP_ENGINES = ("wpf", "avalonia", "winui", "qt-qml", "imgui")


def _pascal(name: str) -> str:
    out = re.sub(r"[^0-9a-zA-Z]+", " ", str(name)).title().replace(" ", "") or "Screen"
    return out if out[0].isalpha() else "Screen" + out


def _ident(name: str) -> str:
    s = re.sub(r"[^0-9a-zA-Z_]+", "_", str(name)).strip("_") or "item"
    return s if s[0].isalpha() or s[0] == "_" else "n_" + s


def _hex_argb(rgba: tuple[int, int, int, int]) -> str:
    r, g, b, a = rgba
    return f"#{a:02X}{r:02X}{g:02X}{b:02X}"


def _hex_rgb(rgba: tuple[int, int, int, int]) -> str:
    r, g, b, _ = rgba
    return f"#{r:02X}{g:02X}{b:02X}"


def _first_rgba(value: Any, colors: dict, fallback: tuple[int, int, int, int] = (255, 255, 255, 255)) -> tuple[int, int, int, int]:
    if not value:
        return fallback
    if isinstance(value, dict):
        stops = value.get("stops") or value.get("colors") or []
        if stops:
            s0 = stops[0]
            value = s0[1] if isinstance(s0, (list, tuple)) and len(s0) == 2 else s0
        else:
            return fallback
    if isinstance(value, str):
        try:
            return parse_color(value, colors)
        except ValueError:
            return fallback
    return fallback


_QML_RESERVED = {
    "root", "id", "parent", "anchors", "x", "y", "z", "width", "height", "opacity", "visible",
    "enabled", "focus", "state", "states", "transitions", "data", "children", "resources",
    "true", "false", "null", "undefined", "var", "let", "const", "function", "return", "if",
    "else", "for", "while", "do", "switch", "case", "break", "continue", "class", "import",
    "export", "default", "new", "this", "typeof", "void", "delete", "in", "instanceof", "try",
    "catch", "finally", "throw", "property", "signal", "readonly", "alias", "enum", "component",
}
_WEIGHT_MAP = {
    "thin": 100, "hairline": 100, "extralight": 200, "ultralight": 200, "light": 300,
    "normal": 400, "regular": 400, "medium": 500, "semibold": 600, "demibold": 600,
    "bold": 700, "extrabold": 800, "ultrabold": 800, "black": 900, "heavy": 900,
}


def _c_str(value: Any) -> str:
    """Escape a string safely for C#, C++, and QML double-quoted literals."""
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _xaml_attr(value: Any) -> str:
    """Escape a literal string for a XAML attribute (prefixing {} if starting with '{')."""
    s = str(value)
    if s.startswith("{"):
        s = "{}" + s
    return html.escape(s, quote=True)


def _xml_comment(value: Any) -> str:
    return str(value).replace("--", "- -")


def _weight_int(weight: Any) -> int:
    if isinstance(weight, (int, float)) and not isinstance(weight, bool):
        return int(round(float(weight)))
    s = str(weight or "400").strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if s in _WEIGHT_MAP:
        return _WEIGHT_MAP[s]
    try:
        return int(round(float(s)))
    except ValueError:
        return 400


def _selected_index(opts: list[str], sel: Any) -> int:
    if not opts:
        return 0
    if isinstance(sel, str) and sel in opts:
        return opts.index(sel)
    try:
        idx = int(sel if sel is not None else 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(len(opts) - 1, idx))


def _qml_ident(name: str, used: set[str] | None = None, prefix: str = "n_") -> str:
    s = re.sub(r"[^0-9a-zA-Z_]+", "_", str(name)).strip("_") or "item"
    if not s[0].isalpha():
        s = prefix + s
    else:
        s = s[0].lower() + s[1:]
    if s in _QML_RESERVED or not ("a" <= s[0] <= "z"):
        s = prefix + s
    if used is not None:
        base, n = s, 2
        while s in used:
            s = f"{base}_{n}"
            n += 1
        used.add(s)
    return s


def _xaml_weight(weight: Any) -> str:
    w = int(round(_weight_int(weight) / 100.0) * 100)
    return {
        100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Normal",
        500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black",
    }.get(w, "Normal")


def _xaml_align(align: str) -> str:
    return {"left": "Left", "center": "Center", "right": "Right"}.get(str(align).lower(), "Left")


def _collect_typed_bindings(c: dict, nodes: list[dict]) -> dict[str, tuple[str, Any]]:
    """Return {key: (type_tag, value)} where type_tag in {'bool', 'int', 'float', 'str'}."""
    typed: dict[str, tuple[str, Any]] = {}
    for k, v in (c.get("data") or {}).items():
        if isinstance(v, bool):
            typed[k] = ("bool", v)
        elif isinstance(v, int):
            typed[k] = ("float", float(v))
        elif isinstance(v, float):
            typed[k] = ("float", v)
        else:
            typed[k] = ("str", "" if v is None else str(v))
    for n in nodes:
        el = n.get("el") or {}
        bkey = el.get("bind") or _ident(n["id"])
        existing = typed.get(bkey)
        if n["kind"] == "input":
            val = existing[1] if existing is not None else el.get("value")
            typed[bkey] = ("str", "" if val is None else str(val))
        elif n["kind"] == "slider":
            raw = existing[1] if existing is not None else el.get("value", 50.0)
            try:
                fval = float(raw)
            except (TypeError, ValueError):
                fval = float(el.get("value", 50.0))
            typed[bkey] = ("float", fval)
        elif n["kind"] == "toggle":
            raw = existing[1] if existing is not None else el.get("checked", False)
            typed[bkey] = ("bool", bool(raw))
        elif n["kind"] == "dropdown":
            opts = [str(o) for o in (el.get("options") or [])]
            raw = existing[1] if existing is not None else el.get("selected", 0)
            idx = _selected_index(opts, raw)
            typed[bkey] = ("int", idx)
    return typed


def _collect_bindings(c: dict, nodes: list[dict]) -> dict[str, Any]:
    return {k: v for k, (_, v) in _collect_typed_bindings(c, nodes).items()}


def _click_commands(c: dict) -> list[tuple[dict, str]]:
    ix = [r for r in (c.get("interactions") or []) if r.get("trigger") == "click"]
    out: list[tuple[dict, str]] = []
    used: set[str] = set()
    covered_nav_ids: set[str] = set()
    el_group = {e["id"]: e.get("group") for e in (c.get("elements") or [])}
    for idx, rule in enumerate(ix):
        rid = str(rule.get("id", ""))
        if rule.get("action") in ("navigate", "overlay", "back", "url"):
            covered_nav_ids.add(rid)
            if rid.startswith("group:"):
                gname = rid[6:]
                for eid, eg in el_group.items():
                    if eg == gname:
                        covered_nav_ids.add(eid)
        cmd_name = _pascal(rid.replace("group:", "")) + "Command"
        if cmd_name in used:
            cmd_name = f"{cmd_name}{idx}"
        used.add(cmd_name)
        out.append((rule, cmd_name))
    for lid, raw_link in (c.get("links") or {}).items():
        if lid in covered_nav_ids or (el_group.get(lid) and f"group:{el_group[lid]}" in covered_nav_ids):
            continue
        if isinstance(raw_link, dict):
            ltgt = str(raw_link.get("target") or "back")
            lmode = str(raw_link.get("mode") or "navigate")
        else:
            ltgt = str(raw_link or "back")
            lmode = "back" if ltgt == "back" else "navigate"
        lrule = {"id": lid, "trigger": "click", "action": lmode, "target": ltgt, "sfx": "ui_click"}
        cmd_name = _pascal(str(lid)) + "Command"
        n_idx = 2
        while cmd_name in used:
            cmd_name = f"{_pascal(str(lid))}Command{n_idx}"
            n_idx += 1
        used.add(cmd_name)
        out.append((lrule, cmd_name))
    return out


def _resolve_desktop_click_targets(c: dict, nodes: list[dict], cmds: list[tuple[dict, str]]) -> dict[str, str]:
    """Map each desktop click command to the largest visual node (e.g. tab/button *_bg) in its target group."""
    el_group = {e["id"]: e.get("group") for e in (c.get("elements") or [])}
    node_by_id = {nd["id"]: nd for nd in nodes}
    out: dict[str, str] = {}
    for rule, cmd_name in cmds:
        rid = str(rule.get("id", ""))
        gname = rid[6:] if rid.startswith("group:") else el_group.get(rid)
        if not gname:
            if rid in node_by_id:
                out[rid] = cmd_name
            continue
        cands: list[tuple[int, float, int, str]] = []
        for nd in nodes:
            nid = nd["id"]
            belongs = (
                nid == rid
                or nid == gname
                or (nd.get("el") or {}).get("group") == gname
                or el_group.get(nid) == gname
                or any(el_group.get(mid) == gname for mid in (nd.get("members") or []))
            )
            if not belongs or nd["kind"] != "image":
                continue
            bx = nd["box"]
            area = max(0.0, (bx[2] - bx[0]) * (bx[3] - bx[1]))
            is_bg = 1 if nid.endswith(("_bg", "_track")) else 0
            cands.append((is_bg, area, 1 if nid == rid else 0, nid))
        if cands:
            cands.sort(reverse=True)
            out.setdefault(cands[0][3], cmd_name)
        elif rid in node_by_id:
            out.setdefault(rid, cmd_name)
    return out


def _label_ink(el: dict, colors: dict) -> str:
    return _hex_argb(_first_rgba(el.get("label_color") or el.get("text_color") or "#cbd5e1", colors))


def _xaml_font(family: Any, file: str | None, dialect: str) -> str:
    """Family reference that finds the exported font file next to the XAML, then the installed font."""
    name = html.escape(str(family or "Inter"), quote=True)
    if not file:
        return name
    path = html.escape(str(file), quote=True)
    return f"ms-appx:///{path}#{name}" if dialect == "winui" else f"./#{name}, {name}" if dialect == "wpf" else name


def _wpf_switch(el: dict, colors: dict) -> list[str]:
    """Control template that draws the designed switch instead of the system check box."""
    h, w = max(12.0, float(el.get("height", 28))), max(24.0, float(el.get("width", 52)))
    on = _hex_argb(_first_rgba(el.get("on_color") or "#22c55e", colors))
    off = _hex_argb(_first_rgba(el.get("off_color") or "#334155", colors))
    thumb = _hex_argb(_first_rgba(el.get("thumb_color") or "#ffffff", colors))
    return [
        '                <CheckBox.Template><ControlTemplate TargetType="CheckBox">',
        '                    <StackPanel Orientation="Horizontal" Background="Transparent">',
        f'                        <Grid Width="{w:g}" Height="{h:g}">',
        f'                            <Border x:Name="track" CornerRadius="{h / 2:g}" Background="{off}" />',
        f'                            <Ellipse x:Name="thumb" Fill="{thumb}" Width="{h - 6:g}" Height="{h - 6:g}" Margin="3" HorizontalAlignment="Left" />',
        '                        </Grid>',
        '                        <ContentPresenter VerticalAlignment="Center" Margin="10,0,0,0" />',
        '                    </StackPanel>',
        '                    <ControlTemplate.Triggers>',
        '                        <Trigger Property="IsChecked" Value="True">',
        f'                            <Setter TargetName="track" Property="Background" Value="{on}" />',
        '                            <Setter TargetName="thumb" Property="HorizontalAlignment" Value="Right" />',
        '                        </Trigger>',
        '                        <Trigger Property="IsKeyboardFocused" Value="True">',
        f'                            <Setter TargetName="track" Property="BorderBrush" Value="{thumb}" />',
        '                            <Setter TargetName="track" Property="BorderThickness" Value="2" />',
        '                        </Trigger>',
        '                    </ControlTemplate.Triggers>',
        '                </ControlTemplate></CheckBox.Template>',
    ]


def _wpf_slider(el: dict, colors: dict) -> list[str]:
    track = _hex_argb(_first_rgba(el.get("track_color") or "#1e293b", colors))
    fill = _hex_argb(_first_rgba(el.get("fill_color") or "#38bdf8", colors))
    thumb = _hex_argb(_first_rgba(el.get("thumb_color") or "#f8fafc", colors))
    bar = max(4.0, float(el.get("track_height", 8)))
    size = max(14.0, bar * 2.3)

    def part(name: str, command: str, color: str) -> list[str]:
        return [f'                            <Track.{name}><RepeatButton Command="Slider.{command}" Focusable="False"><RepeatButton.Template>',
                f'                                <ControlTemplate TargetType="RepeatButton"><Border Background="Transparent"><Border Height="{bar:g}" CornerRadius="{bar / 2:g}" Background="{color}" /></Border></ControlTemplate>',
                f'                            </RepeatButton.Template></RepeatButton></Track.{name}>']

    return [
        '                <Slider.Template><ControlTemplate TargetType="Slider">',
        '                    <Grid Background="Transparent">',
        '                        <Track x:Name="PART_Track">',
        *part("DecreaseRepeatButton", "DecreaseLarge", fill), *part("IncreaseRepeatButton", "IncreaseLarge", track),
        '                            <Track.Thumb><Thumb><Thumb.Template><ControlTemplate TargetType="Thumb">',
        f'                                <Ellipse Width="{size:g}" Height="{size:g}" Fill="{thumb}" Stroke="{fill}" StrokeThickness="2" />',
        '                            </ControlTemplate></Thumb.Template></Thumb></Track.Thumb>',
        '                        </Track>',
        '                    </Grid>',
        '                </ControlTemplate></Slider.Template>',
    ]


def _wpf_combo(el: dict, wc: dict) -> list[str]:
    bg, edge, ink = _hex_argb(wc["bg"]), _hex_argb(wc["border"]), _hex_argb(wc["text"])
    menu = "#FF" + bg[3:]
    rad = el.get("radius", 8)
    rad = float(rad[0] if isinstance(rad, list) else rad)
    pad = float(el.get("padding", 12))
    return [
        '                <ComboBox.Template><ControlTemplate TargetType="ComboBox">',
        '                    <Grid>',
        f'                        <Border x:Name="box" Background="{bg}" BorderBrush="{edge}" BorderThickness="{wc["border_width"]:g}" CornerRadius="{rad:g}" />',
        '                        <ToggleButton Focusable="False" ClickMode="Press" IsChecked="{Binding IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}">',
        '                            <ToggleButton.Template><ControlTemplate TargetType="ToggleButton"><Border Background="Transparent" /></ControlTemplate></ToggleButton.Template>',
        '                        </ToggleButton>',
        f'                        <ContentPresenter Content="{{TemplateBinding SelectionBoxItem}}" ContentTemplate="{{TemplateBinding SelectionBoxItemTemplate}}" IsHitTestVisible="False" VerticalAlignment="Center" Margin="{pad:g},0,{pad + 20:g},0" />',
        f'                        <Path Data="M 0 0 L 5 5 L 10 0" Stroke="{ink}" StrokeThickness="2" HorizontalAlignment="Right" VerticalAlignment="Center" Margin="0,0,{pad:g},0" IsHitTestVisible="False" />',
        '                        <Popup x:Name="PART_Popup" AllowsTransparency="True" Placement="Bottom" IsOpen="{TemplateBinding IsDropDownOpen}">',
        f'                            <Border Background="{menu}" BorderBrush="{edge}" BorderThickness="1" CornerRadius="{rad:g}" Padding="4" MinWidth="{{TemplateBinding ActualWidth}}">',
        '                                <ScrollViewer MaxHeight="260"><ItemsPresenter /></ScrollViewer>',
        '                            </Border>',
        '                        </Popup>',
        '                    </Grid>',
        '                    <ControlTemplate.Triggers>',
        '                        <Trigger Property="IsKeyboardFocusWithin" Value="True">',
        f'                            <Setter TargetName="box" Property="BorderBrush" Value="{ink}" />',
        '                        </Trigger>',
        '                    </ControlTemplate.Triggers>',
        '                </ControlTemplate></ComboBox.Template>',
    ]


def _binding_refresh(c: dict, nodes: list[dict], dialect: str, xnames: dict[str, str], colors: dict) -> list[str]:
    """Statements that put the current data into the named parts of the view."""
    data, out = c.get("data") or {}, []
    for r in bindgen.rules(c, nodes):
        if not bindgen.supported(r, dialect):
            continue
        ui, prop = xnames[r["node"]["id"]], r["prop"]
        value = bindgen.code(r, lambda k: f"ViewModel[{bindgen.quote(k)}]", "E.", data, colors)
        if prop == "text":
            out.append(f"{ui}.Text = E.S({value});")
            continue
        g = bindgen.geometry(r)
        if prop in ("width", "height"):
            scale = g["sx" if prop == "width" else "sy"]
            out.append(f"{ui}.{prop.title()} = Math.Max(0, E.N({value}) * {scale:.6g});")
        elif prop in ("x", "y"):
            side = "Left" if prop == "x" else "Top"
            out.append(f"Canvas.Set{side}({ui}, E.N({value}) + {g['dx' if prop == 'x' else 'dy']:.6g});")
        elif prop == "rotation":
            point = f"{g['px']:.6g}, {g['py']:.6g}"
            pivot = {"wpf": f"new System.Windows.Point({point})", "winui": f"new Windows.Foundation.Point({point})",
                     "avalonia": f"new Avalonia.RelativePoint({point}, Avalonia.RelativeUnit.Relative)"}[dialect]
            out.append(f"{ui}.RenderTransformOrigin = {pivot};")
            out.append(f"{ui}.RenderTransform = new RotateTransform {{ Angle = E.N({value}) - {g['angle']:.6g} }};")
        elif prop in ("opacity", "style.opacity"):
            out.append(f"{ui}.Opacity = Math.Max(0, Math.Min(1, E.N({value})));")
        elif prop == "visible":
            out.append(f"{ui}.IsVisible = E.B({value});" if dialect == "avalonia" else
                       f"{ui}.Visibility = E.B({value}) ? Visibility.Visible : Visibility.Collapsed;")
        else:
            brush = {"wpf": f"(Brush)new BrushConverter().ConvertFromString(E.S({value}))",
                     "avalonia": f"Brush.Parse(E.S({value}))",
                     "winui": f"new SolidColorBrush((Windows.UI.Color)Microsoft.UI.Xaml.Markup.XamlBindingHelper.ConvertValue(typeof(Windows.UI.Color), E.S({value})))"}[dialect]
            out.append(f"{ui}.Foreground = {brush};")
    return out


def _write_dotnet_viewmodel(c: dict, nodes: list[dict], folder: Path, cls: str, ns: str) -> Path:
    typed = _collect_typed_bindings(c, nodes)
    cmds = _click_commands(c)
    lines = [
        f"// {cls}ViewModel.cs - generated by uiforge-mcp from canvas '{c['id']}'",
        "// Compatible with .NET Framework 4.8 and .NET 8 / 9 (zero external NuGet dependencies).",
        "#nullable disable",
        "using System;",
        "using System.Collections.Generic;",
        "using System.ComponentModel;",
        "using System.Runtime.CompilerServices;",
        "using System.Windows.Input;",
        "using UIForge.Runtime;",
        "",
        f"namespace {ns}",
        "{",
        f"    public class {cls}ViewModel : INotifyPropertyChanged",
        "    {",
        "        public event PropertyChangedEventHandler PropertyChanged;",
        "#pragma warning disable CS0067",
        "        public event Action<string, string> NavigateRequested;",
        "        public event Action<string> SfxRequested;",
        "        public event Action<string, bool> StateChanged;",
        "#pragma warning restore CS0067",
        "        private readonly HashSet<string> _states = new HashSet<string>();",
        "",
        "        protected void OnPropertyChanged([CallerMemberName] string name = null)",
        "            => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));",
        "",
    ]
    seen_p: set[str] = set()
    seen_f: set[str] = set()
    prop_meta: dict[str, tuple[str, str, str]] = {}
    for k, (kind, v) in typed.items():
        pname = _pascal(k)
        fname = "_" + _ident(k)
        if pname in seen_p or fname in seen_f:
            continue
        seen_p.add(pname)
        seen_f.add(fname)
        if kind == "bool":
            ctype, lit = "bool", ("true" if v else "false")
        elif kind == "int":
            ctype, lit = "int", str(int(v))
        elif kind == "float":
            ctype, lit = "double", f"{float(v):g}"
        else:
            ctype, lit = "string", f'"{_c_str(v)}"'
        prop_meta[k] = (pname, kind, lit)
        lines += [
            f"        private {ctype} {fname} = {lit};",
            f"        public {ctype} {pname}",
            "        {",
            f"            get => {fname};",
            f"            set {{ if (!Equals({fname}, value)) {{ {fname} = value; OnPropertyChanged(); }} }}",
            "        }",
            "",
        ]
    convert = {"bool": "E.B(value)", "int": "(int)E.N(value)", "float": "E.N(value)", "str": "E.S(value)"}
    lines += ["        /// <summary>Read or write a value by its design-time data key.</summary>",
              "        public object this[string key]", "        {", "            get", "            {",
              "                switch (key)", "                {"]
    lines += [f'                    case "{_c_str(k)}": return {pn};' for k, (pn, _, _) in prop_meta.items()]
    lines += ["                    default: return null;", "                }", "            }", "            set", "            {",
              "                switch (key)", "                {"]
    lines += [f'                    case "{_c_str(k)}": {pn} = {convert[kd]}; break;' for k, (pn, kd, _) in prop_meta.items()]
    lines += ["                    default: break;", "                }", "            }", "        }", ""]
    for rule, cmd_name in cmds:
        sfx = f'SfxRequested?.Invoke("{_c_str(rule["sfx"])}"); ' if rule.get("sfx") else ""
        act = rule.get("action", "")
        if act in ("navigate", "overlay", "back", "url"):
            tgt = _c_str(rule.get("target", "back"))
            body = f'{sfx}NavigateRequested?.Invoke("{tgt}", "{_c_str(act)}");'
        elif act == "set_state":
            st_n = _c_str(rule.get("state", ""))
            body = f'{sfx}_states.Add("{st_n}"); StateChanged?.Invoke("{st_n}", true);'
        elif act == "clear_state":
            st_n = _c_str(rule.get("state", ""))
            body = f'{sfx}_states.Remove("{st_n}"); StateChanged?.Invoke("{st_n}", false);'
        elif act == "toggle_state":
            st_n = _c_str(rule.get("state", ""))
            body = f'{sfx}var on = !_states.Contains("{st_n}"); if (on) _states.Add("{st_n}"); else _states.Remove("{st_n}"); StateChanged?.Invoke("{st_n}", on);'
        elif act == "set_data" and isinstance(rule.get("data"), dict):
            assigns = []
            for dk, dv in rule["data"].items():
                if dk not in prop_meta:
                    continue
                pn, pk, _ = prop_meta[dk]
                if isinstance(dv, dict):
                    live = bindgen.call_expr(str(dv["expr"]), lambda k: f"this[{bindgen.quote(k)}]", "E.")
                    assigns.append(f"this[{bindgen.quote(dk)}] = {live};")
                elif pk == "bool":
                    assigns.append(f"{pn} = {'true' if dv else 'false'};")
                elif pk == "int":
                    assigns.append(f"{pn} = {int(dv) if isinstance(dv, (int, float)) else 0};")
                elif pk == "float":
                    try:
                        assigns.append(f"{pn} = {float(dv):g};")
                    except (TypeError, ValueError):
                        pass
                else:
                    assigns.append(f'{pn} = "{_c_str(dv)}";')
            body = f"{sfx}{' '.join(assigns)}"
        elif act == "reset_data":
            resets = " ".join(f"{pn} = {lit};" for pn, _, lit in prop_meta.values())
            body = f"{sfx}{resets}"
        else:
            body = f"{sfx}"
        if rule.get("when"):
            test = bindgen.call_expr(rule["when"], lambda k: f"this[{bindgen.quote(k)}]", "E.")
            body = f"if (E.B({test})) {{ {body} }}"
        lines.append(f"        public ICommand {cmd_name} => new RelayCommand(() => {{ {body} }});")
    lines += [
        "",
        "        private sealed class RelayCommand : ICommand",
        "        {",
        "            private readonly Action _run;",
        "            public RelayCommand(Action run) => _run = run;",
        "            public event EventHandler CanExecuteChanged { add { } remove { } }",
        "            public bool CanExecute(object parameter) => true;",
        "            public void Execute(object parameter) => _run();",
        "        }",
        "    }",
        "}",
    ]
    out = folder / f"{cls}ViewModel.cs"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def _xaml_items(el: dict, colors: dict, dialect: str) -> list[str]:
    items = live_items(el)
    gap = float(el.get("gap", 8))
    pad = float(el.get("padding", 10))
    row_h = float(el.get("item_height", 38))
    ifill = _hex_argb(_first_rgba(el.get("item_fill", "#1e293b@0.75"), colors))
    itxt = _hex_argb(_first_rgba(el.get("item_color", "#e2e8f0"), colors))
    isub = _hex_argb(_first_rgba(el.get("subtitle_color", "#94a3b8"), colors))
    ibdg = _hex_argb(_first_rgba(el.get("badge_color") or colors.get("accent") or colors.get("primary") or "#38bdf8", colors))
    fsize = float(el.get("size", 13))
    orient = "Horizontal" if str(el.get("direction", "vertical")).lower() == "horizontal" else "Vertical"
    spacing_attr = f' Spacing="{gap:g}"' if dialect in ("avalonia", "winui") else ""
    out = [f'                <StackPanel Orientation="{orient}" Margin="{pad:g}"{spacing_attr}>']
    for i, raw in enumerate(items):
        if isinstance(raw, dict):
            title = str(raw.get("title") or raw.get("label") or raw.get("text") or f"Item {i + 1}")
            sub = str(raw.get("subtitle") or "")
            badge = str(raw.get("badge") or "")
        else:
            title, sub, badge = str(raw), "", ""
        m_attr = f' Margin="0,0,0,{gap:g}"' if dialect == "wpf" else ""
        out.append(f'                    <Border Background="{ifill}" CornerRadius="6" MinHeight="{row_h:g}" Padding="10,6"{m_attr}>')
        out.append('                        <DockPanel LastChildFill="True">' if dialect in ("wpf", "avalonia") else '                        <Grid>')
        if badge and dialect in ("wpf", "avalonia"):
            out.append(f'                            <TextBlock DockPanel.Dock="Right" Text="{_xaml_attr(badge)}" Foreground="{ibdg}" FontWeight="Bold" FontSize="{max(10.0, fsize * 0.85):g}" VerticalAlignment="Center" />')
        out.append('                            <StackPanel VerticalAlignment="Center">')
        out.append(f'                                <TextBlock Text="{_xaml_attr(title)}" Foreground="{itxt}" FontSize="{fsize:g}" FontWeight="SemiBold" />')
        if sub:
            out.append(f'                                <TextBlock Text="{_xaml_attr(sub)}" Foreground="{isub}" FontSize="{max(10.0, fsize * 0.82):g}" />')
        out.append('                            </StackPanel>')
        if badge and dialect == "winui":
            out.append(f'                            <TextBlock HorizontalAlignment="Right" VerticalAlignment="Center" Text="{_xaml_attr(badge)}" Foreground="{ibdg}" FontWeight="Bold" FontSize="{max(10.0, fsize * 0.85):g}" />')
        out.append('                        </DockPanel>' if dialect in ("wpf", "avalonia") else '                        </Grid>')
        out.append('                    </Border>')
    out.append('                </StackPanel>')
    return out


def _write_xaml(c: dict, nodes: list[dict], folder: Path, base: str, colors: dict, dialect: str) -> list[Path]:
    """Emit WPF (.xaml), Avalonia (.axaml), or WinUI 3 (.xaml) UI + C# code-behind + ViewModel."""
    W, H = float(c["width"]), float(c["height"])
    cls = _pascal(base)
    ns = "UIForge.Views"
    ext = "axaml" if dialect == "avalonia" else "xaml"
    bg_hex = _hex_argb(_first_rgba(c.get("background"), colors, (0, 0, 0, 0)))
    click_cmd_by_id = _resolve_desktop_click_targets(c, nodes, _click_commands(c))

    if dialect == "wpf":
        xmlns = (
            f'<UserControl x:Class="{ns}.{cls}"\n'
            '             xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"\n'
            '             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"\n'
            f'             Width="{W:g}" Height="{H:g}">'
        )
    elif dialect == "avalonia":
        xmlns = (
            f'<UserControl x:Class="{ns}.{cls}"\n'
            '             xmlns="https://github.com/avaloniaui"\n'
            '             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"\n'
            f'             Width="{W:g}" Height="{H:g}">'
        )
    else:
        xmlns = (
            f'<UserControl x:Class="{ns}.{cls}"\n'
            '             xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"\n'
            '             xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"\n'
            f'             Width="{W:g}" Height="{H:g}">'
        )

    lines = [
        f'<!-- {_xml_comment(cls)}.{ext} - generated by uiforge-mcp ({dialect.upper()}) from canvas "{_xml_comment(c["id"])}" ({int(W)}x{int(H)}) -->',
        xmlns,
        '    <Viewbox Stretch="Uniform">',
        f'        <Canvas Width="{W:g}" Height="{H:g}" Background="{bg_hex}">',
    ]
    used_xnames: set[str] = set()

    def _uniq_xname(raw_id: str) -> str:
        nm = _ident(raw_id)
        if nm not in used_xnames:
            used_xnames.add(nm)
            return nm
        i = 2
        while f"{nm}_{i}" in used_xnames:
            i += 1
        out_nm = f"{nm}_{i}"
        used_xnames.add(out_nm)
        return out_nm

    xnames: dict[str, str] = {}
    for node in nodes:
        x0, y0, x1, y1 = node["box"]
        nw, nh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        xname = xnames[node["id"]] = _uniq_xname(node["id"])
        pos = f'Canvas.Left="{x0:.1f}" Canvas.Top="{y0:.1f}" Width="{nw:.1f}" Height="{nh:.1f}"'

        if node["kind"] == "image":
            src = html.escape(str(node["file"]), quote=True)
            cmd = click_cmd_by_id.get(node["id"])
            if cmd:
                cbind = f"{{Binding {cmd}}}" if dialect != "winui" else f"{{x:Bind ViewModel.{cmd}}}"
                lines += [
                    f'            <Button {pos} Command="{cbind}" Background="Transparent" BorderThickness="0" Padding="0">',
                    f'                <Image x:Name="{xname}" Source="{src}" Stretch="Fill" />',
                    '            </Button>',
                ]
            else:
                lines.append(f'            <Image x:Name="{xname}" {pos} Source="{src}" Stretch="Fill" />')
        elif node["kind"] == "text":
            t = node["info"]
            col = _hex_argb(_first_rgba(t["color"], colors))
            txt_raw = str(t["text"])
            lines.append(
                f'            <TextBlock x:Name="{xname}" {pos} Text="{_xaml_attr(txt_raw)}" '
                f'FontFamily="{_xaml_font(t["font"], node.get("font_file"), dialect)}" FontSize="{float(t["size"]):g}" '
                f'FontWeight="{_xaml_weight(t.get("weight"))}" Foreground="{col}" '
                f'TextAlignment="{_xaml_align(t.get("align", "left"))}" />'
            )
        elif node["kind"] == "input":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            bg_c = _hex_argb(wc["bg"])
            bd_c = _hex_argb(wc["border"])
            tx_c = _hex_argb(wc["text"])
            rad = float(el.get("radius", 8) if not isinstance(el.get("radius"), list) else el["radius"][0])
            pad = float(el.get("padding", 12))
            fsize = float(el.get("size", 15))
            itype = str(el.get("input_type", "text")).lower()
            bkey = _pascal(el.get("bind") or _ident(node["id"]))
            ph = _xaml_attr(el.get("placeholder") or "")
            if el.get("label"):
                lbl_c = _hex_argb(_first_rgba(el.get("label_color") or el.get("text_color") or "#cbd5e1", colors))
                lines.append(
                    f'            <TextBlock Canvas.Left="{x0 + 2:.1f}" Canvas.Top="{y0:.1f}" '
                    f'Text="{_xaml_attr(el["label"])}" Foreground="{lbl_c}" '
                    f'FontSize="{max(11.0, fsize * 0.8):g}" FontWeight="SemiBold" />'
                )
            ey = float(el.get("y", y0))
            eh = float(el.get("height", nh))
            ew = float(el.get("width", nw))
            box_pos = f'Canvas.Left="{x0:.1f}" Canvas.Top="{ey:.1f}" Width="{ew:.1f}" Height="{eh:.1f}"'
            if itype == "password" and dialect in ("wpf", "winui"):
                ph_attr = f' PlaceholderText="{ph}"' if dialect == "winui" and ph else ""
                lines += [
                    f'            <Border {box_pos} Background="{bg_c}" BorderBrush="{bd_c}" BorderThickness="{wc["border_width"]:g}" CornerRadius="{rad:g}">',
                    f'                <PasswordBox x:Name="{xname}" Background="Transparent" BorderThickness="0" Foreground="{tx_c}" FontSize="{fsize:g}" Padding="{pad:g},0" VerticalContentAlignment="Center"{ph_attr} />',
                    '            </Border>',
                ]
            else:
                extra_ph = (f' Watermark="{ph}"' if dialect == "avalonia" else
                            f' PlaceholderText="{ph}"' if dialect == "winui" else
                            "") if ph else ""
                pw_attr = ' PasswordChar="•"' if (itype == "password" and dialect == "avalonia") else ""
                if dialect == "winui":
                    bind_attr = f' Text="{{x:Bind ViewModel.{bkey}, Mode=TwoWay}}"'
                elif dialect == "avalonia":
                    bind_attr = f' Text="{{Binding {bkey}, Mode=TwoWay}}"'
                else:
                    bind_attr = f' Text="{{Binding {bkey}, Mode=TwoWay, UpdateSourceTrigger=PropertyChanged}}"'
                ro_attr = ' IsReadOnly="True"' if el.get("readonly") else ""
                if dialect == "wpf" and ph:
                    lines += [
                        f'            <TextBlock Canvas.Left="{x0 + pad + 2:.1f}" Canvas.Top="{ey:.1f}" Width="{ew - pad * 2:.1f}" Height="{eh:.1f}" '
                        f'Text="{ph}" Foreground="{_hex_argb(wc["placeholder"])}" FontSize="{fsize:g}" Padding="0,{max(0.0, (eh - fsize * 1.33) / 2):.1f},0,0" IsHitTestVisible="False" Panel.ZIndex="1">',
                        '                <TextBlock.Style><Style TargetType="TextBlock"><Setter Property="Visibility" Value="Collapsed" /><Style.Triggers>',
                        f'                    <DataTrigger Binding="{{Binding Text, ElementName={xname}}}" Value=""><Setter Property="Visibility" Value="Visible" /></DataTrigger>',
                        '                </Style.Triggers></Style></TextBlock.Style>',
                        '            </TextBlock>',
                    ]
                lines += [
                    f'            <Border {box_pos} Background="{bg_c}" BorderBrush="{bd_c}" BorderThickness="{wc["border_width"]:g}" CornerRadius="{rad:g}">',
                    f'                <TextBox x:Name="{xname}"{bind_attr} Background="Transparent" BorderThickness="0" Foreground="{tx_c}" FontSize="{fsize:g}" Padding="{pad:g},0" CaretBrush="{tx_c}" VerticalContentAlignment="Center"{extra_ph}{pw_attr}{ro_attr} />',
                    '            </Border>',
                ]
        elif node["kind"] == "scroll":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            bg_c = _hex_argb(wc["bg"])
            bd_c = _hex_argb(wc["border"])
            rad = float(el.get("radius", 10) if not isinstance(el.get("radius"), list) else el["radius"][0])
            d = str(el.get("direction", "vertical")).lower()
            vsb = "Disabled" if d == "horizontal" else "Auto"
            hsb = "Auto" if d in ("horizontal", "both") else "Disabled"
            lines += [
                f'            <Border {pos} Background="{bg_c}" BorderBrush="{bd_c}" BorderThickness="{wc["border_width"]:g}" CornerRadius="{rad:g}">',
                f'                <ScrollViewer x:Name="{xname}" VerticalScrollBarVisibility="{vsb}" HorizontalScrollBarVisibility="{hsb}">',
                *_xaml_items(el, colors, dialect),
                '                </ScrollViewer>',
                '            </Border>',
            ]
        elif node["kind"] == "slider":
            el = node["el"]
            bkey = _pascal(el.get("bind") or _ident(node["id"]))
            ey, ew, eh = float(el.get("y", y0)), float(el.get("width", nw)), float(el.get("height", nh))
            lo, hi, stp = float(el.get("min", 0.0)), float(el.get("max", 100.0)), float(el.get("step", 1.0))
            if el.get("label"):
                lines.append(
                    f'            <TextBlock Canvas.Left="{x0 + 2:.1f}" Canvas.Top="{y0:.1f}" '
                    f'Text="{_xaml_attr(el["label"])}" Foreground="{_label_ink(el, colors)}" '
                    f'FontSize="{float(el.get("size", 13)):g}" FontWeight="SemiBold" />'
                )
            vbind = f'{{Binding {bkey}, Mode=TwoWay}}' if dialect != "winui" else f'{{x:Bind ViewModel.{bkey}, Mode=TwoWay}}'
            step_attr = f' StepFrequency="{stp:g}"' if dialect == "winui" else f' TickFrequency="{stp:g}"'
            if el.get("label") and el.get("show_value", True):
                shown = f'{{Binding {bkey}, StringFormat=0.##}}' if dialect == "wpf" else (
                    f'{{x:Bind ViewModel.{bkey}, Mode=OneWay}}' if dialect == "winui" else f'{{Binding {bkey}}}')
                lines.append(
                    f'            <TextBlock Canvas.Left="{x0:.1f}" Canvas.Top="{y0:.1f}" Width="{ew:.1f}" TextAlignment="Right" Text="{shown}" '
                    f'Foreground="{_hex_argb(_first_rgba(el.get("fill_color") or "#38bdf8", colors))}" FontSize="{float(el.get("size", 13)):g}" />')
            head = (f'            <Slider x:Name="{xname}" Canvas.Left="{x0:.1f}" Canvas.Top="{ey:.1f}" '
                    f'Width="{ew:.1f}" Height="{eh:.1f}" Minimum="{lo:g}" Maximum="{hi:g}"{step_attr} Value="{vbind}"')
            if dialect == "wpf":
                lines += [head + ' IsMoveToPointEnabled="True">', *_wpf_slider(el, colors), '            </Slider>']
            else:
                lines.append(head + ' />')
        elif node["kind"] == "toggle":
            el = node["el"]
            bkey = _pascal(el.get("bind") or _ident(node["id"]))
            lbl = _xaml_attr(el.get("label") or "")
            if dialect == "winui" and str(el.get("variant", "switch")).lower() == "switch":
                lines.append(
                    f'            <ToggleSwitch x:Name="{xname}" {pos} Header="{lbl}" '
                    f'IsOn="{{x:Bind ViewModel.{bkey}, Mode=TwoWay}}" />'
                )
            else:
                cbind = f'{{Binding {bkey}, Mode=TwoWay}}' if dialect != "winui" else f'{{x:Bind ViewModel.{bkey}, Mode=TwoWay}}'
                switch = str(el.get("variant", "switch")).lower() == "switch"
                ink = _label_ink(el, colors)
                if switch and dialect == "wpf":
                    lines += [f'            <CheckBox x:Name="{xname}" {pos} Content="{lbl}" Foreground="{ink}" '
                              f'FontSize="{float(el.get("size", 14)):g}" IsChecked="{cbind}">',
                              *_wpf_switch(el, colors), '            </CheckBox>']
                elif switch and dialect == "avalonia":
                    lines.append(f'            <ToggleSwitch x:Name="{xname}" Canvas.Left="{x0:.1f}" Canvas.Top="{y0:.1f}" OnContent="{lbl}" '
                                 f'OffContent="{lbl}" Foreground="{ink}" IsChecked="{cbind}" />')
                else:
                    lines.append(f'            <CheckBox x:Name="{xname}" {pos} Content="{lbl}" Foreground="{ink}" '
                                 f'VerticalContentAlignment="Center" IsChecked="{cbind}" />')
        elif node["kind"] == "dropdown":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            bkey = _pascal(el.get("bind") or _ident(node["id"]))
            ey, ew, eh = float(el.get("y", y0)), float(el.get("width", nw)), float(el.get("height", nh))
            if el.get("label"):
                lines.append(
                    f'            <TextBlock Canvas.Left="{x0 + 2:.1f}" Canvas.Top="{y0:.1f}" '
                    f'Text="{_xaml_attr(el["label"])}" Foreground="{_label_ink(el, colors)}" '
                    f'FontSize="{max(11.0, float(el.get("size", 14)) * 0.85):g}" FontWeight="SemiBold" />'
                )
            sbind = f'{{Binding {bkey}, Mode=TwoWay}}' if dialect != "winui" else f'{{x:Bind ViewModel.{bkey}, Mode=TwoWay}}'
            lines.append(
                f'            <ComboBox x:Name="{xname}" Canvas.Left="{x0:.1f}" Canvas.Top="{ey:.1f}" '
                f'Width="{ew:.1f}" Height="{eh:.1f}" Background="{_hex_argb(wc["bg"])}" '
                f'Foreground="{_hex_argb(wc["text"])}" FontSize="{float(el.get("size", 14)):g}" SelectedIndex="{sbind}">'
            )
            if dialect == "wpf":
                lines += _wpf_combo(el, wc)
            for opt in (el.get("options") or []):
                lines.append(f'                <ComboBoxItem Content="{_xaml_attr(opt)}" />')
            lines.append('            </ComboBox>')

    lines += [
        '        </Canvas>',
        '    </Viewbox>',
        '</UserControl>',
    ]
    xaml_path = folder / f"{cls}.{ext}"
    xaml_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    refresh = _binding_refresh(c, nodes, dialect, xnames, colors)
    if dialect == "wpf":
        usings = "using System.Windows.Controls;"
        ctx_line = "            DataContext = ViewModel;"
    elif dialect == "avalonia":
        usings = "using Avalonia.Controls;"
        ctx_line = "            DataContext = ViewModel;"
    else:
        usings = "using Microsoft.UI.Xaml.Controls;"
        ctx_line = "            DataContext = ViewModel;"

    cs_lines = [
        f"// {cls}.{ext}.cs - code-behind generated by uiforge-mcp",
        *(["using System;", "using UIForge.Runtime;"] if refresh else []),
        *({"wpf": ["using System.Windows;", "using System.Windows.Media;"], "avalonia": ["using Avalonia.Media;"],
           "winui": ["using Microsoft.UI.Xaml;", "using Microsoft.UI.Xaml.Media;"]}[dialect] if refresh else []),
        usings,
        "",
        f"namespace {ns}",
        "{",
        f"    public partial class {cls} : UserControl",
        "    {",
        f"        public {cls}ViewModel ViewModel {{ get; }} = new {cls}ViewModel();",
        "",
        f"        public {cls}()",
        "        {",
        "            InitializeComponent();",
        ctx_line,
        *(["            ViewModel.PropertyChanged += (sender, args) => Refresh();", "            Refresh();"] if refresh else []),
        "        }",
        *(["", "        /// <summary>Applies the data bindings; runs on every ViewModel change.</summary>",
           "        private void Refresh()", "        {", *(f"            {line}" for line in refresh), "        }"] if refresh else []),
        "", "        // uiforge:keep - your own members here survive the next export", "", "        // uiforge:end",
        "    }",
        "}",
    ]
    cs_path = folder / f"{cls}.{ext}.cs"
    cs_path.write_text("\n".join(cs_lines) + "\n", encoding="utf-8")
    vm_path = _write_dotnet_viewmodel(c, nodes, folder, cls, ns)
    runtime = folder / "UiForgeExpr.cs"
    runtime.write_text(bindgen.CS_RUNTIME, encoding="utf-8")
    return [xaml_path, cs_path, vm_path, runtime]


def _write_qt_qml(c: dict, nodes: list[dict], folder: Path, base: str, colors: dict) -> list[Path]:
    """Emit a C++ Qt 6 Quick (.qml) screen with native TextField, ScrollView, signals and properties."""
    W, H = float(c["width"]), float(c["height"])
    cls = _pascal(base)
    bg_hex = _hex_argb(_first_rgba(c.get("background"), colors, (0, 0, 0, 0)))
    typed = _collect_typed_bindings(c, nodes)
    click_ids = {r["id"].replace("group:", ""): r for r in (c.get("interactions") or []) if r.get("trigger") == "click"}

    lines = [
        f"// {cls}.qml - generated by uiforge-mcp (Qt 6 Quick / QML) from canvas '{c['id']}' ({int(W)}x{int(H)})",
        "import QtQuick",
        "import QtQuick.Controls",
        "",
        "Item {",
        "    id: root",
        f"    width: {W:g}",
        f"    height: {H:g}",
        "",
        "    signal navigateRequested(string target, string mode)",
        "    signal sfxRequested(string eventName)",
        "    signal inputChanged(string key, string value)",
        "",
    ]
    used_props: set[str] = set()
    prop_map: dict[str, str] = {}
    for k, (kind, v) in typed.items():
        ident = _qml_ident(k, used_props, prefix="p_")
        prop_map[k] = ident
        if kind == "bool":
            lines.append(f"    property bool {ident}: {'true' if v else 'false'}")
        elif kind == "int":
            lines.append(f"    property int {ident}: {int(v)}")
        elif kind == "float":
            lines.append(f"    property real {ident}: {float(v):g}")
        else:
            lines.append(f'    property string {ident}: "{_c_str(v)}"')
    lines += [
        "",
        "    Rectangle {",
        "        anchors.fill: parent",
        f'        color: "{bg_hex}"',
        "    }",
        "",
    ]

    live: dict[str, dict[str, str]] = {}
    for r in bindgen.rules(c, nodes):
        if not bindgen.supported(r, "qt-qml"):
            continue
        js, g = bindgen.qml_code(r, prop_map, c.get("data") or {}, colors), bindgen.geometry(r)
        prop = r["prop"]
        slot = live.setdefault(r["node"]["id"], {})
        if prop in ("width", "height"):
            slot[prop] = f"Math.max(0, ({js}) * {g['sx' if prop == 'width' else 'sy']:.6g})"
        elif prop in ("x", "y"):
            slot[prop] = f"({js}) + {g['dx' if prop == 'x' else 'dy']:.6g}"
        elif prop == "rotation":
            slot["transform"] = (f"Rotation {{ origin.x: width * {g['px']:.6g}; origin.y: height * {g['py']:.6g}; "
                                 f"angle: ({js}) - {g['angle']:.6g} }}")
        elif prop == "text":
            slot["text"] = f"String({js})"
        else:
            slot[{"visible": "visible", "opacity": "opacity", "style.opacity": "opacity"}.get(prop, "color")] = js

    def placed(node_id: str, x: float, y: float, w: float, h: float) -> list[str]:
        own = live.get(node_id, {})
        base_pos = {"x": f"{x:.1f}", "y": f"{y:.1f}", "width": f"{w:.1f}", "height": f"{h:.1f}"}
        out_l = ["        " + "; ".join(f"{k}: {own.get(k, v)}" for k, v in base_pos.items())]
        return out_l + [f"        {k}: {v}" for k, v in own.items() if k not in base_pos and k not in ("text", "color")]

    used_qids: set[str] = set()
    for node in nodes:
        x0, y0, x1, y1 = node["box"]
        nw, nh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        qid = _qml_ident(node["id"], used_qids)
        rule = click_ids.get(node["id"])
        if node["kind"] == "image":
            lines += [
                "    Image {",
                f"        id: {qid}",
                *placed(node["id"], x0, y0, nw, nh),
                f'        source: "{_c_str(node["file"])}"',
                "        fillMode: Image.Stretch",
            ]
            if rule:
                sfx = f'root.sfxRequested("{_c_str(rule["sfx"])}"); ' if rule.get("sfx") else ""
                tgt = _c_str(rule.get("target", ""))
                act = _c_str(rule.get("action", "click"))
                lines += [
                    "        MouseArea {",
                    "            anchors.fill: parent",
                    "            cursorShape: Qt.PointingHandCursor",
                    f'            onClicked: {{ {sfx}root.navigateRequested("{tgt}", "{act}") }}',
                    "        }",
                ]
            lines.append("    }")
        elif node["kind"] == "text":
            t = node["info"]
            col = _hex_argb(_first_rgba(t["color"], colors))
            txt = _c_str(t["text"])
            ha = {"left": "Text.AlignLeft", "center": "Text.AlignHCenter", "right": "Text.AlignRight"}.get(t.get("align", "left"), "Text.AlignLeft")
            lines += [
                "    Text {",
                f"        id: {qid}",
                *placed(node["id"], x0, y0, nw, nh),
                f"        text: {live.get(node['id'], {}).get('text', bindgen.quote(t['text']))}",
                f"        color: {live.get(node['id'], {}).get('color', bindgen.quote(col))}",
                f'        font.family: "{_c_str(t["font"])}"',
                f"        font.pixelSize: {int(round(t['size']))}",
                f"        font.bold: {'true' if _weight_int(t.get('weight')) >= 600 else 'false'}",
                f"        horizontalAlignment: {ha}",
                "        verticalAlignment: Text.AlignVCenter",
                "    }",
            ]
        elif node["kind"] == "input":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            rad = float(el.get("radius", 8) if not isinstance(el.get("radius"), list) else el["radius"][0])
            ey, ew, eh = float(el.get("y", y0)), float(el.get("width", nw)), float(el.get("height", nh))
            raw_bkey = el.get("bind") or _ident(node["id"])
            bkey = prop_map.get(raw_bkey, _qml_ident(raw_bkey))
            ph = _c_str(el.get("placeholder") or "")
            pw_line = "        echoMode: TextInput.Password" if str(el.get("input_type", "")).lower() == "password" else ""
            if el.get("label"):
                lines.append(
                    f'    Text {{ x: {x0 + 2:.1f}; y: {y0:.1f}; text: "{_c_str(el["label"])}"; '
                    f'color: "#FFCBD5E1"; font.pixelSize: {max(11, int(round(float(el.get("size", 15)) * 0.8)))}; font.bold: true }}'
                )
            lines += [
                "    TextField {",
                f"        id: {qid}",
                f"        x: {x0:.1f}; y: {ey:.1f}; width: {ew:.1f}; height: {eh:.1f}",
                f"        text: root.{bkey}",
                f'        placeholderText: "{ph}"',
                f'        color: "{_hex_argb(wc["text"])}"',
                f'        placeholderTextColor: "{_hex_argb(wc["placeholder"])}"',
                f"        font.pixelSize: {int(round(float(el.get('size', 15))))}",
                f"        leftPadding: {float(el.get('padding', 12)):g}",
                f"        readOnly: {'true' if el.get('readonly') else 'false'}",
            ]
            if pw_line:
                lines.append(pw_line)
            lines += [
                f'        onTextEdited: {{ root.{bkey} = text; root.inputChanged("{_c_str(raw_bkey)}", text) }}',
                "        background: Rectangle {",
                f"            radius: {rad:g}",
                f'            color: "{_hex_argb(wc["bg"])}"',
                f'            border.color: "{_hex_argb(wc["border"])}"',
                f'            border.width: {wc["border_width"]:g}',
                "        }",
                "    }",
            ]
        elif node["kind"] == "scroll":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            rad = float(el.get("radius", 10) if not isinstance(el.get("radius"), list) else el["radius"][0])
            pad, gap = float(el.get("padding", 10)), float(el.get("gap", 8))
            row_h = float(el.get("item_height", 38))
            item_w = float(el.get("item_width", 120))
            ifill = _hex_argb(_first_rgba(el.get("item_fill", "#1e293b@0.75"), colors))
            itxt = _hex_argb(_first_rgba(el.get("item_color", "#e2e8f0"), colors))
            horiz = str(el.get("direction", "vertical")).lower() == "horizontal"
            layout_cls = "Row" if horiz else "Column"
            tile_w = item_w if horiz else max(40.0, nw - pad * 2 - 14)
            lines += [
                "    Rectangle {",
                f"        x: {x0:.1f}; y: {y0:.1f}; width: {nw:.1f}; height: {nh:.1f}",
                f"        radius: {rad:g}",
                f'        color: "{_hex_argb(wc["bg"])}"',
                f'        border.color: "{_hex_argb(wc["border"])}"',
                f'        border.width: {wc["border_width"]:g}',
                "        clip: true",
                "        ScrollView {",
                f"            id: {qid}",
                f"            anchors.fill: parent; anchors.margins: {pad:g}",
                f"            {layout_cls} {{",
                f"                spacing: {gap:g}",
            ]
            for i, raw in enumerate(live_items(el)):
                title = (raw.get("title") or raw.get("label") or f"Item {i + 1}") if isinstance(raw, dict) else str(raw)
                esc_t = _c_str(title)
                lines += [
                    f'                Rectangle {{ width: {tile_w:.1f}; height: {row_h:g}; radius: 6; color: "{ifill}"',
                    f'                    Text {{ anchors.verticalCenter: parent.verticalCenter; x: 10; text: "{esc_t}"; color: "{itxt}"; font.pixelSize: {int(round(float(el.get("size", 13))))} }}',
                    "                }",
                ]
            lines += [
                "            }",
                "        }",
                "    }",
            ]
        elif node["kind"] == "slider":
            el = node["el"]
            raw_bkey = el.get("bind") or _ident(node["id"])
            bkey = prop_map.get(raw_bkey, _qml_ident(raw_bkey))
            ey, ew, eh = float(el.get("y", y0)), float(el.get("width", nw)), float(el.get("height", nh))
            if el.get("label"):
                lines.append(
                    f'    Text {{ x: {x0 + 2:.1f}; y: {y0:.1f}; text: "{_c_str(el["label"])}"; '
                    f'color: "#FFCBD5E1"; font.pixelSize: {max(11, int(round(float(el.get("size", 13)))))}; font.bold: true }}'
                )
            lines += [
                "    Slider {",
                f"        id: {qid}",
                f"        x: {x0:.1f}; y: {ey:.1f}; width: {ew:.1f}; height: {eh:.1f}",
                f"        from: {float(el.get('min', 0.0)):g}; to: {float(el.get('max', 100.0)):g}; stepSize: {float(el.get('step', 1.0)):g}",
                f"        value: root.{bkey}",
                f"        onMoved: root.{bkey} = value",
                "    }",
            ]
        elif node["kind"] == "toggle":
            el = node["el"]
            raw_bkey = el.get("bind") or _ident(node["id"])
            bkey = prop_map.get(raw_bkey, _qml_ident(raw_bkey))
            qcls = "CheckBox" if str(el.get("variant", "switch")).lower() == "checkbox" else "Switch"
            lbl = _c_str(el.get("label") or "")
            lines += [
                f"    {qcls} {{",
                f"        id: {qid}",
                f"        x: {x0:.1f}; y: {y0:.1f}",
                f'        text: "{lbl}"',
                f"        checked: root.{bkey}",
                f"        onToggled: root.{bkey} = checked",
                "    }",
            ]
        elif node["kind"] == "dropdown":
            el = node["el"]
            raw_bkey = el.get("bind") or _ident(node["id"])
            bkey = prop_map.get(raw_bkey, _qml_ident(raw_bkey))
            ey, ew, eh = float(el.get("y", y0)), float(el.get("width", nw)), float(el.get("height", nh))
            if el.get("label"):
                lines.append(
                    f'    Text {{ x: {x0 + 2:.1f}; y: {y0:.1f}; text: "{_c_str(el["label"])}"; '
                    f'color: "#FFCBD5E1"; font.pixelSize: {max(11, int(round(float(el.get("size", 14)) * 0.85)))}; font.bold: true }}'
                )
            opts_qml = "[" + ", ".join('"' + _c_str(o) + '"' for o in (el.get("options") or [])) + "]"
            lines += [
                "    ComboBox {",
                f"        id: {qid}",
                f"        x: {x0:.1f}; y: {ey:.1f}; width: {ew:.1f}; height: {eh:.1f}",
                f"        model: {opts_qml}",
                f"        currentIndex: root.{bkey}",
                f"        onActivated: root.{bkey} = currentIndex",
                "    }",
            ]

    lines.append("}")
    out = folder / f"{cls}.qml"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [out]


def _imgui_col(rgba: tuple[int, int, int, int]) -> str:
    return f"ImVec4({rgba[0]/255:.3f}f, {rgba[1]/255:.3f}f, {rgba[2]/255:.3f}f, {rgba[3]/255:.3f}f)"


def _cf(value: float) -> str:
    """A C++ float literal: 200.0f, because 200f does not compile."""
    text = f"{float(value):g}"
    return text + ("f" if "." in text or "e" in text else ".0f")


def _write_imgui(c: dict, nodes: list[dict], folder: Path, base: str, colors: dict) -> list[Path]:
    """Emit a self-contained C++17 Dear ImGui header (.hpp) with state struct, InputText & BeginChild scroll."""
    W, H = float(c["width"]), float(c["height"])
    cls = _pascal(base)
    bg_rgba = _first_rgba(c.get("background"), colors, (15, 23, 42, 255))
    typed = _collect_typed_bindings(c, nodes)
    click_ids = {r["id"].replace("group:", ""): r for r in (c.get("interactions") or []) if r.get("trigger") == "click"}

    lines = [
        f"// {base}_ui.hpp - generated by uiforge-mcp (C++ Dear ImGui) from canvas '{c['id']}' ({int(W)}x{int(H)})",
        "#pragma once",
        '#include "imgui.h"',
        '#include "uiforge_expr.hpp"',
        "#include <functional>",
        "#include <string>",
        "",
        "namespace UIForge {",
        "",
        f"struct {cls}State {{",
    ]
    seen_fields: set[str] = set()
    field_map: dict[str, str] = {}
    for k, (kind, v) in typed.items():
        ident = _ident(k)
        if ident in seen_fields:
            continue
        seen_fields.add(ident)
        field_map[k] = ident
        if kind == "bool":
            lines.append(f"    bool {ident} = {'true' if v else 'false'};")
        elif kind == "int":
            lines.append(f"    int {ident} = {int(v)};")
        elif kind == "float":
            lines.append(f"    float {ident} = {_cf(float(v))};")
        else:
            raw_s = str(v)
            buf_sz = max(256, len(raw_s.encode("utf-8")) + 64)
            lines.append(f'    char {ident}[{buf_sz}] = "{_c_str(raw_s)}";')
    lines += [
        "    std::function<void(const char*, const char*)> onNavigate;",
        "    std::function<void(const char*)> onSfx;",
        "};",
        "",
        f"inline void Draw{cls}({cls}State& state, const char* title = \"{cls}\") {{",
        f"    ImGui::SetNextWindowSize(ImVec2({_cf(W)}, {_cf(H)}), ImGuiCond_FirstUseEver);",
        f"    ImGui::PushStyleColor(ImGuiCol_WindowBg, {_imgui_col(bg_rgba)});",
        "    if (ImGui::Begin(title, nullptr, ImGuiWindowFlags_NoScrollbar)) {",
    ]

    live: dict[str, dict[str, str]] = {}
    for r in bindgen.rules(c, nodes):
        if bindgen.supported(r, "imgui"):
            live.setdefault(r["node"]["id"], {})[r["prop"]] = bindgen.code(
                r, lambda k: f"uifx::V(state.{field_map.get(k, _ident(k))})" if k in field_map else "uifx::V(0)", "uifx::",
                c.get("data") or {}, colors)
            if r["prop"] in ("x", "y"):
                g = bindgen.geometry(r)
                live[r["node"]["id"]][r["prop"]] = f"(float)uifx::N({live[r['node']['id']][r['prop']]}) + {g['d' + r['prop']]:.4f}f"

    used_c_vars: set[str] = set()
    for node in nodes:
        x0, y0, x1, y1 = node["box"]
        nw, nh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        nid = node["id"]
        cid = _c_str(nid)
        cvar = _ident(nid)
        if cvar in used_c_vars:
            k_idx = 2
            while f"{cvar}_{k_idx}" in used_c_vars:
                k_idx += 1
            cvar = f"{cvar}_{k_idx}"
        used_c_vars.add(cvar)
        rule = click_ids.get(nid)
        own = live.get(nid, {})
        cursor = f"ImVec2({own.get('x', f'{x0:.1f}f')}, {own.get('y', f'{y0:.1f}f')})"
        if "visible" in own:
            lines.append(f"        if (uifx::B({own['visible']})) {{")
        if node["kind"] == "image":
            lines.append(f"        ImGui::SetCursorPos({cursor});")
            if rule:
                sfx = f'if (state.onSfx) state.onSfx("{_c_str(rule["sfx"])}"); ' if rule.get("sfx") else ""
                tgt = _c_str(rule.get("target", ""))
                act = _c_str(rule.get("action", "click"))
                lines.append(f'        if (ImGui::Button("##{cid}", ImVec2({nw:.1f}f, {nh:.1f}f))) {{ {sfx}if (state.onNavigate) state.onNavigate("{tgt}", "{act}"); }}')
            else:
                lines.append(f'        ImGui::Dummy(ImVec2({nw:.1f}f, {nh:.1f}f)); // Draw texture "{_c_str(node["file"])}" via ImGui::Image')
        elif node["kind"] == "text":
            t = node["info"]
            col = _first_rgba(t["color"], colors)
            txt = _c_str(t["text"])
            lines += [
                f"        ImGui::SetCursorPos({cursor});",
                f'        ImGui::TextColored({_imgui_col(col)}, "%s", '
                + (f"uifx::S({own['text']}).c_str());" if "text" in own else f'"{txt}");'),
            ]
        elif node["kind"] == "input":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            ey, ew = float(el.get("y", y0)), float(el.get("width", nw))
            raw_bkey = el.get("bind") or _ident(nid)
            bkey = field_map.get(raw_bkey, _ident(raw_bkey))
            ph = _c_str(el.get("placeholder") or "")
            flags = ["ImGuiInputTextFlags_None"]
            if str(el.get("input_type", "")).lower() == "password":
                flags.append("ImGuiInputTextFlags_Password")
            if el.get("readonly"):
                flags.append("ImGuiInputTextFlags_ReadOnly")
            rad = float(el.get("radius", 8) if not isinstance(el.get("radius"), list) else el["radius"][0])
            lines += [
                f"        ImGui::SetCursorPos(ImVec2({x0:.1f}f, {ey:.1f}f));",
                f"        ImGui::PushItemWidth({ew:.1f}f);",
                f"        ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, {_cf(rad)});",
                f"        ImGui::PushStyleColor(ImGuiCol_FrameBg, {_imgui_col(wc['bg'])});",
                f"        ImGui::PushStyleColor(ImGuiCol_Text, {_imgui_col(wc['text'])});",
                f'        ImGui::InputTextWithHint("##{cid}", "{ph}", state.{bkey}, sizeof(state.{bkey}), {" | ".join(flags)});',
                "        ImGui::PopStyleColor(2);",
                "        ImGui::PopStyleVar();",
                "        ImGui::PopItemWidth();",
            ]
        elif node["kind"] == "scroll":
            el = node["el"]
            wc = widget_colors_summary(el, colors)
            rad = float(el.get("radius", 10) if not isinstance(el.get("radius"), list) else el["radius"][0])
            flags = "ImGuiWindowFlags_HorizontalScrollbar" if str(el.get("direction", "vertical")).lower() in ("horizontal", "both") else "0"
            lines += [
                f"        ImGui::SetCursorPos(ImVec2({x0:.1f}f, {y0:.1f}f));",
                f"        ImGui::PushStyleVar(ImGuiStyleVar_ChildRounding, {_cf(rad)});",
                f"        ImGui::PushStyleColor(ImGuiCol_ChildBg, {_imgui_col(wc['bg'])});",
                f'        if (ImGui::BeginChild("##{cid}", ImVec2({nw:.1f}f, {nh:.1f}f), true, {flags})) {{',
            ]
            for i, raw in enumerate(live_items(el)):
                title = (raw.get("title") or raw.get("label") or f"Item {i + 1}") if isinstance(raw, dict) else str(raw)
                esc_t = _c_str(title)
                lines.append(f'            ImGui::Selectable("{esc_t}##{cid}_{i}");')
            lines += [
                "        }",
                "        ImGui::EndChild();",
                "        ImGui::PopStyleColor();",
                "        ImGui::PopStyleVar();",
            ]
        elif node["kind"] == "slider":
            el = node["el"]
            ey, ew = float(el.get("y", y0)), float(el.get("width", nw))
            raw_bkey = el.get("bind") or _ident(nid)
            bkey = field_map.get(raw_bkey, _ident(raw_bkey))
            lbl = _c_str(el.get("label") or nid)
            lines += [
                f"        ImGui::SetCursorPos(ImVec2({x0:.1f}f, {ey:.1f}f));",
                f"        ImGui::PushItemWidth({ew:.1f}f);",
                f'        ImGui::SliderFloat("{lbl}##{cid}", &state.{bkey}, {_cf(float(el.get("min", 0.0)))}, {_cf(float(el.get("max", 100.0)))});',
                "        ImGui::PopItemWidth();",
            ]
        elif node["kind"] == "toggle":
            el = node["el"]
            raw_bkey = el.get("bind") or _ident(nid)
            bkey = field_map.get(raw_bkey, _ident(raw_bkey))
            lbl = _c_str(el.get("label") or nid)
            lines += [
                f"        ImGui::SetCursorPos(ImVec2({x0:.1f}f, {y0:.1f}f));",
                f'        ImGui::Checkbox("{lbl}##{cid}", &state.{bkey});',
            ]
        elif node["kind"] == "dropdown":
            el = node["el"]
            ey, ew = float(el.get("y", y0)), float(el.get("width", nw))
            raw_bkey = el.get("bind") or _ident(nid)
            bkey = field_map.get(raw_bkey, _ident(raw_bkey))
            lbl = _c_str(el.get("label") or nid)
            opts = [_c_str(o) for o in (el.get("options") or ["Option 1"])]
            items_lit = ", ".join(f'"{o}"' for o in opts)
            lines += [
                f"        ImGui::SetCursorPos(ImVec2({x0:.1f}f, {ey:.1f}f));",
                f"        ImGui::PushItemWidth({ew:.1f}f);",
                f"        static const char* {cvar}_items[] = {{ {items_lit} }};",
                f'        ImGui::Combo("{lbl}##{cid}", &state.{bkey}, {cvar}_items, {len(opts)});',
                "        ImGui::PopItemWidth();",
            ]
        if "visible" in own:
            lines.append("        }")

    lines += [
        "    }",
        "    ImGui::End();",
        "    ImGui::PopStyleColor();",
        "}",
        "",
        "} // namespace UIForge",
    ]
    out = folder / f"{base}_ui.hpp"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    runtime = folder / "uiforge_expr.hpp"
    runtime.write_text(bindgen.CPP_RUNTIME, encoding="utf-8")
    return [out, runtime]


def write_desktop(engine: str, c: dict, nodes: list[dict], folder: Path, base: str, colors: dict) -> tuple[list[Path], str]:
    """Dispatch a desktop engine export and return (written_paths, next_step_hint)."""
    eng = engine.lower()
    cls = _pascal(base)
    if eng == "wpf":
        return (_write_xaml(c, nodes, folder, base, colors, "wpf"),
                f"Add {cls}.xaml, {cls}.xaml.cs and {cls}ViewModel.cs and UiForgeExpr.cs (PNGs and fonts as Resource) to your C# WPF (.NET 8/9 or .NET Framework 4.8) project.")
    if eng == "avalonia":
        return (_write_xaml(c, nodes, folder, base, colors, "avalonia"),
                f"Add {cls}.axaml, {cls}.axaml.cs {cls}ViewModel.cs and UiForgeExpr.cs to your cross-platform .NET Avalonia UI project.")
    if eng == "winui":
        return (_write_xaml(c, nodes, folder, base, colors, "winui"),
                f"Add {cls}.xaml, {cls}.xaml.cs {cls}ViewModel.cs and UiForgeExpr.cs to your Windows App SDK / WinUI 3 project.")
    if eng == "qt-qml":
        return (_write_qt_qml(c, nodes, folder, base, colors),
                f"Load {cls}.qml in your C++ Qt 6 QQmlApplicationEngine with the exported PNG assets alongside it.")
    if eng == "imgui":
        return (_write_imgui(c, nodes, folder, base, colors),
                f"Include {base}_ui.hpp in your C++ Dear ImGui app and call UIForge::Draw{cls}(state); inside your render loop.")
    raise ValueError(f"Unsupported desktop engine '{engine}'")
