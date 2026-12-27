# Animasyon ve etkileşim

## Animasyon

Hazır animasyon yok: hangi özelliğin ne zaman, hangi değere, hangi ivmeyle gideceğini sen yazarsın. Keyframe'lenebilenler: `dx`, `dy`, `scale`, `scale_x`, `scale_y`, `rotation`, `opacity`, `motion` (yol boyunca), her sayısal özellik (`width`, `end_angle`, `dash_offset`...), stil yolları (`style.fill`, `style.glow.blur`, `style.fill.params.t`), adım adım değişenler (`text`, `visible`).

**Sıra:** statik hali bitir → `create_animation(ad, süre)` → `set_keyframes` (batch içinde) → `preview_animation` → düzelt → export. Bir canvas birden çok animasyon taşır: `appear`, `hover`, `press`, `idle`.

**Süre:** hover / press 0.10-0.18 sn; küçük parça girişi 0.2-0.3; panel / menü 0.3-0.45; ekran geçişi en fazla 0.6; boşta döngü 1.5-3 sn ve `loop: true`.

**Ease** (bir keyframe'in ease'i o keyframe'e varışı şekillendirir):
- Giren şey `-out` (`cubic-out`, `expo-out`), çıkan `-in`, yer değiştiren `-in-out`.
- Taşma `back-out`; doğal yaylanma `spring-out`. Stilize tarzda belirgin, gerçekçi tarzda yok ya da çok kısa.
- `elastic-out`, `bounce-out` yalnızca cartoon / arcade. Döngüler `sine-in-out`, sabit hızla dönen şeyler `linear`.

- Kendi yayın: `{"spring": {"stiffness": 180, "damping": 12}}`; `damping` azaldıkça daha uzun salınır.
- Şekil dönüşümü: bir path'in `d` özelliğini iki SVG yolu arasında keyframe'le (menü → çarpı, oynat → duraklat).

**Kurallar:**
- 1 ana hareket + en fazla 1-2 destek (opaklık, glow). Her şey aynı anda oynamaz.
- Sıralı giriş: grup hedefinde `stagger: 0.05-0.08`.
- Bir grubu tek parça gibi büyütmek / döndürmek için `target: "group:ad"` ve ortak `pivot`.
- Ölçek 0'dan başlamaz (0.5-0.85) ve opaklıkla birlikte gelir. Döngüde ilk ve son değer aynıdır.
- Kare kare görsel: animasyonlu GIF / APNG / WebP ya da `sheet: {"cols", "rows", "count"}` ile sprite sheet; `frame` özelliğini 0'dan kare sayısına keyframe'le (döngüye girer). Fotoğrafta yavaş kaydırma / yakınlaştırma için `zoom` ve `focus` keyframe'le.
- Yol boyunca hareket (HUD'a uçan coin, yörüngedeki ikon): `property: "motion"`, değerler 0 → 1, `path: {"d": "M 0 0 C ...", "rotate": true}`.
- Hareket canvas dışına taşıyorsa canvas'ta pay bırak.

**Film şeridini okumak:** kareler arası fark hep aynıysa hareket cansızdır; sona doğru küçülüyorsa ease-out çalışıyordur. Öğe bir karede aniden beliriyorsa keyframe zamanı ya da başlangıç değeri yanlıştır. Hızlı kısmı `times=[0, 0.05, 0.1, ...]` ile yakından örnekle; tek anı tam boy görmek için `preview(animation=..., time=...)`.

**Örnek: buton girişi + parlama geçişi** (butonun bütün parçaları `group: "btn"`; `shine` gövdeye clip'li, başlangıçta solda dışarıda):
```json
[{"op":"create_animation","name":"appear","duration":1.0},
 {"op":"set_keyframes","animation":"appear","target":"group:btn","property":"scale","pivot":[180,64],
  "keyframes":[[0,0.55],[0.28,1,"back-out"]]},
 {"op":"set_keyframes","animation":"appear","target":"group:btn","property":"opacity",
  "keyframes":[[0,0],[0.14,1,"quad-out"]]},
 {"op":"set_keyframes","animation":"appear","target":"shine","property":"dx",
  "keyframes":[[0.35,0],[0.85,400,"quad-in-out"]]}]
```

**Animasyon çıktısı:**
- Motorun kendisinin canlandırabildiği hareket (konum, ölçek, dönme, opaklık, renk): `format="json"` + parçalar için `export_layers`. JSON her ease'in Roblox ve DOTween adını verir; motor kodunu bu veriden yaz.
- Uygulama, web ve Lottie oynatıcıları: `format="lottie"`. Sade şekiller ve yazı gerçek vektör katman olur (her boyutta keskin, renk değişimi doğal animasyon); efektli parçalar resim olarak hareket eder; glow / şekil değişen parçalar kare kare gider. Sonuçtaki listelere bak; kare kare giden çoksa efekti sadeleştir.
- Motorun canlandıramadığı efektler (kırpılmış parlama, şekil değiştiren yay, dash akışı): `format="spritesheet"`, fps 12-24, kısa süre. Hızlı dönen ya da kayan şeylerde `motion_blur: 4-6`.
- Göstermek için `gif`; kalite ve saydamlık için `apng` / `webp`. Fragman, mağaza sayfası, sosyal medya için `mp4` (opak) ya da `webm` (saydam); döngüde `repeat` ile birkaç tur. ffmpeg gerekir; yoksa hata mesajı kurulumu söyler.

## Etkileşim (durum makinesi)

Animasyonlar ve durumlar tek başına sadece görünüştür; ne zaman oynayacaklarını `set_interaction(canvas, id, trigger, action, ...)` belirler. Kurallar `export_web` ve `export_react` çıktısında çalışır, `export_animation(format="json")` içinde motor kodu için listelenir.

- **id:** eleman, `"group:ad"` ya da `"canvas"` (load / key / end için).
- **trigger:** `load`, `hover`, `leave`, `press`, `release`, `click`, `key:Escape` gibi tuşlar, `end:<animasyon>` (zincirleme).
- **action:** `play` / `stop` (animasyon; bir kural oynatınca o animasyon kendiliğinden başlamaz), `set_state` / `clear_state` / `toggle_state` (`set_state` ile tanımlanmış görünüş: selected, open, muted...), `set_data` (`data={...}` ile canlı veri güncelleme), `reset_data` (varsayılan verilere sıfırlama), `navigate` / `overlay` (başka canvas), `back`, `url`. `delay` saniye.
- **Bütün buton tıklanır:** `add_button(id="oyna")` için `set_interaction(id="oyna", ...)` yaz; yazısı dahil hepsi çalışır (`oyna_bg` yazma).
- **Mantık:** `data` içinde `=` ile başlayan değer hesaplanır (`{"hp": "=max(hp - 10, 0)"}`), `when="altin >= 50"` koşuldur; `timer:2` ve `change:hp` tetikleyicileri zamana ve veriye tepki verir.
- **Tipik buton:** hover → play `hover_in`; leave → play `hover_out`; press → set_state `pressed`; release → clear_state `pressed`; click → navigate `settings`, delay 0.15; sıfırlama butonu → `reset_data`. Sekme / onay kutusu: click → toggle_state. Açılış: canvas load → play `intro`, `end:intro` → play `idle`.
- Tarayıcıda dene: `export_web` klasöründeki index.html. Motor çıktılarında (`export_screen` / `export_project`) kurallar ve binding'ler otomatik controller betiğine (`*_controller.gd`, `*Controller.cs`, `*.client.luau`) derlenir; özel motorlarda `export_animation(format="json")` içindeki `interactions` listesini kullan.
