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
