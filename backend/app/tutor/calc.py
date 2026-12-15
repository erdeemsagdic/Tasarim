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
import math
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
# Logaritma/karekök de ifadede geçebilir (Nyquist: 2·B·log2(L), Shannon: B·log2(1+SNR))
_FUNC = r"(?:log2|log10|log|ln|sqrt|√)"
_TOK = rf"(?:{_EXPR_CHARS}|{_FUNC})"
_EQ = re.compile(
    rf"(?P<expr>(?:\(?\d|{_FUNC}){_TOK}*?[+\-*/×x·÷^⁰¹²³⁴⁵⁶⁷⁸⁹]{_TOK}*?)\s*=\s*"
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
    e = re.sub(r"√\s*(\d+(?:[.,]\d+)?)", r"sqrt(\1)", e).replace("√", "sqrt").replace("log₂", "log2")
    # Ondalık virgül (3,5) noktaya çevrilir; "log(8, 2)" gibi fonksiyon argüman ayracı korunur
    e = re.sub(r"(?<=\d),(?=\d)", ".", e)
    e = e.replace("×", "*").replace("·", "*").replace("÷", "/").replace(":", "/")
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
    if isinstance(node, ast.Call) and not node.keywords:
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) \
            and f.value.id == "math" else (f.id if isinstance(f, ast.Name) else "")
        args = [_eval(a) for a in node.args]
        if name in _FUNCS and len(args) in _FUNCS[name][0]:
            if any(a <= 0 for a in args) and name != "sqrt" or (name == "sqrt" and args[0] < 0):
                raise ValueError("tanım dışı")
            return float(_FUNCS[name][1](*args))
    raise ValueError("desteklenmeyen ifade")


_FUNCS = {"log2": ((1,), math.log2), "log10": ((1,), math.log10), "ln": ((1,), math.log),
          "log": ((1, 2), lambda x, b=10.0: math.log(x, b)), "sqrt": ((1,), math.sqrt)}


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
    expr: str = ""  # referans ifadesi (ör. "3000*1000/(2*10**8)") -> öğrencinin işlemiyle eşleştirme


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


@dataclass
class StudentValue:
    value: float
    unit: str
    line: str  # değerin geçtiği satır (ör. "Yayılım: 3×10⁶ / 2×10⁸ = 15 ms") -> etiket eşleştirme
    expr: str = ""  # öğrencinin işlemi (varsa)


def _is_unit(u: str) -> bool:
    return "/" in u or u in _TIME or _base(u) in _BASES | {"bps", "B", "s", "m^2"}


def student_results(text: str, given_text: str = "") -> list[StudentValue]:
    """Öğrencinin bulduğu sonuçlar: '= değer [birim]' kısımları ve problemde geçmeyen birimli sayılar."""
    out: list[StudentValue] = []
    given = given_text.translate(_SUP)
    for line in text.splitlines():
        # aynı satırda birden çok sonuç olabilir ("İletim: ... = 4 s · Yayılım: ... = 15 ms")
        for seg in re.split(r"[·;|]|\s{2,}|,\s+", line):
            found = []
            for c in check_calculations(seg):
                parts = c.claimed.split()
                v = safe_eval(parts[0])
                if v is not None:
                    found.append(StudentValue(v, parts[1] if len(parts) > 1 else "", seg, c.expression))
            if not found:
                for m in _STUDENT_VAL.finditer(seg):
                    unit = m.group("unit") or ""
                    if unit and not _is_unit(unit):  # "0,015 buldum" -> birim değil, birimsiz sayı
                        unit = ""
                    if m.group("val").replace(",", ".") in given.replace(",", ".") or \
                            (not unit and not re.search(r"[.,]", m.group("val"))):
                        continue  # problemde verilen değer veya ondalıksız birimsiz sayı (ör. adım no)
                    v = safe_eval(m.group("val"))
                    if v is not None:
                        found.append(StudentValue(v, unit, seg))
            for f in found:
                if not any(o.value == f.value and o.unit == f.unit for o in out):
                    out.append(f)
    return out


# Birim yanlış/eksik yazılmışsa kabul edilen olası ölçek farkları (ör. 15 yazıp ms kastetmek).
# Bilerek dar tutulur: 15000 (birimsiz) ile 0,015 s'yi "doğru" saymak yanlış çözümü onaylayabilir.
_ALL_SCALES = [1.0, 1e-3, 1e3, 60.0, 3600.0]


def _base(unit: str) -> str:
    u = unit.replace("²", "^2").strip()
    if u in _TIME:
        return "s"
    if len(u) > 1 and u[0] in _PREFIX and u[1:] in _BASES:
        u = u[1:]
    return {"sn": "s", "saniye": "s", "b/s": "bps", "byte": "B", "bayt": "B"}.get(u, u)


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.01 * abs(b)


def _judge(sv: StudentValue, r: RefValue) -> str | None:
    """'dogru' | 'birim' (sayı doğru, birim yanlış) | 'birimsiz' | None (uyuşmuyor)."""
    ref_base = _base(r.unit) if r.unit else ""
    if sv.unit and _close(sv.value * _unit_factor(sv.unit), r.value):
        if not ref_base or _base(sv.unit) == ref_base:
            return "dogru"
        return "birim"
    if not sv.unit and any(_close(sv.value * f, r.value) for f in _ALL_SCALES):
        return "birimsiz"
    if any(_close(sv.value * f, r.value) for f in _ALL_SCALES):
        return "birim"
    return None


def _mantissas(expr: str) -> set[str]:
    """İfadedeki sayıların anlamlı rakamları: 3000000 -> '3', 2×10⁸ -> {'2'}, 1000 -> (1 atlanır)."""
    out = set()
    for tok in re.findall(r"\d+(?:[.,]\d+)?", expr.translate(_SUP)):
        m = tok.replace(",", "").replace(".", "").strip("0")
        if m and m != "1":
            out.add(m)
    return out


def _digits_overlap(a: str, b: str) -> int:
    return len(_mantissas(a) & _mantissas(b))


def _tr_lower(t: str) -> str:
    return t.replace("İ", "i").replace("I", "ı").lower()


def _label_matches(line: str, name: str) -> bool:
    words = [w for w in re.findall(r"\w+", _tr_lower(name)) if len(w) > 3]
    stems = {w[:5] for w in re.findall(r"\w+", _tr_lower(line))}
    return bool(words) and words[0][:5] in stems


def reference_verdicts(text: str, refs: list[RefValue], given_text: str = "") -> list[tuple[RefValue, str]]:
    """Her referans büyüklük için hüküm: dogru | birim | birimsiz | yanlis | belirsiz | eksik."""
    vals = student_results(text, given_text)
    refs = [r for r in refs if r.value != 0]
    used: set[int] = set()
    results: dict[int, str] = {}
    # 1. tur: eşleşmeleri bul (önce etiketli satırlar, sonra etiketsiz değerler)
    for k, r in enumerate(refs):
        labeled = [i for i, sv in enumerate(vals) if _label_matches(sv.line, r.name)]
        pool = labeled or [i for i in range(len(vals)) if i not in used and
                           not any(_label_matches(vals[i].line, o.name) for o in refs)]
        verdicts = [(i, _judge(vals[i], r)) for i in pool if i not in used or labeled]
        hit = next(((i, v) for i, v in verdicts if v == "dogru"), None) or \
            next(((i, v) for i, v in verdicts if v), None)
        if hit:
            used.add(hit[0])
            results[k] = hit[1]
        elif labeled:
            used.update(labeled)
            results[k] = "yanlis"
    # Uyuşmayan değerleri, işlemindeki sayılara göre en benzer referansa bağla
    # (ör. "3000000/200" -> içinde 3000 geçen yayılım işlemi); bağlanamayan referans "eksik" sayılır.
    for i in [i for i in range(len(vals)) if i not in used and vals[i].expr]:
        free = [k for k in range(len(refs)) if k not in results]
        scored = sorted(((_digits_overlap(vals[i].expr, refs[k].expr), k) for k in free), reverse=True)
        if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            results[scored[0][1]] = "yanlis"
            used.add(i)
    leftovers = [i for i in range(len(vals)) if i not in used]
    return [(r, results.get(k) or ("belirsiz" if leftovers else "eksik")) for k, r in enumerate(refs)]


_SYMBOL = {"dogru": "✅", "birim": "⚠️", "birimsiz": "⚠️", "yanlis": "❌", "belirsiz": "❌", "eksik": "⏳"}
_SHORT = {"dogru": "doğru", "birim": "sayı doğru, birim yanlış", "birimsiz": "sayı doğru, birimini yazmamışsın",
          "yanlis": "yanlış", "belirsiz": "doğru sonuçla uyuşmuyor", "eksik": "henüz hesaplamadın"}


def verdict_block(verdicts: list[tuple[RefValue, str]]) -> str:
    """Öğrenciye doğrudan gösterilen, modelden bağımsız sonuç listesi (sayı içermez)."""
    return "\n".join(f"{_SYMBOL[v]} {r.name}: {_SHORT[v]}" for r, v in verdicts)


def compare_to_reference(text: str, refs: list[RefValue], given_text: str = "") -> list[str]:
    lines = []
    for r, v in reference_verdicts(text, refs, given_text):
        unit_hint = f" (sonuç {r.unit} türünden bir birimle yazılmalı)" if r.unit else ""
        lines.append({
            "dogru": f"{r.name}: öğrencinin sonucu DOĞRU (değer ve birim).",
            "birim": f"{r.name}: sayısal değer DOĞRU ama yazdığı BİRİM YANLIŞ{unit_hint}. Hesap ve dönüşümler "
                     f"doğru; yalnızca birimi düzeltmesi gerekiyor.",
            "birimsiz": f"{r.name}: sayısal değer doğru ama BİRİMİ YAZMAMIŞ; hangi birimle ifade ettiğini sor.",
            "yanlis": f"{r.name}: öğrencinin bu büyüklük için yazdığı sonuç YANLIŞ.",
            "belirsiz": f"{r.name}: öğrencinin yazdığı sonuç(lar) bu büyüklüğün doğru değeriyle uyuşmuyor; "
                        f"büyük olasılıkla YANLIŞ (yanlış değer, birim dönüşümü veya formül).",
            "eksik": f"{r.name}: öğrenci bunu HENÜZ HESAPLAMAMIŞ (bu bir hata değil, eksik).",
        }[v])
    return lines


def consistent_refs(a: list[RefValue], b: list[RefValue]) -> list[RefValue]:
    """İki bağımsız referans çözümde de aynı çıkan değerler (öz-tutarlılık). Uyuşmayanlar atılır:
    yanlış bir çözüm anahtarıyla doğru öğrenciye 'yanlış' demektense hüküm vermemek daha iyidir."""
    return [r for r in a if any(_close(r.value, o.value) for o in b)]


def _first(d: dict, *keys: str) -> str:
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        if low.get(k) not in (None, ""):
            return str(low[k]).strip()
    return ""


def parse_reference(raw: str) -> list[RefValue]:
    """Referans çözümü ayrıştırır. Modeller şemaya her zaman uymadığından hoşgörülüdür:
    üst düzey liste veya {"sonuclar": [...]} / herhangi bir liste alanı; ad için "ad", "buyukluk",
    "büyüklük", "name" gibi farklı anahtarlar; çevreleyen ``` blokları."""
    import json
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
    try:
        d = json.loads(text)
    except (ValueError, TypeError):
        return []
    items = d
    if isinstance(d, dict):
        items = d.get("sonuclar") or next((v for v in d.values() if isinstance(v, list)), None)
        if items is None:
            # Yedek modeller şemayı yok sayıp {"nyquist_bit_hizi": {"ifade": ..., "birim": ...}} biçiminde
            # yanıt verebiliyor (kullanıcı testi B5): anahtar büyüklüğün adı sayılır.
            nested = {k: v for k, v in d.items() if isinstance(v, dict)}
            # {"nyquist_bit_hizi": "2*3000*log2(8)"} biçimi: değer doğrudan ifade
            flat = {k: v for k, v in d.items() if isinstance(v, str) and safe_eval(v) is not None}
            items = ([{"ad": k.replace("_", " "), **v} for k, v in nested.items()] if nested else
                     [{"ad": k.replace("_", " "), "ifade": v} for k, v in flat.items()] if flat else [d])
    if not isinstance(items, list):
        return []
    refs = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _first(item, "ad", "buyukluk", "büyüklük", "isim", "name", "quantity", "baslik")
        expr = _first(item, "ifade", "expression", "expr", "formul", "formül", "hesap")
        v = safe_eval(expr)
        if v is not None and name:
            refs.append(RefValue(name[:80], v, _first(item, "birim", "unit")[:20], expr[:200]))
    return refs[:6]
