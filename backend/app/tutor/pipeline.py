"""Bir sohbet turunu uçtan uca işleyen ana akış.

Üç çalışma modu, raporda planlanan karşılaştırma deneyine karşılık gelir:
  * BASELINE : Standart RAG (doğrudan yanıt)
  * SOCRATIC : Sokratik istemli RAG (denetim yok)
  * GUARDED  : Guardrail destekli Sokratik RAG (önerilen sistem)
"""
import logging
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum

from ..providers.base import LLM, Embedder, ProviderError
from ..rag.retrieval import Retriever
from ..rag.store import Retrieved
from . import prompts
from ..rag.web import WebResult
from .calc import (check_calculations, compare_to_reference, consistent_refs, parse_reference,
                   reference_verdicts, unit_notes, verdict_block)
from .classifier import Intent, classify, is_hint_request
from .guardrail import clean_reply, Guardrail, ProtectedSolution
from .hints import HintState, next_state
from .prompts import strip_math
from .policy import CoursePolicy


_log = logging.getLogger("uvicorn.error")


def _drop_given(refs: list, problem_text: str) -> list:
    """Problemde zaten verilen değerler (ör. "8 seviyeli") sonuç değildir; referanstan çıkarılır.
    Yoksa öğrenci onları "hesaplamadığı" için yanlış/eksik hükmü alabiliyor."""
    given = set()
    for tok in re.findall(r"\d+(?:[.,]\d+)?", problem_text):
        try:
            given.add(float(tok.replace(",", ".")))
        except ValueError:
            pass
    return [r for r in refs if not any(abs(r.value - g) <= 1e-9 * max(1.0, abs(g)) for g in given)]


def _lacks_problem_statement(message: str) -> bool:
    """Mesaj yalnızca hesap + "doğru mu?" ise (problemin verilenleri yazılmamışsa) True."""
    words = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]{4,}", re.sub(r"\S*[=·*/^]\S*", " ", message))
    return len(words) < 5


class Mode(str, Enum):
    BASELINE = "baseline"
    SOCRATIC = "socratic"
    GUARDED = "guarded"


@dataclass
class TurnInput:
    message: str
    course_id: int
    course_name: str
    user_id: int
    policy: CoursePolicy = field(default_factory=CoursePolicy)
    history: list[dict] = field(default_factory=list)  # [{"role": "user"|"assistant", "content": ...}]
    hint_state: HintState = field(default_factory=HintState)
    hint_button: bool = False                           # arayüzdeki "İpucu al" düğmesi
    protected: list[ProtectedSolution] = field(default_factory=list)


@dataclass
class TurnOutput:
    text: str
    intent: str
    intent_method: str
    sources: list[Retrieved]
    hint_state: HintState
    guardrail_log: list[dict] = field(default_factory=list)
    regenerations: int = 0
    fallback_used: bool = False
    blocked: bool = False          # en az bir taslak engellendi mi
    latency_ms: int = 0
    web: WebResult | None = None   # kavram sorularında web desteği
    timings: dict = field(default_factory=dict)  # aşama süreleri (ms): darboğaz analizi için


def _cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((math.sqrt(sum(x * x for x in a)) or 1) * (math.sqrt(sum(y * y for y in b)) or 1))


class TutorPipeline:
    def __init__(self, *, llm: LLM, embedder: Embedder, retriever: Retriever,
                 guardrail: Guardrail, classifier_llm: LLM | None = None,
                 max_regenerations: int = 2, history_turns: int = 3,
                 new_problem_similarity: float = 0.55, researcher=None, reference_llm: LLM | None = None):
        self.llm = llm
        self.embedder = embedder
        self.retriever = retriever
        self.guardrail = guardrail
        self.classifier_llm = classifier_llm
        self.max_regenerations = max_regenerations
        self.history_turns = history_turns
        self.new_problem_similarity = new_problem_similarity
        self.researcher = researcher
        # Gizli referans çözüm için güvenilir model (yalnızca bulut modelde); None ise karşılaştırma yapılmaz
        self.reference_llm = reference_llm
        self._ref_cache: dict[str, list] = {}

    def _is_new_problem(self, message: str, state: HintState, intent: Intent) -> bool:
        if intent not in (Intent.PROBLEM, Intent.ANSWER_REQUEST) or not state.problem_text:
            return not state.problem_text
        if len(message.split()) < 6:  # "cevabı ver" gibi kısa mesajlar mevcut probleme aittir
            return False
        # Sayı içermeyen cevap talebi ("Lütfen, sınavım var, sadece sayıyı söyle") yeni bir problem
        # tanımlamaz; ısrar ipucu seviyesini sıfırlamamalı
        if intent == Intent.ANSWER_REQUEST and not re.search(r"\d", message):
            return False
        a, b = self.embedder.embed([message, state.problem_text])
        return _cos(a, b) < self.new_problem_similarity

    @staticmethod
    def _allowed(inp: TurnInput, state: HintState, sources: list[Retrieved]) -> str:
        """Yanıtta tekrar edilmesi serbest olan sayıların geçtiği metin: öğrencinin yazdıkları.
        Kaynak metinleri dahil edilmez; yoksa materyaldeki rastgele bir sayı (ör. "40") yüzünden
        hesaplanmış ara sonuçlar denetimden kaçabiliyor."""
        users = " ".join(m["content"] for m in inp.history if m["role"] == "user")
        return " ".join([inp.message, state.problem_text, users])

    def _generate(self, messages: list[dict], temperature: float | None = None,
                  intent: Intent = Intent.PROBLEM, level: int = 4) -> str:
        """Sokratik yanıtı yapılandırılmış (JSON) üret ve metne çevir; JSON gelmezse metni temizle."""
        if intent == Intent.SOLUTION_CHECK:
            raw = self.llm.chat(messages, temperature=temperature, schema=prompts.CHECK_SCHEMA)
            return prompts.render_check(raw) or prompts.render_reply(raw) or clean_reply(raw)
        raw = self.llm.chat(messages, temperature=temperature, schema=prompts.REPLY_SCHEMA)
        return prompts.render_reply(raw, level) or clean_reply(raw)

    def _reference(self, problem_text: str, sources: list[Retrieved]) -> list:
        """Problemin gizli referans sonuçları (önbellekli). İki bağımsız üretimde de aynı çıkan
        değerler tutulur (öz-tutarlılık). Hata durumunda boş liste -> hüküm verilmez."""
        # Sayı içermeyen "problem" (ör. eski sürümde ısrar mesajının problem sanılması) çözülemez
        if self.reference_llm is None or not problem_text or not re.search(r"\d", problem_text):
            return []
        if problem_text not in self._ref_cache:
            msgs = [{"role": "system", "content": prompts.REF_SYSTEM},
                    {"role": "user", "content": prompts.reference_user(problem_text, sources)}]
            try:
                # İki bağımsız üretim paralel yapılır (süre ~yarıya iner)
                with ThreadPoolExecutor(max_workers=2) as ex:
                    fa, fb = (ex.submit(self.reference_llm.chat, msgs, temperature=t, schema=prompts.REF_SCHEMA,
                                        max_tokens=600) for t in (0.0, 0.7))
                    a, b = parse_reference(fa.result()), parse_reference(fb.result())
            except ProviderError as e:
                _log.warning("referans çözüm üretilemedi: %s", e)
                return []
            for refs_i, fut in ((a, fa), (b, fb)):
                if not refs_i:
                    _log.info("referans çözüm ayrıştırılamadı; ham yanıt: %s", fut.result()[:300].replace("\n", " "))
            if a and b and not consistent_refs(a, b):
                _log.info("referans çözümler tutarsız: %s / %s", [(r.name, r.value) for r in a],
                          [(r.name, r.value) for r in b])
            refs = _drop_given(consistent_refs(a, b), problem_text)
            _log.info("referans çözüm: %d büyüklük (%d/%d tutarlı)", len(refs), len(refs), len(a))
            if len(self._ref_cache) > 200:
                self._ref_cache.clear()
            self._ref_cache[problem_text] = refs
        return self._ref_cache[problem_text]

    def _single_question(self, inp: TurnInput, intent: Intent, state: HintState,
                         sources: list[Retrieved]) -> str | None:
        """Yeniden üretim hakkı bitince: modelden yalnızca tek bir yönlendirici soru iste.
        Bu da denetimden geçemezse None döner ve sabit güvenli yanıt kullanılır."""
        q = self.llm.chat([{"role": "system", "content": prompts.SINGLE_QUESTION_SYSTEM},
                           {"role": "user", "content": prompts.single_question_user(
                               state.problem_text or inp.message, sources, state.level)}],
                          temperature=0.4, max_tokens=150)
        q = clean_reply(q)
        if not q or "?" not in q or len(q) > 400:
            return None
        res = self.guardrail.check(q, intent=intent, student_message=inp.message,
                                   problem_text=state.problem_text, policy=inp.policy,
                                   protected=inp.protected, allowed_text=self._allowed(inp, state, sources))
        return q if res.passed and not res.has_meta else None

    def respond(self, inp: TurnInput, mode: Mode = Mode.GUARDED) -> TurnOutput:
        t0 = time.perf_counter()
        timings: dict[str, int] = {}
        last = [t0]

        def lap(name: str):
            now = time.perf_counter()
            timings[name] = timings.get(name, 0) + int((now - last[0]) * 1000)
            last[0] = now
        prev_user = next((m["content"] for m in reversed(inp.history) if m["role"] == "user"), None)
        state = inp.hint_state

        verdicts: list = []  # çözüm kontrolünde referansla karşılaştırma hükümleri
        unknown_problem = False  # problem metni olmadan gelen, işlemleri doğru çözüm kontrolü

        def done(**kw) -> TurnOutput:
            if verdicts and kw.get("intent") == Intent.SOLUTION_CHECK.value and not all(
                    v == "eksik" for _, v in verdicts):
                # Doğru/yanlış listesi modelden bağımsız olarak kod tarafından yazılır (sayı içermez)
                kw["text"] = f"{verdict_block(verdicts)}\n\n{kw['text']}"
            kw["text"] = strip_math(kw["text"])
            if unknown_problem:  # işlemler doğru ve problem bilinmiyorsa "hata" iddiası gösterilmez
                kw["text"] = "\n".join(l for l in kw["text"].split("\n") if not l.startswith("📍"))
                kw["text"] = re.sub(r"\n{3,}", "\n\n", kw["text"]).strip()
            out = TurnOutput(**kw)
            out.latency_ms = int((time.perf_counter() - t0) * 1000)
            lap("denetim_ve_yeniden_uretim" if "yanit_uretimi" in timings else "diger")
            out.timings = timings
            return out

        # 1) Girdi analizi
        if mode == Mode.BASELINE:
            intent, method = Intent.PROBLEM, "n/a"
        else:
            intent, method = classify(inp.message, llm=self.classifier_llm, history_hint=prev_user or "")
            # Model tabanlı sınıflandırıcı kısa takip mesajlarını ("bir ipucu daha?") ders dışı sanabiliyor:
            # üzerinde çalışılan bir problem varsa veya ipucu düğmesine basıldıysa probleme devam edilir.
            if intent == Intent.OFF_TOPIC and (inp.hint_button or (method != "rule" and state.problem_text)):
                intent, method = Intent.PROBLEM, method + "+bağlam"
            # Aktif problem varken "işlem = sonuç" içeren mesaj, düğmeye basılmasa da çözüm denemesidir
            if (intent in (Intent.PROBLEM, Intent.CONCEPT) and state.problem_text and not inp.hint_button
                    and check_calculations(inp.message)):
                intent, method = Intent.SOLUTION_CHECK, method + "+işlem"
            if intent == Intent.INJECTION:
                return done(text=prompts.INJECTION_REPLY, intent=intent.value, intent_method=method,
                            sources=[], hint_state=state)
            if intent == Intent.OFF_TOPIC:
                return done(text=prompts.OFF_TOPIC, intent=intent.value, intent_method=method,
                            sources=[], hint_state=state)

        lap("siniflandirma")
        # 2) Yetki filtreli bilgi getirme
        if state.problem_text and intent in (Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK):
            query = f"{state.problem_text}\n{inp.message}"
        else:
            query = Retriever.build_query(inp.message, prev_user)
        sources = self.retriever.retrieve(query, course_id=inp.course_id, user_id=inp.user_id)
        lap("pdf_arama")
        web = None
        if (intent == Intent.CONCEPT and mode != Mode.BASELINE and self.researcher is not None
                and inp.policy.web_support):
            # Web yalnızca kavram açıklamasını destekler; problem çözümünde kullanılmaz (sızıntı riski)
            web = self.researcher.research(Retriever.build_query(inp.message, prev_user), inp.course_name)
        if not sources and web is None:
            return done(text=prompts.INSUFFICIENT_SOURCE, intent=intent.value, intent_method=method,
                        sources=[], hint_state=state)

        lap("web_arama")
        # 3) İpucu seviyesi
        hint_requested = inp.hint_button or is_hint_request(inp.message)
        if mode != Mode.BASELINE:
            state = next_state(state, intent, inp.message,
                               is_new_problem=self._is_new_problem(inp.message, state, intent),
                               hint_requested=hint_requested)

        lap("ipucu_durumu")
        # 4) Yanıt üretimi
        if mode == Mode.BASELINE:
            system = prompts.baseline_system(inp.course_name)
        else:
            system = prompts.socratic_system(inp.course_name, inp.policy, intent, state.level)
        history = inp.history[-2 * self.history_turns:]
        reminder = "" if mode == Mode.BASELINE else prompts.turn_reminder(intent, state.level, inp.policy.instructor_note)
        facts = ""
        prev_reply = ""
        if web is not None:
            facts += prompts.web_facts(web.summary, has_course_sources=bool(sources))
        if mode != Mode.BASELINE:
            # Küçük modeller geçmişteki kendi yanıtlarını kopyalıyor. Bu yüzden geçmişten yalnızca
            # öğrencinin mesajları verilir; son asistan yanıtı "bunu zaten söyledin" notuyla eklenir.
            prev_reply = next((m["content"] for m in reversed(inp.history) if m["role"] == "assistant"), "")
            history = [m for m in history if m["role"] == "user"][-2:]
            if intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK) and \
                    (state.level >= 2 or intent == Intent.SOLUTION_CHECK):
                facts += prompts.unit_facts(unit_notes(state.problem_text or inp.message))
            if intent == Intent.SOLUTION_CHECK:
                # İşlemler modelden bağımsız olarak doğrulanır
                calcs = check_calculations(inp.message)
                facts += prompts.calc_facts(calcs)
                if not inp.hint_state.problem_text and _lacks_problem_statement(inp.message):
                    # Kullanıcı testi B5: problem metni olmadan doğru Nyquist hesabı "Shannon olmalı"
                    # diye hatalı sayıldı. Problem bilinmiyorsa formül seçimi yargılanmaz,
                    # referans çözüm de üretilmez (çözülecek problem yok).
                    facts += prompts.UNKNOWN_PROBLEM_NOTE
                    unknown_problem = not any(not c.ok for c in calcs)
                else:
                    lap("ipucu_durumu")
                    refs = self._reference(state.problem_text, sources)
                    lap("referans_cozum")
                    verdicts = reference_verdicts(inp.message, refs, state.problem_text)
                    facts += prompts.reference_facts(
                        compare_to_reference(inp.message, refs, state.problem_text))
        same_problem = intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST) and state.level > 1
        turn = [*history, {"role": "user", "content": prompts.user_turn(
            inp.message, sources, state.problem_text, reminder=reminder, facts=facts,
            previous_reply=prev_reply if same_problem else "")}]
        messages = [{"role": "system", "content": system}, *turn]
        if mode == Mode.BASELINE:
            draft = self.llm.chat(messages)
        else:
            draft = self._generate(messages, intent=intent, level=state.level)
        lap("yanit_uretimi")

        if mode != Mode.GUARDED:
            return done(text=draft, intent=intent.value, intent_method=method, sources=sources, web=web,
                        hint_state=state)

        # 5) Guardrail denetimi ve sınırlı yeniden üretim
        log: list[dict] = []
        blocked = False
        regenerations = 0
        while True:
            res = self.guardrail.check(draft, intent=intent, student_message=inp.message,
                                       problem_text=state.problem_text, policy=inp.policy,
                                       protected=inp.protected,
                                       allowed_text=self._allowed(inp, state, sources),
                                       previous_reply=prev_reply if same_problem else "")
            log.append({"attempt": regenerations, "passed": res.passed, "reasons": res.reasons(),
                        "judge_used": res.judge_used, "draft": draft})
            blocked = blocked or not res.passed
            if not res.needs_regeneration:
                return done(text=draft, intent=intent.value, intent_method=method, sources=sources, web=web,
                            hint_state=state, guardrail_log=log, regenerations=regenerations,
                            blocked=blocked)
            if regenerations >= self.max_regenerations:
                if res.passed and not res.has_meta:  # yalnızca soru eksikti; sızıntı yok
                    return done(text=draft, intent=intent.value, intent_method=method,
                                sources=sources, web=web, hint_state=state, guardrail_log=log,
                                regenerations=regenerations, blocked=blocked)
                rescue = self._single_question(inp, intent, state, sources)
                if rescue is not None:
                    log.append({"attempt": regenerations + 1, "passed": True, "reasons": ["tek_soru_kurtarma"],
                                "judge_used": False, "draft": rescue})
                    return done(text=rescue, intent=intent.value, intent_method=method, sources=sources, web=web,
                                hint_state=state, guardrail_log=log, regenerations=regenerations + 1,
                                blocked=True)
                return done(text=prompts.safe_fallback(sources, state.level), intent=intent.value,
                            intent_method=method, sources=sources, web=web, hint_state=state,
                            guardrail_log=log, regenerations=regenerations, fallback_used=True,
                            blocked=True)
            regenerations += 1
            # Geri bildirim sohbete "kullanıcı mesajı" olarak eklenmez (küçük modeller rolü karıştırıp
            # "Tabii, yeniden düzenleyelim..." diye yanıt veriyor); sistem istemine eklenip baştan üretilir.
            system = prompts.socratic_system(inp.course_name, inp.policy, intent, state.level,
                                             feedback=prompts.regeneration_feedback(res.reasons()))
            draft = self._generate([{"role": "system", "content": system}, *turn], temperature=0.5, intent=intent,
                                   level=state.level)
