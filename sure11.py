"""Academic-Home 11: how sure a result is, and why, in plain words.

The owner, 22 Dec 2026 07:46: "Improve and upgrade the research features very thoroughly to increase it validity and
reliability to the app's users."

    research(question, papers, stats, year)   an answer drawn from papers
    paper(p)                                  what one paper's kind of study can show
    analysis(res, look)                       a statistical result ("Analyse my data")

Each gives {"level": "high" | "fair" | "low" | "none", "word", "why": [sentences], "checked": [...], "unchecked": [...], and the
same sentences as patterns ("why_t", …: words11.say) for the app's other languages}. "unchecked" is never empty: there is always
something the app can't see, and it says what.

After GRADE (Guyatt et al. 2008, BMJ 336, 924-926; Balshem et al. 2011, J. Clin. Epidemiol. 64, 401-406): what kind of study it
is sets where the rating starts, and it goes down for studies that disagree, few people, evidence from elsewhere and studies
that may be missing. GRADE's first step, judging how well each study was done, needs a person who has read it: the app says that
it has not been done, and calls evidence "strong" only when several strong studies agree. A result's p is read as the American
Statistical Association asks (Wasserstein & Lazar 2016), and "p just under .05" is never called more than a fair sign (Benjamin et
al. 2018, Nature Human Behaviour 2, 6-10). Tested in tests/truth.
"""
import math
import re

from words11 import say, texts

LEVELS = ("none", "low", "fair", "high")
WORDS = {"research": {"high": "Strong evidence", "fair": "Fair evidence", "low": "Weak evidence", "none": "Too little to tell"},
         "analysis": {"high": "Quite sure", "fair": "Fairly sure", "low": "Not very sure", "none": "Can’t tell yet"}}

# what each kind of study can show: (how strong for "does it work, what causes it", in plain words)
DESIGNS = {
    "Meta-analysis": (4, "It adds up the figures of many studies, so it says more than any one of them. It is only as good as the studies in it."),
    "Systematic review": (4, "It looks for every study on the question by set rules, so it leaves less to chance than one study."),
    "Scoping review": (3, "It maps what has been studied. It doesn’t weigh how good each study is."),
    "Review": (2, "It sums up studies the authors chose, so another author could choose others."),
    "Randomised trial": (4, "People were put into groups by chance, so a difference can be put down to what was tried."),
    "Quasi-experimental": (3, "Something was tried, but the groups weren’t made by chance, so they may have differed from the start."),
    "Experiment": (3, "Something was changed and what followed was measured. Look at whether the groups were made by chance."),
    "Longitudinal study": (3, "It followed people over time, so it shows what came first. Other things could still explain the link."),
    "Mixed methods": (2, "It has both figures and people’s own words. It shows what goes together and how people see it, not what causes it."),
    "Cross-sectional study": (2, "It asked people once. It shows what goes together, not what causes what."),
    "Survey": (2, "It asked people once. It shows what goes together, not what causes what."),
    "Case study": (1, "It looks closely at one case or a few. It can’t show how common something is."),
    "Qualitative": (1, "It explains how people see or live something. It can’t show how common that is, or what causes it."),
    None: (1, "Its abstract doesn’t say how the study was done. Open it and look before you rely on it."),
}
_CAUSE = re.compile(r"\b(?:effect\w*|affect\w*|impact\w*|improv\w*|reduc\w*|increas\w*|prevent\w*|caus\w*|lead\w*\s+to|work\w*|help\w*|influenc\w*|treat\w*|cure\w*|benefit\w*|harm\w*|"
                    r"efecto\w*|afecta\w*|mejora\w*|causa\w*|impacto\w*|effet\w*|améliore\w*|impact|efeito\w*|melhora\w*)\b", re.I)
_LIVED = re.compile(r"\b(?:experienc\w*|perception\w*|perceiv\w*|view\w*|attitude\w*|feel\w*|opinion\w*|lived|meaning|barrier\w*|why\s+do|how\s+do\s+\w+\s+(?:see|cope|feel|live)|"
                    r"percepci\w*|experiencia\w*|perce\w*|vivencia\w*|vécu)\b", re.I)
_PEOPLE_N = re.compile(r"(?<![\d.])(\d{1,3}(?:[,\s]\d{3})+|\d+)(?!\d)\s*([A-Za-z]*)")


def _n_people(p):
    """how many people a paper studied (never how many studies a review holds)"""
    m = _PEOPLE_N.search(str(p.get("people") or ""))
    if not m or re.match(r"(?:stud|trial|article|paper|review|cohort|countr|school|hospital|year|record|public)", m.group(2), re.I):
        return None
    return int(re.sub(r"[,\s]", "", m.group(1)))


_DESIGN_OF = {k.lower(): k for k in DESIGNS if k}


def _design(p):
    """the kind of study by the name this file knows it by; None when the name isn't one of them"""
    return _DESIGN_OF.get(str(p.get("design") or "").strip().lower())


def paper(p):
    pts, words = DESIGNS[_design(p)]
    out = [say(words)]
    n = _n_people(p)
    if n is not None and n < 50:
        out.append(say("It studied {n} people, which is few.", one="It studied 1 person.", n=n))
    if p.get("kind") == "preprint":
        out.append(say("It is a preprint: no other researchers had checked it before it was put online."))
    if p.get("read") == "abstract":
        out.append(say("Only its abstract was read, because the paper itself couldn’t be opened."))
    return {"show": {4: "strong", 3: "middle", 2: "middle", 1: "light"}[pts] if _design(p) else "unknown", "why": texts(out), "why_t": out}


def _out(kind, score, why, checked, unchecked):
    level = LEVELS[max(0, min(3, score))]
    return {"level": level, "word": WORDS[kind][level], "why": texts(why), "why_t": why, "checked": texts(checked), "checked_t": checked, "unchecked": texts(unchecked), "unchecked_t": unchecked}


def research(question, papers, stats=None, year=None):
    st = stats or {}
    base = [p for p in papers if p.get("cited")] or [p for p in papers if p.get("kind") != "mine"]
    unchecked = [say("How well each study was done. That takes a person who has read it: look at who took part, how they were chosen and what was left out.")]
    if not base:
        return _out("research", 0, [say("No paper stands behind this answer.")], [], unchecked)
    q = str(question or "")
    lived = bool(_LIVED.search(q)) and not _CAUSE.search(q)
    cause = bool(_CAUSE.search(q))
    d = [_design(p) for p in base]
    n = len(base)
    top = [x for x in d if DESIGNS.get(x, DESIGNS[None])[0] == 4]
    mid = [x for x in d if DESIGNS.get(x, DESIGNS[None])[0] == 3]
    asked = [x for x in d if x in ("Cross-sectional study", "Survey", "Mixed methods", "Review", "Longitudinal study")]
    why, down = [], []
    # ---- where it starts: what these kinds of study can show about this kind of question
    if lived:
        own = [x for x in d if x in ("Qualitative", "Mixed methods", "Case study", "Systematic review", "Scoping review")]
        score = 2 if len(own) >= 2 else 1
        if own:
            why.append(say("{n} of the {m} papers let people speak for themselves, which suits a question about how people see things.", one="1 of the {m} papers lets people speak for themselves, which suits a question about how people see things.", n=len(own), m=n))
    elif cause:
        score = 3 if len(top) >= 3 else 2 if top or len(mid) >= 2 else 1
        if top:
            why.append(say("{n} of the {m} papers are trials that set groups by chance, or careful reviews of studies: the kinds that can best show whether something works.",
                           one="1 of the {m} papers is a trial that set groups by chance, or a careful review of studies: the kinds that can best show whether something works.", n=len(top), m=n))
        elif mid:
            why.append(say("None of the papers is a trial that set groups by chance, but {n} followed people over time or tried something.", one="None of the papers is a trial that set groups by chance, but 1 followed people over time or tried something.", n=len(mid)))
        elif d.count(None) == 0:
            why.append(say("None of the papers can show cause: they asked or watched people, so they show what goes together, not what makes it happen."))
        elif d.count(None) < n:
            why.append(say("None of the papers that say how they were done can show cause: they asked or watched people, so they show what goes together, not what makes it happen."))
    else:
        score = 3 if len([x for x in top if x != "Randomised trial"]) >= 2 else 2 if len(asked) + len(mid) + len(top) >= 2 else 1
        if d.count(None) < n:
            why.append(say("{n} of the {m} papers are of a kind that can answer this question.", one="1 of the {m} papers is of a kind that can answer this question.", n=len(asked) + len(mid) + len(top), m=n))
    unknown = d.count(None)
    if unknown and unknown >= n / 2.0:
        down.append((1, say("{n} of the {m} papers’ abstracts don’t say how the study was done.", one="The paper’s abstract doesn’t say how the study was done." if n == 1 else "1 of the {m} papers’ abstracts doesn’t say how the study was done.", n=unknown, m=n)))
    # ---- one study, few people
    if n == 1:
        down.append((1, say("Only one paper stands behind it. One study can be wrong by chance.")))
    known = [x for x in (_n_people(p) for p in base) if x is not None]
    if known and not lived:
        total = sum(known)
        reviews = any(x in ("Meta-analysis", "Systematic review") for x in d)
        if total < 100 and not reviews:
            down.append((2 if len(top) >= 2 or total < 30 else 1, say("Few people were studied: {n} in all the papers that say. With so few, a result can easily be chance.", n=total)))
        elif total < 400 and not reviews and score == 3:
            down.append((1, say("Few people were studied for a firm answer: {n} in all the papers that say.", n=total)))
        elif total >= 400:
            why.append(say("The papers that say how many people took part studied {n} in all.", n=total))
    # ---- do they agree?
    ans = [p.get("answer") for p in base if p.get("answer") in ("yes", "no", "partly")]
    yes, no = ans.count("yes"), ans.count("no")
    if yes + no >= 2:
        less = min(yes, no) / float(yes + no)
        if less >= .4:
            down.append((2, say("The papers disagree (yes: {a}, no: {b}).", a=yes, b=no)))
        elif less > 0:
            down.append((1, say("Not all the papers agree, and some disagree outright (yes: {a}, no: {b}).", a=yes, b=no)))
        elif yes + no >= 3 and len(ans) == yes + no:
            why.append(say("All {n} papers that answer the question say the same.", n=yes + no))
    if ans and ans.count("partly") > len(ans) / 2.0:
        down.append((1, say("Most of the papers answer it only in part.")))
    # ---- from where, and when
    for g in (st.get("gaps") or []):
        m = re.match(r"no study from (.+)$", str(g))
        if m:
            down.append((1, say("None of the papers is from {place}, so what they found may not hold there.", place=m.group(1))))
            break
    ys = [p["year"] for p in base if isinstance(p.get("year"), int)]
    if ys and year and max(ys) <= year - 10:
        down.append((1, say("The newest paper is from {y}. Things may have changed since.", y=str(max(ys)))))
    if n >= 2 and all(p.get("kind") == "preprint" for p in base):
        down.append((1, say("All the papers are preprints, which no other researchers had checked before they were put online.")))
    abstracts = sum(1 for p in base if p.get("read") == "abstract")
    if abstracts > n / 2.0:
        down.append((1, say("For {n} of the {m} papers only the abstract was read, because the paper itself couldn’t be opened.", one="Only the abstract was read, because the paper itself couldn’t be opened." if n == 1 else None, n=abstracts, m=n)))
    for k, w in sorted(down, key=lambda x: -x[0]):
        score -= k
        why.append(w)
    if score >= 3 and down:
        score = 2
    # ---- what was looked at, and what was not
    checked = [say("Every sentence was held against the papers’ own words.")]
    if st.get("second") and not st.get("second_missing"):
        checked[0] = say("Every sentence was held against the papers’ own words twice.")
    if (st.get("registry") or {}).get("asked") or st.get("registry"):
        checked.append(say("Each paper was looked up in its publisher’s record. Papers that were taken back (retracted) are left out."))
    unchecked.append(say("Papers that can’t be read for free, and studies that found nothing and were never published."))
    return _out("research", max(score, 0 if n == 1 or not (top or mid or asked or lived) else 1), why, checked, unchecked)


# ================================================================ a statistical result
_CAUSAL = {"compare", "associate", "relate", "predict", "mediate", "risk", "twoway", "partial", "ancova", "survival"}


def _ps(res):
    f = res.get("figures") or {}
    if res.get("results"):
        return [(r.get("p"), r.get("p_holm")) for r in res["results"] if r.get("p") is not None]
    if f.get("pairs"):
        return [(r.get("p"), None) for r in f["pairs"] if r.get("p") is not None]
    if res.get("test") == "anova2":
        return [(f[k]["p"], None) for k in ("a", "b", "ab") if isinstance(f.get(k), dict) and f[k].get("p") is not None] or ([(f["p"], None)] if f.get("p") is not None else [])
    return [(f["p"], None)] if isinstance(f.get("p"), (int, float)) else []


def _times(p):
    if p < .001:
        return say("If there were nothing there, a result like this would come up fewer than 1 time in 1,000.")
    if p < .0095:
        return say("If there were nothing there, a result like this would come up about {k} times in 1,000.", k=max(1, int(round(1000 * p))))
    return say("If there were nothing there, a result like this would come up about {k} times in 100.", k=int(round(100 * p)))


def analysis(res, look=None):
    """res: a result of analyze80.run (before it is rounded). look: check11.look's notes on the same file."""
    f, test, aim = res.get("figures") or {}, res.get("test"), res.get("aim")
    n = res.get("n") or 0
    why, down, checked = [], [], []
    score = None
    width = lambda c: (c[1] - c[0]) if c and None not in c else None
    ps = _ps(res)
    if test == "describe":
        m = 98.0 / (n ** .5) if n else 100
        score = 3 if n >= 385 else 2 if n >= 100 else 1 if n >= 30 else 0
        why.append(say("With {n} people, a share near 50% could be off by about {m} points either way, if they were picked by chance.", n=n, m=int(round(m))))
    elif test == "alpha":
        ci = f.get("alpha_ci")
        score = 3 if ci and ci[0] >= .7 else 2 if (f.get("alpha") or 0) >= .7 else 1
        if ci:
            why.append(say("The real alpha is likely between {a} and {b}.", a="%.2f" % ci[0], b="%.2f" % ci[1]))
    elif test in ("icc", "fleiss", "kappa"):
        ci = f.get("icc21_ci") or f.get("kappa_w_ci") or f.get("kappa_ci")
        w = width(ci)
        score = 1 if w is None else 3 if w <= .2 else 2 if w <= .4 else 1
        if ci:
            why.append(say("The real agreement is likely between {a} and {b}.", a="%.2f" % ci[0], b="%.2f" % ci[1]))
    elif test == "efa":
        k = res["assumptions"][2]["result"] if len(res.get("assumptions") or []) > 2 else None
        good = all(a.get("ok") for a in res.get("assumptions") or [])
        score = 3 if n >= 300 and good and (f.get("kmo") or 0) >= .8 and f.get("k_parallel") else 2 if good and f.get("k_parallel") else 1
        why.append(say("{n} people answered, about {k} for each item. Groupings settle at about 300 people.", n=n, k=re.sub(r"\.0$", "", str(k or "?"))))
    elif test == "accuracy":
        w = max([x for x in (width(f.get("sens_ci")), width(f.get("spec_ci"))) if x is not None] or [1])
        score = 3 if w <= .1 else 2 if w <= .2 else 1
        far = max([abs(f[k] - e) for k, c in (("sensitivity", "sens_ci"), ("specificity", "spec_ci")) if f.get(k) is not None for e in (f.get(c) or []) if e is not None] or [w / 2])     # these ranges are lopsided: the far end, not half the width
        why.append(say("The real figures could be up to {m} points away from those shown.", m=int(math.ceil(round(100 * far, 6)))))
        if f.get("auc") is not None:
            down.append((1, say("The cut-off was chosen from these same people, so it flatters the test.")))
    elif test == "meta":
        k = f.get("k") or 0
        sig = (f.get("p") or 1) < .05
        score = 3 if k >= 10 and sig else 2 if k >= 5 or (k >= 3 and sig) else 1
        why.append(say("{k} studies were put together.", k=k))
        if k < 10 and sig:
            why.append(say("It would take ten or more that agree to be quite sure."))
        if (f.get("i2") or 0) >= 50:
            down.append((1, say("The studies differ from each other more than chance explains.")))
        if not sig:
            down.append((1, say("Together they don’t show a clear effect. That isn’t proof that there is none.")))
    elif test == "tost":
        v = f.get("verdict")
        score = {"the same": 3 if (f.get("p") or 1) < .005 else 2, "tiny": 2, "differ": 2}.get(v, 1)
        why.append(say("The whole likely range of the difference lies inside the limit you set.") if v in ("the same", "tiny") else say("The likely range of the difference reaches past the limit you set."))
    elif test == "mediation":
        ci = f.get("ci")
        there = bool(ci and (ci[0] > 0 or ci[1] < 0))
        score = 2 if there else 1
        why.append(say("The likely range of the indirect link doesn’t include nought.") if there else say("The likely range of the indirect link includes nought, so there may be none."))
    elif len(ps) > 1:
        held = [p for p, h in ps if (h if h is not None else p) < .05]
        sig = [p for p, _h in ps if p < .05]
        score = (3 if held and max(held) < .005 else 2) if held else 1
        if sig:
            why.append(say("{n} of the {b} tests are significant. Each is only as sure as its own p.", one="1 of the {b} tests is significant. It is only as sure as its own p.", n=len(sig), b=len(ps)))
        else:
            score = 2 if n >= 400 else 0
            why.append(say("None of the {b} tests is significant. That isn’t proof that nothing is there.", b=len(ps)))
            why.append(say("If there is one, it is likely small.") if n >= 400 else say("These answers are too few or too spread out to rule out one that matters."))
        lost = len(sig) - len(held)
        if lost > 0:
            down.append((1, say("Corrected for running {b} tests together, {n} of them no longer hold.", one="Corrected for running {b} tests together, 1 of them no longer holds.", n=lost, b=len(ps))))
    elif ps:
        p = ps[0][0]
        if p < .05:
            score = 3 if p < .005 else 2
            why.append(_times(p))
            if p >= .005:
                why.append(say("That is a fair sign, not a firm one. A second study would settle it."))
        else:
            c = f.get("d_ci")
            small = max(abs(c[0]), abs(c[1])) < .35 if c else n >= 400        # (400 people would show a link of r = .14 four times in five)
            score = 2 if small else 0
            why.append(say("No clear difference or link was found. That isn’t proof that there is none."))
            why.append(say("If there is one, it is likely small.") if small else say("These answers are too few or too spread out to rule out one that matters."))
    if score is None:
        score = 1
        why.append(say("This result has no test that says how far chance could explain it."))
    # ---- people
    ns = f.get("ns") or [x for x in (f.get("na"), f.get("nb")) if x] or [x for x in (f.get("n1"), f.get("n2")) if x]
    if test not in ("describe", "efa", "meta", "alpha", "icc", "fleiss", "kappa", "accuracy"):
        if ns and min(ns) < 15:
            down.append((1, say("One group has only {n} people, so one or two different answers could change the result.", n=min(ns))))
        elif not ns and n and n < 30:
            down.append((1, say("Only {n} people are in it, so one or two different answers could change the result.", n=n)))
    left = res.get("left_out") or 0
    rows = res.get("rows_read") or (n + left)
    if rows and left / float(rows) >= .2:
        down.append((1, say("{p}% of the people in your file are left out, because they didn’t answer every question used here.", p=int(round(100.0 * left / rows)))))
    # ---- does another way say the same?
    chk = res.get("check")
    if chk and chk.get("p") is not None:
        if chk.get("agrees"):
            checked.append(say("Another usual test for this ({t}) gives the same answer.", t=chk["name"]))
        else:
            down.append((1, say("Another usual test for this ({t}) gives a different answer.", t=chk["name"])))
    how = {f.get("how")} | {r.get("how") for r in (res.get("results") or [])} | {r.get("how") for r in (res.get("pairs") or [])}
    if "exact" in how or "random" in how:
        checked.append(say("With few people, the chance was counted exactly, not estimated."))
    bad = [a for a in (res.get("assumptions") or []) if not a.get("ok")]
    fans = bool(f.get("fans"))
    looked = [a for a in res.get("assumptions") or [] if a.get("result") not in ("", None) and "not tested" not in str(a["result"]) and test != "tost"]
    switched = test in ("welch", "welch_anova", "mann_whitney", "kruskal", "wilcoxon", "friedman", "spearman", "kendall", "fisher")
    real_bad = [a for a in bad if not (switched or (fans and "spread" in a["name"].lower()) or "sphericity" in a["name"].lower() or test in ("efa", "meta", "describe") or (test == "chi2" and "fisher" in {r.get("test") for r in (res.get("results") or [])}))]
    if real_bad:
        down.append((1, say("Something this test needs is not quite met: {a}.", a=real_bad[0]["name"])))
    elif bad and (switched or fans or test in ("rm_anova", "chi2")) and not (test in ("efa", "meta")):
        checked.append(say("The answers didn’t suit the usual test, so one that allows for that was used."))
    elif looked and not bad:
        checked.append(say("What this test needs of the answers (their shape, their spread, enough people) was looked at and holds."))
    issues = [x for x in (look or []) if x.get("level") == "look"]
    if issues:
        down.append((1, say("Your file has {n} things to look at first (see “Check my file”).", one="Your file has 1 thing to look at first (see “Check my file”).", n=len(issues))))
    elif look is not None:
        checked.append(say("Your file was looked over for typing slips, repeated rows and impossible answers."))
    for k, w in sorted(down, key=lambda x: -x[0]):
        score -= k
        why.append(w)
    if test == "mediation":
        score = min(score, 2)
    if any((h if h is not None else p) < .05 for p, h in ps):        # something was found: doubts make it weak, not nothing
        score = max(score, 1)
    if test in ("describe", "alpha", "icc", "fleiss", "kappa", "efa", "accuracy", "meta") and (n >= 30 or test == "meta"):     # an estimate with a known range: the same
        score = max(score, 1)
    unchecked = [say("How the people were chosen. If they weren’t picked by chance, this holds for them, not for everyone like them.")]
    if test == "meta":
        unchecked = [say("How well each study was done, and studies that found nothing and were never published.")]
    elif aim in _CAUSAL:
        unchecked.append(say("What causes what. Answers given at one time show what goes together, not why, unless people were put into groups by chance."))
    elif test in ("alpha", "efa"):
        unchecked.append(say("Whether the questions measure what you mean them to. Ask people who know the subject to read them."))
    if test != "meta":
        unchecked.append(say("Whether people understood the questions and answered truthfully."))
    return _out("analysis", max(score, 0), why, checked[:6], unchecked)
