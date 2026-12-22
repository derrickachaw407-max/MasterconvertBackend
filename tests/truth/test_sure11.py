"""How sure the app says a result is, held to made-up studies where the truth is known: when nothing is there, "Quite sure" must
almost never be said; when something large is there and many people were asked, it should be. Run: python tests/truth/test_sure11.py"""
import random
import re

from kit import end, ok, says, tool
import analyze80 as Z
try:
    import analyze90
    import analyze11
    import sure11
except ImportError:
    pass


def study(R, n, gap, ties=False):
    v = lambda m: str(R.randint(1, 5)) if ties else "%.2f" % R.gauss(m, 10)
    return ["Group", "Test score"], [["A", v(50)] for _ in range(n)] + [["B", v(50 + gap)] for _ in range(n)]


def run_many(n, gap, k, seed):
    R, c = random.Random(seed), {}
    for _ in range(k):
        h, r = study(R, n, gap)
        res = Z.run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)
        found = res["figures"]["p"] < .05
        c[(res["sure"]["level"], found)] = c.get((res["sure"]["level"], found), 0) + 1
    return c


tool("How sure: studies where nothing is there")
for n in (8, 20, 60):
    def none(n=n):
        c = run_many(n, 0, 400, n)
        high = c.get(("high", True), 0)
        return high <= 6, "%d of 400 studies of nothing were called 'Quite sure' (%s)" % (high, c)
    says("%d people a group, 400 made-up studies with no difference: 'Quite sure' of one in at most 1.5%%" % n, none)


def small_never():
    c = run_many(8, 0, 400, 5)
    return c.get(("high", True), 0) == 0, c


says("with 8 people a group, 'Quite sure' is never said", small_never)
tool("How sure: studies where something is there")


def large():
    c = run_many(80, 10, 200, 3)
    high = c.get(("high", True), 0)
    return high >= 180, "%d of 200" % high


says("80 people a group and a large difference: 'Quite sure' in at least 9 of 10", large)


def middle():
    c = run_many(15, 5, 200, 4)
    return c.get(("high", True), 0) <= 20 and sum(v for (lv, f), v in c.items() if not f and lv in ("high", "fair")) <= 10, c


says("15 people a group and a middling difference that is mostly missed: the misses are called 'Can’t tell yet', not 'no difference'", middle)
tool("How sure: what it says")


def lines():
    R = random.Random(1)
    h, r = study(R, 40, 6)
    s = Z.run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)["sure"]
    return bool(s["why"] and s["unchecked"] and s["word"]) and not any(w in " ".join(s["why"] + s["checked"]).lower() for w in ("prove", "certain", "guarantee") if "isn’t proof" not in " ".join(s["why"])), s


says("it gives its reasons and what it can't see, and never says proved or certain", lines)


def slips():
    R = random.Random(1)
    h, r = study(R, 80, 12)
    a = Z.run({"aim": "compare", "y": "v2", "group": "v1"}, h, r)["sure"]["level"]
    r2 = r + [["Aa", "50"], ["B", "5000"]]
    b = Z.run({"aim": "compare", "y": "v2", "group": "v1"}, h, r2)["sure"]
    return a == "high" and b["level"] != "high" and any("look at first" in w or "thing to look at" in w for w in b["why"]), (a, b)


says("a file with a likely typing slip is less sure than the same file without it", slips)


def every_aim():
    """no result of any kind comes without a rating"""
    R = random.Random(6)
    n = 120
    h = ["Sex", "School", "Test score", "Second score", "Third score", "I feel calm", "I feel safe", "I feel well", "Passed"]
    L = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]
    r = []
    for _ in range(n):
        a = R.gauss(50, 10)
        x = R.randrange(5)
        r.append([R.choice(["Male", "Female"]), R.choice(["North", "South", "East"]), "%.1f" % a, "%.1f" % (a + R.gauss(3, 5)), "%.1f" % (a + R.gauss(5, 5)), L[x], L[max(0, min(4, x + R.randint(-1, 1)))],
                  L[max(0, min(4, x + R.randint(-1, 1)))], "Yes" if a + R.gauss(0, 8) > 50 else "No"])
    specs = [{"aim": "compare", "y": "v3", "group": "v2"}, {"aim": "compare", "y": "v6", "group": "v1"}, {"aim": "change", "times": ["v3", "v4"]}, {"aim": "change", "times": ["v3", "v4", "v5"]},
             {"aim": "associate", "y": "v9", "x": ["v1", "v2", "v6"]}, {"aim": "relate", "y": "v3", "x": ["v4"]}, {"aim": "relate", "y": "v3", "x": ["v4", "v5", "v6"]},
             {"aim": "predict", "y": "v3", "x": ["v1", "v4"]}, {"aim": "predict", "y": "v9", "x": ["v1", "v3"], "event": "Yes"}, {"aim": "reliability", "items": ["v6", "v7", "v8"]},
             {"aim": "against", "y": "v3", "value": 50}, {"aim": "fit", "y": "v2"}, {"aim": "describe", "vars": ["v3", "v1"]}, {"aim": "factor", "items": ["v6", "v7", "v8", "v3"]},
             {"aim": "twoway", "y": "v3", "group": "v1", "group2": "v2", "a": "v1", "b": "v2", "x": ["v1", "v2"]}, {"aim": "partial", "x": ["v3", "v4"], "y": "v3", "z": ["v5"]}, {"aim": "risk", "y": "v9", "x": "v1"},
             {"aim": "mediate", "x": "v3", "m": "v4", "y": "v5"}, {"aim": "agree", "x": "v6", "y": "v7"}, {"aim": "raters", "items": ["v6", "v7", "v8"]},
             {"aim": "equivalent", "y": "v3", "group": "v1", "margin": 5}, {"aim": "ancova", "y": "v4", "group": "v2", "z": ["v3"]}, {"aim": "accuracy", "x": "v3", "y": "v9", "event": "Yes"}]
    bad = []
    for s in specs:
        try:
            x = Z.run(s, h, r)
            if x["sure"]["level"] not in ("high", "fair", "low", "none") or not x["sure"]["why"]:
                bad.append((s["aim"], "no rating"))
        except Exception as e:
            bad.append((s["aim"], "%s: %s" % (type(e).__name__, e)))
    return not bad, bad


says("all twenty-three kinds of analysis carry a rating", every_aim)
def how_far():
    """'up to m points away' must reach the far end of every range shown, not half its width: these ranges are lopsided"""
    R, bad, seen = random.Random(12), [], 0
    for k in range(60):
        n = R.choice([24, 40, 64, 120, 300])
        h, r = ["Quick test", "Truth"], []
        for _ in range(n):
            ill = R.random() < .4
            r.append(["Positive" if R.random() < (.85 if ill else .1) else "Negative", "Ill" if ill else "Well"])
        try:
            x = Z.run({"aim": "accuracy", "x": "v1", "y": "v2", "event": "Ill"}, h, r)
        except Exception:
            continue
        seen += 1
        f = x["figures"]
        far = max(100 * abs(e - f[a]) for a, c in (("sensitivity", "sens_ci"), ("specificity", "spec_ci")) for e in f[c])
        m = [int(w) for t in x["sure"]["why"] for w in re.findall(r"up to (\d+) points", t)]
        if not m or m[0] < far - .5 or m[0] > far + 1:
            bad.append((n, round(far, 1), m))
    return seen >= 40 and not bad, (seen, bad[:4])


says("'up to so many points away' reaches the far end of each range", how_far)


def described():
    """an average of 64 people has a known range: a slip in the file makes it less sure, not unknowable"""
    R = random.Random(3)
    r = [[str(R.randint(18, 40)), R.choice(["Yes", "No"])] for _ in range(64)]
    r[5][0] = "240"
    a = Z.run({"aim": "describe", "vars": ["v1", "v2"]}, ["Age", "Passed"], r)["sure"]
    b = Z.run({"aim": "describe", "vars": ["v1", "v2"]}, ["Age", "Passed"], r[:12])["sure"]
    return a["level"] == "low" and b["level"] == "none", (a["level"], b["level"])


says("describing 64 people with one slip in the file: not very sure; describing 12: can't tell yet", described)
end()
