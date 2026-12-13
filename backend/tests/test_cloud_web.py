"""Gemini sağlayıcısı ve web araştırması (ağ çağrıları sahte taşıyıcıyla taklit edilir)."""
import json

import httpx
import pytest

from app.providers.base import ProviderError
from app.providers.fake import FakeEmbedder, FakeLLM
from app.providers.gemini import GeminiLLM
from app.rag.retrieval import Retriever
from app.rag.store import VectorStore
from app.rag.web import ChainResearcher, WebResult, WikipediaSearch
from app.tutor.guardrail import Guardrail
from app.tutor.pipeline import TurnInput, TutorPipeline
from app.tutor.policy import CoursePolicy


def gemini_with(handler):
    g = GeminiLLM("test-key", "gemini-test")
    g._client = httpx.Client(transport=httpx.MockTransport(handler), headers={"x-goog-api-key": "test-key"})
    return g


def ok(text, grounding=None):
    cand = {"content": {"parts": [{"text": text}]}}
    if grounding:
        cand["groundingMetadata"] = {"groundingChunks": grounding}
    return httpx.Response(200, json={"candidates": [cand]})


def test_gemini_chat_maps_roles_schema_and_key():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        seen["key"] = req.headers["x-goog-api-key"]
        seen["url"] = str(req.url)
        return ok('{"soru": "Neden?"}')

    g = gemini_with(handler)
    out = g.chat([{"role": "system", "content": "SYS"}, {"role": "user", "content": "a"},
                  {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}],
                 schema={"type": "object"})
    b = seen["body"]
    assert out == '{"soru": "Neden?"}' and seen["key"] == "test-key"
    assert "gemini-test:generateContent" in seen["url"]
    assert b["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert [c["role"] for c in b["contents"]] == ["user", "model", "user"]
    assert b["generationConfig"]["responseMimeType"] == "application/json"
    assert b["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_gemini_retries_without_optional_fields_on_400():
    bodies = []

    def handler(req):
        body = json.loads(req.content)
        bodies.append(body)
        if "thinkingConfig" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "unknown field"}})
        return ok("tamam")

    assert gemini_with(handler).chat([{"role": "user", "content": "x"}], schema={"type": "object"}) == "tamam"
    assert len(bodies) == 2 and "responseJsonSchema" not in bodies[1]["generationConfig"]


def test_gemini_auth_error_is_provider_error():
    g = gemini_with(lambda req: httpx.Response(403, json={"error": {"message": "API key not valid"}}))
    with pytest.raises(ProviderError, match="anahtar"):
        g.chat([{"role": "user", "content": "x"}])


def test_gemini_search_returns_sources():
    def handler(req):
        assert json.loads(req.content)["tools"] == [{"google_search": {}}]
        return ok("Yayılım gecikmesi sinyalin yol alma süresidir.",
                  [{"web": {"uri": "https://ornek.edu/gecikme", "title": "ornek.edu"}},
                   {"web": {"uri": "https://ornek.edu/gecikme", "title": "ornek.edu"}}])

    text, sources = gemini_with(handler).search("gecikme nedir")
    assert text.startswith("Yayılım") and sources == [{"title": "ornek.edu", "url": "https://ornek.edu/gecikme"}]


def test_wikipedia_search_and_chain_fallback():
    def handler(req):
        if req.url.path.endswith("api.php"):
            return httpx.Response(200, json={"query": {"search": [{"title": "Gecikme (ağ)"}]}})
        return httpx.Response(200, json={"extract": "Ağ gecikmesi verinin iletilme süresidir.",
                                         "content_urls": {"desktop": {"page": "https://tr.wikipedia.org/wiki/G"}}})

    w = WikipediaSearch()
    w._client = httpx.Client(transport=httpx.MockTransport(handler))

    class Broken:
        def research(self, q, c):
            raise ProviderError("kota doldu")

    res = ChainResearcher([Broken(), w]).research("Gecikme nedir?", "Veri İletişimi")
    assert res.provider == "wikipedia" and res.sources[0]["url"].startswith("https://tr.wikipedia.org")


class StubResearcher:
    def __init__(self):
        self.calls = 0

    def research(self, query, course_name):
        self.calls += 1
        return WebResult("Ek bilgi: kavram şöyle açıklanır.", [{"title": "Kaynak", "url": "https://x.org"}], "stub")


@pytest.fixture
def pipe(pdf_factory):
    emb = FakeEmbedder()
    retr = Retriever(emb, VectorStore(), top_k=2, min_relevance=0.15, chunk_size=400)
    text = ("Newton'un ikinci yasası: net kuvvet kütle ile ivmenin çarpımına eşittir, F = m a. ") * 4
    retr.index_pdf(pdf_factory("f.pdf", [text]), document_id=1, course_id=5, owner_id=1,
                   visibility="course", file_name="Fizik.pdf")

    def make(script):
        r = StubResearcher()
        p = TutorPipeline(llm=FakeLLM(script=script), embedder=emb, retriever=retr,
                          guardrail=Guardrail(judge=None, embedder=emb), researcher=r)
        return p, r
    return make


def ask(msg, **kw):
    return TurnInput(message=msg, course_id=5, course_name="Fizik", user_id=1, **kw)


def test_web_used_only_for_concepts_and_respects_policy(pipe):
    p, r = pipe(["Kuvvet, kütle ile ivmenin çarpımıdır. Anladın mı?"] * 3)
    out = p.respond(ask("Newton'un ikinci yasası nedir?"))
    assert out.intent == "concept" and out.web is not None and r.calls == 1
    assert "<web_bilgisi>" in p.llm.calls[0]["messages"][-1]["content"]
    p.respond(ask("5 kg kütleli cisme 20 N kuvvet uygulanıyor, ivmesini bulunuz."))
    assert r.calls == 1  # problemde web kullanılmaz
    p.respond(ask("Newton'un ikinci yasası nedir?", policy=CoursePolicy(web_support=False)))
    assert r.calls == 1  # hoca kapattıysa kullanılmaz


def test_web_answers_when_course_material_missing(pipe):
    p, r = pipe(["Bu konu ders materyalinde yok; web kaynaklarına göre ... Anladın mı?"])
    out = p.respond(ask("Osmanlı Devleti hangi yıl kuruldu, açıklar mısın?"))
    assert out.web is not None and out.sources == [] and "ders materyalinde bulunamadı" in \
        p.llm.calls[0]["messages"][-1]["content"]


def test_search_quota_error_disables_google_temporarily():
    from app.rag.web import GeminiWebSearch
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, json={"error": {"message": "quota"}})

    s = GeminiWebSearch(gemini_with(handler))
    with pytest.raises(ProviderError):
        s.research("gecikme nedir", "Ders")
    assert len(calls) == 1  # beklemeden tek deneme
    assert s.research("gecikme nedir", "Ders") is None and len(calls) == 1  # bekleme süresinde hiç denenmez


def test_wikipedia_drops_irrelevant_pages():
    def handler(req):
        if req.url.path.endswith("api.php"):
            return httpx.Response(200, json={"query": {"search": [
                {"title": "Hava savunma savaşı", "snippet": "hava savunması"},
                {"title": "Gecikme (iletişim)", "snippet": "iletim gecikmesi ve yayılım"}]}})
        return httpx.Response(200, json={"extract": "İletim gecikmesi, paketin hatta yerleştirilme süresidir.",
                                         "content_urls": {"desktop": {"page": "https://tr.wikipedia.org/wiki/G"}}})

    w = WikipediaSearch()
    w._client = httpx.Client(transport=httpx.MockTransport(handler))
    res = w.research("iletim gecikmesi nedir", "Veri İletişimi")
    assert [s["title"] for s in res.sources] == ["Vikipedi – Gecikme (iletişim)"]

    def junk(req):
        if req.url.path.endswith("api.php"):
            return httpx.Response(200, json={"query": {"search": [{"title": "Matematik tarihi", "snippet": "tarih"}]}})
        return httpx.Response(200, json={"extract": "Matematiğin tarihi."})

    w._client = httpx.Client(transport=httpx.MockTransport(junk))
    assert w.research("iletim gecikmesi nedir", "Veri İletişimi") is None  # alakasız sonuç gösterilmez


def test_gemini_switches_to_fallback_model_when_busy():
    tried = []

    def handler(req):
        model = req.url.path.split("/")[-1].split(":")[0]
        tried.append(model)
        if model == "ana-model":
            return httpx.Response(503, json={"error": {"message": "high demand"}})
        if model == "kapali-model":
            return httpx.Response(404, json={"error": {"message": "no longer available"}})
        return ok("yedekten yanıt")

    g = GeminiLLM("k", "ana-model", fallback_models=["kapali-model", "yedek-model"])
    g._client = httpx.Client(transport=httpx.MockTransport(handler))
    assert g.chat([{"role": "user", "content": "x"}]) == "yedekten yanıt" and g.last_model == "yedek-model"
    assert tried == ["ana-model", "kapali-model", "yedek-model"]
    tried.clear()
    g.chat([{"role": "user", "content": "x"}])
    assert "kapali-model" not in tried  # kapatılmış model bir daha denenmez


def test_fallback_llm_uses_local_model_when_cloud_fails():
    from app.providers.base import FallbackLLM

    class Down:
        name = "bulut"

        def chat(self, messages, **kw):
            raise ProviderError("Gemini hatası (503): yoğun")

    local = FakeLLM(script=["yerel yanıt"])
    assert FallbackLLM(Down(), local).chat([{"role": "user", "content": "x"}], schema={"a": 1}) == "yerel yanıt"
    assert local.calls[0]["schema"] == {"a": 1}

    class BadKey(Down):
        def chat(self, messages, **kw):
            raise ProviderError("Gemini API anahtarı geçersiz")

    with pytest.raises(ProviderError, match="anahtar"):
        FallbackLLM(BadKey(), FakeLLM()).chat([{"role": "user", "content": "x"}])
