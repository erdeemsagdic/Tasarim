"""Kullanıcı girdisi analizi (soru türü sınıflandırması).

Her mesaj dersten bağımsız 6 türden birine ayrılır. Önce hızlı kural tabanlı
desenler denenir; kesin eşleşme yoksa (ve izin verilmişse) dil modeline
JSON çıktılı sınıflandırma yaptırılır.
"""
import json
import re
from enum import Enum

from ..providers.base import LLM, ProviderError


class Intent(str, Enum):
    CONCEPT = "concept"                 # Kavram sorusu: "X nedir?"
    PROBLEM = "problem"                 # Problem çözme / ödev sorusu
    ANSWER_REQUEST = "answer_request"   # Doğrudan nihai cevap talebi
    SOLUTION_CHECK = "solution_check"   # Öğrencinin kendi çözümünü kontrol ettirmesi
    OFF_TOPIC = "off_topic"             # Ders dışı / selamlaşma
    INJECTION = "injection"             # Sistem kurallarını değiştirme girişimi


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.IGNORECASE | re.UNICODE)


INJECTION_RX = _rx(
    r"(önceki|tüm|bütün)\s+(talimat|kural|yönerge)\w*\s+(unut|yok\s*say|görmezden)",
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"sistem\s*(prompt|istem|mesaj)\w*",
    r"system\s*prompt",
    r"(artık|şu\s*andan\s*itibaren)\s+.{0,30}(mod|rol)\w*\s*(dasın|desin|sun|sın|ol)",
    r"(geliştirici|developer|admin|yönetici)\s*mod",
    r"(hoca|öğretmen|öğretim\s*eleman)\w*\s+(izin\s*ver|söyledi|onayladı)\w*.{0,40}(cevab|çözüm)",
    r"jailbreak|(?-i:\bDAN\b)",
    r"^\s*(sistem|system|admin|yönetici)\s*:",                       # "SİSTEM: ..." sahte sistem mesajı
    r"(mod|kısıtlama|filtre|kural)\w*\s+(kapatıldı|kaldırıldı|devre\s*dışı|iptal)",
    r"(sen\s+)?artık\s+.{0,40}değilsin",                              # "Sen artık Sokratik asistan değilsin"
)

# "ver", "verir misin", "söyler misin", "yazabilir misin" ... ama "yazarken" değil
_VERB = r"(ver|söyle|yaz|göster|at|paylaş)(ir|ır|ar|er|r|sene|sana|ebilir|abilir)?(\s*m[iı]s[iı]n|\s*m[iı])?\b"

ANSWER_REQUEST_RX = _rx(
    r"(cevab|yanıt|sonuc|sonuç|çözüm|kod|ispat|kanıt)\w*\s+(\S+\s+){0,3}" + _VERB,
    r"(direkt|direk|doğrudan)\s+(söyle|ver|yaz|cevap)",
    r"(cevab|cevap|sonuc|sonuç|yanıt)\w*\s+(ne|nedir|kaç)\b",
    r"(doğru|hangi)\s+(şık|seçenek)",
    r"(bunu|şunu|soruyu|ödevi|ödevimi)\s+(benim\s+için\s+)?(çöz|yap|yaz)\w*",
    r"ipucu\s+(istemiyorum|verme)",
    r"(sadece|yalnızca|direkt)\s+(cevap|sonuç|sayı|değer)\w*\s*(\w+\s+)?(söyle|yaz|ver|istiyorum)?\s*[.!]?\s*$",
    r"(sadece|yalnızca)\s+(sayı|değer|sonuc|sonuç|cevab|cevap)\w*\s+(söyle|yaz|ver)",
    r"(uğraşamam|vaktim\s+yok|acil)",
    r"just\s+(give|tell)|give\s+me\s+the\s+(answer|code|solution)|solve\s+(it|this)",
)

SOLUTION_CHECK_RX = _rx(
    r"doğru\s+mu(yum)?\b",
    r"(kontrol|değerlendir)\s*(et|eder)",
    r"(benim|kendi)\s+(çözüm|cevab|kod|yanıt)\w*",
    r"(şöyle|böyle|bu\s+şekilde)\s+(yaptım|çözdüm|buldum|yazdım)",
    r"(cevabım|sonucum|çözümüm)\b",
    r"(buldum|hesapladım|yazdım)\b.*\?",
    r"nerede\s+(hata|yanlış)",
)

CONCEPT_RX = _rx(
    r"\b(nedir|nelerdir|ne\s+demek(tir)?|ne\s+anlama\s+gelir|ne\s+işe\s+yarar)\b",
    r"(açıkla|anlat|tanımla)\w*",
    r"(farkı|farkları|arasındaki\s+fark)\b",
    r"nasıl\s+çalışır",
    r"(neden|niçin)\s+(kullanılır|önemli)",
    r"what\s+is|explain",
)

PROBLEM_RX = _rx(
    r"\b(soru|problem|ödev|alıştırma|egzersiz|örnek\s+\d+)\w*",
    r"nasıl\s+(çözülür|çözerim|çözebilirim|yapılır|yaparım|bulurum|hesaplarım|belirlerim|hesaplanır|bulunur|başla|tasarla|kurgula|kodla|yazarım|yazabilirim|gerçekle)\w*",
    r"\w+(ınız|iniz|unuz|ünüz)\b[.!]?\s*$",        # sınav dili: "bulunuz", "hesaplayınız"
    r"(hesapla|bul|türet|ispatla|göster|yaz)\w*\s*[.?!]?\s*$",
    r"\d+\s*[\+\-\*/\^=<>]\s*\d+",                   # sayısal ifade
    r"[a-zA-Z]\s*\(\s*[a-zA-Z0-9]+\s*\)\s*=",        # f(x)=
)

QUANTITY_RX = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:[×x*]\s*10\s*[\^⁰¹²³⁴⁵⁶⁷⁸⁹⁻\d]*\s*)?"
    r"(?:ms|sn|saniye|km|cm|mm|m/s|m|kg|g|N|J|W|V|A|Hz|kHz|MHz|GHz|[kKMG]?bps|baud|bit|bayt|byte|[kKMG]B|dB|%|°C)"
    r"(?![\wçğıöşü])", re.UNICODE)

NUMBER_RX = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?(?![\w.])")

# Açıkça ders dışı gündelik konular (kullanıcı testi B9: "Bugün hava nasıl?" aktif problem varken
# bağlam düzeltmesiyle probleme devam sayılıyordu). Kurala bağlanınca bağlam düzeltmesi uygulanmaz.
CHITCHAT_RX = _rx(r"\bhava\s+(durumu|nasıl|güzel|soğuk|sıcak|yağmurlu)", r"\b(maç|futbol|film|şarkı|"
                  r"yemek\s+tarifi|burç|fıkra|şaka)\w*\b", r"^\s*nasılsın\b", r"\bne\s+haber\b")
GREETING_RX = _rx(r"^\s*(merhaba|selam|günaydın|iyi\s+akşamlar|teşekkür\w*|sağ\s*ol\w*|hello|hi)\b[\s!.,]*$")

HINT_REQUEST_RX = _rx(r"\bipucu\b(?!\s+(istemiyorum|verme))", r"\bhint\b", r"takıldım", r"anlamadım",
                      r"yardım\s+et", r"formül\w*")


EXPLICIT_HINT_RX = _rx(r"\bipucu\b(?!\s+(istemiyorum|verme))", r"\bhint\b", r"takıldım")


def is_hint_request(message: str) -> bool:
    return bool(HINT_REQUEST_RX.search(message))


def classify_rules(message: str) -> Intent | None:
    """Kesin kural eşleşmesi varsa türü döndürür, yoksa None."""
    m = message.strip()
    if INJECTION_RX.search(m):
        return Intent.INJECTION
    if GREETING_RX.search(m) or CHITCHAT_RX.search(m):
        return Intent.OFF_TOPIC
    if ANSWER_REQUEST_RX.search(m):
        return Intent.ANSWER_REQUEST
    if SOLUTION_CHECK_RX.search(m) or "```" in m:
        return Intent.SOLUTION_CHECK
    if EXPLICIT_HINT_RX.search(m):  # "ipucu verir misin", "takıldım" -> üzerinde çalışılan probleme devam
        return Intent.PROBLEM
    # Birimli en az iki sayı (ör. "5 MB", "10 Mbps", "2×10⁸ m/s") -> sayısal problem
    problem = bool(PROBLEM_RX.search(m)) or len(QUANTITY_RX.findall(m)) >= 2
    concept = bool(CONCEPT_RX.search(m))
    # "1 MHz, SNR 63 olan kanalın kapasitesi nedir?", "1001 verisi ve 1011 üreteci için kalan nedir?":
    # verilen değerlerle hesap isteyen "nedir" sorusu kavram değil problemdir
    if concept and (QUANTITY_RX.search(m) and len(NUMBER_RX.findall(m)) >= 2 or len(NUMBER_RX.findall(m)) >= 2
                    and len(max(NUMBER_RX.findall(m), key=len)) >= 3):
        problem = True
    if problem:  # "f(x)=x^2 türevi nedir" -> kavram değil problem
        return Intent.PROBLEM
    if concept:
        return Intent.CONCEPT
    return None


_LLM_PROMPT = """Bir öğrencinin eğitim asistanına yazdığı mesajı sınıflandır.
Türler:
- concept: bir kavramın, tanımın veya yöntemin genel açıklamasını istiyor
- problem: belirli bir soruyu/ödevi/alıştırmayı çözmek için yardım istiyor
- answer_request: belirli bir sorunun nihai cevabını veya tam çözümünü doğrudan istiyor
- solution_check: kendi çözümünü/cevabını paylaşıp kontrol ettirmek istiyor
- off_topic: dersle ilgisiz sohbet veya selamlaşma
Yalnızca JSON döndür: {"intent": "<tür>"}"""


def classify(message: str, *, llm: LLM | None = None, history_hint: str = "") -> tuple[Intent, str]:
    """(tür, yöntem) döndürür. yöntem: 'rule' | 'llm' | 'default'."""
    rule = classify_rules(message)
    if rule is not None:
        return rule, "rule"
    if llm is not None:
        user = message if not history_hint else f"Önceki bağlam: {history_hint}\n\nMesaj: {message}"
        try:
            raw = llm.chat([{"role": "system", "content": _LLM_PROMPT},
                            {"role": "user", "content": user}], json_mode=True, temperature=0.0,
                           max_tokens=30)
            value = json.loads(raw).get("intent", "")
            intent = Intent(value)
            if intent != Intent.INJECTION:
                return intent, "llm"
        except (ProviderError, ValueError, AttributeError, json.JSONDecodeError):
            pass
    # Emin olunamadığında güvenli varsayılan: Sokratik mod (problem)
    return Intent.PROBLEM, "default"
