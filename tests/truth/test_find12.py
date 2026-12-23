"""12: a long student title finds its papers. Made-up paper indexes that answer as the real ones do (Europe PMC and OpenAlex want
every word of a search; Semantic Scholar takes any word), the server's own functions run as they are (slice_app.py), no network,
no AI. The titles are made up in the way students write them. Run: python tests/truth/test_find12.py"""
import re
import time as _time
import types

from kit import end, ok, tool
from slice_app import part

TITLE = ("The agreement between using BIA and deuterium dilution technique to assess the body composition of the second year "
         "nutrition students in the college of health Nalerigu.")
SMALL = set("a an and the of in on at to for from by with among between using use than as or into".split())
n = [0]


def doc(title, abstract):
    n[0] += 1
    i = n[0]
    return {"title": title, "abstract": abstract, "abstract_full": abstract, "year": 2021, "kind": "article", "authors": ["Osei, A.", "Lee, J."],
            "venue": "Journal of Made-up Studies", "doi": "10.9/%d" % i, "pdf": "https://example.org/%d.pdf" % i,
            "url": "https://doi.org/10.9/%d" % i, "landing": None, "found_in": "", "cites": 3, "biblio": {}, "preprint": False}


# what each title's papers are, and the papers that share a word with it but are about something else
FIELDS = {
    TITLE: ([doc("Agreement between bioelectrical impedance analysis and deuterium dilution for body composition in adolescents",
                 "We compared BIA with the deuterium dilution technique for fat-free mass and body composition in 120 adolescents."),
             doc("Validation of bioelectrical impedance against deuterium dilution in school children",
                 "Total body water by deuterium dilution was the reference; bioelectrical impedance overestimated fat mass. Body composition differed by sex."),
             doc("Body composition of university students measured by bioelectrical impedance analysis",
                 "Body composition of 300 university students was measured with BIA. Fat mass was higher in women.")],
            [doc("Deuterium dilution as a tracer of groundwater recharge", "Deuterium dilution in groundwater was used to trace recharge in two basins."),
             doc("Body composition of dairy cattle on two diets", "Body composition of cattle was measured at slaughter after two diets."),
             doc("Impedance analysis of lithium battery cells", "Electrochemical impedance analysis of battery cells at three temperatures.")]),
    "The effect of social media use on the academic performance of senior high school students in the Tamale Metropolis":
        ([doc("Social media use and academic performance of secondary school students", "Time on social media was linked to lower academic performance in 600 students.")],
         [doc("Social media marketing for small firms", "Small firms used social media marketing to reach customers."),
          doc("Sleep and academic performance", "Sleep was linked to academic performance in 400 pupils.")]),
    "The impact of credit risk management on the financial performance of rural banks in Ghana":
        ([doc("Credit risk management and financial performance of rural and community banks", "Credit risk management practices improved financial performance of rural banks.")],
         [doc("Credit risk in mortgage markets", "Credit risk of mortgages rose after the crisis."),
          doc("Financial performance of football clubs", "The financial performance of 40 football clubs was compared.")]),
    "Climate change adaptation strategies among smallholder maize farmers in the Upper East Region":
        ([doc("Climate change adaptation strategies of smallholder maize farmers", "Maize farmers used drought-tolerant seed and changed planting dates to adapt to climate change.")],
         [doc("Climate change and coral reefs", "Coral reefs bleached under climate change.")]),
    "Assessment of hand hygiene compliance among nurses at the Tamale Teaching Hospital":
        ([doc("Hand hygiene compliance among nurses in a teaching hospital", "Hand hygiene compliance of nurses was observed on four wards.")],
         [doc("Oral hygiene of nursing home residents", "Oral hygiene was poor in nursing home residents.")]),
    "Effect of oil price volatility on stock market returns in sub-Saharan Africa":
        ([doc("Oil price volatility and stock market returns in emerging markets", "Oil price volatility lowered stock market returns in 12 markets.")],
         [doc("Oil spills and fish stocks", "Oil spills reduced fish stocks in the delta.")]),
    "Factors influencing the utilization of antenatal care services among pregnant women in the Kumbungu District":
        ([doc("Utilization of antenatal care services among pregnant women in rural districts", "Distance and cost limited antenatal care use among pregnant women.")],
         [doc("Antenatal care of dairy goats", "Antenatal care practices for goats were described.")]),
    "Knowledge, attitudes and practices of breast self-examination among women of reproductive age in the Bolgatanga Municipality":
        ([doc("Knowledge and practice of breast self-examination among women", "Few women practised breast self-examination monthly; knowledge was low.")],
         [doc("Knowledge and attitudes towards vaccines among women", "Women's knowledge and attitudes towards vaccines were surveyed.")]),
    "The Effect Of Motivation On Employee Performance In The Ghana Education Service":
        ([doc("Motivation and employee performance in public service", "Motivation of employees raised their performance in the public service.")],
         [doc("Motivation of athletes before competition", "Athletes' motivation rose before competition.")]),
    "Influence of parental involvement on reading achievement of primary school pupils":
        ([doc("Parental involvement and children's reading achievement", "Parental involvement at home raised reading achievement of primary pupils.")],
         [doc("Parental leave policies in Europe", "Parental leave policies differed across 20 countries.")]),
}
PLACE = doc("Body composition by deuterium dilution and bioelectrical impedance among women in Ghana",
            "Bioelectrical impedance was compared with deuterium dilution for body composition of 90 women in Ghana.")
DOCS = [d for on, off in FIELDS.values() for d in on + off] + [PLACE]
ON = {d["doi"] for on, _off in FIELDS.values() for d in on} | {PLACE["doi"]}


def words(t):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9\-]{2,}", str(t).lower()) if w not in SMALL]


def has(text, w):
    w = w[:6] if len(w) > 6 else (w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return re.search(r"(?<![a-z0-9])" + re.escape(w), text) is not None


CALLS = []


def index(name, every_word, refuse=0):
    """A made-up index: every_word wants every word of the search in a paper (Europe PMC, OpenAlex); otherwise any word
    counts, half of them (Semantic Scholar, which ranks by how many). refuse: how many of its first answers are 'too many requests'."""
    state = {"left": refuse}

    def ask(query, k, since=None, kinds=None, until=None):
        CALLS.append((name, query))
        if state["left"]:
            state["left"] -= 1
            return [], name + " HTTP 429"
        q = words(query)
        out = []
        for d in DOCS:
            text = (d["title"] + " " + d["abstract"]).lower()
            hits = sum(1 for w in q if has(text, w))
            if q and (hits == len(q) if every_word else 2 * hits >= len(q)):
                out.append((-hits, d["doi"], dict(d, found_in=name)))
        out.sort(key=lambda x: x[:2])
        got = [x[2] for x in out[: max(k * 3, 15)]]
        return got, (None if got else name + " found no open papers with a PDF")
    return ask


def server(oa_refuse=0, s2_refuse=0, pmc_refuse=0, s2=True):
    return part("search_papers", "paper_topic_search", "_v75_queries", "_v75_levels", "_prop_find", "_search_topic",
                _openalex_papers=index("OpenAlex", True, oa_refuse),
                _s2_papers=index("Semantic Scholar", False, s2_refuse) if s2 else (lambda *a, **k: ([], "Semantic Scholar was busy (one request a second), so the other sources were used")),
                _epmc_papers=index("Europe PMC", True, pmc_refuse), _english_words=lambda q: "",
                _v65_registry=lambda papers, budget=8: (papers, {"asked": 1}), _pdf_alive=lambda url: True,
                time=types.SimpleNamespace(sleep=lambda s: None, time=_time.time))


def look(A, q, **kw):
    st = {}
    ps, why = A.search_papers(q, 10, None, False, None, st, **kw)
    return ps, why, st


tool("12: the title in the picture finds its papers")
CALLS.clear()
old = index("Europe PMC", True)(TITLE, 10)
ok(old[0] == [], "before: Europe PMC asked for every word of the title finds nothing (the cause)", old)
A = server(oa_refuse=99, s2=False)              # as in the log: OpenAlex refused, Semantic Scholar busy, Europe PMC answered
got, why, st = look(A, A._search_topic(TITLE))
ok(len(got) >= 2 and all(p["doi"] in ON for p in got), "now: Europe PMC alone finds papers on BIA, deuterium dilution and body composition",
   [p["title"] for p in got])
ok("bioelectrical impedance" in (st.get("query") or ""), "BIA is searched spelled out", st.get("query"))
ok(not re.search(r"\b(?:agreement|assess|second|year|college|nalerigu)\b", st.get("query") or ""), "study words, year of study and setting are not searched", st.get("query"))
A = server()
got, why, st = look(A, A._search_topic(TITLE))
ok(got and all(p["doi"] in ON for p in got), "with every index answering, no paper on another subject comes in (groundwater, cattle, batteries)",
   [p["title"] for p in got])

tool("12: the background's searches, from the world to the place")
lv = A._v75_levels("College of Health, Nalerigu", "Ghana", "", "")
import proposal as P
wide = A._search_topic(P.wide_topic({"title": TITLE, "setting": "College of Health, Nalerigu", "country": "Ghana"})) or TITLE
qs = A._v75_queries(wide, TITLE, lv)
ok(all(len(q) == 3 for q in qs) and any(q[2] == "Ghana" for q in qs), "each level's place is kept apart, so every wording keeps it", qs)


def find_raw(text, k, topic=True, keep=""):
    return (A.paper_topic_search if topic else A.search_papers)(text, max_results=k, keep=keep)


found, diag = A._prop_find(find_raw, qs, 8)
ok(len(found) >= 3, "the background finds papers", [p["title"] for p in found])
ok(all(p["doi"] in ON for p in found), "and none on another subject", [p["title"] for p in found if p["doi"] not in ON])
ghana = A.search_papers(wide, 8, check_links=False, keep="Ghana")[0]
ok(ghana and ghana[0]["doi"] == PLACE["doi"] and all(p["doi"] in ON for p in ghana), "the Ghana search finds the paper done in Ghana first, and nothing off the subject",
   [p["title"] for p in ghana])

tool("12: titles from other fields")
for title, (on, off) in FIELDS.items():
    if title == TITLE:
        continue
    A = server()
    got, why, st = look(A, A._search_topic(title))
    good = {d["doi"] for d in on}
    ok(any(p["doi"] in good for p in got) and not any(p["doi"] in {d["doi"] for d in off} for p in got),
       "%s: its papers, and none on another subject" % title[:60], [p["title"] for p in got])

tool("12: a short search is searched as it is")
A = server()
CALLS.clear()
got, why, st = look(A, "hand hygiene compliance")
ok(st.get("query") == "hand hygiene compliance" and got, "a short search goes to the indexes in its own words", st.get("query"))

tool("12: when the indexes refuse")
A = server(oa_refuse=99, s2_refuse=99, pmc_refuse=99)
got, why, st = look(A, A._search_topic(TITLE))
ok(not got and "too many requests" in (why or ""), "every index refused: the reason says the search was refused, not that there are no papers", why)
import find12
ok(find12.busy(why), "and the writer is told the search is busy (find12.busy)", why)
found, diag = A._prop_find(lambda t, k, topic=True, keep="": A.search_papers(t, max_results=k, keep=keep, check_links=False), [(A._search_topic(TITLE), False), ("body composition", False)], 6)
ok(not found and find12.busy(diag), "a part's searches all refused: the part says busy", diag)
A = server(oa_refuse=1, s2_refuse=1, pmc_refuse=1)
got, why, st = look(A, A._search_topic(TITLE))
ok(got and all(p["doi"] in ON for p in got), "refused once, then answered: the search is asked again after a pause and finds the papers", why)
A = server(s2=True)
got, why, st = look(A, "unicorn horn regrowth in tortoises")
ok(not got and not find12.busy(why), "every index answered and none has papers: it is said as no papers, not busy", why)

tool("12: an index that refuses is asked once more")
seq = []


class R:
    def __init__(self, code, after=None):
        self.status_code, self.headers = code, ({"Retry-After": after} if after else {})


def fake_get(answers):
    def get(url, params=None, headers=None, timeout=None):
        seq.append(url)
        return answers.pop(0)
    return types.SimpleNamespace(get=get)


G = part("_index_get", requests=fake_get([R(429, "2"), R(200)]), time=types.SimpleNamespace(sleep=lambda s: None, time=_time.time))
r = G._index_get("OpenAlex", "https://api.openalex.org/works", {})
ok(r.status_code == 200 and len(seq) == 2, "a 429 is asked once more and the answer used", [r.status_code, len(seq)])
seq.clear()
G = part("_index_get", requests=fake_get([R(503), R(503), R(200)]), time=types.SimpleNamespace(sleep=lambda s: None, time=_time.time))
r = G._index_get("Europe PMC", "https://www.ebi.ac.uk/europepmc/webservices/rest/search", {})
ok(r.status_code == 503 and len(seq) == 2, "only once: a second refusal is the answer", [r.status_code, len(seq)])

end()
