"""Academic-Home 11: the analyses researchers ask for that "Analyse my data" did not have.

The owner, 22 Dec 2026 07:46: "Improve and upgrade the research features very thoroughly to increase it validity and
reliability to the app's users."

    raters      do three or more raters (or two, with scores) agree? ICC, or Fleiss' kappa for categories
    equivalent  are two groups the same, within a margin that matters? (two one-sided tests)
    ancova      groups compared with a starting score held equal
    accuracy    how well a screening test finds a condition: sensitivity, specificity, predictive values, likelihood ratios;
                for a test that gives a score, the ROC curve's area and the cut-off
    meta        the results of several studies put together: random effects, how much they disagree, small-study bias
    survival    how long until something happens, with people still waiting counted: Kaplan-Meier and the log-rank test

As analyze90.py: each function gives the same kind of result as analyze80, and register() adds them to its list. Every figure is
worked out here by code. Checked against published answers in tests/truth/test_stats11.py.
"""
import math

import analysis70 as A
import analyze80 as Z
import dist11 as D11
from stats66 import p_t, p_f, p_chi2, p_z

AnalysisError = Z.AnalysisError
_need, _pairs, _q, _lowl, _cap, _table = Z._need, Z._pairs, Z._q, Z._lowl, Z._cap, Z._table
num, nolead, p_eq, p_cell, t_q, _mean, _sd, _var = Z.num, Z.nolead, Z.p_eq, Z.p_cell, Z.t_q, Z._mean, Z._sd, Z._var
Z95 = 1.959963984540054


def _col(cols, spec, key, what):
    v = spec.get(key)
    return _need(cols, v if isinstance(v, str) else (v or [None])[0] if isinstance(v, list) else None, what)


def wilson(x, n, z=Z95):
    """the 95% interval of a share (Wilson 1927), which stays right near 0% and 100% (Newcombe 1998)"""
    if n <= 0:
        return None
    p = x / float(n)
    d = 1 + z * z / n
    m, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4.0 * n * n)) / d
    return [max(0.0, m - h), min(1.0, m + h)]


# ================================================================ raters
def icc(rows):
    """rows: each subject's scores by the same k raters -> Shrout & Fleiss (1979), with the intervals of McGraw & Wong (1996)"""
    n, k = len(rows), len(rows[0])
    gm = _mean([x for r in rows for x in r])
    rm, cm = [_mean(r) for r in rows], [_mean([r[j] for r in rows]) for j in range(k)]
    ssr = k * math.fsum((m - gm) ** 2 for m in rm)
    ssc = n * math.fsum((m - gm) ** 2 for m in cm)
    sst = math.fsum((x - gm) ** 2 for r in rows for x in r)
    sse = sst - ssr - ssc
    msr, msc, mse = ssr / (n - 1), ssc / (k - 1), sse / ((n - 1) * (k - 1))
    msw = (sst - ssr) / (n * (k - 1))
    if msr + (k - 1) * mse <= 0:
        raise AnalysisError("The raters gave everyone the same scores, so agreement can't be measured.")
    out = {"n": n, "k": k, "msr": msr, "msc": msc, "mse": mse, "msw": msw,
           "icc1": (msr - msw) / (msr + (k - 1) * msw) if msr + (k - 1) * msw > 0 else None,
           "icc21": (msr - mse) / (msr + (k - 1) * mse + k * (msc - mse) / n), "icc31": (msr - mse) / (msr + (k - 1) * mse),
           "icc2k": (msr - mse) / (msr + (msc - mse) / n), "icc3k": (msr - mse) / msr if msr > 0 else None}
    F = msr / mse if mse > 0 else None
    out["F"], out["df1"], out["df2"] = F, n - 1, (n - 1) * (k - 1)
    out["p"] = float(p_f(F, n - 1, (n - 1) * (k - 1))) if F is not None else 0.0
    # absolute agreement, one rater: the interval needs a degree of freedom worked out from the data
    if mse > 0:
        r = out["icc21"]
        fj = msc / mse
        vn = (k - 1) * (n - 1) * (k * r * fj + n * (1 + (k - 1) * r) - k * r) ** 2
        vd = (n - 1) * k * k * r * r * fj * fj + (n * (1 + (k - 1) * r) - k * r) ** 2
        v = max(1.0, vn / vd) if vd > 0 else (n - 1) * (k - 1)
        fu, fl = Z.f_q(.975, n - 1, v), Z.f_q(.975, v, n - 1)
        lo = n * (msr - fu * mse) / (fu * (k * msc + (k * n - k - n) * mse) + n * msr)
        hi = n * (fl * msr - mse) / (k * msc + (k * n - k - n) * mse + n * fl * msr)
        out["icc21_ci"] = [max(-1.0, lo), min(1.0, hi)]
        up = lambda x: k * x / (1 + (k - 1) * x) if 1 + (k - 1) * x > 0 else -1.0
        out["icc2k_ci"] = [up(lo), up(hi)]
    else:
        out["icc21_ci"] = out["icc2k_ci"] = None
    return out


def fleiss_kappa(rows):
    cats = sorted({x for r in rows for x in r}, key=str)
    n, k = len(rows), len(rows[0])
    counts = [[sum(1 for x in r if x == c) for c in cats] for r in rows]
    pj = [sum(c[j] for c in counts) / float(n * k) for j in range(len(cats))]
    pi = [(sum(x * x for x in c) - k) / float(k * (k - 1)) for c in counts]
    pb, pe = _mean(pi), math.fsum(p * p for p in pj)
    if pe >= 1:
        raise AnalysisError("All the raters gave the same single answer every time, so agreement can't be measured.")
    kap = (pb - pe) / (1 - pe)
    s = math.fsum(p * (1 - p) for p in pj)
    se0 = math.sqrt(2.0) / (s * math.sqrt(n * k * (k - 1.0))) * math.sqrt(max(0.0, s * s - math.fsum(p * (1 - p) * (1 - 2 * p) for p in pj)))
    zv = kap / se0 if se0 > 0 else None
    # its interval, by leaving out one subject at a time (jackknife: Gwet 2008)
    js = []
    for i in range(n):
        rest = counts[:i] + counts[i + 1:]
        pj2 = [sum(c[j] for c in rest) / float((n - 1) * k) for j in range(len(cats))]
        pe2 = math.fsum(p * p for p in pj2)
        if pe2 < 1:
            js.append(((sum(pi) - pi[i]) / (n - 1) - pe2) / (1 - pe2))
    m = _mean(js)
    se = math.sqrt((n - 1.0) / n * math.fsum((x - m) ** 2 for x in js)) if js else 0.0
    h = t_q(.975, n - 1) * se
    return {"kappa": kap, "z": zv, "p": p_z(zv) if zv is not None else None, "ci": [max(-1.0, kap - h), min(1.0, kap + h)], "n": n, "k": k, "cats": cats, "po": pb, "pe": pe}


def _icc_word(x):
    """Koo & Li (2016), J. Chiropr. Med. 15, 155-163"""
    return "excellent" if x >= .9 else "good" if x >= .75 else "moderate" if x >= .5 else "poor"


def _raters(spec, cols):
    ids = [i for i in dict.fromkeys(spec.get("items") or []) if isinstance(i, str) and i in cols][:20]
    cs = [cols[i] for i in ids]
    if len(cs) < 2:
        raise AnalysisError("Choose at least two raters (each one's scores or answers in its own column).")
    if len({c["kind"] for c in cs}) > 1:
        raise AnalysisError("All the raters must have given the same kind of answer (all scores, or all the same choices).")
    keep, vals = _pairs(*cs)
    n = len(keep)
    if n < 5:
        raise AnalysisError("Agreement needs at least 5 cases that every rater rated; there are %d." % n)
    rows = [list(r) for r in zip(*vals)]
    names = A._join([_lowl(c["label"]) for c in cs]) if len(cs) <= 4 else "%d raters" % len(cs)
    few = ["Only %d cases were rated by everyone. At least 30 are usually advised, so the interval is wide." % n] if n < 30 else []
    if cs[0]["kind"] == "category":
        k = fleiss_kappa([[str(x) for x in r] for r in rows])
        apa = "Agreement between %s was %s, Fleiss’ κ = %s, 95%% CI [%s, %s], %s (%d cases, %d raters)." % (
            names, _kw(k["kappa"]), nolead(k["kappa"], 3), nolead(k["ci"][0]), nolead(k["ci"][1]), p_eq(k["p"]), n, len(cs))
        return {"test": "fleiss", "name": TESTS["fleiss"], "why": ["Several raters put the same cases into categories: Fleiss’ kappa measures their agreement beyond what chance alone would give."],
                "assumptions": [], "n": n, "warnings": few, "apa": apa,
                "plain": ["Any two raters agree on %s%% of cases; once chance agreement is taken out, agreement is %s (κ = %s)." % (num(100 * k["po"], 1), _kw(k["kappa"]), nolead(k["kappa"], 3))],
                "tables": [_table("Agreement between %d raters" % len(cs), ["Measure", "Value"],
                                  [["Fleiss’ κ", nolead(k["kappa"], 3)], ["95% CI", "[%s, %s]" % (nolead(k["ci"][0]), nolead(k["ci"][1]))], ["z", num(k["z"])], ["p", p_cell(k["p"])],
                                   ["Observed agreement (%)", num(100 * k["po"], 1)], ["Chance agreement (%)", num(100 * k["pe"], 1)]],
                                  "Note. κ above .60 is usually read as substantial agreement, above .80 as almost perfect (Landis & Koch, 1977). The interval leaves out one case at a time.")],
                "figures": {"kappa": k["kappa"], "kappa_ci": k["ci"], "p": k["p"], "z": k["z"], "po": k["po"], "pe": k["pe"]}, "spss": SPSS["fleiss"]}
    r = icc([[float(x) for x in row] for row in rows])
    ci, one = r["icc21_ci"], r["icc21"]
    txt = lambda v, c: nolead(v) + (" [%s, %s]" % (nolead(c[0]), nolead(c[1])) if c else "")
    apa = "Agreement between %s was %s, ICC(2,1) = %s%s, F(%d, %d) = %s, %s (two-way random effects, absolute agreement, single rater)." % (
        names, _icc_word(one), nolead(one), (", 95%% CI [%s, %s]" % (nolead(ci[0]), nolead(ci[1]))) if ci else "", r["df1"], r["df2"], num(r["F"]) if r["F"] is not None else "∞", p_eq(r["p"]))
    gap = r["icc31"] is not None and r["icc31"] - one > .15
    return {"test": "icc", "name": TESTS["icc"], "why": ["Several raters scored the same cases: the intraclass correlation shows how far their scores agree, not only whether they rise together."],
            "assumptions": [], "n": n, "warnings": few + (["The raters rank the cases alike but some score higher than others all along. Agree on how to score before you use one rater’s scores alone."] if gap else []),
            "apa": apa, "plain": ["How far one rater’s score can be relied on: %s (ICC = %s)." % (_icc_word(one), nolead(one)),
                                  "The average of all %d raters is %s (ICC = %s): use it if every case was scored by all of them." % (len(cs), _icc_word(r["icc2k"]), nolead(r["icc2k"]))],
            "tables": [_table("Intraclass correlation of %d raters" % len(cs), ["Use of the scores", "Form", "ICC [95% CI]"],
                              [["One rater’s score, absolute agreement", "ICC(2,1)", txt(one, ci)], ["One rater’s score, consistency only", "ICC(3,1)", nolead(r["icc31"])],
                               ["Average of all raters, absolute agreement", "ICC(2,k)", txt(r["icc2k"], r["icc2k_ci"])], ["Average of all raters, consistency only", "ICC(3,k)", nolead(r["icc3k"]) if r["icc3k"] is not None else ""]],
                              "Note. Below .50 poor, .50 to .75 moderate, .75 to .90 good, above .90 excellent (Koo & Li, 2016); judge by the interval, not by the single figure.")],
            "figures": {k_: r[k_] for k_ in ("icc1", "icc21", "icc31", "icc2k", "icc3k", "icc21_ci", "icc2k_ci", "F", "p")}, "spss": SPSS["icc"]}


def _kw(k):
    return "almost perfect" if k > .8 else "substantial" if k > .6 else "moderate" if k > .4 else "fair" if k > .2 else "slight" if k > 0 else "no better than chance"


# ================================================================ the same, within a margin
def _two(spec, cols, what="the answers to compare (a score)"):
    y = _need(cols, spec.get("y"), what)
    g = _need(cols, spec.get("group"), "the two groups")
    if y["kind"] == "category":
        raise AnalysisError("%s has answers in categories; this needs a score or a number." % _q(y["label"]))
    if g["kind"] == "number":
        raise AnalysisError("%s is a number, not groups." % _q(g["label"]))
    return y, g


def _equivalent(spec, cols):
    y, g = _two(spec, cols)
    names, groups, n_used = Z._groups_of(y, Z.as_category(g))
    if len(groups) != 2 or min(len(x) for x in groups) < 3:
        raise AnalysisError("This compares two groups with at least three answers each; %s has %d." % (_q(g["label"]), len(groups)))
    try:
        margin = abs(float(spec.get("margin")))
        if not margin > 0 or margin != margin or margin > 1e12:
            raise ValueError
    except (TypeError, ValueError):
        raise AnalysisError("Type the largest difference that would not matter in practice (for example 2 marks). It has to be chosen before you look at the results.")
    t = Z.t_independent(groups[0], groups[1])
    w = t["welch"]
    d, df = t["diff"], w["df"]
    se = abs(d / w["t"]) if w["t"] else (w["ci"][1] - w["ci"][0]) / (2 * t_q(.975, df))
    one = lambda x: float(p_t(x, df)) / 2 if x > 0 else 1 - float(p_t(x, df)) / 2
    p1, p2 = one((d + margin) / se), one((margin - d) / se)
    p = max(p1, p2)
    h = t_q(.95, df) * se
    ci = [d - h, d + h]
    sig = p < .05
    differs = float(w["p"]) < .05
    a, b = names
    dv = _lowl(y["label"])
    verdict = ("the same" if not differs else "tiny") if sig else ("differ" if differs and (ci[0] > margin or ci[1] < -margin) else "unsettled")
    apa = "Two one-sided t-tests (Welch’s) %s that %s is equivalent for %s (M = %s, SD = %s) and %s (M = %s, SD = %s) within ±%s, t(%s) = %s, %s, 90%% CI of the difference [%s, %s]." % (
        "showed" if sig else "did not show", dv, _q(a), num(t["ma"]), num(t["sda"]), _q(b), num(t["mb"]), num(t["sdb"]), num(margin), Z.df_txt(df),
        num(min(abs((d + margin) / se), abs((margin - d) / se))), p_eq(p), num(ci[0]), num(ci[1]))
    plain = [{"the same": "The two groups are the same for practical purposes: the real difference is very likely smaller than %s." % num(margin),
              "tiny": "There is a real difference, but it is very likely smaller than %s, the size you said would not matter." % num(margin),
              "differ": "The groups differ by more than %s." % num(margin),
              "unsettled": "These answers can’t settle it: the real difference could be larger than %s, or not. More people would narrow it." % num(margin)}[verdict],
             "The real difference is likely between %s and %s." % (num(ci[0]), num(ci[1]))]
    return {"test": "tost", "name": TESTS["tost"], "why": ["“No significant difference” doesn’t show that two groups are the same. Two one-sided tests do: they ask whether the difference is smaller than one that would matter."],
            "assumptions": [{"name": "The margin", "result": "±%s, set by you" % num(margin), "ok": True}], "n": n_used, "warnings": ["Say in your methods why a difference under %s would not matter, and that it was set before the analysis." % num(margin)],
            "apa": apa, "plain": plain,
            "tables": [_table("%s by %s: equivalence within ±%s" % (y["label"], _lowl(g["label"]), num(margin)), ["Group", "n", "M", "SD", "Difference", "90% CI", "p"],
                              [[a, t["na"], num(t["ma"]), num(t["sda"]), num(d), "[%s, %s]" % (num(ci[0]), num(ci[1])), p_cell(p)], [b, t["nb"], num(t["mb"]), num(t["sdb"]), "", "", ""]],
                              "Note. p is the larger of the two one-sided tests (Schuirmann, 1987; Lakens, 2017). The groups are equivalent when the whole 90% interval lies within the margin.", "merge")],
            "figures": {"p": p, "p1": p1, "p2": p2, "diff": d, "ci90": ci, "margin": margin, "verdict": verdict, "p_diff": float(w["p"])}, "spss": SPSS["tost"]}


# ================================================================ ANCOVA
def _ancova(spec, cols):
    y, g = _two(spec, cols, "the outcome (a score)")
    zs = [cols[i] for i in dict.fromkeys(spec.get("z") if isinstance(spec.get("z"), list) else [spec.get("z")]) if isinstance(i, str) and i in cols and i not in (y["id"], g["id"])][:5]
    if not zs:
        raise AnalysisError("Choose the score to hold equal (for example the test before teaching).")
    for z in zs:
        if z["kind"] == "category":
            raise AnalysisError("%s has answers in categories; what is held equal has to be a number or a rating." % _q(z["label"]))
    g = Z.as_category(g)
    keep, vals = _pairs(y, g, *zs)
    yv, gv, zv = [float(v) for v in vals[0]], vals[1], [[float(v) for v in x] for x in vals[2:]]
    names = [c for c in g["cats"] if c in set(gv)]
    k, n = len(names), len(yv)
    ns = [sum(1 for x in gv if x == nm) for nm in names]
    if k < 2 or min(ns) < 3 or k > Z.MAX_GROUPS:
        raise AnalysisError("ANCOVA needs two or more groups with at least three people each.")
    if n < k + len(zs) + 3:
        raise AnalysisError("There are too few people for that many groups and scores.")
    zm = [_mean(z) for z in zv]
    cz = [[z[r] - m for z, m in zip(zv, zm)] for r in range(n)]
    dum = [[1.0 if gv[r] == nm else 0.0 for nm in names[1:]] for r in range(n)]
    full = Z.ols(yv, [a + b for a, b in zip(dum, cz)], ["g%d" % i for i in range(1, k)] + [z["label"] for z in zs])
    red = Z.ols(yv, cz, [z["label"] for z in zs])
    dfe, mse = full["dfe"], full["mse"]
    ss = red["sse"] - full["sse"]
    F = (ss / (k - 1)) / mse if mse > 0 else None
    if F is None:
        raise AnalysisError("The outcome is worked out exactly by the others, so there is nothing to test.")
    p = float(p_f(F, k - 1, dfe))
    eta = ss / (ss + full["sse"])
    # do the groups' lines run side by side? (an ANCOVA's own condition)
    slopes = None
    try:
        inter = Z.ols(yv, [a + b + [x * w for x in a for w in b] for a, b in zip(dum, cz)], ["v%d" % i for i in range((k - 1) * (1 + len(zs)) + len(zs))])
        dfi = (k - 1) * len(zs)
        if inter["dfe"] > 0 and inter["mse"] > 0:
            fi = ((full["sse"] - inter["sse"]) / dfi) / inter["mse"]
            slopes = (fi, dfi, inter["dfe"], float(p_f(fi, dfi, inter["dfe"])))
    except AnalysisError:
        pass
    # adjusted means, and each pair of groups
    base = full["coefs"][0]["B"]
    adj = [base] + [base + full["coefs"][i]["B"] for i in range(1, k)]
    Zr = [[1.0] + a + b for a, b in zip(dum, cz)]
    inv = Z._solve(Z._cross(Zr), [0.0] * len(Zr[0]))[1]
    pairs, m = [], k * (k - 1) // 2
    for i in range(k):
        for j in range(i + 1, k):
            c = [0.0] * len(Zr[0])
            if i:
                c[i] += 1
            if j:
                c[j] -= 1
            se = math.sqrt(mse * math.fsum(c[u] * inv[u][v] * c[v] for u in range(len(c)) for v in range(len(c)) if c[u] and c[v]))
            d = adj[i] - adj[j]
            h = t_q(1 - .025 / m, dfe) * se
            pairs.append({"a": names[i], "b": names[j], "diff": d, "se": se, "p": min(1.0, m * float(p_t(d / se, dfe))), "ci": [d - h, d + h]})
    sdq = [(sum(1 for x in gv if x == nm), _mean([v for v, x in zip(yv, gv) if x == nm]), _sd([v for v, x in zip(yv, gv) if x == nm])) for nm in names]
    sig = p < .05
    dv, held = _lowl(y["label"]), A._join([_lowl(z["label"]) for z in zs])
    stat = "F(%d, %d) = %s, %s, ηp² = %s" % (k - 1, dfe, num(F), p_eq(p), nolead(eta))
    apa = ("With %s held equal, %s differed significantly across %s, %s." if sig else "With %s held equal, %s did not differ significantly across %s, %s.") % (held, dv, _lowl(g["label"]), stat)
    order = sorted(range(k), key=lambda i: -adj[i])
    apa += " Adjusted means were %s." % A._join(["%s for %s" % (num(adj[i]), _q(names[i])) for i in order])
    warns = []
    if slopes and slopes[3] < .05:
        warns.append("%s goes with %s differently in the different groups (%s), so one adjusted comparison doesn’t fit them all. Compare the groups at a low, a middle and a high score instead." % (_cap(held), dv, p_eq(slopes[3])))
    warns.append("What is held equal should have been measured before the groups were treated differently. Holding it equal doesn’t make up for groups that were different in other ways.")
    sw = Z.shapiro(full["resid"]) if 3 <= n <= 5000 else None
    return {"test": "ancova", "name": TESTS["ancova"], "why": ["Groups that may have started at different scores: an analysis of covariance compares them as if they had all started level."],
            "assumptions": [{"name": "The same slope in every group", "result": ("F(%d, %d) = %s, %s" % (slopes[1], slopes[2], num(slopes[0]), p_eq(slopes[3]))) if slopes else "not tested", "ok": not slopes or slopes[3] >= .05},
                            {"name": "Normality of the residuals (Shapiro–Wilk)", "result": ("W = %s, %s" % (num(sw[0], 3), p_eq(sw[1]))) if sw else "not tested", "ok": not (sw and sw[1] < .05 and n < 30)}],
            "n": n, "warnings": warns, "apa": apa,
            "plain": ["If everyone had started with the same %s, the average %s would be highest for %s (%s)." % (held, dv, _q(names[order[0]]), num(adj[order[0]])),
                      ("If the groups were really alike, differences this large would come up %s (%s)." % (Z.chance_of(p), p_eq(p))) if sig else "The differences that are left can’t be told apart from chance (%s)." % p_eq(p)],
            "tables": [_table("%s by %s, with %s held equal" % (y["label"], _lowl(g["label"]), held), ["Group", "n", "M", "SD", "Adjusted mean"],
                              [[nm, a, num(b), num(c), num(ad)] for nm, (a, b, c), ad in zip(names, sdq, adj)], "Note. Adjusted means are at the average of %s (%s)." % (held, A._join([num(x) for x in zm]))),
                       _table("Analysis of covariance", ["Source", "SS", "df", "MS", "F", "p", "ηp²"],
                              [[g["label"], num(ss), k - 1, num(ss / (k - 1)), num(F), p_cell(p), nolead(eta)]] +
                              [[c["name"], "", 1, "", num(c["t"] ** 2) if c["t"] is not None else "", p_cell(c["p"]), ""] for c in full["coefs"][k:]] + [["Error", num(full["sse"]), dfe, num(mse), "", "", ""]]),
                       _table("Which groups differ", ["Comparison", "Adjusted difference", "SE", "Adjusted p", "95% CI"],
                              [["%s – %s" % (r["a"], r["b"]), num(r["diff"]), num(r["se"]), p_cell(r["p"]), "[%s, %s]" % (num(r["ci"][0]), num(r["ci"][1]))] for r in pairs],
                              "Note. Bonferroni-adjusted for %d comparison%s." % (m, "" if m == 1 else "s"))],
            "posthoc": pairs, "figures": {"F": F, "df1": k - 1, "df2": dfe, "p": p, "eta2p": eta, "adjusted": dict(zip(names, adj)), "slopes_p": slopes[3] if slopes else None}, "spss": SPSS["ancova"]}


# ================================================================ a screening test
def _pick(cats, wanted, prefer):
    if wanted in cats:
        return wanted
    for c in cats:
        if A._YESNO.get(A._norm(c)) == 0 or A._norm(c) in prefer:
            return c
    return cats[0]


def _accuracy(spec, cols):
    x = _col(cols, spec, "x", "the test being judged")
    y = _col(cols, spec, "y", "the true state (from the best test there is)")
    if x["id"] == y["id"]:
        raise AnalysisError("Choose two different questions: the test, and the truth it is judged against.")
    y = Z.as_category(y)
    if y["kind"] != "category":
        raise AnalysisError("The true state needs two answers (for example Ill and Well).")
    keep, (xv, yv) = _pairs(x, y)
    yc = [c for c in y["cats"] if c in set(yv)]
    if len(yc) != 2:
        raise AnalysisError("The true state needs exactly two answers; %s has %d." % (_q(y["label"]), len(yc)))
    event = _pick(yc, spec.get("event"), ("positive", "present", "ill", "sick", "true", "disease", "diseased"))
    ill = [v == event for v in yv]
    roc = None
    if x["kind"] in ("number", "scale") and len(set(xv)) > 2:
        roc = _roc([float(v) for v in xv], ill)
        cut = roc["cut"]
        pos = [(v >= cut if roc["up"] else v <= cut) for v in map(float, xv)]
        said = "%s or %s" % (num(cut), "more" if roc["up"] else "less")
    else:
        x2 = Z.as_category(x) if x["kind"] == "scale" else x
        xs = xv if x["kind"] == "category" else [num(v) for v in xv]
        xc = ([c for c in x2.get("cats") or [] if c in set(xs)]) if x["kind"] == "category" else sorted(set(xs))
        if len(xc) != 2:
            raise AnalysisError("The test needs two results (for example Positive and Negative), or a score.")
        said = _pick(xc, spec.get("exposed"), ("positive", "present", "true"))
        pos = [v == said for v in xs]
    tp = sum(1 for p, i in zip(pos, ill) if p and i)
    fp = sum(1 for p, i in zip(pos, ill) if p and not i)
    fn = sum(1 for p, i in zip(pos, ill) if not p and i)
    tn = len(ill) - tp - fp - fn
    if tp + fn == 0 or tn + fp == 0:
        raise AnalysisError("Everyone has the same true state, so the test can't be judged.")
    sens, spec_, n = tp / (tp + fn), tn / (tn + fp), len(ill)
    ppv, npv = (tp / (tp + fp) if tp + fp else None), (tn / (tn + fn) if tn + fn else None)
    lrp, lrn = (sens / (1 - spec_) if spec_ < 1 else None), ((1 - sens) / spec_ if spec_ > 0 else None)
    ci = {"sens_ci": wilson(tp, tp + fn), "spec_ci": wilson(tn, tn + fp), "ppv_ci": wilson(tp, tp + fp), "npv_ci": wilson(tn, tn + fn)}
    pc = lambda v, c: "%s%% [%s, %s]" % (num(100 * v, 1), num(100 * c[0], 1), num(100 * c[1], 1)) if v is not None and c else "–"
    who = "with the condition (%s)" % _q(event)
    apa = "%s found %s%% of those %s (sensitivity, 95%% CI [%s, %s]) and cleared %s%% of those without it (specificity, 95%% CI [%s, %s]), N = %d." % (
        _cap(x["label"]), num(100 * sens, 1), who, num(100 * ci["sens_ci"][0], 1), num(100 * ci["sens_ci"][1], 1), num(100 * spec_, 1), num(100 * ci["spec_ci"][0], 1), num(100 * ci["spec_ci"][1], 1), n)
    if roc:
        apa = "The area under the ROC curve of %s was %s, 95%% CI [%s, %s], %s. With a cut-off of %s, it" % (
            _lowl(x["label"]), nolead(roc["auc"]), nolead(roc["ci"][0]), nolead(roc["ci"][1]), p_eq(roc["p"]), said) + apa[len(_cap(x["label"])):]
    warns = ["%s%% of these people had the condition. Where fewer have it, a positive result is wrong more often: the predictive values hold only for people like these." % num(100.0 * (tp + fn) / n, 1)]
    if roc:
        warns.append("The cut-off was chosen from these same people, so it will do a little worse with others. Test it in a new group before anyone relies on it.")
    if min(tp + fn, tn + fp) < 30:
        warns.append("Only %d people were in the smaller group, so these figures are rough: look at the intervals." % min(tp + fn, tn + fp))
    tables = [_table("%s against %s" % (x["label"], _lowl(y["label"])), ["", "%s: %s" % (y["label"], event), "%s: %s" % (y["label"], next(c for c in yc if c != event)), "Total"],
                     [["%s: %s" % (x["label"], said), tp, fp, tp + fp], ["%s: other" % x["label"], fn, tn, fn + tn], ["Total", tp + fn, fp + tn, n]]),
              _table("How well the test does", ["Measure", "What it says", "Value [95% CI]"],
                     [["Sensitivity", "of those with the condition, how many it finds", pc(sens, ci["sens_ci"])], ["Specificity", "of those without it, how many it clears", pc(spec_, ci["spec_ci"])],
                      ["Positive predictive value", "of those it flags, how many really have it", pc(ppv, ci["ppv_ci"])], ["Negative predictive value", "of those it clears, how many really don’t", pc(npv, ci["npv_ci"])],
                      ["Positive likelihood ratio", "how much a positive result raises the odds", num(lrp) if lrp is not None else "∞"], ["Negative likelihood ratio", "how much a negative result lowers them", num(lrn) if lrn is not None else "–"]],
                     "Note. Wilson 95% intervals.")]
    fig = dict(ci, sensitivity=sens, specificity=spec_, ppv=ppv, npv=npv, lr_pos=lrp, lr_neg=lrn, tp=tp, fp=fp, fn=fn, tn=tn)
    if roc:
        fig.update(auc=roc["auc"], auc_ci=roc["ci"], cut=roc["cut"], p=roc["p"])
        tables.append(_table("Cut-offs", ["Cut-off", "Sensitivity (%)", "Specificity (%)"], [[num(c), num(100 * a, 1), num(100 * b, 1)] for c, a, b in roc["best"]], "Note. The five cut-offs with the highest sensitivity and specificity together (Youden)."))
    return {"test": "accuracy", "name": TESTS["accuracy"], "why": ["A test judged against the truth: how many of those with the condition it finds, and how many of those without it clears."],
            "assumptions": [], "n": n, "warnings": warns, "apa": apa,
            "plain": ["Of every 100 people with the condition, the test finds about %d and misses about %d." % (round(100 * sens), 100 - round(100 * sens)),
                      "Of every 100 without it, it wrongly flags about %d." % (100 - round(100 * spec_))] + (["When it flags someone, it is right about %d times in 100 among people like these." % round(100 * ppv)] if ppv is not None else []),
            "tables": tables, "figures": fig, "spss": SPSS["accuracy"]}


def _roc(v, ill):
    a, b = [x for x, i in zip(v, ill) if i], [x for x, i in zip(v, ill) if not i]
    if len(a) < 5 or len(b) < 5:
        raise AnalysisError("A cut-off needs at least five people with the condition and five without it.")
    r, _t = Z.ranks(a + b)
    m, n = len(a), len(b)
    auc = (math.fsum(r[:m]) - m * (m + 1) / 2.0) / (m * n)
    up = auc >= .5
    if not up:
        a, b, auc = [-x for x in a], [-x for x in b], 1 - auc
    # DeLong, DeLong & Clarke-Pearson (1988), by ranks (Sun & Xu 2014)
    ra, rb, rall = Z.ranks(a)[0], Z.ranks(b)[0], Z.ranks(a + b)[0]
    v10 = [(rall[i] - ra[i]) / n for i in range(m)]
    v01 = [1 - (rall[m + j] - rb[j]) / m for j in range(n)]
    se = math.sqrt(_var(v10) / m + _var(v01) / n)
    if 0 < auc < 1 and se > 0:                                     # the interval on the logit scale stays between 0 and 1
        l, h = math.log(auc / (1 - auc)), Z95 * se / (auc * (1 - auc))
        ci = [1 / (1 + math.exp(-(l - h))), 1 / (1 + math.exp(-(l + h)))]
        p = p_z((auc - .5) / se)
    else:
        ci, p = [auc, auc], (0.0 if auc > .5 else 1.0)
    cuts = []
    for c in sorted(set(a + b)):
        se_, sp = sum(1 for x in a if x >= c) / m, sum(1 for x in b if x < c) / n
        cuts.append((c if up else -c, se_, sp))
    best = sorted(cuts, key=lambda t: -(t[1] + t[2]))
    return {"auc": auc, "ci": ci, "p": p, "up": up, "cut": best[0][0], "best": best[:5]}


# ================================================================ several studies together
def pool(ys, vs, level=.95):
    """random effects: DerSimonian & Laird (1986) for how far the studies differ; the interval of the average by Hartung-Knapp-
    Sidik-Jonkman, never narrower than the plain one (Cochrane Handbook 10.10.4; Jackson et al. 2017)"""
    k = len(ys)
    w = [1.0 / v for v in vs]
    sw = math.fsum(w)
    fixed = math.fsum(a * b for a, b in zip(w, ys)) / sw
    q = math.fsum(a * (y - fixed) ** 2 for a, y in zip(w, ys))
    c = sw - math.fsum(a * a for a in w) / sw
    tau2 = max(0.0, (q - (k - 1)) / c) if c > 0 else 0.0
    ws = [1.0 / (v + tau2) for v in vs]
    s = math.fsum(ws)
    est = math.fsum(a * y for a, y in zip(ws, ys)) / s
    se = math.sqrt(1 / s)
    hk = math.sqrt(math.fsum(a * (y - est) ** 2 for a, y in zip(ws, ys)) / ((k - 1) * s)) if k > 1 else se
    seh = max(se, hk)
    t = t_q(.975, k - 1)
    out = {"k": k, "fixed": fixed, "fixed_se": math.sqrt(1 / sw), "q": q, "df": k - 1, "p_q": float(p_chi2(q, k - 1)), "tau2": tau2, "i2": max(0.0, 100.0 * (q - (k - 1)) / q) if q > 0 else 0.0,
           "est": est, "se": se, "ci": [est - Z95 * se, est + Z95 * se], "p": p_z(est / se), "se_hk": seh, "ci_hk": [est - t * seh, est + t * seh], "p_hk": float(p_t(est / seh, k - 1)), "weights": [100 * a / s for a in ws]}
    if k >= 5:                                                      # where a new study's own result would likely fall (Higgins et al. 2009); from
        # five studies on (Cochrane Handbook 10.10.4: with fewer it "can be very problematic")
        h = t_q(.975, k - 2) * math.sqrt(tau2 + seh * seh)
        out["pi"] = [est - h, est + h]
    return out


MEASURES = {"RR": ("risk ratio", True), "OR": ("odds ratio", True), "RD": ("risk difference", False), "MD": ("mean difference", False),
            "SMD": ("standardised mean difference", False), "COR": ("correlation", False), "EST": ("effect", False)}


def _effects(meas, get, labels):
    out, left = [], []
    for i, lab in enumerate(labels):
        try:
            if meas in ("RR", "OR", "RD"):
                a, b, c, d = (get(k, i) for k in "abcd")
                if min(a, b, c, d) < 0 or a + b <= 0 or c + d <= 0:
                    raise ValueError
                if meas != "RD" and (a + c == 0 or b + d == 0):
                    left.append((lab, "no events in either group, or everyone had one"))
                    continue
                if min(a, b, c, d) == 0 and meas != "RD":
                    a, b, c, d = a + .5, b + .5, c + .5, d + .5
                n1, n2 = a + b, c + d
                if meas == "RR":
                    y, v = math.log((a / n1) / (c / n2)), 1 / a - 1 / n1 + 1 / c - 1 / n2
                elif meas == "OR":
                    y, v = math.log(a * d / (b * c)), 1 / a + 1 / b + 1 / c + 1 / d
                else:
                    y, v = a / n1 - c / n2, a * b / n1 ** 3 + c * d / n2 ** 3
            elif meas in ("MD", "SMD"):
                m1, s1, n1, m2, s2, n2 = (get(k, i) for k in ("m1", "sd1", "n1", "m2", "sd2", "n2"))
                if min(s1, s2) <= 0 or min(n1, n2) < 2:
                    raise ValueError
                if meas == "MD":
                    y, v = m1 - m2, s1 * s1 / n1 + s2 * s2 / n2
                else:                                              # Hedges' g
                    df = n1 + n2 - 2
                    sp = math.sqrt(((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / df)
                    j = 1 - 3 / (4 * df - 1.0)
                    y = j * (m1 - m2) / sp
                    v = 1 / n1 + 1 / n2 + y * y / (2.0 * (n1 + n2))
            elif meas == "COR":
                r, n = get("r", i), get("n", i)
                if not -1 < r < 1 or n < 4:
                    raise ValueError
                y, v = math.atanh(r), 1 / (n - 3)
            else:
                y, s = get("est", i), get("se", i)
                if s <= 0:
                    raise ValueError
                v = s * s
            if v <= 0:
                raise ValueError
            out.append((lab, y, v))
        except (TypeError, ValueError, ZeroDivisionError):
            left.append((lab, "its figures are missing or can’t be right"))
    return out, left


NEEDS = {"RR": "abcd", "OR": "abcd", "RD": "abcd", "MD": ("m1", "sd1", "n1", "m2", "sd2", "n2"), "SMD": ("m1", "sd1", "n1", "m2", "sd2", "n2"), "COR": ("r", "n"), "EST": ("est", "se")}
WHAT = {"a": "how many had the outcome in the first group", "b": "how many did not in the first group", "c": "how many had it in the second group", "d": "how many did not in the second group",
        "m1": "the first group’s mean", "sd1": "its SD", "n1": "its number of people", "m2": "the second group’s mean", "sd2": "its SD", "n2": "its number of people",
        "r": "each study’s correlation", "n": "each study’s number of people", "est": "each study’s result", "se": "its standard error"}


def _meta(spec, cols):
    meas = spec.get("measure") if spec.get("measure") in MEASURES else "RR"
    cs = {k: _need(cols, spec.get(k), WHAT[k]) for k in NEEDS[meas]}
    for k, c in cs.items():
        if c["kind"] != "number" and not c.get("coded"):
            raise AnalysisError("%s has to be a number for every study." % _q(c["label"]))
    lab = cols.get(spec.get("study")) if isinstance(spec.get("study"), str) else None
    n_rows = len(next(iter(cs.values()))["values"])
    named = spec.get("_names") if isinstance(spec.get("_names"), list) and len(spec["_names"]) == n_rows else [None] * n_rows
    labels = [str(lab["values"][i]) if lab and lab["values"][i] is not None else named[i] or "Study %d" % (i + 1) for i in range(n_rows)]

    def get(k, i):
        v = cs[k]["values"][i]
        return float(v) if v is not None else None
    filled = [i for i in range(n_rows) if any(get(k, i) is not None for k in cs)]
    eff, left = _effects(meas, lambda k, i: get(k, filled[i]), [labels[i] for i in filled])
    if len(eff) < 2:
        raise AnalysisError("At least two studies with every figure are needed.")
    r = pool([y for _l, y, _v in eff], [v for _l, _y, v in eff])
    word, logs = MEASURES[meas]
    back = math.exp if logs else (math.tanh if meas == "COR" else (lambda x: x))
    none = 1 if logs else 0
    dp = 2
    show = lambda x: num(back(x), dp) if meas != "COR" else nolead(back(x))
    iv = lambda c: "[%s, %s]" % (show(c[0]), show(c[1]))
    sig = r["p_hk"] < .05
    het = "very different" if r["i2"] >= 75 else "quite different" if r["i2"] >= 50 else "somewhat different" if r["i2"] >= 25 else "much alike"
    apa = "A random-effects meta-analysis of %d studies gave an average %s of %s, 95%% CI %s, %s (Hartung–Knapp). The studies’ results were %s, Q(%d) = %s, %s, I² = %s%%, τ² = %s." % (
        r["k"], word, show(r["est"]), iv(r["ci_hk"]), p_eq(r["p_hk"]), het, r["df"], num(r["q"]), p_eq(r["p_q"]), num(r["i2"], 1), num(r["tau2"], 3))
    if r.get("pi"):
        apa += " The 95%% prediction interval was %s." % iv(r["pi"])
    plain = ["Put together, the studies’ average %s is %s, likely between %s and %s%s." % (word, show(r["est"]), show(r["ci_hk"][0]), show(r["ci_hk"][1]), "" if sig else ", which includes no effect (%s)" % none),
             "Their results are %s (I² = %s%%)." % (het, num(r["i2"], 0))]
    if logs:
        plain.insert(1, "That is: the %s in the first group %s about %s times that in the second." % ("risk" if meas == "RR" else "odds", "are" if meas == "OR" else "is", show(r["est"])))
    if r.get("pi"):
        crosses = r["pi"][0] < 0 < r["pi"][1]
        plain.append("In a new place or group, the result could be anywhere from %s to %s%s." % (show(r["pi"][0]), show(r["pi"][1]), ", so it may go one way in some places and the other way in others" if crosses and sig else ""))
    warns = []
    if left:
        warns.append("Left out: %s." % "; ".join("%s (%s)" % (_q(a), b) for a, b in left[:6]))
    if r["k"] < 5:
        warns.append("With only %d studies, how far they differ can’t be measured well, and neither can the average." % r["k"])
    if r["i2"] >= 50:
        warns.append("The studies differ more than chance explains. Look for why (who took part, how it was done) before you rely on one average.")
    egg = None
    if r["k"] >= 10:                                                # Egger et al. (1997); with fewer than ten the test can't tell (Sterne et al. 2011)
        xs, ys = [[1 / math.sqrt(v)] for _l, _y, v in eff], [y / math.sqrt(v) for _l, y, v in eff]
        try:
            m = Z.ols(ys, xs, ["precision"])
            egg = {"b": m["coefs"][0]["B"], "p": m["coefs"][0]["p"]}
            if egg["p"] is not None and egg["p"] < .10:
                warns.append("Small studies gave larger results than big ones (Egger’s test, %s). Studies that found nothing may never have been published, so the average may be too large." % p_eq(egg["p"]))
        except AnalysisError:
            pass
    else:
        warns.append("With fewer than ten studies, there is no good test of whether some that found nothing were never published.")
    warns.append("This adds the figures up. It can’t tell whether each study was done well: judge that yourself (for example with RoB 2 or a JBI checklist) and say so.")
    rows = [[l, show(y), iv([y - Z95 * math.sqrt(v), y + Z95 * math.sqrt(v)]), num(w, 1)] for (l, y, v), w in zip(eff, r["weights"])]
    rows.append(["All together (random effects)", show(r["est"]), iv(r["ci_hk"]), "100.0"])
    return {"test": "meta", "name": TESTS["meta"], "why": ["Several studies of one question: a meta-analysis weighs each by how exact it is, and shows how far they disagree."],
            "assumptions": [{"name": "Do the studies agree? (I²)", "result": "%s%%: %s" % (num(r["i2"], 0), het), "ok": r["i2"] < 50}], "n": r["k"], "warnings": warns, "apa": apa, "plain": plain,
            "tables": [_table("Studies put together (%s)" % word, ["Study", _cap(word), "95% CI", "Weight (%)"], rows,
                              "Note. DerSimonian–Laird random effects; Hartung–Knapp interval%s." % ("; Fisher’s z behind the scenes" if meas == "COR" else ""))],
            "charts": [{"kind": "forest", "label": _cap(word), "none": none, "log": logs, "rows": [{"label": l, "est": back(y), "lo": back(y - Z95 * math.sqrt(v)), "hi": back(y + Z95 * math.sqrt(v)), "w": w}
                                                                                                 for (l, y, v), w in zip(eff, r["weights"])], "all": {"est": back(r["est"]), "lo": back(r["ci_hk"][0]), "hi": back(r["ci_hk"][1])}}],
            "figures": dict({k: r[k] for k in ("k", "q", "df", "p_q", "tau2", "i2", "est", "se", "ci", "ci_hk", "p_hk", "fixed")}, p=r["p_hk"], pi=r.get("pi"), egger=egg, shown=back(r["est"]), measure=meas), "spss": SPSS["meta"]}


# ================================================================ how long until
def km(times, events):
    """[(time, at risk, events, share still free of it)] and the median"""
    s, out, var = 1.0, [], 0.0
    for t in sorted(set(times)):
        d = sum(1 for a, e in zip(times, events) if a == t and e)
        n = sum(1 for a in times if a >= t)
        if d:
            s *= 1 - d / float(n)
            var += d / float(n * (n - d)) if n > d else 0.0
            out.append((t, n, d, s, var))
    med = next((t for t, _n, _d, s_, _v in out if s_ <= .5 + 1e-12), None)
    return out, med


def _survival(spec, cols):
    t = _need(cols, spec.get("time"), "how long each person was followed (a number)")
    e = _need(cols, spec.get("event_col"), "whether it happened (yes or no)")
    g = cols.get(spec.get("group")) if isinstance(spec.get("group"), str) else None
    if t["kind"] != "number":
        raise AnalysisError("%s has to be a number (days, weeks, months)." % _q(t["label"]))
    e = Z.as_category(e)
    if e["kind"] != "category":
        raise AnalysisError("Whether it happened needs two answers (for example Yes and No).")
    cs = [t, e] + ([Z.as_category(g)] if g else [])
    if g and cs[2]["kind"] != "category":
        raise AnalysisError("%s is a number, not groups." % _q(g["label"]))
    keep, vals = _pairs(*cs)
    tv, ec = [float(x) for x in vals[0]], [c for c in e["cats"] if c in set(vals[1])]
    if len(keep) < 5:
        raise AnalysisError("Fewer than five people have every answer.")
    if min(tv) < 0:
        raise AnalysisError("%s has a time below 0. Correct it in your file." % _q(t["label"]))
    if len(ec) > 2:
        raise AnalysisError("Whether it happened needs two answers; %s has %d." % (_q(e["label"]), len(ec)))
    event = _pick(ec, spec.get("event"), ("dead", "died", "event", "relapsed", "true"))
    if spec.get("event") not in ec and len(ec) == 1 and A._YESNO.get(A._norm(ec[0])) == 1:
        raise AnalysisError("It happened to no one, so there is no time to work out.")
    ev = [v == event for v in vals[1]]
    names = [c for c in cs[2]["cats"] if c in set(vals[2])] if g else ["Everyone"]
    gv = vals[2] if g else ["Everyone"] * len(tv)
    if len(names) > 6:
        raise AnalysisError("%s has more than six groups. Join some of them first." % _q(g["label"]))
    curves, meds = {}, {}
    for nm in names:
        curves[nm], meds[nm] = km([a for a, b in zip(tv, gv) if b == nm], [a for a, b in zip(ev, gv) if b == nm])
    lr = None
    if len(names) > 1:
        k = len(names)
        O, E, V = [0.0] * k, [0.0] * k, [[0.0] * k for _ in range(k)]
        for tt in sorted({a for a, x in zip(tv, ev) if x}):
            nj = [sum(1 for a, b in zip(tv, gv) if a >= tt and b == nm) for nm in names]
            dj = [sum(1 for a, b, x in zip(tv, gv, ev) if a == tt and b == nm and x) for nm in names]
            n, d = float(sum(nj)), sum(dj)
            for i in range(k):
                O[i] += dj[i]
                E[i] += d * nj[i] / n
                for j in range(k):
                    if n > 1:
                        V[i][j] += d * (n - d) / (n - 1) * (nj[i] / n) * ((i == j) - nj[j] / n)
        m = k - 1
        sol = Z._solve([r[:m] for r in V[:m]], [O[i] - E[i] for i in range(m)])
        if sol:
            chi = math.fsum(a * (O[i] - E[i]) for i, a in enumerate(sol[0]))
            lr = {"chi2": chi, "df": m, "p": float(p_chi2(chi, m)), "O": O, "E": E}
            if k == 2 and E[0] > 0 and E[1] > 0 and O[1] > 0 and O[0] > 0:
                hr = (O[0] / E[0]) / (O[1] / E[1])
                se = math.sqrt(1 / E[0] + 1 / E[1])
                lr["hr"], lr["hr_ci"] = hr, [hr * math.exp(-Z95 * se), hr * math.exp(Z95 * se)]
    tm = lambda x: "%g" % round(x, 2)
    md = lambda nm: tm(meds[nm]) if meds[nm] is not None else "not reached"
    unit = _lowl(t["label"])
    happened = "%s answering %s" % (_lowl(e["label"]), _q(event)) if A._YESNO.get(A._norm(event)) is None else _lowl(e["label"])
    if lr:
        apa = "Kaplan–Meier curves were compared with the log-rank test. The median %s was %s. The curves %s, χ²(%d) = %s, %s." % (
            unit, A._join(["%s for %s" % (md(nm), _q(nm)) for nm in names]), "differed significantly" if lr["p"] < .05 else "did not differ significantly", lr["df"], num(lr["chi2"]), p_eq(lr["p"]))
    else:
        apa = "The median %s (Kaplan–Meier) was %s; %d of %d people had the event." % (unit, md(names[0]), sum(ev), len(ev))
    plain = ["Half of %s had the event by %s (%s)." % ("the %s group" % _q(nm) if g else "the people", tm(meds[nm]), unit) if meds[nm] is not None else
             "Fewer than half of %s had the event while they were followed, so there is no middle time to give." % ("the %s group" % _q(nm) if g else "the people") for nm in names[:4]]
    if lr:
        plain.append(("If the groups were really alike, curves this far apart would come up %s (%s)." % (Z.chance_of(lr["p"]), p_eq(lr["p"]))) if lr["p"] < .05 else "The gap between the curves can’t be told apart from chance (%s)." % p_eq(lr["p"]))
    few = sum(ev)
    warns = ["Only %d people had the event; with fewer than about 10 for each group the result is rough." % few] if few < 10 * len(names) else []
    warns.append("People who left early or were still waiting are counted up to when they were last seen. This is right only if they were not more (or less) likely than the rest to have it afterwards.")
    tab = [[nm, sum(1 for b in gv if b == nm), sum(1 for b, x in zip(gv, ev) if b == nm and x), sum(1 for b, x in zip(gv, ev) if b == nm and not x), md(nm)] for nm in names]
    tables = [_table("Time until %s" % happened, ["Group", "n", "Had it", "Still waiting or lost", "Median time"], tab, "Note. Kaplan–Meier estimates.%s" % (" Log-rank χ²(%d) = %s, %s." % (lr["df"], num(lr["chi2"]), p_eq(lr["p"])) if lr else ""))]
    if lr and lr.get("hr"):
        tables[0]["note"] += " Hazard ratio (%s against %s) = %s, 95%% CI [%s, %s] (Peto-type estimate)." % (names[0], names[1], num(lr["hr"]), num(lr["hr_ci"][0]), num(lr["hr_ci"][1]))
    return {"test": "survival", "name": TESTS["survival"], "why": ["Time until something happens, when some people are still waiting at the end: Kaplan–Meier curves use everyone, and the log-rank test compares groups."],
            "assumptions": [], "n": len(keep), "warnings": warns, "apa": apa, "plain": plain, "tables": tables,
            "charts": [{"kind": "steps", "label": t["label"], "lines": [{"label": nm, "points": [[0, 1.0]] + [[a, s] for a, _n, _d, s, _v in curves[nm]], "end": max(a for a, b in zip(tv, gv) if b == nm)} for nm in names]}],
            "figures": {"chi2": lr["chi2"] if lr else None, "df": lr["df"] if lr else None, "p": lr["p"] if lr else None, "medians": meds, "hr": lr.get("hr") if lr else None, "hr_ci": lr.get("hr_ci") if lr else None}, "spss": SPSS["survival"]}


TESTS = {"icc": "Intraclass correlation (agreement of scores)", "fleiss": "Fleiss’ kappa", "tost": "Equivalence test (two one-sided t-tests)", "ancova": "Analysis of covariance (ANCOVA)",
         "accuracy": "Accuracy of a screening test", "meta": "Meta-analysis (random effects)", "survival": "Kaplan–Meier and log-rank test"}
SPSS = {
    "icc": ["Analyze → Scale → Reliability Analysis", "Items: the raters; Statistics: Intraclass correlation coefficient", "Model: Two-Way Random; Type: Absolute Agreement; read “Single Measures”"],
    "fleiss": ["Analyze → Scale → Reliability Analysis (version 26 or later)", "Ratings: the raters; Statistics: Display agreement on individual categories is optional"],
    "tost": ["Analyze → Compare Means → Independent-Samples T Test", "Options: Confidence Interval 90%", "The groups are equivalent when the whole interval lies within your margin"],
    "ancova": ["Analyze → General Linear Model → Univariate", "Dependent Variable: the outcome; Fixed Factor: the groups; Covariate(s): what is held equal", "Options: Estimates of effect size; EM Means: the groups, Compare main effects, Bonferroni"],
    "accuracy": ["Analyze → Descriptive Statistics → Crosstabs (test by truth, with row and column percentages)", "For a score: Analyze → Classify → ROC Curve"],
    "meta": ["Analyze → Meta Analysis (version 28 or later)", "Choose Binary Outcomes, Continuous Outcomes or Pre-Calculated Effect Size", "Criteria: random effects, DerSimonian-Laird, Knapp-Hartung"],
    "survival": ["Analyze → Survival → Kaplan-Meier", "Time; Status: the event (Define Event); Factor: the groups", "Compare Factor: Log rank; Options: Survival plots"],
}
AIMS = {"raters": _raters, "equivalent": _equivalent, "ancova": _ancova, "accuracy": _accuracy, "meta": _meta, "survival": _survival}


def register():
    Z.TESTS.update(TESTS)
    Z.SPSS.update(SPSS)
    Z.AIMS.update(AIMS)


register()
