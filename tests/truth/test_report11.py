"""The final report's own checks, and the check of statistics in a person's writing. Run: python tests/truth/test_report11.py"""
from kit import end, ok, tool
import correct75 as CO
import finish75 as F
import stats66 as S

tool("Final report: parts that don't agree")
sec = lambda t: [{"number": "3.4", "heading": "Sample size", "text": t}]
PLAN = {"title": "Sleep and grades", "specific": ["To find how long students sleep"], "design": "quantitative"}
RES = {"n": 180, "title": "Sleep and grades", "objectives": ["To find how long students sleep"], "kind": "quant"}
for t, want in (("The sample size was 200.", 200), ("A sample size of 1,200 was used.", 1200), ("The study used 384 respondents as its sample.", 384), ("n = 150 students were chosen.", 150)):
    ok(F.planned_n(sec(t)) == want, "reads the planned sample: " + t, F.planned_n(sec(t)))
c = F.consistency(PLAN, sec("The sample size was 200."), RES)
ok(any("90.0%" in x for x in c), "180 answers of 200 planned: says the response rate, 90.0%", c)
ok(F.consistency(PLAN, sec("The sample size was 180."), RES) == [], "nothing said when all agree")
ok(any("title" in x for x in F.consistency(dict(PLAN, title="Sleep and health"), sec("The sample size was 180."), RES)), "two different titles are said")
ok(any("objectives" in x for x in F.consistency(PLAN, sec("The sample size was 180."), dict(RES, objectives=["To find something else"]))), "objectives that changed are said")
ok(any("qualitative" in x for x in F.consistency(dict(PLAN, design="qualitative"), sec("The sample size was 180."), RES)), "a design that does not fit the results is said")
ok(bool(F.figures_ok("In all, 62.5% slept under six hours.", "62.5% of 180")), "a figure that is in the results is allowed")
ok(not F.figures_ok("In all, 71% slept under six hours.", "62.5% of 180"), "a figure that is not in the results is refused in the abstract")

tool("Statistics in a person's writing")
said = lambda s: S.problems(s)
WRONG = ["The groups differed, t(48) = 2.10, p = .001.", "There was a link, χ²(1) = 3.84, p = .50.", "The model was significant, F(2, 57) = 1.10, p = .01.", "The correlation was r(98) = 1.20, p < .001.",
         "Of the 40 students, 12 (45%) smoked.", "The odds were higher, OR = 2.10 (95% CI 2.50 to 3.90).", "The mean score on the 5-point scale was 5.8.",
         "The mean rating of the 25 students on one item scored in whole numbers from 1 to 5 was 3.47 (N = 25)."]
RIGHT = ["The groups differed, t(48) = 2.10, p = .041.", "There was a link, χ²(1) = 3.84, p = .05.", "Of the 40 students, 18 (45%) smoked.", "The odds were higher, OR = 2.10 (95% CI 1.50 to 2.94), p < .001.",
         "The mean score on the 5-point scale was 3.8.", "The mean rating of the 25 students on one item scored in whole numbers from 1 to 5 was 3.48 (N = 25)."]
for s in WRONG:
    ok(bool(said(s)), "caught: " + s, "nothing said")
for s in RIGHT:
    ok(not said(s), "left alone: " + s, said(s))

tool("Statistics in a person's writing: harder sentences, and other languages' commas")
WRONG2 = ["Students answered one item from 1 to 7 (n = 18, M = 4.35).", "The average for this single-item question, rated on a scale of 1 to 5, was given as mean = 2.31 (N = 19).",
          "The mean rating on the scale from 0 to 4 was 4.6.", "Los grupos difirieron, t(48) = 2,10, p = 0,001.", "Les groupes diffèrent, F(2, 57) = 1,10, p = 0,01.",
          "A correlação foi forte, r(98) = 0,45, p = 0,40."]
RIGHT2 = ["The mean total score on the ten 5-point items was 38.2.", "The mean score on the 10-item, 5-point scale was 38.2.", "Students answered one item from 1 to 7 (n = 18, M = 4.33).",
          "The mean age of those who rated the 5-point scale was 23.4 years.", "The mean score across the 5-point items was 3.47 (N = 25).", "The mean rating of 250 students on one item from 1 to 5 was 3.47 (N = 250).",
          "Los grupos difirieron, t(48) = 2,10, p = 0,041.", "Les groupes ne diffèrent pas, F(2, 57) = 1,10, p = 0,34.", "The mean score of 25 students on the 5-point scale was 3.4 (N = 25).",
          "A total of 1,200 people answered, and 480 (40%) smoked.", "The mean value on the 5-point scale of 1,200 people was 3.4."]
for s in WRONG2:
    ok(bool(said(s)), "caught: " + s, "nothing said")
for s in RIGHT2:
    ok(not said(s), "left alone: " + s, said(s))

tool("Corrections: numbering and the sample")
P = lambda i, t, k="body", ch=3, n=None: {"i": i, "text": t, "kind": k, "chapter": ch, "number": n, "named": True, "level": 2}
heads = [P(0, "3.1 Design", "head", 3, "3.1"), P(1, "3.3 Sample", "head", 3, "3.3"), P(2, "3.3 Tools", "head", 3, "3.3"), P(3, "4.1 Ethics", "head", 3, "4.1")]
said_ = " | ".join(w for _x, w in CO.numbering_notes(heads))
ok("3.2 is missing" in said_, "a skipped number is said", said_)
ok("used twice" in said_, "a number used twice is said", said_)
ok("stands in chapter three" in said_, "a number of another chapter is said", said_)
for three, four, want in (("The sample size was 200.", "In all, 180 respondents took part.", True), ("The sample size was 180.", "In all, 180 respondents took part.", False),
                          ("A sample size of 1,200 was used.", "In all, 1,200 respondents took part.", False), ("The sample size was 1,200.", "In all, 1,080 respondents took part.", True)):
    r = CO.sample_notes([P(0, three), P(1, four, "body", 4)])
    ok(bool(r) == want and (not want or "90.0%" in r[0][1]), "%s / %s" % (three, four), [x[1] for x in r])
PLANS = [("The study recruited 1 250 students in ten schools.", 1250), ("The sample size was calculated as 384 and raised to 423.", 423), ("A sample comprising 60 teachers will be drawn.", 60),
         ("Data will be analysed at the 5% level.", None), ("The scale has 20 items scored from 1 to 5.", None), ("Of 2,400 students in the school, 331 were selected.", 331), ("n = 96", 96)]
try:
    from power11 import planned
except ImportError:                                     # (the version before: the reading it had)
    def planned(t):
        m = CO._PLAN_N.search(t)
        return int(m.group(1)) if m else None
for t, want in PLANS:
    ok(planned(t) == want, "planned: " + t, planned(t))
for w in ("References", "Referencias", "Bibliographie", "Références", "Referências", "المراجع", "参考文献", "संदर्भ"):
    ok(bool(CO._REFS_RX.match(w)), "the reference list is known by its heading: " + w)
end()
