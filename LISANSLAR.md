# Üçüncü taraf bileşenler ve lisanslar

| Bileşen | Sürüm | Lisans | Dağıtım notu |
|---|---|---|---|
| PyMuPDF / MuPDF | 2.1 | GNU AGPL-3.0 **veya** Artifex ticari lisansı | EXE dağıtıldığında AGPL yükümlülükleri (kaynak kodun alıcılara sunulması) doğar. Şirket dışına dağıtım veya kaynak paylaşmadan kullanım için Artifex ticari lisansı gerekir. |
| pymupdf-fonts (Noto Sans) | 1.0.5 | SIL Open Font License 1.1 | Düzeltilmiş PDF'lere ve PDF raporuna gömülür; OFL gömmeye izin verir. |
| FiraGO | 1.001 (pymupdf-fonts) | SIL Open Font License 1.1 | Arayüz yazı tipi; uygulama içine gömülür, ayrı satılmaz. |
| Fira Mono | 3.206 (pymupdf-fonts) | SIL Open Font License 1.1 | Kod, dosya/parça adı ve sayılar için eş aralıklı yazı tipi (eğik sıfır). |
| Qt for Python (PySide6) | 6.12.0 | LGPL-3.0 | LGPL, kullanıcının Qt kitaplıklarını değiştirebilmesini ister. Tek dosyalık EXE'de bu, kaynak + `build.ps1` ile yeniden derleme imkânı sunularak sağlanır; gerekirse `--onedir` paketi tercih edilmelidir. |
| Tesseract OCR | 5.x (UB Mannheim derlemesi) | Apache-2.0 | `tesseract.exe`, DLL'ler ve `tur`, `eng`, `osd` dil dosyaları EXE içine gömülür. |
| OpenCV (headless) | 5.1.0.95 | Apache-2.0 | |
| NumPy | 2.5.5 | BSD-3-Clause | |
| openpyxl | 3.1.5 | MIT | |
| PyInstaller | 6.22.3 | GPL-2.0 + bootloader istisnası | Üretilen EXE'nin lisansını etkilemez. |

Bu tablo, son kullanıcıya dağıtımdan önce şirketin hukuk/BT birimince gözden geçirilmelidir.
