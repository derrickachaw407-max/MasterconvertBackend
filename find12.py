"""How a paper search is worded (12).

Until 12 a long title was sent to the paper indexes as it stood: "The agreement between using BIA and deuterium dilution
technique to assess the body composition of the second year nutrition students in the college of health Nalerigu" asked
Europe PMC (and often OpenAlex) for papers holding every one of those words, so none came back, and Ramz told the writer
that no papers existed. Here:

  plan(query, keep="")   the searches to try, from the closest to the widest: the subject's own words (study words such as
                         "agreement", "assess" or "effect", the year of study and the setting taken out, abbreviations
                         spelled out), then without the people studied, then the first two parts of the subject. keep: words
                         every search keeps (a level's place: "Ghana"). None when the query is short and plain (searched as
                         it is, as before).
  fits(paper, plan)      a paper found by a reworded or wider search is kept only when its title and abstract speak to the
                         subject: two of its parts (or its one part), so a wider search never brings in another subject.
  refused(why)           an index's answer means it refused (too many requests, busy, an error), not that it found nothing.

Nothing here reaches the network: app.py's search_papers asks the indexes.
"""
import re

# Abbreviations students write in titles, spelled out (the abbreviation itself still counts when a paper uses it).
ABBR = {
    "BIA": ("bioelectrical impedance", ("bioimpedance",)),
    "BIS": ("bioimpedance spectroscopy", ()),
    "BMI": ("body mass index", ()),
    "DXA": ("dual-energy x-ray absorptiometry", ("dexa",)),
    "DEXA": ("dual-energy x-ray absorptiometry", ("dxa",)),
    "MUAC": ("mid-upper arm circumference", ()),
    "WHR": ("waist-to-hip ratio", ()),
    "TB": ("tuberculosis", ()),
    "ANC": ("antenatal care", ()),
    "PNC": ("postnatal care", ()),
    "EBF": ("exclusive breastfeeding", ()),
    "IYCF": ("infant and young child feeding", ()),
    "ITN": ("insecticide-treated nets", ()),
    "ITNS": ("insecticide-treated nets", ()),
    "LLIN": ("long-lasting insecticidal nets", ()),
    "LLINS": ("long-lasting insecticidal nets", ()),
    "IPTP": ("intermittent preventive treatment in pregnancy", ()),
    "NHIS": ("national health insurance", ()),
    "CHPS": ("community-based health planning and services", ()),
    "PPH": ("postpartum haemorrhage", ("postpartum hemorrhage",)),
    "GDM": ("gestational diabetes", ()),
    "T2DM": ("type 2 diabetes", ()),
    "DM": ("diabetes mellitus", ()),
    "NCD": ("non-communicable diseases", ("noncommunicable",)),
    "NCDS": ("non-communicable diseases", ("noncommunicable",)),
    "CVD": ("cardiovascular disease", ()),
    "STI": ("sexually transmitted infections", ()),
    "STIS": ("sexually transmitted infections", ()),
    "UTI": ("urinary tract infection", ()),
    "UTIS": ("urinary tract infection", ()),
    "PCOS": ("polycystic ovary syndrome", ()),
    "COPD": ("chronic obstructive pulmonary disease", ()),
    "ART": ("antiretroviral therapy", ()),
    "PLHIV": ("people living with HIV", ()),
    "PMTCT": ("prevention of mother-to-child transmission", ()),
    "SHS": ("senior high school", ()),
    "JHS": ("junior high school", ()),
    "KAP": ("knowledge attitudes practices", ()),
    "ICT": ("information and communication technology", ()),
    "SME": ("small and medium enterprises", ()),
    "SMES": ("small and medium enterprises", ()),
    "CSR": ("corporate social responsibility", ()),
    "HRM": ("human resource management", ()),
    "FDI": ("foreign direct investment", ()),
    "NPL": ("non-performing loans", ()),
    "NPLS": ("non-performing loans", ()),
    "ROA": ("return on assets", ()),
    "ROE": ("return on equity", ()),
    "IFRS": ("international financial reporting standards", ()),
    "WASH": ("water sanitation and hygiene", ()),
    "ECD": ("early childhood development", ()),
    "SDG": ("sustainable development goals", ()),
    "SDGS": ("sustainable development goals", ()),
    "AI": ("artificial intelligence", ()),
    "LMS": ("learning management system", ()),
    "ODL": ("open and distance learning", ()),
}

# Words that say what kind of study it is, not what it is about: an index that wants every word finds nothing with them.
FRAME = set("""
agreement agreements comparison comparisons compare compared comparing comparative assess assessed assessing assessment
assessments evaluate evaluated evaluating evaluation determine determining determinant determinants investigate investigating
investigation examine examining explore exploring exploration study studies effect effects impact impacts influence
influences influencing role roles relationship relationships association associations associated correlation correlations
correlates factor factors predictor predictors level levels extent prevalence using use used usage technique techniques
method methods approach approaches validity validation validating accuracy reliability towards toward case analysing
analyzing understanding measure measuring measured measurement measurements estimate estimating estimation contribution
contributions challenges perspective perspectives implication implications evidence attending receiving seeking
visiting admitted enrolled aged selected contributing affecting facing causing hindering promoting
""".split())

SMALL = set("""
a an the and or but nor so yet of on in at to for from by with into onto upon within among amongst between versus vs via
through across against about regarding after before during under over as is are was were be been being this that these
those its their his her our your my it they we he she them which who whom whose what when where why how than then there
any some each every all both either neither other such own same very more most less least much many few
""".split())

# Words that split a title into its parts ("BIA" | "deuterium dilution" | "body composition" | "second year nutrition students").
SPLIT = set("""
and or of on in at to for from by with into onto upon within among amongst between versus vs via through across against
about regarding after before during under over as towards toward than
""".split())

# Words too general to tell a subject by themselves ("knowledge", "performance"): a part made only of these is soft.
GENERIC = set("""
knowledge attitude attitudes practice practices perception perceptions awareness utilization utilisation uptake adherence
compliance performance teaching learning services service management strategies strategy satisfaction quality experience
experiences outcome outcomes behaviour behaviours behavior behaviors status health care programme program programmes
programs system systems policy policies development education training practices readiness willingness acceptance
""".split())

# The people studied: a part with one of these is who, not what.
PEOPLE = set("""
student students pupil pupils learner learners undergraduate undergraduates trainee trainees women woman men man mother
mothers father fathers parent parents child children adolescent adolescents youth youths teenager teenagers adult adults
elderly aged patient patients nurse nurses midwife midwives worker workers employee employees staff farmer farmers teacher
teachers lecturer lecturers resident residents household households girl girls boy boys infant infants baby babies
caregiver caregivers user users customer customers consumer consumers trader traders entrepreneur entrepreneurs athlete
athletes player players population populations participant participants respondent respondents individual individuals
people persons person community-dwelling inmates prisoners soldiers officers personnel professionals practitioners
clinicians physicians doctors pharmacists survivors smokers drivers miners fishermen
""".split())

# A part that names the setting (an institution or an administrative area) is where, not what.
SETTING = re.compile(
    r"\b(?:college|colleges|university|universities|polytechnic|polytechnics|school|schools|hospital|hospitals|clinic|clinics|"
    r"district|districts|municipality|municipalities|municipal|metropolis|metropolitan|assembly|region|regions|regional|county|"
    r"counties|province|provinces|state|city|town|township|village|villages|community|communities|sub-district|constituency|"
    r"campus|institute|institution|centre|center|facility|facilities|ward|wards|zone|area|areas)\b")
AGES = re.compile(r"\b(?:aged\s+)?\d+\s*(?:(?:-|–|to)\s*\d+\s*)?years?(?:\s+(?:and\s+)?(?:above|older|old|over))?\b|"
                  r"\bunder[\s-]+(?:five|5)s?(?:\s+years?)?\b", re.I)
YEAR_OF_STUDY = re.compile(r"\b(?:first|second|third|fourth|fifth|sixth|final|1st|2nd|3rd|4th|5th|6th)[\s-]+years?\b|"
                           r"\blevel\s*\d{3}\b|\byear\s*\d\b|\b(?:19|20)\d{2}(?:\s*[-–]\s*(?:19|20)?\d{2})?\b")

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'\-]*|[0-9]+[A-Za-z][A-Za-z0-9\-]*|[,;:()?!.\u2013\u2014]")
MAX_WORDS = 10          # a search of more words than this is cut to its first parts


def _stem(w):
    w = w.lower().strip("'-")
    return w[:6] if len(w) > 6 else w


class _Part:
    def __init__(self):
        self.words, self.alts, self.capital, self.after, self.people = [], [], False, "", False

    def text(self):
        return " ".join(self.words)


def _parts(text, places=()):
    """A query's parts, in its own order, each a few words that carry meaning."""
    text = AGES.sub(" ", YEAR_OF_STUDY.sub(" ", " " + str(text or "") + " "))
    for p in places or ():
        p = re.sub(r"\s+", " ", str(p or "")).strip()
        if len(p) >= 3:
            text = re.sub(r"(?i)(?<![A-Za-z])" + re.escape(p) + r"(?![A-Za-z])", " , ", text)
    toks = _WORD.findall(text)
    words = [t for t in toks if t[0].isalpha()]
    caps = sum(1 for t in words if t[0].isupper())
    title_case = bool(words) and caps >= 0.6 * len(words)
    parts, cur, after = [], _Part(), ""
    first = True
    for t in toks:
        t = re.sub(r"'s?$", "", t) or t
        low = t.lower()
        if not t[0].isalnum() or low in SPLIT:
            if cur.words:
                parts.append(cur)
            cur = _Part()
            after = low if t[0].isalnum() else ""
            cur.after = after
            continue
        if t.upper() in ABBR and (t.isupper() or t[:-1].isupper()):
            full, alts = ABBR[t.upper()]
            cur.words.append(full)
            cur.alts += [t.lower()] + list(alts)
            first = False
            continue
        if low in SMALL or low in FRAME:
            if low in FRAME and cur.words and cur.words[-1].lower() in PEOPLE:
                # "pregnant women attending antenatal care": who, then what
                cur.people = True
                parts.append(cur)
                cur = _Part()
                cur.after = after
            first = False
            continue
        if t[0].isupper() and not first and not title_case and not t.isupper():
            cur.capital = True
        cur.words.append(low if not t.isupper() else t)
        first = False
    if cur.words:
        parts.append(cur)
    return parts


def _is_setting(part):
    """A part that names where: introduced by in, at, within or from, and an institution, an area or a proper name; or a
    country, a continent or a known city anywhere ("the free senior high school policy" is a subject, "in the college of
    health" a setting)."""
    low = " ".join(part.words).lower()
    if part.after in ("in", "at", "within", "from") and SETTING.search(low):
        return True
    try:
        import geo75 as G
        ws = " " + low + " "
        if any((" " + k + " ") in ws for k in list(G.COUNTRIES) + list(G.CONTINENTS) + [c for c in G.CITIES if len(c) > 3]):
            return True
    except Exception:
        pass
    return part.after in ("in", "at", "within", "from") and part.capital


def _is_people(part):
    """Who was studied: a part that ends with one of PEOPLE ("nutrition students"), or an age ("reproductive age"). A part where
    such a word is followed by more ("employee performance", "student engagement") is a subject."""
    ws = " ".join(part.words).lower().split()
    return part.people or (bool(ws) and ws[-1] in PEOPLE) or bool(re.search(r"\b(?:reproductive|school|under-?five|childbearing)[\s-]+age\b|\bunder[\s-]+fives?\b", " ".join(ws)))


def _soft(part):
    ws = [w for w in re.findall(r"[a-z0-9][a-z0-9\-]*", part.text().lower()) if w not in SMALL]
    return not part.alts and bool(ws) and all(w in GENERIC for w in ws)


def _cut(words, limit=MAX_WORDS):
    out, n = [], 0
    for w in words:
        k = len(w.split())
        if out and n + k > limit:
            break
        out.append(w)
        n += k
    return out


def plan(query, keep="", places=()):
    """The searches to try for query, closest first, and what a paper must speak to. None when the query is short and plain."""
    q = re.sub(r"\s+", " ", str(query or "")).strip()
    if not q or not q.isascii():
        return None
    all_parts = _parts(q, places)
    kept, tail = [], False
    for i, p in enumerate(all_parts):
        tail = tail or (i > 0 and _is_setting(p))      # where the study was done, and everything after it
        if not tail:
            kept.append(p)
    cut = tail or bool(YEAR_OF_STUDY.search(" " + q + " "))
    subject = [p for p in kept if not _is_people(p)]
    people = [p for p in kept if _is_people(p)]
    if not subject:
        return None
    content = len(re.findall(r"[A-Za-z]{3,}", q))
    long_ = content > 6 or len(q) > 80 or cut
    abbr = any(p.alts for p in subject)
    keep = re.sub(r"\s+", " ", str(keep or "")).strip()

    def join(ps):
        words = _cut([p.text() for p in ps])
        return " ".join(words)

    hard = [p for p in subject if not _soft(p)]
    soft = [p for p in subject if _soft(p)]
    who = " ".join(" ".join(people[0].words).split()[-2:]) if people else ""
    rungs = [(join(subject) + (" " + who if who else "")) if (long_ or abbr) else q]
    if len(hard) <= 1 and who:
        # one subject: the people studied stay in every search (anaemia among pregnant women, not anaemia anywhere)
        rungs.append(join(hard + soft) + " " + who)
        if soft and hard:
            rungs.append(join(hard + soft[:1]) + " " + who)
    else:
        rungs.append(join(subject))
        if len(subject) >= 3:
            rungs.append(join((hard + soft)[:2]))
    seen, out = set(), []
    for r in rungs:
        r = r.strip()
        if r and r.lower() not in seen:
            seen.add(r.lower())
            out.append(r)
    concepts = [{"words": [w for w in re.findall(r"[a-z0-9][a-z0-9\-]*", p.text().lower()) if w not in SMALL],
                 "alts": [a.lower() for a in p.alts], "hard": not _soft(p)} for p in (hard + soft)[:5]]
    n_hard = sum(1 for c in concepts if c["hard"])
    return {"asked": q, "rungs": out, "rewritten": out[0] != q, "keep": keep, "concepts": concepts,
            "need": min(2, len(concepts)), "need_hard": min(2, n_hard)}


def _hit(concept, text):
    """The paper speaks to this part: its abbreviation, or two thirds of its words (both of two, two of three, three of four)."""
    if any(re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", text) for a in concept["alts"] if a):
        return True
    ws = [w for x in concept["words"] for w in x.split("-") if w]
    if not ws:
        return False
    got = sum(1 for w in ws if re.search(r"(?<![a-z0-9])" + re.escape(_stem(w)), text))
    return got >= max(1, -(-2 * len(ws) // 3))


def fits(paper, the_plan):
    """The paper's title and abstract speak to the subject (two of its parts, or its one part)."""
    if not the_plan or not the_plan.get("concepts"):
        return True
    text = " ".join(str(paper.get(k) or "") for k in ("title", "abstract")).lower().replace("-", " ")
    hits = [c for c in the_plan["concepts"] if _hit(c, text)]
    return len(hits) >= the_plan["need"] and sum(1 for c in hits if c["hard"]) >= the_plan.get("need_hard", 0)


_REFUSED = re.compile(r"HTTP (?:429|5\d\d)|busy|rate-?limit|too many requests|failed|timed? ?out|timeout|connection", re.I)


def refused(why):
    """An index's diagnosis says it refused or failed (not that it searched and found nothing)."""
    return bool(why) and bool(_REFUSED.search(str(why)))


BUSY = "the paper indexes refused for now (too many requests)"


def busy(diag):
    return bool(diag) and BUSY in str(diag)
