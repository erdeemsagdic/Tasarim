from ..config import Settings
from .base import LLM, Embedder, FallbackLLM, ProviderError
from .gemini import GeminiLLM
from .ollama import OllamaEmbedder, OllamaLLM


def _gemini(s: Settings, **kw) -> GeminiLLM:
    return GeminiLLM(s.gemini_api_key, s.gemini_model, fallback_models=s.gemini_fallback_models, **kw)


def use_gemini(s: Settings) -> bool:
    return s.llm_provider.lower() == "gemini"


def build_llm(s: Settings) -> LLM:
    local = OllamaLLM(s.ollama_url, s.llm_model, temperature=s.llm_temperature,
                      num_ctx=s.llm_num_ctx, max_tokens=s.llm_max_tokens, timeout=s.request_timeout_s)
    if use_gemini(s):
        cloud = _gemini(s, temperature=s.llm_temperature, max_tokens=max(s.llm_max_tokens, 1024))
        return FallbackLLM(cloud, local) if s.local_fallback else cloud
    return local


def build_judge(s: Settings) -> LLM:
    if use_gemini(s):
        return _gemini(s, temperature=0.0, max_tokens=300)
    return OllamaLLM(s.ollama_url, s.judge_model or s.llm_model, temperature=0.0,
                     num_ctx=s.llm_num_ctx, max_tokens=200, timeout=s.request_timeout_s)


def build_embedder(s: Settings) -> Embedder:
    return OllamaEmbedder(s.ollama_url, s.embed_model, timeout=s.request_timeout_s, cpu_only=s.embed_on_cpu and not use_gemini(s))


def build_researcher(s: Settings):
    """Web araştırma zinciri: Gemini + Google arama (anahtar varsa) -> Vikipedi."""
    if not s.web_search:
        return None
    from ..rag.web import ChainResearcher, GeminiWebSearch, WikipediaSearch
    chain = []
    if s.gemini_api_key:
        chain.append(GeminiWebSearch(_gemini(s)))
    chain.append(WikipediaSearch(lang=s.wikipedia_lang))
    return ChainResearcher(chain)


__all__ = ["LLM", "Embedder", "ProviderError", "build_llm", "build_judge", "build_embedder",
           "build_researcher", "use_gemini"]
