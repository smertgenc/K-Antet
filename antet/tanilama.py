"""Tanılama paketi: sürümler, Windows, ekran/ölçek, yazı tipleri, günlük sonu, öz test, demo ekran görüntüleri.

Pakette şirket dosyası, çizim adı veya kişisel yol bulunmaz: bütün metinler temizlenir (kullanıcı klasörü, kullanıcı
adı, mutlak yollar, PDF/Excel/ZIP dosya adları), ekran görüntüleri boş (denetimsiz) yeni bir pencereden alınır.
"""
from __future__ import annotations

import getpass
import io
import platform
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from . import APP_NAME, APP_VERSION, config

_STOP = r"[^\r\n\"'<>|;,()]*"                               # yol, satır sonu/tırnak/ayraca kadar sürer
_PATH = re.compile(r"(?:%USERPROFILE%|[A-Za-z]:[\\/]|\\\\)" + _STOP)   # sürücü, UNC (\\sunucu) veya kullanıcı klasörü
_KEEP = re.compile(r"[A-Za-z]:[\\/]Program Files( \(x86\))?[\\/]", re.I)
_TOKEN = re.compile(r"[^\s\"'<>|;,()]*")
_ZIP = re.compile(r"[^\s\"'<>|;,()]+\.zip![^\s\"'<>|;,()]*", re.I)
_REL = re.compile(r"[^\s\"'<>|;,()]*[\\/][^\s\"'<>|;,()]*")    # göreli yol (klasör/dosya)
_FILE = re.compile(r"[^\s\\/:*?\"<>|;,()]+\.(pdf|zip|xlsx|xlsm|xls|csv|dwg|dxf)\b", re.I)
_PART = re.compile(r"\b[A-Z0-9]{2,}(?:-[A-Z0-9]{2,}){2,}\b")    # parça numarası biçimi (TR002-P00-00400RA)


def sanitize(text: str) -> str:
    """Kişisel/şirket bilgisi taşıyabilecek parçaları maskeler: kullanıcı klasörü ve adı, sürücü/UNC/eğik çizgili
    mutlak yollar (boşluklu klasörler dahil), ZIP içi yollar, göreli klasör yolları, dosya adları, parça numaraları.
    Program Files altındaki kurulum yolları ve kural kimlikleri (R-ID-02) korunur."""
    home = str(Path.home())
    text = re.sub(re.escape(home), "%USERPROFILE%", text, flags=re.I)
    text = re.sub(re.escape(home.replace("\\", "/")), "%USERPROFILE%", text, flags=re.I)
    out, kept, pos = [], [], 0
    while True:                                           # Program Files kurulum yolu (boşluğa kadar) korunur
        m = _PATH.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos:m.start()])
        k = _KEEP.match(text, m.start())
        if k:
            e = _TOKEN.match(text, k.end()).end()
            kept.append(text[m.start():e])
            out.append(f"\x00{len(kept) - 1}\x00")
            pos = e
        else:
            out.append("<yol>")
            pos = m.end()
    text = "".join(out)
    text = _ZIP.sub("<dosya>", text)
    text = _REL.sub(lambda m: m.group(0) if m.group(0) in ("/", "\\") or re.fullmatch(r"[\d./]+", m.group(0))
                    else "<yol>", text)
    text = _FILE.sub("<dosya>", text)
    text = _PART.sub("<parça>", text)
    names = {getpass.getuser(), config.user_name()}
    for nm in sorted((n for n in names if n and len(n) >= 3), key=len, reverse=True):
        text = re.sub(re.escape(nm), "<kullanıcı>", text, flags=re.I)
    for n, k in enumerate(kept):
        text = text.replace(f"\x00{n}\x00", k)
    return text


def run_self_test() -> str:
    """Öz testi ayrı süreçte çalıştırır (EXE'de kendisi, geliştirmede python -m antet); çıktı metnini döndürür."""
    out = Path(tempfile.mkdtemp(prefix="k_antet_tani_")) / "oz_test.txt"
    cmd = [sys.executable, "--self-test", str(out)] if getattr(sys, "frozen", False) else \
        [sys.executable, "-m", "antet", "--self-test", str(out)]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        txt = out.read_text(encoding="utf-8") if out.exists() else ""
        return txt or f"Öz test çıktısı yok (çıkış kodu {p.returncode})"
    except Exception as e:  # noqa: BLE001
        return f"Öz test çalıştırılamadı: {e}"


def info_text(win=None) -> str:
    import fitz
    import PySide6
    from PySide6.QtCore import qVersion
    from PySide6.QtGui import QFont, QFontInfo, QGuiApplication
    from .ui_theme import MONO_FAMILY, UI_FAMILY, current_theme
    lines = [f"{APP_NAME} {APP_VERSION}",
             f"Python {platform.python_version()} ({platform.architecture()[0]}, {platform.machine()})",
             f"PySide6 {PySide6.__version__} · Qt {qVersion()}",
             f"PyMuPDF {fitz.VersionBind}",
             f"Windows: {platform.platform()}",
             f"Tesseract: {'bulundu' if Path(config.tesseract_cmd() or '').exists() else 'bulunamadı'}",
             f"Tema: {current_theme()} · Animasyonlar: {'açık' if config.animations_enabled() else 'kapalı'}"]
    for i, sc in enumerate(QGuiApplication.screens()):
        g = sc.geometry()
        lines.append(f"Ekran {i + 1}: {g.width()}x{g.height()} mantıksal · Ölçek: {sc.devicePixelRatio():g} · "
                     f"{sc.logicalDotsPerInch():.0f} dpi")
    if win is not None:
        lines.append(f"Pencere: {win.width()}x{win.height()}")
    for fam in (UI_FAMILY, MONO_FAMILY):
        lines.append(f"Yazı tipi istenen {fam} → çözülen {QFontInfo(QFont(fam)).family()}")
    return "\n".join(lines) + "\n"


def _screens(zf: zipfile.ZipFile) -> None:
    """Denetimsiz yeni bir pencereden sayfa görüntüleri (gerçek çizim veya dosya adı içermez)."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    from . import gui
    app = QApplication.instance()
    from PySide6.QtCore import Qt
    demo = gui.MainWindow()
    demo.setAttribute(Qt.WA_DontShowOnScreen, True)       # kullanıcının ekranında pencere belirmez
    demo.resize(1366, 728)
    demo.show()
    for pg in ("dash", "inspect", "reports", "conv", "help"):
        demo.navigate(pg)
        anim = getattr(demo, "_page_anim", None)
        if anim is not None:                                  # solma sürüyorsa sonuna sar (yoksa sayfa saydam)
            anim.setCurrentTime(anim.duration())
        for _ in range(3):
            app.processEvents()
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        demo.grab().save(buf, "PNG")
        zf.writestr(f"ekran/{pg}.png", bytes(buf.data()))
    demo.close()
    demo.deleteLater()


def build_zip(path, win=None, self_test_text: str | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    st = run_self_test() if self_test_text is None else self_test_text
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bilgi.txt", sanitize(info_text(win)))
        zf.writestr("oz_test.txt", sanitize(st))
        zf.writestr("gunluk_sonu.txt", sanitize("\n".join(config.log_tail(200)) + "\n"))
        _screens(zf)
    return path
