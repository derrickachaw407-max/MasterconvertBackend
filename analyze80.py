"""Academic-Home 8.0: the standard statistical tests of a research project, worked out by code (no AI).

The owner, 5 Dec 2026 15:01: "Give the app all the standard and the basic needs of research tools, In other for it to be
used to make any research and with guidance if users are not all that oriented. It should be able to suggestions with/and
ask questions when needed." A quantitative chapter four rests on these tests. Every figure here is worked out by code, as
SPSS works it out, and tests/test_analyze80.py holds each one to scipy and statsmodels (the server itself has neither:
this module is pure Python, for Python 3.11).

    columns(headers, rows, opts)        each column as numbers, as categories, or as a rating scale with its scores
    choose(aim, y_kind, groups, paired) which test fits the question and the data, why, and the one to use if it doesn't
    run(spec, headers, rows)            one analysis: its figures, its assumptions checked, APA tables and sentences

Privacy (as analysis70): the rows are read for one request, never kept, never logged and never sent on: only the results
leave this module. Nothing here calls the AI.
"""
import math
import re
from statistics import NormalDist

import analysis70 as A
import dist11 as D11                # 11: intervals of effects
import exact11 as E11               # 11: p counted, not approximated, in small samples
from stats66 import ibeta, p_t, p_f, p_chi2, p_z

_N01 = NormalDist()
ALPHA = 0.05
MAX_PREDICTORS = 15
MAX_GROUPS = 12
MAX_ITEMS = 60


class AnalysisError(ValueError):
    """Something about the data or the request the person should be told (its message is for them)."""


# ================================================================ numbers
def _mean(xs):
    return math.fsum(xs) / len(xs)


def _var(xs, m=None):
    n = len(xs)
    if n < 2:
        return 0.0
    m = _mean(xs) if m is None else m
    return math.fsum((x - m) ** 2 for x in xs) / (n - 1)


def _sd(xs, m=None):
    return math.sqrt(_var(xs, m))


def _pct_point(sorted_xs, p):
    """SPSS's percentile (HAVERAGE: the weighted average at (n + 1)p)."""
    n = len(sorted_xs)
    if n == 0:
        return None
    h = p * (n + 1)
    if h <= 1:
        return sorted_xs[0]
    if h >= n:
        return sorted_xs[-1]
    lo = int(math.floor(h))
    return sorted_xs[lo - 1] + (h - lo) * (sorted_xs[lo] - sorted_xs[lo - 1])


def _median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def ranks(xs):
    """Average ranks (1-based) and the sizes of the tied groups."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    ties = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return r, ties


def z_q(p):
    """The standard normal quantile (Wichura's AS 241, Python's own)."""
    return _N01.inv_cdf(min(max(p, 1e-300), 1 - 1e-16))


def t_cdf(t, df):
    """P(T <= t)."""
    if df <= 0:
        return None
    p2 = p_t(t, df)
    return 1 - p2 / 2 if t >= 0 else p2 / 2


def t_q(p, df):
    """t with P(T <= t) = p (for 0 < p < 1)."""
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_q(1 - p, df)
    target = 2 * (1 - p)                            # the two-tailed p of the t looked for
    lo, hi = 0.0, max(10.0, abs(z_q(p)) * 4)
    while p_t(hi, df) > target and hi < 1e7:
        lo, hi = hi, hi * 4
    for _ in range(200):
        mid = (lo + hi) / 2
        if p_t(mid, df) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-13 * max(1.0, hi):
            break
    return (lo + hi) / 2


def norm_cdf(x):
    return _N01.cdf(x)


def chi2_cdf_upper(x, df):
    return float(p_chi2(x, df))


# ---------------------------------------------------------------- the studentized range (R's ptukey, Copenhaver & Holland 1988)
_XLEG = (0.981560634246719250690549090149, 0.904117256370474856678465866119, 0.769902674194304687036893833213,
         0.587317954286617447296702418941, 0.367831498998180193752691536644, 0.125233408511468915472441369464)
_ALEG = (0.047175336386511827194615961485, 0.106939325995318430960254718194, 0.160078328543346226334652529543,
         0.203167426723065921749064455810, 0.233492536538354808760849898925, 0.249147045813402785000562436043)
_XLEGQ = (0.989400934991649932596154173450, 0.944575023073232576077988415535, 0.865631202387831743880467897712,
          0.755404408355003033895101194847, 0.617876244402643748446671764049, 0.458016777657227386342419442984,
          0.281603550779258913230460501460, 0.950125098376374401853193354250e-1)
_ALEGQ = (0.271524594117540948517805724560e-1, 0.622535239386478928628438369944e-1, 0.951585116824927848099251076022e-1,
          0.124628971255533872052476282192, 0.149595988816576732081501730547, 0.169156519395002538189312079030,
          0.182603415044923588866763667969, 0.189450610455068496285396723208)


def _wprob(w, rr, cc):
    nleg, ihalf = 12, 6
    C1, C2, C3 = -30.0, -50.0, 60.0
    bb, wlar, wincr1, wincr2 = 8.0, 3.0, 2.0, 3.0
    qsqz = w * 0.5
    if qsqz >= bb:
        return 1.0
    pr_w = 2 * norm_cdf(qsqz) - 1.0
    pr_w = pr_w ** cc if pr_w >= math.exp(C2 / cc) else 0.0
    wincr = wincr1 if w > wlar else wincr2
    blb = qsqz
    binc = (bb - qsqz) / wincr
    bub = blb + binc
    einsum = 0.0
    cc1 = cc - 1.0
    wi = 1
    while wi <= wincr:
        elsum = 0.0
        a = 0.5 * (bub + blb)
        b = 0.5 * (bub - blb)
        for jj in range(1, nleg + 1):
            if ihalf < jj:
                j = (nleg - jj) + 1
                xx = _XLEG[j - 1]
            else:
                j = jj
                xx = -_XLEG[j - 1]
            c = b * xx
            ac = a + c
            qexpo = ac * ac
            if qexpo > C3:
                break
            pplus = 2 * norm_cdf(ac)
            pminus = 2 * norm_cdf(ac - w)
            rinsum = pplus * 0.5 - pminus * 0.5
            if rinsum >= math.exp(C1 / cc1):
                rinsum = (_ALEG[j - 1] * math.exp(-(0.5 * qexpo))) * rinsum ** cc1
                elsum += rinsum
        elsum *= ((2.0 * b) * cc) / math.sqrt(2 * math.pi)
        einsum += elsum
        blb = bub
        bub += binc
        wi += 1
    pr_w += einsum
    if pr_w <= math.exp(C1 / rr):
        return 0.0
    pr_w = pr_w ** rr
    return 1.0 if pr_w >= 1.0 else pr_w


def ptukey(q, nmeans, df, nranges=1):
    """P(Q <= q) for the studentized range of nmeans means on df degrees of freedom."""
    if q <= 0:
        return 0.0
    if df < 2 or nmeans < 2:
        return None
    if math.isinf(q):
        return 1.0
    rr, cc = float(nranges), float(nmeans)
    if df > 25000:
        return _wprob(q, rr, cc)
    nlegq, ihalfq = 16, 8
    eps1, eps2 = -30.0, 1.0e-14
    f2 = df * 0.5
    f2lf = ((f2 * math.log(df)) - (df * math.log(2))) - math.lgamma(f2)
    f21 = f2 - 1.0
    ff4 = df * 0.25
    ulen = 1.0 if df <= 100 else 0.5 if df <= 800 else 0.25 if df <= 5000 else 0.125
    f2lf += math.log(ulen)
    ans = 0.0
    otsum = 0.0
    for i in range(1, 51):
        otsum = 0.0
        twa1 = (2 * i - 1) * ulen
        for jj in range(1, nlegq + 1):
            if ihalfq < jj:
                j = jj - ihalfq - 1
                t1 = (f2lf + (f21 * math.log(twa1 + (_XLEGQ[j] * ulen)))) - (((_XLEGQ[j] * ulen) + twa1) * ff4)
            else:
                j = jj - 1
                t1 = (f2lf + (f21 * math.log(twa1 - (_XLEGQ[j] * ulen)))) + (((_XLEGQ[j] * ulen) - twa1) * ff4)
            if t1 >= eps1:
                if ihalfq < jj:
                    qsqz = q * math.sqrt(((_XLEGQ[j] * ulen) + twa1) * 0.5)
                else:
                    qsqz = q * math.sqrt(((-(_XLEGQ[j] * ulen)) + twa1) * 0.5)
                wprb = _wprob(qsqz, rr, cc)
                otsum += (wprb * _ALEGQ[j]) * math.exp(t1)
        if i * ulen >= 1.0 and otsum <= eps2:
            break
        ans += otsum
    return min(1.0, ans)


_QT = {}


def qtukey(p, nmeans, df):
    """q with ptukey(q) = p (kept for the same p, number of means and df: Tukey's test asks once a table)."""
    key = (p, nmeans, round(df, 6))
    if key in _QT:
        return _QT[key]
    lo, hi = 0.0, 8.0
    while ptukey(hi, nmeans, df) < p and hi < 1e4:
        lo, hi = hi, hi * 2
    # the secant on the bracket, then bisection when it stalls
    flo, fhi = ptukey(lo, nmeans, df) - p, ptukey(hi, nmeans, df) - p
    for _ in range(60):
        mid = hi - fhi * (hi - lo) / (fhi - flo) if fhi != flo else (lo + hi) / 2
        if not (lo < mid < hi):
            mid = (lo + hi) / 2
        fm = ptukey(mid, nmeans, df) - p
        if abs(fm) < 1e-12 or hi - lo < 1e-10:
            lo = hi = mid
            break
        if fm < 0:
            lo, flo = mid, fm
            fhi /= 2                                            # (Illinois: the side kept twice is halved)
        else:
            hi, fhi = mid, fm
            flo /= 2
    q = (lo + hi) / 2
    if len(_QT) > 2000:
        _QT.clear()
    _QT[key] = q
    return q


# ---------------------------------------------------------------- Shapiro-Wilk (Royston's AS R94, as R's swilk.c and scipy)
def _poly(cc, x):
    ret = cc[0]
    if len(cc) > 1:
        p = x * cc[-1]
        for j in range(len(cc) - 2, 0, -1):
            p = (p + cc[j]) * x
        ret += p
    return ret


def shapiro(xs):
    """-> (W, p) or None (fewer than 3 values, more than 5000, or all the same)."""
    x = sorted(float(v) for v in xs)
    n = len(x)
    if n < 3 or n > 5000:
        return None
    rng = x[-1] - x[0]
    if rng < 1e-19 * max(1.0, abs(x[0])):
        return None
    nn2 = n // 2
    a = [0.0] * (nn2 + 1)                                       # 1-based
    small = 1e-19
    g = (-2.273, .459)
    c1 = (0., .221157, -.147981, -2.07119, 4.434685, -2.706056)
    c2 = (0., .042981, -.293762, -1.752461, 5.682633, -3.582633)
    c3 = (.544, -.39978, .025054, -6.714e-4)
    c4 = (1.3822, -.77857, .062767, -.0020322)
    c5 = (-1.5861, -.31082, -.083751, .0038915)
    c6 = (-.4803, -.082676, .0030302)
    an = float(n)
    if n == 3:
        a[1] = math.sqrt(0.5)
    else:
        an25 = an + .25
        summ2 = 0.0
        for i in range(1, nn2 + 1):
            a[i] = z_q((i - .375) / an25)
            summ2 += a[i] * a[i]
        summ2 *= 2.
        ssumm2 = math.sqrt(summ2)
        rsn = 1. / math.sqrt(an)
        a1 = _poly(c1, rsn) - a[1] / ssumm2
        if n > 5:
            i1 = 3
            a2 = -a[2] / ssumm2 + _poly(c2, rsn)
            fac = math.sqrt((summ2 - 2. * (a[1] * a[1]) - 2. * (a[2] * a[2])) / (1. - 2. * (a1 * a1) - 2. * (a2 * a2)))
            a[2] = a2
        else:
            i1 = 2
            fac = math.sqrt((summ2 - 2. * (a[1] * a[1])) / (1. - 2. * (a1 * a1)))
        a[1] = a1
        for i in range(i1, nn2 + 1):
            a[i] /= -fac
    # W: the squared correlation of the ordered values with the coefficients (computed as 1 - W for precision)
    coef = []
    for i in range(n):
        j = n - 1 - i
        if i < j:
            coef.append(-a[i + 1])
        elif i > j:
            coef.append(a[j + 1])
        else:
            coef.append(0.0)
    sa = math.fsum(coef) / n
    sx = math.fsum(v / rng for v in x) / n
    ssa = ssx = sax = 0.0
    for i in range(n):
        asa = coef[i] - sa
        xsx = x[i] / rng - sx
        ssa += asa * asa
        ssx += xsx * xsx
        sax += asa * xsx
    ssassx = math.sqrt(ssa * ssx)
    w1 = (ssassx - sax) * (ssassx + sax) / (ssa * ssx)
    w = 1. - w1
    if n == 3:
        pi6, stqr = 1.90985931710274, 1.04719755119660
        pw = pi6 * (math.asin(math.sqrt(max(0.0, min(1.0, w)))) - stqr)
        return w, max(0.0, min(1.0, pw))
    if w1 <= 0:
        return w, 1.0
    y = math.log(w1)
    xx = math.log(an)
    if n <= 11:
        gamma = _poly(g, an)
        if y >= gamma:
            return w, 1e-99
        y = -math.log(gamma - y)
        m = _poly(c3, an)
        s = math.exp(_poly(c4, an))
    else:
        m = _poly(c5, xx)
        s = math.exp(_poly(c6, xx))
    pw = 1 - norm_cdf((y - m) / s)
    return w, max(0.0, min(1.0, pw))


# ================================================================ the tests (the figures alone)
def describe(xs):
    xs = [float(v) for v in xs]
    n = len(xs)
    if not n:
        return None
    m = _mean(xs)
    s = _sd(xs, m) if n > 1 else 0.0
    srt = sorted(xs)
    out = {"n": n, "mean": m, "sd": s, "se": s / math.sqrt(n) if n else 0.0, "median": _median(xs), "min": srt[0], "max": srt[-1],
           "q1": _pct_point(srt, .25), "q3": _pct_point(srt, .75)}
    if n > 1:
        tc = t_q(0.975, n - 1)
        out.update(ci=(m - tc * out["se"], m + tc * out["se"]))
    if n >= 3 and s > 0:
        z3 = math.fsum(((x - m) / s) ** 3 for x in xs)
        out["skew"] = n / ((n - 1) * (n - 2)) * z3
        out["skew_se"] = math.sqrt(6.0 * n * (n - 1) / ((n - 2) * (n + 1) * (n + 3)))
        if n >= 4:
            z4 = math.fsum(((x - m) / s) ** 4 for x in xs)
            out["kurt"] = n * (n + 1) / ((n - 1) * (n - 2) * (n - 3)) * z4 - 3.0 * (n - 1) ** 2 / ((n - 2) * (n - 3))
            out["kurt_se"] = 2 * out["skew_se"] * math.sqrt((n * n - 1.0) / ((n - 3) * (n + 5)))
    return out


def levene(groups, center="mean"):
    """Levene's test as SPSS's 'Based on Mean' (center='median': Brown-Forsythe). -> (F, df1, df2, p)"""
    gs = [list(map(float, g)) for g in groups if len(g)]
    k = len(gs)
    N = sum(len(g) for g in gs)
    if k < 2 or N - k < 1:
        return None
    zs = []
    for g in gs:
        c = _mean(g) if center == "mean" else _median(g)
        zs.append([abs(x - c) for x in g])
    allz = [z for g in zs for z in g]
    zbar = _mean(allz)
    means = [_mean(g) for g in zs]
    ssb = math.fsum(len(g) * (m - zbar) ** 2 for g, m in zip(zs, means))
    ssw = math.fsum((z - m) ** 2 for g, m in zip(zs, means) for z in g)
    if ssw <= 0:
        return None
    F = (ssb / (k - 1)) / (ssw / (N - k))
    return F, k - 1, N - k, float(p_f(F, k - 1, N - k))


def t_independent(a, b):
    a, b = [float(x) for x in a], [float(x) for x in b]
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        raise AnalysisError("Each group needs at least two people with an answer.")
    ma, mb, va, vb = _mean(a), _mean(b), _var(a), _var(b)
    diff = ma - mb
    df = na + nb - 2
    sp2 = ((na - 1) * va + (nb - 1) * vb) / df
    se = math.sqrt(sp2 * (1.0 / na + 1.0 / nb))
    se_w = math.sqrt(va / na + vb / nb)
    if se <= 0 or se_w <= 0:
        raise AnalysisError("Every answer in both groups is the same, so there is no difference to test.")
    t = diff / se
    df_w = se_w ** 4 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    t_w = diff / se_w
    tc, tcw = t_q(0.975, df), t_q(0.975, df_w)
    sp = math.sqrt(sp2)
    d = diff / sp if sp > 0 else None
    return {"na": na, "nb": nb, "ma": ma, "mb": mb, "sda": math.sqrt(va), "sdb": math.sqrt(vb), "diff": diff,
            "pooled": {"t": t, "df": df, "p": float(p_t(t, df)), "se": se, "ci": (diff - tc * se, diff + tc * se)},
            "welch": {"t": t_w, "df": df_w, "p": float(p_t(t_w, df_w)), "se": se_w, "ci": (diff - tcw * se_w, diff + tcw * se_w)},
            "d": d, "g": (d * (1 - 3.0 / (4 * (na + nb) - 9))) if d is not None else None, "levene": levene([a, b])}


def t_paired(a, b):
    """a and b: the same people's two answers (first, second). The difference is first - second, as SPSS gives it."""
    pairs = [(float(x), float(y)) for x, y in zip(a, b)]
    n = len(pairs)
    if n < 2:
        raise AnalysisError("At least two people need both answers.")
    d = [x - y for x, y in pairs]
    md, sdd = _mean(d), _sd(d)
    if sdd <= 0:
        raise AnalysisError("Every person's two answers differ by the same amount, so the test can't be worked out.")
    se = sdd / math.sqrt(n)
    t = md / se
    df = n - 1
    tc = t_q(0.975, df)
    xa, xb = [p[0] for p in pairs], [p[1] for p in pairs]
    r = pearson(xa, xb) if n > 2 else None
    return {"n": n, "ma": _mean(xa), "mb": _mean(xb), "sda": _sd(xa), "sdb": _sd(xb), "md": md, "sdd": sdd, "se": se, "t": t,
            "df": df, "p": float(p_t(t, df)), "ci": (md - tc * se, md + tc * se), "dz": md / sdd, "r": r}


def t_one(x, mu):
    x = [float(v) for v in x]
    n = len(x)
    if n < 2:
        raise AnalysisError("At least two answers are needed.")
    m, s = _mean(x), _sd(x)
    if s <= 0:
        raise AnalysisError("Every answer is the same, so the test can't be worked out.")
    se = s / math.sqrt(n)
    t = (m - mu) / se
    df = n - 1
    tc = t_q(0.975, df)
    return {"n": n, "mean": m, "sd": s, "se": se, "mu": mu, "md": m - mu, "t": t, "df": df, "p": float(p_t(t, df)),
            "ci": (m - mu - tc * se, m - mu + tc * se), "d": (m - mu) / s}


def anova_oneway(groups):
    """groups: [[values]] -> the ANOVA table, Welch's test, eta and omega squared."""
    gs = [[float(x) for x in g] for g in groups]
    if any(len(g) < 2 for g in gs) or len(gs) < 2:
        raise AnalysisError("Each group needs at least two people with an answer.")
    k = len(gs)
    N = sum(len(g) for g in gs)
    ms = [_mean(g) for g in gs]
    vs = [_var(g) for g in gs]
    gm = math.fsum(x for g in gs for x in g) / N
    ssb = math.fsum(len(g) * (m - gm) ** 2 for g, m in zip(gs, ms))
    ssw = math.fsum((x - m) ** 2 for g, m in zip(gs, ms) for x in g)
    sst = ssb + ssw
    dfb, dfw = k - 1, N - k
    if ssw <= 0:
        raise AnalysisError("Within every group the answers are all the same, so the test can't be worked out.")
    msb, msw = ssb / dfb, ssw / dfw
    F = msb / msw
    out = {"k": k, "N": N, "ns": [len(g) for g in gs], "means": ms, "sds": [math.sqrt(v) for v in vs], "ssb": ssb, "ssw": ssw,
           "sst": sst, "dfb": dfb, "dfw": dfw, "msb": msb, "msw": msw, "F": F, "p": float(p_f(F, dfb, dfw)), "eta2": ssb / sst if sst > 0 else 0.0,
           "omega2": (ssb - dfb * msw) / (sst + msw) if sst + msw > 0 else 0.0, "levene": levene(gs)}
    # Welch's test (Welch 1951): for groups whose variances differ
    if all(v > 0 for v in vs):
        w = [len(g) / v for g, v in zip(gs, vs)]
        W = math.fsum(w)
        mw = math.fsum(wi * m for wi, m in zip(w, ms)) / W
        Aw = math.fsum(wi * (m - mw) ** 2 for wi, m in zip(w, ms)) / (k - 1)
        lam = math.fsum((1 - wi / W) ** 2 / (len(g) - 1) for wi, g in zip(w, gs))
        Bw = 1 + 2.0 * (k - 2) / (k * k - 1) * lam
        Fw = Aw / Bw
        df2w = (k * k - 1) / (3.0 * lam) if lam > 0 else float("inf")
        out["welch"] = {"F": Fw, "df1": k - 1, "df2": df2w, "p": float(p_f(Fw, k - 1, df2w))}
    return out


def posthoc(groups, names, how="tukey"):
    """Pairwise comparisons after a one-way ANOVA: 'tukey' (Tukey's HSD, Tukey-Kramer for unequal groups), 'games' (Games-
    Howell, for unequal variances) or 'bonferroni' (SPSS's: t on the pooled error, p times the number of pairs)."""
    gs = [[float(x) for x in g] for g in groups]
    k = len(gs)
    N = sum(len(g) for g in gs)
    ms = [_mean(g) for g in gs]
    vs = [_var(g) for g in gs]
    ns = [len(g) for g in gs]
    dfw = N - k
    msw = math.fsum((x - m) ** 2 for g, m in zip(gs, ms) for x in g) / dfw
    m_pairs = k * (k - 1) // 2
    out = []
    for i in range(k):
        for j in range(i + 1, k):
            diff = ms[i] - ms[j]
            if how == "games":
                se2 = vs[i] / ns[i] + vs[j] / ns[j]
                se = math.sqrt(se2)
                df = se2 ** 2 / ((vs[i] / ns[i]) ** 2 / (ns[i] - 1) + (vs[j] / ns[j]) ** 2 / (ns[j] - 1)) if se2 > 0 else dfw
                q = abs(diff) / (se / math.sqrt(2)) if se > 0 else float("inf")
                p = 1 - ptukey(q, k, df)
                qc = qtukey(0.95, k, df)
                half = qc * se / math.sqrt(2)
            elif how == "bonferroni":
                se = math.sqrt(msw * (1.0 / ns[i] + 1.0 / ns[j]))
                t = diff / se if se > 0 else float("inf")
                p = min(1.0, float(p_t(t, dfw)) * m_pairs)
                half = t_q(1 - 0.05 / (2 * m_pairs), dfw) * se
            else:
                se = math.sqrt(msw * (1.0 / ns[i] + 1.0 / ns[j]))
                q = abs(diff) / (se / math.sqrt(2)) if se > 0 else float("inf")
                p = 1 - ptukey(q, k, dfw)
                half = qtukey(0.95, k, dfw) * se / math.sqrt(2)
            out.append({"a": names[i], "b": names[j], "diff": diff, "se": se, "p": max(0.0, min(1.0, p)),
                        "ci": (diff - half, diff + half)})
    return out


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = _mean(x), _mean(y)
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = math.fsum((a - mx) ** 2 for a in x)
    syy = math.fsum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return None
    return max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))


def correlation(x, y, method="pearson"):
    x, y = [float(v) for v in x], [float(v) for v in y]
    n = len(x)
    if n < 3:
        raise AnalysisError("At least three people need both answers.")
    if method == "spearman":
        rx, _ = ranks(x)
        ry, _ = ranks(y)
        r = pearson(rx, ry)
    elif method == "kendall":
        return kendall_tau_b(x, y)
    else:
        r = pearson(x, y)
    if r is None:
        raise AnalysisError("One of the two has the same answer for everyone, so there is no relationship to measure.")
    df = n - 2
    p = 0.0 if abs(r) >= 1 else float(p_t(r * math.sqrt(df / (1 - r * r)), df))
    out = {"method": method, "n": n, "r": r, "df": df, "p": p, "p_asym": p, "how": None}
    if method == "spearman" and n <= 12:
        px, how = E11.spearman(rx, ry)
        out.update(p=px, how=how)
    if n > 3 and abs(r) < 1:
        z = math.atanh(r)
        h = 1.959963984540054 / math.sqrt(n - 3)
        out["ci"] = (math.tanh(z - h), math.tanh(z + h))
    return out


def _kendall_pairs(x, y):
    """How many pairs of people go the same way, the other way, tie on x alone and tie on y alone: Knight (1966), by sorting,
    since a file may hold 20,000 rows and looking at every pair of them is 200 million looks."""
    n = len(x)
    order = sorted(range(n), key=lambda i: (x[i], y[i]))
    def tied(keys):
        total = run = 0
        last = None
        for k in keys:
            run = run + 1 if k == last else 0
            last = k
            total += run
        return total
    n1, n3 = tied(x[i] for i in order), tied((x[i], y[i]) for i in order)
    ys, nd, step = [y[i] for i in order], 0, 1
    while step < n:                               # a merge sort of y: each answer that jumps over others is that many pairs the other way
        out = []
        for lo in range(0, n, 2 * step):
            a, b = ys[lo:lo + step], ys[lo + step:lo + 2 * step]
            i = j = 0
            while i < len(a) and j < len(b):
                if b[j] < a[i]:
                    nd += len(a) - i
                    out.append(b[j])
                    j += 1
                else:
                    out.append(a[i])
                    i += 1
            out += a[i:] + b[j:]
        ys, step = out, 2 * step
    n2 = tied(ys)
    nc = n * (n - 1) // 2 - n1 - n2 + n3 - nd
    return nc, nd, n1 - n3, n2 - n3


def kendall_tau_b(x, y):
    n = len(x)
    nc, nd, tx, ty = _kendall_pairs(x, y)
    denom = math.sqrt((nc + nd + tx) * (nc + nd + ty))
    if denom <= 0:
        raise AnalysisError("One of the two has the same answer for everyone, so there is no relationship to measure.")
    tau = (nc - nd) / denom
    # the variance under no association, with ties (as scipy's asymptotic test and SPSS)
    _, tie_x = ranks(x)
    _, tie_y = ranks(y)
    n0 = n * (n - 1) / 2.0
    v0 = n * (n - 1) * (2 * n + 5)
    vt = sum(t * (t - 1) * (2 * t + 5) for t in tie_x)
    vu = sum(u * (u - 1) * (2 * u + 5) for u in tie_y)
    v1 = sum(t * (t - 1) for t in tie_x) * sum(u * (u - 1) for u in tie_y)
    v2 = sum(t * (t - 1) * (t - 2) for t in tie_x) * sum(u * (u - 1) * (u - 2) for u in tie_y)
    var_s = (v0 - vt - vu) / 18.0 + v1 / (2.0 * n * (n - 1)) + (v2 / (9.0 * n * (n - 1) * (n - 2)) if n > 2 else 0.0)
    s = nc - nd
    z = s / math.sqrt(var_s) if var_s > 0 else 0.0
    px, how = E11.kendall(x, y) if n <= (40 if len(set(x)) == n and len(set(y)) == n else 20) else (None, None)
    return {"method": "kendall", "n": n, "r": tau, "z": z, "p": p_z(z) if px is None else px, "p_asym": p_z(z), "how": how, "df": None, "n0": n0}


def chi2_independence(counts):
    """counts: rows of counts (no empty row or column) -> Pearson's chi-square, the continuity correction and Fisher's
    exact test for a 2 x 2 table, the likelihood ratio, Cramer's V, the expected counts and adjusted residuals."""
    R, C = len(counts), len(counts[0])
    n = sum(map(sum, counts))
    rt = [sum(r) for r in counts]
    ct = [sum(counts[i][j] for i in range(R)) for j in range(C)]
    if n == 0 or min(rt) == 0 or min(ct) == 0:
        raise AnalysisError("A row or a column of that table has no one in it.")
    E = [[rt[i] * ct[j] / n for j in range(C)] for i in range(R)]
    chi = math.fsum((counts[i][j] - E[i][j]) ** 2 / E[i][j] for i in range(R) for j in range(C))
    lr = 2 * math.fsum(counts[i][j] * math.log(counts[i][j] / E[i][j]) for i in range(R) for j in range(C) if counts[i][j] > 0)
    df = (R - 1) * (C - 1)
    small = sum(1 for i in range(R) for j in range(C) if E[i][j] < 5)
    least = min(E[i][j] for i in range(R) for j in range(C))
    out = {"n": n, "rows": R, "cols": C, "row_totals": rt, "col_totals": ct, "expected": E, "chi2": chi, "df": df,
           "p": float(p_chi2(chi, df)), "lr": lr, "p_lr": float(p_chi2(lr, df)), "small": small, "cells": R * C,
           "least": least, "cramers_v": math.sqrt(chi / (n * min(R - 1, C - 1))) if n and min(R, C) > 1 else None,
           "adj_resid": [[(counts[i][j] - E[i][j]) / math.sqrt(E[i][j] * (1 - rt[i] / n) * (1 - ct[j] / n))
                          if E[i][j] * (1 - rt[i] / n) * (1 - ct[j] / n) > 0 else 0.0 for j in range(C)] for i in range(R)]}
    out["cochran_ok"] = not (small > 0.2 * R * C or least < 1)
    if not out["cochran_ok"] and R * C > 4:                    # 11: few people in a larger table: the Fisher-Freeman-Halton test
        out["fisher_p"], out["fisher_how"] = E11.table(counts)
    if R == 2 and C == 2:
        a, b, c, d = counts[0][0], counts[0][1], counts[1][0], counts[1][1]
        num = abs(a * d - b * c)
        corr = max(0.0, num - n / 2.0)
        yates = n * corr * corr / (rt[0] * rt[1] * ct[0] * ct[1])
        out["yates"] = yates
        out["p_yates"] = float(p_chi2(yates, 1))
        out["fisher_p"] = A.fisher_2x2(a, b, c, d)
        out["phi"] = (a * d - b * c) / math.sqrt(rt[0] * rt[1] * ct[0] * ct[1])
        if min(a, b, c, d) == 0:
            a2, b2, c2, d2 = a + .5, b + .5, c + .5, d + .5
        else:
            a2, b2, c2, d2 = a, b, c, d
        lor = math.log(a2 * d2 / (b2 * c2))
        se = math.sqrt(1 / a2 + 1 / b2 + 1 / c2 + 1 / d2)
        out["or"] = math.exp(lor)
        out["or_ci"] = (math.exp(lor - 1.959963984540054 * se), math.exp(lor + 1.959963984540054 * se))
    return out


def chi2_goodness(counts, props=None):
    n = sum(counts)
    k = len(counts)
    if k < 2 or n == 0:
        raise AnalysisError("At least two answers with people in them are needed.")
    props = props or [1.0 / k] * k
    tot = math.fsum(props)
    E = [n * p / tot for p in props]
    chi = math.fsum((o - e) ** 2 / e for o, e in zip(counts, E))
    return {"n": n, "k": k, "expected": E, "chi2": chi, "df": k - 1, "p": float(p_chi2(chi, k - 1)),
            "small": sum(1 for e in E if e < 5), "least": min(E)}


def mann_whitney(a, b):
    a, b = [float(x) for x in a], [float(x) for x in b]
    n1, n2 = len(a), len(b)
    if n1 < 1 or n2 < 1 or n1 + n2 < 3:
        raise AnalysisError("Each group needs people with an answer.")
    r, ties = ranks(a + b)
    R1, R2 = math.fsum(r[:n1]), math.fsum(r[n1:])
    U1 = R1 - n1 * (n1 + 1) / 2.0
    U2 = n1 * n2 - U1
    N = n1 + n2
    tie = math.fsum(t ** 3 - t for t in ties)
    var = n1 * n2 / 12.0 * ((N + 1) - tie / (N * (N - 1)))
    U = min(U1, U2)
    W = R1 if U1 <= U2 else R2
    z = (U - n1 * n2 / 2.0) / math.sqrt(var) if var > 0 else 0.0
    out = {"n1": n1, "n2": n2, "mr1": R1 / n1, "mr2": R2 / n2, "sr1": R1, "sr2": R2, "U": U, "U1": U1, "W": W, "z": z,
           "p": p_z(z), "p_asym": p_z(z), "how": None, "r": abs(z) / math.sqrt(N), "md1": _median(a), "md2": _median(b), "ties": bool(ties)}
    # 11: with few people every way of sharing the ranks out is counted (as SPSS's exact test does when n1 x n2 is 400 or
    # less, ties included); the usual p, from a curve that only fits large groups, called three against three "p = .050"
    if n1 * n2 <= 400 or min(n1, n2) <= 5:
        px, how = E11.rank_sum(r, n1)
        if px is not None:
            out.update(p=px, how=how, p_exact=px)
    # how often someone of the first group is above someone of the second (ties half): the effect in words anyone can read
    out["ps"] = U1 / (n1 * n2)
    return out


def wilcoxon(a, b):
    """The signed-rank test of the same people's two answers. The difference is second - first, as SPSS ranks it; pairs
    with no difference are left out (SPSS's 'Ties')."""
    d = [float(y) - float(x) for x, y in zip(a, b)]
    zeros = sum(1 for v in d if v == 0)
    nz = [v for v in d if v != 0]
    n = len(nz)
    if n < 1:
        raise AnalysisError("Every person gave the same answer both times, so there is no change to test.")
    r, ties = ranks([abs(v) for v in nz])
    tp = math.fsum(ri for ri, v in zip(r, nz) if v > 0)
    tn = math.fsum(ri for ri, v in zip(r, nz) if v < 0)
    npos, nneg = sum(1 for v in nz if v > 0), sum(1 for v in nz if v < 0)
    mean = n * (n + 1) / 4.0
    var = n * (n + 1) * (2 * n + 1) / 24.0 - math.fsum(t ** 3 - t for t in ties) / 48.0
    T = min(tp, tn)
    z = (T - mean) / math.sqrt(var) if var > 0 else 0.0
    px, how = E11.signed_rank(r, tp) if n <= 30 else (None, None)
    return {"p_asym": p_z(z), "how": how, "n": len(d), "n_used": n, "zeros": zeros, "npos": npos, "nneg": nneg, "sum_pos": tp, "sum_neg": tn,
            "mr_pos": tp / npos if npos else 0.0, "mr_neg": tn / nneg if nneg else 0.0, "T": T, "z": z, "p": p_z(z) if px is None else px,
            "based_on": "negative" if tn <= tp else "positive", "r": abs(z) / math.sqrt(2 * len(d)) if d else 0.0,
            "md1": _median([float(x) for x in a]), "md2": _median([float(y) for y in b])}


def kruskal(groups):
    gs = [[float(x) for x in g] for g in groups]
    if len(gs) < 2 or any(len(g) < 1 for g in gs):
        raise AnalysisError("Each group needs people with an answer.")
    allv = [x for g in gs for x in g]
    N = len(allv)
    r, ties = ranks(allv)
    pos = 0
    sums = []
    for g in gs:
        sums.append(math.fsum(r[pos:pos + len(g)]))
        pos += len(g)
    H = 12.0 / (N * (N + 1)) * math.fsum(s * s / len(g) for s, g in zip(sums, gs)) - 3 * (N + 1)
    c = 1 - math.fsum(t ** 3 - t for t in ties) / (N ** 3 - N)
    if c <= 0:
        raise AnalysisError("Everyone gave the same answer, so there is nothing to compare.")
    H /= c
    k = len(gs)
    px, how = E11.kruskal(r, [len(g) for g in gs]) if min(len(g) for g in gs) <= 5 or N <= 15 else (None, None)
    return {"p_asym": float(p_chi2(H, k - 1)), "how": how, "N": N, "k": k, "ns": [len(g) for g in gs], "mean_ranks": [s / len(g) for s, g in zip(sums, gs)], "H": H, "df": k - 1,
            "p": float(p_chi2(H, k - 1)) if px is None else px, "eps2": H / (N - 1) if N > 1 else None, "medians": [_median(g) for g in gs],
            "tie_c": c, "ties": ties}


def dunn(groups, names):
    """Dunn's pairwise comparisons after Kruskal-Wallis (Bonferroni-adjusted, as SPSS's pairwise comparisons)."""
    kw = kruskal(groups)
    N, k = kw["N"], kw["k"]
    tie = math.fsum(t ** 3 - t for t in kw["ties"])
    base = N * (N + 1) / 12.0 - tie / (12.0 * (N - 1))
    m_pairs = k * (k - 1) // 2
    out = []
    for i in range(k):
        for j in range(i + 1, k):
            se = math.sqrt(base * (1.0 / kw["ns"][i] + 1.0 / kw["ns"][j]))
            diff = kw["mean_ranks"][i] - kw["mean_ranks"][j]
            z = diff / se if se > 0 else 0.0
            p = p_z(z)
            out.append({"a": names[i], "b": names[j], "diff": diff, "se": se, "z": z, "p": p, "p_adj": min(1.0, p * m_pairs)})
    return out


def friedman(rows):
    """rows: each person's answers to the same k conditions -> chi-square, df, p, Kendall's W."""
    rows = [[float(x) for x in r] for r in rows]
    n = len(rows)
    k = len(rows[0]) if rows else 0
    if n < 2 or k < 2:
        raise AnalysisError("At least two people with every answer are needed.")
    Rj = [0.0] * k
    tie = 0.0
    rk = []
    for r in rows:
        rr, ties = ranks(r)
        rk.append(rr)
        for j in range(k):
            Rj[j] += rr[j]
        tie += math.fsum(t ** 3 - t for t in ties)
    chi = (12.0 / (n * k * (k + 1)) * math.fsum(R * R for R in Rj) - 3.0 * n * (k + 1))
    c = 1 - tie / (n * k * (k * k - 1))
    if c <= 0:
        raise AnalysisError("Everyone gave the same answers, so there is nothing to compare.")
    chi /= c
    px, how = E11.friedman(rk) if n <= 15 else (None, None)
    return {"p_asym": float(p_chi2(chi, k - 1)), "how": how, "n": n, "k": k, "mean_ranks": [R / n for R in Rj], "chi2": chi, "df": k - 1,
            "p": float(p_chi2(chi, k - 1)) if px is None else px,
            "W": chi / (n * (k - 1))}


def mcnemar(a, b, yes):
    """The same people's two yes/no answers: b = yes then no, c = no then yes; the exact binomial p (as SPSS)."""
    bb = sum(1 for x, y in zip(a, b) if x == yes and y != yes)
    cc = sum(1 for x, y in zip(a, b) if x != yes and y == yes)
    n = bb + cc
    if n == 0:
        p = 1.0
    else:
        k = min(bb, cc)
        p = min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / 2.0 ** n)
    chi = (abs(bb - cc) - 1) ** 2 / n if n else 0.0
    return {"b": bb, "c": cc, "n": len(a), "p": p, "chi2_cc": chi, "p_chi2": float(p_chi2(chi, 1)) if n else 1.0}


def cronbach(items):
    """items: one list per item, every person in the same place (complete answers only) -> alpha and the item statistics."""
    k = len(items)
    n = len(items[0]) if items else 0
    if k < 2 or n < 3:
        raise AnalysisError("A scale needs at least two items and three people who answered them all.")
    totals = [math.fsum(items[i][p] for i in range(k)) for p in range(n)]
    vt = _var(totals)
    vis = [_var(it) for it in items]
    if vt <= 0:
        raise AnalysisError("Everyone has the same total on these items, so their reliability can't be worked out.")
    alpha = k / (k - 1.0) * (1 - math.fsum(vis) / vt)
    rs = []
    for i in range(k):
        for j in range(i + 1, k):
            r = pearson(items[i], items[j])
            if r is not None:
                rs.append(r)
    rbar = _mean(rs) if rs else None
    std_alpha = k * rbar / (1 + (k - 1) * rbar) if rbar is not None else None
    item_stats = []
    mt = _mean(totals)
    for i in range(k):
        rest = [totals[p] - items[i][p] for p in range(n)]
        vr = _var(rest)
        vis_rest = math.fsum(v for j, v in enumerate(vis) if j != i)
        a_del = ((k - 1) / (k - 2.0) * (1 - vis_rest / vr)) if k > 2 and vr > 0 else None
        item_stats.append({"mean": _mean(items[i]), "sd": math.sqrt(vis[i]), "scale_mean_del": mt - _mean(items[i]), "scale_var_del": vr,
                           "r_it": pearson(items[i], rest), "alpha_del": a_del})
    return {"k": k, "n": n, "alpha": alpha, "std_alpha": std_alpha, "mean_r": rbar, "scale_mean": mt, "scale_var": vt,
            "scale_sd": math.sqrt(vt), "items": item_stats}


# ---------------------------------------------------------------- regression
def _solve(Mx, v):
    """Gauss-Jordan with partial pivoting: Mx a = v -> a, and the inverse of Mx; None when Mx is singular."""
    n = len(Mx)
    aug = [list(map(float, Mx[i])) + [float(v[i])] + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(aug[r][c]))
        scale = max(abs(aug[r][c]) for r in range(n)) or 1.0
        if abs(aug[piv][c]) < 1e-11 * scale:
            return None
        aug[c], aug[piv] = aug[piv], aug[c]
        pv = aug[c][c]
        aug[c] = [x / pv for x in aug[c]]
        for r in range(n):
            if r != c and aug[r][c] != 0:
                f = aug[r][c]
                aug[r] = [x - f * y for x, y in zip(aug[r], aug[c])]
    return [aug[i][n] for i in range(n)], [aug[i][n + 1:] for i in range(n)]


def _cross(Z, w=None):
    """Z' W Z for rows Z (w: a weight a row, or none): the upper triangle summed, then mirrored; zero cells passed over."""
    p1 = len(Z[0])
    H = [[0.0] * p1 for _ in range(p1)]
    for r, row in enumerate(Z):
        wr = 1.0 if w is None else w[r]
        for i in range(p1):
            zi = row[i]
            if zi == 0.0:
                continue
            zi *= wr
            Hi = H[i]
            for j in range(i, p1):
                zj = row[j]
                if zj != 0.0:
                    Hi[j] += zi * zj
    for i in range(p1):
        for j in range(i):
            H[i][j] = H[j][i]
    return H


def ols(y, X, names):
    """y: outcome values; X: rows of predictor values (no constant: it is added). -> the model summary, the ANOVA table and
    the coefficients (B, SE, Beta, t, p, the 95% CI of B, tolerance and VIF), the Durbin-Watson statistic."""
    n = len(y)
    p = len(X[0]) if X else 0
    if n < p + 2:
        raise AnalysisError("There are too few people for that many predictors: at least %d are needed." % (p + 2))
    Z = [[1.0] + [float(v) for v in row] for row in X]
    XtX = _cross(Z)
    Xty = [math.fsum(Z[r][i] * y[r] for r in range(n)) for i in range(p + 1)]
    sol = _solve(XtX, Xty)
    if sol is None:
        raise AnalysisError("Two or more of those predictors carry the same information (one can be worked out from the others), so the model can't be fitted. Leave one of them out.")
    b, inv = sol
    fit = [math.fsum(bi * zi for bi, zi in zip(b, Z[r])) for r in range(n)]
    res = [y[r] - fit[r] for r in range(n)]
    my = _mean(y)
    sst = math.fsum((v - my) ** 2 for v in y)
    sse = math.fsum(e * e for e in res)
    ssr = sst - sse
    dfr, dfe = p, n - p - 1
    mse = sse / dfe
    F = (ssr / dfr) / mse if dfr and mse > 0 else None
    r2 = ssr / sst if sst > 0 else 0.0
    sdy = _sd(y)
    # tolerance and VIF: the diagonal of the inverse of the predictors' correlation matrix
    vif = [None] * p
    if p == 1:
        vif = [1.0]
    elif p > 1:
        mx = [_mean([Z[r][i] for r in range(n)]) for i in range(1, p + 1)]
        C = _cross([[Z[r][i] - mx[i - 1] for i in range(1, p + 1)] for r in range(n)])
        d = [math.sqrt(C[i][i]) if C[i][i] > 0 else 0.0 for i in range(p)]
        if all(d):
            Rm = [[C[i][j] / (d[i] * d[j]) for j in range(p)] for i in range(p)]
            s2 = _solve(Rm, [0.0] * p)
            if s2:
                vif = [s2[1][i][i] for i in range(p)]
    tc = t_q(0.975, dfe)
    coefs = []
    for i in range(p + 1):
        se = math.sqrt(max(0.0, mse * inv[i][i]))
        t = b[i] / se if se > 0 else None
        c = {"name": "(Constant)" if i == 0 else names[i - 1], "B": b[i], "se": se, "t": t, "p": float(p_t(t, dfe)) if t is not None else None,
             "ci": (b[i] - tc * se, b[i] + tc * se)}
        if i:
            sdx = _sd([Z[r][i] for r in range(n)])
            c["beta"] = b[i] * sdx / sdy if sdy > 0 else None
            c["vif"] = vif[i - 1]
            c["tolerance"] = (1.0 / vif[i - 1]) if vif[i - 1] else None
        coefs.append(c)
    dw = math.fsum((res[r] - res[r - 1]) ** 2 for r in range(1, n)) / sse if sse > 0 else None
    return {"n": n, "p": p, "r": math.sqrt(max(0.0, r2)), "r2": r2, "adj_r2": 1 - (1 - r2) * (n - 1) / dfe if dfe > 0 else None, "resid": res,
            "see": math.sqrt(mse), "ssr": ssr, "sse": sse, "sst": sst, "dfr": dfr, "dfe": dfe, "msr": ssr / dfr if dfr else None,
            "mse": mse, "F": F, "p_F": float(p_f(F, dfr, dfe)) if F is not None else None, "coefs": coefs, "dw": dw}


def spread_check(X, m):
    """11: do the errors of a regression fan out? The studentized Breusch-Pagan test (Koenker 1981), and each coefficient's
    standard error and p that allow for it (HC3: MacKinnon & White 1985; Long & Ervin 2000, for samples of 250 or fewer)."""
    n, Zr = m["n"], [[1.0] + [float(v) for v in row] for row in X]
    e2 = [e * e for e in m["resid"]]
    if len(set(e2)) < 2:
        return None
    try:
        aux = ols(e2, X, ["x%d" % i for i in range(m["p"])])
    except AnalysisError:
        return None
    lm = n * aux["r2"]
    inv = _solve(_cross(Zr), [0.0] * (m["p"] + 1))[1]
    k = m["p"] + 1
    w = []
    for z, e in zip(Zr, e2):
        h = math.fsum(z[i] * math.fsum(inv[i][j] * z[j] for j in range(k)) for i in range(k))
        w.append(e / max(1e-6, 1 - h) ** 2)
    meat = _cross(Zr, w)
    half = [[math.fsum(inv[i][q] * meat[q][j] for q in range(k)) for j in range(k)] for i in range(k)]
    ses = [math.sqrt(max(0.0, math.fsum(half[i][q] * inv[q][i] for q in range(k)))) for i in range(k)]
    tc = t_q(.975, m["dfe"])
    for c, se in zip(m["coefs"], ses):
        c["se_robust"] = se
        c["t_robust"] = c["B"] / se if se > 0 else None
        c["p_robust"] = float(p_t(c["t_robust"], m["dfe"])) if se > 0 else c["p"]
        c["ci_robust"] = (c["B"] - tc * se, c["B"] + tc * se)
    return {"lm": lm, "df": m["p"], "p": float(p_chi2(lm, m["p"]))}


def _expit(e):
    if e >= 0:
        return 1.0 / (1.0 + math.exp(-e))
    if e < -745:
        return 0.0
    x = math.exp(e)
    return x / (1.0 + x)


def logit(y, X, names, max_iter=50):
    """Binary logistic regression by Newton-Raphson. y: 0/1; X: rows of predictor values (the constant is added).
    -> B, SE, Wald, df, p, Exp(B) with its 95% CI, -2 log likelihood, the omnibus test, Cox & Snell and Nagelkerke R
    squared, the Hosmer-Lemeshow test and the classification table (cut value .5)."""
    n = len(y)
    p = len(X[0]) if X else 0
    n1 = sum(y)
    if n1 == 0 or n1 == n:
        raise AnalysisError("Everyone has the same outcome, so there is nothing to predict.")
    Z = [[1.0] + [float(v) for v in row] for row in X]
    b = [0.0] * (p + 1)
    b[0] = math.log(n1 / (n - n1))
    ll_prev = None
    sep = False
    inv = None
    for it in range(max_iter):
        eta = [math.fsum(bi * zi for bi, zi in zip(b, Z[r])) for r in range(n)]
        mu = [_expit(e) for e in eta]
        ll = math.fsum((math.log(m) if y[r] else math.log(1 - m)) if 0 < m < 1 else -745.0 for r, m in enumerate(mu))
        g = [math.fsum((y[r] - mu[r]) * Z[r][i] for r in range(n)) for i in range(p + 1)]
        H = _cross(Z, [m * (1 - m) for m in mu])
        sol = _solve(H, g)
        if sol is None:
            sep = True
            break
        step, inv = sol
        b = [bi + si for bi, si in zip(b, step)]
        if max(abs(s) for s in b) > 25:
            sep = True
        if ll_prev is not None and abs(ll - ll_prev) < 1e-10 and max(abs(s) for s in step) < 1e-8:
            break
        ll_prev = ll
    eta = [math.fsum(bi * zi for bi, zi in zip(b, Z[r])) for r in range(n)]
    mu = [_expit(e) for e in eta]
    H = _cross(Z, [m * (1 - m) for m in mu])
    sol = _solve(H, [0.0] * (p + 1))
    if sol is None:
        raise AnalysisError("The model can't be fitted: a predictor (or a group of a predictor) separates the two outcomes completely, or two predictors carry the same information.")
    inv = sol[1]
    ll = math.fsum(math.log(m) if y[r] else math.log(1 - m) for r, m in enumerate(mu) if 0 < m < 1)
    ll0 = n1 * math.log(n1 / n) + (n - n1) * math.log(1 - n1 / n)
    m2ll, m2ll0 = -2 * ll, -2 * ll0
    chi = m2ll0 - m2ll
    cs = 1 - math.exp(-chi / n)
    nag = cs / (1 - math.exp(-m2ll0 / n))
    coefs = []
    for i in range(p + 1):
        se = math.sqrt(max(0.0, inv[i][i]))
        wald = (b[i] / se) ** 2 if se > 0 else None
        c = {"name": "Constant" if i == 0 else names[i - 1], "B": b[i], "se": se, "wald": wald, "df": 1,
             "p": float(p_chi2(wald, 1)) if wald is not None else None, "exp": math.exp(b[i]) if b[i] < 700 else float("inf")}
        if se > 0:
            c["ci"] = (math.exp(b[i] - 1.959963984540054 * se), math.exp(b[i] + 1.959963984540054 * se))
        coefs.append(c)
    # the classification table
    pred = [1 if m >= .5 else 0 for m in mu]
    tab = [[sum(1 for r in range(n) if y[r] == o and pred[r] == q) for q in (0, 1)] for o in (0, 1)]
    hl = hosmer_lemeshow(y, mu)
    return {"n": n, "n1": n1, "p": p, "coefs": coefs, "cov": inv, "m2ll": m2ll, "m2ll0": m2ll0, "chi2": chi, "df": p,
            "p_model": float(p_chi2(chi, p)) if p else None, "cox_snell": cs, "nagelkerke": nag, "hl": hl, "class": tab,
            "pct_correct": 100.0 * (tab[0][0] + tab[1][1]) / n, "separation": sep, "fitted": mu}


def wald_block(fit, idx):
    """The joint Wald test of several coefficients (a predictor with more than two groups): b' V^-1 b, its df and p."""
    b = [fit["coefs"][i]["B"] for i in idx]
    V = [[fit["cov"][i][j] for j in idx] for i in idx]
    sol = _solve(V, b)
    if sol is None:
        return None
    x, _ = sol
    w = math.fsum(bi * xi for bi, xi in zip(b, x))
    return {"wald": w, "df": len(idx), "p": float(p_chi2(w, len(idx)))}


def hosmer_lemeshow(y, mu, groups=10):
    """The Hosmer-Lemeshow test as SPSS groups it: people in order of their fitted probability, about ten groups of about the
    same size, people with the same probability kept in one group. -> (chi-square, df, p) or None."""
    n = len(y)
    order = sorted(range(n), key=lambda r: mu[r])
    # SPSS: groups are formed by cumulating cases in order; a group closes when it reaches its share, ties kept together
    bounds = []
    start = 0
    target = n / float(groups)
    cum = 0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(mu[order[j + 1]] - mu[order[i]]) < 1e-12:
            j += 1
        cum += j - i + 1
        if cum >= target * (len(bounds) + 1) - 1e-9 or j == n - 1:
            bounds.append((start, j + 1))
            start = j + 1
        i = j + 1
    if start < n:
        bounds.append((start, n))
    if len(bounds) < 3:
        return None
    chi = 0.0
    for s, e in bounds:
        idx = order[s:e]
        obs1 = sum(y[r] for r in idx)
        exp1 = math.fsum(mu[r] for r in idx)
        ng = len(idx)
        obs0, exp0 = ng - obs1, ng - exp1
        if exp1 > 0:
            chi += (obs1 - exp1) ** 2 / exp1
        if exp0 > 0:
            chi += (obs0 - exp0) ** 2 / exp0
    df = len(bounds) - 2
    return {"chi2": chi, "df": df, "p": float(p_chi2(chi, df)), "groups": len(bounds)}


# ================================================================ the data: columns as the tests need them
def _shown_map(v):
    """answer as written (normalised) -> the answer's name in the variable's list"""
    return {A._norm(c[0]): c[0] for c in v.get("cats") or []}


def columns(headers, rows, opts=None):
    """Each column a test can use: {id: {"id", "label", "kind": "number" | "scale" | "category", "values": one a row (None if
    missing), "cats": the answers in order (scale and category), "scores": {answer: score} (scale)}}.
    opts: {"points": {scale: n}, "as_number": [ids], "scores": [composite scores, see _composite]}"""
    opts = opts or {}
    rows = A.read11.tidy(headers, rows, opts.get("as_is"), A._is_missing)[0]
    vs, left, _ = A.variables(headers, rows, with_cross=False, as_is=opts.get("as_is"))
    A.fix_scales(vs, opts.get("points") if isinstance(opts.get("points"), dict) else None)
    as_num = set(opts.get("as_number") or []) if isinstance(opts.get("as_number"), list) else set()
    out = {}
    col_of = {}
    for j in range(len(headers)):
        col_of["v%d" % (j + 1)] = j
    for v in vs:
        j = col_of.get(v["id"])
        if j is None or v["kind"] == "multi" or v.get("name", "").strip() != str(headers[j]).strip()[:300].strip():
            continue
        cells = [r[j] if j < len(r) else "" for r in rows]
        c = {"id": v["id"], "label": v["label"], "name": v["name"]}
        if v["kind"] == "number" or (v.get("coded") and v["id"] in as_num):
            c.update(kind="number", values=[None if A._is_missing(x) else A._num(x) for x in cells])
        elif v["kind"] == "likert":
            sc = A.scale_scores(v["scale"], v.get("used"))
            names = [x[0] for x in v["cats"]]
            c.update(kind="scale", scale=v["scale"], used=v.get("used"), cats=names,
                     scores={x[0]: sc.get(A._norm(x[0])) for x in v["cats"]}, npoints=len(v.get("used") or A._SCALE[v["scale"]]),
                     values=[None if A._is_missing(x) else sc.get(A._norm(x)) for x in cells])
            # every point's name, the missing ones too (a table of the scale names them all)
            c["point_names"] = _point_names(v["scale"], v.get("used"), v["cats"])
        else:
            shown = _shown_map(v)
            vals = []
            for x in cells:
                if A._is_missing(x):
                    vals.append(None)
                elif v.get("coded"):
                    n = A._num(x)
                    vals.append(None if n is None else ("%d" % n))
                else:
                    vals.append(shown.get(A._norm(x)))
            c.update(kind="category", cats=[x[0] for x in v["cats"]], values=vals, yesno=v["kind"] == "yesno", coded=bool(v.get("coded")))
        out[v["id"]] = c
    # numbers the question list leaves out ("Score", "Total score": a person's own scores, not questions)
    for lab, why in left:
        if why != "not a question":
            continue
        for j, h in enumerate(headers):
            if A._label(h) == lab and re.search(r"\b(score|total|marks?|points?|grade|gpa|cgpa)\b", h, re.I):
                vals = [None if A._is_missing(r[j] if j < len(r) else "") else A._num(r[j]) for r in rows]
                got = [x for x in vals if x is not None]
                if len(got) >= max(3, .8 * sum(1 for r in rows if not A._is_missing(r[j] if j < len(r) else ""))):
                    out["v%d" % (j + 1)] = {"id": "v%d" % (j + 1), "label": lab, "name": h, "kind": "number", "values": vals}
    # 11: "Time" and "Status": the names a survival file gives to how long and whether it happened
    for j, h in enumerate(headers):
        cid = "v%d" % (j + 1)
        if cid not in out and re.match(r"^\s*(?:time|status)\s*$", str(h), re.I):
            one = columns([str(h) + " of each"], [[r[j] if j < len(r) else ""] for r in rows], {"as_is": ["v1"]} if cid in (opts.get("as_is") or []) else None).get("v1")
            if one and (one["kind"] == "number" or (one["kind"] == "category" and str(h).strip().lower() == "status")):
                out[cid] = dict(one, id=cid, label=A._label(h), name=str(h))
    for sp in (opts.get("scores") or [])[:8] if isinstance(opts.get("scores"), list) else []:
        made = _composite(sp, out, len(rows))
        if made:
            for m in made:
                out[m["id"]] = m
    return out


def _point_names(sname, used, cats):
    sc = A._SCALE[sname]
    used = used or list(range(1, len(sc) + 1))
    have = {A._norm(c[0]): c[0] for c in cats}
    out = []
    for p in used:
        grp = sc[p - 1]
        nm = next((have[g] for g in grp if g in have), None)
        out.append(nm or (grp[0][:1].upper() + grp[0][1:]))
    return out


def _own_ends(sp, item, lo, hi, whole):
    """11: a rating typed as numbers is turned round on the scale's own ends (1 to 5), not on the lowest and highest answers
    people happened to give (a statement no one rated 1 was turned as if the scale ran 2 to 5). `range` is the person's own
    word, for every item or for one ({"v3": [1, 7]}); with no word, ratings of 1 to 5 seen as 2 to 5 are taken as 1 to 5."""
    r = sp.get("range")
    r = r.get(item) if isinstance(r, dict) else r
    if isinstance(r, (list, tuple)) and len(r) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in r) and r[0] < r[1] and r[0] <= lo and hi <= r[1]:
        return float(r[0]), float(r[1])
    if whole and lo >= 1 and hi in (4, 5, 7, 10):
        return 1.0, hi
    return lo, hi


def _composite(sp, cols, n_rows):
    """A score made of several questions (a knowledge score, an attitude scale): sum or mean of the items' scores; an item
    with a correct answer counts 1 when it was given and 0 when another was; items scored the other way round are turned.
    A person's score needs every item answered. With "levels" (percentages of the highest score, e.g. Bloom's 80 and 60),
    a second column puts each person in a level."""
    if not isinstance(sp, dict):
        return None
    sid = str(sp.get("id") or "")
    if not re.fullmatch(r"s\d{1,2}", sid):
        return None
    items = [i for i in (sp.get("items") or []) if isinstance(i, str) and i in cols][:MAX_ITEMS]
    if len(items) < 2:
        return None
    key = sp.get("key") if isinstance(sp.get("key"), dict) else {}
    rev = set(i for i in (sp.get("reverse") or []) if isinstance(i, str))
    how = "mean" if sp.get("how") == "mean" else "sum"
    per_item, top_item, low_item = [], [], []
    for i in items:
        c = cols[i]
        k = key.get(i)
        if k is not None and c["kind"] in ("category", "scale"):
            want = A._norm(k)
            answers = c["values"] if c["kind"] == "category" else [_name_of_score(c, x) for x in c["values"]]
            per_item.append([None if v is None else (1.0 if A._norm(v) == want else 0.0) for v in answers])
            top_item.append(1.0)
            low_item.append(0.0)
        elif c["kind"] in ("number", "scale"):
            vals = [None if v is None else float(v) for v in c["values"]]
            if c["kind"] == "scale":
                lo, hi = 1.0, float(c["npoints"])
            else:
                got = [x for x in vals if x is not None]
                lo, hi = (min(got), max(got)) if got else (0.0, 0.0)
                lo, hi = _own_ends(sp, i, lo, hi, all(x == int(x) for x in got))
            if i in rev:
                vals = [None if v is None else lo + hi - v for v in vals]
            per_item.append(vals)
            top_item.append(hi)
            low_item.append(lo)
        else:
            return None
    vals = []
    for r in range(n_rows):
        xs = [it[r] for it in per_item]
        vals.append(None if any(x is None for x in xs) else (math.fsum(xs) / len(xs) if how == "mean" else math.fsum(xs)))
    top = (math.fsum(top_item) / len(items)) if how == "mean" else math.fsum(top_item)
    low = (math.fsum(low_item) / len(items)) if how == "mean" else math.fsum(low_item)
    label = re.sub(r"\s+", " ", str(sp.get("label") or "Score")).strip()[:80] or "Score"
    out = [{"id": sid, "label": label, "kind": "number", "values": vals, "items": items, "how": how, "top": top, "low": low,
            "reverse": [i for i in items if i in rev], "key": {i: key[i] for i in items if i in key}}]
    lv = sp.get("levels")
    if isinstance(lv, list) and 2 <= len(lv) <= 5 and top > low:
        bands = []
        for b in lv:
            if isinstance(b, dict) and str(b.get("label") or "").strip() and isinstance(b.get("min"), (int, float)) and not isinstance(b.get("min"), bool):
                bands.append((float(b["min"]), str(b["label"]).strip()[:40]))
        bands.sort(reverse=True)
        if len(bands) >= 2 and bands[-1][0] <= 0:
            def level(x):
                if x is None:
                    return None
                pc = 100.0 * (x - low) / (top - low)
                for mn, lab in bands:
                    if pc >= mn - 1e-9:
                        return lab
                return bands[-1][1]
            names = [lab for _, lab in sorted(bands)]
            lvl = re.sub(r"\bscores?$", "level", label, flags=re.I) if re.search(r"\bscores?$", label, re.I) else label + " (level)"
            out.append({"id": sid + "l", "label": lvl, "kind": "category", "cats": names,
                        "values": [level(x) for x in vals], "levels": [[mn, lab] for mn, lab in bands], "of": sid})
    return out


def _name_of_score(c, x):
    if x is None:
        return None
    for nm, s in c["scores"].items():
        if s == x:
            return nm
    return None


# ================================================================ which test (the rules every textbook gives)
TESTS = {
    "t_ind": "Independent-samples t-test", "welch": "Welch’s t-test", "mann_whitney": "Mann–Whitney U test",
    "anova": "One-way ANOVA", "welch_anova": "Welch’s ANOVA", "kruskal": "Kruskal–Wallis H test",
    "t_paired": "Paired-samples t-test", "wilcoxon": "Wilcoxon signed-rank test", "mcnemar": "McNemar’s test",
    "rm_anova": "Repeated-measures ANOVA", "friedman": "Friedman test", "t_one": "One-sample t-test",
    "chi2": "Chi-square test of independence", "fisher": "Fisher’s exact test", "chi2_gof": "Chi-square goodness-of-fit test",
    "pearson": "Pearson’s correlation", "spearman": "Spearman’s rank correlation", "kendall": "Kendall’s tau-b",
    "linreg": "Multiple linear regression", "logreg": "Binary logistic regression", "alpha": "Cronbach’s alpha",
    "describe": "Descriptive statistics",
}


def kind_of(c):
    """'number' | 'scale' (one rating, ordered) | 'binary' | 'category' (three or more answers)"""
    if c["kind"] == "number":
        return "number"
    if c["kind"] == "scale":
        return "scale"
    k = len([x for x in c.get("cats") or [] if x is not None])
    return "binary" if k == 2 else "category"


def choose(aim, y=None, x=None, paired=False, k=None):
    """The test that answers the question with these kinds of data, the one to use when its conditions fail, and why.
    aim: 'compare' | 'relate' | 'predict' | 'change' | 'reliability' | 'against' | 'fit' | 'describe';
    y, x: kinds ('number', 'scale', 'binary', 'category'); k: the number of groups or times."""
    num = y in ("number",)
    why = []
    if aim == "reliability":
        return {"test": "alpha", "why": ["Cronbach’s alpha shows how well the items of one scale measure the same thing."]}
    if aim == "describe":
        return {"test": "describe", "why": ["Means, medians, spread and the shape of the answers (normality)."]}
    if aim == "against":
        return {"test": "t_one", "why": ["A one-sample t-test compares the group’s mean with a set value (a scale’s middle point, a standard)."]}
    if aim == "fit":
        return {"test": "chi2_gof", "why": ["A chi-square goodness-of-fit test compares the answers’ shares with the shares expected."]}
    if aim == "change":
        if y == "binary":
            return {"test": "mcnemar", "why": ["The same people answered yes or no twice: McNemar’s test compares the two times."]}
        if (k or 2) >= 3:
            if num:
                return {"test": "rm_anova", "alt": "friedman", "why": ["The same people were measured three or more times: a repeated-measures ANOVA compares the times.",
                                                                  "If the differences are far from normal in a small group, the Friedman test is used instead."]}
            return {"test": "friedman", "why": ["The same people rated something three or more times: the Friedman test compares the times by ranks."]}
        if num:
            return {"test": "t_paired", "alt": "wilcoxon", "why": ["The same people were measured twice: a paired-samples t-test compares the two times.",
                                                              "If the differences are far from normal in a small group (under 30), the Wilcoxon signed-rank test is used instead."]}
        return {"test": "wilcoxon", "why": ["The same people rated something twice: the Wilcoxon signed-rank test compares the two by ranks."]}
    if aim == "predict":
        if y == "number":
            return {"test": "linreg", "why": ["Several things that may predict one score: multiple linear regression shows how much each adds, with the others held equal."]}
        if y == "binary":
            return {"test": "logreg", "why": ["Several things that may predict a yes-or-no outcome: binary logistic regression gives each one’s odds ratio, alone (crude) and with the others held equal (adjusted)."]}
        return {"test": None, "why": ["Logistic regression needs an outcome with two answers. Join the outcome’s answers into two (for example “Good” and “Not good”), or compare the groups with a chi-square test."]}
    if aim == "relate" and y in ("number", "scale") and x in ("number", "scale"):
        if y == "scale" or x == "scale":
            return {"test": "spearman", "why": ["A rating is ordered but its steps are not measured amounts: Spearman’s rank correlation suits it."]}
        return {"test": "pearson", "alt": "spearman", "why": ["Two measured amounts: Pearson’s correlation shows how closely they rise and fall together.",
                                                         "If either is far from normal in a small group (under 30), Spearman’s rank correlation is used instead."]}
    # compare groups (and a relationship between a category and anything)
    if x in ("binary", "category") and y in ("binary", "category"):
        return {"test": "chi2", "alt": "fisher", "why": ["Two questions with answers in categories: the chi-square test of independence shows whether they are associated.",
                                                    "Where a table has small expected counts, Fisher’s exact test is used instead."]}
    groups = k or (2 if x == "binary" else 3)
    if y == "number":
        if groups == 2:
            return {"test": "t_ind", "alt": "mann_whitney", "why": ["A measured amount in two separate groups: the independent-samples t-test compares their means.",
                                                               "If a small group (under 30) is far from normal, the Mann–Whitney U test is used instead. Welch’s t-test is the one reported, because it stays right whether or not the groups are equally spread out."]}
        return {"test": "anova", "alt": "kruskal", "why": ["A measured amount in three or more groups: a one-way ANOVA compares their means, and a post hoc test shows which groups differ.",
                                                      "If a small group (under 30) is far from normal, the Kruskal–Wallis H test is used instead. Welch’s ANOVA is the one reported, because it stays right whether or not the groups are equally spread out."]}
    if y == "scale":
        if groups == 2:
            return {"test": "mann_whitney", "why": ["One rating (ordered answers) in two groups: the Mann–Whitney U test compares them by ranks."]}
        return {"test": "kruskal", "why": ["One rating (ordered answers) in three or more groups: the Kruskal–Wallis H test compares them by ranks."]}
    return {"test": None, "why": ["Choose what you want to know, and the two questions it is about."]}


# ---------------------------------------------------------------- repeated measures (one within-subjects factor)
def _det(M):
    n = len(M)
    a = [list(map(float, r)) for r in M]
    det = 1.0
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[piv][c]) < 1e-300:
            return 0.0
        if piv != c:
            a[c], a[piv] = a[piv], a[c]
            det = -det
        det *= a[c][c]
        for r in range(c + 1, n):
            f = a[r][c] / a[c][c]
            if f:
                a[r] = [x - f * y for x, y in zip(a[r], a[c])]
    return det


def rm_anova(rows):
    """rows: each person's answers at the k times (complete). -> F, df, p, partial eta squared, Mauchly's test of sphericity,
    and the Greenhouse-Geisser and Huynh-Feldt corrections (as SPSS's Tests of Within-Subjects Effects)."""
    rows = [[float(x) for x in r] for r in rows]
    n = len(rows)
    k = len(rows[0]) if rows else 0
    if n < 3 or k < 2:
        raise AnalysisError("At least three people with every answer are needed.")
    grand = math.fsum(x for r in rows for x in r) / (n * k)
    cm = [math.fsum(r[j] for r in rows) / n for j in range(k)]
    sm = [math.fsum(r) / k for r in rows]
    ss_c = n * math.fsum((m - grand) ** 2 for m in cm)
    ss_s = k * math.fsum((m - grand) ** 2 for m in sm)
    ss_t = math.fsum((x - grand) ** 2 for r in rows for x in r)
    ss_e = ss_t - ss_c - ss_s
    df_c, df_e = k - 1, (n - 1) * (k - 1)
    if ss_e <= 1e-12 * max(1.0, ss_t):
        raise AnalysisError("Every person changed by exactly the same amount, so the test can't be worked out.")
    F = (ss_c / df_c) / (ss_e / df_e)
    out = {"n": n, "k": k, "means": cm, "sds": [_sd([r[j] for r in rows]) for j in range(k)], "ss_c": ss_c, "ss_e": ss_e,
           "df_c": df_c, "df_e": df_e, "ms_c": ss_c / df_c, "ms_e": ss_e / df_e, "F": F, "p": float(p_f(F, df_c, df_e)),
           "eta2p": ss_c / (ss_c + ss_e)}
    if k >= 3:
        # the covariance matrix of the times, turned by orthonormal (Helmert) contrasts
        S = [[math.fsum((r[i] - cm[i]) * (r[j] - cm[j]) for r in rows) / (n - 1) for j in range(k)] for i in range(k)]
        C = []
        for j in range(1, k):
            f = 1.0 / math.sqrt(j * (j + 1))
            C.append([f] * j + [-j * f] + [0.0] * (k - j - 1))
        CS = [[math.fsum(C[a][i] * S[i][b] for i in range(k)) for b in range(k)] for a in range(k - 1)]
        Ss = [[math.fsum(CS[a][i] * C[b][i] for i in range(k)) for b in range(k - 1)] for a in range(k - 1)]
        tr = math.fsum(Ss[i][i] for i in range(k - 1))
        tr2 = math.fsum(Ss[i][j] * Ss[j][i] for i in range(k - 1) for j in range(k - 1))
        p1 = k - 1
        gg = tr * tr / (p1 * tr2) if tr2 > 0 else 1.0
        hf = min(1.0, (n * p1 * gg - 2) / (p1 * (n - 1 - p1 * gg))) if (n - 1 - p1 * gg) > 0 else 1.0
        det = _det(Ss)
        W = det / (tr / p1) ** p1 if tr > 0 else None
        mauchly = None
        if W is not None and W > 0:
            dfm = p1 * (p1 + 1) / 2 - 1
            f = 1 - (2 * p1 * p1 + p1 + 2) / (6.0 * p1 * (n - 1))
            chi = -(n - 1) * f * math.log(W)
            mauchly = {"W": W, "chi2": chi, "df": dfm, "p": float(p_chi2(chi, dfm)) if dfm > 0 else None}
        out.update(gg=gg, hf=hf, lb=1.0 / p1, mauchly=mauchly,
                   p_gg=float(p_f(F, gg * df_c, gg * df_e)), p_hf=float(p_f(F, hf * df_c, hf * df_e)))
    return out


# ================================================================ writing the figures (APA 7)
MINUS = "−"


def num(x, d=2):
    if x is None:
        return ""
    if isinstance(x, float) and (math.isinf(x) or x != x):
        return "∞" if x > 0 else ""
    s = ("%." + str(d) + "f") % x
    if re.fullmatch(r"-0\.?0*", s):
        s = s[1:]
    return s.replace("-", MINUS)


def nolead(x, d=2):
    """a figure that can't be more than 1 (p, r, R², alpha, V, eta squared): no zero before its point"""
    s = num(x, d)
    return s.replace("0.", ".", 1) if s.startswith(("0.", MINUS + "0.")) else s


def p_cell(p):
    if p is None:
        return ""
    if p < .001:
        return "<\u00a0.001"
    if p > .999:
        return ">\u00a0.999"
    return nolead(p, 3)


def p_eq(p):
    c = p_cell(p)
    return "p " + c if c.startswith(("<", ">")) else "p = " + c


def df_txt(df):
    return "%d" % df if abs(df - round(df)) < 1e-9 else num(df, 2)


def _q(s):
    return "“%s”" % str(s)


_QWORD = re.compile(r"^(have|has|had|do|does|did|are|is|was|were|can|could|will|would|should|shall|may|how|what|which|who|whom|when|where|why|"
                    r"in\s+your\s+(opinion|view)|to\s+what\s+extent)\b", re.I)


def _lowl(s):
    """a question's or score's name inside a sentence: a question asked of the respondent stays in its own words, quoted
    (“Have you practised self-medication?”), anything else with a small first letter (unless it is a name)"""
    s = str(s or "").strip()
    if _QWORD.match(s):
        return "“%s?”" % s.rstrip("?. ")
    return A._low(s)


def _cap(s):
    s = _lowl(s)
    return s if s.startswith("“") else s[:1].upper() + s[1:]


def size_d(d):
    a = abs(d or 0)
    return "very small" if a < .2 else "small" if a < .5 else "medium" if a < .8 else "large"


def size_r(r):
    a = abs(r or 0)
    return "very weak" if a < .1 else "weak" if a < .3 else "moderate" if a < .5 else "strong"


def size_eta(e):
    a = e or 0
    return "very small" if a < .01 else "small" if a < .06 else "medium" if a < .14 else "large"


def size_v(v, dfs=1):
    a = (v or 0) * math.sqrt(max(1, dfs))
    return "very weak" if a < .1 else "weak" if a < .3 else "moderate" if a < .5 else "strong"


def size_alpha(a):
    return ("excellent" if a >= .9 else "good" if a >= .8 else "acceptable" if a >= .7 else "questionable" if a >= .6
            else "poor" if a >= .5 else "unacceptable")


def size_r2(r2):
    return "very small" if r2 < .02 else "small" if r2 < .13 else "medium" if r2 < .26 else "large"


def chance_of(p):
    """11: what a p says, and no more (ASA statement on p-values, 2016): how often a gap this large turns up when there is none"""
    if p is None:
        return ""
    if p < .001:
        return "fewer than 1 time in 1,000"
    if p < .0095:
        k = max(1, int(round(1000 * p)))
        return "about %d time%s in 1,000" % (k, "" if k == 1 else "s")
    k = int(round(100 * p))
    return "about %d time%s in 100" % (k, "" if k == 1 else "s")


def p_note(t):
    """how a rank test's p was found, for the table's note"""
    if t.get("how") == "exact":
        return "p is exact: every arrangement was counted (the asymptotic p, which SPSS shows first, is %s)" % p_cell(t["p_asym"])
    if t.get("how") == "random":
        return "p is from 9,999 random arrangements, because the groups are small (the asymptotic p, which SPSS shows first, is %s)" % p_cell(t["p_asym"])
    return "p is the two-tailed asymptotic significance"


def as_category(c):
    """a rating as answers in categories, in the scale's own order (its points that no one chose are not lost)"""
    if c["kind"] != "scale":
        return c
    names = c.get("point_names") or list(c.get("cats") or [])
    return dict(c, kind="category", cats=list(names), values=[None if v is None or not 1 <= int(v) <= len(names) else names[int(v) - 1] for v in c["values"]],
                yesno=False, ordered=True)


def sig_word(p, alpha=ALPHA):
    return p is not None and p < alpha


def _mtxt(m, sd):
    return "M = %s, SD = %s" % (num(m), num(sd))


def _table(title, head, rows, note="", kind="plain"):
    return {"title": title, "head": head, "rows": [[("" if c is None else str(c)) for c in r] for r in rows], "note": note, "kind": kind}


# ================================================================ the analyses
def _need(cols, vid, what):
    c = cols.get(vid) if isinstance(vid, str) else None
    if not c:
        raise AnalysisError("Choose %s." % what)
    return c


def _pairs(*cs):
    """the rows where every one of the columns has an answer: the values of each, in step"""
    n = len(cs[0]["values"])
    keep = [r for r in range(n) if all(c["values"][r] is not None for c in cs)]
    return keep, [[c["values"][r] for r in keep] for c in cs]


def _groups_of(y, g, order=None):
    keep, (yv, gv) = _pairs(y, g)
    names = [c for c in (order or g.get("cats") or []) if c in set(gv)]
    names += [c for c in sorted(set(gv), key=str) if c not in names]
    groups = [[float(a) for a, b in zip(yv, gv) if b == nm] for nm in names]
    pairs = [(nm, gr) for nm, gr in zip(names, groups) if gr]
    return [p[0] for p in pairs], [p[1] for p in pairs], len(keep)


def _normal_note(groups, names):
    """Shapiro-Wilk in each group: -> (any small group far from normal, the lines to show)"""
    bad = False
    lines = []
    for nm, gr in zip(names, groups):
        sw = shapiro(gr) if 3 <= len(gr) <= 5000 else None
        if sw is None:
            lines.append({"name": "Normality in %s" % _q(nm), "result": "not tested (%s)" % ("fewer than 3 answers" if len(gr) < 3 else "every answer the same" if len(set(gr)) < 2 else "more than 5,000"), "ok": True})
            continue
        ok = sw[1] >= .05
        small = len(gr) < 30
        if not ok and small:
            bad = True
        lines.append({"name": "Normality in %s (Shapiro–Wilk)" % _q(nm), "result": "W = %s, %s%s" % (num(sw[0], 3), p_eq(sw[1]),
                      "" if ok else (": not normal" + ("" if small else "; with %d answers the test still holds" % len(gr)))), "ok": ok or not small})
    return bad, lines


def _outliers(groups, names):
    out = []
    for nm, gr in zip(names, groups):
        if len(gr) < 5:
            continue
        s = sorted(gr)
        q1, q3 = _pct_point(s, .25), _pct_point(s, .75)
        iqr = q3 - q1
        far = sum(1 for x in gr if x < q1 - 3 * iqr or x > q3 + 3 * iqr) if iqr > 0 else 0
        if far:
            out.append("%d answer%s in %s lie%s far from the rest (more than three times the interquartile range): check %s typed correctly."
                       % (far, "" if far == 1 else "s", _q(nm), "s" if far == 1 else "", "it was" if far == 1 else "they were"))
    return out


def _compare(spec, cols):
    y = _need(cols, spec.get("y"), "the answers to compare (a score or a question)")
    g = _need(cols, spec.get("group"), "the groups to compare them across")
    if g["id"] == y["id"]:
        raise AnalysisError("Choose two different questions.")
    if g["kind"] == "number":
        raise AnalysisError("%s is a number, not groups. Choose a question with answers in groups (for example sex or level), or look for a relationship between two numbers." % _q(g["label"]))
    if y["kind"] == "category":
        return _chi2({"y": y["id"], "x": [g["id"]], "alpha": spec.get("alpha")}, cols)
    names, groups, n_used = _groups_of(y, g)
    groups_ok = [(nm, gr) for nm, gr in zip(names, groups) if len(gr) >= 2]
    if len(groups_ok) < 2:
        raise AnalysisError("At least two groups with two or more answers each are needed.")
    if len(groups_ok) > MAX_GROUPS:
        raise AnalysisError("%s has more than %d groups. Join some of them first." % (_q(g["label"]), MAX_GROUPS))
    dropped = [nm for nm, gr in zip(names, groups) if len(gr) < 2]
    names, groups = [p[0] for p in groups_ok], [p[1] for p in groups_ok]
    force = spec.get("test")
    if len(groups) == 2:
        return _two_groups(y, g, names, groups, n_used, force, dropped)
    return _many_groups(y, g, names, groups, n_used, force, dropped, spec.get("posthoc"))


def _two_groups(y, g, names, groups, n_used, force, dropped):
    ordinal = y["kind"] == "scale"
    nonnormal, nlines = _normal_note(groups, names)
    tt = t_independent(groups[0], groups[1]) if not ordinal or force in ("t_ind", "welch") else None
    mw = mann_whitney(groups[0], groups[1])
    lev = levene(groups)
    why = []
    if force in ("t_ind", "welch", "mann_whitney"):
        test = force
        why.append("You chose the %s." % TESTS[force])
    elif ordinal:
        test = "mann_whitney"
        why.append("%s is one rating with ordered answers, not a measured amount: the Mann–Whitney U test compares the two groups by ranks." % _q(y["label"]))
    elif nonnormal:
        test = "mann_whitney"
        why.append("In a group of fewer than 30 the answers are far from normal (Shapiro–Wilk p < .05), so the Mann–Whitney U test is used in place of the t-test.")
    else:
        # 11: Welch's by default (Delacre, Lakens & Leys 2017). Until 11 it was used only when Levene's test said so, and with a
        # small spread-out group beside a large one that found a difference that isn't there about 9 times in 100, not 5
        # (tests/truth/test_stats11.py, "false alarms")
        test = "welch"
        why.append("A measured amount in two separate groups: the independent-samples t-test compares their means.")
        why.append("Welch’s version is used, because it stays right whether or not the groups are equally spread out.%s" % (
            " Levene’s test shows that these are not (p %s)." % p_cell(lev[3]) if lev and lev[3] < .05 else ""))
    assumptions = nlines + ([{"name": "Equal variances (Levene’s test)", "result": "F(%s, %s) = %s, %s" % (df_txt(lev[1]), df_txt(lev[2]), num(lev[0]), p_eq(lev[3])),
                              "ok": lev[3] >= .05}] if lev else [])
    dv = _lowl(y["label"])
    a, b = names
    res = {"test": test, "name": TESTS[test], "why": why, "assumptions": assumptions, "n": n_used, "warnings": _outliers(groups, names)}
    if dropped:
        res["warnings"].append("Left out: %s (fewer than two answers)." % ", ".join(_q(d) for d in dropped))
    if test in ("t_ind", "welch"):
        row = tt["welch"] if test == "welch" else tt["pooled"]
        sig = sig_word(row["p"])
        hi, lo = (a, b) if tt["diff"] > 0 else (b, a)
        mh, ml = (tt["ma"], tt["mb"]) if tt["diff"] > 0 else (tt["mb"], tt["ma"])
        sh, sl = (tt["sda"], tt["sdb"]) if tt["diff"] > 0 else (tt["sdb"], tt["sda"])
        stat = "t(%s) = %s, %s, d = %s" % (df_txt(row["df"]), num(row["t"]), p_eq(row["p"]), num(abs(tt["d"] or 0)))
        if sig:
            apa = "An %s showed that %s was significantly higher for %s (%s) than for %s (%s), %s." % (
                "independent-samples t-test" if test == "t_ind" else "independent-samples t-test (Welch’s, equal variances not assumed)",
                dv, _q(hi), _mtxt(mh, sh), _q(lo), _mtxt(ml, sl), stat)
            plain = ["On average %s was higher for %s (%s) than for %s (%s)." % (dv, _q(hi), num(mh), _q(lo), num(ml)),
                     "If the groups were really alike, a difference this large would come up %s (%s). Its size is %s (Cohen’s d = %s)." % (chance_of(row["p"]), p_eq(row["p"]), size_d(tt["d"]), num(abs(tt["d"] or 0)))]
        else:
            apa = "An %s showed no statistically significant difference in %s between %s (%s) and %s (%s), %s." % (
                "independent-samples t-test" if test == "t_ind" else "independent-samples t-test (Welch’s, equal variances not assumed)",
                dv, _q(a), _mtxt(tt["ma"], tt["sda"]), _q(b), _mtxt(tt["mb"], tt["sdb"]), stat)
            plain = ["%s averaged %s for %s and %s for %s. That gap can’t be told apart from chance (%s)." % (_cap(dv), num(tt["ma"]), _q(a), num(tt["mb"]), _q(b), p_eq(row["p"])),
                     "This doesn’t show that the groups are the same: the real difference could be anywhere from %s to %s." % (num(row["ci"][0]), num(row["ci"][1]))]
        head = ["Group", "n", "M", "SD", "t", "df", "p", "Cohen’s d"]
        rows = [[a, tt["na"], num(tt["ma"]), num(tt["sda"]), num(row["t"]), df_txt(row["df"]), p_cell(row["p"]), num(abs(tt["d"] or 0))],
                [b, tt["nb"], num(tt["mb"]), num(tt["sdb"]), "", "", "", ""]]
        note = "Note. M = mean; SD = standard deviation; %s 95%% CI of the difference [%s, %s]." % (
            "Welch’s t-test (equal variances not assumed)." if test == "welch" else "Equal variances assumed.", num(row["ci"][0]), num(row["ci"][1]))
        if test == "welch" and not force:
            note += " With equal variances assumed, t(%s) = %s, %s." % (df_txt(tt["pooled"]["df"]), num(tt["pooled"]["t"]), p_eq(tt["pooled"]["p"]))
        dci = None
        if tt["d"] is not None and row["t"] is not None and abs(row["t"]) < 60:
            dci = sorted(D11.d_ci(tt["pooled"]["t"], tt["na"] + tt["nb"] - 2, tt["na"], tt["nb"]))
            neg = tt["d"] < 0                                              # (d is shown without its sign: its interval is turned with it)
            note += " 95%% CI of d [%s, %s]." % ((num(-dci[1]), num(-dci[0])) if neg else (num(dci[0]), num(dci[1])))
        res.update(apa=apa, plain=plain, tables=[_table("%s by %s" % (y["label"], _lowl(g["label"])), head, rows, note, "merge")],
                   figures={"t": row["t"], "df": row["df"], "p": row["p"], "d": tt["d"], "ma": tt["ma"], "mb": tt["mb"],
                            "sda": tt["sda"], "sdb": tt["sdb"], "na": tt["na"], "nb": tt["nb"], "ci": row["ci"], "d_ci": dci},
                   check={"name": TESTS["mann_whitney"], "p": mw["p"], "agrees": sig_word(mw["p"]) == sig})
    else:
        sig = sig_word(mw["p"])
        hi, lo = (a, b) if mw["mr1"] > mw["mr2"] else (b, a)
        stat = "U = %s, z = %s, %s, r = %s" % (num(mw["U"]), num(mw["z"]), p_eq(mw["p"]), nolead(mw["r"]))
        md_h, md_l = (mw["md1"], mw["md2"]) if hi == a else (mw["md2"], mw["md1"])
        if sig:
            apa = "A Mann–Whitney U test showed that %s was significantly higher for %s (Mdn = %s) than for %s (Mdn = %s), %s." % (
                dv, _q(hi), num(md_h), _q(lo), num(md_l), stat)
            plain = ["Answers for %s were generally higher than for %s (medians %s and %s)." % (_q(hi), _q(lo), num(md_h), num(md_l)),
                     "If the groups were really alike, a difference this large would come up %s (%s). Its size is %s (r = %s)." % (chance_of(mw["p"]), p_eq(mw["p"]), size_r(mw["r"]), nolead(mw["r"]))]
        else:
            apa = "A Mann–Whitney U test showed no statistically significant difference in %s between %s (Mdn = %s) and %s (Mdn = %s), %s." % (
                dv, _q(a), num(mw["md1"]), _q(b), num(mw["md2"]), stat)
            plain = ["The middle answer was %s for %s and %s for %s. That gap can’t be told apart from chance (%s)." % (num(mw["md1"]), _q(a), num(mw["md2"]), _q(b), p_eq(mw["p"])),
                     "This doesn’t show that the groups are the same, only that these answers don’t show a difference."]
        head = ["Group", "n", "Median", "Mean rank", "Sum of ranks", "U", "z", "p", "r"]
        rows = [[a, mw["n1"], num(mw["md1"]), num(mw["mr1"]), num(mw["sr1"]), num(mw["U"]), num(mw["z"]), p_cell(mw["p"]), nolead(mw["r"])],
                [b, mw["n2"], num(mw["md2"]), num(mw["mr2"]), num(mw["sr2"]), "", "", "", ""]]
        note = "Note. r = |z| / √N, the effect size. %s." % _cap(p_note(mw))
        res.update(apa=apa, plain=plain, tables=[_table("%s by %s" % (y["label"], _lowl(g["label"])), head, rows, note, "merge")],
                   figures={"U": mw["U"], "z": mw["z"], "p": mw["p"], "p_asym": mw["p_asym"], "how": mw["how"], "ps": mw["ps"], "r": mw["r"], "md1": mw["md1"], "md2": mw["md2"], "n1": mw["n1"], "n2": mw["n2"]})
        if tt:
            row = tt["welch"]
            res["check"] = {"name": TESTS["welch"], "p": row["p"], "agrees": sig_word(row["p"]) == sig}
    res["spss"] = SPSS[test]
    return res


def _many_groups(y, g, names, groups, n_used, force, dropped, how_post=None):
    ordinal = y["kind"] == "scale"
    nonnormal, nlines = _normal_note(groups, names)
    an = anova_oneway(groups)
    kw = kruskal(groups)
    lev = an["levene"]
    why = []
    if force in ("anova", "welch_anova", "kruskal"):
        test = force
        why.append("You chose the %s." % TESTS[force])
    elif ordinal:
        test = "kruskal"
        why.append("%s is one rating with ordered answers: the Kruskal–Wallis H test compares the groups by ranks." % _q(y["label"]))
    elif nonnormal:
        test = "kruskal"
        why.append("In a group of fewer than 30 the answers are far from normal (Shapiro–Wilk p < .05), so the Kruskal–Wallis H test is used in place of the ANOVA.")
    else:
        test = "anova"
        why.append("A measured amount in three or more groups: a one-way ANOVA compares their means.")
        if an.get("welch"):                              # 11: Welch's by default, as for two groups (Delacre et al. 2019)
            test = "welch_anova"
            why.append("Welch’s version and the Games–Howell comparisons are used, because they stay right whether or not the groups are equally spread out.%s" % (
                " Levene’s test shows that these are not (p %s)." % p_cell(lev[3]) if lev and lev[3] < .05 else ""))
    assumptions = nlines + ([{"name": "Equal variances (Levene’s test)", "result": "F(%s, %s) = %s, %s" % (df_txt(lev[1]), df_txt(lev[2]), num(lev[0]), p_eq(lev[3])),
                              "ok": lev[3] >= .05}] if lev else [])
    dv = _lowl(y["label"])
    res = {"test": test, "name": TESTS[test], "why": why, "assumptions": assumptions, "n": n_used, "warnings": _outliers(groups, names)}
    if dropped:
        res["warnings"].append("Left out: %s (fewer than two answers)." % ", ".join(_q(d) for d in dropped))
    gname = _lowl(g["label"])
    if test in ("anova", "welch_anova"):
        if test == "welch_anova":
            w = an["welch"]
            F, d1, d2, p = w["F"], w["df1"], w["df2"], w["p"]
        else:
            F, d1, d2, p = an["F"], an["dfb"], an["dfw"], an["p"]
        sig = sig_word(p)
        stat = "F(%s, %s) = %s, %s, η² = %s" % (df_txt(d1), df_txt(d2), num(F), p_eq(p), nolead(an["eta2"]))
        post_how = how_post if how_post in ("tukey", "games", "bonferroni") else ("games" if test == "welch_anova" else "tukey")
        ph = posthoc(groups, names, post_how) if sig else []
        post_name = {"tukey": "Tukey’s HSD", "games": "Games–Howell", "bonferroni": "Bonferroni"}[post_how]
        means = dict(zip(names, an["means"]))
        if sig:
            sigp = [r for r in ph if r["p"] < ALPHA]
            parts = []
            for r in sigp[:6]:
                hi, lo = (r["a"], r["b"]) if r["diff"] > 0 else (r["b"], r["a"])
                parts.append("%s (M = %s) higher than %s (M = %s), %s" % (_q(hi), num(means[hi]), _q(lo), num(means[lo]), p_eq(r["p"])))
            apa = "A %s showed a statistically significant difference in %s across %s, %s." % (
                "one-way ANOVA" if test == "anova" else "Welch’s ANOVA", dv, gname, stat)
            if parts:
                apa += " %s comparisons showed %s%s." % (post_name, "; ".join(parts), "; the other differences were not significant" if len(sigp) < len(ph) else "")
            else:
                apa += " No single pair of groups differed significantly in the %s comparisons." % post_name
            top = max(names, key=lambda nm: means[nm])
            low = min(names, key=lambda nm: means[nm])
            plain = ["%s differed across the groups: highest for %s (%s), lowest for %s (%s)." % (dv[:1].upper() + dv[1:], _q(top), num(means[top]), _q(low), num(means[low])),
                     "If the groups were really alike, differences this large would come up %s (%s). Their size is %s (η² = %s)." % (chance_of(p), p_eq(p), size_eta(an["eta2"]), nolead(an["eta2"]))]
        else:
            apa = "A %s showed no statistically significant difference in %s across %s, %s." % ("one-way ANOVA" if test == "anova" else "Welch’s ANOVA", dv, gname, stat)
            plain = ["The averages of %s ran from %s to %s across the groups. Those gaps can’t be told apart from chance (%s)." % (dv, num(min(an["means"])), num(max(an["means"])), p_eq(p)),
                     "This doesn’t show that the groups are the same, only that these answers don’t show a difference."]
        t1 = _table("%s by %s: means" % (y["label"], gname), ["Group", "n", "M", "SD"],
                    [[nm, len(gr), num(m), num(s)] for nm, gr, m, s in zip(names, groups, an["means"], an["sds"])],
                    "Note. M = mean; SD = standard deviation.")
        if test == "anova":
            t2 = _table("One-way ANOVA of %s by %s" % (dv, gname), ["Source", "SS", "df", "MS", "F", "p", "η²"],
                        [["Between groups", num(an["ssb"]), an["dfb"], num(an["msb"]), num(an["F"]), p_cell(an["p"]), nolead(an["eta2"])],
                         ["Within groups", num(an["ssw"]), an["dfw"], num(an["msw"]), "", "", ""],
                         ["Total", num(an["sst"]), an["dfb"] + an["dfw"], "", "", "", ""]], "Note. SS = sum of squares; MS = mean square.")
        else:
            t2 = _table("Welch’s ANOVA of %s by %s" % (dv, gname), ["Statistic", "df1", "df2", "p"],
                        [[num(F), df_txt(d1), df_txt(d2), p_cell(p)]], "Note. Welch’s test does not assume equal variances.%s" % (
                            "" if force else " With equal variances assumed, F(%s, %s) = %s, %s, η² = %s." % (df_txt(an["dfb"]), df_txt(an["dfw"]), num(an["F"]), p_eq(an["p"]), nolead(an["eta2"]))))
        tables = [t1, t2]
        if ph:
            tables.append(_table("%s comparisons of %s" % (post_name, dv), ["Comparison", "Mean difference", "SE", "p", "95% CI"],
                                 [["%s – %s" % (r["a"], r["b"]), num(r["diff"]), num(r["se"]), p_cell(r["p"]), "[%s, %s]" % (num(r["ci"][0]), num(r["ci"][1]))] for r in ph],
                                 "Note. Mean difference = the first group’s mean minus the second’s."))
        res.update(apa=apa, plain=plain, tables=tables, posthoc=[dict(r, ci=list(r["ci"])) for r in ph],
                   figures={"F": F, "df1": d1, "df2": d2, "p": p, "eta2": an["eta2"], "omega2": an["omega2"], "eta2_ci": D11.eta2_ci(an["F"], an["dfb"], an["dfw"], .90) if an["F"] is not None and an["F"] < 400 else None, "means": an["means"], "sds": an["sds"], "ns": an["ns"]},
                   check={"name": TESTS["kruskal"], "p": kw["p"], "agrees": sig_word(kw["p"]) == sig})
        res["spss"] = SPSS[test]
    else:
        sig = sig_word(kw["p"])
        stat = "H(%d) = %s, %s, ε² = %s" % (kw["df"], num(kw["H"]), p_eq(kw["p"]), nolead(kw["eps2"]))
        dn = dunn(groups, names) if sig else []
        mr = dict(zip(names, kw["mean_ranks"]))
        md = dict(zip(names, kw["medians"]))
        if sig:
            sigp = [r for r in dn if r["p_adj"] < ALPHA]
            parts = []
            for r in sigp[:6]:
                hi, lo = (r["a"], r["b"]) if r["diff"] > 0 else (r["b"], r["a"])
                parts.append("%s (Mdn = %s) higher than %s (Mdn = %s), adjusted p %s" % (_q(hi), num(md[hi]), _q(lo), num(md[lo]), p_cell(r["p_adj"]) if p_cell(r["p_adj"]).startswith(("<", ">")) else "= " + p_cell(r["p_adj"])))
            apa = "A Kruskal–Wallis H test showed a statistically significant difference in %s across %s, %s." % (dv, gname, stat)
            apa += (" Dunn’s pairwise comparisons (Bonferroni-adjusted) showed %s." % "; ".join(parts)) if parts else " No single pair of groups differed significantly in Dunn’s pairwise comparisons (Bonferroni-adjusted)."
            top = max(names, key=lambda nm: mr[nm])
            plain = ["The groups’ answers differed: highest for %s (mean rank %s)." % (_q(top), num(mr[top])),
                     "If the groups were really alike, differences this large would come up %s (%s)." % (chance_of(kw["p"]), p_eq(kw["p"]))]
        else:
            apa = "A Kruskal–Wallis H test showed no statistically significant difference in %s across %s, %s." % (dv, gname, stat)
            plain = ["The gaps between the groups’ answers can’t be told apart from chance (%s)." % p_eq(kw["p"]),
                     "This doesn’t show that the groups are the same, only that these answers don’t show a difference."]
        tables = [_table("%s by %s: ranks" % (y["label"], gname), ["Group", "n", "Median", "Mean rank"],
                         [[nm, n, num(md[nm]), num(mr[nm])] for nm, n in zip(names, kw["ns"])],
                         "Note. Kruskal–Wallis H(%d) = %s, %s; ε² = %s. %s." % (kw["df"], num(kw["H"]), p_eq(kw["p"]), nolead(kw["eps2"]), _cap(p_note(kw))))]
        if dn:
            tables.append(_table("Dunn’s pairwise comparisons of %s" % dv, ["Comparison", "Mean rank difference", "z", "p", "Adjusted p"],
                                 [["%s – %s" % (r["a"], r["b"]), num(r["diff"]), num(r["z"]), p_cell(r["p"]), p_cell(r["p_adj"])] for r in dn],
                                 "Note. Adjusted p: Bonferroni (p times the number of pairs)."))
        res.update(apa=apa, plain=plain, tables=tables, posthoc=dn,
                   figures={"H": kw["H"], "df": kw["df"], "p": kw["p"], "p_asym": kw["p_asym"], "how": kw["how"], "eps2": kw["eps2"], "mean_ranks": kw["mean_ranks"], "medians": kw["medians"], "ns": kw["ns"]})
        if not ordinal:
            res["check"] = {"name": TESTS["anova"], "p": an["p"], "agrees": sig_word(an["p"]) == sig}
        res["spss"] = SPSS["kruskal"]
    return res


def _change(spec, cols):
    """the same people measured two or more times (or under two or more conditions)"""
    ids = [i for i in (spec.get("times") or []) if isinstance(i, str)]
    cs = [_need(cols, i, "the answers at each time") for i in ids]
    if len(cs) < 2:
        raise AnalysisError("Choose the answers from at least two times (for example before and after).")
    if len({c["id"] for c in cs}) < len(cs):
        raise AnalysisError("Choose different questions for each time.")
    kinds = {c["kind"] for c in cs}
    if len(kinds) > 1:
        raise AnalysisError("The answers at each time must be of the same kind (all scores, or all the same question).")
    kind = kinds.pop()
    force = spec.get("test")
    if kind == "category":
        if len(cs) != 2:
            raise AnalysisError("For yes-or-no answers, compare two times.")
        return _mcnemar(cs, spec)
    keep, vals = _pairs(*cs)
    if len(keep) < 3:
        raise AnalysisError("Fewer than three people have an answer at every time.")
    names = [c["label"] for c in cs]
    if len(cs) == 2:
        return _paired(cs, vals, names, force, kind)
    return _repeated(cs, vals, names, force, kind)


def _paired(cs, vals, names, force, kind):
    a, b = vals
    n = len(a)
    diffs = [x - y for x, y in zip(a, b)]
    sw = shapiro(diffs) if 3 <= n <= 5000 and len(set(diffs)) > 1 else None
    nonnormal = sw is not None and sw[1] < .05 and n < 30
    why = []
    if force in ("t_paired", "wilcoxon"):
        test = force
        why.append("You chose the %s." % TESTS[force])
    elif kind == "scale":
        test = "wilcoxon"
        why.append("These are ratings with ordered answers: the Wilcoxon signed-rank test compares the two times by ranks.")
    elif nonnormal:
        test = "wilcoxon"
        why.append("With fewer than 30 people the differences are far from normal (Shapiro–Wilk p < .05), so the Wilcoxon signed-rank test is used in place of the paired t-test.")
    else:
        test = "t_paired"
        why.append("The same people measured twice: the paired-samples t-test compares the two means.")
    assumptions = [{"name": "Normality of the differences (Shapiro–Wilk)", "result": ("W = %s, %s" % (num(sw[0], 3), p_eq(sw[1]))) if sw else "not tested",
                    "ok": not nonnormal}]
    res = {"test": test, "name": TESTS[test], "why": why, "assumptions": assumptions, "n": n, "warnings": []}
    first, second = names
    wx = wilcoxon(a, b)
    if test == "t_paired":
        tp = t_paired(a, b)
        sig = sig_word(tp["p"])
        stat = "t(%d) = %s, %s, d = %s" % (tp["df"], num(tp["t"]), p_eq(tp["p"]), num(abs(tp["dz"])))
        up = tp["mb"] > tp["ma"]
        if sig:
            apa = "A paired-samples t-test showed that scores were significantly %s for %s (%s) than for %s (%s), %s." % (
                "higher" if up else "lower", _q(second), _mtxt(tp["mb"], tp["sdb"]), _q(first), _mtxt(tp["ma"], tp["sda"]), stat)
            plain = ["On average the scores %s from %s to %s (%s to %s)." % ("rose" if up else "fell", num(tp["ma"]), num(tp["mb"]), _q(first), _q(second)),
                     "If nothing had really changed, a change this large would come up %s (%s). Its size is %s (d = %s)." % (chance_of(tp["p"]), p_eq(tp["p"]), size_d(tp["dz"]), num(abs(tp["dz"])))]
        else:
            apa = "A paired-samples t-test showed no statistically significant difference between %s (%s) and %s (%s), %s." % (
                _q(first), _mtxt(tp["ma"], tp["sda"]), _q(second), _mtxt(tp["mb"], tp["sdb"]), stat)
            plain = ["The scores averaged %s the first time and %s the second. That change can’t be told apart from chance (%s)." % (num(tp["ma"]), num(tp["mb"]), p_eq(tp["p"])),
                     "This doesn’t show that nothing changed: the real change could be anywhere from %s to %s." % (num(-tp["ci"][1]), num(-tp["ci"][0]))]
        tables = [_table("%s and %s compared" % (first, _lowl(second)), ["Measure", "n", "M", "SD", "Mean difference", "SD of differences", "t", "df", "p", "d"],
                         [[first, n, num(tp["ma"]), num(tp["sda"]), num(tp["md"]), num(tp["sdd"]), num(tp["t"]), tp["df"], p_cell(tp["p"]), num(abs(tp["dz"]))],
                          [second, n, num(tp["mb"]), num(tp["sdb"]), "", "", "", "", "", ""]],
                         "Note. Mean difference = %s minus %s; 95%% CI [%s, %s]. d = the mean difference / the SD of the differences." % (
                             _lowl(first), _lowl(second), num(tp["ci"][0]), num(tp["ci"][1])), "merge")]
        res.update(apa=apa, plain=plain, tables=tables, figures={"t": tp["t"], "df": tp["df"], "p": tp["p"], "d": tp["dz"], "ma": tp["ma"], "mb": tp["mb"],
                                                                 "sda": tp["sda"], "sdb": tp["sdb"], "md": tp["md"], "ci": tp["ci"], "r": tp["r"],
                                                                 "d_ci": sorted(D11.d_ci(tp["t"], tp["df"], n)) if abs(tp["t"]) < 60 else None},
                   check={"name": TESTS["wilcoxon"], "p": wx["p"], "agrees": sig_word(wx["p"]) == sig}, spss=SPSS["t_paired"])
    else:
        sig = sig_word(wx["p"])
        up = wx["sum_pos"] > wx["sum_neg"]
        stat = "z = %s, %s, r = %s" % (num(wx["z"]), p_eq(wx["p"]), nolead(wx["r"]))
        if sig:
            apa = "A Wilcoxon signed-rank test showed that answers were significantly %s for %s (Mdn = %s) than for %s (Mdn = %s), %s." % (
                "higher" if up else "lower", _q(second), num(wx["md2"]), _q(first), num(wx["md1"]), stat)
            plain = ["%d people’s answers went up, %d went down and %d stayed the same." % (wx["npos"], wx["nneg"], wx["zeros"]),
                     "If nothing had really changed, a change this large would come up %s (%s)." % (chance_of(wx["p"]), p_eq(wx["p"]))]
        else:
            apa = "A Wilcoxon signed-rank test showed no statistically significant difference between %s (Mdn = %s) and %s (Mdn = %s), %s." % (
                _q(first), num(wx["md1"]), _q(second), num(wx["md2"]), stat)
            plain = ["%d people’s answers went up, %d went down and %d stayed the same: no clear change (%s)." % (wx["npos"], wx["nneg"], wx["zeros"], p_eq(wx["p"]))]
        tables = [_table("%s and %s compared: ranks" % (first, _lowl(second)), ["Ranks", "N", "Mean rank", "Sum of ranks"],
                         [["Negative ranks (%s lower)" % second, wx["nneg"], num(wx["mr_neg"]), num(wx["sum_neg"])],
                          ["Positive ranks (%s higher)" % second, wx["npos"], num(wx["mr_pos"]), num(wx["sum_pos"])],
                          ["Ties", wx["zeros"], "", ""], ["Total", wx["n"], "", ""]],
                         "Note. z = %s (based on %s ranks), %s; r = |z| / √(2 × %d) = %s. %s." % (num(wx["z"]), wx["based_on"], p_eq(wx["p"]), wx["n"], nolead(wx["r"]), _cap(p_note(wx))))]
        res.update(apa=apa, plain=plain, tables=tables, figures={"z": wx["z"], "p": wx["p"], "p_asym": wx["p_asym"], "how": wx["how"], "r": wx["r"], "md1": wx["md1"], "md2": wx["md2"], "T": wx["T"]},
                   spss=SPSS["wilcoxon"])
        if kind == "number":
            tp = t_paired(a, b)
            res["check"] = {"name": TESTS["t_paired"], "p": tp["p"], "agrees": sig_word(tp["p"]) == sig}
    return res


def _times_apart(rows, names):
    """after a repeated-measures ANOVA: each pair of times by a paired t-test, Bonferroni-adjusted (SPSS's EM Means)"""
    k, out = len(names), []
    m = k * (k - 1) // 2
    for i in range(k):
        for j in range(i + 1, k):
            d = [r[i] - r[j] for r in rows]
            md, sd, n = _mean(d), _sd(d), len(d)
            se = sd / math.sqrt(n) if sd else 0.0
            p = 0.0 if se == 0 and md else (1.0 if se == 0 else float(p_t(md / se, n - 1)))
            h = t_q(1 - .025 / m, n - 1) * se
            out.append({"a": names[i], "b": names[j], "diff": md, "se": se, "p": min(1.0, p * m), "ci": [md - h, md + h]})
    return out


def _ranks_apart(fr, names):
    """after a Friedman test: each pair of times by their mean ranks (Dunn 1964), Bonferroni-adjusted (SPSS's pairwise comparisons)"""
    k, n, out = fr["k"], fr["n"], []
    m, se = k * (k - 1) // 2, math.sqrt(k * (k + 1) / (6.0 * n))
    for i in range(k):
        for j in range(i + 1, k):
            d = fr["mean_ranks"][i] - fr["mean_ranks"][j]
            out.append({"a": names[i], "b": names[j], "diff": d, "z": d / se, "p": min(1.0, m * p_z(d / se))})
    return out


def _repeated(cs, vals, names, force, kind):
    rows = [list(r) for r in zip(*vals)]
    n = len(rows)
    why = []
    fr = friedman(rows)
    # 11: what a repeated-measures ANOVA leaves over (each answer less its person's and its time's mean) has to be near normal
    # when there are few people; until 10.0 this was never looked at, though the app said that it was
    k = len(names)
    gm = _mean([x for r in rows for x in r])
    cm = [_mean([r[j] for r in rows]) for j in range(k)]
    left = [r[j] - _mean(r) - cm[j] + gm for r in rows for j in range(k)]
    sw = shapiro(left) if 3 <= len(left) <= 5000 and len(set(left)) > 1 else None
    nonnormal = bool(sw and sw[1] < .05 and n < 30)
    if force in ("rm_anova", "friedman"):
        test = force
        why.append("You chose the %s." % TESTS[force])
    elif kind == "scale":
        test = "friedman"
        why.append("These are ratings with ordered answers: the Friedman test compares the times by ranks.")
    elif nonnormal:
        test = "friedman"
        why.append("With fewer than 30 people the answers are far from normal (Shapiro–Wilk p < .05), so the Friedman test is used in place of the repeated-measures ANOVA.")
    else:
        test = "rm_anova"
        why.append("The same people measured three or more times: a repeated-measures ANOVA compares the times.")
    res = {"test": test, "name": TESTS[test], "why": why, "assumptions": [], "n": n, "warnings": []}
    if kind != "scale":
        res["assumptions"].append({"name": "Normality of the residuals (Shapiro–Wilk)", "result": ("W = %s, %s" % (num(sw[0], 3), p_eq(sw[1]))) if sw else "not tested", "ok": not nonnormal})
    if test == "rm_anova":
        ra = rm_anova(rows)
        m = ra.get("mauchly")
        use_gg = bool(m and m["p"] is not None and m["p"] < .05)
        if m:
            res["assumptions"].append({"name": "Sphericity (Mauchly’s test)", "result": "W = %s, χ²(%d) = %s, %s" % (num(m["W"], 3), m["df"], num(m["chi2"]), p_eq(m["p"])),
                                       "ok": not use_gg})
        if use_gg:
            why.append("Mauchly’s test shows the assumption of sphericity is not met, so the Greenhouse–Geisser correction is reported (ε = %s)." % nolead(ra["gg"], 3))
            d1, d2, p = ra["gg"] * ra["df_c"], ra["gg"] * ra["df_e"], ra["p_gg"]
        else:
            d1, d2, p = ra["df_c"], ra["df_e"], ra["p"]
        sig = sig_word(p)
        stat = "F(%s, %s) = %s, %s, ηp² = %s" % (df_txt(d1), df_txt(d2), num(ra["F"]), p_eq(p), nolead(ra["eta2p"]))
        apa = ("A repeated-measures ANOVA%s showed a statistically significant difference across %s, %s." if sig else
               "A repeated-measures ANOVA%s showed no statistically significant difference across %s, %s.") % (
            " with a Greenhouse–Geisser correction" if use_gg else "", ", ".join(_q(nm) for nm in names), stat)
        top = max(range(len(names)), key=lambda j: ra["means"][j])
        plain = ["The mean was highest for %s (%s)." % (_q(names[top]), num(ra["means"][top])),
                 ("If nothing had really changed, differences this large would come up %s (%s)." % (chance_of(p), p_eq(p))) if sig else "The differences can’t be told apart from chance (%s)." % p_eq(p)]
        ph = _times_apart(rows, names) if sig else []
        if ph:
            sp = [r for r in ph if r["p"] < ALPHA]
            apa += " Paired comparisons (Bonferroni-adjusted) showed %s." % ("; ".join("%s higher than %s, %s" % (
                (_q(r["a"]), _q(r["b"]), p_eq(r["p"])) if r["diff"] > 0 else (_q(r["b"]), _q(r["a"]), p_eq(r["p"]))) for r in sp[:6]) if sp else "no single pair of times that differed significantly")
        tables = [_table("Means at each time", ["Time", "n", "M", "SD"], [[nm, n, num(mn), num(sd)] for nm, mn, sd in zip(names, ra["means"], ra["sds"])],
                         "Note. M = mean; SD = standard deviation."),
                  _table("Repeated-measures ANOVA", ["Source", "SS", "df", "MS", "F", "p", "ηp²"],
                         [["Time" + (" (Greenhouse–Geisser)" if use_gg else ""), num(ra["ss_c"]), df_txt(d1), num(ra["ss_c"] / d1), num(ra["F"]), p_cell(p), nolead(ra["eta2p"])],
                          ["Error", num(ra["ss_e"]), df_txt(d2), num(ra["ss_e"] / d2), "", "", ""]], "Note. ηp² = partial eta squared.")]
        if ph:
            tables.append(_table("Which times differ", ["Comparison", "Mean difference", "SE", "Adjusted p", "95% CI"],
                                 [["%s – %s" % (r["a"], r["b"]), num(r["diff"]), num(r["se"]), p_cell(r["p"]), "[%s, %s]" % (num(r["ci"][0]), num(r["ci"][1]))] for r in ph],
                                 "Note. Paired t-tests; p and the intervals are Bonferroni-adjusted for %d comparisons, as SPSS’s." % len(ph)))
        res["posthoc"] = ph
        res.update(apa=apa, plain=plain, tables=tables, figures={"F": ra["F"], "df1": d1, "df2": d2, "p": p, "eta2p": ra["eta2p"], "means": ra["means"]},
                   check={"name": TESTS["friedman"], "p": fr["p"], "agrees": sig_word(fr["p"]) == sig}, spss=SPSS["rm_anova"])
    else:
        sig = sig_word(fr["p"])
        stat = "χ²(%d) = %s, %s, W = %s" % (fr["df"], num(fr["chi2"]), p_eq(fr["p"]), nolead(fr["W"]))
        apa = ("A Friedman test showed a statistically significant difference across %s, %s." if sig else
               "A Friedman test showed no statistically significant difference across %s, %s.") % (", ".join(_q(nm) for nm in names), stat)
        top = max(range(len(names)), key=lambda j: fr["mean_ranks"][j])
        plain = ["Answers were highest for %s (mean rank %s)." % (_q(names[top]), num(fr["mean_ranks"][top])),
                 ("If nothing had really changed, differences this large would come up %s (%s)." % (chance_of(fr["p"]), p_eq(fr["p"]))) if sig else "The differences can’t be told apart from chance (%s)." % p_eq(fr["p"])]
        ph = _ranks_apart(fr, names) if sig else []
        if ph:
            sp = [r for r in ph if r["p"] < ALPHA]
            apa += " Pairwise comparisons (Bonferroni-adjusted) showed %s." % ("; ".join("%s higher than %s, %s" % (
                (_q(r["a"]), _q(r["b"]), p_eq(r["p"])) if r["diff"] > 0 else (_q(r["b"]), _q(r["a"]), p_eq(r["p"]))) for r in sp[:6]) if sp else "no single pair of times that differed significantly")
        tables = [_table("Mean ranks at each time", ["Time", "Mean rank"], [[nm, num(mr)] for nm, mr in zip(names, fr["mean_ranks"])],
                         "Note. Friedman χ²(%d) = %s, %s (N = %d); Kendall’s W = %s. %s." % (fr["df"], num(fr["chi2"]), p_eq(fr["p"]), n, nolead(fr["W"]), _cap(p_note(fr))))]
        if ph:
            tables.append(_table("Which times differ", ["Comparison", "Mean rank difference", "z", "Adjusted p"],
                                 [["%s – %s" % (r["a"], r["b"]), num(r["diff"]), num(r["z"]), p_cell(r["p"])] for r in ph],
                                 "Note. Dunn’s comparisons of the mean ranks; p is Bonferroni-adjusted for %d comparisons, as SPSS’s." % len(ph)))
        res["posthoc"] = ph
        res.update(apa=apa, plain=plain, tables=tables, figures={"chi2": fr["chi2"], "df": fr["df"], "p": fr["p"], "p_asym": fr["p_asym"], "how": fr["how"], "W": fr["W"]}, spss=SPSS["friedman"])
    return res


def _mcnemar(cs, spec):
    a, b = cs
    keep, (va, vb) = _pairs(a, b)
    cats = [c for c in a.get("cats") or [] if c in set(va) | set(vb)]
    if len(set(va) | set(vb)) != 2:
        raise AnalysisError("McNemar’s test needs the same two answers (for example Yes and No) at both times.")
    yes = spec.get("event") if spec.get("event") in cats else (next((c for c in cats if A._YESNO.get(A._norm(c)) == 0), None) or cats[0])
    mc = mcnemar(va, vb, yes)
    sig = sig_word(mc["p"])
    n = len(keep)
    pa = 100.0 * sum(1 for x in va if x == yes) / n
    pb = 100.0 * sum(1 for x in vb if x == yes) / n
    apa = ("McNemar’s test showed a statistically significant change in the share answering %s, from %s%% for %s to %s%% for %s (exact %s)." if sig else
           "McNemar’s test showed no statistically significant change in the share answering %s (%s%% for %s, %s%% for %s; exact %s).") % (
        _q(yes), num(pa, 1), _q(a["label"]), num(pb, 1), _q(b["label"]), p_eq(mc["p"]))
    other = next(c for c in set(va) | set(vb) if c != yes)
    t = _table("%s: %s and %s" % (_q(yes), a["label"], _lowl(b["label"])), ["", "%s: %s" % (b["label"], yes), "%s: %s" % (b["label"], other)],
               [["%s: %s" % (a["label"], yes), sum(1 for x, y in zip(va, vb) if x == yes and y == yes), mc["b"]],
                ["%s: %s" % (a["label"], other), mc["c"], sum(1 for x, y in zip(va, vb) if x != yes and y != yes)]],
               "Note. McNemar’s test, exact binomial p (%s), N = %d." % (p_cell(mc["p"]), n))
    return {"test": "mcnemar", "name": TESTS["mcnemar"], "why": ["The same people answered yes or no twice: McNemar’s test looks at those who changed."],
            "assumptions": [], "n": n, "warnings": [], "apa": apa,
            "plain": ["%d people changed to %s and %d changed away from it." % (mc["c"], _q(yes), mc["b"]),
                      ("If nothing had really changed, this many more changing one way would come up %s (%s)." % (chance_of(mc["p"]), p_eq(mc["p"]))) if sig else "The change can’t be told apart from chance (%s)." % p_eq(mc["p"])],
            "tables": [t], "figures": {"p": mc["p"], "b": mc["b"], "c": mc["c"], "pa": pa, "pb": pb}, "spss": SPSS["mcnemar"]}


def _against(spec, cols):
    y = _need(cols, spec.get("y"), "the answers to test")
    if y["kind"] == "category":
        raise AnalysisError("%s has answers in categories: compare its shares with a chi-square goodness-of-fit test instead." % _q(y["label"]))
    try:
        mu = float(spec.get("value"))
    except (TypeError, ValueError):
        if y["kind"] == "scale":
            mu = (1 + y["npoints"]) / 2.0
        else:
            raise AnalysisError("Type the value to compare the mean with (for example the scale’s middle point or a standard).")
    xs = [float(v) for v in y["values"] if v is not None]
    to = t_one(xs, mu)
    sig = sig_word(to["p"])
    dv = _lowl(y["label"])
    stat = "t(%d) = %s, %s, d = %s" % (to["df"], num(to["t"]), p_eq(to["p"]), num(abs(to["d"])))
    higher = to["md"] > 0
    if sig:
        apa = "A one-sample t-test showed that the mean %s (%s) was significantly %s than %s, %s." % (
            dv, _mtxt(to["mean"], to["sd"]), "higher" if higher else "lower", num(mu), stat)
    else:
        apa = "A one-sample t-test showed that the mean %s (%s) did not differ significantly from %s, %s." % (dv, _mtxt(to["mean"], to["sd"]), num(mu), stat)
    sw = shapiro(xs) if 3 <= len(xs) <= 5000 and len(set(xs)) > 1 else None
    return {"test": "t_one", "name": TESTS["t_one"], "why": ["A one-sample t-test compares the mean with %s." % num(mu)],
            "assumptions": [{"name": "Normality (Shapiro–Wilk)", "result": ("W = %s, %s" % (num(sw[0], 3), p_eq(sw[1]))) if sw else "not tested",
                             "ok": not (sw and sw[1] < .05 and len(xs) < 30)}],
            "n": len(xs), "warnings": [], "apa": apa,
            "plain": ["The mean was %s, %s the value %s." % (num(to["mean"]), "above" if higher else "below", num(mu)),
                      ("If the real mean were %s, a difference this large would come up %s (%s)." % (num(mu), chance_of(to["p"]), p_eq(to["p"]))) if sig else "The difference can’t be told apart from chance (%s)." % p_eq(to["p"])],
            "tables": [_table("%s against %s" % (y["label"], num(mu)), ["n", "M", "SD", "Test value", "Mean difference", "t", "df", "p", "d"],
                              [[to["n"], num(to["mean"]), num(to["sd"]), num(mu), num(to["md"]), num(to["t"]), to["df"], p_cell(to["p"]), num(abs(to["d"]))]],
                              "Note. 95%% CI of the difference [%s, %s]." % (num(to["ci"][0]), num(to["ci"][1])))],
            "figures": {"t": to["t"], "df": to["df"], "p": to["p"], "d": to["d"], "mean": to["mean"], "sd": to["sd"], "mu": mu}, "spss": SPSS["t_one"]}


def _chi2(spec, cols):
    """one outcome (answers in categories) against one or several characteristics: the chi-square test of each, in one
    table as theses set it out (each characteristic's groups with the outcome's n (%) in a row, and its test)"""
    y = _need(cols, spec.get("y"), "the outcome (a question with answers in categories)")
    xs = [cols[i] for i in (spec.get("x") or []) if isinstance(i, str) and i in cols and i != y["id"]][:MAX_PREDICTORS]
    if not xs:
        raise AnalysisError("Choose at least one characteristic to set against %s." % _q(y["label"]))
    if y["kind"] == "number":
        raise AnalysisError("%s is a number: compare its mean across groups instead." % _q(y["label"]))
    y, xs = as_category(y), [as_category(x) for x in xs]              # 11: ratings can be counted too (they stopped with an error)
    ycats = [c for c in (y.get("cats") or []) if c in set(v for v in y["values"] if v is not None)]
    if len(ycats) < 2:
        raise AnalysisError("%s has only one answer, so there is nothing to compare." % _q(y["label"]))
    if len(ycats) > 8:
        raise AnalysisError("%s has more than eight answers. Join some of them first." % _q(y["label"]))
    head = ["Variable", "Category"] + ["%s n (%%)" % c for c in ycats] + ["χ²", "df", "p"]
    rows, results, warns, apa, plain = [], [], [], [], []
    used_fisher = used_caution = how_random = big_fisher = False
    for x in xs:
        if x["kind"] == "number":
            warns.append("%s is a number, so it is left out of this table: compare its mean across the outcome’s groups instead." % _q(x["label"]))
            continue
        keep, (yv, xv) = _pairs(y, x)
        xcats = [c for c in (x.get("cats") or []) if c in set(xv)]
        xcats += [c for c in sorted(set(xv), key=str) if c not in xcats]
        if len(xcats) < 2:
            warns.append("%s has only one answer among those who answered both, so it is left out." % _q(x["label"]))
            continue
        if len(xcats) > 12:
            warns.append("%s has more than twelve answers, so it is left out: join some of them first." % _q(x["label"]))
            continue
        yc = [c for c in ycats if c in set(yv)]
        counts = [[sum(1 for a, b in zip(yv, xv) if b == xc and a == ycc) for ycc in yc] for xc in xcats]
        if len(yc) < 2:
            continue
        ch = chi2_independence(counts)
        fisher = not ch["cochran_ok"] and ch.get("fisher_p") is not None
        caution = not ch["cochran_ok"] and not fisher
        used_fisher |= fisher
        used_caution |= caution
        p = ch["fisher_p"] if fisher else ch["p"]
        mark = "ᵃ" if fisher else ("ᵇ" if caution else "")
        for i, xc in enumerate(xcats):
            tot = sum(counts[i])
            cells = ["%d (%s)" % (counts[i][j], num(100.0 * counts[i][j] / tot, 1)) if tot else "0 (0.0)" for j in range(len(yc))]
            cells = [cells[yc.index(c)] if c in yc else "" for c in ycats]
            rows.append([x["label"] if i == 0 else "", xc] + cells + ([("—" if fisher else num(ch["chi2"])) + mark, ch["df"] if not fisher else "", p_cell(p)] if i == 0 else ["", "", ""]))
        n = ch["n"]
        eff = ("φ = %s" % nolead(ch["phi"])) if ch["cells"] == 4 else ("Cramér’s V = %s" % nolead(ch["cramers_v"]))
        sig = sig_word(p)
        # the outcome answer that differs most between the groups, in words
        focus = yc[1] if len(yc) == 2 and (A._YESNO.get(A._norm(yc[0])) == 1 or A._norm(yc[0]) in ("false", "absent", "negative")) else yc[0]
        if len(yc) == 2 and (A._YESNO.get(A._norm(yc[1])) == 0 or A._norm(yc[1]) in ("true", "present", "positive")):
            focus = yc[1]
        j = yc.index(focus)
        shares = [(xc, 100.0 * counts[i][j] / sum(counts[i])) for i, xc in enumerate(xcats) if sum(counts[i])]
        shares.sort(key=lambda t: -t[1])
        if fisher:
            s = ("%s showed a statistically significant association between %s and %s (%s, N = %d)." if sig else
                 "%s showed no statistically significant association between %s and %s (%s, N = %d).") % (
                "Fisher’s exact test" if ch["cells"] == 4 else "The Fisher–Freeman–Halton exact test", _lowl(x["label"]), _lowl(y["label"]), p_eq(p), n)
            how_random |= ch.get("fisher_how") == "random"
            big_fisher |= ch["cells"] > 4
        else:
            s = ("There was a statistically significant association between %s and %s, χ²(%d, N = %d) = %s, %s, %s." if sig else
                 "There was no statistically significant association between %s and %s, χ²(%d, N = %d) = %s, %s, %s.") % (
                _lowl(x["label"]), _lowl(y["label"]), ch["df"], n, num(ch["chi2"]), p_eq(p), eff)
        if sig and shares:
            s += " %s was most common among %s (%s%%)%s." % (_q(focus), _q(shares[0][0]), num(shares[0][1], 1),
                                                          (", against %s" % A._join(["%s (%s%%)" % (_q(xc), num(sh, 1)) for xc, sh in shares[1:4]])) if len(shares) > 1 else "")
        apa.append(s)
        if sig and shares:
            plain.append("%s and %s go together: %s answered %s most often (%s%%)." % (x["label"], _lowl(y["label"]), _q(shares[0][0]), _q(focus), num(shares[0][1], 1)))
        else:
            plain.append("These answers show no clear link between %s and %s (%s)." % (_lowl(x["label"]), _lowl(y["label"]), p_eq(p)))
        if caution:
            warns.append("For %s, %d of the %d cells have an expected count below 5, so its chi-square test is not reliable. Join its smaller groups (for example the two highest levels) and test again."
                         % (_q(x["label"]), ch["small"], ch["cells"]))
        results.append({"x": x["id"], "label": x["label"], "test": "fisher" if fisher else "chi2", "chi2": ch["chi2"], "df": ch["df"], "p": p, "n": n,
                        "v": ch["cramers_v"], "phi": ch.get("phi"), "or": ch.get("or"), "or_ci": ch.get("or_ci"), "small": ch["small"], "cells": ch["cells"],
                        "counts": counts, "rows": xcats, "cols": yc, "how": ch.get("fisher_how")})
    if not results:
        raise AnalysisError(" ".join(warns) or "Nothing could be tested.")
    for r, ph in zip(results, E11.holm([r["p"] for r in results])):
        r["p_holm"] = ph
    notes = ["Note. Row percentages (of each group)."]
    if used_fisher:
        notes.append("ᵃ Fisher’s exact test (small expected counts%s%s)." % (
            "; the Fisher–Freeman–Halton form for tables larger than two by two" if big_fisher else "", ", from random tables with the same totals" if how_random else ""))
    if used_caution:
        notes.append("ᵇ More than a fifth of the cells have an expected count below 5: interpret with caution.")
    if len(results) > 1:
        # 11: with many tests in one table, one in twenty comes out "significant" by chance alone (Holm 1979)
        sigs = [r for r in results if r["p"] < ALPHA]
        lost = [r["label"] for r in sigs if r["p_holm"] >= ALPHA]
        notes.append("p is given for each test alone.%s" % (" Corrected for %d tests (Holm), %s." % (len(results), (
            "%s no longer reach%s significance" % (A._join([_q(x) for x in lost]), "es" if len(lost) == 1 else "") if lost else "the significant ones stay significant"))) if sigs else "")
        if lost:
            warns.append("%d tests were run together, and about one in twenty comes out significant by chance alone. Corrected for that (Holm), %s %s not significant: say so, or treat %s as a lead to test again."
                         % (len(results), A._join([_q(x) for x in lost]), "is" if len(lost) == 1 else "are", "it" if len(lost) == 1 else "them"))
    one = len(results) == 1
    title = ("Association between %s and %s" % (_lowl(results[0]["label"]), _lowl(y["label"]))) if one else ("Characteristics associated with %s" % _lowl(y["label"]))
    test = results[0]["test"] if one else "chi2"
    return {"test": test, "name": TESTS[test], "why": ["Two questions with answers in categories: the chi-square test of independence shows whether they are associated.",
                                                      "Where a table has small expected counts, Fisher’s exact test is used instead."],
            "assumptions": [{"name": "Expected counts (Cochran’s rule)", "result": "%s: %d of %d cells below 5" % (r["label"], r["small"], r["cells"]),
                             "ok": r["small"] <= .2 * r["cells"]} for r in results],
            "n": max(r["n"] for r in results), "warnings": warns, "apa": " ".join(apa), "plain": plain,
            "tables": [_table(title, head, rows, " ".join(notes), "groups")], "results": results, "figures": {"tests": results}, "spss": SPSS["chi2"]}


def _gof(spec, cols):
    y = _need(cols, spec.get("y"), "the question")
    if y["kind"] == "number":
        raise AnalysisError("%s is a number: a goodness-of-fit test needs answers in categories." % _q(y["label"]))
    y = as_category(y)
    vals = [v for v in y["values"] if v is not None]
    # 11: an answer that was expected and that no one chose counts as nought: it was left out, as if no one had expected it, and
    # the test then said that all was as expected
    want = spec.get("expected") if isinstance(spec.get("expected"), dict) else None
    cats = [c for c in (y.get("cats") or []) if y.get("ordered") or c in set(vals)]
    for c in (want or {}):
        if A._norm(c) not in {A._norm(x) for x in cats} and str(c).strip():
            cats.append(str(c).strip()[:120])
    counts = [sum(1 for v in vals if v == c) for c in cats]
    props = None
    if want:
        byn = {A._norm(k): v for k, v in want.items()}
        try:
            props = [float(byn.get(A._norm(c), 0)) for c in cats]
            if min(props) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise AnalysisError("Give every answer an expected share above 0.")
    g = chi2_goodness(counts, props)
    p, how = g["p"], None
    if g["small"]:
        px, how = E11.fit(counts, props or [1.0] * len(cats))
        p = g["p"] if px is None else px
    sig = sig_word(p)
    apa = ("A chi-square goodness-of-fit test showed that the answers to %s differed significantly from %s, χ²(%d, N = %d) = %s, %s." if sig else
           "A chi-square goodness-of-fit test showed that the answers to %s did not differ significantly from %s, χ²(%d, N = %d) = %s, %s.") % (
        _q(y["label"]), "the shares expected" if props else "equal shares", g["df"], g["n"], num(g["chi2"]), p_eq(p))
    note = "Note. χ²(%d) = %s, %s." % (g["df"], num(g["chi2"]), p_eq(p))
    if how:
        note += " p is %s, because some expected counts are below 5 (the usual p is %s)." % ("exact" if how == "exact" else "from random samples of the same size", p_cell(g["p"]))
    unseen = [c for c, k in zip(cats, counts) if k == 0]
    return {"test": "chi2_gof", "name": TESTS["chi2_gof"], "why": ["The answers’ shares compared with the shares expected (equal, unless you give them)."],
            "assumptions": [{"name": "Expected counts", "result": "%d below 5" % g["small"] + (", so p is counted another way" if how else ""), "ok": g["small"] == 0 or bool(how)}], "n": g["n"],
            "warnings": [] if props or y.get("ordered") else ["Only answers that someone chose are counted. If your question offered an answer that no one chose, give the expected shares so that it is counted too."],
            "apa": apa, "plain": [("If the real shares were as expected, answers this far from them would come up %s (%s)." % (chance_of(p), p_eq(p))) if sig else "These answers don’t show that the shares differ from those expected (%s)." % p_eq(p)]
            + (["No one chose %s." % A._join([_q(c) for c in unseen[:4]])] if unseen else []),
            "tables": [_table(y["label"], ["Answer", "Observed n", "Expected n", "Residual"],
                              [[c, o, num(e, 1), num(o - e, 1)] for c, o, e in zip(cats, counts, g["expected"])], note)],
            "figures": {"chi2": g["chi2"], "df": g["df"], "p": p, "p_asym": g["p"], "how": how}, "spss": SPSS["chi2_gof"]}


def _relate(spec, cols):
    ids = [i for i in ([spec.get("y")] + list(spec.get("x") or [])) if isinstance(i, str) and i in cols]
    ids = list(dict.fromkeys(ids))
    cs = [cols[i] for i in ids]
    if len(cs) < 2:
        raise AnalysisError("Choose at least two questions or scores.")
    if all(c["kind"] == "category" for c in cs) or (len(cs) == 2 and any(c["kind"] == "category" for c in cs)):
        cat = [c for c in cs if c["kind"] == "category"]
        other = [c for c in cs if c["kind"] != "category"]
        if len(cs) == 2 and len(cat) == 1:
            return _compare({"y": other[0]["id"], "group": cat[0]["id"], "test": spec.get("test")}, cols)
        return _chi2({"y": cs[0]["id"], "x": [c["id"] for c in cs[1:]]}, cols)
    cs = [c for c in cs if c["kind"] in ("number", "scale")][:12]
    method = spec.get("test") if spec.get("test") in ("pearson", "spearman", "kendall") else None
    why = []
    nl = []
    if not method:
        if any(c["kind"] == "scale" for c in cs):
            method = "spearman"
            why.append("A rating’s steps are ordered but not measured amounts, so Spearman’s rank correlation is used.")
        else:
            bad = False
            for c in cs:
                xs = [float(v) for v in c["values"] if v is not None]
                sw = shapiro(xs) if 3 <= len(xs) <= 5000 and len(set(xs)) > 1 else None
                ok = not (sw and sw[1] < .05 and len(xs) < 30)
                bad |= not ok
                if sw:
                    nl.append({"name": "Normality of %s (Shapiro–Wilk)" % _q(c["label"]), "result": "W = %s, %s" % (num(sw[0], 3), p_eq(sw[1])), "ok": ok})
            method = "spearman" if bad else "pearson"
            why.append("Spearman’s rank correlation is used: in fewer than 30 answers one of them is far from normal." if bad else
                       "Two measured amounts: Pearson’s correlation shows how closely they rise and fall together.")
    else:
        why.append("You chose %s." % TESTS[method])
    sym = {"pearson": "r", "spearman": "rₛ", "kendall": "τb"}[method]
    pairs = []
    for i in range(len(cs)):
        for j in range(i + 1, len(cs)):
            keep, (a, b) = _pairs(cs[i], cs[j])
            if len(keep) < 3:
                continue
            try:
                rr = correlation(a, b, method)
            except AnalysisError:
                continue
            pairs.append((i, j, rr))
    if not pairs:
        raise AnalysisError("No two of those have three or more people with both answers and some spread in them.")
    res = {"test": method, "name": TESTS[method], "why": why, "assumptions": nl, "warnings": [], "spss": SPSS[method]}

    def stat(rr):
        df = rr["n"] - 2
        s = "%s(%d) = %s, %s" % (sym, df, nolead(rr["r"]), p_eq(rr["p"])) if method != "kendall" else "τb = %s, %s, N = %d" % (nolead(rr["r"]), p_eq(rr["p"]), rr["n"])
        if rr.get("ci") and method == "pearson":
            s += ", 95%% CI [%s, %s]" % (nolead(rr["ci"][0]), nolead(rr["ci"][1]))
        return s
    sents, plain = [], []
    for i, j, rr in pairs[:12]:
        a, b = cs[i]["label"], cs[j]["label"]
        sig = sig_word(rr["p"])
        dirw = "positive" if rr["r"] > 0 else "negative"
        if sig:
            sents.append("There was a statistically significant %s %s correlation between %s and %s, %s." % (size_r(rr["r"]), dirw, _lowl(a), _lowl(b), stat(rr)))
            plain.append("%s and %s %s (%s, %s)." % (a, _lowl(b), "rise together" if rr["r"] > 0 else "move in opposite directions: as one rises the other falls",
                                                     "a %s relationship" % size_r(rr["r"]), p_eq(rr["p"])))
        else:
            sents.append("There was no statistically significant correlation between %s and %s, %s." % (_lowl(a), _lowl(b), stat(rr)))
            plain.append("%s and %s showed no clear relationship (%s). That is not proof that there is none." % (a, _lowl(b), p_eq(rr["p"])))
    if len(cs) == 2:
        i, j, rr = pairs[0]
        tables = [_table("Correlation between %s and %s" % (_lowl(cs[0]["label"]), _lowl(cs[1]["label"])), ["Variables", "n", sym, "p"] + (["95% CI"] if rr.get("ci") and method == "pearson" else []),
                         [["%s and %s" % (cs[0]["label"], _lowl(cs[1]["label"])), rr["n"], nolead(rr["r"]), p_cell(rr["p"])] +
                          (["[%s, %s]" % (nolead(rr["ci"][0]), nolead(rr["ci"][1]))] if rr.get("ci") and method == "pearson" else [])],
                         ("Note. %s." % _cap(p_note(rr))) if rr.get("how") else "")]
    else:
        star = {}
        for i, j, rr in pairs:
            star[(j, i)] = nolead(rr["r"]) + ("**" if rr["p"] < .01 else "*" if rr["p"] < .05 else "")
        head = ["Variable", "n", "M", "SD"] + [str(k + 1) for k in range(len(cs) - 1)]
        rows = []
        for i, c in enumerate(cs):
            xs = [float(v) for v in c["values"] if v is not None]
            rows.append(["%d. %s" % (i + 1, c["label"]), len(xs), num(_mean(xs)), num(_sd(xs))] +
                        [("—" if k == i else star.get((i, k), "")) if k <= i else "" for k in range(len(cs) - 1)])
        ns = sorted({rr["n"] for _, _, rr in pairs})
        hp = E11.holm([rr["p"] for _, _, rr in pairs])
        lost = sum(1 for (_, _, rr), h in zip(pairs, hp) if rr["p"] < ALPHA <= h)
        tables = [_table("Correlations between the variables (%s)" % TESTS[method], head, rows,
                         "Note. N = %s. * p < .05. ** p < .01.%s" % (str(ns[0]) if len(ns) == 1 else "%d to %d (pairwise)" % (ns[0], ns[-1]),
                                                                     " Each p is for its pair alone; corrected for %d pairs (Holm), %s." % (len(pairs), "%d of them no longer reach%s .05" % (lost, "es" if lost == 1 else "") if lost else "the same ones stay significant") if any(rr["p"] < ALPHA for _, _, rr in pairs) else ""))]
        if lost:
            res["warnings"].append("%d pairs were tested together, and about one in twenty comes out significant by chance alone. Corrected for that (Holm), %d of the significant ones no longer %s." % (len(pairs), lost, "is" if lost == 1 else "are"))
    res.update(apa=" ".join(sents), plain=plain, tables=tables, n=max(rr["n"] for _, _, rr in pairs),
               pairs=[{"a": cs[i]["label"], "b": cs[j]["label"], "r": rr["r"], "p": rr["p"], "how": rr.get("how"), "n": rr["n"], "ci": list(rr["ci"]) if rr.get("ci") else None} for i, j, rr in pairs],
               figures={"pairs": [{"a": cs[i]["id"], "b": cs[j]["id"], "r": rr["r"], "p": rr["p"], "n": rr["n"]} for i, j, rr in pairs]})
    return res


def _design(xs, ref, rows_idx):
    """The predictors as columns of numbers: a number or a rating as itself; answers in categories as one 0/1 column a
    group, against a reference group (the person's choice, else "No" for a yes/no question, else the first group).
    -> (matrix rows for rows_idx, names, blocks: [(x, [column indexes], ref, groups)])"""
    names, blocks, getters = [], [], []
    for x in xs:
        if x["kind"] in ("number", "scale"):
            blocks.append((x, [len(names)], None, None))
            names.append(x["label"])
            getters.append(lambda r, x=x: [float(x["values"][r])])
            continue
        present = set(x["values"][r] for r in rows_idx)
        cats = [c for c in (x.get("cats") or []) if c in present]
        cats += [c for c in sorted(present - set(cats), key=str)]
        if len(cats) < 2:
            continue
        want = (ref or {}).get(x["id"])
        if want in cats:
            rc = want
        elif x.get("yesno") and any(A._YESNO.get(A._norm(c)) == 1 for c in cats):
            rc = next(c for c in cats if A._YESNO.get(A._norm(c)) == 1)
        else:
            rc = cats[0]
        others = [c for c in cats if c != rc]
        idx = list(range(len(names), len(names) + len(others)))
        names += ["%s: %s" % (x["label"], c) for c in others]
        blocks.append((x, idx, rc, others))
        getters.append(lambda r, x=x, others=others: [1.0 if x["values"][r] == c else 0.0 for c in others])
    X = [[v for g in getters for v in g(r)] for r in rows_idx]
    return X, names, blocks


def _predict(spec, cols):
    y = _need(cols, spec.get("y"), "the outcome to predict")
    xs = [cols[i] for i in dict.fromkeys(spec.get("x") or []) if isinstance(i, str) and i in cols and i != y["id"]][:MAX_PREDICTORS]
    if not xs:
        raise AnalysisError("Choose at least one thing that may predict %s." % _q(y["label"]))
    if y["kind"] in ("number", "scale") and not spec.get("event"):
        return _linreg(y, xs, spec)
    return _logreg(y, xs, spec)


def _linreg(y, xs, spec):
    rows_idx = [r for r in range(len(y["values"])) if y["values"][r] is not None and all(x["values"][r] is not None for x in xs)]
    if len(rows_idx) < 10:
        raise AnalysisError("Fewer than ten people have an answer to every one of these questions.")
    X, names, blocks = _design(xs, spec.get("ref"), rows_idx)
    terms = {"%s: %s" % (b[0]["label"], c): (b[0]["label"], c, b[2]) for b in blocks if b[2] for c in b[3]}
    yv = [float(y["values"][r]) for r in rows_idx]
    m = ols(yv, X, names)
    n, p = m["n"], m["p"]
    warns = []
    if n < 10 * p:
        warns.append("There are %d people for %d predictor terms; at least 10 for each (%d) is the usual rule, so the results are less certain." % (n, p, 10 * p))
    hi_vif = [c for c in m["coefs"][1:] if c.get("vif") and c["vif"] > 10]
    if hi_vif:
        warns.append("%s overlap%s strongly with the other predictors (VIF above 10): consider leaving %s out." % (
            ", ".join(_q(c["name"]) for c in hi_vif), "s" if len(hi_vif) == 1 else "", "it" if len(hi_vif) == 1 else "one of them"))
    sw = shapiro(m["resid"]) if 3 <= n <= 5000 else None
    bp = spread_check(X, m)
    fans = bool(bp and bp["p"] < .05)
    if fans:
        warns.append("The errors are not evenly spread: they are larger at one end than the other (Breusch–Pagan %s). The p-values and intervals below allow for that (HC3 robust standard errors)." % p_eq(bp["p"]))
        for c in m["coefs"]:
            c["p_plain"], c["p"], c["ci"] = c["p"], c["p_robust"], c["ci_robust"]
    odd = [e for e in m["resid"] if m["see"] > 0 and abs(e) > 4 * m["see"]]
    if odd:
        warns.append("%d answer%s lie%s far from what the model expects (more than four times its usual error). Check %s typed rightly, and see whether the result holds without %s." % (
            len(odd), "" if len(odd) == 1 else "s", "s" if len(odd) == 1 else "", "that it was" if len(odd) == 1 else "that they were", "it" if len(odd) == 1 else "them"))
    assumptions = [{"name": "Normality of the residuals (Shapiro–Wilk)", "result": ("W = %s, %s" % (num(sw[0], 3), p_eq(sw[1]))) if sw else "not tested",
                    "ok": not (sw and sw[1] < .05 and n < 30)},
                   {"name": "Even spread of the residuals (Breusch–Pagan)", "result": ("χ²(%d) = %s, %s%s" % (bp["df"], num(bp["lm"]), p_eq(bp["p"]), ": allowed for below" if fans else "")) if bp else "not tested", "ok": not fans},
                   {"name": "Independence of the residuals (Durbin–Watson)", "result": num(m["dw"]) if m["dw"] is not None else "", "ok": m["dw"] is None or 1.5 <= m["dw"] <= 2.5},
                   {"name": "Multicollinearity (largest VIF)", "result": num(max([c["vif"] for c in m["coefs"][1:] if c.get("vif")] or [1.0])), "ok": not hi_vif}]
    dv = _lowl(y["label"])
    sig = sig_word(m["p_F"])
    stat = "R² = %s, adjusted R² = %s, F(%d, %d) = %s, %s" % (nolead(m["r2"]), nolead(m["adj_r2"]), m["dfr"], m["dfe"], num(m["F"]), p_eq(m["p_F"]))
    preds = m["coefs"][1:]
    sigp = [c for c in preds if c["p"] is not None and c["p"] < ALPHA]
    nonp = [c for c in preds if c not in sigp]
    kind_ = "multiple" if p > 1 else "simple"
    if sig:
        apa = "A " + kind_ + " linear regression showed that the model explained %s%% of the variance in %s, %s." % (num(100 * m["r2"], 1), dv, stat)
    else:
        apa = "A " + kind_ + " linear regression showed that the model did not significantly explain %s, %s." % (dv, stat)
    def said(c):
        term = terms.get(c["name"])
        return ("being in %s rather than %s" % (_q(term[1]), _q(term[2]))) if term else _lowl(c["name"])
    if sigp:
        apa += " %s significantly predicted %s%s." % (_cap(A._join(["%s (β = %s, %s)" % (said(c), num(c["beta"]), p_eq(c["p"])) for c in sigp])), dv,
                                                     ("; %s did not" % A._join(said(c) for c in nonp)) if nonp and len(nonp) <= 4 else "")
    plain = ["Together the predictors account for %s%% of the differences in %s (%s)." % (num(100 * m["r2"], 1), dv, size_r2(m["r2"]))]
    for c in sigp[:5]:
        term = terms.get(c["name"])
        if term:
            plain.append("%s rather than %s (%s): %s %s points %s, with the others held equal." % (
                _q(term[1]), _q(term[2]), _lowl(term[0]), dv, num(abs(c["B"])), "higher" if c["B"] > 0 else "lower"))
        else:
            plain.append("Each one-point rise in %s goes with %s of %s in %s, with the others held equal." % (
                _lowl(c["name"]), "a rise" if c["B"] > 0 else "a fall", num(abs(c["B"])), dv))
    t1 = _table("Model summary", ["R", "R²", "Adjusted R²", "SE of the estimate"], [[nolead(m["r"]), nolead(m["r2"]), nolead(m["adj_r2"]), num(m["see"])]], "")
    t2 = _table("ANOVA of the regression", ["Source", "SS", "df", "MS", "F", "p"],
                [["Regression", num(m["ssr"]), m["dfr"], num(m["msr"]), num(m["F"]), p_cell(m["p_F"])], ["Residual", num(m["sse"]), m["dfe"], num(m["mse"]), "", ""],
                 ["Total", num(m["sst"]), m["dfr"] + m["dfe"], "", "", ""]], "")
    refs = {b[0]["id"]: b[2] for b in blocks if b[2]}
    t3 = _table("Predictors of %s" % dv, ["Predictor", "B", "Robust SE" if fans else "SE", "β", "t", "p", "95% CI for B", "VIF"],
                [[c["name"], num(c["B"]), num(c["se_robust"] if fans else c["se"]), "" if c["name"] == "(Constant)" else num(c["beta"]), num(c["t_robust"] if fans else c["t"]), p_cell(c["p"]),
                  "[%s, %s]" % (num(c["ci"][0]), num(c["ci"][1])), "" if c["name"] == "(Constant)" else num(c.get("vif"))] for c in m["coefs"]],
                "Note. B = unstandardised coefficient; β = standardised coefficient; VIF = variance inflation factor.%s%s" % (
                    " Robust SE = standard errors that allow for uneven spread (HC3)." if fans else "",
                    (" Reference groups: %s." % "; ".join("%s: %s" % (cols_label(b[0]), b[2]) for b in blocks if b[2])) if refs else ""))
    return {"test": "linreg", "name": TESTS["linreg"], "why": ["Several things that may predict one score: multiple linear regression shows how much each adds, with the others held equal."],
            "assumptions": assumptions, "n": n, "warnings": warns, "apa": apa, "plain": plain, "tables": [t1, t2, t3],
            "figures": {"r2": m["r2"], "adj_r2": m["adj_r2"], "F": m["F"], "df1": m["dfr"], "df2": m["dfe"], "p": m["p_F"],
                        "coefs": [{"name": c["name"], "B": c["B"], "se": c["se"], "beta": c.get("beta"), "t": c["t"], "p": c["p"], "ci": list(c["ci"]),
                                   "se_robust": c.get("se_robust"), "p_robust": c.get("p_robust")} for c in m["coefs"]], "fans": fans, "bp": bp},
            "spss": SPSS["linreg"]}


def cols_label(x):
    return x["label"]


def _or_txt(o, ci):
    return "%s (%s–%s)" % (num(o), num(ci[0]), num(ci[1])) if ci else num(o)


def _logreg(y, xs, spec):
    present = [v for v in y["values"] if v is not None]
    ycats = [c for c in (y.get("cats") or []) if c in set(present)] if y["kind"] != "number" else sorted(set(present))
    ycats = [c for c in ycats] or sorted(set(present), key=str)
    if len(ycats) != 2:
        raise AnalysisError("Logistic regression needs an outcome with exactly two answers; %s has %d. Join its answers into two first (for example “Good” and “Not good”)." % (_q(y["label"]), len(ycats)))
    want = spec.get("event")
    if want in ycats:
        event = want
    elif any(A._YESNO.get(A._norm(c)) == 0 for c in ycats):
        event = next(c for c in ycats if A._YESNO.get(A._norm(c)) == 0)
    else:
        event = ycats[0]
    other = next(c for c in ycats if c != event)
    rows_all = [r for r in range(len(y["values"])) if y["values"][r] is not None and all(x["values"][r] is not None for x in xs)]
    if len(rows_all) < 20:
        raise AnalysisError("Fewer than twenty people have an answer to every one of these questions.")
    yv = [1 if y["values"][r] == event else 0 for r in rows_all]
    events = min(sum(yv), len(yv) - sum(yv))
    X, names, blocks = _design(xs, spec.get("ref"), rows_all)
    warns = []
    if events < 10 * len(names):
        warns.append("The smaller outcome group has %d people for %d predictor terms; at least 10 for each (%d) is the usual rule, so the adjusted odds ratios are less certain." % (events, len(names), 10 * len(names)))
    fit = logit(yv, X, names)
    if fit["separation"] or any(abs(c["B"]) > 10 for c in fit["coefs"][1:]):
        warns.append("A group has (almost) only one outcome, so its odds ratio can’t be estimated well (it is very large or very small). Join that group with another and run it again.")
    # the crude odds ratio of each predictor alone (its own complete answers)
    crude = {}
    for x in xs:
        ri = [r for r in range(len(y["values"])) if y["values"][r] is not None and x["values"][r] is not None]
        Xc, nm_c, bl = _design([x], spec.get("ref"), ri)
        if not nm_c:
            continue
        try:
            fc = logit([1 if y["values"][r] == event else 0 for r in ri], Xc, nm_c)
        except AnalysisError:
            continue
        for c in fc["coefs"][1:]:
            crude[c["name"]] = (c, len(ri))
    head = ["Variable", "Category", "COR (95% CI)", "p", "AOR (95% CI)", "p"]
    rows, sents = [], []
    if _QWORD.match(y["label"]):
        odds_of = "answering %s to %s" % (_q(event), _lowl(y["label"]))
    elif A._YESNO.get(A._norm(event)) == 0:
        odds_of = _lowl(y["label"])
    else:
        odds_of = "%s being %s" % (_lowl(y["label"]), _q(event))
    coef_by = {c["name"]: c for c in fit["coefs"][1:]}
    for x, idx, rc, others in blocks:
        if rc is None:
            nm = x["label"]
            cc = crude.get(nm, (None, 0))[0]
            ac = coef_by.get(nm)
            rows.append([x["label"], "(per one-step rise)", _or_txt(cc["exp"], cc.get("ci")) if cc else "", p_cell(cc["p"]) if cc else "",
                         _or_txt(ac["exp"], ac.get("ci")) if ac else "", p_cell(ac["p"]) if ac else ""])
            if ac and ac["p"] is not None and ac["p"] < ALPHA:
                sents.append("Each one-step rise in %s was associated with %s odds of %s (AOR = %s, 95%% CI [%s, %s], %s)." % (
                    _lowl(x["label"]), "higher" if ac["exp"] > 1 else "lower", odds_of, num(ac["exp"]), num(ac["ci"][0]), num(ac["ci"][1]), p_eq(ac["p"])))
            continue
        rows.append([x["label"], rc, "1.00 (Ref)", "", "1.00 (Ref)", ""])
        for c in others:
            nm = "%s: %s" % (x["label"], c)
            cc = crude.get(nm, (None, 0))[0]
            ac = coef_by.get(nm)
            rows.append(["", c, _or_txt(cc["exp"], cc.get("ci")) if cc else "", p_cell(cc["p"]) if cc else "",
                         _or_txt(ac["exp"], ac.get("ci")) if ac else "", p_cell(ac["p"]) if ac else ""])
            if ac and ac["p"] is not None and ac["p"] < ALPHA and ac.get("ci"):
                sents.append("Compared with the %s group, respondents in the %s group of %s had %s times the odds of %s (AOR = %s, 95%% CI [%s, %s], %s)." % (
                    _q(rc), _q(c), _lowl(x["label"]), num(ac["exp"]), odds_of, num(ac["exp"]), num(ac["ci"][0]), num(ac["ci"][1]), p_eq(ac["p"])))
    sig_model = fit["p_model"] is not None and fit["p_model"] < ALPHA
    hl = fit["hl"]
    model_txt = "χ²(%d) = %s, %s, Nagelkerke R² = %s" % (fit["df"], num(fit["chi2"]), p_eq(fit["p_model"]), nolead(fit["nagelkerke"]))
    on = A._join([_lowl(x["label"]) for x in xs])
    if sig_model:
        apa = "A binary logistic regression of %s (%s against %s) on %s was statistically significant, %s, and classified %s%% of respondents correctly." % (
            _lowl(y["label"]), _q(event), _q(other), on, model_txt, num(fit["pct_correct"], 1))
    else:
        apa = "A binary logistic regression of %s (%s against %s) on %s was not statistically significant, %s." % (_lowl(y["label"]), _q(event), _q(other), on, model_txt)
    if sents:
        apa += " " + " ".join(sents[:6])
    elif sig_model:
        apa += " No single predictor was significant with the others held equal."
    plain = ["Odds ratios above 1 mean higher odds of %s than the reference group, below 1 lower odds." % _q(event),
             "%d of %d people answered %s." % (sum(yv), len(yv), _q(event))]
    fit_rows = [["Omnibus test of the model", "χ²(%d)\u00a0=\u00a0%s, %s" % (fit["df"], num(fit["chi2"]), p_eq(fit["p_model"]).replace(" = ", "\u00a0=\u00a0"))],
                ["−2 log likelihood", num(fit["m2ll"])], ["Cox & Snell R²", nolead(fit["cox_snell"])], ["Nagelkerke R²", nolead(fit["nagelkerke"])]]
    if hl:
        fit_rows.append(["Hosmer–Lemeshow test", "χ²(%d)\u00a0=\u00a0%s, %s" % (hl["df"], num(hl["chi2"]), p_eq(hl["p"]).replace(" = ", "\u00a0=\u00a0"))])
    fit_rows.append(["Correctly classified", "%s%%" % num(fit["pct_correct"], 1)])
    assumptions = [{"name": "Fit of the model (Hosmer–Lemeshow)", "result": ("χ²(%d) = %s, %s" % (hl["df"], num(hl["chi2"]), p_eq(hl["p"]))) if hl else "not tested",
                    "ok": not hl or hl["p"] >= .05},
                   {"name": "Events for each predictor term", "result": "%d people in the smaller group, %d terms" % (events, len(names)), "ok": events >= 10 * len(names)}]
    return {"test": "logreg", "name": TESTS["logreg"],
            "why": ["A yes-or-no outcome and things that may predict it: binary logistic regression gives each one’s odds ratio, alone (crude, COR) and with the others held equal (adjusted, AOR)."],
            "assumptions": assumptions, "n": len(rows_all), "warnings": warns, "apa": apa, "plain": plain, "event": event,
            "tables": [_table("Factors associated with %s (%s)" % (_lowl(y["label"]), event), head, rows,
                              "Note. COR = crude odds ratio (each variable alone); AOR = adjusted odds ratio (all together, n = %d); CI = confidence interval; Ref = reference group." % len(rows_all), "groups"),
                       _table("Fit of the model", ["Measure", "Value"], fit_rows, "")],
            "figures": {"chi2": fit["chi2"], "df": fit["df"], "p": fit["p_model"], "nagelkerke": fit["nagelkerke"], "cox_snell": fit["cox_snell"],
                        "pct_correct": fit["pct_correct"], "hl": hl, "coefs": [{"name": c["name"], "B": c["B"], "se": c["se"], "wald": c["wald"], "p": c["p"],
                                                                              "or": c["exp"], "ci": list(c["ci"]) if c.get("ci") else None} for c in fit["coefs"]]},
            "spss": SPSS["logreg"]}


def f_q(p, d1, d2):
    """the value of F with the share p below it"""
    lo, hi = 0.0, 1.0
    while 1 - p_f(hi, d1, d2) < p and hi < 1e9:
        hi *= 2
    for _ in range(100):
        mid = (lo + hi) / 2
        if 1 - p_f(mid, d1, d2) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def omega_total(items):
    """11: McDonald's omega of one scale: a single factor by principal axes, its loadings on the items' own spread. Alpha takes
    every item to count alike and is too low when they don't (McNeish 2018, Psychological Methods 23, 412-433)."""
    k = len(items)
    if k < 3:
        return None
    sds = [_sd(v) for v in items]
    if min(sds) <= 0:
        return None
    R = [[1.0 if i == j else pearson(items[i], items[j]) for j in range(k)] for i in range(k)]
    h = [max(abs(R[i][j]) for j in range(k) if j != i) for i in range(k)]
    lam = [math.sqrt(x) for x in h]
    for _ in range(500):
        M = [[h[i] if i == j else R[i][j] for j in range(k)] for i in range(k)]
        v = lam if any(lam) else [1.0] * k
        for _ in range(60):
            w = [math.fsum(M[i][j] * v[j] for j in range(k)) for i in range(k)]
            size = math.sqrt(math.fsum(x * x for x in w))
            if size <= 0:
                return None
            v = [x / size for x in w]
        ev = math.fsum(v[i] * M[i][j] * v[j] for i in range(k) for j in range(k))
        if ev <= 0:
            return None
        lam = [math.sqrt(ev) * x for x in v]
        new = [min(.995, x * x) for x in lam]
        if max(abs(a - b) for a, b in zip(new, h)) < 1e-7:
            h = new
            break
        h = new
    top = math.fsum(l * s for l, s in zip(lam, sds)) ** 2
    return top / (top + math.fsum(s * s * (1 - x) for s, x in zip(sds, h)))


def _alpha(spec, cols):
    ids = [i for i in dict.fromkeys(spec.get("items") or []) if isinstance(i, str) and i in cols][:MAX_ITEMS]
    cs = [cols[i] for i in ids if cols[i]["kind"] in ("scale", "number")]
    if len(cs) < 2:
        raise AnalysisError("Choose at least two items of the scale (rated or scored answers).")
    rev = set(i for i in (spec.get("reverse") or []) if isinstance(i, str))
    keep, vals = _pairs(*cs)
    if len(keep) < 3:
        raise AnalysisError("Fewer than three people answered every one of these items.")
    items = []
    for c, v in zip(cs, vals):
        v = [float(x) for x in v]
        if c["id"] in rev:
            lo, hi = (1.0, float(c["npoints"])) if c["kind"] == "scale" else (min(v), max(v))
            v = [lo + hi - x for x in v]
        items.append(v)
    ca = cronbach(items)
    # 11: the 95% interval of alpha (Feldt 1965; Feldt, Woodruff & Salih 1987), and omega beside it
    d1, d2 = ca["n"] - 1, (ca["n"] - 1) * (ca["k"] - 1)
    aci = (1 - (1 - ca["alpha"]) * f_q(.975, d1, d2), 1 - (1 - ca["alpha"]) * f_q(.025, d1, d2))
    om = omega_total(items)
    name = re.sub(r"\s+", " ", str(spec.get("label") or "The scale")).strip()[:80] or "The scale"
    warns = []
    neg = [c["label"] for c, it in zip(cs, ca["items"]) if it["r_it"] is not None and it["r_it"] < 0]
    if neg:
        warns.append("%s go%s against the rest of the scale (a negative item-total correlation): %s it scored the other way round? Turn it in “Scored the other way”." % (
            A._join([_q(x) for x in neg]), "es" if len(neg) == 1 else "", "is" if len(neg) == 1 else "are any of them"))
    low = [c["label"] for c, it in zip(cs, ca["items"]) if it["r_it"] is not None and 0 <= it["r_it"] < .3]
    if low:
        warns.append("%s fit%s the scale weakly (item-total correlation below .30)." % (A._join([_q(x) for x in low]), "s" if len(low) == 1 else ""))
    up = [(c["label"], it["alpha_del"]) for c, it in zip(cs, ca["items"]) if it["alpha_del"] is not None and it["alpha_del"] > ca["alpha"] + .02]
    if up:
        warns.append("Leaving out %s would raise alpha to %s." % (_q(up[0][0]), nolead(up[0][1])))
    if ca["alpha"] > .95:
        warns.append("Alpha above .95 can mean some items repeat each other.")
    if aci[0] < .7 <= ca["alpha"]:
        warns.append("With %d people the real alpha could be as low as %s, under the usual .70. More people would settle it." % (ca["n"], nolead(aci[0])))
    apa = "%s showed %s internal consistency, Cronbach’s α = %s, 95%% CI [%s, %s]%s (%d items, n = %d)." % (
        name, size_alpha(ca["alpha"]), nolead(ca["alpha"]), nolead(aci[0]), nolead(aci[1]), (", McDonald’s ω = %s" % nolead(om)) if om is not None else "", ca["k"], ca["n"])
    return {"test": "alpha", "name": TESTS["alpha"], "why": ["Cronbach’s alpha shows how well the items of one scale measure the same thing (.70 or more is usually taken as acceptable)."],
            "assumptions": [], "n": ca["n"], "warnings": warns, "apa": apa,
            "plain": ["The items hang together %s (α = %s)." % ({"excellent": "very well", "good": "well", "acceptable": "acceptably"}.get(size_alpha(ca["alpha"]), "poorly"), nolead(ca["alpha"])),
                      "Alpha shows that the items move together. It doesn’t show that they measure what you mean them to: that rests on where they come from and on experts’ judgement."],
            "tables": [_table("Reliability of %s" % _lowl(name), ["Cronbach’s α", "95% CI", "α (standardised items)", "McDonald’s ω", "Items", "n"],
                              [[nolead(ca["alpha"]), "[%s, %s]" % (nolead(aci[0]), nolead(aci[1])), nolead(ca["std_alpha"]) if ca["std_alpha"] is not None else "", nolead(om) if om is not None else "", ca["k"], ca["n"]]],
                              "Note. ω = McDonald’s omega (one factor), which does not take every item to count alike."),
                       _table("Item-total statistics", ["Item", "M", "SD", "Corrected item-total r", "α if item deleted"],
                              [[c["label"] + (" (reversed)" if c["id"] in rev else ""), num(it["mean"]), num(it["sd"]), nolead(it["r_it"]) if it["r_it"] is not None else "",
                                nolead(it["alpha_del"]) if it["alpha_del"] is not None else ""] for c, it in zip(cs, ca["items"])], "")],
            "figures": {"alpha": ca["alpha"], "alpha_ci": list(aci), "omega": om, "std_alpha": ca["std_alpha"], "k": ca["k"], "n": ca["n"], "items": [dict(it, id=c["id"]) for c, it in zip(cs, ca["items"])]},
            "spss": SPSS["alpha"]}


def _hist(label, xs, missing):
    """10.0: a histogram's bins as SPSS's default would roughly draw them (Sturges' rule), whole-number edges for whole numbers"""
    lo, hi = min(xs), max(xs)
    k = max(1, min(20, int(math.ceil(math.log2(len(xs)) + 1))))
    if all(float(x).is_integer() for x in xs) and hi - lo + 1 <= 20:
        edges = [lo - .5 + i for i in range(int(hi - lo) + 2)]
    elif hi == lo:
        edges = [lo - .5, lo + .5]
    else:
        w = (hi - lo) / k
        edges = [lo + i * w for i in range(k + 1)]
    counts = [0] * (len(edges) - 1)
    for x in xs:
        i = min(len(counts) - 1, max(0, int((x - edges[0]) // (edges[1] - edges[0]))))
        counts[i] += 1
    return {"kind": "hist", "label": label, "edges": [round(e, 6) for e in edges], "counts": counts, "missing": missing}


def _describe(spec, cols):
    ids = [i for i in dict.fromkeys(spec.get("vars") or ([spec.get("y")] if spec.get("y") else [])) if isinstance(i, str) and i in cols][:30]
    if not ids:
        raise AnalysisError("Choose what to describe.")
    nums = [cols[i] for i in ids if cols[i]["kind"] in ("number", "scale")]
    cats = [cols[i] for i in ids if cols[i]["kind"] == "category"]
    tables, plain, charts = [], [], []
    if nums:
        rows = []
        for c in nums:
            xs = [float(v) for v in c["values"] if v is not None]
            if not xs:
                continue
            d = describe(xs)
            sw = shapiro(xs) if 3 <= len(xs) <= 5000 and len(set(xs)) > 1 else None
            charts.append(_hist(c["label"], xs, len(c["values"]) - len(xs)))
            rows.append([c["label"], d["n"], len(c["values"]) - len(xs), num(d["mean"]), num(d["sd"]), num(d["median"]), "%s–%s" % (num(d["q1"]), num(d["q3"])),
                         "%s–%s" % (num(d["min"]), num(d["max"])), num(d.get("skew")) if d.get("skew") is not None else "",
                         num(d.get("kurt")) if d.get("kurt") is not None else "", p_cell(sw[1]) if sw else ""])
            plain.append("%s: the average was %s (half the answers between %s and %s)." % (c["label"], num(d["mean"]), num(d["q1"]), num(d["q3"])))
        tables.append(_table("Descriptive statistics", ["Variable", "n", "Missing", "M", "SD", "Median", "IQR", "Range", "Skewness", "Kurtosis", "Shapiro–Wilk p"], rows,
                             "Note. IQR = the middle half of the answers (25th to 75th percentile)."))
    for c in cats:
        vals = [v for v in c["values"] if v is not None]
        n = len(vals)
        if not n:
            continue
        order = [x for x in c.get("cats") or [] if x in set(vals)]
        gone = len(c["values"]) - n
        # 10.0: the people who left it unanswered are shown, not dropped without a word (the percentages are of those who answered)
        tables.append(_table(c["label"], ["Answer", "Frequency (n)", "Percentage (%)"],
                             [[x, sum(1 for v in vals if v == x), num(100.0 * sum(1 for v in vals if v == x) / n, 1)] for x in order] + [["Total", n, "100.0"]]
                             + ([["No answer", gone, ""]] if gone else []),
                             "Note. Percentages are of the %d who answered." % n if gone else ""))
        charts.append({"kind": "bars", "label": c["label"], "cats": order, "counts": [sum(1 for v in vals if v == x) for x in order], "missing": gone})
    if not tables:
        raise AnalysisError("None of those has answers to describe.")
    return {"test": "describe", "name": TESTS["describe"], "why": ["The averages, the spread and the shape of the answers."], "assumptions": [],
            "n": len(cols[ids[0]]["values"]), "warnings": [], "apa": "", "plain": plain, "tables": tables, "figures": {}, "charts": charts, "spss": SPSS["describe"]}


SPSS = {
    "t_ind": ["Analyze → Compare Means → Independent-Samples T Test", "Test Variable: the score; Grouping Variable: the groups (Define Groups)",
              "Read the row “Equal variances assumed”"],
    "mann_whitney": ["Analyze → Nonparametric Tests → Legacy Dialogs → 2 Independent Samples", "Tick Mann-Whitney U; Grouping Variable: the groups"],
    "anova": ["Analyze → Compare Means → One-Way ANOVA", "Options: Descriptive, Homogeneity of variance test, Welch",
              "Post Hoc: Tukey (or Games-Howell when the variances differ)"],
    "kruskal": ["Analyze → Nonparametric Tests → Legacy Dialogs → K Independent Samples", "Tick Kruskal-Wallis H; Define Range of the groups"],
    "t_paired": ["Analyze → Compare Means → Paired-Samples T Test", "Put the two times side by side as one pair"],
    "wilcoxon": ["Analyze → Nonparametric Tests → Legacy Dialogs → 2 Related Samples", "Tick Wilcoxon; one pair: the two times"],
    "rm_anova": ["Analyze → General Linear Model → Repeated Measures", "Name the factor (Time), its levels, then put the times in order",
                 "Read Mauchly’s test; if its Sig. is below .05 use the Greenhouse-Geisser row"],
    "friedman": ["Analyze → Nonparametric Tests → Legacy Dialogs → K Related Samples", "Tick Friedman; the times as the test variables"],
    "mcnemar": ["Analyze → Descriptive Statistics → Crosstabs", "Statistics: McNemar"],
    "t_one": ["Analyze → Compare Means → One-Sample T Test", "Test Value: the value to compare with"],
    "chi2": ["Analyze → Descriptive Statistics → Crosstabs", "Rows: the characteristic; Columns: the outcome",
             "Statistics: Chi-square, Phi and Cramer’s V; Cells: Observed, Expected, Row percentages"],
    "chi2_gof": ["Analyze → Nonparametric Tests → Legacy Dialogs → Chi-square"],
    "pearson": ["Analyze → Correlate → Bivariate", "Tick Pearson; Two-tailed; Flag significant correlations"],
    "spearman": ["Analyze → Correlate → Bivariate", "Tick Spearman; Two-tailed"],
    "kendall": ["Analyze → Correlate → Bivariate", "Tick Kendall’s tau-b; Two-tailed"],
    "linreg": ["Analyze → Regression → Linear", "Dependent: the outcome; Independent(s): the predictors (groups as 0/1 dummy columns)",
               "Statistics: Estimates, Confidence intervals, Model fit, Collinearity diagnostics, Durbin-Watson"],
    "logreg": ["Analyze → Regression → Binary Logistic", "Categorical: set each group variable and its reference category",
               "Options: CI for exp(B), Hosmer-Lemeshow goodness-of-fit; run each variable alone for the crude odds ratios"],
    "alpha": ["Analyze → Scale → Reliability Analysis", "Model: Alpha; Statistics: Item, Scale if item deleted"],
    "describe": ["Analyze → Descriptive Statistics → Explore", "Plots: Normality plots with tests"],
}
SPSS["welch"] = SPSS["t_ind"][:2] + ["Read the row “Equal variances not assumed”: that is Welch’s t-test"]
SPSS["welch_anova"] = SPSS["anova"][:2] + ["Read the table “Robust Tests of Equality of Means” (Welch)", "Post Hoc: Games-Howell"]
SPSS["fisher"] = SPSS["chi2"]


# ================================================================ one request
AIMS = {"compare": _compare, "associate": _chi2, "relate": _relate, "predict": _predict, "change": _change,
        "reliability": _alpha, "against": _against, "fit": _gof, "describe": _describe}


def _clean(o):
    if isinstance(o, float):
        return None if (o != o or math.isinf(o)) else round(o, 10)
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items() if k not in ("values", "fitted", "cov", "resid")}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def summary(cols):
    """what the app shows to choose from: each column's kind, answers and scoring (never the rows)"""
    out = []
    for c in cols.values():
        got = [v for v in c["values"] if v is not None]
        item = {"id": c["id"], "label": c["label"], "kind": kind_of(c), "n": len(got)}
        if c["kind"] in ("category", "scale"):
            item["cats"] = [[x, sum(1 for v in got if (v == x if c["kind"] == "category" else v == c["scores"].get(x)))] for x in c.get("cats") or []]
        if c["kind"] == "scale":
            item.update(scale=c["scale"], points=c["npoints"], scoring=[[nm, i + 1] for i, nm in enumerate(c.get("point_names") or [])])
        if c["kind"] == "number" and got:
            item.update(mean=_mean(got), sd=_sd(got) if len(got) > 1 else 0.0, min=min(got), max=max(got))
        if c.get("items"):
            item.update(items=c["items"], how=c["how"], top=c.get("top"))
        if c.get("levels"):
            item.update(levels=c["levels"])
        out.append(item)
    return _clean(out)


_STUDY = re.compile(r"\b(?:stud(?:y|ies)|authors?|papers?|trials?|articles?|sources?|citation|references?|estudios?|autor(?:es)?|auteurs?|étude|estudo|autores)\b|دراسة|المؤلف|研究|作者|अध्ययन|लेखक", re.I)


def study_names(headers, rows):
    """the column that names each study of a meta-analysis: the first of words, not figures, best under a heading such as
    "Study" or "Author and year" -> one name a row, None where there is none"""
    best = None
    for j, h in enumerate(headers):
        cells = [str(r[j]).strip() if j < len(r) and r[j] is not None else "" for r in rows]
        have = [c for c in cells if c]
        if not have or sum(1 for c in have if A._num(c) is not None) > .2 * len(have) or len(set(have)) < .6 * len(have):
            continue
        if _STUDY.search(str(h)):
            return [c[:80] or None for c in cells]
        best = best or [c[:80] or None for c in cells]
    return best


def run(spec, headers, rows):
    """spec: {"aim": one of AIMS, "test" (optional, to choose the test yourself), "y", "x" | "group" | "times" | "items" |
    "vars", "value", "event", "ref", "expected", "posthoc", "reverse", "label", "points", "as_number", "scores"}"""
    if not isinstance(spec, dict) or spec.get("aim") not in AIMS:
        raise AnalysisError("Choose what you want to find out.")
    opts = {k: spec.get(k) for k in ("points", "as_number", "scores", "as_is")}
    cols = columns(headers, rows, opts)
    names = spec.get("labels") if isinstance(spec.get("labels"), dict) else {}
    for vid, lab in list(names.items())[:200]:
        if vid in cols and isinstance(lab, str) and lab.strip():
            cols[vid]["label"] = re.sub(r"\s+", " ", lab).strip()[:80]
    if spec["aim"] == "meta":                          # 11: the studies' names, however many there are (a question with that many answers is left out)
        spec = dict(spec, _names=study_names(headers, rows))
    res = AIMS[spec["aim"]](spec, cols)
    res["aim"] = spec["aim"]
    res["rows_read"] = len(rows)
    if isinstance(res.get("n"), int) and res["n"] < len(rows) and res.get("test") != "meta":
        res["left_out"] = len(rows) - res["n"]
    # 11: how sure this is, and why (and what no program can see): on every result
    import sure11
    import check11
    try:
        seen = {str(x) for k in ("y", "group", "time", "event_col", "study", "m") for x in [spec.get(k)] if isinstance(x, str)}
        for k in ("x", "items", "times", "vars", "z"):
            v = spec.get(k)
            seen |= {v} if isinstance(v, str) else {x for x in v if isinstance(x, str)} if isinstance(v, list) else set()
        look = [x for x in check11.look(headers, rows, spec.get("as_is")) if x["col"] is None or x["col"] in seen]     # (only what touches this result)
    except Exception:
        look = None
    if spec["aim"] == "meta":                          # (its rows are studies, not people)
        look = [x for x in look or [] if x["level"] == "look" and x["kind"] != "same rows"]
    res["sure"] = sure11.analysis(res, look)
    res["file_notes"] = look or []
    return _clean(res)


# ================================================================ a Word file of results (APA 7 tables)
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_STAT_SPLIT = re.compile(r"(?<![A-Za-z’'])(Mdn|SD|SE|R²|F|t|p|M|r|U|z|H|d|N|n|W|B)(?=\s*[=<>(]|ₛ\()")


def _txt(s, n=4000):
    return _CTRL.sub("", str(s if s is not None else ""))[:n]


def clean_results(raw):
    """what the app sends back to be put in a Word file: only tables of text and sentences, capped, nothing else kept"""
    out = []
    for r in (raw if isinstance(raw, list) else [])[:12]:
        if not isinstance(r, dict):
            continue
        tables = []
        for t in (r.get("tables") if isinstance(r.get("tables"), list) else [])[:6]:
            if not isinstance(t, dict) or not isinstance(t.get("head"), list) or not isinstance(t.get("rows"), list):
                continue
            head = [_txt(h, 120) for h in t["head"][:14]]
            rows = [[_txt(c, 300) for c in row[:len(head)]] + [""] * max(0, len(head) - len(row)) for row in t["rows"][:120] if isinstance(row, list)]
            if head and rows:
                tables.append({"title": _txt(t.get("title"), 300), "head": head, "rows": rows, "note": _txt(t.get("note"), 1200)})
        apa = _txt(r.get("apa"), 6000)
        if tables or apa:
            out.append({"name": _txt(r.get("name"), 120), "tables": tables, "apa": apa})
    return out


def to_docx(results, table="apa"):
    """The results as a student's chapter sets them out (APA 7): each table numbered, its number in bold, its title in
    italic title case on the next line, rules above and below the heading row and under the last row and no others,
    the note under it ("Note." in italic); then the sentence that reports it. Times New Roman 12. -> bytes
    8.0 (the owner, 5 Dec 2026 18:59: "choose … table Style"): table "apa" (as above), "lines" (every line, the heading row
    shaded, as many schools' reports set tables) or "plain" (a line between the rows, none down)."""
    style = table if table in ("apa", "lines", "plain") else "apa"
    import io as _io
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, Inches
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(12)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.space_after = Pt(0)

    def border(cell, top=False, bottom=False, sides=False, fill=None):
        tcPr = cell._tc.get_or_add_tcPr()
        b = OxmlElement("w:tcBorders")
        for side, on in (("top", top), ("left", sides), ("bottom", bottom), ("right", sides)):
            el = OxmlElement("w:" + side)
            el.set(qn("w:val"), "single" if on else "nil")
            if on:
                el.set(qn("w:sz"), "6" if style == "apa" else "4")
                el.set(qn("w:color"), "000000" if style == "apa" else "808080")
            b.append(el)
        tcPr.append(b)
        if fill:
            sh = OxmlElement("w:shd")
            sh.set(qn("w:val"), "clear")
            sh.set(qn("w:color"), "auto")
            sh.set(qn("w:fill"), fill)
            tcPr.append(sh)

    def para(text, italic_lead=None, bold=False, italic=False, indent=False, after=0, line=1.0, keep=False):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.line_spacing = line
        if keep:
            p.paragraph_format.keep_with_next = True
        if indent:
            p.paragraph_format.first_line_indent = Inches(0.5)
        if italic_lead and text.startswith(italic_lead):
            r = p.add_run(italic_lead)
            r.italic = True
            text = text[len(italic_lead):]
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        return p
    ital = re.compile(r"^(n|N|M|SD|SE|SS|MS|t|F|p|df|r|U|z|H|B|W|d|R|Mdn)$")
    no = 0
    for res in results:
        for t in res["tables"]:
            no += 1
            para("Table %d" % no, bold=True, keep=True, after=0, line=2.0)
            para(A.title_case(t["title"]) if t["title"] else "", italic=True, keep=True, after=0, line=2.0)
            ncol = len(t["head"])
            tb = doc.add_table(rows=len(t["rows"]) + 1, cols=ncol)
            tb.autofit = False
            size = 12 if ncol <= 4 else 11 if ncol <= 5 else 10
            # each column as wide as its longest entry needs (the first, the names, most), the whole 6.5 inches
            need = [max([len(t["head"][j])] + [len(r[j]) for r in t["rows"]]) for j in range(ncol)]
            weight = [min(max(n, 4), 34 if j == 0 else 22) for j, n in enumerate(need)]
            words = [sum(1 for r in t["rows"] if re.search(r"[A-Za-z]{3}", r[j]) and not re.search(r"\d", r[j])) > len(t["rows"]) / 2 for j in range(ncol)]
            widths = [max(0.55, 6.5 * w / sum(weight)) for w in weight]
            k = 6.5 / sum(widths)
            widths = [w * k for w in widths]
            for j in range(ncol):
                for cell in tb.columns[j].cells:
                    cell.width = Inches(widths[j])
            for j, h in enumerate(t["head"]):
                c = tb.cell(0, j)
                c.text = ""
                run = c.paragraphs[0].add_run(h)
                run.italic = bool(ital.match(h))
                run.font.size = Pt(size)
                if j and not words[j]:
                    c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                border(c, top=True, bottom=True, sides=(style == "lines"), fill="F2F2F2" if style == "lines" else None)
            for i, row in enumerate(t["rows"]):
                for j, v in enumerate(row):
                    c = tb.cell(i + 1, j)
                    c.text = ""
                    run = c.paragraphs[0].add_run(v)
                    run.font.size = Pt(size)
                    if j and not words[j]:
                        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    last = i == len(t["rows"]) - 1
                    if style == "lines":
                        border(c, top=True, bottom=True, sides=True)
                    elif style == "plain":
                        border(c, bottom=True)
                    else:
                        border(c, bottom=last)
            if t["note"]:
                para(t["note"], italic_lead="Note.", after=0, line=1.0).paragraph_format.space_before = Pt(6)
            para("", after=0)
        if res["apa"]:
            p = para("", indent=True, line=2.0, after=0)
            # the statistics' letters in italic, as APA sets them (Greek letters stay upright)
            for k, piece in enumerate(_STAT_SPLIT.split(res["apa"])):
                if piece:
                    p.add_run(piece).italic = bool(k % 2)
            para("", after=0)
    core = doc.core_properties
    core.author, core.title, core.subject, core.comments, core.keywords, core.category = "", "", "", "", "", ""
    buf = _io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
