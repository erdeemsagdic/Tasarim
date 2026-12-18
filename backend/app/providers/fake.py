"""Testler için sahte (deterministik) sağlayıcılar. GPU/Ollama gerektirmez."""
import hashlib
import math
import re
from collections.abc import Callable

_TOKEN = re.compile(r"\w+", re.UNICODE)


def _stem(tok: str) -> str:
    # Türkçe ekleri kabaca yok saymak için ilk 5 harf
    return tok.lower()[:5]


class FakeEmbedder:
    """Kelime-çantası (hashing) vektörleri: benzer kelimeler -> yüksek benzerlik."""

    name = "fake-embed"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts):
        vecs = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in _TOKEN.findall(t):
                h = int(hashlib.md5(_stem(tok).encode(), usedforsecurity=False).hexdigest(), 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            vecs.append([x / n for x in v])
        return vecs


class FakeLLM:
    """Senaryolu dil modeli.

    responder(messages, json_mode) -> str fonksiyonu ile davranış belirlenir;
    verilmezse sırayla `script` listesindeki yanıtları döndürür.
    Tüm çağrılar `calls` listesinde saklanır.
    """

    name = "fake-llm"

    def __init__(self, script: list[str] | None = None,
                 responder: Callable[[list[dict], bool], str] | None = None):
        self.script = list(script or [])
        self.responder = responder
        self.calls: list[dict] = []

    def chat(self, messages, *, temperature=None, json_mode=False, max_tokens=None, schema=None):
        self.calls.append({"messages": messages, "json_mode": json_mode, "schema": schema})
        if self.responder:
            return self.responder(messages, json_mode)
        if self.script:
            return self.script.pop(0)
        return '{"leak": false, "type": "none", "reason": ""}' if json_mode else "Sence ilk adım ne olmalı?"
