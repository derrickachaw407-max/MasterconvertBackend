"""Every statistical test of "Analyse my data" held to published or certified answers, and to counting every arrangement
where the sample is small. Run: python tests/truth/test_stats11.py (needs numpy only; no database)."""
import itertools
import math
import random

import numpy as np

from kit import end, near, ok, says, tool, close
import data as D
import analyze80 as Z
import analyze90 as N
try:
    import analyze11                     # (not in the server before 11)
except ImportError:
    pass


def rows_of(**cols):
    """columns of numbers or words as a file's headers and rows"""
    names = list(cols)
    n = max(len(v) for v in cols.values())
    return [k.replace("_", " ") for k in names], [["" if i >= len(cols[k]) or cols[k][i] is None else str(cols[k][i]) for k in names] for i in range(n)]


def two(a, b, na="First", nb="Second"):
    return ["Group", "Test score"], [[na, str(x)] for x in a] + [[nb, str(x)] for x in b]


def run(spec, h, r):
    return Z.run(spec, h, r)


# ================================================================ distributions
tool("Statistics: probabilities")
from stats66 import p_t, p_f, p_chi2, p_z
for t, df, p in ((2.228138851964939, 10, .05), (12.706204736432095, 1, .05), (1.959963984540054, 1e7, .05), (3.169272667175838, 10, .01)):
    near("t = %.3f on %g df" % (t, df), p_t(t, df), p, 1e-6)
for f, a, b, p in ((4.9646027437307145, 1, 10, .05), (3.4928284767356336, 2, 20, .05), (161.44763879758855, 1, 1, .05)):
    near("F = %.3f on %d and %d df" % (f, a, b), p_f(f, a, b), p, 1e-6)
for x, df, p in ((3.841458820694124, 1, .05), (18.307038053275146, 10, .05), (124.34211340400407, 100, .05)):
    near("chi-square = %.3f on %d df" % (x, df), p_chi2(x, df), p, 1e-6)
near("z = 2.576", p_z(2.5758293035489004), .01, 1e-6)
near("the studentized range's 5% point (3 means, 27 df: tables give 3.51)", Z.qtukey(.95, 3, 27), 3.506426, 1e-5)

# ================================================================ comparing two groups
tool("Statistics: two groups")
t = Z.t_independent(D.SLEEP_1, D.SLEEP_2)
near("Student's sleep data: pooled t = -1.8608", t["pooled"]["t"], -1.860813, 1e-5)
near("  its p = .07919", t["pooled"]["p"], .07918671, 1e-5)
near("  Welch's df = 17.776", t["welch"]["df"], 17.77647, 1e-5)
near("  Welch's p = .07939", t["welch"]["p"], .07939414, 1e-5)
near("  the 95% interval's lower end -3.3655", t["welch"]["ci"][0], -3.3654832, 1e-5)
sw = Z.shapiro(D.MPG)
near("Shapiro-Wilk of 32 cars' miles per gallon: W = .94756", sw[0], .9475647, 1e-5)
near("  its p = .1229", sw[1], .1228814, 1e-3)


def exact_u(a, b):
    """two-sided exact p by counting every way to share the values between the groups (ties and all)"""
    allv = list(a) + list(b)
    r, _ = Z.ranks(allv)
    m = len(a)
    e = m * (len(allv) + 1) / 2.0
    seen = abs(sum(r[:m]) - e)
    hit = tot = 0
    for c in itertools.combinations(range(len(allv)), m):
        tot += 1
        hit += abs(sum(r[i] for i in c) - e) >= seen - 1e-9
    return hit / tot


def said_p(res):
    return res["figures"].get("p")


for name, a, b in (("three against three, fully apart (exact p = .10)", [1, 2, 3], [10, 11, 55]),
                   ("Hollander & Wolfe's permeability data (exact p = .2544)", D.PERM_A, D.PERM_B),
                   ("five against four with ties", [1, 2, 2, 3, 3], [3, 4, 4, 5]),
                   ("six against six with many ties", [1, 1, 2, 2, 2, 3], [2, 3, 3, 3, 4, 4])):
    want = exact_u(a, b)

    def one(a=a, b=b, want=want):
        h, r = two(a, b)
        res = run({"aim": "compare", "y": "v2", "group": "v1", "test": "mann_whitney", "as_number": ["v2"]}, h, r)
        return close(said_p(res), want, 1e-6), "said p = %r, counted p = %r" % (said_p(res), want)
    says("Mann-Whitney, " + name, one)


def no_false_alarm():
    h, r = two([1, 2, 3], [10, 11, 55])
    res = run({"aim": "compare", "y": "v2", "group": "v1", "test": "mann_whitney"}, h, r)
    return "significantly higher" not in res["apa"], res["apa"]


says("three people against three can never be called significant at .05 by ranks", no_false_alarm)


def not_the_same():
    h, r = two([50, 60, 70, 80, 65], [65, 75, 90, 95, 72])
    res = run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)
    txt = " ".join(res["plain"]) + " " + res["apa"]
    bad = [w for w in ("much the same", "The small difference") if w in txt]
    return not bad, "d = 1.21 in 10 people, and it says: %s" % bad


says("a large difference in a few people is not called 'much the same'", not_the_same)


def d_ci():
    h, r = two(D.SLEEP_1, D.SLEEP_2)
    res = run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)
    lo, hi = res["figures"]["d_ci"]
    # independent: the noncentral t by numeric integration, inverted
    n1 = n2 = 10
    tt = res["figures"]["t"]
    k = math.sqrt(1 / n1 + 1 / n2)
    return close(nct_cdf(tt, 18, lo / k), .975, 2e-3) and close(nct_cdf(tt, 18, hi / k), .025, 2e-2), (lo, hi)


def nct_cdf(t, df, nc):
    """P(T <= t) of the noncentral t, by integrating over the chi distribution"""
    v = np.linspace(1e-9, df + 14 * math.sqrt(2 * df) + 40, 200001)
    logf = (df / 2 - 1) * np.log(v) - v / 2 - math.lgamma(df / 2) - (df / 2) * math.log(2)
    z = t * np.sqrt(v / df) - nc
    phi = np.array([0.5 * math.erfc(-x / math.sqrt(2)) for x in z[::200]])
    zz = np.interp(np.arange(len(z)), np.arange(len(z))[::200], phi)
    return float(np.trapezoid(np.exp(logf) * zz, v))


says("Cohen's d comes with its 95% interval (noncentral t)", d_ci)

# ================================================================ the same people twice
tool("Statistics: before and after")
t = Z.t_paired(D.SLEEP_1, D.SLEEP_2)
near("Student's sleep data, paired: t = -4.0621", t["t"], -4.062128, 1e-5)
near("  its p = .002833", t["p"], .00283289, 1e-5)


def exact_w(a, b):
    d = [y - x for x, y in zip(a, b) if y != x]
    r, _ = Z.ranks([abs(x) for x in d])
    e = sum(r) / 2
    seen = abs(sum(ri for ri, x in zip(r, d) if x > 0) - e)
    hit = sum(1 for s in itertools.product((0, 1), repeat=len(d)) if abs(sum(ri for ri, k in zip(r, s) if k) - e) >= seen - 1e-9)
    return hit / 2 ** len(d)


for name, a, b in (("five people, all up (exact p = .0625)", [10, 12, 9, 15, 11], [11, 14, 12.5, 19.2, 30]),
                   ("Hollander & Wolfe's depression scores (exact p = .0391)", D.HAMILTON_1, D.HAMILTON_2),
                   ("eight people with ties", [3, 4, 5, 2, 4, 5, 1, 3], [4, 4, 4, 4, 5, 3, 3, 4])):
    want = exact_w(a, b)

    def one(a=a, b=b, want=want):
        h, r = rows_of(Score_before=a, Score_after=b)
        res = run({"aim": "change", "times": ["v1", "v2"], "test": "wilcoxon", "as_number": ["v1", "v2"]}, h, r)
        return close(said_p(res), want, 1e-6), "said p = %r, counted p = %r" % (said_p(res), want)
    says("Wilcoxon, " + name, one)
near("McNemar, exact: 10 changed one way and 2 the other (p = .0386)", Z.mcnemar(["y"] * 12 + ["n"] * 8, ["n"] * 10 + ["y"] * 2 + ["n"] * 6 + ["y"] * 2, "y")["p"],
     .5 * 0 + 2 * sum(math.comb(12, i) for i in range(3)) / 2 ** 12, 1e-9)

# ================================================================ three or more groups
tool("Statistics: three or more groups")
g = list(D.PLANT.values())
an = Z.anova_oneway(g)
near("PlantGrowth: F(2, 27) = 4.846", an["F"], 4.846088, 1e-5)
near("  its p = .01591", an["p"], .01590996, 1e-5)
ph = {(r["a"], r["b"]): r["p"] for r in Z.posthoc(g, list(D.PLANT))}
near("  Tukey: trt1 and ctrl p = .3909", ph[("ctrl", "trt1")], .3908711, 1e-4)
near("  Tukey: trt2 and ctrl p = .1980", ph[("ctrl", "trt2")], .1979960, 1e-4)
near("  Tukey: trt2 and trt1 p = .0120", ph[("trt1", "trt2")], .0120064, 1e-3)
kw = Z.kruskal(g)
near("PlantGrowth, Kruskal-Wallis: H = 7.9882", kw["H"], 7.988229, 1e-5)
near("  its p = .01842", kw["p"], .01842376, 1e-5)
# NIST StRD "SmLs01": 9 groups of 21, F = 21 exactly (certified); the hard version adds a million to every value
base = [[1.4], [1.3], [1.5], [1.3], [1.5], [1.3], [1.5], [1.3], [1.5]]
sm = [[1 + .1 * (i + 1) + b for b in [.4] * 0 + [(.1 if k % 2 else -.1) if k else 0 for k in range(21)]] for i in range(9)]


def f_np(gs):
    allv = np.concatenate([np.array(x, dtype=np.longdouble) for x in gs])
    m = allv.mean()
    b = sum(len(x) * (np.mean(np.array(x, dtype=np.longdouble)) - m) ** 2 for x in gs)
    w = sum(((np.array(x, dtype=np.longdouble) - np.mean(np.array(x, dtype=np.longdouble))) ** 2).sum() for x in gs)
    return float((b / (len(gs) - 1)) / (w / (len(allv) - len(gs))))


near("nine groups with a million added to every value (a NIST-style precision trap)", Z.anova_oneway([[x + 1e6 for x in gg] for gg in sm])["F"], f_np(sm), 1e-7)


def exact_kw(gs):
    allv = [x for gg in gs for x in gg]
    r, _ = Z.ranks(allv)
    ns = [len(gg) for gg in gs]
    stat = lambda parts: sum(sum(r[i] for i in p) ** 2 / len(p) for p in parts)
    idx, parts, pos = list(range(len(allv))), [], 0
    for n in ns:
        parts.append(tuple(range(pos, pos + n)))
        pos += n
    seen, hit, tot = stat(parts), 0, 0
    for a in itertools.combinations(idx, ns[0]):
        rest = [i for i in idx if i not in a]
        for b in itertools.combinations(rest, ns[1]):
            c = tuple(i for i in rest if i not in b)
            tot += 1
            hit += stat((a, b, c)) >= seen - 1e-9
    return hit / tot


def kw_small():
    gs = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    want = exact_kw(gs)
    h, r = ["Group", "Test score"], [[n, str(x)] for n, gg in zip("ABC", gs) for x in gg]
    res = run({"aim": "compare", "y": "v2", "group": "v1", "test": "kruskal", "as_number": ["v2"]}, h, r)
    return close(said_p(res), want, 1e-6), "said %r, counted %r" % (said_p(res), want)


says("Kruskal-Wallis with three people a group: every arrangement counted", kw_small)

# ================================================================ three or more times
tool("Statistics: three or more times")
fr = Z.friedman(D.ROUNDING)
near("Hollander & Wolfe's base-running data: Friedman = 11.143", fr["chi2"], 11.14286, 1e-5)
near("  its p = .003805", fr["p"], .00380504, 1e-4)
X = np.array(D.ROUNDING)
ra = Z.rm_anova(D.ROUNDING)
n, k = X.shape
ssc = n * ((X.mean(0) - X.mean()) ** 2).sum()
sse = ((X - X.mean(0) - X.mean(1, keepdims=True) + X.mean()) ** 2).sum()
near("  repeated-measures ANOVA F (numpy)", ra["F"], (ssc / (k - 1)) / (sse / ((n - 1) * (k - 1))), 1e-8)


def exact_fr(rows):
    rk = [Z.ranks(r)[0] for r in rows]
    k = len(rows[0])
    stat = lambda rs: sum(sum(r[j] for r in rs) ** 2 for j in range(k))
    seen, hit, tot = stat(rk), 0, 0
    for ps in itertools.product(*[list(itertools.permutations(r)) for r in rk[1:]]):
        tot += 1
        hit += stat([rk[0]] + list(ps)) >= seen - 1e-9
    return hit / tot


def fr_small():
    rows = [[1, 2, 3], [2, 3, 4], [1, 3, 5], [2, 4, 5]]
    want = exact_fr(rows)
    h, r = rows_of(**{"Score_time_%d" % (j + 1): [x[j] for x in rows] for j in range(3)})
    res = run({"aim": "change", "times": ["v1", "v2", "v3"], "test": "friedman", "as_number": ["v1", "v2", "v3"]}, h, r)
    return close(said_p(res), want, 1e-6), "said %r, counted %r" % (said_p(res), want)


says("Friedman with four people: every arrangement counted (p = .0046, not .018)", fr_small)


def rm_switch():
    R = random.Random(3)
    rows = [[R.choice([1, 1, 1, 2, 60]), R.choice([1, 1, 2, 2, 80]), R.choice([1, 2, 2, 3, 90])] for _ in range(9)]
    h, r = rows_of(**{"Score_week_%d" % (j + 1): [x[j] for x in rows] for j in range(3)})
    res = run({"aim": "change", "times": ["v1", "v2", "v3"], "as_number": ["v1", "v2", "v3"]}, h, r)
    return res["test"] == "friedman", "used %s and checked %s" % (res["test"], [a["name"] for a in res["assumptions"]])


says("nine people, far from normal: the Friedman test is used, as the app says it does", rm_switch)


def rm_follow():
    h, r = rows_of(**{"Time_%d" % (j + 1): [x[j] for x in D.ROUNDING] for j in range(3)})
    res = run({"aim": "change", "times": ["v1", "v2", "v3"]}, h, r)
    return bool(res.get("posthoc")) and len(res["posthoc"]) == 3, "no comparison of the times two by two"


says("a difference across three times is followed by which times differ", rm_follow)

# ================================================================ counts
tool("Statistics: counts and shares")
ch = Z.chi2_independence([[762, 327, 468], [484, 239, 477]])       # Agresti (2007) p. 39, R's chisq.test help: 30.07, df 2, p = 2.954e-07
near("Agresti's party and gender table: chi-square = 30.07", ch["chi2"], 30.07015, 1e-5)
near("  its p = 2.954e-07", ch["p"], 2.953589e-07, 1e-4)
near("Fisher's lady tasting tea: p = .4857", Z.chi2_independence([[3, 1], [1, 3]])["fisher_p"], .4857142857, 1e-8)


def gof_unseen():
    h, r = ["Colour chosen"], [["Red"]] * 20 + [["Blue"]] * 22
    res = run({"aim": "fit", "y": "v1", "expected": {"Red": 1, "Blue": 1, "Green": 1}}, h, r)
    want = (20 - 14) ** 2 / 14 + (22 - 14) ** 2 / 14 + 14
    return close(res["figures"]["chi2"], want, 1e-6) and res["figures"]["df"] == 2, "chi-square %.2f on %s df, p = %.3f; right: %.2f on 2 df, p < .001" % (
        res["figures"]["chi2"], res["figures"]["df"], res["figures"]["p"], want)


says("goodness of fit when an expected answer was chosen by nobody", gof_unseen)
LIK = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]


def rated():
    R = random.Random(5)
    return ["Sex", "I enjoy reading"], [[R.choice(["Male", "Female"]), R.choice(LIK)] for _ in range(120)]


def gof_rating():
    h, r = rated()
    res = run({"aim": "fit", "y": "v2"}, h, r)
    c = [sum(1 for x in r if x[1] == lv) for lv in LIK]
    return close(res["figures"]["chi2"], sum((x - 24) ** 2 / 24 for x in c), 1e-9), res["figures"]


def chi_rating():
    h, r = rated()
    res = run({"aim": "associate", "y": "v2", "x": ["v1"]}, h, r)
    C = np.array([[sum(1 for x in r if x[0] == s and x[1] == lv) for lv in LIK] for s in ("Male", "Female")], float)
    E = C.sum(1, keepdims=True) * C.sum(0, keepdims=True) / C.sum()
    return close(res["results"][0]["chi2"], float(((C - E) ** 2 / E).sum()), 1e-9), res["results"][0]["chi2"]


says("goodness of fit on a rating question", gof_rating)
says("a chi-square test with a rating as the outcome", chi_rating)


def job():
    inc = ["Under 15", "15 to 25", "25 to 40", "Over 40"]
    sat = ["Very dissatisfied", "A little dissatisfied", "Moderately satisfied", "Very pleased"]
    rows = [[inc[i], sat[j]] for i in range(4) for j in range(4) for _ in range(D.JOB[i][j])]
    res = run({"aim": "associate", "y": "v2", "x": ["v1"]}, ["Income", "Job rating"], rows)
    r0 = res["results"][0]
    return r0["test"] == "fisher" and abs(r0["p"] - .7827) < .015, "%s, p = %.4f" % (r0["test"], r0["p"])


says("Agresti's job satisfaction table (small counts, 4 by 4): Fisher-Freeman-Halton p = .7827", job)


def holm():
    R = random.Random(11)
    h = ["Uses the library"] + ["Trait %d" % i for i in range(1, 13)]
    rows = [[R.choice(["Yes", "No"])] + [R.choice(["High", "Low"]) for _ in range(12)] for _ in range(80)]
    res = run({"aim": "associate", "y": "v1", "x": ["v%d" % i for i in range(2, 14)]}, h, rows)
    ps = sorted(x["p"] for x in res["results"])
    adj, run_ = [], 0
    for i, p in enumerate(ps):
        run_ = max(run_, min(1.0, p * (len(ps) - i)))
        adj.append(run_)
    got = sorted(x["p_holm"] for x in res["results"])
    return all(close(a, b, 1e-9) for a, b in zip(got, adj)), "12 tests in one table and nothing says that one in twenty comes up by chance"


says("twelve tests in one table: each p is also given corrected for the number of tests (Holm)", holm)

# ================================================================ relationships
tool("Statistics: relationships")
c = Z.correlation(D.MPG, D.WT)
near("cars' weight and miles per gallon: r = -.8677", c["r"], -.8676594, 1e-6)
near("  the 95% interval's lower end -.9338", c["ci"][0], -.9338264, 1e-5)


def exact_rho(x, y, how):
    f = (lambda a, b: Z.pearson(Z.ranks(a)[0], Z.ranks(b)[0])) if how == "spearman" else (lambda a, b: Z.kendall_tau_b(a, b)["r"])
    seen, hit, tot = abs(f(x, y)), 0, 0
    for p in itertools.permutations(y):
        tot += 1
        hit += abs(f(x, p)) >= seen - 1e-9
    return hit / tot


def small_rel(x, y, how, want):
    h, r = rows_of(Study_score=x, Test_score=y)
    res = run({"aim": "relate", "y": "v1", "x": ["v2"], "test": how, "as_number": ["v1", "v2"]}, h, r)
    p = res["figures"]["pairs"][0]["p"]
    return close(p, want, 2e-3), "said %r, right %r" % (p, want)


says("Spearman, four people in perfect order (exact p = .0833, never 'p < .001')", lambda: small_rel([1.5, 2.5, 3.5, 4.5], [10, 20, 50, 90], "spearman", 1 / 12))
says("Kendall, four people in perfect order (exact p = .0833)", lambda: small_rel([1.5, 2.5, 3.5, 4.5], [10, 20, 50, 90], "kendall", 1 / 12))
says("Spearman, seven people", lambda: small_rel(D.TUNA_L[:7], D.TUNA_P[:7], "spearman", exact_rho(D.TUNA_L[:7], D.TUNA_P[:7], "spearman")))
says("Kendall, Hollander & Wolfe's tuna data (exact p = .1194)", lambda: small_rel(D.TUNA_L, D.TUNA_P, "kendall", .1194))
says("Spearman, the same data (exact p = .0968)", lambda: small_rel(D.TUNA_L, D.TUNA_P, "spearman", .0968))

# ================================================================ regression
tool("Statistics: regression")
m = Z.ols([float(v) for v in D.LONGLEY_Y], [list(map(float, r)) for r in D.LONGLEY_X], ["x%d" % i for i in range(1, 7)])
for i, want in enumerate(D.LONGLEY_B):
    near("NIST's Longley regression, coefficient %d" % i, m["coefs"][i]["B"], want, 1e-6)
near("  R squared .995479004577296", m["r2"], .995479004577296, 1e-9)
near("  F = 330.285339234588", m["F"], 330.285339234588, 1e-6)
m = Z.ols(D.MPG, list(zip(D.WT, D.HP)), ["wt", "hp"])
near("cars: miles per gallon by weight and power, B(weight) = -3.87783", m["coefs"][1]["B"], -3.877831, 1e-6)
near("  R squared .8268", m["r2"], .8267855, 1e-6)
lo = Z.logit(D.AM, [[w] for w in D.WT], ["wt"])
near("cars: gearbox by weight, logistic B = -4.024", lo["coefs"][1]["B"], -4.023970, 1e-5)
near("  its standard error 1.436", lo["coefs"][1]["se"], 1.436416, 1e-4)


def spread():
    R = random.Random(4)
    x = [i / 4 for i in range(1, 81)]
    y = [3 + .5 * v + R.gauss(0, .15 * v) for v in x]
    h, r = rows_of(Hours_of_study=["%.2f" % v for v in x], Test_score=["%.4f" % v for v in y])
    res = run({"aim": "predict", "y": "v2", "x": ["v1"]}, h, r)
    a = [q for q in res["assumptions"] if "spread" in q["name"].lower() or "breusch" in q["name"].lower()]
    if not a or a[0]["ok"]:
        return False, "the residuals fan out and nothing checks it: %s" % [q["name"] for q in res["assumptions"]]
    # HC3 standard errors, by numpy
    X = np.column_stack([np.ones(80), [float("%.2f" % v) for v in x]])
    Y = np.array([float("%.4f" % v) for v in y])
    XI = np.linalg.inv(X.T @ X)
    e = Y - X @ XI @ X.T @ Y
    hh = np.einsum("ij,jk,ik->i", X, XI, X)
    V = XI @ (X.T * (e ** 2 / (1 - hh) ** 2)) @ X @ XI
    return close(res["figures"]["coefs"][1].get("se_robust"), math.sqrt(V[1, 1]), 1e-6), "no robust standard error"


says("a regression whose errors fan out is caught, with standard errors that allow for it (HC3)", spread)

# ================================================================ scales and raters
tool("Statistics: scales and raters")
A = np.array([[4, 5, 4, 4], [3, 3, 2, 3], [5, 5, 5, 4], [2, 3, 2, 2], [4, 4, 5, 5], [1, 2, 1, 2], [3, 4, 3, 3], [5, 4, 5, 5]], float)
ca = Z.cronbach([list(A[:, j]) for j in range(4)])
near("Cronbach's alpha (numpy)", ca["alpha"], 4 / 3 * (1 - A.var(0, ddof=1).sum() / A.sum(1).var(ddof=1)), 1e-9)
kp = N.kappa(["y"] * 25 + ["n"] * 25, ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15)
near("Cohen's kappa, the usual worked example (.40)", kp["kappa"], .4, 1e-9)


def alpha_ci():
    h, r = rows_of(**{"Item_%d_score" % (j + 1): ["%.1f" % x for x in A[:, j]] for j in range(4)})
    res = run({"aim": "reliability", "items": ["v1", "v2", "v3", "v4"], "as_number": ["v1", "v2", "v3", "v4"]}, h, r)
    lo, hi = res["figures"]["alpha_ci"]
    a = res["figures"]["alpha"]
    # Feldt (1965): (1 - alpha) / (1 - population alpha) is F on (n - 1)(k - 1) and n - 1 df
    f1 = (1 - a) / (1 - lo)
    f2 = (1 - a) / (1 - hi)
    return close(p_f(1 / f1, 7, 21), .025, 1e-3) and close(p_f(f2, 21, 7), .025, 1e-3), (lo, hi)


says("alpha comes with its 95% interval (Feldt)", alpha_ci)
cols = lambda M: rows_of(**{"Rater_%d" % (j + 1): [x[j] for x in M] for j in range(len(M[0]))})


def icc():
    h, r = cols(D.SHROUT)
    res = run({"aim": "raters", "items": ["v1", "v2", "v3", "v4"], "as_number": ["v1", "v2", "v3", "v4"]}, h, r)
    f = res["figures"]
    want = {"icc21": .2898, "icc31": .7148, "icc2k": .6201, "icc3k": .9093}
    ci = f["icc21_ci"] + f["icc2k_ci"]                           # (R's psych::ICC gives .019 to .761, and .071 to .927)
    return all(abs(f[k] - v) < .001 for k, v in want.items()) and all(abs(a - b) < .001 for a, b in zip(ci, (.0188, .7611, .0711, .9272))), ({k: f.get(k) for k in want}, ci)


says("Shrout & Fleiss's four judges: ICC(2,1) = .29, (3,1) = .71, (2,4) = .62, (3,4) = .91", icc)


def fleiss():
    rows = []
    for s in D.FLEISS:
        rows.append([v for c, n in zip("ABCDE", s) for v in [c] * n])
    h = ["Rater %d" % (j + 1) for j in range(14)]
    res = run({"aim": "raters", "items": ["v%d" % (j + 1) for j in range(14)]}, h, rows)
    return abs(res["figures"]["kappa"] - .2099) < .001, res["figures"].get("kappa")


says("Fleiss's fourteen raters: kappa = .210", fleiss)


def weighted():
    a = [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 1, 2, 3, 4, 5, 3]
    b = [1, 2, 2, 3, 3, 4, 4, 5, 5, 4, 1, 1, 3, 3, 5, 2]
    L = LIK
    h, r = ["First rater", "Second rater"], [[L[x - 1], L[y - 1]] for x, y in zip(a, b)]
    res = run({"aim": "agree", "x": "v1", "y": "v2"}, h, r)
    n = len(a)
    O = np.zeros((5, 5))
    for x, y in zip(a, b):
        O[x - 1, y - 1] += 1
    W = np.array([[(i - j) ** 2 for j in range(5)] for i in range(5)], float)
    E = np.outer(O.sum(1), O.sum(0)) / n
    want = 1 - (W * O).sum() / (W * E).sum()
    return close(res["figures"].get("kappa_w"), want, 1e-9), "ratings one step apart are counted as badly as four steps apart"


says("two raters on an ordered scale: weighted kappa, so a near miss is not a full miss", weighted)

# ================================================================ factor analysis and the rest of 9.0
tool("Statistics: factors, risk, mediation")
R = random.Random(8)
n = 300
f1 = [R.gauss(0, 1) for _ in range(n)]
noise = [[R.gauss(0, 1) for _ in range(n)] for _ in range(9)]
its = [[.8 * f1[i] + .6 * noise[j][i] for i in range(n)] for j in range(3)] + [noise[j] for j in range(3, 9)]


def parallel():
    h, r = rows_of(**{"Item_%d_score" % (j + 1): ["%.4f" % v for v in its[j]] for j in range(9)})
    res = run({"aim": "factor", "items": ["v%d" % (j + 1) for j in range(9)]}, h, r)
    return res["figures"].get("k_parallel") == 1, "one real factor and six columns of noise: it kept %s and has no parallel analysis" % res["figures"]["k"]


says("factors that are only noise are told apart (Horn's parallel analysis)", parallel)
rk = N.risk2x2(20, 80, 10, 90)
near("odds ratio of 20/80 against 10/90", rk["or"], 2.25, 1e-9)
near("  relative risk 2", rk["rr"], 2.0, 1e-9)
near("  its interval's lower end .9857 (log method)", rk["rr_ci"][0], math.exp(math.log(2) - 1.959964 * math.sqrt(1 / 20 - 1 / 100 + 1 / 10 - 1 / 100)), 1e-6)


def med_words():
    R = random.Random(2)
    x = [R.gauss(50, 10) for _ in range(120)]
    m_ = [.6 * a + R.gauss(0, 6) for a in x]
    y = [.7 * b + R.gauss(0, 6) for b in m_]
    h, r = rows_of(**{"Support_score": ["%.2f" % v for v in x], "Confidence_score": ["%.2f" % v for v in m_], "Exam_score": ["%.2f" % v for v in y]})
    res = run({"aim": "mediate", "x": "v1", "m": "v2", "y": "v3"}, h, r)
    t = " ".join(res["plain"])
    return "nothing else" not in t and "works on" not in t, t


says("a mediation in one survey is never said to show how one thing works on another", med_words)

# ================================================================ methods researchers need that were not there
tool("Statistics: added methods")


def equiv():
    a = [70 + (i % 5) for i in range(40)]
    b = [70.2 + (i % 5) for i in range(40)]
    h, r = two(a, b)
    res = run({"aim": "equivalent", "y": "v2", "group": "v1", "margin": 2}, h, r)
    A_, B_ = np.array(a, float), np.array(b, float)
    se = math.sqrt(A_.var(ddof=1) / 40 + B_.var(ddof=1) / 40)
    df = se ** 4 / ((A_.var(ddof=1) / 40) ** 2 / 39 + (B_.var(ddof=1) / 40) ** 2 / 39)
    d_ = A_.mean() - B_.mean()
    t1, t2 = (d_ + 2) / se, (d_ - 2) / se
    want = max(p_t(t1, df) / 2, p_t(t2, df) / 2)
    return close(res["figures"]["p"], want, 1e-6), res["figures"]


says("are two groups the same within a margin? (two one-sided tests)", equiv)


def ancova():
    R = random.Random(9)
    pre = [R.gauss(50, 8) for _ in range(60)]
    grp = ["New" if i % 2 else "Usual" for i in range(60)]
    post = [10 + .8 * p + (5 if g_ == "New" else 0) + R.gauss(0, 4) for p, g_ in zip(pre, grp)]
    h, r = rows_of(Teaching_method=grp, Pretest_score=["%.3f" % v for v in pre], Posttest_score=["%.3f" % v for v in post])
    res = run({"aim": "ancova", "y": "v3", "group": "v1", "z": ["v2"]}, h, r)
    Y = np.array([float("%.3f" % v) for v in post])
    P = np.array([float("%.3f" % v) for v in pre])
    G = np.array([g_ == "New" for g_ in grp], float)
    sse = lambda M: float(((Y - M @ np.linalg.lstsq(M, Y, rcond=None)[0]) ** 2).sum())
    full, red = sse(np.column_stack([np.ones(60), P, G])), sse(np.column_stack([np.ones(60), P]))
    return close(res["figures"]["F"], (red - full) / (full / 57), 1e-6), res["figures"].get("F")


says("groups compared with a starting score held equal (ANCOVA)", ancova)


def accuracy():
    rows = [["Positive", "Ill"]] * 90 + [["Negative", "Ill"]] * 10 + [["Positive", "Well"]] * 30 + [["Negative", "Well"]] * 170
    res = run({"aim": "accuracy", "x": "v1", "y": "v2", "event": "Ill", "exposed": "Positive"}, ["Quick test", "Doctor's finding"], rows)
    f = res["figures"]
    z = 1.959963984540054
    wl = (.9 + z * z / 200 - z * math.sqrt(.9 * .1 / 100 + z * z / 40000)) / (1 + z * z / 100)
    return close(f["sensitivity"], .9) and close(f["specificity"], .85) and close(f["ppv"], .75) and close(f["sens_ci"][0], wl, 1e-6), f


says("how well a screening test finds a condition (sensitivity, specificity, Wilson intervals)", accuracy)


def meta():
    rows = [["Trial %d" % (i + 1)] + [str(v) for v in t_] for i, t_ in enumerate(D.BCG)]
    res = run({"aim": "meta", "study": "v1", "a": "v2", "b": "v3", "c": "v4", "d": "v5", "measure": "RR"},
              ["Study label", "Treated with", "Treated without", "Control with", "Control without"], rows)
    f = res["figures"]
    return abs(f["se"] - .1787) < .0001 and abs(f["ci"][0] + 1.0644) < .0002 and abs(f["ci"][1] + .3638) < .0002 and abs(f["q"] - 152.2330) < .001 and abs(f["tau2"] - .3088) < .001 and abs(f["est"] + .7141) < .001 and abs(f["i2"] - 92.12) < .05, f


says("thirteen BCG trials put together: Q = 152.23, tau squared .309, log risk ratio -.714 (metafor, DL)", meta)


def meta_names():
    """more studies than a question has answers: each row of the table still carries its own study's name, not "Study 1"."""
    who = ["Writer%s %d" % (chr(65 + i % 26) + chr(97 + i // 26), 1995 + i) for i in range(28)]
    rows = [[w, str(5 + i % 7), str(90 + i), str(9 + i % 5), str(88 + i)] for i, w in enumerate(who)]
    res = run({"aim": "meta", "a": "v2", "b": "v3", "c": "v4", "d": "v5", "measure": "RR"}, ["Author and year", "Treated with", "Treated without", "Control with", "Control without"], rows)
    got = [r[0] for r in res["tables"][0]["rows"][:28]]
    return got == who and not any(x.get("kind") == "few people" for x in res.get("file_notes") or []), got[:3]


says("28 studies put together: each keeps its own name in the table and the picture", meta_names)


def survival():
    rows = [["6-MP", str(t_), "Yes" if e else "No"] for t_, e in D.MP6] + [["Placebo", str(t_), "Yes"] for t_, _e in D.PLACEBO]
    res = run({"aim": "survival", "time": "v2", "event_col": "v3", "event": "Yes", "group": "v1"}, ["Treatment", "Weeks in remission", "Relapsed"], rows)
    f = res["figures"]
    return abs(f["chi2"] - 16.793) < .005 and f["medians"]["6-MP"] == 23 and f["medians"]["Placebo"] == 8, f


says("Freireich's leukaemia trial: log-rank 16.79, medians 23 and 8 weeks", survival)


def omega():
    h, r = rows_of(**{"Item_%d_score" % (j + 1): ["%.4f" % (lam * f1[i] + math.sqrt(1 - lam * lam) * noise[j][i]) for i in range(n)] for j, lam in enumerate((.9, .7, .5, .6))})
    res = run({"aim": "reliability", "items": ["v1", "v2", "v3", "v4"]}, h, r)
    lam = (.9, .7, .5, .6)
    true = sum(lam) ** 2 / (sum(lam) ** 2 + sum(1 - x * x for x in lam))
    return abs(res["figures"]["omega"] - true) < .03, res["figures"].get("omega")


says("McDonald's omega beside alpha, near the value the data were made with", omega)

# ================================================================ the same data again
tool("Statistics: same answer every time")


def again():
    h, r = two(D.SLEEP_1, D.SLEEP_2)
    a = run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)
    b = run({"aim": "compare", "y": "v2", "group": "v1"}, h, list(reversed(r)))
    return a["figures"]["p"] == b["figures"]["p"] and abs(a["figures"]["t"]) == abs(b["figures"]["t"]), "the rows' order changes the result"


says("the order of the rows never changes a result", again)


def again_boot():
    R = random.Random(2)
    x = [R.gauss(50, 10) for _ in range(80)]
    m_ = [.5 * a + R.gauss(0, 6) for a in x]
    y = [.5 * b + R.gauss(0, 6) for b in m_]
    h, r = rows_of(**{"Support_score": ["%.2f" % v for v in x], "Confidence_score": ["%.2f" % v for v in m_], "Exam_score": ["%.2f" % v for v in y]})
    s = {"aim": "mediate", "x": "v1", "m": "v2", "y": "v3"}
    return run(s, h, r)["figures"]["ci"] == run(s, h, r)["figures"]["ci"], "two runs differ"


says("a bootstrap run twice gives the same interval", again_boot)


def sure():
    h, r = two(D.SLEEP_1, D.SLEEP_2)
    s = run({"aim": "compare", "y": "v2", "group": "v1"}, h, r).get("sure")
    return isinstance(s, dict) and s.get("level") in ("high", "fair", "low", "none") and s.get("why"), "no result says how sure it is"


says("every result says how sure it is, and why", sure)

end()
