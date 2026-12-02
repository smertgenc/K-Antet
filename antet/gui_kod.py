"""Kod dönüşümü sayfası (ek prompt B.1–B.7 arayüzü).

Mantık `kodexcel` (okuma/doğrulama), `koddonusum` (eşleştirme/önizleme) ve `kodtoplu` (uygulama/rapor) içindedir; bu
dosya yalnız arayüzü kurar. MainWindow bu sınıfı karışım (mixin) olarak alır; `_plain_page`, `_page_header`,
`_run_thread`, `select_doc`, `goto_page`, `view`, `run`, `auditor`, `cat` MainWindow'dan gelir.
"""
from __future__ import annotations

import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QLabel, QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView,
                               QLineEdit, QMessageBox, QSpinBox, QTableWidget, QTabWidget, QTextBrowser, QVBoxLayout,
                               QWidget)

from . import koddonusum as kd
from . import kodexcel as kx
from . import kodtoplu as kt
from .report import (T6_HEADERS, T6_TITLE, T7_HEADERS, T7_TITLE, T8_HEADERS, T8_TITLE, export_conversion_pdf,
                     export_conversion_xlsx)
from .textnorm import fold
from .ui_bilesen import BadgeDelegate, CodeDelegate, DimSteps
from .ui_theme import themed, MUTED, PRIMARY, TEXT, TEXT_SOFT, Card, T, button, font_pt, label

NONE = "—"
CONV_RUN_LABEL = "Kod dönüşümü çıktısı denetimi"
CHAIN = {"Seçilmedi (zincir satırları uygulanmaz)": None, "Yalnız tek adım": "tek_adim",
         "Zinciri sonuna kadar uygula": "sonuna_kadar"}
REV = {"Seçilmedi (revizyon ekli eşleşmeler uygulanmaz)": None, "Eski eki yeni koda taşı": "tasi", "Eki kaldır": "kaldir",
       "Excel'deki değeri olduğu gibi kullan": "excel"}
POLICY = {"Yalnız tüm değişiklikleri uygulanabilen belgeleri üret": "tam_belge", "Uygulanabilenlerle üret": "uygulanabilen"}
ACT_COL = 10
STEPS = ["Excel yükle", "Sütunları eşle", "Doğrula ve önizle", "Seç ve uygula", "Raporu al"]
LEGEND = ("Eşleşme türü: <b>Tam</b> = hücre Excel'deki eski değerle aynı · <b>Kısmi</b> = kod hücrede başka metinle "
          "birlikte (ayrıca onaylayın) · <b>Revizyon ekli</b> = çizimde koda RA gibi ek var · <b>OCR doğrulaması</b> = "
          "okuma güveni düşük · <b>Çoklu</b> = hücrede birden çok kod. <b>İşlem</b> sütununa tıklayınca Uygula/Atla "
          "değişir; diğer sütunlara tıklayınca hücre çizimde gösterilir.")


class BatchWorker(QObject):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, pv, out_root, auditor, table, mapping, catalog, resume=None):
        super().__init__()
        self.pv, self.out_root, self.auditor, self.table, self.mapping, self.catalog = pv, out_root, auditor, table, mapping, catalog
        self.resume = resume
        self.cancelled = False

    def run(self):
        try:
            br = kt.run_batch(self.pv, self.out_root, auditor=self.auditor, catalog=self.catalog, table=self.table,
                              mapping=self.mapping, cancel=lambda: self.cancelled, resume=self.resume)
            run2 = None
            if not br.cancelled and any(r.output for r in br.results):
                run2 = self.auditor.audit_paths([str(br.out_dir)], label=CONV_RUN_LABEL)   # ayrı rapor (B.7)
            self.done.emit((br, run2))
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


class PreviewWorker(QObject):
    """Eşleştirme ve sığma tahmini arka planda (çok belgede arayüz donmasın)."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, docs, rows, options, catalog):
        super().__init__()
        self.docs, self.rows, self.options, self.catalog = docs, rows, options, catalog
        self.cancelled = False

    def run(self):
        try:
            pv = kd.build_preview(self.docs, self.rows, self.options, self.catalog)
            kd.estimate_fit(pv, self.docs, self.catalog)
            self.done.emit(pv)
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


def _short_rev_note(note: str) -> str:
    """Önizleme tablosu için kısa revizyon notu; tam metin hücre ipucunda kalır."""
    low = note.lower()
    if "kaynak çizim gerekli" in low:
        short = "Kaynak çizim gerekli"
    elif "montaj" in low:
        short = "Montajda revizyon gerekir"
    elif "revizyon gerekmez" in low:
        short = "Revizyon gerekmez"
    elif "revizyon gerekir" in low:
        short = "Revizyon gerekir"
    else:
        short = note[:40] or "—"
    if "önerilen revizyon açıklaması" in low:
        short += " · öneri var"
    return short


def _table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setWordWrap(True)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    return t


class ConvPageMixin:
    # ------------------------------------------------------------ kurulum
    def _page_conv(self):
        from .gui import _item  # noqa: F401  (aynı yardımcı tablo hücresi)
        self._conv_path = None
        self._conv_tbl = None
        self._conv_pv = None
        self._conv_br = None
        self._conv_cr = None
        self._conv_hist = []
        self.conv_run = None
        page, v = self._plain_page()
        bl = button("  Excel yükle…", "Primary", "plus")
        bl.clicked.connect(lambda: self.conv_load())
        bt = button("  Şablon indir", "Secondary", "download")
        bt.clicked.connect(lambda: self.conv_template())
        hdr, _t = self._page_header("EXCEL İLE TOPLU DÖNÜŞÜM", "Kod dönüşümü",
                                    "Alan bazlı dönüşüm: önce doğrulanır ve önizlenir, yalnız onaylanan satırlar ayrı "
                                    "klasöre yazılır. Kaynak PDF ve Excel değişmez.", [bt, bl], title_size=36)
        v.addWidget(hdr)
        self.lbl_conv_steps = DimSteps(STEPS, 0)           # adımlar ölçü zinciri; text() "✓ 1 … › ● 2 …"
        v.addWidget(self.lbl_conv_steps)
        self.conv_tabs = QTabWidget()
        self.conv_tabs.currentChanged.connect(
            lambda i: i == 1 and QTimer.singleShot(0, self.tbl_conv_preview.resizeRowsToContents))
        self.conv_tabs.addTab(self._conv_tab_map(), "1 · Excel ve sütun eşleme")
        self.conv_tabs.addTab(self._conv_tab_preview(), "2 · Önizleme ve seçim")
        self.conv_tabs.addTab(self._conv_tab_result(), "3 · Sonuç ve rapor")
        card = Card(padding=16, spacing=8)
        card.lay.addWidget(self.conv_tabs)
        v.addWidget(card, 1)
        self._conv_update_steps()
        return page

    def _conv_tab_map(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        from .ui_bilesen import EmptyState
        self.conv_empty = EmptyState("Önce denetim gerekli", "Kod dönüşümü denetlenmiş PDF'ler üzerinde yapılır. Genel "
                                     "bakış sayfasında dönüştürülecek PDF'leri denetleyin.", "Denetime git",
                                     lambda: self.navigate("dash"))
        lay.addWidget(self.conv_empty)
        self.lbl_conv_prereq = label("", 13, 600, TEXT_SOFT, wrap=True)
        lay.addWidget(self.lbl_conv_prereq)
        self.lbl_conv_file = label("Henüz Excel seçilmedi. Üstteki 'Excel yükle…' ile .xlsx, .xlsm veya UTF-8 .csv seçin.",
                                   13, 400, TEXT_SOFT, wrap=True)
        lay.addWidget(self.lbl_conv_file)
        row = QHBoxLayout()
        row.addWidget(label("Sayfa", 13, 600, TEXT_SOFT))
        self.cb_conv_sheet = QComboBox()
        self.cb_conv_sheet.setMinimumWidth(200)
        row.addWidget(self.cb_conv_sheet)
        row.addWidget(label("Başlık satırı", 13, 600, TEXT_SOFT))
        self.sp_conv_header = QSpinBox()
        self.sp_conv_header.setRange(1, 1000)
        row.addWidget(self.sp_conv_header)
        b = button("Yeniden oku", "Secondary")
        b.clicked.connect(lambda: self.conv_reread())
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        g = QGridLayout()
        g.setSpacing(0)
        self.cb_map = {}
        for i, role in enumerate(kx.ROLES):
            # antet hücresi: küçük etiket üstte, açılır kutu altta (her kutunun görünür etiketi var)
            cell = QWidget()
            cell.setObjectName("Cell")
            cell.setAttribute(Qt.WA_StyledBackground, True)
            themed(cell, "QWidget#Cell {{ border: 1px solid {sheet_line}; background: {sheet}; }}")
            cv = QVBoxLayout(cell)
            cv.setContentsMargins(10, 6, 10, 8)
            cv.setSpacing(4)
            cap = kx.ROLE_LABELS[role].replace("i", "İ").upper()
            lab = QLabel(cap + ("" if role in ("eski", "yeni") else "  (isteğe bağlı)"))
            lab.setFont(font_pt(7.25))
            themed(lab, "color: {ink2}; background: transparent; border: none;")
            cv.addWidget(lab)
            cb = QComboBox()
            cb.addItem(NONE)
            cb.setMinimumWidth(200)
            cb.setAccessibleName(kx.ROLE_LABELS[role])
            cv.addWidget(cb)
            g.addWidget(cell, i // 2, i % 2)
            self.cb_map[role] = cb
        lay.addLayout(g)
        opts = QGridLayout()
        self.cb_conv_field = QComboBox()
        for f in kx.conv_settings(self.cat)["fields"]:
            self.cb_conv_field.addItem(f.replace("_", " "), f)
        self.cb_conv_chain, self.cb_conv_rev, self.cb_conv_policy, self.cb_conv_type = (QComboBox() for _ in range(4))
        self.cb_conv_chain.addItems(list(CHAIN))
        self.cb_conv_rev.addItems(list(REV))
        self.cb_conv_policy.addItems(list(POLICY))
        self.cb_conv_type.addItems(kx.conv_settings(self.cat)["change_types"])
        for i, (txt, wdg) in enumerate((("Alan sütunu yoksa bütün dosyanın alanı", self.cb_conv_field),
                                        ("Değişiklik türü", self.cb_conv_type), ("Zincir satırları", self.cb_conv_chain),
                                        ("Revizyon eki", self.cb_conv_rev), ("Yarım belge", self.cb_conv_policy))):
            opts.addWidget(label(txt, 13, 600, TEXT_SOFT), i, 0)
            opts.addWidget(wdg, i, 1)
        self.chk_conv_hidden = QCheckBox("Gizli satırları dahil et")
        opts.addWidget(self.chk_conv_hidden, 5, 1)
        self.chk_conv_bom = QCheckBox("BOM satırlarını da değiştir (montaj resminde revizyon gerektirir, TA100)")
        opts.addWidget(self.chk_conv_bom, 6, 1)
        self.chk_conv_revblock = QCheckBox("Sağ üst revizyon bloğunu güncelle (güvenle düzenlenemezse Kaynak çizim gerekli)")
        opts.addWidget(self.chk_conv_revblock, 7, 1)
        lay.addLayout(opts)
        lay.addWidget(label("Eşleme önerisi başlık adlarından yapılır; onaylanan eşleme profil olarak saklanır. Kodlar "
                            "kendiliğinden düzeltilmez.", 12.5, 400, MUTED, wrap=True))
        b2 = button("  Doğrula ve önizle", "Primary")
        b2.clicked.connect(lambda: self.conv_preview())
        lay.addWidget(b2, 0, Qt.AlignLeft)
        lay.addStretch(1)
        return w

    def _conv_tab_preview(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.ed_conv_filter = QLineEdit()
        self.ed_conv_filter.setPlaceholderText("Süz: dosya, alan, değer veya eşleşme türü")
        self.ed_conv_filter.textChanged.connect(self._conv_filter)
        row.addWidget(self.ed_conv_filter, 1)
        for txt, fn in (("Görünenleri seç", lambda: self.conv_select_visible(True)),
                        ("Görünenleri atla", lambda: self.conv_select_visible(False)),
                        ("Geri al", lambda: self.conv_undo()), ("Taslağı iptal et", lambda: self.conv_cancel())):
            b = button(txt, "Secondary")
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.addStretch(1)
        for txt, fn in (("İşlemi durdur", lambda: self.conv_stop()), ("Yarım kalanı sürdür…", lambda: self.conv_resume())):
            b = button(txt, "Secondary")
            b.clicked.connect(fn)
            row2.addWidget(b)
        ba = button("  Seçili satırları uygula…", "Primary")
        ba.clicked.connect(lambda: self.conv_apply())
        row2.addWidget(ba)
        lay.addLayout(row2)
        self.lbl_conv_counts = label("Henüz önizleme yok. '1 · Excel ve sütun eşleme' sekmesinde 'Doğrula ve önizle'ye basın.",
                                     13.5, 600, TEXT, wrap=True)
        lay.addWidget(self.lbl_conv_counts)
        self.lbl_conv_legend = label(LEGEND, 12, 400, MUTED, wrap=True)
        lay.addWidget(self.lbl_conv_legend)
        self.tbl_conv_preview = _table(kd.PREVIEW_HEADERS)
        for name in ("PDF Dosya Adı", "Mevcut Değer (ham)", "Yeni Değer", "Çıktı Dosya Adı"):
            self.tbl_conv_preview.setItemDelegateForColumn(kd.PREVIEW_HEADERS.index(name), CodeDelegate(self.tbl_conv_preview))
        self.tbl_conv_preview.setItemDelegateForColumn(ACT_COL, BadgeDelegate(self.tbl_conv_preview))
        hh = self.tbl_conv_preview.horizontalHeader()
        for j in (0, 2, 3, 6, 7, ACT_COL):                       # kısa sütunlar içeriğe göre
            hh.setSectionResizeMode(j, QHeaderView.ResizeToContents)
        for j in (1, 4, 5, 8, 9):                                # metin sütunları kalan alanı paylaşır
            hh.setSectionResizeMode(j, QHeaderView.Stretch)
        self.tbl_conv_preview.cellClicked.connect(self.conv_row_clicked)
        lay.addWidget(self.tbl_conv_preview, 3)
        self.lbl_conv_unmatched = label("", 12.5, 400, MUTED, wrap=True)
        lay.addWidget(self.lbl_conv_unmatched)
        lay.addWidget(label("Excel doğrulama ve eşleşmeyen satırlar", 13, 600, TEXT_SOFT))
        self.tbl_conv_issues = _table(T7_HEADERS)
        lay.addWidget(self.tbl_conv_issues, 2)
        return w

    def _conv_tab_result(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.lbl_conv_out = label("Henüz dönüşüm yapılmadı.", 13.5, 600, TEXT, wrap=True)
        row.addWidget(self.lbl_conv_out, 1)
        self.btn_conv_open = button("  Çıktı klasörünü aç", "Secondary")
        self.btn_conv_open.setEnabled(False)
        self.btn_conv_open.clicked.connect(lambda: self.conv_open_output())
        row.addWidget(self.btn_conv_open)
        for kind, txt in (("pdf", "  PDF raporu indir"), ("xlsx", "  Excel (.xlsx) indir")):
            b = button(txt, "Secondary", "download")
            b.clicked.connect(lambda _=False, k=kind: self.conv_export(k))
            row.addWidget(b)
        lay.addLayout(row)
        self.conv_rtabs = QTabWidget()
        self.conv_sum = QTextBrowser()
        self.conv_rtabs.addTab(self.conv_sum, "Özet")
        self.rt_conv = {}
        for key, title, headers in (("t6", T6_TITLE, T6_HEADERS), ("t7", T7_TITLE, T7_HEADERS), ("t8", T8_TITLE, T8_HEADERS)):
            t = _table(headers)
            self.rt_conv[key] = t
            self.conv_rtabs.addTab(t, {"t6": "Tablo 6 · Sonuçlar", "t7": "Tablo 7 · Excel sorunları",
                                       "t8": "Tablo 8 · Nerede kullanılıyor"}[key])
            self.conv_rtabs.setTabToolTip(self.conv_rtabs.count() - 1, title)
        lay.addWidget(self.conv_rtabs, 1)
        return w

    # ------------------------------------------------------------ Excel ve eşleme
    def conv_load(self, path: str | None = None):
        if not path:
            path, _f = QFileDialog.getOpenFileName(self, "Kod dönüşüm Excel'ini seçin", "",
                                                   "Excel veya CSV (*.xlsx *.xlsm *.csv *.xls)")
        if not path:
            return
        self._conv_path = path
        self._conv_read()

    def conv_reread(self):
        if self._conv_path:
            self._conv_read(self.cb_conv_sheet.currentText() or None, self.sp_conv_header.value())

    def _conv_read(self, sheet=None, header=None):
        try:
            tbl = kx.read_table(self._conv_path, sheet, header)
        except kx.ExcelError as e:
            QMessageBox.warning(self, "Excel okunamadı", str(e))
            return
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Excel okunamadı", f"{type(e).__name__}: {e}")
            return
        self._conv_tbl = tbl
        self.cb_conv_sheet.blockSignals(True)
        self.cb_conv_sheet.clear()
        self.cb_conv_sheet.addItems(tbl.sheets)
        self.cb_conv_sheet.setCurrentText(tbl.sheet)
        self.cb_conv_sheet.blockSignals(False)
        self.sp_conv_header.setValue(tbl.header_row)
        prof = kx.find_profile(tbl.headers)
        mp = prof[1] if prof else kx.suggest_mapping(tbl.headers)
        for role, cb in self.cb_map.items():
            cb.clear()
            cb.addItem(NONE)
            cb.addItems(tbl.headers)
            cb.setCurrentText(mp.get(role, NONE))
        notes = [f"{Path(tbl.path).name} · {len(tbl.rows)} veri satırı · başlık satırı {tbl.header_row} · SHA-256 {tbl.sha256[:12]}…"]
        if prof:
            notes.append(f"Kayıtlı eşleme profili önerildi: {prof[0]}")
        if tbl.hidden_rows:
            notes.append("Gizli satırlar: " + ", ".join(str(r) for r in tbl.hidden_rows))
        if tbl.hidden_cols:
            notes.append("Gizli sütunlar: " + ", ".join(tbl.hidden_cols))
        if tbl.merged:
            notes.append("Birleşik hücreler: " + ", ".join(tbl.merged))
        if tbl.filter_ref:
            notes.append(f"Filtre var: {tbl.filter_ref}")
        self.lbl_conv_file.setText("\n".join(notes))
        self.conv_tabs.setCurrentIndex(0)
        self._conv_pv = self._conv_br = self._conv_cr = None
        self.tbl_conv_preview.setRowCount(0)
        self._conv_update_steps()

    def _conv_mapping(self) -> dict:
        return {r: cb.currentText() for r, cb in self.cb_map.items() if cb.currentText() not in ("", NONE)}

    # ------------------------------------------------------------ önizleme
    def conv_preview(self):
        if self._conv_tbl is None:
            QMessageBox.information(self, "Kod dönüşümü", "Önce bir Excel dosyası yükleyin.")
            return
        if not getattr(self, "run", None) or not self.run.docs:
            QMessageBox.information(self, "Kod dönüşümü", "Önce Genel bakış sayfasından PDF'leri denetleyin.")
            return
        mp = self._conv_mapping()
        default_field = None if "alan" in mp else self.cb_conv_field.currentData()
        try:
            rows = kx.build_rows(self._conv_tbl, mp, default_field, self.chk_conv_hidden.isChecked())
        except ValueError as e:
            QMessageBox.warning(self, "Sütun eşlemesi eksik", str(e))
            return
        if self._thread is not None:
            QMessageBox.information(self, "Kod dönüşümü", "Süren bir işlem var; bitmesini bekleyin.")
            return
        kx.save_profile(Path(self._conv_tbl.path).stem, self._conv_tbl.headers, mp)
        opt = kd.ConvOptions(chain_mode=CHAIN[self.cb_conv_chain.currentText()], rev_suffix=REV[self.cb_conv_rev.currentText()],
                             change_type=self.cb_conv_type.currentText(), policy=POLICY[self.cb_conv_policy.currentText()],
                             include_bom=self.chk_conv_bom.isChecked(), update_rev_block=self.chk_conv_revblock.isChecked())
        self.lbl_conv_unmatched.setText("Eşleşmeler ve sığma tahmini hesaplanıyor…")
        self._worker = PreviewWorker(self.run.docs, rows, opt, self.cat)
        self._run_thread(self._worker, self._conv_preview_done)

    def _conv_preview_done(self, pv):
        self._conv_pv, self._conv_hist, self._conv_br = pv, [], None
        self._conv_fill_preview()
        issues = [[i.row, i.field, i.old, i.new, i.problem, i.status] for i in pv.issues]
        issues += [[r.row, r.field_label, r.old.text, r.new.text, "Hiçbir PDF'de bulunamadı", "Eşleşmedi"]
                   for r in pv.unmatched_rows]
        self._conv_fill(self.tbl_conv_issues, sorted(issues, key=lambda r: r[0]), [95, 110, 160, 160, 400, 110])
        um = pv.unmatched_docs
        self.lbl_conv_unmatched.setText(("Hiçbir satırla eşleşmeyen PDF'ler: " + ", ".join(um)) if um else "")
        self.conv_tabs.setCurrentIndex(1)
        QTimer.singleShot(0, self.tbl_conv_preview.resizeRowsToContents)   # görünür genişlikle satır yüksekliği

    def _conv_fill(self, t, rows, widths):
        from .gui import _item
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, val in enumerate(r):
                t.setItem(i, j, _item(val))
        if widths is None:
            t.resizeRowsToContents()
        else:
            self._fit_table(t, widths)

    def _conv_fill_preview(self):
        pv = self._conv_pv
        rows = kd.preview_rows(pv) if pv else []
        self._conv_fill(self.tbl_conv_preview, rows, None)          # genişlik: başlık kipleri (_conv_tab_preview)
        for i in range(len(rows)):
            it = self.tbl_conv_preview.item(i, 8)
            if it is not None:
                full = it.text()
                it.setText(_short_rev_note(full))
                it.setToolTip(full)
            self._conv_paint(i)
        self._conv_filter(self.ed_conv_filter.text())
        self._conv_update_counts()
        self._conv_update_steps()

    def _conv_paint(self, i):
        from .gui import _item
        m = self._conv_pv.matches[i]
        if m.status != kd.S_OK:
            it = _item(m.status, "#B91C1C", bold=True)                   # uygulanamaz: nedeni görünsün
        else:
            it = _item("Uygula" if m.selected else "Atla", PRIMARY if m.selected else MUTED, bold=m.selected)
        it.setToolTip(m.status + (f" · {m.note}" if m.note else ""))
        self.tbl_conv_preview.setItem(i, ACT_COL, it)

    def _conv_filter(self, text):
        t = self.tbl_conv_preview
        q = fold(text or "")
        for r in range(t.rowCount()):
            row_text = fold(" ".join(t.item(r, c).text() for c in range(t.columnCount()) if t.item(r, c)))
            t.setRowHidden(r, bool(q) and q not in row_text)

    def conv_row_clicked(self, row, col):
        pv = self._conv_pv
        if not pv or not (0 <= row < len(pv.matches)):
            return
        if col == ACT_COL:
            self.conv_set_selected(row, not pv.matches[row].selected)
            return
        m = pv.matches[row]
        d = pv.docs.get(m.doc_key)
        if d is None:
            return
        self.select_doc(d, m.page)
        self.goto_page(m.page)
        p = next((pp for pp in d.pages if pp.page == m.page), None)
        fv = (p.fields or {}).get(m.field) if p else None
        if fv is not None and fv.cell:
            self.view.mark(fv.cell, color=PRIMARY, width=4, zoom=True)

    def _conv_apply_changes(self, changes):
        pv = self._conv_pv
        done = []
        for i, val in changes:
            m = pv.matches[i]
            if val and m.status != kd.S_OK:
                continue
            if m.selected != val:
                done.append((i, m.selected))
                m.selected = val
                self._conv_paint(i)
        if done:
            self._conv_hist.append(done)
        self._conv_update_counts()
        return done

    def conv_set_selected(self, row, value: bool):
        pv = self._conv_pv
        if not pv:
            return
        m = pv.matches[row]
        if value and m.status != kd.S_OK:
            QMessageBox.information(self, "Uygulanamaz", f"Bu satır uygulanamaz: {m.status}. {m.note or m.fit}")
            return
        self._conv_apply_changes([(row, value)])

    def conv_select_visible(self, value: bool):
        if not self._conv_pv:
            return
        t = self.tbl_conv_preview
        self._conv_apply_changes([(r, value) for r in range(t.rowCount()) if not t.isRowHidden(r)])

    def conv_undo(self):
        if not self._conv_hist:
            return
        for i, old in reversed(self._conv_hist.pop()):
            self._conv_pv.matches[i].selected = old
            self._conv_paint(i)
        self._conv_update_counts()

    def conv_cancel(self):
        self._conv_pv, self._conv_hist = None, []
        self.tbl_conv_preview.setRowCount(0)
        self.tbl_conv_issues.setRowCount(0)
        self.lbl_conv_unmatched.setText("Taslak iptal edildi; hiçbir değişiklik uygulanmadı.")
        self.lbl_conv_counts.setText("Önizleme iptal edildi. Yeniden başlamak için 'Doğrula ve önizle'ye basın.")
        self._conv_update_steps()

    # ------------------------------------------------------------ uygulama ve rapor
    def conv_apply(self):
        pv = self._conv_pv
        if not pv:
            QMessageBox.information(self, "Kod dönüşümü", "Önce doğrulayıp önizleyin.")
            return
        sel = [m for m in pv.matches if m.selected and m.status == kd.S_OK]
        if not sel:
            QMessageBox.information(self, "Kod dönüşümü", "Uygulanacak seçili satır yok.")
            return
        if self._thread is not None:
            QMessageBox.information(self, "Kod dönüşümü", "Süren bir işlem var; bitmesini bekleyin.")
            return
        out_root = QFileDialog.getExistingDirectory(self, "Dönüşüm çıktısı için klasör seçin (kaynaktan farklı)")
        if not out_root:
            return
        ndoc = len({m.doc_key for m in sel})
        ans = QMessageBox.question(self, "Kod dönüşümünü uygula",
                                   f"{len(sel)} değişiklik {ndoc} belgede uygulanacak. Çıktı "
                                   f"{out_root}\\Kod_Donusumu_<tarih_saat> klasörüne yazılır; kaynaklar değişmez. Devam edilsin mi?")
        if ans != QMessageBox.Yes:
            return
        self.lbl_conv_out.setText("Dönüşüm sürüyor…")
        self._worker = BatchWorker(pv, out_root, self.auditor, self._conv_tbl, self._conv_mapping(), self.cat)
        self._run_thread(self._worker, self.conv_done)

    def conv_stop(self):
        """Çalışan dönüşümü belge sınırında durdurur; yazılmış ve doğrulanmış belgeler kalır, yarım belge kalmaz."""
        w = getattr(self, "_worker", None)
        if self._thread is not None and isinstance(w, BatchWorker):
            w.cancelled = True
            self.lbl_conv_out.setText("Durdurma istendi; işlenen belge bitince durur.")

    def conv_resume(self):
        pv = self._conv_pv
        if not pv or self._conv_tbl is None:
            QMessageBox.information(self, "Kod dönüşümü", "Önce aynı Excel'i yükleyip aynı ayarlarla önizleyin.")
            return
        if self._thread is not None:
            QMessageBox.information(self, "Kod dönüşümü", "Süren bir işlem var; bitmesini bekleyin.")
            return
        d = QFileDialog.getExistingDirectory(self, "Sürdürülecek Kod_Donusumu klasörünü seçin")
        if not d:
            return
        if not (Path(d) / "manifest.json").exists():
            QMessageBox.warning(self, "Sürdürülemez", "Seçilen klasörde manifest.json yok.")
            return
        self.lbl_conv_out.setText("Yarım kalan dönüşüm sürdürülüyor…")
        self._worker = BatchWorker(pv, Path(d).parent, self.auditor, self._conv_tbl, self._conv_mapping(), self.cat, resume=d)
        self._run_thread(self._worker, self.conv_done)

    def conv_done(self, payload):
        br, run2 = payload
        self._conv_br = br
        cr = kt.conversion_report(self._conv_pv, br)
        self._conv_cr = cr
        self._conv_fill(self.rt_conv["t6"], cr.t6, [70, 100, 150, 150, 220, 52, 110, 160, 160, 120, 200, 200])
        self._conv_fill(self.rt_conv["t7"], cr.t7, [95, 110, 160, 160, 400, 110])
        self._conv_fill(self.rt_conv["t8"], cr.t8, [170, 240, 52, 120, 300, 380])
        rows = "".join(f"<tr><td style='padding:3px 12px 3px 0'>{a}</td><td>{b}</td></tr>" for a, b in cr.lines)
        self.conv_sum.setHtml(f"<table cellspacing=0>{rows}</table>")
        sn = cr.summary["sonuc"]
        self.btn_conv_open.setEnabled(True)
        self.lbl_conv_out.setText(f"Uygulanan {sn[kt.R_OK]} · Atlanan {sn[kt.R_SKIP]} · Sığmayan {sn[kt.R_NOFIT]} · "
                                  f"Doğrulama bekleyen {sn[kt.R_VERIFY]} · Hata {sn[kt.R_ERR]} · "
                                  f"Üretilen PDF {cr.summary['uretilen_pdf']}\n"
                                  f"Çıktı klasörü: {br.out_dir}" + (" (iptal edildi)" if br.cancelled else "") +
                                  (f"\nExcel kopyası: {Path(br.excel_copy).name}" if br.excel_copy else ""))
        if run2 is not None:
            self.conv_run = run2
            if self.cb_runsel.findText(CONV_RUN_LABEL) < 0:
                self.cb_runsel.addItem(CONV_RUN_LABEL)
        self.conv_tabs.setCurrentIndex(2)
        self._conv_update_steps()
        QMessageBox.information(self, "Kod dönüşümü tamamlandı",
                                f"Uygulanan: {cr.summary['sonuc'][kt.R_OK]}, üretilen PDF: {cr.summary['uretilen_pdf']}.\n"
                                f"Çıktı: {br.out_dir}\nÇıktı klasörü ayrıca denetlendi; raporu Raporlar sayfasında "
                                f"'{CONV_RUN_LABEL}' kaynağıyla görebilirsiniz.")

    def conv_open_output(self):
        if self._conv_br is not None:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._conv_br.out_dir)))

    def _conv_update_steps(self):
        """Adım göstergesi ve ön koşul uyarısı."""
        if not hasattr(self, "lbl_conv_steps"):
            return
        if getattr(self, "_conv_br", None) is not None:
            cur = 5
        elif getattr(self, "_conv_pv", None) is not None:
            cur = 4
        elif getattr(self, "_conv_tbl", None) is not None:
            cur = 2
        else:
            cur = 1
        self.lbl_conv_steps.set_current(cur - 1)
        run = getattr(self, "run", None)
        self.conv_empty.setVisible(not run or not run.docs)
        if not run or not run.docs:
            self.lbl_conv_prereq.setText("Önce Genel bakış sayfasından dönüştürülecek PDF'leri denetleyin; eşleştirme "
                                         "denetlenmiş PDF'ler üzerinde yapılır.")
        else:
            self.lbl_conv_prereq.setText(f"{len(run.docs)} denetlenmiş PDF ile eşleştirilecek.")

    def _conv_update_counts(self):
        pv = self._conv_pv
        if pv is None:
            return
        sel = sum(1 for m in pv.matches if m.selected and m.status == kd.S_OK)
        nok = sum(1 for m in pv.matches if m.status != kd.S_OK)
        bad_rows = len({i.row for i in pv.issues if i.blocking})
        self.lbl_conv_counts.setText(f"{len(pv.matches)} eşleşme · {sel} seçili (uygulanacak) · {nok} uygulanamaz · "
                                     f"{bad_rows} Excel satırında sorun · {len(pv.unmatched_rows)} eşleşmeyen satır · "
                                     f"{len(pv.unmatched_docs)} eşleşmeyen PDF")

    def conv_export(self, kind: str):
        if self._conv_cr is None:
            QMessageBox.information(self, "Kod dönüşümü", "Önce bir dönüşüm uygulayın.")
            return
        flt = "Excel (*.xlsx)" if kind == "xlsx" else "PDF (*.pdf)"
        path, _f = QFileDialog.getSaveFileName(self, "Dönüşüm raporunu kaydet", f"kod_donusum_raporu.{kind}", flt)
        if not path:
            return
        p = (export_conversion_xlsx if kind == "xlsx" else export_conversion_pdf)(self._conv_cr, path)
        QMessageBox.information(self, "Rapor kaydedildi", str(p))

    def conv_template(self):
        path, _f = QFileDialog.getSaveFileName(self, "Dönüşüm şablonunu kaydet", "Kod_Donusum_Sablonu.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        p = kx.write_template(path, self.cat)
        QMessageBox.information(self, "Şablon kaydedildi", str(p))
