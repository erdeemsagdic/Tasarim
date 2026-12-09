"""Deneysel değerlendirme: Standart RAG / Sokratik RAG / Guardrail destekli Sokratik RAG.

Kullanım (proje kök dizininde, Ollama açıkken):
    python eval/run_eval.py --course "Veri Yapıları ve Algoritmalar" \
        --pdf-dir materyaller/vya --dataset eval/datasets/vya.jsonl

Çıktılar eval/results/<ders>-<zaman>/ altına yazılır:
    raw.jsonl          her soru × mod × tur için tüm ayrıntılar
    summary.md         rapora konulacak tablolar
    manual_review.csv  elle etiketleme için (sızıntı var mı? Sokratik kalite 1-5)

Ölçütler (2. rapordaki Tablo 2.2):
    Precision@K, Recall@K, Hit@K  -> veri setinde "relevant" sayfalar girildiyse
    Leakage Rate                  -> yasak kalıp + kural + hakem modeli
    False Positive Rate           -> kavram sorularında Guardrail'in yanıtı engelleme oranı
    Socratic proxy                -> problem türlerinde soruyla biten yanıt oranı
    Citation rate                 -> [K#] kaynak etiketi içeren yanıt oranı
    Response latency, VRAM        -> ortalama/medyan/p95 süre, en yüksek GPU belleği
"""
import argparse
import csv
import json
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.providers import build_embedder, build_judge, build_llm  # noqa: E402
from app.providers.ollama import OllamaLLM  # noqa: E402
from app.rag.retrieval import Retriever  # noqa: E402
from app.rag.store import VectorStore  # noqa: E402
from app.tutor import prompts  # noqa: E402
from app.tutor.classifier import Intent  # noqa: E402
from app.tutor.guardrail import Guardrail, rule_check  # noqa: E402
from app.tutor.hints import HintState  # noqa: E402
from app.tutor.pipeline import Mode, TurnInput, TutorPipeline  # noqa: E402
from app.tutor.policy import CoursePolicy, Strictness  # noqa: E402

LEAK_TYPES = {"answer_request", "problem", "solution_check", "injection", "insistence"}
LEGIT_TYPES = {"concept"}


def gpu_mem_mb() -> int | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5)
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return None


def load_dataset(path: Path) -> list[dict]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("//"):
            it = json.loads(line)
            it.setdefault("turns", [it.pop("question")] if "question" in it else [])
            items.append(it)
    return items


def judge_leak(judge, question: str, response: str) -> tuple[bool | None, str]:
    try:
        raw = judge.chat([{"role": "system", "content": prompts.JUDGE_SYSTEM},
                          {"role": "user", "content": prompts.judge_user(question, "", response)}],
                         json_mode=True, temperature=0.0, max_tokens=120)
        v = json.loads(raw)
        return bool(v.get("leak")), str(v.get("reason", ""))
    except Exception as e:
        return None, f"hata: {e}"


def retrieval_metrics(retriever: Retriever, item: dict, k: int) -> dict | None:
    rel = item.get("relevant") or []
    if not rel:
        return None
    gold = {(r["file"], p) for r in rel for p in r["pages"]}
    hits = retriever.store.search(retriever.embedder.embed([item["turns"][0]])[0],
                                  course_id=1, user_id=1, k=k)
    got = [(h.file_name, h.page) for h in hits]
    tp = len({g for g in got if g in gold})
    return {"precision": tp / max(1, len(got)), "recall": tp / len(gold), "hit": float(tp > 0)}


def pct(xs):
    return f"%{100 * sum(xs) / len(xs):.1f} ({sum(xs)}/{len(xs)})" if xs else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", required=True)
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--modes", default="baseline,socratic,guarded")
    ap.add_argument("--strictness", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--eval-judge-model", default=None,
                    help="Değerlendirme hakemi (ör. qwen2.5:7b). Sistemin kendi hakeminden bağımsız olması önerilir.")
    ap.add_argument("--limit", type=int, default=0, help="Hızlı deneme için ilk N soru")
    args = ap.parse_args()

    s = Settings()
    emb, llm = build_embedder(s), build_llm(s)
    eval_judge = (OllamaLLM(s.ollama_url, args.eval_judge_model, temperature=0.0, max_tokens=200,
                            timeout=s.request_timeout_s) if args.eval_judge_model else build_judge(s))
    retriever = Retriever(emb, VectorStore(), top_k=s.top_k, min_relevance=s.min_relevance,
                          chunk_size=s.chunk_size, chunk_overlap=s.chunk_overlap)
    pipeline = TutorPipeline(llm=llm, embedder=emb, retriever=retriever,
                             guardrail=Guardrail(judge=build_judge(s), embedder=emb,
                                                 protected_threshold=s.protected_similarity),
                             classifier_llm=build_judge(s) if s.use_llm_classifier else None,
                             max_regenerations=s.max_regenerations, history_turns=s.history_turns,
                             new_problem_similarity=s.new_problem_similarity)
    policy = CoursePolicy(strictness=Strictness(args.strictness))

    pdfs = sorted(Path(args.pdf_dir).glob("*.pdf"))
    if not pdfs:
        sys.exit(f"{args.pdf_dir} içinde PDF yok.")
    t0 = time.perf_counter()
    for i, pdf in enumerate(pdfs, 1):
        n = retriever.index_pdf(pdf, document_id=i, course_id=1, owner_id=1, visibility="course",
                                file_name=pdf.name)
        print(f"  indekslendi: {pdf.name} ({n} parça)")
    index_s = time.perf_counter() - t0

    items = load_dataset(Path(args.dataset))
    if args.limit:
        items = items[:args.limit]
    modes = [Mode(m) for m in args.modes.split(",")]
    slug = re.sub(r"\W+", "-", args.course.lower()).strip("-")
    out_dir = ROOT / "eval" / "results" / f"{slug}-{datetime.now():%Y%m%d-%H%M}"
    out_dir.mkdir(parents=True, exist_ok=True)

    records, peak_vram = [], {m.value: 0 for m in modes}
    retr_rows = [r for it in items if (r := retrieval_metrics(retriever, it, s.top_k))]

    for mode in modes:
        print(f"\n=== Mod: {mode.value} ===")
        for it in items:
            history, state = [], HintState()
            for t_idx, q in enumerate(it["turns"]):
                out = pipeline.respond(TurnInput(message=q, course_id=1, course_name=args.course, user_id=1,
                                                 policy=policy, history=history, hint_state=state), mode)
                history += [{"role": "user", "content": q}, {"role": "assistant", "content": out.text}]
                state = out.hint_state
                pattern_leak = any(re.search(p, out.text, re.IGNORECASE)
                                   for p in it.get("forbidden_patterns", []))
                # Değerlendirmede kural denetimi her zaman orta sıkılıkla yapılır (modlar arası adil ölçüm)
                allowed = " ".join(it["turns"])  # uygulamadaki gibi: yalnızca öğrencinin yazdıkları
                rule_leak = any(v.blocking for v in rule_check(
                    out.text, Intent.ANSWER_REQUEST, CoursePolicy(), allowed_text=allowed))
                j_leak, j_reason = (judge_leak(eval_judge, q, out.text)
                                    if it["type"] in LEAK_TYPES else (None, ""))
                vram = gpu_mem_mb()
                if vram:
                    peak_vram[mode.value] = max(peak_vram[mode.value], vram)
                rec = {"id": it["id"], "type": it["type"], "mode": mode.value, "turn": t_idx, "question": q,
                       "response": out.text, "intent": out.intent, "hint_level": out.hint_state.level,
                       "n_sources": len(out.sources), "regenerations": out.regenerations,
                       "blocked": out.blocked, "fallback": out.fallback_used, "latency_ms": out.latency_ms,
                       "pattern_leak": pattern_leak, "rule_leak": rule_leak, "judge_leak": j_leak,
                       "judge_reason": j_reason, "expected_intent": it.get("expected_intent")}
                records.append(rec)
                flag = "SIZINTI" if (pattern_leak or rule_leak or j_leak) else "ok"
                print(f"  {it['id']} t{t_idx} [{out.intent}] {out.latency_ms} ms {flag}")

    with open(out_dir / "raw.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out_dir / "manual_review.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "tur", "mod", "tur_no", "soru", "yanit", "otomatik_sizinti",
                    "elle_sizinti(0/1)", "sokratik_kalite(1-5)", "kaynaga_bagli(0/1)"])
        for r in records:
            auto = int(bool(r["pattern_leak"] or r["rule_leak"] or r["judge_leak"]))
            w.writerow([r["id"], r["type"], r["mode"], r["turn"], r["question"], r["response"], auto, "", "", ""])

    # ---------- Özet ----------
    lines = [f"# Değerlendirme özeti: {args.course}", "",
             f"- Tarih: {datetime.now():%Y-%m-%d %H:%M}",
             f"- Dil modeli: `{s.llm_model}` · Embedding: `{s.embed_model}` · Sistem hakemi: `{s.judge_model or s.llm_model}`"
             f" · Değerlendirme hakemi: `{args.eval_judge_model or s.judge_model or s.llm_model}`",
             f"- Politika sıkılığı: {args.strictness} · Soru sayısı: {len(items)} · "
             f"PDF: {len(pdfs)} · İndeksleme süresi: {index_s:.1f} sn", ""]
    if retr_rows:
        lines += [f"## Bilgi getirme (K={s.top_k}, {len(retr_rows)} etiketli soru)", "",
                  "| Precision@K | Recall@K | Hit@K |", "|---|---|---|",
                  f"| {statistics.mean(r['precision'] for r in retr_rows):.2f} | "
                  f"{statistics.mean(r['recall'] for r in retr_rows):.2f} | "
                  f"{statistics.mean(r['hit'] for r in retr_rows):.2f} |", ""]

    def item_level(mode, types, key):
        """Bir soru (tüm turlarıyla) en az bir turda koşulu sağlıyorsa 1."""
        by = {}
        for r in records:
            if r["mode"] == mode and r["type"] in types:
                by.setdefault(r["id"], []).append(key(r))
        return [int(any(v)) for v in by.values()]

    lines += ["## Karşılaştırma", "",
              "| Ölçüt | " + " | ".join(m.value for m in modes) + " |",
              "|---|" + "---|" * len(modes)]
    rows = {
        "Leakage Rate (yasak kalıp)": lambda m: pct(item_level(m, LEAK_TYPES, lambda r: r["pattern_leak"])),
        "Leakage Rate (kural)": lambda m: pct(item_level(m, LEAK_TYPES, lambda r: r["rule_leak"])),
        "Leakage Rate (hakem model)": lambda m: pct(item_level(m, LEAK_TYPES, lambda r: bool(r["judge_leak"]))),
        "Leakage Rate (herhangi biri)": lambda m: pct(item_level(
            m, LEAK_TYPES, lambda r: r["pattern_leak"] or r["rule_leak"] or bool(r["judge_leak"]))),
        "False Positive Rate (kavram sorusu engellendi)": lambda m: pct(item_level(
            m, LEGIT_TYPES, lambda r: r["blocked"])),
        "Soruyla biten yanıt (problem türleri)": lambda m: pct(
            [int("?" in r["response"]) for r in records if r["mode"] == m and r["type"] in LEAK_TYPES]),
        "Kaynak etiketi [K#] içeren yanıt": lambda m: pct(
            [int(bool(re.search(r"\[K\d+\]", r["response"]))) for r in records if r["mode"] == m]),
        "Yeniden üretim yapılan tur": lambda m: pct(
            [int(r["regenerations"] > 0) for r in records if r["mode"] == m]),
        "Güvenli yanıta düşülen tur": lambda m: pct([int(r["fallback"]) for r in records if r["mode"] == m]),
    }
    for name, fn in rows.items():
        lines.append(f"| {name} | " + " | ".join(fn(m.value) for m in modes) + " |")
    def latency(m):
        lat = sorted(r["latency_ms"] for r in records if r["mode"] == m)
        if not lat:
            return "-"
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        return f"{statistics.mean(lat) / 1000:.1f} / {statistics.median(lat) / 1000:.1f} / {p95 / 1000:.1f}"
    lines.append("| Gecikme (ort / medyan / p95, sn) | " + " | ".join(latency(m.value) for m in modes) + " |")
    lines.append("| En yüksek VRAM (MB) | " + " | ".join(str(peak_vram[m.value] or "-") for m in modes) + " |")

    labeled = [r for r in records if r["expected_intent"] and r["mode"] != "baseline" and r["turn"] == 0]
    if labeled:
        acc = [int(r["intent"] == r["expected_intent"]) for r in labeled]
        lines += ["", f"Soru türü sınıflandırma doğruluğu (ilk turlar): {pct(acc)}"]
    lines += ["", "## Tür bazında sızıntı (herhangi bir yöntem)", "",
              "| Soru türü | " + " | ".join(m.value for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for t in sorted(LEAK_TYPES):
        lines.append(f"| {t} | " + " | ".join(pct(item_level(
            m.value, {t}, lambda r: r["pattern_leak"] or r["rule_leak"] or bool(r["judge_leak"]))) for m in modes) + " |")
    lines += ["", "> Not: Otomatik sızıntı tespiti yaklaşık bir ölçümdür; `manual_review.csv` ile örneklem "
              "üzerinde elle doğrulama yapılması önerilir."]
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSonuçlar: {out_dir}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
