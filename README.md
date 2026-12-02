<p align="center"><img src="antet/assets/K-Antet.png" width="96" alt="K-Antet simgesi"></p>

<h1 align="center">K-Antet</h1>
<p align="center"><b>Teknik resim antet denetimi — çevrimdışı, Türkçe Windows masaüstü uygulaması</b></p>

K-Antet, teknik resim PDF'lerinin alt antedini (parça no, malzeme, tarih, çizen/kontrol/onay, ölçek…) ve çizim alanını
bir kural kataloğuna göre denetler. Hatayı çizimin üzerinde revizyon bulutuyla gösterir, seçilen düzeltmelerle
**yeni** bir PDF üretir (kaynak dosyaya dokunmaz) ve Excel/PDF rapor verir. Bütün işlem bilgisayarda yapılır;
hiçbir çizim dışarı gönderilmez.

![Genel bakış](artifacts/ui/referans/dash_1920x1080_1,25.png)

## Özellikler
- **Denetim:** klasör, PDF, ZIP ve PDF portföyleri; metin katmanı + OCR (Tesseract, Türkçe/İngilizce); antet hücrelerinin
  bulunması, kural kataloğuna göre kesin hata / doğrulanması gereken kayıt ayrımı (düşük güvenli OCR kesin hata üretmez).
- **Çizim alanı taşma denetimi:** çerçeve iç sınırı, antet, parça listesi ve revizyon bloğuyla çakışmalar.
- **Düzeltme:** alan/hücre bazında düzeltme taslağı, önce/sonra önizleme, yazma sonrası doğrulama; komşu metin korunur,
  kaynak dosyanın SHA-256 özeti değişmez.
- **Excel ile toplu kod dönüşümü:** sütun eşleme, doğrulama ve önizleme, satır satır seçim, yarıda kalanı sürdürme.
- **Raporlar:** 5 tablo + kod dönüşümü tabloları, XLSX ve PDF.
- **Arayüz ("Çizim masası"):** açık ve koyu ("mavi kopya") tema, gömülü FiraGO / Fira Mono yazı tipleri (eğik sıfır:
  0/O karışmaz), klavye kısayolları (F8, Ctrl+0…), 1366×768 ve %125 ölçekte yerleşim testleriyle güvenceli.
- **Tanılama paketi:** sürüm, ekran ölçeği, yazı tipleri ve öz test sonucu; kişisel yol ve dosya adları maskelenir.

| Çizim inceleme | Düzeltme |
|---|---|
| ![İnceleme](artifacts/ui/referans/inspect_1366x728_1.png) | ![Düzeltme](artifacts/ui/referans/fix_1366x728_1.png) |

## Kurulum (kullanıcı)
[Releases](../../releases) sayfasındaki `K-Antet_Setup.exe` dosyasını indirip çalıştırın (Windows 10/11 x64; Tesseract
ve yazı tipleri pakete dahildir). Kurulumdan sonra `K-Antet.exe --self-test` ile kurulumu sınayabilirsiniz.

## Geliştirme
Gerekenler: Windows x64, Python 3.12 (x64), Tesseract 5 (`tur`, `eng`) `C:\Program Files\Tesseract-OCR` içinde.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m antet                 # uygulama
.\.venv\Scripts\python.exe -m antet --self-test     # öz test (yazı tipi, OCR, uçtan uca, yerleşim)
.\.venv\Scripts\python.exe -m pytest -q tests       # kabul testleri (sentetik çizimlerle)
.\build.ps1                                         # EXE (PyInstaller), ardından tools\kurulum_hazirla.py ile kurulum
```

Örnek çizimler `ornekler/` klasöründedir (sentetik, `tests/synth.py` ile üretilir).

## Proje yapısı
| Yol | İçerik |
|---|---|
| `antet/audit.py` | Denetim iş akışı (arayüz, komut satırı ve testler aynı yolu kullanır) |
| `antet/pageanalysis.py`, `antet/titleblock.py` | Sayfa çözümleme, metin/çizgi/OCR, antet ve bölgeler |
| `antet/rules.py`, `antet/scale.py`, `antet/layoutcheck.py`, `antet/overflow.py` | Kurallar, ölçek, hücre yerleşimi, taşma |
| `antet/editor.py` | Düzeltme taslağı, PDF'e yazma (tek yazma yolu) ve yazma sonrası doğrulama |
| `antet/kodexcel.py`, `antet/koddonusum.py`, `antet/kodtoplu.py` | Excel ile kod dönüşümü |
| `antet/report.py` | Tablolar, XLSX ve PDF rapor |
| `antet/gui*.py`, `antet/ui_theme.py`, `antet/ui_bilesen.py` | PySide6 arayüzü, tema ve bileşenler |
| `catalog/rules_catalog.json` | Kural kataloğu (örnek) |
| `tests/` | Kabul testleri, `tests/ui/` yerleşim, ekran görüntüsü ve uçtan uca akış testleri |
| `docs/tasarim_sistemi.md` | Arayüz tasarım sistemi |

## Kural kataloğu hakkında
Bu depodaki katalog **örnektir**. Kurallar bir kurumun iç teknik resim talimatlarından türetilmiştir; talimatların
kendisi ve kuruma özgü bilgiler yayımlanmamıştır. `TA100` (teknik resim talimatı) ve `TA200` (tolerans ve kaplama
talimatı) bu belgelerin yer tutucularıdır. Kendi kurumunuzda kullanmak için `catalog/rules_catalog.json` dosyasını kendi
talimatlarınıza göre düzenleyin; eşikler ayarlanabilir değerlerdir, bir kurum standardı değildir.

## Lisans
GNU Affero General Public License v3.0 (`LICENSE`). Uygulama PyMuPDF (AGPL-3.0) kullanır. Üçüncü taraf bileşenler ve
lisansları: [`LISANSLAR.md`](LISANSLAR.md). Ayrıntılı kullanım: [`KULLANIM_KILAVUZU.md`](KULLANIM_KILAVUZU.md).

---
Staj projesi olarak geliştirildi.
