"""Kurulum mekanizmasını uçtan uca sınar (yönetici izni olmadan): deneme kurulum programı → geçici klasöre sessiz
kurulum → kurulan EXE'nin kendini sınaması ve dosya denetimi → sessiz kaldırma → klasör ve kayıt girdisi silindi mi.

Deneme sürümü gerçek betikten türetilir; farkları: PrivilegesRequired=lowest, ayrı AppId, kısayol/çalıştırma/eski
kurulumu kaldırma bölümleri yok. Gerçek K-Antet_Setup.exe'ye dokunulmaz.
Önce: build.ps1 (dist/K-Antet). Yer kazanmak için --dist-sil verilirse deneme derlendikten sonra dist/K-Antet silinir.
Kullanım: .venv\\Scripts\\python.exe tools\\kurulum_sina.py [--dist-sil]
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
TEST_ID = "{{0D7E3B52-1A9C-4C6E-8F3B-7A2D5E9C1B44}"


def main() -> int:
    import kurulum_hazirla as kh
    from antet import APP_VERSION, kodexcel
    if not (ROOT / "dist" / "K-Antet" / "K-Antet.exe").exists():
        print("dist\\K-Antet yok; önce build.ps1.")
        return 1
    iscc = next(p for p in kh.ISCC_CANDIDATES if p.is_file())
    extra = ROOT / "dist" / "kurulum_ek"
    shutil.rmtree(extra, ignore_errors=True)
    extra.mkdir(parents=True)
    for r in sorted(ROOT.glob("TA100*.pdf")) + sorted(ROOT.glob("TA200*.pdf")):
        shutil.copy2(r, extra / r.name)
    kodexcel.write_template(extra / "Kod_Donusum_Sablonu.xlsx")
    kh.guide_pdf(ROOT / "KULLANIM_KILAVUZU.md", extra / "Kullanim_Kilavuzu.pdf")
    s = (ROOT / "kurulum" / "K-Antet.iss").read_text(encoding="utf-8-sig")
    s = s.replace("PrivilegesRequired=admin", "PrivilegesRequired=lowest")
    s = re.sub(r"^AppId=.*$", f"AppId={TEST_ID}", s, flags=re.M)
    s = s.replace("OutputBaseFilename=K-Antet_Setup", "OutputBaseFilename=K-Antet_Setup_SINAMA")
    # kısayol, çalıştırma ve eski kurulumu kaldırma bölümleri çıkarılır; [Files] kalır
    parts = re.split(r"(?m)^(?=\[[A-Za-z]+\]\s*$)", s)
    s = "".join(x for x in parts if not re.match(r"\[(Tasks|Icons|Run|Code)\]", x))
    assert "[Files]" in s and "[Icons]" not in s and "[Code]" not in s
    iss = ROOT / "kurulum" / "K-Antet_sinama.iss"
    iss.write_bytes(s.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8-sig"))
    r = subprocess.run([str(iscc), f"/DAppVersion={APP_VERSION}", "/Q", str(iss)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    iss.unlink(missing_ok=True)
    shutil.rmtree(extra, ignore_errors=True)
    setup = ROOT / "dist" / "K-Antet_Setup_SINAMA.exe"
    if r.returncode != 0 or not setup.exists():
        print("Deneme derlemesi başarısız:", (r.stdout + r.stderr)[-2000:])
        return 1
    if "--dist-sil" in sys.argv:
        shutil.rmtree(ROOT / "dist" / "K-Antet", ignore_errors=True)
    target = Path(tempfile.gettempdir()) / "kantet_kurulum_sinama"
    shutil.rmtree(target, ignore_errors=True)
    log = Path(tempfile.gettempdir()) / "kantet_kurulum_sinama.log"
    fails = []
    p = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={target}", f"/LOG={log}"])
    exe = target / "K-Antet.exe"
    if p.returncode != 0 or not exe.exists():
        fails.append(f"kurulum başarısız (çıkış {p.returncode})")
    else:
        for name in ("Kullanim_Kilavuzu.pdf", "Kod_Donusum_Sablonu.xlsx", "unins000.exe"):
            if not (target / name).exists():
                fails.append(f"kurulu dosya yok: {name}")
        beklenen = len(list(ROOT.glob("TA100*.pdf")) + list(ROOT.glob("TA200*.pdf")))   # depoda yoksa 0
        if len(list(target.glob("TA*.pdf"))) != beklenen:
            fails.append("referans PDF'ler kurulmadı")
        sina = Path(tempfile.gettempdir()) / "kantet_kurulu_sina.txt"
        sina.unlink(missing_ok=True)
        q = subprocess.run([str(exe), "--kendini-sina", str(sina)], timeout=900)
        txt = sina.read_text(encoding="utf-8") if sina.exists() else ""
        if q.returncode != 0 or "SONUÇ: BAŞARILI" not in txt:
            fails.append("kurulu uygulamanın kendini sınaması başarısız:\n" + txt[-800:])
        else:
            print("Kurulu uygulama kendini sınama: BAŞARILI")
        # kaldırma
        subprocess.run([str(target / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        for _ in range(120):                     # kaldırıcı kendini geçici kopyadan çalıştırır; bitmesini bekle
            if not exe.exists():
                break
            time.sleep(1)
        if exe.exists():
            fails.append("kaldırma sonrası K-Antet.exe hâlâ duruyor")
        import winreg
        key = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{TEST_ID[1:]}_is1"
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, key))
            fails.append("kaldırma kaydı silinmedi")
        except OSError:
            pass
    unins = target / "unins000.exe"
    if unins.exists():                            # başarısız kurulumda da kaldırma kaydı temizlensin
        subprocess.run([str(unins), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        for _ in range(60):
            if not unins.exists():
                break
            time.sleep(1)
    setup.unlink(missing_ok=True)
    shutil.rmtree(target, ignore_errors=True)
    print("SONUÇ:", "BAŞARILI" if not fails else "SORUN")
    for f in fails:
        print("  - " + f)
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
