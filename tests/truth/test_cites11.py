"""Citations, references and papers: made-up and wrong references, retractions, and lists in the app's own languages.
The publishers' records here are made up in the registries' own shape: no network. Run: python tests/truth/test_cites11.py"""
from kit import end, ok, says, tool
import citecheck66 as C
import valid65 as V


def pairs(text, style="apa"):
    body, refs = C.split_writing(text)
    rs = [C.read_reference(r, i) for i, r in enumerate(refs)]
    C.fill_repeated_authors(rs)
    cs = C.match(C.find_citations(body, C.is_numbered(rs)), rs, style)
    return {c["text"]: c.get("ref") for c in cs}, rs


tool("Citations: matched to the list")
EN = """Sleep matters (Osei & Mensah, 2021). Others disagree (Brown et al., 2019; Lee, 2020). Van den Berg (2017) agreed, and so did O'Neil (2016).

References
Brown, T., Green, P., & White, R. (2019). Sleep and grades. Journal of Sleep, 8(2), 100-120.
Lee, J. (2021). Light. Sleep, 44(3), 1-9.
O'Neil, C. (2016). Rest. Sleep, 39, 1-5.
Osei, A., & Mensah, K. (2021). Sleep in cities. Sleep Health, 3(1), 1-9.
Van den Berg, J. (2017). Dutch sleep. Sleep, 40, 1-10."""
m, rs = pairs(EN)
ok(m.get("(Osei & Mensah, 2021)") == 4 and m.get("(Brown et al., 2019)") == 1, "a citation finds its entry", m)
ok(m.get("(Lee, 2020)", 0) is None, "a citation with another year than its entry is not matched", m)
ok(any("Berg (2017)" in k and v == 5 for k, v in m.items()), "a sentence that begins 'Van den Berg (2017)' finds van den Berg", m)
LANG = {"Spanish": ("El sueño importa (García y López, 2021). Según Pérez (2019), es clave (Ruiz et al., 2020).\n\nReferencias\n"
                    "García, L., y López, M. (2021). El sueño. Revista, 3(1), 1-9.\nPérez, J. (2019). Dormir. Revista, 1, 1-2.\nRuiz, A., Sol, B., y Paz, C. (2020). Notas. Revista, 2, 3-4.", 3),
        "French": ("Le sommeil compte (Dupont et Martin, 2021). Selon Petit (2019), il est vital.\n\nBibliographie\n"
                   "Dupont, L., et Martin, M. (2021). Le sommeil. Revue, 3(1), 1-9.\nPetit, J. (2019). Dormir. Revue, 1, 1-2.", 2),
        "Portuguese": ("O sono importa (Silva e Souza, 2021). Segundo Costa (2019), é vital.\n\nReferências\n"
                       "Costa, J. (2019). Dormir. Revista, 1, 1-2.\nSilva, L., e Souza, M. (2021). O sono. Revista, 3(1), 1-9.", 2),
        "Arabic": ("النوم مهم (Osei & Mensah, 2021).\n\nالمراجع\nOsei, A., & Mensah, K. (2021). Sleep. Sleep Health, 3(1), 1-9.", 1),
        "Chinese": ("睡眠很重要 (Osei & Mensah, 2021)。\n\n参考文献\nOsei, A., & Mensah, K. (2021). Sleep. Sleep Health, 3(1), 1-9.", 1),
        "Hindi": ("नींद ज़रूरी है (Osei & Mensah, 2021)।\n\nसंदर्भ\nOsei, A., & Mensah, K. (2021). Sleep. Sleep Health, 3(1), 1-9.", 1)}
for lang, (text, n) in LANG.items():
    m, rs = pairs(text)
    ok(len(rs) == n and len(m) == n and all(m.values()), "a list headed in %s is read, and its citations matched" % lang, "%d entries read, matched: %s" % (len(rs), m))

tool("Citations: names in every alphabet, old works, dates and places")


def refs_of(text, style="apa"):
    body, refs = C.split_writing(text)
    rs = [C.read_reference(r, i) for i, r in enumerate(refs)]
    try:
        found = C.find_citations(body, C.is_numbered(rs), None, rs)
    except TypeError:                                   # (the version before this one reads no list here)
        found = C.find_citations(body, C.is_numbered(rs))
    return [(c["text"], c.get("ref"), bool(c.get("maybe"))) for c in C.match(found, rs, style)], rs


AR = """النوم مهم للطلاب (أحمد ومحمد، ٢٠٢١). ويرى حسن (2019) أن السهر ضار، وأيده آخرون (علي وآخرون، 2020؛ سالم، 2018).

المراجع
أحمد، س.، ومحمد، ك. (2021). النوم والدراسة. مجلة التربية، 3(1)، 1-9.
حسن، ع. (2019). السهر وأثره. مجلة الصحة، 2(2)، 10-20.
علي، م.، وسعيد، ن.، وخالد، ر. (2020). عادات النوم. مجلة التربية، 4(1)، 30-40."""
got, rs = refs_of(AR)
ok([r for _t, r, _m in got] == [1, 2, 3, None], "Arabic authors: four citations, three with an entry and one without", got)
ZH = """睡眠对学生很重要（张伟、李娜，2021）。根据王芳（2019）的研究，熬夜有害（陈明等，2020；刘洋，2018）。

参考文献
陈明、赵静、孙丽（2020）。睡眠习惯。心理学报，4（1），30-40。
王芳（2019）。熬夜的影响。健康杂志，2（2），10-20。
张伟、李娜（2021）。睡眠与学习。教育研究，3（1），1-9。"""
got, rs = refs_of(ZH)
ok(sorted((r or 0) for _t, r, _m in got) == [0, 1, 2, 3], "Chinese authors, Chinese brackets: four citations, three with an entry", got)
ZN = """睡眠对学生很重要[1]。熬夜有害[2-3]。

参考文献
[1] 张伟, 李娜. 睡眠与学习[J]. 教育研究, 2021, 3(1): 1-9.
[2] 王芳. 熬夜的影响[J]. 健康杂志, 2019, 2(2): 10-20.
[3] 陈明, 赵静. 睡眠习惯[M]. 北京: 教育出版社, 2020."""
got, rs = refs_of(ZN)
ok([r for _t, r, _m in got] == [1, 2, 3] and [r["year"] for r in rs] == [2021, 2019, 2020], "a numbered Chinese list (GB/T 7714)", (got, [r["year"] for r in rs]))
HI = """नींद छात्रों के लिए ज़रूरी है (शर्मा और वर्मा, 2021)। गुप्ता (2019) के अनुसार देर तक जागना हानिकारक है (सिंह एवं अन्य, 2020)।

संदर्भ सूची
गुप्ता, अ. (2019). देर रात जागना. स्वास्थ्य पत्रिका, 2(2), 10-20.
शर्मा, र., और वर्मा, स. (2021). नींद और पढ़ाई. शिक्षा पत्रिका, 3(1), 1-9.
सिंह, म., यादव, क., और जोशी, प. (2020). नींद की आदतें. शिक्षा पत्रिका, 4(1), 30-40."""
got, rs = refs_of(HI)
ok(sorted(r or 0 for _t, r, _m in got) == [1, 2, 3], "Hindi authors", got)
ES = """El sueño importa (Núñez et al., 2021; Ortega y otros, 2018). Ángeles y Muñoz (2020) coinciden; véase también (Gómez, s.f.). Como señala Ibáñez (2017), citado en Pérez (2019), es clave.

REFERENCIAS BIBLIOGRÁFICAS
Ángeles, L., y Muñoz, M. (2020). El sueño. Revista, 3(1), 1-9.
Gómez, P. (s.f.). Dormir. Editorial Sol.
Núñez, A., Sol, B., y Paz, C. (2021). Notas. Revista, 2, 3-4.
Ortega, A., Sol, B., y Paz, C. (2018). Notas. Revista, 2, 3-4.
Pérez, J. (2019). Dormir. Revista, 1, 1-2."""
got, rs = refs_of(ES)
ok([r for t, r, _m in got if "Ib" not in t] == [3, 4, 1, 2, 5], "Spanish: 'y otros', s.f., accents and capitals", got)
EN2 = """Dewey (1897) began it, and Darwin (1859) before him. The survey (May 2020) covered a school in Lima (2021). Çelik and Ødegård (2016) agreed (Ångström, 2015).

References
Ångström, L. (2015). Light. Sleep, 1, 1-2.
Çelik, A., & Ødegård, B. (2016). Rest. Sleep, 1, 1-2.
Dewey, J. (1897). My pedagogic creed. School Journal, 54, 77-80."""
got, rs = refs_of(EN2)
ok(("Dewey (1897)", 3, False) in got, "a work of 1897 is a citation too", got)
ok(any(t == "Darwin (1859)" and r is None for t, r, _m in got), "an old work missing from the list is said", got)
ok(not any("May" in t for t, _r, _m in got), "'(May 2020)' is a date, not an author", got)
ok(not any("Lima" in t and not m for t, _r, m in got), "'a school in Lima (2021)' is not called a missing source for sure", got)
ok(sum(1 for t, r, _m in got if r in (1, 2)) == 2, "names that begin with Ç, Ø or Å", got)

tool("References: against the publisher's record")
REC = {"title": "Sleep duration and school grades: a cohort study", "year": 2019, "journal": "Journal of Sleep Research", "volume": "28", "issue": "4",
       "first_page": "512", "last_page": "520", "first_surname": "Brown", "type": "journal-article", "authors": ["Brown, T."]}
GOOD = "Brown, T. (2019). Sleep duration and school grades: A cohort study. Journal of Sleep Research, 28(4), 512–520."
cmp_ = lambda t: C.compare(C.read_reference(t, 0), REC)
ok(cmp_(GOOD) == [], "a right entry has nothing said of it", cmp_(GOOD))
for what, t in (("year", GOOD.replace("2019", "2017")), ("journal", GOOD.replace("Journal of Sleep Research", "Annals of Botany")), ("volume", GOOD.replace("28(4)", "82(4)")),
                ("pages", GOOD.replace("512–520", "12–20")), ("first author", GOOD.replace("Brown", "Green"))):
    ok(len(cmp_(t)) == 1, "a wrong %s is said" % what, cmp_(t))

tool("Papers: what may not be cited")


def record(title, **k):
    return dict({"title": [title], "issued": {"date-parts": [[2019]]}, "type": "journal-article", "container-title": ["Sleep"], "author": [{"family": "Osei", "given": "A."}]}, **k)


RECORDS = {"10.1/ok": record("Sleep and grades in students"), "10.1/gone": record("Blue light and dreams", **{"updated-by": [{"type": "retraction"}]}),
           "10.1/worry": record("Naps cure colds", **{"updated-by": [{"type": "expression_of_concern"}]}), "10.1/other": record("Fish farming in cold lakes")}


def get(url, params):
    if "openalex.org" in url:
        return 200, {"results": [{"doi": "https://doi.org/10.1/oa", "is_retracted": True}]}
    if url.startswith("https://api.crossref.org/works/"):
        d = url.rsplit("works/", 1)[1]
        return (200, {"message": RECORDS[d]}) if d in RECORDS else (404, None)
    return 404, {"responseCode": 100}


def P(title, doi, **k):
    return dict({"title": title, "doi": doi, "year": 2019, "venue": "Sleep", "authors": ["Osei, A."], "kind": "article"}, **k)


papers = [P("Sleep and grades in students", "10.1/ok"), P("Blue light and dreams", "10.1/gone"), P("Naps cure colds", "10.1/worry"), P("Rest at work", "10.1/other"),
          P("A paper nobody wrote", "10.1/none"), P("Night shifts", "10.1/oa"), P("Loose notes", None, venue=None), P("From the future", None, year=2031)]
kept, st = V.registry_check(papers, get, 2026)
names = [p["title"] for p in kept]
ok("Sleep and grades in students" in names, "a sound paper is kept")
for t, why in (("Blue light and dreams", "a retracted paper (its publisher's record)"), ("Night shifts", "a retracted paper (the index's record)"),
               ("Naps cure colds", "a paper under an expression of concern"), ("Rest at work", "a paper whose DOI belongs to another paper"),
               ("A paper nobody wrote", "a paper whose DOI does not exist"), ("Loose notes", "a paper with no DOI and no publisher"), ("From the future", "a paper from a year still to come")):
    ok(t not in names, "left out: " + why, names)

tool("Papers: how strong the evidence is")


def paper(design, people, n=1, cited=True, answer="yes", **k):
    return dict({"n": n, "title": "T%d" % n, "design": design, "people": people, "cited": cited, "answer": answer, "year": 2022, "kind": "article", "read": "paper"}, **k)


def level(papers, q="Does mindfulness reduce burnout among nurses?"):
    import sure11
    return sure11.research(q, papers, {"registry": {}, "second": 3, "second_missing": 0}, 2026)


def order():
    trials = level([paper("Randomised trial", "240 nurses", 1), paper("Meta-analysis", "24 studies", 2), paper("Randomised trial", "310 nurses", 3)])
    surveys = level([paper("Survey", "80 nurses", 1), paper("Cross-sectional study", "120 nurses", 2)])
    single = level([paper("Case study", "1 participants", 1)])
    rank = {"high": 3, "fair": 2, "low": 1, "none": 0}
    return rank[trials["level"]] > rank[surveys["level"]] >= rank[single["level"]] and single["level"] in ("low", "none"), [x["level"] for x in (trials, surveys, single)]


def conflict():
    same = level([paper("Randomised trial", "240 nurses", i) for i in (1, 2, 3, 4)])
    split = level([paper("Randomised trial", "240 nurses", i, answer=a) for i, a in ((1, "yes"), (2, "no"), (3, "yes"), (4, "no"))])
    return same["level"] != split["level"] and any("disagree" in w for w in split["why"]), (same, split)


def thin():
    s = level([paper("Randomised trial", "18 nurses", 1), paper("Randomised trial", "22 nurses", 2)])
    return s["level"] in ("low", "none") and any("few people" in w.lower() for w in s["why"]), s


says("trials and a review of trials are told apart from two small surveys and a case study", order)
says("papers that disagree make an answer less sure, and it says so", conflict)
says("two trials of about twenty people are not strong evidence", thin)
end()
