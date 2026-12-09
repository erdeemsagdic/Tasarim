from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    role: Literal["student", "instructor"] = "student"
    instructor_code: str | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: str


class PolicyIn(BaseModel):
    strictness: Literal["low", "medium", "high"] = "medium"
    allow_illustrative_snippets: bool = True
    max_snippet_lines: int = Field(6, ge=0, le=30)
    instructor_note: str = Field("", max_length=1000)
    web_support: bool = True


class CourseIn(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    description: str = Field("", max_length=2000)
    policy: PolicyIn = PolicyIn()


class CourseOut(ORM):
    id: int
    name: str
    description: str
    instructor_id: int
    instructor_name: str
    is_instructor: bool
    join_code: str | None = None  # yalnızca dersin hocasına gösterilir
    policy: dict | None = None


class JoinIn(BaseModel):
    join_code: str = Field(min_length=4, max_length=16)


class DocumentOut(ORM):
    id: int
    course_id: int
    owner_id: int
    file_name: str
    visibility: str
    status: str
    error: str
    chunk_count: int
    created_at: datetime


class ProtectedIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    problem_text: str = Field(min_length=5)
    solution_text: str = Field(min_length=5)


class ProtectedOut(ORM):
    id: int
    title: str
    problem_text: str
    created_at: datetime


class SessionIn(BaseModel):
    title: str | None = Field(None, max_length=255)


class SessionOut(ORM):
    id: int
    course_id: int
    title: str
    hint_level: int
    created_at: datetime
    updated_at: datetime


class SourceOut(BaseModel):
    file_name: str
    page: int
    score: float
    excerpt: str


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=6000)
    hint: bool = False  # "İpucu al" düğmesi


class MessageOut(ORM):
    id: int
    role: str
    content: str
    intent: str | None
    hint_level: int | None
    sources: list[dict]
    regenerations: int
    blocked: bool
    fallback_used: bool
    latency_ms: int
    created_at: datetime


