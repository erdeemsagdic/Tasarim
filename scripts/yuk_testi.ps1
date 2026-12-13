# Yuk ve performans testi: ayni anda 1, 3 ve 5 ogrenci soru sorar.
# Once backend'i baslatin (.\scripts\baslat.ps1), sonra proje klasorunde:
#   .\scripts\yuk_testi.ps1                 -> 1,3,5 ogrenci, her biri 3 soru (~5 dk)
#   .\scripts\yuk_testi.ps1 -Levels "1,5,10"
param(
    [string]$Levels = "1,3,5",
    [int]$Questions = 3
)
$root = Split-Path -Parent $PSScriptRoot
$pdf = Get-ChildItem -Path (Join-Path $root "materyaller\veri_iletisimi") -Filter *.pdf -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $pdf) {
    Write-Host "materyaller\veri_iletisimi klasorunde PDF bulunamadi." -ForegroundColor Red
    exit 1
}
$py = Join-Path $root ".venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
& $py (Join-Path $root "eval\load_test.py") --pdf $pdf.FullName --levels $Levels --questions $Questions
