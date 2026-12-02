# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tanımı: klasör biçiminde Windows x64 uygulama (dist/K-Antet/K-Antet.exe); kurulum programı bu klasörü kurar.
# Klasör biçimi: her açılışta geçici klasöre açma yok (hızlı açılış, %TEMP% kalıntısı yok).
# Tesseract (tur+eng+osd), Noto Sans fontları, Qt bileşenleri ve kural kataloğu klasörün içindedir.
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)
TESS = Path(os.environ.get("ANTET_TESSERACT_DIR", r"C:\Program Files\Tesseract-OCR"))

datas = [
    (str(ROOT / "catalog" / "rules_catalog.json"), "catalog"),
    (str(ROOT / "LISANSLAR.md"), "."),
    (str(ROOT / "KULLANIM_KILAVUZU.md"), "."),
]
# yerel talimat çıkarımı (kurum içi; depoda yok) varsa pakete eklenir
if (ROOT / "catalog" / "reference_extract.json").exists():
    datas.append((str(ROOT / "catalog" / "reference_extract.json"), "catalog"))
datas += collect_data_files("pymupdf_fonts")

binaries = []
if TESS.is_dir():
    binaries.append((str(TESS / "tesseract.exe"), "tesseract"))
    for dll in TESS.glob("*.dll"):
        binaries.append((str(dll), "tesseract"))
    for lang in ("tur", "eng", "osd"):
        f = TESS / "tessdata" / f"{lang}.traineddata"
        if f.is_file():
            datas.append((str(f), "tesseract/tessdata"))
    for lic in ("LICENSE", "LICENSE.txt", "COPYING"):
        if (TESS / lic).is_file():
            datas.append((str(TESS / lic), "tesseract"))
else:
    raise SystemExit(f"Tesseract klasörü bulunamadı: {TESS} (ANTET_TESSERACT_DIR ile belirtin)")

hiddenimports = collect_submodules("pymupdf_fonts") + ["pymupdf", "fitz", "tests", "tests.synth", "tests.ui", "tests.ui.layout_check"]

excludes = [
    "onnxruntime", "pymupdf4llm", "pymupdf_layout", "networkx", "tabulate", "yaml",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSensors",
    "tkinter", "matplotlib", "pytest", "IPython", "tests.conftest",
]

a = Analysis(
    [str(ROOT / "run_app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="K-Antet",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    target_arch="x86_64",
    icon=str(ROOT / "antet" / "assets" / "K-Antet.ico"),
    version=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="K-Antet",
)
