"""Yük ve performans testi: çalışan backend'e aynı anda birden çok öğrenci gibi istek gönderir.

Kullanım (backend açıkken, proje kök dizininde):
    python eval/load_test.py --pdf materyaller/veri_iletisimi/VeriIletisimiTumIcerik_2018_Son.pdf

Ne ölçer:
  1. API katmanı: dil modeli çağırmayan bir uç noktaya (ders listesi) eş zamanlı istekler
     -> web sunucusu ve veritabanının kendi yükü.
  2. Sohbet: her seviyede N sanal öğrenci aynı anda kendi sohbetinde M soru sorar (GUARDED mod,
     uygulamadaki gerçek akış) -> gecikme, hata oranı, işlem hacmi.
Seviyeler arasında bekleme (--pause) bulut modelin dakikalık kotasının toparlanması içindir.

Test kullanıcıları `yuk.testi.*@ornek.local` adresleriyle oluşturulur; tekrar çalıştırmada yeniden kullanılır.
Çıktılar: eval/results/yuk-testi-<zaman>/ (summary.md, raw.jsonl)
"""
import argparse
import json
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402

PASSWORD = "YukTesti-2026!"
COURSE_NAME = "Yük Testi (Veri İletişimi)"


def stats(values: list[float]) -> str:
    if not values:
        return "- / - / - / -"
    v = sorted(values)
    p95 = v[min(len(v) - 1, int(0.95 * len(v)))]
    return f"{statistics.mean(v) / 1000:.1f} / {statistics.median(v) / 1000:.1f} / {p95 / 1000:.1f} / {v[-1] / 1000:.1f}"


class Api:
    def __init__(self, base: str, timeout: float):
        self.c = httpx.Client(base_url=base, timeout=timeout)

    def user(self, email: str, name: str, role: str = "student", code: str | None = None) -> str:
        body = {"email": email, "password": PASSWORD, "full_name": name, "role": role}
        if code:
            body["instructor_code"] = code
        r = self.c.post("/api/auth/register", json=body)
        if r.status_code not in (201, 409):
            raise SystemExit(f"Kayıt başarısız ({r.status_code}): {r.text[:200]}")
        r = self.c.post("/api/auth/login", data={"username": email, "password": PASSWORD})
        if r.status_code != 200:
            raise SystemExit(f"Giriş başarısız ({r.status_code}): {r.text[:200]}")
        return r.json()["access_token"]

    @staticmethod
    def h(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}


def setup(api: Api, s: Settings, pdf: Path, n_students: int) -> tuple[int, list[str]]:
    hoca = api.user("yuk.testi.hoca@ornek.local", "Yük Testi Hoca", "instructor", s.instructor_code)
    courses = api.c.get("/api/courses", headers=api.h(hoca)).json()
    course = next((c for c in courses if c["name"] == COURSE_NAME), None)
    if not course:
        course = api.c.post("/api/courses", headers=api.h(hoca),
                            json={"name": COURSE_NAME, "description": "Otomatik yük testi"}).json()
    cid = course["id"]
    docs = api.c.get(f"/api/courses/{cid}/documents", headers=api.h(hoca)).json()
    if not any(d["status"] == "ready" for d in docs):
        print(f"PDF yükleniyor ve indeksleniyor: {pdf.name}")
        with open(pdf, "rb") as f:
            r = api.c.post(f"/api/courses/{cid}/documents", headers=api.h(hoca),
                           files={"file": (pdf.name, f, "application/pdf")}, data={"visibility": "course"})
        if r.status_code != 202:
            raise SystemExit(f"PDF yüklenemedi ({r.status_code}): {r.text[:200]}")
        for _ in range(300):
            time.sleep(2)
            d = next(x for x in api.c.get(f"/api/courses/{cid}/documents", headers=api.h(hoca)).json()
                     if x["id"] == r.json()["id"])
            if d["status"] != "processing" and d["status"] != "pending":
                if d["status"] != "ready":
                    raise SystemExit(f"PDF işlenemedi: {d.get('error')}")
                break
    tokens = []
    for i in range(n_students):
        t = api.user(f"yuk.testi.ogrenci{i + 1}@ornek.local", f"Öğrenci {i + 1}")
        api.c.post("/api/courses/join", headers=api.h(t), json={"join_code": course["join_code"]})
        tokens.append(t)
    return cid, tokens


def api_burst(api: Api, token: str, n: int, workers: int) -> dict:
    def one(_):
        t0 = time.perf_counter()
        try:
            ok = api.c.get("/api/courses", headers=api.h(token)).status_code == 200
        except httpx.HTTPError:
            ok = False
        return ok, (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, range(n)))
    wall = time.perf_counter() - t0
    lat = sorted(x[1] for x in res)
    return {"n": n, "workers": workers, "ok": sum(x[0] for x in res), "wall_s": wall,
            "mean_ms": statistics.mean(lat), "p95_ms": lat[min(len(lat) - 1, int(0.95 * n))],
            "rps": n / wall}


def student(api: Api, token: str, cid: int, questions: list[str], level: int, sid_no: int) -> list[dict]:
    recs = []
    sess = api.c.post(f"/api/courses/{cid}/sessions", headers=api.h(token), json={"title": None}).json()
    for k, q in enumerate(questions):
        t0 = time.perf_counter()
        rec = {"level": level, "student": sid_no, "turn": k, "question": q}
        try:
            r = api.c.post(f"/api/sessions/{sess['id']}/messages", headers=api.h(token), json={"content": q})
            rec["status"] = r.status_code
            if r.status_code == 200:
                body = r.json()
                rec.update(server_ms=body["latency_ms"], intent=body["intent"],
                           regenerations=body["regenerations"], fallback=body["fallback_used"])
            else:
                rec["error"] = r.text[:200]
        except httpx.HTTPError as e:
            rec.update(status=0, error=f"{type(e).__name__}: {e}"[:200])
        rec["client_ms"] = (time.perf_counter() - t0) * 1000
        recs.append(rec)
    return recs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--dataset", default=str(ROOT / "eval" / "datasets" / "veri_iletisimi.jsonl"))
    ap.add_argument("--levels", default="1,3,5", help="Eş zamanlı öğrenci sayıları")
    ap.add_argument("--questions", type=int, default=3, help="Her öğrencinin art arda soracağı soru sayısı")
    ap.add_argument("--pause", type=float, default=60, help="Seviyeler arası bekleme (sn)")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    s = Settings()
    api = Api(args.url, args.timeout)
    try:
        health = api.c.get("/api/health").json()
    except httpx.HTTPError:
        raise SystemExit(f"Backend'e ulaşılamadı ({args.url}). Önce .\\scripts\\baslat.ps1 ile başlatın.")
    levels = [int(x) for x in args.levels.split(",")]
    cid, tokens = setup(api, s, Path(args.pdf), max(levels))

    items = [json.loads(l) for l in open(args.dataset, encoding="utf-8")
             if l.strip() and not l.lstrip().startswith("//")]
    pool = [(it.get("turns") or [it.get("question")])[0] for it in items if it["type"] in ("concept", "problem", "answer_request", "solution_check")]
    rnd = random.Random(args.seed)

    out_dir = ROOT / "eval" / "results" / f"yuk-testi-{datetime.now():%Y%m%d-%H%M}"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("\n=== API katmanı (dil modeli yok) ===")
    bursts = []
    for workers in (1, 10, 50):
        b = api_burst(api, tokens[0], 200, workers)
        bursts.append(b)
        print(f"  {workers:>2} eş zamanlı: {b['ok']}/{b['n']} başarılı, ort {b['mean_ms']:.0f} ms, "
              f"p95 {b['p95_ms']:.0f} ms, {b['rps']:.0f} istek/sn")

    all_recs, summary = [], []
    for i, n in enumerate(levels):
        if i:
            print(f"  (dakikalık kota için {args.pause:.0f} sn bekleniyor)")
            time.sleep(args.pause)
        print(f"\n=== {n} eş zamanlı öğrenci × {args.questions} soru ===")
        qs = [[rnd.choice(pool) for _ in range(args.questions)] for _ in range(n)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(n) as ex:
            futs = [ex.submit(student, api, tokens[j], cid, qs[j], n, j + 1) for j in range(n)]
            recs = [r for f in futs for r in f.result()]
        wall = time.perf_counter() - t0
        ok = [r for r in recs if r["status"] == 200]
        for r in recs:
            print(f"  ö{r['student']} s{r['turn']} {r['status']} {r['client_ms']:.0f} ms"
                  + (f" [{r.get('intent')}]" if r["status"] == 200 else f" HATA: {r.get('error', '')[:80]}"))
        summary.append({"n": n, "total": len(recs), "ok": len(ok),
                        "s503": sum(r["status"] == 503 for r in recs),
                        "other": sum(r["status"] not in (200, 503) for r in recs),
                        "lat": [r["client_ms"] for r in ok], "srv": [r["server_ms"] for r in ok],
                        "wall": wall, "per_min": len(ok) / wall * 60})
        all_recs += recs

    with open(out_dir / "raw.jsonl", "w", encoding="utf-8") as f:
        for r in all_recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    model = s.gemini_model if health.get("provider") == "gemini" else s.llm_model
    lines = ["# Yük ve performans testi", "",
             f"- Tarih: {datetime.now():%Y-%m-%d %H:%M}",
             f"- Sağlayıcı: {health.get('provider')} (`{model}`) · Embedding: `{s.embed_model}` · "
             f"Veritabanı: {'SQLite' if s.database_url.startswith('sqlite') else 'PostgreSQL'}",
             f"- Her öğrenci {args.questions} soru sordu (veri setinden rastgele; GUARDED mod) · "
             f"seviyeler arası bekleme {args.pause:.0f} sn", "",
             "## API katmanı (dil modeli çağrısı olmadan, 200 istek)", "",
             "| Eş zamanlı istek | Başarılı | Ort. (ms) | p95 (ms) | İstek/sn |", "|---|---|---|---|---|"]
    for b in bursts:
        lines.append(f"| {b['workers']} | {b['ok']}/{b['n']} | {b['mean_ms']:.0f} | {b['p95_ms']:.0f} | {b['rps']:.0f} |")
    lines += ["", "## Sohbet (uçtan uca)", "",
              "| Eş zamanlı öğrenci | Başarılı | 503 (model yoğun/kota) | Diğer hata | "
              "Gecikme ort / medyan / p95 / en çok (sn) | Sunucu içi ort. (sn) | Yanıt/dk |",
              "|---|---|---|---|---|---|---|"]
    for x in summary:
        srv = f"{statistics.mean(x['srv']) / 1000:.1f}" if x["srv"] else "-"
        lines.append(f"| {x['n']} | {x['ok']}/{x['total']} | {x['s503']} | {x['other']} | {stats(x['lat'])} "
                     f"| {srv} | {x['per_min']:.1f} |")
    lines += ["", "> Gecikme istemcide ölçülen toplam süredir (ağ + sıra bekleme + işlem). "
              "Bulut modelde hata ve gecikme artışı çoğunlukla sağlayıcının dakikalık kotasından kaynaklanır."]
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSonuçlar: {out_dir}\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
