"""Academic-Home 11: a person's own data file, read as they meant it.

The owner, 22 Dec 2026 07:46: "Improve and upgrade the research features very thoroughly to increase it validity and
reliability to the app's users." and 07:25: "Make sure that absolutely no [one] would be left behind".

Until 10.0 a file from a computer set to Spanish, French, Portuguese or German (61,5) had its commas dropped (61,5 became
615), "22 years" made a whole column of ages "free answers", and 999 typed for "no answer" was averaged in as an age.

    tidy(headers, rows, as_is)    -> (rows, notes): the same rows with numbers written one way (1234.5) and codes for "no
                                  answer" left blank. What was changed is always told (check11.look), and a person can say
                                  "leave it as it is" for a column (as_is: its ids, "v3").
    norm(s)                       an answer as it is compared: capitals, spaces, Arabic vowel marks and letter forms
    SCALE_WORDS, YESNO_WORDS      the usual rating scales and yes / no in the app's own languages
    personal(name)                is this column someone's name, phone or address, in any of these languages?

Nothing here is written to a log, and no row leaves the module.
"""
import re
import unicodedata

# ---------------------------------------------------------------- answers as they are compared
_AR_MARKS = re.compile("[\u064b-\u0652\u0670\u0640]")                         # vowel marks, tanwin, the stretching line
_AR_FORMS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ک": "ك", "ی": "ي"})
_ZERO = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")          # marks that can't be seen


def norm(s):
    t = str(s or "")
    if not t.isascii():
        t = unicodedata.normalize("NFKC", t)
        t = _ZERO.sub("", t)
        t = _AR_MARKS.sub("", t).translate(_AR_FORMS)
        t = t.replace("’", "'").replace("‘", "'").replace("´", "'")
    return re.sub(r"\s+", " ", t.strip()).lower()


def plain(s):
    """without accents, as people often type ("Si", "Nao", "Tres")"""
    t = unicodedata.normalize("NFD", s)
    return "".join(c for c in t if not ("\u0300" <= c <= "\u036f"))


# ---------------------------------------------------------------- the usual scales, in Spanish, French, Portuguese, Arabic, Chinese, Hindi
SCALE_WORDS = {
    "agreement": [
        ["totalmente en desacuerdo", "muy en desacuerdo", "completamente en desacuerdo", "fuertemente en desacuerdo",
         "pas du tout d'accord", "tout à fait en désaccord", "fortement en désaccord", "totalement en désaccord",
         "discordo totalmente", "discordo fortemente", "discordo completamente", "discordo plenamente",
         "لا أوافق بشدة", "أعارض بشدة", "غير موافق بشدة", "لا أوافق تماما", "非常不同意", "完全不同意", "强烈不同意", "很不同意",
         "पूरी तरह असहमत", "पूर्णतः असहमत", "दृढ़ता से असहमत", "बिल्कुल असहमत", "पूरी तरह से असहमत"],
        ["en desacuerdo", "no estoy de acuerdo", "desacuerdo", "pas d'accord", "en désaccord", "plutôt pas d'accord", "discordo", "não concordo",
         "لا أوافق", "أعارض", "غير موافق", "不同意", "比较不同意", "असहमत"],
        ["ni de acuerdo ni en desacuerdo", "indeciso", "no estoy seguro", "neutro", "neutre", "ni d'accord ni pas d'accord", "ni en accord ni en désaccord",
         "indécis", "sans opinion", "nem concordo nem discordo", "não concordo nem discordo", "indiferente", "não tenho certeza",
         "محايد", "غير متأكد", "لا أدري", "中立", "一般", "不确定", "既不同意也不反对", "说不清", "तटस्थ", "निश्चित नहीं", "अनिश्चित", "न सहमत न असहमत"],
        ["de acuerdo", "estoy de acuerdo", "acuerdo", "d'accord", "plutôt d'accord", "en accord", "concordo", "أوافق", "موافق", "同意", "比较同意", "सहमत"],
        ["totalmente de acuerdo", "muy de acuerdo", "completamente de acuerdo", "fuertemente de acuerdo", "tout à fait d'accord", "entièrement d'accord",
         "fortement d'accord", "totalement d'accord", "concordo totalmente", "concordo fortemente", "concordo completamente", "concordo plenamente",
         "أوافق بشدة", "موافق بشدة", "أوافق تماما", "非常同意", "完全同意", "强烈同意", "很同意", "पूरी तरह सहमत", "पूर्णतः सहमत", "दृढ़ता से सहमत",
         "बिल्कुल सहमत", "पूरी तरह से सहमत"]],
    "frequency": [
        ["nunca", "jamais", "أبدا", "مطلقا", "从不", "从来不", "从未", "कभी नहीं"],
        ["rara vez", "raramente", "casi nunca", "pocas veces", "rarement", "presque jamais", "quase nunca", "poucas vezes", "نادرا", "很少", "偶尔",
         "शायद ही कभी", "कभी कभार", "बहुत कम"],
        ["a veces", "algunas veces", "en ocasiones", "parfois", "quelquefois", "de temps en temps", "às vezes", "algumas vezes", "por vezes",
         "أحيانا", "في بعض الأحيان", "有时", "有时候", "कभी-कभी", "कभी कभी"],
        ["a menudo", "con frecuencia", "frecuentemente", "casi siempre", "muchas veces", "souvent", "fréquemment", "frequentemente", "muitas vezes",
         "com frequência", "quase sempre", "غالبا", "كثيرا", "经常", "常常", "अक्सर", "प्रायः", "बार-बार"],
        ["siempre", "toujours", "sempre", "دائما", "总是", "一直", "हमेशा", "सदैव"]],
    "quality": [
        ["muy malo", "muy mala", "pésimo", "très mauvais", "très mauvaise", "muito ruim", "muito mau", "péssimo", "سيئ جدا", "ضعيف جدا", "很差", "非常差", "बहुत खराब", "बहुत ख़राब"],
        ["malo", "mala", "mauvais", "mauvaise", "ruim", "mau", "سيئ", "ضعيف", "差", "खराब", "ख़राब"],
        ["regular", "aceptable", "moyen", "moyenne", "passable", "razoável", "médio", "متوسط", "مقبول", "一般", "ठीक-ठाक", "औसत", "सामान्य"],
        ["bueno", "buena", "bon", "bonne", "bom", "boa", "جيد", "好", "अच्छा", "अच्छी"],
        ["muy bueno", "muy buena", "excelente", "très bon", "très bonne", "excellent", "excellente", "muito bom", "muito boa", "ótimo", "جيد جدا", "ممتاز",
         "很好", "非常好", "优秀", "बहुत अच्छा", "बहुत अच्छी", "उत्कृष्ट"]],
    "satisfaction": [
        ["muy insatisfecho", "muy insatisfecha", "très insatisfait", "très insatisfaite", "muito insatisfeito", "muito insatisfeita", "غير راض جدا", "غير راض تماما",
         "非常不满意", "很不满意", "बहुत असंतुष्ट"],
        ["insatisfecho", "insatisfecha", "insatisfait", "insatisfaite", "insatisfeito", "insatisfeita", "غير راض", "不满意", "असंतुष्ट"],
        ["ni satisfecho ni insatisfecho", "neutro", "neutre", "ni satisfait ni insatisfait", "nem satisfeito nem insatisfeito", "محايد", "中立", "一般", "तटस्थ"],
        ["satisfecho", "satisfecha", "satisfait", "satisfaite", "satisfeito", "satisfeita", "راض", "满意", "संतुष्ट"],
        ["muy satisfecho", "muy satisfecha", "très satisfait", "très satisfaite", "muito satisfeito", "muito satisfeita", "راض جدا", "راض تماما",
         "非常满意", "很满意", "बहुत संतुष्ट"]],
    "level": [
        ["muy bajo", "muy baja", "très faible", "très bas", "muito baixo", "muito baixa", "منخفض جدا", "很低", "非常低", "बहुत कम", "बहुत निम्न"],
        ["bajo", "baja", "faible", "bas", "baixo", "baixa", "منخفض", "低", "कम", "निम्न"],
        ["medio", "media", "moderado", "moyen", "moyenne", "modéré", "médio", "média", "متوسط", "معتدل", "中等", "中", "मध्यम"],
        ["alto", "alta", "élevé", "élevée", "haut", "مرتفع", "عالي", "عال", "高", "उच्च", "ज़्यादा", "अधिक"],
        ["muy alto", "muy alta", "très élevé", "très élevée", "très haut", "muito alto", "muito alta", "مرتفع جدا", "عالي جدا", "很高", "非常高", "बहुत अधिक", "बहुत उच्च"]],
    "likelihood": [
        ["muy improbable", "très improbable", "très peu probable", "muito improvável", "غير محتمل جدا", "非常不可能", "बहुत असंभावित"],
        ["improbable", "poco probable", "peu probable", "improvável", "غير محتمل", "不可能", "असंभावित"],
        ["neutro", "neutre", "محايد", "不确定", "तटस्थ"],
        ["probable", "provável", "محتمل", "可能", "संभावित"],
        ["muy probable", "très probable", "muito provável", "محتمل جدا", "非常可能", "很可能", "बहुत संभावित"]],
    "importance": [
        ["nada importante", "sin importancia", "pas important", "pas du tout important", "sem importância", "غير مهم", "不重要", "महत्वपूर्ण नहीं"],
        ["poco importante", "peu important", "pouco importante", "قليل الأهمية", "有点重要", "थोड़ा महत्वपूर्ण"],
        ["moderadamente importante", "moyennement important", "medianamente importante", "متوسط الأهمية", "一般重要", "मध्यम महत्वपूर्ण"],
        ["importante", "important", "مهم", "重要", "महत्वपूर्ण"],
        ["muy importante", "très important", "muito importante", "مهم جدا", "非常重要", "很重要", "बहुत महत्वपूर्ण"]],
}
YESNO_WORDS = {0: ["sí", "oui", "sim", "نعم", "أجل", "是", "是的", "有", "हाँ", "हां", "जी हाँ"],
               1: ["no", "non", "não", "لا", "كلا", "否", "不是", "没有", "नहीं", "जी नहीं"],
               2: ["no sé", "no lo sé", "no sabe", "no estoy seguro", "no estoy segura", "tal vez", "quizás", "je ne sais pas", "ne sait pas", "pas sûr", "pas sûre", "peut-être",
                   "não sei", "não tenho certeza", "talvez", "لا أعرف", "لا أدري", "غير متأكد", "ربما", "不知道", "不确定", "不清楚", "也许", "पता नहीं", "मालूम नहीं", "शायद"]}
MISSING_WORDS = ["blank", "no reply", "not answered", "unanswered", "no data", "not stated", "not available", "?", "??", "???", "—", "–", "…", "...", "#value!", "#ref!", "#div/0!", "#name?",
                 "sin respuesta", "no responde", "no respondió", "no contesta", "no contestó", "ns/nc", "sin dato", "sin datos", "s/d",
                 "sans réponse", "pas de réponse", "non répondu", "non renseigné", "nsp", "sem resposta", "não respondeu", "não informado", "ns/nr",
                 "لا إجابة", "بدون إجابة", "لم يجب", "لا يوجد رد", "无回答", "未回答", "未作答", "没有回答", "缺失", "无数据",
                 "कोई उत्तर नहीं", "कोई जवाब नहीं", "उत्तर नहीं दिया", "जवाब नहीं दिया"]


def with_plain(words):
    """each word as it is compared, and as it is typed with no accents (Latin letters only)"""
    out = []
    for w in words:
        for x in (norm(w), norm(plain(w)) if re.search("[a-z]", w) else None):
            if x and x not in out:
                out.append(x)
    return out


# ---------------------------------------------------------------- columns that name a person
_PERSON_LATIN = re.compile(r"\b(nombres?|apellidos?|nombre\s+completo|correo(\s+electr[oó]nico)?|tel[eé]fono|celular|m[oó]vil|direcci[oó]n|firma|c[eé]dula|dni|"
                           r"fecha\s+de\s+nacimiento|noms?|pr[eé]noms?|nom\s+complet|courriel|t[eé]l[eé]phone|portable|adresse|signature|date\s+de\s+naissance|matricule|"
                           r"nomes?|sobrenomes?|nome\s+completo|telefone|telem[oó]vel|endere[cç]o|assinatura|cpf|data\s+de\s+nascimento|matr[ií]cula)\b", re.I)
_PERSON_OTHER = re.compile("الاسم|اسمك|اسم الطالب|اسم المشارك|اللقب|البريد|الهاتف|هاتف|الجوال|رقم الموبايل|العنوان|التوقيع|تاريخ الميلاد|رقم الهوية|"
                           "姓名|名字|电话|手机|邮箱|电子邮件|地址|签名|出生日期|身份证|学号|"
                           "नाम|फ़ोन|फोन|मोबाइल|ईमेल|ई-मेल|पता$|हस्ताक्षर|जन्म तिथि|जन्मतिथि")
_PERSON_NOT = re.compile(r"\b(hospital|escuela|école|ecole|escola|curso|cours|carrera|medicamento|médicament|producto|produit|produto|marca|marque)\b|المدرسة|المستشفى|学校|医院|विद्यालय|अस्पताल", re.I)


def personal(name):
    n = str(name or "")
    return bool((_PERSON_LATIN.search(n) or _PERSON_OTHER.search(n)) and not _PERSON_NOT.search(n))


# ---------------------------------------------------------------- numbers
_MONEY = re.compile(r"^(?:gh₵|ghs|gh¢|ngn|kes|ksh|ugx|tzs|zar|usd|eur|gbp|inr|rs\.?|r\$|mx\$|us\$|cfa|fcfa|xof|xaf|[$€£¥₵₦₹₽₩₫₱₺₴₪₡₲])\s*|"
                    r"\s*(?:gh₵|ghs|gh¢|ngn|kes|ksh|ugx|tzs|zar|usd|eur|gbp|inr|cfa|fcfa|xof|xaf|元|[$€£¥₵₦₹₽₩₫₱₺₴₪₡₲])$", re.I)
_UNITS = {
    "years": "years old|year old|years|year|yrs|yr|yo|y/o|años de edad|años|año|anos de idade|anos|ano|ans|an|سنوات|سنة|عاما|عام|岁|年|वर्ष|साल",
    "months": "months|month|mths|mth|meses|mes|mês|mois|أشهر|شهر|个月|月|महीने|माह", "weeks": "weeks|week|wks|wk|semanas|semana|semaines|semaine|أسابيع|أسبوع|周|星期|सप्ताह|हफ्ते",
    "days": "days|day|días|dias|día|dia|jours|jour|أيام|يوم|天|दिन", "hours": "hours|hour|hrs|hr|h|horas|hora|heures|heure|ساعات|ساعة|小时|घंटे|घंटा",
    "minutes": "minutes|minute|mins|min|minutos|minuto|دقائق|دقيقة|分钟|मिनट", "kg": "kilograms|kilogram|kilos|kilo|kgs|kg|كجم|كغ|公斤|千克|किलोग्राम|किलो", "g": "grams|gram|gm|g",
    "mg": "mg", "cm": "centimetres|centimeters|cms|cm|سم|厘米|सेमी", "mm": "mm", "m": "metres|meters|metros|mètres|m|متر|米|मीटर", "km": "kilometres|kilometers|kms|km|كم|公里|किमी",
    "lb": "pounds|pound|lbs|lb", "%": "%|％|percent|per cent|٪", "points": "points|point|pts|marks|mark|puntos|pontos|نقطة|分|अंक",
    "people": "people|persons|person|personas|personnes|pessoas|أشخاص|人|लोग", "times": "times|time|veces|vez|fois|vezes|مرات|مرة|次|बार",
}
_UNIT_RX = re.compile(r"^(?P<n>[-+−]?\s?[\d.,' ٫٬]*\d)\s*(?P<u>" + "|".join(sorted((w for v in _UNITS.values() for w in v.split("|")), key=len, reverse=True)) + r")\.?$", re.I)
_UNIT_OF = {norm(w): k for k, v in _UNITS.items() for w in v.split("|")}
_BARE = re.compile(r"^[-+−]?\s?(?:\d[\d.,' ٫٬]*|[.,]\d+)$")
_DIGITS = {ord(ch): str(unicodedata.digit(ch)) for rng in ((0x660, 0x66A), (0x6F0, 0x6FA), (0x966, 0x970), (0xFF10, 0xFF1A)) for ch in map(chr, range(*rng))}
CODES_POS = (99, 999, 9999, 99999, 88, 888, 8888, 77, 777, 7777)
CODES_NEG = (-9, -99, -999, -9999, -8, -88, -888, -7, -77)


def _split(cell):
    """a cell -> (its number as written, its unit or None) or None when it is not a number"""
    t = str(cell).strip().translate(_DIGITS).replace("٫", ",").replace("٬", "'").replace("−", "-")
    if _BARE.match(t):
        return t.replace(" ", "") if not re.search(r"\d \d", t) else t, None
    t2 = _MONEY.sub("", t).strip()
    if t2 != t and _BARE.match(t2):
        return t2, "money"
    m = _UNIT_RX.match(t)
    if m:
        return m.group("n").strip(), _UNIT_OF.get(norm(m.group("u")))
    return None


def _style(texts):
    """how a column's numbers are written: "comma" (61,5 · 1.200,50), "dot" (61.5 · 1,200.50) or None (nothing tells)"""
    comma = dot = 0
    for t in texts:
        if re.search(r"\.\d{3}(?:\.\d{3})*,\d", t) or re.fullmatch(r"[-+]?\d*,(?:\d{1,2}|\d{4,})", t) or re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3}){2,}", t) or re.fullmatch(r"[-+]?0,\d+", t):
            comma += 1
        elif re.search(r",\d{3}(?:,\d{3})*\.\d", t) or re.fullmatch(r"[-+]?\d*\.(?:\d{1,2}|\d{4,})", t) or re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3}){2,}", t) or re.fullmatch(r"[-+]?0\.\d+", t):
            dot += 1
    return "comma" if comma and not dot else "dot" if dot and not comma else "both" if comma and dot else None


def _value(t, style):
    t = t.replace("'", "")
    t = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", t).replace(" ", "")
    if style == "comma":
        t = t.replace(".", "").replace(",", ".") if "," in t or re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3})+", t) else t
    else:
        t = t.replace(",", "")
    try:
        x = float(t)
    except ValueError:
        return None
    return x if abs(x) < 1e12 else None


def _text(x):
    return ("%d" % x) if x == int(x) and abs(x) < 1e15 else repr(x) if len(repr(x)) <= 14 else "%.10g" % x


def _codes(xs):
    """the codes for "no answer" among a column's numbers: {code: how many}, only where they can't be real answers"""
    out = {}
    count = {}
    for x in xs:
        count[x] = count.get(x, 0) + 1
    cand = [c for c in count if c in CODES_POS or c in CODES_NEG]
    real = [x for x in xs if x not in cand]
    if not cand or len(real) < 5:
        return out
    lo, hi = min(real), max(real)
    for c in cand:
        if c < 0:
            if lo >= 0:
                out[c] = count[c]
        elif lo <= c <= hi or hi <= 0:
            continue
        elif (count[c] >= 2 and c >= 1.3 * hi) or (c >= 3 * hi and (c >= 999 or hi <= 11)):
            out[c] = count[c]
    return out


def tidy(headers, rows, as_is=None, missing=None):
    """-> (rows, notes). notes: [{"kind", "col": "v3", "name", …}] for check11 to put in words."""
    keep = set(x for x in (as_is or []) if isinstance(x, str)) if isinstance(as_is, (list, tuple, set)) else set()
    n_cols = len(headers)
    notes, cols, texts_all = [], {}, []
    for j in range(n_cols):
        cells = [(i, str(r[j]).strip()) for i, r in enumerate(rows) if j < len(r) and str(r[j]).strip() and not (missing and missing(r[j]))]
        if not cells:
            continue
        got = [(i, c, _split(c)) for i, c in cells]
        ok = [g for g in got if g[2]]
        if len(ok) < .95 * len(got):
            continue
        cols[j] = (ok, len(got))
        texts_all.append((j, _style([g[2][0] for g in ok])))
    styles = dict(texts_all)
    file_comma = any(s == "comma" for s in styles.values()) and not any(s in ("dot", "both") for s in styles.values())
    new = {}
    for j, (ok, n_got) in cols.items():
        cid = "v%d" % (j + 1)
        if cid in keep:
            continue
        style = styles[j] or ("comma" if file_comma else "dot")
        if style == "both":
            notes.append({"kind": "two styles", "col": cid, "name": headers[j], "example": next((c for _i, c, s in ok if _style([s[0]]) == "comma"), "")})
        units = {}
        for _i, _c, (_t, u) in ok:
            units[u] = units.get(u, 0) + 1
        real_units = [u for u in units if u]
        if len(real_units) > 1:                                                # "2 hours" beside "30 minutes": not one number
            notes.append({"kind": "mixed units", "col": cid, "name": headers[j], "units": real_units[:3]})
            continue
        vals = {}
        for i, c, (t, _u) in ok:
            st = style if style != "both" else (_style([t]) or "dot")
            x = _value(t, st)
            if x is not None:
                vals[i] = (c, x)
        if not vals:
            continue
        xs = [x for _c, x in vals.values()]
        if real_units and real_units[0] != "money" and None not in units and len(set(xs)) <= 7 and max(xs) <= 10:
            continue                                                            # "1 day", "2 days", "3 days": answers to choose from
        codes = _codes(xs)
        change = {}
        for i, (c, x) in vals.items():
            if x in codes:
                change[i] = ""
            else:
                w = _text(x)
                if w != c:
                    change[i] = w
        for i in set(i for i, _c, _s in ok) - set(vals):
            change[i] = ""
        if not change:
            continue
        new[j] = change
        for code, k in sorted(codes.items()):
            notes.append({"kind": "no answer code", "col": cid, "name": headers[j], "code": _text(code), "n": k})
        if style == "comma":
            ex = next(((c, x) for c, x in vals.values() if "," in c or "." in c), None)
            if ex:
                notes.append({"kind": "decimal comma", "col": cid, "name": headers[j], "example": ex[0], "as": _text(ex[1])})
        elif any(re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+", s[0]) for _i, _c, s in ok):
            c, x = next((c, x) for c, x in vals.values() if "," in c)
            notes.append({"kind": "thousands comma", "col": cid, "name": headers[j], "example": c, "as": _text(x)})
        if real_units and not (real_units[0] == "money" and notes and notes[-1]["col"] == cid):
            c, x = next(vals[i] for i, _c, s in ok if s[1] and i in vals)
            notes.append({"kind": "unit", "col": cid, "name": headers[j], "example": c, "as": _text(x), "unit": real_units[0]})
    if not new:
        return rows, notes
    out = []
    for i, r in enumerate(rows):
        hit = [(j, ch[i]) for j, ch in new.items() if i in ch]
        if hit:
            r = list(r)
            for j, w in hit:
                r[j] = w
        out.append(r)
    return out, notes
