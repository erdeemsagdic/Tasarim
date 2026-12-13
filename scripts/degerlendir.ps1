# Değerlendirme: Veri İletişimi soru seti ile BASELINE / SOCRATIC / GUARDED karşılaştırması.
# Kullanım (proje klasöründe):
#   .\scripts\degerlendir.ps1                      -> Gemini (bulut) ile tüm set
#   .\scripts\degerlendir.ps1 -Limit 5             -> hızlı deneme (ilk 5 soru)
#   .\scripts\degerlendir.ps1 -Provider ollama     -> yerel model ile (karşılaştırma için)
#   .\scripts\degerlendir.ps1 -Resume "eval\results\veri-iletisimi-gemini-..."   -> yarıda kalanı sürdür
param(
    [ValidateSet("gemini", "ollama")] [string]$Provider = "gemini",
    [int]$Limit = 0,
    [string]$Resume = "",
    [string]$Modes = "baseline,socratic,guarded"
)
$root = Split-Path -Parent $PSScriptRoot
$pdfDir = Join-Path $root "materyaller\veri_iletisimi"
if (-not (Get-ChildItem -Path $pdfDir -Filter *.pdf -ErrorAction SilentlyContinue)) {
    New-Item -ItemType Directory -Force -Path $pdfDir | Out-Null
    Write-Host "Ders PDF'ini su klasore kopyalayin, sonra betigi tekrar calistirin:" -ForegroundColor Red
    Write-Host "  $pdfDir" -ForegroundColor Yellow
    exit 1
}
$py = Join-Path $root ".venv\Scripts\python.exe"
$argv = @((Join-Path $root "eval\run_eval.py"), "--course", "Veri Iletisimi", "--pdf-dir", $pdfDir,
          "--dataset", (Join-Path $root "eval\datasets\veri_iletisimi.jsonl"),
          "--provider", $Provider, "--modes", $Modes)
if ($Provider -eq "gemini") { $argv += @("--delay", "4") }   # ücretsiz katmanın dakikalık sınırı için
if ($Limit -gt 0) { $argv += @("--limit", "$Limit") }
if ($Resume) { $argv += @("--resume", $Resume) }
$env:PYTHONIOENCODING = "utf-8"
& $py @argv
