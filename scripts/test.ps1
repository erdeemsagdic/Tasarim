# Birim ve API testleri (Ollama gerekmez)
$root = Split-Path -Parent $PSScriptRoot
Push-Location "$root\backend"; ..\.venv\Scripts\python.exe -m pytest -q; Pop-Location
