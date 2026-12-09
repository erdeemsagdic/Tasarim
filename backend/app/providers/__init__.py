from ..config import Settings
from .base import LLM, Embedder, ProviderError
from .ollama import OllamaEmbedder, OllamaLLM


def build_llm(s: Settings) -> LLM:
    return OllamaLLM(s.ollama_url, s.llm_model, temperature=s.llm_temperature,
                     num_ctx=s.llm_num_ctx, max_tokens=s.llm_max_tokens, timeout=s.request_timeout_s)


def build_judge(s: Settings) -> LLM:
    return OllamaLLM(s.ollama_url, s.judge_model or s.llm_model, temperature=0.0,
                     num_ctx=s.llm_num_ctx, max_tokens=200, timeout=s.request_timeout_s)


def build_embedder(s: Settings) -> Embedder:
    return OllamaEmbedder(s.ollama_url, s.embed_model, timeout=s.request_timeout_s, cpu_only=s.embed_on_cpu)


__all__ = ["LLM", "Embedder", "ProviderError", "build_llm", "build_judge", "build_embedder"]
