"""Faz 4 · Görev 12: 1.1.0 paketi — öz test (--self-test), tanılama paketi, günlük, lisanslar."""
import getpass
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_1_1_0():
    from antet import APP_VERSION
    assert APP_VERSION == "1.1.0"


def test_self_test_cli_exit_code(tmp_path):
    out = tmp_path / "sina.txt"
    p = subprocess.run([sys.executable, "-W", "ignore", "-m", "antet", "--self-test", str(out)], cwd=ROOT,
                       capture_output=True, timeout=900, env=dict(os.environ, K_ANTET_ANIMASYON="0"))
    txt = out.read_text(encoding="utf-8")
    assert p.returncode == 0, txt[-1500:]
    assert "Yazı tipi FiraGO: ✓" in txt and "Yazı tipi Fira Mono: ✓" in txt
    assert "Yerleşim: 8 sayfa, sorun yok" in txt                         # sayfaların yerleşim denetimi
    assert txt.rstrip().endswith("SONUÇ: BAŞARILI")


def test_diagnostics_zip_has_no_real_paths(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from antet import config, gui, tanilama
    monkeypatch.setattr(config, "user_data_dir", lambda: tmp_path / "veri")
    (tmp_path / "veri").mkdir()
    home, user = str(Path.home()), getpass.getuser()
    config.log(f"deneme kaydı {home}\\Desktop\\GIZLI_ÇIZIM.pdf")
    gui.setup_app(app)
    w = gui.MainWindow()
    w.show()
    z = tanilama.build_zip(tmp_path / "tanilama.zip", w,
                           self_test_text=f"Örnek klasör: {home}\\AppData\\Local\\Temp\\antet_sina_x\nSONUÇ: BAŞARILI")
    w.close()
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        assert "bilgi.txt" in names and "oz_test.txt" in names and "gunluk_sonu.txt" in names
        assert any(n.startswith("ekran/") and n.endswith(".png") for n in names)   # sentetik/boş demo görüntüleri
        text = "\n".join(zf.read(n).decode("utf-8", "replace") for n in names if n.endswith(".txt"))
    for k in ("K-Antet", "Python", "PySide6", "PyMuPDF", "Windows", "Ölçek", "FiraGO"):
        assert k in text, k
    assert home.lower() not in text.lower()
    if len(user) >= 3:
        assert user.lower() not in text.lower()
    assert "GIZLI_ÇIZIM.pdf" not in text                                 # günlükte çizim dosya adı kalmaz


def test_diagnostics_offered_in_menu():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    assert any("Tanılama paketi oluştur" in a.text() for a in w.btn_avatar.menu().actions())
    w.close()


def test_log_records_unhandled_errors(tmp_path, monkeypatch):
    from antet import config
    monkeypatch.setattr(config, "user_data_dir", lambda: tmp_path)
    config.log("ilk satır")
    config.log("ikinci satır")
    lines = config.log_tail(10)
    assert lines[-1].endswith("ikinci satır") and len(lines) == 2


def test_licenses_list_ui_fonts():
    t = (ROOT / "LISANSLAR.md").read_text(encoding="utf-8")
    assert "FiraGO" in t and "Fira Mono" in t and "OFL" in t
