"""ChromaDB vektör deposu ve yetki filtreli anlamsal arama.

Erişim kuralı (her ders için aynı):
  * visibility == "course"  -> derse erişimi olan herkes kullanabilir
  * visibility == "private" -> yalnızca yükleyen (owner_id) kullanabilir
Derse erişim kontrolü (kayıt) uygulama katmanında yapılır; burada ek olarak
course_id filtresi uygulanır, böylece bir dersin sorgusu başka derse sızmaz.
"""
import uuid
from dataclasses import dataclass

import chromadb

from .ingest import Chunk

COLLECTION = "course_chunks"


@dataclass
class Retrieved:
    text: str
    document_id: int
    file_name: str
    page: int
    score: float  # kosinüs benzerliği (0..1)

    def label(self) -> str:
        return f"{self.file_name} · s. {self.page}"


class VectorStore:
    def __init__(self, persist_dir: str | None = None, client=None):
        name = COLLECTION
        if client is not None:
            self._client = client
        elif persist_dir:
            self._client = chromadb.PersistentClient(path=persist_dir)
        else:
            # Bellek içi istemci süreç genelinde paylaşılır; her örneğe ayrı koleksiyon (testler)
            self._client = chromadb.EphemeralClient()
            name = f"{COLLECTION}-{uuid.uuid4().hex[:8]}"
        self._col = self._client.get_or_create_collection(
            name, metadata={"hnsw:space": "cosine"}, embedding_function=None)

    def add_document(self, *, document_id: int, course_id: int, owner_id: int,
                     visibility: str, file_name: str, chunks: list[Chunk],
                     embeddings: list[list[float]]) -> int:
        if visibility not in ("course", "private"):
            raise ValueError("visibility 'course' veya 'private' olmalı")
        self._col.upsert(
            ids=[f"d{document_id}-c{c.index}" for c in chunks],
            embeddings=embeddings,
            documents=[c.text for c in chunks],
            metadatas=[{
                "document_id": document_id, "course_id": course_id, "owner_id": owner_id,
                "visibility": visibility, "file_name": file_name, "page": c.page,
            } for c in chunks],
        )
        return len(chunks)

    def delete_document(self, document_id: int) -> None:
        self._col.delete(where={"document_id": document_id})

    def count(self) -> int:
        return self._col.count()

    def search(self, query_embedding: list[float], *, course_id: int, user_id: int,
               k: int) -> list[Retrieved]:
        where = {"$and": [
            {"course_id": course_id},
            {"$or": [{"visibility": "course"}, {"owner_id": user_id}]},
        ]}
        res = self._col.query(query_embeddings=[query_embedding], n_results=k, where=where)
        out: list[Retrieved] = []
        for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append(Retrieved(text=text, document_id=int(meta["document_id"]),
                                 file_name=str(meta["file_name"]), page=int(meta["page"]),
                                 score=max(0.0, 1.0 - float(dist))))
        return out
