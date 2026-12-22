"""Academic-Home 7.0: data analysis for a research project's results (chapter four).

The owner, 28 Nov 2026: "Add data analysis and results writing and also discussion to the research tools. Make it like the
attached document unless users have and want it their own way." His document's chapter four: for the
respondents and for each objective a paragraph that reads a table, the table (Frequency (n), Percentage (%), each
question's name in bold capitals over its answers, "(n=120)" in the title, a Total row), a line that introduces the
figure, the figure (coloured), its caption and "SOURCE: Field Data (year)".

What this module does, WITHOUT any AI (every figure a person's results chapter gives is counted here, by code):
    read_table(data, name)        a spreadsheet of answers (.xlsx or .csv: one row a respondent, one column a question)
    variables(headers, rows)      each question: what kind of answers it has, and the count of every answer
    cross_counts(…)               each characteristic against each question, as counts (so nothing has to be kept)
    parse_counts(text)            counts a person typed themselves ("Sex: Male 42, Female 78")
    clean_vars(raw)               the same questions coming back from the app: checked, nothing trusted
    suggest_sections(vars, objectives)   which question answers which objective (a first guess, for the person to change)
    build(vars, plan)             the chapter's sections: tables with n and %, numbered as the chapter numbers them
    facts(table)                  each figure of a table with the row it belongs to (what a writer may cite, by token)
    read_out(table)               sentences that read a table, every figure the table's own
    crosstab(cross)               two questions against each other, with the chi-square test worked out
Privacy: columns that name people (names, emails, phone numbers, index numbers) and free answers are left out when the
file is read; the rows are never kept, never logged and never sent on: only the totals leave this module.
"""
import csv
import io
import math
import re
import zipfile
import threading

import read11                      # 11: numbers, missing answers and rating words as people in six languages write them

# 8.0 (the owner, 5 Dec 2026 18:59: "choose which type of figure, table Style … as well as other related features"): the
# decimal places of a chapter's percentages, 1 (as most reports give them) or 2, chosen before chapter four is written. It is
# held for the request being served (a thread's own), so the tables, the figures, the writer's tokens and their checks agree.
_DEC = threading.local()


def dec():
    v = getattr(_DEC, "v", 1)
    return 2 if v == 2 else 1


def set_dec(v):
    _DEC.v = 2 if v in (2, "2") else 1


class decimals:
    """with decimals(2): … (the thread's decimals for a while; what was there before comes back after)"""
    def __init__(self, v):
        self.v = 2 if v in (2, "2") else 1

    def __enter__(self):
        self.old = getattr(_DEC, "v", 1)
        _DEC.v = self.v
        return self

    def __exit__(self, *a):
        _DEC.v = self.old
        return False

MAX_BYTES = 6 * 1024 * 1024
MAX_ROWS = 20000
MAX_COLS = 300
MAX_VARS = 120
MAX_CATS = 20
TABLE_QUESTIONS = 4        # the most questions one table holds (and one figure draws: two by two, as the reference has it)
TABLE_ROWS = 26


class DataError(ValueError):
    """Something about the file the person should be told (its message is for them)."""


# ---------------------------------------------------------------- reading the file
def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return ""
        return str(int(v)) if v == int(v) and abs(v) < 1e15 else ("%.6g" % v)
    return re.sub(r"\s+", " ", str(v)).strip()[:400]


def read_table(data, name=""):
    """-> (headers, rows): rows are lists of text, as long as the headers. Raises DataError with words for the person."""
    if not data:
        raise DataError("That file is empty.")
    if len(data) > MAX_BYTES:
        raise DataError("That file is bigger than 6 MB. Save only the sheet with the answers and try again.")
    low = (name or "").lower()
    grid = None
    if data[:2] == b"PK" or low.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
            with zipfile.ZipFile(io.BytesIO(data)) as z:            # (a zip that unpacks to far more than it should is refused)
                if sum(i.file_size for i in z.infolist()) > 80 * 1024 * 1024 or len(z.infolist()) > 2000:
                    raise DataError("That spreadsheet is too big to read here.")
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            best = None
            for ws in wb.worksheets[:12]:                            # the sheet with the most filled cells is the answers
                rows = []
                for r in ws.iter_rows(values_only=True):
                    rows.append([_cell(c) for c in r[:MAX_COLS]])
                    if len(rows) > MAX_ROWS + 8:
                        break
                filled = sum(1 for r in rows for c in r if c)
                if best is None or filled > best[0]:
                    best = (filled, rows)
            try:
                wb.close()
            except Exception:
                pass
            grid = best[1] if best else []
        except DataError:
            raise
        except Exception:
            raise DataError("That Excel file couldn't be read. Save it again as .xlsx or .csv and try once more.")
    elif low.endswith(".xls"):
        raise DataError("That is an old Excel file (.xls). Open it and save it as .xlsx or .csv, then choose it again.")
    elif low.endswith(".sav"):
        raise DataError("That is an SPSS file (.sav). In SPSS choose File, Export, Excel (or CSV), then choose that file here.")
    else:
        text = None
        for enc in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        if text is None or "\x00" in text[:2000]:
            raise DataError("That file couldn't be read as text. Save it as .xlsx or .csv and try again.")
        first = text[:4000]
        delim = max([",", ";", "\t", "|"], key=lambda d: first.count(d))
        try:
            grid = []
            for r in csv.reader(io.StringIO(text), delimiter=delim):
                grid.append([_cell(c) for c in r[:MAX_COLS]])
                if len(grid) > MAX_ROWS + 8:
                    break
        except csv.Error:
            raise DataError("That file's rows couldn't be read. Save it again as .csv or .xlsx and try once more.")
    grid = [r for r in grid if any(r)]
    if len(grid) < 2:
        raise DataError("No answers were found in that file. The first row should name the questions, and each row after it one respondent.")
    # the header row: the first row whose cells are mostly filled (a title line above it is passed over)
    width = max(len(r) for r in grid[:50])
    h = 0
    for i, r in enumerate(grid[:8]):
        if sum(1 for c in r if c) >= max(2, int(.6 * width)):
            h = i
            break
    headers = [c or "" for c in grid[h]] + [""] * (width - len(grid[h]))
    rows = [(r + [""] * width)[:width] for r in grid[h + 1:h + 1 + MAX_ROWS]]
    keep = [j for j in range(width) if headers[j] or any(r[j] for r in rows)]
    headers = [headers[j] or ("Column %d" % (j + 1)) for j in keep]
    rows = [[r[j] for j in keep] for r in rows]
    if len(rows) < 2 or len(headers) < 1:
        raise DataError("No answers were found in that file. The first row should name the questions, and each row after it one respondent.")
    return headers, rows


# ---------------------------------------------------------------- what kind of answers a question has
_MISSING = {"", "na", "n/a", "nan", "null", "none given", "-", "--", ".", "missing", "no answer", "no response", "#n/a", "#null!"}
_PERSONAL = re.compile(r"\b(names?|full\s*name|surname|first\s*name|other\s*names?|e-?mail(\s*address)?|phone|telephone|tel|contact|mobile|"
                       r"whatsapp|address|index\s*(no|number|num)?\.?|student\s*(id|no|number)|id\s*(no|number)|identifier|signature|"
                       r"date\s*of\s*birth|dob|national\s*id|ghana\s*card|passport|username|gps|location\s*coordinates|latitude|longitude)\b", re.I)
_TECH = re.compile(r"^\s*_?(timestamp|time\s*stamp|date|time|start(\s*time)?|end(\s*time)?|today|completion\s*time|submitted(\s*at)?|"
                   r"submission[ _]time|s/?n|serial(\s*(no|number))?|no\.?|respondent(\s*(no|number|id))?|id|uuid|index|score|total\s*score|"
                   r"ip\s*address|last\s*modified(\s*time)?|consent|deviceid|device\s*id|instanceid|version|status|tags|notes|"
                   r"validation[ _]status|submitted[ _]by|formhub/uuid|meta/.*|_.*)\s*$", re.I)
_AMOUNT = re.compile(r"\b(age|income|score|weight|height|years?|amount|hours?|days?|times?|salary|cost|price|marks?|number\s+of|no\.?\s+of|n[uú]mero\s+de|nombre\s+de)\b", re.I)
_CODE = re.compile(r"\b(id|ids|codes?|c[oó]digos?|receipts?|serial|ref|reference|ticket|folio|number|no|num[eé]ro|n[uú]mero|matricule)\b|رقم|رمز|编号|序号|क्रमांक|कोड", re.I)


def _numbers_rows(name, xs, vals):
    """does this column only number the people (an ID, a receipt, a phone), or is it something measured? (11: until 10.0 every
    column with many different values was taken for a list of IDs, so test scores with decimals, BMI and blood pressure were
    left out of any file of more than 30 people)"""
    if _AMOUNT.search(name):
        return False
    if _CODE.search(name):
        return True
    texts = [re.sub(r"[\s().-]", "", str(v)) for v in vals]
    if sum(1 for t in texts if re.match(r"^(?:\+|0)?\d{8,15}$", t) or re.match(r"^0\d{6,}$", t)) >= .8 * len(texts):
        return True                                            # phone numbers, long codes
    s = sorted(xs)
    gaps = [b - a for a, b in zip(s, s[1:])]
    step = max(set(gaps), key=gaps.count)
    return step > 0 and gaps.count(step) >= .8 * len(gaps)      # 1001, 1002, 1003...


_FREE = re.compile(r"\b(comments?|suggestions?|any\s+other|please\s+(explain|specify|describe|state)|explain|recommendations?\s+(do|would)|"
                   r"in\s+your\s+own\s+words|additional\s+(information|remarks?)|remarks?)\b", re.I)
_HINT = re.compile(r"\s*[\(\[]\s*(?:please\s+)?(?:tick|select|choose|check|mark|circle|pick)\b[^)\]]*[\)\]]|\s*[\(\[]\s*(?:multiple|more than one|optional|"
                   r"required|one answer|single answer|you (?:may|can) [^)\]]*)[^)\]]*[\)\]]", re.I)
_MULTI_HINT = re.compile(r"(tick|select|choose|check|mark)\s+all|all\s+that\s+apply|multiple\s+(answers?|responses?|choices?|options?)|more\s+than\s+one", re.I)
SCALES = [
    ("agreement", [["strongly disagree"], ["disagree"], ["neutral", "undecided", "not sure", "neither agree nor disagree", "neither", "uncertain"], ["agree"], ["strongly agree"]]),
    ("frequency", [["never"], ["rarely", "seldom"], ["sometimes", "occasionally"], ["often", "frequently", "most times", "most of the time"], ["always", "very often", "all the time"]]),
    ("quality", [["very poor"], ["poor"], ["fair", "average", "moderate"], ["good"], ["very good", "excellent"]]),
    ("satisfaction", [["very dissatisfied"], ["dissatisfied"], ["neutral", "neither satisfied nor dissatisfied"], ["satisfied"], ["very satisfied"]]),
    ("level", [["very low"], ["low"], ["moderate", "medium", "average"], ["high"], ["very high"]]),
    ("likelihood", [["very unlikely"], ["unlikely"], ["neutral", "not sure"], ["likely"], ["very likely"]]),
    ("importance", [["not important", "not at all important"], ["slightly important"], ["moderately important"], ["important"], ["very important"]]),
]
SCALES = [(name, [grp + [w for w in read11.with_plain(read11.SCALE_WORDS[name][i]) if w not in grp] for i, grp in enumerate(sc)]) for name, sc in SCALES]
_SCALE = dict(SCALES)
_YESNO = {"yes": 0, "no": 1, "not sure": 2, "don't know": 2, "dont know": 2, "do not know": 2, "maybe": 2, "unsure": 2, "i don't know": 2}
for _k, _ws in read11.YESNO_WORDS.items():
    for _w in read11.with_plain(_ws):
        _YESNO.setdefault(_w, _k)
_MISSING |= {read11.norm(_w) for _w in read11.MISSING_WORDS}
_LAST = re.compile(r"^(others?(\s*\(.*\))?|other\s+\w+|don'?t\s+know|do\s+not\s+know|none(\s+of\s+(these|the\s+above))?|not\s+applicable|"
                   r"prefer\s+not\s+to\s+say|other answers)$", re.I)
_FIRST_PAIRS = [("male", "female"), ("yes", "no"), ("true", "false"), ("single", "married"), ("urban", "rural"), ("day", "boarding")]
DEMOGRAPHIC = re.compile(r"\b(age(\s+group)?|sex|gender|marital(\s+status)?|religio\w*|ethnic\w*|tribe|"
                         r"level(?:\s+of\s+(?:study|education|training))?\b(?!\s+of)|year\s+of\s+study|class|programme(\s+of\s+study)?|"
                         r"program(\s+of\s+study)?|course(\s+of\s+study)?|department|faculty|occupation|profession|educational?\s+\w+|"
                         r"qualification|residen\w*|income|years?\s+of\s+(work|experience|service)\w*|work(ing)?\s+experience|rank|"
                         r"nationality|region|district|hall|hostel|parity|employment(\s+status)?)\b", re.I)


def _norm(s):
    return read11.norm(s)


def _is_missing(s):
    return _norm(s) in _MISSING


def _num(s):
    t = str(s).strip().replace(",", "")
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", t):
        return None
    try:
        x = float(t)
    except ValueError:
        return None
    return x if abs(x) < 1e12 else None


def _split_multi(cell, sep):
    """the answers ticked in one cell: split at the separator, but never inside brackets ("Fish (e.g., tilapia, sardines)")"""
    out, cur, depth = [], "", 0
    for ch in cell:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [re.sub(r"\s+", " ", x).strip() for x in out if x.strip()]


def _label(name):
    """a question's text as a table names it: no question number, no "(tick all that apply)", no colon or question mark"""
    t = re.sub(r"\s+", " ", str(name or "")).strip()
    m = re.match(r"^(.*?)\s*\[([^\[\]]{2,})\]\s*$", t)           # a grid's row: "Rate the following [The statement]"
    if m and not _HINT.fullmatch(" [" + m.group(2) + "]"):
        t = m.group(2)
    t = _HINT.sub("", t)
    t = re.sub(r"^\s*(?:q(?:uestion)?\s*)?\d{1,3}\s*[.):-]\s*", "", t, flags=re.I)
    t = re.sub(r"^\s*[a-z]\s*[.)]\s+", "", t)
    t = t.replace("*", "").strip(" :?.").strip()
    return (t[:1].upper() + t[1:])[:160] if t else "Question"


def _natkey(s):
    m = re.search(r"\d+(?:\.\d+)?", s)
    return (0, float(m.group()), s.lower()) if m else (1, 0.0, s.lower())


def _order(cats, kind, scale=None):
    """cats: list of [label, n]. The order a table lists them in."""
    if kind == "likert" and scale:
        pos = {}
        for i, names in enumerate(scale):
            for nm in names:
                pos[nm] = i
        return sorted(cats, key=lambda c: pos.get(_norm(c[0]), 99))
    if kind == "yesno":
        return sorted(cats, key=lambda c: _YESNO.get(_norm(c[0]), 9))
    last = [c for c in cats if _LAST.match(str(c[0]).strip())]
    rest = [c for c in cats if c not in last]
    low = [_norm(c[0]) for c in rest]
    for a, b in _FIRST_PAIRS:
        if a in low and b in low and len(rest) <= 3:
            rest.sort(key=lambda c: 0 if _norm(c[0]) == a else 1 if _norm(c[0]) == b else 2)
            return rest + last
    if kind != "multi" and rest and all(re.search(r"\d", str(c[0])) for c in rest):
        rest.sort(key=lambda c: _natkey(str(c[0])))          # "18-20 years", "Level 100", "1-2 times": in their own order
    else:
        rest.sort(key=lambda c: (-c[1], str(c[0]).lower()))  # the rest: the commonest first
    return rest + last


def _merge_case(values):
    """answers that differ only in capitals or spaces are one answer, written the way most people wrote it"""
    seen = {}
    for v in values:
        k = _norm(v)
        d = seen.setdefault(k, {})
        d[v] = d.get(v, 0) + 1
    out = {}
    for k, d in seen.items():
        best = max(d.items(), key=lambda kv: (kv[1], kv[0][:1].isupper()))[0].strip()
        out[k] = (best[:1].upper() + best[1:], sum(d.values()))
    return out


def _classes(nums, age=False):
    """a few equal classes for a number (ages, years, scores): [(label, lo, hi)], a value x is in a class when lo <= x < hi"""
    lo, hi = min(nums), max(nums)
    whole = all(abs(x - round(x)) < 1e-9 for x in nums)
    if hi - lo < 1e-9:
        return [((("%d" % lo) if whole else ("%.1f" % lo)) + (" years" if age else ""), lo, hi + 1)]
    span = hi - lo
    w = 1
    for w in (1, 2, 3, 4, 5, 10, 15, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 100000, 1000000, 10 ** 9, 10 ** 12):
        if math.ceil((span + (1 if whole else 1e-9)) / w) <= 5:
            break
    start = math.floor(lo / w) * w if w >= 5 else math.floor(lo)
    out = []
    a = start
    while a <= hi + 1e-9 and len(out) < 8:
        b = a + w
        if whole:
            lab = ("%d" % a) if w == 1 else ("%d–%d" % (a, b - 1))
            out.append((lab + (" years" if age else ""), a, b))
        else:
            out.append(("%.1f–%.1f" % (a, b - .1), a, b))
        a = b
    return out


def _scale_of(keys):
    for sname, sc in SCALES:
        names = {nm for grp in sc for nm in grp}
        if keys <= names and len(keys) >= 2 and len({i for i, grp in enumerate(sc) for nm in grp if nm in keys}) == len(keys):
            return sname
    return None


def _mean_sd(pairs):
    """pairs: [(value, how many)] -> (mean, sample SD)"""
    tot = sum(c for _, c in pairs)
    if not tot:
        return 0.0, 0.0
    m = sum(v * c for v, c in pairs) / tot
    sd = math.sqrt(sum(c * (v - m) ** 2 for v, c in pairs) / (tot - 1)) if tot > 1 else 0.0
    return m, sd


def scale_scores(sname, used=None):
    """8.0: the score of each answer of a rating scale: {answer (normalised): score}. A scale is scored 1, 2, 3 … over the
    points the questionnaire has (`used`: the positions, 1-5, of its points), so a four-point scale (no middle point)
    runs 1 to 4 and a three-point one 1 to 3. (7.0-7.9 scored every scale on five places: "Agree" 4 and "Strongly agree"
    5 on a four-point scale, which put its means on the wrong ruler.)"""
    sc = _SCALE[sname]
    used = sorted(set(used)) if used else list(range(1, len(sc) + 1))
    return {nm: used.index(i + 1) + 1 for i, grp in enumerate(sc) for nm in grp if (i + 1) in used}


def _used_ok(used, sname):
    return (isinstance(used, list) and 2 <= len(used) <= len(_SCALE.get(sname, [])) and
            all(isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 5 for x in used) and len(set(used)) == len(used))


def _retype(v):
    """A question with one answer each: is it yes/no, a rating scale, or plain? (also after the person renamed its answers)"""
    if v.get("kind") in ("multi", "number"):
        return v
    keys = {_norm(c[0]) for c in v["cats"]}
    v.pop("scale", None)
    v.pop("mean", None)
    v.pop("sd", None)
    sname = _scale_of(keys)
    if sname and (len(keys) >= 3 or not keys <= set(_YESNO)):
        own = sorted({i + 1 for i, grp in enumerate(_SCALE[sname]) for nm in grp if nm in keys})
        used = v.get("used") if _used_ok(v.get("used"), sname) and set(own) <= set(v.get("used")) else None
        pos = scale_scores(sname, used) if used else {nm: i + 1 for i, grp in enumerate(_SCALE[sname]) for nm in grp}
        m, sd = _mean_sd([(pos[_norm(c[0])], c[1]) for c in v["cats"]])
        v.update(kind="likert", scale=sname, cats=_order(v["cats"], "likert", _SCALE[sname]), mean=m, sd=sd)
        if used:
            v["used"] = sorted(used)
        else:
            v.pop("used", None)
    elif keys <= set(_YESNO) and any(_YESNO[k] < 2 for k in keys):
        v.update(kind="yesno", cats=_order(v["cats"], "yesno"))
    else:
        v.update(kind="single", cats=_order(v["cats"], "single"))
    return v


def fix_scales(vars_, points=None):
    """8.0: each rating scale scored over the points its questionnaire has. The points of a scale are those its answers use
    anywhere in the file (all the statements rated on it together): when no one anywhere chose a middle point, the scale
    has none (a four-point scale). `points` = {scale name: 3 | 4 | 5 | [positions]} is the person's own word, kept over it."""
    by = {}
    for v in vars_:
        if v.get("kind") == "likert" and v.get("scale") in _SCALE:
            sc = _SCALE[v["scale"]]
            pos = {nm: i + 1 for i, grp in enumerate(sc) for nm in grp}
            by.setdefault(v["scale"], set()).update(pos[_norm(c[0])] for c in v["cats"] if _norm(c[0]) in pos)
    for sname, used in by.items():
        want = (points or {}).get(sname)
        full = list(range(1, len(_SCALE[sname]) + 1))
        if want == len(full) or want == "all":
            used = set(full)
        elif want == len(full) - 1 and len(full) == 5 and 3 not in used:
            used = {1, 2, 4, 5}
        elif isinstance(want, list) and _used_ok(want, sname) and used <= set(want):
            used = set(want)
        if len(used) < 2:
            continue
        for v in vars_:
            if v.get("kind") == "likert" and v.get("scale") == sname:
                v["used"] = sorted(used)
                _retype(v)
    return vars_


def variables(headers, rows, with_cross=True, as_is=None):
    """Each question of the file and what was left out.
    -> (vars, left_out, cross): vars = [{id, name, label, kind, n, missing, cats: [[label, n]], …}]
    kind: 'single' (one answer each), 'yesno', 'likert' (an ordered scale: 'scale', 'mean', 'sd'), 'multi' (several
    answers ticked: percentages are of respondents), 'number' ('mean', 'sd', 'median', 'min', 'max', and classes).
    left_out = [[label, why]]; cross = {"va|vb": {"rows", "cols", "counts"}} (see cross_counts)."""
    out, left = [], []
    rows, _notes = read11.tidy(headers, rows, as_is, _is_missing)     # 11: 61,5 is 61.5, "22 years" is 22, 999 is no answer
    N = len(rows)
    per_row = {}                                              # var id -> each respondent's answer (label) or None: for cross only
    # ---- columns that are one question in pieces: "Question/Option" holding 0 or 1 (KoboCollect, ODK)
    pieces = {}
    for j, name in enumerate(headers):
        if "/" in name and not name.strip().lower().startswith("http"):
            stem, opt = name.rsplit("/", 1)
            vals = {_norm(r[j]) for r in rows} - {""}
            if stem.strip() and opt.strip() and vals and vals <= {"0", "1", "true", "false", "yes", "no"}:
                pieces.setdefault(stem.strip(), []).append((j, opt.strip()))
    pieces = {k: v for k, v in pieces.items() if len(v) >= 2}
    piece_cols = {j for v in pieces.values() for j, _ in v}
    done_stems = set()
    for j, name in enumerate(headers[:MAX_COLS]):
        if len(out) >= MAX_VARS:
            left.append([_label(name), "too many questions"])
            continue
        if name.strip() in pieces:                            # the same question again in one cell: its pieces are read instead
            continue
        if j in piece_cols:
            stem = name.rsplit("/", 1)[0].strip()
            if stem in done_stems:
                continue
            done_stems.add(stem)
            cols = pieces[stem]
            asked = [r for r in rows if any(not _is_missing(r[c]) for c, _ in cols)]
            if not asked:
                left.append([_label(stem), "empty"])
                continue
            cats = [[(o.replace("_", " ")[:1].upper() + o.replace("_", " ")[1:])[:120], sum(1 for r in asked if _norm(r[c]) in ("1", "true", "yes"))] for c, o in cols]
            cats = [c for c in cats if c[1] > 0] or cats
            out.append({"id": "v%d" % (j + 1), "name": stem[:300], "label": _label(stem), "n": len(asked), "missing": N - len(asked),
                        "kind": "multi", "cats": _order(cats[:MAX_CATS], "multi")})
            continue
        col = [r[j] for r in rows]
        vals = [v for v in col if not _is_missing(v)]
        lab = _label(name)
        if not vals:
            left.append([lab, "empty"])
            continue
        if (_PERSONAL.search(name) or read11.personal(name)) and not DEMOGRAPHIC.search(name):
            left.append([lab, "personal"])
            continue
        if _TECH.match(name):
            left.append([lab, "not a question"])
            continue
        nums = [_num(v) for v in vals]
        numeric = sum(1 for x in nums if x is not None) >= .95 * len(vals)
        distinct = _merge_case(vals)
        v = {"id": "v%d" % (j + 1), "name": name[:300], "label": lab, "n": len(vals), "missing": N - len(vals)}
        if numeric:
            xs = [x for x in nums if x is not None]
            whole = all(abs(x - round(x)) < 1e-9 for x in xs)
            if len(set(xs)) <= 7 and whole and min(xs) >= 0 and max(xs) <= 10:
                # a few small whole numbers: answers written as codes (1 = Male, 2 = Female) or a small count
                cats = [[("%d" % k), xs.count(k)] for k in sorted(set(xs))]
                v.update(kind="single", cats=cats, coded=True, n=len(xs), missing=N - len(xs))
                per_row[v["id"]] = [None if (_is_missing(c) or _num(c) is None) else ("%d" % _num(c)) for c in col]
            else:
                if whole and len(xs) > 30 and len(set(xs)) >= .9 * len(xs) and _numbers_rows(name, xs, vals):
                    left.append([lab, "not a question"])     # running numbers: an ID, a receipt number
                    continue
                m, sd = _mean_sd([(x, 1) for x in xs])
                srt = sorted(xs)
                med = srt[len(srt) // 2] if len(srt) % 2 else (srt[len(srt) // 2 - 1] + srt[len(srt) // 2]) / 2
                age = bool(re.search(r"\bage\b", name, re.I))
                cl = _classes(xs, age)
                cats = [[c[0], sum(1 for x in xs if c[1] <= x < c[2])] for c in cl]
                cats = [c for c in cats if c[1]] if len(cats) > 5 else cats
                v.update(kind="number", cats=cats, mean=m, sd=sd, median=med, min=min(xs), max=max(xs), n=len(xs), missing=N - len(xs))

                def _cls(c, cl=cl):
                    x = None if _is_missing(c) else _num(c)
                    if x is None:
                        return None
                    for lab_, lo_, hi_ in cl:
                        if lo_ <= x < hi_:
                            return lab_
                    return None
                per_row[v["id"]] = [_cls(c) for c in col]
            out.append(v)
            continue
        # ---- several answers ticked in one cell?
        sep = ";" if sum(1 for x in vals if ";" in x) >= .1 * len(vals) else ","
        parts = [_split_multi(x, sep) for x in vals]
        many = sum(1 for p in parts if len(p) > 1)
        if many >= max(3, .12 * len(vals)) or (many >= 2 and _MULTI_HINT.search(name)):
            opts = _merge_case([o for p in parts for o in p])
            common = {k for k, (_, c) in opts.items() if c >= max(2, .01 * len(vals))}
            if 2 <= len(common) <= MAX_CATS and len(common) >= .6 * len(opts):
                cats = [[shown[:120], sum(1 for p in parts if any(_norm(o) == k for o in p))] for k, (shown, c) in opts.items() if k in common]
                if len(common) < len(opts):
                    cats.append(["Other answers", sum(1 for p in parts if any(_norm(o) not in common for o in p))])
                v.update(kind="multi", cats=_order(cats, "multi"))
                out.append(v)
                continue
        keys = set(distinct)
        words = sum(len(x.split()) for x in vals) / len(vals)
        if len(keys) > MAX_CATS - 5 or (len(keys) > 8 and len(keys) >= .5 * len(vals)) or (_FREE.search(name) and words >= 2.5 and len(keys) >= 3):
            left.append([lab, "free answers"])
            continue
        v["cats"] = [[shown[:120], c] for (shown, c) in distinct.values()]
        _retype(v)
        shown_of = {k: s[:120] for k, (s, _) in distinct.items()}
        per_row[v["id"]] = [None if _is_missing(c) else shown_of.get(_norm(c)) for c in col]
        out.append(v)
    if not out:
        raise DataError("No question with countable answers was found in that file. Each column should be one question, and each row one respondent.")
    fix_scales(out)
    cross = cross_counts(out, per_row) if with_cross else {}
    return out, left, cross


def cross_counts(vars_, per_row, max_pairs=320):
    """Each characteristic of the respondents against each other question, as counts: so that two questions can be set
    against each other later without the rows being kept anywhere. {"va|vb": {"rows": [...], "cols": [...], "counts": [[...]]}}"""
    small = [v for v in vars_ if v["id"] in per_row and 2 <= len(v["cats"]) <= 6]
    A = [v for v in small if DEMOGRAPHIC.search(v["name"])][:8]
    B = [v for v in small if len(v["cats"]) <= 5][:60]
    out = {}
    for a in A:
        for b in B:
            if a["id"] == b["id"] or len(out) >= max_pairs:
                continue
            ra, cb = [c[0] for c in a["cats"]], [c[0] for c in b["cats"]]
            ia, ib = {x: i for i, x in enumerate(ra)}, {x: i for i, x in enumerate(cb)}
            counts = [[0] * len(cb) for _ in ra]
            for x, y in zip(per_row[a["id"]], per_row[b["id"]]):
                if x in ia and y in ib:
                    counts[ia[x]][ib[y]] += 1
            if sum(map(sum, counts)) >= 5:
                out[a["id"] + "|" + b["id"]] = {"rows": ra, "cols": cb, "counts": counts}
    return out


# ---------------------------------------------------------------- counts a person typed themselves
_COUNT_ITEM = re.compile(r"\s*(.+?)\s*(?:[:=]|\s)\s*\(?\s*(?:n\s*=\s*)?(\d{1,6})\s*\)?\s*(?:\(\s*\d{1,3}(?:\.\d+)?\s*%\s*\))?\s*$")


def parse_counts(text):
    """"Sex: Male 42, Female 78" (a line a question; answers with their counts, separated by commas or semicolons).
    -> (vars, problems): problems are lines that couldn't be read, word for word."""
    out, bad = [], []
    for raw in str(text or "").replace("\r", "").split("\n")[:400]:
        line = raw.strip()
        if not line:
            continue
        if ":" not in line:
            bad.append(line[:120])
            continue
        name, rest = line.split(":", 1)
        items = [x for x in re.split(r"[;,](?![^()]*\))", rest) if x.strip()]
        cats = []
        for it in items:
            m = _COUNT_ITEM.match(it)
            if not m or not m.group(1).strip(" -–"):
                cats = None
                break
            cats.append([re.sub(r"\s+", " ", m.group(1)).strip(" -–:=")[:120], int(m.group(2))])
        if not cats or len(cats) < 2 or len(cats) > MAX_CATS or not name.strip() or sum(c[1] for c in cats) < 1:
            bad.append(line[:120])
            continue
        multi = bool(_MULTI_HINT.search(name))
        mN = re.search(r"[\(\[]\s*n\s*=\s*(\d{1,6})\s*[\)\]]", name, re.I)
        nn = int(mN.group(1)) if mN else None
        if mN:
            name = (name[:mN.start()] + name[mN.end():]).strip()
        if nn and nn < max(c[1] for c in cats):
            bad.append(line[:120] + "  (an answer has more people than the “n” given)")
            continue
        if multi and not nn:
            bad.append(line[:120] + "  (where people could tick several answers, say how many people answered: “(n=120)” after the question)")
            continue
        if not multi and nn and nn != sum(c[1] for c in cats):
            if nn > sum(c[1] for c in cats):
                bad.append(line[:120] + "  (the answers add up to fewer than the “n” given)")
                continue
            multi = True                                      # the answers add up to more than those who answered: several could be ticked
        v = {"id": "t%d" % (len(out) + 1), "name": name[:300], "label": _label(name), "n": nn if multi else sum(c[1] for c in cats), "missing": 0,
             "kind": "multi" if multi else "single", "cats": cats, "typed": True}
        if multi:
            v["cats"] = _order(cats, "multi")
        else:
            _retype(v)
        out.append(v)
        if len(out) >= MAX_VARS:
            break
    return out, bad


# ---------------------------------------------------------------- the questions coming back from the app
def _int(x, lo=0, hi=10 ** 7):
    try:
        if isinstance(x, bool):
            return None
        i = int(x)
        return i if lo <= i <= hi and float(x) == i else None
    except (TypeError, ValueError, OverflowError):
        return None


def clean_vars(raw):
    """What the app sends back (the questions and their counts, as read_table and variables gave them) is the person's
    own data, but it has been outside this module: every value is checked, nothing is trusted, means are worked out again."""
    out, ids = [], set()
    if not isinstance(raw, list):
        return out
    for r in raw[:MAX_VARS]:
        if not isinstance(r, dict):
            continue
        vid = str(r.get("id") or "")[:12]
        if not re.fullmatch(r"[vt]\d{1,4}", vid) or vid in ids:
            continue
        kind = r.get("kind") if r.get("kind") in ("single", "yesno", "likert", "multi", "number") else "single"
        cats = []
        for c in (r.get("cats") or [])[:MAX_CATS] if isinstance(r.get("cats"), list) else []:
            if isinstance(c, (list, tuple)) and len(c) == 2 and _int(c[1]) is not None and str(c[0]).strip():
                cats.append([re.sub(r"\s+", " ", str(c[0])).strip()[:120], _int(c[1])])
        if not cats or sum(c[1] for c in cats) < 1:
            continue
        n = _int(r.get("n"), 1)
        if kind == "multi":
            if n is None or n < max(c[1] for c in cats):
                continue
        else:
            n = sum(c[1] for c in cats)
        v = {"id": vid, "name": re.sub(r"\s+", " ", str(r.get("name") or ""))[:300], "label": _label(r.get("label") or r.get("name") or ""),
             "n": n, "missing": _int(r.get("missing")) or 0, "kind": kind, "cats": cats}
        if r.get("coded"):
            v["coded"] = True
        if r.get("typed"):
            v["typed"] = True
        if kind == "number":
            ok = True
            for k in ("mean", "sd", "median", "min", "max"):
                try:
                    x = float(r.get(k))
                    ok = ok and x == x and abs(x) < 1e12
                    v[k] = x
                except (TypeError, ValueError):
                    ok = False
            if not ok or v["sd"] < 0 or not (v["min"] <= v["mean"] <= v["max"]):
                v["kind"] = "single"
                for k in ("mean", "sd", "median", "min", "max"):
                    v.pop(k, None)
        if v["kind"] != "number":
            if v["kind"] == "multi":
                v["cats"] = _order(v["cats"], "multi")
            else:
                _retype(v)
        ids.add(vid)
        out.append(v)
    return fix_scales(out)


def clean_cross(raw, vars_):
    out = {}
    if not isinstance(raw, dict):
        return out
    by = {v["id"]: v for v in vars_}
    for k, c in list(raw.items())[:400]:
        if not isinstance(k, str) or "|" not in k or not isinstance(c, dict):
            continue
        a, b = k.split("|", 1)
        if a not in by or b not in by:
            continue
        rows, cols, counts = c.get("rows"), c.get("cols"), c.get("counts")
        if not (isinstance(rows, list) and isinstance(cols, list) and isinstance(counts, list)) or not (2 <= len(rows) <= 8 and 2 <= len(cols) <= 8) or len(counts) != len(rows):
            continue
        ok = all(isinstance(r, list) and len(r) == len(cols) and all(_int(x) is not None for x in r) for r in counts)
        if not ok:
            continue
        out[k] = {"rows": [str(x)[:120] for x in rows], "cols": [str(x)[:120] for x in cols], "counts": [[_int(x) for x in r] for r in counts]}
    return out


# ---------------------------------------------------------------- which question answers which objective
_STOP = set("the a an of to and or in on for with by at is are was were be been as that this these those it its their them they "
            "how what which who whom whose why when do does did have has had you your yours i my we our among between about "
            "into than then there here not no yes if any all some most more less very can could would should may might will shall "
            "students student respondents respondent participants participant study determine assess identify examine "
            "explore describe establish investigate find out ascertain evaluate following please".split())
_SYN = [
    "aware awareness heard hear know knowledge knew known understand understanding familiar define definition",
    "source sources where obtain obtained learn learnt learned information",
    "eat eating consume consumption intake diet dietary take taking use using usage utilisation utilization practice practices practise "
    "behaviour behavior habit habits often frequency frequently",
    "barrier barriers challenge challenges stop stops prevent prevents hinder hinders hindrance difficulty difficulties obstacle obstacles "
    "constraint constraints problem problems reason reasons",
    "attitude attitudes perception perceptions perceive perceived think feel believe belief beliefs opinion opinions view views willing willingness",
    "effect effects impact impacts influence influences affect affects affected consequence consequences outcome outcomes",
    "prevalence rate rates proportion common experienced ever",
    "cope coping strategy strategies manage managing management measure measures",
    "satisfaction satisfied satisfy quality",
    "factor factors associated determinant determinants cause causes",
]
_SYN_OF = {w: "~%d" % i for i, line in enumerate(_SYN) for w in line.split()}


def _words(t):
    out = set()
    for w in re.findall(r"[a-z][a-z0-9'-]{2,}", _norm(t)):
        if w in _STOP:
            continue
        if w in _SYN_OF:
            out.add(_SYN_OF[w])
        out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def suggest_sections(vars_, objectives):
    """-> {var id: 0 for "about the respondents", k for the k-th objective (1-based)}. A first guess for the person to
    change: the characteristics at the start (or the end) of the questionnaire are the respondents'; the other questions go
    to the objectives in order (a questionnaire goes objective by objective), each to the objective it shares the most
    telling words with."""
    obj = [_words(o) for o in (objectives or []) if str(o).strip()]
    K = len(obj)
    ws = [_words(v["name"] + " " + v.get("label", "")) for v in vars_]
    df = {}
    for o in obj:
        for w in o:
            df[w] = df.get(w, 0) + 1
    idf = {w: (1.0 if K < 2 else math.log(1 + K / c) / math.log(1 + K)) * (1.6 if w.startswith("~") else 1.0) for w, c in df.items()}

    def score(i, k):
        return sum(idf.get(w, 0) for w in ws[i] & obj[k]) if K else 0.0

    def demo(i):
        return bool(DEMOGRAPHIC.search(vars_[i]["name"])) and (not K or max(score(i, k) for k in range(K)) < 1.2)
    n = len(vars_)
    sec = {}
    a = 0
    while a < n and demo(a):
        a += 1
    b = n
    while b > a and demo(b - 1):
        b -= 1
    for i in list(range(a)) + list(range(b, n)):
        sec[vars_[i]["id"]] = 0
    mid = list(range(a, b))
    if not K:
        for i in mid:
            sec[vars_[i]["id"]] = 0
        return sec
    if not mid:
        return sec
    skip, stay = .35, .05
    NEG = -1e9
    f = [[NEG] * K for _ in mid]
    back = [[0] * K for _ in mid]
    for k in range(K):
        f[0][k] = score(mid[0], k) - skip * k
    for t in range(1, len(mid)):
        for k in range(K):
            best, arg = NEG, 0
            for j in range(k + 1):
                val = f[t - 1][j] + (stay if j == k else -skip * (k - j - 1))
                if val > best:
                    best, arg = val, j
            f[t][k] = best + score(mid[t], k)
            back[t][k] = arg
    k = max(range(K), key=lambda kk: f[-1][kk] - skip * (K - 1 - kk))
    for t in range(len(mid) - 1, -1, -1):
        sec[vars_[mid[t]]["id"]] = k + 1
        k = back[t][k]
    return sec


# ---------------------------------------------------------------- the chapter's tables
def pct(n, total):
    return round(100.0 * n / total + 1e-9, dec()) if total else 0.0


def _caps(s):
    return re.sub(r"\s+", " ", str(s)).strip().upper()


_SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "nor", "of", "on", "or", "per", "the", "to", "vs", "via", "with", "from"}


def title_case(s):
    ws = re.sub(r"\s+", " ", str(s)).strip().split(" ")
    out = []
    for i, w in enumerate(ws):
        lw = w.lower()
        if i and lw in _SMALL:
            out.append(lw)
        elif (w.isupper() and len(w) > 1) or re.search(r"[a-z][A-Z]|\d", w):
            out.append(w)                                     # an abbreviation or a name written its own way: HIV, mHealth, omega-3
        else:
            out.append("-".join(p[:1].upper() + p[1:] if (j == 0 or p.lower() not in _SMALL) else p for j, p in enumerate(w.split("-"))))
    return " ".join(out)


def section_about(objective):
    """An objective without its verb, in the person's own letters: "To assess the level of awareness of X among Y" ->
    "level of awareness of X among Y" (what a sentence says the section is about)."""
    t = re.sub(r"\s+", " ", str(objective)).strip().rstrip(".")
    t = re.sub(r"^(?:to\s+)?(?:assess|determine|identify|examine|explore|describe|establish|investigate|find\s+out|ascertain|evaluate|"
               r"measure|analy[sz]e|understand|compare|estimate|document)\s+(?:the\s+)?", "", t, flags=re.I)
    t = re.sub(r"^(?:students|respondents|participants)[’']s?\s+", "", t, flags=re.I)
    return t[:160]


def section_title(objective):
    """An objective as a section's heading: "To assess the level of awareness of X among Y" -> "Level of Awareness of X Among Y"."""
    return title_case(section_about(objective))[:140] or "Findings"


def _apply_plan(vars_, plan):
    """the person's own names for questions and answers (answers given one name are one answer), and what they left out"""
    skip = set(plan.get("skip") or []) if isinstance(plan.get("skip"), list) else set()
    labels = plan.get("labels") if isinstance(plan.get("labels"), dict) else {}
    cats = plan.get("cats") if isinstance(plan.get("cats"), dict) else {}
    use, renames = [], {}
    for v in vars_:
        if v["id"] in skip:
            continue
        v = dict(v, cats=[list(c) for c in v["cats"]])
        if str(labels.get(v["id"]) or "").strip():
            v["label"] = _label(labels[v["id"]])
        m = cats.get(v["id"])
        if isinstance(m, dict) and m:
            new, order, ren = {}, [], {}
            for lab, n in v["cats"]:
                to = re.sub(r"\s+", " ", str(m.get(lab) or lab)).strip()[:120] or lab
                ren[lab] = to
                if to not in new:
                    order.append(to)
                    new[to] = 0
                new[to] = (new[to] + n) if v["kind"] != "multi" else max(new[to], n)   # (ticked answers can't be added: one person may have ticked both)
            v["cats"] = [[k, new[k]] for k in order]
            renames[v["id"]] = ren
            if v["kind"] == "multi":
                v["cats"] = _order(v["cats"], "multi")
            elif v["kind"] != "number":
                v.pop("coded", None)
                _retype(v)
        use.append(v)
    return use, renames


def table_of(vs, title, no, first="Item", means=True):
    """One table of the chapter from one or several questions. kinds: 'groups' (each question's name over its answers:
    Frequency and Percentage) and 'scale' (statements rated on one scale: the count and share of each answer, the mean
    and the standard deviation)."""
    vs = list(vs)
    if not vs:
        return None
    if len(vs) >= 2 and all(v["kind"] == "likert" for v in vs) and len({v.get("scale") for v in vs}) == 1:
        scale = _SCALE[vs[0]["scale"]]
        used = [i for i, grp in enumerate(scale) if any(_norm(c[0]) in grp for v in vs for c in v["cats"])]
        if len(used) < 3:
            used = list(range(len(scale)))
        heads = []
        for i in used:
            name = None
            for v in vs:
                for c in v["cats"]:
                    if _norm(c[0]) in scale[i]:
                        name = name or c[0]
            heads.append(name or (scale[i][0][:1].upper() + scale[i][0][1:]))
        rows = []
        for v in vs:
            cells = []
            for i in used:
                n = sum(c[1] for c in v["cats"] if _norm(c[0]) in scale[i])
                cells.append([n, pct(n, v["n"])])
            rows.append({"label": v["label"], "cells": cells, "mean": round(v["mean"], 2), "sd": round(v["sd"], 2), "n": v["n"], "var": v["id"]})
        ns = sorted({v["n"] for v in vs})
        return {"no": no, "title": title, "kind": "scale", "scale": vs[0]["scale"], "points": [i + 1 for i in used], "heads": heads, "rows": rows,
                "n": ns[0] if len(ns) == 1 else max(ns), "same_n": len(ns) == 1, "means": bool(means), "vars": [v["id"] for v in vs]}
    groups = []
    for v in vs:
        g = {"name": _caps(v["label"]), "label": v["label"], "n": v["n"], "rows": [[c[0], c[1], pct(c[1], v["n"])] for c in v["cats"]],
             "var": v["id"], "kind": v["kind"]}
        if v["kind"] == "number":
            g.update(mean=round(v["mean"], 1), sd=round(v["sd"], 1), min=v["min"], max=v["max"])
        elif v["kind"] == "likert":
            g.update(mean=round(v["mean"], 2), sd=round(v["sd"], 2), scale=v.get("scale"))
        groups.append(g)
    ns = sorted({g["n"] for g in groups})
    one_n = ns[0] if len(ns) == 1 else None
    return {"no": no, "title": title, "kind": "groups", "first": first, "groups": groups, "n": one_n if one_n else max(ns),
            "same_n": bool(one_n), "total": [one_n, 100.0] if one_n and not any(g["kind"] == "multi" for g in groups) else None,
            "vars": [v["id"] for v in vs]}


def build(vars_, plan, cross=None):
    """plan: {"objectives": [...], "sections": {var id: 0 | objective number}, "labels": {var id: label},
              "cats": {var id: {answer: new name}}, "skip": [var ids], "chapter": 4, "means": True,
              "compare": [[var a, var b], …]}
    -> {"n": respondents, "sections": [{"no": "4.1", "title", "objective": 0 | k, "tables": [table, …]}], …}"""
    plan = plan if isinstance(plan, dict) else {}
    ch = _int(plan.get("chapter"), 1, 12) or 4
    objectives = [re.sub(r"\s+", " ", str(o)).strip()[:400] for o in (plan.get("objectives") or []) if str(o).strip()][:10] if isinstance(plan.get("objectives"), list) else []
    use, renames = _apply_plan(vars_, plan)
    where = plan.get("sections") if isinstance(plan.get("sections"), dict) and plan.get("sections") else suggest_sections(use, objectives)
    where = {str(k): (_int(x, 0, 50) or 0) for k, x in where.items()}
    means = plan.get("means") is not False
    N = max((v["n"] + v.get("missing", 0) for v in use), default=0)
    sections, tno = [], [0]

    def add(title, about, objective, vs):
        if not vs:
            return
        sec = {"no": "%d.%d" % (ch, len(sections) + 1), "title": title, "about": about, "objective": objective, "tables": []}
        first = "Characteristic" if objective == 0 else "Item"
        # statements rated on one scale, standing together, share a table of their own; one alone is a plain question
        lik = [v["kind"] == "likert" for v in vs]
        rated = [lik[i] and ((i > 0 and lik[i - 1] and vs[i - 1].get("scale") == vs[i].get("scale")) or
                             (i + 1 < len(vs) and lik[i + 1] and vs[i + 1].get("scale") == vs[i].get("scale"))) for i in range(len(vs))]
        stretches, buf, buf_rated = [], [], False               # questions that may share a table, in the questionnaire's order
        for v, r in zip(vs, rated):
            same = bool(buf) and buf_rated == r and (not r or buf[-1].get("scale") == v.get("scale"))
            if buf and not same:
                stretches.append((buf, buf_rated))
                buf = []
            buf.append(v)
            buf_rated = r
        if buf:
            stretches.append((buf, buf_rated))
        runs = []
        for st, r in stretches:
            most = 12 if r else TABLE_QUESTIONS
            k = -(-len(st) // most)                               # as many tables as are needed, each about as long as the others
            size = -(-len(st) // k)
            for i in range(0, len(st), size):
                part, rows_in, cur = st[i:i + size], 0, []
                for v in part:                                    # …and none longer than a page holds
                    cost = 1 if r else len(v["cats"]) + 1
                    if cur and rows_in + cost > TABLE_ROWS:
                        runs.append(cur)
                        cur, rows_in = [], 0
                    cur.append(v)
                    rows_in += cost
                if cur:
                    runs.append(cur)
        used_title = False
        for r in runs:
            tno[0] += 1
            scale = len(r) >= 2 and all(x["kind"] == "likert" for x in r) and len({x.get("scale") for x in r}) == 1
            if len(runs) == 1:
                t, ab = title, about
            elif len(r) == 1:
                t, ab = title_case(r[0]["label"]), "“%s”" % _low(r[0]["label"])
            elif scale:
                t, ab = "Responses to Statements on " + title, "the responses to statements on " + _strip_the(about)
            elif not used_title:
                t, ab, used_title = title, about, True
            else:
                t, ab = title + " (Continued)", "more on " + _strip_the(about)
            tb = table_of(r, t, "%d.%d" % (ch, tno[0]), first, means)
            tb["about"] = ab
            sec["tables"].append(tb)
        sections.append(sec)

    rt = re.sub(r"\s+", " ", str(plan.get("respondents_title") or "")).strip()[:140]
    add(rt or "Demographic Characteristics of Respondents", _low(rt) if rt else "the demographic characteristics of respondents", 0,
        [v for v in use if where.get(v["id"], 0) == 0])
    for k, o in enumerate(objectives):
        ab = section_about(o)
        add(section_title(o), ab if re.match(r"(the|a|an|how|what|which|where|why|who|whether)\b", ab, re.I) else "the " + ab, k + 1,
            [v for v in use if where.get(v["id"], 0) == k + 1])
    add("Other Findings", "the other findings", len(objectives) + 1, [v for v in use if where.get(v["id"], 0) > len(objectives)])
    # two questions set against each other, where the person asked for it
    by = {v["id"]: v for v in use}
    for pair in (plan.get("compare") or [])[:8] if isinstance(plan.get("compare"), list) else []:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            continue
        a, b = str(pair[0]), str(pair[1])
        c = (cross or {}).get(a + "|" + b)
        flip = False
        if c is None and (cross or {}).get(b + "|" + a):
            c, flip = cross[b + "|" + a], True
        if c is None or a not in by or b not in by:
            continue
        c = _cross_named(c, renames.get(b if flip else a), renames.get(a if flip else b))
        if flip:
            c = {"rows": c["cols"], "cols": c["rows"], "counts": [list(x) for x in zip(*c["counts"])]}
        x = crosstab(c, by[a]["label"], by[b]["label"])
        if not x:
            continue
        tno[0] += 1
        x.update(no="%d.%d" % (ch, tno[0]), title="%s by %s" % (title_case(by[b]["label"]), title_case(by[a]["label"])), kind="cross", vars=[a, b],
                 about="“%s” by “%s”" % (_low(by[b]["label"]), _low(by[a]["label"])))
        sections.append({"no": "%d.%d" % (ch, len(sections) + 1), "title": "Association Between %s and %s" % (title_case(by[a]["label"]), title_case(by[b]["label"])),
                         "about": x["about"], "objective": -1, "tables": [x]})
    return {"n": N, "chapter": ch, "sections": sections, "objectives": objectives, "used": [v["id"] for v in use],
            "valid_note": any(v.get("missing") for v in use)}


def _cross_named(c, ren_rows, ren_cols):
    """a table of two questions with the person's own names for the answers (answers given one name are added together)"""
    def fold(labels, ren):
        order, idx = [], []
        for lab in labels:
            to = (ren or {}).get(lab, lab)
            if to not in order:
                order.append(to)
            idx.append(order.index(to))
        return order, idx
    rows, ri = fold(c["rows"], ren_rows)
    cols, ci = fold(c["cols"], ren_cols)
    counts = [[0] * len(cols) for _ in rows]
    for i, r in enumerate(c["counts"]):
        for j, x in enumerate(r):
            counts[ri[i]][ci[j]] += x
    return {"rows": rows, "cols": cols, "counts": counts}


# ---------------------------------------------------------------- the figures of a table, each with its row
def _fp(p):
    return ("%." + str(dec()) + "f%%") % p


def _fnum(x, dec=2):
    return ("%." + str(dec) + "f") % x


def facts(t):
    """Every figure of a table a sentence may give, each with what it is a figure OF: [{"id", "group", "label", "what",
    "text", "value"}]. The writer cites a figure by its id ("[[a1]]"); the figure itself is put in by code."""
    out = []
    if t["kind"] == "scale":
        pts = t["points"]
        for i, r in enumerate(t["rows"]):
            k = "s%d" % (i + 1)
            hi = sum(c[0] for c, p in zip(r["cells"], pts) if p >= 4)
            lo = sum(c[0] for c, p in zip(r["cells"], pts) if p <= 2)
            top = [h for h, p in zip(t["heads"], pts) if p >= 4]
            bot = [h for h, p in zip(t["heads"], pts) if p <= 2]
            if top:
                out.append({"id": k + "h", "group": r["label"], "label": " or ".join(x.lower() for x in top), "what": "pct", "text": _fp(pct(hi, r["n"])), "value": pct(hi, r["n"]), "n": hi})
            if bot:
                out.append({"id": k + "l", "group": r["label"], "label": " or ".join(x.lower() for x in bot), "what": "pct", "text": _fp(pct(lo, r["n"])), "value": pct(lo, r["n"]), "n": lo})
            if t.get("means"):
                out.append({"id": k + "m", "group": r["label"], "label": "mean", "what": "mean", "text": _fnum(r["mean"]), "value": r["mean"]})
                out.append({"id": k + "d", "group": r["label"], "label": "standard deviation", "what": "sd", "text": _fnum(r["sd"]), "value": r["sd"]})
        return out
    if t["kind"] == "cross":
        for i, r in enumerate(t["rows"]):
            for j, c in enumerate(t["cols"]):
                out.append({"id": "x%d_%d" % (i + 1, j + 1), "group": r, "label": c, "what": "pct", "text": _fp(t["row_pct"][i][j]), "value": t["row_pct"][i][j], "n": t["counts"][i][j]})
        return out
    for gi, g in enumerate(t["groups"]):
        letter = "abcdefghijklmnopqrstuvwxyz"[gi % 26] + ("" if gi < 26 else str(gi // 26))
        for ri, (lab, n, p) in enumerate(g["rows"]):
            out.append({"id": "%s%d" % (letter, ri + 1), "group": g["label"], "label": str(lab), "what": "pct", "text": _fp(p), "value": p, "n": n,
                        "multi": g["kind"] == "multi"})
        if g.get("mean") is not None:
            dec = 1 if g["kind"] == "number" else 2
            out.append({"id": letter + "m", "group": g["label"], "label": "mean", "what": "mean", "text": _fnum(g["mean"], dec), "value": g["mean"]})
            out.append({"id": letter + "d", "group": g["label"], "label": "standard deviation", "what": "sd", "text": _fnum(g["sd"], dec), "value": g["sd"]})
    return out


def numbers_of(t):
    """Every number the table holds, as text, the way a sentence may write it: for checking words against it."""
    out = set()

    def add(x, dec=None):
        if x is None:
            return
        if dec is not None:
            s = ("%." + str(dec) + "f") % float(x)
            out.add(s)
            out.add(s.rstrip("0").rstrip("."))
            if s.startswith("0."):
                out.add(s[1:])
        else:
            out.add(str(int(x)) if float(x) == int(x) else str(x))
    if t["kind"] == "scale":
        for r in t["rows"]:
            add(r["n"])
            add(r["mean"], 2)
            add(r["sd"], 2)
            for n, p in r["cells"]:
                add(n)
                add(p, 1)
    elif t["kind"] == "cross":
        for i, r in enumerate(t["counts"]):
            for j, n in enumerate(r):
                add(n)
                add(t["row_pct"][i][j], 1)
        for x in t["row_totals"] + t["col_totals"] + [t["n"], t["df"]]:
            add(x)
        add(t["chi2"], 2)
        add(t["p"], 3)
    else:
        for g in t["groups"]:
            add(g["n"])
            if g.get("mean") is not None:
                for d in (1, 2):
                    add(g["mean"], d)
                    add(g["sd"], d)
            for k in ("min", "max"):
                if g.get(k) is not None:
                    add(g[k], 1)
            for lab, n, p in g["rows"]:
                add(n)
                add(p, 1)
                for m in re.findall(r"\d+(?:\.\d+)?", str(lab)):
                    out.add(m)
    for f in facts(t):
        out.add(f["text"].rstrip("%"))
    if t.get("n"):
        add(t["n"])
    out.add(t["no"])
    for m in re.findall(r"\d+", t["no"]):
        out.add(m)
    return out


# ---------------------------------------------------------------- sentences that read a table (no AI: every figure is the table's)
def _join(parts):
    parts = [p for p in parts if p]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def _low(s):
    """a label inside a sentence: its first letter small, unless it is a name or an abbreviation"""
    s = str(s).strip()
    first = s.split(" ")[0] if s else ""
    if not s or s[1:2].isupper() or re.match(r"[A-Z][a-z]*[A-Z0-9]", first) or re.fullmatch(r"I(['’]\w+)?", first):
        return s
    return s[:1].lower() + s[1:]


def _strip_the(about):
    return re.sub(r"^the\s+", "", str(about), flags=re.I)


def read_out(t, counts=False):
    """Plain sentences that read the table: for each question its commonest answer and the rest. Every figure is one of
    the table's; nothing is judged or explained (that is the discussion's part)."""
    ref = "Table %s" % t["no"]

    def fig(p, n):
        return "%s, n = %d" % (_fp(p), n) if counts else _fp(p)
    if t["kind"] == "scale":
        hi = max(t["rows"], key=lambda r: r["mean"])
        lo = min(t["rows"], key=lambda r: r["mean"])
        pts = t["points"]
        out = ["%s presents how respondents rated each statement." % ref]
        for r in t["rows"][:12]:
            top = sum(c[0] for c, p in zip(r["cells"], pts) if p >= 4)
            names = " or ".join(h.lower() for h, p in zip(t["heads"], pts) if p >= 4)
            s = "For the statement “%s”, %s of respondents answered %s" % (r["label"], _fp(pct(top, r["n"])), names or "at the upper end of the scale")
            s += (" (mean = %s, SD = %s)." % (_fnum(r["mean"]), _fnum(r["sd"]))) if t.get("means") else "."
            out.append(s)
        if t.get("means") and hi is not lo and hi["mean"] != lo["mean"]:
            out.append("The highest mean score was for “%s” (%s) and the lowest for “%s” (%s)." % (hi["label"], _fnum(hi["mean"]), lo["label"], _fnum(lo["mean"])))
        return " ".join(out)
    if t["kind"] == "cross":
        return cross_sentences(t)
    # a table of one question is not introduced twice ("presents “X”. For “X”, …"): its sentences speak of it at once
    single = len([g for g in t["groups"] if g["rows"]]) == 1
    about = t.get("about") or _low(t["title"])
    out = ["%s presents %s%s." % (ref, "the answers to " if single and about.startswith("“") else "", about)]
    for g in t["groups"]:
        rows = g["rows"]
        if not rows:
            continue
        name = _low(g["label"])
        rk = sorted(rows, key=lambda r: -r[1])
        top = rk[0]
        lead = "" if single else "For “%s”, " % name
        if g["kind"] == "multi":
            s = lead + "where more than one answer could be given, the most common answer was %s (%s)" % (top[0], fig(top[2], top[1]))
            if len(rk) > 1:
                s += ", followed by %s" % _join(["%s (%s)" % (r[0], fig(r[2], r[1])) for r in rk[1:4]])
            s += "."
            if len(rk) > 4:
                s += " The least common was %s (%s)." % (rk[-1][0], fig(rk[-1][2], rk[-1][1]))
        else:
            tie = len(rk) > 1 and rk[1][1] == top[1]
            if top[2] > 50:
                s = lead + "the majority of respondents (%s) answered %s" % (fig(top[2], top[1]), top[0])
            elif tie:
                s = lead + "the most common answers were %s (%s) and %s (%s)" % (top[0], fig(top[2], top[1]), rk[1][0], fig(rk[1][2], rk[1][1]))
                rk = rk[1:]
            else:
                s = lead + "the largest group of respondents (%s) answered %s" % (fig(top[2], top[1]), top[0])
            rest = rk[1:]
            if len(rest) == 1:
                s += ", while %s answered %s." % (fig(rest[0][2], rest[0][1]), rest[0][0])
            elif rest:
                s += ", followed by %s." % _join(["%s (%s)" % (r[0], fig(r[2], r[1])) for r in rest[:3]])
                if len(rest) > 3:
                    s += " The least common answer was %s (%s)." % (rest[-1][0], fig(rest[-1][2], rest[-1][1]))
            else:
                s += "."
            if g["kind"] == "number":
                s += " The mean was %s (SD = %s)." % (_fnum(g["mean"], 1), _fnum(g["sd"], 1))
        out.append(s[:1].upper() + s[1:])
    return " ".join(out)


def figure_line(t, fno=None):
    """8.0 (A): one figure or several ("Figures 4.2 and 4.3 present …")"""
    if isinstance(fno, (list, tuple)):
        f = [str(x) for x in fno if x]
        if len(f) > 1:
            return "Figures %s and %s present these results graphically." % (", ".join(f[:-1]), f[-1])
        fno = f[0] if f else None
    return "Figure %s presents these results graphically." % (fno or t["no"])


def intro_line(n, who="", place="", valid_note=False):
    who = re.sub(r"\s+", " ", str(who or "")).strip() or "respondents"
    try:    # 8.6: as typed in a form ("Undergraduate students …"), lower-cased in the middle of the sentence when it is no name
        from proposal import _mid
        who = _mid(who) or who
    except Exception:
        pass
    place = re.sub(r"\s+", " ", str(place or "")).strip()
    s = "This chapter presents the results of the study using descriptive statistics, based on responses from %d %s%s." % (n, who, (" of " + place) if place else "")
    if valid_note:
        s += " Where a question was not answered by every respondent, the percentages are of those who answered it."
    return s


# ---------------------------------------------------------------- two questions against each other
def _lg(*xs):
    return sum(math.lgamma(x + 1) for x in xs)


def fisher_2x2(a, b, c, d):
    """Fisher's exact test, two-sided (the sum of the tables no more likely than the one seen)."""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    base = _lg(r1, r2, c1, n - c1) - math.lgamma(n + 1)

    def lp(x):
        return base - _lg(x, r1 - x, c1 - x, r2 - c1 + x)
    seen = lp(a)
    p = 0.0
    for x in range(max(0, c1 - r2), min(r1, c1) + 1):
        if lp(x) <= seen + 1e-9:
            p += math.exp(lp(x))
    return min(1.0, p)


def crosstab(c, a_label="", b_label=""):
    """c = {"rows", "cols", "counts"} -> the table with row percentages and the test of association worked out:
    Pearson's chi-square; where the expected counts are too small for it (Cochran's rule: more than a fifth of the cells
    below 5, or any below 1) Fisher's exact test for a two-by-two table, and for a larger one no test is given as sound."""
    rows, cols, counts = c["rows"], c["cols"], c["counts"]
    keep_r = [i for i, r in enumerate(counts) if sum(r) > 0]
    keep_c = [j for j in range(len(cols)) if sum(counts[i][j] for i in range(len(rows))) > 0]
    if len(keep_r) < 2 or len(keep_c) < 2:
        return None
    rows, cols = [rows[i] for i in keep_r], [cols[j] for j in keep_c]
    counts = [[counts[i][j] for j in keep_c] for i in keep_r]
    n = sum(map(sum, counts))
    rt = [sum(r) for r in counts]
    ct = [sum(counts[i][j] for i in range(len(rows))) for j in range(len(cols))]
    chi, small, least = 0.0, 0, 1e18
    for i in range(len(rows)):
        for j in range(len(cols)):
            e = rt[i] * ct[j] / n
            least = min(least, e)
            small += e < 5
            chi += (counts[i][j] - e) ** 2 / e
    df = (len(rows) - 1) * (len(cols) - 1)
    from stats66 import p_chi2
    p = float(p_chi2(chi, df))
    cells = len(rows) * len(cols)
    safe = not (small > .2 * cells or least < 1)
    out = {"rows": rows, "cols": cols, "counts": counts, "row_totals": rt, "col_totals": ct, "n": n,
           "row_pct": [[pct(x, rt[i]) for x in counts[i]] for i in range(len(rows))], "chi2": round(chi, 2), "df": df, "p": p,
           "small": int(small), "cells": cells, "least": round(least, 2), "safe": safe, "a": a_label, "b": b_label, "test": "chi2"}
    if not safe:
        if cells == 4:
            out.update(test="fisher", p=fisher_2x2(counts[0][0], counts[0][1], counts[1][0], counts[1][1]))
        else:
            out.update(test="none")
    out["significant"] = None if out["test"] == "none" else bool(out["p"] < .05)
    return out


def p_text(p):
    return "p < .001" if p < .0005 else "p = " + ("%.3f" % p).lstrip("0")


def cross_sentences(t):
    a, b = _low(t["a"]), _low(t["b"])
    j = max(range(len(t["cols"])), key=lambda k: t["col_totals"][k])
    parts = ["%s of the %s group" % (_fp(t["row_pct"][i][j]), r) for i, r in enumerate(t["rows"])]
    out = ["Table %s sets “%s” against “%s”." % (t["no"], b, a),
           "“%s” was the answer of %s." % (str(t["cols"][j]), _join(parts))]
    if t["test"] == "chi2":
        out.append("A chi-square test of independence showed %s association between the two, χ²(%d, N = %d) = %.2f, %s."
                   % ("a statistically significant" if t["significant"] else "no statistically significant", t["df"], t["n"], t["chi2"], p_text(t["p"])))
    elif t["test"] == "fisher":
        out.append("Because %d of the 4 cells had an expected count below 5, Fisher’s exact test was used in place of the chi-square test; it showed %s association between the two, %s."
                   % (t["small"], "a statistically significant" if t["significant"] else "no statistically significant", p_text(t["p"])))
    else:
        out.append("No test of association is reported: %d of the %d cells had an expected count below 5, too many for the chi-square test to be relied on. Joining the smaller groups would allow one."
                   % (t["small"], t["cells"]))
    return " ".join(out)
