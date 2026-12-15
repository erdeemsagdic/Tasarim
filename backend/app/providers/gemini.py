"""Google Gemini API istemcisi (bulut model) ve Google arama destekli web araştırması.

Yerel modeller (Ollama) 4 GB ekran kartında ya yavaş ya da düşük kaliteli kaldığı için
hibrit mimaride varsayılan dil modeli olarak kullanılabilir. Arayüz OllamaLLM ile aynıdır;
pipeline hangi sağlayıcının kullanıldığını bilmez (modülerlik).

API alanları sürümler arasında değişebildiğinden istemci savunmacı yazılmıştır:
isteğe bağlı bir alan (JSON şeması, düşünme ayarı) 400 hatası verirse istek o alan
olmadan bir kez daha denenir.
"""
import logging
import time

import httpx

from .base import ProviderError

API = "https://generativelanguage.googleapis.com/v1beta"
_log = logging.getLogger("uvicorn.error")


def _to_contents(messages: list[dict]) -> tuple[str, list[dict]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = []
    for m in messages:
        if m["role"] == "system":
            continue
        role = "model" if m["role"] == "assistant" else "user"
        if contents and contents[-1]["role"] == role:  # aynı rol arka arkaya gelemez
            contents[-1]["parts"][0]["text"] += "\n\n" + m["content"]
        else:
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
    return system, contents


class GeminiLLM:
    def __init__(self, api_key: str, model: str, *, temperature: float = 0.3, max_tokens: int = 1024,
                 timeout: float = 15.0, disable_thinking: bool = True,
                 fallback_models: list[str] | None = None):
        if not api_key:
            raise ProviderError("Gemini API anahtarı tanımlı değil (backend/.env içinde SA_GEMINI_API_KEY).")
        self.name = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.disable_thinking = disable_thinking
        self.fallback_models = [m for m in (fallback_models or []) if m and m != model]
        self._unavailable: set[str] = set()
        self._cooldown: dict[str, float] = {}  # kotası dolan model -> tekrar denenebileceği an
        self.last_model = model
        self._client = httpx.Client(timeout=timeout, headers={"x-goog-api-key": api_key})

    # --- düşük seviye çağrı ---
    def _post(self, body: dict, retries: int = 0, fallback: bool = True) -> dict:
        """Model yoğunsa (503), kota dolduysa (429) veya zaman aşımında beklemeden yedek modele geçer.
        Tüm modeller başarısızsa kısa bir beklemeden sonra (retries kadar) tur tekrarlanır."""
        last: ProviderError | None = None
        for round_ in range(retries + 1):
            if round_:
                time.sleep(1.0)
            candidates = [m for m in [self.name, *self.fallback_models] if m not in self._unavailable]
            now = time.monotonic()
            # Kotası dolan modele bekleme süresi boyunca boşuna istek atılmaz (her çağrıda ~0,5 sn kazanç);
            # hepsi beklemedeyse yine de sırayla denenir.
            ready = [m for m in candidates if self._cooldown.get(m, 0.0) <= now] or candidates
            if not fallback:
                # Tek deneme (ör. web araması): ana modelin kotası dolduysa kotası olan ilk modelle denenir
                # (kullanıcı testi B10: ana model günlük kotadayken web araması hiç yapılamıyordu)
                ready = ready[:1]
            for model in ready:
                try:
                    r = self._client.post(f"{API}/models/{model}:generateContent", json=body)
                except httpx.TimeoutException:
                    _log.warning("Gemini %s zaman aşımı; yedek modele geçiliyor", model)
                    last = ProviderError(f"Gemini ({model}) zaman aşımı")
                    continue
                except (httpx.RemoteProtocolError, httpx.ReadError) as e:  # sunucu bağlantıyı kesti
                    _log.warning("Gemini %s bağlantıyı kesti; yedek modele geçiliyor", model)
                    last = ProviderError(f"Gemini ({model}) bağlantıyı kesti: {e}")
                    continue
                except httpx.HTTPError as e:
                    raise ProviderError(f"Gemini'ye ulaşılamadı: {e}") from e
                if r.status_code < 400:
                    self.last_model = model
                    return r.json()
                err = _api_error(r)
                if r.status_code == 404:  # model kapatılmış/yok: bu oturumda bir daha deneme
                    self._unavailable.add(model)
                    last = err
                    continue
                if r.status_code == 429:
                    wait = _retry_after(r)
                    self._cooldown[model] = time.monotonic() + wait
                    _log.warning("Gemini %s kotası doldu; %d sn boyunca yedek model kullanılacak",
                                 model, int(wait))
                    last = err
                    continue
                if r.status_code in (500, 503, 504):
                    _log.warning("Gemini %s yanıt vermedi (%s); yedek modele geçiliyor", model, r.status_code)
                    last = err
                    continue
                raise err  # 400/401/403: başka modelde de aynı olur
        raise last or ProviderError("Gemini yanıt vermedi.")

    def _call(self, body: dict, retries: int = 0, fallback: bool = True) -> dict:
        """İsteğe bağlı alanlar desteklenmiyorsa (400) onları çıkarıp tekrar dener."""
        try:
            return self._post(body, retries, fallback)
        except _BadRequest:
            gc = dict(body.get("generationConfig", {}))
            for k in ("thinkingConfig", "responseJsonSchema"):
                gc.pop(k, None)
            return self._post({**body, "generationConfig": gc})

    def chat(self, messages, *, temperature=None, json_mode=False, max_tokens=None, schema=None) -> str:
        system, contents = _to_contents(messages)
        gc: dict = {"temperature": self.temperature if temperature is None else temperature,
                    "maxOutputTokens": max_tokens or self.max_tokens}
        if json_mode or schema is not None:
            gc["responseMimeType"] = "application/json"
        if schema is not None:
            gc["responseJsonSchema"] = schema
        if self.disable_thinking:
            gc["thinkingConfig"] = {"thinkingBudget": 0}  # Sokratik yanıt için düşünme gereksiz; hız
        body = {"contents": contents, "generationConfig": gc}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return _text(self._call(body))

    def search(self, prompt: str, *, max_tokens: int = 500) -> tuple[str, list[dict]]:
        """Google arama destekli kısa araştırma: (özet, [{"title", "url"}])."""
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "tools": [{"google_search": {}}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens}}
        # Arama kotası yoksa yedek modelleri de boşuna denemeden (dakikalık sınırı harcamadan)
        # Vikipedi'ye geçilsin
        data = self._call(body, retries=0, fallback=False)
        chunks = (data.get("candidates") or [{}])[0].get("groundingMetadata", {}).get("groundingChunks", [])
        sources, seen = [], set()
        for c in chunks:
            web = c.get("web") or {}
            if web.get("uri") and web["uri"] not in seen:
                seen.add(web["uri"])
                sources.append({"title": web.get("title") or web.get("domain") or "Web kaynağı",
                                "url": web["uri"]})
        return _text(data), sources


class _BadRequest(ProviderError):
    pass


class QuotaError(ProviderError):
    """Kota/limit aşıldı (429)."""


def _api_error(r: httpx.Response) -> ProviderError:
    try:
        msg = r.json().get("error", {}).get("message", r.text[:300])
    except ValueError:
        msg = r.text[:300]
    if r.status_code == 400:
        return _BadRequest(f"Gemini isteği reddedildi: {msg}")
    if r.status_code in (401, 403):
        return ProviderError(f"Gemini API anahtarı geçersiz veya yetkisiz: {msg}")
    if r.status_code == 429:
        return QuotaError("Gemini kullanım kotası doldu; biraz sonra tekrar deneyin. " + msg[:200])
    return ProviderError(f"Gemini hatası ({r.status_code}): {msg}")


def _retry_after(r: httpx.Response, default: float = 60.0) -> float:
    """429 yanıtından modelin ne kadar dinlendirileceği. Günlük kota dolduysa 1 saat,
    API bir bekleme süresi bildirdiyse o süre, aksi hâlde 60 sn."""
    try:
        details = r.json().get("error", {}).get("details", []) or []
    except ValueError:
        return default
    wait = default
    for d in details:
        if not isinstance(d, dict):
            continue
        for v in d.get("violations", []) or []:
            if "PerDay" in str(v.get("quotaId", "")):
                return 3600.0
        delay = str(d.get("retryDelay", ""))
        if delay.endswith("s"):
            try:
                wait = max(1.0, float(delay[:-1]))
            except ValueError:
                pass
    return wait


def _text(data: dict) -> str:
    cands = data.get("candidates") or []
    if not cands:
        reason = data.get("promptFeedback", {}).get("blockReason", "boş yanıt")
        raise ProviderError(f"Gemini yanıt üretmedi ({reason}).")
    parts = cands[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
