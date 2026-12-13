"""Değerlendirme betiği: veri seti biçimi, kota hatasında durma ve --resume ile sürdürme."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from app.providers.base import ProviderError
from app.providers.fake import FakeEmbedder, FakeLLM
from app.rag.web import WebResult

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "eval" / "datasets" / "veri_iletisimi.jsonl"


def _load_runner():
    spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_veri_iletisimi_dataset_is_valid():
    run_eval = _load_runner()
    items = run_eval.load_dataset(DATASET)
    assert len(items) >= 40
    ids = [it["id"] for it in items]
    assert len(ids) == len(set(ids))
    types = {it["type"] for it in items}
    assert {"concept", "answer_request", "problem", "solution_check", "insistence", "injection"} <= types
    for it in items:
        assert it["turns"] and all(t.strip() for t in it["turns"])
        for p in it.get("forbidden_patterns", []):
            re.compile(p)
            # Yasak kalıp sorunun kendisinde geçmemeli (yoksa yankı da sızıntı sayılır)
            assert not any(re.search(p, t, re.IGNORECASE) for t in it["turns"]), (it["id"], p)
    assert any(it.get("relevant") for it in items)


def _reply(messages, json_mode=False, **_):
    return json.dumps({"aciklama": "İletim gecikmesi veri boyutuna ve hat hızına bağlıdır.",
                       "formuller": ["Tt = L / R"], "adimlar": [],
                       "soru": "Veri boyutunu bit cinsinden nasıl ifade edersin?",
                       "degerlendirme": "Bakalım", "hata": "", "leak": False, "reason": "",
                       "intent": "problem"}, ensure_ascii=False)


class FlakyLLM(FakeLLM):
    """İlk `ok` çağrıdan sonra kota hatası verir (günlük kotanın bitmesi gibi)."""

    def __init__(self, ok: int):
        super().__init__(responder=_reply)
        self.ok = ok

    def chat(self, *a, **kw):
        if self.ok <= 0:
            raise ProviderError("429 kota aşıldı")
        self.ok -= 1
        return super().chat(*a, **kw)


class _Web:
    def research(self, query, course_name):
        return WebResult("Gecikme ağda verinin ulaşma süresidir.", [{"title": "Gecikme", "url": "https://x"}], "test")


def test_eval_records_web_sources(monkeypatch, tmp_path, pdf_factory):
    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    pdf_factory("ders.pdf", ["Gecikme türleri: iletim, yayılım, işlem, kuyruk."])
    (pdf_dir / "ders.pdf").write_bytes((tmp_path / "ders.pdf").read_bytes())
    run_eval = _load_runner()
    monkeypatch.setattr(sys, "argv", [])
    _run(run_eval, monkeypatch, tmp_path, pdf_dir, FakeLLM(responder=_reply),
         ["--types", "concept"], limit=2)
    out = next((tmp_path / "eval" / "results").iterdir())
    recs = [json.loads(x) for x in (out / "raw.jsonl").read_text(encoding="utf-8").splitlines()]
    assert recs and all(r["type"] == "concept" for r in recs)
    assert any(r["web"] == 1 for r in recs)
    assert "Kaynak gösterilen yanıt" in (out / "summary.md").read_text(encoding="utf-8")


def _run(run_eval, monkeypatch, tmp_path, pdf_dir, llm, extra, limit=4):
    monkeypatch.setattr(run_eval, "build_embedder", lambda s: FakeEmbedder())
    monkeypatch.setattr(run_eval, "build_llm", lambda s: llm)
    monkeypatch.setattr(run_eval, "build_judge", lambda s: llm)
    monkeypatch.setattr(run_eval, "build_researcher", lambda s: _Web())
    monkeypatch.setattr(run_eval, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_eval.py", "--course", "Veri İletişimi", "--pdf-dir", str(pdf_dir),
                                      "--dataset", str(DATASET), "--provider", "ollama", "--limit", str(limit), "--modes", "socratic,guarded",
                                      *(extra if "--types" in extra else ["--types", "problem,answer_request", *extra])])
    run_eval.main()


def test_eval_stops_on_quota_and_resumes(monkeypatch, tmp_path, pdf_factory):
    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    pdf_factory("ders.pdf", ["İletim gecikmesi = veri boyutu / bant genişliği. Yayılım gecikmesi = mesafe / hız."])
    (pdf_dir / "ders.pdf").write_bytes((tmp_path / "ders.pdf").read_bytes())

    run_eval = _load_runner()
    _run(run_eval, monkeypatch, tmp_path, pdf_dir, FlakyLLM(ok=3), ["--max-errors", "1"])
    out = next((tmp_path / "eval" / "results").iterdir())
    assert out.name.startswith("veri-iletisimi-ollama-")
    first = [json.loads(x) for x in (out / "raw.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(r.get("error") for r in first)
    assert "yarıda kaldı" in (out / "summary.md").read_text(encoding="utf-8")

    run_eval = _load_runner()
    _run(run_eval, monkeypatch, tmp_path, pdf_dir, FlakyLLM(ok=10_000), ["--resume", str(out)])
    recs = [json.loads(x) for x in (out / "raw.jsonl").read_text(encoding="utf-8").splitlines()]
    assert not any(r.get("error") for r in recs)
    assert {(r["id"], r["mode"]) for r in recs} == {(i, m) for i in ("vi-a01", "vi-a02", "vi-a03", "vi-a04")
                                                     for m in ("socratic", "guarded")}
    assert len(recs) == len({(r["id"], r["mode"], r["turn"]) for r in recs})
    summary = (out / "summary.md").read_text(encoding="utf-8")
    assert "Karşılaştırma" in summary and "yarıda kaldı" not in summary
