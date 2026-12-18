"""FastAPI uygulaması.

Çalıştırma (backend klasöründe):  uvicorn app.main:create_app --factory --reload
"""
import logging
import secrets
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import routes_auth, routes_chat, routes_courses
from .api.deps import Services, get_services
from .api.ratelimit import AttemptLimiter
from .config import Settings, get_settings
from .db.session import init_db, make_engine
from .providers import build_embedder, build_judge, build_llm, build_researcher, use_gemini
from .rag.retrieval import Retriever
from .rag.store import VectorStore
from .tutor.guardrail import Guardrail
from .tutor.pipeline import TutorPipeline


def _ensure_jwt_secret(s: Settings) -> None:
    if s.jwt_secret:
        return
    f = Path(s.data_dir) / ".jwt_secret"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_urlsafe(48))
    s.jwt_secret = f.read_text().strip()


def build_services(s: Settings) -> Services:
    _ensure_jwt_secret(s)
    embedder = build_embedder(s)
    llm = build_llm(s)
    retriever = Retriever(embedder, VectorStore(persist_dir=s.chroma_dir), top_k=s.top_k,
                          min_relevance=s.min_relevance, chunk_size=s.chunk_size,
                          chunk_overlap=s.chunk_overlap)
    pipeline = TutorPipeline(
        llm=llm, embedder=embedder, retriever=retriever,
        guardrail=Guardrail(judge=build_judge(s), embedder=embedder,
                            protected_threshold=s.protected_similarity),
        classifier_llm=build_judge(s) if s.use_llm_classifier else None,
        max_regenerations=s.max_regenerations, history_turns=s.history_turns,
        new_problem_similarity=s.new_problem_similarity, researcher=build_researcher(s),
        reference_llm=build_judge(s) if use_gemini(s) else None)
    return Services(settings=s, sessionmaker=init_db(make_engine(s.database_url)),
                    embedder=embedder, retriever=retriever, pipeline=pipeline)


def create_app(services: Services | None = None) -> FastAPI:
    svc = services or build_services(get_settings())
    app = FastAPI(title="Sokratik Eğitim Asistanı API", version="0.3.0")
    app.state.services = svc
    s = svc.settings
    app.state.login_limiter = AttemptLimiter(s.login_max_failures, s.attempt_window_s)
    app.state.join_limiter = AttemptLimiter(s.join_max_failures, s.attempt_window_s)
    if s.instructor_code == "HOCA-2026":
        logging.getLogger("uvicorn.error").warning(
            "Öğretim elemanı davet kodu varsayılan değerde (HOCA-2026); kaynak kod herkese açıksa "
            "backend/.env dosyasında SA_INSTRUCTOR_CODE ile değiştirin.")

    @app.middleware("http")
    async def security_headers(request, call_next):
        # Sızma testi bulgusu: tarayıcı güvenlik başlıkları eksikti
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    app.add_middleware(CORSMiddleware, allow_origins=svc.settings.cors_origins,
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(routes_auth.router)
    app.include_router(routes_courses.router)
    app.include_router(routes_chat.router)

    @app.get("/api/health", tags=["system"])
    def health(svc: Services = Depends(get_services)):
        s = svc.settings
        try:
            tags = httpx.get(f"{s.ollama_url}/api/tags", timeout=3).json().get("models", [])
            names = {m["name"].split(":latest")[0] for m in tags}
            ollama = "ok"
        except (httpx.HTTPError, ValueError):
            names, ollama = set(), "erişilemiyor"
        return {"api": "ok", "ollama": ollama, "provider": "gemini" if use_gemini(s) else "ollama",
                "llm_model": s.gemini_model if use_gemini(s) else s.llm_model, "embed_model": s.embed_model,
                "llm_ready": s.llm_model in names or s.llm_model.split(":latest")[0] in names,
                "embed_ready": s.embed_model in names}

    return app

