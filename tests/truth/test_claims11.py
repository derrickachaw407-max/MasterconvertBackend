"""What a cited sentence may say of its paper: sentences known to go beyond the paper, and sentences known to be fair.
Run: python tests/truth/test_claims11.py"""
from kit import end, ok, says, tool
import valid65 as V


def bad(sentence, quoted, n=1, years=(2021,)):
    return V.claim_problems(sentence, quoted, quoted, n, list(years), this_year=2026)


SURVEY = ("In a cross-sectional survey of 412 university students in Kumasi, 38% slept less than six hours, and short sleep was associated "
          "with lower grades (r = .21, p = .03).")
TRIAL = ("In a randomised controlled trial of 240 nurses, a six-week mindfulness course reduced burnout scores compared with the control "
         "group (mean difference 4.2, 95% CI 1.1 to 7.3).")
NULL = "Among 90 adults, caffeine intake was not significantly associated with sleep quality (r = .06, p = .57)."
QUAL = "In interviews with 14 teachers, participants described feeling isolated when they taught online."

tool("Claims: a link said as a cause")
for s in ("Short sleep causes lower grades among university students.", "Short sleep lowers grades among university students.",
          "Sleeping less makes university students fail.", "Because they sleep little, university students get lower grades.",
          "University students who sleep less will see their grades fall.", "Poor sleep drives lower grades among university students.",
          "Lower grades are the result of short sleep among university students.", "Short sleep leads university students to lower grades.",
          "Sleeping longer would help university students get higher grades.", "Thanks to longer sleep, university students earn higher grades."):
    ok(bad(s, SURVEY), "refused: " + s)
tool("Claims: figures and strength")
for s in ("Short sleep was strongly associated with lower grades.", "Short sleep explains 21% of the differences in grades.",
          "Short sleep accounted for 21% of the variance in grades.", "Most university students slept less than six hours.",
          "Studies show that short sleep is associated with lower grades.", "It is proven that short sleep is associated with lower grades."):
    ok(bad(s, SURVEY), "refused: " + s)
tool("Claims: who, where and how")
for s in ("38% of secondary school pupils slept less than six hours.", "38% of university students in Nigeria slept less than six hours.",
          "Worldwide, 38% of university students sleep less than six hours.", "A randomised trial linked short sleep to lower grades.",
          "A longitudinal study found that short sleep was associated with lower grades."):
    ok(bad(s, SURVEY), "refused: " + s)
for s, q in (("Caffeine intake was linked to poor sleep quality.", NULL), ("Caffeine does not affect sleep.", NULL),
             ("Caffeine has no effect on sleep quality.", NULL), ("Most teachers feel isolated when they teach online.", QUAL),
             ("Teaching online causes isolation among teachers.", QUAL)):
    ok(bad(s, q), "refused: " + s)
tool("Claims: fair sentences are kept")
for s, q in (("Short sleep was associated with lower grades among university students.", SURVEY), ("In one survey, 38% of university students slept less than six hours.", SURVEY),
             ("University students who slept less tended to have lower grades.", SURVEY), ("The link between short sleep and lower grades was weak.", SURVEY),
             ("A mindfulness course reduced burnout among nurses.", TRIAL), ("In a randomised trial, a six-week mindfulness course lowered nurses' burnout scores.", TRIAL),
             ("Caffeine intake was not significantly associated with sleep quality.", NULL), ("Some teachers described feeling isolated when they taught online.", QUAL),
             ("Teachers spoke of isolation when teaching online.", QUAL), ("Sleep of under six hours was common among university students in Kumasi.", SURVEY)):
    b = bad(s, q)
    ok(not b, "kept: " + s, b)
end()
