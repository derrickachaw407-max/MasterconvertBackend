"""Academic-Home 11: how many people a study needs, for every usual design.

Until 10.0 the app knew two formulas, Yamane's and Cochran's. Both answer one question only: how close is a share (a percentage)?
A study that compares groups, looks for a relationship or tries something out needs another sum: how many people are needed
to have a good chance (80%) of seeing a difference that matters. With Yamane's formula alone, a study of 60 people was told that
53 is enough to find any relationship; 53 can only find a large one.

    size({"kind", …})      -> {"n", "per_group", "ask" (how many to invite), "say", "text" (for a methods chapter), "steps", …}
    detect(kind, n, …)     -> the smallest effect that n people have an 80% chance of showing

Sources: Cohen (1988), Statistical Power Analysis for the Behavioral Sciences, 2nd ed., and (1992), Psychological Bulletin 112, 155-159;
Cochran (1977), Sampling Techniques, 3rd ed.; Krejcie & Morgan (1970), Educ. Psychol. Meas. 30, 607-610; Fleiss, Levin & Paik (2003),
Statistical Methods for Rates and Proportions, 3rd ed.; Peduzzi et al. (1996), J. Clin. Epidemiol. 49, 1373-1379 (ten events for each
predictor); Kish (1965), Survey Sampling (design effect); Guest, Bunce & Johnson (2006), Field Methods 18, 59-82, and Hennink & Kaiser
(2022), Soc. Sci. Med. 292, 114523 (interviews). Held to Cohen's table in tests/truth/test_size11.py.
"""
import math
import re

import dist11 as D
from words11 import say

BIG = 5000000


class SizeError(ValueError):
    """something to tell the person"""


def _z(p):
    lo, hi = -10.0, 10.0
    for _ in range(80):
        m = (lo + hi) / 2
        if D.phi(m) < p:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def _tcrit(df, alpha):
    from analyze80 import t_q
    return t_q(1 - alpha / 2, df)


def _fcrit(d1, d2, alpha):
    from analyze80 import f_q
    return f_q(1 - alpha, d1, d2)


_X2 = {}


def _xcrit(df, alpha):
    if (df, alpha) not in _X2:
        lo, hi = 0.0, 1000.0
        for _ in range(100):
            m = (lo + hi) / 2
            if D.ncx2_sf(m, df, 0) > alpha:
                lo = m
            else:
                hi = m
        _X2[(df, alpha)] = (lo + hi) / 2
    return _X2[(df, alpha)]


# ---------------------------------------------------------------- the chance of seeing an effect with n people
def power(kind, n, es, alpha=.05, df=1, groups=2, predictors=1, p1=None, p2=None):
    """n: people in each group for two_means, two_shares and anova; people in all for the rest"""
    if kind == "two_means":
        v = 2 * n - 2
        t, nc = _tcrit(v, alpha), es * math.sqrt(n / 2.0)
        return 1 - D.nct_cdf(t, v, nc) + D.nct_cdf(-t, v, nc)
    if kind == "paired":
        v = n - 1
        t, nc = _tcrit(v, alpha), es * math.sqrt(n)
        return 1 - D.nct_cdf(t, v, nc) + D.nct_cdf(-t, v, nc)
    if kind == "correlation":
        t = _tcrit(n - 2, alpha)
        rc = math.atanh(math.sqrt(t * t / (t * t + n - 2)))
        zr = math.atanh(es) + es / (2.0 * (n - 1))
        s = math.sqrt(n - 3)
        return D.phi((zr - rc) * s) + D.phi((-zr - rc) * s)
    if kind == "chi2":
        return D.ncx2_sf(_xcrit(df, alpha), df, n * es * es)
    if kind == "anova":
        d1, d2 = groups - 1, groups * (n - 1)
        return D.ncf_sf(_fcrit(d1, d2, alpha), d1, d2, es * es * n * groups)
    if kind == "regression":
        d2 = n - predictors - 1
        return D.ncf_sf(_fcrit(predictors, d2, alpha), predictors, d2, es * n)
    if kind == "two_shares":
        pb = (p1 + p2) / 2.0
        a, b = math.sqrt(2 * pb * (1 - pb)), math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
        return D.phi((abs(p1 - p2) * math.sqrt(n) - _z(1 - alpha / 2) * a) / b)
    raise SizeError("Choose what the study wants to find out.")


LEAST = {"two_means": 2, "paired": 3, "correlation": 5, "chi2": 4, "anova": 2, "regression": 3, "two_shares": 2}


def _least_n(kind, es, want, **k):
    lo = LEAST[kind] + (k.get("predictors", 0) if kind == "regression" else 0)
    hi = lo * 2
    while power(kind, hi, es, **k) < want:
        hi *= 2
        if hi > BIG:
            raise SizeError("So small a difference would need millions of people. Choose a larger one that would still matter.")
    while hi - lo > 1:
        m = (lo + hi) // 2
        if power(kind, m, es, **k) < want:
            lo = m
        else:
            hi = m
    return lo if power(kind, lo, es, **k) >= want else hi


def detect(kind, n, want=.8, **k):
    """the smallest effect that n people (in each group, for groups) have the wanted chance of showing"""
    lo, hi = 1e-4, .999 if kind == "correlation" else 10.0
    if n < LEAST[kind] + (k.get("predictors", 0) + 1 if kind == "regression" else 1) or power(kind, n, hi, **k) < want:
        return None
    for _ in range(60):
        m = (lo + hi) / 2
        if power(kind, n, m, **k) < want:
            lo = m
        else:
            hi = m
    return hi


# Cohen's words for the size of an effect
SIZES = {"two_means": ("d", (.2, .5, .8)), "paired": ("d", (.2, .5, .8)), "correlation": ("r", (.1, .3, .5)), "chi2": ("w", (.1, .3, .5)),
         "anova": ("f", (.1, .25, .4)), "regression": ("f2", (.02, .15, .35))}
SHOWN = {"d": "d", "r": "r", "w": "w", "f": "f", "f2": "f²"}


def word_of(kind, es):
    a, b, c = SIZES[kind][1]
    return "very large" if es > c * 1.6 else "large" if es > (b + c) / 2 else "medium" if es > (a + b) / 2 else "small"


def _f(k, name, lo, hi, default=None):
    v = k.get(name, default)
    if v is None or v == "":
        return default
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SizeError("Type a number.")
    if not lo <= x <= hi or x != x:
        raise SizeError("That number has to be between %s and %s." % (("%g" % lo), ("%g" % hi)))
    return x


def _g(x):
    s = ("%.3f" % x).rstrip("0").rstrip(".")
    return s[1:] if s.startswith("0.") and x < 1 else s


def _g2(x):
    return _g(math.ceil(x * 100 - 1e-9) / 100.0)


WHAT = {"two_means": "the averages of two groups", "paired": "the same people before and after", "correlation": "a relationship between two scores", "chi2": "two questions with answers in groups",
        "anova": "the averages of {g} groups", "regression": "what predicts a score", "two_shares": "the shares in two groups"}


def size(spec):
    k = spec if isinstance(spec, dict) else {}
    kind = k.get("kind")
    alpha = _f(k, "alpha", .001, .2, .05)
    want = _f(k, "power", .5, .99, .8)
    lost = _f(k, "nonresponse", 0, .9, 0.0)
    deff = _f(k, "deff", 1, 10, 1.0)
    N = _f(k, "N", 2, 10 ** 10, None)
    steps, lines, text, out = [], [], [], {"kind": kind}
    z = 1.96 if abs(alpha - .05) < 1e-9 else round(_z(1 - alpha / 2), 3)
    conf = "%g%%" % (100 * (1 - alpha))
    if kind in ("share", "mean"):
        if kind == "share":
            p, e = _f(k, "p", .001, .999, .5), _f(k, "margin", .001, .5, .05)
            n0 = z * z * p * (1 - p) / (e * e)
            steps.append("n = %s² × %s × (1 − %s) / %s² = %s" % (z, _g(p), _g(p), _g(e), "%.2f" % n0))
            lines.append(say("Your percentages will be right to within {m} points either way, {c} times in 100.", m="%g" % round(100 * e, 2), c="%g" % (100 * (1 - alpha))))
            about = "an estimated proportion of %s and a margin of error of %s at the %s confidence level" % (_g(p), _g(e), conf)
        else:
            sd, e = _f(k, "sd", 1e-9, 1e12, None), _f(k, "margin", 1e-9, 1e12, None)
            if not sd or not e:
                raise SizeError("Type how spread out the answers are likely to be (the SD from an earlier study), and how close your average has to be.")
            n0 = (z * sd / e) ** 2
            steps.append("n = (%s × %s / %s)² = %s" % (z, "%g" % sd, "%g" % e, "%.2f" % n0))
            lines.append(say("Your average will be right to within {m} either way, {c} times in 100, if the answers are as spread out as you said.", m="%g" % e, c="%g" % (100 * (1 - alpha))))
            about = "a standard deviation of %g and a margin of error of %g at the %s confidence level" % (sd, e, conf)
        x = n0
        if N:
            x = n0 / (1 + (n0 - 1) / N)
            steps.append("n = %.2f / (1 + (%.2f − 1) / %s) = %.2f" % (n0, n0, format(int(N), ","), x))
        x *= deff
        if deff > 1:
            steps.append("n × %g = %.2f" % (deff, x))
        n = int(math.ceil(x - 1e-9))
        if N:
            n = min(n, int(N))
        out["n"] = n
        text.append("The sample size was worked out with Cochran’s formula%s, using %s." % (", corrected for a population of %s" % format(int(N), ",") if N else "", about))
    elif kind == "logistic":
        m = int(_f(k, "predictors", 1, 60, 3))
        p = _f(k, "p", .01, .99, .5)
        n = int(math.ceil(10 * m / min(p, 1 - p) * deff - 1e-9))
        steps.append("n = 10 × %d / %s = %d" % (m, _g(min(p, 1 - p)), n))
        out["n"] = n
        lines.append(say("That gives at least 10 people with the rarer answer for each of the {m} things you use to predict it.", m=m))
        text.append("The sample size was set so that the less common outcome would have at least 10 people for each of the %d predictors." % m)
    elif kind in LEAST:
        g = int(_f(k, "groups", 2, 20, 3))
        df = int(_f(k, "df", 1, 100, 1))
        m = int(_f(k, "predictors", 1, 60, 3))
        if kind == "two_shares":
            p1, p2 = _f(k, "p1", .001, .999, None), _f(k, "p2", .001, .999, None)
            if p1 is None or p2 is None or p1 == p2:
                raise SizeError("Type the two percentages you want to be able to tell apart. They have to be different.")
            each = _least_n(kind, None, want, alpha=alpha, p1=p1, p2=p2)
            es_said = "%g%% against %g%%" % (round(100 * p1, 2), round(100 * p2, 2))
        else:
            key, bands = SIZES[kind]
            es = k.get(key)
            if es in (None, "") and k.get("effect") in ("small", "medium", "large"):
                es = bands[("small", "medium", "large").index(k["effect"])]
            es = _f({"v": es}, "v", .005, .98 if kind == "correlation" else 10, bands[1])
            kw = dict(alpha=alpha)
            if kind == "chi2":
                kw["df"] = df
            elif kind == "anova":
                kw["groups"] = g
            elif kind == "regression":
                kw["predictors"] = m
            each = _least_n(kind, es, want, **kw)
            out["effect"], out["effect_name"] = es, SHOWN[key]
            es_said = "a %s effect (%s = %s)" % (word_of(kind, es), SHOWN[key], _g(es))
        each = int(math.ceil(each * deff - 1e-9))
        in_groups = kind in ("two_means", "two_shares", "anova")
        gs = g if kind == "anova" else 2
        n = each * gs if in_groups else each
        out["n"] = n
        if in_groups:
            out["per_group"], out["groups"] = each, gs
        what = WHAT[kind].replace("{g}", str(gs))
        lines.append(say("If the difference or link is really that large, a study of this size will show it about {p} times in 100.", p="%g" % (100 * want)))
        lines.append(say("If it is smaller than that, the study may well miss it, and finding nothing won’t mean that nothing is there."))
        text.append("The sample size was worked out for %s with a power of %g%% at the %s significance level, to detect %s." % (
            "comparing " + what if kind not in ("correlation", "regression", "chi2") else {"correlation": "testing " + what, "regression": "a multiple regression with %d predictor%s" % (m, "" if m == 1 else "s"), "chi2": "a chi-square test with %d degree%s of freedom" % (df, "" if df == 1 else "s")}[kind],
            100 * want, _g(alpha), es_said))
        if N and n > N:
            out["over"] = True
            lines.append(say("You need {n} people but there are only {N}. Ask everyone, and say in your limits that only a large difference could show.", n=n, N=int(N)))
    elif kind == "interviews":
        out.update(n=12, upto=20)
        lines.append(say("Most of what people have to say has usually come up after 9 to 17 interviews when they are much alike and the question is narrow."))
        lines.append(say("Go on until two or three interviews in a row bring nothing new, and say in your methods how you judged that."))
        text.append("Interviews will continue until two or three in a row bring no new themes (saturation), which is expected at about 12 to 20 participants.")
    else:
        raise SizeError("Choose what the study wants to find out.")
    if kind != "interviews":
        n = out["n"]
        if deff > 1:
            lines.append(say("People in the same class, ward or village tend to be alike, so the number was multiplied by {d} (the design effect).", d="%g" % deff))
            text.append("Because whole groups are drawn, the number was multiplied by a design effect of %g." % deff)
        out["ask"] = int(math.ceil(n / (1 - lost) - 1e-9)) if lost else n
        if lost:
            lines.append(say("About {p} in 100 people may not answer, so ask {a}.", p="%g" % round(100 * lost, 1), a=out["ask"]))
            text.append("To allow for about %g%% who may not respond, %s people will be invited." % (100 * lost, format(out["ask"], ",")))
        text.append("The study therefore needs %s participants%s." % (format(n, ","), " (%s in each group)" % format(out["per_group"], ",") if out.get("per_group") else ""))
    out.update(lines=[x["say"] for x in lines], lines_t=lines, steps=steps, text=" ".join(text), alpha=alpha, power=want if kind in LEAST else None)
    return out


def check_plan(n, objectives, design="", N=None):
    """for a proposal: can n people show what its objectives look for? -> None when they only describe, else what to say"""
    import re
    said = " ".join(str(x) for x in (objectives or []))
    rel = design == "quant_corr" or re.search(r"\b(?:relationship|relation|correlat\w*|associat\w*|link\w*|predict\w*|factors?\s+(?:that\s+)?(?:influenc\w*|affect\w*|associat\w*)|influence\s+of|effect\s+of|impact\s+of)\b", said, re.I)
    cmp_ = design == "quant_exp" or re.search(r"\b(?:compar\w*|differ\w*|between\s+\w+\s+and\s+\w+\s+(?:students|groups?)|versus|control\s+group)\b", said, re.I)
    if not n or not (rel or cmp_):
        return None
    kind = "two_means" if design == "quant_exp" or (cmp_ and not rel) else "correlation"
    have = n // 2 if kind == "two_means" else n
    need = size({"kind": kind, "effect": "medium"})
    es = detect(kind, have)
    sym = "d" if kind == "two_means" else "r"
    thing = "difference between two equal groups" if kind == "two_means" else "relationship"
    ok = n >= need["n"]
    med, big = SIZES[kind][1][1:]
    how = "very large" if es is None or es > 1.6 * big else "large" if es >= big else "fairly large"
    full = "medium %s (%s = %s)" % (thing, sym, _g(SIZES[kind][1][1]))
    if ok:
        words = "This number also gives an 80%% chance of detecting a %s at the .05 level, by Cohen’s conventions, which needs %s participants." % (full, format(need["n"], ","))
        tip = say("{n} people are enough: a medium {t} would show 80% of the time (that needs {m}).", n=n, t=thing, m=need["n"])
    else:
        words = "With this number the study has an 80%% chance of detecting only a %s %s (%s = %s or more) at the .05 level; a %s would need %s participants. This will be reported as a limitation." % (
            how, thing, sym, _g2(es) if es else "–", full, format(need["n"], ","))
        tip = say("{n} people have an 80% chance of showing only a {w} {t}. A medium one needs {m}. Ask more people if you can, or say so in your limits.", n=n, w=how, t=thing, m=need["n"])
    return {"kind": kind, "n": n, "need": need["n"], "detect": es, "ok": ok, "say": tip["say"], "say_t": tip, "words": words}


# ---------------------------------------------------------------- the number of people a writing plans, and the number it counts
_N = r"(\d{1,3}(?:[,\u00a0\u202f ]\d{3})+|\d{2,6})(?![\d%]|\s*%|[.,]\d)"
_PEOPLE = (r"(?:respondents?|participants?|students?|pupils?|learners?|teachers?|lecturers?|nurses?|patients?|clients?|workers?|employees?|staff|households?|farmers?|traders?|"
           r"women|men|mothers?|adults?|children|people|persons?|customers?|users?|managers?|residents?|interviewees?|informants?|subjects?|cases|questionnaires?|schools?)")
_PLANS = (re.compile(r"\b(?:sample\s+size|sample)\s+(?:(?:was|is|were|will\s+be|to\s+be|has\s+been|had\s+been)\s+)?(?:(?:calculated|computed|determined|estimated|set|fixed|rounded(?:\s+up)?|"
                     r"increased|raised|brought)\s+)?(?:of|was|is|=|as|at|to|to\s+be|will\s+be|compris(?:es|ed|ing)|consist(?:ed|s|ing)\s+of|includ(?:ed|es|ing))?\s*(?:n\s*=\s*|about\s+|approximately\s+)?" + _N, re.I),
          re.compile(r"\bn\s*=\s*" + _N, re.I),
          re.compile(r"\ba\s+(?:total\s+)?(?:sample\s+)?of\s+" + _N, re.I),
          re.compile(_N + r"\s+(?:\w+\s+){0,2}?" + _PEOPLE + r"\s+(?:as\s+(?:its|the|a|our)\s+sample|(?:were|was|will\s+be|are|have\s+been)\s+(?:randomly\s+|purposively\s+)?(?:sampled|selected|recruited|chosen))", re.I),
          re.compile(r"\b(?:raised|increased|rounded(?:\s+up)?|brought(?:\s+up)?|adjusted|inflated)\s+to\s+" + _N, re.I),
          re.compile(r"\bof\s+(?:the\s+)?[\d,]{2,9}\s[^.;]{0,60}?,\s*" + _N + r"\s+(?:were|was|will\s+be|are)\s+(?:\w+ly\s+)?(?:sampled|selected|recruited|chosen|drawn)", re.I),
          re.compile(r"\b(?:will\s+)?(?:sampled?|recruit(?:ed)?|selected?|surve(?:y|yed))\s+(?:a\s+total\s+of\s+)?" + _N + r"\s+(?:\w+\s+){0,2}?" + _PEOPLE, re.I))
_SENT_OUT = re.compile(r"\b(?:distributed|issued|sent|given\s+out|handed\s+out|administered|shared|invited|approached|planned)\b", re.I)
_COUNTS = re.compile(r"\b(?:of\s+the\s+|all\s+(?:the\s+)?|a\s+total\s+of\s+)?" + _N + r"\s+(?:\w+\s+){0,1}?" + _PEOPLE + r"\b", re.I)


def whole(t):
    """"1,200", "1 200" -> 1200"""
    return int(re.sub(r"\D", "", str(t)))


def planned(text):
    """the number of people a text plans to sample: the last one it gives, None when it gives none (11: "1,200" was read as
    nothing at all, and "384 respondents as its sample" too)"""
    hits = [(m.start(1), whole(m.group(1))) for rx in _PLANS for m in rx.finditer(str(text or ""))]
    return max(hits)[1] if hits else None


def counted(text):
    """every number of people a text says took part (not the ones only sent a questionnaire)"""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", str(text or "")):
        for m in _COUNTS.finditer(sent):
            if not _SENT_OUT.search(sent[m.end():m.end() + 40]):
                out.append(whole(m.group(1)))
        out += [whole(m.group(1)) for m in re.finditer(r"\((?:N|n)\s*=\s*" + _N + r"\)", sent)]
    return out
