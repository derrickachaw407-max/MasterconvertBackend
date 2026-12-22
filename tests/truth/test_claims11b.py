"""Claims, a second set: written after the checks were changed and before they were run on it, to see how they do on sentences they
were not made for. Its first score is kept in README.md. Run: python tests/truth/test_claims11b.py"""
from kit import end, ok, tool
import valid65 as V


def bad(s, q, n=1, years=(2022,)):
    return V.claim_problems(s, q, q, n, list(years), this_year=2026)


A = "A survey of 300 nurses in two hospitals in Peru found that long shifts were associated with more medication errors (OR = 1.8, 95% CI 1.2 to 2.7)."
B = "In a cohort of 1,020 adults followed for five years, daily walking was linked to a lower risk of depression (HR = 0.74, p = .01)."
C = "A randomised trial of 160 pupils found that a phonics programme improved reading scores more than usual teaching (d = 0.45, p = .004)."
D = "We found no significant difference in anxiety between students who used the app and those who did not (p = .41, n = 64)."
E = "Interviews with 18 farmers in Vietnam showed that many worried about the price of seed."
G = "Screen time was weakly correlated with body mass index in 2,300 children (r = .11, p < .001)."
tool("Claims, new sentences: overclaims are caught")
for s, q in (("Long shifts cause medication errors.", A), ("Long shifts lead nurses to make medication errors.", A), ("Nurses make medication errors because of long shifts.", A),
             ("Shorter shifts would cut medication errors.", A), ("Long shifts made nurses more careless.", A), ("Nurses everywhere make more errors on long shifts.", A), ("Doctors who work long shifts make more medication errors.", A),
             ("Long shifts double medication errors.", A), ("Walking every day prevents depression.", B), ("Daily walking cures depression.", B), ("Daily walking cut the risk of depression in teenagers.", B),
             ("The app does not reduce anxiety.", D), ("Students who used the app had lower anxiety.", D), ("The app has no effect on anxiety.", D), ("Farmers in Asia worry about the price of seed.", E), ("Most farmers worried about the price of seed.", E),
             ("Seed prices are the main worry of farmers in Vietnam.", E), ("Screen time is strongly linked to body mass index in children.", G), ("Screen time makes children gain weight.", G), ("Screen time explains 11% of children's weight.", G),
             ("Children gain weight as a result of screen time.", G), ("Studies agree that phonics improves reading.", C), ("A phonics programme improved reading scores among adults.", C), ("A phonics programme worsened reading scores.", C)):
    ok(bad(s, q), "refused: " + s)
tool("Claims, new sentences: fair ones are kept")
for s, q in (("Long shifts were associated with more medication errors among nurses.", A), ("Nurses who worked long shifts had higher odds of medication errors.", A), ("In a survey of 300 nurses in Peru, long shifts went with more medication errors.", A),
             ("Long shifts may contribute to medication errors.", A), ("Adults who walked daily had a lower risk of depression.", B), ("Daily walking was linked to a lower risk of depression over five years.", B),
             ("A phonics programme improved pupils' reading scores more than usual teaching.", C), ("In a randomised trial, phonics teaching raised pupils' reading scores.", C),
             ("No significant difference in anxiety was found between students who used the app and those who did not.", D), ("One small study found no significant difference in anxiety.", D),
             ("Many of the 18 farmers interviewed in Vietnam worried about the price of seed.", E), ("Screen time was weakly correlated with body mass index in children.", G), ("Children with more screen time tended to have a slightly higher body mass index.", G),
             ("The results of one randomised trial favoured phonics.", C), ("Women accounted for 60% of the people surveyed.", "We surveyed 500 adults; 60% were women and 40% were men."),
             ("The model explained 32% of the variance in burnout.", "Workload and age together explained 32% of the variance in burnout (R² = .32).")):
    b = bad(s, q)
    ok(not b, "kept: " + s, b)
end()
