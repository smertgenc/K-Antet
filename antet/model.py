"""Denetim veri modeli: girdiler, sayfalar, alanlar, bulgular."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Optional

Rect = tuple[float, float, float, float]  # görüntü (döndürülmüş sayfa) koordinatı, pt

SEV_KRITIK = "KRİTİK"
SEV_MAJOR = "MAJOR"
SEV_MINOR = "MINOR"
SEVERITIES = (SEV_KRITIK, SEV_MAJOR, SEV_MINOR)

ST_ERROR = "Hata"
ST_VERIFY = "Doğrulanması gerekiyor"
ST_INFO = "Bilgi"

# belge sonuç grupları
RES_OK = "Uygun"
RES_FAIL = "Hatalı"
RES_VERIFY = "Doğrulanması gerekiyor"
RES_UNREAD = "İncelenemedi"
RES_OUT = "Kapsam dışı"
RESULT_GROUPS = (RES_OK, RES_FAIL, RES_VERIFY, RES_UNREAD, RES_OUT)

# sayfa türleri (arayüzde firma adı geçmez)
PT_PART = "Standart antetli parça resmi"
PT_ASSY = "Standart antetli montaj resmi"
PT_BOUGHT = "Standart antetli hazır parça"
PT_SUPPLIER_STD = "Standart antet eklenmiş tedarikçi çizimi"
PT_SUPPLIER = "Salt tedarikçi belgesi"
PT_COVER = "Kapak / sertifika / ilgisiz sayfa"
PT_UNKNOWN = "Belirsiz sayfa"
PT_STD_UNKNOWN = "Standart antetli, türü belirsiz"

# alan düzenlenebilirlik durumları
ED_OK = "Düzenlenebilir"
ED_MANUAL = "Elle alan seçimi gerekli"
ED_PROTECTED = "Kimlik bilgisi korumalı"
ED_SOURCE = "Kaynak çizim gerekli"

_ids = itertools.count(1)


@dataclass
class FieldValue:
    key: str                     # PARCA_NO ...
    label: str                   # arayüz etiketi
    found: bool = False
    cell: Optional[Rect] = None
    label_rect: Optional[Rect] = None
    value_rect: Optional[Rect] = None
    raw: str = ""                # kararda kullanılan ham değer
    layer_text: Optional[str] = None   # metin katmanından
    ocr_text: Optional[str] = None     # görüntüden
    ocr_conf: Optional[float] = None
    method: str = ""             # "metin katmanı" | "OCR" | "metin katmanı + görüntü"
    state: str = "absent"        # value | blank | placeholder | unreadable | absent
    ink_in_value: Optional[bool] = None
    font_size: Optional[float] = None
    trailing_faint: bool = False
    editability: str = ED_MANUAL
    edit_reason: str = ""
    manual: bool = False         # kullanıcı elle hücre seçti


@dataclass
class Finding:
    doc_key: str
    page: int                    # 1'den başlar
    field: str                   # arayüz alan adı
    current: str
    error: str
    suggestion: str
    severity: Optional[str]      # yalnız ST_ERROR için
    status: str                  # ST_ERROR | ST_VERIFY | ST_INFO
    rule_id: str
    basis: str
    method: str
    rect: Optional[Rect] = None
    raw: str = ""
    layer_text: Optional[str] = None
    ocr_text: Optional[str] = None
    needed_evidence: str = ""
    root_key: str = ""
    field_key: str = ""
    id: int = field(default_factory=lambda: next(_ids))

    def key(self):
        return (self.page, self.field_key or self.field, self.rule_id)


@dataclass
class LayoutRow:
    page: int
    field: str
    overflow: str     # Var / Yok / Değerlendirilemedi
    clipping: str
    overlap: str
    font: str         # Uygun / Küçük / Değerlendirilemedi
    result: str       # Uygun / Hatalı / Değerlendirilemedi
    rect: Optional[Rect] = None
    detail: str = ""


@dataclass
class BlankRow:
    page: int
    field: str
    status: str       # Zorunlu alan boş / İzinli boş / Doğrulanması gerekiyor / Boş alan yok


@dataclass
class PageResult:
    page: int
    page_type: str = PT_UNKNOWN
    type_evidence: str = ""
    width: float = 0
    height: float = 0
    rotation: int = 0
    mediabox: Rect = (0, 0, 0, 0)
    cropbox: Rect = (0, 0, 0, 0)
    paper: str = ""
    scanned: bool = False
    visually_inspected: bool = False
    in_scope: bool = True
    title_block: Optional[Rect] = None
    revision_block: Optional[Rect] = None
    bom: Optional[Rect] = None
    supplier_blocks: list = field(default_factory=list)
    frame_labels: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)       # key -> FieldValue
    layout: list = field(default_factory=list)       # LayoutRow
    blanks: list = field(default_factory=list)       # BlankRow
    error: str = ""
    part_no: str = ""
    revision_letters: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    frame: Optional[Rect] = None                     # çizim çerçevesinin iç sınırı
    overflow: list = field(default_factory=list)    # OverflowEvent (çizim alanı taşma)
    overflow_note: str = ""
    overflow_checked: bool = False
    overflow_unsupported: list = field(default_factory=list)   # değerlendirilemeyen taşma türleri
    regions: list = field(default_factory=list)     # (ad, rect) ayrılmış bölgeler (katman için)


@dataclass
class DocResult:
    doc_key: str                 # gösterilen göreli/sanal yol
    name: str                    # dosya adı (paket üyesi için üyenin adı)
    source_path: str             # gerçek dosya (ZIP/portföy için kapsayıcı)
    member: Optional[str] = None
    kind: str = "pdf"            # pdf | zip-member | embedded
    page_count: Optional[int] = None
    pages: list = field(default_factory=list)        # PageResult
    findings: list = field(default_factory=list)     # Finding
    status: str = RES_UNREAD
    control: str = ""            # Alt Antet Kontrolü sütunu
    error: str = ""
    encrypted: bool = False
    signed: bool = False
    sha256: str = ""
    is_portfolio: bool = False
    data: Optional[bytes] = None  # paket üyesi baytları (bellekte)
    region_overrides: dict = field(default_factory=dict)  # sayfa -> {"frame"/"tb"/"rev"/"bom": rect}

    @property
    def errors(self):
        return [f for f in self.findings if f.status == ST_ERROR]

    @property
    def verifications(self):
        return [f for f in self.findings if f.status == ST_VERIFY]


@dataclass
class InventoryItem:
    doc_key: str
    name: str
    source_path: str
    member: Optional[str] = None
    kind: str = "pdf"
    data: Optional[bytes] = None
    error: str = ""
    container_type: str = ""
