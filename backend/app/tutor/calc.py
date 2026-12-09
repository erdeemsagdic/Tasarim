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
        mark = "DOĞRU" if self.ok else "HATALI"
        return f"{self.expression} = {self.claimed} → hesap {mark} (gerçek değer: {_fmt(self.computed)})"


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
