"""Sorgu tarafı: dokümanı indeksleme ve yetki filtreli bilgi getirme."""
from pathlib import Path

from ..providers.base import Embedder
from .ingest import chunk_pages, extract_pages
from .store import Retrieved, VectorStore

_SHORT_FOLLOWUP_WORDS = 6


class Retriever:
    def __init__(self, embedder: Embedder, store: VectorStore, *, top_k: int = 4,
                 min_relevance: float = 0.4, chunk_size: int = 900, chunk_overlap: int = 150):
        self.embedder = embedder
        self.store = store
        self.top_k = top_k
        self.min_relevance = min_relevance
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    # ---- Doküman hazırlama ----
    def index_pdf(self, path: str | Path, *, document_id: int, course_id: int, owner_id: int,
                  visibility: str, file_name: str) -> int:
        pages = extract_pages(path)
        chunks = chunk_pages(pages, self.chunk_size, self.chunk_overlap)
        embeddings = self.embedder.embed([c.text for c in chunks])
        return self.store.add_document(document_id=document_id, course_id=course_id,
                                       owner_id=owner_id, visibility=visibility,
                                       file_name=file_name, chunks=chunks, embeddings=embeddings)

    # ---- Sorgu işleme ----
    @staticmethod
    def build_query(message: str, previous_user_message: str | None) -> str:
        """'Peki neden?' gibi kısa takip sorularını önceki soruyla birleştirir."""
        if previous_user_message and len(message.split()) < _SHORT_FOLLOWUP_WORDS:
            return f"{previous_user_message}\n{message}"
        return message

    def retrieve(self, query: str, *, course_id: int, user_id: int) -> list[Retrieved]:
        q_emb = self.embedder.embed([query])[0]
        hits = self.store.search(q_emb, course_id=course_id, user_id=user_id, k=self.top_k)
        return [h for h in hits if h.score >= self.min_relevance]
