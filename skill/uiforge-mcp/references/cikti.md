# Çıktı seçimi, motor ayrıntıları ve 9-slice

## Çıktı seçimi

| Hedef | Çıktı |
| --- | --- |
| Unity / Unreal / Roblox / Godot sprite | `export_asset(engine=..., nine_slice="auto")` + bir kez `write_engine_helpers` |
| Gerçek zamanlı motor ışığıyla canlı 2B/3B UI (Normal/ORM/CanvasTexture) | `export_pbr_maps(engine="godot" \| "unity" \| "unreal" \| "generic")` |
| Hızlı AAA çerçeve / panel kurulumu | `add_frame(preset="auto" \| "rpg_gold" \| "royal_ornate" \| "fantasy_parchment" \| "scifi_hud" \| "cyber_tech" \| "glass_card" \| "medieval_iron" \| "luxury_minimal" \| "cartoon_thick")` (`inner_box` döner) |
| Yerel etkileşimli bileşenler | `add_input`, `add_scroll`, `add_slider`, `add_toggle`, `add_dropdown` — Web/React, Unreal UMG, Unity, Godot, Roblox, WPF, Avalonia, WinUI, Qt QML ve ImGui'de yerel bileşen olur |
| Ekran görüntüsünden düzenlenebilir canvas | `import_screenshot(path=...)` — OpenCV kontur/palet, satır/sütun grubu + `$ss_*` token + isteğe bağlı yerel OCR |
| Çok ekranlı tam proje (router + ortak font/token) | `export_project([...], engine="godot" \| "unity" \| "unity-ugui" \| "unreal" \| "roblox" \| "web" \| "react" \| "wpf" \| "avalonia" \| "winui" \| "qt-qml" \| "imgui", single_file=..., scaffold=...)` |
| Bütün bir ekran motor veya masaüstü sahnesi olarak | `export_screen(engine="unreal" \| "godot" \| "roblox" \| "unity" \| "unity-ugui" \| "wpf" \| "avalonia" \| "winui" \| "qt-qml" \| "imgui")`: yazılar ve widget'lar yerel bileşendir; Unreal UMG Python / C# ViewModel / GDScript / C++ kodu üretir |
| Sprite atlası (Phaser/Pixi/Godot/Unity/CSS) | `export_atlas(format="texturepacker" | "godot" | "unity" | "css" | "json")` |
| Motorda ayrı oynayacak parçalar (ibre, dolgu) | `export_layers` (her parça + pivot'lu `layout.json`) |
| Mobil uygulama / web görseli | `export_png(preset="ios" | "android" | "web")`, ikon için `format="ico"` ya da `sizes` |
| Figma / Penpot / Illustrator'da düzenleme, sınırsız büyütme | `export_svg` (`embedded_as_image` resim olanları söyler; büyük baskıda `image_scale: 4`, `image_format="auto"`) |
| Baskı, müşteri sunumu, kit kitabı | `export_pdf([...])` (çok sayfa, yazı vektör) |
| React / Next.js / Vite projesi (JSX veya TypeScript TSX) | `export_react([...], css="css" | "tailwind", typescript=true, scaffold=true)`: `<Ad>.tsx`, `data` prop'u, `onNavigate`, `onSfx`, gamepad odağı ve isteğe bağlı çalışır Tailwind v4 Vite starter |
| Çalışan web sitesi / tek dosya prototip | `export_web([...], layout="fit" | "responsive", single_file=true, shared_state=true)`: linkler (`set_link`, `mode: "overlay"`), hover CSS, CSS animasyon, sayfa geçişi, ekranlar arası `sessionStorage` durumu |
| Görsel düzenleyicide devam | `export_psd` |
| Geliştiriciye ölçü ve token | `export_spec`, `export_theme` (css, dtcg, design.md...) |
| Video / dotLottie / Animasyon | `export_animation(format="dotlottie" | "lottie" | "mp4" | "webm" | "spritesheet" | "json")` (`animation="all"` ile çoklu `.lottie`) |

**Hangi web düzeni:** oyun ekranı için `layout="fit"` (pencereye ölçekler; çok uzun sayfa kaydırılır), site / pano için `layout="responsive"`. `shared_state=false` her yenilemede başlangıç verisine döner.

**Gizli başlayan öğe:** `opacity` ya da `visible` bağıyla o an gizli olan uyarı / ikon da aktarılır, veri değişince görünür.

**Canlı veri:** bağlar web, React, Godot, Unity, WPF / Avalonia / WinUI, Qt ve Roblox çıktısında çalışır; ImGui'de yazı, konum ve görünürlükle sınırlıdır, Unreal'da yoktur. Hesaplama, koşul ve zamanlayıcı kuralları web, React, Godot ve Unity UI Toolkit'te tam çalışır. Sonuçta `unsupported_bindings` ya da `unsupported_interactions` varsa kullanıcıya söyle. `uiforge:keep` ile `uiforge:end` arasına elle yazılan kod sonraki export'ta korunur. Web'de telefon düzeni için `export_web(layout="responsive")`.

**Motor ayrıntıları:**
- **Roblox:** `export_asset(engine="roblox", scales=[2])` → kullanıcı PNG'leri Studio'da yükler → `write_engine_helpers("roblox", out_dir, roblox_ids={...})` → `UiForge.apply(label, "ad")`. Boyutta `Scale` + `UIAspectRatioConstraint`, yazı `TextLabel`, hover / press `TweenService`. Arka plan bulanıklığı yoktur; camı daha opak yap.
- **Unity:** `write_engine_helpers("unity", "<Proje>/Assets/Editor")` → `export_asset(engine="unity", out_dir=...)`. uGUI'de `Image.type = Sliced`, UI Toolkit'te `-unity-slice-*`. Yazı TextMeshPro. İbre: `RectTransform.pivot` + `localEulerAngles.z = -açı`; dolan yay `Image.type = Filled`, `Radial360`.
- **Unreal:** `export_asset(engine="unreal")` → `write_engine_helpers("unreal", ...)` → editörde Python ile `import_uiforge.py`. Brush `Draw As: Box` ve margin'ler log'da. İbre `SetRenderTransformAngle`, cam için `BackgroundBlur`.
- **Godot 4:** `export_asset(engine="godot")` → `write_engine_helpers("godot", ..., godot_res_path=...)` → her 9-slice için `.stylebox.tres`; `NinePatchRect` için `.uiforge.json` içindeki `margins_LTRB`.
- Hareketli parçayı export etmeden önce dinlenme haline getir (ibre `rotation: 0`, sağa bakar); motor döndürsün. Clip'li gölge / ışık katmanları `export_layers`'ta tabana gömülür (motor multiply / screen uygulayamaz).

## 9-slice kuralları (panel, buton, tooltip, bar)

- Esneyecek yönde gradient olmaz: dikey gradient'li gövde yalnızca yatay esner. İki yöne esneyecek panelde düz dolgu kullan; derinliği `inner_glow`, `bevel` ve konturla ver.
- Merkezde yazı, ikon, desen ya da `noise` olmaz; süsler köşe bölgesinde durur.
- `export_asset(nine_slice="auto")` kenarları kendisi bulur. Sonuçtaki `notes` "no stretchable area" diyorsa tasarımı düzelt ya da kenarları elle ver.
