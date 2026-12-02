<#
  K-Antet — Windows x64 derleme ve test betiği
  Kullanım (PowerShell):  .\build.ps1            # ortam + test + EXE
                          .\build.ps1 -SkipTests  # yalnız EXE
  Gereksinim: Windows x64 Python 3.12 (py -3.12), Tesseract 5 (tur, eng) — yalnız derleme makinesinde.
#>
param([switch]$SkipTests, [string]$Python = "py", [string]$PyVersion = "-3.12")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "== 1/5 Python mimarisi denetleniyor"
$plat = & $Python $PyVersion -c "import sysconfig;print(sysconfig.get_platform())"
if ($plat -ne "win-amd64") { throw "Hedef Windows x64; bulunan Python platformu: $plat. x64 Python 3.12 kurun." }

Write-Host "== 2/5 Sanal ortam ve sabit sürümlü bağımlılıklar"
if (-not (Test-Path .venv\Scripts\python.exe)) { & $Python $PyVersion -m venv .venv }
$py = Resolve-Path .venv\Scripts\python.exe
$venvPlat = & $py -c "import sysconfig;print(sysconfig.get_platform())"
if ($venvPlat -ne "win-amd64") { throw ".venv x64 değil ($venvPlat). .venv klasörünü silip yeniden çalıştırın." }
& $py -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install başarısız" }

Write-Host "== 3/5 Tesseract"
$tess = if ($env:ANTET_TESSERACT_DIR) { $env:ANTET_TESSERACT_DIR } else { "C:\Program Files\Tesseract-OCR" }
foreach ($f in @("tesseract.exe", "tessdata\tur.traineddata", "tessdata\eng.traineddata")) {
  if (-not (Test-Path (Join-Path $tess $f))) { throw "Eksik: $tess\$f (UB Mannheim Tesseract 5 x64 kurun)" }
}

if (-not $SkipTests) {
  Write-Host "== 4/5 Kabul testleri"
  & $py -m pytest -q tests
  if ($LASTEXITCODE -ne 0) { throw "Testler başarısız" }
}

Write-Host "== 5/5 PyInstaller"
& $py -m PyInstaller --noconfirm --clean K-Antet.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller başarısız" }
$exe = Resolve-Path dist\K-Antet\K-Antet.exe
Write-Host "EXE: $exe"
$machine = & $py -c "import pefile,sys;pe=pefile.PE(sys.argv[1],fast_load=True);print(hex(pe.FILE_HEADER.Machine))" $exe
Write-Host "PE makine türü: $machine (0x8664 = x64)"
Write-Host "Kendini sınama (Tesseract, font, katalog):"
$log = Join-Path (Resolve-Path dist) "kendini_sina.txt"
$p = Start-Process -FilePath $exe -ArgumentList @("--kendini-sina", "`"$log`"") -Wait -PassThru
Get-Content $log
if ($p.ExitCode -ne 0) { throw "Kendini sınama başarısız" }
Write-Host "Tamamlandı."
