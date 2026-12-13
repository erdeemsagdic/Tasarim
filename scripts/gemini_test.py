r"""Gemini bağlantı testi: anahtarı doğrular, kullanılabilir modelleri listeler, deneme yanıtı alır.

Kullanım (proje klasöründe):  .venv\Scripts\python scripts\gemini_test.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.providers.gemini import API, GeminiLLM  # noqa: E402
from app.providers.base import ProviderError  # noqa: E402

s = get_settings()
if not s.gemini_api_key:
    sys.exit("SA_GEMINI_API_KEY tanımlı değil. Önce scripts\\gemini_kur.ps1 çalıştırın.")

r = httpx.get(f"{API}/models", headers={"x-goog-api-key": s.gemini_api_key}, params={"pageSize": 200}, timeout=20)
if r.status_code != 200:
    sys.exit(f"Anahtar doğrulanamadı ({r.status_code}): {r.text[:300]}")
names = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
         if "generateContent" in m.get("supportedGenerationMethods", [])]
flash = [n for n in names if "flash" in n]
print("Kullanılabilir 'flash' modelleri:", ", ".join(flash) or "(yok)")
print("Ayarlı model:", s.gemini_model, "->", "VAR" if s.gemini_model in names else "LİSTEDE YOK! .env'de SA_GEMINI_MODEL'i değiştirin")

llm = GeminiLLM(s.gemini_api_key, s.gemini_model)
t = time.perf_counter()
try:
    print("Deneme yanıtı:", llm.chat([{"role": "user", "content": "Tek cümleyle: yayılım gecikmesi nedir?"}]))
    print(f"Süre: {time.perf_counter() - t:.1f} sn")
except ProviderError as e:
    sys.exit(f"Model çağrısı başarısız: {e}\nbackend\\.env içine örneğin SA_GEMINI_MODEL=gemini-3.5-flash-lite "
             f"satırını ekleyip tekrar deneyin.")
try:
    text, src = llm.search("İletim gecikmesi ile yayılım gecikmesi arasındaki fark nedir? 2 cümle.")
    print("Web araması:", "çalışıyor," if src else "kaynak döndürmedi,", len(src), "kaynak")
except ProviderError as e:
    print("Web araması kullanılamıyor (Vikipedi yedeği kullanılacak):", str(e)[:200])
