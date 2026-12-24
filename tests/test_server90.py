"""9.0: the research handout sale, signing in with an emailed code, and the wider research plans.

Needs a throwaway Postgres (TEST_DATABASE_URL, default the local test copy at /tmp:5544, database "ah") and the
handout: HANDOUT_KEY set, or the plain handout/research-handout.md (never committed) beside the .enc file.
Run: python tests/test_server90.py
"""
import os, sys, json, re
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"), SECRET_KEY="t"*40, EMAIL_ADDRESS="codes@example.com",
                  BREVO_API_KEY="x", EMAIL_LOGIN_CHECK="off", PAYSTACK_SECRET_KEY="sk_test_x", PAYSTACK_PUBLIC_KEY="pk_test_x",
                  FRONTEND_URL="https://acadhome.vercel.app", ANTHROPIC_API_KEY="x")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A
class Now(A._threading.Thread):                # 11.6: an emailed code goes out beside the answer; here it goes at once
    def start(self): self.run()
A._threading = type("T", (), {**vars(A._threading), "Thread": Now})
sent = []
A.send_email = lambda to, subj, body, html=None: sent.append((to, subj, body))
A._email_paused = lambda: False
c = A.app.test_client()
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg) or (cond or FAILS.append(msg))
FAILS = []

def code_of(i=-1):
    return re.search(r"\b(\d{6})\b", sent[i][1]).group(1)

r = c.post("/api/auth/signup", json={"name": "Ama Test", "email": "ama@example.com", "password": "violet-river-42"})
ok(r.status_code == 200, "signup %s" % r.status_code)
tok = r.get_json()["token"]
ok(r.get_json()["verify"]["required"] is True, "signup needs a code")
# 11.6: the answer is the same with an account and without one, so it no longer tells who has an account
r = c.post("/api/auth/email-code", json={"email": "nobody@example.com"})
ok(r.status_code == 200 and r.get_json()["ticket"] and not any(m[0] == "nobody@example.com" for m in sent), "an unknown email: the same answer, and no email")
r = c.post("/api/auth/email-code", json={"email": "not an email"})
ok(r.status_code == 400, "bad email 400")
n0 = len(sent)
r = c.post("/api/auth/email-code", json={"email": "AMA@example.com "})
d = r.get_json(); ok(r.status_code == 200 and d["ticket"] and d["why"] == "email", "email code sent %s %s" % (r.status_code, d))
ok(len(sent) == n0 + 1 and "instead of your password" in sent[-1][2], "the email says why")
r = c.post("/api/auth/login-code", json={"ticket": d["ticket"], "code": "000000" if code_of() != "000000" else "111111"})
ok(r.status_code == 400 and "tries left" in r.get_json()["error"], "wrong code refused")
r = c.post("/api/auth/login-code", json={"ticket": d["ticket"], "code": code_of()})
dd = r.get_json(); ok(r.status_code == 200 and dd.get("token"), "code signs in")
ok(dd["user"].get("verify_email_required") in (False, None) and dd["verify"]["required"] is False, "email now confirmed %s" % dd.get("verify"))
r = c.post("/api/auth/login-code/resend", json={"ticket": d["ticket"]})
ok(r.status_code in (400, 429), "ticket used up: %s" % r.status_code)
tok = dd["token"]
H = {"Authorization": "Bearer " + tok}
# two-step accounts need the password
conn = A.get_db()
with conn.cursor() as cur:
    cur.execute("UPDATE users SET two_step = TRUE WHERE email = 'ama@example.com'")
conn.commit(); conn.close()
r = c.post("/api/auth/email-code", json={"email": "ama@example.com"})
ok(r.status_code == 200 and not re.search(r"\d{6}", sent[-1][1]) and "password" in sent[-1][2], "two-step needs password: the email says so, with no code (11.6)")
ok(c.post("/api/auth/login-code", json={"ticket": r.get_json()["ticket"], "code": "000000"}).status_code == 400, "and no code opens it")
conn = A.get_db()
with conn.cursor() as cur:
    cur.execute("UPDATE users SET two_step = FALSE WHERE email = 'ama@example.com'")
conn.commit(); conn.close()
# the handout
r = c.get("/api/handout", headers=H)
d = r.get_json(); ok(r.status_code == 402 and d["price_ghs"] == 98.9 and len(d["contents"]) == 27 and "parts" not in d, "handout locked %s %s" % (r.status_code, d.get("contents", [])[:3]))
r = c.get("/api/handout/fig/map.png", headers=H)
ok(r.status_code == 402, "a drawing stays locked before buying %s" % r.status_code)
calls = []
def fake_paystack(method, path, payload=None, timeout=20):
    calls.append((method, path, payload))
    if path == "/transaction/initialize":
        return {"authorization_url": "https://checkout.paystack.com/x", "access_code": "x"}
    ref = path.rsplit("/", 1)[1]
    return {"status": "success", "reference": ref, "amount": 9890, "currency": "GHS"}
A._paystack_call = fake_paystack
r = c.post("/api/paystack/initialize", json={"plan": "handout"}, headers=H)
d = r.get_json(); ok(r.status_code == 200 and d["reference"], "handout checkout %s %s" % (r.status_code, d))
ok(calls[-1][2]["amount"] == 9890 and calls[-1][2]["currency"] == "GHS" and "for=handout" in calls[-1][2]["callback_url"], "GH₵98.90 asked")
ref = d["reference"]
r = c.post("/api/paystack/verify", json={"reference": ref}, headers=H)
ok(r.status_code == 200 and r.get_json()["status"] == "success", "payment verified %s" % r.get_json())
pts = r.get_json()["user"].get("points")
r = c.get("/api/handout", headers=H)
d = r.get_json(); ok(r.status_code == 200 and d["owned"] and len(d["parts"]) == 27 and d["title"] == "Research Book" and d["parts"][0]["title"] == "How to use this book" and d["parts"][1]["title"].startswith("Part 1") and d["parts"][-1]["title"].startswith("Appendix D"), "the Research Book opens")
# 11.3: the book's 15 drawings are locked like the text and open only for people who own it
import re as _re
figs = _re.findall(r"!\[([^\]]+)\]\(fig/([a-z0-9-]+)\.png\)", json.dumps(d))
ok(len(figs) == 15 and all(c for c, _ in figs), "15 drawings, each with a caption %s" % len(figs))
r = c.get("/api/handout/fig/%s.png" % figs[0][1], headers=H)
ok(r.status_code == 200 and r.data[:8] == b"\x89PNG\r\n\x1a\n" and r.headers["Content-Type"] == "image/png", "an owner gets a drawing %s" % r.status_code)
r = c.get("/api/handout/fig/..%2Fresearch-handout.png", headers=H)
ok(r.status_code == 404, "only drawings by name %s" % r.status_code)
r = c.get("/api/handout/fig/nope.png", headers=H)
ok(r.status_code == 404, "a missing drawing says so %s" % r.status_code)
ok("sample size" in json.dumps(d).lower() and "Glossary" in json.dumps(d), "the parts hold their text")
r = c.post("/api/paystack/initialize", json={"plan": "handout"}, headers=H)
ok(r.status_code == 409, "not sold twice")
r = c.post("/api/paystack/verify", json={"reference": ref}, headers=H)
ok(r.get_json()["user"].get("points") == pts, "no points added")
r = c.get("/api/paystack/payments", headers=H)
ok(r.get_json()["payments"][0]["plan"] == "handout" and r.get_json()["payments"][0]["amount_ghs"] == 98.9, "payment history")
# underpaid
r = c.post("/api/auth/signup", json={"name": "Kofi B", "email": "kofi@example.com", "password": "violet-river-43"})
H2 = {"Authorization": "Bearer " + r.get_json()["token"]}
conn = A.get_db()
with conn.cursor() as cur:
    cur.execute("UPDATE users SET email_verified = TRUE WHERE email = 'kofi@example.com'")
conn.commit(); conn.close()
r = c.post("/api/paystack/initialize", json={"plan": "handout"}, headers=H2); print("KOFI", r.status_code, r.get_json()); ref2 = r.get_json()["reference"]
A._paystack_call = lambda m, p, payload=None, timeout=20: {"status": "success", "reference": ref2, "amount": 5000, "currency": "GHS"}
r = c.post("/api/paystack/verify", json={"reference": ref2}, headers=H2)
ok(r.status_code == 409, "underpayment refused")
r = c.get("/api/handout", headers=H2)
ok(r.status_code == 402, "still locked after underpayment")
# the plan for a methodology chapter
seen = {}
def fake_claude(system, user, **kw):
    seen["system"], seen["user"] = system, user
    return json.dumps({"subtopics": [{"title": "Part %d" % i, "why": "Why %d" % i} for i in range(12)]})
A.call_claude = fake_claude
A._scholar_gate = lambda *a, **k: None
A._log_sage_message_and_consume = lambda *a, **k: 0
r = c.post("/api/guide/outline", json={"topic": "Sleep and grades", "kind": "methodology", "design": "Cross-sectional survey", "field": "Nursing"}, headers=H)
d = r.get_json(); ok(r.status_code == 200 and len(d["subtopics"]) == 12, "methodology plan has 12 parts %s" % r.status_code)
ok("sampling technique" in seen["system"] and "Cross-sectional" in seen["system"] and "Nursing" in seen["user"], "kind, design and field reach the plan")
r = c.post("/api/guide/outline", json={"topic": "Sleep and grades"}, headers=H)
ok(len(r.get_json()["subtopics"]) == 8, "an essay keeps 8")
print("\nFAILED" if FAILS else "\nALL PASS", FAILS)
