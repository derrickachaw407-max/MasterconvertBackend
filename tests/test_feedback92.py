"""9.2: people rate Ramz's answers (Helpful or Not helpful), and the owner reads the ratings.

Needs a throwaway Postgres: TEST_DATABASE_URL (default: the local test copy at /tmp:5544, database "ah").
Run: python tests/test_feedback92.py   — prints PASS/FAIL lines and ALL PASS.
"""
import os
import sys

os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"),
                  SECRET_KEY="t" * 40, EMAIL_ADDRESS="codes@example.com", EMAIL_LOGIN_CHECK="off",
                  OWNER_EMAILS="Owner.Test@example.com, other@example.com")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A  # noqa: E402

A.send_email = lambda *a, **k: True
A._email_paused = lambda: False
c = A.app.test_client()
FAILS = []


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def account(email, name):
    r = c.post("/api/auth/signup", json={"name": name, "email": email, "password": "violet-river-42"})
    if r.status_code != 200:
        r = c.post("/api/auth/login", json={"email": email, "password": "violet-river-42"})
    return {"Authorization": "Bearer " + r.get_json()["token"]}


H = account("rater92@example.com", "Esi Rater")
O = account("owner.test@example.com", "Owner Test")

# signed out: refused
r = c.post("/api/feedback", json={"rating": 1, "answer": "x"})
ok(r.status_code == 401, "rating needs a sign-in (%s)" % r.status_code)
# bad ratings refused
for bad in ({"rating": 2, "answer": "x"}, {"rating": "yes", "answer": "x"}, {"rating": 1}, {"rating": 1, "answer": "   "}):
    r = c.post("/api/feedback", json=bad, headers=H)
    ok(r.status_code == 400, "refuses %s (%s)" % (bad, r.status_code))
r = c.post("/api/feedback", json={"rating": -1, "answer": "x", "reason": "rude"}, headers=H)
ok(r.status_code == 400, "refuses a reason that isn't one of the choices (%s)" % r.status_code)
# a good rating is kept, and rating the same answer again changes it rather than adding a second
long_answer = "Spaced practice helps. " * 100
r = c.post("/api/feedback", json={"rating": 1, "answer": long_answer, "kind": "chat"}, headers=H)
ok(r.status_code == 200 and r.get_json().get("ok"), "keeps a Helpful rating (%s %s)" % (r.status_code, r.get_json()))
r = c.post("/api/feedback", json={"rating": -1, "answer": long_answer, "kind": "chat", "reason": "wrong"}, headers=H)
ok(r.status_code == 200, "changes it to Not helpful (%s)" % r.status_code)
r = c.post("/api/feedback", json={"rating": -1, "answer": "Another answer.", "kind": "research", "reason": "long"}, headers=H)
ok(r.status_code == 200, "keeps a second answer's rating")
# the person can't read everyone's ratings
r = c.get("/api/feedback/summary", headers=H)
ok(r.status_code == 403, "only the owner reads the ratings (%s)" % r.status_code)
r = c.get("/api/auth/me", headers=H)
ok(r.get_json()["user"].get("is_owner") is False, "a person is not the owner")
# the owner reads them
r = c.get("/api/auth/me", headers=O)
ok(r.get_json()["user"].get("is_owner") is True, "the owner's account says so (email case and spaces don't matter)")
r = c.get("/api/feedback/summary", headers=O)
d = r.get_json() or {}
ok(r.status_code == 200, "owner reads the summary (%s)" % r.status_code)
ok(d.get("helpful") == 0 and d.get("not_helpful") == 2, "counts: 0 helpful, 2 not helpful (%s)" % {k: d.get(k) for k in ("helpful", "not_helpful")})
ok(d.get("reasons", {}).get("wrong") == 1 and d.get("reasons", {}).get("long") == 1, "counts the reasons (%s)" % d.get("reasons"))
items = d.get("recent") or []
ok(len(items) == 2 and all(len(i["answer"]) <= 600 for i in items), "lists recent Not helpful answers, each cut to 600 characters")
ok(all("email" not in i and "user_id" not in i and "name" not in i for i in items), "the list doesn't say who rated")
print("ALL PASS" if not FAILS else "%d FAILED" % len(FAILS))
sys.exit(1 if FAILS else 0)
