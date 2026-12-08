# Tek seferlik kurulum (proje kök klasöründe PowerShell ile çalıştırın):
#   powershell -ExecutionPolicy Bypass -File scripts\kurulum.ps1
$ErrorActionPreference = "Stop"
Write-Host "1/4 Python sanal ortamı oluşturuluyor..."
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
Write-Host "2/4 Arayüz bağımlılıkları kuruluyor..."
Push-Location frontend; npm install; Pop-Location
Write-Host "3/4 Ollama modelleri indiriliyor (birkaç GB)..."
ollama pull qwen2.5:3b
ollama pull bge-m3
Write-Host "4/4 Ayar dosyası hazırlanıyor..."
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
Write-Host "Kurulum tamamlandı. Başlatmak için: scripts\baslat.ps1"
