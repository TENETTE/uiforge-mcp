# Stil, katman, ışık ve shader

## Stil ailesi: stilize mi, gerçekçi mi

| | Stilize (Roblox, cartoon, arcade) | Gerçekçi (yarış, simülasyon, AAA) |
| --- | --- | --- |
| Renk | canlı, çok renkli | nötr koyu zemin + tek vurgu; renk yalnızca anlam taşır (kırmızı = limit, yeşil = iyi) |
| Kenar | kalın kontur (3-5 px), büyük radius | 1-1.5 px çizgi, küçük radius (2-8) ya da keskin köşe |
| Efekt | belirgin glow, kalın gölge, parlama şeridi | çok yumuşak geniş gölge; glow yalnızca ışık yayan şeyde (LED, ibre) |
| Yazı | iri, konturlu, eğlenceli | dar grotesk; küçük aralıklı BÜYÜK HARF etiket + iri rakam |
| Yüzey | düz renk + gradient | koyu cam, karbon, fırçalı metal |
| Hareket | taşma, zıplama, squash / stretch | kısa, taşmasız; opaklık + 8-20 px kayma |

Kullanıcı bir oyunu örnek verdiyse o oyunun arayüzünü birebir kopyalama (logo, isim, aynı yerleşim olmaz); tasarım dilini al (oranlar, tipografi disiplini, renk kullanımı) ve özgün bir düzen kur.

### Gerçekçi tarz kuralları

1. **Palet:** zemin `#07080a`-`#14171c`, yazı `#f2f4f7`, soluk yazı `#8b929c`, çizgi `#ffffff@0.14`, tek vurgu (ör. `#ff3b30`). Amber, yeşil, mavi, mor yalnızca veri için.
2. **Cam panel:** koyu, %85 opak dikey gradient (`#171a20d9` → `#0b0d10d9`), 1 px gradient kontur (üstte `#ffffff@0.26`, altta `#ffffff@0.05`), gölge blur 24-28, dy 12, alfa 0.5, radius 6-8. Arkası gerçekten görünüyorsa `backdrop_blur` ya da `glass`.
3. **Tipografi:** etiket Barlow Condensed 600, 14-17 px, büyük harf, `letter_spacing` 2-3, soluk renk. Değer Barlow Condensed 700 italik, etiketin 2.5-8 katı. Süre ve skor JetBrains Mono ya da `features: ["tnum"]` (rakamlar zıplamaz).
4. **Eğim:** hız hissi için `skew` 10-14; bütün eğik parçalarda aynı açı, içindeki yazı italik.
5. **Malzeme:** karbon `{"type":"carbon","color":"#3b4048","color2":"#111317","size":4}`; fırçalı metal `{"type":"brushed","color":"#b9c0c8","color2":"#6d747d","amount":0.7}`; torna metal `{"type":"conic","stops":["#eef1f4","#646b75","#f7f9fa","#4c525a","#dfe4e9","#5c636d","#eef1f4"]}`. Dokuyu küçük alanlarda kullan.
6. **Işık:** LED, ibre ve dolu yay kendi renginde glow alır (alfa 0.5-0.75, blur 10-18). Panele ve yazıya glow verme.

### Gösterge (devir, hız, turbo, yakıt)

Açılar: 0 = saat 3 yönü, saat yönünde artar. Klasik kadran 135 → 405; değer açısı = `135 + 270 × oran`.

```json
[{"op":"add_ellipse","group":"dial","cx":220,"cy":220,"rx":206,
  "fill":{"type":"radial","stops":[[0,"#1c2026"],[0.72,"#0c0e11"],[1,"#050607"]]},
  "stroke":{"color":{"type":"linear","angle":70,"stops":["#7b838d","#1b1e23","#565d66"]},"width":6},
  "style":{"shadow":{"color":"#000000@0.65","blur":40,"dy":16},"inner_shadow":{"color":"#000000@0.9","blur":26,"dy":6}}},
 {"op":"add_arc","group":"dial","cx":220,"cy":220,"radius":186,"start_angle":135,"end_angle":405,"thickness":12,"color":"#ffffff@0.07"},
 {"op":"add_arc","group":"dial","cx":220,"cy":220,"radius":166,"start_angle":345,"end_angle":405,"thickness":5,"color":"#ff3b30"},
 {"op":"add_ticks","group":"dial","cx":220,"cy":220,"radius":176,"start_angle":135,"end_angle":405,
  "count":37,"major_every":4,"length":8,"width":1.5,"major_length":17,"major_width":3,
  "color":"#ffffff@0.42","major_color":"#f2f4f7","labels":["0","1","2","3","4","5","6","7","8","9"],
  "label_size":26,"label_font":"Barlow Condensed","label_weight":600,"label_italic":true,"label_color":"#d5dae1"},
 {"op":"add_arc","group":"value","cx":220,"cy":220,"radius":186,"start_angle":135,"end_angle":335,"thickness":12,
  "color":{"type":"conic","from":135,"to":405,"stops":[[0,"#dfe6ee"],[0.62,"#f2f4f7"],[0.76,"#ffb020"],[0.9,"#ff3b30"]]},
  "style":{"glow":{"color":"#ffb020@0.55","blur":18}}},
 {"op":"add_polygon","group":"needle","origin":[220,220],"rotation":335,
  "points":[[186,215.5],[388,218.8],[388,221.2],[186,224.5]],
  "fill":{"type":"linear","angle":90,"stops":["#ff6a60","#ff3b30","#b3170f"]},
  "style":{"glow":{"color":"#ff3b30@0.75","blur":14},"shadow":{"color":"#000000@0.7","blur":8,"dy":5}}},
 {"op":"add_ellipse","group":"hub","cx":220,"cy":220,"rx":22,
  "fill":{"type":"conic","stops":["#e6eaef","#5a616b","#f4f6f8","#474d55","#cfd5dc","#5a616b","#e6eaef"]},
  "stroke":{"color":"#000000@0.7","width":1.5}}]
```
Canvas 440 × 460. İbre sağa bakan ince bir çokgendir, `origin` göbektir, `rotation` değer açısıdır. `count` = büyük aralık × ara bölme + 1 (9 × 4 + 1 = 37). Parçalara ayrı `group` ver: motorda ibre ve yay ayrı oynar. Segmentli LED sırası için `add_arc` + `dash` + `cap: "butt"`: önce sönük tam sıra, üstüne daha kısa parlak sıra.

## Katmanlar: kat kat çalış

Bitmiş görüntüyü tek hamlede çizme; ressam gibi geçişlerle kur. Her geçiş bir katmandır (`create_layer`): opaklığı ayarlanır, gizlenip karşılaştırılır, ayrı dışa aktarılır.

Tipik yığın (alttan üste): `ground` (bulanık zemin gölgesi) → `body` (ana şekil, sade renk) → `shade` (`clip: true`, `blend: "multiply"`, koyu yumuşak şekiller) → `light` (`clip: true`, `"screen"` ya da `"overlay"`, parlaklık ve yansıma) → `detail` (çerçeve, süs; katman stiliyle tek parça) → `label` (yazı).

- `clip: true` katman yalnızca altındaki katmanın pikselleri üstünde görünür; serbest çiz, kırpma halleder.
- Katman stili katmandaki her şeyi tek şekil sayar: ortak kontur, ortak gölge. Aynı efekti eleman eleman tekrarlama.
- Yeni eleman en son oluşturulan katmana gider; başka katman için `layer: "ad"`, taşımak için `set_layer`, sıra için `update_layer(position=...)`.
- Bir geçişin işe yarayıp yaramadığını `update_layer(visible=false)` ya da `preview(layers=[...])` ile karşılaştır.

## Işık, gölge ve efektler

Önce ışık yönünü seç ve bütün kitte aynı tut (alışılmış olan sol üst: `angle: 225`; 0 = sağ, 90 = alt, 180 = sol, 270 = üst).

- **`pbr` ve `light`:** `style.pbr` gerçek lineer-HDR Cook-Torrance GGX + perspektif HDR stüdyo yansıması + ACES ton eşleme uygular (`metallic`, `roughness`, `clearcoat`, `ior`, `anisotropy`, `brush_angle`, `sss`, `emissive`, `profile: "round" | "chamfer" | "machined" | "dome" | "facet" | "engraved"`, `crown`, `studio: "bright" | "warm" | "dark"`, `shine`). Stilize hızlı kabartma için `light` (`profile`, `gloss`, `env`, `fresnel`, `shine`). `bevel` yalnızca ince üst-alt çizgidir.
- **İki kademeli gölge:** `shadow` listesi: yakın keskin (blur 3-5, dy 2-3, alfa 0.5) + uzak yumuşak (blur 18-30, dy 8-14, alfa 0.3-0.5).
- **Çoklu kontur:** `stroke` liste olabilir, `offset` boşluk bırakır. Tek kenar için `sides: ["bottom"]` (sekme alt çizgisi, ayraç).
- **Cam:** `backdrop_blur` arkadakini buzlu yapar; `glass` (refraction, depth, dispersion, frost, light) SDF mercek eğrisiyle arkadakini büker ve kenarına Fresnel parlaması verir. Hafif beyaz dolgu (`#ffffff@0.06-0.12`), ince açık kontur, gölgede `knockout: true`.
- **Bulanıklık:** `blur` bütün elemanı yumuşatır; `{"radius", "angle", "start", "end"}` ile kademeli bulanıklık (keskinden yumuşağa). `feather` yalnızca kenarı yumuşatır (yumuşak ışık lekesi, sis, ışık hüzmesi).
- **Doku ve gren:** `noise` (sayı ya da `{mode: mono | duo | multi, amount, size}`) film / baskı hissi; düz sayı koyu zeminde kendiliğinden incelir, nesne biçimi miktarı aynen uygular; `texture` kenarları pürüzlendirir (yıpranmış, damga, yırtık); `clouds`, `hex`, `carbon`, `brushed` dolguları; kendi görselin `{"type":"image","path":...,"fit":"tile"}`. Dokuyu düşük alfayla, tercihen clip katmanında kullan.
- **Serbest gradient:** `{"type":"mesh","points":[[0,0,"#7c3aed"],[1,0.2,"$accent"],[0.5,1,"#0b1020"]]}` modern, yumuşak zeminler için.
- **Arkayı bozan efekt:** `style={"fill":"none","backdrop_shader":{"code":"..."}}` elemanın altında çizileni `tex_r/g/b(u, v)` ile okur: su, ısı dalgası, büyüteç, CRT.
- **Maske:** `mask` elemanı gradient ile söndürür (yalnızca alfa önemli); `mask_mode: "luminance"` parlaklığı kullanır. Bir elemanı başka bir şekle kırpmak için `clip`, parlaklığa göre kırpmak için `clip_mode: "luminance"`.
- **Hazır materyal (39 adet, Cook-Torrance GGX PBR):** `style: {"material": "gold"}` ya da `{"material": {"name": "wood", "color": "$primary", "scale": 1.5, "seed": 3, "shine": 0.5}}`. Metaller: gold, silver, chrome, bronze, copper, steel, iron, radial_metal, hammered_gold, rust; taş/mücevher: stone, runic_stone, marble, obsidian, jade, gem, ruby, emerald, lava, ice; organik/zanaat: wood, leather (dikişli), paper, aged_parchment, fabric, carbon_twill, wax_seal, enamel; modern/sci-fi: glass, liquid_glass, hologram, energy_shield, foil_holographic, neon, plastic, candy_gloss, clay_3d, rubber, jelly. `pbr` anahtarlarıyla parlaklık/pürüzlülük/stüdyo ışığı ezilebilir; `lava`, `jelly`, `hologram`, `runic_stone`, `energy_shield`, `foil_holographic` `style.material.t` ile, parlama şeridi `style.material.shine` ile canlanır.
- **Kendi materyalin:** kitte tekrar eden yüzeyi bir kez tanımla: `set_theme(materials={"dark_oak": {"material": "wood", "color": "#4a2c18", "scale": 2, "light": {...}}})` (hazırdan türet) ya da `{"fill": {"type": "shader", "code": "...", "params": {"c": "$primary", "t": 0}}, "light": {...}, "noise": 0.04}` (sıfırdan). Sonra her yerde `{"material": "dark_oak"}`; `{"name": ..., "color": ..., "scale": ..., "t": ...}` shader'ın `c`, `sc`, `t` parametrelerine gider. Shader yazımı için "Shader dolgusu".
- **Renk:** `adjust` yeniden çizmeden düzeltir (brightness, contrast, saturation, exposure, temperature, shadows, highlights, hue, tint). Hover `brightness: 0.08`, disabled `saturation: -0.8`. Uzak renkler arası gradient için `"space": "oklab"` (gri-çamur geçişi olmaz).
- **Dolgu yığını:** `fill` liste olabilir (alttan üste); her katmana ayrı `blend` verilebilir (gradient + `overlay` ile parlaklık).
- **Karışım modu:** gölge `multiply`, ışık `screen` (yumuşak) ya da `add` (neon, enerji), canlandırmak için `overlay` / `soft-light`.

Efektleri az kullan: bir asset'te glow ya da kalın gölgeden biri baskın olsun. Her şeye glow verince hiçbir şey öne çıkmaz.

**Örnek: cam küre** (canvas 240 × 240):
```json
[{"op":"create_layer","name":"ground"},
 {"op":"add_ellipse","cx":120,"cy":214,"rx":74,"ry":12,"fill":"#000000@0.55","style":{"blur":14}},
 {"op":"create_layer","name":"body"},
 {"op":"add_ellipse","cx":120,"cy":116,"rx":80,
  "fill":{"type":"radial","cx":0.42,"cy":0.38,"r":0.7,"space":"oklab","stops":[[0,"#ff5b6e"],[0.55,"#c81e3a"],[1,"#5c0a1c"]]}},
 {"op":"create_layer","name":"shade","clip":true,"blend":"multiply"},
 {"op":"add_ellipse","cx":120,"cy":116,"rx":82,
  "fill":{"type":"radial","cx":0.3,"cy":0.28,"r":0.98,"stops":[[0,"#3b0613@0"],[0.42,"#3b0613@0"],[1,"#22030b@0.92"]]}},
 {"op":"add_ellipse","cx":120,"cy":196,"rx":70,"ry":26,"fill":"#2a0410@0.7","style":{"blur":22}},
 {"op":"create_layer","name":"light","clip":true,"blend":"screen"},
 {"op":"add_ellipse","cx":92,"cy":84,"rx":52,"ry":40,"rotation":-28,"fill":"#ffd9de@0.55","style":{"blur":26}},
 {"op":"add_ellipse","cx":88,"cy":76,"rx":22,"ry":11,"rotation":-32,"fill":"#ffffff@0.95","style":{"blur":3}},
 {"op":"create_layer","name":"ring","style":{"light":{"angle":225,"size":5,"depth":1.4,"gloss":0.8},
  "stroke":{"color":"#2b1c05","width":1.5,"align":"outside"},"shadow":{"color":"#000000@0.6","blur":10,"dy":5}}},
 {"op":"add_arc","cx":120,"cy":116,"radius":86,"start_angle":0,"end_angle":360,"thickness":13,
  "color":{"type":"conic","from":200,"space":"oklab","stops":["#f6d98a","#a9781c","#ffe9a8","#8a5e12","#e9c463","#9a6c18","#f6d98a"]}}]
```
Biçim okunmuyorsa kontrastı artır; her yer parlıyorsa ışık lekelerini küçült.

### Derinlik veren sıra

Düz tek dikdörtgen "programcı işi" görünür. Bir yüzey alttan üste: gövde (hafif dikey gradient + gölge) → kenar (`stroke`, varsayılan içte) → iç ışık (`bevel` ya da `inner_glow`) → parlama (üst yarıda beyazdan saydama gradient, gövdeye `clip`) → isteğe bağlı doku (alfa 0.04-0.08) → içerik (ikon, yazı, hafif gölge) → vurgu (ince çizgi, köşe işareti, küçük glow).

## Shader dolgusu

Hazır dolgular yetmiyorsa formülü kendin yaz: `{"type":"shader","code":"...","params":{...}}` (ayrıntı: `guide("shader")`). Renkleri `params` içine koy (`"c": "$primary"` → kodda `c_r, c_g, c_b`), kenarları `smoothstep` ile yumuşat, hareket için `t` parametresini `style.fill.params.t` ile canlandır. Önce küçük canvas'ta dene; fbm'de 4-5 oktav çoğu zaman yeter. Shader'ı clip katmanında `overlay` ile kullanmak (çizik, kir, parlama) çoğu zaman tek başına kullanmaktan iyi sonuç verir. SVG, PDF ve web çıktısında shader resim olarak gider.
