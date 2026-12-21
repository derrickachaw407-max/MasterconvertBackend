"""Academic-Home 7.0: the Word file of a research project's results and discussion (chapters four and five).

The owner, 28 Nov 2026: "Make it like the attached document unless users have and want it their own
way." His document: Times New Roman 12, double spacing, justified; a contents page and a list of tables; in chapter four,
for each section, the paragraph that reads the table, the table's title over it ("Table 4.1: … (n=120)"), the table
(Characteristic | Frequency (n) | Percentage (%), each question's name in bold capitals, a Total row), the line that
introduces the figure, the figure, its title under it and "SOURCE: Field Data (year)"; chapter five with its discussion
part by part, the conclusion and the recommendations by whom they are for, numbered; then the references.

results_to_docx(payload, out_dir): payload = {spec (results70.clean_spec's), texts {table no: its paragraph}, sections
(chapter five, as the app was given them), references, references_title, marks, look, style, date, cover, logo}.
The tables and the figures are made again here from the person's counts: nothing of them is taken on trust from outside.
"""
import io
import os
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches as DocxInches, Pt as DocxPt

import analysis70 as A
import charts70 as C
import converters as cv
import results70 as R

_WORDS = {1: "ONE", 2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT", 9: "NINE", 10: "TEN"}


def results_to_docx(payload, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "Results_and_Discussion.docx")
    raw = payload.get("look") if isinstance(payload.get("look"), dict) else {}
    if str(raw.get("preset") or "style") == "style":
        look = dict(cv.PROPOSAL_LOOK)
        look["margin_left"] = 1.5 if raw.get("binding") is True else 1.0
    else:
        look = cv.doc_look(raw, payload.get("style"))
    cv._LOOK.v = look
    try:
        _sp = payload.get("spec") if isinstance(payload.get("spec"), dict) else {}
        A.set_dec(((_sp.get("plan") or {}).get("present") or {}).get("dec"))       # 8.0: the decimals chosen for the chapter
    except Exception:
        A.set_dec(1)
    try:
        doc, heads, caps = _build(payload, {})
        pages = {}
        try:
            probe = os.path.join(out_dir, "layout")
            os.makedirs(probe, exist_ok=True)
            first = os.path.join(probe, "probe.docx")
            cv._v91_black12(doc)
            doc.save(first)
            pages = cv._laid_out_pages(first, probe, heads, caps)
        except Exception as e:
            import logging as _logging
            _logging.getLogger("academic-home").warning(f"Results: the contents' page numbers were not worked out: {cv._why_c(e)}")
        doc, heads, caps = _build(payload, pages)
        if any(bm not in pages for bm, _ in heads):
            cv._ask_word_to_update(doc)
        cv._v91_black12(doc)
        doc.save(out_path)
        return out_path
    finally:
        cv._LOOK.v = None
        A.set_dec(1)


def _build(payload, pages):
    spec = payload["spec"]
    plan = spec["plan"]
    qual = spec.get("kind") == "qual"
    if qual:
        # 7.5: a qualitative study: chapter four is its themes (checked again here against the transcripts), set out from the
        # sections the app was given, every quotation in them its participant's own words
        import qual75 as Q
        q_themes, _rep = Q.recheck(spec.get("themes"), spec.get("people") or [], len(plan.get("objectives") or []))
        q_texts = {p_["code"]: Q.own_text(p_) for p_ in spec.get("people") or []}
        ch = {"chapter": plan.get("chapter") or 4, "sections": [], "n": len(spec.get("people") or []), "valid_note": ""}
    else:
        ch = R.chapter(spec)
    texts = payload.get("texts") if isinstance(payload.get("texts"), dict) else {}
    fin = payload.get("finish") if isinstance(payload.get("finish"), dict) else None
    five = [s for s in (payload.get("sections") or []) if isinstance(s, dict)]
    four = []
    if qual:                       # (chapter four's sections and chapter five's come together from the app)
        _n4 = ch["chapter"]
        four = [s_ for s_ in five if str(s_.get("number") or "").split(".")[0] == str(_n4)
                or str(s_.get("heading") or "").upper().startswith("CHAPTER %s:" % _WORDS.get(_n4, str(_n4)))]
        five = [s_ for s_ in five if s_ not in four]
    doc = Document()
    lk = cv._look()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = DocxInches(1)
    sec.left_margin = DocxInches(lk.get("margin_left", 1.0))
    text_w = 8.5 - lk.get("margin_left", 1.0) - 1.0
    sec.different_first_page_header_footer = True
    cv._add_page_number_footer(doc, lk["numbers"], lk["font"], lk["size"])
    cv._apa_styles(doc)
    doc.styles["Heading 3"].font.italic = False
    marks = payload.get("marks") if payload.get("marks") in ("ieee", "brackets", "parens", "raised") else None
    numbered = bool(marks)
    references = [r for r in (payload.get("references") or []) if isinstance(r, dict) and (r.get("text") or r.get("url"))]
    links = cv._CiteLinks(references, numbered, marks) if references else None
    if links is not None:
        links.plain = True
    # 7.7 (the owner, 4 Dec 2026: "… Absolutely nothing at all"): the study's own title, never a stand-in ("Results and
    # Discussion" stood on the cover of a study with no title)
    title = re.sub(r"\s+", " ", str(plan.get("title") or "")).strip()[:300]
    just = WD_ALIGN_PARAGRAPH.JUSTIFY if lk["align"] == "justify" else WD_ALIGN_PARAGRAPH.LEFT
    after = DocxPt(0 if lk["indent"] else round(lk["size"] * 0.67))
    bid, heads, toc, caps, lot, lof = [1], [], [], [], [], []

    def next_id():
        bid[0] += 1
        return bid[0]

    def para(align=None, spacing=None, before=0, after_pt=0, keep=False):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing = spacing or lk["spacing"]
        pf.space_before, pf.space_after = DocxPt(before), DocxPt(after_pt)
        if align is not None:
            p.alignment = align
        if keep:
            pf.keep_with_next = True
        return p

    def body(text, cited=False, keep=False):
        p = para(just, keep=keep)
        if lk["indent"]:
            p.paragraph_format.first_line_indent = DocxInches(0.5)
        p.paragraph_format.space_after = after
        cv._write_rich(p, text, links if cited else None)
        return p

    def heading(text, level, toc_text=None, new_page=False, after_pt=0):
        p = doc.add_paragraph(style=f"Heading {level}")
        pf = p.paragraph_format
        pf.line_spacing = lk["spacing"] if level > 1 else 1.5
        pf.space_before, pf.space_after = DocxPt(0 if new_page else (12 if level == 2 else 6)), DocxPt(after_pt)
        pf.page_break_before = bool(new_page)
        cv._write_rich(p, text, None, bold=True)
        bm = f"_Toc{300000 + len(heads)}"
        cv._xbookmark(p._p, bm, next_id())
        heads.append((bm, text))
        toc.append((bm, toc_text or text, level))
        return p

    def caption(label, text, tail="", into=None, centre=False, keep=True, before=6, after_pt=4):
        """A table's or a figure's title: "Table 4.1: …", bold; listed in the list of tables or of figures."""
        p = para(WD_ALIGN_PARAGRAPH.CENTER if centre else WD_ALIGN_PARAGRAPH.LEFT, spacing=1.15, before=before, after_pt=after_pt, keep=keep)
        p._p.append(cv._xrun(cv._sanitize_xml_text(label + ": " + text + tail), bold=True))
        bm = f"_Cap{len(caps)}"
        cv._xbookmark(p._p, bm, next_id())
        caps.append((bm, label, text))
        if into is not None:
            into.append((bm, label + ": " + text, 1))
        return p

    # ---------------------------------------------------------------- the cover
    cover = payload.get("cover") if isinstance(payload.get("cover"), dict) else {}
    used = [0.0]
    PAGE_PT = 9 * 72.0

    def cover_line(text, size=None, before=0, after_pt=0, bold=True, spacing=1.5):
        p = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=spacing, before=before, after_pt=after_pt)
        p._p.append(cv._xrun(cv._sanitize_xml_text(text), bold, size=size))
        sz = size or lk["size"]
        lines = max(1, -(-int(len(text) * sz * 0.66) // int(text_w * 72)))
        used[0] += before + after_pt + lines * sz * 1.15 * spacing
        return p

    inst = [re.sub(r"\s+", " ", str(x)).strip()[:160] for x in (cover.get("institution") or []) if str(x).strip()][:4] if isinstance(cover.get("institution"), list) else []
    authors = [a for a in (cover.get("authors") or []) if isinstance(a, dict) and str(a.get("name") or "").strip()][:12] if isinstance(cover.get("authors"), list) else []
    for i, line in enumerate(inst):
        cover_line(line.upper(), size=13 if i == 0 else 12, spacing=1.3)
    logo = payload.get("logo") if isinstance(payload.get("logo"), (bytes, bytearray)) else None
    has_logo = False
    if logo:
        try:
            from PIL import Image as _Im
            lw, lh = _Im.open(io.BytesIO(logo)).size
            k = min(1.25 / lh, 2.6 / lw)
            lp = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.0, before=22 if inst else 0, after_pt=0)
            shape = lp.add_run().add_picture(io.BytesIO(bytes(logo)), width=DocxInches(lw * k), height=DocxInches(lh * k))
            try:
                shape._inline.docPr.set("descr", "The logo of the institution")
            except Exception:
                pass
            used[0] += (22 if inst else 0) + lh * k * 72.0 + 4
            has_logo = True
        except Exception:
            has_logo = False
    if title:
        cover_line(title.upper(), size=14, before=(54 if has_logo else 110) if (inst or has_logo) else 170, after_pt=20)
    else:
        used[0] += (54 if has_logo else 110) if (inst or has_logo) else 170
    n4 = ch["chapter"]
    if fin:                                    # 7.5: Finish my research: the whole work, chapters one to five
        cover_line("RESEARCH REPORT", size=12, spacing=1.3)
    else:
        cover_line("CHAPTER %s: RESULTS" % _WORDS.get(n4, str(n4)), size=12, spacing=1.3)
        if five:
            cover_line("CHAPTER %s: DISCUSSION, CONCLUSION AND RECOMMENDATIONS" % _WORDS.get(n4 + 1, str(n4 + 1)), size=12, spacing=1.3)
    if authors:
        cover_line("BY", before=48, after_pt=10)
        for a in authors:
            line = re.sub(r"\s+", " ", str(a["name"])).strip().upper()[:80] + (("   " + re.sub(r"\s+", " ", str(a.get("id"))).strip().upper()[:40]) if a.get("id") else "")
            cover_line(line, spacing=1.15, after_pt=4)
    date = re.sub(r"\s+", " ", str(payload.get("date") or "")).strip()[:40]
    if date:
        last = lk["size"] * 1.15 * 1.5
        cover_line(date.upper(), before=max(28, int(PAGE_PT - used[0] - last - 30)))

    # ---------------------------------------------------------------- the contents and the lists (filled in below)
    def front(text):
        p = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=6)
        p.paragraph_format.page_break_before = True
        p._p.append(cv._xrun(text, bold=True))
        return p
    if fin and isinstance(fin.get("abstract"), dict):
        ab = fin["abstract"]
        heading("ABSTRACT", 1, new_page=True, after_pt=10)
        for key, label in (("introduction", "Introduction"), ("aim", "Aim"), ("methodology", "Methodology"), ("results", "Results"),
                           ("conclusion", "Conclusion")):
            words = re.sub(r"\s+", " ", str(ab.get(key) or "")).strip()[:3000]
            if words:
                p = para(just)
                p.paragraph_format.space_after = DocxPt(6)
                p._p.append(cv._xrun(label + ": ", bold=True))
                cv._write_rich(p, words, None)
        kw = re.sub(r"\s+", " ", str(ab.get("keywords") or "")).strip()[:400]
        if kw:
            p = para(just)
            p._p.append(cv._xrun("Keywords: ", bold=True))
            p._p.append(cv._xrun(cv._sanitize_xml_text(kw), italic=True))
    toc_anchor = front("TABLE OF CONTENTS")
    lot_anchor = front("LIST OF TABLES")
    lof_anchor = front("LIST OF FIGURES") if plan.get("charts") and not qual else None

    # ---------------------------------------------------------------- chapters as they were written and checked
    def write_generic(secs, cited_kinds=("discussion",)):
        for s in secs:
            kind, head, num, text = s.get("kind"), re.sub(r"\s+", " ", str(s.get("heading") or "")).strip()[:200], str(s.get("number") or "").strip()[:12], str(s.get("text") or "")
            try:
                lvl = max(1, min(int(s.get("level") or 2), 3))
            except (TypeError, ValueError):
                lvl = 2
            if lvl == 1:
                a, _, b = head.partition(":")
                heading(a.strip().upper(), 1, toc_text=head.upper(), new_page=True)
                if b.strip():
                    sb = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=10, keep=True)
                    sb._p.append(cv._xrun(b.strip().upper(), bold=True))
                continue
            heading((num + " " + head).strip(), lvl)
            if kind == "list" and isinstance(s.get("list"), list):
                for i, item in enumerate([re.sub(r"\s+", " ", str(x)).strip() for x in s["list"] if str(x).strip()][:40]):
                    p = para(just)
                    p.paragraph_format.left_indent = DocxInches(0.5)
                    p.paragraph_format.first_line_indent = DocxInches(-0.25)
                    p.paragraph_format.tab_stops.add_tab_stop(DocxInches(0.5))
                    p._p.append(cv._xrun("%d." % (i + 1)))
                    tab = OxmlElement("w:r")
                    tab.append(OxmlElement("w:tab"))
                    p._p.append(tab)
                    cv._write_rich(p, item, None)
            else:
                for block in [b for b in re.split(r"\n\s*\n|\n", text.strip()) if b.strip()]:
                    body(re.sub(r"\s+", " ", block).strip(), cited=(kind in cited_kinds))

    if fin and isinstance(fin.get("early"), list):
        write_generic([x for x in fin["early"] if isinstance(x, dict)][:160], cited_kinds=("cited", "discussion"))

    # ---------------------------------------------------------------- chapter four
    year = plan.get("year")
    present = plan.get("present") if isinstance(plan.get("present"), dict) else R.PRESENT_DEFAULT
    nums = R.numbers(ch, present) if not qual else {}
    if qual:
        # its sections as the app holds them (the introduction, a section for each theme and sub-theme, the summary); the table of
        # themes is made here from the themes that still stand; a sentence whose quotation isn't its participant's words goes
        _quoted = re.compile(r"“([^”]{3,600})” \((P\d{1,3})\)")

        def own_only(text):
            keep = []
            for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z“])", str(text or "").strip()):
                if all(Q.find(q, q_texts.get(code, "")) for q, code in _quoted.findall(sent)):
                    keep.append(sent)
            return " ".join(keep)
        heading("CHAPTER %s" % _WORDS.get(n4, str(n4)), 1, toc_text="CHAPTER %s: RESULTS" % _WORDS.get(n4, str(n4)), new_page=True)
        sub = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=10, keep=True)
        sub._p.append(cv._xrun("RESULTS", bold=True))
        for s_ in four:
            try:
                lvl = max(2, min(int(s_.get("level") or 2), 3))
            except (TypeError, ValueError):
                lvl = 2
            if str(s_.get("heading") or "").upper().startswith("CHAPTER"):
                continue
            heading(re.sub(r"\s+", " ", (str(s_.get("number") or "") + " " + str(s_.get("heading") or "")).strip())[:220], lvl)
            for block in [b for b in re.split(r"\n\s*\n", str(s_.get("text") or "").strip()) if b.strip()]:
                words = own_only(re.sub(r"\s+", " ", block).strip())
                if words:
                    body(words)
            if s_.get("kind") == "results" and q_themes:
                cap = "Themes and sub-themes of the study (N=%d)" % ch["n"]
                caption("Table %s" % ("1" if present.get("number") == "single" else "%d.1" % n4), cap, into=lot)
                rows = Q.table(q_themes, plan.get("objectives") or [])
                widths = [text_w * 0.30, text_w * 0.22, text_w * 0.33, text_w * 0.15]
                tb = cv._prop_table(doc, widths, len(rows) + 1, centre=True)
                for j, h in enumerate(["Objective", "Theme", "Sub-themes", "Participants (n)"]):
                    cv._prop_cell(tb.cell(0, j), h, bold=True, fill=cv._PROP_HEAD_FILL, width=widths[j], size=10, valign="center",
                                  align=None if j < 3 else WD_ALIGN_PARAGRAPH.CENTER)
                for i, r in enumerate(rows):
                    for j, c in enumerate([r["objective"], r["theme"], r["subthemes"], str(r["n"])]):
                        cv._prop_cell(tb.cell(i + 1, j), c, width=widths[j], size=10, valign="center", align=None if j < 3 else WD_ALIGN_PARAGRAPH.CENTER)
                _src = R.caption({"no": "1", "title": ""}, year, present)[2]
                sp = para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.15, before=2, after_pt=12)
                if _src:
                    sp._p.append(cv._xrun(_src, bold=True, italic=True))
    else:
        heading("CHAPTER %s" % _WORDS.get(n4, str(n4)), 1, toc_text="CHAPTER %s: RESULTS" % _WORDS.get(n4, str(n4)), new_page=True)
        sub = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=10, keep=True)
        sub._p.append(cv._xrun("RESULTS", bold=True))
        heading("%d.0 Introduction" % n4, 2)
        body(A.intro_line(ch["n"], plan.get("who"), plan.get("place"), ch["valid_note"]))
    # 8.0 (A, the owner 5 Dec 19:53): a table's figures (up to three, each a different kind), drawn first so that figures are
    # numbered on their own, in order
    figs_by = {}
    if plan.get("charts") and not qual:
        for s in ch["sections"]:
            for t in s["tables"]:
                try:
                    figs_by[t["no"]] = C.figure_pngs(t, present=present)
                except Exception:
                    figs_by[t["no"]] = []
    fnums = R.fig_numbers(ch, present, {k: len(v) for k, v in figs_by.items()}) if not qual else {}
    for s in ch["sections"]:
        heading("%s %s" % (s["no"], s["title"]), 2)
        for t in s["tables"]:
            dno = nums.get(t["no"], t["no"])
            words = re.sub(r"\s+", " ", str(texts.get(t["no"]) or "")).strip() or A.read_out(t, counts=bool(plan.get("counts")))
            body(R.renumber(words, nums, fnums))
            tcap, fcap, src = R.caption(t, year, present, no=dno)
            caption("Table " + dno, tcap.split(": ", 1)[1], into=lot)
            _table(doc, t, text_w, present)
            figs = figs_by.get(t["no"]) or []
            fnos = fnums.get(t["no"]) or []
            if figs and len(fnos) == len(figs):
                above = present.get("figcap") == "above"              # 8.0: the figure's title over it (APA 7) or under it
                body(A.figure_line(t, fno=fnos), keep=True).paragraph_format.space_before = DocxPt(10)
                from PIL import Image as _Im
                for (kind, png), fno in zip(figs, fnos):
                    if above:
                        caption("Figure " + fno, fcap.split(": ", 1)[1], into=lof, centre=True, before=6, after_pt=4)
                    pp = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.0, before=4, after_pt=4, keep=not above or bool(src))
                    w, h = _Im.open(io.BytesIO(png)).size
                    wide = min(text_w, 6.25)
                    tall = wide * h / float(w)
                    if tall > 7.6:                               # a tall figure is brought down to a page's room
                        wide, tall = wide * 7.6 / tall, 7.6
                    shape = pp.add_run().add_picture(io.BytesIO(png), width=DocxInches(wide), height=DocxInches(tall))
                    try:
                        shape._inline.docPr.set("descr", ("Figure %s: %s. The same figures are in Table %s." % (fno, fcap.split(": ", 1)[1], dno))[:250])
                    except Exception:
                        pass
                    if not above:
                        caption("Figure " + fno, fcap.split(": ", 1)[1], into=lof, centre=True, before=2, after_pt=0)
                    if src:
                        sp = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.15, before=2, after_pt=12)
                        sp._p.append(cv._xrun(src, bold=True, italic=True))
                    else:                                        # (no source line: the room under the figure stays)
                        para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.0, before=0, after_pt=6)
            elif src:
                sp = para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.15, before=2, after_pt=12)
                sp._p.append(cv._xrun(src, bold=True, italic=True))
            else:                                                # (no source line: the room under the table stays)
                para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.0, before=0, after_pt=6)

    # ---------------------------------------------------------------- chapter five (as it was written and checked)
    write_generic(five)

    # ---------------------------------------------------------------- the references
    if references:
        heading(str(payload.get("references_title") or "References").upper()[:40], 1, new_page=True, after_pt=10)
        for i, ref in enumerate(references):
            p = para(WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.left_indent = DocxInches(0.5)
            p.paragraph_format.first_line_indent = DocxInches(-0.5)
            text = str(ref.get("text") or "").strip()
            if numbered:
                p._p.append(cv._xrun(f"[{i + 1}] " if marks in (None, "ieee") else f"{i + 1}. "))
            if text:
                cv._write_rich(p, text + " ")
            url = str(ref.get("url") or "").strip()
            if url.startswith("http"):
                cv._write_url(p, url, plain=True)
            tail = str(ref.get("after") or "").strip()[:80]
            if tail:
                p._p.append(cv._xrun(" " + tail))
            cv._xbookmark(p._p, f"ref_{i + 1}", next_id())

    if isinstance(payload.get("appendix_blocks"), list) and payload["appendix_blocks"]:
        # 8.4: the appendices as the app's preview shows them (a questionnaire made from the data, and the consent form
        # when there is a proposal), in the same look as _appendices
        _appendix_blocks(payload["appendix_blocks"], heading, para, just, text_w, doc)
    elif fin and isinstance(fin.get("extras"), dict):
        _appendices(fin["extras"], title, heading, para, just, text_w, doc)
    elif isinstance(payload.get("extras"), dict) and payload["extras"]:
        # 8.4: results and discussion with the appendices of the proposal they belong to (the questionnaire or guide, and
        # the consent form)
        _appendices(payload["extras"], title, heading, para, just, text_w, doc)

    # ---------------------------------------------------------------- the contents and the lists, now that all is known
    if toc:
        t_ = cv._toc_table(doc, [(bm, cv._sanitize_xml_text(text), level) for bm, text, level in toc], text_w, 1.5, True, pages)
        toc_anchor._p.addnext(t_._tbl)
    if lot:
        t_ = cv._toc_table(doc, [(bm, cv._sanitize_xml_text(text), 1) for bm, text, _ in lot], text_w, 1.5, False, pages)
        lot_anchor._p.addnext(t_._tbl)
    else:
        lot_anchor._p.getparent().remove(lot_anchor._p)
    if lof_anchor is not None:
        if lof:
            t_ = cv._toc_table(doc, [(bm, cv._sanitize_xml_text(text), 1) for bm, text, _ in lof], text_w, 1.5, False, pages)
            lof_anchor._p.addnext(t_._tbl)
        else:
            lof_anchor._p.getparent().remove(lof_anchor._p)
    for h in doc.element.body.iter(qn("w:hyperlink")):
        if str(h.get(qn("w:anchor")) or "").startswith("ref_"):
            for u in list(h.iter(qn("w:u"))):
                u.getparent().remove(u)
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    try:
        pkg = doc.part.package
        for rid, rel in list(pkg.rels.items()):
            if str(rel.reltype).endswith("/metadata/thumbnail"):
                del pkg.rels[rid]
    except Exception:
        pass
    cp = doc.core_properties
    cp.title, cp.subject, cp.keywords, cp.comments, cp.category = title[:250], "", "", "", ""      # 7.7: no label of the app's own
    cv._blank_app_props(doc)
    cp.author = ", ".join(re.sub(r"\s+", " ", str(a["name"])).strip() for a in authors)[:250]
    cp.last_modified_by = ""
    import datetime as _dt
    cp.created = cp.modified = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, tzinfo=None)
    return doc, heads, caps


def _table(doc, t, text_w, present=None):
    """A table of the chapter, set out as the reference sets its own: a heading row, each question's name in bold
    capitals across the table, its answers under it, a Total row; fine grey lines; the numbers centred.
    8.0: present["table"]: "lines" (as the reference: every line, the heading row shaded), "apa" (APA 7: a line above and
    under the heading row and one at the end, nothing shaded), "plain" (a line between the rows, none down)."""
    present = present or R.PRESENT_DEFAULT
    style = present.get("table") or "lines"
    g = R.table_grid(t, present)
    ncol = len(g["head"])
    C_ = WD_ALIGN_PARAGRAPH.CENTER
    if g["wide"]:
        size = 10 if ncol <= 6 else 9
        first = max(1.7, text_w - 0.74 * (ncol - 1)) if t["kind"] == "scale" else 1.6
        rest = (text_w - first) / (ncol - 1)
        widths = [first] + [rest] * (ncol - 1)
    else:
        size = 11
        widths = [text_w - 2 * 1.45, 1.45, 1.45]
    if not g["wide"] and len(g["head"]) == 2:                # one column of "n (%)"
        widths = [text_w - 1.9, 1.9]
    tb = cv._prop_table(doc, widths, len(g["rows"]) + 1, centre=True)
    if style != "lines":
        _table_lines(tb, style)
    for j, h in enumerate(g["head"]):
        cv._prop_cell(tb.cell(0, j), h, bold=True, fill=cv._PROP_HEAD_FILL if style == "lines" else None, width=widths[j], size=size, valign="center",
                      align=None if j == 0 else C_)
    if style == "apa":
        for j in range(len(g["head"])):
            _cell_line(tb.cell(0, j), "bottom")
    for i, r in enumerate(g["rows"]):
        if r["kind"] == "group":
            cell = cv._prop_merge(tb.cell(i + 1, 0), tb.cell(i + 1, ncol - 1))
            cv._prop_cell(cell, r["cells"][0], bold=True, width=sum(widths), size=size, valign="center")
            continue
        for j, c in enumerate(r["cells"]):
            cv._prop_cell(tb.cell(i + 1, j), c, bold=(r["kind"] == "total"), width=widths[j], size=size, valign="center", align=None if j == 0 else C_)
    try:
        if len(g["rows"]) + 1 <= 18:
            cv._prop_keep(tb, whole_up_to=18)                     # a short table stays whole on its page
        else:                                                    # a long one may go over a page, but only between two questions
            kinds = ["head"] + [r["kind"] for r in g["rows"]]
            for ri, row in enumerate(tb.rows):
                nxt = kinds[ri + 1] if ri + 1 < len(kinds) else None
                if nxt in ("row", "total") or ri == 0:
                    for c in row.cells:
                        for pp in c.paragraphs:
                            pp.paragraph_format.keep_with_next = True
    except Exception:
        pass
    try:                                                         # the heading row comes again where a long table goes over a page
        trpr = tb.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)
    except Exception:
        pass
    return tb


def _table_lines(tb, style):
    """the table's own lines: APA: above it and at its end; plain: those and one between each pair of rows"""
    pr = tb._tbl.tblPr
    old = pr.find(qn("w:tblBorders"))
    if old is not None:
        pr.remove(old)
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement("w:" + edge)
        on = edge in ("top", "bottom") or (style == "plain" and edge == "insideH")
        e.set(qn("w:val"), "single" if on else "nil")
        if on:
            e.set(qn("w:sz"), "8" if edge in ("top", "bottom") else "4")
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), "000000" if edge in ("top", "bottom") else "A6A6A6")
        b.append(e)
    cv._wd_place(pr, b, cv._WD_TBLPR_ORDER)


def _cell_line(cell, edge):
    """one line under (or over) a cell, put where Word's format asks for it in the cell's properties"""
    tcpr = cell._tc.get_or_add_tcPr()
    tb = tcpr.find(qn("w:tcBorders"))
    if tb is None:
        tb = OxmlElement("w:tcBorders")
        cv._wd_place(tcpr, tb, cv._WD_TCPR_ORDER)
    e = OxmlElement("w:" + edge)
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), "6")
    e.set(qn("w:space"), "0")
    e.set(qn("w:color"), "000000")
    tb.append(e)


_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


def _appendix_blocks(apps, heading, para, just, text_w, doc):
    """8.4: appendices given as blocks ({"title", "blocks": [{"t": "centre" | "p" | "bold" | "italic" | "italic-centre" |
    "h" | "q" | "table", …}]}, app.py's _ap83_blocks), written in _appendices' look."""
    def small(text, bold=False, italic=False, align=WD_ALIGN_PARAGRAPH.LEFT, before=0, after_pt=6, keep=False):
        p = para(align, spacing=1.15, before=before, after_pt=after_pt, keep=keep)
        if text:
            p._p.append(cv._xrun(cv._sanitize_xml_text(str(text))[:2000], bold, italic))
        return p
    for app in [a for a in apps if isinstance(a, dict)][:8]:
        heading(str(app.get("title") or "")[:120], 1, new_page=True, after_pt=10)
        first_bold = True
        for b in [x for x in (app.get("blocks") or []) if isinstance(x, dict)][:400]:
            t, text = b.get("t"), str(b.get("text") or "")
            if t == "centre":
                small(text, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after_pt=10)
            elif t == "p":
                p = small("", align=just, after_pt=8)
                if b.get("lead"):
                    p._p.append(cv._xrun(cv._sanitize_xml_text(str(b["lead"])) + " ", True))
                p._p.append(cv._xrun(cv._sanitize_xml_text(text)[:3000]))
            elif t == "bold":
                small(text, bold=True, before=6 if first_bold else 10, after_pt=3, keep=True)
                first_bold = False
            elif t == "h":
                small(text, bold=True, before=3, after_pt=1, keep=True)
            elif t == "italic":
                small(text, italic=True, after_pt=5, keep=True)
            elif t == "italic-centre":
                small(text, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, before=8)
            elif t == "q":
                opts = [str(o) for o in (b.get("options") or [])][:12]
                qp = small("%s.  %s" % (b.get("n") or "", text), after_pt=2 if opts or b.get("line") else 7, keep=bool(opts or b.get("line")))
                qp.paragraph_format.left_indent = DocxInches(0.3)
                qp.paragraph_format.first_line_indent = DocxInches(-0.3)
                if opts:
                    op = small("     ".join("☐ " + o for o in opts), after_pt=7)
                    op.paragraph_format.left_indent = DocxInches(0.3)
                elif b.get("line"):
                    lp = small("______________________________", after_pt=7)
                    lp.paragraph_format.left_indent = DocxInches(0.3)
            elif t == "table":
                head = [str(h) for h in (b.get("head") or [])][:12]
                rows = [[str(c) for c in r][:len(head)] for r in (b.get("rows") or []) if isinstance(r, list)][:60]
                if len(head) < 2:
                    continue
                k = len(head) - 2
                ws = 0.52
                wq = max(1.6, text_w - 0.42 - ws * k)
                t_ = cv._prop_table(doc, [0.42, wq] + [ws] * k, len(rows) + 1, centre=True)
                for ci, h in enumerate(head):
                    cv._prop_cell(t_.cell(0, ci), h, bold=True, fill=cv._PROP_HEAD_FILL, width=0.42 if ci == 0 else wq if ci == 1 else ws,
                                  align=WD_ALIGN_PARAGRAPH.LEFT if ci == 1 else WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                for ri, r in enumerate(rows):
                    for ci in range(len(head)):
                        cv._prop_cell(t_.cell(ri + 1, ci), r[ci] if ci < len(r) else "", width=0.42 if ci == 0 else wq if ci == 1 else ws,
                                      align=WD_ALIGN_PARAGRAPH.LEFT if ci == 1 else WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                try:
                    cv._prop_keep(t_)
                except Exception:
                    pass
                small("", after_pt=2)


def _appendices(extras, title, heading, para, just, text_w, doc):
    """7.5: a final report's appendices: the questionnaire (or the interview guide) and the informed consent form, as the
    proposal had them (a budget and a work plan belong to a proposal: the app doesn't send them)"""
    n = [0]

    def appendix(name):
        heading("APPENDIX %s: %s" % (_ROMAN[n[0]], name), 1, new_page=True, after_pt=10)
        n[0] += 1

    def small(text, bold=False, italic=False, align=WD_ALIGN_PARAGRAPH.LEFT, before=0, after_pt=6, keep=False):
        p = para(align, spacing=1.15, before=before, after_pt=after_pt, keep=keep)
        if text:
            p._p.append(cv._xrun(cv._sanitize_xml_text(str(text))[:2000], bold, italic))
        return p
    tool = extras.get("instrument") if isinstance(extras.get("instrument"), dict) else None
    if tool and isinstance(tool.get("sections"), list) and tool["sections"]:
        guide = tool.get("kind") == "guide"
        appendix("INTERVIEW GUIDE" if guide else "QUESTIONNAIRE")
        if title:
            small(title.upper(), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after_pt=10)
        if tool.get("intro"):
            small(tool["intro"], align=just, after_pt=8)
        if not guide:
            for qi, q in enumerate([q for q in (tool.get("background") or []) if isinstance(q, dict)][:30]):
                if qi == 0:
                    small("Section A: Background", bold=True, before=6, keep=True)
                qp = small("%d.  %s" % (qi + 1, q.get("q") or ""), after_pt=2, keep=bool(q.get("options")))
                qp.paragraph_format.left_indent = DocxInches(0.3)
                qp.paragraph_format.first_line_indent = DocxInches(-0.3)
                if isinstance(q.get("options"), list) and q["options"]:
                    op = small("     ".join("☐ " + str(o) for o in q["options"][:12]), after_pt=7)
                    op.paragraph_format.left_indent = DocxInches(0.3)
        for sct in [x for x in tool["sections"] if isinstance(x, dict)][:12]:
            small(sct.get("title") or "", bold=True, before=10, after_pt=3, keep=True)
            items = sct.get("questions") if guide else sct.get("items")
            if not guide:
                scale = cv._PROP_SCALES["frequency" if sct.get("scale") == "frequency" else "agreement"]
                small("Tick one box for each statement: " + ", ".join("%d = %s" % (i + 1, name) for i, (_a, name) in enumerate(scale)) + ".", italic=True, after_pt=5, keep=True)
                ws = 0.52
                wq = text_w - 0.42 - ws * len(scale)
                rows = [str(i) for i in (items or [])][:40]
                t = cv._prop_table(doc, [0.42, wq] + [ws] * len(scale), len(rows) + 1, centre=True)
                cv._prop_cell(t.cell(0, 0), "No.", bold=True, fill=cv._PROP_HEAD_FILL, width=0.42, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                cv._prop_cell(t.cell(0, 1), "Statement", bold=True, fill=cv._PROP_HEAD_FILL, width=wq, size=10.5, valign="center")
                for ci, (abbr, _n) in enumerate(scale):
                    cv._prop_cell(t.cell(0, 2 + ci), abbr, bold=True, fill=cv._PROP_HEAD_FILL, width=ws, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                for ri, it in enumerate(rows):
                    cv._prop_cell(t.cell(ri + 1, 0), str(ri + 1), width=0.42, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                    cv._prop_cell(t.cell(ri + 1, 1), it, width=wq, size=10.5, valign="center")
                    for ci in range(len(scale)):
                        cv._prop_cell(t.cell(ri + 1, 2 + ci), str(ci + 1), width=ws, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                try:
                    cv._prop_keep(t)
                except Exception:
                    pass
                small("", after_pt=2)
            else:
                for qi, q in enumerate([str(x) for x in (items or [])][:30]):
                    p = small("%d.  %s" % (qi + 1, q), after_pt=5)
                    p.paragraph_format.left_indent = DocxInches(0.4)
                    p.paragraph_format.first_line_indent = DocxInches(-0.3)
    consent = [c for c in (extras.get("consent") or []) if isinstance(c, dict) and c.get("p")]
    if consent:
        appendix("INFORMED CONSENT FORM")
        if title:
            small(title.upper(), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after_pt=8)
        for c in consent[:20]:
            if c.get("h"):
                small(c["h"], bold=True, before=3, after_pt=1, keep=True)
            small(c["p"], align=just, after_pt=5)
