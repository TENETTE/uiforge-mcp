<div align="center">

[English](README.md) · **Türkçe**

<a href="#hızlı-başlangıç">
  <img src="docs/banner.png" alt="UIForge (uiforge-mcp) — Deterministik UI Tasarım Stüdyosu ve MCP Sunucusu" width="100%" />
</a>

<br />

**%100 yerel, MIT lisanslı UI tasarım stüdyosu ve MCP sunucusu — bağımsız Studio UI ile kendi başına çalış, dilediğin MCP yapay zekâ istemcisini bağla ya da ikisini canlı ortak kullan.**

<p>
  <a href="https://pypi.org/project/uiforge-mcp/"><img src="https://img.shields.io/pypi/v/uiforge-mcp?style=flat-square&color=38bdf8" alt="PyPI" /></a>
  <a href="https://github.com/TENETTE/uiforge-mcp/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/TENETTE/uiforge-mcp/tests.yml?branch=main&style=flat-square&label=tests" alt="CI Testleri" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="#üç-çalışma-modu"><img src="https://img.shields.io/badge/modlar-Human_UI_%7C_MCP_%7C_Combined-e89b3c?style=flat-square" alt="Çalışma Modları" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/lisans-MIT-22c55e?style=flat-square" alt="MIT Lisansı" /></a>
</p>

<p>
  <a href="#hızlı-başlangıç">Hızlı Başlangıç</a> ·
  <a href="#üç-çalışma-modu">Üç Mod</a> ·
  <a href="#öne-çıkanlar">Öne Çıkanlar</a> ·
  <a href="#çıktı-hedefleri">Çıktılar</a> ·
  <a href="#performans">Performans</a> ·
  <a href="docs/SHOWCASES.md">Örnek Galerisi</a> ·
  <a href="configs/README.md">IDE Kurulumu</a>
</p>

</div>

---

## Hızlı Başlangıç

Python **3.10+** ve [uv](https://docs.astral.sh/uv/) (veya `pip`) yeterlidir. Abonelik yok, bulut çağrısı yok, difüzyon halüsinasyonu yok.

```bash
# 1. Human Mode — bağımsız Studio UI'ı aç (MCP istemcisi veya AI IDE gerekmez)
uvx --from uiforge-mcp uiforge
uvx --from uiforge-mcp uiforge ui --app   # çerçevesiz masaüstü penceresi

# 2. Combined Mode — Studio UI + MCP sunucusu aynı çalışma alanında canlı senkron
uvx --from uiforge-mcp uiforge combined

# 3. MCP Mode — dilediğin AI istemcisini tek komutla yapılandır (opencode, claude, codex, vscode, visualstudio, antigravity, cursor, windsurf)
uvx uiforge-mcp setup claude --write
```

<details>
<summary>Kalıcı kurulum, GPU hızlandırma ekleri ve token tasarruflu MCP toolset'leri</summary>

```bash
pip install uiforge-mcp

# İsteğe bağlı GPU hızlandırma ve masaüstü pencere ekleri
pip install "uiforge-mcp[nvidia]"   # CUDA 12 + WebGPU
pip install "uiforge-mcp[wgpu]"     # AMD / Intel / Apple Metal
pip install "uiforge-mcp[desktop]"  # pywebview yerel pencere

# Kompakt düşük token'lı MCP şemaları varsayılan olarak etkindir (~%58 daha hafif); odaklı toolset ile %77'ye kadar azalt
uiforge-mcp mcp --toolset game   # full (varsayılan) | game | desktop | web | core
```

</details>

<br />

<img src="docs/ui_studio.png" alt="UIForge Studio yerel Combined Mode görünümü" width="100%" />

---

## Üç Çalışma Modu

Üç mod da **birebir aynı MCP'den bağımsız çekirdek motoru** (`core.py` + `store.py`) ve aynı proje çalışma alanını atomik JSON eşitlemeyle (`mkstemp` + `fsync` + `os.replace`) paylaşır.

**Paralel projeler birbirine karışmaz.** Her proje klasörünün canvasları, teması, metin tabloları ve çıktıları ayrıdır; aynı projedeki birden çok oturum kilitle sırayla yazar, hiçbir değişiklik kaybolmaz:

| Server'ın başladığı yer | Çalışma alanı |
| --- | --- |
| `UIFORGE_MCP_DIR` / `--workspace` verilmiş | tam olarak o klasör |
| İçinde `.uiforge/` olan proje | `<proje>/.uiforge` (repo ile commit edilebilir) |
| Diğer proje klasörleri (Git worktree'ler ana kopyayla ortaktır) | `~/UIForge/workspaces/<proje>-<id>` |
| Proje yok (sohbet uygulamaları, uzak HTTP) | `~/UIForge` ya da araçların `project` parametresiyle çağrı başına `~/UIForge/workspaces/<ad>` |

Bu ayrımdan önceki canvaslar `~/UIForge` içinde durur; `duplicate_canvas("shared:<id>", "<id>")` birini geçerli projeye kopyalar.

| Mod | Komut | Ne Yapar | MCP Gerekli mi? |
| --- | --- | --- | :---: |
| **Human Mode** | `uiforge` / `uiforge ui --app` | Tarayıcıda veya çerçevesiz masaüstü penceresinde bağımsız Studio UI — `mcp` paketi olmadan bile çalışır | **Hayır** |
| **MCP Mode** | `uiforge-mcp` (`stdio` / `http`) | OpenCode, Claude Code, Codex, VS Code, Visual Studio, Antigravity, Cursor, Windsurf ve ChatGPT için MCP sunucusu | Evet |
| **Combined Mode** | `uiforge combined` | İnsan Studio UI + MCP sunucusu **aynı projede eş zamanlı** çalışır (canlı SSE, RLock ve ortak işlem günlüğü) | İsteğe bağlı |

---

## Öne Çıkanlar

- **Deterministik Vektör + Cook-Torrance GGX PBR:** CPU, CUDA ve WebGPU WGSL denkliğine sahip 39 hazır materyal, özel `.hdr`/`.exr` IBL, canlı PBR ayar paneli ve özel materyal kaydetme, HarfBuzz BiDi/Hintçe tipografi ve 3B kavisli visor perspektifi.
- **Tam Özellikli Studio UI:** 3 hazır başlangıç şablonu, 8 noktalı boyutlandırma tutamakları, manyetik hizalama çizgileri, `Shift+Tık` çoklu seçim, satır içi metin düzenleme, `Ctrl+K` Komut Paleti, Koyu/Açık tema, Renk Körlüğü & Pseudo-Loc simülatörü, Çoklu Cihaz Matrisi, CSS/Tailwind/shadcn token içe aktarıcı ve WCAG kontrast denetimi.
- **Kendi Yapı Taşların:** `batch` içinde değişken, döngü, koşul, göreli ölçü ve `sin` / `cos` var; `define` her çizimi hazır parça gibi çalışan bir bileşene, çerçeveye, stile veya ikona çevirir, `explain=true` hazır parçaların içini açar. Hazır parçalar başlangıçtır, sınır değildir; yanlış yazılan parametre doğru adıyla bildirilir.
- **Veri Ekranları:** `add_chart` (çizgi, alan, çubuk, halka, mini), `add_table` ve `add_rich_text` ekseni, sütunları ve satır kırmayı gerçek içerikten hesaplar; `resize_canvas(reflow=true)` hepsini telefon için yeniden çizer.
- **Çıktıda Canlı Mantık:** veri bağlama, hesaplanan `set_data`, koşul, zamanlayıcı ve değişim tetikleyicileri; her çıktı canlı tutamadığını adıyla söyler (`unsupported_bindings`, `unsupported_interactions`).
- **Denetlenebilir:** `verify_export` web ve WPF çıktısını gerçekten çalıştırıp farkı ölçer, `compare_to` referans görselle karşılaştırır, `review_canvas` kontrast ve yerleşimi denetler; Studio'da bıraktığın notları AI `get_notes` ile okur.
- **121 Çekirdek İşlem + 142 Saf MIT Vektör İkon + 9 AAA Çerçeve:** Yerel `input`, `scroll`, `slider`, `toggle` ve `dropdown` bileşenleri, oyun UI kompozitleri (`add_button`, `add_progress_bar`, `add_gauge`, `add_slot`, `add_tabs`, `add_stat_card`), sıfır-matematik Flex/Grid/Split yerleşimi (`add_stack`, `add_grid`, `add_split`), atomik geri alma (rollback) ve tek adımlı geri alma, tek çağrılık `qa_screen`, çok ekranlı `export_project`, `import_screenshot` v2 ve piksel `visual_diff`.

<img src="examples/dashboard.png" alt="Dashboard drawn with add_chart, add_table and a custom theme" width="100%" />

<table>
  <tr>
    <td width="33%" valign="top">
      <img src="examples/dashboard_phone.png" alt="The same dashboard re-flowed for a phone" width="100%" /><br />
      <strong>Tek çağrı: <code>resize_canvas(390, reflow=true)</code></strong>
    </td>
    <td width="67%" valign="top">
      <img src="examples/skill_wheel.png" alt="Skill wheel drawn with loops, sin / cos and an own component" width="100%" /><br />
      <strong>Hazır parça yok: döngü, <code>sin</code> / <code>cos</code> ve kendi bileşeni (<a href="examples/demo_open_design.py">kaynak</a>)</strong>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/ui_materials.png" alt="Cook-Torrance PBR Materyal Atölyesi" width="100%" /><br />
      <strong>Cook-Torrance PBR Atölyesi &amp; 142 Vektör İkon</strong>
    </td>
    <td width="50%" valign="top">
      <img src="docs/ui_export.png" alt="Tek Tıkla Motor ve Masaüstü Çıktısı" width="100%" /><br />
      <strong>Tek Tıkla Motor Teslimi &amp; Dahili Kod İnceleyici</strong>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="examples/materials.png" alt="39 PBR Materyal" width="100%" /><br />
      <strong>39 Hazır Cook-Torrance GGX Materyali</strong>
    </td>
    <td width="50%" valign="top">
      <img src="examples/frames.png" alt="9 Parametrik AAA Çerçeve" width="100%" /><br />
      <strong>9 Düzenlenebilir Parametrik AAA Çerçeve</strong>
    </td>
  </tr>
</table>

> **Daha fazlası:** [Tüm Örnek Galerisi (`docs/SHOWCASES.md`)](docs/SHOWCASES.md) — Studio karşılama ekranı, dar ekran görünümü, PBR Normal/ORM haritaları, yarış HUD'u, animasyonlar ve 121 aracın tam listesi.

---

## Çıktı Hedefleri

| Kategori | Desteklenen Çıktılar |
| --- | --- |
| **Oyun Motorları** | **Unreal Engine 5.5–5.8** (UMG Python `WidgetBlueprint` oluşturucu), **Unity 6** (UI Toolkit + uGUI C# + `UiScreenRouter.cs`), **Godot 4** (`.tscn`'ye otomatik bağlı `_controller.gd` + `UIManager.gd` + `.tres`), **Roblox** (`ScreenGui .client.luau`) |
| **Masaüstü Uygulamaları** | **C# .NET** (`WPF` XAML + ViewModel, `Avalonia`, `WinUI 3`), **C++** (`Qt 6 QML`, tek başlıklı `Dear ImGui` C++17) |
| **Web ve Token'lar** | **React 19 TSX / Tailwind v4** (çalışır Vite başlangıç projesi), **HTML5/CSS3** ve tek dosya HTML (`layout="responsive"` ile telefon düzeni, canlı bağlama, paylaşımlı durum, Gamepad API), W3C DTCG, `DESIGN.md`, CSS `:root` / Tailwind v4 `@theme` / shadcn içe aktarma |
| **Varlıklar ve PBR Haritalar** | Albedo / Tangent Normal (OpenGL & DirectX) / Roughness / Metallic / AO / Height / ORM, PNG, düzenlenebilir SVG, PackBits PSD, PDF, sprite atlasları, BMFont |
| **Hareket ve Video** | **dotLottie v2** (`.lottie` + etkileşimli Durum Makinesi), Lottie JSON, H.264 MP4 / VP9 WebM, GIF, APNG, WebP, sprite sheet |

---

## Performans

**Windows 11, Python 3.12, NVIDIA GeForce RTX 4060 Ti** üzerinde fiziksel olarak ölçüldü (`UIFORGE_MCP_GPU=cpu|wgpu|auto`; zorunlu GPU bağımlılığı yoktur):

| İş Yükü | CPU (OpenCV SIMD) | WebGPU (`wgpu` Vulkan) | Hibrit `auto` (CUDA + WebGPU) |
| --- | ---: | ---: | ---: |
| `512×512` piksel altı kenar uzaklığı (`distance_field`) | 19.8 ms | 18.9 ms *(CPU SIMD)* | 19.4 ms *(CPU SIMD)* |
| `512×512` prosedürel shader (`fbm` + `ridged` + `voronoi`) | 172 ms | **6.6 ms** (26×) | **1.0 ms** (170× CUDA) |
| `512×512` Cook-Torrance GGX PBR + Studio IBL | 232 ms | **62 ms** (3.7×) | **60 ms** (3.9×) |
| 18 Cook-Torrance PBR kartı (`1200×800`, soğuk / cache) | 711 ms / **9.8 ms** | 691 ms / **8.2 ms** | 652 ms / **8.5 ms** |
| 21 kare `1280×720` HUD sprite sheet | 4.23 sn | 4.06 sn | **2.95 sn** (1.4×) |

<sub>Donanım GPU ölçümleri NVIDIA RTX 4060 Ti üzerinde alındı; sprite sheet satırı daha eski bir derlemeden. AMD, Intel ve Apple Silicon (Metal) taşınabilir WGSL (`wgpu-py`) ile hedeflenir — bkz. [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md).</sub>

---

## Belgeler ve Lisans

- **[`docs/SHOWCASES.md`](docs/SHOWCASES.md)** — Studio UI, PBR, HUD, animasyon ve 121 aracın tam galerisi
- **[`configs/README.md`](configs/README.md)** — 9+ yapay zekâ istemcisi için çoklu mod ve MCP yapılandırmaları
- **[`docs/GUIDE.md`](docs/GUIDE.md)** — Tüm özellik, materyal ve motor kullanım kılavuzu
- **[`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md)** — Doğrulanmış işletim sistemi, motor, GPU ve istemci matrisi
- **[`skill/uiforge-mcp/SKILL.md`](skill/uiforge-mcp/SKILL.md)** · **[`llms.txt`](llms.txt)** — Sağlayıcıdan bağımsız AI tasarım kılavuzu ve dizin
- **[`SECURITY.md`](SECURITY.md)** · **[`CONTRIBUTING.md`](CONTRIBUTING.md)** · **[`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)** · **[`CHANGELOG.md`](CHANGELOG.md)**

[MIT Lisansı](LICENSE) — ticari kullanım dahil tamamen serbesttir (gömülü 11 font SIL OFL-1.1 lisanslıdır). UIForge ile ürettiğin her şey senindir.
