"""The words a paper search is made of: a question in any language finds what the same question in English finds.
Run: python tests/truth/test_search11.py"""
from kit import end, ok, tool
try:
    import search11 as S
    terms, worth = S.terms, S.worth
except ImportError:                                     # (the version before: app.py's own rule, copied word for word)
    import re
    S = None
    STOP = set(("a an and are as at be been being but by can could do does for from had has have how i if in into is it its me my of on or our so than that the their them then there these they this "
                "those to was we were what when where which while who whom why will with would you your about explain describe discuss define write essay paragraph review literature please give tell "
                "make short brief detailed note notes some any more most role effect effects use using used between among").split())

    def terms(q):
        out = []
        for w in re.findall(r"[a-z][a-z\-]{2,}", str(q or "").lower()):
            if w in STOP:
                continue
            w = w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            if w not in out:
                out.append(w)
        return out[:14]
    worth = lambda q: bool(re.search(r"[A-Za-z]{2,}", q))

tool("Paper search: the question's words, in every language")
for q, want in (("Does sleep duration affect exam grades among university students?", ["sleep", "duration", "affect", "exam", "grade", "university", "student"]),
                ("What is the role of teachers' feedback in maths?", ["teacher", "feedback", "math"])):
    ok(terms(q) == want, "English, as before: " + q, terms(q))
for lang, q, need, never in (
        ("Spanish", "¿Cómo influye la duración del sueño en las calificaciones de los estudiantes universitarios?", ["duración", "sueño", "calificaciones", "estudiantes", "universitarios"], ["del", "las", "los"]),
        ("French", "Comment le sommeil influence-t-il les résultats des étudiants à l’université ?", ["sommeil", "résultats", "étudiants", "université"], ["les", "des", "comment"]),
        ("Portuguese", "Como a educação à distância afeta a motivação dos alunos?", ["educação", "distância", "motivação", "alunos"], ["dos", "como"]),
        ("Arabic", "ما أثر النوم على التحصيل الدراسي لدى طلاب الجامعة؟", ["النوم", "التحصيل", "الدراسي", "طلاب", "الجامعة"], ["على", "ما"]),
        ("Chinese", "睡眠时间对大学生的学习成绩有什么影响？", ["睡眠时间", "大学生", "学习成绩"], ["影响", "什么"]),
        ("Hindi", "विश्वविद्यालय के छात्रों के अंकों पर नींद का क्या प्रभाव पड़ता है?", ["विश्वविद्यालय", "छात्रों", "अंकों", "नींद"], ["के", "क्या", "है"])):
    got = terms(q)
    ok(all(w in got for w in need) and not any(w in got for w in never) and worth(q), "%s: the words that matter and no small ones" % lang, got)

tool("Paper search: the same question in English too")
if not S:
    for i in range(8):
        ok(False, "a question in another language also reaches papers written in English")
else:
    said = []

    def ask(system, user):
        said.append(user)
        return 'Here: {"words": "sleep duration academic performance university students"}'
    ok(S.english("ما أثر النوم على التحصيل الدراسي لدى طلاب الجامعة؟", ask) == "sleep duration academic performance university students", "an Arabic question gets English words")
    said.clear()
    ok(S.english("Does sleep duration affect exam grades?", ask) == "" and not said, "an English question is not sent anywhere for it")
    for bad in ('{"words": ""}', "I can't do that", '{"words": "النوم والطلاب"}', '{"words": "%s"}' % ("very long " * 40), '{"words": "sleep"}'):
        ok(S.english("ما أثر النوم على التحصيل؟", lambda a, b: bad) == "", "an answer that isn't a few English words is not used: " + bad[:40])

    def broken(a, b):
        raise RuntimeError("busy")
    ok(S.english("ما أثر النوم على التحصيل؟", broken) == "", "when it can't be asked, the search goes on with the person's own words")
end()
