"""Sohbet oturumları ve Sokratik soru-cevap."""
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import ChatSession, GuardrailLog, Message, ProtectedProblem, User
from ..providers.base import ProviderError
from ..tutor.guardrail import ProtectedSolution
from ..tutor.hints import HintState
from ..tutor.pipeline import Mode, TurnInput
from ..tutor.policy import CoursePolicy
from .deps import Services, current_user, get_course_for_member, get_db, get_services
from .schemas import MessageIn, MessageOut, SessionIn, SessionOut

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api", tags=["chat"])


def _own_session(session_id: int, db: Session, user: User) -> ChatSession:
    s = db.get(ChatSession, session_id)
    if not s or s.user_id != user.id:  # sohbet geçmişi yalnızca sahibine açıktır
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sohbet bulunamadı.")
    get_course_for_member(s.course_id, db, user)
    return s


_SKIP_INTENTS = {"off_topic", "injection"}


def _tutor_history(messages) -> list[dict]:
    """Modele verilecek sohbet geçmişi. Ders dışı ve enjeksiyon turları (ve onlara verilen sabit yanıtlar)
    çıkarılır: kullanıcı testi B10'da "Bugün hava nasıl?" sonrası sorulan kısa "OFDM nedir?" sorusu
    önceki mesajla birleştirilip hava durumu hakkında yanıt üretilmişti."""
    out, skip_reply = [], False
    for m in messages:
        if m.role == "user":
            skip_reply = m.intent in _SKIP_INTENTS
            if not skip_reply:
                out.append({"role": "user", "content": m.content})
        elif not skip_reply:
            out.append({"role": m.role, "content": m.content})
    return out


@router.get("/courses/{course_id}/sessions", response_model=list[SessionOut])
def list_sessions(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_course_for_member(course_id, db, user)
    return db.scalars(select(ChatSession).where(
        ChatSession.course_id == course_id, ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())).all()


@router.post("/courses/{course_id}/sessions", response_model=SessionOut, status_code=201)
def create_session(course_id: int, body: SessionIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    get_course_for_member(course_id, db, user)
    s = ChatSession(user_id=user.id, course_id=course_id, title=body.title or "Yeni sohbet")
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own_session(session_id, db, user))
    db.commit()


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
def list_messages(session_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _own_session(session_id, db, user).messages


@router.post("/sessions/{session_id}/messages", response_model=MessageOut)
def send_message(session_id: int, body: MessageIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db), svc: Services = Depends(get_services)):
    s = _own_session(session_id, db, user)
    course = get_course_for_member(s.course_id, db, user)
    history = _tutor_history(s.messages)
    protected = [ProtectedSolution(p.id, p.solution_embedding) for p in db.scalars(
        select(ProtectedProblem).where(ProtectedProblem.course_id == course.id))]
    turn = TurnInput(
        message=body.content.strip(), course_id=course.id, course_name=course.name, user_id=user.id,
        policy=CoursePolicy.from_dict(course.policy), history=history,
        hint_state=HintState(s.hint_problem, s.hint_level, s.hint_attempts),
        hint_button=body.hint, protected=protected)
    try:
        out = svc.pipeline.respond(turn, Mode.GUARDED)
    except ProviderError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Dil modeli şu an yanıt veremiyor (Google tarafında yoğunluk olabilir). "
                            f"Birkaç saniye sonra tekrar deneyin. Ayrıntı: {str(e)[:200]}") from e

    log.info("yanıt %d ms | tür=%s | yeniden üretim=%d | aşamalar: %s", out.latency_ms, out.intent,
             out.regenerations, ", ".join(f"{k}={v}" for k, v in out.timings.items()))
    db.add(Message(session_id=s.id, role="user", content=turn.message, intent=out.intent))
    reply = Message(
        session_id=s.id, role="assistant", content=out.text, intent=out.intent,
        hint_level=out.hint_state.level or None,
        sources=[{"file_name": r.file_name, "page": r.page, "score": round(r.score, 3),
                  "excerpt": r.text[:300]} for r in out.sources]
                + [{"kind": "web", "title": w["title"], "url": w["url"]}
                   for w in (out.web.sources if out.web else [])],
        regenerations=out.regenerations, blocked=out.blocked, fallback_used=out.fallback_used,
        latency_ms=out.latency_ms)
    reply.guardrail_logs = [GuardrailLog(attempt=g["attempt"], passed=g["passed"], reasons=g["reasons"],
                                         judge_used=g["judge_used"], draft=g["draft"])
                            for g in out.guardrail_log]
    db.add(reply)
    s.hint_problem, s.hint_level, s.hint_attempts = (
        out.hint_state.problem_text, out.hint_state.level, out.hint_state.attempts)
    if s.title == "Yeni sohbet":
        s.title = turn.message[:60] + ("…" if len(turn.message) > 60 else "")
    db.commit()
    db.refresh(reply)
    return reply
