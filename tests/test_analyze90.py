"""9.0's analyses (server/analyze90.py) held to numpy, scipy and statsmodels. Run: python tests/test_analyze90.py
(from the server folder, with numpy, scipy, pandas and statsmodels installed; the server itself has none of them)."""
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.stats.anova import anova_lm

import analyze80 as Z
import analyze90 as N

rng = random.Random(7)
FAILS = []


def close(name, a, b, tol=1e-6):
    ok = abs(a - b) <= tol * max(1.0, abs(b))
    print(("PASS " if ok else "FAIL ") + name, a, b)
    if not ok:
        FAILS.append(name)


# ---------------- factor analysis: eigenvalues, KMO, Bartlett, varimax
n, p = 220, 8
f1 = [rng.gauss(0, 1) for _ in range(n)]
f2 = [rng.gauss(0, 1) for _ in range(n)]
X = []
for i in range(n):
    row = [0.8 * f1[i] + rng.gauss(0, .6) for _ in range(4)] + [0.75 * f2[i] + rng.gauss(0, .7) for _ in range(4)]
    X.append(row)
cols = [[r[j] for r in X] for j in range(p)]
res = N.efa(cols)
R = np.corrcoef(np.array(X).T)
ev = sorted(np.linalg.eigvalsh(R), reverse=True)
for i in range(p):
    close("eigen %d" % i, res["eigen"][i], ev[i], 1e-8)
inv = np.linalg.inv(R)
D = np.diag(1 / np.sqrt(np.diag(inv)))
P = -D @ inv @ D
np.fill_diagonal(P, 0)
R0 = R.copy()
np.fill_diagonal(R0, 0)
kmo = (R0 ** 2).sum() / ((R0 ** 2).sum() + (P ** 2).sum())
close("kmo", res["kmo"], kmo, 1e-9)
chi = -((n - 1) - (2 * p + 5) / 6) * math.log(np.linalg.det(R))
close("bartlett", res["bartlett"], chi, 1e-8)
close("bartlett p", res["bartlett_p"], stats.chi2.sf(chi, p * (p - 1) / 2), 1e-6)
print("k", res["k"])
assert res["k"] == 2


def varimax_np(Phi, gamma=1.0, q=1000, tol=1e-12):
    # Kaiser normalized, as R's varimax(normalize=TRUE)
    h = np.sqrt((Phi ** 2).sum(1))
    Phi = Phi / h[:, None]
    p, k = Phi.shape
    Rm = np.eye(k)
    d = 0
    for _ in range(q):
        d_old = d
        Lam = Phi @ Rm
        u, s, vh = np.linalg.svd(Phi.T @ (Lam ** 3 - (gamma / p) * Lam @ np.diag((Lam ** 2).sum(0))))
        Rm = u @ vh
        d = s.sum()
        if d_old != 0 and d / d_old < 1 + tol:
            break
    return (Phi @ Rm) * h[:, None]


w, V = np.linalg.eigh(R)
o = np.argsort(w)[::-1]
L = V[:, o[:2]] * np.sqrt(w[o[:2]])
Lr = varimax_np(L)
# compare up to column order and sign
mine = np.array(res["rotated"])
for j in range(2):
    best = min(range(2), key=lambda c: min(np.abs(mine[:, j] - Lr[:, c]).max(), np.abs(mine[:, j] + Lr[:, c]).max()))
    diff = min(np.abs(mine[:, j] - Lr[:, best]).max(), np.abs(mine[:, j] + Lr[:, best]).max())
    close("varimax column %d" % j, diff, 0.0, 1e-5)

# ---------------- two-way ANOVA, type III, against statsmodels (sum contrasts)
rows = []
for i in range(150):
    a = rng.choice(["A1", "A2", "A3"])
    b = rng.choice(["B1", "B2"])
    y = 10 + {"A1": 0, "A2": 1.2, "A3": 2.0}[a] + {"B1": 0, "B2": .8}[b] + (1.0 if (a, b) == ("A3", "B2") else 0) + rng.gauss(0, 2)
    rows.append((a, b, y))
df = pd.DataFrame(rows, columns=["a", "b", "y"])
m = smf.ols("y ~ C(a, Sum) * C(b, Sum)", data=df).fit()
t3 = anova_lm(m, typ=3)
mine = N.twoway([r[2] for r in rows], [r[0] for r in rows], [r[1] for r in rows])
close("anova2 SS a", mine["a"]["ss"], t3.loc["C(a, Sum)", "sum_sq"])
close("anova2 SS b", mine["b"]["ss"], t3.loc["C(b, Sum)", "sum_sq"])
close("anova2 SS ab", mine["ab"]["ss"], t3.loc["C(a, Sum):C(b, Sum)", "sum_sq"])
close("anova2 F ab", mine["ab"]["F"], t3.loc["C(a, Sum):C(b, Sum)", "F"])
close("anova2 p a", mine["a"]["p"], t3.loc["C(a, Sum)", "PR(>F)"], 1e-6)
close("anova2 SSE", mine["sse"], t3.loc["Residual", "sum_sq"])

# ---------------- partial correlation
x = [rng.gauss(0, 1) for _ in range(120)]
z1 = [rng.gauss(0, 1) for _ in range(120)]
z2 = [rng.gauss(0, 1) for _ in range(120)]
y = [0.4 * a + 0.5 * b - 0.3 * c + rng.gauss(0, 1) for a, b, c in zip(x, z1, z2)]
x2 = [a + 0.6 * b + rng.gauss(0, 1) for a, b in zip(x, z1)]
pr = N.partial_r(x2, y, [z1, z2])
Zm = np.column_stack([np.ones(120), z1, z2])
rx = np.array(x2) - Zm @ np.linalg.lstsq(Zm, np.array(x2), rcond=None)[0]
ry = np.array(y) - Zm @ np.linalg.lstsq(Zm, np.array(y), rcond=None)[0]
rr = np.corrcoef(rx, ry)[0, 1]
close("partial r", pr["r"], rr, 1e-9)
tt = rr * math.sqrt(116 / (1 - rr * rr))
close("partial p", pr["p"], 2 * stats.t.sf(abs(tt), 116), 1e-6)

# ---------------- odds ratio and relative risk
r = N.risk2x2(30, 20, 15, 35)
close("OR", r["or"], (30 * 35) / (20 * 15))
lo = math.exp(math.log(3.5) - 1.959963984540054 * math.sqrt(1 / 30 + 1 / 20 + 1 / 15 + 1 / 35))
close("OR lower", r["or_ci"][0], lo)
close("RR", r["rr"], (30 / 50) / (15 / 50))
se = math.sqrt(20 / (30 * 50) + 35 / (15 * 50))
close("RR upper", r["rr_ci"][1], math.exp(math.log(2) + 1.959963984540054 * se))

# ---------------- mediation: paths against statsmodels
xm = [rng.gauss(0, 1) for _ in range(200)]
mm = [0.5 * a + rng.gauss(0, 1) for a in xm]
ym = [0.3 * a + 0.6 * b + rng.gauss(0, 1) for a, b in zip(xm, mm)]
md = N.mediation(xm, mm, ym, boots=500)
d = pd.DataFrame({"x": xm, "m": mm, "y": ym})
fa = smf.ols("m ~ x", d).fit()
fb = smf.ols("y ~ x + m", d).fit()
close("med a", md["a"]["B"], fa.params["x"])
close("med b", md["b"]["B"], fb.params["m"])
close("med c'", md["cp"]["B"], fb.params["x"])
close("med se a", md["a"]["se"], fa.bse["x"])
ind = fa.params["x"] * fb.params["m"]
close("med indirect", md["ind"], ind)
print("boot CI", md["boot_ci"], "should hold", ind)
assert md["boot_ci"][0] < ind < md["boot_ci"][1]
close("closed-form b", N._b_two(xm, mm, ym), fb.params["m"])

# ---------------- Cohen's kappa against sklearn's formula
r1 = [rng.choice("ABC") for _ in range(100)]
r2 = [a if rng.random() < .7 else rng.choice("ABC") for a in r1]
k = N.kappa(r1, r2)
cats = sorted(set(r1 + r2))
cm = np.array([[sum(1 for a, b in zip(r1, r2) if a == i and b == j) for j in cats] for i in cats], float)
po = np.trace(cm) / cm.sum()
pe = (cm.sum(0) * cm.sum(1)).sum() / cm.sum() ** 2
close("kappa", k["kappa"], (po - pe) / (1 - pe))

# ---------------- the whole thing through run(), as the app calls it
heads = ["Sex", "Level", "Score", "Hours", "Knowledge", "Rater A", "Rater B", "Smokes", "Cough"] + ["Item %d" % i for i in range(1, 9)]
data = []
for i in range(150):
    lv = rng.choice(["Year 1", "Year 2", "Year 3"])
    sx = rng.choice(["Male", "Female"])
    h = rng.gauss(10, 3)
    kn = 50 + 2 * h + rng.gauss(0, 8)
    sc = 40 + 0.5 * kn + (3 if sx == "Female" else 0) + rng.gauss(0, 6)
    ra = rng.choice(["Low", "Medium", "High"])
    rb = ra if rng.random() < .75 else rng.choice(["Low", "Medium", "High"])
    smk = rng.choice(["Yes", "No"])
    cough = "Yes" if rng.random() < (.5 if smk == "Yes" else .2) else "No"
    items = [str(max(1, min(5, round(3 + (f1[i] if j < 4 else f2[i]) + rng.gauss(0, .8))))) for j in range(8)]
    data.append([sx, lv, "%.1f" % sc, "%.1f" % h, "%.1f" % kn, ra, rb, smk, cough] + items)
cols80 = Z.columns(heads, data)
ids = {c["label"]: c["id"] for c in cols80.values()}
print(sorted(ids))
for spec in ({"aim": "twoway", "y": ids["Score"], "group": ids["Sex"], "group2": ids["Level"]},
             {"aim": "partial", "x": [ids["Score"], ids["Knowledge"]], "z": [ids["Hours"]]},
             {"aim": "risk", "y": ids["Cough"], "x": [ids["Smokes"]]},
             {"aim": "mediate", "x": [ids["Hours"]], "m": ids["Knowledge"], "y": ids["Score"]},
             {"aim": "agree", "x": [ids["Rater A"]], "y": ids["Rater B"]},
             {"aim": "factor", "items": [ids["Item %d" % i] for i in range(1, 9)]}):
    out = Z.run(spec, heads, data)
    print("RUN", spec["aim"], "->", out["name"], "|", out["apa"][:160])
    assert out["tables"] and out["apa"] and out["spss"]

print("\nFAILED:" if FAILS else "\nALL PASS", FAILS)
sys.exit(1 if FAILS else 0)
