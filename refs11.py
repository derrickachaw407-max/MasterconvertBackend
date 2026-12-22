"""Reference lists and citations in any language (version 11).

The citation checker's rules were written for English: "References", "and", "et al.", capital letters, (round brackets).
A list headed "Referencias" was not found at all, and "García y López (2021)" was read as one person. This module gives the
checker the same text in a shape its rules can read, one character for one character, so every place it finds in the
shaped text is the same place in the writer's own text, and what is shown is always what the writer wrote.

  shape(text)     the text with its marks, digits, joining words, "and others", "no date", "in press" as English writes them
  is_heading(l)   the line is a reference list's heading, in any of the languages the app is used in and some more
  UP, CL          character classes: capital letters of every alphabet that has them; letters of the ones that have none
  letters(name)   a name for comparing: accents off, lower case; a name in another alphabet keeps its own letters
"""
import re
import sys
import unicodedata

# ---------------------------------------------------------------- letters
_caps = "".join(ch for a, b in ((0xC0, 0x250), (0x370, 0x530), (0x1E00, 0x2000)) for ch in map(chr, range(a, b)) if ch.isupper())
UP = "A-Z" + re.escape(_caps)                      # Latin with every accent, Greek, Cyrillic, Vietnamese
CL = ("\u0530-\u058F\u0590-\u08FF\u0900-\u0DFF\u0E00-\u0EFF\u1000-\u109F\u10A0-\u10FF\u1200-\u139F\u1780-\u17FF"
      "\u3005\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF\uFB50-\uFDFF\uFE70-\uFEFC")      # alphabets with no capitals
_HAS_CL = re.compile("[" + CL + "]")


def letters(s):
    """A name for comparing: "van den Berg" -> "vandenberg", "García" -> "garcia", "张 伟" -> "张伟", "أحمد" -> "احمد"."""
    s = str(s or "")
    t = unicodedata.normalize("NFKD", s)
    plain = re.sub(r"[^a-z]+", "", t.replace("ß", "ss").replace("ø", "o").replace("Ø", "o").replace("ł", "l").replace("Ł", "l").replace("đ", "d")
                   .replace("Đ", "d").replace("ı", "i").replace("æ", "ae").replace("Æ", "ae").encode("ascii", "ignore").decode().lower())
    other = "".join(ch for ch in unicodedata.normalize("NFKC", s).lower() if ch.isalpha() and ord(ch) > 0x36F or unicodedata.category(ch) == "Mc" or
                    (unicodedata.category(ch) == "Mn" and 0x900 <= ord(ch) < 0xE80))
    other = "".join(ch for ch in unicodedata.normalize("NFC", other) if not ("LATIN" in unicodedata.name(ch, "")))
    # Arabic is written with or without its hamza, and with or without its short vowels: one name either way
    other = other.translate({ord("أ"): "ا", ord("إ"): "ا", ord("آ"): "ا", ord("ى"): "ي", ord("ة"): "ه", ord("ـ"): None})
    return plain + other


# ---------------------------------------------------------------- the list's heading
_HEADS = r"""
references?(?:\s+list|\s+cited)?|reference\s+list|works\s+(?:cited|consulted)|bibliography|(?:selected|annotated)\s+bibliography|list\s+of\s+references|literature\s+cited|cited\s+literature|sources(?:\s+cited)?
|referencias(?:\s+(?:bibliogr[aá]ficas|citadas))?|bibliograf[ií]a(?:\s+(?:citada|consultada|general))?|lista\s+de\s+refer[eê]ncias(?:\s+bibliogr[aá]ficas)?|obras\s+(?:citadas|consultadas)|literatura\s+citada|fuentes(?:\s+(?:citadas|consultadas|bibliogr[aá]ficas))?
|r[eé]f[eé]rences(?:\s+(?:bibliographiques|cit[eé]es))?|bibliographie|liste\s+(?:des|de)\s+r[eé]f[eé]rences(?:\s+bibliographiques)?|(?:ouvrages|travaux)\s+cit[eé]s|(?:œuvres|oeuvres|sources)\s+cit[eé]es|sources\s+bibliographiques
|refer[eê]ncias(?:\s+(?:bibliogr[aá]ficas|citadas))?|fontes(?:\s+(?:citadas|consultadas))?
|literatur(?:verzeichnis|angaben|liste)?|quellen(?:verzeichnis|angaben)?|riferimenti(?:\s+bibliografici)?|literatuur(?:lijst)?|bronnen(?:lijst)?|geraadpleegde\s+literatuur
|referenser|k[äa]llf[öo]rteckning|referanser|litteraturliste|l[äa]hteet|bibliografie|daftar\s+(?:pustaka|rujukan)|rujukan|marejeo|marejeleo|kaynak[çc]a|kaynaklar|t[àa]i\s+li[ệe]u\s+tham\s+kh[ảa]o
|спис(?:ок|ка)\s+(?:використаних\s+джерел|(?:использованной\s+)?литературы|источников)|литература|библиография|література|βιβλιογραφία|(?:βιβλιογραφικές\s+)?αναφορές
|(?:قائمة\s+)?(?:ال)?(?:مراجع|مصادر)(?:\s+و\s?(?:ال)?(?:مراجع|مصادر))?(?:\s+(?:العربية|الأجنبية))?|ثبت\s+المراجع|فهرس\s+المراجع|(?:فهرست\s+)?منابع(?:\s+و\s+مآخذ)?|حوالہ\s?جات|کتابیات
|参考文[献獻]|參考文[献獻]|引用文[献獻]|参考资料|參考資料|参考书目|參考書目|文[献獻]|참고\s?문헌|인용\s?문헌
|(?:संदर्भ|सन्दर्भ)(?:\s*[-–]?\s*(?:सूची|ग्रंथ|ग्रन्थ|ग्रंथ\s?सूची|ग्रन्थ\s?सूची|साहित्य))?|(?:ग्रंथ|ग्रन्थ)\s?सूची|তথ্যসূত্র|গ্রন্থপঞ্জি|מקורות|ביבליוגרפיה|רשימת\s+מקורות|บรรณานุกรม|เอกสารอ้างอิง|ዋቢ\s?መጻሕፍት|ማጣቀሻዎች
"""
_HEAD_RX = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:(?:\d+|[ivxIVX]+)(?:\.\d+)*[.)、:]?\s+|[一二三四五六七八九十]{1,3}[、.．]\s*)?(?:"
                      + "".join(_HEADS.strip().split("\n")) + r")\s*(?:\*\*)?\s*[:：.]?\s*$", re.I)


def is_heading(line):
    return bool(_HEAD_RX.match(unicodedata.normalize("NFC", str(line or ""))))


# ---------------------------------------------------------------- the text in the checker's shape
_MARKS = {ord(a): b for a, b in zip("（）；，、،؛．。：［］【】।۔٫\u3000\u00a0\u202f", "();,,,;..:[][]..., "[:17] + "   ")}
for _i in range(10):
    for _base in (0x660, 0x6F0, 0x966, 0x9E6, 0xFF10):
        _MARKS[_base + _i] = str(_i)

_PART = r"(?:van|von|vom|zu|de|del|della|dela|der|den|des|du|da|di|do|dos|das|le|la|las|los|al|el|ul|bin|ibn|ben|bint|ten|ter|af|av|san|st\.)"
_NAME = r"(?:" + _PART + r"\s+)*[" + UP + r"][\w'’\-]*\.?"
# words that lead into a citation and are no part of the name: "Según Pérez (2019)", "Although Brown (2019)"
_LEAD = re.compile(r"\b(?:According\s+to|Although|While|Whereas|But|And|Yet|When|Because|Since|Whilst|Like|Unlike|Following|Recently|Similarly|Thus|Hence|After|Before|"
                   r"Also|Then|Here|Both|Even|Still|Only|Later|Earlier|"
                   r"Según|Segun|Como|Para|Aunque|Mientras|Cuando|Pero|Conforme|Siguiendo|Desde|Tanto|También|Así|"
                   r"Selon|D[’']après|D[’']apres|Pour|Comme|Bien\s+que|Tandis\s+que|Lorsque|Mais|Chez|Suivant|"
                   r"Segundo|Embora|Enquanto|Quando|Mas|Conforme|Também|Já|Assim|"
                   r"Nach|Laut|Während|Obwohl|Auch|Secondo|Volgens|Menurut|Enligt|Ifølge|По|Согласно)(?=\s+(?:" + _PART + r"\s+)*[" + UP + r"])")
_PARTICLE_FIRST = re.compile(r"\b(?:Van|Von|De|Del|Della|Der|Den|Du|Da|Di|Do|Dos|Das|Le|La|Al|El|Bin|Ibn|Ben|Ten|Ter)(?=\s+(?:van|von|de|der|den|du|da|di|la|le|al|el|ten|ter)\s+[" + UP + r"])")
_JOIN = re.compile(r"(?<=[\w.’'\-,])(\s+)(y|e|et|und|och|og|en|ja|dan|na|và|и|та|και|ve|kaj)(\s+)(?=" + _NAME + r")")
_BEFORE_JOIN = re.compile(r"(?:^|[(\s;,&])[" + UP + r"][\w'’\-]*[.,]?$")
_ETAL = re.compile(r"\b(?:y|e|et|und|en|i|и|та|ve|dan|và|na)\s+(?:otros|otras|cols?\.?|colaboradores|colegas|outros|outras|colaboradores|coll?\.?|collaborateurs|autres|"
                   r"al\.?|andere|anderen|Mitarbeiter|altri|colleghi|др\.?|ін\.?|diğerleri|ark\.?|kawan-kawan|wenzake|cộng\s+sự)(?!\w)|\b(?:vd\.|dkk\.|u\.\s?a\.|m\.fl\.|mfl\.)", re.I)
_ND = re.compile(r"(?<=[(,\s])(?:s\.\s?[fda]\.|б\.\s?[гд]\.|t\.y\.|u\.\s?å\.|o\.\s?J\.|sin\s+fecha|sans\s+date|sem\s+data|ohne\s+Jahr)(?=[\s,;)\-])")
_ND_CL = re.compile(r"د\.\s?ت\.?|بدون\s+تاريخ|بلا\s+تاريخ|无日期|無日期|日期不详|年份不详|(?:दिनांक|तिथि|तारीख)\s+नहीं|दि\.\s?न\.")
_PRESS = re.compile(r"\b(?:en\s+prensa|en\s+cours\s+de\s+publication|sous\s+presse|à\s+paraître|a\s+paraître|no\s+prelo|im\s+Druck|in\s+corso\s+di\s+stampa|в\s+печати)\b|"
                    r"قيد\s+النشر|تحت\s+الطبع|印刷中|待刊|प्रकाशनाधीन|मुद्रणाधीन", re.I)
# letters that stand for "and" and "and others" where names have no capitals
_CL_ETAL = re.compile(r"\s*(?:[,;]\s*)?(?:等人?|他们等|ら|외|(?:\s|^)(?:وآخرون|وآخرين|وزملا(?:ؤه|ؤها|ئه|ئها|ءه)|وغيرهم|و\s?همکاران|و\s?دیگران)|(?:\s)(?:एवं|और|व|तथा)\s+(?:अन्य|साथी|सहयोगी)|\s(?:आदि|इत्यादि))\s*$")
_CL_AND = re.compile(r"\s*(?:和|与|與|及|以及|、|と|과|와|,|;|&)\s*|\s+(?:और|एवं|तथा|व|و)\s+|\s+و(?=\S{2,})")


def _pad(word, n):
    return (word + " " * n)[:n] if len(word) <= n else None


def _fit(rx, word, t, keep=None):
    """each match written as `word`, the length unchanged (left as it is when there's no room)"""
    def put(m):
        if keep and not keep(m):
            return m.group(0)
        return _pad(word, len(m.group(0))) or m.group(0)
    return rx.sub(put, t)


def shape(text):
    """The text as the checker's rules read it: the same length, each character in its own place."""
    s = str(text or "")
    t = s.translate(_MARKS)
    if len(t) != len(s):                             # (never: every mark is one for one)
        return s
    t = _fit(_ETAL, "et al.", t)
    t = _fit(_ND, "n.d.", t)
    t = _fit(_ND_CL, "n.d.", t)
    t = _fit(_PRESS, "in press", t)
    t = _LEAD.sub(lambda m: m.group(0).lower() if len(m.group(0).lower()) == len(m.group(0)) else m.group(0), t)
    t = _PARTICLE_FIRST.sub(lambda m: m.group(0).lower(), t)
    t = _JOIN.sub(lambda m: m.group(1) + _pad("&", len(m.group(2))) + m.group(3) if _BEFORE_JOIN.search(t[max(0, m.start() - 40):m.start()]) else m.group(0), t)
    return t


def names_in(chunk):
    """The authors a citation names where its alphabet has no capitals: (their names, True when it says "and others")."""
    t = str(chunk or "").strip()
    more = False
    m = _CL_ETAL.search(t)
    if m:
        more, t = True, t[:m.start()].strip()
    if re.search(r"\bet\s+al\b", t):
        more, t = True, re.sub(r",?\s*\bet\s+al\b\.?", "", t).strip()
    return [x.strip(" .,") for x in _CL_AND.split(t) if x and x.strip(" .,")], more


CITED_IN = r"(?:as\s+cited\s+in|cited\s+in|citad[oa]s?\s+(?:en|em|por)|cit[eé]e?s?\s+(?:dans|par)|apud|zitiert\s+nach|geciteerd\s+in|dikutip\s+dalam)"
SEE = (r"(?:see\s+also|see|e\.g\.,?|cf\.?|also|for\s+example,?|for\s+instance,?|v[eé]ase\s+(?:también|tambien)|v[eé]ase|ver\s+(?:también|também)|ver|p\.\s?ej\.,?|por\s+(?:ejemplo|exemplo),?|"
       r"por\s+ex\.,?|voir\s+(?:aussi|également)|voir|par\s+ex(?:\.|emple),?|vgl\.|siehe|انظر(?:\s+أيضا)?|مثل|参见|见|如|देखें)")

# ---------------------------------------------------------------- which language the writing is in (to say what could not be checked)
_STOPS = {"en": "the of and to in is that for was with are were this from have not they their been which what how does do did why who when can among between than by an as at it or on be has",
          "es": "el la los las de que y en un una por con para del se no es su al lo como más pero sus",
          "fr": "le la les des et en un une du est que pour dans qui sur par au pas plus ce sont avec cette",
          "pt": "o os as de que e em um uma do da para com não por mais dos das se na no ao como foi são",
          "de": "der die das und ist in den von zu mit nicht ein eine auf für sich des dem auch werden",
          "it": "il lo la gli le di che e in un una per con non del della sono è nel alla più",
          "nl": "de het een en van in is dat op te voor met niet zijn die aan er ook door",
          "id": "yang dan di dari untuk dengan pada adalah ini itu dalam tidak oleh akan",
          "sw": "ya na wa kwa ni katika za la kuwa hii hiyo wanafunzi cha"}
_STOPS = {k: set(v.split()) for k, v in _STOPS.items()}


def language(text):
    """The writing's language as a two-letter code ("" when it can't tell): by its alphabet, else by its small words."""
    t = str(text or "")[:20000]
    n = {"ar": len(re.findall("[\u0600-\u06FF]", t)), "zh": 2 * len(re.findall("[\u4E00-\u9FFF]", t)), "hi": len(re.findall("[\u0900-\u097F]", t)),
         "ru": len(re.findall("[\u0400-\u04FF]", t)), "ja": 3 * len(re.findall("[\u3040-\u30FF]", t)), "ko": 2 * len(re.findall("[\uAC00-\uD7AF]", t))}
    lat = len(re.findall(r"[A-Za-z]", t))
    k = max(n, key=n.get)
    if n[k] > 20 and n[k] > lat * 0.5:
        return k
    ws = re.findall(r"[a-zà-ÿ]+", t.lower())
    if len(ws) < 8:
        return ""
    score = {k: sum(1 for w in ws if w in v) / len(ws) for k, v in _STOPS.items()}
    best = sorted(score, key=score.get, reverse=True)
    return best[0] if score[best[0]] >= 0.12 and score[best[0]] > score[best[1]] * 1.1 else ""


if __name__ == "__main__":
    print(shape(sys.stdin.read()))
