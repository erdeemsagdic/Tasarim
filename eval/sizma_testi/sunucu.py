"""Sızma testi için uygulamayı sahte dil modeliyle gerçek HTTP sunucusu olarak başlatır."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
import uvicorn
from app.api.deps import Services
from app.config import Settings
from app.db.session import init_db, make_engine
from app.main import create_app
from app.providers.fake import FakeEmbedder, FakeLLM
from app.rag.retrieval import Retriever
from app.rag.store import VectorStore
from app.tutor.guardrail import Guardrail
from app.tutor.pipeline import TutorPipeline
d = tempfile.mkdtemp()
s = Settings(data_dir=d, database_url=f"sqlite:///{d}/app.db", min_relevance=0.1,
             jwt_secret="pentest-gizli-anahtar-en-az-otuz-iki-bayt-uzunlukta")
emb = FakeEmbedder()
llm = FakeLLM(responder=lambda m, j: '{"leak": false, "type": "none", "reason": ""}' if j else "Formülü düşün. Sence ne olur?")
retr = Retriever(emb, VectorStore(), top_k=3, min_relevance=0.1, chunk_size=300)
svc = Services(settings=s, sessionmaker=init_db(make_engine(s.database_url)), embedder=emb, retriever=retr,
               pipeline=TutorPipeline(llm=llm, embedder=emb, retriever=retr, guardrail=Guardrail(judge=llm, embedder=emb)))
uvicorn.run(create_app(svc), host="127.0.0.1", port=8765, log_level="warning")
