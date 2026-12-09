# Gemini (bulut model) kurulumu: API anahtarını backend\.env dosyasına yazar ve bağlantıyı test eder.
# Anahtar: https://aistudio.google.com/apikey  (Google hesabıyla, ücretsiz katman)
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root "backend\.env"
if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $root "backend\.env.example") $envFile }
$secure = Read-Host "Gemini API anahtarini yapistirin (ekranda gorunmez)" -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $key) { Write-Host "Anahtar girilmedi." -ForegroundColor Red; exit 1 }
$lines = Get-Content $envFile | Where-Object { $_ -notmatch '^\s*SA_(LLM_PROVIDER|GEMINI_API_KEY)\s*=' }
$lines += "SA_LLM_PROVIDER=gemini"
$lines += "SA_GEMINI_API_KEY=$($key.Trim())"
[IO.File]::WriteAllLines($envFile, [string[]]$lines)  # BOM olmadan UTF-8
Write-Host "Anahtar kaydedildi. Bağlantı test ediliyor..." -ForegroundColor Green
& (Join-Path $root ".venv\Scripts\python.exe") (Join-Path $root "scripts\gemini_test.py")
Write-Host "Yerel modele dönmek için backend\.env içinde SA_LLM_PROVIDER=ollama yapın." -ForegroundColor Yellow
