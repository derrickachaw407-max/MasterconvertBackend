"""Academic-Home 7.5: a qualitative study's results (chapter four) from its interview or focus group transcripts.

The owner, 2 Dec 2026 23:06: "invest the entire rest of the points on the research tools. Both quantitative and qualitative.
And make everything accurate. Make the research tools extremely reliable, relevant and standardized." 7.0's Results and
discussion counted a questionnaire's answers; a qualitative study's chapter four is its themes, each with its sub-themes and
the participants' own words.

THE RULE THIS MODULE KEEPS: a quotation is only ever the participant's own words. The writer of the themes proposes them
with quotations; verify() keeps a quotation only where its words stand, in that order, in that participant's own turns
(never the interviewer's, never another participant's), and gives it back as the transcript has it. A sub-theme with no
quotation left goes; so does a theme with no sub-theme. How many participants a theme rests on is counted here, from the
quotations kept, never written by the writer: the chapter's words ("most participants", "a few", "all") must agree with
that count, and a quotation enters the text only through its token ("[[q3]]"), put in by code with its participant's code.
Names: a speaker's label in a transcript is never kept; each participant is a code, the person's own (P7) where every
transcript gives one, else P1, P2… in order. Nothing here calls the AI or keeps
anything: the prompts and the checks are here, the calls in app.py, and the transcripts are read for one request only.
"""
import io
import re
import unicodedata
import zipfile

MAX_BYTES = 4 * 1024 * 1024        # one file
MAX_FILES = 40
MAX_WORDS = 60000                  # every transcript together (about forty interviews of 1,500 words)
MIN_QUOTE_WORDS = 4
MAX_QUOTE_WORDS = 80
MAX_THEMES = 12
MAX_SUBS = 5
MAX_QUOTES = 4                     # a sub-theme's quotations
MAX_SURVEY_PEOPLE = 2000           # 8.0: a survey's written answers (survey75.MAX_ANSWERS: each answer one participant)
SURVEY_MIN_QUOTE = 3               # 8.0: a written answer is short: three words of it may be quoted


class QualError(ValueError):
    """Something about the transcripts the person should be told (its message is for them)."""


# ---------------------------------------------------------------- reading the transcripts
_INTERVIEWER = re.compile(r"^\s*\**\s*(?:interviewer|researcher|moderator|facilitator|investigator|int|iv|i|r|q|question|me)\s*\d{0,2}\s*\**\s*[:：]\s*", re.I)
_CODED = re.compile(r"^\s*\**\s*(?:p|participant|respondent|resp|interviewee|informant|ppt|fgd\s*\d*\s*-?\s*p)\s*[-_#]?\s*(\d{1,3})\s*\**\s*[:：]\s*", re.I)
_PLAIN = re.compile(r"^\s*\**\s*(?:participant|respondent|interviewee|informant|answer|resp|a|p)\s*\**\s*[:：]\s*", re.I)
# words that start a sentence with a colon but are no one's name ("Yes: I think…", "Note: recorded")
_NOT_NAMES = set("""yes no well okay ok so and but then now note notes answer response question comment comments probe follow
date time venue duration location place title theme topic age sex gender sir madam mum mam hmm uh um ah oh right sure true""".split())
_NAMED = re.compile(r"^\s*\**\s*([A-Z][A-Za-z'’\-]{1,24}(?:\s+[A-Z][A-Za-z'’\-]{1,24}){0,2})\s*\**\s*[:：]\s+")
_TIME = re.compile(r"^\s*[\[(]?\d{1,2}:\d{2}(?::\d{2})?[\])]?\s*")
_HEADER = re.compile(r"^\s*(?:transcript|interview|focus\s+group|fgd|participant|respondent)\b[^:：]{0,40}$", re.I)
# the person's own number for a participant, in a transcript's header or its file's name ("P07.docx", "Interview 3",
# "Participant 12 - nurse"); a date is no one's number ("Interview 2024-03-12" gives none)
_OWN_NO = re.compile(r"(?i)(?<![a-z0-9])(?:p|participant|respondent|resp|interviewee|informant|idi|interview|transcript)[\s_\-#]*0*(\d{1,3})(?![\d\-/.]\d)(?!\d)")


def _plain(s):
    return unicodedata.normalize("NFC", str(s or "")).replace(" ", " ").replace("\r\n", "\n").replace("\r", "\n")


def text_of(name, raw):
    """A file's words: a Word file's paragraphs (and its tables' cells), or a text file's lines."""
    low = (name or "").lower()
    if len(raw or b"") > MAX_BYTES:
        raise QualError(f"“{name}” is larger than 4 MB. Save the transcript as a smaller Word or text file.")
    if low.endswith(".docx"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
            if sum(i.file_size for i in zf.infolist()) > 60 * 1024 * 1024:
                raise QualError(f"“{name}” could not be read safely. Save it again as a Word or text file.")
            from docx import Document
            doc = Document(io.BytesIO(raw))
        except QualError:
            raise
        except Exception:
            raise QualError(f"“{name}” could not be read as a Word file. Save it again as .docx or .txt.")
        lines = [p.text for p in doc.paragraphs]
        for t in doc.tables:
            for row in t.rows:
                lines.append(" ".join(c.text for c in row.cells))
        return _plain("\n".join(lines))
    if low.endswith((".txt", ".md", ".text", ".rtf")) or "." not in low:
        for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
            try:
                t = raw.decode(enc)
                if enc == "utf-16" and "\x00" in t:
                    continue
                return _plain(t)
            except Exception:
                continue
    raise QualError(f"“{name}” is not a Word or text file. Save each transcript as .docx or .txt.")


def _turns(text):
    """A transcript's turns: [(speaker, words)], speaker "i" (the interviewer), "P<n>" (a participant coded in the
    transcript), "N:<label>" (a speaker named in it: the label is used only to tell speakers apart), or "" (unlabelled)."""
    out = []
    for line in _plain(text).split("\n"):
        s = _TIME.sub("", line).strip()
        if not s:
            continue
        m = _INTERVIEWER.match(s)
        if m:
            out.append(["i", s[m.end():].strip()])
            continue
        m = _CODED.match(s)
        if m:
            out.append(["P%d" % int(m.group(1)), s[m.end():].strip()])
            continue
        m = _PLAIN.match(s)
        if m:
            out.append(["", s[m.end():].strip()])
            continue
        m = _NAMED.match(s)
        if m and len(s) - m.end() >= 2 and m.group(1).split()[0].lower() not in _NOT_NAMES:
            out.append(["N:" + m.group(1).lower(), s[m.end():].strip()])
            continue
        if _HEADER.match(s) and len(s) < 60:
            continue
        if out and out[-1][0] == "i" and out[-1][1].rstrip().endswith("?"):
            out.append(["", s])                    # an unlabelled answer under the interviewer's question
        elif out:                                 # a line that carries on the turn before it
            out[-1][1] = (out[-1][1] + " " + s).strip()
        else:
            out.append(["", s])
    return [(w, t) for w, t in out if t]


def read(files=(), typed=""):
    """Every participant's turns, coded P1, P2… in the order the transcripts come: [{"code", "from" (the file's name,
    for the person's screen only), "words", "turns": [{"who": "p" or "i", "text"}]}]. A file with several speakers
    labelled by codes or names (a focus group) gives one participant for each; a file with one speaker gives one. The
    labels themselves are never kept."""
    sources = []
    for n, raw in list(files)[:MAX_FILES]:
        m = _OWN_NO.search(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", n or ""))
        sources.append((n, text_of(n, raw), int(m.group(1)) if m else None))
    if typed and str(typed).strip():
        # pasted text: "P1:" labels, or one participant after another under a header ("Participant 1", "Interview 2")
        parts = re.split(r"(?im)^\s*(?:=+\s*)?(?:participant|respondent|interview|interviewee|transcript)\s*(\d{1,3})\s*(?:=+)?\s*$", _plain(typed))
        if len(parts) > 2:
            for i in range(1, len(parts) - 1, 2):
                sources.append(("", parts[i + 1], int(parts[i])))
        else:
            sources.append(("", _plain(typed), None))
    people, wanted, total = [], [], 0
    for name, text, hint in sources:
        turns = _turns(text)
        speakers = []
        for who, _t in turns:
            if who != "i" and who not in speakers:
                speakers.append(who)
        named = [s for s in speakers if s]
        if len(named) <= 1:
            # one participant: every turn that isn't the interviewer's is theirs; their number is the transcript's own
            # label ("P7:"), else its header's or its file's ("Participant 7", "P07.docx")
            own = re.fullmatch(r"P(\d+)", named[0]) if named else None
            groups = [(int(own.group(1)) if own else hint, [("p" if w != "i" else "i", t) for w, t in turns])]
        else:
            groups = []
            for sp in named:
                own = re.fullmatch(r"P(\d+)", sp)
                groups.append((int(own.group(1)) if own else None, [("p" if w == sp else "i" if w == "i" else "o", t) for w, t in turns]))
        for no, tt in groups:
            own = [t for w, t in tt if w == "p"]
            words = sum(len(t.split()) for t in own)
            if words < 10:
                continue
            total += words
            if total > MAX_WORDS:
                raise QualError("The transcripts hold more than 60,000 words of answers. Add fewer at a time, or shorten them.")
            people.append({"code": "", "from": (name or "")[:120], "words": words,
                           "turns": [{"who": w, "text": t[:6000]} for w, t in tt if w in ("p", "i")][:900]})
            wanted.append(no)
    if not people:
        raise QualError("Academic-Home found no participant’s answers in what was given. Each transcript needs the participant’s own "
                        "words (label the interviewer’s lines “Interviewer:” and the participant’s “P1:”, or give one transcript a file).")
    return own_codes(people, wanted)


def own_codes(people, wanted):
    """Each participant's code: the person's own numbers where every transcript gives one and no two are the same (their P7
    stays P7, so a quotation can be found in their own transcript under the code it carries), set out in that order;
    else P1, P2… in the order the transcripts came."""
    if wanted and len(wanted) == len(people) and all(isinstance(n, int) and 0 < n < 10000 for n in wanted) and len(set(wanted)) == len(wanted):
        order = sorted(range(len(people)), key=lambda i: wanted[i])
        return [dict(people[i], code="P%d" % wanted[i]) for i in order]
    return [dict(p, code="P%d" % (k + 1)) for k, p in enumerate(people)]


def clean(raw, source="interviews"):
    """Participants coming back from the app: checked, nothing trusted (sizes capped; their codes kept only where each is
    "P" and a number and no two are the same, else numbered P1, P2… again). 8.0: a survey's written answers (source
    "survey") keep every respondent who wrote a word, up to MAX_SURVEY_PEOPLE; an interview keeps ten words or more."""
    survey = source == "survey"
    out, wanted, total = [], [], 0
    for p in (raw if isinstance(raw, list) else [])[:(MAX_SURVEY_PEOPLE if survey else 200)]:
        if not isinstance(p, dict):
            continue
        turns = []
        for t in (p.get("turns") if isinstance(p.get("turns"), list) else [])[:900]:
            if isinstance(t, dict) and t.get("who") in ("p", "i") and isinstance(t.get("text"), str) and t["text"].strip():
                turns.append({"who": t["who"], "text": _plain(t["text"])[:6000].strip()})
        words = sum(len(t["text"].split()) for t in turns if t["who"] == "p")
        if words < (1 if survey else 10):
            continue
        total += words
        if total > MAX_WORDS:
            break
        out.append({"code": "", "words": words, "turns": turns})
        m = re.fullmatch(r"P(\d{1,4})", str(p.get("code") or ""))
        wanted.append(int(m.group(1)) if m else None)
    if wanted and len(wanted) == len(out) and all(isinstance(n, int) and n > 0 for n in wanted) and len(set(wanted)) == len(wanted):
        return [dict(p, code="P%d" % n) for p, n in zip(out, wanted)]
    return [dict(p, code="P%d" % (k + 1)) for k, p in enumerate(out)]


def from_survey(asked, answers):
    """8.0 (the owner, 5 Dec 2026 14:47: qualitative research in data collection and analysis): a survey's written answers as
    participants, for their themes. Each answer (its No. in the survey's spreadsheet, the order it came in) is one participant
    coded P<No.>, so every quotation can be found in the spreadsheet; each open question asked is a turn of the asker's and
    the written answer a turn of the participant's. One word is enough: written answers are short. asked: [(question id,
    question text)] the open questions chosen; answers: the survey's answers, in the order they came."""
    people, total = [], 0
    for no, a in enumerate(answers if isinstance(answers, list) else [], 1):
        if not isinstance(a, dict):
            continue
        turns = []
        for qid, text in asked:
            v = a.get(qid)
            if isinstance(v, str) and v.strip():
                turns += [{"who": "i", "text": _plain(text).strip()[:600]}, {"who": "p", "text": _plain(v).strip()[:6000]}]
        words = sum(len(t["text"].split()) for t in turns if t["who"] == "p")
        if not words:
            continue
        total += words
        if total > MAX_WORDS:
            raise QualError("These written answers hold more than 60,000 words. Choose fewer questions at a time.")
        if len(people) >= MAX_SURVEY_PEOPLE:
            break
        people.append({"code": "P%d" % no, "from": "", "words": words, "turns": turns})
    if not people:
        raise QualError("No one has written an answer to these questions yet.")
    return people


# ---------------------------------------------------------------- the words, as they stand
_QCHARS = {"‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "`": "'", "“": '"', "”": '"',
           "„": '"', "″": '"', "–": "-", "—": "-", "−": "-"}


def _fold(text):
    """The words for comparing, and where each of their characters stands in the text: (folded, index map). Case, curly
    quotation marks, dashes and runs of spaces are folded; punctuation stays (a quotation's words are the person's)."""
    out, where, space = [], [], False
    for i, ch in enumerate(str(text)):
        ch = _QCHARS.get(ch, ch)
        if ch.isspace():
            if not space and out:
                out.append(" ")
                where.append(i)
            space = True
            continue
        space = False
        for c in unicodedata.normalize("NFKD", ch.lower()):
            if not unicodedata.combining(c):
                out.append(c)
                where.append(i)
    return "".join(out), where


def _core(q):
    """A quotation's words without its own outer marks and spaces."""
    return re.sub(r"^[\s\"'“”‘’.,;:…-]+|[\s\"'“”‘’,;:…-]+$", "", str(q or "")).strip()


# 11: words that turn round what comes after them, in the app's languages, and words that begin a new thought
_TURNS = re.compile(r"\b(?:not|never|no|nobody|none|neither|nor|cannot|hardly|barely|doubt|without|unless|if|whether|instead\s+of|rather\s+than|nunca|jam[áa]s|ni|sin|si|ne|pas|jamais|sans|n[ãa]o|nem|sem|se)\b|n['’]t\b|"
                    r"(?:^|\s)(?:لا|لم|لن|ليس|لست|ما|إذا|بدون)(?=\s)|不|没|未|如果|नहीं|मत|न |बिना|अगर", re.I)
_NEW_THOUGHT = re.compile(r"[;:]|\b(?:but|however|though|although|yet|because|so|then|and\s+(?:I|we|he|she|they|it)|pero|aunque|mais|porque|parce\s+que|mas|porém)\b|(?:^|\s)(?:لكن|لأن)(?=\s)|但|因为|लेकिन|क्योंकि", re.I)
_SENT_END = re.compile(r"[.!?؟。！？।\n]")


def _turned(lead):
    """do these words, which stand just before a quotation in its own sentence, turn its meaning round?"""
    cut = 0
    for m in _NEW_THOUGHT.finditer(lead):
        cut = m.end()
    return bool(_TURNS.search(lead[cut:]))


def _whole(text, a, b):
    """11: a quotation as the person said it. Never begun or ended in the middle of a word ("hate" gave "ate"), and never cut from
    words that turn it round: "I don't think I like teaching online" was quoted as "I like teaching online". Then its whole
    sentence is given. -> (a, b), or None when that can't be done"""
    if (a > 0 and text[a - 1].isalnum() and text[a].isalnum() and text[a].isascii()) or (b < len(text) and text[b].isalnum() and text[b - 1].isalnum() and text[b - 1].isascii()):
        return None
    start = 0
    for m in _SENT_END.finditer(text, 0, a):
        start = m.end()
    if _turned(text[start:a]):
        while start < a and text[start].isspace():
            start += 1
        a = start
    return a, b


def find(quote, own_text):
    """Where a quotation stands in a participant's own words: the transcript's own words for it (its case, its
    punctuation), or None. An ellipsis ("…", "...") in the quotation may stand for words left out; every part must then
    stand in order, the whole within 120 words."""
    q = _core(quote)
    if not q:
        return None
    folded, where = _fold(own_text)
    parts = [x.strip() for x in re.split(r"\s*(?:…|\.\.\.+|\[\.\.\.\])\s*", q) if x.strip()]
    if not parts:
        return None
    start, pos, first = None, 0, None
    for part in parts:
        fp = _fold(_core(part))[0]
        if len(fp) < 3:
            return None
        k = folded.find(fp, pos)
        while k != -1:                                          # (11: a place that begins or ends inside a word is not the place)
            inside = (k > 0 and folded[k - 1].isalnum() and folded[k].isalnum() and fp[0].isascii()) or (
                k + len(fp) < len(folded) and folded[k + len(fp)].isalnum() and fp[-1].isalnum() and fp[-1].isascii())
            if not inside:
                break
            k = folded.find(fp, k + 1)
        if k == -1:
            return None
        if first is None:
            first = k
        elif k > pos:                                           # 11: what an ellipsis leaves out may not be the "not"
            gap = str(own_text)[where[pos - 1] + 1:where[k]]
            tail = _SENT_END.split(gap)[-1]
            if _turned(tail):
                return None
        pos = k + len(fp)
    a, b = where[first], where[pos - 1] + 1
    ends = _whole(str(own_text), a, b)
    if not ends:
        return None
    a, b = ends
    got = str(own_text)[a:b]
    if len(got.split()) > 120:
        return None
    return got if len(parts) == 1 else " … ".join(_quote_of(p, str(own_text), a, b) for p in parts)


def _quote_of(part, text, a, b):
    """One part of an elided quotation, in the transcript's own words."""
    folded, where = _fold(text[a:b])
    k = folded.find(_fold(_core(part))[0])
    if k == -1:
        return _core(part)
    e = k + len(_fold(_core(part))[0]) - 1
    return text[a:b][where[k]:where[e] + 1]


def own_text(p):
    return " ".join(t["text"] for t in p["turns"] if t["who"] == "p")


# ---------------------------------------------------------------- finding the themes (the AI's part)
def coding_prompt(plan, people, source="interviews"):
    """The writer is asked for the themes of each objective, each with its sub-themes and quotations (JSON). 8.0: source
    "survey": the written answers participants gave to a survey's open questions (each participant's answers under the
    questions they answer), quotations from three words."""
    objs = plan.get("objectives") or []
    survey = source == "survey"
    what = ("the WRITTEN ANSWERS participants gave to the open questions of a survey" if survey else "the TRANSCRIPTS")
    system = (
        "You are a qualitative researcher doing a thematic analysis (Braun and Clarke's six phases) of %s of a study "
        "titled \"%s\". Read every %s. For EACH specific objective, find the themes the participants' own words support, "
        "each with two to four sub-themes. Rules:\n"
        "- A theme answers its objective and is named in a few plain words (no quotation in a name).\n"
        "- Every sub-theme has a one-sentence summary of what participants said, and two to four quotations, from different "
        "participants where the transcripts allow.\n"
        "- A quotation is COPIED WORD FOR WORD from ONE participant's own lines (never the %s), %d to %d words, with that "
        "participant's code (P1, P2…). Do not correct, shorten or join their words; you may leave words out only with an ellipsis (…).\n"
        "- Do not count participants and write no number: how many said something is counted separately.\n"
        "- Give nothing the transcripts do not show; a theme no quotation supports is left out.\n"
        "Reply with JSON only: {\"themes\": [{\"objective\": 1, \"theme\": \"\", \"subthemes\": [{\"name\": \"\", \"summary\": \"\", "
        "\"quotes\": [{\"p\": \"P1\", \"q\": \"\"}]}]}]}" % (what, plan.get("title") or "", "participant's answers" if survey else "transcript",
                                                     "question's" if survey else "interviewer's",
                                                     SURVEY_MIN_QUOTE if survey else MIN_QUOTE_WORDS + 4, 50))
    lines = []
    for p in people:
        lines.append("=== %s ===" % p["code"])
        for t in p["turns"]:
            lines.append((("Question: " if survey else "Interviewer: ") if t["who"] == "i" else p["code"] + ": ") + t["text"])
    user = ("SPECIFIC OBJECTIVES\n" + "\n".join("%d. %s" % (i + 1, o) for i, o in enumerate(objs)) +
            ("\n\nWHO TOOK PART: " + plan["who"] if plan.get("who") else "") + ("\n\nWRITTEN ANSWERS\n" if survey else "\n\nTRANSCRIPTS\n") +
            "\n".join(lines))
    return system, user


def _json(raw):
    import json
    t = str(raw or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    a, b = t.find("{"), t.rfind("}")
    if a == -1 or b <= a:
        return {}
    try:
        return json.loads(t[a:b + 1])
    except ValueError:
        return {}


def verify(raw, people, n_objectives, min_words=MIN_QUOTE_WORDS):
    """The themes as the writer gave them, with only what stands: (themes, report). themes: [{"objective", "theme",
    "subthemes": [{"name", "summary", "quotes": [{"p", "q"}], "n"}], "n"}] where n = how many participants a sub-theme
    or a theme rests on (counted from the quotations kept). report: {"quotes": given, "kept": kept, "gone": [why…]}."""
    obj = raw if isinstance(raw, dict) else _json(raw)
    by = {p["code"]: own_text(p) for p in people}
    themes, given, kept, gone = [], 0, 0, []
    seen_q = set()
    for t in (obj.get("themes") if isinstance(obj.get("themes"), list) else [])[:MAX_THEMES * 2]:
        if not isinstance(t, dict):
            continue
        try:
            o = int(t.get("objective") or 0)
        except (TypeError, ValueError):
            o = 0
        name = re.sub(r"\s+", " ", str(t.get("theme") or "")).strip(" .:\"'“”")[:120]
        if not name or not (1 <= o <= max(1, n_objectives)):
            continue
        subs = []
        for s in (t.get("subthemes") if isinstance(t.get("subthemes"), list) else [])[:MAX_SUBS * 2]:
            if not isinstance(s, dict):
                continue
            sname = re.sub(r"\s+", " ", str(s.get("name") or "")).strip(" .:\"'“”")[:120]
            summary = re.sub(r"\s+", " ", str(s.get("summary") or "")).strip()[:400]
            quotes = []
            for q in (s.get("quotes") if isinstance(s.get("quotes"), list) else [])[:8]:
                if not isinstance(q, dict):
                    continue
                given += 1
                code = str(q.get("p") or "").strip().upper().replace(" ", "")
                m = re.fullmatch(r"P?(\d{1,4})", code)
                code = "P%d" % int(m.group(1)) if m else code
                if code not in by:
                    gone.append("a quotation gives no participant of the study (%s)" % code[:12])
                    continue
                got = find(q.get("q"), by[code])
                if not got:
                    other = next((c for c, txt in by.items() if c != code and find(q.get("q"), txt)), None)
                    gone.append("a quotation stood in %s’s words, not %s’s" % (other, code) if other else "a quotation was not word for word in %s’s answers" % code)
                    continue
                w = len(got.split())
                if w < min_words or w > MAX_QUOTE_WORDS:
                    gone.append("a quotation of %d words (too %s)" % (w, "short" if w < min_words else "long"))
                    continue
                key = (code, _fold(got)[0])
                if key in seen_q:
                    continue
                seen_q.add(key)
                quotes.append({"p": code, "q": got})
            quotes = quotes[:MAX_QUOTES]
            if not sname or not quotes:
                if sname:
                    gone.append("the sub-theme “%s” had no quotation left" % sname[:60])
                continue
            kept += len(quotes)
            subs.append({"name": sname, "summary": summary, "quotes": quotes, "n": len({x["p"] for x in quotes})})
        if not subs:
            gone.append("the theme “%s” had no sub-theme left" % name[:60])
            continue
        themes.append({"objective": o, "theme": name, "subthemes": subs[:MAX_SUBS], "n": len({x["p"] for s in subs for x in s["quotes"]})})
    themes.sort(key=lambda x: x["objective"])
    return themes[:MAX_THEMES], {"quotes": given, "kept": kept, "gone": gone[:40]}


def recheck(themes, people, n_objectives, min_words=MIN_QUOTE_WORDS):
    """Themes the app sends back (for chapter five, or the Word file): verified again against the transcripts."""
    raw = {"themes": [{"objective": t.get("objective"), "theme": t.get("theme"),
                       "subthemes": [{"name": s.get("name"), "summary": s.get("summary"), "quotes": s.get("quotes")} for s in (t.get("subthemes") or []) if isinstance(s, dict)]}
                      for t in (themes if isinstance(themes, list) else []) if isinstance(t, dict)]}
    return verify(raw, people, n_objectives, min_words)


# ---------------------------------------------------------------- writing a sub-theme (the writer's words, the quotations by code)
TOKEN = re.compile(r"\[\[\s*q(\d{1,2})\s*\]\]")


def sub_prompt(theme, sub, n_total, title="", source="interviews"):
    """One sub-theme's paragraph: the writer's words around the quotations, each by its token. 8.0: from a survey's
    written answers, what participants wrote; how many is said only as the quotations bear out (a survey has many
    participants and a sub-theme a few quotations: never "most" or "all" from them)."""
    toks = "\n".join("[[q%d]] (%s) %s" % (i + 1, q["p"], q["q"]) for i, q in enumerate(sub["quotes"]))
    system = (
        "You write one paragraph of the RESULTS chapter of a qualitative study%s: the sub-theme \"%s\" of the theme \"%s\". "
        "Say what participants %s, in plain past-tense academic English, as a careful student would (varied sentences, no "
        "stock phrases such as \"It is important to note\" or \"plays a crucial role\", no padding), and bring in EVERY quotation below by its token "
        "alone, where it supports what you say (write [[q1]], never the quotation's words; the quotation and its participant's "
        "code are put in for you). Rules: write no quotation marks and no number; do not say how many participants said "
        "something except with these words, which are true here: %s. Cite nobody: a results chapter reports the study's own "
        "data. 60 to 160 words. Reply with the paragraph only." % ((" titled \"" + title + "\"") if title else "", sub["name"], theme["theme"],
                                                                     "wrote in their answers to the survey's open questions" if source == "survey" else "described",
                                                                     count_words(sub["n"], n_total)))
    user = ("WHAT PARTICIPANTS WROTE: " if source == "survey" else "WHAT PARTICIPANTS SAID: ") + (sub.get("summary") or sub["name"]) + "\n\nQUOTATIONS\n" + toks
    return system, user


def count_words(k, n):
    """The words that may say how many of n participants a finding rests on, when k of them gave it."""
    if k >= n and n > 1:
        return "'all participants', 'every participant'"
    if k * 2 > n:
        return "'most participants', 'the majority of participants', 'many participants'"
    if k >= 3:
        return "'several participants', 'some participants'"
    if k == 2:
        return "'two participants', 'some participants'"
    return "'one participant', 'a participant'"


_SAYS_ALL = re.compile(r"\b(?:all|every|each)\s+(?:of\s+the\s+)?(?:participants?|respondents?|interviewees?|informants?|of\s+them)\b", re.I)
_SAYS_MOST = re.compile(r"\b(?:(?:most|nearly\s+all|almost\s+all|virtually\s+all)\s+(?:of\s+the\s+)?(?:participants?|respondents?|interviewees?|"
                        r"informants?|of\s+them)|(?:the\s+)?majority|the\s+bulk)\b", re.I)
_SAYS_MANY = re.compile(r"\b(?:many|several|numerous|a\s+number\s+of)\s+(?:of\s+the\s+)?(?:participants?|respondents?|interviewees?|informants?)\b", re.I)
_SAYS_NONE = re.compile(r"\b(?:no|none\s+of\s+the)\s+(?:participants?|respondents?|interviewees?)\b", re.I)
_NUMBER = re.compile(r"(?<![\w\[])\d+(?:\.\d+)?%?(?![\w\]])|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|a\s+third|"
                     r"a\s+quarter|one\s+in)\b", re.I)
_QMARK = re.compile(r"[\"“”]")
_CITE = re.compile(r"\(\s*[A-Z][A-Za-z’'\-]+(?:\s+(?:et\s+al\.?|and|&)\s*[A-Za-z’'\-]*)*,?\s+(?:19|20)\d\d[a-z]?\s*[),;]|\bet\s+al\b\.?|\[\d{1,3}\]")


def fill(text, sub, n_total):
    """The paragraph with its quotations put in by code: (text, why-not list). Refused when a token is not this
    sub-theme's, a quotation is left out, the writer wrote a quotation mark, a number or a citation of its own, or a
    word for how many participants that the count doesn't bear out."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    why = []
    if not t:
        return None, ["nothing was written"]
    if _CITE.search(t):
        why.append("a citation (a results chapter cites nobody)")
    bare = TOKEN.sub("", t)
    if _QMARK.search(bare):
        why.append("quotation marks of the writer's own (quotations come only by their tokens)")
    nums = [m.group(0) for m in _NUMBER.finditer(bare) if not (m.group(0).lower() in ("two",) and sub["n"] == 2)]
    if nums:
        why.append("a number of the writer's own (%s)" % nums[0])
    k = sub["n"]
    if _SAYS_ALL.search(bare) and not (k >= n_total and n_total > 1):
        why.append("“all participants”, where %d of %d gave this" % (k, n_total))
    if _SAYS_MOST.search(bare) and not k * 2 > n_total:
        why.append("“most”, where %d of %d gave this" % (k, n_total))
    if _SAYS_MANY.search(bare) and k < 3:
        why.append("“many” or “several”, where %d gave this" % k)
    if _SAYS_NONE.search(bare):
        why.append("“no participant”: the quotations show participants who did")
    used = [int(m.group(1)) for m in TOKEN.finditer(t)]
    if any(u < 1 or u > len(sub["quotes"]) for u in used):
        why.append("a token that is not one of this sub-theme's quotations")
    if sorted(set(used)) != list(range(1, len(sub["quotes"]) + 1)):
        why.append("not every quotation was brought in, or one was brought in twice" if used else "no quotation was brought in")
    if len(set(used)) != len(used):
        why.append("a quotation brought in twice")
    if why:
        return None, why

    def put(m):
        q = sub["quotes"][int(m.group(1)) - 1]
        return "“%s” (%s)" % (q["q"].strip(), q["p"])
    out = TOKEN.sub(put, t)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    return out, []


def plain(sub, n_total, source="interviews"):
    """The code's own paragraph for a sub-theme (when the writer's words don't stand): how many participants it rests on,
    and their quotations. (The writer's summary is not used here: it was never checked against the transcripts.) 8.0: from
    a survey's written answers no count is given (its quotations are a few of the answers that say it)."""
    k = sub["n"]
    if source == "survey":
        lead = ""
    else:
        lead = ("This sub-theme rests on every one of the %d participants." % n_total if k >= n_total and n_total > 1
                else "This sub-theme rests on %s of the %d participants." % (_word(k).lower(), n_total) if n_total else "")
    quotes = "; ".join("“%s” (%s)" % (q["q"].strip().rstrip("."), q["p"]) for q in sub["quotes"])
    return (lead + ((" In their own words: " if lead or source != "survey" else "In participants’ own words: ") + quotes + "." if quotes else "")).strip()


def _word(n):
    return ("None", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve")[n] if 0 <= n <= 12 else str(n)


def table(themes, objectives):
    """Table of the themes and sub-themes: [{"objective", "theme", "subthemes", "n"}] as rows for the chapter."""
    rows = []
    for t in themes:
        o = t["objective"]
        rows.append({"objective": ("%d. %s" % (o, objectives[o - 1] if 0 < o <= len(objectives) else "")).strip(),
                     "theme": t["theme"], "subthemes": "; ".join(s["name"] for s in t["subthemes"]), "n": t["n"]})
    return rows


def finding_lines(themes, n_total, source="interviews"):
    """What chapter five discusses, in the code's own words: each theme, what it rests on, and its sub-themes (8.0: from a
    survey's written answers, no count)."""
    out = []
    for t in themes:
        subs = ", ".join(s["name"].lower() for s in t["subthemes"])
        out.append("Theme “%s” (objective %d%s): %s." % (t["theme"], t["objective"], "" if source == "survey" else "; %s of %d participants" % (t["n"], n_total), subs))
    return out
