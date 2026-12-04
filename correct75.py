"""Academic-Home 7.5: Correct my work (the owner, 3 Dec 2026 01:11: "the research tool should be able to accept external works
for corrections and make more features like that").

A research work written anywhere comes back as the person's own Word file, corrected in the way a careful supervisor
would mark it, and nothing else in it changed (its words, its formatting, its fields and links stay as they were):
  - language (spelling, grammar, punctuation, agreement) and, for a finished study, chapter three's future tense put in the
    past: as TRACKED CHANGES (Word: Review, accept or reject each one), each change the smallest that does it;
  - headings whose numbers skip, repeat or stand in the wrong chapter; places where the work disagrees with itself (the
    sample chapter three plans and the number chapter four counts); statistics that don't work out (server/stats66.py):
    as MARGIN NOTES, for the person to decide.
This module reads and writes the file; it never talks to the network or the writer (server/app.py does, and decides which
changes are taken: a change that touches a figure, a year, a "not", a name or a citation is never made).

THE RULES IT KEEPS:
  - only the text of ordinary runs is changed: a run inside a field (a reference manager's citation, a page number, a
    contents line), a hyperlink, a tracked change already there, or a run holding more than its words (a tab, a break, a
    symbol) is never edited, and a change that would touch one is left out;
  - a change is made from the end of a paragraph to its start, so each one lands where it was found;
  - the file's own parts (styles, numbering, headers, pictures, tables) are written back as they came.
"""
import copy
import difflib
import re
from datetime import datetime, timezone

from docx import Document
from docx.oxml.ns import qn

AUTHOR = "Academic-Home"
INITIALS = "AH"
MAX_PARAS = 1200
WORDS = ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN")
_HEAD_RX = re.compile(r"^(?:CHAPTER\s+(?:%s|\d{1,2})\b|(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+\S)" % "|".join(WORDS), re.I)
_REFS_RX = re.compile(r"^\s*(?:references?|reference\s+list|bibliography|works\s+cited|list\s+of\s+references)\s*:?\s*$", re.I)
_CAP_RX = re.compile(r"^\s*(?:table|figure|fig\.|chart|graph)\s+\d", re.I)


class CorrectError(ValueError):
    """something the person should be told (its message is for them)"""


# ---------------------------------------------------------------- reading
def _segments(p_el):
    """The paragraph's text, piece by piece in order: [(run or None, t element or None, text, editable)]. Deleted text is
    left out (it isn't seen); a field's code is left out and its shown result is kept but not editable."""
    out, field = [], 0

    def walk(el, editable):
        nonlocal field
        for ch in el:
            tag = ch.tag
            if tag == qn("w:r"):
                run(ch, editable)
            elif tag in (qn("w:del"), qn("w:moveFrom")):
                continue
            elif tag in (qn("w:hyperlink"), qn("w:ins"), qn("w:moveTo"), qn("w:fldSimple"), qn("w:smartTag"), qn("w:customXml"), qn("w:sdt"), qn("w:sdtContent")):
                walk(ch, False)
            elif tag == qn("w:pPr"):
                continue

    def run(r, editable):
        nonlocal field
        kids = [k for k in r if k.tag != qn("w:rPr")]
        texty = [k for k in kids if k.tag in (qn("w:t"), qn("w:tab"), qn("w:br"), qn("w:cr"), qn("w:noBreakHyphen"), qn("w:softHyphen"), qn("w:sym"))]
        for k in kids:
            if k.tag == qn("w:fldChar"):
                kind = k.get(qn("w:fldCharType"))
                field = field + 1 if kind == "begin" else max(0, field - 1) if kind == "end" else field
        ok = editable and field == 0 and len(texty) == 1 and texty[0].tag == qn("w:t") and not any(k.tag in (qn("w:instrText"), qn("w:fldChar")) for k in kids)
        for k in kids:
            if k.tag == qn("w:t"):
                out.append((r, k, k.text or "", ok))
            elif k.tag == qn("w:tab"):
                out.append((r, None, "\t", False))
            elif k.tag in (qn("w:br"), qn("w:cr")):
                out.append((r, None, "\n", False))
            elif k.tag == qn("w:noBreakHyphen"):
                out.append((r, None, "-", False))
    walk(p_el, True)
    return out


def _style(p):
    try:
        return (p.style.name or "").strip()
    except Exception:
        return ""


def _bold(p):
    rs = [r for r in p.runs if r.text.strip()]
    return bool(rs) and all(bool(r.bold) or bool(getattr(r.style.font, "bold", False)) for r in rs)


def read(path):
    """The paragraphs of the body, in order: [{i, p, text, segs, style, head (0, or 1..3), number, chapter, kind}]."""
    try:
        doc = Document(path)
    except Exception:
        raise CorrectError("That file couldn’t be opened as a Word document. Save it as .docx in Word, then try again.")
    paras, chapter, in_refs, named = [], 0, False, False
    for k, p in enumerate(doc.paragraphs[:MAX_PARAS]):
        segs = _segments(p._p)
        text = "".join(s[2] for s in segs)
        st = _style(p)
        t = text.strip()
        head, number = 0, ""
        m = re.match(r"heading\s*(\d)", st, re.I)
        if m:
            head = max(1, min(3, int(m.group(1))))
        elif st.lower() == "title":
            head = 1
        elif t and len(t) <= 140 and not t.endswith((".", ":", ";", ",")) and _HEAD_RX.match(t) and (_bold(p) or t.isupper()):
            head = 1 if re.match(r"^CHAPTER\b", t, re.I) else 2
        if head:
            mm = re.match(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s", t)
            number = mm.group(1) if mm else ""
            cm = re.match(r"^CHAPTER\s+(%s|\d{1,2})\b" % "|".join(WORDS), t, re.I)
            if cm:
                w = cm.group(1).upper()
                chapter, named = (WORDS.index(w) + 1 if w in WORDS else int(w)), True
            elif number and not named:                   # a work without "CHAPTER …" headings: "3.1 Study Design" is chapter three
                chapter = int(number.split(".")[0]) or chapter
            in_refs = bool(_REFS_RX.match(t))
        elif _REFS_RX.match(t) and len(t) < 40:
            in_refs, head = True, 2
        kind = "head" if head else ("empty" if not t else "toc" if st.lower().startswith("toc") else "caption" if _CAP_RX.match(t) or st.lower() == "caption"
                                     else "ref" if in_refs else "body")
        paras.append({"i": k, "p": p, "text": text, "segs": segs, "style": st, "head": head, "number": number, "chapter": chapter, "named": named, "kind": kind})
    return doc, paras


def plain(doc, paras, now=False):
    """The whole work as plain text, its tables as tab-separated rows where they stand (for the statistics check); NOW:
    as it reads with its changes made"""
    body = doc.element.body
    by_el = {x["p"]._p: x for x in paras}
    out = []
    for el in body.iterchildren():
        if el.tag == qn("w:p") and el in by_el:
            out.append(visible_text(by_el[el]) if now else by_el[el]["text"])
        elif el.tag == qn("w:tbl"):
            for tr in el.iter(qn("w:tr")):
                cells = []
                for tc in tr.iter(qn("w:tc")):
                    cells.append(" ".join("".join(t.text or "" for t in pp.iter(qn("w:t"))) for pp in tc.iter(qn("w:p"))).strip())
                out.append("\t".join(cells))
    return "\n".join(out)


# ---------------------------------------------------------------- checks made by code
def _num(n):
    return [int(x) for x in n.split(".")] if n else []


def numbering_notes(paras):
    """[(paragraph, words)]: a heading number that skips one, comes twice, goes backwards, or stands in another chapter"""
    notes, seen, last = [], {}, {}
    for x in paras:
        if x["kind"] != "head" or not x["number"]:
            continue
        n, key = _num(x["number"]), x["number"]
        if key in seen:
            notes.append((x, f"{key} is used twice: it is also the number of “{seen[key][:60]}”."))
            continue
        seen[key] = x["text"].strip()
        if x["named"] and x["chapter"] and n and n[0] != x["chapter"]:
            name = WORDS[x["chapter"] - 1].lower() if x["chapter"] <= 10 else str(x["chapter"])
            notes.append((x, f"{key} stands in chapter {name}: its number says chapter {n[0]}."))
        if len(n) < 2:
            continue
        parent, prev = tuple(n[:-1]), last.get(tuple(n[:-1]))
        if prev is not None:
            was = ".".join(map(str, parent + (prev,)))
            if n[-1] <= prev:
                notes.append((x, f"{key} comes after {was}: the numbers go backwards here."))
            elif n[-1] > prev + 1:
                notes.append((x, f"{key} comes after {was}: {'.'.join(map(str, parent + (prev + 1,)))} is missing."))
        last[parent] = n[-1]
    return notes


_PLAN_N = re.compile(r"\b(?:sample\s+size\s+(?:of\s+|was\s+|is\s+|will\s+be\s+)?(?:n\s*=\s*)?|a\s+total\s+of\s+|(?:n|N)\s*=\s*)(\d{2,5})\b(?!\s*%)")
_GOT_N = re.compile(r"\b(?:of\s+the\s+|all\s+|a\s+total\s+of\s+)?(\d{2,5})\s+(?:respondents|participants|students|questionnaires|nurses|patients|people)\b(?![^.]*\b(?:were\s+)?(?:distributed|issued|sent|given\s+out)\b)", re.I)


def sample_notes(paras):
    """the sample chapter three plans against the number chapter four counts (a response rate when it is fewer)"""
    three = " ".join(x["text"] for x in paras if x["chapter"] == 3 and x["kind"] == "body")
    four = " ".join(x["text"] for x in paras if x["chapter"] == 4 and x["kind"] in ("body", "caption"))
    if not three or not four:
        return []
    m = _PLAN_N.search(three)
    if not m:
        return []
    planned = int(m.group(1))
    counts = [int(g) for g in _GOT_N.findall(four)]
    counts += [int(g) for g in re.findall(r"\((?:N|n)\s*=\s*(\d{2,5})\)", four)]
    counts = [c for c in counts if 10 <= c <= 100000]
    if not counts:
        return []
    got = max(set(counts), key=counts.count)
    if got == planned:
        return []
    first4 = next((x for x in paras if x["chapter"] == 4 and x["kind"] == "body"), None)
    if not first4:
        return []
    if got < planned:
        return [(first4, f"Chapter three plans a sample of {planned}; chapter four counts {got}, a response rate of {got / planned * 100:.1f}%. Say so at the start of chapter four.")]
    return [(first4, f"Chapter three plans a sample of {planned}, but chapter four counts {got}, more than were planned: check which is right.")]


_FUTURE = re.compile(r"\b(?:will|shall)\s+(?:be\s+)?[a-z]+(?:ed|en|t)\b|\bwill\s+(?:be\s+)?(?:used|done|given|taken|made|sought|obtained|collected|analysed|analyzed|selected|recruited|included|excluded|employed|adopted|conducted|carried|entered|coded|presented|computed|calculated|kept|stored|administered|distributed|explained|informed|assured|protected|destroyed)\b", re.I)


def future_sentences(paras):
    """chapter three's sentences in the future tense (a finished study reports what was done): [(paragraph, start, sentence)]"""
    out = []
    for x in paras:
        if x["chapter"] != 3 or x["kind"] != "body":
            continue
        t = x["text"]
        for m in re.finditer(r"[^.!?]+[.!?]?", t):
            s = m.group(0)
            if _FUTURE.search(s) and not re.search(r"\b(?:future|further)\s+(?:research|studies|study)\b", s, re.I):
                lead = len(s) - len(s.lstrip())
                out.append((x, m.start() + lead, s.strip()))
    return out


# ---------------------------------------------------------------- the smallest change
_TOK = re.compile(r"\s+|[A-Za-z0-9’']+|[^\sA-Za-z0-9’']")


def smallest(old, new):
    """[(start, end, text)] in OLD: the smallest changes that make NEW of it, word by word"""
    a, b = _TOK.findall(old), _TOK.findall(new)
    pos, at = [], 0
    for t in a:
        pos.append(at)
        at += len(t)
    pos.append(at)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        out.append((pos[i1], pos[i2], "".join(b[j1:j2])))
    return out


# ---------------------------------------------------------------- writing: tracked changes and margin notes
class Marker:
    def __init__(self, doc):
        self.doc = doc
        ids = [int(e.get(qn("w:id"))) for e in doc.element.body.iter() if e.tag in (qn("w:ins"), qn("w:del")) and (e.get(qn("w:id")) or "").isdigit()]
        self.next_id = (max(ids) + 1) if ids else 9001
        self.when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.made = 0
        self.notes = 0

    def _mark(self, tag):
        el = self.doc.element.makeelement(qn(tag), {})
        el.set(qn("w:id"), str(self.next_id))
        el.set(qn("w:author"), AUTHOR)
        el.set(qn("w:date"), self.when)
        self.next_id += 1
        return el

    @staticmethod
    def _split(run, t, k):
        """splits RUN (one w:t, T) at character K: returns (left run, right run); K at an end returns the run itself"""
        text = t.text or ""
        if k <= 0 or k >= len(text):
            return (None, run) if k <= 0 else (run, None)
        left = copy.deepcopy(run)
        lt = next(e for e in left if e.tag == qn("w:t"))
        lt.text = text[:k]
        lt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = text[k:]
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        run.addprevious(left)
        return left, run

    def change(self, para, edits):
        """makes EDITS [(start, end, new text)] in PARA as tracked changes; returns how many were made (an edit that touches
        anything but ordinary words is left out)"""
        segs = _segments(para["p"]._p)
        made = 0
        for s, e, new in sorted(edits, key=lambda x: (-x[0], -x[1])):
            if s >= e and not new:
                continue
            # the pieces under [s, e) (an insertion: the piece it goes into, or the one before it)
            at, pieces = 0, []
            for seg in segs:
                a, b = at, at + len(seg[2])
                at = b
                if (s < b and e > a) or (s == e and a <= s <= b and seg[3]):
                    pieces.append((seg, a, b))
                    if s == e:
                        break
            if not pieces or not all(p[0][3] for p in pieces):
                continue
            if len({p[0][0].getparent() for p in pieces}) != 1:
                continue
            first, last = pieces[0], pieces[-1]
            if s == e:                                   # only words put in
                run, t = first[0][0], first[0][1]
                k = s - first[1]
                left, right = self._split(run, t, k)
                anchor = left if left is not None else None
                ins = self._mark("w:ins")
                nr = copy.deepcopy(run)
                for ch in list(nr):
                    if ch.tag != qn("w:rPr"):
                        nr.remove(ch)
                nt = nr.makeelement(qn("w:t"), {})
                nt.text = new
                nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                nr.append(nt)
                ins.append(nr)
                if anchor is not None:
                    anchor.addnext(ins)
                else:
                    right.addprevious(ins)
                made += 1
                segs = _segments(para["p"]._p)
                continue
            # split the first and the last run at the edges of the change
            r0, t0 = first[0][0], first[0][1]
            _l, r0b = self._split(r0, t0, s - first[1])
            if last is first:
                rl, tl = r0b, next(x for x in r0b if x.tag == qn("w:t"))
                rlb, _r = self._split(rl, tl, e - max(s, first[1]))
                runs = [rlb]
            else:
                rl, tl = last[0][0], last[0][1]
                rlb, _r = self._split(rl, tl, e - last[1])
                mids = [p[0][0] for p in pieces[1:-1]]
                runs = [r0b] + mids + [rlb]
            runs = [r for r in runs if r is not None]
            if not runs:
                continue
            dele = self._mark("w:del")
            runs[0].addprevious(dele)
            for r in runs:
                for t in r.findall(qn("w:t")):
                    t.tag = qn("w:delText")
                    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                dele.append(r)
            if new:
                ins = self._mark("w:ins")
                nr = copy.deepcopy(runs[0])
                for ch in list(nr):
                    if ch.tag != qn("w:rPr"):
                        nr.remove(ch)
                nt = nr.makeelement(qn("w:t"), {})
                nt.text = new
                nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                nr.append(nt)
                ins.append(nr)
                dele.addnext(ins)
            made += 1
            segs = _segments(para["p"]._p)
        self.made += made
        return made

    def note(self, para, words):
        """a margin note on PARA (its first words); False when it has none to hang on"""
        runs = [r for r in para["p"].runs if r.text.strip()]
        if not runs:
            return False
        try:
            self.doc.add_comment(runs[:1] if len(runs) > 1 else runs, text=words, author=AUTHOR, initials=INITIALS)
            self.notes += 1
            return True
        except Exception:
            return False


def visible_text(para):
    """the paragraph's words as they read now (deleted words out, put-in words in): for checking what was made"""
    out = []
    for el in para["p"]._p.iter():
        if el.tag == qn("w:t"):
            anc, skip = el.getparent(), False
            while anc is not None and anc is not para["p"]._p:
                if anc.tag in (qn("w:del"), qn("w:moveFrom")):
                    skip = True
                    break
                anc = anc.getparent()
            if not skip:
                out.append(el.text or "")
        elif el.tag == qn("w:tab"):
            out.append("\t")
    return "".join(out)
