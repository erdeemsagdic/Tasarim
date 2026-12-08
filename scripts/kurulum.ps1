# Tek seferlik kurulum (proje kök klasöründe PowerShell ile çalıştırın):
#   powershell -ExecutionPolicy Bypass -File scripts\kurulum.ps1
# Tekrar çalıştırmak güvenlidir: tamamlanmış adımlar hızlıca geçilir.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "1/4 Python sanal ortamı ve kütüphaneler..."
if (-not (Test-Path .venv\Scripts\python.exe)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
.\.venv\Scripts\pip.exe install -r backend\requirements.txt --quiet

Write-Host "2/4 Arayüz bağımlılıkları..."
Push-Location frontend; npm install --no-fund --no-audit; Pop-Location

Write-Host "3/4 Ollama modelleri (birkaç GB)..."
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) {
    $default = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $default) { $ollama = $default }
}
if (-not $ollama) {
    Write-Host "HATA: Ollama bulunamadı. https://ollama.com/download adresinden kurup YENİ bir PowerShell penceresinde bu betiği tekrar çalıştırın." -ForegroundColor Red
    exit 1
}
& $ollama pull qwen2.5:3b
& $ollama pull bge-m3

Write-Host "4/4 Ayar dosyası..."
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
Write-Host "Kurulum tamamlandı. Başlatmak için: powershell -ExecutionPolicy Bypass -File scripts\baslat.ps1" -ForegroundColor Green
