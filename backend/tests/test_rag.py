import pytest

from app.providers.fake import FakeEmbedder
from app.rag.ingest import IngestError, chunk_pages, extract_pages, validate_pdf_bytes
from app.rag.retrieval import Retriever
from app.rag.store import VectorStore

STACK = ("Yığın (stack) veri yapısı son giren ilk çıkar (LIFO) ilkesiyle çalışır. "
         "Yığına eleman ekleme işlemine push, eleman çıkarma işlemine pop denir. ") * 3
QUEUE = ("Kuyruk (queue) veri yapısı ilk giren ilk çıkar (FIFO) ilkesiyle çalışır. "
         "Kuyruğa ekleme enqueue, çıkarma dequeue olarak adlandırılır. ") * 3
NEWTON = ("Newton'un ikinci yasasına göre bir cisme etki eden net kuvvet, kütle ile ivmenin "
          "çarpımına eşittir. Kuvvet birimi Newton'dur. ") * 3


def test_extract_and_chunk_keeps_turkish_and_pages(pdf_factory):
    pdf = pdf_factory("vya.pdf", [STACK, QUEUE])
    pages = extract_pages(pdf)
    assert [p for p, _ in pages] == [1, 2]
    assert "Yığın" in pages[0][1] and "çıkar" in pages[0][1]
    chunks = chunk_pages(pages, chunk_size=200, overlap=30)
    assert len(chunks) > 2
    assert {c.page for c in chunks} == {1, 2}
    assert all(len(c.text) <= 200 for c in chunks)


def test_invalid_pdf_rejected(tmp_path, pdf_factory):
    with pytest.raises(IngestError):
        validate_pdf_bytes(b"MZ\x90\x00 not a pdf", max_mb=5)
    with pytest.raises(IngestError):
        validate_pdf_bytes(b"%PDF-" + b"0" * (2 * 1024 * 1024), max_mb=1)
    empty = pdf_factory("bos.pdf", ["", ""])
    with pytest.raises(IngestError):
        extract_pages(empty)


@pytest.fixture
def retriever(pdf_factory):
    r = Retriever(FakeEmbedder(), VectorStore(), top_k=3, min_relevance=0.2,
                  chunk_size=300, chunk_overlap=50)
    # Ders 1 (VYA): hocanın paylaştığı materyal + öğrenci 7'nin kişisel notu
    r.index_pdf(pdf_factory("a.pdf", [STACK]), document_id=1, course_id=1, owner_id=100,
                visibility="course", file_name="Yigin.pdf")
    r.index_pdf(pdf_factory("b.pdf", [QUEUE]), document_id=2, course_id=1, owner_id=7,
                visibility="private", file_name="KuyrukNotum.pdf")
    # Ders 2 (Fizik)
    r.index_pdf(pdf_factory("c.pdf", [NEWTON]), document_id=3, course_id=2, owner_id=200,
                visibility="course", file_name="Newton.pdf")
    return r


def test_retrieval_finds_relevant_with_page(retriever):
    hits = retriever.retrieve("Yığın veri yapısında push ve pop nedir?", course_id=1, user_id=7)
    assert hits and hits[0].file_name == "Yigin.pdf" and hits[0].page == 1


def test_private_material_only_visible_to_owner(retriever):
    q = "Kuyruk FIFO enqueue dequeue"
    owner = retriever.retrieve(q, course_id=1, user_id=7)
    other = retriever.retrieve(q, course_id=1, user_id=8)
    assert any(h.file_name == "KuyrukNotum.pdf" for h in owner)
    assert all(h.file_name != "KuyrukNotum.pdf" for h in other)


def test_course_isolation(retriever):
    hits = retriever.retrieve("Newton ikinci yasası kuvvet kütle ivme", course_id=1, user_id=7)
    assert all(h.file_name != "Newton.pdf" for h in hits)
    hits2 = retriever.retrieve("Newton ikinci yasası kuvvet kütle ivme", course_id=2, user_id=7)
    assert hits2[0].file_name == "Newton.pdf"


def test_insufficient_source_returns_empty(retriever):
    assert retriever.retrieve("Osmanlı Devleti kuruluş tarihi", course_id=2, user_id=1) == []


def test_delete_document(retriever):
    before = retriever.store.count()
    retriever.store.delete_document(1)
    assert retriever.store.count() < before
    assert all(h.document_id != 1 for h in retriever.retrieve("Yığın push pop", course_id=1, user_id=7))


def test_short_followup_query_is_expanded():
    assert Retriever.build_query("peki neden?", "Yığın nedir") == "Yığın nedir\npeki neden?"
    long_q = "Kuyruk veri yapısında eleman ekleme nasıl çalışır"
    assert Retriever.build_query(long_q, "Yığın nedir") == long_q
