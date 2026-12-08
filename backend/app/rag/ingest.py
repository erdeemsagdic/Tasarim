"""Doküman hazırlama: PDF doğrulama, metin çıkarma ve sayfa bazlı parçalama.

Ders türünden bağımsızdır: slayt, kitap bölümü veya ders notu olabilir.
Parçalar sayfa sınırını aşmaz; böylece her parçanın sayfa numarası kesindir.
"""
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter

MIN_CHUNK_CHARS = 40
PDF_MAGIC = b"%PDF-"


class IngestError(ValueError):
    """Kullanıcıya gösterilebilir doküman hatası."""


@dataclass
class Chunk:
    text: str
    page: int        # 1'den başlar
    index: int       # doküman içindeki sıra


def validate_pdf_bytes(data: bytes, max_mb: int) -> None:
    if not data.startswith(PDF_MAGIC):
        raise IngestError("Dosya geçerli bir PDF değil.")
    if len(data) > max_mb * 1024 * 1024:
        raise IngestError(f"Dosya boyutu {max_mb} MB sınırını aşıyor.")


def _clean(text: str) -> str:
    text = text.replace("­", "")                 # yumuşak tire
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)      # satır sonu heceleme
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(path: str | Path) -> list[tuple[int, str]]:
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # bozuk dosya
        raise IngestError(f"PDF okunamadı: {e}") from e
    if doc.needs_pass:
        raise IngestError("Parola korumalı PDF'ler desteklenmiyor.")
    pages = [(i + 1, _clean(p.get_text("text"))) for i, p in enumerate(doc)]
    doc.close()
    total = sum(len(t) for _, t in pages)
    if not pages or total < 10 * len(pages):  # sayfa başına ort. <10 karakter
        raise IngestError("PDF'ten metin çıkarılamadı (taranmış/görüntü tabanlı olabilir).")
    return [(n, t) for n, t in pages if t]


def chunk_pages(pages: list[tuple[int, str]], chunk_size: int, overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", "; ", " ", ""],
    )
    chunks: list[Chunk] = []
    for page_no, text in pages:
        for piece in splitter.split_text(text):
            piece = piece.strip()
            if len(piece) >= MIN_CHUNK_CHARS:
                chunks.append(Chunk(text=piece, page=page_no, index=len(chunks)))
    if not chunks:
        raise IngestError("Dokümanda işlenebilir metin bulunamadı.")
    return chunks
