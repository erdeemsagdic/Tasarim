r"""Gizli referans çözüm testi: Gemini'nin ham yanıtını ve ayrıştırılan sonuçları gösterir.

Kullanım (proje klasöründe):  .venv\Scripts\python scripts\referans_test.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import get_settings  # noqa: E402
from app.providers import build_judge  # noqa: E402
from app.tutor import prompts  # noqa: E402
from app.tutor.calc import consistent_refs, parse_reference, reference_verdicts, verdict_block  # noqa: E402

PROBLEM = ("5 MB boyutundaki bir dosya, bant genişliği 10 Mbps olan bir hat üzerinden 3000 km uzaklıktaki bir "
           "alıcıya gönderiliyor. Sinyalin yayılım hızı 2×10⁸ m/s'dir. İletim gecikmesi ve yayılım gecikmesi nedir?")

llm = build_judge(get_settings())
msgs = [{"role": "system", "content": prompts.REF_SYSTEM},
        {"role": "user", "content": prompts.reference_user(PROBLEM, [])}]
runs = []
for t in (0.0, 0.7):
    try:
        raw = llm.chat(msgs, temperature=t, schema=prompts.REF_SCHEMA, max_tokens=600)
    except Exception as e:  # noqa: BLE001
        print(f"[sıcaklık {t}] ÇAĞRI HATASI: {e}")
        runs.append([])
        continue
    print(f"[sıcaklık {t}] HAM YANIT:\n{raw}\n")
    refs = parse_reference(raw)
    print(f"[sıcaklık {t}] AYRIŞTIRILAN: {[(r.name, r.value, r.unit) for r in refs]}\n")
    runs.append(refs)
refs = consistent_refs(*runs)
print("TUTARLI SONUÇLAR:", [(r.name, r.value, r.unit) for r in refs])
for sol in ["3000000/200 = 15000", "3000000 / 200000000 = 15 ms"]:
    print(f"\nÖğrenci: {sol}\n{verdict_block(reference_verdicts(sol, refs, PROBLEM)) or '(hüküm yok)'}")
