"""A test copy of the server for checking the app's signed-in screens (the web repository's tests/screens).

Local Postgres with made-up accounts; no real email (codes are written to /tmp/x92_sent.jsonl), no payment, and Ramz's
model calls answer with a fixed text that cites two papers. Never point it at the real database.
Run: TEST_DATABASE_URL=... python tests/local_server.py   (listens on 127.0.0.1:5092)
"""
import os, sys, json, re
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"), SECRET_KEY="t"*40, EMAIL_ADDRESS="codes@example.com",
                  BREVO_API_KEY="x", EMAIL_LOGIN_CHECK="off", PAYSTACK_SECRET_KEY="sk_test_x", PAYSTACK_PUBLIC_KEY="pk_test_x",
                  FRONTEND_URL="http://localhost:8092", ANTHROPIC_API_KEY="x",
                  OWNER_EMAILS=os.environ.get("OWNER_EMAILS", "owner.test@example.com"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A
SENT = "/tmp/x92_sent.jsonl"
def _send(to, subj, body, html=None):
    open(SENT, "a").write(json.dumps({"to": to, "subj": subj, "body": body}) + "\n"); return True
A.send_email = _send
A._email_paused = lambda: False
ANSWER = ("Spaced practice helps students remember more than cramming does (Cepeda et al., 2006). "
          "A later review found the same pattern across age groups (Dunlosky et al., 2013).\n\n"
          "References\n"
          "Cepeda, N. J., Pashler, H., Vul, E., Wixted, J. T., & Rohrer, D. (2006). Distributed practice in verbal recall tasks. Psychological Bulletin, 132(3), 354-380. https://doi.org/10.1037/0033-2909.132.3.354\n"
          "Dunlosky, J., Rawson, K. A., Marsh, E. J., Nathan, M. J., & Willingham, D. T. (2013). Improving students' learning with effective learning techniques. Psychological Science in the Public Interest, 14(1), 4-58. https://doi.org/10.1177/1529100612453266")
def _fake(payload, timeout, feature=None, on_text=None, on_search=None):
    if on_text:
        for part in re.findall(r".{1,40}", ANSWER, re.S): on_text(part)
    return {"content": [{"type": "text", "text": ANSWER}], "usage": {"input_tokens": 100, "output_tokens": 120},
            "stop_reason": "end_turn", "model": payload.get("model", "x")}
A._ai_send = lambda payload, timeout, feature=None: _fake(payload, timeout, feature)
A._ai_send_stream = _fake
# Made-up accounts for the screen checks: a person with a running Month pass, and the owner (reads answer ratings).
_c = A.app.test_client()
for email, name in (("ama.test@example.com", "Ama Mensah"), ("owner.test@example.com", "Owner Test")):
    _c.post("/api/auth/signup", json={"name": name, "email": email, "password": "violet-river-42"})
_conn = A.get_db()
with _conn.cursor() as cur:
    cur.execute("UPDATE users SET email_verified = TRUE, email_proven = TRUE, research_points = 40, remy_credits = 50, plan = 'month', "
                "plan_expires_at = now() + interval '20 days' WHERE email IN ('ama.test@example.com', 'owner.test@example.com')")
_conn.commit(); _conn.close()
A.app.run(host="127.0.0.1", port=5092, debug=False, threaded=True)
