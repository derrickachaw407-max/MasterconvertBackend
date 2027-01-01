"""12.0: the consent form of a proposal's Word file follows the ethics choices answered once on the Research page.
Runs on its own (no server, no database):  python tests/test_ethics12.py     All the data here is made up."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import proposal as P

OK = BAD = 0


def check(name, good, got=""):
    global OK, BAD
    OK, BAD = OK + bool(good), BAD + (not good)
    print(("PASS " if good else "FAIL ") + name + ("" if good else "   got: " + str(got)[:600]))


base = {"title": "Phone use in bed and sleep quality among nursing students", "general": "To assess phone use in bed and sleep quality",
        "population": "nursing students", "instrument": "interview", "design": "qual_phenom", "contact": "ama.test@example.com"}
words = lambda form: " ".join(h + " " + p for h, p in form)
plain = P.consent(P.clean_plan(base))
check("without choices the form is the one it was", [h for h, _ in plain][-1] == "Consent" and "Ethical approval" not in words(plain), plain)
check("choices the app doesn't know are dropped", P.clean_ethics({"who": "aliens", "rec": ["audio", "smell"], "body": " X "}) == {"rec": ["audio"], "body": "X"},
      P.clean_ethics({"who": "aliens", "rec": ["audio", "smell"], "body": " X "}))
f = P.consent(P.clean_plan(dict(base, eth={"who": "adults", "rec": ["audio"], "names": "codes", "appr": "approved", "body": "the college's research ethics committee",
                                          "num": "REC-0001", "keep": "five years", "care": ["sensitive", "own"], "consent": "written"})))
t = words(f)
check("recording: asked, and they may say no and still take part", "audio-recorded" in t and "say no to this and still take part" in t and "recorded: Yes / No" in t, t)
check("names replaced by codes, kept apart", "replaced with a code" in t, t)
check("the approval, its committee and its number", "approved by the college's research ethics committee (approval number REC-0001)" in t, t)
check("how long the data are kept", "kept for five years, then destroyed" in t, t)
check("a sensitive topic: skip any question, where to find support", "personal matters" in t and "support" in t, t)
check("their own students or staff: marks, care or work are not affected", "will not affect" in t, t)
a = words(P.consent(P.clean_plan(dict(base, eth={"who": "adults", "appr": "notyet"}))))
check("no approval yet is a line in the form, never a reason to stop", "will be sought from the institution’s ethics committee" in a, a)
k = P.consent(P.clean_plan(dict(base, population="nurses", eth={"who": "children", "rec": ["video"]})))
check("children chosen: the form asks a parent and the child", [h for h, _ in k][-2:] == ["Consent of the parent or guardian", "Assent of the child"], [h for h, _ in k])
check("children chosen: the ethics section is held to it too", P.ethics_gaps(P.clean_plan(dict(base, population="nurses", eth={"who": "both"})), "Consent will be obtained.") == ["parent", "assent"])
s = P.consent(P.clean_plan(dict(base, eth={"who": "adults", "consent": "spoken"})))
check("consent given aloud: the researcher records it", s[-1][0] == "Consent given aloud", s[-1])
o = P.consent(P.clean_plan(dict(base, eth={"who": "adults", "consent": "online"})))
check("consent online: a box to tick", "ticking the box" in o[-1][1], o[-1])
b = P.consent(P.clean_plan(dict(base, eth={"who": "both", "consent": "written", "rec": ["audio"]})))
hb = [h for h, _ in b]; cut = hb.index("For parents or guardians of participants under 18") if "For parents or guardians of participants under 18" in hb else -1
check("adults and children: a form for the adults first, then one for the parents", hb[0] == "For adult participants" and cut > 0, hb)
check("adults and children: the adults' form speaks to them and they sign for themselves",
      cut > 0 and "Consent" in hb[:cut] and "parent" not in words(b[:cut]).lower() and hb[-2:] == ["Consent of the parent or guardian", "Assent of the child"], hb)
print(f"\n{OK} passed, {BAD} failed")
sys.exit(1 if BAD else 0)

