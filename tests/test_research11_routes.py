"""11: the research tools through the running server, as the app calls them: files as people really save them, the whole way
from the file to the answer, asked for twice (the same file must give the same answer).

    TEST_DATABASE_URL=postgresql://… python tests/local_server.py        # in one window
    python tests/test_research11_routes.py [http://127.0.0.1:5092]       # in another

All the data here is made up."""
import io
import json
import random
import sys
import urllib.error
import urllib.request
import uuid

HOST = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5092"
if not HOST.startswith(("http://127.0.0.1", "http://localhost")):
    sys.exit("This only runs against a test copy on this computer.")
OK = BAD = 0


def check(name, good, got=""):
    global OK, BAD
    if good:
        OK += 1
    else:
        BAD += 1
    print(("PASS " if good else "FAIL ") + name + ("" if good else f"   got: {str(got)[:400]}"))


def call(path, body=None, files=None, token=None, raw=False):
    head = {}
    if token:
        head["Authorization"] = "Bearer " + token
    if files is not None:
        b = uuid.uuid4().hex
        out = b""
        for k, v in (body or {}).items():
            out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, (name, blob) in files.items():
            out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + blob + b"\r\n"
        data = out + f"--{b}--\r\n".encode()
        head["Content-Type"] = "multipart/form-data; boundary=" + b
    else:
        data = json.dumps(body or {}).encode()
        head["Content-Type"] = "application/json"
    req = urllib.request.Request(HOST + path, data=data, headers=head, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            blob = r.read()
            return r.status, (blob if raw else json.loads(blob))
    except urllib.error.HTTPError as e:
        blob = e.read()
        try:
            return e.code, json.loads(blob)
        except ValueError:
            return e.code, blob[:300]


st, who = call("/api/auth/login", {"email": "ama.test@example.com", "password": "violet-river-42"})
if st != 200:
    sys.exit(f"The made-up account couldn't sign in: {st} {who}")
TOKEN = who["token"]

R = random.Random(5)
HEAD = ["Code", "Age", "Way of teaching", "Score before", "Score after", "How sure do you feel?"]
ROWS = []
for i in range(60):
    way = "Discussion" if i % 2 else "Lecture"
    before = R.gauss(50, 8)
    ROWS.append([f"P{i + 1:03d}", R.randint(17, 40), way, round(before, 1), round(before + R.gauss(9 if i % 2 else 3, 5), 1), R.choice(["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"])])
ROWS[4][1] = 210


def text(rows, sep=",", dec="."):
    q = lambda c: '"' + str(c).replace('"', '""') + '"' if sep in str(c) else str(c)
    return "\r\n".join(sep.join(q(str(c).replace(".", dec) if isinstance(c, float) else c) for c in r) for r in [HEAD] + rows)


def book(rows):
    import openpyxl
    w = openpyxl.Workbook()
    for r in [HEAD] + rows:
        w.active.append(r)
    b = io.BytesIO()
    w.save(b)
    return b.getvalue()


EASTERN = str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩٫")
arabic = [[str(c).translate(EASTERN) if isinstance(c, (int, float)) else c for c in r] for r in ROWS]
FILES = {
    "commas": ("answers.csv", text(ROWS).encode()),
    "semicolons, decimal commas": ("reponses.csv", text(ROWS, ";", ",").encode("utf-8-sig")),
    "tabs, two-byte text from Excel": ("answers.txt", text(ROWS, "\t").encode("utf-16")),
    "older Western letters": ("réponses.csv", text(ROWS, ";", ",").encode("cp1252")),
    "Excel": ("answers.xlsx", book(ROWS)),
    "Arabic numbers": ("answers.csv", text(arabic).encode()),
}


def same(d):
    """An answer without what is bound to differ from one file to the next: its name and the time."""
    d = json.loads(json.dumps(d))
    for k in ("source", "name", "at"):
        d.pop(k, None)
    return json.dumps(d, sort_keys=True)


first = None
for kind, f in FILES.items():
    st, cols = call("/api/analysis/columns", {"spec": "{}"}, {"file": f}, TOKEN)
    if st != 200:
        check(f"{kind}: the file is read", False, (st, cols))
        continue
    by = {c["label"]: c for c in cols["columns"]}
    check(f"{kind}: the file is read, 60 people", cols["n"] == 60 and "Score after" in by, (cols["n"], list(by)))
    check(f"{kind}: the scores are numbers", all(by.get(k, {}).get("kind") == "number" for k in ("Age", "Score before", "Score after")), {k: v.get("kind") for k, v in by.items()})
    check(f"{kind}: an age of 210 is pointed out", any("210" in json.dumps(x, ensure_ascii=False) for x in cols["look"]), cols["look"])
    spec = {"aim": "compare", "y": by["Score after"]["id"], "group": by["Way of teaching"]["id"]}
    st, a = call("/api/analysis/test", {"spec": json.dumps(spec)}, {"file": f}, TOKEN)
    st2, b = call("/api/analysis/test", {"spec": json.dumps(spec)}, {"file": f}, TOKEN)
    check(f"{kind}: the comparison is worked out", st == 200 and "sure" in a, (st, a))
    check(f"{kind}: asked twice, the same answer", st == st2 == 200 and same(a) == same(b))
    if st == 200:
        figs = (a.get("test"), round(a.get("p") or 0, 10), a.get("n"))
        if first is None:
            first = (kind, figs, a)
        check(f"{kind}: the same figures as from the file with {first[0]}", figs == first[1], (figs, first[1]))

a = first[2] if first else {}
check("the answer says how sure it is, why, and what was not checked", bool((a.get("sure") or {}).get("level")) and bool(a["sure"].get("why")) and bool(a["sure"].get("checked")) and bool(a["sure"].get("unchecked")), a.get("sure"))

# ---- every kind of question the app can ask of a file
cid = {h: None for h in HEAD}
st, cols = call("/api/analysis/columns", {"spec": "{}"}, {"file": FILES["Excel"]}, TOKEN)
cid = {c["label"]: c["id"] for c in cols["columns"]}
ASK = {
    "describe": {"aim": "describe", "vars": [cid["Age"], cid["Way of teaching"]]},
    "before and after": {"aim": "change", "times": [cid["Score before"], cid["Score after"]]},
    "relate": {"aim": "relate", "y": cid["Score after"], "x": [cid["Score before"]]},
    "predict": {"aim": "predict", "y": cid["Score after"], "x": [cid["Score before"], cid["Age"]]},
    "relate, others held equal": {"aim": "partial", "x": [cid["Score before"], cid["Score after"]], "z": [cid["Age"]]},
    "compare, start held equal": {"aim": "ancova", "y": cid["Score after"], "group": cid["Way of teaching"], "z": [cid["Score before"]]},
    "same within a margin": {"aim": "equivalent", "y": cid["Score before"], "group": cid["Way of teaching"], "margin": 6},
    "do they agree": {"aim": "raters", "items": [cid["Score before"], cid["Score after"]]},
}
done = []
for name, spec in ASK.items():
    st, r = call("/api/analysis/test", {"spec": json.dumps(spec)}, {"file": FILES["Excel"]}, TOKEN)
    check(f"{name}: worked out, and says how sure", st == 200 and (name == "describe" or bool((r.get("sure") or {}).get("level"))), (st, r if st != 200 else r.get("sure")))
    if st == 200:
        done.append(r)
st, blob = call("/api/analysis/word", {"results": done}, None, TOKEN, raw=True)
check("the results open as a Word file", st == 200 and blob[:2] == b"PK", (st, blob[:200]))
if st == 200:
    import docx
    words = "\n".join(p.text for p in docx.Document(io.BytesIO(blob)).paragraphs)
    check("the Word file gives each figure with its range", words.count("95% CI") >= 3, words[:400])

# ---- files that hold nothing to work on must say so, never answer
for name, f in {"an empty file": ("a.csv", b""), "a picture called .xlsx": ("a.xlsx", b"\x89PNG\r\n\x1a\n" + b"0" * 400), "headings only": ("a.csv", b"Age,Score\r\n")}.items():
    st, r = call("/api/analysis/columns", {"spec": "{}"}, {"file": f}, TOKEN)
    check(f"{name}: a plain sentence, not an answer", st == 422 and len(str(r.get("error") or "").split()) >= 4, (st, r))
st, r = call("/api/analysis/test", {"spec": json.dumps({"aim": "compare", "y": "v99", "group": "v98"})}, {"file": FILES["Excel"]}, TOKEN)
check("a question that isn't in the file: a plain sentence", st == 422 and bool(r.get("error")), (st, r))
st, r = call("/api/analysis/columns", {"spec": "{}"}, {"file": FILES["Excel"]})
check("someone who isn't signed in is asked to sign in", st == 401, (st, r))

# ---- the old "Ramz reads my file" way in, and typed counts
st, r = call("/api/analysis/read", {"objectives": json.dumps(["To compare scores by way of teaching"])}, {"file": FILES["commas"]}, TOKEN)
check("a file for chapter four is read and looked over", st == 200 and r.get("n") == 60 and bool(r.get("look")), (st, r if st != 200 else r.get("look")))
st, r = call("/api/analysis/read", {"counts": "Sex: Male 42, Female 78"}, None, TOKEN)
check("typed counts are read", st == 200 and r.get("n") == 120, (st, r))

# ---- questions with faults, and an interview guide
form = {"title": "Study habits", "sections": [{"title": "About you", "questions": [
    {"id": "0_0", "type": "one", "text": "How old are you?", "options": ["15-20", "20-25", "26-30"]},
    {"id": "0_1", "type": "one", "text": "Don't you agree that online lessons are better?", "options": ["Yes", "No"]},
    {"id": "0_2", "type": "one", "text": "Are your teachers friendly and clear?", "options": ["Yes", "No"]}]}]}
st, r = call("/api/surveys/advice", {"form": form}, None, TOKEN)
check("faulty questions are pointed out", st == 200 and {"0_0", "0_1", "0_2"} <= {x.get("q") for x in r.get("advice") or []}, (st, r))
good = {"title": "Study habits", "sections": [{"title": "Studying", "questions": [
    {"id": "0_0", "type": "one", "text": "How do you mostly travel to class?", "options": ["Walk", "Bus", "Car", "Another way", "I study from home"]}]}]}
st, r = call("/api/surveys/advice", {"form": good}, None, TOKEN)
check("a good question gets no complaint", st == 200 and not [x for x in r.get("advice") or [] if x.get("q") == "0_0"], (st, r))
st, r = call("/api/surveys/advice", {"guide": ["Do you like your job?", "Tell me about a normal day at work."]}, None, TOKEN)
check("a closed interview question is pointed out", st == 200 and bool(r.get("advice")), (st, r))
st, r = call("/api/surveys/advice", {"guide": ["Do you like your job and your manager?", "Tell me about your work and your family.", "Is there a difference between day and night shifts?"]}, None, TOKEN)
k = [(x.get("q"), x.get("kind")) for x in r.get("advice") or []]
check("a yes-or-no interview question about two things is pointed out, an open one and a fixed pair are not", st == 200 and (0, "two things") in k and not [q for q, kind in k if kind == "two things" and q != 0], (st, k))

# ---- 12.0: manual research writing gives up to twenty statements, each with its paper's own sentences (the test copy's
# paper search and Ramz answer with made-up papers for a topic about phones and sleep)
st, r = call("/api/guide/statements", {"topic": "Phone use in bed and sleep quality", "style": "apa", "recent_years": 10, "exclude": []}, None, TOKEN)
got = r.get("statements") or [] if st == 200 else []
print("     statements:", len(got), "of", r.get("asked") if st == 200 else (st, r))
check("a batch gives at most twenty statements and says twenty were asked for", st == 200 and 3 <= len(got) <= 20 and r.get("asked") == 20, (st, r))
check("each statement carries its paper's own sentences, whole, with its paper's title and link", got and all(
    s.get("quote") and all(q[:1].isupper() and q.rstrip()[-1:] in ".!?" for q in s["quote"]) and s["ref"].get("title") and (s["ref"].get("pdf") or s["ref"].get("url")) for s in got), got[:1])
check("each paper's sentence is whole and short enough to show", got and all(isinstance(q, str) and 8 < len(q) <= 600 for s in got for q in s["quote"]), got[:1])
seen = [s["ref"].get("doi") or s["ref"].get("url") for s in got]
st2, r2 = call("/api/guide/statements", {"topic": "Phone use in bed and sleep quality", "style": "apa", "recent_years": 10, "exclude": seen}, None, TOKEN)
again = [s["ref"].get("doi") or s["ref"].get("url") for s in (r2.get("statements") or [])] if st2 == 200 else []
check("another batch never offers a paper offered before", not (set(again) & set(seen)), (st2, again))

# ---- how sure a report is: more and better papers must never be rated lower, and four small ones are never "strong"
paper = lambda n, design, people, answer="yes": {"n": n, "design": design, "people": people, "answer": answer, "read": "paper", "year": 2024, "cited": True}
level = {}
for name, ps in {"4 surveys": [paper(i, "Survey", "60 students") for i in range(1, 5)], "4 reviews of trials": [paper(i, "Meta-analysis", "4,000 people") for i in range(1, 5)]}.items():
    st, r = call("/api/research/sure", {"question": "Does practice testing improve exam marks?", "papers": ps, "stats": {}}, None, TOKEN)
    level[name] = ((r.get("sure") or {}).get("level") if st == 200 else (st, r))
print("     levels:", level)
check("four small surveys are weak evidence that something works", level["4 surveys"] in ("none", "low"), level)
check("four reviews of many trials that agree are strong", level["4 reviews of trials"] == "high", level)
st, r = call("/api/research/sure", {"question": "Does practice testing improve exam marks?", "papers": [paper(i, "", "60 students") for i in range(1, 5)], "stats": {}}, None, TOKEN)
check("papers that don't say how they were done: weak, and nothing is said of what they did", st == 200 and r["sure"]["level"] in ("none", "low") and "asked or watched" not in json.dumps(r["sure"]), r)
st, r = call("/api/research/sure", {"question": "x", "papers": []}, None, TOKEN)
check("no papers: a plain sentence", st == 422 and bool(r.get("error")), (st, r))

print(f"\n{OK} passed, {BAD} failed")
sys.exit(1 if BAD else 0)
