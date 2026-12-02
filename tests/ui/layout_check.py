"""Arayüz yerleşim bütünlüğü denetimi (sentetik veriyle; gerçek çizim kullanılmaz).

Uygulamayı belirli bir ekran/ölçek koşulunda açar, her sayfayı gezer ve görünür bütün bileşenlerde şunları denetler:
  - pencere, ekranın kullanılabilir alanına sığıyor (en küçük boyut ekrandan büyük değil),
  - bileşen üst bileşeninin içinde kalıyor (kaydırma alanı içindekiler hariç),
  - aynı üst bileşendeki yerleşim kardeşleri kesişmiyor,
  - etiket ve düğme metni sığıyor (alt satıra geçme, kısaltma veya ipucu yoksa),
  - giriş bileşenlerinin yüksekliği sizeHint().height() altında değil,
  - modelinde satır olan tablo en az bir satırı görünür gösteriyor; dosya ağacında aynı görünen iki satır yok.

Ölçek Qt başlamadan ayarlanmalıdır; bu yüzden her koşul ayrı süreçte çalışır:
  python -m tests.ui.layout_check --size 1366x728,1920x1080 --scale 1.25 [--native] [--out klasör] [--tag ad]

Varsayılan kip ekransızdır (offscreen) ve Windows'un davranışını benzetir: "size" fiziksel kullanılabilir alandır;
pencere mantıksal size/scale boyutuna büyütülür (ekranı kaplayan pencere). En küçük boyutu bundan büyükse Windows
pencereyi yine de ekran boyutuna getirir ve yerleşim bileşenleri ezer; benzetim de kısıtları bırakarak aynısını yapar.
--native gerçek Windows platformunda pencereyi büyütür (yalnız tanı için).
Sonuç JSON olarak stdout'a (ve --out verildiyse dosyaya) yazılır.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = ("dash", "inspect", "fix", "reports", "conv", "refs", "rules", "help")


def _args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1366x728")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--native", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--pages", default=",".join(PAGES))
    return ap.parse_args(argv)


def _desc(w) -> str:
    from PySide6.QtWidgets import QAbstractButton, QLabel
    t = ""
    if isinstance(w, (QLabel, QAbstractButton)):
        t = " ".join((w.text() or "").split())[:40]
    chain, p = [], w
    while p is not None and len(chain) < 4:
        if p.objectName() and not p.objectName().startswith("qt_"):
            chain.append(p.objectName())
        p = p.parentWidget()
    return f"{type(w).__name__}'{t}'" + (f" <{'/'.join(chain)}>" if chain else "")


def _in_scroll(w) -> bool:
    from PySide6.QtWidgets import QAbstractScrollArea
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QAbstractScrollArea):
            return True
        p = p.parentWidget()
    return False


def _layout_widgets(lay) -> list:
    out = []
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.widget() is not None:
            out.append(it.widget())
        elif it.layout() is not None:
            out.extend(_layout_widgets(it.layout()))
    return out


def check_widgets(win) -> list[str]:
    """Görünür bileşenlerdeki yerleşim ihlalleri (insan okunur satırlar)."""
    from PySide6.QtWidgets import (QAbstractButton, QAbstractScrollArea, QAbstractSpinBox, QComboBox, QLabel,
                                   QLineEdit, QStackedLayout, QTableView, QTreeWidget, QWidget)
    bad: list[str] = []
    widgets = [w for w in win.findChildren(QWidget) if w.isVisible() and w.width() > 0]
    for w in widgets:
        par = w.parentWidget()
        if par is not None and not w.isWindow() and not _in_scroll(w) and not isinstance(par, QAbstractScrollArea):
            if not par.rect().adjusted(-1, -1, 1, 1).contains(w.geometry()):
                bad.append(f"üst bileşenin dışına taşıyor: {_desc(w)} {w.geometry().getRect()} ⊄ {par.rect().getRect()}")
        if isinstance(w, (QComboBox, QLineEdit, QAbstractSpinBox)) or (isinstance(w, QAbstractButton) and w.text()):
            if w.height() + 1 < w.sizeHint().height():
                bad.append(f"ezilmiş (yükseklik {w.height()} < {w.sizeHint().height()}): {_desc(w)}")
        if isinstance(w, QAbstractButton):
            if not (w.text() or "").strip() and not (w.accessibleName() or w.toolTip()):
                bad.append(f"düğmede metin yok: {_desc(w)}")
            elif (w.text() or "").strip() and w.width() + 1 < w.sizeHint().width() and not w.toolTip():
                bad.append(f"düğme metni kesik (genişlik {w.width()} < {w.sizeHint().width()}): {_desc(w)}")
        if isinstance(w, QLabel) and (w.text() or "").strip() and w.pixmap().isNull():
            if w.wordWrap():
                need = w.heightForWidth(w.width())
                if need > w.height() + 2:
                    bad.append(f"metin sığmıyor (yükseklik {w.height()} < {need}): {_desc(w)}")
            else:
                if w.width() + 1 < w.sizeHint().width() and not w.toolTip():
                    bad.append(f"metin kesik (genişlik {w.width()} < {w.sizeHint().width()}): {_desc(w)}")
                if w.height() + 1 < w.minimumSizeHint().height():
                    bad.append(f"metin ezilmiş (yükseklik {w.height()} < {w.minimumSizeHint().height()}): {_desc(w)}")
        if isinstance(w, QTableView) and w.model() is not None and w.model().rowCount() > 0:
            rows = range(w.model().rowCount())
            if all(w.isRowHidden(r) for r in rows):
                bad.append(f"tablodaki bütün satırlar gizli (filtre): {_desc(w)}")
            elif w.viewport().height() < max(8, min(w.rowHeight(r) for r in rows if not w.isRowHidden(r))):
                bad.append(f"tabloda satır görünmüyor (görünüm yüksekliği {w.viewport().height()}): {_desc(w)}")
        if isinstance(w, QTreeWidget) and w.topLevelItemCount():
            if w.viewport().height() < 12:
                bad.append(f"ağaçta satır görünmüyor: {_desc(w)}")
            fm, col = w.fontMetrics(), w.columnWidth(0)
            seen: dict = {}
            for i in range(w.topLevelItemCount()):
                it = w.topLevelItem(i)
                stack = [(it, 0)]
                while stack:
                    x, depth = stack.pop()
                    full = x.text(0)
                    shown = fm.elidedText(full, w.textElideMode(), max(10, col - w.indentation() * (depth + 1) - 8))
                    if shown in seen and seen[shown] != full:
                        bad.append(f"ağaçta aynı görünen iki satır: '{shown}' ({seen[shown]} / {full})")
                    seen.setdefault(shown, full)
                    stack.extend((x.child(k), depth + 1) for k in range(x.childCount()))
        lay = w.layout()
        if lay is not None and not isinstance(lay, QStackedLayout):
            kids = [k for k in _layout_widgets(lay) if k.isVisible() and k.parentWidget() is w]
            for i, a in enumerate(kids):
                for b in kids[i + 1:]:
                    r = a.geometry().intersected(b.geometry())
                    if r.width() > 2 and r.height() > 2:
                        bad.append(f"kardeşler üst üste: {_desc(a)} ∩ {_desc(b)} ({r.width()}x{r.height()})")
    return sorted(set(bad))


def _fonts() -> dict:
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

    from antet.ui_theme import SANS, SERIF
    out = {}
    for fam in (SANS, SERIF):
        out[fam] = {"var": QFontDatabase.hasFamily(fam), "cozulen": QFontInfo(QFont(fam)).family()}
    return out


def _prepare_data(tmp: Path) -> Path:
    from openpyxl import Workbook

    from tests import synth
    g = tmp / "girdi"
    synth.drawing(g / "TR002-P00-00222RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA"})
    # dosya adı ile antetteki parça numarası farklı: KRİTİK bulgu (staj ekranı G2'deki örnekle aynı tür)
    synth.drawing(g / "TR002-P00-00400RA.pdf", values={"PARCA_NO": "TR002-P00-00222RA", "MALZEME": "S355J"})
    synth.drawing(g / "TR002-P00-00410RA.pdf", values={"PARCA_NO": "TR002-P00-00410RA"})
    synth.drawing(g / "TR002-P00-00420RA.pdf", values={"PARCA_NO": "TR002-P00-00420RA"})
    wb = Workbook()
    ws = wb.active
    ws.append(["Alan", "Eski Değer", "Yeni Değer"])
    ws.append(["MALZEME", "S235JR", "S355J2"])
    wb.save(tmp / "liste.xlsx")
    return g


def _initials_expected() -> str:
    try:
        from antet.config import initials, user_name
    except ImportError:                                   # eski sürüm: ad kaynağı yok
        return "?"
    return initials(user_name())


def _isolate_settings() -> None:
    """Her denetim boş bir ayar klasörüyle başlar: önceki çalıştırmaların bölücü konumu, teması vb. sonucu etkilemez."""
    os.environ["K_ANTET_AYAR_DIZINI"] = tempfile.mkdtemp(prefix="yerlesim_ayar_")


def run(sizes: list, scale: float, native: bool, out: str, tag: str, pages) -> dict:
    _isolate_settings()
    os.environ["QT_SCALE_FACTOR"] = f"{scale:g}"
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    if not native:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
    else:
        os.environ.pop("QT_QPA_PLATFORM", None)
    sys.path.insert(0, str(ROOT))
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QFileDialog, QLayout, QMessageBox, QScrollArea, QWidget

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)  # main() ile aynı
    app = QApplication.instance() or QApplication([])
    for name in ("information", "warning", "critical"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    tmp = Path(tempfile.mkdtemp(prefix="yerlesim_"))
    girdi = _prepare_data(tmp)
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(tmp / "liste.xlsx"), ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(tmp / "cikti"))
    tm = QTimer()
    tm.timeout.connect(lambda: app.activeModalWidget() and app.activeModalWidget().done(0))
    tm.start(150)

    from antet import gui, kodexcel
    gui.setup_app(app)                                  # uygulamanın açılıştaki yazı tipi, tema ve simgesi
    kodexcel._profiles_path = lambda: tmp / "profiller.json"

    def wait(cond, limit=300):
        t0 = time.time()
        while not cond() and time.time() - t0 < limit:
            app.processEvents()
            time.sleep(0.02)
        for _ in range(5):
            app.processEvents()

    win = gui.MainWindow()
    res = {"scale": scale, "native": native, "fonts": _fonts(), "runs": []}
    mins = (win.minimumSize().width(), win.minimumSize().height())
    if not native:
        # Windows büyütülmüş pencereyi en küçük boyuttan bağımsız olarak ekran boyutuna getirir: aynısı benzetilir
        win.setMinimumSize(0, 0)
        win.layout().setSizeConstraint(QLayout.SetNoConstraint)
    win.show()
    win.start_audit([str(girdi)])
    wait(lambda: win._thread is None)
    crit = next(x for x in win.run.docs if "00400RA" in x.doc_key)
    outdir = Path(out) if out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
    for size in sizes:
        W, H = (int(v) for v in size.lower().split("x"))
        target = (round(W / scale), round(H / scale))      # ekranı kaplayan pencerenin mantıksal boyutu
        run_ = {"size": size, "target_logical": list(target), "min_logical": list(mins), "window_bad": [], "pages": {}}
        if mins[0] > target[0] or mins[1] > target[1]:
            run_["window_bad"].append(f"pencerenin en küçük boyutu {mins[0]}x{mins[1]} ekranın kullanılabilir alanından "
                                      f"({target[0]}x{target[1]}) büyük")
        if native:
            win.showMaximized()
        else:
            win.resize(*target)
        wait(lambda: False, limit=0.5)
        run_["window_logical"] = [win.width(), win.height()]
        av = win.findChild(QWidget, "Avatar")
        want = _initials_expected()
        if av is None or av.text() != want:
            run_["window_bad"].append(f"kullanıcı simgesi '{av.text() if av else '?'}' ≠ kullanıcı adının baş harfleri "
                                      f"'{want}'")
        for page in pages:
            if page in ("inspect", "fix"):
                win.navigate("dash")
                wait(lambda: False, limit=0.1)
                win.select_doc(crit, 1)                   # belge başka sayfadayken açılır (gerçek akış)
            win.navigate(page)
            wait(lambda: False, limit=0.3)
            extra = []
            if page == "inspect":
                v = win.view
                if v.pix_item is not None:
                    vis = v.mapToScene(v.viewport().rect()).boundingRect()
                    if not vis.adjusted(-3, -3, 3, 3).contains(v.scene().sceneRect()):
                        extra.append("belge açıldığında sayfanın tamamı görünmüyor (sığdırılmadı)")
                if win.tbl_find.rowCount():
                    win.tbl_find.selectRow(0)
            elif page == "fix":
                win.tbl_fields.selectRow(0)
            elif page == "reports":
                win.fill_reports()
            elif page == "conv":
                win.conv_load(str(tmp / "liste.xlsx"))
            wait(lambda: not getattr(win, "_pv_busy", False) and win._thread is None, limit=60)
            sc_ = win.stack.currentWidget()
            if isinstance(sc_, QScrollArea) and sc_.widget() is not None:
                need, have = sc_.widget().minimumSizeHint().width(), sc_.viewport().width()
                if need > have + 1:                     # sayfa yatay kayıyor: sağdaki düğme ve süzgeçler görünmez
                    extra.append(f"sayfa yatay taşıyor (içerik en az {need} px, görünür {have} px)")
            run_["pages"][page] = sorted(set(extra + check_widgets(win)))
            if outdir:
                sc = f"{scale:g}".replace(".", ",")
                win.grab().save(str(outdir / f"{tag + '_' if tag else ''}{page}_{W}x{H}_{sc}.png"))
        res["runs"].append(run_)
    tm.stop()
    win.close()
    return res


def main(argv=None) -> int:
    a = _args(argv)
    res = run([x for x in a.size.split(",") if x], a.scale, a.native, a.out, a.tag, [p for p in a.pages.split(",") if p])
    txt = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        sc = f"{a.scale:g}".replace(".", ",")
        (Path(a.out) / f"{a.tag + '_' if a.tag else ''}yerlesim_{sc}{'_native' if a.native else ''}.json").write_text(
            txt, encoding="utf-8")
    sys.stdout.buffer.write(txt.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
