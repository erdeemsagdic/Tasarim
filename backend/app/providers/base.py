"""Model sağlayıcı arayüzleri.

Dil modeli ve embedding modeli bu arayüzlerin arkasındadır; böylece model
değiştirmek (Qwen, Gemma, Llama ...) yalnızca ayar değişikliğidir
(modülerlik gereksinimi).
"""
from typing import Protocol


class LLM(Protocol):
    name: str

    def chat(
        self,
        messages: list[dict],
        *,
        temperature: float | None = None,
        json_mode: bool = False,
        max_tokens: int | None = None,
        schema: dict | None = None,  # JSON şeması verilirse çıktı bu yapıya zorlanır
    ) -> str: ...


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class ProviderError(RuntimeError):
    """Model servisine ulaşılamadığında veya hatalı yanıt geldiğinde."""


class FallbackLLM:
    """Birincil model hata verirse (ör. bulut servisi yoğun) yedek modelle yanıt verir.
    Hibrit mimaride: Gemini -> yerel Ollama. Öğrenci hata mesajı yerine (daha yavaş da olsa) yanıt alır."""

    def __init__(self, primary, backup):
        self.primary = primary
        self.backup = backup
        self.name = primary.name

    def chat(self, messages, **kw) -> str:
        try:
            return self.primary.chat(messages, **kw)
        except ProviderError as primary_error:
            if "anahtar" in str(primary_error).lower():  # yanlış anahtar: yedekle gizleme
                raise
            try:
                return self.backup.chat(messages, **kw)
            except ProviderError:
                raise primary_error from None
