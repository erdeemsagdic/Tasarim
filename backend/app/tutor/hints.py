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
        "Problemle ilgili temel kavramı kısaca hatırlat ve öğrenciye problemde neyin verilip neyin istendiğini soran bir soru sor."),
    2: ("Formül ve yönlendirici soru",
        "Kullanılacak formül(ler)in genel hâlini SAYI KOYMADAN yaz ve öğrenciye hangi değerleri yerine koyacağını sor."),
    3: ("Alt adımlara ayırma",
        "Problemi adımlara ayır, her adımda hangi formülü veya dönüşümü kullanacağını söyle (ör. birim dönüşümü); hesapları öğrenciye bırak ve ilk adımın sonucunu sor."),
    4: ("Güçlendirilmiş ipucu",
        "Çözüm yolunun tamamını adım adım tarif et ve her adımda kullanılacak formülü yaz, ama HİÇBİR sayısal sonucu verme; öğrenciden hesaplayıp sonucu yazmasını iste."),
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
