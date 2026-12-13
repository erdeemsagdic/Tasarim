"""Öğrencinin işlem doğrulayıcısı (dil modelinden bağımsız, dersten bağımsız).

Öğrencinin çözümündeki "ifade = sonuç birim" satırlarını bulur, ifadeyi Python
ile güvenli biçimde hesaplar ve öğrencinin yazdığı sonuçla karşılaştırır.
Küçük dil modelleri aritmetikte güvenilmez olduğundan, çözüm kontrolünde
"işlem doğru mu?" sorusunun cevabı modele bırakılmaz; bu modülün bulguları
modele kesin bilgi olarak verilir.

Not: Yalnızca öğrencinin kendi işlemleri denetlenir; doğru formülün seçilip
seçilmediğine dil modeli kaynaklara dayanarak karar verir.
"""
import ast
import operator
import re
from dataclasses import dataclass

_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_SUP_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+")
_NUM = r"\d+(?:[.,]\d+)?"
_SCI = re.compile(rf"({_NUM})\s*[×x·*]\s*10\s*\^\s*\(?([-+]?\d+)\)?")
_POW10 = re.compile(r"(?<![\d.])10\s*\^\s*\(?([-+]?\d+)\)?")
_EXPR_CHARS = r"[\d\s.,+\-*/×x·÷:()^⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]"
# "<ifade> = <sayı> [birim]"; ifade en az bir işlem içermeli
_EQ = re.compile(
    rf"(?P<expr>\(?\d{_EXPR_CHARS}*?[+\-*/×x·÷^⁰¹²³⁴⁵⁶⁷⁸⁹]{_EXPR_CHARS}*?)\s*=\s*"
    rf"(?P<val>-?{_NUM}(?:\s*[×x·*]\s*10\s*\^?\s*[-+]?[\d⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)?)\s*(?P<unit>[A-Za-zµΩ/²]*)")

_PREFIX = {"p": 1e-12, "n": 1e-9, "µ": 1e-6, "u": 1e-6, "m": 1e-3, "c": 1e-2,
           "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
_BASES = {"s", "sn", "bps", "b/s", "Hz", "m", "B", "bit", "W", "V", "A", "N", "J", "g", "Ω", "byte", "bayt"}

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow}


@dataclass
class CalcCheck:
    expression: str
    claimed: str
    computed: float
    ok: bool

    def describe(self) -> str:
        mark = "doğru" if self.ok else "HATALI"
        return (f"{self.expression} = {self.claimed} → yalnızca aritmetik işlem {mark} "
                f"(ifadenin değeri: {_fmt(self.computed)}); kullanılan değerlerin ve formülün doğruluğu ayrıca "
                f"kontrol edilmeli")


def _fmt(x: float) -> str:
    return f"{x:.6g}"


def _normalize(expr: str) -> str:
    e = _SUP_RUN.sub(lambda m: "^" + m.group(0).translate(_SUP), expr)
    e = _SCI.sub(lambda m: f"({m.group(1).replace(',', '.')}e{m.group(2)})", e)
    e = _POW10.sub(lambda m: f"(1e{m.group(1)})", e)
    e = e.replace(",", ".").replace("×", "*").replace("·", "*").replace("÷", "/").replace(":", "/")
    e = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(])", "*", e)
    return e.replace("^", "**")


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 50:
            raise ValueError("üs çok büyük")
        return _OPS[type(node.op)](left, right)
    raise ValueError("desteklenmeyen ifade")


def safe_eval(expr: str) -> float | None:
    try:
        return _eval(ast.parse(_normalize(expr).strip(), mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None


def _scales(unit: str) -> list[float]:
    """Birim önekine göre olası çarpanlar (15 ms ↔ 0,015)."""
    scales = [1.0]
    if len(unit) > 1 and unit[0] in _PREFIX and unit[1:] in _BASES:
        scales.append(_PREFIX[unit[0]])
    return scales


def check_calculations(text: str) -> list[CalcCheck]:
    out: list[CalcCheck] = []
    for line in text.splitlines():
        for m in _EQ.finditer(line):
            expr = m.group("expr").strip(" (") if m.group("expr").count("(") > m.group("expr").count(")") \
                else m.group("expr").strip()
            computed = safe_eval(expr)
            claimed = safe_eval(m.group("val"))
            if computed is None or claimed is None:
                continue
            unit = m.group("unit")
            ok = any(abs(claimed * f - computed) <= 0.01 * max(abs(computed), 1e-12) for f in _scales(unit))
            out.append(CalcCheck(expr, f"{m.group('val')} {unit}".strip(), computed, ok))
    return out


# --- Birim uyumsuzluğu uyarıları (dersten bağımsız) ---
# Aynı büyüklüğün farklı birimlerde verildiği durumlar öğrencilerin en sık hata yaptığı yerdir.
# Uyarı yalnızca "dikkat et" der; dönüşümün sonucunu vermez.
_UNIT_FAMILIES = [
    ("veri miktarı", {"bayt": r"\b\d[\d.,]*\s*(?:[kKMGT]i?B|bayt|byte)\b",
                      "bit": r"\b\d[\d.,]*\s*(?:[kKMGT]?bps|[kKMGT]?bit|b/s)\b"},
     "Veri boyutu bayt (B), hız ise bit/saniye (bps) cinsinden verilmiş: 1 bayt = 8 bit."),
    ("uzunluk", {"km": r"\b\d[\d.,]*\s*km\b", "m": r"(?:\bm/s\b|\b\d[\d.,]*\s*m\b)"},
     "Mesafe km, hız m/s cinsinden: aynı birime çevirmen gerekir (1 km = 1000 m)."),
    ("kütle", {"g": r"\b\d[\d.,]*\s*g\b", "kg": r"\b\d[\d.,]*\s*kg\b|\bN\b"},
     "Kütle gram ile kilogram birlikte geçiyor: 1 kg = 1000 g."),
    ("zaman", {"dk": r"\b\d[\d.,]*\s*(?:dk|dakika|saat|sa)\b", "s": r"\b\d[\d.,]*\s*(?:s|sn|saniye)\b|/s\b"},
     "Süreler farklı birimlerde: hepsini saniyeye çevirmeyi unutma."),
]


def unit_notes(text: str) -> list[str]:
    notes = []
    for _name, kinds, note in _UNIT_FAMILIES:
        if all(re.search(rx, text) for rx in kinds.values()):
            notes.append(note)
    return notes



# --- Gizli referans çözümle karşılaştırma ---
# Sistem problemi arka planda bir kez çözer (dil modeli SI birimlerinde aritmetik ifade yazar, ifade
# burada hesaplanır). Öğrencinin sonuçları bu değerlerle karşılaştırılır. Referans değerler yanıt
# üreten modele VERİLMEZ; model yalnızca "doğru/yanlış" hükmünü görür -> sızıntı mümkün değildir.

@dataclass
class RefValue:
    name: str
    value: float
    unit: str = ""


_TIME = {"dk": 60.0, "dakika": 60.0, "sa": 3600.0, "saat": 3600.0}
_STUDENT_VAL = re.compile(
    rf"(?P<val>-?{_NUM}(?:\s*[×x·*]\s*10\s*\^?\s*[-+]?[\d⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)?)\s*(?P<unit>[A-Za-zµΩ][A-Za-zµΩ/²]*)?")


def _unit_factor(unit: str) -> float:
    if not unit:
        return 1.0
    if unit in _TIME:
        return _TIME[unit]
    if len(unit) > 1 and unit[0] in _PREFIX and unit[1:] in _BASES:
        return _PREFIX[unit[0]]
    return 1.0


def student_results(text: str, given_text: str = "") -> list[tuple[float, str]]:
    """Öğrencinin bulduğu sonuçlar: '= değer [birim]' kısımları ve problemde geçmeyen birimli sayılar."""
    out: list[tuple[float, str]] = []
    for c in check_calculations(text):
        v = safe_eval(c.claimed.split()[0])
        unit = c.claimed.split()[1] if len(c.claimed.split()) > 1 else ""
        if v is not None:
            out.append((v, unit))
    given = given_text.translate(_SUP)
    for m in _STUDENT_VAL.finditer(text):
        unit = m.group("unit") or ""
        if not unit or unit.lower() in ("x",) or m.group("val") in given:
            continue
        v = safe_eval(m.group("val"))
        if v is not None and (v, unit) not in out:
            out.append((v, unit))
    return out


def compare_to_reference(text: str, refs: list[RefValue], given_text: str = "") -> list[str]:
    vals = student_results(text, given_text)
    lines = []
    for r in refs:
        if r.value == 0:
            continue
        match = [(v, u) for v, u in vals if abs(v * _unit_factor(u) - r.value) <= 0.01 * abs(r.value)]
        if match:
            lines.append(f"{r.name}: öğrencinin sonucu DOĞRU.")
        elif vals:
            lines.append(f"{r.name}: öğrencinin yazdığı sonuçlardan hiçbiri doğru değerle uyuşmuyor "
                         f"(ya yanlış hesaplanmış ya da henüz hesaplanmamış).")
        else:
            lines.append(f"{r.name}: öğrenci henüz bir sonuç yazmamış.")
    unitless = [v for v, u in vals if not u]
    if unitless and refs:
        lines.append("Öğrenci bazı sonuçlarının birimini yazmamış; birim yazmasını hatırlat.")
    return lines


def parse_reference(raw: str) -> list[RefValue]:
    import json
    try:
        d = json.loads(raw)
    except (ValueError, TypeError):
        return []
    refs = []
    for item in (d.get("sonuclar") if isinstance(d, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        v = safe_eval(str(item.get("ifade", "")))
        if v is not None and str(item.get("ad", "")).strip():
            refs.append(RefValue(str(item["ad"]).strip()[:80], v, str(item.get("birim", ""))[:20]))
    return refs[:6]
