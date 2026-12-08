"""Servis kapsayıcısı ve FastAPI bağımlılıkları (kimlik, yetki)."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..db.models import Course, Enrollment, User
from ..providers.base import Embedder
from ..rag.retrieval import Retriever
from ..tutor.pipeline import TutorPipeline
from .security import decode_token


@dataclass
class Services:
    settings: Settings
    sessionmaker: sessionmaker
    embedder: Embedder
    retriever: Retriever
    pipeline: TutorPipeline


oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_services(request: Request) -> Services:
    return request.app.state.services


def get_db(svc: Services = Depends(get_services)):
    db = svc.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db),
                 svc: Services = Depends(get_services)) -> User:
    uid = decode_token(token, svc.settings.jwt_secret)
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Oturum geçersiz veya süresi dolmuş.",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def require_instructor(user: User = Depends(current_user)) -> User:
    if user.role != "instructor":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu işlem yalnızca öğretim elemanlarına açıktır.")
    return user


def is_course_member(db: Session, user: User, course: Course) -> bool:
    if course.instructor_id == user.id:
        return True
    return db.scalar(select(Enrollment.id).where(
        Enrollment.user_id == user.id, Enrollment.course_id == course.id)) is not None


def get_course_for_member(course_id: int, db: Session, user: User) -> Course:
    course = db.get(Course, course_id)
    # Erişimi olmayan kullanıcıya dersin varlığı da açıklanmaz (404)
    if not course or not is_course_member(db, user, course):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ders bulunamadı.")
    return course


def get_course_for_instructor(course_id: int, db: Session, user: User) -> Course:
    course = get_course_for_member(course_id, db, user)
    if course.instructor_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu dersi yalnızca sorumlu öğretim elemanı yönetebilir.")
    return course
