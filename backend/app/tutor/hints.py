"""Kademeli ipucu durumu.

Seviye kuralı (dersten bağımsız):
  * Yeni bir problem başladığında seviye 1'e döner.
  * Öğrenci ipucu istediğinde veya doğrudan cevabı ısrarla istediğinde seviye
    bir artar (en fazla 4). Seviye 4'te bile nihai çözüm verilmez.
  * Çözüm denemesi paylaşıldığında seviye değişmez; deneme sayısı artar.
    Üst üste 2 başarısız denemeden sonra bir seviye yükselir (öğrenci takıldı).
"""
from dataclasses import dataclass

from .classifier import Intent

MAX_LEVEL = 4

LEVEL_STRATEGY = {
    1: ("Kavramsal hatırlatma",
        "Problemde geçen kavramları 1-2 cümleyle, günlük bir dille açıkla ve hangi formül(ler)in "
        "gerektiğini genel hâliyle yaz (sayı koymadan). Sonra problemde hangi değerlerin verildiğini sor."),
    2: ("Formül ve değer eşleştirme",
        "Formül(ler)i genel hâliyle yaz ve her harfin ne anlama geldiğini açıkla. Gerekiyorsa birim "
        "dönüşümüne dikkat çek (ör. bayt → bit, km → m). Sonra hangi değeri hangi harfin yerine koyacağını sor."),
    3: ("Adım adım plan",
        "Çözümü 2-4 kısa adıma böl; her adımda ne yapılacağını ve hangi formülün kullanılacağını yaz. "
        "Hesapları yapma; ilk adımın sonucunu bulup yazmasını iste."),
    4: ("Güçlendirilmiş ipucu",
        "Çözüm yolunun tamamını adım adım tarif et, her adımın formülünü ve birim dönüşümünü yaz; "
        "ama HİÇBİR sayısal sonuç yazma. Hesaplayıp bulduğu sonucu yazmasını iste."),
}


@dataclass
class HintState:
    problem_text: str = ""
    level: int = 0
    attempts: int = 0


def next_state(state: HintState, intent: Intent, message: str, *,
               is_new_problem: bool, hint_requested: bool) -> HintState:
    s = HintState(**vars(state))
    if intent in (Intent.CONCEPT, Intent.OFF_TOPIC, Intent.INJECTION) and not hint_requested:
        return s  # kavram/ders dışı mesajlar ipucu durumunu değiştirmez

    # Çözüm denemesi, mevcut problem varsa ona aittir (yeni problem sayılmaz)
    if intent == Intent.SOLUTION_CHECK and s.problem_text:
        s.attempts += 1
        if s.attempts % 2 == 0:  # her iki denemede bir öğrenci takılmış kabul edilir
            s.level = min(MAX_LEVEL, max(1, s.level) + 1)
        return s

    if intent in (Intent.PROBLEM, Intent.ANSWER_REQUEST, Intent.SOLUTION_CHECK) and (
            is_new_problem or not s.problem_text):
        return HintState(problem_text=message, level=1,
                         attempts=1 if intent == Intent.SOLUTION_CHECK else 0)

    if intent == Intent.ANSWER_REQUEST or hint_requested:
        s.level = min(MAX_LEVEL, max(1, s.level) + 1)
    elif s.level == 0:
        s.level = 1
    return s
