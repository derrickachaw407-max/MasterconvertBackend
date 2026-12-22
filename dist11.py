"""Academic-Home 11: the noncentral t, F and chi-square, for the interval of an effect and for how many people a study needs.

Sources: Lenth (1989), Algorithm AS 243, Applied Statistics 38, 185-189 (noncentral t); Cohen (1988), Statistical Power Analysis
for the Behavioral Sciences, 2nd ed.; Cumming & Finch (2001), Educ. Psychol. Meas. 61, 532-574 (intervals by inversion).
Pure Python, as the rest of the server's statistics. Checked against Cohen's (1992) table in tests/truth/test_size11.py.
"""
import math

from stats66 import ibeta, gammq


def phi(x):
    return .5 * math.erfc(-x / math.sqrt(2.0))


def _mix(lam, f):
    """the sum of f(j) weighted by the Poisson chances of j with mean lam, begun at its middle and taken both ways"""
    if lam <= 0:
        return f(0)
    m = int(lam)
    lw = -lam + m * math.log(lam) - math.lgamma(m + 1)
    w0 = math.exp(lw)
    out, w, j = w0 * f(m), w0, m
    while True:
        j += 1
        w *= lam / j
        out += w * f(j)
        if w < 1e-13 or j > m + 5000:
            break
    w, j = w0, m
    while j > 0:
        w *= j / lam
        j -= 1
        out += w * f(j)
        if w < 1e-13:
            break
    return out


def ncx2_sf(x, df, lam):
    """P(noncentral chi-square > x)"""
    return min(1.0, max(0.0, _mix(lam / 2.0, lambda j: gammq(df / 2.0 + j, x / 2.0))))


def ncf_sf(f, d1, d2, lam):
    """P(noncentral F > f)"""
    x = d1 * f / (d1 * f + d2)
    return min(1.0, max(0.0, 1.0 - _mix(lam / 2.0, lambda j: ibeta(d1 / 2.0 + j, d2 / 2.0, x))))


def nct_cdf(t, df, d):
    """P(noncentral t <= t)"""
    if t < 0:
        return 1.0 - nct_cdf(-t, df, -d)
    x = t * t / (t * t + df)
    if x <= 0:
        return phi(-d)
    lam = d * d / 2.0
    if lam == 0:
        return .5 + .5 * ibeta(.5, df / 2.0, x)
    even = _mix(lam, lambda j: ibeta(j + .5, df / 2.0, x))
    # the odd terms have weights d / sqrt(2) * exp(-lam) lam^j / Gamma(j + 3/2)
    m = int(lam)
    w0 = math.exp(-lam + m * math.log(lam) - math.lgamma(m + 1.5)) if lam > 0 else 1.0
    odd, w, j = w0 * ibeta(m + 1.0, df / 2.0, x), w0, m
    while True:
        j += 1
        w *= lam / (j + .5)
        odd += w * ibeta(j + 1.0, df / 2.0, x)
        if w < 1e-13 or j > m + 5000:
            break
    w, j = w0, m
    while j > 0:
        w *= (j + .5) / lam
        j -= 1
        odd += w * ibeta(j + 1.0, df / 2.0, x)
        if w < 1e-13:
            break
    return min(1.0, max(0.0, phi(-d) + .5 * (even + d / math.sqrt(2.0) * odd)))


def solve(f, want, lo, hi, tol=1e-7):
    """x in [lo, hi] with f(x) = want, f falling as x rises"""
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if f(mid) > want:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return (lo + hi) / 2.0


def nct_ci(t, df, level=.95):
    """the interval of the noncentrality of an observed t"""
    a = (1 - level) / 2.0
    w = 6 + 4 * (1 + abs(t) / math.sqrt(2.0 * df))
    return (solve(lambda d: nct_cdf(t, df, d), 1 - a, t - w, t + w), solve(lambda d: nct_cdf(t, df, d), a, t - w, t + w))


def d_ci(t, df, n1, n2=None, level=.95):
    """the interval of Cohen's d: two groups (n1, n2), or the same people twice (n1 alone)"""
    k = math.sqrt(1.0 / n1 + 1.0 / n2) if n2 else math.sqrt(1.0 / n1)
    lo, hi = nct_ci(t, df, level)
    return (lo * k, hi * k)


def eta2_ci(F, d1, d2, level=.95):
    """the interval of eta squared from F (Smithson 2001: from the interval of the noncentrality of F)"""
    a = (1 - level) / 2.0
    n = d1 + d2 + 1
    top = max(10.0, 4.0 * F * d1 + 60.0)
    # sf rises with lambda: take its complement, which falls
    lo = 0.0 if 1 - ncf_sf(F, d1, d2, 0.0) < 1 - a else solve(lambda x: 1 - ncf_sf(F, d1, d2, x), 1 - a, 0.0, top)
    hi = solve(lambda x: 1 - ncf_sf(F, d1, d2, x), a, 0.0, top)
    return (lo / (lo + n), hi / (hi + n))
