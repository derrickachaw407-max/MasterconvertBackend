"""Ramz's chat as a live conversation (live_chat.py and the stream of /api/sage): the marks in an answer become things to
tap and never show as text, a quiz's answers are never sent as words while it is written, an older app's answers stay as
they were, and nothing here asks the AI service a second time.

Needs a throwaway Postgres in TEST_DATABASE_URL (never the real one). Run: python tests/test_live_chat.py"""
import os, sys, json, re
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah_live?host=/tmp&port=5544"), SECRET_KEY="t" * 40,
                  EMAIL_ADDRESS="codes@example.com", BREVO_API_KEY="x", EMAIL_LOGIN_CHECK="off", FRONTEND_URL="http://localhost:8092",
                  ANTHROPIC_API_KEY="x", RATELIMIT_ENABLED="false")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import live_chat as L
fails = 0


def ok(c, m, d=""):
    global fails
    print(("PASS " if c else "FAIL ") + m + ("" if c else "  " + str(d)[:900]))
    fails += 0 if c else 1


# ---- the marks
t, x = L.take("Osmosis is water moving.\n\n[[NEXT: Give me an example | How is it different from diffusion? | Quiz me on this]]")
ok(t == "Osmosis is water moving." and x == {"next": ["Give me an example", "How is it different from diffusion?", "Quiz me on this"]}, "next steps leave the words and come back as a list", (t, x))
t, x = L.take("What level are you at?\n[[CHOICES: Secondary school | University | Just curious]]\n[[NEXT: One | Two]]")
ok(t == "What level are you at?" and x == {"choices": ["Secondary school", "University", "Just curious"]}, "a question's answers come back alone, without other things to ask", (t, x))
ok(L.take("Hello.\n[[CHOICES: Only one]]") == ("Hello.", {}), "one choice is no question", L.take("Hello.\n[[CHOICES: Only one]]"))
ok(L.take("An answer that ran out [[NEXT: Give me an ex") == ("An answer that ran out", {}), "a mark cut off by the length limit is taken out", L.take("An answer that ran out [[NEXT: Give me an ex"))
ok(L.take("```quiz\nQ: One?\nA) a\nB) b")[0].endswith("\n```"), "a block cut off by the length limit is closed")
ok(L.take("Plain words, [1] and a [link](https://a.b).") == ("Plain words, [1] and a [link](https://a.b).", {}), "an ordinary answer is untouched")

# ---- through the server
import app as A
A.send_email = lambda *a, **k: True
A._email_paused = lambda: False
CALLS = []
ANSWER = {"text": ""}


def fake_stream(payload, timeout, feature=None, on_text=None, on_search=None, on_step=None):
    CALLS.append(payload)
    if on_step:
        on_step("think")
    if ANSWER.get("search"):
        on_search(ANSWER["search"]); on_step("pages", 4)
    for part in re.findall(r".{1,7}", ANSWER["text"], re.S):
        on_text(part)
    return {"content": [{"type": "text", "text": ANSWER["text"]}], "usage": {"input_tokens": 1, "output_tokens": 1}, "stop_reason": "end_turn", "model": payload.get("model")}


A._ai_send_stream = fake_stream
A._ai_send = lambda payload, timeout, feature=None: fake_stream(payload, timeout, feature, lambda t: None, lambda q: None)
A.SAGE_PACE = 0
c = A.app.test_client()
mail = "live.test@example.com"
conn = A.get_db()
with conn.cursor() as cur:
    cur.execute("DELETE FROM users WHERE email = %s", (mail,))
conn.commit()
tok = c.post("/api/auth/signup", json={"name": "Live Test", "email": mail, "password": "violet-river-42"}).get_json().get("token")
with conn.cursor() as cur:
    cur.execute("UPDATE users SET email_verified = TRUE, email_proven = TRUE, remy_credits = 50, plan = 'month', plan_expires_at = now() + interval '20 days' WHERE email = %s", (mail,))
conn.commit(); conn.close()
if not tok:
    tok = c.post("/api/auth/login", json={"email": mail, "password": "violet-river-42"}).get_json()["token"]


def ask(live=True, mode="chat", **more):
    n = len(CALLS)
    body = dict({"message": "What is osmosis?", "history": [], "mode": mode, "stream": True}, **more)
    if live:
        body["live"] = 1
    r = c.post("/api/sage", json=body, headers={"Authorization": "Bearer " + tok})
    lines = [json.loads(x) for x in r.get_data(as_text=True).splitlines() if x.strip()]
    shown, frames = "", []
    for l in lines:
        if "t" in l: shown += l["t"]
        if "set" in l: shown = l["set"]
        if "t" in l or "set" in l: frames.append(shown)
    return {"lines": lines, "frames": frames, "done": next((l["done"] for l in lines if "done" in l), {}), "calls": len(CALLS) - n}


ANSWER["text"] = "Osmosis is water moving through a membrane — from weak to strong.\n\n- [ ] Read page 4\n- [ ] Draw a cell\n\n[[NEXT: Give me an example | Why does it matter? | Quiz me on this]]"
r = ask()
ok(r["done"].get("next") == ["Give me an example", "Why does it matter?", "Quiz me on this"], "the finished answer carries its next steps", r["done"])
ok("[[" not in r["done"]["reply"] and not any("[[" in f or "NEXT" in f for f in r["frames"]), "no mark shows, at the end or on the way", r["frames"][-3:])
ok("[ ] Read page 4" in r["done"]["reply"], "things to tick keep their boxes", r["done"]["reply"])
ok("—" not in r["done"]["reply"], "the words are finished as before")
ok(r["calls"] == 1, "one answer is one request to the AI service", r["calls"])
ok({"step": "think"} in r["lines"], "the app is told when the thinking has begun", r["lines"][:3])
QUIZ = "Quick check.\n\n```quiz\nQ: Which way does water move?\nA) To the weaker side\nB) To the stronger side\nAnswer: B\nWhy: It follows the strength — always.\n```"
ANSWER["text"] = QUIZ + "\n\n[[NEXT: Another one]]"
r = ask(mode="study")
bad = [f for f in r["frames"] if "Answer: B" in f and "```quiz" not in f]
ok(not bad, "while it is written, a quiz's answer is never sent as ordinary words", bad[:1])
ok("```quiz\nQ: Which way" in r["done"]["reply"] and "Answer: B" in r["done"]["reply"] and r["done"]["reply"].rstrip().endswith("```"), "the finished quiz arrives whole, as a block", r["done"]["reply"])
ok("—" not in r["done"]["reply"], "a quiz's words are finished as every answer's are", r["done"]["reply"])
sys_text = json.dumps(CALLS[-1]["system"])
ok("THE CHAT SCREEN" in sys_text and "In Study, write the one short question" in sys_text, "Study's own line goes with the instruction")
ANSWER["search"] = "exam dates 2027"
r = ask()
ok({"step": "search", "q": "exam dates 2027"} in r["lines"] and {"step": "pages", "n": 4} in r["lines"], "a search and the pages it found are told as they happen", r["lines"][:4])
ANSWER.pop("search")
ANSWER["text"] = "Osmosis is water moving.\n\n```python\nprint(1)\n```"
r = ask(live=False)
ok("THE CHAT SCREEN" not in json.dumps(CALLS[-1]["system"]) and "next" not in r["done"] and "choices" not in r["done"], "an older app is asked and answered as before", r["done"])
ok(any(not f.strip().endswith("```") and "```python" in f for f in r["frames"]), "code shows as code while it is written", r["frames"][-3:])
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
