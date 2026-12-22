"""Academic-Home 11: what a careful person looks for in a data file before any test is run on it.

    look(headers, rows, as_is)   -> [{"kind", "level", "col", "say", "t", "v"}], the most serious first
        level "fixed": the app read it another way than it was typed, and says how (the person can say "leave it as it is")
              "look":  something is probably a slip: only the person can tell, so nothing is changed
              "know":  true and worth knowing before a test is chosen (few people, many answers missing)

After Van den Broeck, Cunningham, Eeckels & Herbst (2005), Data cleaning: detecting, diagnosing, and editing data abnormalities,
PLoS Medicine 2(10): e267: screen for lack or excess of data, outliers, strange patterns; diagnose; and report what was changed.
Nothing here is written to a log, and only the notes leave the module.
"""
import math
import re

import analysis70 as A
import read11
from words11 import say

_AGE = re.compile(r"\b(?:age|edad|[âa]ge|idade)\b|العمر|عمرك|年龄|उम्र|आयु", re.I)
_PCT = re.compile(r"%|\bper\s?cent(?:age)?\b|\bporcentaje\b|\bpourcentage\b|\bporcentagem\b|百分比|نسبة|प्रतिशत", re.I)
_BETWEEN = re.compile(r"(?<!\d)([01])\s*(?:to|[-–—/]|a|à|al|até|إلى|到|से)\s*(\d{1,2})(?!\d)", re.I)
_ORDER = {"look": 0, "fixed": 1, "know": 2}


def _near(a, b):
    """how many letters apart two words are (0, 1, 2, or 3 for more), a swap of two letters counting as one"""
    if abs(len(a) - len(b)) > 2:
        return 3
    p2, prev = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            v = min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y))
            if p2 is not None and j > 1 and x == b[j - 2] and a[i - 2] == y:
                v = min(v, p2[j - 2] + 1)
            cur.append(v)
        p2, prev = prev, cur
    return min(prev[-1], 3)


def _known(k):
    return k in A._YESNO or any(k in grp for _n, sc in A.SCALES for grp in sc)


def _same_answers(cats):
    """[(the rarer way, the usual way)] of one answer typed two ways. cats: {compared: (shown, how many)}"""
    out, items = [], sorted(cats.items(), key=lambda kv: -kv[1][1])
    for k, (shown, n) in items[1:]:
        if re.search(r"\d", k):
            continue
        for big, (bshown, bn) in items:
            if bn <= n or big == k or re.search(r"\d", big):
                continue
            if len(k) == 1 and big.startswith(k) and sum(1 for o in cats if o != k and o.startswith(k)) == 1 and k.isalpha():
                out.append((shown, bshown, n))
                break
            if _known(k) and _known(big):
                continue
            allow = 2 if min(len(k), len(big)) >= 8 else 1 if min(len(k), len(big)) >= 4 else 0
            if allow and n <= .34 * bn and _near(k, big) <= allow:
                out.append((shown, bshown, n))
                break
    return out


def look(headers, rows, as_is=None):
    notes = []

    def add(kind, level, s, col=None):
        notes.append(dict(s, kind=kind, level=level, col=col))

    clean, how = read11.tidy(headers, rows, as_is, A._is_missing)
    lab = lambda name: A._label(name)[:80]
    for x in how:
        q = lab(x["name"])
        if x["kind"] == "no answer code":
            add("no answer code", "fixed", say("{code} in “{q}” was read as “no answer”, not as a number. It was typed {n} times.",
                one="{code} in “{q}” was read as “no answer”, not as a number. It was typed once.", code=x["code"].replace(",", ""), q=q, n=x["n"]), x["col"])
        elif x["kind"] == "decimal comma":
            add("decimal comma", "fixed", say("Numbers in “{q}” were read with a decimal comma: {a} is {b}.", q=q, a=x["example"], b=x["as"]), x["col"])
        elif x["kind"] == "thousands comma":
            add("thousands comma", "fixed", say("The comma in “{q}” was read as thousands: {a} is {b}.", q=q, a=x["example"], b=x["as"]), x["col"])
        elif x["kind"] == "unit":
            add("unit", "fixed", say("Words beside the numbers in “{q}” were left out: {a} is {b}.", q=q, a=x["example"], b=x["as"]), x["col"])
        elif x["kind"] == "mixed units":
            add("mixed units", "look", say("“{q}” mixes {a} with {b}. Write every answer in one of them, or the numbers can’t be compared.", q=q, a=x["units"][0], b=x["units"][1]), x["col"])
        elif x["kind"] == "two styles":
            add("two styles", "look", say("“{q}” has numbers with a decimal comma and numbers with a decimal point. Check that {a} was read rightly.", q=q, a=x["example"]), x["col"])
    n = len(clean)
    use, ratings, answered = [], [], [0] * n
    asked = 0
    for j, name in enumerate(headers):
        cid, q = "v%d" % (j + 1), lab(name)
        col = [r[j] if j < len(r) else "" for r in clean]
        have = [(i, v) for i, v in enumerate(col) if not A._is_missing(v)]
        if not have or A._TECH.match(name) or ((A._PERSONAL.search(name) or read11.personal(name)) and not A.DEMOGRAPHIC.search(name)):
            continue
        use.append(j)
        asked += 1
        for i, _v in have:
            answered[i] += 1
        gone = n - len(have)
        if n >= 10 and gone >= .2 * n:
            add("many missing", "know", say("{p}% of people gave no answer to “{q}”. If those who left it out differ from the rest, results on it lean one way.", p=int(round(100.0 * gone / n)), q=q), cid)
        nums = [(i, A._num(v)) for i, v in have]
        good = [x for _i, x in nums if x is not None]
        if len(good) >= .8 * len(have) and len(good) >= 3:
            bad = [v for (_i, v), (_k, x) in zip(have, nums) if x is None]
            if bad:
                add("not a number", "look", say("{n} answers in “{q}” aren’t numbers and were left out, such as “{a}”.", one="1 answer in “{q}” isn’t a number and was left out: “{a}”.", n=len(bad), q=q, a=str(bad[0])[:40]), cid)
            _numbers(add, cid, q, name, good)
            whole = all(x == int(x) for x in good)
            if whole and 1 <= min(good) and max(good) <= 7 and len(set(good)) >= 3 and not _AGE.search(name):
                ratings.append(j)
            if len(set(good)) == 1 and len(good) >= 5:
                add("one answer", "know", say("Everyone gave the same answer to “{q}”, so it can’t be compared with anything.", q=q), cid)
            continue
        cats = A._merge_case([v for _i, v in have])
        if len(cats) == 1 and len(have) >= 5:
            add("one answer", "know", say("Everyone gave the same answer to “{q}”, so it can’t be compared with anything.", q=q), cid)
        if len(cats) <= 40:
            for rare, usual, k in _same_answers(cats)[:3]:
                add("same answer", "look", say("“{a}” and “{b}” in “{q}” look like one answer typed two ways, and are counted apart. Make them the same in your file.", a=rare, b=usual, q=q), cid)
            if A._scale_of(set(cats)) and len(cats) >= 3:
                ratings.append(j)
    _people(add, clean, use, ratings, answered, asked, n)
    notes.sort(key=lambda x: _ORDER[x["level"]])
    return notes[:40]


def _numbers(add, cid, q, name, xs):
    lo, hi, why = None, None, None
    if _AGE.search(name):
        lo, hi, why = 0, 120, "age"
    elif _PCT.search(name) and sum(1 for x in xs if 0 <= x <= 100) >= .9 * len(xs):
        lo, hi, why = 0, 100, "percent"
    else:
        m = _BETWEEN.search(name)
        if m and int(m.group(2)) in (3, 4, 5, 6, 7, 9, 10):
            lo, hi, why = int(m.group(1)), int(m.group(2)), "scale"
        else:
            whole = [x for x in xs if x == int(x) and 1 <= x <= 5]
            if len(xs) >= 20 and len(whole) >= .93 * len(xs) and len(set(whole)) >= 3:
                lo, hi, why = 1, max(whole), "scale"
    if lo is not None:
        off = sorted({x for x in xs if x < lo or x > hi}, key=lambda x: -abs(x))
        if off and sum(1 for x in xs if x < lo or x > hi) <= .1 * len(xs) + 1:
            a = read11._text(off[0])
            if why == "age":
                add("impossible", "look", say("An age of {a} can’t be right (“{q}”). It is still counted: correct it in your file.", a=a, q=q), cid)
            elif why == "percent":
                add("impossible", "look", say("{a} is outside 0 to 100 (“{q}”). It is still counted: correct it in your file.", a=a, q=q), cid)
            else:
                add("impossible", "look", say("{a} is not on the scale of “{q}”, {lo} to {hi}. It is still counted: correct it in your file.", a=a, q=q, lo=int(lo), hi=int(hi)), cid)
            return
    if len(xs) >= 10:
        # far on the numbers themselves and, for amounts that can only be above nought (money, days), far as multiples too:
        # a few large incomes are how incomes are, not slips
        s = sorted(xs)
        med = s[len(s) // 2]

        def middle(ys):                          # worked out once: a file may hold 20,000 rows
            m = ys[len(ys) // 2]
            return m, sorted(abs(y - m) for y in ys)[len(ys) // 2]

        def away(mid, x):
            return .6745 * abs(x - mid[0]) / mid[1] if mid[1] > 0 else 0.0
        plain, logs = middle(s), middle([math.log(x) for x in s]) if s[0] > 0 else None
        far = [x for x in s if away(plain, x) > 10 and (logs is None or away(logs, math.log(x)) > 6)]
        if far and len(far) <= max(1, .02 * len(s)):
            add("far away", "look", say("{a} in “{q}” is very far from the other answers (their middle is {b}). Check that it was typed rightly.", a=read11._text(max(far, key=lambda x: abs(x - med))), b=read11._text(med), q=q), cid)


def _people(add, rows, use, ratings, answered, asked, n):
    # ---- the same row twice, when that many same answers can't be by chance
    if len(use) >= 4 and n >= 4:
        keys = [tuple(A._norm(r[j]) if j < len(r) else "" for j in use) for r in rows]
        chance = n * (n - 1) / 2.0
        for k in range(len(use)):
            count = {}
            for key in keys:
                count[key[k]] = count.get(key[k], 0) + 1
            chance *= sum((c / float(n)) ** 2 for c in count.values())
        seen, twice = {}, []
        for i, key in enumerate(keys):
            if sum(1 for x in key if x) < 4:
                continue
            if key in seen:
                twice.append((seen[key], i))
            else:
                seen[key] = i
        if twice and chance < .5:
            a, b = twice[0]
            add("same rows", "look", say("{n} rows are the same as another row in every answer, such as answers {a} and {b}. If someone was entered twice, delete the copy.",
                one="1 row is the same as another in every answer: answers {a} and {b}. If someone was entered twice, delete the copy.", n=len(twice), a=a + 1, b=b + 1))
    if len(ratings) >= 6:
        flat = 0
        for r in rows:
            xs = [A._norm(r[j]) for j in ratings if j < len(r) and not A._is_missing(r[j])]
            if len(xs) >= 6 and len(set(xs)) == 1:
                flat += 1
        if flat >= max(2, .02 * n):
            add("same all the way", "know", say("{n} people gave the same answer to all {k} rating questions. They may not have read them.", n=flat, k=len(ratings)))
    if asked >= 4:
        half = sum(1 for a in answered if a < .5 * asked)
        if half:
            add("half empty", "know", say("{n} people answered fewer than half of the questions.", one="1 person answered fewer than half of the questions.", n=half))
    if n < 30:
        add("few people", "know", say("There are {n} people in this file. With so few, only large differences can show, and a result can change with one more person.", n=n))


def summary(notes):
    c = {k: sum(1 for x in notes if x["level"] == k) for k in _ORDER}
    return dict(c, all=len(notes))
