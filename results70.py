"""Academic-Home 7.0: writing a research project's results, discussion, conclusion and recommendations.

The owner, 28 Nov 2026: "Add data analysis and results writing and also discussion to the research tools. Make it like the
attached document unless users have and want it their own way."

THE RULE THIS MODULE KEEPS: a figure of the person's results is never written by the writer. Every figure is counted by
code (analysis70) and has a token ("[[a1]]"; "[[2:a1]]" when several tables are in play). The writer puts the token where
the figure belongs; fill() puts the figure in, and takes the text only when
  - every token is one of the tables' own,
  - each stands with the answer it belongs to (the answer's words, or for Yes / No / Not sure the sentence's own sense),
    and with its own question where several questions share their answers,
  - "the majority", "most", "the most common", "the least common", "followed by", "more … than" agree with the figures,
  - no other number is written (but those in the questions' and answers' own words), no share is put in words ("a third"),
    and nothing is cited (a results chapter cites nobody).
A text that fails is asked for once more with what was wrong; if it fails again the plain sentences the code writes
itself (analysis70.read_out) stand. Nothing here calls the AI: the prompts and the checks are here, the calls in app.py.
"""
import re

import analysis70 as A

TOKEN = re.compile(r"\[\[\s*(?:(\d{1,2})\s*:\s*)?([a-z][a-z0-9_]{0,7})\s*\]\]")
_SENT_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(\[])")
_STOP = set("the a an of to and or in on for with by at is are was were be been as that this these those it its their them they "
            "who whom whose which what when where how why do does did have has had you your i my we our among between about than then "
            "there here if any all some very can could would should may might will shall respondents respondent participants "
            "participant students student people answered answer said reported indicated stated chose named gave given".split())
_NEG = re.compile(r"\b(not|no|never|none|neither|nor|without|unable|unaware|unsure|uncertain|undecided|unfamiliar|unwilling|unvaccinated|"
                  r"unknown|lack(?:ed|ing|s)?|fail(?:ed|s)?|disagree(?:d|s)?|denied|absent|absence)\b|n['’]t\b", re.I)
_UNSURE = re.compile(r"\b(unsure|not\s+sure|uncertain|undecided|did\s+not\s+know|do\s+not\s+know|didn['’]t\s+know|don['’]t\s+know|not\s+certain|"
                     r"could\s+not\s+say|no\s+idea|maybe)\b", re.I)
_MAJ = re.compile(r"\b(majority|most\s+(?:of\s+(?:the\s+|them\b))?(?:respondents|participants|students|people|of\s+them|nurses|teachers|"
                  r"women|men|mothers|patients|workers|farmers|pupils|staff|households|clients|customers|traders)|more\s+than\s+half|over\s+half|"
                  r"greater\s+part|bulk)\b", re.I)
_MIN = re.compile(r"\b(minority|less\s+than\s+half|fewer\s+than\s+half|under\s+half)\b", re.I)
_TOP = re.compile(r"\b(most\s+common(?:ly)?|commonest|most\s+frequent(?:ly)?|most\s+often|most\s+popular|most\s+widely|most\s+cited|leading|highest|"
                  r"largest|greatest|top|predominant|main|chief|principal|biggest)\b", re.I)
_LOW = re.compile(r"\b(least\s+common(?:ly)?|least\s+frequent(?:ly)?|least\s+often|least\s+popular|least\s+cited|lowest|smallest|fewest|rarest)\b", re.I)
_FRACTION = re.compile(r"\b(half|halves|thirds?|quarters?|fifths?|sixths?|tenths?|twice|double[ds]?|triple[ds]?|two-thirds|three-quarters|"
                       r"(?:one|two|three|four|five|six|seven|eight|nine)\s+(?:in|out\s+of)\s+(?:every\s+)?(?:two|three|four|five|six|seven|eight|nine|ten|\d+))\b", re.I)
_ALL = re.compile(r"\b(all|every\s+one\s+of|each\s+of)\s+(?:of\s+)?(?:the\s+)?(?:respondents|participants|students)\b", re.I)
_CITE = re.compile(r"\(\s*[A-Z][A-Za-z’'\-]+(?:\s+(?:et\s+al\.?|and|&)\s*[A-Za-z’'\-]*)*,?\s+(?:19|20)\d\d[a-z]?\s*[),;]|\bet\s+al\b\.?|\[\d{1,3}\]")
_MORE = re.compile(r"\b(more|higher|greater|larger|bigger|better|above|exceed(?:ed|s|ing)?|outnumber(?:ed|s|ing)?)\b", re.I)
_LESS = re.compile(r"\b(fewer|less|lower|smaller|below|under|behind)\b", re.I)
HEDGE = re.compile(r"\b(may|might|could|can\b|suggests?|suggesting|appears?|seems?|possibly|perhaps|likely|points?\s+to|indicates?|implies|"
                   r"imply|plausibl[ey]|tends?\s+to|potentially)\b", re.I)


def _stem(p):
    if len(p) > 4 and p.endswith("ies"):
        return p[:-3] + "y"
    if len(p) > 4 and p.endswith(("sses", "shes", "ches", "xes", "zes")):
        return p[:-2]
    if len(p) > 3 and p.endswith("s") and not p.endswith(("ss", "us", "is")):
        return p[:-1]
    return p


def _stems(text):
    out = set()
    for w in re.findall(r"[a-z]+(?:[-’'][a-z]+)*|\d+(?:\.\d+)?", A._norm(text)):
        if w in _STOP:
            continue
        if w[0].isdigit():
            out.add(w)
            continue
        for part in re.split(r"[-’']", w):
            if len(part) >= 2 and part not in _STOP:
                out.add(_stem(part))
    return out


def _same(a, b):
    """two words that are one word in another form: Christian / Christianity, Muslim / Muslims, marry / married"""
    if a == b:
        return True
    if a[0].isdigit() or b[0].isdigit():
        return False
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n >= 5 and n * 10 >= 6 * max(len(a), len(b))


def _hits(span_stems, label):
    """how much of an answer's own words a span says: 0 when a number of the answer is missing, else the share of its
    words that are there (1.0 for an answer that is only numbers)."""
    want = _stems(label)
    if not want:
        return 0.0
    nums = {w for w in want if w[0].isdigit()}
    words = want - nums
    if nums and not nums <= span_stems:
        return 0.0
    if not words:
        return 1.0
    return sum(1 for w in words if any(_same(w, x) for x in span_stems)) / float(len(words))


def _mentions(span_stems, label):
    """Does the span name this answer? Every number of it, and at least half of its words."""
    return _hits(span_stems, label) >= .5


def token_list(tables):
    """-> ({token id: fact}, the lines that show the writer each token). Several tables: ids "2:a1" (the table's place)."""
    many = len(tables) > 1
    by, lines = {}, []
    for ti, t in enumerate(tables):
        pre = ("%d:" % (ti + 1)) if many else ""
        fs = A.facts(t)
        lines.append("TABLE %s: %s (n = %s)" % (t["no"], t["title"], t.get("n")))
        seen_group = None
        groups = {}
        for f in fs:
            groups.setdefault(f["group"], []).append(f)
        for f in fs:
            f = dict(f, table=ti, tid=pre + f["id"], group_size=len(groups[f["group"]]))
            pcts = [x["value"] for x in groups[f["group"]] if x["what"] == "pct"]
            f["gmax"], f["gmin"] = (max(pcts), min(pcts)) if pcts else (None, None)
            by[f["tid"]] = f
            if f["group"] != seen_group:
                seen_group = f["group"]
                multi = any(x.get("multi") for x in groups[f["group"]])
                lines.append("  %s%s" % (f["group"], " (more than one answer could be given: the shares are of respondents)" if multi else ""))
            if f["what"] == "pct":
                mark = "  (the largest)" if f["value"] == f["gmax"] and len(pcts) > 1 and pcts.count(f["gmax"]) == 1 else ""
                lines.append("    [[%s]]  %s — %s%s" % (f["tid"], f["label"], f["text"], mark))
            else:
                lines.append("    [[%s]]  %s — %s" % (f["tid"], f["label"], f["text"]))
    return by, lines


WRITER_RULES = (
    "HOW TO GIVE A FIGURE: never write a figure yourself. Each figure has a token, like [[a1]]. Put the token, in brackets, "
    "straight after the words it belongs to, and the figure will be set in its place: \"Females formed the majority of "
    "respondents ([[b2]])\", \"most had heard of it ([[a1]]), while a smaller group had not ([[a2]])\". Name each answer in "
    "the table's own words beside its token, and name the question it answers when several questions share their answers. "
    "Use only tokens from the list; you need not use them all. Write no number of your own, in digits or in words (no "
    "\"half\", \"a third\", \"one in five\", \"twice\"), and do not use \"respectively\".\n"
    "Say \"the majority\" or \"most\" only of a share above 50%; for the largest share at or below 50% say \"the largest "
    "group\". Say \"the most common\" only of the largest share of its question and \"the least common\" only of the smallest.\n"
    "Write in the past tense, in plain formal British English, as a careful student would: clear, varied sentences, no "
    "stock phrases, no headings, no lists, no line breaks. Cite no author and no other study."
)


def table_prompt(table, who=""):
    """(system, user) for the one paragraph that reads a table of chapter four."""
    by, lines = token_list([table])
    system = (
        "You are writing ONE paragraph of CHAPTER FOUR (RESULTS) of a research project report: the paragraph that reads Table "
        + table["no"] + " for the reader, placed just above the table.\n\n" + WRITER_RULES + "\n\n"
        "Begin by naming the table (\"Table " + table["no"] + " presents …\", \"As shown in Table " + table["no"] + ", …\" or \"Table "
        + table["no"] + " shows that …\"). Give the main finding of each question (its largest answer), what follows it, and "
        "anything a reader should notice (a very small group, a near tie, a contrast between two questions). Three to six "
        "sentences. Report only: do not explain the findings, judge them or say what should be done (that belongs to the "
        "discussion)." + ((" The people who answered are " + who + ".") if who else ""))
    return system, "\n".join(lines) + "\n\nWrite the paragraph.", by


def _allowed_numbers(tables):
    ok = set()
    for t in tables:
        ok.add(t["no"])
        ok.update(re.findall(r"\d+(?:\.\d+)?", t["no"] + " " + t.get("title", "")))
        if t.get("n"):
            ok.add(str(t["n"]))
        if t["kind"] == "scale":
            for r in t["rows"]:
                ok.update(re.findall(r"\d+(?:\.\d+)?", r["label"]))
                ok.add(str(r["n"]))
        elif t["kind"] == "cross":
            for x in list(t["rows"]) + list(t["cols"]) + [t.get("a", ""), t.get("b", "")]:
                ok.update(re.findall(r"\d+(?:\.\d+)?", str(x)))
            ok.add(str(t["n"]))
        else:
            for g in t["groups"]:
                ok.add(str(g["n"]))
                ok.update(re.findall(r"\d+(?:\.\d+)?", g["label"]))
                for lab, _, _ in g["rows"]:
                    ok.update(re.findall(r"\d+(?:\.\d+)?", str(lab)))
    return ok


def _tidy(text):
    t = str(text or "").replace("\r", " ")
    t = re.sub(r"^\s*(?:#{1,6}\s*|\*\*|__)", "", t.strip())
    t = re.sub(r"\*\*|__|`", "", t)
    t = re.sub(r"\s*\n+\s*", " ", t)
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    t = t.strip("\"“”")
    return t


def _polarity_ok(label, span, own_words):
    """Yes / No / Not sure are not said in a sentence: its own sense says them ("had heard", "had not heard", "were unsure")."""
    k = A._norm(label)
    s = span
    for w in own_words:                                         # a "no" or "not" that is part of the question's own words says nothing
        s = re.sub(r"\b" + re.escape(w) + r"\b", " ", s, flags=re.I)
    if A._YESNO.get(k) == 2 or k in ("not sure", "maybe", "unsure"):
        return bool(_UNSURE.search(s))
    if k == "no":
        return bool(_NEG.search(s)) and not _UNSURE.search(s)
    if k == "yes":
        return not _NEG.search(s) and not _UNSURE.search(s)
    return None


def fill(text, tables, min_words=25, max_words=320, need_table_name=True, counts=False):
    """The writer's text with its tokens -> (the text with the figures in, []) or (None, [what was wrong, in words])."""
    tables = list(tables)
    by, _ = token_list(tables)
    t = _tidy(text)
    why = []
    if not t:
        return None, ["nothing was written"]
    n_words = len(re.findall(r"[A-Za-z’'-]+", TOKEN.sub(" ", t)))
    if n_words < min_words:
        why.append("it is too short")
    if n_words > max_words:
        why.append("it is too long")
    if _CITE.search(t):
        why.append("it cites an author or another study")
    if need_table_name and len(tables) == 1 and ("Table " + tables[0]["no"]) not in t:
        why.append("it does not name Table " + tables[0]["no"])
    found = list(TOKEN.finditer(t))
    if not found:
        why.append("it gives no figure of the table")
    unknown = sorted({m.group(0) for m in found if ((m.group(1) + ":") if m.group(1) else "") + m.group(2) not in by})
    if unknown:
        why.append("it uses tokens that are not in the list: " + ", ".join(unknown[:4]))
    bare = TOKEN.sub(" ", t)
    ok_nums = _allowed_numbers(tables)
    stray = [x for x in re.findall(r"\d+(?:\.\d+)?", bare) if x not in ok_nums]
    if stray:
        why.append("it writes a number of its own (" + ", ".join(sorted(set(stray))[:4]) + ")")
    if _FRACTION.search(bare):
        why.append("it puts a share in words (“" + _FRACTION.search(bare).group(0) + "”)")
    if re.search(r"\brespectively\b", bare, re.I):
        why.append("it uses “respectively”")
    if why:
        return None, why
    # ---- each token with the words it belongs to
    sents = []
    pos = 0
    for part in _SENT_END.split(t):
        at = t.index(part, pos)
        sents.append((at, at + len(part), part))
        pos = at + len(part)
    labels_of = {}                                              # (table, group) -> [(label, fact)]
    for f in by.values():
        labels_of.setdefault((f["table"], f["group"]), []).append(f)
    group_words = {k: _stems(k[1]) for k in labels_of}
    for m in found:
        tid = ((m.group(1) + ":") if m.group(1) else "") + m.group(2)
        f = by[tid]
        a, b, sent = next(s for s in sents if s[0] <= m.start() < s[1])
        before = [x for x in found if a <= x.start() < m.start()]
        after = [x for x in found if m.end() <= x.start() < b]
        span_b = t[(before[-1].end() if before else a):m.start()]
        nxt = after[0].start() if after else b
        # (11: a figure set between commas, "most of the students, [[a2]], did not smoke": its words go on past the comma)
        frm = m.end() + (1 if t[m.end():m.end() + 1] == "," and span_b.rstrip().endswith(",") else 0)
        cut = re.search(r"[,;:]|\b(?:while|whereas|but|although|though)\b", t[frm:nxt])
        span_a = t[frm:(frm + cut.start()) if cut else nxt]
        key = (f["table"], f["group"])
        sibs = labels_of[key]
        gw = group_words[key]
        shared = [k for k in labels_of if k != key and any(A._norm(x["label"]) == A._norm(f["label"]) for x in labels_of[k])]

        def bound(span):
            """does this span say the token's own answer (and no other answer of its question, nearer to the token)?"""
            st = _stems(span)
            if f["what"] in ("mean", "sd"):
                return bool(re.search(r"\b(mean|average)\b", span, re.I)) if f["what"] == "mean" else bool(re.search(r"\b(SD|standard\s+deviation)\b", span, re.I))
            pol = _polarity_ok(f["label"], span, [w for w in re.findall(r"[a-z’']+", A._norm(f["group"])) if _NEG.fullmatch(w)]) if A._norm(f["label"]) in A._YESNO else None
            if pol is not None:
                return pol
            if f["id"].endswith(("h", "l")) and f["id"].startswith("s"):          # a rating scale's upper or lower answers
                low = bool(re.search(r"\b(disagree\w*|never|rarely|seldom|poor|dissatisfied|unlikely|low|not\s+important)\b", span, re.I))
                return low if f["id"].endswith("l") else not low
            if not _mentions(st, f["label"]):
                return False
            # another answer of the same question named nearer the token than its own?
            def last_at(label):
                best = -1
                want = _stems(label)
                for mm in re.finditer(r"[a-z]+|\d+(?:\.\d+)?", A._norm(span)):
                    w = mm.group(0) if mm.group(0)[0].isdigit() else _stem(mm.group(0))
                    if any(_same(w, x) for x in want):
                        best = max(best, mm.start())
                return best
            mine = last_at(f["label"])
            for x in sibs:
                if x is f or x["what"] != "pct" or A._norm(x["label"]) == A._norm(f["label"]):
                    continue
                xs = _stems(x["label"])
                if xs <= _stems(f["label"]) or xs <= gw:      # (an answer whose words are the question's own words, "Often" in
                    continue                                  #  "How often do you…", can't be told from the question being named)
                if _mentions(st, x["label"]) and last_at(x["label"]) > mine:
                    return False
            return True

        if bound(span_b):
            claim = span_b
        elif not _stems(span_b) & {w for x in sibs for w in _stems(x["label"])} and bound(span_a):
            claim = span_a
        else:
            why.append("the figure %s does not stand with its own answer (“%s”%s)" % (m.group(0), f["label"], (" of “" + f["group"] + "”") if f["group_size"] else ""))
            continue
        # ---- its own question, where several questions share this answer (Yes, No, Agree …)
        if shared:
            ctx = _stems(claim) | _stems(sent if len(_stems(claim) & gw) == 0 else claim)
            common = set.intersection(gw, *[group_words[k] for k in shared]) if shared else set()
            mine_n = len((gw - common) & ctx)
            other = max(len((group_words[k] - common) & ctx) for k in shared)
            if (gw - common) and mine_n == 0 or mine_n < other:
                why.append("the figure %s is not said of its own question (“%s”)" % (m.group(0), f["group"]))
                continue
        # ---- the words round it agree with the figure
        if f["what"] == "pct":
            v = f["value"]
            if _MAJ.search(claim) and not v > 50:
                why.append("“%s” is said of %s, which is not above half" % (_MAJ.search(claim).group(0), f["text"]))
            if _MIN.search(claim) and not v < 50:
                why.append("“%s” is said of %s, which is not below half" % (_MIN.search(claim).group(0), f["text"]))
            if _LOW.search(claim) and f["gmin"] is not None and v > f["gmin"]:
                why.append("“%s” is said of %s, which is not the smallest of its question" % (_LOW.search(claim).group(0), f["text"]))
            elif (_TOP.search(claim) and not _LOW.search(claim) and f["gmax"] is not None and v < f["gmax"]
                  and not re.search(r"\b(next|second|third|fourth|another|also|one\s+of\s+the|among\s+the)\b[\w\s-]{0,12}$", claim[:_TOP.search(claim).start()], re.I)):
                why.append("“%s” is said of %s, which is not the largest of its question" % (_TOP.search(claim).group(0), f["text"]))
            if _ALL.search(claim) and v < 100:
                why.append("“all” is said of %s" % f["text"])
            if before and re.search(r"\bfollowed\s+by\b", span_b, re.I):
                pf = by.get(((before[-1].group(1) + ":") if before[-1].group(1) else "") + before[-1].group(2))
                if pf and pf["what"] == "pct" and (pf["table"], pf["group"]) == key and v > pf["value"]:
                    why.append("“followed by” goes from %s up to %s" % (pf["text"], f["text"]))
            if before and re.search(r"\bthan\b", span_b, re.I):
                pf = by.get(((before[-1].group(1) + ":") if before[-1].group(1) else "") + before[-1].group(2))
                lead = t[(before[-2].end() if len(before) > 1 else a):before[-1].start()] + " " + span_b
                if pf and pf["what"] == "pct":
                    if _MORE.search(lead) and not _LESS.search(lead) and not pf["value"] > v:
                        why.append("it says %s is more than %s" % (pf["text"], f["text"]))
                    elif _LESS.search(lead) and not _MORE.search(lead) and not pf["value"] < v:
                        why.append("it says %s is less than %s" % (pf["text"], f["text"]))
    if why:
        return None, why[:6]
    def put(m):
        f = by[((m.group(1) + ":") if m.group(1) else "") + m.group(2)]
        return ("%s, n = %d" % (f["text"], f["n"])) if (counts and f["what"] == "pct" and f.get("n") is not None) else f["text"]
    out = TOKEN.sub(put, t)
    out = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", out))
    try:                                                        # the statistics checker reads the finished text as it would anyone's
        import stats66
        for s in _SENT_END.split(out):
            notes = [n for n in stats66.problems(s) if n.get("kind") != "tests"]
            if notes:
                return None, ["the finished sentence does not agree with its own figures: " + str(notes[0].get("note", ""))[:160]]
    except Exception:
        pass
    return out, []


def again_ask(why):
    return ("Your paragraph could not be used: " + "; ".join(why[:5]) + ". Write it again, keeping every rule: each figure only by "
            "its token, in brackets straight after the words it belongs to.")


# ---------------------------------------------------------------- chapter five
def finding_prompt(section, title=""):
    """(system, user, tokens) for the sentence or two of the discussion that state what the study itself found on an objective."""
    by, lines = token_list(section["tables"])
    system = (
        "You are writing the opening of one part of the DISCUSSION (Chapter Five) of a research project report"
        + ((" titled \"" + title + "\"") if title else "") + ". This part discusses: " + section["title"] + ".\n\n"
        "Write ONE or TWO sentences that state the key findings of THIS study on it, the two or three figures that matter "
        "most, beginning \"This study found that …\" or \"The study found that …\".\n\n" + WRITER_RULES +
        "\nDo not name a table. Do not explain or compare yet: the sentences that follow will do that.")
    return system, "\n".join(lines) + "\n\nWrite the one or two sentences.", by


def conclusion_prompt(sections, title="", objective=""):
    tables = [t for s in sections for t in s["tables"]]
    by, lines = token_list(tables)
    system = (
        "You are writing the CONCLUSION (section 5.2) of a research project report" + ((" titled \"" + title + "\"") if title else "")
        + ". " + (("The study set out: " + objective + ". ") if objective else "") + "\n\n"
        "Write ONE paragraph of five to seven sentences: what the study set out to do (one sentence), then the main finding on "
        "each objective in the order of the tables, in plain words, with at most four figures in all, and a last sentence on "
        "what these findings together point to. Conclude only from the tables below: nothing that they do not show.\n\n" + WRITER_RULES +
        "\nDo not name a table and write no recommendation (they follow in their own section).")
    return system, "\n".join(lines) + "\n\nWrite the conclusion.", by, tables


RECS_MARKS = ("institution", "people", "research")


def recommendations_prompt(sections, title="", place="", who=""):
    """The recommendations hold no figure and no fact of their own: they follow from the findings given."""
    heads = "\n".join("- %s" % s["title"] for s in sections if s.get("objective", 0) > 0)
    system = (
        "You are writing the RECOMMENDATIONS (section 5.3) of a research project report" + ((" titled \"" + title + "\"") if title else "")
        + ". Each recommendation must follow from one of the findings given below, be something its reader can act on, and be "
        "one sentence. Write no figure, no percentage, no number, no citation and no new fact.\n\n"
        "Write three groups, each after its marker on a line of its own, each a list of TWO or THREE recommendations, one per "
        "line, with no numbering:\n"
        "⟦institution⟧ for " + (place or "the institution or authority the study concerns") + " (what it should do)\n"
        "⟦people⟧ for " + (who or "the people the study is about") + " (what they should do)\n"
        "⟦research⟧ for future research (what should be studied next, and how, given this study's limits: one place, the "
        "people it reached, what was asked)\n"
        "Plain formal British English; \"should\", not \"must\". What the study looked at:\n" + heads)
    return system


def recommendations_parse(raw):
    """-> {"institution": [...], "people": [...], "research": [...]} (each a list of sentences; a line with a figure or a
    citation is left out)."""
    out = {k: [] for k in RECS_MARKS}
    cur = None
    for line in str(raw or "").replace("\r", "").split("\n"):
        m = re.match(r"\s*⟦\s*(\w+)\s*⟧\s*(.*)$", line)
        if m:
            cur = m.group(1).lower() if m.group(1).lower() in out else None
            line = m.group(2)
        s = re.sub(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*", "", line).strip().strip("*_ ")
        if not cur or len(s) < 25 or len(s) > 420:
            continue
        if re.search(r"\d", s) or _CITE.search(s) or _FRACTION.search(s) or "%" in s:
            continue
        if not s.endswith((".", "!", "?")):
            s += "."
        if s not in out[cur] and len(out[cur]) < 4:
            out[cur].append(s[:1].upper() + s[1:])
    return out


def meaning_ok(sentence):
    """The one sentence that says what a finding may mean is the writer's reading, not a fact: it must say so (may, might,
    suggests …), give no figure, cite nobody and be one sentence."""
    s = _tidy(sentence)
    if not s or len(s.split()) < 8 or len(s.split()) > 60:
        return None
    if re.search(r"\d|%", s) or _CITE.search(s) or _FRACTION.search(s) or TOKEN.search(s):
        return None
    if len(_SENT_END.split(s)) > 1 or not HEDGE.search(s):
        return None
    if re.search(r"\b(proves?|proven|confirms?|demonstrates?\s+that|establish(?:es|ed)\s+that|clearly\s+shows?|undoubtedly|certainly|definitely|without\s+(?:a\s+)?doubt)\b", s, re.I):
        return None
    return s if s.endswith((".", "!", "?")) else s + "."


def discussion_rules(cs_name, cs_example):
    """What the cited sentences of a discussion part must keep to (beside the rules every cited piece keeps)."""
    return (
        "Each part discusses ONE finding of the study (given under THE STUDY'S OWN FINDINGS) beside the listed sources: two to "
        "four sentences that say which studies found something similar and which found something different, where and among "
        f"whom, each sentence with its {cs_name} citation, e.g. {cs_example}. Speak of the study's own result as \"this finding\", "
        "\"the level found here\" or \"the present study\": NEVER repeat any of its figures and never write a figure for it. "
        "Give a source's figure exactly as the source gives it. Say a source \"agrees\", \"is consistent with\" or \"differs "
        "from\" this finding only where its own result says so; do not say that one figure is higher or lower than another. "
        "If no listed source speaks to a finding, write for that part the single line: (none)")


# ---------------------------------------------------------------- 8.0: how the tables and figures look (the person's choice)
# The owner, 5 Dec 2026 18:59: "The research should be able to choose which type of figure, table Style they want as well as
# other related features in their research work". What is chosen changes how the tables and figures are set out, never a
# figure: every number is still counted from the person's data. Left unsaid, each is as his reference document sets them.
FIG_KINDS = ("auto", "column", "bar", "pie", "donut", "line", "stacked", "clustered", "none")
PRESENT_DEFAULT = {"fig": "auto", "figs": {}, "colour": "colour", "table": "lines", "number": "chapter", "figcap": "below",
                   "source": "caps", "dec": 1, "freq": "two"}


def clean_present(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = dict(PRESENT_DEFAULT)
    out["figs"] = {}
    if raw.get("fig") in FIG_KINDS:
        out["fig"] = raw["fig"]
    figs = raw.get("figs") if isinstance(raw.get("figs"), dict) else {}
    for k, v in list(figs.items())[:80]:
        # 8.0 (A, the owner 5 Dec 19:53): a table's figures: up to three kinds, each different ("none" alone: no figure)
        if not re.fullmatch(r"\d{1,2}\.\d{1,2}", str(k)):
            continue
        lst = [v] if isinstance(v, str) else (v if isinstance(v, list) else [])
        kinds = []
        for x in lst[:6]:
            if isinstance(x, str) and x in FIG_KINDS and x not in kinds:
                kinds.append(x)
        if "none" in kinds:
            kinds = ["none"]
        if kinds:
            out["figs"][str(k)] = kinds[:3]
    for key, allowed in (("colour", ("colour", "mono", "grey")), ("table", ("lines", "apa", "plain")), ("number", ("chapter", "single")),
                         ("figcap", ("below", "above")), ("source", ("caps", "plain", "none")), ("freq", ("two", "one"))):
        if raw.get(key) in allowed:
            out[key] = raw[key]
    out["dec"] = 2 if raw.get("dec") in (2, "2") else 1
    return out


def numbers(ch, present=None):
    """{a table's number in the chapter ("4.3"): the number it is shown with}: "4.3" as it is, or 1, 2, 3 … through the
    chapter when one count is chosen (a journal article, a short report)."""
    present = present or PRESENT_DEFAULT
    out, k = {}, 0
    for sec in ch.get("sections") or []:
        for t in sec.get("tables") or []:
            k += 1
            out[t["no"]] = str(k) if present.get("number") == "single" else t["no"]
    return out


def fig_numbers(ch, present=None, counts=None):
    """8.0 (A): {a table's number: [the numbers its figures are shown with]}: figures are counted on their own, in order (a
    table may have none, or up to three), "4.1, 4.2 …" by chapter or "1, 2 …" in one count. counts: {a table's number: how
    many figures it has}."""
    present = present or PRESENT_DEFAULT
    counts = counts or {}
    out, k = {}, 0
    for sec in ch.get("sections") or []:
        for t in sec.get("tables") or []:
            nos = []
            for _ in range(int(counts.get(t["no"], 0) or 0)):
                k += 1
                nos.append(str(k) if present.get("number") == "single" else "%s.%d" % (str(t["no"]).split(".")[0], k))
            out[t["no"]] = nos
    return out


def renumber(text, nums, fnums=None):
    """the writing's "Table 4.3" / "Figure 4.3" with the numbers they are shown with (longest first: 4.10 before 4.1).
    fnums (8.0, A): {a table's number: its figures' numbers}: "Figure 4.3" is the first figure of Table 4.3."""
    text = str(text or "")
    figs = {k: v[0] for k, v in (fnums or {}).items() if v}
    if (not nums or all(k == v for k, v in nums.items())) and all(k == v for k, v in figs.items()):
        return text
    keys = sorted(set(nums or {}) | set(figs), key=len, reverse=True)
    rx = re.compile(r"\b(Tables?|Figures?)(\s+)(" + "|".join(re.escape(k) for k in keys) + r")(?![\d.]*\d)")

    def one(m):
        k = m.group(3)
        new = (figs.get(k) or (nums or {}).get(k, k)) if m.group(1).startswith("Figure") and fnums is not None else (nums or {}).get(k, k)
        return m.group(1) + m.group(2) + new
    return rx.sub(one, text)


# ---------------------------------------------------------------- the plan the app sends, cleaned
PARTS = [{"key": "ch4", "label": "Chapter Four: Results"},
         {"key": "ch5", "label": "Chapter Five: Discussion, conclusion and recommendations"}]


def _txt(x, n):
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


def clean_spec(raw):
    """What the app sends for a results work: nothing of it is trusted. -> {"plan", "vars", "cross", "part", …}"""
    raw = raw if isinstance(raw, dict) else {}
    p = raw.get("plan") if isinstance(raw.get("plan"), dict) else {}
    vars_ = A.clean_vars(raw.get("vars"))
    ids = {v["id"] for v in vars_}
    plan = {
        "title": _txt(p.get("title"), 300),
        "aim": _txt(p.get("aim"), 400),
        "objectives": [_txt(o, 400) for o in (p.get("objectives") if isinstance(p.get("objectives"), list) else []) if _txt(o, 400)][:8],
        "who": _txt(p.get("who"), 80),
        "place": _txt(p.get("place"), 160),
        "year": A._int(p.get("year"), 1990, 2100),
        "chapter": A._int(p.get("chapter"), 1, 12) or 4,
        "means": p.get("means") is not False,
        "counts": bool(p.get("counts")),
        "charts": p.get("charts") is not False,
        "present": clean_present(p.get("present")),
        "respondents_title": _txt(p.get("respondents_title"), 140),
        "sections": {str(k): (A._int(v, 0, 20) or 0) for k, v in (p.get("sections") if isinstance(p.get("sections"), dict) else {}).items() if str(k) in ids},
        "labels": {str(k): _txt(v, 160) for k, v in (p.get("labels") if isinstance(p.get("labels"), dict) else {}).items() if str(k) in ids and _txt(v, 160)},
        "cats": {str(k): {_txt(a, 120): _txt(b, 120) for a, b in list(v.items())[:A.MAX_CATS] if _txt(a, 120) and _txt(b, 120)}
                 for k, v in (p.get("cats") if isinstance(p.get("cats"), dict) else {}).items() if str(k) in ids and isinstance(v, dict)},
        "skip": [str(x) for x in (p.get("skip") if isinstance(p.get("skip"), list) else []) if str(x) in ids][:A.MAX_VARS],
        "compare": [[str(x[0]), str(x[1])] for x in (p.get("compare") if isinstance(p.get("compare"), list) else [])
                    if isinstance(x, (list, tuple)) and len(x) == 2 and str(x[0]) in ids and str(x[1]) in ids][:8],
    }
    part = str(raw.get("part") or "ch4")
    out = {"plan": plan, "vars": vars_, "cross": A.clean_cross(raw.get("cross"), vars_), "part": part if part in ("ch4", "ch5") else "ch4"}
    if raw.get("kind") == "qual":
        # 7.5: a qualitative study's results: its transcripts (participants coded P1, P2…; never their names) and, for chapter
        # five, the themes chapter four found (checked again against the transcripts before anything stands on them)
        import qual75 as Q
        src = "survey" if raw.get("source") == "survey" else "interviews"     # 8.0: a survey's written answers
        out.update({"kind": "qual", "vars": [], "cross": {}, "people": Q.clean(raw.get("people"), src), "source": src,
                    "themes": raw.get("themes") if isinstance(raw.get("themes"), list) else []})
    return out


def missing(spec):
    """What must be there before anything is written: [(key, words for the person)]."""
    need = []
    if not spec["plan"]["title"]:
        need.append(("title", "the title of your study"))
    if not spec["plan"]["objectives"]:
        need.append(("objectives", "your study’s objectives (at least one)"))
    if spec.get("kind") == "qual":
        if not spec.get("people"):
            need.append(("data", "the written answers: the participants’ own words" if spec.get("source") == "survey" else
                         "your transcripts: the participants’ own words"))
        elif spec["part"] == "ch5" and not spec.get("themes"):
            need.append(("ch4", "chapter four first: the themes are found there"))
        return need
    live = [v for v in spec["vars"] if v["id"] not in set(spec["plan"]["skip"])]
    if not live:
        need.append(("data", "your data: a file of the answers, or the counts typed in"))
    return need


def chapter(spec):
    """The chapter's sections and tables, counted afresh from the questions and the plan."""
    return A.build(spec["vars"], spec["plan"], spec["cross"])


def caption(t, year=None, present=None, no=None, fno=None):
    """(the table's title line, the figure's title line, the source line). no: the number the table is shown with
    (numbers()); fno: the figure's own (fig_numbers()); the source line as chosen ("" when none)."""
    present = present or PRESENT_DEFAULT
    n = (" (n=%d)" % t["n"]) if t.get("n") and t.get("same_n", True) else ""
    no = no or t["no"]
    fno = fno or no
    src = present.get("source")
    if src == "none":
        line = ""
    elif src == "plain":
        line = "Source: Field data (%d)" % year if year else "Source: Field data"
    else:
        line = "SOURCE: Field Data (%d)" % year if year else "SOURCE: Field Data"
    return ("Table %s: %s%s" % (no, t["title"], n), "Figure %s: %s" % (fno, t["title"]), line)


def table_grid(t, present=None):
    """A table as rows of cells for showing and for the Word file: {"head": [...], "rows": [{"cells": [...], "kind"}], …}
    kinds of rows: "group" (a question's name, bold capitals, across the table), "row", "total". 8.0: the percentages with
    the chapter's decimals; a frequency table in two columns (Frequency (n), Percentage (%)) or in one ("n (%)")."""
    present = present or PRESENT_DEFAULT
    f = "%." + str(A.dec()) + "f"
    if t["kind"] == "scale":
        head = ["Statement"] + ["%s n (%%)" % h for h in t["heads"]] + (["Mean", "SD"] if t.get("means") else [])
        rows = []
        for r in t["rows"]:
            cells = [r["label"]] + [("%d (" + f + ")") % (c[0], c[1]) for c in r["cells"]] + ([A._fnum(r["mean"]), A._fnum(r["sd"])] if t.get("means") else [])
            rows.append({"kind": "row", "cells": cells})
        return {"head": head, "rows": rows, "wide": True}
    if t["kind"] == "cross":
        head = [A.title_case(t["a"])] + ["%s n (%%)" % c for c in t["cols"]] + ["Total"]
        rows = [{"kind": "row", "cells": [str(r)] + [("%d (" + f + ")") % (t["counts"][i][j], t["row_pct"][i][j]) for j in range(len(t["cols"]))] + [str(t["row_totals"][i])]}
                for i, r in enumerate(t["rows"])]
        rows.append({"kind": "total", "cells": ["Total"] + [str(x) for x in t["col_totals"]] + [str(t["n"])]})
        return {"head": head, "rows": rows, "wide": True}
    one = present.get("freq") == "one"
    head = [t.get("first") or "Item"] + (["n (%)"] if one else ["Frequency (n)", "Percentage (%)"])
    rows = []
    for g in t["groups"]:
        name = g["name"]
        if not t.get("same_n", True) or g["kind"] == "multi" and g["n"] != t.get("n"):
            name += " (N=%d)" % g["n"]
        elif g["kind"] == "multi":
            name += " (MULTIPLE RESPONSE)"
        rows.append({"kind": "group", "cells": [name, ""] if one else [name, "", ""]})
        for lab, n, p in g["rows"]:
            rows.append({"kind": "row", "cells": [str(lab), ("%d (" + f + ")") % (n, p)] if one else [str(lab), str(n), f % p]})
    if t.get("total"):
        tn, tp = t["total"][0], t["total"][1]
        rows.append({"kind": "total", "cells": ["Total", ("%d (" + f + ")") % (tn, tp)] if one else ["Total", str(tn), f % tp]})
    return {"head": head, "rows": rows, "wide": False}
