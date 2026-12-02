<div align="center">

<img src="antet/assets/K-Antet.png" width="110" alt="K-Antet logosu">

# K-Antet

**Teknik resim PDF'lerinin antedini denetleyen, hatayı çizimin üzerinde gösteren<br>ve düzeltilmiş yeni PDF üreten çevrimdışı Windows uygulaması**

[![Sürüm](https://img.shields.io/github/v/release/smertgenc/K-Antet?label=s%C3%BCr%C3%BCm&color=1E3F8F)](../../releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-17212E)](#kurulum)
[![Python](https://img.shields.io/badge/python-3.12-2B7649)](#geliştirme)
[![Arayüz](https://img.shields.io/badge/aray%C3%BCz-PySide6%20(Qt%206)-4A5563)](#mimari)
[![Lisans](https://img.shields.io/badge/lisans-AGPL--3.0-B8322A)](LICENSE)

[Özellikler](#özellikler) · [Ekran görüntüleri](#ekran-görüntüleri) · [Kurulum](#kurulum) · [Nasıl çalışır](#nasıl-çalışır) · [Geliştirme](#geliştirme) · [Kural kataloğu](#kural-kataloğu)

<br>

<img src="docs/img/genel_bakis_acik.png" alt="K-Antet genel bakış ekranı" width="900">

</div>

---

## Neden K-Antet?

Mühendislik çizimlerinin alt antedi (parça numarası, malzeme, tarih, çizen/kontrol/onay, ölçek, kaplama…) kurum
talimatlarına göre çoğunlukla **elle** kontrol edilir. Madde sayısı fazladır, hata kolay gözden kaçar; kod listesi
değiştiğinde de yüzlerce PDF'i tek tek düzeltmek gerekir.

K-Antet bu işi bir kural kataloğuna göre otomatik yapar:

- 🔍 **Denetler** — klasör, PDF, ZIP ve PDF portföylerini tarar; metin katmanını, gerekirse OCR'ı kullanır.
- 📍 **Gösterir** — her bulguyu çizimin üzerinde revizyon bulutu ve numaralı deltayla işaretler.
- ✏️ **Düzeltir** — seçilen düzeltmelerle **yeni** bir PDF yazar, yazdıktan sonra yeniden denetler.
- 📊 **Raporlar** — Excel ve PDF rapor üretir; toplamlar kendi içinde tutarlıdır.
- 🔒 **Gizliliği korur** — tamamen çevrimdışıdır; hiçbir çizim bilgisayardan çıkmaz, kaynak dosyalar değiştirilmez.

## Özellikler

| | |
|---|---|
| **Antet denetimi** | Antet hücrelerinin çizgi ızgarası ve etiketlerden bulunması; kurallara göre KRİTİK / MAJOR / MINOR seviyeleri |
| **Kanıta dayalı karar** | Düşük güvenli OCR okuması tek başına kesin hata üretmez, *doğrulanması gereken kayıt* olur ve hata sayısına katılmaz |
| **Çizim alanı taşma denetimi** | Çerçeve iç sınırı, antet, parça listesi ve revizyon bloğuyla çakışan görünüş ve yazılar |
| **Güvenli düzeltme** | Alan/hücre bazında taslak, önce/sonra önizleme, yazma sonrası doğrulama; komşu metin korunur, kaynağın SHA-256 özeti değişmez |
| **Excel ile toplu kod dönüşümü** | Sütun eşleme, doğrula ve önizle, satır satır seçim, yarıda kalan dönüşümü sürdürme |
| **Raporlar** | Genel durum, hatalar, boş alanlar, sığma, taşma ve kod dönüşümü tabloları; XLSX ve PDF |
| **"Çizim masası" arayüzü** | Açık (kâğıt) ve koyu (mavi kopya) tema, eğik sıfırlı yazı tipi (0 ile O karışmaz), klavye kısayolları |
| **Kurulum ve destek** | Tek dosyalık kurulum, `--self-test` öz testi, kişisel bilgileri maskeleyen tanılama paketi |

## Ekran görüntüleri

<table>
<tr>
<td width="50%"><b>Çizim inceleme</b><br><sub>Bulgu listesinden bir satıra tıklayınca çizim açılır, hatalı hücre revizyon bulutuyla işaretlenir.</sub><br><br><img src="docs/img/inceleme_acik.png" alt="Çizim inceleme"></td>
<td width="50%"><b>Düzeltme taslağı</b><br><sub>Alan seçilir, yeni değer yazılır; önizleme hazırlanır, Enter ile taslağa eklenir.</sub><br><br><img src="docs/img/duzeltme.png" alt="Düzeltme taslağı"></td>
</tr>
<tr>
<td width="50%"><b>Raporlar</b><br><sub>Antet biçiminde özet ve beş tablo; Excel ya da PDF olarak indirilir.</sub><br><br><img src="docs/img/raporlar.png" alt="Raporlar"></td>
<td width="50%"><b>Kod dönüşümü</b><br><sub>Excel kod listesi yüklenir, sütunlar eşlenir, değişiklikler önizlenip seçilerek uygulanır.</sub><br><br><img src="artifacts/ui/referans/conv_1920x1080_1,25.png" alt="Kod dönüşümü"></td>
</tr>
<tr>
<td width="50%"><b>Koyu tema — genel bakış</b><br><sub>Tema, ayarlardan yeniden başlatmadan değiştirilir.</sub><br><br><img src="docs/img/genel_bakis_koyu.png" alt="Koyu tema genel bakış"></td>
<td width="50%"><b>Koyu tema — inceleme</b><br><sub>Çizim kâğıdı üzerindeki işaretler her temada kâğıt renkleriyle çizilir.</sub><br><br><img src="docs/img/inceleme_koyu.png" alt="Koyu tema inceleme"></td>
</tr>
</table>

<details>
<summary><b>Kullanım rehberi ekranı</b></summary>
<br>
<img src="docs/img/rehber.png" alt="Kullanım rehberi" width="900">
</details>

> Ekran görüntülerindeki çizimler `tests/synth.py` ile üretilmiş **sentetik** örneklerdir.

## Kurulum

1. [**Releases**](../../releases) sayfasından `K-Antet_Setup.exe` dosyasını indirin.
2. Çalıştırın ve kurulumu tamamlayın (yönetici izni ister; Tesseract OCR ve yazı tipleri pakete dahildir).
3. İsterseniz kurulumu sınayın:
   ```powershell
   & "C:\Program Files\K-Antet\K-Antet.exe" --self-test sonuc.txt
   ```
   Öz test; yazı tiplerini, OCR'ı, uçtan uca denetim → düzeltme → yeniden denetim akışını ve sekiz sayfanın
   yerleşimini sınar, sonucu dosyaya yazar.

**Sistem gereksinimi:** Windows 10/11 x64 · 1366×768 ve üzeri ekran (%100–%150 ölçek test edildi).

### Klavye kısayolları

| Kısayol | İşlev | Kısayol | İşlev |
|---|---|---|---|
| `Ctrl+O` | Klasör seç | `F8` / `Shift+F8` | Sonraki / önceki bulgu |
| `Ctrl+Shift+O` | PDF/dosya seç | `Ctrl+0` | Çizimi sayfaya sığdır |
| `Ctrl+S` | Düzeltilmiş PDF oluştur | `Ctrl+=` / `Ctrl+-` | Yakınlaştır / uzaklaştır |
| `Esc` | Süren işlemi iptal et | `F1` | Kullanım rehberi |

## Nasıl çalışır

```mermaid
flowchart LR
    A[Klasör / PDF / ZIP] --> B[Envanter]
    B --> C[Sayfa çözümleme<br/>metin · çizgi · OCR]
    C --> D[Antet ve bölgeler]
    D --> E[Kural kataloğu<br/>denetimi]
    E --> F[Bulgular<br/>çizim üzerinde]
    F --> G[Düzeltme taslağı]
    G --> H[Yeni PDF yaz]
    H --> I[Yeniden denetim<br/>ve doğrulama]
    I --> J[Excel / PDF rapor]
```

Arayüz, komut satırı ve testler **aynı denetim yolunu** (`antet/audit.py`) kullanır. PDF'e yazma tek bir modülden
geçer (`antet/editor.py`): düzeltme yalnız ilgili hücreye yapılır, çıktı önce geçici dosyaya yazılır, yeniden açılıp
denetlenir ve ancak doğrulanınca yerine konur.

### Mimari

| Katman | Modüller |
|---|---|
| Arayüz | `gui.py`, `gui_kod.py`, `gui_ayarlar.py`, `ui_theme.py`, `ui_bilesen.py` (PySide6) |
| İş akışı | `audit.py` (denetim), `kodtoplu.py` (toplu dönüşüm), `report.py` (XLSX/PDF) |
| Çözümleme ve kurallar | `pageanalysis.py`, `titleblock.py`, `rules.py`, `scale.py`, `layoutcheck.py`, `overflow.py` |
| Yazma | `editor.py` — tek yazma yolu ve yazma sonrası doğrulama |
| Altyapı | PyMuPDF (PDF), Tesseract (OCR), OpenCV, `catalog/rules_catalog.json` |

## Geliştirme

**Gerekenler:** Windows x64, Python 3.12 (x64), Tesseract 5 (`tur` ve `eng` dil dosyalarıyla)
`C:\Program Files\Tesseract-OCR` içinde.

```powershell
git clone https://github.com/smertgenc/K-Antet.git
cd K-Antet
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

.\.venv\Scripts\python.exe -m antet                 # uygulamayı başlat
.\.venv\Scripts\python.exe -m antet --self-test     # öz test
.\.venv\Scripts\python.exe -m antet --denetle ornekler --rapor rapor   # komut satırından denetim + rapor
```

### Testler

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
```

| Test grubu | Kapsam |
|---|---|
| Kabul testleri (`tests/test_*.py`) | Denetim kuralları, ölçek, taşma, düzeltme ve doğrulama, Excel dönüşümü, raporlar |
| Yerleşim (`tests/ui/test_layout_butunlugu.py`) | 5 ekran/ölçek koşulunda her sayfada taşma, ezilme, kesik metin |
| Ekran regresyonu (`tests/ui/test_ekran_regresyon.py`) | 8 sayfa × 2 koşul, referans görüntülerle piksel karşılaştırması |
| Uçtan uca (`tests/ui/test_akislar.py`) | Gerçek tıklama/klavye ile denetim → düzeltme → yeni PDF ve Excel → rapor akışları |
| Dayanıklılık (`tests/ui/test_dayaniklilik.py`) | 200 PDF taranırken arayüz ≤ 1,5 sn takılır, İptal çalışır |

Bütün testler sentetik çizimlerle çalışır (`tests/synth.py`); gerçek çizim gerekmez.

### Paketleme

```powershell
.\build.ps1                                          # testler + PyInstaller + öz test → dist\K-Antet\
.\.venv\Scripts\python.exe tools\kurulum_hazirla.py  # Inno Setup 6 ile kurulum dosyası
.\.venv\Scripts\python.exe tools\kurulum_sina.py     # geçici klasöre kur → sına → kaldır
```

## Kural kataloğu

Bu depodaki `catalog/rules_catalog.json` **örnek** bir katalogdur. Kurallar bir kurumun iç teknik resim
talimatlarından türetilmiştir; talimatların kendisi ve kuruma özgü bilgiler yayımlanmamıştır:

- `TA100` teknik resim talimatının, `TA200` tolerans ve kaplama talimatının yer tutucusudur.
- `TEDARIKCI1…` tedarikçi adlarının yer tutucusudur.

Kendi kurumunuzda kullanmak için kataloğu kendi talimatlarınıza göre düzenleyin. Her kural kimlik, dayanak, yöntem
ve seviyeyle tanımlanır; eşikler ayarlanabilir değerlerdir, bir kurum standardı değildir.

## Gizlilik ve güvenlik

- Uygulama ağ bağlantısı kullanmaz; çizimler, OCR sonuçları ve raporlar yalnız bilgisayarda kalır.
- Kaynak PDF, ZIP ve Excel dosyaları salt okunur açılır; çıktılar ayrı bir klasöre yazılır.
- Tanılama paketi kullanıcı klasörünü, kullanıcı adını, dosya yollarını, dosya adlarını ve parça numaralarını maskeler.

## Lisans

[GNU Affero General Public License v3.0](LICENSE). Uygulama AGPL-3.0 lisanslı PyMuPDF'i kullanır. Üçüncü taraf
bileşenler ve lisansları [`LISANSLAR.md`](LISANSLAR.md) dosyasındadır; ayrıntılı kullanım
[`KULLANIM_KILAVUZU.md`](KULLANIM_KILAVUZU.md) dosyasındadır.
