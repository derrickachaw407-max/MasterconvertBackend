"""9.2: Year is GH₵450 with 146 points (the owner, 21 Dec 2026), cheaper a day than Half year, and every point sold still
brings in money82.TARGET times its cost: the points each feature takes were set (8.7) for a point sold at no less than
GH₵567 / 184. Needs the test database (TEST_DATABASE_URL), like the other server tests. Run: python tests/test_prices92.py
"""
import os
import sys

os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"), SECRET_KEY="t" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A  # noqa: E402

FAILS = []


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


P = A.PAYSTACK_PLANS
ok(P["year"] == (45000, 365, 146), "Year is GH₵450 for 365 days and 146 points (%s)" % (P["year"],))
ok(P["month"] == (7560, 30, 24) and P["half"] == (22680, 182, 73), "Month and Half year are unchanged")
per_day = {k: P[k][0] / P[k][1] for k in A.PAYSTACK_ON_SALE}
ok(per_day["year"] < per_day["half"] < per_day["month"], "the longer the pass, the less it costs a day %s" % {k: round(v / 100, 3) for k, v in per_day.items()})
floor = 56700 / 184
for k in A.PAYSTACK_ON_SALE:
    ok(P[k][0] / P[k][2] >= floor - 1e-9, "%s: a point sells for GH₵%.4f, not below GH₵%.4f" % (k, P[k][0] / P[k][2] / 100, floor / 100))
ok(A.PASS_RESEARCH_POINTS["year"] <= P["year"][2], "Year's research points (%s) fit in its points" % A.PASS_RESEARCH_POINTS["year"])
ok(A._cedis(P["year"][0]) == "GH₵450", "the app writes the price as GH₵450 (%s)" % A._cedis(P["year"][0]))
print("ALL PASS" if not FAILS else "%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
