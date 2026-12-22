"""Academic-Home 9.0: more analyses for "Analyse my data", worked out by code (no AI).

The owner, 21 Dec 2026: "Make the scope and abilities of the research options very very wide, in everything including
data analysis tools and many more." 8.0 (analyze80) has the tests most chapters four need. These are the ones it lacked,
each one a new aim the app offers beside 8.0's:

    factor     exploratory factor analysis: KMO, Bartlett's test, the eigenvalues, the components kept (eigenvalue above
               1, or the number asked), varimax rotation with Kaiser normalization, as SPSS's "Principal components,
               Varimax" sets them out
    twoway     two-way ANOVA (type III sums of squares, as SPSS's Univariate GLM), with partial eta squared
    partial    partial correlation of two scores, controlling for one or more others
    risk       odds ratio and relative risk of an outcome in an exposed and an unexposed group, with 95% CIs
    mediate    simple mediation (X -> M -> Y): paths a, b, c and c', the indirect effect, the Sobel test and a percentile
               bootstrap 95% CI (as PROCESS model 4 reports it)
    agree      Cohen's kappa: agreement between two raters (or two measures) on the same categories

Each returns what 8.0's analyses return (test, name, why, assumptions, n, warnings, apa, plain, tables, figures, spss), so
the app shows them, keeps them and puts them in a Word file the same way. Tests: tests/test_analyze90.py, against numpy,
scipy and statsmodels. Privacy as 8.0: the rows are read for one request, never kept, never logged, never sent on.
"""
import math
import random

import analyze80 as Z
from stats66 import p_t, p_f, p_chi2, p_z

AnalysisError = Z.AnalysisError
num, nolead, p_cell, p_eq, _q, _lowl, _cap, _table, _need, _pairs = (
    Z.num, Z.nolead, Z.p_cell, Z.p_eq, Z._q, Z._lowl, Z._cap, Z._table, Z._need, Z._pairs)
_mean, _sd = Z._mean, Z._sd
MINUS = Z.MINUS
Z975 = 1.959963984540054


def _floats(c, keep):
    return [float(c["values"][r]) for r in keep]


def _numeric(c, what):
    """a score, a number or a rating; answers that are all numbers (codes 1 to 5) are read as numbers"""
    if Z.kind_of(c) in ("number", "scale"):
        return
    try:
        vals = [None if v is None else float(str(v).strip()) for v in c["values"]]
    except ValueError:
        raise AnalysisError("%s has answers in groups. %s needs a score, a number or a rating." % (_q(c["label"]), what))
    c["values"], c["kind"] = vals, "number"


# ================================================================ linear algebra (pure Python)
def jacobi_eigen(A, tol=1e-12, sweeps=100):
    """eigenvalues (largest first) and eigenvectors (as columns) of a symmetric matrix, by cyclic Jacobi rotations"""
    n = len(A)
    a = [list(map(float, r)) for r in A]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for _ in range(sweeps):
        off = math.fsum(a[i][j] ** 2 for i in range(n) for j in range(n) if i != j)
        if off < tol:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                if abs(a[p][q]) < 1e-300:
                    continue
                theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
                t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):
                    akp, akq = a[k][p], a[k][q]
                    a[k][p], a[k][q] = c * akp - s * akq, s * akp + c * akq
                for k in range(n):
                    apk, aqk = a[p][k], a[q][k]
                    a[p][k], a[q][k] = c * apk - s * aqk, s * apk + c * aqk
                for k in range(n):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p], v[k][q] = c * vkp - s * vkq, s * vkp + c * vkq
    order = sorted(range(n), key=lambda i: -a[i][i])
    vals = [a[i][i] for i in order]
    vecs = [[v[k][i] for i in order] for k in range(n)]
    return vals, vecs


def corr_matrix(cols_vals):
    p = len(cols_vals)
    n = len(cols_vals[0])
    ms = [_mean(c) for c in cols_vals]
    ds = [[x - m for x in c] for c, m in zip(cols_vals, ms)]
    ss = [math.sqrt(math.fsum(x * x for x in d)) for d in ds]
    R = [[1.0] * p for _ in range(p)]
    for i in range(p):
        for j in range(i + 1, p):
            r = math.fsum(ds[i][k] * ds[j][k] for k in range(n)) / (ss[i] * ss[j])
            R[i][j] = R[j][i] = r
    return R


def varimax(L, normalize=True, eps=1e-10, max_iter=1000):
    """varimax rotation (Kaiser's pairwise algorithm) of loadings L (p rows, k columns), with Kaiser normalization"""
    p, k = len(L), len(L[0])
    if k < 2:
        return [row[:] for row in L]
    h = [math.sqrt(math.fsum(x * x for x in row)) or 1.0 for row in L] if normalize else [1.0] * p
    A = [[L[i][j] / h[i] for j in range(k)] for i in range(p)]
    for _ in range(max_iter):
        moved = 0.0
        for a in range(k - 1):
            for b in range(a + 1, k):
                u = [A[i][a] ** 2 - A[i][b] ** 2 for i in range(p)]
                w = [2.0 * A[i][a] * A[i][b] for i in range(p)]
                su, sw = math.fsum(u), math.fsum(w)
                num_ = 2.0 * (p * math.fsum(x * y for x, y in zip(u, w)) - su * sw)
                den = p * math.fsum(x * x - y * y for x, y in zip(u, w)) - (su * su - sw * sw)
                phi = 0.25 * math.atan2(num_, den)
                if abs(phi) < eps:
                    continue
                moved = max(moved, abs(phi))
                c, s = math.cos(phi), math.sin(phi)
                for i in range(p):
                    xa, xb = A[i][a], A[i][b]
                    A[i][a], A[i][b] = c * xa + s * xb, -s * xa + c * xb
        if moved < eps:
            break
    return [[A[i][j] * h[i] for j in range(k)] for i in range(p)]


def _det_from_eigen(vals):
    d = 1.0
    for x in vals:
        d *= x
    return d


# ================================================================ factor analysis
def efa(cols_vals, n_factors=None):
    """principal components extraction with varimax rotation -> the figures SPSS gives"""
    p, n = len(cols_vals), len(cols_vals[0])
    R = corr_matrix(cols_vals)
    vals, vecs = jacobi_eigen(R)
    if min(vals) <= 1e-10:
        raise AnalysisError("Two or more items carry the same information (one is a copy or a sum of others), so the "
                            "analysis can't run. Leave one of them out.")
    sol = Z._solve(R, [0.0] * p)
    inv = sol[1]
    pc = [[(-inv[i][j] / math.sqrt(inv[i][i] * inv[j][j])) if i != j else 0.0 for j in range(p)] for i in range(p)]
    r2 = [[R[i][j] ** 2 if i != j else 0.0 for j in range(p)] for i in range(p)]
    a2 = [[pc[i][j] ** 2 for j in range(p)] for i in range(p)]
    sr, sa = math.fsum(map(math.fsum, r2)), math.fsum(map(math.fsum, a2))
    kmo = sr / (sr + sa)
    msa = [math.fsum(r2[i]) / (math.fsum(r2[i]) + math.fsum(a2[i])) for i in range(p)]
    det = _det_from_eigen(vals)
    chi = -((n - 1) - (2 * p + 5) / 6.0) * math.log(det)
    dfb = p * (p - 1) // 2
    k = int(n_factors) if n_factors else sum(1 for x in vals if x > 1.0)
    k = max(1, min(k, p - 1))
    L = [[vecs[i][j] * math.sqrt(vals[j]) for j in range(k)] for i in range(p)]
    Lr = varimax(L) if k > 1 else L
    # each column with its largest loadings positive; the columns in order of the variance they explain
    for j in range(k):
        if math.fsum(Lr[i][j] for i in range(p)) < 0:
            for i in range(p):
                Lr[i][j] = -Lr[i][j]
    ss = [math.fsum(Lr[i][j] ** 2 for i in range(p)) for j in range(k)]
    order = sorted(range(k), key=lambda j: -ss[j])
    Lr = [[row[j] for j in order] for row in Lr]
    ss = [ss[j] for j in order]
    comm = [math.fsum(x * x for x in row) for row in L]
    return {"n": n, "p": p, "kmo": kmo, "msa": msa, "bartlett": chi, "bartlett_df": dfb, "bartlett_p": p_chi2(chi, dfb),
            "det": det, "eigen": vals, "k": k, "loadings": L, "rotated": Lr, "rot_ss": ss, "communalities": comm}


def eigenvalues(A):
    """the eigenvalues of a symmetric matrix, largest first (Householder to three diagonals, then QL): quicker than Jacobi when
    many matrices have to be looked at"""
    n = len(A)
    a = [list(r) for r in A]
    d, e = [0.0] * n, [0.0] * n
    for i in range(n - 1, 0, -1):
        h = 0.0
        if i > 1:
            scale = math.fsum(abs(x) for x in a[i][:i])
            if scale == 0.0:
                e[i] = a[i][i - 1]
            else:
                for k in range(i):
                    a[i][k] /= scale
                    h += a[i][k] ** 2
                f = a[i][i - 1]
                g = -math.sqrt(h) if f >= 0 else math.sqrt(h)
                e[i] = scale * g
                h -= f * g
                a[i][i - 1] = f - g
                f = 0.0
                for j in range(i):
                    g = sum(a[j][k] * a[i][k] for k in range(j + 1)) + sum(a[k][j] * a[i][k] for k in range(j + 1, i))
                    e[j] = g / h
                    f += e[j] * a[i][j]
                hh = f / (h + h)
                for j in range(i):
                    f = a[i][j]
                    e[j] = g = e[j] - hh * f
                    for k in range(j + 1):
                        a[j][k] -= f * e[k] + g * a[i][k]
        else:
            e[i] = a[i][i - 1]
        d[i] = h
    for i in range(n):
        d[i] = a[i][i]
    e = e[1:] + [0.0]
    for l in range(n):
        for _ in range(60):
            m = l
            while m < n - 1 and abs(e[m]) > 1e-15 * (abs(d[m]) + abs(d[m + 1])):
                m += 1
            if m == l:
                break
            g = (d[l + 1] - d[l]) / (2.0 * e[l])
            r = math.hypot(g, 1.0)
            g = d[m] - d[l] + e[l] / (g + (abs(r) if g >= 0 else -abs(r)))
            s = c = 1.0
            p = 0.0
            early = False
            for i in range(m - 1, l - 1, -1):
                f, b = s * e[i], c * e[i]
                r = math.hypot(f, g)
                e[i + 1] = r
                if r == 0.0:
                    d[i + 1] -= p
                    e[m] = 0.0
                    early = True
                    break
                s, c = f / r, g / r
                g = d[i + 1] - p
                r = (d[i] - g) * s + 2.0 * c * b
                p = s * r
                d[i + 1] = g + p
                g = c * r - b
            if early:
                continue
            d[l] -= p
            e[l] = g
            e[m] = 0.0
    return sorted(d, reverse=True)


def parallel(eigen, n, p, seed=11):
    """11: Horn's (1965) parallel analysis: how many components stand out from what the same number of unrelated items would
    give by chance (the 95th percentile of random data; Hayton, Allen & Scarpello 2004). The rule "eigenvalues over 1" keeps
    too many: one real factor and six columns of noise gave four. -> (how many, the chance eigenvalues)"""
    rng, reps = random.Random(seed), max(40, min(200, 6000 // p))
    got = [[] for _ in range(p)]
    for _ in range(reps):
        # a random sample's correlations, straight from the Wishart distribution (Bartlett 1933): no need to draw every person
        T = [[rng.gauss(0, 1) if j < i else 0.0 for j in range(p)] for i in range(p)]
        for i in range(p):
            T[i][i] = math.sqrt(2.0 * rng.gammavariate((n - 1 - i) / 2.0, 1.0))
        S = [[0.0] * p for _ in range(p)]
        for i in range(p):
            for j in range(i + 1):
                S[i][j] = S[j][i] = sum(x * y for x, y in zip(T[i][:j + 1], T[j][:j + 1]))
        s = [math.sqrt(S[i][i]) for i in range(p)]
        for j, v in enumerate(eigenvalues([[S[i][q] / (s[i] * s[q]) for q in range(p)] for i in range(p)])):
            got[j].append(v)
    cut = [sorted(g)[int(math.ceil(.95 * reps)) - 1] for g in got]
    k = 0
    while k < p and eigen[k] > cut[k]:
        k += 1
    return k, cut


def _kmo_word(k):
    return ("marvellous" if k >= .9 else "meritorious" if k >= .8 else "middling" if k >= .7 else "mediocre" if k >= .6
            else "miserable" if k >= .5 else "unacceptable")


def _factor(spec, cols):
    items = [cols[i] for i in (spec.get("items") or []) if isinstance(i, str) and i in cols][:Z.MAX_ITEMS]
    if len(items) < 3:
        raise AnalysisError("Choose at least three items (the statements or scores to group).")
    for c in items:
        _numeric(c, "A factor analysis")
    keep, vals = _pairs(*items)
    vals = [[float(x) for x in v] for v in vals]
    n, p = len(keep), len(items)
    if n < max(30, p + 2):
        raise AnalysisError("A factor analysis needs at least %d people who answered every item; there are %d." % (max(30, p + 2), n))
    for c, v in zip(items, vals):
        if len(set(v)) < 2:
            raise AnalysisError("Everyone gave the same answer to %s, so it can't be grouped. Leave it out." % _q(c["label"]))
    nf = spec.get("factors")
    try:
        nf = int(nf) if nf not in (None, "", 0) else None
    except (TypeError, ValueError):
        nf = None
    f = efa(vals, nf)
    warns = []
    kaiser = sum(1 for x in f["eigen"] if x > 1)
    k_par, cut = parallel(f["eigen"], n, p)
    if not nf and f["k"] != max(1, k_par):
        f = efa(vals, max(1, k_par))                           # 11: as many as stand out from chance, not every one over 1
    if not k_par:
        warns.append("No group of items stands out from what unrelated items would give by chance. Don’t read much into the grouping below.")
    if n < 5 * p:
        warns.append("There are fewer than five people for each item (%d people, %d items). The groupings may not hold in "
                     "another sample; treat them with care." % (n, p))
    low = [items[i]["label"] for i, x in enumerate(f["msa"]) if x < .5]
    if low:
        warns.append("These items have a sampling adequacy below .50 and may not belong with the others: %s." % ", ".join(_q(x) for x in low))
    weak = [items[i]["label"] for i, row in enumerate(f["rotated"]) if max(abs(x) for x in row) < .4]
    if weak:
        warns.append("These items load below .40 on every component: %s. Consider leaving them out and running it again." % ", ".join(_q(x) for x in weak))
    labels = [c["label"] for c in items]
    k = f["k"]
    tot = [[i + 1, num(ev), num(cut[i]), num(100 * ev / p), num(100 * math.fsum(f["eigen"][:i + 1]) / p)] +
           ([num(f["rot_ss"][i]), num(100 * f["rot_ss"][i] / p), num(100 * math.fsum(f["rot_ss"][:i + 1]) / p)] if i < k else ["", "", ""])
           for i, ev in enumerate(f["eigen"])]
    cum = 100 * math.fsum(f["rot_ss"]) / p
    rot_rows = []
    for i in sorted(range(p), key=lambda i: (max(range(k), key=lambda j: abs(f["rotated"][i][j])), -max(abs(x) for x in f["rotated"][i]))):
        rot_rows.append([labels[i]] + [(num(x) if abs(x) >= .3 else "") for x in f["rotated"][i]] + [num(f["communalities"][i])])
    sig = f["bartlett_p"] is not None and f["bartlett_p"] < .05
    stat = "KMO = %s, Bartlett’s χ²(%d) = %s, %s" % (nolead(f["kmo"]), f["bartlett_df"], num(f["bartlett"]), p_eq(f["bartlett_p"]))
    kept = ("Parallel analysis kept %d %s, which" % (k, "component" if k == 1 else "components")
            if not nf else "%d %s kept, as chosen, and" % (k, "component was" if k == 1 else "components were"))
    apa = ("A principal components analysis with varimax rotation was run on the %d items (n = %d). Sampling adequacy was %s "
           "(%s). %s together explained %s%% of the variance." % (p, n, _kmo_word(f["kmo"]), stat, kept, num(cum, 1)))
    plain = ["The %d items fall into %d %s.%s" % (p, k, "group" if k == 1 else "groups", (
                 " SPSS’s usual rule (eigenvalues over 1) would keep %d; %s." % (kaiser, "the extra ones are no larger than chance gives" if kaiser > k_par else "parallel analysis finds more than that")) if not nf and kaiser != k_par else ""),
             "The data %s suited to grouping (KMO %s; Bartlett’s test %s)." % ("are" if f["kmo"] >= .6 and sig else "are not well", nolead(f["kmo"]),
                                                                              "significant" if sig else "not significant"),
             "Name each component after the items that load highest on it."]
    return {"test": "efa", "name": TESTS["efa"], "why": ["An exploratory factor analysis shows which items go together and how many underlying ideas they measure."],
            "assumptions": [{"name": "Sampling adequacy (KMO)", "result": "%s (%s)" % (nolead(f["kmo"]), _kmo_word(f["kmo"])), "ok": f["kmo"] >= .6},
                            {"name": "Bartlett’s test of sphericity", "result": "χ²(%d) = %s, %s" % (f["bartlett_df"], num(f["bartlett"]), p_eq(f["bartlett_p"])), "ok": sig},
                            {"name": "People for each item", "result": "%s" % num(n / p, 1), "ok": n >= 5 * p}],
            "n": n, "warnings": warns, "apa": apa, "plain": plain,
            "tables": [_table("KMO and Bartlett’s test", ["Measure", "Value"],
                              [["Kaiser-Meyer-Olkin measure of sampling adequacy", nolead(f["kmo"], 3)],
                               ["Bartlett’s test: approximate chi-square", num(f["bartlett"])],
                               ["Bartlett’s test: df", f["bartlett_df"]], ["Bartlett’s test: Sig.", p_cell(f["bartlett_p"])]]),
                       _table("Total variance explained", ["Component", "Eigenvalue", "By chance", "% of variance", "Cumulative %",
                                                           "Rotated SS loadings", "% of variance (rotated)", "Cumulative % (rotated)"], tot,
                              "Note. Extraction method: principal components analysis. By chance = the 95th percentile of the eigenvalues of unrelated items (Horn’s parallel analysis)."),
                       _table("Rotated component matrix", ["Item"] + ["Component %d" % (j + 1) for j in range(k)] + ["Communality"], rot_rows,
                              "Note. Varimax rotation with Kaiser normalization. Loadings below .30 are left blank.")],
            "figures": {"kmo": f["kmo"], "bartlett": f["bartlett"], "df": f["bartlett_df"], "p": f["bartlett_p"], "k": k, "k_parallel": k_par, "k_kaiser": kaiser, "chance": cut,
                        "eigen": f["eigen"], "explained": cum}, "spss": SPSS["efa"]}


# ================================================================ two-way ANOVA
def _effect_cols(values, levels):
    """effect (sum-to-zero) coding of a factor: one column for each level but the last"""
    out = []
    for v in values:
        out.append([1.0 if v == lv else (-1.0 if v == levels[-1] else 0.0) for lv in levels[:-1]])
    return out


def _sse(y, X):
    if not X or not X[0]:
        m = _mean(y)
        return math.fsum((v - m) ** 2 for v in y)
    return Z.ols(y, X, ["x%d" % i for i in range(len(X[0]))])["sse"]


def twoway(y, a, b):
    la = [x for x in dict.fromkeys(a)]
    lb = [x for x in dict.fromkeys(b)]
    A, B = _effect_cols(a, la), _effect_cols(b, lb)
    AB = [[x * w for x in ra for w in rb] for ra, rb in zip(A, B)]
    full = [ra + rb + rab for ra, rb, rab in zip(A, B, AB)]
    n = len(y)
    sse = _sse(y, full)
    dfe = n - (1 + len(A[0]) + len(B[0]) + len(AB[0]))
    if dfe < 1:
        raise AnalysisError("There are too few people for every combination of the two groupings.")
    mse = sse / dfe
    out = {}
    for name, drop in (("a", 0), ("b", 1), ("ab", 2)):
        parts = [A, B, AB]
        red = [sum((parts[i][r] for i in range(3) if i != drop), []) for r in range(n)]
        ss = _sse(y, red) - sse
        df = len(parts[drop][0])
        F = (ss / df) / mse if mse > 0 else None
        out[name] = {"ss": ss, "df": df, "F": F, "p": p_f(F, df, dfe) if F is not None else None,
                     "eta_p": ss / (ss + sse) if (ss + sse) > 0 else None}
    m = _mean(y)
    out.update(sse=sse, dfe=dfe, mse=mse, sst=math.fsum((v - m) ** 2 for v in y), n=n, levels_a=la, levels_b=lb)
    return out


def _twoway(spec, cols):
    y = _need(cols, spec.get("y"), "the score to compare")
    ga = _need(cols, spec.get("group"), "the first grouping")
    gb = _need(cols, spec.get("group2"), "the second grouping")
    if len({y["id"], ga["id"], gb["id"]}) < 3:
        raise AnalysisError("Choose three different questions: one score and two groupings.")
    _numeric(y, "A two-way ANOVA")
    for g in (ga, gb):
        if Z.kind_of(g) not in ("binary", "category"):
            raise AnalysisError("%s is a number. A grouping needs answers in groups." % _q(g["label"]))
    keep, (yv, av, bv) = _pairs(y, ga, gb)
    yv = [float(v) for v in yv]
    la = [c for c in (ga.get("cats") or []) if c in set(av)] + sorted(set(av) - set(ga.get("cats") or []), key=str)
    lb = [c for c in (gb.get("cats") or []) if c in set(bv)] + sorted(set(bv) - set(gb.get("cats") or []), key=str)
    if len(la) < 2 or len(lb) < 2:
        raise AnalysisError("Each grouping needs at least two groups among those who answered all three.")
    if len(la) * len(lb) > 40:
        raise AnalysisError("There are too many combinations of groups (more than 40). Join some groups first.")
    cells = {(x, w): [v for v, aa, bb in zip(yv, av, bv) if aa == x and bb == w] for x in la for w in lb}
    empty = [k for k, v in cells.items() if not v]
    if empty:
        raise AnalysisError("Nobody is in %s. A two-way ANOVA needs someone in every combination of the groups." % (
            " and ".join("%s × %s" % k for k in empty[:3])))
    # order the levels as the app lists them (the last is the one effect coding compares against)
    order_a = {x: i for i, x in enumerate(la)}
    order_b = {x: i for i, x in enumerate(lb)}
    idx = sorted(range(len(yv)), key=lambda r: (order_a[av[r]], order_b[bv[r]]))
    yv, av, bv = [yv[r] for r in idx], [av[r] for r in idx], [bv[r] for r in idx]
    res = twoway(yv, av, bv)
    names = {"a": ga["label"], "b": gb["label"], "ab": "%s × %s" % (ga["label"], gb["label"])}
    rows = [[names[k], num(res[k]["ss"]), res[k]["df"], num(res[k]["ss"] / res[k]["df"]), num(res[k]["F"]), p_cell(res[k]["p"]),
             nolead(res[k]["eta_p"], 3)] for k in ("a", "b", "ab")]
    rows.append(["Error", num(res["sse"]), res["dfe"], num(res["mse"]), "", "", ""])
    desc = [[x, w, len(cells[(x, w)]), num(_mean(cells[(x, w)])), num(_sd(cells[(x, w)])) if len(cells[(x, w)]) > 1 else ""]
            for x in la for w in lb]
    lev = Z.levene([cells[k] for k in cells if len(cells[k]) > 1]) if all(len(v) > 1 for v in cells.values()) else None
    sents, plain = [], []
    for k in ("a", "b", "ab"):
        r = res[k]
        st = "F(%d, %d) = %s, %s, partial η² = %s" % (r["df"], res["dfe"], num(r["F"]), p_eq(r["p"]), nolead(r["eta_p"], 3))
        if k == "ab":
            sents.append(("The interaction between %s and %s was significant, %s." if Z.sig_word(r["p"]) else
                          "The interaction between %s and %s was not significant, %s.") % (_lowl(ga["label"]), _lowl(gb["label"]), st))
            plain.append("The effect of one grouping %s on the other." % ("depends" if Z.sig_word(r["p"]) else "does not clearly depend"))
        else:
            sents.append(("There was a significant main effect of %s, %s." if Z.sig_word(r["p"]) else
                          "There was no significant main effect of %s, %s.") % (_lowl(names[k]), st))
            plain.append("%s %s %s." % (_cap(names[k]), "makes a real difference to" if Z.sig_word(r["p"]) else "makes no clear difference to", _lowl(y["label"])))
    apa = "A two-way ANOVA examined the effects of %s and %s on %s. %s" % (_lowl(ga["label"]), _lowl(gb["label"]), _lowl(y["label"]), " ".join(sents))
    small = [("%s × %s" % k) for k, v in cells.items() if len(v) < 5]
    warns = ["Some combinations have fewer than five people (%s); read their means with care." % ", ".join(small[:4])] if small else []
    return {"test": "anova2", "name": TESTS["anova2"],
            "why": ["A two-way ANOVA compares a score across two groupings at once, and tests whether they work together (the interaction)."],
            "assumptions": [{"name": "Equal variances (Levene)", "result": ("F(%d, %d) = %s, %s" % (lev[1], lev[2], num(lev[0]), p_eq(lev[3]))) if lev else "not tested",
                             "ok": not (lev and lev[3] < .05)}],
            "n": res["n"], "warnings": warns, "apa": apa, "plain": plain,
            "tables": [_table("Means of %s" % y["label"], [ga["label"], gb["label"], "n", "M", "SD"], desc),
                       _table("Tests of between-subjects effects: %s" % y["label"], ["Source", "Type III SS", "df", "MS", "F", "p", "Partial η²"], rows,
                              "Note. Type III sums of squares.")],
            "figures": {k: res[k] for k in ("a", "b", "ab")} | {"dfe": res["dfe"]}, "spss": SPSS["anova2"]}


# ================================================================ partial correlation
def partial_r(x, y, controls):
    X = [list(r) for r in zip(*controls)]
    rx = Z.ols(x, X, ["c%d" % i for i in range(len(controls))])["resid"]
    ry = Z.ols(y, X, ["c%d" % i for i in range(len(controls))])["resid"]
    mx, my = _mean(rx), _mean(ry)
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = math.fsum((a - mx) ** 2 for a in rx)
    syy = math.fsum((b - my) ** 2 for b in ry)
    r = sxy / math.sqrt(sxx * syy)
    df = len(x) - 2 - len(controls)
    t = r * math.sqrt(df / max(1e-300, 1 - r * r))
    return {"r": r, "df": df, "t": t, "p": p_t(t, df)}


def _partial(spec, cols):
    xs = [cols[i] for i in (spec.get("x") or []) if isinstance(i, str) and i in cols]
    zs = [cols[i] for i in (spec.get("z") or []) if isinstance(i, str) and i in cols and i not in (spec.get("x") or [])][:Z.MAX_PREDICTORS]
    if len(xs) != 2:
        raise AnalysisError("Choose exactly two scores to relate.")
    if not zs:
        raise AnalysisError("Choose at least one score to control for.")
    for c in xs + zs:
        if Z.kind_of(c) == "category":
            raise AnalysisError("%s has more than two groups. A partial correlation needs scores, numbers or two-answer questions." % _q(c["label"]))
        if Z.kind_of(c) == "binary":
            raise AnalysisError("%s has two answers. Use scores or numbers here." % _q(c["label"]))
    keep, vals = _pairs(*(xs + zs))
    vals = [[float(v) for v in col] for col in vals]
    n = len(keep)
    if n < len(zs) + 4:
        raise AnalysisError("There are too few people who answered all of these.")
    x, y, ctr = vals[0], vals[1], vals[2:]
    r0 = Z.pearson(x, y)
    if r0 is None:
        raise AnalysisError("One of the two scores has the same value for everyone, so it can't be correlated.")
    t0 = r0 * math.sqrt((n - 2) / max(1e-300, 1 - r0 * r0))
    zero = {"r": r0, "p": p_t(t0, n - 2)}
    pr = partial_r(x, y, ctr)
    cnames = ", ".join(_lowl(c["label"]) for c in zs)
    st = "r(%d) = %s, %s" % (pr["df"], nolead(pr["r"]), p_eq(pr["p"]))
    apa = ("Controlling for %s, %s %s with %s, %s (zero-order r = %s)." % (
        cnames, _lowl(xs[0]["label"]), ("was significantly %s correlated" % ("positively" if pr["r"] > 0 else "negatively")) if Z.sig_word(pr["p"]) else "was not significantly correlated",
        _lowl(xs[1]["label"]), st, nolead(zero["r"])))
    plain = ["Once %s %s held equal, the link between the two is %s (r = %s)." % (cnames, "is" if len(zs) == 1 else "are", Z.size_r(pr["r"]), nolead(pr["r"])),
             "Before that, it was %s (r = %s)." % (Z.size_r(zero["r"]), nolead(zero["r"]))]
    return {"test": "partial", "name": TESTS["partial"], "why": ["A partial correlation measures how two scores go together once other scores are held equal."],
            "assumptions": [], "n": n, "warnings": [], "apa": apa, "plain": plain,
            "tables": [_table("Partial correlation of %s and %s" % (xs[0]["label"], xs[1]["label"]), ["Controlling for", "r", "df", "p"],
                              [["Nothing (zero-order)", nolead(zero["r"]), n - 2, p_cell(zero["p"])],
                               [", ".join(c["label"] for c in zs), nolead(pr["r"]), pr["df"], p_cell(pr["p"])]])],
            "figures": {"r": pr["r"], "df": pr["df"], "p": pr["p"], "r0": zero["r"]}, "spss": SPSS["partial"]}


# ================================================================ odds ratio and relative risk
def risk2x2(a, b, c, d):
    """a: exposed with the outcome, b: exposed without, c: unexposed with, d: unexposed without"""
    out = {}
    a2, b2, c2, d2 = (a + .5, b + .5, c + .5, d + .5) if min(a, b, c, d) == 0 else (a, b, c, d)
    lor = math.log(a2 * d2 / (b2 * c2))
    se = math.sqrt(1 / a2 + 1 / b2 + 1 / c2 + 1 / d2)
    out["or"], out["or_ci"] = math.exp(lor), (math.exp(lor - Z975 * se), math.exp(lor + Z975 * se))
    r1, r0 = a2 / (a2 + b2), c2 / (c2 + d2)
    lrr = math.log(r1 / r0)
    se_rr = math.sqrt(b2 / (a2 * (a2 + b2)) + d2 / (c2 * (c2 + d2)))
    out["rr"], out["rr_ci"] = math.exp(lrr), (math.exp(lrr - Z975 * se_rr), math.exp(lrr + Z975 * se_rr))
    out["risk_exposed"], out["risk_unexposed"] = a / (a + b) if a + b else None, c / (c + d) if c + d else None
    out["rd"] = (out["risk_exposed"] - out["risk_unexposed"]) if out["risk_exposed"] is not None and out["risk_unexposed"] is not None else None
    return out


def _pick(cats, wanted, prefer):
    if wanted in cats:
        return wanted
    for p in prefer:
        for c in cats:
            if str(c).strip().lower() == p:
                return c
    return cats[-1]


def _risk(spec, cols):
    y = _need(cols, spec.get("y"), "the outcome (a question with two answers)")
    x = _need(cols, spec.get("x") if isinstance(spec.get("x"), str) else ((spec.get("x") or [None])[0]), "the exposure (a question with two answers)")
    for c in (y, x):
        if Z.kind_of(c) != "binary":
            raise AnalysisError("%s needs exactly two answers (for example Yes and No)." % _q(c["label"]))
    keep, (yv, xv) = _pairs(y, x)
    yc = [c for c in (y.get("cats") or []) if c in set(yv)] or sorted(set(yv), key=str)
    xc = [c for c in (x.get("cats") or []) if c in set(xv)] or sorted(set(xv), key=str)
    if len(yc) != 2 or len(xc) != 2:
        raise AnalysisError("Both questions need two answers among those who answered both.")
    event = _pick(yc, spec.get("event"), ("yes", "positive", "present", "1", "true"))
    exposed = _pick(xc, spec.get("exposed"), ("yes", "exposed", "1", "true", "positive", "present"))
    a = sum(1 for p, q in zip(yv, xv) if q == exposed and p == event)
    b = sum(1 for p, q in zip(yv, xv) if q == exposed and p != event)
    c = sum(1 for p, q in zip(yv, xv) if q != exposed and p == event)
    d = sum(1 for p, q in zip(yv, xv) if q != exposed and p != event)
    if not (a + b) or not (c + d):
        raise AnalysisError("One of the two groups is empty.")
    r = risk2x2(a, b, c, d)
    ch = Z.chi2_independence([[a, b], [c, d]])
    fisher = not ch["cochran_ok"]
    p = ch["fisher_p"] if fisher else ch["p"]
    unexp = [v for v in xc if v != exposed][0]
    ev = _lowl(y["label"])
    stat = "OR = %s, 95%% CI [%s, %s], %s" % (num(r["or"]), num(r["or_ci"][0]), num(r["or_ci"][1]), p_eq(p))
    sig = Z.sig_word(p)
    apa = ("Of those answering %s to %s, %s%% answered %s to %s, against %s%% of those answering %s. Their odds were %s times "
           "those of the %s group (%s); the relative risk was %s (95%% CI [%s, %s])." % (
               _q(exposed), _lowl(x["label"]), num(100 * r["risk_exposed"], 1), _q(event), ev, num(100 * r["risk_unexposed"], 1), _q(unexp),
               num(r["or"]), _q(unexp), stat, num(r["rr"]), num(r["rr_ci"][0]), num(r["rr_ci"][1])))
    plain = ["%s%% of the %s group had the outcome, against %s%% of the %s group." % (num(100 * r["risk_exposed"], 1), _q(exposed),
                                                                                   num(100 * r["risk_unexposed"], 1), _q(unexp)),
             ("If the two groups were really alike, a difference this large would come up %s (%s)." % (Z.chance_of(p), p_eq(p))) if sig else "The difference can’t be told apart from chance (%s)." % p_eq(p),
             "An odds ratio or relative risk above 1 means more of the outcome in the %s group; below 1, less." % _q(exposed)]
    warns = ["Some expected counts are below 5, so the p-value is Fisher’s exact test."] if fisher else []
    if min(a, b, c, d) == 0:
        warns.append("One cell is empty, so 0.5 was added to every cell to work out the ratios (Haldane’s correction).")
    return {"test": "risk", "name": TESTS["risk"], "why": ["Odds ratios and relative risks say how much more (or less) often an outcome happens in one group than another."],
            "assumptions": [{"name": "Expected counts of 5 or more", "result": "yes" if ch["cochran_ok"] else "no (Fisher’s exact test used)", "ok": ch["cochran_ok"]}],
            "n": a + b + c + d, "warnings": warns, "apa": apa, "plain": plain,
            "tables": [_table("%s by %s" % (y["label"], x["label"]), [x["label"], "%s: %s n (%%)" % (y["label"], event), "Other n (%)", "Total"],
                              [[exposed, "%d (%s)" % (a, num(100 * a / (a + b), 1)), "%d (%s)" % (b, num(100 * b / (a + b), 1)), a + b],
                               [unexp, "%d (%s)" % (c, num(100 * c / (c + d), 1)), "%d (%s)" % (d, num(100 * d / (c + d), 1)), c + d]]),
                       _table("Measures of association", ["Measure", "Value", "95% CI"],
                              [["Odds ratio", num(r["or"]), "%s to %s" % (num(r["or_ci"][0]), num(r["or_ci"][1]))],
                               ["Relative risk", num(r["rr"]), "%s to %s" % (num(r["rr_ci"][0]), num(r["rr_ci"][1]))],
                               ["Risk difference (%)", num(100 * r["rd"], 1), ""],
                               ["p (%s)" % ("Fisher’s exact" if fisher else "chi-square"), p_cell(p), ""]])],
            "figures": {"or": r["or"], "or_ci": r["or_ci"], "rr": r["rr"], "rr_ci": r["rr_ci"], "p": p, "a": a, "b": b, "c": c, "d": d},
            "spss": SPSS["risk"]}


# ================================================================ mediation
def _slope_simple(x, y):
    mx, my = _mean(x), _mean(y)
    sxx = math.fsum((a - mx) ** 2 for a in x)
    return math.fsum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx if sxx > 0 else 0.0


def _b_two(x, m, y):
    """the coefficient of m in y ~ x + m (closed form)"""
    mx, mm, my = _mean(x), _mean(m), _mean(y)
    sxx = math.fsum((a - mx) ** 2 for a in x)
    smm = math.fsum((a - mm) ** 2 for a in m)
    sxm = math.fsum((a - mx) * (b - mm) for a, b in zip(x, m))
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
    smy = math.fsum((a - mm) * (b - my) for a, b in zip(m, y))
    den = sxx * smm - sxm * sxm
    return (sxx * smy - sxm * sxy) / den if den > 0 else 0.0


def mediation(x, m, y, boots=2000, seed=90):
    fa = Z.ols(m, [[v] for v in x], ["x"])
    fb = Z.ols(y, [[a, b] for a, b in zip(x, m)], ["x", "m"])
    fc = Z.ols(y, [[v] for v in x], ["x"])
    a, sa = fa["coefs"][1]["B"], fa["coefs"][1]["se"]
    b, sb = fb["coefs"][2]["B"], fb["coefs"][2]["se"]
    cp = fb["coefs"][1]
    c = fc["coefs"][1]
    ind = a * b
    se_s = math.sqrt(b * b * sa * sa + a * a * sb * sb)
    zs = ind / se_s if se_s > 0 else None
    rng = random.Random(seed)
    n = len(x)
    est = []
    for _ in range(boots):
        idx = [rng.randrange(n) for _ in range(n)]
        bx, bm, by = [x[i] for i in idx], [m[i] for i in idx], [y[i] for i in idx]
        est.append(_slope_simple(bx, bm) * _b_two(bx, bm, by))
    est.sort()
    lo, hi = est[int(0.025 * boots)], est[min(boots - 1, int(math.ceil(0.975 * boots)) - 1)]
    return {"a": fa["coefs"][1], "b": fb["coefs"][2], "c": c, "cp": cp, "ind": ind, "sobel_se": se_s, "sobel_z": zs,
            "sobel_p": p_z(zs) if zs is not None else None, "boot_ci": (lo, hi), "boots": boots, "n": n,
            "r2_m": fa["r2"], "r2_y": fb["r2"]}


def _mediate(spec, cols):
    x = _need(cols, spec.get("x") if isinstance(spec.get("x"), str) else ((spec.get("x") or [None])[0]), "the cause (X)")
    m = _need(cols, spec.get("m"), "the go-between (M)")
    y = _need(cols, spec.get("y"), "the outcome (Y)")
    if len({x["id"], m["id"], y["id"]}) < 3:
        raise AnalysisError("Choose three different questions for X, M and Y.")
    for c, w in ((m, "The go-between"), (y, "The outcome")):
        _numeric(c, w)
    if Z.kind_of(x) == "category":
        raise AnalysisError("%s has more than two groups. X needs a score, a number or a question with two answers." % _q(x["label"]))
    keep, (xv, mv, yv) = _pairs(x, m, y)
    if Z.kind_of(x) == "binary":
        xc = [c for c in (x.get("cats") or []) if c in set(xv)] or sorted(set(xv), key=str)
        xv = [1.0 if v == xc[-1] else 0.0 for v in xv]
        coded = "%s coded 1, %s coded 0" % (_q(xc[-1]), _q(xc[0]))
    else:
        xv, coded = [float(v) for v in xv], None
    mv, yv = [float(v) for v in mv], [float(v) for v in yv]
    if len(keep) < 20:
        raise AnalysisError("A mediation analysis needs at least 20 people who answered all three.")
    r = mediation(xv, mv, yv, boots=2000 if len(keep) <= 1500 else 1000)
    lo, hi = r["boot_ci"]
    sig = (lo > 0 and hi > 0) or (lo < 0 and hi < 0)
    full = sig and not Z.sig_word(r["cp"]["p"])
    kind = ("full" if full else "partial") if sig else "none"
    path = lambda c: "B = %s, SE = %s, %s" % (num(c["B"]), num(c["se"]), p_eq(c["p"]))
    apa = ("The effect of %s on %s through %s was tested with %d bootstrap samples. %s predicted %s (a: %s), and %s predicted %s "
           "with %s held equal (b: %s). The indirect effect was %s, 95%% CI [%s, %s], %s; the direct effect was %s (c′: %s)." % (
               _lowl(x["label"]), _lowl(y["label"]), _lowl(m["label"]), r["boots"], _cap(x["label"]), _lowl(m["label"]), path(r["a"]),
               _cap(m["label"]), _lowl(y["label"]), _lowl(x["label"]), path(r["b"]), num(r["ind"], 3), num(lo, 3), num(hi, 3),
               "a significant indirect effect" if sig else "not significant (the interval holds 0)",
               "significant" if Z.sig_word(r["cp"]["p"]) else "not significant", path(r["cp"])))
    plain = [{"full": "The answers fit a link from %s to %s that runs through %s: with that held equal, no clear direct link is left." % (_lowl(x["label"]), _lowl(y["label"]), _lowl(m["label"])),
              "partial": "The answers fit a link from %s to %s that runs partly through %s; part of it is direct." % (_lowl(x["label"]), _lowl(y["label"]), _lowl(m["label"])),
              "none": "There is no clear sign that %s carries the link between %s and %s." % (_lowl(m["label"]), _lowl(x["label"]), _lowl(y["label"]))}[kind],
             "This is a pattern that fits your theory. Answers given at one time can’t show which came first, or rule out something else behind all three.",
             "The bootstrap interval of the indirect effect %s 0, which is what decides it." % ("does not include" if sig else "includes")]
    rows = [["a: X → M", num(r["a"]["B"]), num(r["a"]["se"]), num(r["a"]["t"]), p_cell(r["a"]["p"])],
            ["b: M → Y (X held equal)", num(r["b"]["B"]), num(r["b"]["se"]), num(r["b"]["t"]), p_cell(r["b"]["p"])],
            ["c: X → Y (total)", num(r["c"]["B"]), num(r["c"]["se"]), num(r["c"]["t"]), p_cell(r["c"]["p"])],
            ["c′: X → Y (direct)", num(r["cp"]["B"]), num(r["cp"]["se"]), num(r["cp"]["t"]), p_cell(r["cp"]["p"])]]
    return {"test": "mediation", "name": TESTS["mediation"],
            "why": ["A mediation analysis tests whether the link between one thing (X) and an outcome (Y) runs by way of a third (M)."],
            "assumptions": [], "n": r["n"], "warnings": ([("X: %s." % coded)] if coded else []) + [
                "Mediation shows a pattern the theory predicts; with data from one point in time it can’t prove the order of cause and effect."],
            "apa": apa, "plain": plain,
            "tables": [_table("Paths of the mediation model", ["Path", "B", "SE", "t", "p"], rows),
                       _table("Indirect effect", ["Effect", "Estimate", "Bootstrap 95% CI", "Sobel z", "Sobel p"],
                              [["a × b", num(r["ind"], 3), "%s to %s" % (num(lo, 3), num(hi, 3)), num(r["sobel_z"]), p_cell(r["sobel_p"])]],
                              "Note. %d percentile bootstrap samples." % r["boots"])],
            "figures": {"a": r["a"]["B"], "b": r["b"]["B"], "c": r["c"]["B"], "cp": r["cp"]["B"], "indirect": r["ind"], "ci": [lo, hi],
                        "sobel_z": r["sobel_z"], "sobel_p": r["sobel_p"]}, "spss": SPSS["mediation"]}


# ================================================================ Cohen's kappa
def kappa(r1, r2):
    cats = list(dict.fromkeys(list(r1) + list(r2)))
    n = len(r1)
    po = sum(1 for a, b in zip(r1, r2) if a == b) / n
    pa = {c: sum(1 for a in r1 if a == c) / n for c in cats}
    pb = {c: sum(1 for b in r2 if b == c) / n for c in cats}
    pe = math.fsum(pa[c] * pb[c] for c in cats)
    if pe >= 1:
        raise AnalysisError("Both raters gave the same single answer every time, so agreement can't be measured.")
    k = (po - pe) / (1 - pe)
    se0 = math.sqrt(max(0.0, pe + pe * pe - math.fsum(pa[c] * pb[c] * (pa[c] + pb[c]) for c in cats))) / ((1 - pe) * math.sqrt(n))
    zv = k / se0 if se0 > 0 else None
    return {"kappa": k, "po": po, "pe": pe, "z": zv, "p": p_z(zv) if zv is not None else None, "n": n, "cats": cats}


def kappa_w(r1, r2, order, quadratic=True):
    """11: kappa with its 95% interval (Fleiss, Cohen & Everitt 1969), and for ordered ratings the weighted kappa (Cohen 1968;
    squared distances), where one step apart is a near miss and four steps apart a real one"""
    k, n = len(order), len(r1)
    at = {c: i for i, c in enumerate(order)}
    P = [[0.0] * k for _ in range(k)]
    for a, b in zip(r1, r2):
        P[at[a]][at[b]] += 1.0 / n
    W = [[(1 - ((i - j) / float(k - 1)) ** 2) if quadratic else float(i == j) for j in range(k)] for i in range(k)]
    pr, pc = [sum(r) for r in P], [sum(P[i][j] for i in range(k)) for j in range(k)]
    po = math.fsum(W[i][j] * P[i][j] for i in range(k) for j in range(k))
    pe = math.fsum(W[i][j] * pr[i] * pc[j] for i in range(k) for j in range(k))
    if pe >= 1:
        return None
    wr = [math.fsum(pc[j] * W[i][j] for j in range(k)) for i in range(k)]
    wc = [math.fsum(pr[i] * W[i][j] for i in range(k)) for j in range(k)]
    v = math.fsum(P[i][j] * (W[i][j] * (1 - pe) - (wr[i] + wc[j]) * (1 - po)) ** 2 for i in range(k) for j in range(k)) - (po * pe - 2 * pe + po) ** 2
    est, se = (po - pe) / (1 - pe), math.sqrt(max(0.0, v) / n) / (1 - pe) ** 2
    return {"est": est, "se": se, "ci": [max(-1.0, est - 1.959964 * se), min(1.0, est + 1.959964 * se)]}


def _kappa_word(k):
    return ("almost perfect" if k > .8 else "substantial" if k > .6 else "moderate" if k > .4 else "fair" if k > .2
            else "slight" if k > 0 else "no better than chance")


def _agree(spec, cols):
    a = _need(cols, spec.get("x") if isinstance(spec.get("x"), str) else ((spec.get("x") or [None])[0]), "the first rater")
    b = _need(cols, spec.get("y"), "the second rater")
    if a["id"] == b["id"]:
        raise AnalysisError("Choose two different questions, one for each rater.")
    ordered = a["kind"] == "scale" and b["kind"] == "scale" and a.get("scale") == b.get("scale")
    a, b = Z.as_category(a), Z.as_category(b)
    keep, (av, bv) = _pairs(a, b)
    if len(keep) < 10:
        raise AnalysisError("Agreement needs at least 10 cases rated by both.")
    k = kappa([str(v) for v in av], [str(v) for v in bv])
    names = [str(x) for x in (a.get("cats") or [])] if ordered else k["cats"]
    names += [x for x in k["cats"] if x not in names]
    k["cats"] = [x for x in names if x in k["cats"]] if not ordered else names
    plain_k = kappa_w([str(v) for v in av], [str(v) for v in bv], k["cats"], quadratic=False)
    kw_ = kappa_w([str(v) for v in av], [str(v) for v in bv], names) if ordered and len(names) > 2 else None
    apa = "Agreement between %s and %s was %s, κ = %s, 95%% CI [%s, %s], %s (%s%% of cases rated the same)." % (
        _lowl(a["label"]), _lowl(b["label"]), _kappa_word(k["kappa"]), nolead(k["kappa"], 3), nolead(plain_k["ci"][0]), nolead(plain_k["ci"][1]), p_eq(k["p"]), num(100 * k["po"], 1))
    if kw_:
        apa += " Counting near misses in part, as suits ordered ratings, agreement was %s, weighted κ = %s, 95%% CI [%s, %s]." % (
            _kappa_word(kw_["est"]), nolead(kw_["est"], 3), nolead(kw_["ci"][0]), nolead(kw_["ci"][1]))
    cross = [[ca] + [sum(1 for x, y in zip(av, bv) if str(x) == ca and str(y) == cb) for cb in k["cats"]] for ca in k["cats"]]
    return {"test": "kappa", "name": TESTS["kappa"], "why": ["Cohen’s kappa measures agreement between two raters beyond what chance alone would give."],
            "assumptions": [], "n": k["n"], "warnings": [], "apa": apa,
            "plain": ["The two agree on %s%% of cases; once chance agreement is taken out, agreement is %s (κ = %s)." % (
                num(100 * k["po"], 1), _kappa_word(k["kappa"]), nolead(k["kappa"], 3))] + (["With near misses counted in part, agreement is %s (weighted κ = %s). For ordered ratings this is the one to report." % (_kappa_word(kw_["est"]), nolead(kw_["est"], 3))] if kw_ else []),
            "tables": [_table("%s against %s" % (a["label"], b["label"]), [a["label"] + " \\ " + b["label"]] + k["cats"], cross),
                       _table("Agreement", ["Measure", "Value"], [["Observed agreement (%)", num(100 * k["po"], 1)], ["Chance agreement (%)", num(100 * k["pe"], 1)],
                                                                 ["Cohen’s κ", nolead(k["kappa"], 3)], ["95% CI of κ", "[%s, %s]" % (nolead(plain_k["ci"][0]), nolead(plain_k["ci"][1]))]]
                              + ([["Weighted κ (squared weights)", nolead(kw_["est"], 3)], ["95% CI of weighted κ", "[%s, %s]" % (nolead(kw_["ci"][0]), nolead(kw_["ci"][1]))]] if kw_ else [])
                              + [["z", num(k["z"])], ["p", p_cell(k["p"])]],
                              "Note. κ above .60 is usually read as substantial agreement, above .80 as almost perfect (Landis & Koch, 1977).")],
            "figures": {"kappa": k["kappa"], "kappa_ci": plain_k["ci"], "kappa_w": kw_["est"] if kw_ else None, "kappa_w_ci": kw_["ci"] if kw_ else None, "po": k["po"], "pe": k["pe"], "z": k["z"], "p": k["p"]}, "spss": SPSS["kappa"]}


# ================================================================ registered with 8.0
TESTS = {"efa": "Exploratory factor analysis", "anova2": "Two-way ANOVA", "partial": "Partial correlation",
         "risk": "Odds ratio and relative risk", "mediation": "Mediation analysis", "kappa": "Cohen’s kappa"}
SPSS = {
    "efa": ["Analyze → Dimension Reduction → Factor", "Descriptives: KMO and Bartlett’s test of sphericity",
            "Extraction: Principal components, eigenvalues over 1; Rotation: Varimax", "Options: Sorted by size, suppress small coefficients (.30)"],
    "anova2": ["Analyze → General Linear Model → Univariate", "Dependent Variable: the score; Fixed Factor(s): the two groupings",
               "Options: Descriptive statistics, Estimates of effect size, Homogeneity tests"],
    "partial": ["Analyze → Correlate → Partial", "Variables: the two scores; Controlling for: the others", "Options: Zero-order correlations"],
    "risk": ["Analyze → Descriptive Statistics → Crosstabs", "Rows: the exposure; Columns: the outcome", "Statistics: Chi-square, Risk"],
    "mediation": ["Analyze → Regression → PROCESS (Hayes), model 4", "Y: the outcome; X: the cause; M: the go-between; 5,000 bootstrap samples"],
    "kappa": ["Analyze → Descriptive Statistics → Crosstabs", "Rows: the first rater; Columns: the second rater", "Statistics: Kappa"],
}
AIMS = {"factor": _factor, "twoway": _twoway, "partial": _partial, "risk": _risk, "mediate": _mediate, "agree": _agree}


def register():
    Z.TESTS.update(TESTS)
    Z.SPSS.update(SPSS)
    Z.AIMS.update(AIMS)


register()
