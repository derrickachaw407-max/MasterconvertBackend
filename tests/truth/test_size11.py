"""Sample sizes held to Cohen's (1992) published table, Krejcie and Morgan's (1970) table and worked formulas.
Run: python tests/truth/test_size11.py"""
import math

from kit import end, near, ok, says, tool
import proposal as P


def size(**k):
    import power11
    return power11.size(k)


tool("Sample size: how many people for a survey")
s = P.sample_size({"design": "quant_cross", "pop_size": 2000, "population": "students"})
ok(s["n"] == 334, "Yamane, 2,000 people, 5%: 334 (333.33 rounded up)", s["n"])
s = P.sample_size({"design": "quant_cross", "population": "students"})
ok(s["n"] == 385, "Cochran, population unknown, 5%: 385 (384.16 rounded up)", s["n"])
for N, n in ((100, 80), (500, 217), (1000, 278), (5000, 357), (10000, 370), (1000000, 384)):
    says("Krejcie and Morgan's table, %s people: %d" % (format(N, ","), n), lambda N=N, n=n: (abs(size(kind="share", N=N, margin=.05)["n"] - n) <= 1, size(kind="share", N=N, margin=.05)["n"]))
says("a margin of 3% needs 1,068", lambda: (size(kind="share", margin=.03)["n"] == 1068, size(kind="share", margin=.03)["n"]))
says("a mean to within 2 points (SD 10): 97", lambda: (size(kind="mean", sd=10, margin=2)["n"] == 97, size(kind="mean", sd=10, margin=2)["n"]))
says("cluster sampling with a design effect of 1.5 needs half as many again: 577", lambda: (size(kind="share", margin=.05, deff=1.5)["n"] == 577, size(kind="share", margin=.05, deff=1.5)["n"]))
says("one in ten not answering: 385 answers need 428 people asked", lambda: (size(kind="share", margin=.05, nonresponse=.1)["ask"] == 428, size(kind="share", margin=.05, nonresponse=.1).get("ask")))

tool("Sample size: how many people for a comparison")
# Cohen, J. (1992). A power primer. Psychological Bulletin, 112(1), 155-159, table 2 (alpha .05, power .80; groups: each)
COHEN = [("two means", dict(kind="two_means"), "d", ((.2, 393), (.5, 64), (.8, 26))),
         ("a correlation", dict(kind="correlation"), "r", ((.1, 783), (.3, 85), (.5, 28))),
         ("chi-square, 1 df", dict(kind="chi2", df=1), "w", ((.1, 785), (.3, 87), (.5, 31))),
         ("chi-square, 4 df", dict(kind="chi2", df=4), "w", ((.1, 1194), (.3, 133), (.5, 48))),
         ("ANOVA, 3 groups", dict(kind="anova", groups=3), "f", ((.1, 322), (.25, 52), (.4, 21))),
         ("ANOVA, 5 groups", dict(kind="anova", groups=5), "f", ((.1, 240), (.25, 39), (.4, 16))),
         ("regression, 3 predictors", dict(kind="regression", predictors=3), "f2", ((.02, 547), (.15, 76), (.35, 34))),
         ("regression, 5 predictors", dict(kind="regression", predictors=5), "f2", ((.02, 645), (.15, 91), (.35, 42)))]
for name, base, key, rows in COHEN:
    for es, n in rows:
        def one(base=base, key=key, es=es, n=n):
            got = size(power=.8, **dict(base, **{key: es}))
            got = got.get("per_group") or got["n"]
            # (his regression rows were read off a table by hand and lie up to 3 people below the exact sum: see the next check)
            return abs(got - n) <= (max(2, .006 * n) if base["kind"] == "regression" else max(1, .003 * n)), "said %s" % got
        says("Cohen's table: %s, %s = %s: %d" % (name, key, es, n), one)
for m, f2, n in ((3, .02, 550), (3, .15, 77), (3, .35, 36), (5, .15, 92), (5, .35, 43)):
    says("G*Power's exact sum: regression, %d predictors, f2 = %s: %d" % (m, f2, n), lambda m=m, f2=f2, n=n: (size(kind="regression", predictors=m, f2=f2)["n"] == n, size(kind="regression", predictors=m, f2=f2)["n"]))


def by_trying():
    """the sum held to made-up studies: 64 people a group and d = .5 should find the difference about 80 times in 100"""
    import random
    import analyze80 as Z
    R, k = random.Random(12), 1500
    hit = sum(Z.t_independent([R.gauss(0, 1) for _ in range(64)], [R.gauss(.5, 1) for _ in range(64)])["pooled"]["p"] < .05 for _ in range(k))
    return abs(hit / k - .8015) < .03, "%.3f" % (hit / k)


def corr_by_trying():
    import random
    import analyze80 as Z
    R, k, n, hit = random.Random(13), 1500, size(kind="correlation", r=.3)["n"], 0
    for _ in range(k):
        x = [R.gauss(0, 1) for _ in range(n)]
        y = [.3 * a + math.sqrt(.91) * R.gauss(0, 1) for a in x]
        hit += Z.correlation(x, y)["p"] < .05
    return abs(hit / k - .8) < .03, "%.3f with %d people" % (hit / k, n)


says("1,500 made-up studies of 64 people a group find a medium difference about 80 times in 100", by_trying)
says("1,500 made-up studies find a medium relationship about 80 times in 100", corr_by_trying)
says("two shares, 50% against 65%: about 170 a group (Fleiss's formula, no correction: 169.3)", lambda: (size(kind="two_shares", p1=.5, p2=.65, power=.8)["per_group"] == 170, size(kind="two_shares", p1=.5, p2=.65, power=.8)["per_group"]))
says("the same people twice, d = .5: 34 (G*Power)", lambda: (size(kind="paired", d=.5, power=.8)["n"] == 34, size(kind="paired", d=.5, power=.8)["n"]))

tool("Sample size: in a proposal")
for design, obj, word in (("quant_corr", "To determine the relationship between sleep and grades", "a relationship"),
                          ("quant_exp", "To compare the scores of the taught group and the control group", "a comparison")):
    def one(design=design, obj=obj):
        p = {"design": design, "population": "students", "pop_size": 60, "specific": [obj]}
        s = P.sample_size(p)
        need = s.get("power_check")
        return bool(need) and "80%" in need.get("say", ""), "only %s: nothing says whether %s people can show %s" % (s["method"], s["n"], word)
    says("a study of %s is told whether its sample can show it" % word, one)
says("cluster sampling is told that it needs more people", lambda: ("design effect" in " ".join(P.sample_size({"design": "quant_cross", "population": "pupils", "sampling": "cluster"})["text"]).lower(),
                                                                    "the sample is worked out as if everyone was drawn one by one"))
end()
