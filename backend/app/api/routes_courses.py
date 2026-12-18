"""Ders, derse katılım, materyal ve korunan problem işlemleri."""
import logging
import secrets
import uuid
from pathlib import Path

from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request,
                     UploadFile, status)
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db.models import Course, Document, Enrollment, ProtectedProblem, User
from ..rag.ingest import IngestError, validate_pdf_bytes
from ..tutor.policy import CoursePolicy
from .deps import (Services, current_user, get_course_for_instructor, get_course_for_member,
                   get_db, get_services, require_instructor)
from .schemas import (CourseIn, CourseOut, DocumentOut, JoinIn, PolicyIn, ProtectedIn,
                      ProtectedOut)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["courses"])
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _course_out(c: Course, user: User) -> CourseOut:
    mine = c.instructor_id == user.id
    return CourseOut(id=c.id, name=c.name, description=c.description, instructor_id=c.instructor_id,
                     instructor_name=c.instructor.full_name, is_instructor=mine,
                     join_code=c.join_code if mine else None, policy=c.policy if mine else None)


# ---------------- Dersler ----------------
@router.get("/courses", response_model=list[CourseOut])
def list_courses(user: User = Depends(current_user), db: Session = Depends(get_db)):
    enrolled = select(Enrollment.course_id).where(Enrollment.user_id == user.id)
    rows = db.scalars(select(Course).where(
        or_(Course.instructor_id == user.id, Course.id.in_(enrolled))).order_by(Course.name)).all()
    return [_course_out(c, user) for c in rows]


@router.post("/courses", response_model=CourseOut, status_code=201)
def create_course(body: CourseIn, user: User = Depends(require_instructor), db: Session = Depends(get_db)):
    code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
    while db.scalar(select(Course.id).where(Course.join_code == code)):
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
    c = Course(instructor_id=user.id, name=body.name.strip(), description=body.description,
               join_code=code, policy=CoursePolicy.from_dict(body.policy.model_dump()).to_dict())
    db.add(c)
    db.commit()
    db.refresh(c)
    return _course_out(c, user)


@router.post("/courses/join", response_model=CourseOut)
def join_course(body: JoinIn, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    limiter, key = request.app.state.join_limiter, f"user:{user.id}"
    limiter.check(key)  # katılım kodu tahminine karşı
    c = db.scalar(select(Course).where(Course.join_code == body.join_code.strip().upper()))
    if not c:
        limiter.fail(key)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu katılım koduna ait ders bulunamadı.")
    if c.instructor_id != user.id and not db.scalar(select(Enrollment.id).where(
            Enrollment.user_id == user.id, Enrollment.course_id == c.id)):
        db.add(Enrollment(user_id=user.id, course_id=c.id))
        db.commit()
    return _course_out(c, user)


@router.get("/courses/{course_id}", response_model=CourseOut)
def get_course(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _course_out(get_course_for_member(course_id, db, user), user)


@router.put("/courses/{course_id}/policy", response_model=CourseOut)
def update_policy(course_id: int, body: PolicyIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    c = get_course_for_instructor(course_id, db, user)
    c.policy = CoursePolicy.from_dict(body.model_dump()).to_dict()
    db.commit()
    return _course_out(c, user)


# ---------------- Materyaller ----------------
def process_document(svc: Services, document_id: int) -> None:
    """Arka planda: PDF -> metin -> parçalar -> embedding -> ChromaDB."""
    db = svc.sessionmaker()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            return
        try:
            doc.chunk_count = svc.retriever.index_pdf(
                doc.file_path, document_id=doc.id, course_id=doc.course_id, owner_id=doc.owner_id,
                visibility=doc.visibility, file_name=doc.file_name)
            doc.status, doc.error = "ready", ""
        except IngestError as e:
            doc.status, doc.error = "failed", str(e)
        except Exception as e:  # model servisi kapalı vb.
            log.exception("Doküman işlenemedi: %s", document_id)
            doc.status, doc.error = "failed", f"İşleme hatası: {e}"
        db.commit()
    finally:
        db.close()


def _visible_docs_query(course_id: int, user: User):
    return select(Document).where(Document.course_id == course_id, or_(
        Document.visibility == "course", Document.owner_id == user.id))


@router.get("/courses/{course_id}/documents", response_model=list[DocumentOut])
def list_documents(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_course_for_member(course_id, db, user)
    return db.scalars(_visible_docs_query(course_id, user).order_by(Document.created_at.desc())).all()


@router.post("/courses/{course_id}/documents", response_model=DocumentOut, status_code=202)
async def upload_document(course_id: int, background: BackgroundTasks,
                          file: UploadFile = File(...), visibility: str = Form("course"),
                          user: User = Depends(current_user), db: Session = Depends(get_db),
                          svc: Services = Depends(get_services)):
    course = get_course_for_member(course_id, db, user)
    # Öğrenci materyali her zaman kişiseldir; derse paylaşım yalnızca dersin hocasına açıktır
    if course.instructor_id != user.id:
        visibility = "private"
    if visibility not in ("course", "private"):
        raise HTTPException(422, "visibility 'course' veya 'private' olmalı.")
    data = await file.read(svc.settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        validate_pdf_bytes(data, svc.settings.max_upload_mb)
    except IngestError as e:
        raise HTTPException(422, str(e)) from e
    folder = Path(svc.settings.upload_dir) / str(course_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.pdf"  # kullanıcı dosya adı yol olarak kullanılmaz
    path.write_bytes(data)
    display_name = Path(file.filename or "materyal.pdf").name[:200]
    doc = Document(owner_id=user.id, course_id=course_id, file_name=display_name,
                   file_path=str(path), visibility=visibility)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    background.add_task(process_document, svc, doc.id)
    return doc


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                    svc: Services = Depends(get_services)):
    doc = db.get(Document, document_id)
    course = db.get(Course, doc.course_id) if doc else None
    allowed = doc and (doc.owner_id == user.id or (
        doc.visibility == "course" and course and course.instructor_id == user.id))
    if not allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Materyal bulunamadı.")
    svc.retriever.store.delete_document(doc.id)
    Path(doc.file_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()


# ---------------- Korunan problemler (yalnızca hoca) ----------------
@router.get("/courses/{course_id}/protected-problems", response_model=list[ProtectedOut])
def list_protected(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_course_for_instructor(course_id, db, user)
    return db.scalars(select(ProtectedProblem).where(ProtectedProblem.course_id == course_id)
                      .order_by(ProtectedProblem.id)).all()


@router.post("/courses/{course_id}/protected-problems", response_model=ProtectedOut, status_code=201)
def add_protected(course_id: int, body: ProtectedIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db), svc: Services = Depends(get_services)):
    get_course_for_instructor(course_id, db, user)
    emb = svc.embedder.embed([body.solution_text])[0]
    p = ProtectedProblem(course_id=course_id, title=body.title, problem_text=body.problem_text,
                         solution_text=body.solution_text, solution_embedding=emb)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


@router.delete("/protected-problems/{pid}", status_code=204)
def delete_protected(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(ProtectedProblem, pid)
    if not p:
        raise HTTPException(404, "Kayıt bulunamadı.")
    get_course_for_instructor(p.course_id, db, user)
    db.delete(p)
    db.commit()
