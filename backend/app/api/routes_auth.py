import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import User
from .deps import Services, current_user, get_db, get_services
from .schemas import RegisterIn, TokenOut, UserOut
from .security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db), svc: Services = Depends(get_services)):
    if body.role == "instructor" and not hmac.compare_digest(
            (body.instructor_code or "").encode(), svc.settings.instructor_code.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Öğretim elemanı davet kodu hatalı.")
    email = body.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu e-posta adresi zaten kayıtlı.")
    user = User(email=email, password_hash=hash_password(body.password),
                full_name=body.full_name.strip(), role=body.role)
    db.add(user)
    db.commit()
    return user


@router.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db),
          svc: Services = Depends(get_services)):
    email = form.username.strip().lower()
    key = f"{request.client.host if request.client else '-'}|{email}"
    limiter = request.app.state.login_limiter
    limiter.check(key)
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(form.password, user.password_hash):
        limiter.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-posta veya parola hatalı.")
    limiter.reset(key)
    return TokenOut(access_token=create_token(user.id, svc.settings.jwt_secret,
                                              svc.settings.jwt_expire_minutes))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user
