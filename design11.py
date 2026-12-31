"""Academic-Home 11: questions that spoil a study before it starts, pointed out while they can still be changed.

    survey_advice(form)          a survey's questions (survey75's form) -> [{"kind", "q" (its id), "say", "t", "v", "try", "fix"}]
    guide_advice(questions)      an interview guide's questions -> the same
    minutes(form)                about how long the survey takes to answer

What is looked for is what the handbooks agree on: one thing at a time, no push towards an answer, no two negatives, choices that
neither overlap nor leave a gap and are even on both sides, a way out of private questions, short and clear words, consent.
(Krosnick & Presser 2010, Question and questionnaire design, in Handbook of Survey Research; Dillman, Smyth & Christian 2014,
Internet, Phone, Mail, and Mixed-Mode Surveys; Pew Research Center, Writing Survey Questions; for interviews, Kallio et al. 2016,
J. Adv. Nursing 72, 2954-2965; for length, Revilla & Höhne 2020, Int. J. Market Research 62, 538-545.) It is advice: nothing is changed or stopped, and "fix" is a change the person can take with one press.
English is looked at most closely; ranges, private questions, length and consent are looked at in every language of the app.
"""
import re

import analysis70 as A
from words11 import say

_PAIRS = ("research and development|terms and conditions|health and safety|water and sanitation|men and women|women and men|boys and girls|girls and boys|teaching and learning|"
          "monitoring and evaluation|food and drinks?|black and white|profit and loss|science and technology|arts and crafts|arts and sciences|information and communication|supply and demand|"
          "pros and cons|friends and family|family and friends|reading and writing|again and again|day and night|more and more|less and less|here and there|up and down|bread and butter|"
          "rules and regulations|nuts and bolts|trial and error|mother and child|parents? and guardians?|parent or guardian|cause and effect|safe and sound|bed and breakfast|law and order|"
          "one or more|two or more|once or twice|more or less|yes or no|or not|or more|or less|or above|or below|or older|or younger|or over|or under|sooner or later|and so on|and above|and over|and older|and below|"
          "heart and lung|knowledge and skills|trinidad and tobago|bosnia and herzegovina")
_PAIR_RX = re.compile(r"\b(?:%s)\b" % _PAIRS, re.I)
_AND = re.compile(r"\s(?:and|or|y|o|e|ou|et|और|या)\s|\s?(?:以及|并且|而且|和|或者|或)\s?|\sو|\sأو\s", re.I)
_LEAD = re.compile(r"^\s*(?:do|does|did|is|are|was|were|would|should|could|can|have|has|will)n['’]?t\b|\bdo\s+you\s+(?:not\s+)?agree\s+that\b|\bwouldn['’]t\s+you\s+(?:say|agree)\b|\bdon['’]t\s+you\b|"
                   r"^\s*(?:surely|obviously|clearly|of\s+course)\b|\b(?:as\s+(?:we|you|everyone)\s+(?:all\s+)?knows?|everyone\s+knows|most\s+people\s+(?:think|agree|say)|experts\s+(?:say|agree)|it\s+is\s+well\s+known)\b|"
                   r"\bno\s+cree\s+(?:usted\s+)?que\b|\bno\s+est[áa]\s+de\s+acuerdo\s+en\s+que\b|\bne\s+pensez-vous\s+pas\b|\bn['’]est-ce\s+pas\b|\bn[ãa]o\s+acha\s+que\b|\bn[ãa]o\s+concorda\s+que\b", re.I)
_LOADED = re.compile(r"\bhow\s+(?:harmful|bad|terrible|awful|dangerous|damaging|poor|horrible|useless|wrong|unfair|corrupt|good|great|excellent|wonderful|amazing|fantastic)\b|"
                     r"\b(?:the\s+)?(?:terrible|awful|horrible|disastrous|outrageous|shameful|wonderful|amazing|fantastic)\s+\w+", re.I)
_NEG1 = re.compile(r"\b(?:not|never|no|none|nobody|nothing|neither|nor|cannot|without)\b|n['’]t\b", re.I)
_NEG2 = re.compile(r"\b(?:dislike\w*|disagree\w*|disapprov\w*|unlikely|unhappy|uncomfortable|unsafe|unable|unnecessary|unimportant|unclear|unfair|impossible|avoid\w*|fail(?:s|ed|ing)?|deny|denied|refus\w*|"
                   r"lack\w*|hardly|rarely|seldom|barely|prevent\w*|stop(?:s|ped)?|against|incorrect|dissatisfied)\b", re.I)
_ABS = re.compile(r"\b(?:always|never|all|every|everyone|everybody|nobody|none|only|completely|totally|siempre|nunca|todos|toujours|jamais|tous|sempre|todos)\b", re.I)
_VAGUE = re.compile(r"\b(?:regularly|frequently|often|usually|sometimes|recently|a\s+lot|occasionally|normally)\b", re.I)
_PRIVATE = re.compile(r"\b(?:income|salary|earn(?:s|ings)?|wages?|debts?|religio\w*|sexual\w*|sex\s+life|hiv|aids|pregnan\w*|abortion\w*|miscarriage|contracept\w*|condoms?|drugs?|cannabis|alcohol|drink\s+alcohol|"
                      r"weigh|disabilit\w*|mental|depress\w*|suicid\w*|abus\w*|violen\w*|rape|crim(?:e|inal)\w*|arrest\w*|politic\w*|vote[ds]?|voting|ethnic\w*|tribe|race|sexual\s+orientation|diagnos\w*|illness|"
                      r"ingresos?|salario|sueldo|religi[óo]n|embaraz\w*|alcohol|drogas?|revenus?|salaire|religion|enceinte|alcool|drogues?|renda|sal[áa]rio|religi[ãa]o|gr[áa]vid\w*|[áa]lcool)\b|"
                      r"دخل|راتب|دين|حامل|كحول|مخدرات|收入|工资|宗教|怀孕|饮酒|毒品|आय|वेतन|धर्म|गर्भ|शराब", re.I)
_WAYOUT = re.compile(r"prefer\s+not|rather\s+not|not\s+to\s+say|don['’]?t\s+want\s+to\s+(?:say|answer)|prefiero\s+no|pr[ée]f[èe]re\s+ne\s+pas|prefiro\s+n[ãa]o|أفضل\s+عدم|لا\s+أرغب|不愿|不便|नहीं\s+बताना|बताना\s+नहीं", re.I)
_AGEISH = re.compile(r"\b(?:age|old|income|salary|earn|years?|experience|edad|ingreso|[âa]ge|revenu|idade|renda)\b|العمر|دخل|年龄|收入|उम्र|आयु|आय", re.I)
_POS = {"excellent", "very good", "good", "great", "outstanding", "very satisfied", "satisfied", "very happy", "happy", "strongly agree", "agree", "very important", "important", "very likely", "likely",
        "very easy", "easy", "very useful", "useful", "very high", "high", "somewhat agree", "somewhat satisfied", "superb", "perfect", "very helpful", "helpful", "slightly agree", "completely agree"}
_NEGW = {"poor", "very poor", "bad", "very bad", "terrible", "dissatisfied", "very dissatisfied", "unhappy", "very unhappy", "strongly disagree", "disagree", "not important", "unlikely", "very unlikely",
         "difficult", "very difficult", "not useful", "low", "very low", "somewhat disagree", "somewhat dissatisfied", "awful", "not helpful", "unsatisfied", "very unsatisfied", "slightly disagree", "completely disagree", "worst"}
_MID = {"fair", "average", "neutral", "undecided", "moderate", "ok", "okay", "neither", "not sure"}


def _words(t):
    han = len(re.findall("[\u4e00-\u9fff]", t))
    return han / 2.0 if han > len(t) / 3.0 else len(t.split())


def _split(text):
    """"The food is cheap and tasty." -> its two statements, when they can be made without guessing"""
    m = re.fullmatch(r"(.{2,120}?\b(?:is|are|was|were|feels?|seems?|es|son|est|sont|é|são))\s+(\w+)\s+(?:and|y|et|e)\s+(\w+)([.?!]?)", text.strip(), re.I)
    if m and not m.group(3).lower() in ("the", "a", "an", "my", "his", "her", "their", "its", "our", "your"):
        return ["%s %s%s" % (m.group(1), m.group(2), m.group(4)), "%s %s%s" % (m.group(1), m.group(3), m.group(4))]
    m = re.fullmatch(r"(How\s+(?:satisfied|happy|comfortable|familiar)\s+are\s+you\s+(?:with|about))\s+(.{2,60}?)\s+and\s+(.{2,60}?)(\?)", text.strip(), re.I)
    if m:
        b = m.group(3)
        if re.match(r"your\b|the\b", m.group(2), re.I) and not re.match(r"your\b|the\b", b, re.I):
            b = m.group(2).split()[0] + " " + b
        return ["%s %s?" % (m.group(1), m.group(2)), "%s %s?" % (m.group(1), b)]
    return None


# ---------------------------------------------------------------- choices that are ranges
def _range(o):
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", str(o).lower().replace("–", "-").replace("—", "-"))
    num = r"(\d+(?:\.\d+)?)"
    dec = lambda s: len(s.split(".")[1]) if "." in s else 0
    m = re.search(num + r"\s*(?:[a-z$€£¥₵₦]{0,6}\.?\s*)?(?:-|to|a|à|al|até|إلى|至|到|से)\s*(?:[$€£¥₵₦]|gh₵)?\s*" + num, t)
    if m:
        return (float(m.group(1)), float(m.group(2)), max(dec(m.group(1)), dec(m.group(2))))
    ns = re.findall(num, t)
    if len(ns) != 1:
        return None
    x, d = float(ns[0]), dec(ns[0])
    step = 10.0 ** -d
    if re.search(r"\b(?:below|under|less\s+than|fewer\s+than|younger|menos\s+de|menor|moins\s+de|abaixo|inferior)\b|<|أقل|以下|低于|से कम", t):
        return (float("-inf"), x - step, d)
    if re.search(r"\b(?:over|above\s+\d|more\s+than|older\s+than|m[áa]s\s+de|plus\s+de|mais\s+de|acima\s+de)\b|>|أكثر من|超过|से अधिक", t):
        return (x + step, float("inf"), d)
    if re.search(r"\b(?:and\s+(?:above|over|older|more)|or\s+(?:above|over|older|more)|at\s+least|y\s+m[áa]s|o\s+m[áa]s|et\s+plus|ou\s+plus|ou\s+mais|e\s+mais)\b|\+|فأكثر|及以上|या अधिक", t):
        return (x, float("inf"), d)
    if re.search(r"\b(?:up\s+to|at\s+most|or\s+(?:less|below|under|younger|fewer)|and\s+(?:below|under)|hasta|jusqu|at[ée])\b", t):
        return (float("-inf"), x, d)
    return (x, x, d)


def _ranges(options):
    got = [_range(o) for o in options if not _WAYOUT.search(str(o)) and re.search(r"\d", str(o))]
    if len(got) < 2 or any(g is None for g in got) or not any(g[0] != g[1] for g in got):
        return None
    step = 10.0 ** -max(g[2] for g in got)
    g = sorted(got)
    over = gap = None
    for a, b in zip(g, g[1:]):
        if b[0] <= a[1] + 1e-9:
            over = over or (a, b)
        elif b[0] - a[1] > step * 1.001:
            gap = gap or (a, b)
    return {"over": over, "gap": gap, "open": g[-1][1] == float("inf"), "step": step, "rows": got}


def _n(x):
    return ("%d" % x) if x == int(x) else ("%g" % x)


def _mended(options, r):
    """the same choices with each range ending just before the next begins"""
    rows = sorted([(g[0], g[1], o) for g, o in zip(r["rows"], [o for o in options if not _WAYOUT.search(str(o)) and re.search(r"\d", str(o))])], key=lambda t: (t[0], t[1]))
    out = []
    for i, (lo, hi, o) in enumerate(rows):
        if hi != float("inf") and lo != float("-inf") and i + 1 < len(rows):
            want = rows[i + 1][0] - r["step"]
            if want <= lo:
                return None
            if abs(want - hi) > 1e-9:
                m = re.match(r"^(.*?\d[\d,.]*\s*\S*?\s*)([-–—]|to)(\s*\D{0,4}?)(\d[\d,.]*)(.*)$", o)
                if not m:
                    return None
                big = format(int(want), ",") if "," in m.group(4) and want == int(want) else _n(want)
                o = m.group(1) + m.group(2) + m.group(3) + big + m.group(5)
        out.append(o)
    rest = [o for o in options if _WAYOUT.search(str(o)) or not re.search(r"\d", str(o))]
    return out + rest


def _bare(t):
    """the question with the pairs that are one thing taken out (fixed pairs, "between … and …", two names)"""
    bare = _PAIR_RX.sub(" ", t)
    bare = re.sub(r"\bbetween\s+\S+(?:\s+\S+){0,4}?\s+and\s+\S+|\bentre\s+\S+(?:\s+\S+){0,4}?\s+(?:y|et|e)\s+\S+", " ", bare, flags=re.I)
    return re.sub(r"\b[A-Z][a-z]+\s+(?:and|y|et|e)\s+[A-Z][a-z]+\b", " ", bare)              # (two names)


def _advise(add, q, kind, opts):
    t = q["text"]
    qid = q.get("id")
    bare = _bare(t)
    if kind in ("scale", "one") and _AND.search(bare) and not (kind == "one" and len(opts) > 2 and re.search(r"\bor\b", bare) and not re.search(r"\band\b", bare)):
        two = _split(t)
        add("two things", qid, say("“{q}” may ask two things at once. Someone who thinks one but not the other can’t answer it.", q=t[:120]), {"split": two} if two else None,
            say("Ask them as two questions."))
    m = _LEAD.search(t) or _LOADED.search(t)
    if m:
        add("leading", qid, say("“{q}” leans towards one answer (“{w}”), so people may agree to please you.", q=t[:120], w=m.group(0).strip()[:40]), None,
            say("Ask it evenly, such as “What effect, if any, does … have on …?”"))
    n1 = len(_NEG1.findall(t))
    if n1 >= 2 or (n1 and _NEG2.search(t)):
        add("double negative", qid, say("“{q}” has two negatives, so people may answer the opposite of what they mean.", q=t[:120]), None, say("Say it with no negative, or only one."))
    if kind == "scale" and _ABS.search(t):
        add("absolute", qid, say("“{w}” in “{q}” is hard to agree with fully, so many will disagree for that word alone.", w=_ABS.search(t).group(0), q=t[:120]), None, say("Leave the word out, or let the answers say how often."))
    if kind in ("one", "number") and _VAGUE.search(t) and not re.search(r"\bhow\s+(?:often|frequently|regularly)\b", t, re.I) and not re.search(r"\b(?:last|past|per|a)\s+(?:\d+\s+)?(?:day|week|month|year|semester|term)s?\b", t, re.I):
        add("vague", qid, say("“{w}” in “{q}” means different things to different people.", w=_VAGUE.search(t).group(0), q=t[:120]), None, say("Give a time to think of, such as “in the last 7 days”."))
    if _words(t) > 25:
        add("long", qid, say("“{q}…” is {n} words long. Many will lose the thread.", q=" ".join(t.split()[:8]) if " " in t else t[:16], n=int(_words(t))), None, say("Keep a question under about 20 words."))
    if kind not in ("one", "many") or not opts:
        return
    r = _ranges(opts)
    if r:
        fix = _mended(opts, r)
        if r["over"]:
            a = r["over"][0][1] if r["over"][0][1] != float("inf") else r["over"][1][0]
            add("overlap", qid, say("In “{q}”, {a} fits two of the answers.", q=t[:120], a=_n(a)), {"options": fix} if fix and fix != list(opts) else None, say("End each range just before the next one starts."))
        if r["gap"]:
            a = r["gap"][0][1] + r["step"]
            add("gap", qid, say("In “{q}”, no answer fits {a}.", q=t[:120], a=_n(a)), {"options": fix} if fix and not r["over"] and fix != list(opts) else None, say("End each range just before the next one starts."))
        if not r["open"] and _AGEISH.search(t):
            top = max(g[1] for g in r["rows"])
            add("no end", qid, say("In “{q}”, no answer fits anyone above {a}.", q=t[:120], a=_n(top)), {"options": list(opts) + ["%s and above" % _n(top + r["step"])]}, say("Add a last answer for everyone above."))
    low = [A._norm(o) for o in opts if not _WAYOUT.search(o)]
    pos, neg, mid = sum(1 for o in low if o in _POS), sum(1 for o in low if o in _NEGW), sum(1 for o in low if o in _MID)
    if pos + neg >= 3 and pos + neg + mid >= len(low) - 1 and abs(pos - neg) >= 2:
        add("lopsided", qid, say("“{q}” offers {a} good answers and {b} bad ones, which pushes the result one way.", q=t[:120], a=pos, b=neg), None, say("Give as many good answers as bad ones."))
    if _PRIVATE.search(t) and not any(_WAYOUT.search(o) for o in opts):
        add("no way out", qid, say("“{q}” is private, and there is no way not to answer it. People may leave the survey, or say something untrue.", q=t[:120]), {"options": list(opts) + ["Prefer not to say"]}, say("Add “Prefer not to say”."))


def tidy_form(raw):
    """a survey's form as a person is still writing it (unfinished questions and all), cut to size: only what is looked at"""
    line = lambda v, cap: re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:cap]
    secs = []
    for s in (raw.get("sections") if isinstance(raw.get("sections"), list) else [])[:40]:
        if not isinstance(s, dict):
            continue
        qs = []
        for q in (s.get("questions") if isinstance(s.get("questions"), list) else [])[:200]:
            if not isinstance(q, dict) or not line(q.get("text"), 600):
                continue
            opts = [line(o, 160) for o in (q.get("options") if isinstance(q.get("options"), list) else [])[:60]]
            qs.append({"id": line(q.get("id"), 40), "type": line(q.get("type"), 12), "text": line(q.get("text"), 600), "options": opts, "scale": line(q.get("scale"), 40),
                       "show": [k for k in q["show"] if isinstance(k, int)][:60] if isinstance(q.get("show"), list) else None})
        secs.append({"title": line(s.get("title"), 160), "scale": line(s.get("scale"), 40), "questions": qs})
    return {"title": line(raw.get("title"), 200), "intro": line(raw.get("intro"), 1200), "consent": line(raw.get("consent"), 2400), "sections": secs}


def survey_advice(form):
    out = []

    def add(kind, qid, s, fix, tip):
        out.append(dict(s, kind=kind, q=qid, fix=fix, **{"try": tip["say"], "try_t": tip["t"], "try_v": tip["v"]}))
    rated, turned = 0, 0
    for s in (form or {}).get("sections") or []:
        for q in s.get("questions") or []:
            kind = q.get("type")
            opts = q.get("options") or []
            if q.get("show"):
                opts = [opts[k] for k in q["show"] if isinstance(k, int) and 0 <= k < len(opts)]
            _advise(add, q, kind, [str(o) for o in opts])
            if kind == "scale" and (q.get("scale") or s.get("scale") or "").startswith("agreement"):
                rated += 1
                turned += bool(_NEG1.search(q["text"]) or _NEG2.search(q["text"]))
    if rated >= 10 and not turned:
        add("one way", None, say("All {n} statements are worded the same way, so someone who agrees with everything looks like a strong yes.", n=rated), None, say("Word two or three of them the other way round, and turn their scores before you add them up."))
    m = minutes(form)
    if m > 15:                                       # (Revilla & Höhne 2020: asked, people call 10 to 15 minutes best and 20 to 25 the most)
        add("time", None, say("This survey takes about {m} minutes. Most people say 10 to 15 minutes is best and 20 to 25 is the most they would give.", m=m), None, say("Take out what you won’t use in your results."))
    if not str((form or {}).get("consent") or "").strip():
        add("no consent", None, say("There are no consent words before the first question."), {"consent": CONSENT}, say("Say what the study is about, that answering is their choice, that they can stop, and how answers are kept."))
    return out[:60]


CONSENT = ("Taking part is your choice. You can skip any question and stop at any time. No names are asked, your answers are kept private, and they are used only for this study. "
           "By going on, you agree to take part.")


def minutes(form):
    """about how long it takes to answer, roughly: a rated statement 8 seconds, a choice 10, several choices 15, a written answer 40"""
    sec = {"scale": 8, "one": 10, "many": 15, "number": 8, "text": 40}
    return int(round(sum(sec.get(q.get("type"), 10) for s in (form or {}).get("sections") or [] for q in s.get("questions") or []) / 60.0 + .5))


_CLOSED = re.compile(r"^\s*(?:do|does|did|is|are|was|were|have|has|had|can|could|will|would|should)\b(?!.*\b(?:tell\s+me|describe|explain|how|what|why)\b)", re.I)


def guide_advice(questions):
    out = []

    def add(kind, i, s, fix, tip):
        out.append(dict(s, kind=kind, q=i, fix=fix, **{"try": tip["say"], "try_t": tip["t"], "try_v": tip["v"]}))
    qs = [re.sub(r"\s+", " ", str(q)).strip() for q in questions or [] if str(q).strip()]
    for i, t in enumerate(qs):
        if _CLOSED.search(t):
            add("closed", i, say("“{q}” can be answered with yes or no.", q=t[:120]), None, say("Start with “Tell me about…”, “How…” or “What…”."))
        m = _LEAD.search(t) or _LOADED.search(t)
        if m:
            add("leading", i, say("“{q}” leans towards one answer (“{w}”), so people may agree to please you.", q=t[:120], w=m.group(0).strip()[:40]), None, say("Ask it evenly, such as “What effect, if any, does … have on …?”"))
        if t.count("?") >= 2:
            add("two things", i, say("“{q}” asks more than one question. People will answer the last one.", q=t[:120]), None, say("Ask one, and keep the other as a follow-up."))
        elif _CLOSED.search(t) and _AND.search(_bare(t)):     # a yes-or-no question about two things: someone who feels one way about each can't answer
            two = _split(t)
            add("two things", i, say("“{q}” may ask two things at once. Someone who thinks one but not the other can’t answer it.", q=t[:120]), {"split": two} if two else None,
                say("Ask them as two questions."))
    if len(qs) > 15:
        add("time", None, say("{n} main questions are a lot for one interview. Most people talk well for about an hour.", n=len(qs)), None, say("Keep 6 to 12 main questions, with follow-ups under them."))
    return out[:40]
