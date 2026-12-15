"""Web araştırması: ders materyalini destekleyen ek bilgi.

Öncelik her zaman ders materyalindedir. Web bilgisi yalnızca KAVRAM sorularında ve
öğretim elemanı derste "web desteği"ni açtıysa kullanılır; problem çözümünde
kullanılmaz (web'de hazır çözüm bulunabilir -> cevap sızıntısı riski).

Sağlayıcılar sırayla denenir: Gemini + Google arama (anahtar ve kota varsa),
ardından Türkçe Vikipedi (anahtarsız, ücretsiz).
"""
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from ..providers.base import ProviderError

_log = logging.getLogger("uvicorn.error")


@dataclass
class WebResult:
    summary: str
    sources: list[dict] = field(default_factory=list)  # [{"title", "url"}]
    provider: str = ""


class WebResearcher(Protocol):
    def research(self, query: str, course_name: str) -> WebResult | None: ...


class GeminiWebSearch:
    # Ücretsiz katmanda Google arama kotası sıfır olabilir: kota hatasından sonra bir süre hiç denenmez
    COOLDOWN_S = 3600

    def __init__(self, gemini):
        self.gemini = gemini
        self.disabled_until = 0.0

    def research(self, query: str, course_name: str) -> WebResult | None:
        if time.time() < self.disabled_until:
            return None
        try:
            return self._research(query, course_name)
        except ProviderError as e:
            if type(e).__name__ == "QuotaError":
                self.disabled_until = time.time() + self.COOLDOWN_S
            raise

    def _research(self, query: str, course_name: str) -> WebResult | None:
        prompt = (f"\"{course_name}\" dersi bağlamında şu konu hakkında güvenilir kaynaklara dayanarak 3-5 "
                  f"cümlelik, Türkçe ve sade bir özet yaz. Yalnızca kavramsal bilgi ver; sayısal bir problemi "
                  f"çözme, hesap yapma.\n\nKonu/soru: {query}")
        text, sources = self.gemini.search(prompt)
        if not text:
            return None
        return WebResult(summary=text, sources=sources[:4], provider="google")


_STOP = {"nedir", "ne", "nasıl", "neden", "açıklar", "mısın", "misin", "mi", "mı", "bir", "ve", "ile",
         "arasındaki", "fark", "farkı", "hakkında", "bilgi", "verir", "anlatır", "lütfen", "bu", "şu",
         # Kullanıcı testi B10: "5G'de kullanılan OFDM nedir?" -> "kullanılan" anahtar kelime sayılınca
         # OFDM maddesi alaka filtresine takılıyordu. Konu taşımayan sık fiil/sıfatlar atlanır.
         "kullanılan", "kullanılır", "kullanım", "kullanımı", "olan", "için", "de", "da", "çalışır",
         "işe", "yarar", "görevi", "nelerdir", "özellikleri", "avantajları", "dezavantajları", "amacı",
         "nedenle", "örnek", "açıkla", "açıklar", "mısınız", "misiniz", "kısaca", "temel", "genel"}


def _stem(w: str) -> str:
    return w.lower()[:5]  # Türkçe ekleri kabaca yok say ("gecikmesi" ~ "gecikme")


def _relevant(words: list[str], text: str, min_ratio: float = 0.6) -> bool:
    """Sorudaki anahtar kelimelerin en az %60'ı sayfanın başlığında/özetinde geçmeli."""
    have = {_stem(w) for w in re.findall(r"\w+", text.lower())}
    keys = {_stem(w) for w in words if len(w) > 2}
    return bool(keys) and len(keys & have) / len(keys) >= min_ratio


class WikipediaSearch:
    """Vikipedi arama + özet (anahtar gerektirmez)."""

    def __init__(self, lang: str = "tr", timeout: float = 10.0):
        self.base = f"https://{lang}.wikipedia.org"
        self._client = httpx.Client(timeout=timeout, headers={"User-Agent": "SokratikAsistan/1.0 (egitim-projesi)"},
                                    follow_redirects=True)

    def research(self, query: str, course_name: str) -> WebResult | None:
        words = [w for w in re.findall(r"\w+", query.lower()) if w not in _STOP and len(w) > 1]
        if not words:
            return None
        keys = [w for w in words if len(w) > 2] or words  # "5g" gibi kısa parçalar aramayı daraltmasın
        try:
            r = self._client.get(f"{self.base}/w/api.php", params={
                "action": "query", "list": "search", "srsearch": " ".join(keys[:8]),
                "srlimit": 5, "format": "json"})
            r.raise_for_status()
            hits = r.json().get("query", {}).get("search", [])
            summaries, sources = [], []
            for h in hits:
                title = h["title"]
                if not _relevant(words, title + " " + h.get("snippet", "")):
                    continue  # ör. "iletim gecikmesi" -> "Hava savunma savaşı" gibi alakasız sonuçlar
                s = self._client.get(f"{self.base}/api/rest_v1/page/summary/{title.replace(' ', '_')}")
                if s.status_code != 200:
                    continue
                d = s.json()
                # Maddenin girişinde terim geçmeyebilir ("5G" maddesi OFDM'den sonra bahseder):
                # alaka, arama parçacığı + giriş birlikte değerlendirilir
                if d.get("extract") and _relevant(words, title + " " + h.get("snippet", "") + " " + d["extract"]):
                    summaries.append(d["extract"])
                    url = d.get("content_urls", {}).get("desktop", {}).get("page") or \
                        f"{self.base}/wiki/{title.replace(' ', '_')}"
                    sources.append({"title": f"Vikipedi – {title}", "url": url})
                    if len(sources) == 2:
                        break
        except (httpx.HTTPError, ValueError, KeyError):
            return None
        if not summaries:
            _log.info("Vikipedi: '%s' için %d sonuç, hiçbiri alakalı bulunmadı (%s)", " ".join(keys[:8]),
                      len(hits), ", ".join(h["title"] for h in hits[:5]) or "-")
            return None
        return WebResult(summary="\n\n".join(summaries)[:1500], sources=sources, provider="wikipedia")


class ChainResearcher:
    """Sağlayıcıları sırayla dener; hata veya boş sonuçta bir sonrakine geçer."""

    def __init__(self, researchers: list):
        self.researchers = researchers

    def research(self, query: str, course_name: str) -> WebResult | None:
        for r in self.researchers:
            name = type(r).__name__
            try:
                res = r.research(query, course_name)
            except ProviderError as e:
                _log.info("web araması (%s) başarısız: %s", name, str(e)[:120])
                continue
            if res and res.summary.strip():
                _log.info("web araması (%s): %d kaynak", name, len(res.sources))
                return res
            _log.info("web araması (%s): sonuç yok", name)
        return None
