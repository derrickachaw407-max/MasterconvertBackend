"""The small kit the truth tests share: PASS/FAIL lines as the other tests print them, counted by research tool.

A truth test holds a research tool to an answer known to be right before the tool is asked: a published or certified
figure, a worked example from the method's own paper, or a figure this folder works out again another way (counting every
arrangement, or numpy's linear algebra), never the tool's own earlier output.

TRUTH_OUT=<file.json> also writes the counts and every failure, for the before-and-after table.
SERVER=<folder> tests another copy of the server (the one that is live, say) with the same questions."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.environ.get("SERVER") or os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.abspath(SERVER))

DONE = []          # [tool, name, passed, what it said]
_tool = ["?"]


def tool(name):
    _tool[0] = name
    print("\n== " + name)


def ok(cond, name, said=""):
    cond = bool(cond)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or said == "" else "   [" + str(said)[:300] + "]"))
    DONE.append([_tool[0], name, cond, "" if cond else str(said)[:300]])
    return cond


def close(a, b, tol=1e-6):
    try:
        return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(b))
    except TypeError:
        return False


def near(name, got, want, tol=1e-6):
    return ok(close(got, want, tol), name, "got %r, right answer %r" % (got, want))


def says(name, fn):
    """a check that asks the tool itself: an error is a failure with its words, never a crash of the whole run"""
    try:
        r = fn()
    except Exception as e:
        return ok(False, name, "%s: %s" % (type(e).__name__, e))
    if isinstance(r, tuple):
        return ok(r[0], name, r[1])
    return ok(r, name)


def end():
    by = {}
    for t, _n, p, _s in DONE:
        c = by.setdefault(t, [0, 0])
        c[0] += p
        c[1] += 1
    bad = [d for d in DONE if not d[2]]
    out = os.environ.get("TRUTH_OUT")
    if out:
        old = json.load(open(out)) if os.path.exists(out) else {"tools": {}, "failed": []}
        old["tools"].update({t: c for t, c in by.items()})
        old["failed"] = [f for f in old["failed"] if f[0] not in by] + [[t, n, s] for t, n, _p, s in bad]
        json.dump(old, open(out, "w"), indent=1, ensure_ascii=False)
    print()
    for t, (p, n) in by.items():
        print("%-34s %d of %d" % (t, p, n))
    print("ALL PASS" if not bad else "%d FAILED" % len(bad))
    sys.exit(1 if bad else 0)
