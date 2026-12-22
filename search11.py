"""The words a paper search is made of, in any language (version 11).

Until 11 a question's words were read with an English rule (a to z): "educación" was searched as "educaci", and a question in
Arabic, Chinese or Hindi had no words at all, so its search found nothing. Here:

  terms(q)          the words that carry a question's meaning, in any alphabet (an English question's are as they were)
  worth(q)          there is something to search for
  english(q, ask)   the same question's search words in English, so that a question in any language also reaches the papers
                    written in English, which most of the indexes' free papers are; "" when that can't be had (the search
                    then runs on the person's own words alone, and the search record says so)
"""
import json
import re
import unicodedata

import refs11 as R

STOP_EN = set((
    "a an and are as at be been being but by can could do does for from had has have how i if in into is it its "
    "me my of on or our so than that the their them then there these they this those to was we were what when "
    "where which while who whom why will with would you your about explain describe discuss define write essay "
    "paragraph review literature please give tell make short brief detailed note notes some any more most role "
    "effect effects use using used between among").split())
_STOP = {
    "es": "el la los las un una unos unas de del al a ante bajo con contra desde durante en entre hacia hasta para por según sin sobre tras y e o u que qué quién quiénes cuál cuáles cómo cuándo dónde cuánto cuánta por porque si no es son fue "
          "fueron ser está están hay ha han se su sus lo le les este esta estos estas ese esa muy más menos como influye influyen influencia afecta afectan efecto efectos impacto relación papel escribe escribir ensayo explica explicar describe "
          "describir párrafo revisión literatura estudio estudios sobre acerca dame haz hacer mi mis tu puede pueden",
    "fr": "le la les l un une des du de d à au aux avec chez contre dans depuis en entre jusque par pendant pour sans selon sous sur vers et ou où que qu qui quoi quel quelle quels quelles comment quand pourquoi combien est sont était être a ont il elle ils "
          "elles on nous vous ce cet cette ces son sa ses leur leurs se s ne n pas plus moins comme si influence influencent affecte affectent effet effets impact relation rôle écris écrire rédige rédiger essai explique expliquer décris décrire "
          "paragraphe revue littérature étude études sujet propos donne peut peuvent",
    "pt": "o a os as um uma uns umas de do da dos das em no na nos nas ao à aos às com contra desde entre até para por pelo pela sem sob sobre e ou que quem qual quais como quando onde quanto porque se não é são foi foram ser está estão há seu sua seus "
          "suas lhe este esta estes estas esse essa muito mais menos influencia influenciam afeta afetam efeito efeitos impacto relação papel escreva escrever ensaio redação explique explicar descreva descrever parágrafo revisão literatura estudo "
          "estudos acerca pode podem",
    "ar": "في من إلى الى على عن مع بين حول خلال عند منذ حتى بعد قبل و أو او ثم أن ان إن لا ما ماذا هل كيف متى أين اين لماذا كم هو هي هم هذا هذه ذلك تلك التي الذي الذين كان كانت يكون تكون له لها لهم أثر اثر تأثير يؤثر تؤثر دور علاقة العلاقة اكتب "
          "مقال مقالة اشرح صف فقرة مراجعة دراسة دراسات عبر غير كل بعض لدى لدي نحو ضمن خلال تجاه",
    "hi": "का के की को से में पर और या एवं तथा व कि क्या क्यों कैसे कब कहाँ कौन कौनसा किस कितना कितने है हैं था थे थी हो होता होती होते यह वह ये वे इस उस इन उन जो जिस अपने अपनी ने लिए द्वारा साथ बीच बाद पहले तक भी ही नहीं न एक "
          "प्रभाव असर भूमिका संबंध लिखें लिखो निबंध समझाएं बताएं वर्णन अनुच्छेद समीक्षा अध्ययन बारे करता करती करते डालता डालती पड़ता",
}
STOP = {k: set(v.split()) for k, v in _STOP.items()}
STOP_ALL = set().union(*STOP.values())
# Chinese is written without spaces: a question is cut where its small words stand
_ZH_CUT = re.compile(r"(?:请|帮我|写一篇|写|论文|文章|解释|说明|描述|讨论|关于|对于|对|的|了|和|与|及|以及|或|在|是|有|没有|吗|呢|什么|怎么|怎样|如何|为什么|哪些|哪个|是否|多少|能否|可以|能|会|将|把|被|从|到|向|中|之间|之|影响|作用|关系|效果|研究|综述|他们|我们|这些|那些|这|那|其|所|而|但|并|也|都|很|更|最|不)+")
_CJK = "\u3040-\u30FF\u3400-\u9FFF"


def terms(q, limit=14):
    """The words that carry a question's meaning, in its own order (no small words; an English plural's -s dropped)."""
    text = str(q or "").lower()
    out = []

    def add(w):
        if w and w not in out:
            out.append(w)
    if text.isascii():                                   # an English question, or any written with plain letters
        lang = R.language(text)
        small = STOP.get(lang) or set()
        for w in re.findall(r"[a-z][a-z\-]{2,}", text):
            if w in STOP_EN or w in small:
                continue
            add(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") and lang in ("", "en") else w)
        return out[:limit]
    text = unicodedata.normalize("NFC", text)
    lang = R.language(text)
    english = lang in ("", "en")                          # ("Does café culture…": English with one borrowed word)
    small = STOP.get(lang) or (set() if english else STOP_ALL)
    for run in re.findall(r"[^\W\d_]+(?:[\-’'\u200c\u200d\u0300-\u036f\u0900-\u0dff\u0610-\u061a\u064b-\u065f]*[^\W\d_\u0000-\u0040]*)*", text):
        if re.match("[" + _CJK + "]", run):
            for part in _ZH_CUT.split(run):
                if len(part) >= 2:
                    add(part)
            continue
        w = run.strip("-’'")
        if re.match(r"(?:l|d|qu|n|s|j|m|c)[’']\w", w):     # French: l'éducation, d'apprentissage
            w = re.split(r"[’']", w, maxsplit=1)[1]
        w = re.sub(r"-(?:t-)?(?:ils?|elles?|on|nous|vous|ce)$", "", w)     # "influence-t-il"
        latin = bool(re.match(r"[a-z\u00c0-\u024f]", w))
        if w in small or (english and w in STOP_EN) or len(w) < (3 if latin else 2):
            continue
        if lang == "ar" and re.match(r"و(?=ال)", w):        # "والتحصيل": and + the word
            w = w[1:]
        add(w[:-1] if english and latin and len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out[:limit]


def worth(q):
    """there is a word in it, in any alphabet"""
    return bool(re.search(r"[^\W\d_]{2,}", str(q or "")))


ASK = ("You turn a research question into the words a librarian would type into an index of scholarly papers written in English. "
       "Give 3 to 8 English search words for the QUESTION: its topic, who it is about and what is measured, in the terms the papers "
       "use. Keep a place the question names. Add nothing the question doesn't ask about. Reply with JSON only, like "
       "{\"words\": \"sleep duration academic performance university students\"}.")


def read_words(raw):
    """the answer's words, or "" when it isn't a short line of plain English words"""
    m = re.search(r"\{.*\}", str(raw or ""), re.S)
    try:
        w = str(json.loads(m.group(0)).get("words") or "") if m else ""
    except Exception:
        return ""
    w = re.sub(r"\s+", " ", w).strip().lower()
    n = len(w.split())
    return w if 2 <= n <= 12 and len(w) <= 160 and re.fullmatch(r"[a-z0-9 \-’'.,]+", w) else ""


def is_english(q):
    t = str(q or "")
    lang = R.language(t)
    if lang:
        return lang == "en"
    return not re.search("[" + R.CL + "\u0370-\u04FF]", t)     # (too short to tell: plain letters are taken as English)


def english(q, ask):
    """The question's search words in English ("" for an English question, or when the asking fails). ask(system, user) -> text"""
    if is_english(q) or not worth(q):
        return ""
    try:
        return read_words(ask(ASK, "QUESTION: " + re.sub(r"\s+", " ", str(q))[:400]))
    except Exception:
        return ""
