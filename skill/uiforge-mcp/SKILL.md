---
name: uiforge-mcp
description: uiforge-mcp server'ı ile oyun, masaüstü, mobil ve web arayüzü çizer, canlandırır, denetler ve dışa aktarır. Kullanıcı HUD, menü, buton, panel, bar, gösterge, envanter slotu, ikon, amblem, UI kiti veya bütün bir ekran tasarlamak; ekran görüntüsünden düzenlenebilir arayüz çıkarmak; ya da bir tasarımı Unity, Unreal, Godot, Roblox, WPF, Avalonia, WinUI, Qt, ImGui, React, HTML, SVG, PSD veya Lottie olarak vermek istediğinde kullan. Fotoğraf, illüstrasyon ve karakter çizimi için uygun değildir.
---

# uiforge-mcp ile arayüz tasarlamak

`uiforge-mcp` görsel üreten bir difüzyon modeli değildir: her piksel senin çağırdığın deterministik vektör şekil, yazı, PBR materyal, widget ve keyframe'lerden çizilir. Kalite, baştan doğru **kalite seviyesi + stil profili** seçmene, `batch` ile temiz kurmana ve `preview` + `review_canvas` ile gerçekten bakıp düzeltmene bağlıdır.

Tool'lar listede yoksa (`create_canvas`, `preview` görünmüyorsa) server bağlı değildir: kullanıcıya `uiforge-mcp setup <istemci> --write` ile bağlamasını söyle, çizmiş gibi davranma. İlk turda **25 ayrı şema okumak yerine** tek çağrıda `uiforge://cheatsheet` kaynağını oku (istemcin kaynak okuyamıyorsa `guide("cheatsheet")`) (tüm parametre imzaları, widget boşlukları, `batch` `in`/`add_stack` yerleşimi ve export kuralları orada); malzeme seçerken `uiforge://materials` içindeki `text_safe` ve `finish` alanlarına bak. Detay için `guide(topic)` oku (`fills`, `shader`, `style`, `design`, `layers`, `geometry`, `text`, `reuse`, `review`, `animation`, `export`).

## 0. Doğru projede çalış

- Her proje klasörünün canvasları, teması, metin tabloları ve `exports/` klasörü ayrıdır; paralel projeler birbirini etkilemez. Klasörü sen seçmezsin, server açıldığı proje klasöründen bulur. Projeyle birlikte Git'e girmesi istenirse proje köküne boş bir `.uiforge/` klasörü aç.
- **İşe `list_canvases` ile başla:** `workspace` yolunun bu projeye ait olduğunu ve hangi canvasların zaten var olduğunu gör. Var olan canvası silip baştan çizme, düzenle.
- **Araçlarda `project` parametresi görünüyorsa** (sohbet uygulaması, uzak server) tek server birden çok projeye hizmet ediyordur: projenin kısa adını **her çağrıda** aynen ver (`project="kiyamet-site"`). Bir çağrıda unutursan o işlem ortak alana gider.
- Sonuçta `shared_canvases` listesi gelirse bunlar proje ayrımından önceki ortak canvaslardır. Yalnızca bu projeye ait olduğunu bildiğin canvası `duplicate_canvas("shared:<id>", "<id>")` ile getir; emin değilsen kullanıcıya sor.
- Aynı projede başka bir oturum da çalışıyor olabilir: değişiklikler kaybolmaz ama canvas sen bakmıyorken değişebilir. Tanımadığın eleman görürsen silme. Başka oturum canvası değiştirdiyse `undo` geçmişin sıfırlanır; riskli işten önce `canvas_version("save")` kullan.
- Motor projesine yazarken `out_dir` / `path` için mutlak yol ver; göreli yol workspace'in `exports/` klasörüne gider.

## Hazır parçalar başlangıçtır, sınır değildir

Listede olmayan bir görünüm gerekiyorsa en yakın hazır parçaya razı olma, kendin kur:

- **Çizim dili (`batch`):** `{"op":"let","g":16}`, `{"op":"repeat","count":5,"as":"i","do":[...]}` ya da `"over": [satırlar]`, her işlemde `"when"`, her sayıda ifade: `"x":"panel.right + g"`, `"y":"prev.bottom + 8"`, `"width":"50% - g"`. Koordinatları elle hesaplama. Bir işleme `"canvas"` verip birden çok ekranı tek çağrıda kur. Ayrıntı: `guide("program")`.
- **Kendi parçan (`define`):** iki kereden fazla kullanacağın her şeyi `component` yap; kutusuna göre yeniden akar. `frame`, `style` ve `icon` (SVG klasörü dahil) da tanımlanır ve hazır olanla aynı şekilde kullanılır.
- **Hazır parçayı aç:** `batch(..., explain=true)` onu oluşturan sade işlemleri döndürür; değiştir, `define` ile kendi parçan yap.
- **Bütün parçaları birden değiştir:** butonlar temanın `button` stilini, slot / kart / ikincil butonlar `panel` stilini (varsa `slot`, `card`, `tab`) izler. Görünümü parça parça değil bu stillerden kur.
- **Uyarıları oku:** yanlış yazılan ad artık `warnings` / `ignored_arguments` içinde doğru yazımıyla döner; o özellik uygulanmamıştır, düzelt.
- **Tema projeye aittir:** aynı projede açık bir pano ile koyu bir HUD çiziyorsan ikinci temayı `set_theme` ile değiştirme (ilk ekran da değişir); `modes` ile iki mod tanımlayıp canvas başına `update_canvas(mode=...)` seç ya da ayrı proje kullan.
- Bu belgedeki sayılar ve "en fazla" kuralları iyi varsayılanlardır. Kullanıcı ya da tasarım fikri gerektiriyorsa bilerek boz ve nedenini bir cümleyle söyle; `review_canvas(ignore=["contrast:filigran"])` o tercihi bir daha önüne getirmez.

## 1. Kalite ve Stil Seçimi (İlk Karar)

Her tasarım AAA veya aşırı süslü **olmamalıdır**! Kullanıcının hedefine göre önce `set_theme(style_preset=..., quality=...)` çağır; hiçbiri uymuyorsa `define(kind="style")` ile kendi stilini tanımla (veya tek canvas için `update_canvas(quality=..., style_preset=...)`):

| Kullanıcı İsteği | `style_preset` | `quality` | Gerçek Motor Etkisi |
| --- | --- | --- | --- |
| Çocuk oyunu, eğitim uygulaması, sade prototip | `"kids"` | `"simple"` | Düz/temiz gölgeleme, 0 gren, sade çerçeve, 2× SS, yuvarlak şeker köşeler, `Fredoka` |
| Çizgi film, arcade, mobil casual | `"cartoon"` | `"standard"` | Kalın kontur, cel gölge, dengeli bevel, 3× SS, `Bangers`/`Fredoka` |
| Stilize RPG / indie oyun | `"stylized"` | `"standard"` | Dengeli PBR/bevel, çekirdek köşe süsleri, 3× SS |
| Minimal uygulama, sade web | `"minimal"` | `"standard"` | Düz temiz yüzey, 1 px ince çizgi, geniş yumuşak gölge, `Inter` |
| Web SaaS, C# WPF / Avalonia / Qt masaüstü uygulaması | `"web_saas"` | `"standard"` | Modern yüksek okunabilirlikli kartlar, `add_input`/`add_scroll`, `Inter` + `JetBrains Mono` |
| Bilim kurgu, taktik HUD, siberpunk | `"scifi"` | `"advanced"` | Tam Cook-Torrance PBR, kesik köşeli `scifi_hud`/`cyber_tech`, 4× SS |
| Karanlık fantastik / ortaçağ RPG | `"dark_fantasy"` | `"aaa"` | Maksimum kübik Bézier filigran (`royal_ornate`/`rpg_gold`), perçin, derin pah + kenar aşınması |
| Gerçekçi yarış, simülasyon | `"realistic"` | `"advanced"` | Karbon twill, radyal fırçalı metal, `Barlow Condensed` + `JetBrains Mono` |
| Fotogerçekçi vitrin / stüdyo PBR | `"photorealistic"` | `"aaa"` | En derin mikro-pürüzlülük, belirgin kenar aşınması, HDRI IBL (`environment`) |

> **Özel HDR / EXR Ortam Haritası:** Kullanıcının kendi sahne HDRI dosyası varsa `set_theme(environment={"env_map": "yol.hdr", "rotation": 45, "intensity": 1.2})` ver (`.hdr` ve `.exr` destekli). Tüm PBR materyaller tek seferde o sahne ışığını yansıtır.

## 2. Çalışma Sırası (Gereksiz Tool Çağrısı Yapmadan)

1. **Brief & Profil:** Hedef platformu (Unity / Unreal / Godot / Roblox / WPF / Avalonia / WinUI / Qt / ImGui / Web / React), ekran boyutunu ve doğru `style_preset` + `quality` seçimini belirle. Eksikse en fazla 2 soru sor.
2. **Tema:** Tek çağrıda `set_theme(style_preset=..., quality=...)` ile palet, sayı token'ları ve isimlendirilmiş stilleri başlat (kullanıcının `DESIGN.md` veya DTCG JSON'u varsa `tokens=...`, ekran görüntüsü varsa `import_screenshot(path=...)` kullan!).
3. **Canvas & Toplu Çizim:** Tek tek `add_*` yerine `batch` kullan ve elemanlara anlamlı `id` ver (15+ op'luk büyük `batch` otomatik kompakt özet + `frames`/`splits`/`warnings` döner). HUD mockupları için `background` boş bırakıp `preview_background` vererek hem şeffaf motor export'unu hem koyu web/önizleme arkaplanını koruyabilirsin!
   - **Sıfır-Matematik Layout (`add_split`, `add_grid`, `add_stack`):** `"in"` anahtarı yalnızca `batch` içinde geçerlidir; bu araçları tek başına çağırırken `x/y/width/height` ver.
     - Çok sütunlu ekranlar için `add_split(sizes=["27%", "1fr", "27%"], names=["left", "center", "right"], children=...)` kullan — oranlı bölgeleri hesaplayıp adıyla kaydeder!
     - 2B kart/envanter ızgaraları için `{"op": "add_grid", "cols": 2, "gap": 16, "in": "panel.inner_box", "children": [...]}` (`col_span` destekli).
     - Dikey/yatay akış için `{"op": "add_stack", "direction": "column", "gap": 12, "justify": "space-between", "in": "panel.inner_box", "children": [...]}` kullan: etiketli widget'ların 22 px üst boşluğunu otomatik bırakır, `"height": "fill"` / `"flex": 1` ile `add_scroll` kalan yüksekliği doldurur, `{"op": "spacer"}` sonraki butonları sağa iter!
   - **Oyun UI Kompozitleri (`$token` Miraslı + WCAG ≥ 5.2:1 Hazır):**
     - `add_button` (ikon, dar genişliğe uyumlu `no_l10n` keycap, otomatik hover/pressed/focused/disabled, izole grup)
     - `add_progress_bar` (track + clip'li canlı dolgu + etiket + düşük seviye renk binding'i; sayısal `bind_max` sabit tavan kabul edilir)
     - `add_gauge` (`radial`/`semi`/`segmented` AAA kadran + dar yarıçapta çakışmasız tick + konik yay + ibre + metal göbek + canlı `end_angle`/`rotation` binding'i)
     - `add_slot` (6 nadirlik rengi, yatay/kare düzen, `keycap` + `badge` + `sublabel`, metnin arkasında kalan canlı CSS/ColorRect cooldown dolgu/binding, eleman-kapsamlı `selected` toggle)
     - `add_tabs` (aktif sekme vurgulu, izole ekran linkli üst menü) ve `add_stat_card` (`compact=true` satır içi `subvalue` destekli hug pill, `{placeholder}` büyük-küçük harf korumalı)
   - `batch` içinde `boolean_elements` çağırırken `"operation"` (veya `"op_type"`) ve isteğe bağlı `"layer"` anahtarını kullan (`"op"` komut adıdır); donanım tuş başlıkları/seri kodları için `no_l10n: true` vererek `qa_screen(pseudo_long)` testinde yapay uzatmayı engelle!
   - İkon gerekiyorsa ham SVG uydurmak yerine önce gömülü 142 saf MIT vektör kütüphanesinden `add_icon(name=...)` kullan (`uiforge://icons`; mutlak `x/y` saklar).
   - Metin girişi, kaydırılabilir liste, sürgü, anahtar/onay kutusu veya açılır menü gerekiyorsa düz `rect` çizme; doğrudan `add_input`, `add_scroll` (`badge_color` temanın vurgu rengini miras alır), `add_slider`, `add_toggle` ve `add_dropdown` kullan (açık parşömen/açık zeminlerde dış etiket için `label_color` ver; `review_canvas` dış widget etiketlerinin WCAG kontrastını da denetler!).
   - FPS/yarış/VR diegetic kavisli HUD gerekiyorsa katmana `style={"perspective": {"rotate_y": 20, "rotate_x": -6, "visor_curve": 0}}` ver (`visor_curve: 0` web/React'ta canlı CSS 3D `perspective()` olarak çıkar; `export_pbr_maps` tüm 8 PBR kanalını aynı 3B perspektifle hizalar; `review_canvas` 3B perspektifli metinlerin WCAG kontrastını doğru ölçer!).
4. **Canlı Önizleme, MCP App & Combined Mode (isteğe bağlı):** Kullanıcı tarayıcıda canlı izlemek isterse `live_preview("start", canvas=...)`, doğrudan sohbet/yan panelde etkileşimli incelemek isterse `open_studio(canvas=...)` çağır. Kullanıcı kendi de aynı anda tam stüdyo editöründe düzenleme yapmak isterse `uiforge combined` (veya ayrı `uiforge ui`) ile çalışabilir.
5. **Tek Çağrıda QA (`qa_screen`) veya Bak + Denetle:** Tek çağrıda `qa_screen(canvas, test_data={...})` ile Normal + uç veri + renk körlüğü + `pseudo-long` (+%100 taşma) + WCAG özetini tek görselde gör (veya ayrı `preview` + `review_canvas`). Riskli revizyonlardan önce `canvas_version("save", "v1")` ve sonra `visual_diff` kullan!
6. **Durumlar, Veri Bağlama & Çalışan Etkileşim:** Hover/press/selected/disabled için `set_state`, dinamik metin/bar/yay için `set_binding` (`format_num`, `concat`, `upper`, `lower`, `pct`, `where`, `clamp`, `lerp` + `$token`/`@alpha` otomatik çözülür), animasyon için `create_animation` + `set_keyframes`, çalışan buton/sıfırlama aksiyonları için `set_interaction` (`set_data`, `reset_data`, eleman-kapsamlı `toggle_state`, `navigate`, `overlay`, `back`).
7. **Doğru Çıktı ile Teslim:** Çok ekranlı teslim için tek çağrıda `export_project(canvases, engine="godot"|"unity"|"web"|"react")` (tekilleştirilmiş ortak `fonts/`, `tokens/` + `.tscn`'ye otomatik bağlı `*_controller.gd` + `UIManager.gd` / `UiScreenRouter.cs` / Tailwind v4 Vite `App.tsx`), kompakt tek dosya HTML için `export_web(..., single_file=True)` (büyük PBR panellerde otomatik WebP sıkıştırma) veya hemen `npm run dev` ile açılan Tailwind v4 React starter için `export_react(..., css="tailwind", typescript=True, scaffold=True)`.

## Ayrıntı dosyaları

Yalnızca işin gerektirdiğini oku:

| İş | Dosya |
| --- | --- |
| Stilize / gerçekçi görünüm, katman, ışık, gölge, materyal, gösterge kadranı, shader | `references/stil-ve-isik.md` |
| Canlı yerleşim, bileşen, durum, varyant, veri bağlama, grafik / tablo, karışık yazı, boolean / path, ikon, tarifler | `references/yerlesim-ve-bilesen.md` |
| Keyframe, ease, süre, animasyon çıktısı, tıklama / hover kuralları | `references/animasyon-ve-etkilesim.md` |
| Hangi export, Unity / Unreal / Godot / Roblox adımları, 9-slice | `references/cikti.md` |

## Tema ve tasarım sistemi

```json
{
  "colors": {"bg": "#0b0a12", "surface": "#1b1830", "primary": "#8b5cf6", "accent": "#22d3ee",
             "text": "#f4f1ff", "muted": "#9a93b8", "danger": "#f43f5e", "gold": "#fbbf24"},
  "styles": {
    "panel": {"fill": "$surface@0.93", "stroke": {"color": "$primary@0.55", "width": 2},
              "shadow": {"color": "#000000@0.55", "blur": 24, "dy": 10},
              "inner_glow": {"color": "$primary@0.18", "blur": 18}},
    "title": {"font": "Rajdhani", "weight": 700, "size": 30, "fill": "$text", "case": "tr-upper", "letter_spacing": 2},
    "body":  {"font": "Inter", "weight": 500, "size": 15, "fill": "$muted"}
  },
  "numbers": {"radius-sm": 6, "radius-lg": 16, "space-md": 12, "stroke": 2}
}
```

- **Palet:** 1 zemin, 1-2 yüzey tonu, 1 ana renk, 1 vurgu, yazı + soluk yazı, durum renkleri (tehlike, başarı, altın). Daha fazlası dağınık görünür. Tek bir ana renkten başlıyorsan `make_palette(base, apply=true)` 50-950 tonlarını eşit algılanan açıklıkta kurar; yazı rengini sonuçtaki `text_on` listesine göre seç (her ton için okunabilirlik oranı orada).
- **Hep token:** her yerde `$token` ve stil adı kullan, tek tek hex yazma. Böylece `restyle`, modlar ve web çıktısındaki CSS değişkenleri çalışır; `review_canvas` elle yazılmış renkleri işaretler.
- **Modlar:** açık / koyu, takım renkleri ya da sezon teması gerekecekse baştan `set_theme(modes={"light": {...}}, mode=...)`. Bir canvas'a ayrı mod: `update_canvas(mode=...)`.
- **DESIGN.md:** AI tasarım ve kodlama araçlarıyla tasarım sistemini paylaşmak için `export_theme("design.md")`; gelen DESIGN.md'yi `set_theme(tokens=yol)` okur (renkler, yazı stilleri, köşe ve boşluk değerleri).
- **Sayı token'ları:** köşe yarıçapı, boşluk, kontur kalınlığı, yazı boyu için `numbers` ve `"$radius-lg"` (x / y konumu için değil). Hazır bir token dosyası verilirse (Tokens Studio, Penpot) `set_theme(tokens=...)`; geliştiriciye `export_theme("dtcg" | "css" | "uss" | "csharp" | "gdscript" | "luau")`.
- **Referans görsel:** kullanıcı ekran görüntüsü verdiyse `view_image(path)` ile bak ve dönen baskın renklerden temayı kur; tahmin etme.
- **Fontlar** (`list_fonts`): Inter (temiz, modern), Barlow Condensed (motorsport, gerçek italiği var), Bebas Neue (uzun başlık), Michroma (geniş gösterge yazısı), JetBrains Mono (sabit genişlikli rakam), Rajdhani / Orbitron (sci-fi), Cinzel (fantastik), Fredoka (yuvarlak, casual), Bangers (çizgi roman). Bir kitte en fazla 2 aile, 4-6 yazı boyu. Orbitron'da Ğ/ğ yok; tool uyarırsa fontu değiştir.

## Canvas boyutu ve kenar payı

- Gölge ve glow canvas kenarında kesilir: şeklin etrafında en az `blur × 1.5 + |dx, dy|` boşluk bırak. Bol yerli çiz, bitince `fit_canvas(padding=2)`.
- Koordinatları tam sayı ver; yarım piksel kenarı bulanıklaştırır.
- Tipik boyutlar (1x): ikon 64 / 128, envanter slotu 96, buton 280-360 × 80-110, 9-slice panel 192-256 kare, bar 360 × 64.
- Keskinlik için `scales: [1, 2]`; uygulama için `export_png(preset="ios" | "android" | "web")`. Roblox'ta görsel 1024 px'i geçmesin.

## Kontrol turu (her asset için)

Önce `review_canvas` ve her `warn` maddesini düzelt (bilerek yaptıysan nedenini söyle). `info` maddeleri tasarım hatalarıdır (neredeyse hizalı kenarlar, fazla çeşit radius / kontur / yazı boyu, token yerine elle renk); onları da toparla. Sonra `preview` resminde sırayla:

1. Kesilen gölge ya da glow (kenara yapışmış koyu bant) → canvas'ı büyüt ya da `fit_canvas`.
2. Yazı kutuya sığıyor ve ortada mı? Sonuçtaki `bbox_xywh`'yi gövdeyle karşılaştır.
3. Kontrast: küçük yazı 4.5:1, büyük kalın başlık 3:1. HUD için `background="game"`; gerekirse koyu kontur ya da gölge. Rengin gerçekte ne çıktığından emin değilsen `inspect_pixels`.
4. Hizalama ve boşluklar eşit mi? `align_elements`.
5. Detay: `preview(region=[x, y, w, h], zoom=4)` ile köşelere ve ince çizgilere bak; karıştıysa `show_ids=true`.
6. Yazı varsa `language="pseudo-long"` ve `"pseudo-rtl"` ile tekrar bak.
7. Erişilebilirlik: `preview(simulate="deuteranopia")` gibi renk körlüğü simülasyonlarıyla, anlam yalnızca renkle verilmiş mi?
8. Kit bitince `contact_sheet`: radius, kontur, ışık yönü ve renkler tutarlı mı?

9. Referans görsel varsa `compare_to(canvas, görsel)` ile ışık, renk ve yoğunluk farkını ölç; kopyalama, dili yakala.
10. Web ya da WPF teslim ediyorsan `verify_export(canvas, "web" | "wpf")` çıktıyı gerçekten çalıştırıp tasarımla karşılaştırır. Sonuçtaki `unsupported_bindings` listesini kullanıcıya söyle.
11. Kullanıcı Studio'da not bıraktıysa `get_notes()` ile oku, uygula, `resolve_note` ile kapat.

Bir şey beklediğin gibi çıkmadıysa `get_canvas(details=true)` ile gerçek değerlere bak, `undo` ile geri al.

## Sık yapılan hatalar

- Tema kurmadan çizmek; hex'i elle yazmak (token kullan).
- Önizlemeye bakmadan ya da `review_canvas` uyarılarını okumadan export etmek.
- İçeriği değişecek parçayı canlı yerleşim yerine elle konumlamak (yazı uzayınca bozulur).
- Her duruma ayrı canvas açmak (`set_state` ve varyant var).
- 9-slice asset'in ortasına yazı ya da gradient koymak; gölge için kenar payı bırakmamak.
- Her parçaya glow vermek; yazıyı zemine yakın tonda bırakmak.
- Gerçekçi tarzda stilize alışkanlıklar: kalın kontur, her yerde glow, büyük radius, 4-5 renk.
- İbreyi kadranla aynı gruba koymak ya da `origin` vermeden döndürmek.
- Hacmi tek gradient'le geçiştirmek; ışık yönünü parçadan parçaya değiştirmek.
- Aynı konturu ve gölgeyi her elemana ayrı ayrı vermek (katman stili kullan); gölge şekillerini elle tabana sığdırmak (clip katmanı kullan).
- Delik için zemin renginde şekil koymak (`boolean_elements` subtract kullan).
- Aynı şeyi elle tekrar çizmek (`duplicate_element`, `add_instance`, `flip_x`).
- Animasyonları yapıp ne zaman oynayacaklarını bağlamamak (`set_interaction`); web / React çıktısında her şey kendiliğinden oynar.
- Animasyonu film şeridine bakmadan export etmek; her şeye bounce / elastic vermek; motorun tween'leyebileceği basit hareketi sprite sheet'e gömmek.
- Karakter portresi, illüstrasyon, fotoğraf çizmeye çalışmak: bu aracın işi değil. Yer tutucu çerçeve çiz, görsel verilirse `add_image` ile yerleştir.
