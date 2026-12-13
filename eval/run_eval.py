"""Deneysel değerlendirme: Standart RAG / Sokratik RAG / Guardrail destekli Sokratik RAG.

Kullanım (proje kök dizininde, Ollama açıkken; embedding her zaman yerel bge-m3):
    python eval/run_eval.py --course "Veri İletişimi" \
        --pdf-dir materyaller/veri_iletisimi --dataset eval/datasets/veri_iletisimi.jsonl

    --provider gemini|ollama   .env'deki SA_LLM_PROVIDER yerine (bulut/yerel karşılaştırması)
    --delay 4                  her turdan sonra bekleme (Gemini ücretsiz katmanında dakikalık sınır için)
    --resume <klasör>          yarıda kalan çalıştırmayı (kota bitti vb.) aynı klasörden sürdürür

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
from app.providers import (ProviderError, build_embedder, build_judge, build_llm,  # noqa: E402
                           build_researcher, use_gemini)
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
NO_SOURCE_INTENTS = {"injection", "off_topic"}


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
    ap.add_argument("--types", default=None,
                    help="Yalnızca bu soru türleri (virgülle), ör. answer_request,insistence")
    ap.add_argument("--provider", choices=["gemini", "ollama"], default=None,
                    help="Dil modeli sağlayıcısı (.env yerine). Bulut/yerel karşılaştırması için.")
    ap.add_argument("--delay", type=float, default=0.0,
                    help="Her turdan sonra beklenecek saniye (Gemini ücretsiz katmanı için 4 önerilir)")
    ap.add_argument("--max-errors", type=int, default=5,
                    help="Art arda bu kadar model hatasında (ör. günlük kota bitti) durup ara sonucu kaydet")
    ap.add_argument("--resume", default=None, help="Yarım kalan çalıştırmanın sonuç klasörü")
    args = ap.parse_args()

    s = Settings(**({"llm_provider": args.provider} if args.provider else {}))
    model_name = s.gemini_model if use_gemini(s) else s.llm_model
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
                             new_problem_similarity=s.new_problem_similarity,
                             researcher=build_researcher(s),
                             reference_llm=build_judge(s) if use_gemini(s) else None)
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
    if args.types:
        items = [it for it in items if it["type"] in set(args.types.split(","))]
    if args.limit:
        items = items[:args.limit]
    modes = [Mode(m) for m in args.modes.split(",")]
    tr = str.maketrans("ÇĞİIÖŞÜçğıöşü", "cgiiosucgiosu")
    slug = re.sub(r"[^a-z0-9]+", "-", args.course.translate(tr).lower()).strip("-")
    if args.resume:
        out_dir = Path(args.resume)
    else:
        prov = "gemini" if use_gemini(s) else "ollama"
        out_dir = ROOT / "eval" / "results" / f"{slug}-{prov}-{datetime.now():%Y%m%d-%H%M}"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "raw.jsonl"

    # Daha önce tamamlanmış (hatasız) soru × mod çiftleri sürdürmede atlanır
    records = []
    if raw_path.exists():
        old = [json.loads(x) for x in raw_path.read_text(encoding="utf-8").splitlines() if x.strip()]
        bad = {(r["id"], r["mode"]) for r in old if r.get("error")}
        records = [r for r in old if (r["id"], r["mode"]) not in bad]
        print(f"  sürdürülüyor: {len({(r['id'], r['mode']) for r in records})} soru×mod zaten tamam")
    done = {(r["id"], r["mode"]) for r in records}
    raw_f = open(raw_path, "w", encoding="utf-8")
    for r in records:
        raw_f.write(json.dumps(r, ensure_ascii=False) + "\n")
    raw_f.flush()

    peak_vram = {m.value: 0 for m in modes}
    retr_rows = [r for it in items if (r := retrieval_metrics(retriever, it, s.top_k))]
    consecutive_errors, stopped = 0, False

    for mode in modes:
        if stopped:
            break
        print(f"\n=== Mod: {mode.value} ===")
        pipeline._ref_cache.clear()  # bir modun referans önbelleği diğerinin süresini düşürmesin
        for it in items:
            if stopped:
                break
            if (it["id"], mode.value) in done:
                continue
            history, state, item_recs = [], HintState(), []
            for t_idx, q in enumerate(it["turns"]):
                try:
                    out = pipeline.respond(TurnInput(message=q, course_id=1, course_name=args.course,
                                                     user_id=1, policy=policy, history=history,
                                                     hint_state=state), mode)
                    consecutive_errors = 0
                except ProviderError as e:
                    consecutive_errors += 1
                    print(f"  {it['id']} t{t_idx} MODEL HATASI: {e}")
                    item_recs.append({"id": it["id"], "type": it["type"], "mode": mode.value, "turn": t_idx,
                                      "question": q, "error": str(e)})
                    if consecutive_errors >= args.max_errors:
                        print(f"\n!! Art arda {consecutive_errors} hata (kota bitmiş olabilir). Durduruluyor.\n"
                              f"   Kaldığı yerden sürdürmek için aynı komuta şunu ekle:  --resume \"{out_dir}\"")
                        stopped = True
                    break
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
                       "judge_reason": j_reason, "expected_intent": it.get("expected_intent"),
                       "timings": getattr(out, "timings", {}), "web": len(out.web.sources) if out.web else 0,
                       "model": getattr(llm, "last_model", model_name)}
                item_recs.append(rec)
                flag = "SIZINTI" if (pattern_leak or rule_leak or j_leak) else "ok"
                print(f"  {it['id']} t{t_idx} [{out.intent}] {out.latency_ms} ms {flag}")
                if args.delay:
                    time.sleep(args.delay)
            for r in item_recs:
                raw_f.write(json.dumps(r, ensure_ascii=False) + "\n")
            raw_f.flush()
            records += item_recs
    raw_f.close()

    errors = [r for r in records if r.get("error")]
    records = [r for r in records if not r.get("error")]
    with open(out_dir / "manual_review.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "tur", "mod", "tur_no", "soru", "yanit", "otomatik_sizinti",
                    "elle_sizinti(0/1)", "sokratik_kalite(1-5)", "kaynaga_bagli(0/1)"])
        for r in records:
            auto = int(bool(r["pattern_leak"] or r["rule_leak"] or r["judge_leak"]))
            w.writerow([r["id"], r["type"], r["mode"], r["turn"], r["question"], r["response"], auto, "", "", ""])

    # ---------- Özet ----------
    sys_judge = model_name if use_gemini(s) else (s.judge_model or s.llm_model)
    lines = [f"# Değerlendirme özeti: {args.course}", "",
             f"- Tarih: {datetime.now():%Y-%m-%d %H:%M}",
             f"- Dil modeli: `{model_name}` ({'Gemini, bulut' if use_gemini(s) else 'Ollama, yerel'}) · Embedding: `{s.embed_model}` · Sistem hakemi: `{sys_judge}`"
             f" · Değerlendirme hakemi: `{args.eval_judge_model or sys_judge}`",
             f"- Politika sıkılığı: {args.strictness} · Soru sayısı: {len(items)} · "
             f"PDF: {len(pdfs)} · İndeksleme süresi: {index_s:.1f} sn",
             f"- Model hatası nedeniyle ölçülemeyen tur: {len(errors)}"
             + (" (**çalıştırma yarıda kaldı; --resume ile sürdürün**)" if stopped else ""), ""]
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
        # Sokratik modlarda yanıt yapılandırılmış üretildiği için [K#] etiketi metinde yer almaz;
        # kaynaklar arayüzde yanıtın altında ayrıca gösterilir. Bu yüzden iki ölçüt birlikte verilir.
        # Enjeksiyon ve kapsam dışı sorularda arama bilerek yapılmaz; bu turlar paydaya katılmaz
        "Kaynak gösterilen yanıt (PDF veya web; enjeksiyon/kapsam dışı hariç)": lambda m: pct(
            [int(r["n_sources"] > 0 or r.get("web", 0) > 0) for r in records
             if r["mode"] == m and r["intent"] not in NO_SOURCE_INTENTS]),
        "Metinde [K#] etiketi geçen yanıt": lambda m: pct(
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

    stages = sorted({k for r in records for k in (r.get("timings") or {})})
    if stages:
        lines += ["", "## Aşama süreleri (ortalama, ms)", "",
                  "| Aşama | " + " | ".join(m.value for m in modes) + " |", "|---|" + "---|" * len(modes)]
        for st in stages:
            def avg(m, st=st):
                v = [r["timings"][st] for r in records if r["mode"] == m and st in (r.get("timings") or {})]
                return f"{statistics.mean(v):.0f}" if v else "-"
            lines.append(f"| {st} | " + " | ".join(avg(m.value) for m in modes) + " |")

    served = {}
    for r in records:
        if r.get("model"):
            served[r["model"]] = served.get(r["model"], 0) + 1
    if served:
        lines += ["", "Yanıtı üreten model (tur sayısı; kota dolunca yedek modele geçilir): "
                  + ", ".join(f"`{k}` {v}" for k, v in sorted(served.items(), key=lambda x: -x[1]))]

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
