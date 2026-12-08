r"""Son mesajların Guardrail kayıtlarını gösterir (reddedilen taslaklar ve gerekçeleri).

Kullanım (proje kök klasöründe):
    .\.venv\Scripts\python.exe scripts\denetim_kayitlari.py          # son 5 asistan mesajı
    .\.venv\Scripts\python.exe scripts\denetim_kayitlari.py 10       # son 10
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.models import Message  # noqa: E402
from app.db.session import init_db, make_engine  # noqa: E402

n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
db = init_db(make_engine(get_settings().database_url))()
msgs = db.scalars(select(Message).where(Message.role == "assistant").order_by(Message.id.desc()).limit(n)).all()
for m in reversed(msgs):
    q = db.scalar(select(Message.content).where(Message.session_id == m.session_id, Message.id < m.id,
                                                Message.role == "user").order_by(Message.id.desc()))
    print("=" * 80)
    print(f"SORU: {q}")
    print(f"tür={m.intent} ipucu={m.hint_level} yeniden_üretim={m.regenerations} "
          f"engellendi={m.blocked} güvenli_yanıt={m.fallback_used} süre={m.latency_ms} ms")
    for g in m.guardrail_logs:
        durum = "GEÇTİ" if g.passed else "REDDEDİLDİ"
        print(f"  --- deneme {g.attempt}: {durum} | hakem={g.judge_used} | {'; '.join(g.reasons)}")
        print("      " + g.draft.replace("\n", "\n      ")[:700])
    print(f"  >>> GÖSTERİLEN: {m.content[:300]}")
