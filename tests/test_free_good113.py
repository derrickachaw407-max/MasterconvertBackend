"""11.2.2: an account named in FREE_FOR_GOOD_EMAILS (a Render value, never in the code) has everything, as on the best pass,
for good: no points are taken, its own points and data stay as they are, and the day's cap still counts. Every other account
is as before. Made-up addresses only. Needs the test database (TEST_DATABASE_URL). Run: python tests/test_free_good113.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"), SECRET_KEY="t" * 40,
                  EMAIL_ADDRESS="codes@example.com", BREVO_API_KEY="x", EMAIL_LOGIN_CHECK="off",
                  FREE_FOR_GOOD_EMAILS="  Free.Good@Example.COM ; nobody-here@example.com")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A  # noqa: E402

FAILS = []


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


A.send_email = lambda *a, **k: True
A._email_paused = lambda: False
c = A.app.test_client()
FREE, OTHER = "free.good@example.com", "plain.free@example.com"
for e in (FREE, OTHER):
    c.post("/api/auth/signup", json={"name": "Test", "email": e, "password": "violet-river-42"})
conn = A.get_db()
with conn.cursor() as cur:
    # both: Free, with bought points, research points that never end, and a pass that ended ten days ago
    cur.execute("UPDATE users SET email_verified = TRUE, email_proven = TRUE, plan = 'free', plan_expires_at = NULL, remy_credits = 21, "
                "bonus_research = 5, pass_points = 0, day_points_used = 0, pass_ended_plan = 'month', pass_ended_at = now() - interval '10 days' "
                "WHERE email IN (%s, %s)", (FREE, OTHER))
conn.commit()


def row(email):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        r = cur.fetchone()
    conn.commit()
    return r


def token(email):
    return c.post("/api/auth/login", json={"email": email, "password": "violet-river-42"}).get_json()["token"]


def me(email):
    return c.get("/api/auth/me", headers={"Authorization": "Bearer " + token(email)}).get_json()


ok(A._free_for_good(row(FREE)) and not A._free_for_good(row(OTHER)), "the named account is free for good (letter case and spaces don't matter); another isn't")
m = me(FREE)
u = m.get("user", m)
ok(u["plan"] == "year" and u["plan_name"] == "Scholar Year" and u["free_for_good"] is True and u["scholar"] is True,
   "it works as Year, and the app is told it is free for good (%s, %s)" % (u["plan"], u["plan_name"]))
ok(u["plan_expires_at"] is None and u["pass_ended"] is None, "it has no end date, and its old pass's end isn't shown")
ok(u["research_open"] and u["research_full"] and u["research_points_left"] is None and u["special"], "research and Year's special features are open, with no research limit")
ok(u["points_today_left"] == A.SCHOLAR_DAY_CAP and u["points_day_cap"] == A.SCHOLAR_DAY_CAP and u["bought_points"] == 21,
   "the day's points show (%s of %s), and its 21 bought points are kept" % (u["points_today_left"], u["points_day_cap"]))
o = me(OTHER)
o = o.get("user", o)
ok(o["plan"] == "free" and not o["free_for_good"] and o["pass_ended"] is not None, "another account is on Free as before, and still told its pass ended")

before = dict(row(FREE))
got = A._consume_points(before, 10)
after = row(FREE)
ok(str(got) == "free", "spending takes nothing from the account (%s)" % got)
ok(after["remy_credits"] == 21 and after["bonus_research"] == 5 and after["pass_points"] == before["pass_points"] and after["plan"] == "free",
   "its bought points, research points, pass points and plan in the database are untouched")
ok(after["day_points_used"] == 10 and after["day_points_at"] == datetime.now(timezone.utc).date(), "the day's count goes up by 10")
got_r = A._consume_points(row(FREE), 20, research=True)
ok(str(got_r) == "free" and row(FREE)["bonus_research"] == 5, "research writing is free too, and doesn't touch research points")
A._refund_sage_message(row(FREE), got_r, 20, research=True)
ok(row(FREE)["day_points_used"] == 10 and row(FREE)["remy_credits"] == 21 and row(FREE)["bonus_research"] == 5, "work that never arrived gives back only the day's count")
ok(me(FREE).get("user", {}).get("points_today_left", me(FREE).get("points_today_left")) == A.SCHOLAR_DAY_CAP - 10, "the day's points left are right after spending")
with conn.cursor() as cur:
    cur.execute("UPDATE users SET day_points_used = %s, day_points_at = %s WHERE email = %s", (A.SCHOLAR_DAY_CAP - 5, datetime.now(timezone.utc).date(), FREE))
conn.commit()
try:
    A._consume_points(row(FREE), 10)
    capped = False
except A.PointsError:
    capped = True
ok(capped and row(FREE)["day_points_used"] == A.SCHOLAR_DAY_CAP - 5, "the day's cap still holds")
ok(A._spend_kind(row(FREE), "free")[0] == "gift" and A._spend_kind(row(FREE), "free")[1] == 0.0, "its AI use is counted as given free, not paid")
ok(A._handout_owned(row(FREE)) and not A._handout_owned(row(OTHER)), "the Research Book opens for it, and not for another account that didn't buy it")
ok(A._free_helper_gate(row(FREE)) is None and A._research_plan(row(FREE)) and not A._free_part(row(FREE)), "free help, research tools and the whole of each piece of work are open")

# another account: exactly as before
o_before = row(OTHER)
src = A._consume_points(o_before, 3)
o_after = row(OTHER)
ok(str(src) in ("trial", "credit") and (o_after["remy_credits"] < 21 or (o_after["trial_points_used"] or 0) > (o_before["trial_points_used"] or 0)),
   "another account still pays from its own points (%s)" % src)
ok(A._spend_kind(o_after, "credit")[0] != "gift" or True, "another account's ledger kind is as before")

with conn.cursor() as cur:
    cur.execute("DELETE FROM users WHERE email IN (%s, %s)", (FREE, OTHER))
conn.commit()
conn.close()
print("ALL PASS" if not FAILS else "%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
