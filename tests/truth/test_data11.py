"""How a person's own data file is read: messy files whose right reading is known. Run: python tests/truth/test_data11.py"""
import io
import random

from kit import end, ok, says, tool, close
import analysis70 as A
import analyze80 as Z


def read(text, name="answers.csv", enc="utf-8"):
    h, r = A.read_table(text.encode(enc), name)
    vs, left, _ = A.variables(h, r, with_cross=False)
    return h, r, {v["name"].strip(): v for v in vs}, left


def note_words(h, r):
    """what the person is told about their file (new in 11)"""
    import check11
    return check11.look(h, r)


tool("Data files: numbers")
W = ["61,5", "72,25", "58,1", "80,0", "65,7", "70,3", "55,9", "90,1"]
WANT = sum(float(x.replace(",", ".")) for x in W) / 8


def comma():
    _h, _r, v, _l = read("Poids;Sexe\n" + "\n".join("%s;%s" % (w, s) for w, s in zip(W, ["Homme", "Femme"] * 4)))
    return close(v["Poids"].get("mean"), WANT), "61,5 kg read as 615: mean %s, right %.2f" % (v["Poids"].get("mean"), WANT)


says("decimal commas, as Excel saves them in French, Spanish, Portuguese or German", comma)


def thousands():
    _h, _r, v, _l = read("Income,Sex\n" + "\n".join('"%s",M' % x for x in ("1,200", "2,500", "12,000", "3,150", "950", "1,100", "4,000", "800", "2,000")))
    return close(v["Income"].get("mean"), 27700 / 9), v["Income"].get("mean")


says("thousands written 1,200 stay 1200", thousands)


def dots():
    _h, _r, v, _l = read("Ingresos;Sexo\n" + "\n".join("%s;M" % x for x in ("1.200,50", "2.500,00", "12.000,00", "3.150,75", "950,00", "1.100,00", "4.000,00", "800,00")))
    want = (1200.5 + 2500 + 12000 + 3150.75 + 950 + 1100 + 4000 + 800) / 8
    return close(v.get("Ingresos", {}).get("mean"), want), v.get("Ingresos", {}).get("mean")


says("1.200,50 is one thousand two hundred and a half", dots)


def units():
    _h, _r, v, left = read("Age,Sex\n" + "\n".join("%s,%s" % (a, "M") for a in ("21", "22 years", "23yrs", "24", "25 years old", "26", "27", "28", "29", "30", "31", "19")))
    return "Age" in v and close(v["Age"].get("mean"), sum((21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 19)) / 12), "Age: %s, left out: %s" % (v.get("Age", {}).get("mean"), left)


says("ages typed '22 years' and '23yrs' are ages", units)


def digits():
    _h, _r, v, _l = read("Age;Hours\n" + "\n".join("%s;%s" % x for x in (("٢١", "५"), ("٢٢", "६"), ("٢٣", "७"), ("٢٤", "८"), ("٣٥", "१२"), ("٢٦", "४"), ("٢٧", "९"), ("٢٨", "११"), ("٤٠", "१"))))
    return close(v.get("Age", {}).get("mean"), 246 / 9) and close(v.get("Hours", {}).get("mean"), 63 / 9), {k: x.get("mean") for k, x in v.items()}


says("numbers typed in Arabic or Hindi digits are numbers", digits)

tool("Data files: missing and impossible answers")
R = random.Random(1)
AGES = [R.randint(18, 30) for _ in range(54)]


def codes():
    _h, _r, v, _l = read("Age,Sex\n" + "\n".join("%s,%s" % (a, R.choice("MF")) for a in AGES + [999] * 6))
    m = v["Age"].get("mean")
    return close(m, sum(AGES) / 54), "six 999s averaged in as ages: mean %.1f, right %.1f" % (m or 0, sum(AGES) / 54)


says("999 typed for 'no answer' is not an age", codes)


def rate99():
    vals = [R.choice([1, 2, 3, 4, 5]) for _ in range(55)]
    _h, _r, v, _l = read("I sleep well (1 to 5),Sex\n" + "\n".join("%s,%s" % (a, R.choice("MF")) for a in vals + [99] * 5))
    x = v["I sleep well (1 to 5)"]
    return x["n"] == 55 and x["missing"] == 5, "n = %s, missing = %s, highest answer %s" % (x["n"], x["missing"], x.get("max"))


says("99 on a 1 to 5 rating is 'no answer'", rate99)


def real99():
    vals = [R.randint(60, 140) for _ in range(40)] + [99, 99]
    _h, _r, v, _l = read("Weight in kg,Sex\n" + "\n".join("%s,M" % a for a in vals))
    return v["Weight in kg"]["n"] == 42, v["Weight in kg"]["n"]


says("a real 99 among weights of 60 to 140 stays", real99)


def told():
    h, r = A.read_table(("Age,Sex\n" + "\n".join("%s,%s" % (a, R.choice("MF")) for a in AGES + [999] * 6)).encode(), "a.csv")
    w = note_words(h, r)
    return any("999" in x["say"] for x in w), w


says("and the person is told so", told)


def impossible():
    h, r = A.read_table(("Age,Sex\n" + "\n".join("%s,%s" % (a, R.choice("MF")) for a in AGES + [230, -4])).encode(), "a.csv")
    w = note_words(h, r)
    return any("230" in x["say"] for x in w), w


says("an age of 230 is pointed out", impossible)


def typo5():
    vals = [R.choice([1, 2, 3, 4, 5]) for _ in range(58)] + [55, 44]
    h, r = A.read_table(("I sleep well (1 to 5),Sex\n" + "\n".join("%s,M" % a for a in vals)).encode(), "a.csv")
    w = note_words(h, r)
    return any("55" in x["say"] for x in w), w


says("a 55 on a 1 to 5 rating is pointed out", typo5)


def twins():
    rows = ["%d,%s,%d,%d,%d" % (R.randint(18, 60), R.choice("MF"), R.randint(1, 5), R.randint(1, 5), R.randint(0, 40)) for _ in range(40)]
    h, r = A.read_table(("Age,Sex,Q1 rating,Q2 rating,Hours\n" + "\n".join(rows + rows[:3])).encode(), "a.csv")
    w = note_words(h, r)
    return any(x["kind"] == "same rows" for x in w), w


says("three rows entered twice are pointed out", twins)

tool("Data files: words")


def spell():
    vals = ["Male"] * 10 + ["male "] * 5 + ["M"] * 4 + ["Female"] * 12 + ["F"] * 5 + ["Femal"] * 2
    h, r = A.read_table(("Sex\n" + "\n".join(vals)).encode(), "a.csv")
    w = note_words(h, r)
    return any(x["kind"] == "same answer" and "Femal" in x["say"] for x in w) and any("“M”" in x["say"] for x in w), w


says("'M' beside 'Male' and 'Femal' beside 'Female' are pointed out as one answer", spell)
SC = {"Spanish": ["Totalmente en desacuerdo", "En desacuerdo", "Neutral", "De acuerdo", "Totalmente de acuerdo"],
      "French": ["Pas du tout d'accord", "Pas d'accord", "Neutre", "D'accord", "Tout à fait d'accord"],
      "Portuguese": ["Discordo totalmente", "Discordo", "Neutro", "Concordo", "Concordo totalmente"],
      "Arabic": ["لا أوافق بشدة", "لا أوافق", "محايد", "أوافق", "أوافق بشدة"], "Chinese": ["非常不同意", "不同意", "中立", "同意", "非常同意"],
      "Hindi": ["पूरी तरह असहमत", "असहमत", "तटस्थ", "सहमत", "पूरी तरह सहमत"]}
FQ = {"Spanish": ["Nunca", "Rara vez", "A veces", "A menudo", "Siempre"], "French": ["Jamais", "Rarement", "Parfois", "Souvent", "Toujours"],
      "Portuguese": ["Nunca", "Raramente", "Às vezes", "Frequentemente", "Sempre"], "Arabic": ["أبدا", "نادرا", "أحيانا", "غالبا", "دائما"],
      "Chinese": ["从不", "很少", "有时", "经常", "总是"], "Hindi": ["कभी नहीं", "शायद ही कभी", "कभी-कभी", "अक्सर", "हमेशा"]}
YN = {"Spanish": ["Sí", "No"], "French": ["Oui", "Non"], "Portuguese": ["Sim", "Não"], "Arabic": ["نعم", "لا"], "Chinese": ["是", "否"], "Hindi": ["हाँ", "नहीं"]}
for lang in SC:
    def one(lang=lang):
        idx = [R.randrange(5) for _ in range(60)]
        fdx = [R.randrange(5) for _ in range(60)]
        _h, _r, v, _l = read("Q1;Q2;Q3\n" + "\n".join("%s;%s;%s" % (SC[lang][i], FQ[lang][j], R.choice(YN[lang])) for i, j in zip(idx, fdx)))
        kinds = [v[q]["kind"] for q in ("Q1", "Q2", "Q3")]
        right = kinds == ["likert", "likert", "yesno"] and close(v["Q1"].get("mean"), sum(idx) / 60 + 1) and close(v["Q2"].get("mean"), sum(fdx) / 60 + 1)
        return right, "read as %s" % kinds
    says("agreement, frequency and yes/no answers in %s are a rating and a yes/no" % lang, one)


def excel():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Survey of students", None, None])
    ws.append(["Age", "Sex", "Height (m)"])
    for i in range(12):
        ws.append([20 + i, "Male" if i % 2 else "Female", 1.5 + i / 100])
    b = io.BytesIO()
    wb.save(b)
    h, r = A.read_table(b.getvalue(), "a.xlsx")
    vs, _l, _c = A.variables(h, r, with_cross=False)
    return h == ["Age", "Sex", "Height (m)"] and close([v for v in vs if v["name"] == "Height (m)"][0].get("mean"), 1.555), (h, [v.get("mean") for v in vs])


says("an Excel file with a title above its headings", excel)
tool("Data files: a sound file is left in peace")


def quiet():
    import check11
    said = []
    for seed in range(60):
        g = random.Random(seed)
        n = g.randint(35, 200)
        rows = [[str(g.randint(18, 45)), g.choice(["Male", "Female"]), g.choice(["Level 100", "Level 200", "Level 300"]), g.choice(["Agree", "Disagree", "Strongly agree", "Strongly disagree"]),
                 "%.1f" % g.gauss(7, 1), g.choice(["Yes", "No"]), str(g.randint(30, 99)), g.choice(["Public", "Private"]), str(g.randint(1, 5)), "%d" % (200 + g.expovariate(1 / 900.0))] for _ in range(n)]
        said += [x["say"] for x in check11.look(["Age", "Sex", "Level", "I sleep well", "Hours of sleep", "Do you smoke?", "Marks", "School", "The food is good", "Income"], rows)]
    return len(said) <= 3, "%d warnings on 60 sound files: %s" % (len(said), said[:4])


says("60 sound files of made-up answers bring at most three warnings", quiet)


def twice():
    g = random.Random(3)
    rows = [["%d,%d" % (g.randint(50, 90), g.randint(1, 9)), "%d ans" % g.randint(18, 60), g.choice(["Oui", "Non"]), "999" if g.random() < .1 else str(g.randint(1, 40))] for _ in range(50)]
    import read11
    a, _ = read11.tidy(["Poids", "Age", "Fume", "Jours"], rows)
    b, notes = read11.tidy(["Poids", "Age", "Fume", "Jours"], a)
    return a == b and not notes, notes


says("a file that was read once is read the same way again", twice)


def names():
    h = ["Nombre completo", "Prénom", "Telefone", "الاسم", "姓名", "नाम", "Edad"]
    rows = [["Ana %d" % (i % 4), "Luc %d" % (i % 4), "555%d" % (i % 4), "علي %d" % (i % 4), "王%d" % (i % 4), "राम %d" % (i % 4), str(20 + i)] for i in range(24)]
    vs, left, _ = A.variables(h, rows, with_cross=False)
    return [v["name"] for v in vs] == ["Edad"] and len(left) == 6, ([v["name"] for v in vs], left)


says("names and phone numbers are left out whatever language the heading is in", names)

tool("Data files: which columns are kept")


def measured():
    """what was measured is kept, however many different values it takes; until 10.0 a score with decimals was taken for a list
    of ID numbers and left out as soon as more than 30 people had answered"""
    r = random.Random(4)
    h = ["Pre-test", "BMI", "Haemoglobin (g/dL)", "Birthweight in grams", "Systolic pressure", "Durée du sommeil (min)", "Puntaje"]
    rows = [["%.1f" % r.gauss(60, 9), "%.1f" % r.gauss(24, 4), "%.2f" % r.gauss(13, 1.5), "%d" % r.gauss(3200, 450), "%.1f" % r.gauss(124, 14), "%d" % r.uniform(180, 600), "%.2f" % r.uniform(10, 50)] for _ in range(64)]
    c = Z.columns(h, rows, {})
    lost = [x for i, x in enumerate(h) if (c.get("v%d" % (i + 1)) or {}).get("kind") != "number"]
    return not lost, "left out: %s" % lost


says("scores and measures of 64 people are kept (Pre-test, BMI, birth weight...)", measured)


def running():
    """and what only numbers the rows still isn't a question"""
    r = random.Random(5)
    n = 64
    order = list(range(n))
    r.shuffle(order)
    h = ["Receipt", "Form", "Line", "Code of the form", "Age"]
    rows = [[str(1001 + i), str(20260001 + 3 * order[i]), "0%d" % r.randint(200000000, 599999999), str(r.randint(10000, 99999)), str(r.randint(18, 40))] for i in range(n)]
    vs, left, _ = A.variables(h, rows, with_cross=False)
    return [v["name"] for v in vs] == ["Age"], [v["name"] for v in vs]


says("running numbers, form codes and phone numbers under any heading are still left out", running)


def how_long():
    """"Time" and "Status", as every book on survival names them: not questions to count, but the analysis needs them"""
    r = random.Random(6)
    rows = [[str(r.randint(1, 40)), r.choice(["0", "1"]), r.choice(["A", "B"])] for _ in range(40)]
    c = Z.columns(["Time", "Status", "Arm"], rows, {})
    t, e = c.get("v1") or {}, c.get("v2") or {}
    import analyze11  # noqa: F401
    res = Z.run({"aim": "survival", "time": "v1", "event_col": "v2", "event": "1", "group": "v3"}, ["Time", "Status", "Arm"], rows)
    return t.get("kind") == "number" and e.get("kind") == "category" and res["test"] == "survival", (t.get("kind"), e.get("kind"), res.get("test"))


says("a survival file with Time and Status can be analysed", how_long)

tool("Data files: scores")


def reverse_score():
    # a 1-to-5 rating nobody rated 1: turned round, a 5 is 1 and a 2 is 4
    a, b = [2, 3, 4, 5, 5, 4, 3, 2, 5, 4, 3, 5], [5, 4, 3, 2, 2, 3, 4, 5, 2, 3, 4, 2]
    h, r = ["Q1 rating", "Q2 rating"], [[str(x), str(y)] for x, y in zip(a, b)]
    c = Z.columns(h, r, {"as_number": ["v1", "v2"], "points": {"v1": 5, "v2": 5}, "scores": [{"id": "s1", "items": ["v1", "v2"], "reverse": ["v2"], "how": "mean", "range": [1, 5]}]})
    got = c["s1"]["values"]
    want = [(x + 6 - y) / 2 for x, y in zip(a, b)]
    return got == want, "first person %s, right %s" % (got[0], want[0])


says("an item turned round is turned on the scale's own ends, not on the answers seen", reverse_score)
end()
