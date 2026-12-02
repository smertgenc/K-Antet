"""Testler kullanıcının gerçek ayarlarına (kayıt defteri, %APPDATA%) yazmaz; ekran testleri önceki testlerin kaydettiği
bölücü konumu gibi değerlerden etkilenmez (tam takımda ekran regresyonunun kırılma nedeni, 2026-11-30)."""
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]


def test_settings_dir_env_isolates_qsettings_and_prefs(tmp_path, monkeypatch):
    monkeypatch.setenv("K_ANTET_AYAR_DIZINI", str(tmp_path))
    from antet import config
    assert config.user_data_dir() == tmp_path                            # ayarlar.json, günlük, profiller
    s = config.app_settings()
    s.setValue("deneme/anahtar", 1)
    s.sync()
    assert Path(s.fileName()).resolve().parent == tmp_path.resolve()     # kayıt defteri değil, bu klasör
    app = QApplication.instance() or QApplication([])
    from antet import gui
    gui.setup_app(app)
    w = gui.MainWindow()
    assert Path(w.settings.fileName()).resolve().parent == tmp_path.resolve()
    w.close()


def test_test_session_never_uses_real_settings():
    d = os.environ.get("K_ANTET_AYAR_DIZINI")
    assert d and Path(d).exists()                                        # conftest yalıtılmış klasör verir
    assert not str(Path(d)).lower().startswith(str(Path(os.environ.get("APPDATA", "~"))).lower())


def test_layout_check_starts_with_fresh_settings(tmp_path):
    """Yerleşim/ekran denetimi alt süreci kendi boş ayar klasörüyle başlar (önceki testlerin bölücü konumu gelmez)."""
    shared = tmp_path / "ortak"
    shared.mkdir()
    (shared / "qt_ayarlar.ini").write_text("[inceleme]\nayirici=@Variant(bozuk)\n", encoding="utf-8")
    code = ("import os, sys; sys.argv=['x']; from tests.ui import layout_check as lc; "
            "lc._isolate_settings(); print(os.environ['K_ANTET_AYAR_DIZINI'])")
    p = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, timeout=120,
                       env=dict(os.environ, K_ANTET_AYAR_DIZINI=str(shared)))
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-800:]
    got = Path(p.stdout.decode().strip())
    assert got != shared and got.exists() and not any(got.iterdir())
