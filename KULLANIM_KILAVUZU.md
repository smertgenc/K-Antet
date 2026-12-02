# K-Antet — Kullanım kılavuzu

K-Antet, teknik resim PDF'lerinin alt antedini ve çizim alanını TA100/TA200 kurallarına göre denetler. Hatanın yerini
çizim üzerinde gösterir, seçtiğiniz düzeltmelerle yeni bir PDF üretir, Excel listesiyle kodları toplu dönüştürür ve
rapor verir. Uygulama tamamen bu bilgisayarda çalışır; çizimler ve Excel dosyaları dışarı gönderilmez. Kaynak PDF ve
Excel dosyalarına hiçbir zaman yazılmaz.

## Kurulum

**Gerekenler:** Windows 10 veya 11, 64 bit (Intel/AMD). Python, Tesseract veya başka bir program kurmanız gerekmez;
hepsi kurulum programının içinde gelir.

1. **`K-Antet_Setup.exe`** dosyasına çift tıklayın. Kurulum bütün kullanıcılara, `C:\Program Files\K-Antet`
   klasörüne yapılır; bu yüzden Windows **yönetici izni** ister.
2. Türkçe kurulum sihirbazını izleyin; isterseniz **Masaüstü simgesi oluştur** kutusunu işaretleyin.
3. Kurulum bitince **K-Antet** Başlat menüsünde (ve seçtiyseniz masaüstünde) bulunur. Referans talimat PDF'leri
   (TA100, TA200), kod dönüşüm şablonu ve bu kılavuz da kurulur; Başlat menüsünde **K-Antet Kullanım Kılavuzu**
   kısayolu vardır.

- **Windows uyarısı:** "Windows bilgisayarınızı korudu" penceresi çıkarsa kurulum programı imzasız olduğu içindir;
  **Ek bilgi → Yine de çalıştır** ile açabilirsiniz (kurum politikası izin veriyorsa).
- **Kurulumu sınama:** `"C:\Program Files\K-Antet\K-Antet.exe" --kendini-sina %TEMP%\sonuc.txt` komutu OCR,
  yazı tipi ve katalogu sınar; dosyanın sonunda "SONUÇ: BAŞARILI" yazmalıdır.
- **Güncelleme:** yeni `K-Antet_Setup.exe`'yi çalıştırmanız yeterlidir; eski sürümün üzerine kurar.
- **Kaldırma:** **Ayarlar → Uygulamalar → Yüklü uygulamalar → K-Antet → Kaldır.** Ayarlarınız
  (`%APPDATA%\AntetKontrol`) ve ürettiğiniz çıktılar silinmez.

## Ekran düzeni

- **Sol menü:** Genel bakış, Çizim inceleme, Düzeltme taslağı, Raporlar, Kod dönüşümü, Referans talimatlar, Kural
  kapsamı, Kullanım rehberi. "Menüyü daralt" ile menü küçülür.
- **Üst çubuk:** bulunduğunuz sayfa. **Alt satır:** tarama ilerlemesi ve son işlem.
- Uygulama içindeki **Kullanım rehberi** sayfası bu kılavuzun kısa hâlidir.
- **Sağ üstteki baş harfler** menüsü: Kullanıcı adı (işlem geçmişine yazılır), **Ayarlar** (açık/koyu tema yeniden
  başlatmadan değişir; geçiş ve yakınlaşma animasyonları açılıp kapatılır — Windows'ta animasyon efektleri kapalıysa
  varsayılan olarak kapalıdır), **Tanılama paketi oluştur**, Hakkında.
- **Kısayollar:** F8 / Shift+F8 sonraki / önceki bulgu, Ctrl+0 sayfaya sığdır, Ctrl+= / Ctrl+- yakınlaştır /
  uzaklaştır, Ctrl+S düzeltilmiş PDF, Esc süren işlemi iptal, F1 rehber.

## 1. Çizimleri seçme

1. **Genel bakış** sayfasında **Klasör seç** (Ctrl+O) veya **PDF seç** (Ctrl+Shift+O) düğmesine basın ya da klasörü
   pencereye sürükleyin.
2. Alt klasörler, ZIP paketleri ve PDF portföyleri de taranır. Esc ile tarama iptal edilir.
3. Tarama bitince gösterge kartları (Denetlenen PDF, Uygun, Kesin hata, Doğrulanacak kayıt) ve dosyaların düzeltme
   önceliği görünür. Bir dosya satırına tıklamak o çizimi **Çizim inceleme** sayfasında açar.

## 2. Hataları inceleme

- Soldaki listede her belge ve sayfa, sonucuyla (Uygun / Hatalı / Doğrulanması gerekiyor / İncelenemedi / Kapsam
  dışı) görünür.
- Sağdaki **Bulgular** sekmesinden bir satıra tıklayın: çizim ortada açılır, ilgili hücre çerçevelenir ve yakınlaşır.
  - **Düz çerçeve** (kırmızı/turuncu/mavi): kesin hata (KRİTİK / MAJOR / MINOR; seviye ayrıca yazıyla da gösterilir).
  - **Mor kesikli çerçeve:** "Doğrulanması gerekiyor". Hata sayısına katılmaz; neden ve gerekli kanıt yazılır.
- Altta yakın plan, metin katmanından ve görüntüden (OCR) okunan değer, öneri, kural ve dayanak görünür.
- **Dayanağı aç** ilgili talimat sayfasını açar. Referans PDF'ler `K-Antet.exe` ile aynı klasördeyse kendiliğinden
  bağlanır; değilse **Referans talimatlar** sayfasından bir kez bağlayın.

## 3. Taşmayı görme (Taşma katmanı)

- **Çizim inceleme** sayfasında **Taşma katmanı** düğmesine basın. Çerçevenin iç sınırı, ayrılmış bölgeler (antet,
  revizyon bloğu, BOM, NOTLAR) ve taşan kısımlar ayrı renk ve etiketle gösterilir. Düğmeye tekrar basınca kapanır.
- Taşma türleri: **T1** sayfa dışı · **T2** çerçeve dışı · **T3** ayrılmış bölgeye giriş · **T4** çakışma ·
  **T5** kırpılmış öğe · **T6** beyaz dolgunun altında kalan içerik (her zaman "Doğrulanması gerekiyor").
- Taşma bulguları çizimin kendisine aittir; uygulama görünüş taşımaz, ölçeklemez. Durumları **Kaynak çizim
  gerekli**dir ve öneri CAD'de yapılacak işi tarif eder.
- Çerçeve veya bir bölge yanlış bulunduysa **Elle alan seç** ile doğru dikdörtgeni çizin ve "Taşma denetimi: …"
  seçeneklerinden birini seçin; sayfa yeniden denetlenir. Düzeltme yalnız o belge için saklanır.
- Taranmış sayfada yalnız T2 ve T3 aranır; diğerleri Tablo 5'te "Değerlendirilemedi" olarak yazılır.

## 4. Anteti düzeltme ve onaylama

1. **Düzeltme** sekmesinde **Nereleri değiştirebilirim?** listesinden bir alan seçin ya da çizimde hücreye tıklayın.
   Her alanın durumu yazılıdır: *Düzenlenebilir*, *Elle alan seçimi gerekli*, *Kimlik bilgisi korumalı*,
   *Kaynak çizim gerekli*.
2. **Yeni değer** kutusuna yazın veya **Öneriyi kullan**'a basın. Öneriler siz seçmeden uygulanmaz.
3. Önce/sonra görünümü kendiliğinden hazırlanır ("Önizleme hazırlanıyor…"). Sığma sonucu altında yazar
   (ör. "✓ Sığıyor" veya "yazı 9,0 → 8,2 pt küçültülür").
4. **Değişikliği onayla** düğmesine veya klavyede **Enter**'a basın. Değişiklik alttaki **Taslak** listesine eklenir.
   Farklı alan ve sayfalarda birden çok düzeltme biriktirebilirsiniz; **Kaldır**, **Geri al** ve **Taslağı iptal et**
   kullanılabilir.
   Onaylanan değişiklik ortadaki **ana çizimde hemen görünür**: değişen hücre yeşil kesikli çerçeveyle işaretlenir ve
   çizimin üstünde "Taslak görünümü" yazar. Bu yalnız bir önizlemedir; PDF'e henüz yazılmamıştır.
   Komşu hücreye taşan bir metin varsa (ör. uzun PARCA ADI, MALZEME hücresine biniyorsa) her iki alan da güvenle
   düzeltilebilir; dokunulmayan bir alanın metni hiçbir zaman sessizce bozulmaz.
5. İlk çizen / kontrol / onay kayıtları korunur. Boş bir ilk kayıt yalnız "Değer doğrulanmış kaynaktan alındı"
   işaretlenip gerekçe yazılarak doldurulabilir. Parça kodu değişirse dosya adı ve sağ üst revizyon kaydı birlikte
   gösterilir; yeni revizyon otomatik üretilmez.

## 5. Yeni PDF'i oluşturma

1. **Düzeltilmiş PDF oluştur**'a (Ctrl+S) basın ve **kaynaktan farklı** bir çıktı klasörü seçin. Yeni değeri yazıp
   onaylamayı unuttuysanız uygulama önce sorar.
2. Yeni PDF önce geçici olarak yazılır, yeniden açılır ve denetlenir: yalnız düzenlenen hücreler değişmiş mi, yeni
   değer okunuyor mu, eski değer kalmış mı, kaynak dosyanın özeti (SHA-256) aynı mı, yeni taşma var mı. Kontrollerden
   biri geçmezse dosya yayımlanmaz.
3. Dosya çıktı klasöründe aynı göreli yolla bulunur. Aynı adla dosya varsa üzerine yazılmaz; `surum_002` gibi yeni
   bir klasör açılır. Her değişiklik `islem_gecmisi.jsonl` dosyasına (eski/yeni değer, sayfa, zaman, kullanıcı,
   gerekçe) yazılır.
4. Sonuç penceresi giderilen, devam eden ve yeni oluşan bulguları listeler. Düzeltilmiş kopyanın raporu **Raporlar**
   sayfasında "Düzeltilmiş kopya denetimi" olarak kaynaktan ayrı tutulur.

## 6. Raporlar

- **Rapor kaynağı:** Kaynak denetimi, Düzeltilmiş kopya denetimi veya Kod dönüşümü çıktısı denetimi. Raporlar
  birbirine karışmaz.
- Üstteki özet satırı kaç PDF'in denetlendiğini, kaçının uygun/hatalı olduğunu, kesin hata ve doğrulanacak kayıt
  sayısını gösterir. Seçili sekmenin ne anlattığı tablonun üstünde yazar.
- Sekmeler: **Sonuç değerlendirmesi** · **Tablo 1 · Genel** (her PDF bir satır) · **Tablo 2 · Hatalar** (her kesin
  hata bir satır; çift tıklayınca hatanın yeri açılır) · **Tablo 3 · Boş alanlar** · **Tablo 4 · Sığma** ·
  **Tablo 5 · Taşma** (her sayfa en az bir satır) · **Doğrulanması gerekenler**.
- **Excel (.xlsx) indir** ve **PDF raporu indir** bütün tabloları ve özeti dışa aktarır.

## 7. Kod dönüşümü (Excel ile toplu)

Dönüşüm alan bazlıdır: yalnız seçilen alandaki (PARCA NO, MALZEME, REFERANS, PARCA ADI) değer değişir; sayfa
genelinde bul-değiştir yapılmaz. ÇİZEN, KONTROL, ONAY ve TARIH toplu dönüşümle değiştirilemez. Sayfanın üstündeki
adım göstergesi nerede olduğunuzu gösterir: **Excel yükle → Sütunları eşle → Doğrula ve önizle → Seç ve uygula →
Raporu al**.

1. Önce **Genel bakış**'tan dönüştürülecek PDF'leri denetleyin; eşleştirme denetlenmiş PDF'ler üzerinde yapılır.
2. **Şablon indir** ile `Kod_Donusum_Sablonu.xlsx` alabilir ya da kendi Excel'inizi kullanabilirsiniz (.xlsx, .xlsm,
   UTF-8 .csv; eski .xls dosyasını önce .xlsx olarak kaydedin).
3. **Excel yükle…** ile dosyayı seçin. Sayfa ve başlık satırı önerilir; gerekirse değiştirip **Yeniden oku**'ya basın.
   Sütun eşlemesi başlık adlarından önerilir ("Old Part No", "Mevcut Kod" gibi); kontrol edin. Alan sütunu yoksa
   bütün dosya için alanı seçin. Onaylanan eşleme saklanır ve aynı başlıklı dosyada yeniden önerilir.
4. Değişiklik türünü (Kod/isim dönüşümü veya Teknik değişiklik), zincir satırları ve revizyon eki ayarını seçin.
   Kod/isim dönüşümü revizyon gerektirmez; teknik değişiklikte gereken revizyon işi önizlemede yazılır.
5. **Doğrula ve önizle**'ye basın.
   - Üstteki sayaç: kaç eşleşme, kaçı seçili, kaçı uygulanamaz, kaç Excel satırında sorun, kaç eşleşmeyen satır/PDF.
   - Alttaki tabloda Excel satır numarasıyla sorunlar görünür: baştaki sıfırı kaybolmuş kod, bilimsel gösterim, tarihe
     dönmüş kod, bölünemez boşluk, farklı tire, önbelleği olmayan formül, gizli satır, birleşik hücre, çelişki, zincir,
     takas ve eski = yeni satırı. Hiçbiri kendiliğinden düzeltilmez; hatalı satırlar uygulanmaz.
   - Eşleşme türleri: **Tam**, **Kısmi** (kod hücrede başka metinle birlikte), **Revizyon ekli** (çizimde koda RA gibi
     ek var), **OCR doğrulaması** (okuma güveni düşük), **Çoklu**. Kısmi, Çoklu ve OCR satırları seçili gelmez.
     Sığmayan satırın İşlem sütununda nedeni yazar ve seçilemez.
6. **İşlem** sütununa tıklayarak satırı Uygula/Atla yapın; diğer sütunlara tıklayınca hücre çizimde gösterilir. Süzgeç
   kutusu ve **Görünenleri seç / atla** toplu seçim yapar. **Geri al** son seçimi, **Taslağı iptal et** önizlemeyi
   geri alır.
7. **Seçili satırları uygula…** ile kaynaktan farklı bir klasör seçin. Çıktı `Kod_Donusumu_<tarih_saat>` klasörüne
   göreli yol korunarak yazılır; PARCA NO değişen belge yeni kodla adlandırılır. Her belge yeniden açılıp doğrulanır.
   Varsayılan olarak yalnız bütün değişiklikleri uygulanabilen belgeler üretilir.
8. **Sonuç ve rapor** sekmesinde uygulanan/atlanan/sığmayan sayıları, **Tablo 6 · Sonuçlar**, **Tablo 7 · Excel
   sorunları**, **Tablo 8 · Nerede kullanılıyor** (antet, BOM, revizyon bloğu, NOTLAR, dosya adı) görünür; Excel veya
   PDF olarak indirin. **Çıktı klasörünü aç** klasörü açar; içinde `manifest.json` ve Excel'inizin durum sütunlu
   kopyası (`<ad>_sonuclu.xlsx`) bulunur.
9. Çıktı klasörü ayrıca denetlenir; denetim raporunu **Raporlar** sayfasında "Kod dönüşümü çıktısı denetimi"
   kaynağıyla görebilirsiniz.

- **BOM satırlarını da değiştir** seçilirse montaj resimlerindeki parça listesi hücreleri de yazılır; seçilmezse
  yalnız Tablo 8'de raporlanır. Parça listesi değişikliği montaj resminde revizyon gerektirir.
- **Sağ üst revizyon bloğunu güncelle** seçilirse blok bu sürümde güvenle düzenlenemediği için sonuç "Kaynak çizim
  gerekli" olarak yazılır; Excel'deki Revizyon Açıklaması yalnız önerilen metin olarak gösterilir.
- **İşlemi durdur** dönüşümü belge sınırında durdurur; yazılmış belgeler kalır, yarım dosya kalmaz. **Yarım kalanı
  sürdür…** ile aynı Excel ve aynı ayarlarla önizledikten sonra `Kod_Donusumu_…` klasörünü seçin; tamamlanmış belgeler
  yeniden üretilmez.

## 8. Sorun giderme

- **Önizleme yavaş:** büyük vektör çizimlerde önce/sonra önizlemesi birkaç saniye sürebilir; bu sırada uygulamayı
  kullanmaya devam edebilirsiniz.
- **Hücre bulunamadı:** **Elle alan seç** ile çizimde dikdörtgen çizin ve alanı seçin; o bölge yeniden incelenir.
- **"Yeni değer hücreye sığmıyor":** daha kısa bir değer yazın; yazı yalnız ayarlanabilir alt sınıra (4 pt) kadar
  küçültülür, sığmayan değer yazılmaz.
- **Excel okunamadı:** dosyanın açık olmadığından ve .xlsx/.xlsm/UTF-8 .csv olduğundan emin olun.
- **Düzeltilmiş PDF oluşmadı:** çıktı klasörü kaynak klasörle aynı olamaz; sonuç penceresindeki nedeni okuyun.
- **Ekran bozuk görünüyor veya bir şey çalışmıyor:** baş harfler menüsünden **Tanılama paketi oluştur**'u seçin ve
  oluşan zip dosyasını destek için iletin. Pakette sürümler, ekran ölçeği, yazı tipleri, öz test sonucu ve boş
  pencerenin ekran görüntüleri bulunur; çizim, dosya adı veya kişisel klasör yolu bulunmaz.

## Bilinmesi gerekenler

- Antet açısından uygun bulunan bir PDF; SAP BOM miktarı, 3B model bağlantıları, LS129/E-K sınıfı veya gerçek onay
  tarihi gibi harici kontrollerin yapıldığı anlamına gelmez.
- Düşük güvenli OCR okuması tek başına kesin hata üretmez; "Doğrulanması gerekiyor" olarak gösterilir.
- Küçük punto ve taşma toleransı gibi eşikler uygulamanın ayarlanabilir değerleridir; kurum standardı değildir.
- İmzalı bir kaynaktan üretilen kopya, eski imzayla onaylanmış sayılmaz; uygulama bunu sonuçta belirtir.

## Komut satırı (isteğe bağlı)

```
K-Antet.exe --denetle "D:\Çizimler" --rapor "D:\Raporlar"
K-Antet.exe --self-test sonuc.txt      (eşdeğeri: --kendini-sina; çıkış kodu 0 = başarılı)
```
