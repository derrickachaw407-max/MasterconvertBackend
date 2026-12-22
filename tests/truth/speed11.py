"""A large file must not keep a person waiting, nor hold the small server up for everyone else.

The time itself depends on the computer, so what is held here is how it grows: four times the rows may take about four times
as long (a little more, for sorting), never sixteen times. Something that looks at every pair of rows fails this at once.
    python tests/truth/speed11.py            # 2,000 rows beside 8,000
    TIMES=1 python tests/truth/speed11.py    # also prints the seconds for 20,000 rows, the most a file may hold"""
import os
import random
import time

from kit import tool, says, end
import analyze80 as Z
import analysis70 as A
import analyze90      # noqa: F401  (the other kinds of analysis add themselves)
import analyze11      # noqa: F401

L = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"]
H = ["Sex", "School", "Test score", "Second score", "Third score", "I feel calm", "I feel safe", "I feel well", "Passed", "Weeks", "Left"]


def rows(n):
    R, out = random.Random(6), []
    for _ in range(n):
        a, x = R.gauss(500, 100), R.randrange(5)
        near = lambda: L[max(0, min(4, x + R.randint(-1, 1)))]
        out.append([R.choice(["Male", "Female"]), R.choice(["North", "South", "East"]), "%d" % a, "%d" % (a + R.gauss(3, 50)), "%d" % (a + R.gauss(5, 50)), L[x], near(), near(),
                    "Yes" if a + R.gauss(0, 80) > 500 else "No", "%d" % (1 + R.expovariate(.02)), R.choice(["Yes", "No"])])
    return out


SPECS = [{"aim": "compare", "y": "v3", "group": "v1"}, {"aim": "compare", "y": "v3", "group": "v2"}, {"aim": "compare", "y": "v6", "group": "v1"}, {"aim": "compare", "y": "v6", "group": "v2"},
         {"aim": "change", "times": ["v3", "v4"]}, {"aim": "change", "times": ["v3", "v4", "v5"]}, {"aim": "change", "times": ["v6", "v7", "v8"]}, {"aim": "associate", "y": "v9", "x": ["v1", "v2", "v6"]},
         {"aim": "relate", "y": "v3", "x": ["v4"]}, {"aim": "relate", "y": "v3", "x": ["v4"], "test": "spearman"}, {"aim": "relate", "y": "v3", "x": ["v4"], "test": "kendall"},
         {"aim": "predict", "y": "v3", "x": ["v1", "v4"]}, {"aim": "predict", "y": "v9", "x": ["v1", "v3"], "event": "Yes"}, {"aim": "reliability", "items": ["v6", "v7", "v8"]},
         {"aim": "against", "y": "v3", "value": 500}, {"aim": "fit", "y": "v2"}, {"aim": "describe", "vars": ["v3", "v1"]}, {"aim": "factor", "items": ["v6", "v7", "v8", "v3"]},
         {"aim": "twoway", "y": "v3", "group": "v1", "group2": "v2"}, {"aim": "partial", "x": ["v3", "v4"], "y": "v3", "z": ["v5"]}, {"aim": "risk", "y": "v9", "x": "v1"}, {"aim": "mediate", "x": "v3", "m": "v4", "y": "v5"},
         {"aim": "agree", "x": "v6", "y": "v7"}, {"aim": "raters", "items": ["v6", "v7", "v8"]}, {"aim": "equivalent", "y": "v3", "group": "v1", "margin": 20}, {"aim": "ancova", "y": "v4", "group": "v2", "z": ["v3"]},
         {"aim": "accuracy", "x": "v3", "y": "v9", "event": "Yes"}, {"aim": "survival", "time": "v10", "event_col": "v11", "event": "Yes", "group": "v1"}]


def seconds(spec, r):
    t = time.process_time()
    try:
        Z.run(spec, H, r)
        why = ""
    except (Z.AnalysisError, A.DataError) as e:
        why = str(e)
    return time.process_time() - t, why


def name(s):
    return s["aim"] + (" (" + s["test"] + ")" if s.get("test") else "") + " " + "/".join(str(v) for k, v in s.items() if k in ("y", "group", "times", "items"))


if __name__ == "__main__":
    tool("Speed: large files")
    small, large = rows(2000), rows(8000)
    if not os.environ.get("ONLY_TIMES"):
        def grows():
            slow, unread = [], []
            for s in SPECS:
                a, w = seconds(s, small)
                b, w2 = seconds(s, large)
                if w or w2:
                    unread.append((name(s), (w or w2)[:80]))
                elif b > 1 and b > 8 * a:
                    slow.append("%s: %.1f s for 2,000 rows, %.1f s for 8,000" % (name(s), a, b))
            return not slow and not unread, (slow, unread)
        says("four times the rows never take eight times as long, in any of %d analyses" % len(SPECS), grows)
    if os.environ.get("TIMES"):
        big = rows(20000)
        for s in SPECS:
            t, w = seconds(s, big)
            print("%7.1f s  %s %s" % (t, name(s), w[:90]), flush=True)
    end()
