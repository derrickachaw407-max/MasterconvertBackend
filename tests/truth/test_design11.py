"""Survey questions, interview guides, interview quotations and the writing of results, with faults put in on purpose.
Run: python tests/truth/test_design11.py"""
from kit import end, ok, says, tool
import analysis70 as A
import proposal as P
import qual75 as Q
import results70 as R
import survey75 as S

tool("Surveys: questions that spoil answers")


def advice(qs, **k):
    import design11
    form = S.clean_form({"title": "A survey", "consent": k.get("consent", ""), "sections": [{"title": "One", "questions": qs}]})
    return design11.survey_advice(form)


def flagged(kind, q, **k):
    def one():
        a = advice([q], **k)
        return any(x["kind"] == kind for x in a), a
    return one


SC = lambda t: {"type": "scale", "scale": "agreement", "text": t}
OPT = lambda t, *o: {"type": "one", "text": t, "options": list(o)}
says("two things asked at once ('The food is cheap and tasty')", flagged("two things", SC("The food at school is cheap and tasty.")))
says("two things in a question ('How satisfied are you with your pay and hours?')", flagged("two things", OPT("How satisfied are you with your pay and your hours?", "Satisfied", "Not satisfied")))
says("a question that leads ('Don't you agree…')", flagged("leading", OPT("Don't you agree that phones harm sleep?", "Yes", "No")))
says("a loaded word ('How harmful are…')", flagged("leading", OPT("How harmful are energy drinks?", "Very", "A little", "Not at all")))
says("two negatives ('I do not dislike…')", flagged("double negative", SC("I do not dislike studying at night.")))
says("ages that overlap (18-25, 25-30)", flagged("overlap", OPT("How old are you?", "18-25", "25-30", "31 and above")))
says("ages with a gap (18-20, 25-30)", flagged("gap", OPT("How old are you?", "18-20", "25-30", "31 and above")))
says("more good answers than bad ('Excellent, Very good, Good, Poor')", flagged("lopsided", OPT("How is the library?", "Excellent", "Very good", "Good", "Poor")))
says("no way out of a private question (income with no 'Prefer not to say')", flagged("no way out", OPT("What is your monthly income?", "Below 500", "500-999", "1,000 and above")))
says("a question too long to hold in mind", flagged("long", SC("When I think about the many different things that my lecturers ask me to do during the semester, I often feel that the amount of reading that is expected of me in a week is far more than I can finish.")))
says("no consent words before a survey of people", flagged("no consent", SC("I sleep well.")))


def fair():
    a = advice([SC("I sleep well at night."), SC("My lecturers explain things clearly."), OPT("How old are you?", "18-24", "25-29", "30 and above"), OPT("Research and development is my field.", "Yes", "No")],
               consent="You may stop at any time. Your answers are kept private.")
    return a == [], a


says("sound questions have nothing said of them", fair)


def scored():
    form = S.clean_form({"title": "A survey", "sections": [{"title": "One", "questions": [SC("A"), SC("B")]}]})
    for bad in (7, -1, "x", True):
        try:
            S.answer_ok(form, {"q1": bad})
            return False, "took %r as a rating" % bad
        except S.SurveyError:
            pass
    return S.answer_ok(form, {"q1": 3}) == {"q1": 3}, ""


says("an answer that is not on the scale is refused", scored)

tool("Interviews: quotations")
people = [{"code": "P1", "from": "a", "words": 40, "turns": [
    {"who": "i", "text": "How do you find teaching online?"},
    {"who": "p", "text": "I don't think I like teaching online. The network is poor and my students hate the noise. Sometimes it is good when the light is stable."}]}]


def kept(q, code="P1"):
    th, rep = Q.verify({"themes": [{"objective": 1, "theme": "Online teaching", "subthemes": [{"name": "Views", "summary": "s", "quotes": [{"p": code, "q": q}]}]}]}, people, 1, min_words=3)
    return th[0]["subthemes"][0]["quotes"][0]["q"] if th else None


ok(kept("The network is poor and my students hate the noise") is not None, "the participant's own words are kept")
ok(kept("The network is very poor") is None, "words nobody said are refused")
ok(kept("How do you find teaching online") is None, "the interviewer's words are never a participant's")
k = kept("I like teaching online")
ok(k is None or "don" in k, "'I like teaching online', cut from 'I don't think I like teaching online', is not kept as it is", k)
k = kept("ate the noise")
ok(k is None, "a quotation never begins in the middle of a word ('ate the noise' from 'hate the noise')", k)
sub = {"name": "Views", "summary": "s", "quotes": [{"p": "P1", "q": "The network is poor"}, {"p": "P2", "q": "It cuts off all day"}], "n": 2}
for t in ("Most participants found the network poor [[q1]] and unstable [[q2]].", "All participants said so [[q1]] [[q2]].", "The network failed 40% of the time [[q1]] [[q2]].", "The network is poor [[q1]]."):
    ok(Q.fill(t, sub, 12)[0] is None, "refused when 2 of 12 said it: " + t)
ok(Q.fill("Two participants found the network poor [[q1]] or said that it cut off [[q2]].", sub, 12)[0] is not None, "a fair paragraph is kept", Q.fill("Two participants found the network poor [[q1]] or said that it cut off [[q2]].", sub, 12)[1])

tool("Results chapter: words against the figures")
h = ["Do you smoke?", "Sex"]
rows = [["Yes", "Male"]] * 18 + [["No", "Male"]] * 42 + [["Yes", "Female"]] * 12 + [["No", "Female"]] * 28
vs, _l, _c = A.variables(h, rows)
ch = A.build(vs, {"objectives": ["To find how many students smoke"], "title": "Smoking"})
tb = [t for s in ch["sections"] for t in s.get("tables", [])] if isinstance(ch, dict) else []
smoke = next((t for t in tb if any("smoke" in str(v).lower() for v in (t.get("title"), t.get("qs"), t))), None)
ok(smoke is not None, "the table is counted")
no = smoke["no"]
toks, _lines = R.token_list([smoke])
y, n = (next(k for k, f in toks.items() if f["label"] == lab) for lab in ("Yes", "No"))


def fill(text):
    return R.fill(text, [smoke], min_words=5)


good = "As shown in Table %s, most of the students, [[%s]], did not smoke, while [[%s]] of them did smoke." % (no, n, y)
r = fill(good)
ok(r[0] is not None, "a true sentence is kept", r[1])
for t, why in (("As shown in Table %s, most of the students, [[%s]], did smoke cigarettes at the time of the study." % (no, y), "'most' for 30%"),
               ("As shown in Table %s, [[%s]] of the students did smoke cigarettes at the time of the study." % (no, n), "the figure of the other answer"),
               ("As shown in Table %s, 31.5%% of the students smoked, and [[%s]] did not smoke at the time." % (no, n), "a figure of the writer's own")):
    r = fill(t)
    ok(r[0] is None, "refused: " + why, r[0])
ok(R.meaning_ok("This finding may suggest that few students feel pressed to smoke by their friends at school.") is not None, "a careful reading of a finding is kept")
ok(R.meaning_ok("This finding proves that smoking is not a problem among the students of the school.") is None, "'proves' is refused")
end()
