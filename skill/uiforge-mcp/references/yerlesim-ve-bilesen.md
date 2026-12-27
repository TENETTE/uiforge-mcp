# Yerleşim, bileşen, şekil, yazı ve tarifler

## Yerleşim

- **Canlı otomatik yerleşim:** `arrange_elements(mode="row" | "column" | "grid", ids=[...], container="çerçeve", padding=..., gap=..., hug=true, live=true)`. Yerleşim çerçeveye kaydedilir ve her değişiklikte yeniden uygulanır: yazı uzayınca buton büyür, eleman eklenince liste yeniden dizilir. Çok parçalı bir öğeyi tek parça taşımak için `ids` içine `"group:ad"`.
- **Boyut kuralları:** çocuğa `update_element(id, {"layout_size": {"width": "fill", "min_width": 120, "max_width": 320}})`; ızgarada büyük kart için `{"span": [2, 1]}`; yerleşimden çıkarmak için `{"absolute": true}`. Sığmayan öğeler alt satıra geçsin: `wrap=true`.
- **Tek seferlik hizalama:** `align_elements(align=..., distribute=...)`; elle tahmin etme.
- **Farklı ekranlar:** parçaları ekran kenarına `set_pin` ile sabitle (sol / orta / sağ / esnet / oranla), `preview_resolutions` ile 16:9, 21:9, telefon hallerine bak, `resize_canvas` ile başka boyuta uyarla. Çentik ve TV kenarı için `update_canvas(safe_area=...)`; `review_canvas` taşanları söyler.
- **Odak sırası:** gamepad / klavye ile gezilecek ekranlarda `update_canvas(focus_order=[...])`.

## Bileşenler, durumlar ve veri

- **Bileşen:** tekrar eden parçayı (slot çerçevesi, tuş, madalya, buton) kendi canvas'ında bir kez çiz, başka yerlere `add_instance(source=...)` ile koy. Kaynak değişince bütün kopyalar değişir ve her boyutta keskin kalır.
- **Durumlar:** tek canvas bütün durumları taşır: `set_state("btn", "hover", "face", {"style": {"glow": {...}}})`. Ad olarak hover, pressed, disabled, selected, focused (gamepad) kullan; motor ve web çıktısı bunları tanır. `preview(state=...)` ile bak.
- **Varyantlar:** boyut / ton gibi seçenekler için `prop=değer` adlı durumlar (`set_state("btn", "size=large", ...)`), kullanırken `add_instance(variant={"size": "large", "tone": "danger"})`. İsteğe bağlı parçalar `hide=["icon"]` / `show=[...]`; değişen içerik için kaynakta bir yer tutucu çiz ve `slots={"icon": "gem"}` ile başka canvas'ı içine yerleştir.
- **Veri ve canlı bağlama:** yazıda `{yer_tutucu}` ve dinamik özellikler için `set_binding(canvas, data={"hp": 75, "max_hp": 100}, target="hp_bar", property="width", expr="clamp(hp / max_hp, 0, 1) * 240")`. Farklı değerleri `preview(canvas, data={"hp": 15})` ile dene; Web/React ve motor controller'larına otomatik aktarılır. Şablondan onlarca kart üretmek için `generate_from_template(template, rows)`. Dil tabloları `set_strings`; her çıktı `language` alır.
- **Canlı izleme:** Kullanıcı çizimi tarayıcıda canlı görmek isterse `live_preview("start")` yerel (`127.0.0.1`) otomatik yenilenen önizleme stüdyosu açar.

- **Grafik ve tablo:** `add_chart(kind="line" | "area" | "bar" | "donut" | "spark")` ve `add_table` ekseni, etiketi ve hizayı gerçek veriden hesaplar; veri uydurma. `data`: `[12, 18]` ya da `[{"name": "2026", "values": [..], "color": "$accent"}]`, `labels`: değer başına bir tane, `title`: üst başlık (donut'ta ortadaki yazı). Tabloda `columns`: `["Şube", {"title": "Ciro", "align": "right", "width": 90}]`, hücre: `"₺62.480"` ya da `{"text": "%96", "color": "$danger"}`; "₺62.480" gibi sayı sütunları kendiliğinden sağa yaslanır.
- **Dairesel yerleşim:** `sin` / `cos` **derece** alır (0 = sağ, saat yönü): `{"op":"repeat","count":8,"as":"i","do":[{"op":"add_ellipse","cx":"400 + cos(i*45 - 90)*160","cy":"300 + sin(i*45 - 90)*160","rx":20,"ry":20}]}`.
- **Canlı liste:** `add_scroll(bind="canta")` satırları `set_binding(data={"canta": [...]})` içinden alır; web'de veri değişince liste yenilenir.
- **İç içe grup:** `group: "panel/baslik"` hem kendi başına hem `panel` ile birlikte seçilir; `transform_elements(group="panel", scale=..., rotate=...)` hepsini tek parça büyütür / döndürür.
- **Telefon sürümü:** `duplicate_canvas` + `resize_canvas(kopya, 390, reflow=true)` satırları alta sarar, geniş parçaları doldurur; `add_chart`, `add_table` ve `add_rich_text` yeni genişliğe göre yeniden çizilir. Çizgi ve yazıları tek tek elle dizilmiş grafik / tablo yeniden çizilemez, telefon için bu üç aracı kullan. Sonucu `preview` ile kontrol et.
- **Var olan sayfa:** `import_html(dosya.html, canvas)` tarayıcının hesapladığı yerleşimi düzenlenebilir canvasa çevirir.

## Şekil gereçleri

- **Boolean (`boolean_elements`):** birleştir / çıkar / kesiştir / dışla; sonuç tek, gerçek bir vektör şekildir, kontur ve gölge kesilen kenarı izler. Çentikli panel, hilal, anahtar deliği, dişli için `erase` yerine bunu kullan; işlem sonradan `update_element(id, {"op": ...})` ile değişir.
- **Yol işlemleri (`path_ops`):** `offset` ile eşit iç / dış kopya (iç panel, eşit çerçeve), `outline_stroke` ile kontur ya da çizgiyi dolgulu şekle çevir, `flatten` ile her şeyi (yazı dahil) tek path yap, `simplify` ile nokta sayısını azalt.
- **Köşeler:** `radius` (tek ya da dört köşe), `corner: "cut"` (kesik, sci-fi), `smoothing: 0.6` (iOS tarzı yumuşak köşe). Çokgen ve path konturu varsayılan keskindir (`join: "miter"`); yumuşak için `"round"`.
- **Çizgiler:** `start_cap` / `end_cap` (arrow, triangle, circle, square, diamond, bar) bağlantı ve kaydırıcılar için; `taper`, `width_profile`, `wiggle` fırça ve el çizimi hissi için; `dash` kesikli.
- **Tekrar:** `duplicate_element` ile doğrusal (`count`, `dx`) ve dairesel dizi (`rotate`, `pivot`); simetrik parçanın ikinci yarısı için `flip_x` / `flip_y` (ışık yönü korunur); serpiştirme için `scatter`.
- **Görseller:** `add_image` ile `crop` (parçasını al), `cutout: true` (düz arka planı sil), `fit: "cover"` + `zoom` / `focus` (çerçeve içinde kaydır, yakınlaştır). Görseli herhangi bir şeklin içine koymak için şekle `fill: {"type": "image", "path": ..., "zoom", "focus"}` ver ya da `clip` kullan. Görseller alt-piksel hassasiyetle hareket eder.
- **Dışarıdan:** logo ya da ikon SVG'si `add_svg`; düz renkli bir çizim, logo ya da piksel sanatını düzenlenebilir vektöre `vectorize_image(path, colors=...)` çevirir (fotoğraf posterize olur).
- **Toplu değişiklik:** "maviyi mor yap", "fontu değiştir", "Play yerine Start yaz" gibi isteklerde `restyle(replace_colors=..., replace_fonts=..., replace_text=...)`; önce `dry_run=true`. Benzer elemanları bulmak için `find_elements(like=id)`.

## İkonlar

- **142 gömülü saf MIT vektör ikonu (`add_icon`, `uiforge://icons`):** Standart UI, navigasyon, medya, RPG, FPS, yarış, bilim kurgu ve mağaza ikonları için ham SVG uydurmak yerine önce `add_icon(name=...)` kullan — standart düzenlenebilir `path` olarak eklenir ve PBR materyal, kontur, glow ve animasyon destekler.
- Özel bir sembol gerekiyorsa 24 × 24 ızgarada `add_path` ile çiz ve `scale` ile büyüt; çizdikten sonra `preview(region=..., zoom=4)` ile yakından bak.
- Kullanıcının ikon SVG'si varsa `add_svg`; elinde yalnızca PNG varsa `vectorize_image`.
- Motor içinde renklendirilecek ikonları beyaz çiz (Unity `Image.color`, Roblox `ImageColor3`, Unreal `Tint`); setin tamamını tek dosyada vermek için `export_atlas`.

## Yazı

- `anchor: "center"` büyük harf yüksekliğine göre ortalar; butonda optik olarak tam ortada durur. Butonlarda `trim: true` kutuyu harflere sıkı oturtur.
- Taşmayı önle: `max_width` satır kırar, `max_lines` "..." ile keser (oyuncu ve eşya adı), `fit_width` boyu küçültür. Kutuyu %30 fazla yazıya göre tasarla.
- Tek satırda farklı biçim ya da ikon için `add_rich_text(spans=[{"text":"Hasar "},{"text":"+42","weight":700,"color":"$success"},{"icon":"sword"}])`. Yan yana eşit parçalarda yazılar aynı boyda kalsın diye `fit_group` ver.
- Rakamlar zıplamasın: skor, süre, sayaçta `features: ["tnum"]`. Küçük büyük harf için `case: "small-caps"` (font desteklemezse uyarı gelir).
- Türkçe büyük harf için `case: "tr-upper"` (i → İ doğru). Uzun metinde `list: "bullet" | "number"`, `paragraph_spacing`, `indent`. Eski fiyat `decoration: "strikethrough"`.
- Rozet ve amblemde `arc` (çember üstünde), serbest eğri için `path: {"d": ...}`. Yazıyı şekle çevirmek (logo, efektli başlık) için `path_ops(action="flatten")`.
- **Çok dilli:** her yazıya `lang` ver; Han karakterleri için şart (Japonca, Çince, Korece farklı çizilir). Arapça, İbranice, Hint yazıları, Tayca ve CJK şekillendirilir; fontta olmayan harf yedek fonttan gelir, hiçbir fontun çizemediği harf varsa export reddedilir. RTL ekranda yerleşimi de aynala (ilerleme yönü, geri oku). Renkli emoji renkli çizilir.
- Canlı yazıyı motora verirken (`export_screen`, `export_spec`) dönen motor notlarını kullanıcıya aktar (TextMeshPro Arapçayı şekillendirmez, Unreal'da Full Shaping gerekir).

## Tarifler

**Buton (sci-fi, kesik köşe)** — canvas 320 × 96:
```json
[{"op":"add_rect","id":"body","x":16,"y":14,"width":288,"height":60,"radius":14,"corner":"cut",
  "fill":{"type":"linear","angle":90,"stops":[[0,"#a78bfa"],[0.5,"#7c3aed"],[1,"#5b21b6"]]},
  "stroke":{"color":"#ddd6fe@0.9","width":2},
  "style":{"glow":{"color":"$primary@0.7","blur":22},"shadow":{"color":"#000@0.5","blur":10,"dy":6},"bevel":{"size":2}}},
 {"op":"add_rect","id":"shine","x":22,"y":18,"width":276,"height":24,"clip":"body",
  "fill":{"type":"linear","angle":90,"stops":[[0,"#ffffff@0.28"],[1,"#ffffff@0"]]}},
 {"op":"add_text","id":"label","text":"oyuna başla","x":160,"y":44,"anchor":"center","size":28,"color":"#ffffff",
  "style":{"use":"title","shadow":{"color":"#2e1065@0.9","blur":4,"dy":2}}}]
```
Durumlar `set_state` ile: hover gradient'i bir ton açar ve glow'u artırır; pressed gradient'i koyulaştırır, gölgeyi azaltır, gövde ve yazı 2 px aşağı iner; disabled gri-soluk dolgu, glow yok, yazı `opacity` 0.45.

**Cartoon / Roblox buton:** altta koyu "derinlik" rect'i, 10 px yukarıda açık gradient'li yüz, ikisinde kalın koyu `outside` kontur (4 px), üstte yarı saydam beyaz parlama şeridi, Bangers / Fredoka yazı + kalın koyu kontur + `shadow` blur 0, dy 4.

**Can / XP barı:** `track` (koyu, radius = yükseklik / 2, `inner_shadow`) + `fill` (aynı x, y, yükseklik; `clip: "track"`; yatay gradient; `bevel`). Yuvarlak uç clip'ten gelir, fill'e radius verme. Motorda dolgu ayrı oynayacaksa ikisini ayrı katman ya da canvas yap.

**Envanter slotu:** radial gradient'li koyu kare, ince altın ya da ana renk kontur, `inner_shadow`, ortada ikon için `slots` yer tutucusu, sağ altta `anchor: "bottom-right"` adet yazısı + koyu kontur. Nadirlik için yalnızca kontur ve glow rengi değişir (varyant).

**HUD mockup:** 1920 × 1080, koyu gradient zemin, parçalar güvenli alan içinde (kenarlardan ≥ 32 px) ve kenarlara `set_pin` ile sabit. `preview(background="game")` ile oyun sahnesi üstünde okunuyor mu bak.
