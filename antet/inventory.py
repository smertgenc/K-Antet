"""Girdi envanteri: klasör, dosya, ZIP ve PDF portföyü/gömülü PDF keşfi.

Kaynaklara salt okunur erişilir; ZIP üyeleri diske açılmaz, bellekte okunur.
"""
from __future__ import annotations

import hashlib
import io
import os
import posixpath
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

import pymupdf as fitz

from .model import InventoryItem

CONTAINER_EXT = {".7z": "7z arşivi", ".rar": "RAR arşivi", ".tar": "TAR arşivi", ".gz": "GZip arşivi",
                 ".tgz": "TAR/GZip arşivi", ".bz2": "BZip2 arşivi", ".xz": "XZ arşivi"}

MAX_DEPTH = 5
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 4 * 1024 * 1024 * 1024
MAX_MEMBERS = 20000
MAX_RATIO = 200


@dataclass
class Inventory:
    items: list = field(default_factory=list)          # InventoryItem (PDF mantıksal girdileri)
    problems: list = field(default_factory=list)       # (yol, tür, neden) PDF dışı/okunamayan girdiler
    skipped_refs: list = field(default_factory=list)   # referans olarak ayrılan dosyalar
    skipped_output: list = field(default_factory=list)
    cancelled: bool = False
    total_bytes: int = 0


def _norm_real(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_path(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_pdf_name(name: str) -> bool:
    return name.lower().endswith(".pdf")


def _safe_member(name: str) -> Optional[str]:
    """Arşiv dışına çıkan veya mutlak üye yollarını reddeder."""
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return None
    norm = posixpath.normpath(n)
    if norm.startswith("..") or "/../" in f"/{norm}/":
        return None
    return norm


class InventoryBuilder:
    def __init__(self, reference_hashes: Iterable[str] = (), output_dirs: Iterable[str] = (),
                 cancel: Callable[[], bool] = lambda: False):
        self.ref_hashes = set(reference_hashes)
        self.output_dirs = [_norm_real(d) for d in output_dirs if d]
        self.cancel = cancel
        self.inv = Inventory()
        self._seen_real: set[str] = set()
        self._keys: set[str] = set()

    # ------------------------------------------------------------------
    def build(self, selections: Iterable[str]) -> Inventory:
        sels = [str(s) for s in selections]
        # klasörleri önce işle: aynı dosya ayrıca seçildiyse tek girdi kalır
        folders = [s for s in sels if os.path.isdir(s)]
        files = [s for s in sels if not os.path.isdir(s)]
        for d in folders:
            if self._check_cancel():
                break
            self._walk_folder(d)
        for f in files:
            if self._check_cancel():
                break
            if not os.path.exists(f):
                self.inv.problems.append((f, "Dosya", "Bulunamadı"))
                continue
            self._add_file(f, os.path.basename(f), unique_hint=os.path.dirname(f))
        return self.inv

    def _check_cancel(self) -> bool:
        if self.cancel():
            self.inv.cancelled = True
            return True
        return False

    def _under_output(self, real: str) -> bool:
        return any(real == d or real.startswith(d + os.sep) for d in self.output_dirs)

    def _walk_folder(self, root: str):
        root = os.path.abspath(root)
        base = os.path.dirname(root.rstrip("\\/")) or root
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: self.inv.problems.append(
                (getattr(e, "filename", "?"), "Klasör", f"Erişilemedi: {e.strerror}"))):
            if self._check_cancel():
                return
            real_dir = _norm_real(dirpath)
            if self._under_output(real_dir):
                self.inv.skipped_output.append(dirpath)
                dirnames[:] = []
                continue
            dirnames.sort()
            for fn in sorted(filenames):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, base).replace("\\", "/")
                self._add_file(full, rel)

    def _unique_key(self, key: str, hint: str = "") -> str:
        if key not in self._keys:
            self._keys.add(key)
            return key
        parent = os.path.basename(hint.rstrip("\\/")) if hint else ""
        cand = f"{parent}/{key}" if parent else key
        i = 2
        while cand in self._keys:
            cand = f"{key} ({i})"
            i += 1
        self._keys.add(cand)
        return cand

    def _add_file(self, full: str, rel: str, unique_hint: str = ""):
        real = _norm_real(full)
        if real in self._seen_real:
            return
        ext = os.path.splitext(full)[1].lower()
        if ext not in (".pdf", ".zip") and ext not in CONTAINER_EXT:
            return  # ilgisiz dosya
        self._seen_real.add(real)
        if self._under_output(real):
            self.inv.skipped_output.append(full)
            return
        try:
            size = os.path.getsize(full)
        except OSError as e:
            self.inv.problems.append((rel, "Dosya", f"Erişilemedi: {e}"))
            return
        if ext == ".pdf":
            try:
                h = sha256_path(full)
            except OSError as e:
                key = self._unique_key(rel, unique_hint)
                self.inv.items.append(InventoryItem(key, os.path.basename(full), full, error=f"Okunamadı: {e}"))
                return
            if h in self.ref_hashes:
                self.inv.skipped_refs.append(full)
                return
            key = self._unique_key(rel, unique_hint)
            item = InventoryItem(key, os.path.basename(full), full)
            self.inv.items.append(item)
            self.inv.total_bytes += size
            self._embedded_from_pdf(full, None, key, depth=1, chain={h})
        elif ext == ".zip":
            try:
                with open(full, "rb") as f:
                    data = f.read()
            except OSError as e:
                self.inv.problems.append((rel, "ZIP arşivi", f"Okunamadı: {e}"))
                return
            self._walk_zip(data, full, self._unique_key(rel, unique_hint), depth=1, chain={sha256_bytes(data)})
        else:
            self.inv.problems.append((rel, CONTAINER_EXT[ext], "Tanınan kapsayıcı türü desteklenmiyor; içerik taranmadı"))

    def _walk_zip(self, data: bytes, source: str, key: str, depth: int, chain: set):
        if depth > MAX_DEPTH:
            self.inv.problems.append((key, "ZIP arşivi", f"İç içe derinlik sınırı ({MAX_DEPTH}) aşıldı"))
            return
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            self.inv.problems.append((key, "ZIP arşivi", f"Bozuk arşiv: {e}"))
            return
        infos = zf.infolist()
        if len(infos) > MAX_MEMBERS:
            self.inv.problems.append((key, "ZIP arşivi", f"Üye sayısı sınırı aşıldı ({len(infos)})"))
            return
        for info in sorted(infos, key=lambda i: i.filename):
            if self._check_cancel():
                return
            if info.is_dir():
                continue
            name = info.filename
            vpath = f"{key}!/{name}"
            low = name.lower()
            is_zip = low.endswith(".zip")
            if not (_is_pdf_name(name) or is_zip or os.path.splitext(low)[1] in CONTAINER_EXT):
                continue
            safe = _safe_member(name)
            if safe is None:
                self.inv.problems.append((vpath, "Arşiv üyesi", "Arşiv dışına çıkan/mutlak yol; güvenlik nedeniyle okunmadı"))
                continue
            vpath = f"{key}!/{safe}"
            if info.flag_bits & 0x1:
                if _is_pdf_name(name):
                    self.inv.items.append(InventoryItem(self._unique_key(vpath), posixpath.basename(safe), source,
                                                        member=safe, kind="zip-member",
                                                        error="Parolalı arşiv üyesi; okunamadı"))
                else:
                    self.inv.problems.append((vpath, "Arşiv üyesi", "Parolalı üye"))
                continue
            if info.file_size > MAX_MEMBER_BYTES or (info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO and info.file_size > 50_000_000):
                self.inv.problems.append((vpath, "Arşiv üyesi", "Boyut/sıkıştırma oranı sınırı aşıldı"))
                continue
            if self.inv.total_bytes + info.file_size > MAX_TOTAL_BYTES:
                self.inv.problems.append((vpath, "Arşiv üyesi", "Toplam boyut sınırı aşıldı"))
                continue
            try:
                blob = zf.read(info)
            except Exception as e:  # noqa: BLE001
                if _is_pdf_name(name):
                    self.inv.items.append(InventoryItem(self._unique_key(vpath), posixpath.basename(safe), source,
                                                        member=safe, kind="zip-member", error=f"Okunamadı: {e}"))
                else:
                    self.inv.problems.append((vpath, "Arşiv üyesi", f"Okunamadı: {e}"))
                continue
            h = sha256_bytes(blob)
            if is_zip:
                if h in chain:
                    self.inv.problems.append((vpath, "ZIP arşivi", "Döngü: arşiv kendini içeriyor"))
                    continue
                self._walk_zip(blob, source, vpath, depth + 1, chain | {h})
            elif _is_pdf_name(name):
                if h in self.ref_hashes:
                    self.inv.skipped_refs.append(vpath)
                    continue
                k = self._unique_key(vpath)
                self.inv.items.append(InventoryItem(k, posixpath.basename(safe), source, member=safe,
                                                    kind="zip-member", data=blob))
                self.inv.total_bytes += len(blob)
                self._embedded_from_pdf(None, blob, k, depth + 1, chain | {h}, source=source)
            else:
                ext = os.path.splitext(low)[1]
                self.inv.problems.append((vpath, CONTAINER_EXT.get(ext, "Kapsayıcı"), "Tanınan kapsayıcı türü desteklenmiyor"))

    def _embedded_from_pdf(self, path: Optional[str], data: Optional[bytes], key: str, depth: int, chain: set,
                           source: Optional[str] = None):
        if depth > MAX_DEPTH:
            return
        try:
            doc = fitz.open(path) if path else fitz.open(stream=data, filetype="pdf")
        except Exception:  # noqa: BLE001
            return
        try:
            if doc.needs_pass:
                return
            n = doc.embfile_count()
            seen_local = set()
            for i in range(n):
                if self._check_cancel():
                    return
                try:
                    info = doc.embfile_info(i)
                    blob = doc.embfile_get(i)
                except Exception as e:  # noqa: BLE001
                    self.inv.problems.append((f"{key}!/#{i}", "Gömülü dosya", f"Okunamadı: {e}"))
                    continue
                name = info.get("filename") or info.get("name") or f"ek_{i + 1}.pdf"
                if not (blob[:1024].lstrip().startswith(b"%PDF") or _is_pdf_name(name)):
                    continue
                h = sha256_bytes(blob)
                if (name, h) in seen_local:
                    continue  # aynı ad ve baytlarla yinelenen gömülü kayıt
                seen_local.add((name, h))
                if h in chain:
                    self.inv.problems.append((f"{key}!/{name}", "Gömülü PDF", "Döngü: belge kendini içeriyor"))
                    continue
                if h in self.ref_hashes:
                    self.inv.skipped_refs.append(f"{key}!/{name}")
                    continue
                safe = _safe_member(name) or posixpath.basename(name.replace("\\", "/"))
                k = self._unique_key(f"{key}!/{safe}")
                self.inv.items.append(InventoryItem(k, posixpath.basename(safe), source or path or "", member=safe,
                                                    kind="embedded", data=blob))
                self.inv.total_bytes += len(blob)
                self._embedded_from_pdf(None, blob, k, depth + 1, chain | {h}, source=source or path)
        finally:
            doc.close()


def build_inventory(selections, reference_hashes=(), output_dirs=(), cancel=lambda: False) -> Inventory:
    return InventoryBuilder(reference_hashes, output_dirs, cancel).build(selections)
