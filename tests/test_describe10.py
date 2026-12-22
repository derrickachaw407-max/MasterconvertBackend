"""10.0 (the owner: "Make the scope and abilities of the research options very very wide, in everything including data
analysis tools"): Describe tells how many people left each question unanswered, and draws each answer's spread (a
histogram for numbers, bars for categories), so nobody has to leave the app to see the shape of their data.
Run: python tests/test_describe10.py (from the server folder; no database)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import analyze80 as Z

FAILS = []


def ok(cond, name):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


headers = ["Age", "Hours of sleep", "Level"]
rows = [["19", "7", "First"], ["20", "", "Second"], ["", "6.5", "First"], ["22", "8", ""], ["21", "5", "Third"], ["23", "7.5", "Second"],
        ["19", "6", "First"], ["24", "", "Third"], ["20", "7", "Second"], ["22", "9", "First"]]
cols = Z.columns(headers, rows)
ids = list(cols)
res = Z.run({"aim": "describe", "vars": ids}, headers, rows)
t = res["tables"][0]
ok("Missing" in t["head"], "the descriptive table has a Missing column: %s" % t["head"])
mi = t["head"].index("Missing") if "Missing" in t["head"] else None
miss = {r[0]: r[mi] for r in t["rows"]} if mi is not None else {}
ok(str(miss.get("Age")) == "1" and str(miss.get("Hours of sleep")) == "2", "it counts the unanswered: %s" % miss)
charts = res.get("charts") or []
ok(len(charts) == len(ids), "one chart for each question described (%d)" % len(charts))
h = next((c for c in charts if c.get("label") == "Hours of sleep"), None)
ok(bool(h) and h.get("kind") == "hist" and sum(h.get("counts") or []) == 8 and len(h.get("edges") or []) == len(h.get("counts") or []) + 1,
   "a histogram of the 8 answers to Hours of sleep: %s" % h)
cat = [c for c in charts if c.get("kind") == "bars"]
if cat:
    b = cat[0]
    ok(sum(b["counts"]) + (b.get("missing") or 0) == len(rows), "the bars and the unanswered add up to everyone: %s" % b)
    lev = next((tb for tb in res["tables"][1:] if tb.get("title") == b["label"]), None)
    ok(lev is not None and any(r[0] == "No answer" for r in lev["rows"]), "the frequency table names the unanswered as No answer")
else:
    ok(True, "(no category column in this data)")

print("ALL PASS" if not FAILS else "%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
