"""A test copy of the server for checking the app's signed-in screens (the web repository's tests/screens).

Local Postgres with made-up accounts; no real email (codes are written to /tmp/x92_sent.jsonl), no payment, and Ramz's
model calls answer with a fixed text that cites two papers. Never point it at the real database.
Run: TEST_DATABASE_URL=... python tests/local_server.py   (listens on 127.0.0.1:5092)
"""
import shutil
import os, sys, json, re, time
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
# Answers for the chat's live parts (web repository, tests/chat): a word in the question picks one; anything else gets ANSWER.
# Made-up fixed text: nothing here is a real answer of Ramz's.
LIVE = [
    (r"photosynthesis", 'Photosynthesis is how a plant makes its own food from light, water and carbon dioxide.\n\n'
        'Think of a leaf as a small kitchen. Light is the heat, water and carbon dioxide are the ingredients, and sugar is the meal. Oxygen is what comes out of the window.\n\n'
        '## The two stages\n1. **Light reactions** catch the light and split water.\n2. **The Calvin cycle** uses that energy to build sugar.\n\n'
        '[[NEXT: What happens at night? | Show me the equation | Quiz me on the stages]]'),
    (r"compare|difference between", 'The main difference is what each one makes and what it needs.\n\n'
        '| | Mitosis | Meiosis |\n|---|---|---|\n| Divisions | One | Two |\n| New cells | 2, the same | 4, all different |\n| Used for | Growth and repair | Eggs and sperm |\n\n'
        'If the question says growth, think mitosis. If it says variation, think meiosis.\n\n[[NEXT: Give me a way to remember it | Quiz me on both | Put it in an exam answer]]'),
    (r"check me|quiz me on the stages|test me", 'Three quick ones.\n\n```quiz\nQ: Where do the light reactions happen?\nA) In the stroma\nB) In the thylakoids\nC) In the nucleus\nAnswer: B\nWhy: The green pigment that catches light sits in the thylakoids.\n\n'
        'Q: What does the Calvin cycle build?\nA) Sugar\nB) Oxygen\nC) Water\nAnswer: A\nWhy: It joins carbon dioxide into sugar with the energy already caught.\n\n'
        'Q: Which gas leaves the leaf?\nA) Carbon dioxide\nB) Nitrogen\nC) Oxygen\nAnswer: C\nWhy: Splitting water lets oxygen go.\n```\n\n[[NEXT: Go over what I missed | Ask me harder ones]]'),
    (r"^make it shorter", 'Three lines now.\n\n```draft Extension for my biology report\nDear Dr Mensah,\n\nMay I hand in my biology report on Friday by 5 pm? The discussion needs two more days.\n\nKind regards,\nAma\n```\n'
        '[[NEXT: Make it more formal | Add a reason]]'),
    (r"email|letter", 'Here it is, short and polite.\n\n```draft Extension for my biology report\nDear Dr Mensah,\n\nMay I have two more days for my biology report? I have finished the results, and the discussion still needs work.\n\nI can hand it in on Friday by 5 pm.\n\nKind regards,\nAma\n```\n\n'
        '[[NEXT: Make it more formal | Make it shorter | Add a reason]]'),
    (r"plan my|revision plan|timetable", 'Five short steps are enough for this week.\n\n- [ ] Read the photosynthesis notes\n- [ ] Draw the two stages from memory\n- [ ] Answer ten past questions\n- [ ] Go over the ones you missed\n- [ ] Explain it aloud to a friend\n\nStart with the drawing if you have only twenty minutes.\n\n[[NEXT: Give each step a day | Add a rest day | What should I do first?]]'),
    (r"help me revise|teach me", 'I can start wherever you are.\n\nHow well do you know this topic?\n[[CHOICES: It is new to me | I know the basics | Exam is this week]]'),
    (r"which comes first", 'The light reactions come first.\n\nThey catch the energy, and the Calvin cycle spends it. No light, no energy to spend, so the second stage soon stops too.\n\n[[NEXT: What happens at night? | Quiz me on the stages]]'),
    (r"at night", 'At night the light reactions stop.\n\nThe leaf still breathes, so it uses some of the sugar it made by day. That is why a plant needs more day than night to grow.\n\n[[NEXT: Which comes first? | Quiz me on the stages]]'),
    (r"equation", 'Here it is in words first.\n\nCarbon dioxide and water, with light, become sugar and oxygen.\n\n6CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂\n\n[[NEXT: Why six of each? | Quiz me on the stages]]'),
    (r"my notes", 'Your notes have the two stages, and one thing is missing.\n\n**What you have:** light reactions in the thylakoids, then the Calvin cycle in the stroma.\n\n**What to add:** the energy that joins them. The first stage makes it, and the second one spends it.\n\n[[NEXT: Quiz me on my notes | Make them shorter]]'),
    (r"latest|news|today", None),
]


def _pick(payload):
    said = ""
    for m in payload.get("messages") or []:
        if m.get("role") == "user":
            said = m["content"] if isinstance(m["content"], str) else " ".join(str(b.get("text") or "") for b in m["content"])
    said = said.split("[Message]\n")[-1].split("\n\n")[-1]
    if "THE CHAT SCREEN" in json.dumps(payload.get("system") or ""):
        for rx, text in LIVE:
            if text and re.search(rx, said, re.I):
                return text
    if re.search(r"long answer please", said, re.I):
        return "\n\n".join("## Part %d\n%s" % (i, "This part says one thing about the topic, in plain words, and goes no further. " * 5) for i in range(1, 8))
    return ANSWER


def _fake(payload, timeout, feature=None, on_text=None, on_search=None, on_step=None):
    """RAMZ_PACE: seconds between pieces, so the screen checks and the films can watch an answer being written."""
    pace, text = float(os.environ.get("RAMZ_PACE") or 0), _pick(payload)
    if on_step and pace:
        time.sleep(pace * 12); on_step("think"); time.sleep(pace * 20)
    if on_text:
        for part in re.findall(r".{1,14}" if pace else r".{1,40}", text, re.S):
            on_text(part)
            if pace:
                time.sleep(pace)
    return {"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 100, "output_tokens": 120},
            "stop_reason": "end_turn", "model": payload.get("model", "x")}
A._ai_send = lambda payload, timeout, feature=None: _fake(payload, timeout, feature)
A._ai_send_stream = _fake
# Made-up accounts for the screen checks: a person with a running Month pass, and the owner (reads answer ratings).
_c = A.app.test_client()
for email, name in (("ama.test@example.com", "Ama Mensah"), ("owner.test@example.com", "Owner Test"), ("chat.test@example.com", "Kofi Asare")):
    _c.post("/api/auth/signup", json={"name": name, "email": email, "password": "violet-river-42"})
_conn = A.get_db()
with _conn.cursor() as cur:
    cur.execute("UPDATE users SET email_verified = TRUE, email_proven = TRUE, research_points = 40, remy_credits = 50, plan = 'month', "
                "plan_expires_at = now() + interval '20 days' WHERE email IN ('ama.test@example.com', 'owner.test@example.com')")
    # the chat checks ask some fifty questions in a minute: this account has the points for it
    cur.execute("UPDATE users SET email_verified = TRUE, email_proven = TRUE, remy_credits = 5000, plan = 'month', "
                "plan_expires_at = now() + interval '20 days' WHERE email = 'chat.test@example.com'")
_conn.commit(); _conn.close()
# What the tools make (a quiz, a sheet, slides from notes, a deck), fixed: the chat's cards for them are checked against
# the real routes' sign-in and their "kept for a while" answers. MADE_WAIT: how long it takes; "please fail" in the words fails, "slowly" takes five times as long.
MADE_WAIT = float(os.environ.get("MADE_WAIT") or 1.5)
QUIZ = [{"question": q, "options": o, "correct_answer": o[k], "explanation": w, "type": "multiple_choice", "topic": "Photosynthesis"} for q, o, k, w in (
    ("Where do the light reactions happen?", ["Stroma", "Thylakoids", "Nucleus", "Cell wall"], 1, "The pigment that catches light sits there."),
    ("What does the Calvin cycle build?", ["Sugar", "Oxygen", "Water", "Light"], 0, "It joins carbon dioxide into sugar."),
    ("Which gas leaves the leaf?", ["Nitrogen", "Carbon dioxide", "Oxygen", "Hydrogen"], 2, "Splitting water lets it go."))]
def _made(answer):
    def view():
        said = json.dumps(A.request.get_json(silent=True) or {})
        time.sleep(MADE_WAIT * (5 if "slowly" in said else 1))
        if "please fail" in said.lower():
            return A.jsonify({"error": "The quiz couldn't be made this time. Try again."}), 502
        return A.jsonify(answer(A.request.get_json(silent=True) or {}))
    return A.auth_required(A._once(view))
_KIND = {"sheet": "Revision sheet", "map": "Mind map", "questions": "Exam questions", "terms": "Key terms"}
A.app.view_functions["quiz_generate_endpoint"] = _made(lambda d: {"questions": QUIZ, "title": "Photosynthesis", "audience": d.get("audience"), "question_style": d.get("question_style")})
A.app.view_functions["study_notes_endpoint"] = _made(lambda d: {"kind": d.get("kind") or "sheet", "name": _KIND.get(d.get("kind"), "Revision sheet"), "title": "Photosynthesis", "notes": "# Photosynthesis\n\n## The two stages\n- Light reactions\n- The Calvin cycle"})
A.app.view_functions["summarize_endpoint"] = _made(lambda d: {"title": "Photosynthesis", "slides": [{"header": "The two stages", "bullets": ["Light reactions", "The Calvin cycle"]}] * 3})
A.app.view_functions["slides_draft_endpoint"] = _made(lambda d: {"deck": {"title_slide": {"main": "Photosynthesis"}, "slides": [{"kind": "content", "title": "The two stages", "list_style": "bullets", "bullets": [{"text": "Light reactions", "level": 0}]}] * 4}, "references": []})
# Words in photos: where this machine has no reader (tesseract), a photo named "notes..." holds these words and any other holds none.
if not shutil.which("tesseract"):
    _read = A.extract_text
    def _photo(path, ext):
        if ext in ("jpg", "jpeg", "png", "webp", "heic"):
            time.sleep(3 if "slowly" in (A.request.files["file"].filename or "").lower() else 0.6)
            if "notes" in (A.request.files["file"].filename or "").lower():
                return "The two stages of photosynthesis\nLight reactions happen in the thylakoids and split water.\nThe Calvin cycle builds sugar in the stroma."
            raise A.ConversionError("No readable text was found in that photo. A sharp, well-lit photo taken straight on works best.")
        return _read(path, ext)
    A.extract_text = _photo
A.limiter.enabled = False      # only here: the checks ask more in a minute than a person does in an hour
A.app.run(host="127.0.0.1", port=int(os.environ.get("PORT") or 5092), debug=False, threaded=True)
