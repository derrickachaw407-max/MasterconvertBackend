"""Ask a research question, end to end, with made-up paper indexes: which papers are read, for whom, and how sure the answer is said to
be. The server's own functions are run as they are (slice_app.py); no network, no AI. Run: python tests/truth/test_research11.py"""
import json
import re
import unicodedata

from kit import end, ok, tool
from slice_app import part

NO = "https://example.org/%d.pdf"


def doc(i, title, abstract, year=2020, kind="article", authors=("Osei, A.", "Lee, J.")):
    return {"title": title, "abstract": abstract, "abstract_full": abstract, "year": year, "kind": kind, "authors": list(authors), "venue": "Journal of Rest", "doi": "10.1/%d" % i,
            "pdf": NO % i, "url": "https://doi.org/10.1/%d" % i, "landing": None, "found_in": "OpenAlex", "cites": 5, "biblio": {}, "preprint": False}


PAD = " The study was approved by a review board. We describe what was done and what was found in the sections below."
DOCS = [doc(i, "Sleep duration and exam grades of university students in city %d" % i,
            "We ran a randomised controlled trial with %d university students. Longer sleep duration raised exam grades in the students who slept more. "
            "Grades rose by four points on average." % (120 + 10 * i) + PAD) for i in range(1, 9)]
DOCS += [doc(20 + i, "University housing prices, part %d" % i, "University towns have high rents. We looked at housing and rents in ten towns. Rents rose in every town that we looked at." + PAD) for i in range(10)]
DOCS += [doc(40 + i, "Diseño de puentes, parte %d" % i, "Se estudió la resistencia de los puentes de acero. Los puentes resistieron más peso con vigas dobles. Se probaron diez puentes." + PAD) for i in range(4)]
DOCS += [doc(50 + i, "El sueño y las calificaciones de estudiantes universitarios, estudio %d" % i,
             "Se encuestó a 300 estudiantes universitarios. La duración del sueño se relacionó con las calificaciones. Los estudiantes que durmieron más obtuvieron mejores calificaciones." + PAD) for i in range(2)]


def words(t):
    return set(re.findall(r"[^\W\d_]{3,}", unicodedata.normalize("NFC", str(t).lower())))


def index(found_in):
    def ask(query, n, since=None, kinds=None, until=None):
        q = words(query)
        stem = lambda w: w[:-1] if len(w) > 4 and w.endswith("s") else w
        q = {stem(w) for w in q}
        scored = []
        for k, d in enumerate(DOCS):
            hit = len(q & {stem(w) for w in words(d["title"] + " " + d["abstract"])})
            if hit:
                scored.append((-hit, k))
        return [dict(DOCS[k], found_in=found_in) for _s, k in sorted(scored)[:n]], None
    return ask


def down(query, n, since=None, kinds=None, until=None):
    return [], "Semantic Scholar HTTP 429"


def run(question, english="", s2=None):
    A = part("search_papers", "_rs_pick", "_paper_terms", "_search_topic", "_openalex_papers", _openalex_papers=index("OpenAlex"), _s2_papers=s2 or index("Semantic Scholar"),
             _epmc_papers=index("Europe PMC"), _v65_registry=lambda papers, budget=8: (papers, {"asked": 1}))
    stats, kinds = {}, ["article", "review"]
    terms = A._paper_terms(question)
    query = " ".join(terms[:8]) if len(terms) >= 2 else A._search_topic(question)
    more = {}
    if english and "also" in A.search_papers.__code__.co_varnames:
        more = {"also": english}
    found, _why = A.search_papers(query, 24, None, False, kinds, stats, **more)
    picked = A._rs_pick(found, [], (question + " " + english).strip() if more else question, kinds, None, None, counts=stats.setdefault("pick", {}))
    return picked, stats


tool("Ask a research question: the right papers are read")
right = lambda ps: sum(1 for p in ps if "grades" in p["title"] or "calificaciones" in p["title"])
EN = "Does sleep duration affect exam grades among university students?"
got, stats = run(EN)
ok(right(got) >= 8, "an English question reads the papers about it", [p["title"] for p in got])
ok(right(got) == len(got), "none of the papers read is about something else (university housing)", [p["title"] for p in got])
again, _ = run(EN)
ok([p["doi"] for p in got] == [p["doi"] for p in again], "asked again, the same papers in the same order")
for lang, q in (("Spanish", "¿Cómo influye la duración del sueño en las calificaciones de los estudiantes universitarios?"), ("Arabic", "ما أثر مدة النوم على درجات طلاب الجامعة؟"),
                ("Chinese", "睡眠时间对大学生考试成绩有什么影响？"), ("Hindi", "नींद की अवधि विश्वविद्यालय के छात्रों के अंकों को कैसे बदलती है?")):
    try:
        got, _s = run(q, "sleep duration exam grades university students")
    except Exception as e:
        got = []
    ok(right(got) >= 5 and right(got) == len(got), "the same question in %s reads papers about it" % lang, [p["title"] for p in got])

tool("Ask a research question: how the search is told")
got, stats = run(EN, s2=down)
R = part("_rs_search_record")
rec = R._rs_search_record(stats, got, {"papers": [dict(p, cited=True) for p in got]}, ["article"], None, None, 2026)
line = " ".join(rec["lines"])
ok("Semantic Scholar" in line and ("ot answer" in line or "Not answering" in line), "an index that did not answer is named", line)
ok("read for free" in line, "it says what a search like this leaves out", line)

tool("Ask a research question: how sure the answer is")


def result(papers, evidence):
    B = part("_rs_result", enrich_sources=lambda ps, style: [{"citation_key": "(Osei, %s)" % p.get("year"), "ref_text": p["title"]} for p in ps])
    parts = [("Findings", [{"t": "Longer sleep went with better grades.", "c": [{"p": p["n"], "q": [0], "v": "yes"} for p in papers]}])]
    return B._rs_result(EN, 0, ["article"], papers, parts, evidence, {"second": 1, "second_missing": 0, "registry": {"asked": 1}})


def read(i, text, year=2022):
    return {"n": i, "title": "Study %d" % i, "authors": ["Osei, A."], "year": year, "venue": "J", "kind": "article", "doi": "10.1/%d" % i, "sents": [text, "Grades were four points higher with longer sleep."], "abs_n": 2, "where": ["a", "a"], "read": "paper"}


trials = [read(i, "We ran a randomised controlled trial with %d university students." % (200 + i)) for i in range(1, 5)]
small = [read(i, "We surveyed 14 students at one school with a questionnaire.") for i in range(1, 3)]
r1 = result(trials, {i: ([1], "yes") for i in range(1, 5)})
r2 = result(small, {1: ([1], "yes"), 2: ([1], "no")})
s1, s2 = r1.get("sure") or {}, r2.get("sure") or {}
ok(s1.get("level") == "high", "four agreeing trials with 800 people: strong", s1)
ok(s2.get("level") in ("none", "low"), "two small surveys that disagree: weak or too little to tell", s2)
ok(bool(s1.get("why") and s1.get("checked") and s1.get("unchecked")), "it says why, what was checked and what could not be", s1)
ok(all((p.get("sure") or {}).get("why") for p in r1["papers"]), "each paper says what its kind of study can show", [p.get("sure") for p in r1["papers"]][:1])

tool("Ask a research question: reports made before this version")


class Asked:
    """the request the app sends for an old report"""
    def __init__(self, body):
        self.body = body

    def get_json(self, silent=False):
        return self.body


def again(res, question=EN, **more):
    """what the app keeps of a report, sent back to be rated"""
    ps = [dict({k: p.get(k) for k in ("n", "design", "people", "kind", "answer", "read", "cited", "year")}, **more) for p in res["papers"]]
    st = res.get("stats") or {}
    B = part("research_sure_endpoint", request=Asked({"question": question, "papers": ps, "stats": {"gaps": st.get("gaps"), "second": st.get("second"), "second_missing": st.get("second_missing"), "registry": bool(st.get("registry"))}}), jsonify=lambda d: d)
    try:
        got = B.research_sure_endpoint()
    except Exception as e:
        got = {"error": "%s: %s" % (e.__class__.__name__, e)}
    return got if isinstance(got, dict) else {"error": got}


a1, a2 = again(r1), again(r2)
ok((a1.get("sure") or {}).get("level") == s1.get("level") and s1, "an old report of four trials gets the rating a new one gets", a1)
ok((a2.get("sure") or {}).get("level") == s2.get("level") and s2, "so does one of two small surveys", a2)
ok([p.get("sure") for p in a1.get("papers") or []] == [p.get("sure") for p in r1["papers"]] and a1.get("papers"), "and so does each paper", a1)
told = [{"n": i, "design": None, "people": "", "answer": "yes", "read": "abstract", "cited": True, "year": 2020} for i in range(1, 5)]
a3, a4 = again({"papers": told}), again({"papers": told[:3] + [dict(told[3], design="Survey")]})
ok((a3.get("sure") or {}).get("level") in ("none", "low") and "asked or watched" not in json.dumps(a3), "papers that don't say how they were done: weak, and nothing is claimed of what they did", a3)
ok((a4.get("sure") or {}).get("level") in ("none", "low") and "that say how they were done" in json.dumps(a4), "when one of four says so, only that one is spoken of", a4)
a5 = again({"papers": [dict(t, design="randomised trial", people="300 students") for t in told]})
a6 = again({"papers": [dict(t, design="Randomised trial", people="300 students") for t in told]})
ok(a5 == a6 and "set groups by chance" in json.dumps(a5), "a kind of study written without its capital letter is still known, and rated the same", (a5, a6))
bad = part("research_sure_endpoint", request=Asked({"papers": "x"}), jsonify=lambda d: d)
try:
    r = bad.research_sure_endpoint()
except Exception as e:
    r = e
ok(isinstance(r, tuple) and r[1] == 422, "a request with no papers is turned away, not a crash", r)
end()
