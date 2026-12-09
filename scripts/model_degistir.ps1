# Kullanım: .\scripts\model_degistir.ps1 gemma3:4b
# Modeli indirir ve backend\.env içindeki SA_LLM_MODEL değerini değiştirir.
# Sonra uygulamayı yeniden başlatın (baslat.ps1).
param([Parameter(Mandatory = $true)][string]$Model)
$root = Split-Path -Parent $PSScriptRoot
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe" }
& $ollama pull $Model
if ($LASTEXITCODE -ne 0) { Write-Host "Model indirilemedi: $Model" -ForegroundColor Red; exit 1 }
$envFile = Join-Path $root "backend\.env"
if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $root "backend\.env.example") $envFile }
$lines = Get-Content $envFile | Where-Object { $_ -notmatch '^\s*SA_LLM_MODEL\s*=' }
$lines += "SA_LLM_MODEL=$Model"
[IO.File]::WriteAllLines($envFile, [string[]]$lines)  # BOM olmadan UTF-8
Write-Host "Model ayarlandı: $Model. Şimdi uygulamayı yeniden başlatın: .\scripts\baslat.ps1" -ForegroundColor Green
