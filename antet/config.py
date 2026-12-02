"""Kaynak dosya yolları ve dağıtım ortamı ayarları."""
from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import sys
from pathlib import Path


def base_dir() -> Path:
    """Proje kökü veya PyInstaller açma dizini."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def resource(*parts: str) -> Path:
    return base_dir().joinpath(*parts)


CATALOG_PATH = resource("catalog", "rules_catalog.json")
FONT_DIR = resource("fonts")


def tesseract_cmd() -> str | None:
    """Gömülü Tesseract'ı, sonra ortam değişkenini, sonra sistem kurulumunu dener."""
    candidates = [
        resource("tesseract", "tesseract.exe"),
        Path(os.environ.get("ANTET_TESSERACT", "")) if os.environ.get("ANTET_TESSERACT") else None,
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ]
    for c in candidates:
        if c and c.is_file():
            return str(c)
    found = shutil.which("tesseract")
    return found


def tessdata_dir() -> str | None:
    emb = resource("tesseract", "tessdata")
    if emb.is_dir():
        return str(emb)
    cmd = tesseract_cmd()
    if cmd:
        d = Path(cmd).parent / "tessdata"
        if d.is_dir():
            return str(d)
    return None


def user_data_dir() -> Path:
    """Kullanıcı verisi klasörü. K_ANTET_AYAR_DIZINI tanımlıysa o (testler, öz test, yerleşim denetimi: kullanıcının
    gerçek ayarlarına dokunulmaz)."""
    alt = os.environ.get("K_ANTET_AYAR_DIZINI")
    root = Path(alt) if alt else Path(os.environ.get("APPDATA", Path.home())) / "AntetKontrol"
    root.mkdir(parents=True, exist_ok=True)
    return root


def app_settings():
    """Pencere ayarları (bölücü konumu, son klasörler). Normalde kayıt defteri; K_ANTET_AYAR_DIZINI tanımlıysa o
    klasördeki qt_ayarlar.ini."""
    from PySide6.QtCore import QSettings
    if os.environ.get("K_ANTET_AYAR_DIZINI"):
        return QSettings(str(user_data_dir() / "qt_ayarlar.ini"), QSettings.IniFormat)
    return QSettings("AntetKontrol", "AntetKontrol")


def log_path() -> Path:
    return user_data_dir() / "k-antet.log"


def log(msg: str) -> None:
    """Günlüğe zaman damgalı satır ekler (yalnız yerel; 1 MB'ı aşınca son yarısı tutulur). Hata yükseltmez."""
    import datetime
    try:
        p = log_path()
        if p.exists() and p.stat().st_size > 1_000_000:
            p.write_bytes(p.read_bytes()[-500_000:])
        with p.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def log_tail(n: int = 200) -> list:
    try:
        return log_path().read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        return []


def _prefs_path() -> Path:
    return user_data_dir() / "ayarlar.json"


def _prefs() -> dict:
    try:
        d = json.loads(_prefs_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get_pref(key: str, default=None):
    """Kullanıcı tercihi (ayarlar.json); yoksa varsayılan."""
    return _prefs().get(key, default)


def set_pref(key: str, value) -> None:
    d = _prefs()
    d[key] = value
    _prefs_path().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def windows_animations_enabled() -> bool:
    """Windows 'Animasyon efektleri' ayarı (SPI_GETCLIENTAREAANIMATION); okunamazsa açık sayılır."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        val = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(val), 0)
        return bool(val.value) if ok else True
    except Exception:  # noqa: BLE001
        return True


def animations_enabled() -> bool:
    """Kullanıcı ayarı varsa o; yoksa Windows ayarı (animasyonlar kapalıysa uygulamada da kapalı)."""
    env = os.environ.get("K_ANTET_ANIMASYON")         # testler ve tanı: "0" kapalı, "1" açık
    if env in ("0", "1"):
        return env == "1"
    v = _prefs().get("animasyon")
    return windows_animations_enabled() if v is None else bool(v)


def user_name() -> str:
    """İşlem geçmişine yazılan ve arayüzde gösterilen ad: ayardaki ad, yoksa Windows kullanıcı adı."""
    v = str(_prefs().get("kullanici_adi") or "").strip()
    if v:
        return v
    try:
        return getpass.getuser() or "kullanıcı"
    except Exception:  # noqa: BLE001
        return "kullanıcı"


def set_user_name(name: str) -> None:
    """Adı ayara yazar; boş verilirse Windows kullanıcı adına döner."""
    set_pref("kullanici_adi", (name or "").strip())


def _tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def initials(name: str) -> str:
    """Baş harfler: iki ve daha çok sözcükte ilk ve son sözcüğün ilk harfi, tek sözcükte ilk harf."""
    parts = [p for p in re.split(r"[\s._-]+", (name or "").strip()) if p]
    if not parts:
        return "?"
    return _tr_upper(parts[0][0] + (parts[-1][0] if len(parts) > 1 else ""))
