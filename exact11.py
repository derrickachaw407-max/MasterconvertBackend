"""Academic-Home 11: the probabilities of rank tests and of count tables in small samples, counted, not approximated.

The usual p of a rank test (Mann-Whitney, Wilcoxon, Kruskal-Wallis, Friedman, Spearman, Kendall) leans on a curve that only
fits when there are many people. With three against three the curve gave p = .050 where one arrangement in ten is as extreme
(p = .10): a "significant" result that three against three can never give. Here every arrangement is counted wherever that can
be done, ties and all; where there are too many arrangements to count, a fixed set of random ones is looked at (the same
set every time, so the same file always gives the same p), and only in larger samples is the curve used.

Sources: Lehmann (1975), Nonparametrics; Hollander, Wolfe & Chicken (2014), Nonparametric Statistical Methods, 3rd ed.;
Mehta & Patel (1983), JASA 78, 427-434 (tables larger than two by two); Phipson & Smyth (2010), Stat. Appl. Genet. Mol. Biol.
9(1), art. 39 (a p from random arrangements is (b + 1) / (m + 1), never nought).

Each function gives (p, how): how is "exact", "random" or None (use the curve). No numpy: long whole numbers hold the counts.
"""
import itertools
import math
import random

DRAWS = 9999                     # random arrangements (its error near .05 is about .002)


def _twice(r):
    return [int(round(2 * x)) for x in r]


def rank_sum(r, n1):
    """Mann-Whitney: r = everyone's ranks (the first n1 are group one's). Two-sided: a rank sum at least as far from its middle."""
    N = len(r)
    if N > 80:
        return None, None
    w = _twice(r)
    n1_ = min(n1, N - n1)
    obs = sum(w[:n1]) if n1 <= N - n1 else sum(w[n1:])
    bits = N + 2                                                   # room for the largest count (at most 2**N)
    P = [0] * (n1_ + 1)
    P[0] = 1
    for i, x in enumerate(w):
        for k in range(min(i + 1, n1_), 0, -1):
            P[k] += P[k - 1] << (x * bits)
    return _tail(P[n1_], bits, obs, n1_ * sum(w) / float(N), math.comb(N, n1_)), "exact"


def _tail(poly, bits, obs, middle, total):
    mask, s, hit, far = (1 << bits) - 1, 0, 0, abs(obs - middle) - 1e-6
    while poly:
        c = poly & mask
        if c and abs(s - middle) >= far:
            hit += c
        poly >>= bits
        s += 1
    return min(1.0, hit / float(total))


def signed_rank(r, up):
    """Wilcoxon: r = the ranks of the differences (none of them nought), up = the sum of the ranks of those that rose"""
    n = len(r)
    if n > 60:
        return None, None
    w, bits, P = _twice(r), n + 2, 1
    for x in w:
        P += P << (x * bits)
    return _tail(P, bits, int(round(2 * up)), sum(w) / 2.0, 1 << n), "exact"


def _arrangements(ns):
    out, left = 1, sum(ns)
    for n in ns:
        out *= math.comb(left, n)
        left -= n
    return out


def kruskal(r, ns):
    """everyone's ranks in the order of the groups, and the groups' sizes"""
    N = len(r)
    if N > 60 and min(ns) >= 6:
        return None, None
    w = _twice(r)
    pos, sums = 0, []
    for n in ns:
        sums.append(sum(w[pos:pos + n]))
        pos += n
    seen = math.fsum(s * s / float(n) for s, n in zip(sums, ns)) - 1e-6
    if _arrangements(ns) <= 60000:                                 # count them all, the last group being who is left
        hit = tot = 0

        def share(left, k, so_far):
            nonlocal hit, tot
            if k == len(ns) - 1:
                s = sum(w[i] for i in left)
                tot += 1
                hit += so_far + s * s / float(ns[k]) >= seen
                return
            for c in itertools.combinations(left, ns[k]):
                cs = set(c)
                s = sum(w[i] for i in c)
                share([i for i in left if i not in cs], k + 1, so_far + s * s / float(ns[k]))
        share(list(range(N)), 0, 0.0)
        return hit / float(tot), "exact"
    R, a, hit = random.Random(20261222), list(w), 0
    for _ in range(DRAWS):
        R.shuffle(a)
        pos, q = 0, 0.0
        for n in ns:
            s = sum(a[pos:pos + n])
            q += s * s / float(n)
            pos += n
        hit += q >= seen
    return (hit + 1) / float(DRAWS + 1), "random"


def friedman(rows):
    """rows: each person's ranks of the k conditions"""
    n, k = len(rows), len(rows[0])
    if n > 30 and k >= 3:
        return None, None
    w = [_twice(r) for r in rows]
    seen = sum(sum(r[j] for r in w) ** 2 for j in range(k))
    if k <= 5:
        states, small = {tuple([0] * k): 1}, True
        for r in w:
            perms = {}
            for p in itertools.permutations(r):
                perms[p] = perms.get(p, 0) + 1
            new = {}
            for s, c in states.items():
                for p, m in perms.items():
                    t = tuple(sorted(a + b for a, b in zip(s, p)))  # (only the set of sums matters, whichever condition has which)
                    new[t] = new.get(t, 0) + c * m
            states = new
            if len(states) * len(perms) > 400000:
                small = False
                break
        if small:
            tot = sum(states.values())
            return sum(c for s, c in states.items() if sum(x * x for x in s) >= seen) / tot, "exact"
    R, hit, a = random.Random(20261222), 0, [list(r) for r in w]
    draws = min(DRAWS, max(1999, 400000 // (n * k)))
    for _ in range(draws):
        sums = [0] * k
        for r in a:
            R.shuffle(r)
            for j in range(k):
                sums[j] += r[j]
        hit += sum(x * x for x in sums) >= seen
    return (hit + 1) / float(draws + 1), "random"


def spearman(rx, ry):
    """the ranks of both: every way of pairing them (up to 12 people), else random pairings (up to 30)"""
    n = len(rx)
    a, b = _twice(rx), _twice(ry)
    middle = sum(a) * sum(b) / float(n)
    obs = sum(x * y for x, y in zip(a, b))
    if n <= 12:
        bits, full = 34, (1 << n) - 1
        level = {0: 1}
        for x in a:                                                # a[i] is given one of the b's not yet given: which are given is all that matters
            new = {}
            for m, P in level.items():
                free = full & ~m
                while free:
                    low = free & -free
                    free ^= low
                    j = low.bit_length() - 1
                    new[m | low] = new.get(m | low, 0) + (P << (x * b[j] * bits))
            level = new
        return _tail(level[full], bits, obs, middle, math.factorial(n)), "exact"
    if n <= 30:
        R, hit, c, far = random.Random(20261222), 0, list(b), abs(obs - middle) - 1e-6
        for _ in range(DRAWS):
            R.shuffle(c)
            hit += abs(sum(x * y for x, y in zip(a, c)) - middle) >= far
        return (hit + 1) / float(DRAWS + 1), "random"
    return None, None


def kendall(x, y):
    n = len(x)
    if n > 40:
        return None, None
    sg = lambda v: (v > 0) - (v < 0)
    seen = abs(sum(sg(x[i] - x[j]) * sg(y[i] - y[j]) for i in range(n) for j in range(i)))
    if len(set(x)) == n and len(set(y)) == n:                      # no ties: how many orders have each number of turned pairs
        f = [1]
        for m in range(2, n + 1):
            g, run = [0] * (len(f) + m - 1), 0
            for i in range(len(g)):
                run += f[i] if i < len(f) else 0
                run -= f[i - m] if i - m >= 0 and i - m < len(f) else 0
                g[i] = run
            f = g
        top = n * (n - 1) // 2
        return min(1.0, sum(c for d, c in enumerate(f) if abs(top - 2 * d) >= seen) / math.factorial(n)), "exact"
    order = sorted(range(n), key=lambda i: x[i])
    xs, c = [x[i] for i in order], [y[i] for i in order]
    pairs = [(i, j) for i in range(n) for j in range(i) if xs[i] != xs[j]]
    if n <= 7:
        hit = tot = 0
        for p in itertools.permutations(c):
            tot += 1
            hit += abs(sum(sg(p[i] - p[j]) for i, j in pairs)) >= seen
        return hit / float(tot), "exact"
    R, hit, draws = random.Random(20261222), 0, min(DRAWS, max(1999, 1500000 // max(1, len(pairs))))
    for _ in range(draws):
        R.shuffle(c)
        s = 0
        for i, j in pairs:
            a, b = c[i], c[j]
            if a > b:
                s += 1
            elif a < b:
                s -= 1
        hit += abs(s) >= seen
    return (hit + 1) / float(draws + 1), "random"


def table(counts):
    """a table of counts larger than two by two: how often tables with the same totals are as unlikely as this one or more
    (the Fisher-Freeman-Halton test)"""
    R_, C_ = len(counts), len(counts[0])
    n = sum(map(sum, counts))
    if n > 1000:
        return None, None
    lf = [0.0] * (n + 1)
    for i in range(2, n + 1):
        lf[i] = lf[i - 1] + math.log(i)
    seen = math.fsum(lf[c] for r in counts for c in r) - 1e-7        # the less likely the table, the larger this sum
    rt = [sum(r) for r in counts]
    ct = [sum(counts[i][j] for i in range(R_)) for j in range(C_)]
    # count every table, column by column, joining the ways that come to the same rows left and the same sum so far
    states, small = {tuple(rt): {0.0: 1.0}}, True

    def fill(left, m):
        """every way to share m among the rows with `left` places"""
        if len(left) == 1:
            if m <= left[0]:
                yield (m,)
            return
        rest = sum(left[1:])
        for k in range(max(0, m - rest), min(left[0], m) + 1):
            for more in fill(left[1:], m - k):
                yield (k,) + more
    work = 0
    for j in sorted(range(C_), key=lambda q: -ct[q]):
        new = {}
        for left, sums in states.items():
            for way in fill(left, ct[j]):
                cost = math.fsum(lf[k] for k in way)
                w = math.exp(lf[ct[j]] - cost)
                to = tuple(a - b for a, b in zip(left, way))
                d = new.setdefault(to, {})
                for s, c in sums.items():
                    k = round(s + cost, 6)
                    d[k] = d.get(k, 0.0) + c * w
                work += len(sums) + 3
                if work > 300000:
                    small = False
                    break
            if not small:
                break
        if not small:
            break
        states = new
    if small:
        d = states[tuple([0] * R_)]
        tot = math.fsum(d.values())
        return min(1.0, math.fsum(c for s, c in d.items() if s >= seen - 1e-5) / tot), "exact"
    rnd = random.Random(20261222)
    who = [i for i in range(R_) for _ in range(rt[i])]
    draws = min(DRAWS, max(1999, 1500000 // n))
    hit = 0
    for _ in range(draws):
        rnd.shuffle(who)
        pos, s = 0, 0.0
        for m in ct:
            part = who[pos:pos + m]
            pos += m
            for i in range(R_):
                s += lf[part.count(i)]
        hit += s >= seen
    return (hit + 1) / float(draws + 1), "random"


def fit(counts, props):
    """goodness of fit with few people: random samples of the same size from the expected shares, against this chi-square"""
    n, k = sum(counts), len(counts)
    if n > 1000:
        return None, None
    tot = math.fsum(props)
    E = [n * p / tot for p in props]
    seen = math.fsum((o - e) ** 2 / e for o, e in zip(counts, E)) - 1e-9
    if math.comb(n + k - 1, k - 1) <= 40000:
        lp = [math.log(p / tot) for p in props]
        lf = [math.lgamma(i + 1) for i in range(n + 1)]
        ps = []

        def go(j, left, lw, chi):
            if j == k - 1:
                if chi + (left - E[j]) ** 2 / E[j] >= seen:
                    ps.append(math.exp(lf[n] + lw - lf[left] + left * lp[j]))
                return
            for c in range(left + 1):
                go(j + 1, left - c, lw - lf[c] + c * lp[j], chi + (c - E[j]) ** 2 / E[j])
        go(0, n, 0.0, 0.0)
        return min(1.0, math.fsum(ps)), "exact"
    rnd, hit, draws = random.Random(20261222), 0, min(DRAWS, max(1999, 1500000 // n))
    for _ in range(draws):
        c = [0] * k
        for i in rnd.choices(range(k), weights=props, k=n):
            c[i] += 1
        hit += math.fsum((o - e) ** 2 / e for o, e in zip(c, E)) >= seen
    return (hit + 1) / float(draws + 1), "random"


def holm(ps):
    """Holm's (1979) correction for several tests: each p times the number not yet rejected, never falling"""
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    out, top = [None] * len(ps), 0.0
    for k, i in enumerate(order):
        top = max(top, min(1.0, ps[i] * (len(ps) - k)))
        out[i] = top
    return out
