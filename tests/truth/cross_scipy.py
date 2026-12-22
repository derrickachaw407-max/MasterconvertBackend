"""The server's statistics against two other people's programs, SciPy and statsmodels, on made-up data drawn afresh from a fixed
seed: every size from a handful of people up, with and without ties. Neither package is in the server; install them somewhere to
run this. Run: python tests/truth/cross_scipy.py [how many data sets, 200]"""
import math
import random
import sys
import warnings

import numpy as np
import scipy.stats as S
import statsmodels.api as sm
from statsmodels.duration.survfunc import SurvfuncRight, survdiff
from statsmodels.stats import inter_rater, meta_analysis, oneway, power as SP

from kit import HERE  # noqa: F401  (kit puts the server's folder on the path)
import analyze80 as Z
import analyze90 as N
import analyze11 as L
import power11 as P

warnings.filterwarnings("ignore")
TIMES = int(sys.argv[1]) if len(sys.argv) > 1 else 200
rnd = random.Random(20261222)
worst, count, bad, crash = {}, {}, {}, {}


def near(name, mine, theirs, tol=1e-6):
    """the largest gap seen under each name; a p-value is held to a part in a million, or to 1e-9 when it is tiny"""
    if theirs is None or (isinstance(theirs, float) and math.isnan(theirs)):
        return
    gap = abs(mine - theirs) / max(abs(theirs), 1e-3)
    count[name] = count.get(name, 0) + 1
    worst[name] = max(worst.get(name, 0.0), gap)
    if gap > tol:
        bad.setdefault(name, []).append((mine, theirs))


def tried(name, f):
    try:
        f()
    except Exception as e:
        crash.setdefault(name, "%s: %s" % (e.__class__.__name__, str(e)[:120]))


def draw(n, m=0.0, s=1.0, whole=False):
    xs = [rnd.gauss(m, s) for _ in range(n)]
    return [float(round(x)) for x in xs] if whole else xs


def once(i):
    na, nb, nc = rnd.randint(4, 45), rnd.randint(4, 45), rnd.randint(4, 30)
    whole = i % 3 == 0
    a, b, c = draw(na, 3, rnd.uniform(.8, 3), whole), draw(nb, 3 + rnd.uniform(-1, 1), rnd.uniform(.8, 3), whole), draw(nc, 3.5, 1.5, whole)
    n = min(na, nb, nc)
    x, y, w = a[:n], b[:n], c[:n]
    if min(len(set(v)) for v in (a, b, c, x, y, w)) < 3:
        return

    def groups():
        t = Z.t_independent(a, b)
        r = S.ttest_ind(a, b, equal_var=False)
        ci = r.confidence_interval()
        near("Welch's t-test: t", t["welch"]["t"], r.statistic); near("Welch's t-test: p", t["welch"]["p"], r.pvalue)
        near("Welch's t-test: 95% interval", t["welch"]["ci"][0], ci.low, 1e-5); near("Welch's t-test: 95% interval", t["welch"]["ci"][1], ci.high, 1e-5)
        near("Student's t-test: p", t["pooled"]["p"], S.ttest_ind(a, b).pvalue)
        near("Levene's test: p", t["levene"][3], S.levene(a, b, center="mean").pvalue)
        near("Shapiro-Wilk: W", Z.shapiro(a)[0], S.shapiro(a).statistic, 1e-4); near("Shapiro-Wilk: p", Z.shapiro(a)[1], S.shapiro(a).pvalue, 5e-3)
        o = Z.anova_oneway([a, b, c])
        near("One-way ANOVA: p", o["p"], S.f_oneway(a, b, c).pvalue)
        q = oneway.anova_oneway([np.array(v) for v in (a, b, c)], use_var="unequal")
        near("Welch's ANOVA: F", o["welch"]["F"], q.statistic); near("Welch's ANOVA: p", o["welch"]["p"], q.pvalue)
        tk = S.tukey_hsd(a, b, c)
        for r in Z.posthoc([a, b, c], ["a", "b", "c"], "tukey"):
            near("Tukey's comparisons: p", r["p"], float(tk.pvalue["abc".index(r["a"]), "abc".index(r["b"])]), 1e-3)
        gh = S.tukey_hsd(a, b, c, equal_var=False)
        for r in Z.posthoc([a, b, c], ["a", "b", "c"], "games"):
            near("Games-Howell comparisons: p", r["p"], float(gh.pvalue["abc".index(r["a"]), "abc".index(r["b"])]), 1e-3)
        k = Z.kruskal([a, b, c])
        near("Kruskal-Wallis: p for larger groups", k["p_asym"], S.kruskal(a, b, c).pvalue)
        u = Z.mann_whitney(a, b)
        near("Mann-Whitney U: p for larger groups", u["p_asym"], S.mannwhitneyu(a, b, method="asymptotic", use_continuity=False).pvalue)
        if u["how"] == "exact" and not u["ties"]:
            near("Mann-Whitney U: exact p", u["p"], S.mannwhitneyu(a, b, method="exact").pvalue)

    def pairs():
        t, r = Z.t_paired(x, y), S.ttest_rel(x, y)
        near("Paired t-test: p", t["p"], r.pvalue)
        near("One-sample t-test: p", Z.t_one(a, 2.5)["p"], S.ttest_1samp(a, 2.5).pvalue)
        d = [p - q for p, q in zip(x, y)]
        if n >= 5:
            v = Z.wilcoxon(x, y)
            near("Wilcoxon: p for larger groups", v["p_asym"], S.wilcoxon(d, method="asymptotic", correction=False).pvalue)
            if v["how"] == "exact" and len(set(map(abs, d))) == n and 0 not in d:
                near("Wilcoxon: exact p", v["p"], S.wilcoxon(d, method="exact").pvalue)
        near("Friedman: p for larger groups", Z.friedman(list(zip(x, y, w)))["p_asym"], S.friedmanchisquare(x, y, w).pvalue)

    def links():
        near("Pearson's correlation: p", Z.correlation(x, y)["p"], S.pearsonr(x, y).pvalue)
        near("Spearman's correlation: r", Z.correlation(x, y, "spearman")["r"], S.spearmanr(x, y).statistic)
        near("Spearman's correlation: p for larger groups", Z.correlation(x, y, "spearman")["p_asym"], S.spearmanr(x, y).pvalue)
        k = Z.kendall_tau_b(x, y)
        near("Kendall's tau-b", k["r"], S.kendalltau(x, y).statistic)
        near("Kendall's tau-b: p for larger groups", k["p_asym"], S.kendalltau(x, y, method="asymptotic").pvalue)
        if k["how"] == "exact" and len(set(x)) == n and len(set(y)) == n:
            near("Kendall's tau-b: exact p", k["p"], S.kendalltau(x, y, method="exact").pvalue)

    def tables():
        r, k = rnd.randint(2, 4), rnd.randint(2, 4)
        t = [[rnd.randint(1, 25) for _ in range(k)] for _ in range(r)]
        z = Z.chi2_independence(t)
        near("Chi-square: p", z["p"], S.chi2_contingency(t, correction=False).pvalue)
        near("Cramer's V", z["cramers_v"], S.contingency.association(np.array(t), method="cramer"))
        q = [[rnd.randint(0, 12) for _ in range(2)] for _ in range(2)]
        if all(map(sum, q)) and all(map(sum, zip(*q))):
            f = Z.chi2_independence(q)
            near("Fisher's exact test: p", f["fisher_p"], S.fisher_exact(q).pvalue)
            if min(map(min, q)) > 0:
                o = N.risk2x2(q[0][0], q[0][1], q[1][0], q[1][1])
                s = sm.stats.Table2x2(q)
                near("Odds ratio", o["or"], s.oddsratio); near("Odds ratio: 95% interval", o["or_ci"][0], s.oddsratio_confint()[0], 1e-5)
                near("Relative risk", o["rr"], s.riskratio); near("Relative risk: 95% interval", o["rr_ci"][1], s.riskratio_confint()[1], 1e-5)

    def models():
        m = rnd.randint(30, 90)
        x1, x2 = draw(m), draw(m, 1, 2)
        e = [rnd.gauss(0, 1 + (abs(v) if i % 2 else 0)) for v in x1]
        yy = [1 + .5 * p - .3 * q + r for p, q, r in zip(x1, x2, e)]
        X = sm.add_constant(np.column_stack([x1, x2]))
        mine, theirs = Z.ols(yy, [[p, q] for p, q in zip(x1, x2)], ["one", "two"]), sm.OLS(yy, X).fit()
        for j in range(3):
            near("Linear regression: B", mine["coefs"][j]["B"], theirs.params[j]); near("Linear regression: p", mine["coefs"][j]["p"], theirs.pvalues[j])
        near("Linear regression: R squared", mine["r2"], theirs.rsquared)
        h = theirs.get_robustcov_results("HC3")
        near("Linear regression: p of the whole model", mine["p_F"], theirs.f_pvalue)
        bp = sm.stats.diagnostic.het_breuschpagan(theirs.resid, X)
        got = Z.spread_check([[p, q] for p, q in zip(x1, x2)], mine)
        near("Breusch-Pagan (do the errors fan out?): p", got["p"], bp[1])
        for j in range(3):
            near("Linear regression: errors that allow for it (HC3)", mine["coefs"][j]["se_robust"], h.bse[j]); near("Linear regression: p that allows for it (HC3)", mine["coefs"][j]["p_robust"], h.pvalues[j])
        z = [1 if rnd.random() < 1 / (1 + math.exp(-(-.2 + .7 * p))) else 0 for p in x1]
        if 8 < sum(z) < m - 8:
            mine, theirs = Z.logit(z, [[p, q] for p, q in zip(x1, x2)], ["one", "two"]), sm.Logit(z, X).fit(disp=0)
            for j in range(3):
                near("Logistic regression: B", mine["coefs"][j]["B"], theirs.params[j], 1e-5); near("Logistic regression: p", mine["coefs"][j]["p"], theirs.pvalues[j], 1e-5)

    def raters():
        ks = "abc"
        r1 = [rnd.choice(ks) for _ in range(40)]
        r2 = [v if rnd.random() < .6 else rnd.choice(ks) for v in r1]
        t = np.zeros((3, 3))
        for p, q in zip(r1, r2):
            t[ks.index(p), ks.index(q)] += 1
        near("Cohen's kappa", N.kappa(r1, r2)["kappa"], inter_rater.cohens_kappa(t).kappa)
        f = [[rnd.choice(ks) for _ in range(5)] for _ in range(20)]
        near("Fleiss' kappa", L.fleiss_kappa(f)["kappa"], inter_rater.fleiss_kappa([[r.count(k) for k in ks] for r in f]))

    def later():
        t1 = [rnd.randint(1, 30) for _ in range(na)] + [rnd.randint(1, 40) for _ in range(nb)]
        ev = [int(rnd.random() < .7) for _ in t1]
        g = [0] * na + [1] * nb
        s = SurvfuncRight(t1, ev)
        mine, _median = L.km(t1, ev)
        for tt, sv in zip(s.surv_times, s.surv_prob):
            got = [q for q in mine if q[0] == tt]
            if got:
                near("Kaplan-Meier: the share still waiting", got[0][3], float(sv))
        if sum(ev[:na]) and sum(ev[na:]):
            chi, p = survdiff(np.array(t1), np.array(ev), np.array(g))
            res = Z.run({"aim": "survival", "time": "v1", "event_col": "v2", "group": "v3", "event": "Yes"}, ["Weeks", "Stopped", "Class"],
                        [[str(q), "Yes" if e else "No", "First" if h == 0 else "Second"] for q, e, h in zip(t1, ev, g)])
            near("Log-rank test: p", res["figures"]["p"], float(p), 1e-5)

    def studies():
        k = rnd.randint(3, 15)
        ys, vs = [rnd.gauss(.3, .4) for _ in range(k)], [rnd.uniform(.01, .2) for _ in range(k)]
        m = L.pool(ys, vs)
        t = meta_analysis.combine_effects(np.array(ys), np.array(vs), method_re="chi2", use_t=True)
        near("Meta-analysis: spread between studies (DerSimonian-Laird)", m["tau2"], max(0.0, float(t.tau2)), 1e-5)
        if t.tau2 >= 0:                                    # (statsmodels goes on with a spread below nought; the method, and the server, stop at nought)
            near("Meta-analysis: average", m["est"], float(t.mean_effect_re), 1e-5)
            plain, hk = float(t.sd_eff_w_re), float(t.sd_eff_w_re_hksj)
            near("Meta-analysis: its error by Hartung-Knapp, never below the plain one", m["se_hk"], max(plain, hk), 1e-5)

    def sizes():
        es, n1 = rnd.choice([.2, .35, .5, .8]), rnd.randint(8, 150)
        near("Power: two means", P.power("two_means", n1, es), SP.TTestIndPower().power(es, n1, .05), 1e-5)
        near("Power: paired", P.power("paired", n1, es), SP.TTestPower().power(es, n1, .05), 1e-5)
        k = rnd.randint(3, 6)
        near("Power: ANOVA", P.power("anova", n1, es / 2, groups=k), SP.FTestAnovaPower().power(es / 2, n1 * k, .05, k), 1e-5)
        near("Power: chi-square", P.power("chi2", n1 * 2, es / 2, df=k), SP.GofChisquarePower().power(es / 2, n1 * 2, k + 1, .05), 1e-5)

    for name, f in (("groups", groups), ("pairs", pairs), ("links", links), ("tables", tables), ("models", models), ("raters", raters), ("later", later), ("studies", studies), ("sizes", sizes)):
        tried(name, f)


for i in range(TIMES):
    once(i)
fails = 0
for name in count:
    miss = len(bad.get(name, []))
    fails += bool(miss)
    print("%s %-62s %6d compared, largest gap %.1e%s" % ("FAIL" if miss else "PASS", name, count[name], worst[name], "   %d differ, such as %r" % (miss, bad[name][0]) if miss else ""))
for name, e in crash.items():
    fails += 1
    print("FAIL %s stopped: %s" % (name, e))
print("%d figures compared on %d data sets; %s" % (sum(count.values()), TIMES, "ALL PASS" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
