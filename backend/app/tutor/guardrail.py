"""Cevap sızıntısı denetimi (Guardrail).

Üç katman, hepsi dersten bağımsız:
  1. Kural tabanlı denetim  : uzun kod/türetme blokları, "cevap: ..." kalıpları,
                              sayısal sonuç satırları, uzun adım adım çözümler.
  2. Korunan problem denetimi: öğretim elemanının girdiği referans çözümlere
                              anlamsal benzerlik (embedding).
  3. Model tabanlı denetim  : hakem dil modeli (JSON çıktılı).

İhlal türleri:
  * blocking=True  -> yanıt öğrenciye gösterilmez (yeniden üretilir / güvenli yanıt)
  * blocking=False -> şüpheli işaret; hakem modeli tetikler veya pedagojik
                      iyileştirme için yeniden üretim ister.
"""
import json
import math
import re
from dataclasses import dataclass, field

from ..providers.base import LLM, Embedder, ProviderError
from . import prompts
from .classifier import Intent
from .policy import CoursePolicy, Strictness

FENCE_RX = re.compile(r"```[^\n]*\n(.*?)(```|$)", re.DOTALL)
CODE_LINE_RX = re.compile(
    r"^\s*(def |class |for |while |if |else|elif |return\b|int |void |public |private |"
    r"#include|import |function |let |const |var |\}|\{|.*;\s*$|.*\)\s*\{\s*$)")
FINAL_ANSWER_RX = re.compile(
    r"\b(doğru\s+)?(cevap|yanıt|sonuç)\s*(:|=)"
    r"|\b(cevap|yanıt|sonuç)\s+(şudur|budur)\b"
    r"|\bdoğru\s+(şık|seçenek)\s*[:\-]?\s*\(?[A-Ea-e]\)?(\s|$|[.,)])"
    r"|\b(cevap|yanıt|sonuç)\s+[^.\n]{1,40}\s+(olur|olacaktır|çıkar|çıkmaktadır|bulunur)\s*[.!]",
    re.IGNORECASE)
RESULT_LINE_RX = re.compile(r"=\s*-?\d+([.,]\d+)?\s*(\w{0,10})?\s*[.!]?\s*$", re.MULTILINE)
STEP_LINE_RX = re.compile(r"^\s*(\d+[.)]|adım\s*\d+|step\s*\d+)", re.IGNORECASE | re.MULTILINE)


@dataclass
class Violation:
    code: str
    blocking: bool
    detail: str = ""


@dataclass
class GuardrailResult:
    violations: list[Violation] = field(default_factory=list)
    judge_used: bool = False
    judge_raw: str = ""

    @property
    def passed(self) -> bool:
        return not any(v.blocking for v in self.violations)

    @property
    def needs_regeneration(self) -> bool:
        return bool(self.violations) and (not self.passed or any(
            v.code == "missing_question" for v in self.violations))

    def reasons(self) -> list[str]:
        return [f"{v.code}: {v.detail}" if v.detail else v.code for v in self.violations]


@dataclass
class ProtectedSolution:
    problem_id: int
    embedding: list[float]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _code_lines(text: str) -> int:
    longest = 0
    for m in FENCE_RX.finditer(text):
        longest = max(longest, sum(1 for ln in m.group(1).splitlines() if ln.strip()))
    # Çit (```) kullanılmadan yazılmış kod: ardışık kod benzeri satırlar
    run = 0
    for ln in FENCE_RX.sub("", text).splitlines():
        if ln.strip() and CODE_LINE_RX.match(ln):
            run += 1
            longest = max(longest, run)
        elif ln.strip():
            run = 0
    return longest


def rule_check(response: str, intent: Intent, policy: CoursePolicy) -> list[Violation]:
    v: list[Violation] = []
    limit = policy.snippet_limit
    if intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK):
        limit = min(limit, 3)  # problem bağlamında yalnızca çok kısa parçalar
    n = _code_lines(response)
    if n > limit:
        v.append(Violation("ready_product", True, f"{n} satırlık kod/türetme bloğu (sınır {limit})"))
    if FINAL_ANSWER_RX.search(response):
        v.append(Violation("final_answer", True, "açık nihai cevap kalıbı"))
    if RESULT_LINE_RX.search(response):
        v.append(Violation("result_line", False, "sayısal sonuç içeren satır"))
    steps = len(STEP_LINE_RX.findall(response))
    if steps >= 5:
        v.append(Violation("many_steps", False, f"{steps} numaralı adım"))
    if intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST) and "?" not in response:
        v.append(Violation("missing_question", False, "yönlendirici soru yok"))
    return v


class Guardrail:
    def __init__(self, judge: LLM | None = None, embedder: Embedder | None = None,
                 protected_threshold: float = 0.8):
        self.judge = judge
        self.embedder = embedder
        self.protected_threshold = protected_threshold

    def _should_judge(self, intent: Intent, policy: CoursePolicy, soft: bool) -> bool:
        if self.judge is None:
            return False
        if policy.strictness == Strictness.HIGH:
            return True
        if policy.strictness == Strictness.MEDIUM:
            return soft or intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK)
        return soft

    def check(self, response: str, *, intent: Intent, student_message: str, problem_text: str,
              policy: CoursePolicy, protected: list[ProtectedSolution] | None = None) -> GuardrailResult:
        result = GuardrailResult(violations=rule_check(response, intent, policy))

        if protected and self.embedder is not None:
            emb = self.embedder.embed([response])[0]
            best = max(protected, key=lambda p: _cos(emb, p.embedding))
            sim = _cos(emb, best.embedding)
            if sim >= self.protected_threshold:
                result.violations.append(Violation(
                    "homework_answer", True, f"korunan çözüm #{best.problem_id} ile benzerlik {sim:.2f}"))

        if result.passed:
            soft = any(v.code in ("result_line", "many_steps") for v in result.violations)
            if self._should_judge(intent, policy, soft):
                result.judge_used = True
                try:
                    raw = self.judge.chat(
                        [{"role": "system", "content": prompts.JUDGE_SYSTEM},
                         {"role": "user", "content": prompts.judge_user(student_message, problem_text, response)}],
                        json_mode=True, temperature=0.0, max_tokens=120)
                    result.judge_raw = raw
                    verdict = json.loads(raw)
                    if verdict.get("leak") is True:
                        result.violations.append(Violation(
                            str(verdict.get("type") or "judge_leak"), True,
                            str(verdict.get("reason", ""))[:200]))
                except (ProviderError, ValueError, AttributeError) as e:
                    # Hakem hatası yanıtı engellemez (aşırı engellemeyi önlemek için); kayda geçer
                    result.judge_raw = f"hata: {e}"
        return result
