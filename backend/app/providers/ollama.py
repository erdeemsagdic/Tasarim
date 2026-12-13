"""Ollama HTTP API istemcileri (yerel, ücretsiz model çalıştırma)."""
import re

import httpx

from .base import ProviderError



def _local(url: str) -> str:
    """Windows'ta "localhost" önce IPv6 (::1) adresine gider; Ollama yalnızca 127.0.0.1'i dinlediğinden
    bağlantı ~2 sn sonra IPv4'e düşer. Her embedding/model çağrısında bu gecikme yaşanmasın."""
    return url.rstrip("/").replace("://localhost", "://127.0.0.1")


class OllamaLLM:
    def __init__(self, base_url: str, model: str, *, temperature: float = 0.3,
                 num_ctx: int = 4096, max_tokens: int = 512, timeout: float = 180.0):
        self.base_url = _local(base_url)
        self.name = model
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.max_tokens = max_tokens
        self._client = httpx.Client(timeout=timeout)

    def chat(self, messages, *, temperature=None, json_mode=False, max_tokens=None, schema=None) -> str:
        payload = {
            "model": self.name,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {
                "temperature": self.temperature if temperature is None else temperature,
                "num_ctx": self.num_ctx,
                "num_predict": max_tokens or self.max_tokens,
            },
        }
        if schema is not None:
            payload["format"] = schema  # Ollama yapılandırılmış çıktı
        elif json_mode:
            payload["format"] = "json"
        if self.name.startswith(("qwen3", "deepseek-r1")):
            payload["think"] = False  # düşünme modunu kapat: daha hızlı, düşünce metni sızmaz
        try:
            r = self._client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            # "Düşünen" modeller (qwen3, deepseek-r1) düşünce bölümünü <think> içinde döndürebilir
            return re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.DOTALL).strip()
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ProviderError(f"Dil modeline ulaşılamadı ({self.name}): {e}") from e


class OllamaEmbedder:
    def __init__(self, base_url: str, model: str, *, timeout: float = 180.0, batch_size: int = 16,
                 cpu_only: bool = False):
        self.base_url = _local(base_url)
        self.cpu_only = cpu_only
        self.name = model
        self.batch_size = batch_size
        self._client = httpx.Client(timeout=timeout)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i:i + self.batch_size]
            try:
                payload = {"model": self.name, "input": batch, "keep_alive": "30m"}
                if self.cpu_only:
                    payload["options"] = {"num_gpu": 0}  # GPU belleğini dil modeline bırak
                r = self._client.post(f"{self.base_url}/api/embed", json=payload)
                r.raise_for_status()
                out.extend(r.json()["embeddings"])
            except (httpx.HTTPError, KeyError, ValueError) as e:
                raise ProviderError(f"Embedding modeline ulaşılamadı ({self.name}): {e}") from e
        return out
