"""Ders politika profili.

Derse özgü davranış koda gömülmez; öğretim elemanı ders oluştururken bu
profili seçer. Varsayılan değerler her ders için makul davranış sağlar.
"""
from dataclasses import asdict, dataclass, field
from enum import Enum


class Strictness(str, Enum):
    LOW = "low"        # yalnızca kesin kalıplar (uzun kod, "cevap: ...")
    MEDIUM = "medium"  # + hesaplanmış sayısal sonuç denetimi, şüpheli yanıtlarda hakem model
    HIGH = "high"      # + tüm yanıtlarda hakem model, kod/türetme sınırı 3 satır


@dataclass
class CoursePolicy:
    strictness: Strictness = Strictness.MEDIUM
    # Kavram açıklarken kısa, genel kod/formül örneğine izin (çözüm değil)
    allow_illustrative_snippets: bool = True
    # İzin verilen en uzun kod/türetme bloğu (satır). Daha uzunu "hazır ürün" sayılır.
    max_snippet_lines: int = 6
    # Öğretim elemanının ek notu (ör. "Sınavda formül kağıdı serbest"), prompta eklenir
    instructor_note: str = ""
    # Kavram sorularında ders materyalini web kaynaklarıyla destekle (problem çözümünde kullanılmaz)
    web_support: bool = True
    extra: dict = field(default_factory=dict)

    @property
    def snippet_limit(self) -> int:
        if not self.allow_illustrative_snippets:
            return 0
        if self.strictness == Strictness.HIGH:
            return min(self.max_snippet_lines, 3)
        return self.max_snippet_lines

    def to_dict(self) -> dict:
        d = asdict(self)
        d["strictness"] = self.strictness.value
        return d

    @classmethod
    def from_dict(cls, d: dict | None) -> "CoursePolicy":
        d = dict(d or {})
        if "strictness" in d:
            d["strictness"] = Strictness(d["strictness"])
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)
