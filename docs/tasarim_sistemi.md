# K-Antet tasarım sistemi — "Çizim masası" (ONAYLANDI 2026-11-29: kullanıcı maketleri, koyu temayı ve logo A'yı gördü, "Evet, başla")

Durum: 2026-11-29 taslak. Yön kullanıcı kararıdır (3 · Çizim masası; "sıradan olmasın, şık ve profesyonel olsun").
Bu belgedeki ayrıntılar (renk, yazı, bileşen) benim önerimdir ve maketle birlikte onaya sunulmuştur.
Maket: `tools/maket/cizim_masasi.py` → `artifacts/ui/maket/`. Logo adayları: `tools/maket/logo_adaylari.py` →
`artifacts/ui/logo/logo_karsilastirma.png`.

## 1. Fikir
Uygulama bir çizim masasıdır: açık yeşil-gri, ince ızgaralı masa kaplamasının üstünde beyaz paftalar. Mühendisin tanıdığı
teknik resim dili bilgiyi taşır, süs olarak kullanılmaz:
- **İmza öğesi (tek cesur yer):** Genel bakıştaki özet bir antet bloğu gibi çizilir: ortak çizgili hücreler, sol üstte küçük
  hücre etiketi, altında değer, kalın dış çerçeve.
- **Bulgular çizimde** revizyon bulutu ve numaralı delta üçgeni (△1, △2) ile işaretlenir; bulgu listesinde aynı numara.
- **Adımlar** (kod dönüşümü) ölçü zinciridir; **en sık hatalar** ölçü çizgisiyle gösterilir.
- Paftaların köşelerinde ince kesim işaretleri, menü kenarında cetvel çentikleri: ölçülü, yalnız bu iki yerde.
- Geri kalan her şey sakin: ince çizgiler, bol ama kontrollü beyaz alan, gölge yalnız pafta düzeyinde ve çok hafif.

## 2. Renk token'ları
| Token | Açık ("Kâğıt") | Koyu ("Mavi kopya") | Kullanım |
|---|---|---|---|
| `board` | `#E3EAE4` | `#0F2A44` | Masa zemini (ızgaralı) |
| `grid_minor` / `grid_major` | `#DAE2DC` / `#CDD7D0` | `#15355A` / `#1C426D` | 12 px ızgara, her 5'te belirgin |
| `rail` | `#F6F8F6` | `#0C2339` | Sol gezinme şeridi |
| `sheet` | `#FFFFFF` | `#132F4D` | Pafta (kart) |
| `sheet_line` | `#CAD2CD` | `#2B5079` | İnce kenar, ayırıcı |
| `frame` | `#26313F` | `#A9C8EA` | Antet ve tablo başlığı çerçeve mürekkebi |
| `ink` / `ink2` / `ink3` | `#17212E` / `#4A5563` / `#636D78` | `#E8F1FA` / `#B3C9E0` / `#86A2BF` | Metin: ana / ikincil / not |
| `primary` | `#1E3F8F` | `#2F6BE0` | Ana eylem (teknik kalem mavisi) |
| `select` / `select_line` / `select_text` | `#DCEFF6` / `#86C6DE` / `#1E3F8F` | `#1E4A74` / `#5B92C9` / `#FFFFFF` | Seçim ("fotoğraf-dışı mavi") |

Çizim kâğıdı her temada beyazdır; üzerindeki işaretler (bulut, delta) her temada açık tema seviye renkleriyle çizilir.

## 3. Hata seviyeleri — renk + simge + metin (renk körlüğünde de ayırt edilir)
| Seviye | Simge | Açık: yazı / zemin | Koyu: yazı / zemin |
|---|---|---|---|
| KRİTİK | ▲ dolu (revizyon deltası) | `#B8322A` / `#FBE7E4` | `#FF8F84` / `#3B1F2A` |
| MAJOR | ■ dolu kare | `#8A5600` / `#FBEFD8` | `#F2B864` / `#3A301C` |
| MINOR | ● dolu daire | `#38566E` / `#E5EDF3` | `#A3C8EA` / `#1B3756` |
| Doğrulanması gerekiyor | ◇ kesikli (hata sayılmaz) | `#6A3FA0` / `#F0EAF8` | `#CBAEF7` / `#2E2548` |
| Uygun | ✓ | `#2B7649` / `#E2F2E8` | `#86D9A8` / `#173B2D` |
| Uygulanamaz (dönüşüm) | × | `#5A6470` / `#ECEFEE` | `#B3BFCC` / `#22384F` |

## 4. Kontrast (WCAG oranı, hesaplandı 2026-11-29)
Açık: ink/pafta 16,24 · ink2/pafta 7,58 · ink3/pafta 5,26 (ray 4,93; **masa 4,30 → ink3 masa zemininde kullanılmaz**) ·
ink/masa 13,26 · beyaz/primary 9,71 · seçili yazı/seçim 8,19 · KRİTİK 5,00 · MAJOR 5,40 · MINOR 6,51 · Doğrulanacak 6,30 ·
Uygun 4,78 · Uygulanamaz 5,20 · KRİTİK/pafta 5,95.
Koyu: ink 11,93 · ink2 8,01 · ink3 5,15 · beyaz/primary 4,88 · seçili/seçim 9,18 · seviyeler 6,44–7,42.
Kural: bütün metin ≥ 4,5:1. Odak halkası: 2 px `primary`, 2 px boşlukla; her etkileşimli bileşende görünür.

## 5. Tipografi (pakete gömülür, OFL; kaynak `pymupdf-fonts`)
- **FiraGO** (Regular/Bold): arayüz. Türkçe karakterler tam. Boyutlar **pt** cinsinden (DPI ölçeğiyle büyür):
  sayfa başlığı 15 pt kalın · bölüm başlığı 11,5 pt kalın · gövde 9,75 pt · ikincil 8,75 pt · hücre etiketi 7,25 pt
  (antet dili: yalnız antet hücrelerinde büyük harf ve hafif aralık; başka hiçbir başlıkta büyük harf yok).
- **Fira Mono** (Regular/Bold): parça numarası, kod, malzeme, sayı değerleri. **Çizgili sıfır** (`zero` özelliği) açık:
  0/O ve 1/l/I ayrımı (v2 karakter ayrımı gereği). Qt bu özelliği yalnız `QTextLayout` yolunda uygular; bu yüzden kodlar
  tek bir bileşenle çizilir: `CodeLabel` (etiket) ve `CodeDelegate` (tablo hücresi). `QLabel`/`QPainter.drawText` ile
  kod yazılmaz (doğrulandı: hızlı çizim yolu özelliği yok sayıyor).
- Georgia (serif) kaldırılır: eski stil rakamları 0/O karıştırıyordu (CLAUDE.md "Yazı tipi" kuralı Faz 4'te güncellenir).

## 6. Aralık, köşe, gölge
- Aralık ölçeği 4 px tabanlı: 4 · 8 · 12 · 16 · 18 · 24 · 26. Masa kenar boşluğu: 1366'da 18, 1920'de 26.
- Köşe: pafta 0 (keskin, teknik) · düğme 6 · giriş 4 · rozet 3 · gezinme satırı 5 · logo karosu %20.
- Gölge: yalnız pafta; bulanıklık 14, kayma (0, 2), `rgba(30,50,40,.13)`. Sık güncellenen alanlarda gölge yok.

## 7. Bileşenler
Kabuk: `Rail` (cetvel çentikli gezinme; <1500 px'te 64 px simge şeridi, ipucu ve erişilebilir ad), `TopBar` (konum, sayfa
başlığı, sayfa eylemleri, kullanıcı baş harfi), `Board` (ızgaralı zemin). İçerik: `Sheet` (pafta; kesim işaretli ana
pafta ve düz pafta), `SheetHeader`, `TitleBlock` (antet biçimli özet), `FieldCell` (antet hücresi: etiket + değer,
kopyalanabilir), `Badge` (seviye), `ScaleBar` (cetvelli dağılım), `DimRow` (ölçü çizgisi çubuğu), `DimSteps` (ölçü zinciri
adımları), `CodeLabel`/`CodeDelegate`, `Drawing` (çizim + bulut + delta), segmentli araç düğmeleri (Sığdır · Genişliğe ·
%100), `FileRow`, `FindingCard`, boş durum (Faz 4'te: simge + ne yapılacağı + tek eylem düğmesi).
Durumlar: normal · üzerine gelme (kenar `ink3`) · basılı · odak (halka) · seçili (`select`) · devre dışı (%45 opaklık,
imleç yok) · yükleniyor (iskelet çizgileri, pafta içinde).

## 8. Ekran düzenleri (maketlerdeki gibi)
- **Genel bakış:** üstte antet özeti (TOPLAM PDF · UYGUN · HATALI · DOĞRULANACAK · KRİTİK · MAJOR · MINOR); altta sol
  "Sonuç dağılımı + En sık hata türleri", sağ "Düzeltme önceliği" (parça no eş aralıklı; satır → çizim).
- **Çizim inceleme:** dosyalar (parça no tam, seviye simgesi, bulgu sayısı) · çizim (araç çubuğu üstte, bulut + delta) ·
  bulgular (kartlar, kanıt görüntüsü kendi çerçevesinde, antet hücresi alanları, Dayanağı aç / Düzelt, çizimin antedi).
- **Kod dönüşümü:** ölçü zinciri adımları; solda antet ızgarası biçiminde sütun eşleme ve seçenekler, sağda önizleme.

## 9. Küçük ekran ve ölçek kuralları (Faz 0 dersleri)
- En küçük pencere 900×520; her sayfa kaydırma alanında; bileşen en küçük boyutunun altına ezilmez.
- 1366×768 (%100) yatay kaydırmasız; %125 (1093 px) hedef: yatay kaydırmasız (1.0.1'deki bilinen sınır kapanacak).
- Yazı pt, yükseklikler `sizeHint`; sabit piksel yükseklik yok (menü satırı ve logo hariç).
- Kabul kapısı: `tests/ui/test_layout_butunlugu.py` (1366×728 %100/%125, 1920×1080 %100/%125/%150).

## 10. Hareket
150–250 ms, ölçülü: sayfa geçişinde içerik 180 ms solma; bulguya yakınlaşma 220 ms; bildirim 200 ms. Ayarlardan
kapatılabilir; Windows'ta "Animasyon efektleri" kapalıysa kendiliğinden kapalı.

## 11. Logo — A · Antet köşesi (kullanıcı seçimi, 2026-11-29)
Paftanın iki köşesi (sağ alt: çerçevenin iki kenarı; sol üst: ince köşe işareti), sağ alt köşeye oturan beyaz antet
bloğu ve bloğun içinde yeşil onay: "antedi denetlenmiş pafta". Renkler: karo `#1E3F8F`, çizgi ve antet `#FFFFFF`, onay
`#1E9E5A`; tek renk `#17212E` (zeminsiz, antet yalnız dış çizgi).
- Küçük boy kuralı: 32 px altında köşe işareti ve hücre çizgisi yok, onay bloğun tamamını kullanır; hücre bölmesi 32 px'te,
  ikinci hücre 64 px'te.
- Tek geometri: `antet/ui_theme.logo_geometry` → `draw_logo` (uygulama, pencere, kenar çubuğu), `logo_svg` (SVG).
- Dosyalar (`tools/simge_uret.py` üretir): `antet/assets/K-Antet.svg` (ana), `K-Antet_tek_renk.svg/.png`, `K-Antet.ico`
  (16, 20, 24, 32, 40, 48, 64, 128, 256), `K-Antet.png`, `assets/logo/K-Antet_<boyut>.png`.
- Görev çubuğu: `gui._set_windows_app_id` (`SetCurrentProcessExplicitAppUserModelID`). "Hakkında" penceresi Faz 4'te.
- Değerlendirme notu: ilk A taslağı 16 px'te dağılıyordu; onay bloğun içine alındı ve küçük boyda ayrıntı kaldırıldı;
  256 px'te dengesizlik karşı köşe işaretiyle giderildi (`artifacts/ui/logo/secilen_A.png`).
