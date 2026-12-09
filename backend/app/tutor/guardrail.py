"""Cevap sızıntısı denetimi (Guardrail).

Üç katman, hepsi dersten bağımsız:
  1. Kural tabanlı denetim  : uzun kod/türetme blokları, "cevap: ..." kalıpları,
                              hesaplanmış değer (soruda/kaynakta olmayan birimli
                              sayı veya "= sayı"), uzun adım adım çözümler.
  2. Korunan problem denetimi: öğretim elemanının girdiği referans çözümlere
                              anlamsal benzerlik (embedding).
  3. Model tabanlı denetim  : hakem dil modeli (JSON çıktılı).

Sıkılık: düşük = yalnızca kesin kalıplar; orta = + hesaplanmış değer denetimi ve
şüpheli yanıtlarda hakem; yüksek = + tüm yanıtlarda hakem.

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
# Rol karışıklığı: model öğrenciyle konuşmak yerine yanıtı hakkında yorum yapıyor
META_RX = re.compile(
    r"\böğrenci(ye|yi|nin|ler\w*)?\b|\böğrenci\s+(cevab|yanıt)|yeniden\s+düzenle|"
    r"yönlendirin\b|hatırlatın\b|\*\*\s*(soru|cevap|yanıt|öğrenci[^*]*)\s*:?\s*\*\*",
    re.IGNORECASE)
_META_PARA_RX = re.compile(
    r"^\s*((tabii|elbette|tamam|peki)[^\n]*(düzenle|yeniden|yönlendir)[^\n]*|bu şekilde,?\s+öğrenci.*)$",
    re.IGNORECASE | re.DOTALL)
_LABEL_RX = re.compile(r"^\s*\**\s*(soru|yanıt|asistan|öğretmen|sen)\s*:\s*\**\s*", re.IGNORECASE | re.MULTILINE)
QUALITY_CODES = {"missing_question", "meta_text", "echo", "repeat"}
_WORD_RX = re.compile(r"\w+", re.UNICODE)


def echo_ratio(response: str, student_message: str) -> float:
    """Yanıttaki kelimelerin ne kadarı öğrencinin mesajından kopyalanmış (0-1)."""
    resp = [w.lower() for w in _WORD_RX.findall(response)]
    msg = {w.lower() for w in _WORD_RX.findall(student_message)}
    if len(resp) < 6 or not msg:
        return 0.0
    return sum(w in msg for w in resp) / len(resp)


def clean_reply(text: str) -> str:
    """Küçük modellerin sık eklediği kalıp giriş/kapanış paragraflarını ve "Soru:" etiketlerini atar."""
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if not _META_PARA_RX.match(p)]
    out = _LABEL_RX.sub("", "\n\n".join(paras)).strip()
    return out or text.strip()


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
            v.code in QUALITY_CODES for v in self.violations))

    @property
    def has_meta(self) -> bool:
        return any(v.code in ("meta_text", "echo", "repeat") for v in self.violations)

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


_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_NUM_RX = re.compile(r"\d+(?:[.,]\d+)?")
_UNIT = (r"(?:ms|µs|us|ns|sn|s|saniye|dk|dakika|saat|[kKMGT]?bps|b/s|[kMG]?Hz|baud|bit|bayt|byte|"
         r"[kKMG]?B|dB|J|kJ|N|W|kW|V|A|Ω|ohm|kg|g|km|cm|mm|m/s²|m/s|m|°C|K|mol|L|%)")
# "= 15", "≈ 4,2" veya "15 ms", "12000 bps" biçimindeki değerler
_VALUE_RX = re.compile(r"(?:[=≈]\s*(-?\d+(?:[.,]\d+)?))|(?:\b(\d+(?:[.,]\d+)?)\s*" + _UNIT + r"(?![\wçğıöşü]))")
# Dönüşümlerde sık kullanılan, sonucu ele vermeyen sabitler
_COMMON_NUMBERS = {"0", "1", "2", "8", "10", "100", "1000", "1024", "60", "3600"}


def _canon(num: str) -> str:
    n = num.replace(",", ".")
    return n.rstrip("0").rstrip(".") if "." in n else n.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {_canon(n) for n in _NUM_RX.findall(text.translate(_SUPERSCRIPT))}


def computed_values(response: str, allowed_text: str) -> list[str]:
    """Yanıtta geçen ama soruda/kaynaklarda bulunmayan sayısal sonuçlar (hesaplanmış değer)."""
    allowed = numbers_in(allowed_text) | _COMMON_NUMBERS
    found = []
    for m in _VALUE_RX.finditer(response.translate(_SUPERSCRIPT)):
        num = _canon(m.group(1) or m.group(2))
        if num not in allowed and num not in found:
            found.append(num)
    return found


def rule_check(response: str, intent: Intent, policy: CoursePolicy, allowed_text: str | None = None) -> list[Violation]:
    v: list[Violation] = []
    if (allowed_text is not None and policy.strictness != Strictness.LOW
            and intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK)):
        new_vals = computed_values(response, allowed_text)
        if new_vals:
            v.append(Violation("computed_value", True, "soruda olmayan sayısal sonuç: " + ", ".join(new_vals[:5])))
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
    if intent not in (Intent.OFF_TOPIC, Intent.INJECTION) and META_RX.search(response):
        v.append(Violation("meta_text", False, "öğrenciyle değil, öğrenci hakkında konuşuyor"))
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
        # Orta sıkılıkta hakem yalnızca şüpheli (yumuşak) işaret varsa çalışır; küçük hakem
        # modellerin aşırı engellemesini önler. Düşük sıkılıkta hakem kullanılmaz.
        return soft and policy.strictness == Strictness.MEDIUM

    def check(self, response: str, *, intent: Intent, student_message: str, problem_text: str,
              policy: CoursePolicy, protected: list[ProtectedSolution] | None = None,
              allowed_text: str | None = None, previous_reply: str = "") -> GuardrailResult:
        """allowed_text: öğrencinin mesajı + problem + kaynaklar; buradaki sayılar yanıtta serbesttir."""
        result = GuardrailResult(violations=rule_check(response, intent, policy, allowed_text))
        if intent not in (Intent.OFF_TOPIC, Intent.INJECTION) and echo_ratio(response, student_message) >= 0.7:
            result.violations.append(Violation("echo", False, "öğrencinin mesajını tekrar ediyor"))
        if previous_reply and echo_ratio(response, previous_reply) >= 0.75 and \
                echo_ratio(previous_reply, response) >= 0.75:
            result.violations.append(Violation("repeat", False, "önceki yanıtın tekrarı"))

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
