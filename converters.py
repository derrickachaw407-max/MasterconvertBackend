"""
MasterConvert conversion engine.
Real conversions using LibreOffice (rendering-accurate formats) and
structural rebuilding (python-docx/pptx/openpyxl) for formats that have
no direct renderer path between them.
"""
import datetime
import io
import hashlib
import os
import re
import copy
import subprocess as _subprocess_plain
import safe70 as _safe70
subprocess = _safe70.procs       # 7.0: helper programs get nothing secret of the server's surroundings, and no way out
import signal
import threading
import tempfile
import shutil
import statistics
import unicodedata
from collections import Counter
from docx import Document
from docx.shared import Inches as DocxInches, Pt as DocxPt, RGBColor as DocxRGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from pptx.oxml.ns import qn as pptx_qn
from docx.oxml import OxmlElement
from docx.enum.style import WD_STYLE_TYPE
import json as _json
from openpyxl.comments import Comment as XlsxComment
from openpyxl.styles import Alignment as XlsxAlignment
from openpyxl.packaging.custom import StringProperty as XlsxStringProperty
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from docx.text.run import Run as DocxRun
from pptx import Presentation
from pptx.util import Inches as PptxInches, Pt, Length, Emu
from pptx.enum.text import PP_ALIGN, MSO_AUTO_SIZE
from pptx.dml.color import RGBColor as PptxRGBColor
from pptx.enum.dml import MSO_FILL_TYPE, MSO_COLOR_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_MARKER_STYLE
from pptx.chart.data import CategoryChartData
from pptx.text.text import _Run
from pptx.opc.constants import RELATIONSHIP_TYPE as _PPTX_RT
import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font as XlsxFont, PatternFill as XlsxPatternFill
from lxml import etree

import pypdf
import pdfplumber


# 7.9: PDFium (pypdfium2) is not safe to use from two threads at once: two people drawing PDF pages at the same moment in
# one server process stopped the whole process (SIGABRT, "bad_variant_access", found with a crowd of made-up people on
# 5 Dec 2026), and every request that process was answering failed with it. One document at a time, in each process.
import threading as _threading
_PDFIUM_LOCK = _threading.RLock()


def _pdfium_picture(page, dpi, forms=False):
    """(under _PDFIUM_LOCK) a page drawn as an RGB picture of our own; the page's drawing is closed here, under the lock,
    not left to the garbage collector (which would close it later, in any thread, after its document was closed)"""
    bitmap = page.render(scale=dpi / 72.0, may_draw_forms=forms)
    try:
        pil = bitmap.to_pil()
        try:
            return pil.convert("RGB")
        finally:
            pil.close()
    finally:
        bitmap.close()


def _safe_xml(blob):
    """7.9 (the owner's reel on security holes, 5 Dec 2026): a part of a person's own file read as XML with no entities
    from outside it, no network and no DTD, whatever lxml's defaults are where the server is built (one reader a call:
    lxml's readers aren't shared between threads)."""
    return etree.fromstring(blob, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))


def _why_c(e):
    """6.6, round 128: an exception as the server's log may say it, its kind and where it happened in our files, never its
    message (a message can quote a line of the person's file; the privacy notice says the logs never hold that)."""
    try:
        where, tb = "", getattr(e, "__traceback__", None)
        while tb is not None:
            name = tb.tb_frame.f_code.co_filename
            if os.path.dirname(os.path.abspath(name)) == os.path.dirname(os.path.abspath(__file__)):
                where = f" at {os.path.basename(name)} line {tb.tb_lineno}"
            tb = tb.tb_next
        return type(e).__name__ + where
    except Exception:
        return type(e).__name__


def _stderr_safe(err, keep=14):
    """6.6, round 128: a helper process's error output as the log may keep it: where it failed (file, line, function) and
    the kind of each exception, never a message."""
    text = err.decode("utf-8", "replace") if isinstance(err, (bytes, bytearray)) else str(err or "")
    out = []
    for line in text.splitlines():
        m = re.match(r'^\s*File "([^"]+)", line (\d+)(?:, in ([\w<>.]+))?', line)
        if m:
            out.append(f"  {os.path.basename(m.group(1))} line {m.group(2)}" + (f" in {m.group(3)}" if m.group(3) else ""))
            continue
        m = re.match(r"^([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt))\b", line)
        if m:
            out.append(m.group(1).rsplit(".", 1)[-1])
    return "\n".join(out[-keep:]) or "(no traceback)"


class ConversionError(Exception):
    pass


def _safe_load(fn, *args, **kwargs):
    """Calls a file-loading function (Document(), Presentation(),
    openpyxl.load_workbook(), pypdf.PdfReader()), converting any failure
    into a clear ConversionError instead of letting a raw library
    exception — a corrupted zip, malformed XML, a structure nested deep
    enough that lxml's parser refuses it outright — propagate with an
    unhelpful, implementation-exposing message."""
    try:
        return fn(*args, **kwargs)
    except ConversionError:
        raise
    except Exception as e:
        raise ConversionError(
            f"Couldn't open this file — it may be corrupted, password-protected, "
            f"or in an unexpected format ({type(e).__name__})."
        )


def _iter_block_items(doc):
    """Yields each paragraph and table in a python-docx Document in actual
    document order. python-docx's own .paragraphs and .tables are separate
    flat lists with no ordering between them — without this, a table
    embedded between two paragraphs silently gets processed out of order
    (or, in the old docx_to_pptx, not at all, since it only ever walked
    .paragraphs). This is the standard recipe for this since python-docx
    doesn't expose a unified iterator itself."""
    body = doc.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield DocxParagraph(child, doc)
        elif child.tag == qn("w:tbl"):
            yield DocxTable(child, doc)


_BULLET_RE = re.compile(
    r"^([\u2022\u25CF\u25AA\u25E6\uf0b7\uf0a7\uf076\uf0d8\x7f\-\*]|\d{1,3}[\.\)])\s+"
)
_SENTENCE_END_RE = re.compile(r"[.!?][\'\")\]]*$")
_SHORT_LINE_LEN = 70  # a full wrapped line in a standard document usually runs
                      # much longer than this; a short line ending a sentence
                      # is the most reliable signal pypdf gives us that a
                      # paragraph has actually finished, since it never
                      # exposes real layout/whitespace metadata to check instead.


def _reconstruct_paragraphs(raw_text, font_headings=None, allow_heading_fallback=True):
    """pypdf's extract_text() reflects the PDF's internal line-by-line visual
    layout, not its semantic paragraph structure — a single paragraph comes
    back as many short lines with no reliable blank-line separator, and two
    genuinely distinct paragraphs can butt up against each other with no gap
    at all. Dumping each raw line as its own Word paragraph (the old
    behavior) produces a broken, hard-wrapped look with a line break after
    every few words. This rejoins wrapped lines into real flowing
    paragraphs: lines keep accumulating into the same paragraph until one
    both ends a sentence AND is short (the two together are the closest
    signal available that this was genuinely the last line of a paragraph,
    rather than a mid-sentence wrap that happens to land near a period).
    Bullet/numbered list items and short heading-like lines are kept on
    their own line instead, since those usually aren't meant to be joined
    with what follows. font_headings, if given, is this page's {line_text:
    level} map from _extract_pdf_font_size_headings — real typographic
    signal takes precedence over the text-shape-only heuristic below when
    a line matches. allow_heading_fallback disables that text-shape guess
    entirely when there's no font_headings data to fall back on — used for
    OCR'd text specifically, confirmed directly to need this: OCR output
    line-wraps according to the scanned image's visual layout rather than
    sentence structure, so an ordinary line that happens to lack ending
    punctuation (because the sentence continues on the next OCR line) is
    otherwise easy to misclassify as a heading. Returns a list of (text,
    kind) tuples, kind in {"para", "bullet", "heading1", "heading2",
    "heading3"}."""
    font_headings = font_headings or {}
    lines = [l.strip() for l in raw_text.split("\n")]
    items = []
    current = []

    def flush():
        if current:
            items.append((" ".join(current).strip(), "para"))
            current.clear()

    for line in lines:
        if not line:
            flush()
            continue
        font_level = font_headings.get(line)
        if font_level is not None:
            flush()
            items.append((line, f"heading{font_level}"))
            continue
        if _BULLET_RE.match(line):
            flush()
            _m = _BULLET_RE.match(line)
            # "1." / "2)" markers are numbered steps, not bullets — keeping
            # them apart is what lets Word number them again (they used to
            # come out as plain bullets with the numbers stripped).
            items.append((_BULLET_RE.sub("", line).strip(), "number" if (_m and _m.group(1)[:1].isdigit()) else "bullet"))
            continue
        ends_sentence = bool(_SENTENCE_END_RE.search(line))
        if (
            allow_heading_fallback and not font_headings
            and not current and not ends_sentence and len(line) < 80 and line[:1].isupper()
        ):
            # A short line, sitting on its own, that doesn't end mid-sentence
            # and starts capitalized reads as a heading far more often than
            # not — e.g. "Section One", "PDF Test Document" — this no longer
            # relies on line.istitle()-style checks, which break on any line
            # containing an all-caps acronym. Used as a fallback only when
            # font_headings has no real typographic data for this page at
            # all (a pdfplumber parse failure) — real font-size signal
            # always wins over this text-shape guess when both are present.
            items.append((line, "heading3"))
            continue
        current.append(line)
        if ends_sentence and len(line) < _SHORT_LINE_LEN:
            flush()
    flush()
    return items




def _extract_pdf_font_size_headings(pdfplumber_pdf):
    """Uses pdfplumber's real per-character font size and weight data
    (pypdf's extract_text() returns plain strings with no typographic
    info at all) to detect which lines across the document are genuine
    headings — text visibly larger than the document's own body text —
    rather than relying purely on the text-shape heuristic in
    _reconstruct_paragraphs (short, capitalized, doesn't end
    mid-sentence), which has no way to see an actual font-size jump.
    Distinct heading sizes are ranked into levels (the largest text in
    the document becomes level 1, the next distinct size level 2, and
    so on, capped at 3) rather than using a fixed size-ratio cutoff —
    confirmed directly that a fixed ratio threshold conflates a 24pt
    document title and a 16pt section heading into the same level,
    since both comfortably clear a single "big enough" bar. Returns
    (headings_by_page, body_size) where headings_by_page maps
    page_index -> {line_text: level}.

    Takes an already-open pdfplumber PDF object, not a path — this and
    _extract_pdf_ruled_tables used to each open their own independent
    pdfplumber.open() on the same file, the latter doing so once per
    page. Profiled directly against a realistic 10-page document and
    confirmed pdfplumber's own page-parsing machinery (page.objects and
    everything it triggers) accounted for the overwhelming majority of
    this function's total time -- re-opening and re-parsing the entire
    file body eleven separate times for one document's worth of work.
    pdf_to_docx now opens the file exactly once and passes that same
    object to both functions.
    """
    all_sizes = Counter()
    page_lines = []
    try:
        for page_idx, page in enumerate(pdfplumber_pdf.pages):
            try:
                words = page.extract_words(extra_attrs=["size", "fontname"])
            except Exception:
                page_lines.append((page_idx, {}))
                continue
            lines = {}
            for w in words:
                key = round(w["top"])
                lines.setdefault(key, []).append(w)
            line_data = {}
            for top, line_words in lines.items():
                text = " ".join(w["text"] for w in line_words).strip()
                if not text:
                    continue
                size = max(w["size"] for w in line_words)
                bold = any("bold" in w["fontname"].lower() for w in line_words)
                line_data[top] = (text, size, bold)
                all_sizes[round(size)] += len(text)  # weighted by character count, so
                # body text (far more total characters than any heading) dominates
            page_lines.append((page_idx, line_data))
    except Exception:
        return {}, None  # a malformed/unusual PDF structure pdfplumber can't parse falls
        # back to the existing text-pattern-only heading heuristic, not a hard failure

    if not all_sizes:
        return {}, None
    body_size = all_sizes.most_common(1)[0][0]

    candidate_sizes = sorted({s for s in all_sizes if s >= body_size * 1.15}, reverse=True)
    size_to_level = {}
    level = 1
    prev_size = None
    for s in candidate_sizes:
        if prev_size is not None and prev_size - s >= 1:
            level += 1     # each distinct heading size is its own level (Word's Heading 1/2 can differ by a single point)
        size_to_level[s] = level
        prev_size = s
        if level > 3:
            break

    headings_by_page = {}
    for page_idx, line_data in page_lines:
        page_headings = {}
        for top, (text, size, bold) in line_data.items():
            if len(text) > 120:
                continue  # a genuine heading is short; a large pull-quote or similar isn't safe to treat as one
            rounded = round(size)
            if rounded in size_to_level:
                page_headings[text] = size_to_level[rounded]
        if page_headings:
            headings_by_page[page_idx] = page_headings
    return headings_by_page, body_size


def _extract_pdf_ruled_tables(pdfplumber_pdf, page_idx):
    """Detects tables on one page via pdfplumber's default ruled-line
    strategy only — deliberately not the more permissive text-alignment
    strategy, confirmed directly to be unsafe: tested against a real
    page of ordinary prose, the text-alignment strategy swallowed the
    entire page (headings and paragraphs alike) into one garbled
    "table" based on incidental column alignment, which would corrupt
    far more content than the tables it might additionally catch are
    worth. The trade-off is real but the right one: a table with no
    visible ruling lines at all is missed and falls back to the
    existing paragraph-reconstruction text flow, rather than risking a
    false positive that corrupts a page of real prose.

    Takes an already-open pdfplumber PDF object, not a path — see
    _extract_pdf_font_size_headings for why (this was, until now, the
    more severe half of that same problem: called once per page, each
    call re-opening and re-parsing the entire file just to use one page
    of the result)."""
    try:
        if page_idx >= len(pdfplumber_pdf.pages):
            return []
        return pdfplumber_pdf.pages[page_idx].extract_tables()
    except Exception:
        return []


def _ocr_pdf_page(pdf_path, page_num, work_dir):
    """Rasterizes one PDF page (1-indexed, matching pdftoppm's -f/-l page
    numbering) and runs tesseract on it — the same rasterize-then-OCR
    pattern already used for pdf_to_pptx, scoped here to a single page
    rather than the whole document, since pdf_to_docx only ever needs
    OCR for the specific pages that had no extractable text at all
    (most PDFs are mostly or entirely text-based already). Returns the
    recognized text, or an empty string on any failure — OCR not
    working shouldn't sink the rest of the conversion, just leave that
    one page's placeholder message in place."""
    page_prefix = os.path.join(work_dir, f"ocr_page_{page_num}")
    try:
        subprocess.run(
            ["pdftoppm", "-png", "-r", "200", "-f", str(page_num), "-l", str(page_num), pdf_path, page_prefix],
            capture_output=True, text=True, timeout=30, check=True
        )
    except Exception:
        return ""
    png_candidates = [f for f in os.listdir(work_dir) if f.startswith(f"ocr_page_{page_num}") and f.endswith(".png")]
    if not png_candidates:
        return ""
    png_path = os.path.join(work_dir, png_candidates[0])
    try:
        ocr = subprocess.run(
            ["tesseract", png_path, "-", "--psm", "6"],
            capture_output=True, text=True, timeout=30
        )
        return ocr.stdout.strip()
    except Exception:
        return ""
    finally:
        try:
            os.remove(png_path)  # scratch file — not part of the delivered output
        except OSError:
            pass


# ---------------------------------------------------------- PPTX templates
PPTX_TEMPLATES = {
    # Modern versions of the four Notes -> Slides looks (same names). No bold
    # anywhere: titles stand out by size and colour. "chrome" adds each
    # look's design elements (see _modern_pptx_chrome); "marker" colours the
    # bullet markers. Uploaded corporate templates have neither and keep
    # their own design untouched.
    "minimal": {
        "bg": None, "title_fill": None, "chrome": "block", "accent": PptxRGBColor(0x4F, 0x46, 0xE5),
        "marker": PptxRGBColor(0x4F, 0x46, 0xE5),
        "title_font": "Calibri Light", "title_size": Pt(40), "title_bold": False,
        "title_color": PptxRGBColor(0x11, 0x18, 0x27),
        "body_font": "Calibri", "body_size": Pt(26),
        "body_color": PptxRGBColor(0x37, 0x41, 0x51),
        "subhead_size": Pt(30), "caption_size": Pt(15),
    },
    "academic": {
        "bg": None, "title_fill": None, "chrome": "rail", "accent": PptxRGBColor(0x1F, 0x3A, 0x5F),
        "marker": PptxRGBColor(0x1F, 0x3A, 0x5F),
        "title_font": "Calibri Light", "title_size": Pt(40), "title_bold": False,
        "title_color": PptxRGBColor(0x1F, 0x3A, 0x5F),
        "body_font": "Calibri", "body_size": Pt(26),
        "body_color": PptxRGBColor(0x22, 0x22, 0x22),
        "subhead_size": Pt(30), "caption_size": Pt(15),
    },
    "bold": {
        "bg": PptxRGBColor(0x0B, 0x0B, 0x0F), "title_fill": None, "chrome": "editorial", "accent": PptxRGBColor(0xF5, 0x9E, 0x0B),
        "marker": PptxRGBColor(0xF5, 0x9E, 0x0B),
        "title_font": "Calibri Light", "title_size": Pt(46), "title_bold": False,
        "title_color": PptxRGBColor(0xFF, 0xFF, 0xFF),
        "body_font": "Calibri", "body_size": Pt(26),
        "body_color": PptxRGBColor(0xE5, 0xE7, 0xEB),
        "subhead_size": Pt(30), "caption_size": Pt(15),
    },
    "classic": {
        "bg": None, "title_fill": None, "chrome": "band", "band": PptxRGBColor(0x1F, 0x38, 0x64), "accent": PptxRGBColor(0x38, 0xBD, 0xF8),
        "marker": PptxRGBColor(0x1F, 0x38, 0x64),
        "title_font": "Calibri Light", "title_size": Pt(38), "title_bold": False,
        "title_color": PptxRGBColor(0xFF, 0xFF, 0xFF),
        "body_font": "Calibri", "body_size": Pt(26),
        "body_color": PptxRGBColor(0x22, 0x22, 0x22),
        "subhead_size": Pt(30), "caption_size": Pt(15),
    },
}


# ------------------------------------------------ 3.0: the Plain look (R11)
# White, black words, nothing else: no bars, rails, bands or coloured bullet marks. Titles fit
# on one line; nothing sits beside a picture; text never runs off a slide — what doesn't fit
# carries on, under the same title, on the next one.
PPTX_TEMPLATES["plain"] = {
    "bg": PptxRGBColor(0xFF, 0xFF, 0xFF), "title_fill": None, "chrome": None, "plain": True,
    "accent": PptxRGBColor(0, 0, 0), "marker": PptxRGBColor(0, 0, 0),
    # One family, Calibri, for titles and words: every program has it or a font of exactly its
    # widths (Carlito), so a title measured to fit on one line does fit on one line.
    "title_font": "Calibri", "title_size": Pt(40), "title_bold": False,
    "title_color": PptxRGBColor(0, 0, 0),
    "body_font": "Calibri", "body_size": Pt(28),
    "body_color": PptxRGBColor(0, 0, 0),
    "subhead_size": Pt(30), "caption_size": Pt(16),
}
_PLAIN_SUB_PT = 24        # words one level in, and deeper
_PLAIN_GAP_PT = 10        # space above a paragraph (6 above one a level in)
_PLAIN_LINE = 1.22        # Calibri's line height, in ems
_EMU_PT = 12700
_PPTX_INSETS = 91440      # a text box's inner margins: 0.05 in above and below, 0.1 in each side
_PPTX_MARL = (342900, 742950, 1143000, 1600200, 2057400)   # each level's text indent (default layouts)
_PPTX_TABLE_CONT = "Academic-Home table (continued)"
_PPTX_TABLE_CONT_OLD = "Docente table (continued)"     # decks made before 3.4 (the app was called Docente)

# Calibri's character widths (Carlito's are the same), " " to "~", in thousandths of an em.
_CALIBRI_W = (226, 326, 401, 498, 507, 715, 682, 221, 303, 303, 498, 498, 250, 306, 252, 386,
              507, 507, 507, 507, 507, 507, 507, 507, 507, 507, 268, 268, 498, 498, 498, 463,
              894, 579, 544, 533, 615, 488, 459, 631, 623, 252, 319, 520, 420, 855, 646, 662,
              517, 673, 543, 459, 487, 642, 567, 890, 519, 487, 468, 307, 386, 307, 498, 498,
              291, 479, 525, 423, 525, 498, 305, 471, 525, 230, 239, 455, 230, 799, 525, 527,
              525, 525, 349, 391, 335, 525, 452, 715, 433, 453, 395, 314, 460, 314, 498)
_CALIBRI_BW = (226, 326, 438, 498, 507, 729, 705, 233, 312, 312, 498, 498, 258, 306, 267, 430,
               507, 507, 507, 507, 507, 507, 507, 507, 507, 507, 276, 276, 498, 498, 498, 463,
               898, 606, 561, 529, 630, 488, 459, 637, 631, 267, 331, 547, 423, 874, 659, 676,
               532, 686, 563, 473, 495, 653, 591, 906, 551, 520, 478, 325, 430, 325, 498, 498,
               300, 494, 537, 418, 537, 503, 316, 474, 537, 246, 255, 480, 246, 813, 537, 538,
               537, 537, 355, 399, 347, 537, 473, 745, 459, 474, 397, 344, 475, 344, 498)


def _calibri_pt(text, size_pt, bold=False):
    """How wide `text` is, in points, set in Calibri at `size_pt`."""
    table = _CALIBRI_BW if bold else _CALIBRI_W
    total = 0
    for ch in str(text):
        o = ord(ch)
        if 32 <= o <= 126:
            total += table[o - 32]
        elif ch in "‘’‚":
            total += 250
        elif ch in "“”„":
            total += 420
        elif ch == "—":
            total += 905
        elif ch in "–•… ":
            total += 498
        elif 0x3000 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF:
            total += 1000
        else:
            total += 560
    return total * size_pt / 1000.0


def _calibri_lines(text, size_pt, width_pt, bold=False):
    """How many lines `text` takes in a box `width_pt` wide, wrapped at spaces as a slide wraps
    it (a word longer than a whole line breaks where it must)."""
    width_pt = max(width_pt, size_pt)
    space = _calibri_pt(" ", size_pt, bold)
    total = 0
    for seg in str(text).replace("\x0b", "\n").replace("\v", "\n").split("\n"):
        lines, cur, started = 1, 0.0, False
        for word in seg.split(" "):
            w = _calibri_pt(word, size_pt, bold)
            if started and cur + space + w <= width_pt:
                cur += space + w
                continue
            if started:
                lines += 1
            started = True
            while w > width_pt:
                lines += 1
                w -= width_pt
            cur = w
        total += lines
    return max(1, total)


def _topic_from_text(text, max_words=7):
    """A short topic in a text's own words, for a slide the document gave no heading: the
    lead-in before a colon or dash; else its first sentence — whole when short, up to its
    first pause when that comes within nine words — else its first words and an ellipsis."""
    t = " ".join(str(text or "").split()).strip()
    t = re.sub(r"^(?:[•▪●◦‣*>–—-]+|\(?\d{1,2}[.)])\s+", "", t)
    if not t:
        return ""
    m = re.match(r"^(.{3,60}?)\s*(?::|\s[–—-])\s+\S", t)
    if m and len(m.group(1).split()) <= 9:
        return m.group(1).rstrip(" .,;")
    first = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])", t, maxsplit=1)[0].rstrip(" .!?;:,")
    words = first.split()
    if len(words) <= 9:
        return first
    cut = re.match(r"^((?:\S+\s+){2,8}\S+?)[,;:]\s", first)
    if cut:
        return cut.group(1).rstrip(" ,;:")
    return " ".join(words[:max_words]).rstrip(" ,;:") + "…"


def _clean_doc_title(title):
    """A document's own title property, when it is a real title (not a template's leftover)."""
    t = " ".join(str(title or "").split())
    t = re.sub(r"^microsoft (?:word|powerpoint|excel)\s*-\s*", "", t, flags=re.I)
    t = re.sub(r"\.(?:docx?|pdf|pptx?|txt|rtf)$", "", t, flags=re.I).strip()
    if not t or len(t) > 120 or re.fullmatch(r"(?:new\s+)?(?:document|untitled|title|presentation|slide|doc|file)\s*\d*", t, re.I):
        return ""
    return t


def _plain_pptx_geometry(prs):
    """Plain: the title across the top; the words below it, down to just above the footer
    (the default layouts leave the bottom fifth of the slide empty); a title slide's title
    and subtitle in the middle."""
    inch = 914400

    def put(ph, x, y, w, h):
        ph.left, ph.top, ph.width, ph.height = int(x * inch), int(y * inch), int(w * inch), int(h * inch)
    for ph in prs.slide_master.placeholders:
        kind = ph.placeholder_format.type
        if kind == PP_PLACEHOLDER.TITLE:
            put(ph, 0.6, 0.35, 12.13, 1.05)
        elif kind == PP_PLACEHOLDER.BODY:
            put(ph, 0.6, 1.5, 12.13, 5.4)
    for ph in prs.slide_layouts[0].placeholders:
        kind = ph.placeholder_format.type
        if kind == PP_PLACEHOLDER.CENTER_TITLE:
            put(ph, 0.9, 1.45, 11.53, 2.45)
        elif kind == PP_PLACEHOLDER.SUBTITLE:
            put(ph, 0.9, 4.05, 11.53, 1.7)


def _plain_fit_title(shape, style, title_slide=False):
    """Plain: the title fits its box on one line — its size lowered (to 28 pt at the least)
    until it does; a title too long for that gets two lines (24 pt at the least) and only a
    very long one more, its box made taller to hold them. A title slide's title may take two
    or three lines. Content titles sit at the left, a title slide's in the centre. Returns
    how much taller (EMU) the box was made."""
    from pptx.enum.text import MSO_ANCHOR as _ANCHOR
    if shape is None or not shape.has_text_frame:
        return 0
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = _ANCHOR.BOTTOM if title_slide else _ANCHOR.MIDDLE
    for p in tf.paragraphs:
        p.alignment = PP_ALIGN.CENTER if title_slide else PP_ALIGN.LEFT
        p.line_spacing = 0.9
    text = "\n".join(p.text for p in tf.paragraphs).strip()
    if not text:
        return 0
    width_pt = max(72.0, (shape.width - 2 * _PPTX_INSETS) / _EMU_PT) * 0.94
    bold = bool(style.get("title_bold"))
    stages = ((1, 44, 36), (2, 40, 30), (3, 32, 24)) if title_slide else ((1, 40, 28), (2, 30, 24))
    size = lines = None
    for most, hi, lo in stages:
        for sz in range(hi, lo - 1, -2):
            n = _calibri_lines(text, sz, width_pt, bold)
            if n <= most:
                size, lines = sz, n
                break
        if size:
            break
    if size is None:
        size = 24
        lines = _calibri_lines(text, size, width_pt, bold)
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(size)
    need = int((lines * _PLAIN_LINE * 0.9 * size + 10) * _EMU_PT)
    grow = max(0, need - shape.height)
    if grow:
        left, top, width, height = shape.left, shape.top, shape.width, shape.height
        if title_slide:     # grows upwards: it sits on its subtitle
            lift = min(grow, max(0, top - int(0.3 * 914400)))
            shape.left, shape.top, shape.width, shape.height = left, top - lift, width, height + grow
            return 0
        shape.left, shape.top, shape.width, shape.height = left, top, width, height + grow
    return grow


def _plain_title(slide, style):
    """Plain: the slide's title fitted (see _plain_fit_title); a title slide's subtitle starts
    just under the title."""
    from pptx.enum.text import MSO_ANCHOR as _ANCHOR
    t = slide.shapes.title
    if t is None:
        return 0
    title_slide = t.is_placeholder and t.placeholder_format.type == PP_PLACEHOLDER.CENTER_TITLE
    if title_slide:
        for ph in slide.placeholders:
            if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE:
                ph.text_frame.vertical_anchor = _ANCHOR.TOP
    return _plain_fit_title(t, style, title_slide)


def _pptx_restyle_title(slide, style):
    """A title whose words were replaced takes its look's font, size and colour again (setting
    a title's text drops them), and its place: at the left for the modern looks, fitted for
    Plain. Returns how much taller (EMU) a Plain title's box was made."""
    from pptx.enum.text import MSO_ANCHOR as _ANCHOR
    t = slide.shapes.title
    if t is None:
        return 0
    for para in t.text_frame.paragraphs:
        for run in para.runs:
            run.font.name = style["title_font"]
            run.font.size = style["title_size"]
            run.font.bold = style["title_bold"]
            if style["title_color"] is not None:
                run.font.color.rgb = style["title_color"]
    if style.get("chrome"):
        t.text_frame.vertical_anchor = _ANCHOR.MIDDLE
        for para in t.text_frame.paragraphs:
            para.alignment = PP_ALIGN.LEFT
    if style.get("plain"):
        return _plain_title(slide, style)
    return 0


def _pptx_body_list_style(tf, style, sizes):
    """The words' size, font and colour for each level, set on the text box itself — where
    every program reads them (a paragraph's own default isn't read by all of them)."""
    tx_body = tf._txBody
    lst = tx_body.find(pptx_qn("a:lstStyle"))
    if lst is None:
        lst = etree.Element(pptx_qn("a:lstStyle"))
        body_pr = tx_body.find(pptx_qn("a:bodyPr"))
        if body_pr is not None:
            body_pr.addnext(lst)
        else:
            tx_body.insert(0, lst)
    for old in list(lst):
        lst.remove(old)
    color = str(style["body_color"]) if style.get("body_color") is not None else None
    for lvl, size in enumerate(sizes, 1):
        ppr = etree.SubElement(lst, pptx_qn(f"a:lvl{lvl}pPr"))
        d = etree.SubElement(ppr, pptx_qn("a:defRPr"))
        d.set("sz", str(int(round(size * 100))))
        if color:
            fill = etree.SubElement(d, pptx_qn("a:solidFill"))
            etree.SubElement(fill, pptx_qn("a:srgbClr")).set("val", color)
        etree.SubElement(d, pptx_qn("a:latin")).set("typeface", style["body_font"])


def _plain_pptx_table(gtable, size_pt, font, bold=None):
    """Plain table: white cells, thin black lines, black words; the first row in bold, or (a table converted from the
    person's own file) bold exactly where their file has it: bold[r][c]."""
    gtable.first_row = False
    gtable.horz_banding = False
    for r_idx, row in enumerate(gtable.rows):
        for c_idx, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                for old in tc_pr.findall(pptx_qn(tag)):
                    tc_pr.remove(old)
            for k, tag in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):
                ln = etree.Element(pptx_qn(tag), w="12700", cap="flat", cmpd="sng", algn="ctr")
                fill = etree.SubElement(ln, pptx_qn("a:solidFill"))
                etree.SubElement(fill, pptx_qn("a:srgbClr")).set("val", "000000")
                etree.SubElement(ln, pptx_qn("a:prstDash")).set("val", "solid")
                tc_pr.insert(k, ln)
            cell.fill.solid()
            cell.fill.fore_color.rgb = PptxRGBColor(0xFF, 0xFF, 0xFF)
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(size_pt)
                    run.font.name = font
                    run.font.bold = (r_idx == 0) if bold is None else bool(r_idx < len(bold) and c_idx < len(bold[r_idx]) and bold[r_idx][c_idx])
                    run.font.color.rgb = PptxRGBColor(0, 0, 0)


def _plain_ink_ok(hex_color):
    """A colour the author gave some words is kept on a white slide only if it can be read there."""
    try:
        r, g, b = (int(hex_color[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except (TypeError, ValueError):
        return False
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    return (1.05) / (lum + 0.05) >= 4.5


def _find_best_pptx_layout(prs, kind):
    """Finds the layout in an uploaded custom template closest to what's
    needed, by name and placeholder shape — a corporate .potx has its own
    layout order and naming, so assuming layout index 1 is always
    "Title and Content" (true only for python-pptx's own default
    template) would silently land content on the wrong layout entirely."""
    layouts = list(prs.slide_layouts)
    if kind == "content":
        for layout in layouts:
            name = (layout.name or "").lower()
            has_title = any(p.placeholder_format.idx == 0 for p in layout.placeholders)
            has_body = any(p.placeholder_format.idx == 1 for p in layout.placeholders)
            if has_title and has_body and ("content" in name or "title and" in name):
                return layout
        for layout in layouts:
            has_title = any(p.placeholder_format.idx == 0 for p in layout.placeholders)
            has_body = any(p.placeholder_format.idx == 1 for p in layout.placeholders)
            if has_title and has_body:
                return layout
        return layouts[min(1, len(layouts) - 1)]
    else:  # "blank"
        for layout in layouts:
            if "blank" in (layout.name or "").lower():
                return layout
        fewest = min(layouts, key=lambda l: len(list(l.placeholders)))
        return fewest


def _extract_template_style(prs, content_layout):
    """Builds a template_style dict (the same shape as PPTX_TEMPLATES'
    entries) from an uploaded custom template's own actual master and
    theme, instead of one of this file's own hardcoded style choices —
    the whole point of a custom template is that its own brand fonts,
    sizes, and colors carry through, not get overwritten by a default
    meant for when no template was provided. Colors are deliberately
    left as None (see _style_pptx_slide / _style_pptx_body_paragraph) so
    a theme-color-based brand palette stays tied to the theme rather
    than being frozen into a specific RGB snapshot."""
    master = content_layout.slide_master
    master_xml = master.element

    def read_style_size(style_tag, fallback_pt):
        el = master_xml.find(".//" + pptx_qn(f"p:{style_tag}") + "/" + qn("a:lvl1pPr") + "/" + qn("a:defRPr"))
        if el is not None and el.get("sz"):
            try:
                return Pt(int(el.get("sz")) / 100)
            except (ValueError, TypeError):
                pass
        return Pt(fallback_pt)

    def read_theme_font(major):
        tag = "majorFont" if major else "minorFont"
        try:
            theme_part = master.part.part_related_by(_PPTX_RT.THEME)
            theme_root = _safe_xml(theme_part.blob)
            font_el = theme_root.find(".//" + qn("a:fontScheme") + "/" + qn(f"a:{tag}") + "/" + qn("a:latin"))
            if font_el is not None and font_el.get("typeface"):
                return font_el.get("typeface")
        except Exception:
            pass
        return "Calibri"

    title_size = read_style_size("titleStyle", 40)
    body_size = read_style_size("bodyStyle", 26)
    title_font = read_theme_font(major=True)
    body_font = read_theme_font(major=False)

    return {
        "bg": None, "title_fill": None,
        "title_font": title_font, "title_size": title_size, "title_bold": True,
        "title_color": None,
        "body_font": body_font, "body_size": body_size,
        "body_color": None,
        "subhead_size": Pt(min(body_size.pt + 4, title_size.pt - 4)),
        "caption_size": Pt(max(body_size.pt - 11, 12)),
    }


def _fit_layouts_to_widescreen(prs, designed_width=None):
    """python-pptx's built-in template is laid out for a 10-inch-wide (4:3)
    slide. Widening the slide to 13.33in (16:9) doesn't move the layouts'
    placeholders, so every title and text box stayed 9in wide at the left:
    3.8in (29%) of each slide sat empty on the right, titles were off-centre,
    and text wrapped early onto extra slides. This stretches every
    placeholder's horizontal position and width to the real slide width.
    Only placeholders with their own position are scaled; ones that inherit
    from the master are covered by scaling the master once."""
    designed_width = designed_width or PptxInches(10)
    f = prs.slide_width / designed_width
    if abs(f - 1) < 0.01:
        return
    def scale(ph):
        if not ph._element.xpath('./p:spPr/a:xfrm'):
            return
        ph.left, ph.width = int(ph.left * f), int(ph.width * f)
    for ph in prs.slide_master.placeholders:
        scale(ph)
    for layout in prs.slide_layouts:
        for ph in layout.placeholders:
            scale(ph)


def _style_pptx_slide(slide, style):
    if style["bg"] is not None:
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = style["bg"]
    title_shape = slide.shapes.title
    if style["title_fill"] is not None:
        title_shape.fill.solid()
        title_shape.fill.fore_color.rgb = style["title_fill"]
    for para in title_shape.text_frame.paragraphs:
        for run in para.runs:
            run.font.name = style["title_font"]
            run.font.size = style["title_size"]
            run.font.bold = style["title_bold"]
            # A custom uploaded template's color may be a theme-color
            # reference rather than a fixed RGB value (a brand palette
            # that's meant to stay tied to the theme) — style["title_color"]
            # is None specifically for that case, so it's left alone here
            # rather than overwritten with an extracted snapshot color.
            if style["title_color"] is not None:
                run.font.color.rgb = style["title_color"]
    if style.get("chrome"):
        _modern_pptx_chrome(slide, style)
    if style.get("plain"):
        return _plain_title(slide, style)       # how much taller the title's box was made
    return 0


def _modern_pptx_chrome(slide, style):
    """Each built-in look's design elements, placed around the slide's real
    title: Minimal's accent block beside it, Academic's side rail, Bold
    Editorial's accent bar above it, Classic Outline's full-width band."""
    from pptx.enum.shapes import MSO_SHAPE as _SHAPE
    t = slide.shapes.title
    if t is None:
        return
    W, H = slide.part.package.presentation_part.presentation.slide_width, slide.part.package.presentation_part.presentation.slide_height

    def rect(x, y, w, h, rgb, back=False):
        shp = slide.shapes.add_shape(_SHAPE.RECTANGLE, int(x), int(y), int(w), int(h))
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb
        shp.line.fill.background()
        shp.shadow.inherit = False
        if back:
            el = shp._element
            el.getparent().remove(el)
            slide.shapes._spTree.insert(2, el)
        return shp

    kind, inch = style["chrome"], 914400
    # Modern looks read left-aligned, so each accent sits with its title.
    from pptx.enum.text import PP_ALIGN as _ALIGN, MSO_ANCHOR as _ANCHOR
    t.text_frame.vertical_anchor = _ANCHOR.MIDDLE
    for para in t.text_frame.paragraphs:
        para.alignment = _ALIGN.LEFT
    if kind == "block":
        rect(max(t.left - int(0.3 * inch), 0), t.top + t.height // 2 - int(0.38 * inch), int(0.1 * inch), int(0.76 * inch), style["accent"])
    elif kind == "rail":
        rect(0, 0, int(0.22 * inch), H, style["accent"], back=True)
    elif kind == "editorial":
        rect(t.left + int(0.08 * inch), max(t.top - int(0.05 * inch), int(0.12 * inch)), int(0.9 * inch), int(0.08 * inch), style["accent"])
    elif kind == "band":
        bottom = t.top + t.height
        rect(0, 0, W, bottom, style["band"], back=True)
        rect(0, bottom, int(2.6 * inch), int(0.06 * inch), style["accent"])
        # breathing room between the band and the text below it
        for ph in slide.placeholders:
            if ph.placeholder_format.idx == 1 and ph.top < bottom + int(0.3 * inch):
                # Set all four: a placeholder that inherits its position gets
                # a zero left and width if only top and height are written.
                left, top, width, height = ph.left, ph.top, ph.width, ph.height
                shift = bottom + int(0.3 * inch) - top
                ph.left, ph.top, ph.width, ph.height = left, top + shift, width, max(height - shift, int(1.0 * inch))


def _style_pptx_body_paragraph(p, style, size=None):
    p.font.name = style["body_font"]
    p.font.size = size if size is not None else style["body_size"]
    if style["body_color"] is not None:
        p.font.color.rgb = style["body_color"]
    if style.get("marker") is not None:
        pPr = p._p.get_or_add_pPr()
        if pPr.find(pptx_qn("a:buNone")) is None:
            for old in pPr.findall(pptx_qn("a:buClr")):
                pPr.remove(old)
            clr = etree.SubElement(pPr, pptx_qn("a:buClr"))
            etree.SubElement(clr, pptx_qn("a:srgbClr")).set("val", str(style["marker"]))
            pPr.remove(clr)
            pPr.insert(0, clr)


# ---------------------------------------------------------- DOCX styles
DOCX_STYLES = {
    "clean": {
        "heading_font": "Calibri", "heading_color": DocxRGBColor(0x22, 0x22, 0x22),
        "body_font": "Calibri", "body_size": DocxPt(11), "uppercase_headings": False,
        "page_numbers": False, "tight_spacing": False,
    },
    "academic": {
        "heading_font": "Cambria", "heading_color": DocxRGBColor(0x1F, 0x3A, 0x5F),
        "body_font": "Cambria", "body_size": DocxPt(12), "uppercase_headings": False,
        "page_numbers": True, "tight_spacing": False,
    },
    "report": {
        "heading_font": "Calibri", "heading_color": DocxRGBColor(0x7A, 0x1F, 0x2B),
        "body_font": "Calibri", "body_size": DocxPt(11), "uppercase_headings": True,
        "page_numbers": True, "tight_spacing": False,
    },
    "compact": {
        "heading_font": "Calibri", "heading_color": DocxRGBColor(0x22, 0x22, 0x22),
        "body_font": "Calibri", "body_size": DocxPt(9), "uppercase_headings": False,
        "page_numbers": False, "tight_spacing": True,
    },
}


def apply_docx_style(doc, style_name):
    style = DOCX_STYLES.get(style_name, DOCX_STYLES["clean"])
    # A single pass over doc.paragraphs, not two: _style_docx_headings
    # and _style_docx_body previously each looped over every paragraph
    # independently, meaning the same paragraph's .style.name — a
    # property confirmed elsewhere in this file to be expensive,
    # python-docx re-walking the style's XML from scratch on every
    # access — was resolved twice. Merging into one pass halves that
    # immediately; the cache below (keyed by the cheap raw XML value
    # rather than the expensive resolved name, the same fix applied to
    # docx_to_pptx above) additionally means paragraphs sharing the same
    # style, the common case for a document's many body paragraphs,
    # only pay that cost once for the whole document rather than once
    # per paragraph. Scoped as a local, not module-level like the
    # docx_to_pptx caches, since this function is itself the natural,
    # single-call boundary — nothing to clear between conversions.
    is_heading_cache = {}
    for para in doc.paragraphs:
        cache_key = para._p.style
        if cache_key not in is_heading_cache:
            name = para.style.name
            is_heading_cache[cache_key] = name.lower().startswith("heading") or name == "Title"
        is_heading = is_heading_cache[cache_key]
        if is_heading:
            if style["uppercase_headings"]:
                for run in para.runs:
                    run.font.all_caps = True   # shown in capitals; the words themselves stay as written
            for run in para.runs:
                run.font.name = style["heading_font"]
                run.font.color.rgb = style["heading_color"]
        else:
            for run in para.runs:
                run.font.name = style["body_font"]
                if run.font.size is None:
                    run.font.size = style["body_size"]
            if style.get("tight_spacing"):
                para.paragraph_format.space_before = DocxPt(0)
                para.paragraph_format.space_after = DocxPt(2)
    # doc.paragraphs is only the top-level body — text inside tables never
    # got the document's font, so every table switched to its table style's
    # own typeface (a serif, beside sans-serif text all around it).
    def _style_table_runs(tables):
        for t in tables:
            for row in t.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        for run in para.runs:
                            run.font.name = style["body_font"]
                    _style_table_runs(cell.tables)
    _style_table_runs(doc.tables)
    if style["page_numbers"]:
        _add_docx_page_number_footer(doc)


def _add_docx_page_number_footer(doc):
    section = doc.sections[0]
    footer = section.footer
    para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


_LO_PROFILE_ROOT = os.path.join(tempfile.gettempdir(), "docente_lo_profiles")


def _lo_profile_dir():
    """This worker thread's own LibreOffice profile. Building a brand-new
    profile for every call (the earlier safeguard) added start-up time to
    every conversion and preview; one reusable profile per thread keeps the
    same safeguard — no two conversions ever share a profile, so none can
    wait on another's lock — without paying that cost each time."""
    d = os.path.join(_LO_PROFILE_ROOT, f"{os.getpid()}-{threading.get_ident()}")
    os.makedirs(d, exist_ok=True)
    return d


# 3.4: LibreOffice slots, shared by every worker process on this server (see server_soffice34.py)
_SOFFICE_SLOTS = max(1, min(8, int(os.environ.get("SOFFICE_AT_ONCE", "1") or 1)))


# 7.9 (the owner, 5 Dec 2026: "it will not crush when a mass population starts using it"): a request waiting for its turn
# holds one of its process's threads, so only a few may wait in each process; one more is answered "busy" at once (the app
# tries again by itself) instead of tying up a thread that signing in or a quick request needs.
CONVERT_BUSY = "Your file couldn't be started just now. Please try again in a moment."
SOFFICE_BUSY = "The converter is busy right now. Please try again in a minute."
_SLOT_WAITERS = {"soffice": 0, "p2w": 0}
_SLOT_WAITERS_LOCK = threading.Lock()


def _slot_waiters_max(kind):
    try:
        return max(0, min(20, int(os.environ.get({"soffice": "SOFFICE_WAITERS", "p2w": "P2W_WAITERS"}[kind], {"soffice": 2, "p2w": 1}[kind]))))
    except (TypeError, ValueError):
        return {"soffice": 2, "p2w": 1}[kind]


def _slot_wait_begin(kind):
    with _SLOT_WAITERS_LOCK:
        if _SLOT_WAITERS[kind] >= _slot_waiters_max(kind):
            raise ConversionError(CONVERT_BUSY)
        _SLOT_WAITERS[kind] += 1


def _slot_wait_end(kind):
    with _SLOT_WAITERS_LOCK:
        _SLOT_WAITERS[kind] = max(0, _SLOT_WAITERS[kind] - 1)


def _soffice_slot(wait=150):
    """Waits for a free LibreOffice slot and returns its open lock file (closing it frees the slot)."""
    import fcntl
    import time as _time

    def try_once():
        for i in range(_SOFFICE_SLOTS):
            fh = open(os.path.join(tempfile.gettempdir(), f"docente-soffice-{i}.lock"), "w")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fh
            except OSError:
                fh.close()
        return None
    fh = try_once()
    if fh:
        return fh
    _slot_wait_begin("soffice")
    try:
        deadline = _time.time() + wait
        while True:
            fh = try_once()
            if fh:
                return fh
            if _time.time() > deadline:
                raise ConversionError(SOFFICE_BUSY)
            _time.sleep(0.25)
    finally:
        _slot_wait_end("soffice")


def _soffice_convert(src_path, target_format, out_dir):
    slot = _soffice_slot()
    try:
        return _soffice_convert_now(src_path, target_format, out_dir)
    finally:
        slot.close()


def _soffice_convert_now(src_path, target_format, out_dir):
    """Use headless LibreOffice for true rendering-based conversions
    (docx->pdf, any supported format -> pdf for preview, recalculating
    spreadsheets). Raises ConversionError on failure.

    Runs in its own process group with this thread's own profile. If a
    conversion hangs, the whole group is killed (a plain timeout only kills
    the `soffice` launcher and leaves the `soffice.bin` renderer running),
    and that profile is deleted so a stale lock from the killed process
    can't wedge the next conversion on this thread. 180s leaves headroom
    under the app's 240s request timeout."""
    profile_dir = _lo_profile_dir()
    stdout, stderr = "", ""
    failed = True
    try:
        # 7.0: a locked profile (no outside links, no macros, no way out), a web page cleaned first whatever its name
        # says, and the system ends LibreOffice (not the server) if memory runs out
        os.makedirs(out_dir, exist_ok=True)
        lost = []
        open_path, infilter = _safe70.prepare_for_lo(src_path, os.path.join(out_dir, "_safe70"), left_out=lost)
        if lost:
            try:
                _note(_safe70.left_out_note(lost))      # (beside the file, never in it)
            except Exception:
                pass
        try:
            lo = _safe70.lo_args(profile_dir)
        except _safe70.LoProfileError:
            raise ConversionError(SOFFICE_BUSY)         # 7.9: never LibreOffice without its locked settings (busy: try again)
        proc = subprocess.Popen(
            _safe70.below(lo + ([f"--infilter={infilter}"] if infilter else [])
                          + ["--convert-to", target_format, "--outdir", out_dir, open_path]),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise ConversionError(
                "That file took too long to render. Please try again — "
                "if it keeps happening, the file may be unusually large or complex."
            )
        failed = proc.returncode != 0
    finally:
        if failed:
            shutil.rmtree(profile_dir, ignore_errors=True)

    base = os.path.splitext(os.path.basename(src_path))[0]
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{base}.{target_format}")
    if not os.path.exists(out_path):
        shutil.rmtree(profile_dir, ignore_errors=True)
        raise ConversionError(f"LibreOffice conversion failed: {stderr or stdout}")
    return out_path


def warm_up_libreoffice():
    """Runs one tiny conversion when the server starts, so LibreOffice's
    program files are already loaded into memory — otherwise the first
    student after every deploy or restart waits for them to be read from a
    cold disk. Meant for a background thread; any failure is ignored."""
    work = tempfile.mkdtemp(prefix="lo_warm_")
    try:
        src = os.path.join(work, "warm.txt")
        with open(src, "w") as fh:
            fh.write("warm-up")
        _soffice_convert(src, "pdf", work)
    except Exception:
        pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

def docx_to_pdf(src_path, out_dir, style=None):
    return _soffice_convert(src_path, "pdf", out_dir)


def pptx_to_pdf(src_path, out_dir, style=None):
    """Slides as a PDF: one page per slide, as LibreOffice draws them."""
    return _soffice_convert(src_path, "pdf", out_dir)


def xlsx_to_pdf(src_path, out_dir, style=None):
    """A spreadsheet as a PDF, page by page as it would print."""
    return _soffice_convert(src_path, "pdf", out_dir)


# ======================================================= 3.13: every kind of PowerPoint
# Read as a plain .pptx: .pptx itself; the same file under another label (.pptm with macros, .ppsx/.ppsm that open as a
# slide show, .potx/.potm templates) relabelled, macros left out; PowerPoint 97-2003 (.ppt, .pps, .pot), OpenDocument
# (.odp, .fodp) and Strict Open XML .pptx written as a .pptx by LibreOffice.
PPT_EXTS = ("pptx", "ppt", "pptm", "pps", "ppsx", "ppsm", "pot", "potx", "potm", "odp", "fodp")
_PML = "application/vnd.openxmlformats-officedocument.presentationml"
_PML_MAIN = _PML + ".presentation.main+xml"
_PML_OTHER_MAINS = (
    "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    _PML + ".slideshow.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    _PML + ".template.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
)
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PPT_LOCKED = ("This PowerPoint has a password. Open it in PowerPoint, remove the password (File \u2192 Info \u2192 "
              "Protect Presentation), save it, then try again.")
PPT_NOT = "This doesn't look like a PowerPoint file. It may be damaged, or another kind of file with a PowerPoint name."


def _ole_has(path, names):
    """Whether an Office 97-2003 wrapper file holds a stream with one of these names (its directory spells them in
    UTF-16)."""
    pats = [n.encode("utf-16-le") for n in names]
    keep, tail = max(len(p) for p in pats), b""
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(4 * 1024 * 1024)
            if not chunk:
                return False
            buf = tail + chunk
            if any(p in buf for p in pats):
                return True
            tail = buf[-keep:]


def presentation_kind(path):
    """What a presentation file really is, read from its contents (never its name): "pptx" (ready as it is),
    "relabel" (.pptm/.ppsx/.potx and the like), "strict" (Strict Open XML), "binary" (PowerPoint 97-2003), "odp"
    (OpenDocument), "locked" (has a password) or None (not a presentation)."""
    import zipfile
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return None
    if head[:8] == _OLE_MAGIC:
        # PowerPoint 97-2003, or any Office file with a password (they are all kept in this wrapper then)
        if _ole_has(path, ("EncryptedPackage",)):
            return "locked"
        return "binary" if _ole_has(path, ("PowerPoint Document",)) else None
    if head[:2] == b"PK":
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                if "mimetype" in names:
                    mt = z.read("mimetype")[:120]
                    return "odp" if mt.startswith(b"application/vnd.oasis.opendocument.presentation") else None
                if "[Content_Types].xml" not in names:
                    return None
                ct = z.read("[Content_Types].xml").decode("utf-8", "replace")
                rels = z.read("_rels/.rels").decode("utf-8", "replace") if "_rels/.rels" in names else ""
        except Exception:
            return None
        main = _PML_MAIN in ct or any(m in ct for m in _PML_OTHER_MAINS)
        if not main:
            return None
        if "purl.oclc.org/ooxml" in rels:
            return "strict"
        return "pptx" if _PML_MAIN in ct else "relabel"
    if b"<office:document" in head and b"application/vnd.oasis.opendocument.presentation" in head:
        return "odp"          # a flat OpenDocument presentation (.fodp): one XML file
    return None


def _relabel_pptx(src_path, out_path):
    """A .pptm/.ppsx/.potx (and the like) as a .pptx: the main part labelled as a presentation, macros left out."""
    import zipfile
    vba = re.compile(r"(^|/)(?:_rels/)?vba(?:Project|ProjectSignature|Data)[^/]*\.(?:bin|xml)(?:\.rels)?$", re.I)
    with zipfile.ZipFile(src_path) as zin, zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            name = info.filename
            if vba.search(name):
                continue
            data = zin.read(name)
            if name == "[Content_Types].xml":
                text = data.decode("utf-8")
                for m in _PML_OTHER_MAINS:
                    text = text.replace(m, _PML_MAIN)
                text = re.sub(r'<Override\b[^>]*PartName="[^"]*vba[^"]*"[^>]*/>', "", text, flags=re.I)
                text = re.sub(r'<Default\b[^>]*ContentType="application/vnd\.ms-office\.vbaProject"[^>]*/>', "", text, flags=re.I)
                data = text.encode("utf-8")
            elif name.endswith(".rels"):
                text = data.decode("utf-8")
                kept = re.sub(r'<Relationship\b[^>]*Type="[^"]*/(?:vbaProject|vbaProjectSignature|wordVbaData)"[^>]*/>', "", text)
                if kept != text:
                    data = kept.encode("utf-8")
            zout.writestr(info, data)
    return out_path


def as_pptx(src_path, work_dir):
    """Any kind of PowerPoint as a plain .pptx: the path of one (the same file when it already is one)."""
    kind = presentation_kind(src_path)
    if kind == "locked":
        raise ConversionError(PPT_LOCKED)
    if kind is None:
        raise ConversionError(PPT_NOT)
    if kind == "pptx" and src_path.lower().endswith(".pptx"):
        return src_path
    out_dir = tempfile.mkdtemp(prefix="pptx_", dir=work_dir)
    if kind == "pptx":
        out = os.path.join(out_dir, "presentation.pptx")
        shutil.copyfile(src_path, out)
        return out
    if kind == "relabel":
        return _relabel_pptx(src_path, os.path.join(out_dir, "presentation.pptx"))
    out = _soffice_convert(src_path, "pptx", out_dir)      # PowerPoint 97-2003, OpenDocument, Strict Open XML
    if presentation_kind(out) != "pptx":
        raise ConversionError("This PowerPoint couldn't be read. Open it in PowerPoint, save it as a .pptx, then try again.")
    return out


def preview_file(src_path, out_dir, ext):
    """Produces a PDF the frontend can embed directly for a genuine,
    real preview of whatever was just generated — not a mocked-up
    stand-in, the browser's own native PDF renderer showing the actual
    converted or AI-generated file's real content. A PDF source needs
    no conversion at all; docx/pptx/xlsx all go through the same
    existing LibreOffice pipeline already proven for docx_to_pdf above,
    since --convert-to pdf isn't docx-specific — LibreOffice renders
    any format it can open the same way, faithfully reflecting the
    real file's actual layout, fonts, and content rather than an
    approximation of it."""
    ext = ext.lower().lstrip(".")
    if ext == "pdf":
        return src_path
    if ext in PPT_EXTS:
        kind = presentation_kind(src_path)
        if kind == "locked":
            raise ConversionError(PPT_LOCKED)
        if kind is None:
            raise ConversionError(PPT_NOT)
        return _soffice_convert(src_path, "pdf", out_dir)
    if ext in ("docx", "xlsx", "doc", "xls"):
        return _soffice_convert(src_path, "pdf", out_dir)
    raise ConversionError(f"Preview isn't supported for .{ext} files.")


# --------------------------------------------------------------- DOCX -> PPTX
def _cellis_rule_matches(rule, value):
    """Evaluates whether a value satisfies a simple CellIsRule's numeric
    comparison (the common 'red if < 0' / 'green if >= 0' traffic-light
    pattern). Only handles a literal numeric comparison, not a formula
    referencing other cells — the same proportionate scope as the
    uncalculated-formula fallback elsewhere in this file: cover the
    common case honestly rather than build a full formula evaluator."""
    if value is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        formula = [float(f) for f in rule.formula]
    except (ValueError, TypeError):
        return False
    op = rule.operator
    if op == "lessThan":
        return value < formula[0]
    if op == "lessThanOrEqual":
        return value <= formula[0]
    if op == "greaterThan":
        return value > formula[0]
    if op == "greaterThanOrEqual":
        return value >= formula[0]
    if op == "equal":
        return value == formula[0]
    if op == "notEqual":
        return value != formula[0]
    if op == "between" and len(formula) == 2:
        return formula[0] <= value <= formula[1]
    if op == "notBetween" and len(formula) == 2:
        return not (formula[0] <= value <= formula[1])
    return False


def _xlsx_conditional_fill_hex(ws, cell):
    """Returns a cell's effective background color from a matching
    conditional-formatting rule, or None if none applies. Conditional
    formatting colors live entirely separately from cell.fill — a cell
    with no direct fill set can still be visibly red/yellow/green through
    a rule, which _xlsx_cell_fill_hex alone never sees."""
    try:
        applicable = []
        for cf in ws.conditional_formatting:
            if cell.coordinate not in cf.cells:
                continue
            for rule in cf.rules:
                if rule.type == "cellIs" and rule.dxf and rule.dxf.fill:
                    applicable.append(rule)
        applicable.sort(key=lambda r: r.priority)
        for rule in applicable:
            if _cellis_rule_matches(rule, cell.value):
                fg = rule.dxf.fill.fgColor
                if fg is not None and fg.type == "rgb" and fg.rgb and len(fg.rgb) == 8:
                    return fg.rgb[2:]
    except Exception:
        pass
    return None


def _xlsx_chart_title(chart):
    """Extracts a chart's title text from openpyxl's deeply nested title
    object, or None if the chart has no title or an unexpected structure.
    A chart's own underlying data is just ordinary worksheet cells,
    already captured by the normal table conversion — this caption is
    only about letting the reader know a chart existed at all, not about
    recovering data that would otherwise be lost."""
    try:
        rich_paragraphs = chart.title.tx.rich.p
        parts = [run.t for para in rich_paragraphs for run in (para.r or []) if run.t]
        text = "".join(parts).strip()
        return text or None
    except Exception:
        return None


def _xlsx_cell_fill_hex(cell):
    """Returns an openpyxl cell's solid fill color as a 6-char hex string,
    or None if it has no solid fill. openpyxl reports colors as 8-char ARGB
    (alpha + RGB), while docx/pptx RGBColor expects plain 6-char RGB."""
    fill = cell.fill
    if fill.patternType != "solid" or not fill.fgColor or fill.fgColor.type != "rgb":
        return None
    rgb = fill.fgColor.rgb
    return rgb[2:] if rgb and len(rgb) == 8 else None


def _find_docx_merges(src_rows, n_cols):
    """Detects merged cell spans in a docx table. python-docx represents a
    merge as the *same* underlying cell object repeated across the whole
    span rather than exposing merge info directly — comparing cell identity
    across the grid is how you recover the actual rectangle. Returns a list
    of (min_row, min_col, max_row, max_col) tuples, one per real merge
    (spans of exactly 1x1 are skipped, they're just an ordinary cell)."""
    seen = {}
    for r_idx, row in enumerate(src_rows):
        for c_idx in range(min(len(row), n_cols)):
            key = id(row[c_idx]._tc)
            if key not in seen:
                seen[key] = [r_idx, c_idx, r_idx, c_idx]
            else:
                span = seen[key]
                span[0] = min(span[0], r_idx)
                span[1] = min(span[1], c_idx)
                span[2] = max(span[2], r_idx)
                span[3] = max(span[3], c_idx)
    return [tuple(s) for s in seen.values() if s[0] != s[2] or s[1] != s[3]]


def _get_docx_cell_shading(cell):
    """Returns a docx table cell's background shading as a hex string, or
    None if it has none. python-docx has no high-level API for cell
    shading — this reads the raw <w:shd w:fill="..."/> element directly."""
    tcPr = cell._tc.find(qn("w:tcPr"))
    if tcPr is None:
        return None
    shd = tcPr.find(qn("w:shd"))
    if shd is None:
        return None
    fill = shd.get(qn("w:fill"))
    return fill if fill and fill.upper() != "AUTO" else None


def _set_docx_cell_shading(cell, hex_color):
    """Sets a docx table cell's background shading. No high-level API for
    this in python-docx — building the <w:shd> element by hand is the
    standard recipe."""
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


_ALIGN_NAMES = {"LEFT", "CENTER", "RIGHT", "JUSTIFY"}


def _docx_align_to_pptx(align):
    """Word and PowerPoint's paragraph-alignment enums share the same names
    for the alignments that matter (LEFT/CENTER/RIGHT/JUSTIFY) despite being
    two unrelated classes — translating by name is simpler and more robust
    than a hand-maintained value-to-value mapping."""
    name = getattr(align, "name", None)
    return getattr(PP_ALIGN, name) if name in _ALIGN_NAMES else None


def _pptx_align_to_docx(align):
    name = getattr(align, "name", None)
    return getattr(WD_ALIGN_PARAGRAPH, name) if name in _ALIGN_NAMES else None


def _safe_hex_color(color):
    """Returns a run's color as a hex string ('FF0000'), or None if it's
    unset or a theme color rather than an explicit RGB value. Accessing
    .rgb directly raises AttributeError in both python-docx and python-pptx
    for those cases, so this is what makes copying colors between formats
    safe instead of crashing on the first themed or default-colored run."""
    try:
        rgb = color.rgb
    except AttributeError:
        return None
    return str(rgb) if rgb is not None else None


def _get_docx_comments(doc):
    """Returns an ordered list of (author, text) for each real reviewer
    comment in the document. python-docx has no API for comments at all —
    same story as footnotes/endnotes — so this reads the raw comments.xml
    part directly. Comments are genuinely relevant content for a tutoring
    tool specifically: this is often where a teacher's actual feedback on
    a draft lives, not just document metadata to discard."""
    try:
        pkg = doc.part.package
    except Exception:
        return []
    for part in pkg.iter_parts():
        if part.partname == "/word/comments.xml":
            try:
                root = _safe_xml(part.blob)
            except Exception:
                return []
            comments = []
            for c in root.findall(qn("w:comment")):
                text = _all_text_including_deletions(c).strip()
                if text:
                    author = (c.get(qn("w:author")) or "").strip() or "Comment"
                    comments.append((author, text))
            return comments
    return []


def _get_docx_header_footer_text(doc):
    """Returns distinct, non-empty header/footer paragraph text across all
    sections. A header/footer holding only a page-number field returns
    empty text here (the field's displayed number isn't literal text, just
    a field code), which conveniently filters out routine pagination
    boilerplate on its own — only genuine typed content (a report title, a
    confidentiality line) survives the strip-and-dedupe."""
    seen = set()
    lines = []
    for section in doc.sections:
        for container in (section.header, section.footer):
            for p in container.paragraphs:
                text = _full_paragraph_text(p).strip()
                if text and text not in seen:
                    seen.add(text)
                    lines.append(text)
    return lines


def _all_text_including_deletions(element):
    """Joins all w:t and w:delText descendant text in true document order —
    two separate findall() calls (one per tag) would incorrectly group all
    insertions before all deletions regardless of where each actually sits
    if a note/comment itself contains tracked changes."""
    return "".join(
        el.text or "" for el in element.iter()
        if el.tag in (qn("w:t"), qn("w:delText"))
    )


def _get_docx_notes(doc, part_name, note_tag):
    """Returns an ordered list of real footnote/endnote texts. python-docx
    has no API for either whatsoever — not even a way to detect they exist —
    so this is the only way to reach them: find the raw XML part directly in
    the document's OPC package and parse it by hand. Skips the
    separator/continuationSeparator placeholder entries every document with
    notes has (visual dividers, not real content)."""
    try:
        pkg = doc.part.package
    except Exception:
        return []
    for part in pkg.iter_parts():
        if part.partname == part_name:
            try:
                root = _safe_xml(part.blob)
            except Exception:
                return []
            notes = []
            for note in root.findall(qn(note_tag)):
                if note.get(qn("w:type")) in ("separator", "continuationSeparator"):
                    continue
                text = _all_text_including_deletions(note).strip()
                if text:
                    notes.append(text)
            return notes
    return []


def _iter_docx_charts(paragraph, doc):
    """Yields (title, categories, series, chart_type) for each chart
    embedded in this paragraph's runs. python-docx has no chart API at
    all — a chart's real data lives entirely in a separate chart XML
    part, reached only via a relationship id on the run's drawing — so
    without reaching for it directly, a chart's numbers are completely
    lost rather than just unstyled, the same class of gap PowerPoint
    charts had before that was fixed. series is a list of (name, values).
    chart_type is an XL_CHART_TYPE value, detected from which plot
    element (c:barChart, c:lineChart, etc.) the source chart actually
    used, so the recreated chart is the same kind of chart, not always a
    generic bar chart regardless of what the original document had."""
    for run in paragraph.runs:
        for chart_ref in run._element.findall(".//" + qn("c:chart")):
            r_id = chart_ref.get(qn("r:id"))
            if not r_id:
                continue
            try:
                chart_part = doc.part.rels[r_id].target_part
                root = _safe_xml(chart_part.blob)
            except Exception:
                continue
            title = None
            try:
                title_el = root.find(".//" + qn("c:title"))
                if title_el is not None:
                    parts = [t.text for t in title_el.iter(qn("a:t")) if t.text]
                    title = "".join(parts).strip() or None
            except Exception:
                pass
            categories = []
            try:
                cat_el = root.find(".//" + qn("c:cat"))
                if cat_el is not None:
                    categories = [pt.findtext(qn("c:v")) or "" for pt in cat_el.iter(qn("c:pt"))]
            except Exception:
                pass
            series_list = []
            try:
                for ser in root.iter(qn("c:ser")):
                    name_el = ser.find(".//" + qn("c:tx") + "//" + qn("c:v"))
                    name = name_el.text if name_el is not None else "Series"
                    val_el = ser.find(qn("c:val"))
                    values = [pt.findtext(qn("c:v")) or "" for pt in val_el.iter(qn("c:pt"))] if val_el is not None else []
                    series_list.append((name, values))
            except Exception:
                pass
            chart_type = _detect_docx_chart_type(root)
            if categories or series_list:
                yield title, categories, series_list, chart_type


def _detect_docx_chart_type(chart_root):
    """Maps the source chart's actual plot element to the closest
    XL_CHART_TYPE, so a recreated native chart matches the kind of chart
    the original document had (a line chart stays a line chart) instead
    of every chart defaulting to the same generic type regardless of
    source. Falls back to a clustered column chart — the most broadly
    readable default — for chart kinds not worth specifically detecting
    (3D variants, radar, stock, bubble, surface)."""
    def has(tag):
        return chart_root.find(".//" + qn(tag)) is not None

    if has("c:pieChart") or has("c:pie3DChart"):
        return XL_CHART_TYPE.PIE
    if has("c:doughnutChart"):
        return XL_CHART_TYPE.DOUGHNUT
    if has("c:lineChart"):
        return XL_CHART_TYPE.LINE_MARKERS
    if has("c:areaChart"):
        return XL_CHART_TYPE.AREA
    if has("c:scatterChart"):
        return XL_CHART_TYPE.XY_SCATTER
    if has("c:barChart"):
        bar_dir_el = chart_root.find(".//" + qn("c:barChart") + "//" + qn("c:barDir"))
        grouping_el = chart_root.find(".//" + qn("c:barChart") + "//" + qn("c:grouping"))
        is_bar = bar_dir_el is not None and bar_dir_el.get("val") == "bar"
        grouping = grouping_el.get("val") if grouping_el is not None else "clustered"
        if is_bar:
            return XL_CHART_TYPE.BAR_STACKED if grouping == "stacked" else XL_CHART_TYPE.BAR_CLUSTERED
        return XL_CHART_TYPE.COLUMN_STACKED if grouping == "stacked" else XL_CHART_TYPE.COLUMN_CLUSTERED
    return XL_CHART_TYPE.COLUMN_CLUSTERED


def _add_chart_as_table_fallback(slide, categories, series_list, slide_width, slide_height):
    """The previous, already-working behavior for every chart, kept as a
    fallback specifically for chart data python-pptx's native chart API
    can't build from — a plain table of the same numbers is still far
    more useful than losing the chart's data entirely."""
    n_rows, n_cols = len(categories) + 1, len(series_list) + 1
    if n_rows < 2 or n_cols < 2:
        return
    left, top = PptxInches(0.6), PptxInches(1.6)
    width, height = slide_width - PptxInches(1.2), slide_height - PptxInches(2.2)
    gtable = slide.shapes.add_table(n_rows, n_cols, left, top, width, height).table
    gtable.cell(0, 0).text = ""
    for s_idx, (name, _values) in enumerate(series_list, 1):
        gtable.cell(0, s_idx).text = name
    for cat_idx, cat_name in enumerate(categories, 1):
        gtable.cell(cat_idx, 0).text = cat_name
        for s_idx, (_name, values) in enumerate(series_list, 1):
            val = values[cat_idx - 1] if cat_idx - 1 < len(values) else ""
            try:
                val = _format_cell_value(float(val))
            except (ValueError, TypeError):
                pass
            gtable.cell(cat_idx, s_idx).text = val
    for cell in gtable.rows[0].cells:
        for p in cell.text_frame.paragraphs:
            for run in p.runs:
                run.font.bold = True


def _get_docx_footnotes(doc):
    return _get_docx_notes(doc, "/word/footnotes.xml", "w:footnote")


def _get_docx_endnotes(doc):
    return _get_docx_notes(doc, "/word/endnotes.xml", "w:endnote")



_paragraph_style_object_cache = {}


def _cached_paragraph_style(paragraph):
    """Returns paragraph.style, cached by the cheap raw XML value at
    paragraph._p.style rather than by calling the expensive .style
    property itself just to get a cache key (the same mistake avoided
    in _effective_run_format above, and confirmed the same way: reading
    the raw id is roughly 250x cheaper than resolving the full style
    object). Both _effective_paragraph_alignment and
    _get_paragraph_direct_list_info need a paragraph's style object, so
    sharing one cache between them means a paragraph whose style was
    already resolved for one purpose isn't re-resolved from scratch for
    the other. _paragraph_style_object_cache is cleared at the start of
    docx_to_pptx, so no id ever leaks between separate conversions.
    """
    cache_key = paragraph._p.style
    if cache_key not in _paragraph_style_object_cache:
        _paragraph_style_object_cache[cache_key] = paragraph.style
    return _paragraph_style_object_cache[cache_key]


def _effective_paragraph_alignment(paragraph):
    """Returns a paragraph's alignment, falling back to its paragraph
    style's own alignment when not set directly — the same style-carries-
    the-real-formatting gap as run-level bold/italic, just for paragraph
    alignment: a custom style (a 'Caption' or 'Quote' style that bakes in
    centering, for instance) leaves paragraph.alignment as None even
    though the paragraph visibly renders centered."""
    try:
        if paragraph.alignment is not None:
            return paragraph.alignment
    except ValueError:
        return _raw_docx_alignment(paragraph._p.pPr)
    try:
        return _cached_paragraph_style(paragraph).paragraph_format.alignment
    except ValueError:
        try:
            return _raw_docx_alignment(_cached_paragraph_style(paragraph).element.pPr)
        except Exception:
            return None
    except Exception:
        return None


def _raw_docx_alignment(p_pr):
    """A paragraph's alignment read straight from its XML, "start" and "end" included."""
    jc = p_pr.find(qn("w:jc")) if p_pr is not None else None
    val = (jc.get(qn("w:val")) or "").lower() if jc is not None else ""
    return {"left": WD_ALIGN_PARAGRAPH.LEFT, "start": WD_ALIGN_PARAGRAPH.LEFT,
            "right": WD_ALIGN_PARAGRAPH.RIGHT, "end": WD_ALIGN_PARAGRAPH.RIGHT,
            "center": WD_ALIGN_PARAGRAPH.CENTER, "both": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "distribute": WD_ALIGN_PARAGRAPH.DISTRIBUTE}.get(val)


_run_style_format_cache = {}


def _effective_run_format(run):
    """Returns (bold, italic, underline, hex_color, size_pt) for a run,
    falling back to its referenced character style when the run has no
    direct formatting of its own. Word's built-in 'Strong'/'Emphasis'
    styles — and most custom character styles — carry formatting in the
    STYLE definition rather than as direct run formatting, so reading
    run.bold/font.color/font.size directly returns None for all five of
    these even though the text visibly renders styled, silently losing
    the formatting on conversion. Direct run formatting always wins when
    present; the style is only consulted for whichever is still unset.

    The style-level fallback specifically is cached, keyed by run._r.style
    (the raw XML style-id string, or None for "no explicit style") rather
    than run.style.style_id — confirmed directly (2000 calls timed against
    each other) that run.style itself, not just the .font access after it,
    is the expensive part: python-docx re-walks the style's XML definition
    from scratch on every single access, roughly 250x slower than reading
    the raw id straight off the run's own XML. Keying the cache by the
    cheap raw value means a style already seen skips calling .style at
    all, not just the .font lookup after it. _run_style_format_cache is
    cleared at the start of docx_to_pptx (this function's only caller), so
    a cached id from one document can never leak into another conversion.
    """
    bold, italic, underline = run.bold, run.italic, run.underline
    hex_color = _safe_hex_color(run.font.color)
    size_pt = run.font.size.pt if run.font.size is not None else None
    if bold is None or italic is None or underline is None or hex_color is None or size_pt is None:
        try:
            cache_key = run._r.style
            if cache_key in _run_style_format_cache:
                s_bold, s_italic, s_underline, s_color, s_size = _run_style_format_cache[cache_key]
            else:
                style_font = run.style.font
                s_bold = style_font.bold
                s_italic = style_font.italic
                s_underline = style_font.underline
                s_color = _safe_hex_color(style_font.color)
                s_size = style_font.size.pt if style_font.size is not None else None
                _run_style_format_cache[cache_key] = (s_bold, s_italic, s_underline, s_color, s_size)
            if bold is None:
                bold = s_bold
            if italic is None:
                italic = s_italic
            if underline is None:
                underline = s_underline
            if hex_color is None:
                hex_color = s_color
            if size_pt is None:
                size_pt = s_size
        except Exception:
            pass
    return bold, italic, underline, hex_color, size_pt


def _iter_all_runs(paragraph):
    """Yields (Run, text, is_hyperlink, hyperlink_address, is_deletion) for
    every actual text-bearing run in a paragraph, in document order —
    including content python-docx's own .text, .runs, AND
    iter_inner_content() all silently miss entirely: text wrapped in a
    tracked-change insertion (<w:ins>) or deletion (<w:del>). This isn't a
    narrow edge case — a paragraph.text call on a paragraph with tracked
    changes present drops ALL of that text, and tracked-changes markup is
    extremely common in real reviewed academic and business documents
    (exactly the kind an academic tutoring tool would see uploaded).
    Deletions are included rather than skipped, because that matches what
    a reader actually sees in the source with changes displayed — a
    struck-through but still-visible deletion, not truly gone until
    someone accepts the change."""
    def run_text(r_el, deleted):
        tag = qn("w:delText") if deleted else qn("w:t")
        # .findall() searches all descendants, not just direct content —
        # a run containing a shape's <w:drawing> has that shape's own
        # internal paragraph/run/text structure nested inside it (a
        # wps:txbx text box, same as a floating text box's w:txbxContent),
        # and without excluding it here, a shape's own label text gets
        # silently absorbed into the outer paragraph's text too, on top
        # of wherever it's separately extracted from (_iter_docx_shapes).
        results = []
        for t in r_el:
            if t.tag == tag:
                if any(anc.tag in (f"{{{_WPS_NS}}}txbx", qn("w:txbxContent")) for anc in t.iterancestors()):
                    continue
                results.append(t.text or "")
            elif t.tag in (qn("w:br"), qn("w:cr")) and t.get(qn("w:type")) not in ("page", "column"):
                # A line break (Shift+Enter) keeps the words apart — it used to
                # be dropped, so "Sankofa⏎Department" came out "SankofaDepartment".
                results.append("\n")
            elif t.tag == qn("w:tab"):
                results.append("\t")
        return "".join(results)

    def walk(container_el, deleted, link_address):
        for child in container_el:
            if child.tag == qn("w:r"):
                text = run_text(child, deleted)
                if text:
                    yield DocxRun(child, paragraph), text, link_address is not None, link_address, deleted
            elif child.tag == qn("w:hyperlink"):
                r_id = child.get(qn("r:id"))
                address = None
                if r_id:
                    try:
                        address = paragraph.part.rels[r_id].target_ref
                    except Exception:
                        pass
                yield from walk(child, deleted, address)
            elif child.tag == qn("w:ins"):
                yield from walk(child, deleted, link_address)
            elif child.tag == qn("w:del"):
                yield from walk(child, True, link_address)

    yield from walk(paragraph._p, False, None)


def _full_paragraph_text(paragraph):
    """The tracked-changes-aware equivalent of paragraph.text — includes
    insertions and (still-visible, unaccepted) deletions that python-docx's
    own .text silently drops entirely. Use this instead of .text anywhere
    the actual content matters, which is everywhere in this file."""
    return "".join(text for _run, text, _link, _addr, _del in _iter_all_runs(paragraph))


def _full_cell_text(cell):
    """The tracked-changes-aware equivalent of a docx table cell's .text —
    joins _full_paragraph_text() across the cell's paragraphs instead of
    using the cell's own .text, which has the same silent-drop problem on
    insertions/deletions as paragraph.text does."""
    return "\n".join(_full_paragraph_text(p) for p in cell.paragraphs)


def _get_docx_numbering_formats(doc):
    """Returns a dict mapping numId -> True if that list numbering
    definition is genuinely numbered (decimal, lowerLetter, upperRoman,
    etc.) or False if it's a bullet, read directly from numbering.xml.
    Needed because Word's toolbar bullet/number buttons apply direct
    per-paragraph numPr formatting while leaving the paragraph under a
    generic style name ('List Paragraph', sometimes not even that) — for
    the overwhelming majority of real-world Word lists (anything created
    via the ribbon rather than by explicitly picking a legacy style named
    'List Bullet'/'List Number'), a style-name check alone can't tell a
    bulleted list from a numbered one, or see indent levels at all."""
    try:
        pkg = doc.part.package
    except Exception:
        return {}
    numbering_root = None
    for part in pkg.iter_parts():
        if part.partname == "/word/numbering.xml":
            try:
                numbering_root = _safe_xml(part.blob)
            except Exception:
                return {}
            break
    if numbering_root is None:
        return {}

    abstract_is_numbered = {}
    for abstract_num in numbering_root.findall(qn("w:abstractNum")):
        abstract_id = abstract_num.get(qn("w:abstractNumId"))
        lvl0 = abstract_num.find(qn("w:lvl"))
        fmt_val = None
        if lvl0 is not None:
            numFmt = lvl0.find(qn("w:numFmt"))
            fmt_val = numFmt.get(qn("w:val")) if numFmt is not None else None
        abstract_is_numbered[abstract_id] = fmt_val not in (None, "bullet", "none")

    result = {}
    for num in numbering_root.findall(qn("w:num")):
        num_id = num.get(qn("w:numId"))
        abstract_ref = num.find(qn("w:abstractNumId"))
        abstract_id = abstract_ref.get(qn("w:val")) if abstract_ref is not None else None
        if abstract_id in abstract_is_numbered:
            result[num_id] = abstract_is_numbered[abstract_id]
    return result


def _get_paragraph_direct_list_info(paragraph, numbering_formats):
    """Returns (level, is_numbered) from real numPr formatting — the
    paragraph's own direct numPr when present, else its paragraph style's
    own numPr. Checking only the paragraph itself misses a real, common
    case: a custom paragraph style (anything not literally named 'List
    Bullet'/'List Number') that carries the numbering reference in the
    STYLE's own definition rather than as direct per-paragraph formatting
    — the style-name heuristic can't catch this either, since the style
    might be named anything at all. Returns None only when neither the
    paragraph nor its style has any numPr, in which case a caller should
    fall back to the style-*name* guess for the legacy 'List Bullet'/'List
    Number' built-in styles, which carry numbering a third way (through
    Word's separate style-to-list linkage rather than an explicit numPr
    in the style's own pPr)."""
    def numpr_from(pPr):
        if pPr is None:
            return None
        numPr = pPr.find(qn("w:numPr"))
        if numPr is None:
            return None
        ilvl_el = numPr.find(qn("w:ilvl"))
        level = int(ilvl_el.get(qn("w:val"))) if ilvl_el is not None else 0
        numId_el = numPr.find(qn("w:numId"))
        num_id = numId_el.get(qn("w:val")) if numId_el is not None else None
        is_numbered = numbering_formats.get(num_id, False) if num_id else False
        return (level, is_numbered)

    direct = numpr_from(paragraph._p.find(qn("w:pPr")))
    if direct is not None:
        return direct
    try:
        return numpr_from(_cached_paragraph_style(paragraph).element.find(qn("w:pPr")))
    except Exception:
        return None


def _iter_textbox_paragraphs(paragraph):
    """Yields each paragraph nested inside a floating text box embedded in
    this paragraph's runs. A text box's own paragraphs live inside a nested
    <w:txbxContent> deep within the run's drawing XML — a completely
    separate tree from the main document body — so normal paragraph
    iteration (doc.paragraphs, iter_block_items) never sees them at all,
    silently dropping the text box's entire content.

    A modern text box is typically wrapped in <mc:AlternateContent>: a
    <mc:Choice> branch with the real DrawingML shape, and a <mc:Fallback>
    branch holding a legacy VML re-representation of that exact same
    content for older software — confirmed directly by rendering one and
    checking LibreOffice uses the Choice branch, not the Fallback. Both
    branches use the identical <w:txbxContent> element name, so a plain
    descendant search finds the same text twice; this skips anything
    inside a Fallback branch specifically to avoid that duplication."""
    for run in paragraph.runs:
        for txbx_content in run._element.findall(".//" + qn("w:txbxContent")):
            if any(anc.tag == f"{{{_MC_NS}}}Fallback" for anc in txbx_content.iterancestors()):
                continue
            for p_el in txbx_content.findall(qn("w:p")):
                yield DocxParagraph(p_el, paragraph)


def _iter_inline_images(paragraph, doc):
    """Yields raw image bytes for each inline picture embedded in this
    paragraph, in document order — including images inside a hyperlink.
    python-docx's own paragraph.runs deliberately excludes hyperlink-wrapped
    runs, so walking iter_inner_content() (which covers both) is required
    here, not just runs, or a clickable image would be silently skipped.
    Also excludes any a:blip found inside an mc:Fallback branch — the same
    duplication risk confirmed for text boxes applies here: if a picture
    is ever wrapped in mc:AlternateContent (some newer image effects use
    this for compatibility), both the real and fallback branches could
    reference what's logically the same image, and this search wouldn't
    otherwise tell them apart."""
    for item in paragraph.iter_inner_content():
        runs = item.runs if type(item).__name__ == "Hyperlink" else [item]
        for run in runs:
            for blip in run._element.findall(".//" + qn("a:blip")):
                if any(anc.tag == f"{{{_MC_NS}}}Fallback" for anc in blip.iterancestors()):
                    continue
                r_id = blip.get(qn("r:embed"))
                if not r_id:
                    continue
                try:
                    yield doc.part.related_parts[r_id].blob
                except KeyError:
                    continue


_WPS_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"

# OOXML's preset geometry names (the a:prstGeom "prst" attribute) are the
# same standardized vocabulary in both Word and PowerPoint's DrawingML —
# this maps the ones most likely to actually appear in a real document
# (flowchart boxes, callouts, arrows) to the closest MSO_SHAPE for
# recreating them as real, editable PowerPoint shapes rather than losing
# them or falling back to a plain rectangle for everything.
_DOCX_SHAPE_PRESET_MAP = {
    "rect": MSO_SHAPE.RECTANGLE,
    "roundRect": MSO_SHAPE.ROUNDED_RECTANGLE,
    "ellipse": MSO_SHAPE.OVAL,
    "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE,
    "rtTriangle": MSO_SHAPE.RIGHT_TRIANGLE,
    "diamond": MSO_SHAPE.DIAMOND,
    "pentagon": MSO_SHAPE.REGULAR_PENTAGON,
    "hexagon": MSO_SHAPE.HEXAGON,
    "chevron": MSO_SHAPE.CHEVRON,
    "rightArrow": MSO_SHAPE.RIGHT_ARROW,
    "leftArrow": MSO_SHAPE.LEFT_ARROW,
    "upArrow": MSO_SHAPE.UP_ARROW,
    "downArrow": MSO_SHAPE.DOWN_ARROW,
    "leftRightArrow": MSO_SHAPE.LEFT_RIGHT_ARROW,
    "upDownArrow": MSO_SHAPE.UP_DOWN_ARROW,
    "star4": MSO_SHAPE.STAR_4_POINT,
    "star5": MSO_SHAPE.STAR_5_POINT,
    "star6": MSO_SHAPE.STAR_6_POINT,
    "cloud": MSO_SHAPE.CLOUD,
    "heart": MSO_SHAPE.HEART,
    "lightningBolt": MSO_SHAPE.LIGHTNING_BOLT,
    "smileyFace": MSO_SHAPE.SMILEY_FACE,
    "wedgeRectCallout": MSO_SHAPE.RECTANGULAR_CALLOUT,
    "wedgeRoundRectCallout": MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT,
    "wedgeEllipseCallout": MSO_SHAPE.OVAL_CALLOUT,
}


def _iter_docx_shapes(paragraph):
    """Yields (mso_shape, fill_hex, text, width_emu, height_emu) for each
    DrawingML shape (a Word AutoShape — a callout, an arrow, a flowchart
    box) found in this paragraph. These are structurally distinct from
    a:blip picture references (_iter_inline_images) — a shape has no
    embedded image at all, just a preset outline filled with color and
    optionally holding its own text box, so the picture-extraction path
    never sees them and they'd otherwise be silently dropped entirely."""
    for run in paragraph.runs:
        for wsp in run._element.findall(".//{%s}wsp" % _WPS_NS):
            prst_el = wsp.find(".//" + qn("a:prstGeom"))
            prst = prst_el.get("prst") if prst_el is not None else None
            mso_shape = _DOCX_SHAPE_PRESET_MAP.get(prst, MSO_SHAPE.RECTANGLE)

            fill_hex = None
            fill_el = wsp.find(".//{%s}spPr/" % _WPS_NS + qn("a:solidFill") + "/" + qn("a:srgbClr"))
            if fill_el is not None:
                fill_hex = fill_el.get("val")

            text_parts = []
            for t in wsp.findall(".//{%s}txbx//" % _WPS_NS + qn("w:t")):
                if t.text:
                    text_parts.append(t.text)
            text = "".join(text_parts).strip()

            width_emu = height_emu = None
            ext_el = wsp.find(".//{%s}spPr/" % _WPS_NS + qn("a:xfrm") + "/" + qn("a:ext"))
            if ext_el is not None:
                try:
                    width_emu = int(ext_el.get("cx"))
                    height_emu = int(ext_el.get("cy"))
                except (TypeError, ValueError):
                    pass

            yield mso_shape, fill_hex, text, width_emu, height_emu


# ------------------------------------------------ PPTX auto-fix / cleanup
# Anchor point for the dynamic budget formulas below: empirically measured
# on a real uploaded deck (not assumed) — a 4.76"-tall, 11.5"-wide content
# placeholder at 26pt body text fits 7 short bullets cleanly, and visibly
# overflows at 9. Other decks' placeholders are scaled proportionally from
# this measured point rather than from an untested theoretical formula.
_PPTX_FIX_CAL_WIDTH_IN = 11.5
_PPTX_FIX_CAL_HEIGHT_IN = 4.76
_PPTX_FIX_CAL_SIZE_PT = 26
_PPTX_FIX_CAL_CHARS_PER_LINE = 48
_PPTX_FIX_CAL_MAX_EFFECTIVE_LINES = 11.2  # 7 bullets * ~1.6 effective lines each (text + spacing overhead)
_PPTX_FIX_TITLE_SIZE = Pt(40)
_PPTX_FIX_BODY_SIZE = Pt(26)


def _pptx_fix_chars_per_line(width_emu, size_pt):
    width_in = (width_emu / 914400) if width_emu else _PPTX_FIX_CAL_WIDTH_IN
    size = size_pt.pt if hasattr(size_pt, "pt") else size_pt
    return max(10, _PPTX_FIX_CAL_CHARS_PER_LINE * (width_in / _PPTX_FIX_CAL_WIDTH_IN) * (_PPTX_FIX_CAL_SIZE_PT / size))


def _pptx_fix_max_effective_lines(height_emu, size_pt):
    height_in = (height_emu / 914400) if height_emu else _PPTX_FIX_CAL_HEIGHT_IN
    size = size_pt.pt if hasattr(size_pt, "pt") else size_pt
    return max(3, _PPTX_FIX_CAL_MAX_EFFECTIVE_LINES * (height_in / _PPTX_FIX_CAL_HEIGHT_IN) * (_PPTX_FIX_CAL_SIZE_PT / size))


def _pptx_fix_effective_lines(text, chars_per_line):
    return max(1, -(-len(text) // int(chars_per_line))) + 0.6  # ceiling division + spacing overhead


def _pptx_fix_is_simple_text_shape(shape, title_shape):
    """A plain bullet-list placeholder — not a table, chart, picture, or
    the title itself. Only slides built entirely from these are eligible
    for splitting; anything else (an image, an embedded chart, a table)
    means the slide is left structurally alone so that element is never
    at risk of being orphaned from the text that refers to it."""
    if shape == title_shape:
        return False
    if not shape.has_text_frame:
        return False
    if shape.has_table or shape.has_chart:
        return False
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        return False
    return True


def _pptx_fix_extract_bullets(shape):
    bullets = []
    for p in shape.text_frame.paragraphs:
        if not p.text.strip():
            continue
        runs = [(r.text, bool(r.font.bold), bool(r.font.italic)) for r in p.runs if r.text]
        if not runs:
            runs = [(p.text, False, False)]
        pPr = p._p.find(pptx_qn("a:pPr"))
        is_numbered = pPr is not None and pPr.find(pptx_qn("a:buAutoNum")) is not None
        bullets.append((p.level, runs, is_numbered))
    return bullets


def _pptx_fix_split_bullet_if_long(level, runs, numbered):
    if numbered:
        return [(level, runs, numbered)]  # never split a numbered step — it would break the sequence's meaning
    full_text = "".join(t for t, b, i in runs)
    if len(full_text.split()) <= _SENTENCE_SPLIT_WORD_THRESHOLD:
        return [(level, runs, numbered)]
    runs_data = [(t, b, i, False, False, None, None, None, False) for t, b, i in runs]
    groups = _split_runs_at_sentence_boundaries(runs_data)
    if len(groups) <= 1:
        return [(level, runs, numbered)]
    return [(level, [(t, bold, italic) for t, bold, italic, *_ in g], False) for g in groups]


def _pptx_fix_set_run_style(run, size, bold=None, italic=None):
    run.font.size = size
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic


_PPTX_FIX_ALIGN_MAP = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}


def _pptx_fix_apply_sizing_in_place(shape, size, bold_title=False, font_name=None, font_color=None, text_align=None):
    """Fixes font size and disables autofit on an existing shape without
    restructuring it — the safe path for any slide too complex to split
    (has an image, chart, table, or more than one text box), so a table
    or picture on that slide is never touched. font_name is only passed
    when a custom template's brand font should replace whatever the
    source file's own text used. font_color, when given, is a "RRGGBB"
    hex string (the natural form a color-picker input sends) — left
    None to leave the source file's existing text color untouched.
    text_align is one of "left"/"center"/"right", a paragraph-level
    property in PowerPoint's object model, so it's set once per
    paragraph rather than per run."""
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    align_value = _PPTX_FIX_ALIGN_MAP.get(text_align)
    for p in tf.paragraphs:
        if align_value is not None:
            p.alignment = align_value
        for r in p.runs:
            r.font.size = size
            if bold_title:
                r.font.bold = True
            if font_name:
                r.font.name = font_name
            if font_color:
                r.font.color.rgb = PptxRGBColor.from_string(font_color)


def _pptx_fix_move_slide_to(prs, slide, position):
    """Moves a slide (already added via add_slide, currently at the end)
    to a specific position in the deck — python-pptx's add_slide always
    appends, so continuation slides created by a split need to be
    relocated to immediately follow the slide they split from, rather
    than landing at the very end of the presentation."""
    xml_slides = prs.slides._sldIdLst
    slide_elements = list(xml_slides)
    xml_slides.remove(slide_elements[-1])
    xml_slides.insert(position, slide_elements[-1])


def _relative_luminance(r, g, b):
    """WCAG 2.x relative luminance from sRGB channel values (0-255)."""
    def channel(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast_ratio(rgb1, rgb2):
    l1, l2 = _relative_luminance(*rgb1), _relative_luminance(*rgb2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _pptx_fix_get_slide_bg_rgb(slide):
    """Resolves a slide's effective background color for contrast
    checking, walking slide -> layout -> master -> a plain white
    fallback. Only handles an explicit solid RGB fill at each level
    (not gradients, pictures, or theme-color references) — those are
    left alone rather than guessed at, since contrast-fixing text
    against a background color that's actually a guess could easily
    make things worse, not better."""
    for source in (slide, slide.slide_layout, slide.slide_layout.slide_master):
        try:
            fill = source.background.fill
            if fill.type is not None and fill.fore_color.type == MSO_COLOR_TYPE.RGB:
                rgb = fill.fore_color.rgb
                return (rgb[0], rgb[1], rgb[2])
        except (AttributeError, TypeError, KeyError):
            continue
    return (255, 255, 255)  # the overwhelming majority default


def _pptx_fix_apply_contrast_fixes(prs):
    """Checks each text run with an explicit color against its slide's
    resolved background and snaps it to black or white (whichever gives
    stronger contrast) when it falls below WCAG AA's 4.5:1 threshold for
    normal text — a real, common accessibility failure most decks have
    without the author ever noticing, since it's invisible until someone
    actually needs the contrast. Runs with no explicit color (inheriting
    from the layout/theme instead) are left alone rather than guessed at."""
    for slide in prs.slides:
        bg_rgb = _pptx_fix_get_slide_bg_rgb(slide)
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    try:
                        if run.font.color.type != MSO_COLOR_TYPE.RGB:  # only an explicit RGB color is safe to evaluate
                            continue
                        rgb = run.font.color.rgb
                        text_rgb = (rgb[0], rgb[1], rgb[2])
                    except (AttributeError, TypeError):
                        continue
                    if _contrast_ratio(text_rgb, bg_rgb) < 4.5:
                        black_ratio = _contrast_ratio((0, 0, 0), bg_rgb)
                        white_ratio = _contrast_ratio((255, 255, 255), bg_rgb)
                        run.font.color.rgb = PptxRGBColor(0, 0, 0) if black_ratio >= white_ratio else PptxRGBColor(255, 255, 255)


def _pptx_fix_add_agenda_slide(prs, title_size, body_size, title_font, body_font,
                                title_color=None, body_color=None, title_align=None):
    """Inserts an agenda slide right after the title slide, listing each
    distinct section's own title verbatim — built entirely from titles
    the deck already has, nothing invented. Only added once the deck has
    enough distinct sections to actually be worth summarizing, and
    skipped (rather than spilling onto a second agenda slide) once there
    are more sections than a single overview slide can usefully list —
    an agenda that itself needs "(cont.)" defeats its own purpose."""
    # Conversions mirror the original: Academic-Home never adds a slide — not
    # even an agenda built from the deck's own titles.
    return
    slides = list(prs.slides)
    if len(slides) < 2:
        return
    section_titles = []
    for slide in slides[1:]:
        title_shape = slide.shapes.title
        if title_shape is None or not title_shape.has_text_frame:
            continue
        text = title_shape.text.strip()
        if not text or text.endswith("(cont.)"):
            continue
        section_titles.append(text)

    MIN_SECTIONS_FOR_AGENDA = 4
    MAX_AGENDA_ITEMS = 10
    if not (MIN_SECTIONS_FOR_AGENDA <= len(section_titles) <= MAX_AGENDA_ITEMS):
        return

    layout = _find_best_pptx_layout(prs, "content")
    agenda_slide = prs.slides.add_slide(layout)
    align_value = _PPTX_FIX_ALIGN_MAP.get(title_align)
    if agenda_slide.shapes.title is not None:
        agenda_slide.shapes.title.text = "Agenda"
        for p in agenda_slide.shapes.title.text_frame.paragraphs:
            if align_value is not None:
                p.alignment = align_value
            for r in p.runs:
                r.font.size = title_size
                r.font.bold = True
                if title_font:
                    r.font.name = title_font
                if title_color:
                    r.font.color.rgb = PptxRGBColor.from_string(title_color)
        agenda_slide.shapes.title.text_frame.auto_size = MSO_AUTO_SIZE.NONE

    body_ph = [s for s in agenda_slide.placeholders if s != agenda_slide.shapes.title and s.has_text_frame]
    if not body_ph:
        return
    tf = body_ph[0].text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.clear()
    for i, title_text in enumerate(section_titles):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = title_text
        r.font.size = body_size
        if body_font:
            r.font.name = body_font
        if body_color:
            r.font.color.rgb = PptxRGBColor.from_string(body_color)
    _pptx_fix_move_slide_to(prs, agenda_slide, 1)


_SMART_EMPHASIS_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:°\s*[CF]\b|%|(?:seconds?|minutes?|hours?|days?)\b)",
    re.IGNORECASE,
)
_SMART_EMPHASIS_COLOR = PptxRGBColor(0xC0, 0x39, 0x2B)  # a clear, warm red-orange — reads as "pay attention to this number"


def _pptx_fix_split_run_for_emphasis(run, paragraph):
    """Splits a single run's text at each key-data-point match (a
    temperature, duration, or percentage — the kind of number a reader's
    eye should catch immediately) into separate runs, bolding and
    color-accenting just the matched portion while the surrounding text
    keeps its original formatting untouched. The same visual "pop"
    modern AI-generated decks give numbers, applied to text the deck
    already has — nothing is reworded or invented, only re-emphasized."""
    text = run.text
    matches = list(_SMART_EMPHASIS_RE.finditer(text))
    if not matches:
        return
    insert_after_el = run._r
    pos = 0
    for m in matches:
        if m.start() > pos:
            plain_el = copy.deepcopy(run._r)
            insert_after_el.addnext(plain_el)
            plain_run = _Run(plain_el, paragraph)
            plain_run.text = text[pos:m.start()]
            insert_after_el = plain_el
        emph_el = copy.deepcopy(run._r)
        insert_after_el.addnext(emph_el)
        emph_run = _Run(emph_el, paragraph)
        emph_run.text = text[m.start():m.end()]
        emph_run.font.bold = True
        emph_run.font.color.rgb = _SMART_EMPHASIS_COLOR
        insert_after_el = emph_el
        pos = m.end()
    if pos < len(text):
        plain_el = copy.deepcopy(run._r)
        insert_after_el.addnext(plain_el)
        plain_run = _Run(plain_el, paragraph)
        plain_run.text = text[pos:]
    run._r.getparent().remove(run._r)


def _pptx_fix_apply_smart_emphasis(prs):
    """Applies smart auto-emphasis to every plain-text bullet placeholder
    across the deck — table cells, chart data, and titles are left
    alone, since this is specifically about making a key number stand
    out within otherwise-plain body prose, not decorating every text
    element in the file."""
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape == slide.shapes.title or not shape.has_text_frame:
                continue
            if shape.has_table or shape.has_chart:
                continue
            for para in shape.text_frame.paragraphs:
                # snapshot first - the loop body inserts new sibling runs,
                # which would otherwise be picked up again mid-iteration
                for run in list(para.runs):
                    if not run.font.bold:  # don't re-emphasize text already emphasized
                        _pptx_fix_split_run_for_emphasis(run, para)


def _pptx_fix_apply_transitions(prs):
    """Applies a uniform, subtle fade transition across every slide — a
    deck presented with no transitions at all (the overwhelming default
    for anything not built directly in a template gallery) reads as
    noticeably less polished than one with even a simple, consistent
    fade between every slide. Kept to a single, unobtrusive transition
    for the whole deck rather than mixing flashy ones per-slide, since
    a consistent, quiet transition reads as intentional design and a
    different one every slide reads as distracting default-clicking."""
    p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    for slide in prs.slides:
        sld_el = slide._element
        existing = sld_el.find(f"{{{p_ns}}}transition")
        if existing is not None:
            sld_el.remove(existing)
        csld_el = sld_el.find(f"{{{p_ns}}}cSld")
        clrmapovr_el = sld_el.find(f"{{{p_ns}}}clrMapOvr")
        transition_el = sld_el.makeelement(f"{{{p_ns}}}transition", {"spd": "med"})
        fade_el = transition_el.makeelement(f"{{{p_ns}}}fade", {})
        transition_el.append(fade_el)
        anchor = clrmapovr_el if clrmapovr_el is not None else csld_el
        anchor.addnext(transition_el)


def _pptx_fix_try_numeric(text):
    """Parses a cell's text as a float, tolerating a leading currency
    symbol, thousands separators, and a trailing percent sign — the
    common ways a number shows up in a real table cell. Returns None if
    the text isn't recognizably numeric."""
    if not text:
        return None
    cleaned = text.strip().replace(",", "").replace("$", "").replace("%", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _pptx_fix_detect_chart_shaped_table(grid):
    """Determines whether an existing table's data is actually a numeric
    chart in table form — a header row of series labels, a header
    column of categories, and a body that's uniformly numeric — the
    classic Excel-paste-into-PowerPoint pattern. Deliberately strict
    (every body cell must parse as a number, not just "most") to avoid
    misfiring on an ordinary table that happens to contain a few numbers
    (a schedule with times, a roster with ages) — a wrongly "smart"
    conversion that throws away real tabular content would be a worse
    outcome than leaving a genuine chart-shaped table exactly as it
    already is. Returns (categories, series_list) or None."""
    if len(grid) < 3 or len(grid[0]) < 2:
        return None  # need a header row plus at least 2 data rows, and at least one series
    n_cols = len(grid[0])
    if any(len(row) != n_cols for row in grid):
        return None  # ragged table (merged cells etc.) - not safe to reinterpret as chart data
    if n_cols > 7 or len(grid) > 11:
        return None  # too many series/categories to make a readable chart anyway

    header_row, body_rows = grid[0], grid[1:]
    if any(_pptx_fix_try_numeric(c) is not None for c in header_row[1:]):
        return None  # a numeric "label" means this probably isn't a labeled header row at all
    if any(_pptx_fix_try_numeric(row[0]) is not None for row in body_rows):
        return None  # a numeric "category" means this column isn't acting as row labels

    numeric_grid = []
    for row in body_rows:
        numeric_row = []
        for cell in row[1:]:
            val = _pptx_fix_try_numeric(cell)
            if val is None:
                return None  # strict: even one non-numeric body cell means this isn't chart data
            numeric_row.append(val)
        numeric_grid.append(numeric_row)

    categories = [row[0] for row in body_rows]
    series_names = header_row[1:]
    series_list = [
        (series_names[i], [numeric_grid[r][i] for r in range(len(body_rows))])
        for i in range(len(series_names))
    ]
    return categories, series_list


def _pptx_fix_convert_table_to_chart(slide, table_shape):
    """Replaces a chart-shaped table with a real, native, editable chart
    in the same position and size — the "modernized" version of pasting
    numbers into a table instead of building an actual chart. Leaves the
    table completely untouched on any failure (a shape that isn't
    actually a table, data that doesn't pass the strict chart-shape
    check, or a chart the API can't build from it), since the original
    table is always a safe, working fallback."""
    if not table_shape.has_table:
        return False
    grid = [[cell.text.strip() for cell in row.cells] for row in table_shape.table.rows]
    detected = _pptx_fix_detect_chart_shaped_table(grid)
    if detected is None:
        return False
    categories, series_list = detected

    chart_data = CategoryChartData()
    chart_data.categories = categories
    for name, values in series_list:
        chart_data.add_series(name or "Series", values)

    left, top, width, height = table_shape.left, table_shape.top, table_shape.width, table_shape.height
    try:
        graphic_frame = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, left, top, width, height, chart_data)
        chart = graphic_frame.chart
        chart.has_legend = len(series_list) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
    except Exception:
        return False

    table_shape._element.getparent().remove(table_shape._element)
    return True


def _pptx_fix_reposition_offslide_pictures(prs):
    """Rescales and repositions any picture that extends off the visible
    slide area back to fully within the slide bounds, preserving its
    aspect ratio — deliberately scoped to this one objectively-broken
    state (an image can never be intentionally placed partly off the
    canvas) rather than any subjective "better layout" judgment about
    images that are simply positioned unusually but still fully
    visible, which the source author may well have placed on purpose."""
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            if not (shape.width and shape.height):
                continue
            off_slide = (
                shape.left < 0 or shape.top < 0
                or shape.left + shape.width > prs.slide_width
                or shape.top + shape.height > prs.slide_height
            )
            if not off_slide:
                continue
            max_w = prs.slide_width - PptxInches(0.5)
            max_h = prs.slide_height - PptxInches(0.5)
            scale = min(max_w / shape.width, max_h / shape.height, 1.0)
            shape.width = int(shape.width * scale)
            shape.height = int(shape.height * scale)
            shape.left = max(0, min(shape.left, prs.slide_width - shape.width))
            shape.top = max(0, min(shape.top, prs.slide_height - shape.height))


def _pptx_fix_force_white_bg_black_text(prs):
    """Forces every slide's background to solid white and every piece of
    text in the deck to solid black — an explicit, absolute request
    that overrides anything else in this pipeline (a custom template's
    brand palette, the smart-emphasis accent color, a slide's own
    inherited layout/master background), since it runs as the very last
    step. Bold from smart emphasis is left in place — it's the one part
    of that feature that isn't a color, so it doesn't conflict with
    "text is always black" the way the accent color would."""
    white, black = PptxRGBColor(255, 255, 255), PptxRGBColor(0, 0, 0)

    def blacken(text_frame):
        for para in text_frame.paragraphs:
            for run in para.runs:
                run.font.color.rgb = black

    for slide in prs.slides:
        try:
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = white
        except Exception:
            pass  # an unusual background fill type shouldn't sink the rest of the fix

        for shape in slide.shapes:
            if shape.has_text_frame:
                blacken(shape.text_frame)
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        blacken(cell.text_frame)
            if shape.has_chart:
                chart = shape.chart
                try:
                    if chart.has_legend:
                        chart.legend.font.color.rgb = black
                except Exception:
                    pass
                for axis_attr in ("category_axis", "value_axis"):
                    try:
                        getattr(chart, axis_attr).tick_labels.font.color.rgb = black
                    except (AttributeError, ValueError):
                        pass  # not every chart type has both axes (e.g. a pie chart)


def pptx_to_pptx(src_path, out_dir, style=None, template_path=None,
                  title_size=None, body_size=None, title_font=None, body_font=None,
                  title_color=None, body_color=None, title_align=None):
    """Fixes the two most common problems in an already-existing
    PowerPoint file rather than converting from another format: PowerPoint
    silently auto-shrinking text on any slide with enough content to
    overflow (so a specified font size never actually renders at that
    size), and slides with more bullets than can actually fit at a
    readable size. Both were confirmed directly on a real uploaded deck —
    text auto-shrunk down to near-illegible, ten-item lists crammed onto
    one slide with most of it empty below. Rebuilds every slide with an
    explicit, generous font size and disabled autofit; text-only slides
    that don't fit are split into "(cont.)" continuation slides using
    their own existing content — nothing is invented, and sentence-level
    splitting is only applied to a single bullet that's a run-on paragraph
    long enough to be genuinely hard to read as one bullet. Slides with an
    image, chart, table, or more than one text box are fixed in place
    without being restructured, since splitting them could orphan a visual
    element from the text that refers to it.

    template_path, if given, is an uploaded corporate .potx/.pptx whose
    font scheme, color scheme, and title/body sizes are applied to the
    fixed deck. This deliberately does not migrate every slide onto the
    template's own layouts the way docx_to_pptx does for a fresh
    conversion — moving existing tables, charts, and images between two
    different presentations' layout structures is a much less reliable
    operation than placing fresh content once, and risking a corrupted
    or dropped chart to gain layout positions isn't a good trade for a
    tool whose whole purpose is fixing an existing file, not endangering
    it further. Brand fonts and colors carry through faithfully; the
    original file's own slide structure and placeholder positions do."""
    prs = _safe_load(Presentation, src_path)

    # title_size/body_size, when explicitly passed by a caller (as
    # opposed to arriving via the default/template precedence chain
    # below, which already deals in Pt(...) objects), are plain point
    # values — an int or float, the natural form for a UI's numeric
    # input to send. Converting them here, once, at the point they're
    # received, keeps that contract in exactly one place rather than
    # every call site needing to know to wrap them.
    if title_size is not None and not isinstance(title_size, Length):
        title_size = Pt(title_size)
    if body_size is not None and not isinstance(body_size, Length):
        body_size = Pt(body_size)

    # Precedence, lowest to highest: built-in defaults, then a template's
    # extracted style (if a template was uploaded), then whatever the
    # caller explicitly asked for — an explicit choice in the UI is a
    # more specific, intentional decision than either a hardcoded
    # default or a font size incidentally pulled from a template file.
    _title_size, _body_size, _title_font, _body_font = _PPTX_FIX_TITLE_SIZE, _PPTX_FIX_BODY_SIZE, None, None
    if template_path:
        template_prs = _safe_load(Presentation, template_path)
        template_content_layout = _find_best_pptx_layout(template_prs, "content")
        template_style = _extract_template_style(template_prs, template_content_layout)
        _title_size, _body_size = template_style["title_size"], template_style["body_size"]
        _title_font, _body_font = template_style["title_font"], template_style["body_font"]
        # Swapping the theme part's own XML (color scheme + font scheme)
        # gives the fixed file the template's actual brand palette and
        # font scheme without migrating a single shape between the two
        # presentations — far more reliable than trying to move tables,
        # charts, and images onto a different layout structure.
        try:
            template_theme_part = template_prs.slide_masters[0].part.part_related_by(_PPTX_RT.THEME)
            for master in prs.slide_masters:
                master.part.part_related_by(_PPTX_RT.THEME)._blob = template_theme_part.blob
        except Exception:
            pass  # a template with an unusual/missing theme part shouldn't sink the whole fix

    title_size = title_size if title_size is not None else _title_size
    body_size = body_size if body_size is not None else _body_size
    title_font = title_font if title_font is not None else _title_font
    body_font = body_font if body_font is not None else _body_font

    # ---- Pass 1: fix every title in place, and classify each slide ----
    plan = []  # (slide, is_simple, body_shape_or_None)
    for slide in prs.slides:
        title_shape = slide.shapes.title
        if title_shape is not None and title_shape.has_text_frame:
            _pptx_fix_apply_sizing_in_place(title_shape, title_size, bold_title=True, font_name=title_font, font_color=title_color, text_align=title_align)

        other_shapes = [s for s in slide.shapes if s != title_shape]
        # Upgrade any chart-shaped table (numeric data pasted into a
        # table instead of a real chart) into a native chart before
        # classifying the slide — the classification below needs to see
        # whatever the slide actually ends up with, not the pre-upgrade
        # shape list.
        # 6.4: a table stays a table. (A table of numbers used to be taken off the slide and a chart put in its place:
        # the person had not asked for a chart, and the table they had made was gone. The owner, 19 Nov 2026: "never
        # add anything I mean anything at all to converted files".)
        other_shapes = [s for s in slide.shapes if s != title_shape]
        text_shapes = [s for s in other_shapes if _pptx_fix_is_simple_text_shape(s, title_shape)]
        # A slide is eligible for splitting only if it's title + exactly
        # one plain bullet placeholder and nothing else at all — any
        # image, chart, table, or extra text box takes it out of the
        # running, since restructuring around those risks orphaning them.
        has_other_visual = any(
            s.shape_type == MSO_SHAPE_TYPE.PICTURE or s.has_table or s.has_chart
            for s in other_shapes
        )
        is_simple = len(text_shapes) == 1 and len(other_shapes) == 1 and not has_other_visual
        if not is_simple:
            for s in other_shapes:
                if s.has_text_frame:
                    _pptx_fix_apply_sizing_in_place(s, body_size, font_name=body_font, font_color=body_color)
            plan.append((slide, False, None))
        else:
            plan.append((slide, True, text_shapes[0]))

    # ---- Pass 2: for simple slides, split any that don't fit ----
    insertions = []  # (position_in_current_slide_list, new_slide_element_ref) filled in as we go
    slide_list = list(prs.slides)
    for idx, (slide, is_simple, body_shape) in enumerate(plan):
        if not is_simple:
            continue
        title_shape = slide.shapes.title
        base_title = title_shape.text.strip() if title_shape and title_shape.has_text_frame else ""
        # Continuation slides reuse this title exactly as written (nothing
        # added to it, nothing taken from it).
        bullets = _pptx_fix_extract_bullets(body_shape)
        expanded = []
        for level, runs, numbered in bullets:
            expanded.extend(_pptx_fix_split_bullet_if_long(level, runs, numbered))

        # Budget at the size the text will really be (the chosen size, or
        # the 26 pt default) — not always at 26 pt.
        chars_per_line = _pptx_fix_chars_per_line(body_shape.width, body_size or _PPTX_FIX_CAL_SIZE_PT)
        max_lines = _pptx_fix_max_effective_lines(body_shape.height, body_size or _PPTX_FIX_CAL_SIZE_PT)

        def is_section_header(gi):
            """A level-0, fully-bold bullet immediately followed by at
            least one indented (level>0) bullet reads as a genuine
            sub-section header within the slide — structurally distinct
            from an ordinary bullet that just happens to use bold for
            emphasis — mirroring how Heading 1/2 drives splitting for a
            DOCX source. Requires an actual indented child, not just
            "bold and top-level" alone, since that alone is too easy to
            misfire on a bullet a user simply emphasized. Text ending in
            a colon is excluded even when it otherwise matches — a
            colon overwhelmingly signals "here's a list within this same
            topic" ("Common sources:") rather than a new topic of its
            own, confirmed directly: without this, "Common sources:"
            under "Cross-Contamination" was pulled into its own slide,
            leaving both it and the parent slide thin and oddly split."""
            level, runs, numbered = expanded[gi]
            if level != 0 or numbered or not runs or not all(bold for _, bold, _ in runs):
                return False
            text = "".join(t for t, _, _ in runs).strip()
            if text.endswith(":"):
                return False
            if gi + 1 >= len(expanded):
                return False
            next_level, _, _ = expanded[gi + 1]
            return next_level > 0

        groups = [[]]
        group_lines = [0]
        group_titles = [None]  # None = use the slide's own title / "(cont.)" of it
        lines_used = 0
        for gi, (level, runs, numbered) in enumerate(expanded):
            text = "".join(t for t, b, i in runs)
            line_est = _pptx_fix_effective_lines(text, chars_per_line)
            starts_section = bool(groups[-1]) and is_section_header(gi)
            overflows = bool(groups[-1]) and lines_used + line_est > max_lines
            if starts_section or overflows:
                groups.append([])
                group_lines.append(0)
                group_titles.append(text.strip() if starts_section else None)
                lines_used = 0
                if starts_section:
                    continue  # this bullet becomes the new slide's title, not a bullet on it
            groups[-1].append((level, runs, numbered))
            lines_used += line_est
            group_lines[-1] = lines_used
        # A very small trailing group (e.g. one short leftover bullet that
        # only barely tipped past the budget) reads as an awkward,
        # near-empty slide — merging it back into the previous group and
        # accepting a small bounded overage looks better than that, the
        # same tradeoff already made for sentence-splitting. Not applied
        # when the small group is its own genuine section header, though
        # — that split was a deliberate structural choice, not incidental
        # overflow, so it stays even if the section itself is short.
        if len(groups) > 1 and group_lines[-1] < 2.5 and group_titles[-1] is None:
            groups[-2].extend(groups[-1])
            groups.pop()
            group_lines.pop()
            group_titles.pop()

        # rewrite the original slide's body with just the first group
        tf = body_shape.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.clear()
        first_group = groups[0]
        for i, (level, runs, numbered) in enumerate(first_group):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.level = min(level, 4)
            if numbered:
                pPr = p._p.get_or_add_pPr()
                pPr.append(pPr.makeelement(pptx_qn("a:buAutoNum"), {"type": "arabicPeriod"}))
            for text, bold, italic in runs:
                r = p.add_run()
                r.text = text
                r.font.size = body_size
                r.font.bold = bold
                r.font.italic = italic
                if body_font:
                    r.font.name = body_font
                if body_color:
                    r.font.color.rgb = PptxRGBColor.from_string(body_color)

        if len(groups) == 1:
            continue

        # additional groups become new slides — a section-header-triggered
        # group uses that header's own text as its title (the analogue of
        # a DOCX Heading 1/2 becoming a new slide's title); an
        # overflow-triggered group falls back to "(cont.)" of the
        # original slide's title, using the same layout as the slide it
        # split from so images/backgrounds in a custom template carry
        # over correctly
        layout = slide.slide_layout
        insert_position = idx + 1 + sum(insertions_done for pos, insertions_done in insertions if pos <= idx)
        for gi, group in enumerate(groups[1:], 1):
            new_slide = prs.slides.add_slide(layout)
            if new_slide.shapes.title is not None:
                new_slide.shapes.title.text = group_titles[gi] or base_title   # the original title, nothing added
                align_value = _PPTX_FIX_ALIGN_MAP.get(title_align)
                for p in new_slide.shapes.title.text_frame.paragraphs:
                    if align_value is not None:
                        p.alignment = align_value
                    for r in p.runs:
                        r.font.size = title_size
                        r.font.bold = True
                        if title_font:
                            r.font.name = title_font
                        if title_color:
                            r.font.color.rgb = PptxRGBColor.from_string(title_color)
                new_slide.shapes.title.text_frame.auto_size = MSO_AUTO_SIZE.NONE
            new_body = [s for s in new_slide.placeholders if s.placeholder_format.idx == body_shape.placeholder_format.idx]
            new_body = new_body[0] if new_body else [s for s in new_slide.placeholders if s != new_slide.shapes.title][0]
            ntf = new_body.text_frame
            ntf.word_wrap = True
            ntf.auto_size = MSO_AUTO_SIZE.NONE
            ntf.clear()
            for i, (level, runs, numbered) in enumerate(group):
                p = ntf.paragraphs[0] if i == 0 else ntf.add_paragraph()
                p.level = min(level, 4)
                if numbered:
                    pPr = p._p.get_or_add_pPr()
                    pPr.append(pPr.makeelement(pptx_qn("a:buAutoNum"), {"type": "arabicPeriod"}))
                for text, bold, italic in runs:
                    r = p.add_run()
                    r.text = text
                    r.font.size = body_size
                    r.font.bold = bold
                    r.font.italic = italic
                    if body_font:
                        r.font.name = body_font
                    if body_color:
                        r.font.color.rgb = PptxRGBColor.from_string(body_color)
            _pptx_fix_move_slide_to(prs, new_slide, insert_position)
            insert_position += 1
        insertions.append((idx, len(groups) - 1))

    _pptx_fix_add_agenda_slide(prs, title_size, body_size, title_font, body_font,
                                title_color=title_color, body_color=body_color, title_align=title_align)
    _pptx_fix_apply_smart_emphasis(prs)
    _pptx_fix_reposition_offslide_pictures(prs)
    _pptx_fix_apply_transitions(prs)
    # Skipped entirely once the caller has explicitly chosen a text
    # color — this step's whole purpose is forcing solid black text on
    # solid white as an unconditional safety default, deliberately
    # overriding even a template's own brand palette (see its own
    # docstring). That's the right default when nobody's asked for
    # anything else, but it silently overwrote a user's own explicit
    # title/body color choice — confirmed directly: title_color kept
    # coming back 000000 regardless of what was requested, traced all
    # the way to this exact call. Leaving the background alone too,
    # not just the text, avoids a worse failure mode than the original
    # bug: forcing white behind a color someone explicitly picked (say,
    # white title text) would make it invisible instead of merely wrong.
    if not title_color and not body_color:
        _pptx_fix_force_white_bg_black_text(prs)

    out_path = os.path.join(out_dir, "fixed.pptx")
    os.makedirs(out_dir, exist_ok=True)
    prs.save(out_path)
    return out_path


def _pptx_set_footer(slide, text):
    """The slide's own footer (its layout's footer placeholder, filled in) —
    where a Word document's page header and footer lines belong on slides."""
    lp = next((p for p in slide.slide_layout.placeholders if p.placeholder_format.type == PP_PLACEHOLDER.FOOTER), None)
    if lp is None or not text:
        return False
    try:
        slide.shapes.clone_placeholder(lp)
    except Exception:
        return False
    ph = next((p for p in slide.placeholders if p.placeholder_format.type == PP_PLACEHOLDER.FOOTER), None)
    if ph is None:
        return False
    tf = ph.text_frame
    tf.text = ""
    _pptx_add_text(tf.paragraphs[0], text)
    return True


def docx_to_pptx(src_path, out_dir, style="plain", template_path=None):
    """style selects one of this file's own built-in visual themes
    (plain/minimal/academic/bold/classic) and is ignored when template_path is
    given. template_path, if provided, is a path to an uploaded .potx (or
    .pptx used as a template) — a corporate brand template — whose own
    masters, layouts, fonts, and colors are used instead, so the
    converted content maps into the uploaded template's own pre-styled
    layouts rather than one of this file's built-in looks."""
    _run_style_format_cache.clear()
    _paragraph_style_object_cache.clear()
    if template_path:
        prs = _safe_load(Presentation, template_path)
        title_layout = _find_best_pptx_layout(prs, "content")
        blank_layout = _find_best_pptx_layout(prs, "blank")
        template_style = _extract_template_style(prs, title_layout)
        # A .potx/.pptx template's own slide size is part of its brand
        # design (many corporate templates are intentionally 4:3, or a
        # custom size) — overwriting it the way the no-template path does
        # would fight the very template the user uploaded to preserve.
    else:
        template_style = PPTX_TEMPLATES.get(style, PPTX_TEMPLATES["plain"])
        prs = Presentation()
        prs.slide_width = PptxInches(13.333)
        prs.slide_height = PptxInches(7.5)
        _fit_layouts_to_widescreen(prs)
        if template_style.get("plain"):
            _plain_pptx_geometry(prs)
        title_layout = prs.slide_layouts[1]  # title + content
        blank_layout = prs.slide_layouts[6]

    doc = _safe_load(Document, src_path)
    numbering_formats = _get_docx_numbering_formats(doc)

    MAX_LINES_PER_SLIDE = 10  # estimated wrapped-line budget, not a flat bullet count (see
    # _estimate_line_count) — accounts for bullets of very different lengths now that long
    # paragraphs get split into shorter, sentence-level bullets rather than staying as one
    state = {"slide": None, "body_tf": None, "bullet_count": 0, "lines_used": 0, "section_title": None,
             "used": 0.0, "room": 0.0, "last_text": "", "num": {}, "box_seq": {}}
    PLAIN = bool(template_style.get("plain"))
    # The document's own title (its file property), when it has a real one — the topic of
    # anything that comes before the document's first heading.
    try:
        doc_topic = _clean_doc_title(doc.core_properties.title)
    except Exception:
        doc_topic = ""

    def _cont(title):
        """6.4 (19 Nov 2026). Asked whether a section's heading repeated on the slides that follow its first one
        stays under "never add anything to converted files", the owner said: "It should go". A slide that carries
        on from the one before has no title: the heading stands once, on the first slide of its part, as it stands
        once in the document."""
        return ""

    def _once(title):
        """The section's heading for a new slide, if no slide of the section has shown it yet."""
        if title and state.get("shown") != title:
            state["shown"] = title
            return title
        return ""

    def _continuation_title():
        # Bullets that arrive with no slide open (right after a picture or a table) carry on the section
        return _once(state["section_title"]) if state["section_title"] else ""

    def _slide_title_for(text):
        """A slide's title: its section's own heading, on the section's first slide. Nothing is made up where the
        document has no heading (6.4: it took the document's title, or a topic in the text's own words, and put it
        there: words the document does not have at that place). Returns (title, derived=False)."""
        if state["section_title"]:
            return _once(state["section_title"]), False
        return "", False

    def _plain_body_below_title(s, grow):
        body = s.placeholders[1]
        if grow:
            L, T, W, H = body.left, body.top, body.width, body.height
            body.left, body.top, body.width, body.height = L, T + grow, W, max(H - grow, int(PptxInches(1.2)))
        state["room"] = (body.height - _PPTX_INSETS) / _EMU_PT * 0.95

    def new_slide(title_text, topic=False):
        if title_text and title_text == state["section_title"]:
            state["shown"] = title_text                  # the section's heading is on a slide now
        # A heading that produced nothing (common when a document is really a
        # handout of an earlier deck) used to leave an empty slide behind, and
        # a repeated heading produced the same title two or three times in a
        # row with nothing between them. An empty slide is reused instead: a
        # lone section heading still gets its divider slide, but the title
        # never repeats over consecutive empty ones.
        current = state["slide"]
        if current is not None and state["bullet_count"] == 0 and len(current.shapes) <= 2:
            existing = (current.shapes.title.text if current.shapes.title is not None else "").strip().lower()
            derived = _slide_tag_of(current) == "Topic"
            if existing == (title_text or "").strip().lower() or not existing or derived:
                if current.shapes.title is not None and current.shapes.title.text != (title_text or ""):
                    current.shapes.title.text = title_text or ""
                    # its words were replaced, so its look goes back on (and Plain fits it)
                    grow = _pptx_restyle_title(current, template_style)
                    if PLAIN and state["body_tf"] is not None:
                        _plain_body_below_title(current, grow)
                if topic:
                    _slide_tag(current, "Topic")
                elif derived:
                    current._element.cSld.attrib.pop("name", None)
                return current, state["body_tf"]
        s = prs.slides.add_slide(title_layout)
        s.shapes.title.text = title_text or ""
        grow = _style_pptx_slide(s, template_style)
        if topic:
            _slide_tag(s, "Topic")
        tf = s.placeholders[1].text_frame
        tf.clear()
        # The slide master's body placeholder inherits <a:normAutofit/> by
        # default — PowerPoint silently shrinks text to fit whenever it
        # overflows, which would quietly undo the larger, more readable
        # font sizes set below the moment a real slide has enough content
        # to trigger it. Disabling this keeps the specified size honest;
        # MAX_LINES_PER_SLIDE below is tuned to actually fit at that
        # size instead, rather than leaning on autofit to paper over it.
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        if PLAIN:
            _plain_body_below_title(s, grow)
            _pptx_body_list_style(tf, template_style, (template_style["body_size"].pt,) + (_PLAIN_SUB_PT,) * 4)
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = s, tf, 0, 0
        state["used"], state["box_seq"] = 0.0, {}
        return s, tf

    # ---- Plain: each paragraph measured; what doesn't fit carries on on the next slide ----
    def _plain_size(level):
        return template_style["body_size"].pt if level == 0 else _PLAIN_SUB_PT

    def _plain_width(level, kind):
        body = state["slide"].placeholders[1]
        w = (body.width - 2 * _PPTX_INSETS) / _EMU_PT
        if kind != "plain":
            w -= _PPTX_MARL[min(level, 4)] / _EMU_PT
        return w * 0.95

    def _plain_height(text, level, kind, first, size=None):
        size = size or _plain_size(level)
        n = _calibri_lines(text, size, _plain_width(level, kind))
        return n * _PLAIN_LINE * size + (0 if first else (_PLAIN_GAP_PT if level == 0 else 6))

    def _plain_next_slide():
        cur = state["slide"]
        title = (cur.shapes.title.text if (cur is not None and cur.shapes.title is not None) else "") or ""
        if not title.strip():
            title, derived = _slide_title_for(state["last_text"])
            new_slide(title, topic=derived)
            return
        new_slide(_cont(title))

    def _plain_write(runs_data, level, kind, align, join=False, size=None):
        body_tf = state["body_tf"]
        first = state["bullet_count"] == 0
        if first and body_tf.paragraphs[0].text == "" and len(body_tf.paragraphs) == 1:
            p = body_tf.paragraphs[0]
        else:
            p = body_tf.add_paragraph()
        p.level = min(level, 4)
        if align is not None:
            p.alignment = align
        pPr = p._p.get_or_add_pPr()
        counts, seq = state["num"], state["box_seq"]
        if kind == "number" and not join:
            counts[level] = counts.get(level, 0) + 1
            for deeper in [k for k in counts if k > level]:
                del counts[deeper]
            num = pPr.makeelement(qn("a:buAutoNum"), {"type": "arabicPeriod"})
            if counts[level] > 1 and not seq.get(level):
                num.set("startAt", str(counts[level]))     # a list carried on from the slide before
            pPr.append(num)
            seq[level] = True
        else:
            if kind == "plain" or join:
                pPr.set("marL", "0" if kind == "plain" else str(_PPTX_MARL[min(level, 4)]))
                pPr.set("indent", "0")
                pPr.append(pPr.makeelement(qn("a:buNone"), {}))
            for k in [k for k in seq if k >= level]:
                seq[k] = False
            if not join and level == 0:
                counts.clear()           # the list has ended
        pt = size or _plain_size(level)
        captured = []
        for text, bold, italic, underline, is_link, address, hex_color, size_pt, is_deleted in runs_data:
            for seg_i, seg in enumerate(text.split("\n")):
                if seg_i:
                    p.add_line_break()
                if not seg:
                    continue
                r = p.add_run()
                r.text = seg
                if is_link and address:
                    try:
                        r.hyperlink.address = address
                    except Exception:
                        pass
                if is_deleted:
                    r._r.get_or_add_rPr().set("strike", "sngStrike")
                captured.append((r, bold, italic, underline, is_link, hex_color))
        _style_pptx_body_paragraph(p, template_style, size=Pt(pt))
        # the document's own emphasis, links and (readable) colours — its small sizes are not kept
        for r, bold, italic, underline, is_link, hex_color in captured:
            r.font.bold, r.font.italic, r.font.underline = bold, italic, underline
            if size:
                r.font.size = Pt(size)
            if is_link:
                r.font.color.rgb = PptxRGBColor(0x05, 0x63, 0xC1)
            elif hex_color and _plain_ink_ok(hex_color):
                try:
                    r.font.color.rgb = PptxRGBColor.from_string(hex_color)
                except Exception:
                    pass
        p.line_spacing = 1.0
        p.space_before = Pt(0 if first else (_PLAIN_GAP_PT if level == 0 else 6))
        if join:
            _pptx_mark_runs([c[0] for c in captured], "join")    # invisibly: the rest of the paragraph before
        state["bullet_count"] += 1
        state["lines_used"] += 1

    def _plain_place(runs_data, level, kind, align):
        text = "".join(e[0] for e in runs_data)
        if text.strip():
            state["last_text"] = text
        if state["slide"] is None:
            title, derived = _slide_title_for(text)
            new_slide(title, topic=derived)
        first = state["bullet_count"] == 0
        alone = _plain_height(text, level, kind, True)
        if alone <= state["room"]:
            here = _plain_height(text, level, kind, first)
            if not first and state["used"] + here > state["room"]:
                _plain_next_slide()
                here = alone
            _plain_write(runs_data, level, kind, align)
            state["used"] += here
            return
        # Taller than a whole slide: it starts on a fresh slide and is split at the ends of
        # sentences; each part after the first carries on, under the same title, on the next.
        if not first:
            _plain_next_slide()
        parts = _split_runs_at_sentence_boundaries(runs_data)
        room = state["room"]
        chunks, cur, cur_text = [], [], ""
        for part in parts:
            part_text = "".join(e[0] for e in part)
            trial = (cur_text + " " + part_text) if cur else part_text
            if cur and _plain_height(trial, level, kind, True) > room:
                chunks.append(cur)
                cur, trial = [], part_text
            if cur:          # the space between two sentences, in the earlier one's style (never a link)
                sp = cur[-1]
                cur.append((" ", sp[1], sp[2], sp[3], False, None, sp[6], sp[7], sp[8]))
            cur = cur + list(part)
            cur_text = trial
        if cur:
            chunks.append(cur)
        for k, chunk in enumerate(chunks):
            if k:
                _plain_next_slide()
            chunk_text = "".join(e[0] for e in chunk)
            size = None
            if _plain_height(chunk_text, level, kind, True) > state["room"]:
                # one sentence longer than a whole slide: the only words ever set smaller
                size = _plain_size(level)
                while size > 16 and _plain_height(chunk_text, level, kind, True, size) > state["room"]:
                    size -= 2
            _plain_write(chunk, level, kind, align, join=k > 0, size=size)
            state["used"] += min(_plain_height(chunk_text, level, kind, True, size), state["room"])

    def add_bullet(para, level=0, numbered=False, plain=False):
        if state["slide"] is None and not PLAIN:
            title, derived = _slide_title_for(_full_paragraph_text(para))
            new_slide(title, topic=derived)

        # iter_inner_content() (like .text and .runs) silently drops any
        # text wrapped in a tracked-change insertion or deletion —
        # _iter_all_runs() is the tracked-changes-aware replacement, and
        # since every item it yields is already a real Run, the hyperlink
        # special-casing this used to need is gone too.
        runs_data = []  # (text, bold, italic, underline, is_link, address, hex_color, size_pt, is_deleted)
        for src_run, text, is_link, address, is_deleted in _iter_all_runs(para):
            if not text:
                continue
            style_bold, style_italic, style_underline, style_color, style_size = _effective_run_format(src_run)
            runs_data.append((
                text, bool(style_bold), bool(style_italic),
                True if is_link else bool(style_underline),
                is_link, address, (None if is_link else style_color), style_size, is_deleted,
            ))
        if not runs_data:
            fallback_text = _full_paragraph_text(para).strip()
            if fallback_text:
                runs_data = [(fallback_text, False, False, False, False, None, None, None, False)]

        full_text = "".join(entry[0] for entry in runs_data)
        # Long, multi-sentence paragraphs are split into separate, shorter
        # bullets at real sentence boundaries — see _split_runs_at_sentence_
        # boundaries. Numbered items are left whole since splitting one
        # would break the numbering's meaning (item "3" becoming two
        # separate bullets makes no sense as a numbered step).
        # A paragraph stays one paragraph — splitting it into sentence bullets
        # meant converting back gave a different document.
        groups = [runs_data] if runs_data else []

        pptx_align = _docx_align_to_pptx(_effective_paragraph_alignment(para))
        if PLAIN:
            if runs_data:
                _plain_place(runs_data, level, "number" if numbered else ("plain" if plain else "bullet"), pptx_align)
            return
        if full_text.strip():
            state["last_text"] = full_text
        for group in groups:
            group_text = "".join(entry[0] for entry in group)
            group_lines = _estimate_line_count(group_text)
            # A flat bullet-count cap doesn't account for how much a
            # bullet's text actually wraps (see _estimate_line_count) —
            # overflow onto a "(cont.)" slide is judged by estimated
            # vertical space used instead, so several short bullets and a
            # couple of long ones are both handled correctly rather than
            # just counted the same.
            if state["bullet_count"] > 0 and state["lines_used"] + group_lines > MAX_LINES_PER_SLIDE:
                current_title = state["slide"].shapes.title.text or ""
                new_slide(_cont(current_title))
            body_tf = state["body_tf"]
            if body_tf.paragraphs[0].text == "" and len(body_tf.paragraphs) == 1 and state["bullet_count"] == 0:
                p = body_tf.paragraphs[0]
            else:
                p = body_tf.add_paragraph()
            p.level = min(level, 4)
            if pptx_align is not None:
                p.alignment = pptx_align
            if numbered:
                pPr = p._p.get_or_add_pPr()
                pPr.append(pPr.makeelement(qn("a:buAutoNum"), {"type": "arabicPeriod"}))
            elif plain:
                # An ordinary paragraph shows as an ordinary paragraph — no bullet added.
                pPr = p._p.get_or_add_pPr()
                pPr.set("marL", "0")
                pPr.set("indent", "0")
                pPr.append(pPr.makeelement(qn("a:buNone"), {}))

            captured = []  # (pptx_run, bold, italic, underline, is_link, hex_color, size_pt, is_deleted)
            for text, bold, italic, underline, is_link, address, hex_color, size_pt, is_deleted in group:
                for seg_i, seg in enumerate(text.split("\n")):
                    if seg_i:
                        p.add_line_break()       # a line break in the document stays a line break
                    if not seg:
                        continue
                    r = p.add_run()
                    r.text = seg
                    if is_link and address:
                        try:
                            r.hyperlink.address = address
                        except Exception:
                            pass
                    if is_deleted:
                        r._r.get_or_add_rPr().set("strike", "sngStrike")
                    captured.append((r, bold, italic, underline, is_link, hex_color, size_pt, is_deleted))
            _style_pptx_body_paragraph(p, template_style)
            # Re-apply emphasis after the shared style pass, since that pass
            # sets font attributes on every run and would otherwise stomp the
            # per-run formatting (and hyperlink coloring) just captured above.
            for r, bold, italic, underline, is_link, hex_color, size_pt, is_deleted in captured:
                r.font.bold = bold
                r.font.italic = italic
                r.font.underline = underline
                if size_pt is not None:
                    r.font.size = Pt(size_pt)
                if is_link:
                    try:
                        r.font.color.rgb = PptxRGBColor(0x05, 0x63, 0xC1)
                    except Exception:
                        pass
                elif hex_color:
                    try:
                        r.font.color.rgb = PptxRGBColor.from_string(hex_color)
                    except Exception:
                        pass
            state["bullet_count"] += 1
            state["lines_used"] += group_lines

    def add_subheading(text, level=3):
        """Heading 2/3 in the source document reads as a subsection within
        the current topic, not a brand new topic — giving it a whole new
        slide (the old behavior for every heading level) fragmented what's
        usually meant to be one cohesive slide into several thin ones. This
        keeps it on the current slide as a bolded standalone line instead."""
        if state["slide"] is None:
            new_slide(text)
            return
        if PLAIN:
            size = template_style["subhead_size"].pt
            width = (state["slide"].placeholders[1].width - 2 * _PPTX_INSETS) / _EMU_PT * 0.95
            first = state["bullet_count"] == 0
            need = _calibri_lines(text, size, width, True) * _PLAIN_LINE * size
            follow = _PLAIN_LINE * template_style["body_size"].pt + _PLAIN_GAP_PT   # with a line of what follows
            if not first and state["used"] + need + 18 + follow > state["room"]:
                _plain_next_slide()
                first = state["bullet_count"] == 0
            body_tf = state["body_tf"]
            if first and body_tf.paragraphs[0].text == "" and len(body_tf.paragraphs) == 1:
                p = body_tf.paragraphs[0]
            else:
                p = body_tf.add_paragraph()
            p.level = 0
            _pptx_add_text(p, text)
            _pptx_mark_runs(p.runs, f"h{level}")     # invisibly: this line was a Heading <level>
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", "0")
            pPr.set("indent", "0")
            pPr.append(pPr.makeelement(qn("a:buNone"), {}))
            _style_pptx_body_paragraph(p, template_style, size=template_style["subhead_size"])
            for run in p.runs:
                run.font.bold = True
            p.line_spacing = 1.0
            p.space_before = Pt(0 if first else 18)
            state["used"] += need + (0 if first else 18)
            state["bullet_count"] += 1
            state["lines_used"] += 1
            state["num"].clear()
            state["box_seq"] = {}
            state["last_text"] = text
            return
        # A subheading's larger font and extra space-before take up more
        # visual room than its line count alone suggests, so it's weighted
        # a bit heavier than a plain estimated-line count would give it.
        subhead_lines = _estimate_line_count(text) + 1
        if state["bullet_count"] > 0 and state["lines_used"] + subhead_lines > MAX_LINES_PER_SLIDE:
            current_title = state["slide"].shapes.title.text or ""
            new_slide(_cont(current_title))
        body_tf = state["body_tf"]
        if body_tf.paragraphs[0].text == "" and len(body_tf.paragraphs) == 1 and state["bullet_count"] == 0:
            p = body_tf.paragraphs[0]
        else:
            p = body_tf.add_paragraph()
        p.level = 0
        _pptx_add_text(p, text)
        _pptx_mark_runs(p.runs, f"h{level}")     # invisibly: this line was a Heading <level>
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        pPr.append(pPr.makeelement(qn("a:buNone"), {}))
        if state["bullet_count"] > 0:
            p.space_before = Pt(18)
        _style_pptx_body_paragraph(p, template_style, size=template_style["subhead_size"])
        for run in p.runs:
            run.font.bold = True
        state["bullet_count"] += 1
        state["lines_used"] += subhead_lines

    def add_table_slide(table, carried_title=None, own=False):
        src_rows = [list(row.cells) for row in table.rows]
        rows = [[_full_cell_text(cell).strip() for cell in row] for row in src_rows]
        keep = [i for i, r in enumerate(rows) if any(r)]
        if not keep:
            return
        rows = [rows[i] for i in keep]
        src_rows = [src_rows[i] for i in keep]
        n_rows, n_cols = len(rows), max(len(r) for r in rows)
        topic = False
        if not carried_title:
            # a table the document gave no heading is titled by its own title (the table's alt text: where a
            # slide's title rides along in a handout made from slides); nothing is made up (6.4)
            carried_title = _docx_table_caption(table)
        if PLAIN:
            _plain_table_slides(rows, src_rows, n_rows, n_cols, carried_title, topic, own)
            return

        # carried_title (the heading immediately preceding this table, if
        # any) comes from the caller's own lookahead, not from deleting an
        # already-created slide here — confirmed directly that python-pptx's
        # documented slide-deletion recipe only detaches the <p:sldId>
        # reference and leaves the underlying part/relationship orphaned,
        # which silently corrupted the saved file (a duplicate slide part
        # name) the moment a second such table appeared later in the same
        # document. Never creating the empty slide in the first place
        # avoids that whole class of problem.
        # A small table right after a short intro line ("A vendor recorded
        # weekly sales at different prices:") goes on that same slide, under
        # the line — rather than leaving the intro alone on one slide and the
        # table, untitled, on the next.
        cur = state["slide"]
        cur_body = cur.placeholders[1] if (cur is not None and len(cur.placeholders) > 1) else None
        placed_here = False
        if cur_body is not None and 0 < state["bullet_count"] and state["lines_used"] <= 3 and not own:
            text_h = int(PptxInches(0.48) * state["lines_used"] + PptxInches(0.35))
            need = int(PptxInches(0.5) * n_rows)
            if need <= cur_body.height - text_h:
                L, T, W = cur_body.left, cur_body.top, cur_body.width
                cur_body.left, cur_body.top, cur_body.width, cur_body.height = L, T, W, text_h
                s = cur
                left, top, width, height = L, T + text_h, W, need
                placed_here = True
        if not placed_here:
            s = prs.slides.add_slide(title_layout if carried_title else blank_layout)
            if carried_title:
                s.shapes.title.text = carried_title
                _style_pptx_slide(s, template_style)
                if topic:
                    _slide_tag(s, "Topic")
                # The title layout's own body placeholder isn't needed here —
                # the table below is the slide's actual content — and leaving
                # an empty placeholder box behind would just be visual clutter.
                body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
                if body_ph is not None:
                    body_ph._element.getparent().remove(body_ph._element)
                left, top = PptxInches(0.6), PptxInches(1.7)
                width, height = prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(2.3)
            else:
                left, top = PptxInches(0.6), PptxInches(0.6)
                width, height = prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(1.2)
            # Rows sized to their content instead of stretched to fill the
            # slide: a six-row table used to get ~0.9in-tall rows.
            height = min(height, int(PptxInches(0.55) * n_rows))
        gtable = s.shapes.add_table(n_rows, n_cols, left, top, width, height).table

        merges = _find_docx_merges(src_rows, n_cols)
        # A merged span's duplicated cells would otherwise each get the same
        # text written before merging, concatenating it multiple times into
        # the final merged cell — only the top-left origin of each span
        # should actually receive the text.
        skip_cells = {(r, c) for (min_r, min_c, max_r, max_c) in merges
                      for r in range(min_r, max_r + 1) for c in range(min_c, max_c + 1)
                      if (r, c) != (min_r, min_c)}

        # Cell text had no size of its own and fell back to a small default
        # (about 12pt as rendered) — hard to read across a room. Sized to the
        # table instead, in the deck's own body font.
        cell_pt = Pt(20 if (n_rows <= 6 and n_cols <= 4) else 16 if (n_rows <= 10 and n_cols <= 6) else 13)
        for r_idx, row in enumerate(rows):
            for c_idx in range(n_cols):
                if (r_idx, c_idx) in skip_cells:
                    continue
                cell = gtable.cell(r_idx, c_idx)
                cell.text = row[c_idx] if c_idx < len(row) else ""
                for p in cell.text_frame.paragraphs:
                    for run in p.runs:
                        run.font.size = cell_pt
                        if template_style.get("body_font"):
                            run.font.name = template_style["body_font"]
                if r_idx == 0:
                    for p in cell.text_frame.paragraphs:
                        for run in p.runs:
                            run.font.bold = True
                if c_idx < len(src_rows[r_idx]):
                    shade = _get_docx_cell_shading(src_rows[r_idx][c_idx])
                    if shade:
                        try:
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = PptxRGBColor.from_string(shade)
                        except Exception:
                            pass
        for min_r, min_c, max_r, max_c in merges:
            try:
                gtable.cell(min_r, min_c).merge(gtable.cell(max_r, max_c))
            except Exception:
                pass
        # A loose paragraph appearing right after a table should land on a
        # fresh slide rather than silently reusing the table slide.
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0

    def _plain_table_slides(rows, src_rows, n_rows, n_cols, title, topic, own=False):
        """Plain: the table on its own slide under its title (or under a short line that
        introduces it, when there's room), white with thin black lines; a table too long for
        one slide carries on over as many as it needs, its first row repeated on each."""
        merges = _find_docx_merges(src_rows, n_cols)
        tall_merge = any(max_r > min_r for (min_r, _a, max_r, _b) in merges)
        # The words' size follows the number of columns: a long table carries on over more
        # slides instead of getting smaller words.
        cell_pt = 20 if n_cols <= 4 else 16 if n_cols <= 6 else 14 if n_cols <= 8 else 12

        def row_heights(pt, width_emu):
            col_pt = max(36.0, (width_emu / n_cols - 2 * _PPTX_INSETS) / _EMU_PT * 0.95)
            out = []
            for r_idx, row in enumerate(rows):
                n = max([_calibri_lines(row[c] if c < len(row) else "", pt, col_pt, r_idx == 0) for c in range(n_cols)] or [1])
                out.append(n * _PLAIN_LINE * pt + 7.2 + 1)
            return out

        cur = state["slide"]
        cur_body = cur.placeholders[1] if (cur is not None and len(cur.placeholders) > 1) else None
        if (cur_body is not None and not own and 0 < state["bullet_count"]
                and state["used"] <= 4 * _PLAIN_LINE * template_style["body_size"].pt):
            heights = row_heights(cell_pt, cur_body.width)
            text_h = int((state["used"] + 14) * _EMU_PT) + _PPTX_INSETS
            need = int(sum(heights) * _EMU_PT)
            if need <= (cur_body.height - text_h) * 0.95:
                L, T, W = cur_body.left, cur_body.top, cur_body.width
                cur_body.left, cur_body.top, cur_body.width, cur_body.height = L, T, W, text_h
                _plain_table_on(cur, rows, src_rows, list(range(n_rows)), merges, n_cols, cell_pt, heights, (L, T + text_h, W), False)
                state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0
                return

        def fresh_slide(first=True):
            title_here = title if first else ""          # 6.4: never repeated on the slides that follow
            s = prs.slides.add_slide(title_layout if title_here else blank_layout)
            if title_here:
                s.shapes.title.text = title_here
                grow = _style_pptx_slide(s, template_style)
                if topic:
                    _slide_tag(s, "Topic")
                body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
                if body_ph is not None:
                    area = (body_ph.left, body_ph.top + grow, body_ph.width, body_ph.height - grow)
                    body_ph._element.getparent().remove(body_ph._element)
                else:
                    area = (PptxInches(0.6), PptxInches(1.5) + grow, prs.slide_width - PptxInches(1.2), PptxInches(5.4) - grow)
            else:
                area = (PptxInches(0.6), PptxInches(0.6), prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(1.2))
            return s, area

        s, area = fresh_slide()
        room = area[3] / _EMU_PT * 0.95
        heights = row_heights(cell_pt, area[2])
        if sum(heights) > room and (tall_merge or n_rows < 3):
            # can't be split (cells joined across rows): its words made smaller until it fits
            while cell_pt > 10 and sum(heights) > room:
                cell_pt -= 2
                heights = row_heights(cell_pt, area[2])
        head = _docx_row_repeats(src_rows)
        pages, page, used = [], [0], heights[0]
        for r in range(1, n_rows):
            if len(page) > (1 if head else 0) and used + heights[r] > room and not tall_merge:
                pages.append(page)
                page, used = ([0], heights[0]) if head else ([], 0.0)
            page.append(r)
            used += heights[r]
        pages.append(page)
        for k, page in enumerate(pages):
            if k:
                s, area = fresh_slide(first=False)
            _plain_table_on(s, rows, src_rows, page, merges, n_cols, cell_pt, heights, area[:3], k > 0)
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0

    def _plain_table_on(s, rows, src_rows, page, merges, n_cols, cell_pt, heights, box, continued):
        left, top, width = box
        height = int(sum(heights[r] for r in page) * _EMU_PT)
        shape = s.shapes.add_table(len(page), n_cols, left, top, width, height)
        if continued:
            shape.name = _PPTX_TABLE_CONT          # invisibly: the same table as on the slide before
        gtable = shape.table
        for i, r in enumerate(page):
            gtable.rows[i].height = int(heights[r] * _EMU_PT)
        at = {r: i for i, r in enumerate(page)}
        skip = {(r, c) for (min_r, min_c, max_r, max_c) in merges
                for r in range(min_r, max_r + 1) for c in range(min_c, max_c + 1) if (r, c) != (min_r, min_c)}
        for r in page:
            row = rows[r]
            for c in range(n_cols):
                if (r, c) in skip:
                    continue
                gtable.cell(at[r], c).text = row[c] if c < len(row) else ""
        # 6.4 ("never add anything"): bold where the person's Word file has it, not a bold first row of our own
        first_bold = _docx_first_row_bold(src_rows)
        bold = [[(c < len(src_rows[r]) and _docx_cell_bold(src_rows[r][c], first_bold and r == 0)) for c in range(n_cols)] for r in page]
        _plain_pptx_table(gtable, cell_pt, template_style["body_font"], bold)
        for min_r, min_c, max_r, max_c in merges:
            if min_r in at and max_r in at:
                try:
                    gtable.cell(at[min_r], min_c).merge(gtable.cell(at[max_r], max_c))
                except Exception:
                    pass

    def add_chart_slide(title, categories, series_list, chart_type):
        if len(categories) < 1 or len(series_list) < 1:
            return
        s = prs.slides.add_slide(title_layout)
        # R22: the chart's own title, else its section's heading — no made-up "Chart"
        own = title or _once(state["section_title"]) or ""      # 6.4: the heading once; nothing made up
        derived = ""
        s.shapes.title.text = own or derived
        grow = _style_pptx_slide(s, template_style)
        if derived:
            _slide_tag(s, "Topic")
        left, top = PptxInches(1.0), PptxInches(1.7)
        width, height = prs.slide_width - PptxInches(2.0), prs.slide_height - PptxInches(2.4)
        if PLAIN:
            body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
            if body_ph is not None:
                left, top, width, height = body_ph.left, body_ph.top + grow, body_ph.width, body_ph.height - grow
                body_ph._element.getparent().remove(body_ph._element)

        chart_data = CategoryChartData()
        chart_data.categories = categories
        for name, values in series_list:
            numeric_values = []
            for v in values:
                try:
                    numeric_values.append(float(v))
                except (ValueError, TypeError):
                    numeric_values.append(None)  # a blank/non-numeric cell breaks the whole
                    # series if left as a string — python-pptx's chart data requires numbers
                    # or None, not the raw text values straight from the source chart's XML
            chart_data.add_series(name or "Series", numeric_values)

        try:
            graphic_frame = s.shapes.add_chart(chart_type, left, top, width, height, chart_data)
            chart = graphic_frame.chart
            chart.has_legend = len(series_list) > 1
            if chart.has_legend:
                chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                chart.legend.include_in_layout = False
        except Exception:
            # A source chart type or data shape python-pptx's chart API
            # can't build (e.g. malformed values, an unusual combination
            # chart) shouldn't sink the whole conversion — fall back to
            # a plain table of the same data, which was the previous,
            # already-working behavior for every chart before this.
            _add_chart_as_table_fallback(s, categories, series_list, prs.slide_width, prs.slide_height)

        # A loose paragraph right after a chart should land on a fresh
        # slide rather than silently reusing the chart's slide.
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0

    def _picture_size(image_bytes):
        """Pixel size via python-pptx's own image reader — so anything it can
        embed is accepted, and a malformed picture is rejected before any
        slide is created for it (deleting a slide afterwards isn't safe)."""
        try:
            from pptx.parts.image import Image as _PptxImage
            return _PptxImage.from_blob(image_bytes).size
        except Exception:
            return None

    def _place_image_beside_text(image_bytes, px):
        """With only a few lines on the current slide, the picture sits to
        the right of the text instead of on a slide of its own."""
        s = state["slide"]
        if s is None or state["bullet_count"] == 0 or state["lines_used"] > 5:
            return False
        iw, ih = px
        if not iw or not ih or iw / ih > 2.3:   # very wide pictures would be tiny in half a slide
            return False
        body = s.placeholders[1] if len(s.placeholders) > 1 else None
        if body is None:
            return False
        L, T, W, H = body.left, body.top, body.width, body.height
        text_w, gap = int(W * 0.56), int(W * 0.04)
        img_l, img_w = L + text_w + gap, W - text_w - gap
        scale = min(img_w / iw, H / ih)
        pw, ph_ = int(iw * scale), int(ih * scale)
        s.shapes.add_picture(io.BytesIO(image_bytes), img_l + (img_w - pw) // 2, T + (H - ph_) // 2, pw, ph_)
        body.left, body.top, body.width, body.height = L, T, text_w, H
        # This slide is complete; whatever follows starts a new one.
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0
        return True

    def _only_title_on(s):
        """True when a slide holds nothing yet but its title."""
        for sh in s.shapes:
            if sh.is_placeholder and sh.placeholder_format.idx == 0:
                continue
            if sh.is_placeholder and sh.has_text_frame and not sh.text_frame.text.strip():
                continue
            return False
        return True

    def _add_scaled_picture(s, image_bytes, px, area):
        """The picture as large as the area allows, proportions kept, centred.
        The area is in EMU and the picture's size in pixels, so the cap on
        enlarging is in EMU per pixel: twice natural size (96 dpi = 9525
        EMU/px), enough to fill a slide without small pictures turning
        blocky. The old cap was 1 EMU per pixel, which shrank a 1200-pixel
        photo to a speck about a thousandth of an inch wide."""
        aL, aT, aW, aH = area
        iw, ih = px
        if iw and ih:
            scale = min(aW / iw, aH / ih, 2 * 9525)
            pw, ph_ = int(iw * scale), int(ih * scale)
        else:
            pw, ph_ = aW, aH
        s.shapes.add_picture(io.BytesIO(image_bytes), aL + (aW - pw) // 2, aT + (aH - ph_) // 2, pw, ph_)

    def _picture_with_caption(s, image_bytes, px, area, caption):
        """The picture as large as the area allows; its caption, if it has one, just under it."""
        if caption is None:
            _add_scaled_picture(s, image_bytes, px, area)
            return
        aL, aT, aW, aH = area
        cap_pt = 20
        lines = _calibri_lines(_full_paragraph_text(caption).strip(), cap_pt, (aW - 2 * _PPTX_INSETS) / _EMU_PT * 0.95)
        cap_h = int((lines * _PLAIN_LINE * cap_pt + 6) * _EMU_PT) + _PPTX_INSETS
        gap = int(PptxInches(0.08))
        _add_scaled_picture(s, image_bytes, px, (aL, aT, aW, max(aH - cap_h - gap, int(PptxInches(1.0)))))
        pic = s.shapes[-1]
        box = s.shapes.add_textbox(aL, pic.top + pic.height + gap, aW, cap_h)
        box.text_frame.word_wrap = True
        box.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        p = box.text_frame.paragraphs[0]
        runs = _write_runs(p, caption, size=Pt(cap_pt))
        if p.alignment is None:
            p.alignment = PP_ALIGN.CENTER
        if (caption.style.name or "Normal") != "Normal":
            _pptx_mark_runs(runs, "style=" + caption.style.name)     # invisibly: its Word style

    def add_image_slide(image_bytes, hint="", caption=None):
        px = _picture_size(image_bytes)
        if px is None:
            return  # a malformed/unsupported embedded image shouldn't sink the whole conversion
        # Plain: no words beside a picture — it has a slide of its own
        if not PLAIN and _place_image_beside_text(image_bytes, px):
            return
        # The section's heading already made a slide and nothing has filled
        # it yet (a handout section that is just a picture): the picture
        # goes on that slide. It used to start another one, leaving the
        # heading's slide behind empty — a blank title-only slide before
        # every picture.
        s = state["slide"]
        if s is not None and state["bullet_count"] == 0 and _only_title_on(s):
            body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
            if body_ph is not None:
                area = (body_ph.left, body_ph.top, body_ph.width, body_ph.height)
                body_ph._element.getparent().remove(body_ph._element)
            else:
                area = (PptxInches(0.6), PptxInches(1.7), prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(2.3))
            _picture_with_caption(s, image_bytes, px, area, caption)
            state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0
            return
        # Otherwise a slide of its own — now titled with its section, where
        # it used to be an untitled full-bleed picture cut off from the topic
        # it illustrated.
        # R22: under its section's heading; with none yet, the document's title or a topic in
        # the words around the picture
        pic_title = _once(state["section_title"]) or ""          # 6.4: the heading once; nothing made up
        derived = ""
        titled = bool(pic_title or derived)
        s = prs.slides.add_slide(title_layout if titled else blank_layout)
        if titled:
            s.shapes.title.text = pic_title or derived
            grow = _style_pptx_slide(s, template_style)
            if derived:
                _slide_tag(s, "Topic")
            body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
            if body_ph is not None:
                area = (body_ph.left, body_ph.top + grow, body_ph.width, body_ph.height - grow)
                body_ph._element.getparent().remove(body_ph._element)
            else:
                area = (PptxInches(0.6), PptxInches(1.7), prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(2.3))
        else:
            area = (0, 0, prs.slide_width, prs.slide_height)
        _picture_with_caption(s, image_bytes, px, area, caption)
        # A loose paragraph appearing right after an image should land on a
        # fresh slide rather than silently reusing the image slide.
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0

    def add_shape_slide(mso_shape, fill_hex, shape_text, width_emu, height_emu):
        # R22: under its section's heading (or, with none, a topic in its own words)
        shape_title = _once(state["section_title"]) or ""        # 6.4: the heading once; nothing made up
        derived = ""
        if shape_title or derived:
            s = prs.slides.add_slide(title_layout)
            s.shapes.title.text = shape_title or derived
            grow = _style_pptx_slide(s, template_style)
            if derived:
                _slide_tag(s, "Topic")
            body_ph = s.placeholders[1] if len(s.placeholders) > 1 else None
            if body_ph is not None:
                aL, aT, aW, aH = body_ph.left, body_ph.top + grow, body_ph.width, body_ph.height - grow
                body_ph._element.getparent().remove(body_ph._element)
            else:
                aL, aT, aW, aH = PptxInches(0.6), PptxInches(1.7), prs.slide_width - PptxInches(1.2), prs.slide_height - PptxInches(2.3)
        else:
            s = prs.slides.add_slide(blank_layout)
            aL, aT, aW, aH = PptxInches(1), PptxInches(1), prs.slide_width - PptxInches(2), prs.slide_height - PptxInches(2)
        # Preserve the shape's own aspect ratio when it had real dimensions,
        # scaled up to a reasonable on-slide size, rather than stretching
        # every recreated shape to one fixed box regardless of its source
        # proportions (a wide arrow shouldn't come out square).
        max_w, max_h = aW, aH
        if width_emu and height_emu:
            scale = min(max_w / width_emu, max_h / height_emu, 4.0)
            w, h = int(width_emu * scale), int(height_emu * scale)
        else:
            w, h = PptxInches(4), PptxInches(2)
        left, top = int(aL + (aW - w) / 2), int(aT + (aH - h) / 2)
        try:
            shape = s.shapes.add_shape(mso_shape, left, top, w, h)
        except Exception:
            return  # an unusual/malformed shape shouldn't sink the whole conversion
        if fill_hex:
            try:
                shape.fill.solid()
                shape.fill.fore_color.rgb = PptxRGBColor.from_string(fill_hex)
            except Exception:
                pass
        if shape_text:
            shape.text_frame.text = shape_text
            for p in shape.text_frame.paragraphs:
                p.alignment = PP_ALIGN.CENTER
                for run in p.runs:
                    run.font.size = Pt(20)
                    run.font.color.rgb = PptxRGBColor(0xFF, 0xFF, 0xFF) if fill_hex else PptxRGBColor(0x00, 0x00, 0x00)
        # Same reasoning as after an image or table — a loose paragraph
        # right after a shape belongs on its own fresh slide.
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0

    MAX_IMAGES = 30
    image_count = 0
    MAX_SHAPES = 30
    shape_count = 0

    # A list, not the raw generator, specifically so a heading can look
    # one item ahead to see whether a table follows it immediately — see
    # the comment in add_table_slide for why that lookahead exists.
    blocks = list(_iter_block_items(doc))
    pending_table_title = None
    pending_table_tag = ""
    skip_blocks = set()

    def _make_title_slide(text, block_idx):
        """The document's Title becomes a real title slide: centred, with the
        short line under it (course code, author, date) as its subtitle. It
        used to be laid out like any content slide, with that line shown as
        a bullet point."""
        layout = None
        for lo in prs.slide_layouts:
            kinds = [p.placeholder_format.type for p in lo.placeholders]
            if PP_PLACEHOLDER.SUBTITLE in kinds and any(p.placeholder_format.idx == 0 for p in lo.placeholders):
                layout = lo
                break
        if layout is None:
            return False
        s = prs.slides.add_slide(layout)
        s.shapes.title.text = text
        _style_pptx_slide(s, template_style)
        _slide_tag(s, "Title")
        sub_ph = next((p for p in s.placeholders if p.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
        nxt = blocks[block_idx + 1] if block_idx + 1 < len(blocks) else None
        used = False
        if sub_ph is not None and nxt is not None and not isinstance(nxt, DocxTable):
            nstyle = (nxt.style.name or "").lower()
            ntext = _full_paragraph_text(nxt).strip()
            if (ntext and not nstyle.startswith("heading") and nstyle != "title" and "list" not in nstyle
                    and len(ntext.split()) <= 25 and not any(True for _ in _iter_inline_images(nxt, doc))):
                sub_ph.text_frame.text = ""
                sub_runs = _pptx_add_text(sub_ph.text_frame.paragraphs[0], ntext)
                for p in sub_ph.text_frame.paragraphs:
                    _style_pptx_body_paragraph(p, template_style, size=Pt(24))
                if (nxt.style.name or "") != "Subtitle":
                    _pptx_mark_runs(sub_runs, "style=" + (nxt.style.name or "Normal"))
                skip_blocks.add(block_idx + 1)
                used = True
        if sub_ph is not None and not used:
            sub_ph._element.getparent().remove(sub_ph._element)
        state["slide"], state["body_tf"], state["bullet_count"], state["lines_used"] = None, None, 0, 0
        return True

    _SLIDE_LABEL_RE = re.compile(r"^slide\s*\d{1,3}$", re.I)

    def _nearby_text(block_idx):
        """The words around a picture: its own paragraph's, else the next one's (a caption),
        else the last words before it."""
        for j in (block_idx, block_idx + 1, block_idx + 2):
            if j < len(blocks) and not isinstance(blocks[j], DocxTable):
                t = _full_paragraph_text(blocks[j]).strip()
                if t and not _SLIDE_LABEL_RE.match(t):
                    return t
        return state["last_text"]

    _CAPTION_RE = re.compile(r"^(?:figure|fig\.?|image|picture|photo(?:graph)?|diagram|chart|graph|plate|illustration|map)\s*\d+", re.I)

    def _caption_for(block_idx):
        """A picture's caption — its own paragraph's words, or the paragraph just after it, when
        that is a caption ("Figure 1. …", or Word's Caption style). Returns (paragraph, whether
        it is the picture's own paragraph); the next paragraph, used, isn't placed again."""
        def is_caption(par, text):
            return bool(text) and len(text.split()) <= 40 and (
                (par.style.name or "").lower() == "caption" or bool(_CAPTION_RE.match(text)))
        own = blocks[block_idx]
        own_text = _full_paragraph_text(own).strip()
        if own_text:
            return (own, True) if is_caption(own, own_text) else (None, False)
        nxt = blocks[block_idx + 1] if block_idx + 1 < len(blocks) else None
        if nxt is not None and not isinstance(nxt, DocxTable):
            text = _full_paragraph_text(nxt).strip()
            if is_caption(nxt, text) and not any(True for _ in _iter_inline_images(nxt, doc)):
                skip_blocks.add(block_idx + 1)
                return nxt, False
        return None, False

    def _is_handout_artefact(text):
        """"Slide 4" on a line of its own: the small labels the app's own
        handouts print under each heading. Converting a handout back into
        slides used to put them on the new slides as the only content."""
        return bool(_SLIDE_LABEL_RE.match((text or "").strip()))

    def _is_lead_in(text):
        t = text.strip()
        return t.endswith(":") and 2 <= len(t.split()) <= 14

    def _next_is_list_item(block_idx):
        nxt = blocks[block_idx + 1] if block_idx + 1 < len(blocks) else None
        if nxt is None or isinstance(nxt, DocxTable):
            return False
        return (_get_paragraph_direct_list_info(nxt, numbering_formats) is not None
                or "list" in (nxt.style.name or "").lower())


    # ---- A handout made by Slides → Handout: its hidden bookmarks mark where
    # each slide began, so the same slides are rebuilt — one per mark, with
    # their own titles, words, tables, pictures and speaker notes.
    def _para_kind(para):
        sname = (para.style.name or "").lower()
        info = _get_paragraph_direct_list_info(para, numbering_formats)
        if info is not None:
            level, numbered = info
            m = re.search(r"list (?:bullet|number|continue)\s*(\d+)", sname)
            if m:
                level = max(level, int(m.group(1)) - 1)   # "List Bullet 2" sits one level in
            return ("number" if numbered else "bullet"), max(0, min(level, 4))
        if "list" in sname:
            m = re.search(r"(\d+)", sname)
            return ("number" if "number" in sname else "bullet"), (max(0, min(int(m.group(1)) - 1, 4)) if m else 0)
        return "plain", 0

    def _write_runs(p, para, size=None, kind="plain", level=0):
        runs_data = []
        for src_run, text, is_link, address, is_deleted in _iter_all_runs(para):
            if not text:
                continue
            b, i, u, color, sz = _effective_run_format(src_run)
            runs_data.append((text, bool(b), bool(i), True if is_link else bool(u), is_link, address, (None if is_link else color), sz, is_deleted))
        p.level = min(level, 4)
        align = _docx_align_to_pptx(_effective_paragraph_alignment(para))
        if align is not None:
            p.alignment = align
        pPr = p._p.get_or_add_pPr()
        if kind == "number":
            pPr.append(pPr.makeelement(qn("a:buAutoNum"), {"type": "arabicPeriod"}))
        elif kind == "plain":
            pPr.set("marL", "0")
            pPr.set("indent", "0")
            pPr.append(pPr.makeelement(qn("a:buNone"), {}))
        captured = []
        for text, bold, italic, underline, is_link, address, color, sz, is_deleted in runs_data:
            for k, seg in enumerate(text.split("\n")):
                if k:
                    p.add_line_break()
                if not seg:
                    continue
                r = p.add_run()
                r.text = seg
                if is_link and address:
                    try:
                        r.hyperlink.address = address
                    except Exception:
                        pass
                if is_deleted:
                    r._r.get_or_add_rPr().set("strike", "sngStrike")
                captured.append((r, bold, italic, underline, is_link, color, sz))
        _style_pptx_body_paragraph(p, template_style, size=size)
        for r, bold, italic, underline, is_link, color, sz in captured:
            r.font.bold, r.font.italic, r.font.underline = bold, italic, underline
            if sz is not None and size is None:
                r.font.size = Pt(sz)
            if is_link:
                r.font.color.rgb = PptxRGBColor(0x05, 0x63, 0xC1)
            elif color:
                try:
                    r.font.color.rgb = PptxRGBColor.from_string(color)
                except Exception:
                    pass
        return [c[0] for c in captured]

    def _fill_table(s, table, left, top, width, height):
        src_rows = [list(row.cells) for row in table.rows]
        if not src_rows:
            return
        n_rows, n_cols = len(src_rows), max(len(r) for r in src_rows)
        gtable = s.shapes.add_table(n_rows, n_cols, left, top, width, max(height, int(PptxInches(0.4) * n_rows))).table
        merges = _find_docx_merges(src_rows, n_cols)
        skip = {(r, c) for (a, b, c2, d) in merges for r in range(a, c2 + 1) for c in range(b, d + 1) if (r, c) != (a, b)}
        cell_pt = Pt(18 if (n_rows <= 6 and n_cols <= 4) else 14 if (n_rows <= 10 and n_cols <= 6) else 12)
        for r_idx, row in enumerate(src_rows):
            for c_idx in range(n_cols):
                if (r_idx, c_idx) in skip or c_idx >= len(row):
                    continue
                cell = gtable.cell(r_idx, c_idx)
                tf = cell.text_frame
                tf.text = ""
                paras = [cp for cp in row[c_idx].paragraphs]
                for k, cp in enumerate(paras):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    for src_run, text, is_link, address, is_deleted in _iter_all_runs(cp):
                        b, i, u, color, sz = _effective_run_format(src_run)
                        for rr in _pptx_add_text(p, text):
                            rr.font.size = cell_pt
                            rr.font.bold, rr.font.italic = bool(b), bool(i)
                            if template_style.get("body_font"):
                                rr.font.name = template_style["body_font"]
                shade = _get_docx_cell_shading(row[c_idx])
                if shade:
                    try:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = PptxRGBColor.from_string(shade)
                    except Exception:
                        pass
        for a, b, c2, d in merges:
            try:
                gtable.cell(a, b).merge(gtable.cell(c2, d))
            except Exception:
                pass

    def _marked_build():
        groups, cur = [], None
        for b in blocks:
            mk = None if isinstance(b, DocxTable) else _docx_slide_mark(b)
            if mk is not None or cur is None:
                cur = {"cont": bool(mk and mk[1]), "items": []}
                groups.append(cur)
            cur["items"].append(b)
        prev_title = ""
        title_slide_layout = next((lo for lo in prs.slide_layouts
                                   if PP_PLACEHOLDER.SUBTITLE in [p.placeholder_format.type for p in lo.placeholders]), title_layout)
        # A layout with a title and two text columns side by side (PowerPoint's "Two Content").
        two_layout = next((lo for lo in prs.slide_layouts
                           if [p.placeholder_format.idx for p in lo.placeholders if p.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)][:2] == [1, 2]
                           and len([p for p in lo.placeholders if p.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)]) == 2), None)
        for g in groups:
            title_par, kind, sub_pars, body, tables, images, notes = None, None, [], [], [], [], []
            col2_at = None
            for b in g["items"]:
                if isinstance(b, DocxTable):
                    tables.append(b)
                    continue
                if col2_at is None and any((bm.get(qn("w:name")) or "").startswith("_dct_col") for bm in b._p.iter(qn("w:bookmarkStart"))):
                    col2_at = len(body)
                images += list(_iter_inline_images(b, doc))
                text = _full_paragraph_text(b)
                if not text.strip():
                    continue
                sname = (b.style.name or "").lower()
                if sname == "speaker notes":
                    notes.append(text.strip())
                    continue
                hm = re.match(r"heading (\d+)", sname)
                if title_par is None and not body and not sub_pars and (sname == "title" or hm):
                    title_par, kind = b, ("Title" if sname == "title" else f"Heading {hm.group(1)}")
                    continue
                if kind == "Title" and not body and sname == "subtitle":
                    sub_pars.append(b)
                    continue
                body.append(b)
            title_text = _full_paragraph_text(title_par).strip() if title_par is not None else ""   # 6.4: never repeated
            two_col = col2_at is not None and 0 < col2_at < len(body) and kind != "Title" and two_layout is not None
            s = prs.slides.add_slide(title_slide_layout if kind == "Title" else (two_layout if two_col else title_layout))
            if s.shapes.title is not None and title_text:
                s.shapes.title.text_frame.text = ""
                _pptx_add_text(s.shapes.title.text_frame.paragraphs[0], title_text)
            _style_pptx_slide(s, template_style)
            if s.shapes.title is not None and not title_text:
                s.shapes.title._element.getparent().remove(s.shapes.title._element)   # an untitled slide stays untitled
            _slide_tag(s, kind if (kind and not g["cont"]) else "")
            if two_col:
                cols = [body[:col2_at], body[col2_at:]]
                # Both columns at one size: shrunk only if the fuller column wouldn't fit.
                est = max(sum(max(1, -(-len(_full_paragraph_text(b)) // 34)) for b in col) for col in cols)
                size = Pt(max(12, int(20 * MAX_LINES_PER_SLIDE / est))) if est > MAX_LINES_PER_SLIDE else None
                for idx, col in zip((1, 2), cols):
                    ph = next((p for p in s.placeholders if p.placeholder_format.idx == idx), None)
                    if ph is None:
                        continue
                    tf = ph.text_frame
                    tf.text = ""
                    for k, b in enumerate(col):
                        pk, lvl = _para_kind(b)
                        _write_runs(tf.paragraphs[0] if k == 0 else tf.add_paragraph(), b, size=size, kind=pk, level=lvl)
                body = []
            if kind == "Title" and images:
                # Pictures on a title slide sit beside the title, not over it.
                sw, sh = prs.slide_width, prs.slide_height
                for ph in s.placeholders:
                    if ph.placeholder_format.type in (PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.SUBTITLE):
                        top, height = ph.top, ph.height          # inherited from the layout — kept
                        ph.left, ph.top, ph.width, ph.height = PptxInches(1.0), top, int(sw * 0.47), height
                col_l, col_w = int(sw * 0.56), int(sw * 0.39)
                each = int((sh - PptxInches(1.2)) / len(images))
                for k, img in enumerate(images):
                    px = _picture_size(img)
                    if px:
                        _add_scaled_picture(s, img, px, (col_l, PptxInches(0.6) + k * each, col_w, each))
                images = []
            if kind == "Title":
                sub_ph = next((p for p in s.placeholders if p.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
                lines = sub_pars + body
                if sub_ph is not None:
                    body = []
                    if lines:
                        tf = sub_ph.text_frame
                        tf.text = ""
                        for k, b in enumerate(lines):
                            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                            runs = _write_runs(p, b, size=Pt(24 if len(lines) <= 2 else 16))
                            if (b.style.name or "") != "Subtitle":
                                _pptx_mark_runs(runs, "style=" + (b.style.name or "Normal"))
                    else:
                        sub_ph._element.getparent().remove(sub_ph._element)
            body_ph = next((ph for ph in s.placeholders if ph.placeholder_format.idx == 1 and ph.placeholder_format.type != PP_PLACEHOLDER.SUBTITLE), None)
            if body_ph is not None:
                L, T, W, H = body_ph.left, body_ph.top, body_ph.width, body_ph.height
            else:
                L, T = PptxInches(0.6), PptxInches(1.7) if title_text else PptxInches(0.6)
                W, H = prs.slide_width - PptxInches(1.2), prs.slide_height - T - PptxInches(0.6)
            text_w = int(W * 0.58) if images and (body or tables) else W
            text_h = 0
            if body:
                if body_ph is None:
                    body_ph = s.shapes.add_textbox(L, T, text_w, H)
                tf = body_ph.text_frame
                tf.word_wrap = True
                tf.text = ""
                est = sum(_estimate_line_count(_full_paragraph_text(b)) for b in body) * (W / max(text_w, 1))
                size = Pt(max(12, int(20 * MAX_LINES_PER_SLIDE / est))) if est > MAX_LINES_PER_SLIDE else None
                for k, b in enumerate(body):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    sname = (b.style.name or "").lower()
                    hm = re.match(r"heading (\d+)", sname)
                    if hm:
                        runs = _write_runs(p, b, size=size)
                        for r in runs:
                            r.font.bold = True
                        _pptx_mark_runs(runs, f"h{hm.group(1)}")
                    else:
                        pk, lvl = _para_kind(b)
                        _write_runs(p, b, size=size, kind=pk, level=lvl)
                text_h = H if not tables else min(int(H * 0.55), int(PptxInches(0.42) * est + PptxInches(0.3)))
                body_ph.left, body_ph.top, body_ph.width, body_ph.height = L, T, text_w, text_h
            elif body_ph is not None and not two_col:
                body_ph._element.getparent().remove(body_ph._element)
            if tables:
                top = T + text_h
                each = max(int((T + H - top) / len(tables)), int(PptxInches(0.8)))
                for k, tb in enumerate(tables):
                    _fill_table(s, tb, L, top + k * each, text_w, each)
            if images:
                gap = int(W * 0.04)
                iL, iW = (L + text_w + gap, W - text_w - gap) if (body or tables) else (L, W)
                each = int(H / len(images))
                for k, img in enumerate(images):
                    px = _picture_size(img)
                    if px:
                        _add_scaled_picture(s, img, px, (iL, T + k * each, iW, each))
            if notes:
                s.notes_slide.notes_text_frame.text = "\n".join(notes)
            prev_title = title_text

    marked = any(_docx_slide_mark(b) for b in blocks if not isinstance(b, DocxTable))
    if marked:
        _marked_build()

    for block_idx, block in enumerate([] if marked else blocks):
        if block_idx in skip_blocks:
            continue
        if isinstance(block, DocxTable):
            n_before = len(prs.slides)
            if pending_table_title:
                state["shown"] = pending_table_title     # the heading's slide is the table's
            add_table_slide(block, carried_title=pending_table_title or _once(state["section_title"]), own=bool(pending_table_title))
            if pending_table_title and len(prs.slides) > n_before:
                _slide_tag(prs.slides[n_before], pending_table_tag)     # its first slide (a long table has more)
            pending_table_title = None
            continue
        pending_table_title = None
        para = block
        own_caption = False
        if image_count < MAX_IMAGES:
            imgs = list(_iter_inline_images(para, doc))
            caption = None
            if PLAIN and imgs:
                caption, own_caption = _caption_for(block_idx)
            for k, img_bytes in enumerate(imgs):
                if image_count >= MAX_IMAGES:
                    break
                add_image_slide(img_bytes, _nearby_text(block_idx), caption if k == len(imgs) - 1 else None)
                image_count += 1
        if shape_count < MAX_SHAPES:
            for mso_shape, fill_hex, shape_text, w_emu, h_emu in _iter_docx_shapes(para):
                if shape_count >= MAX_SHAPES:
                    break
                add_shape_slide(mso_shape, fill_hex, shape_text, w_emu, h_emu)
                shape_count += 1
        for tb_para in _iter_textbox_paragraphs(para):
            tb_text = _full_paragraph_text(tb_para).strip()
            if tb_text:
                add_bullet(tb_para, level=0)
        for chart_title, chart_cats, chart_series, chart_type in _iter_docx_charts(para, doc):
            add_chart_slide(chart_title, chart_cats, chart_series, chart_type)
        if own_caption:
            continue            # its words are the picture's caption, already under it
        text = _full_paragraph_text(para).strip()
        if not text or _is_handout_artefact(text):
            continue
        para_style_name = (para.style.name or "").lower()
        heading_match = re.match(r"heading (\d+)", para_style_name)
        # Heading 1 and Heading 2 both start a new slide — matching how
        # most outline-based DOCX->PPTX tools split a document, and how a
        # reader would expect a document's own structure to map onto
        # slide boundaries. Heading 3+ stays as a bolded subheading within
        # the current slide rather than fragmenting into ever-thinner
        # slides for what's usually meant to be one cohesive topic.
        if para_style_name == "title" or (heading_match and int(heading_match.group(1)) <= 2):
            state["section_title"] = text
            state["shown"] = None                        # a new part: its heading is not on a slide yet
            state["num"].clear()
            if para_style_name == "title" and len(prs.slides) == 0 and _make_title_slide(text, block_idx):
                continue
            next_block = blocks[block_idx + 1] if block_idx + 1 < len(blocks) else None
            heading_tag = "Title" if para_style_name == "title" else f"Heading {heading_match.group(1)}"
            if isinstance(next_block, DocxTable):
                pending_table_tag = heading_tag
                # This heading has nothing else to show but a table right
                # after it — deferring the slide entirely (rather than
                # creating one now and a second, unlabeled one for the
                # table) means the table gets exactly one properly
                # titled slide instead of two confusing ones.
                pending_table_title = text
            else:
                new_slide(text)
                _slide_tag(state["slide"], heading_tag)
        elif heading_match:
            add_subheading(text, int(heading_match.group(1)))
        else:
            direct_list_info = _get_paragraph_direct_list_info(para, numbering_formats)
            if direct_list_info is not None:
                level, numbered = direct_list_info
                m_lvl = re.search(r"list (?:bullet|number|continue)\s*(\d+)", para_style_name)
                if m_lvl:
                    level = max(level, int(m_lvl.group(1)) - 1)   # "List Bullet 2" sits one level in
                level = max(0, min(level, 4))
            else:
                level = 0
                numbered = False
                if "list" in para_style_name:
                    m = re.search(r"(\d+)", para_style_name)
                    if m:
                        level = max(0, min(int(m.group(1)) - 1, 4))
                    numbered = "number" in para_style_name
            plain = direct_list_info is None and "list" not in para_style_name
            add_bullet(para, level=level, numbered=numbered, plain=plain)

    # Only needed as a last-resort guarantee that the presentation has at
    # least one slide (e.g. a source document that was nothing but a
    # single image) — if the document already produced real slides and
    # simply ended on a table/chart/image, state["slide"] being None just
    # means nothing followed it, not that a slide is missing. Creating one
    # anyway produced a pointless empty trailing slide a user would have
    # to notice and delete themselves.
    if state["slide"] is None and len(prs.slides) == 0:
        new_slide("")

    footnotes = _get_docx_footnotes(doc)
    if footnotes and PLAIN:
        state["slide"], state["section_title"] = None, None
        new_slide("")                            # 6.4: no "Footnotes" over them: the document has no such word
        for i, note in enumerate(footnotes, 1):
            _plain_place([(f"{i}. {note}", False, False, False, False, None, None, None, False)], 0, "plain", None)
        footnotes = []
    if footnotes:
        new_slide("")
        for i, note in enumerate(footnotes, 1):
            add_bullet_text = f"{i}. {note}"
            body_tf = state["body_tf"]
            p = body_tf.paragraphs[0] if state["bullet_count"] == 0 else body_tf.add_paragraph()
            p.text = add_bullet_text
            _style_pptx_body_paragraph(p, template_style)
            state["bullet_count"] += 1

    endnotes = _get_docx_endnotes(doc)
    if endnotes and PLAIN:
        state["slide"], state["section_title"] = None, None
        new_slide("")
        for i, note in enumerate(endnotes, 1):
            _plain_place([(f"{i}. {note}", False, False, False, False, None, None, None, False)], 0, "plain", None)
        endnotes = []
    if endnotes:
        new_slide("")
        for i, note in enumerate(endnotes, 1):
            body_tf = state["body_tf"]
            p = body_tf.paragraphs[0] if state["bullet_count"] == 0 else body_tf.add_paragraph()
            p.text = f"{i}. {note}"
            _style_pptx_body_paragraph(p, template_style)
            state["bullet_count"] += 1

    # Review comments are notes about the document, not part of it — they
    # aren't put on a slide. The page header/footer lines become the slides'
    # footer (where they belong on slides), not a slide of their own.
    header_footer = _get_docx_header_footer_text(doc)
    if header_footer:
        footer_text = "\n".join(header_footer)
        for s in prs.slides:
            _pptx_set_footer(s, footer_text)

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "converted.pptx")
    prs.save(out_path)
    return out_path


# --------------------------------------------------------------- PPTX -> DOCX
def _extract_pdf_page_links(page):
    """Returns a list of (exact_text, url) for each real hyperlink on a PDF
    page. pypdf's link annotations give a URL and an on-page rectangle but
    no text of their own — this uses extract_text()'s visitor_text
    callback to get the actual position of every rendered text fragment,
    then matches each link's rectangle against fragments that fall inside
    it, so the resulting text is the real clickable words rather than a
    guess made after the text has been reflowed into paragraphs."""
    fragments = []

    def visitor(text, cm, tm, font_dict, font_size):
        if text.strip():
            fragments.append((text, tm[4], tm[5]))

    try:
        page.extract_text(visitor_text=visitor)
    except Exception:
        return []

    try:
        annotations = page.get("/Annots") or []
    except Exception:
        return []

    links = []
    for a in annotations:
        try:
            obj = a.get_object()
            if obj.get("/Subtype") != "/Link":
                continue
            action = obj.get("/A")
            url = action.get("/URI") if action else None
            rect = obj.get("/Rect")
            if not url or not rect:
                continue
            x0, y0, x1, y1 = (float(v) for v in rect)
            matched = [t for t, x, y in fragments if x0 <= x <= x1 and y0 - 1 <= y <= y1 + 1]
            text = "".join(matched).strip()
            if text:
                links.append((text, url))
        except Exception:
            continue
    return links


def _add_docx_paragraph_with_links(doc, text, page_links, style=None):
    """Adds a paragraph, converting any substring that exactly matches a
    known link's real text into an actual hyperlink instead of plain text.
    Returns (paragraph, used_links) — used_links is the subset of
    page_links actually placed inline, so the caller can tell exactly
    which links still need to fall back to a plain URL list.

    A link's text that appears more than once in the paragraph is
    deliberately skipped rather than guessed at: with only a single exact
    string match to go on, there's no reliable way to tell which
    occurrence is the real link and which is a coincidentally identical
    word — e.g. a paragraph that says '...here appears first as plain
    text, but the second here is a real link' would otherwise confidently
    hyperlink the *wrong* word. Falling back to listing the link's URL
    separately is honest; guessing the first occurrence is not."""
    matches = []
    for link_text, url in page_links:
        if text.count(link_text) != 1:
            continue  # ambiguous or absent — leave for the caller's fallback list
        idx = text.find(link_text)
        matches.append((idx, idx + len(link_text), url, link_text))
    if not matches:
        p = doc.add_paragraph(text, style=style) if style else doc.add_paragraph(text)
        return p, []
    matches.sort(key=lambda m: m[0])
    accepted = []
    last_end = -1
    for start, end, url, link_text in matches:
        if start >= last_end:  # drop any overlap defensively, keep the leftmost match
            accepted.append((start, end, url, link_text))
            last_end = end
    # used_links reflects what was actually accepted after overlap
    # resolution — a match dropped here for overlapping an earlier one
    # never actually appears in the paragraph, so it must stay eligible
    # for the caller's fallback list rather than being marked as handled.
    used_links = [(link_text, url) for start, end, url, link_text in accepted]
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    pos = 0
    for start, end, url, link_text in accepted:
        if start > pos:
            p.add_run(text[pos:start])
        _add_docx_hyperlink(p, url, text[start:end])
        pos = end
    if pos < len(text):
        p.add_run(text[pos:])
    return p, used_links


def _add_docx_toc_field(doc, heading_texts):
    """Inserts a real Word TOC field (not a manually-typed list) right
    where called, built from headings the document already has — a
    genuinely clickable, navigable table of contents rather than plain
    text. The field's cached display text is pre-populated with the
    actual heading names (one per line) rather than a generic "please
    update this field" placeholder, confirmed directly: without this,
    the document shows that placeholder message until a field refresh
    happens, which many readers never trigger. It becomes a fully
    page-numbered, dot-leadered TOC automatically the first time it's
    opened in real Word, since the document is also marked to refresh
    fields on open — but reads correctly even for a reader who never
    triggers that refresh."""
    paragraph = doc.add_paragraph()
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = 'TOC \\o "1-3" \\h \\z \\u'
    fld_separate = OxmlElement("w:fldChar")
    fld_separate.set(qn("w:fldCharType"), "separate")
    run._r.append(fld_begin)
    run._r.append(instr_text)
    run._r.append(fld_separate)

    cached_run = OxmlElement("w:r")
    for i, text in enumerate(heading_texts):
        if i > 0:
            cached_run.append(OxmlElement("w:br"))
        t_el = OxmlElement("w:t")
        t_el.set(qn("xml:space"), "preserve")
        t_el.text = text
        cached_run.append(t_el)
    paragraph._p.append(cached_run)

    end_run = paragraph.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    end_run._r.append(fld_end)

    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    # <w:updateFields> has a specific required position in CT_Settings'
    # schema sequence — confirmed directly against the OOXML schema
    # after an initial attempt (just appending it) failed validation:
    # it must come immediately before <w:compat>, not at the end of the
    # element, or Word/validators reject the whole settings part as
    # out of sequence.
    compat_el = doc.settings.element.find(qn("w:compat"))
    if compat_el is not None:
        compat_el.addprevious(update_fields)
    else:
        doc.settings.element.append(update_fields)
    return paragraph


# The CT_PPrBase sequence (the subset relevant to elements this file ever
# inserts into a paragraph's pPr) — used to insert a new pPr child at the
# position the OOXML schema actually requires relative to whatever's
# already there, rather than assuming pPr is empty and simply appending.
# Confirmed necessary directly: paragraph_format.space_before (called
# before the callout styling below) already creates a <w:spacing>
# element, and appending pBdr/shd after it put them out of the required
# order, which real validation caught.
_PPR_CHILD_ORDER = [
    "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl",
    "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens",
    "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN",
    "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing",
    "mirrorIndents", "suppressOverlap", "jc", "textDirection", "textAlignment",
    "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange",
]


def _insert_pPr_child_in_order(pPr, new_el):
    """Inserts new_el into a <w:pPr> at the position CT_PPrBase's schema
    sequence requires relative to whatever children are already
    present, rather than assuming pPr is empty and just appending —
    appending blindly is only safe when nothing else has touched this
    paragraph's formatting yet, which isn't a safe assumption in
    general (space_before, alignment, indentation can all have been set
    first)."""
    new_local = new_el.tag.split("}")[-1]
    new_idx = _PPR_CHILD_ORDER.index(new_local) if new_local in _PPR_CHILD_ORDER else len(_PPR_CHILD_ORDER)
    for child in pPr:
        child_local = child.tag.split("}")[-1]
        child_idx = _PPR_CHILD_ORDER.index(child_local) if child_local in _PPR_CHILD_ORDER else len(_PPR_CHILD_ORDER)
        if child_idx > new_idx:
            child.addprevious(new_el)
            return
    pPr.append(new_el)


def _add_docx_callout_style(paragraph, fill_hex="F2F2F2", border_hex="808080"):
    """Gives a paragraph a shaded background and a colored left border —
    the "callout box" treatment modern documentation tools (Notion,
    GitHub's markdown admonitions) use to visually separate an aside
    from the main flow of text, applied here to speaker notes so they
    read as a distinct annotation rather than blending into the body
    content as more small italic text would."""
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:space"), "4")
    left.set(qn("w:color"), border_hex)
    pBdr.append(left)
    _insert_pPr_child_in_order(pPr, pBdr)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    _insert_pPr_child_in_order(pPr, shd)
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "200")
    _insert_pPr_child_in_order(pPr, ind)


def _add_docx_hyperlink(paragraph, url, text, bold=False, italic=False, underline=True):
    """python-docx has no high-level API for creating a hyperlink — this is
    the standard recipe: register the external relationship, then build the
    <w:hyperlink> element by hand with a run inside it styled to look like a
    normal link (blue, underlined) unless told otherwise."""
    part = paragraph.part
    r_id = part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    run_el = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    if underline:
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rpr.append(u)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    rpr.append(color)
    run_el.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    run_el.append(t)
    hyperlink.append(run_el)
    paragraph._p.append(hyperlink)


_SMARTART_URI = "http://schemas.microsoft.com/office/drawing/2010/diagram"
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _iter_smartart_fallback_text(slide):
    """Yields (found_smartart, text) — found_smartart is True for every
    qualifying SmartArt AlternateContent block encountered, independent of
    whether text came out of it, so a diagram whose fallback shapes happen
    to carry no text still isn't silently indistinguishable from a slide
    with no diagram at all. python-pptx's own shape iterator (slide.shapes,
    and _iter_flat_shapes built on it) silently skips anything wrapped in
    <mc:AlternateContent> — confirmed directly rather than assumed — so a
    SmartArt diagram (which real PowerPoint files wrap this way for
    backward compatibility) is completely invisible to normal shape
    iteration, not just unrecognized. The fallback content inside
    <mc:Fallback> is built from ordinary shapes approximating the
    diagram's own text, and reaching it means walking the slide's raw XML
    directly rather than relying on python-pptx's shape abstraction at
    all for this specific case."""
    sp_tree = slide.shapes._spTree
    for alt in sp_tree.findall(f".//{{{_MC_NS}}}AlternateContent"):
        choice = alt.find(f"{{{_MC_NS}}}Choice")
        if choice is None:
            continue
        graphic_data = choice.find(".//" + pptx_qn("a:graphicData"))
        if graphic_data is None or graphic_data.get("uri") != _SMARTART_URI:
            continue  # an AlternateContent block for something unrelated to SmartArt
        yield (True, None)
        fallback = alt.find(f"{{{_MC_NS}}}Fallback")
        if fallback is None:
            continue
        for sp in fallback.findall(".//" + pptx_qn("p:sp")):
            for para in sp.findall(".//" + pptx_qn("a:p")):
                text = _sanitize_xml_text("".join(t.text or "" for t in para.findall(".//" + pptx_qn("a:t"))).strip())
                if text:
                    yield (False, text)


def _iter_flat_shapes(shapes):
    """Yields every shape in a slide's shape collection, recursing into any
    GROUP shape's own .shapes. A grouped shape (very common — logos paired
    with captions, multi-element diagrams) is otherwise a single opaque
    'GROUP' entry with no text frame, table, or chart of its own, so a plain
    top-level loop silently sees nothing inside it at all."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_flat_shapes(shape.shapes)
        else:
            yield shape


def _docx_divider(doc):
    """A thin grey line between items — structure without any words."""
    p = doc.add_paragraph()
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "BFBFBF")):
        bottom.set(qn(k), v)
    borders.append(bottom)
    p_pr.append(borders)
    return p


def _handout_title(prs, slides):
    """The handout's title comes from the deck itself: its title slide, with
    that slide's subtitle (course, date, presenter) underneath — else the
    file's own title property. It used to always be the words "Slide
    Handout". Returns (title, subtitle, whether slide 1 is fully used up by
    this, so it can be left out of the body instead of repeated there)."""
    if slides:
        first = slides[0]
        kinds = {ph.placeholder_format.type for ph in first.placeholders}
        t = first.shapes.title
        ttext = t.text_frame.text.strip() if (t is not None and t.has_text_frame) else ""
        if ttext and (PP_PLACEHOLDER.CENTER_TITLE in kinds or PP_PLACEHOLDER.SUBTITLE in kinds):
            sub = next((ph for ph in first.placeholders if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
            stext = sub.text_frame.text.strip() if (sub is not None and sub.has_text_frame) else ""
            used = {id(t._element)} | ({id(sub._element)} if sub is not None else set())
            other = [sh for sh in first.shapes if id(sh._element) not in used and
                     (getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()
                      or sh.shape_type in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.TABLE, MSO_SHAPE_TYPE.CHART))]
            has_notes = first.has_notes_slide and first.notes_slide.notes_text_frame.text.strip()
            return (_sanitize_xml_text(ttext), _sanitize_xml_text(stext) or None,
                    not other and not has_notes)
    core = (prs.core_properties.title or "").strip()
    return (_sanitize_xml_text(core) if core else None), None, False


# ---------------------------------------------------------------- invisible structure markers
# Converting there and back must give back the original, so where a format
# can't express something (where one slide ends inside a Word handout, which
# heading level a slide title came from), it's noted invisibly — a hidden
# bookmark, a slide's internal name, a run's link-target name — never as
# words or labels anyone sees.
_DCT_SLIDE_RE = re.compile(r"^_dct_s(\d+)(c?)$")


def _docx_bookmark(paragraph, name, bid):
    """A zero-length bookmark (Word hides names starting "_")."""
    p = paragraph._p
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bid))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bid))
    pPr = p.find(qn("w:pPr"))
    idx = list(p).index(pPr) + 1 if pPr is not None else 0
    p.insert(idx, start)
    p.insert(idx + 1, end)


def _docx_slide_mark(paragraph):
    """(slide number, continues the previous slide's title) where a handout
    paragraph begins a slide's part of the document, else None."""
    for bm in paragraph._p.iter(qn("w:bookmarkStart")):
        m = _DCT_SLIDE_RE.match(bm.get(qn("w:name")) or "")
        if m:
            return int(m.group(1)), bool(m.group(2))
    return None


def _pptx_add_text(p, text):
    """Text into a slide paragraph, each "\\n" a real line break."""
    runs = []
    for k, seg in enumerate(str(text).split("\n")):
        if k:
            p.add_line_break()
        if seg:
            r = p.add_run()
            r.text = seg
            runs.append(r)
    return runs


def _slide_tag(slide, tag):
    """An invisible note on a slide (its internal name), e.g. "Heading 2"."""
    if tag:
        slide._element.cSld.set("name", tag)


def _slide_tag_of(slide):
    return slide._element.cSld.get("name") or ""


def _pptx_mark_runs(runs, tag):
    """An invisible note on a slide paragraph (its runs' link-target name)."""
    for r in runs[:1]:
        r._r.get_or_add_rPr().set("bmk", "dct:" + tag)


def _pptx_para_mark(para):
    for r in para._p.findall(qn("a:r")):
        rPr = r.find(qn("a:rPr"))
        if rPr is not None and (rPr.get("bmk") or "").startswith("dct:"):
            return rPr.get("bmk")[4:]
    return ""


def _docx_first_row_bold(src_rows):
    """Does the table's style make its first row bold (Word's built-in table styles do, where "Header Row" is ticked)?"""
    try:
        tr = src_rows[0][0]._tc.getparent()
        tbl = tr.getparent()
        if tbl.find(qn("w:tr")) is not tr:
            return False
        tblPr = tbl.find(qn("w:tblPr"))
        look = tblPr.find(qn("w:tblLook")) if tblPr is not None else None
        on = True
        if look is not None:
            v = look.get(qn("w:firstRow"))
            if v is not None:
                on = v not in ("0", "false", "off")
            elif look.get(qn("w:val")):
                on = bool(int(look.get(qn("w:val")), 16) & 0x0020)
        sid = tblPr.find(qn("w:tblStyle")).get(qn("w:val")) if tblPr is not None and tblPr.find(qn("w:tblStyle")) is not None else None
        if not on or not sid:
            return False
        st_el = src_rows[0][0].part.styles.element
        for st in st_el.findall(qn("w:style")):
            if st.get(qn("w:styleId")) != sid:
                continue
            for tsp in st.findall(qn("w:tblStylePr")):
                if tsp.get(qn("w:type")) == "firstRow":
                    b = tsp.find(qn("w:rPr") + "/" + qn("w:b"))
                    return b is not None and (b.get(qn("w:val")) or "true") not in ("0", "false", "off")
        return False
    except Exception:
        return False


def _docx_cell_bold(cell, row_bold=False):
    """Is the cell's text bold in Word: each run's own bold, else its paragraph style's, else the table style's first
    row (row_bold). A cell with no words is not."""
    seen = False
    for p in cell.paragraphs:
        try:
            pst = p.style.font.bold if p.style is not None else None
        except Exception:
            pst = None
        for r in p.runs:
            if not (r.text or "").strip():
                continue
            seen = True
            b = r.bold
            if b is None:
                b = pst
            if b is None:
                b = row_bold
            if not b:
                return False
    return seen


def _docx_row_repeats(src_rows):
    """Does the Word table repeat its first row at the top of each page ("Repeat as header row")? Then its slides
    do too; otherwise the first row stands once, as on paper."""
    try:
        tr = src_rows[0][0]._tc.getparent()
        trPr = tr.find(qn("w:trPr"))
        h = trPr.find(qn("w:tblHeader")) if trPr is not None else None
        return h is not None and (h.get(qn("w:val")) or "true") not in ("0", "false", "off")
    except Exception:
        return False


def _docx_table_caption(table):
    """A Word table's title (its alt text) — where a spreadsheet tab's name rides along."""
    tblPr = table._tbl.tblPr
    cap = tblPr.find(qn("w:tblCaption")) if tblPr is not None else None
    return (cap.get(qn("w:val")) or "").strip() if cap is not None else ""


def _docx_set_table_caption(table, text):
    tblPr = table._tbl.tblPr
    for old in tblPr.findall(qn("w:tblCaption")):
        tblPr.remove(old)
    cap = OxmlElement("w:tblCaption")
    cap.set(qn("w:val"), str(text)[:200])
    tblPr.append(cap)


def _notes_style(doc):
    """The handout's style for speaker notes — so converting back puts them
    back into the slide's notes instead of onto the slide."""
    try:
        return doc.styles["Speaker Notes"]
    except KeyError:
        st = doc.styles.add_style("Speaker Notes", WD_STYLE_TYPE.PARAGRAPH)
        st.base_style = doc.styles["Normal"]
        st.font.italic = True
        st.font.size = DocxPt(10)
        st.font.color.rgb = DocxRGBColor(0x59, 0x59, 0x59)
        st.paragraph_format.left_indent = DocxInches(0.3)
        st.paragraph_format.space_before = DocxPt(6)
        return st


def _pptx_inherited_bullet(shape, level):
    """Whether a slide paragraph with no bullet setting of its own shows one:
    looked up through its layout placeholder, the master placeholder and the
    master's body text style."""
    try:
        if not shape.is_placeholder:
            return False
        ph_type = shape.placeholder_format.type
        if ph_type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.SUBTITLE,
                       PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE):
            return False
        lvl = f"a:lvl{min(level, 8) + 1}pPr"
        chain = []
        try:
            lp = shape.part.slide_layout.placeholders.get(idx=shape.placeholder_format.idx)
            if lp is not None:
                chain.append(lp._element)
        except Exception:
            pass
        master = shape.part.slide_layout.slide_master
        for mp in master.placeholders:
            if mp.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT):
                chain.append(mp._element)
                break
        for el in chain:
            for pPr in el.iter(qn(lvl)):
                if pPr.find(qn("a:buNone")) is not None:
                    return False
                if pPr.find(qn("a:buChar")) is not None or pPr.find(qn("a:buAutoNum")) is not None or pPr.find(qn("a:buBlip")) is not None:
                    return True
        body_style = master._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}bodyStyle")
        if body_style is not None:
            pPr = body_style.find(qn(lvl))
            if pPr is not None:
                if pPr.find(qn("a:buNone")) is not None:
                    return False
                if pPr.find(qn("a:buChar")) is not None or pPr.find(qn("a:buAutoNum")) is not None:
                    return True
        return ph_type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)
    except Exception:
        return False


def _pptx_para_kind(shape, para):
    """'number', 'bullet' or 'plain' — exactly how the paragraph shows on the slide."""
    pPr = para._p.find(qn("a:pPr"))
    if pPr is not None:
        if pPr.find(qn("a:buAutoNum")) is not None:
            return "number"
        if pPr.find(qn("a:buNone")) is not None:
            return "plain"
        if pPr.find(qn("a:buChar")) is not None or pPr.find(qn("a:buBlip")) is not None:
            return "bullet"
    return "bullet" if _pptx_inherited_bullet(shape, para.level or 0) else "plain"


def _docx_copy_pptx_runs(doc_p, para):
    """A slide paragraph's words into a Word paragraph: its runs (emphasis,
    colour, size, links), fields and line breaks, in order."""
    from pptx.text.text import _Run as _PptxRun
    for child in para._p:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "br":
            doc_p.add_run().add_break()
            continue
        if tag not in ("r", "fld"):
            continue
        text = _sanitize_xml_text("".join(t.text or "" for t in child.iter(qn("a:t"))))
        if not text:
            continue
        if tag == "fld":
            doc_p.add_run(text)
            continue
        run = _PptxRun(child, para)
        address = None
        try:
            address = run.hyperlink.address
        except Exception:
            pass
        if address:
            _add_docx_hyperlink(doc_p, address, text, bold=bool(run.font.bold), italic=bool(run.font.italic))
            continue
        r = doc_p.add_run(text)
        if run.font.bold:
            r.bold = True
        if run.font.italic:
            r.italic = True
        if run.font.underline:
            r.underline = True
        hex_color = _safe_hex_color(run.font.color)
        if hex_color:
            try:
                r.font.color.rgb = DocxRGBColor.from_string(hex_color)
            except Exception:
                pass
        if run.font.size is not None:
            r.font.size = DocxPt(run.font.size.pt)


def _docx_text_of_pptx(text_frame):
    """A text frame's words with its line breaks (python-pptx gives them as \\v)."""
    return "\n".join(_sanitize_xml_text(p.text.replace("\x0b", "\n").replace("\v", "\n")).strip("\n") for p in text_frame.paragraphs).strip()


def _pptx_to_docx_same(src_path, out_dir):
    """6.4: slides -> a Word file whose pages look like the slides (the owner, 19 Nov 2026: "the word pdf feature, it's
    validity was very low please raise it to the best it can be. Do same to other tools"; "never add anything I mean
    anything at all to converted files"). The slides are drawn as LibreOffice draws them (PowerPoint to PDF), and that
    is turned into Word by pdf2word.py: each slide a page of the slide's own shape, its colours and pictures behind
    its words, the words in their fonts, sizes and colours, and able to be changed. A slide's speaker notes, which are
    the person's words too, follow it on a page of their own."""
    notes = {}
    try:
        prs = _safe_load(Presentation, src_path)
        for i, slide in enumerate(prs.slides):
            if slide.has_notes_slide:
                lines = [ln.strip() for ln in (slide.notes_slide.notes_text_frame.text or "").replace("\x0b", "\n").split("\n")]
                lines = [ln for ln in lines if ln]
                if lines:
                    notes[i] = lines
    except Exception:
        notes = {}
    import time as _time
    began = _time.time()
    work = os.path.join(out_dir, "_slides_pdf")
    os.makedirs(work, exist_ok=True)
    pdf = pptx_to_pdf(src_path, work)
    try:
        path, _info = _p2w_run(pdf, out_dir, notes=notes or None, used=_time.time() - began)
    except ConversionError as e:
        if str(e) == P2W_BUSY:
            raise
        # said of the slides, with the way on (a handout takes any number of slides: it is made from their words alone)
        many = "too long" in str(e) or "pages at a time" in str(e)
        raise ConversionError(("That is too many slides to turn into pages that look the same in one go. "
                               if many else "These slides could not be turned into pages that look the same. ")
                              + "Choose another Word document style (Clean, for example), then convert again.")
    return path


def pptx_to_docx(src_path, out_dir, style="clean"):
    """Slides → Handout. Everything on the slides, in reading order, and
    nothing that isn't: titles become headings, bullets stay bullets and plain
    text stays plain, line breaks and tables keep their shape, speaker notes
    go in their own style, and a deck's footer goes in the page footer. Each
    slide's start is marked with a hidden bookmark, so converting the handout
    back gives the same slides again.

    6.4: style "same" (what the app asks for unless the person chooses a handout) is not this handout but pages that
    look like the slides: see _pptx_to_docx_same."""
    if style == "same":
        return _pptx_to_docx_same(src_path, out_dir)
    prs = _safe_load(Presentation, src_path)
    doc = Document()
    zoom_el = doc.settings.element.find(qn("w:zoom"))
    if zoom_el is not None and zoom_el.get(qn("w:percent")) is None:
        zoom_el.set(qn("w:percent"), "100")
    deck_title = (prs.core_properties.title or "").strip()
    if deck_title:
        doc.core_properties.title = deck_title[:250]      # the file's own title property — never shown as text
    notes_style = _notes_style(doc)
    body = doc.element.body
    BULLETS = ["List Bullet", "List Bullet 2", "List Bullet 3"]
    NUMBERS = ["List Number", "List Number 2", "List Number 3"]
    FURNITURE = (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE)

    def kids():
        return [c for c in body if c.tag != qn("w:sectPr")]

    merged = {"slide": False}

    def add_text_paragraph(shape, para):
        if not (para.text or "").replace("\x0b", "").replace("\v", "").strip():
            return
        level = min(para.level or 0, 2)
        kind = _pptx_para_kind(shape, para)
        mark = _pptx_para_mark(para)
        if mark == "join":
            # the rest of a paragraph that was split over two slides: one paragraph again
            last = kids()[-1] if kids() else None
            if (last is not None and last.tag == qn("w:p") and last.find(".//" + qn("w:t")) is not None
                    and last.find(".//" + qn("w:drawing")) is None):
                prev = DocxParagraph(last, doc._body)
                if (prev.style.name or "") != notes_style.name:
                    prev.add_run(" ")
                    _docx_copy_pptx_runs(prev, para)
                    merged["slide"] = True
                    return
        style_name = None
        if mark.startswith("h") and mark[1:].isdigit():
            style_name = f"Heading {min(int(mark[1:]), 9)}"
        elif mark.startswith("style="):
            style_name = mark[6:]
        if style_name is None:
            style_name = (NUMBERS if kind == "number" else BULLETS)[level] if kind != "plain" else "Normal"
        try:
            p = doc.add_paragraph(style=style_name)
        except KeyError:
            p = doc.add_paragraph()
        if kind == "plain" and level and style_name == "Normal":
            p.paragraph_format.left_indent = DocxInches(0.3 * level)
        docx_align = _pptx_align_to_docx(para.alignment)
        if docx_align is not None:
            p.alignment = docx_align
        _docx_copy_pptx_runs(p, para)

    def add_table(shape):
        src_rows = [list(row.cells) for row in shape.table.rows]
        if not src_rows:
            return
        if (shape.name or "") in (_PPTX_TABLE_CONT, _PPTX_TABLE_CONT_OLD) and kids() and kids()[-1].tag == qn("w:tbl"):
            # the rest of a table carried over from the slide before (its first row repeated there)
            word_table = DocxTable(kids()[-1], doc)
            n_cols = len(word_table.columns)
            for row in src_rows[1:]:
                cells = word_table.add_row().cells
                for c_idx, src_cell in enumerate(row[:n_cols]):
                    if src_cell.is_spanned and not src_cell.is_merge_origin:
                        continue
                    for k, para in enumerate(src_cell.text_frame.paragraphs):
                        p = cells[c_idx].paragraphs[0] if k == 0 else cells[c_idx].add_paragraph()
                        _docx_copy_pptx_runs(p, para)
            merged["slide"] = True
            return
        n_rows, n_cols = len(src_rows), max(len(r) for r in src_rows)
        word_table = doc.add_table(rows=n_rows, cols=n_cols)
        word_table.style = "Table Grid"
        spans = []
        for r_idx, row in enumerate(src_rows):
            for c_idx in range(n_cols):
                src_cell = row[c_idx] if c_idx < len(row) else None
                if src_cell is None or (src_cell.is_spanned and not src_cell.is_merge_origin):
                    continue
                cell = word_table.cell(r_idx, c_idx)
                first = True
                for para in src_cell.text_frame.paragraphs:
                    p = cell.paragraphs[0] if first else cell.add_paragraph()
                    first = False
                    _docx_copy_pptx_runs(p, para)
                try:
                    if src_cell.fill.type == MSO_FILL_TYPE.SOLID:
                        hex_color = _safe_hex_color(src_cell.fill.fore_color)
                        if hex_color:
                            _set_docx_cell_shading(cell, hex_color)
                except Exception:
                    pass
                if src_cell.is_merge_origin and (src_cell.span_height > 1 or src_cell.span_width > 1):
                    spans.append((r_idx, c_idx, r_idx + src_cell.span_height - 1, c_idx + src_cell.span_width - 1))
        for a, b, c, d in spans:
            try:
                word_table.cell(a, b).merge(word_table.cell(c, d))
            except Exception:
                pass

    def add_chart(shape):
        try:
            chart = shape.chart
            plot = chart.plots[0]
            categories = [_sanitize_xml_text(str(cat)) for cat in plot.categories]
            series_list = list(plot.series)
        except Exception:
            return
        if not series_list:
            return
        try:
            if chart.has_title:
                t = _sanitize_xml_text(chart.chart_title.text_frame.text.strip())
                if t:
                    doc.add_paragraph(t)          # the chart's own title, as shown on the slide
        except Exception:
            pass
        chart_table = doc.add_table(rows=len(categories) + 1, cols=len(series_list) + 1)
        chart_table.style = "Table Grid"
        for s_idx, series in enumerate(series_list, 1):
            chart_table.cell(0, s_idx).text = _sanitize_xml_text(series.name or "")
        for cat_idx, cat_name in enumerate(categories, 1):
            chart_table.cell(cat_idx, 0).text = cat_name
            for s_idx, series in enumerate(series_list, 1):
                values = list(series.values)
                val = values[cat_idx - 1] if cat_idx - 1 < len(values) else None
                chart_table.cell(cat_idx, s_idx).text = _format_cell_value(val)

    slides = list(prs.slides)
    footers = []
    prev_title = None
    for n, slide in enumerate(slides, 1):
        start = len(kids())
        title_shape = slide.shapes.title
        title = _docx_text_of_pptx(title_shape.text_frame) if (title_shape is not None and title_shape.has_text_frame) else ""
        kinds = {ph.placeholder_format.type for ph in slide.placeholders}
        is_title_slide = PP_PLACEHOLDER.CENTER_TITLE in kinds or PP_PLACEHOLDER.SUBTITLE in kinds
        tag = _slide_tag_of(slide)
        cont = bool(title) and not is_title_slide and title == prev_title
        subtitle_ph = next((ph for ph in slide.placeholders if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)

        if title and is_title_slide:
            p = doc.add_paragraph(style="Title")
            _docx_copy_pptx_runs(p, title_shape.text_frame.paragraphs[0])
            for para in title_shape.text_frame.paragraphs[1:]:
                p.add_run().add_break()
                _docx_copy_pptx_runs(p, para)
        elif title and not cont and tag != "Topic":
            m = re.match(r"Heading (\d)$", tag)
            level = int(m.group(1)) if m else 1
            p = doc.add_paragraph(style="Title" if tag == "Title" else f"Heading {level}")
            for k, para in enumerate(title_shape.text_frame.paragraphs):
                if k:
                    p.add_run().add_break()
                _docx_copy_pptx_runs(p, para)
        elif (not title or tag == "Topic") and not cont and n > 1:
            _docx_divider(doc)      # a title the slides added (R22) isn't one of the document's headings
        merged["slide"] = False

        shapes = []
        for shape in _iter_flat_shapes(slide.shapes):
            if title_shape is not None and shape._element is title_shape._element:
                continue
            if shape.is_placeholder and shape.placeholder_format.type in FURNITURE:
                if shape.placeholder_format.type == PP_PLACEHOLDER.FOOTER and shape.has_text_frame and shape.text_frame.text.strip():
                    footers.append(_docx_text_of_pptx(shape.text_frame))
                continue
            shapes.append(shape)
        # Reading order: top to bottom, then left to right (rows within a quarter inch).
        shapes.sort(key=lambda sh: (round((sh.top or 0) / 228600), sh.left or 0))
        if subtitle_ph is not None:
            shapes.sort(key=lambda sh: 0 if sh._element is subtitle_ph._element else 1)
        pictures = []
        body_columns = 0
        for shape in shapes:
            if (shape.is_placeholder and shape.has_text_frame and shape.text_frame.text.strip()
                    and shape.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)):
                body_columns += 1
                if body_columns == 2:
                    # The slide's second column: noted, so converting back gives two columns again.
                    col_start = len(kids())
                    for para in shape.text_frame.paragraphs:
                        add_text_paragraph(shape, para)
                    new_col = kids()[col_start:]
                    if new_col and new_col[0].tag == qn("w:p"):
                        _docx_bookmark(DocxParagraph(new_col[0], doc._body), f"_dct_col{n}", 19000 + n)
                    continue
            if shape.has_table:
                add_table(shape)
            elif getattr(shape, "has_chart", False):
                add_chart(shape)
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append(shape)
            elif shape.has_text_frame and shape.text_frame.text.strip():
                if subtitle_ph is not None and shape._element is subtitle_ph._element and is_title_slide:
                    for para in shape.text_frame.paragraphs:
                        if para.text.strip():
                            mark = _pptx_para_mark(para)
                            st = mark[6:] if mark.startswith("style=") else "Subtitle"
                            try:
                                p = doc.add_paragraph(style=st)
                            except KeyError:
                                p = doc.add_paragraph(style="Subtitle")
                            _docx_copy_pptx_runs(p, para)
                    continue
                for para in shape.text_frame.paragraphs:
                    add_text_paragraph(shape, para)
        for _found, text in _iter_smartart_fallback_text(slide):
            if text:
                doc.add_paragraph(_sanitize_xml_text(text), style="List Bullet")
        # Pictures after the words, so converting back sets each beside its text.
        for shape in pictures:
            try:
                doc.add_picture(io.BytesIO(shape.image.blob), width=DocxInches(4))
            except Exception:
                continue
        if slide.has_notes_slide:
            for para in slide.notes_slide.notes_text_frame.paragraphs:
                if para.text.strip():
                    p = doc.add_paragraph(style=notes_style)
                    _docx_copy_pptx_runs(p, para)
                    _add_docx_callout_style(p)

        # The hidden bookmark at this slide's first paragraph.
        new = kids()[start:]
        if not new and merged["slide"]:
            prev_title = title if title else None
            continue                # all of it went back into what came before
        if not new or new[0].tag != qn("w:p"):
            anchor = OxmlElement("w:p")
            if new:
                new[0].addprevious(anchor)
            else:
                body.insert(len(kids()), anchor)
            first_p = DocxParagraph(anchor, doc._body)
        else:
            first_p = DocxParagraph(new[0], doc._body)
        _docx_bookmark(first_p, f"_dct_s{n}{'c' if cont else ''}", 9000 + n)
        prev_title = title if title else None

    if footers:
        common = Counter(footers).most_common(1)[0][0]
        fp = doc.sections[0].footer.paragraphs[0]
        for k, line in enumerate(common.split("\n")):
            if k:
                fp.add_run().add_break()
            fp.add_run(line)
    apply_docx_style(doc, style)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "converted.docx")
    doc.save(out_path)
    return out_path


# ---------------------------------------------------------------- PDF -> DOCX
_TABLE_MARK = "\u2063"   # invisible separator — never appears in real PDF text


def _mark_table_lines(text, tables):
    """pypdf reads a table's rows as ordinary lines of text, so every table
    appeared twice — once as a real table (added at the end of the page) and
    once as a jumbled paragraph of its cell values. This takes those lines
    out of the text and leaves a marker where the table's first row was, so
    the real table goes back in its actual place. Only rows with two or more
    filled cells are matched, so a lone number elsewhere is never removed."""
    if not tables or not text:
        return text
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip().lower()
    row_owner = {}
    for t_idx, rows in enumerate(tables):
        for row in rows:
            cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
            if len(cells) >= 2:
                row_owner.setdefault(norm(" ".join(cells)), t_idx)
    out, placed = [], set()
    for line in text.split("\n"):
        t_idx = row_owner.get(norm(line))
        if t_idx is None:
            out.append(line)
        elif t_idx not in placed:
            placed.add(t_idx)
            out.append(f"{_TABLE_MARK}{t_idx}{_TABLE_MARK}")
    return "\n".join(out)


def _split_table_markers(items):
    """Turns table markers inside reconstructed paragraphs into their own
    ("<index>", "table") items, wherever the paragraph joining put them."""
    pat = re.compile(re.escape(_TABLE_MARK) + r"(\d+)" + re.escape(_TABLE_MARK))
    out = []
    for text, kind in items:
        pos = 0
        for m in pat.finditer(text):
            before = text[pos:m.start()].strip()
            if before:
                out.append((before, kind))
            out.append((m.group(1), "table"))
            pos = m.end()
        rest = text[pos:].strip()
        if rest:
            out.append((rest, kind if pos == 0 else ("para" if kind.startswith("heading") else kind)))
    return out


def _pdf_drawn_images(src_path):
    """{page_index: [(image_name, top, text_just_above)]} for the images each
    page actually draws, top to bottom. pypdf lists every image a page's
    resources *reference* — PDFs that share one resource dictionary across
    pages (LibreOffice's do) made the same chart appear on every page. The
    line of text just above each image is used to put it back in place."""
    result = {}
    try:
        with pdfplumber.open(src_path) as pdf:
            for p_idx, page in enumerate(pdf.pages):
                imgs = sorted(page.images, key=lambda im: im.get("top", 0))
                if not imgs:
                    continue
                try:
                    lines = page.extract_text_lines()
                except Exception:
                    lines = []
                entries = []
                for im in imgs:
                    above = [ln for ln in lines if ln.get("bottom", 0) <= im.get("top", 0) + 1]
                    anchor = above[-1]["text"] if above else ""
                    entries.append((str(im.get("name", "")), im.get("top", 0), anchor))
                result[p_idx] = entries
    except Exception:
        return None
    return result


def _merge_wrapped_headings(items):
    """A heading that wrapped onto two lines in the PDF came through as two
    headings ("Introduction to Economics: Demand" / "and Supply"). Joins a
    heading with the next one at the same level when that one clearly
    continues it: it starts in lowercase, or the first ends on a joining word."""
    out = []
    joiners = ("and", "or", "of", "the", "to", "for", "in", "with", "on", "&", "a", "an")
    for text, kind in items:
        if (out and kind.startswith("heading") and out[-1][1] == kind and text
                and (text[:1].islower() or out[-1][0].rstrip().lower().split()[-1:] and
                     out[-1][0].rstrip().lower().split()[-1] in joiners)
                and not re.search(r"[.!?:]$", out[-1][0].rstrip())):
            out[-1] = (out[-1][0].rstrip() + " " + text.strip(), kind)
        else:
            out.append((text, kind))
    return out


# 6.4: what a conversion has to tell the person about the file it made (never written INTO the file). The endpoint
# takes them after convert() and sends them with the file (X-Docente-Note).
_NOTES = threading.local()


def _note(text):
    lst = getattr(_NOTES, "list", None)
    if lst is None:
        lst = _NOTES.list = []
    if text and text not in lst:
        lst.append(text)


def take_notes():
    """The notes of this thread's last conversion (and none are left behind for the next)."""
    lst = getattr(_NOTES, "list", None) or []
    _NOTES.list = []
    return lst


def refusal_next(message):
    """6.4: where a refusal sends the person. The app puts a button for it under the refusal, with the file handed
    over, so that "it could not be done" is never the end of the road (the owner, 19 Nov 2026: "clear every dead ends"):
    "password" (PDF tools, Password), "split" (PDF tools, Split a PDF), "word" (convert this PDF to Word instead),
    "style" (choose another Word document style); None where trying again is all there is."""
    m = message or ""
    if "Take the password off" in m:
        return "password"
    if "Split a PDF" in m:
        return "split"
    if "convert it to Word first" in m:
        return "word"
    if "Choose another Word document style" in m:
        return "style"
    return None


P2W_SECONDS = 200          # a PDF to Word that is still running then is stopped (the request has four minutes)
P2W_TOTAL = 225            # ...and with the wait for its turn (and, for slides, LibreOffice before it) no more than this:
                           # the app waits 240 seconds for its answer
P2W_BUSY = "The converter is busy with another file right now. Please try again in a minute."
P2W_TOO_LONG = ("This PDF is too long to turn into Word in one go. Split it into smaller parts first (PDF tools, Split a PDF), "
                "then convert each part.")
P2W_FAILED = ("This PDF could not be turned into a Word file. It may be damaged; try opening it and saving it again as a PDF, "
              "then convert that.")


def _p2w_slot(wait=75):
    """One PDF to Word at a time on this server, whichever worker asks (a lock file, as for LibreOffice): two long PDFs
    at once would not fit the server's memory. Returns the open lock file; closing it frees the slot."""
    import fcntl
    import time as _time

    def try_once():
        fh = open(os.path.join(tempfile.gettempdir(), "academic-home-p2w.lock"), "w")
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError:
            fh.close()
            return None
    fh = try_once()
    if fh:
        return fh
    _slot_wait_begin("p2w")                       # 7.9: only a few wait in each process; one more is "busy" at once
    try:
        deadline = _time.time() + wait
        while True:
            fh = try_once()
            if fh:
                return fh
            if _time.time() > deadline:
                raise ConversionError(P2W_BUSY)
            _time.sleep(0.25)
    finally:
        _slot_wait_end("p2w")


_TOOL_NAMES = ("python-docx", "python-pptx", "steve canny", "openpyxl")
_TOOL_NOTES = ("generated by python-docx", "generated using python-pptx")
_TOOL_TITLES = ("powerpoint presentation",)


def strip_tool_marks(path):
    """6.4: a converted Word, PowerPoint or Excel file must not carry the marks of the tools that made it (the owner,
    19 Nov 2026: "never add anything I mean anything at all to converted files"). Made with python-docx, python-pptx or
    openpyxl, a file said under File > Info that its author was "python-docx" (or "Steve Canny", or "openpyxl"), that
    it was "generated by python-docx", made in 2013, and it carried the tool's own little picture of an empty page as
    its preview. Those go; whatever the person's own file said about itself stays."""
    import datetime as _dt
    import zipfile as _zf
    try:
        with _zf.ZipFile(path) as z:
            items = [(i, z.read(i.filename)) for i in z.infolist()]
    except Exception:
        return path
    core = next((d for i, d in items if i.filename == "docProps/core.xml"), None)
    if core is None:
        return path
    t = core.decode("utf-8", "ignore")
    marked = [False]

    def blank(tag, bad, text):
        def fix(m):
            if m.group(2).strip().lower() in bad:
                marked[0] = True
                return m.group(1) + m.group(3)
            return m.group(0)
        return re.sub(r"(<%s\b[^>]*>)([^<]*)(</%s>)" % (tag, tag), fix, text)
    u = t
    for tag, bad in (("dc:creator", _TOOL_NAMES), ("cp:lastModifiedBy", _TOOL_NAMES), ("dc:description", _TOOL_NOTES), ("dc:title", _TOOL_TITLES)):
        u = blank(tag, bad, u)
    # the spreadsheet tool signs the file's other details too ("Microsoft Excel Compatible / Openpyxl 3.1.5"), also
    # where the converter had already emptied the author
    app = next((d for i, d in items if i.filename == "docProps/app.xml"), b"")
    signed = bool(re.search(rb"<Application>[^<]*Openpyxl[^<]*</Application>", app))
    if not marked[0] and not signed:
        return path                                    # not born of a tool's template: the file's own word about itself
    if marked[0]:
        now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        u = re.sub(r"(<dcterms:(?:created|modified)\b[^>]*>)[^<]*(</dcterms:(?:created|modified)>)", lambda m: m.group(1) + now + m.group(2), u)
        u = re.sub(r"(<cp:revision>)[^<]*(</cp:revision>)", r"\g<1>1\g<2>", u)
    out = []
    for info, data in items:
        n = info.filename
        if n == "docProps/core.xml":
            data = u.encode("utf-8")
        elif n.lower().startswith("docprops/thumbnail.") and marked[0]:
            continue                                   # the template's picture of an empty page
        elif n == "_rels/.rels" and marked[0]:
            data = re.sub(r"<Relationship\b[^>]*metadata/thumbnail[^>]*/>", "", data.decode("utf-8", "ignore")).encode("utf-8")
        elif n == "docProps/app.xml" and (signed or re.search(rb"<Application>Microsoft (?:Macintosh )?(?:Word|PowerPoint|Excel)</Application>", data)):
            # the tool's blank file again (reached only for a file born of it, or signed by the tool): "Microsoft
            # Macintosh Word", "1 page, 0 words", "Microsoft Excel Compatible / Openpyxl 3.1.5". None of it is true of
            # this file, or it names the tool; the part stays (programs expect it) and says nothing
            data = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"/>')
        out.append((info, data))
    tmp = path + ".tmp"
    try:
        with _zf.ZipFile(tmp, "w", _zf.ZIP_DEFLATED) as z:
            for info, data in out:
                z.writestr(info, data, compress_type=_zf.ZIP_DEFLATED)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return path


def _p2w_run(src_path, out_dir, slides=False, notes=None, used=0.0):
    """python3 pdf2word.py [--pptx | --notes <file>] <the PDF> <the folder>, in a process of its own, one at a time.
    Returns (the file made, what the converter had to say about it). used: the seconds this request has spent already."""
    import json as _json
    import sys as _sys
    import time as _time
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out_dir, exist_ok=True)
    too_long = P2W_TOO_LONG if not slides else P2W_TOO_LONG.replace("into Word", "into slides")
    asked = _time.time()
    slot = _p2w_slot(wait=max(10.0, min(75.0, P2W_TOTAL - used - 60.0)))
    # what is left of the request's time is this conversion's (it is told, and plans its pictures by it)
    limit = max(45.0, min(float(P2W_SECONDS), P2W_TOTAL - used - (_time.time() - asked)))
    try:
        cmd = [_sys.executable, "-W", "ignore", os.path.join(here, "pdf2word.py")] + (["--pptx"] if slides else [])
        if notes:
            nf = os.path.join(out_dir, "_notes.json")
            with open(nf, "w", encoding="utf-8") as fh:
                _json.dump(notes, fh)
            cmd += ["--notes", nf]
        cmd += [src_path, out_dir]
        proc = subprocess.Popen(cmd, cwd=here, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                                env=_safe70.child_env({"P2W_SECONDS": str(int(limit))}))
        try:
            out, err = proc.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)       # with the OCR or the page drawing it started
            except ProcessLookupError:
                pass
            proc.communicate()
            raise ConversionError(too_long)
    finally:
        slot.close()
    res = None
    for line in reversed((out or b"").decode("utf-8", "replace").strip().splitlines()):
        try:
            res = _json.loads(line)
            break
        except ValueError:
            continue
    if isinstance(res, dict) and res.get("error"):
        raise ConversionError(str(res["error"]))
    if proc.returncode in (-signal.SIGKILL, 137):                     # the system stopped it: out of memory
        raise ConversionError(too_long)
    if not isinstance(res, dict) or not res.get("ok") or not os.path.exists(res["ok"]):
        import logging as _logging
        _logging.getLogger(__name__).error("PDF to %s failed (exit %s): %s", "slides" if slides else "Word", proc.returncode,
                                           _stderr_safe(err))
        raise ConversionError(P2W_FAILED if not slides else P2W_FAILED.replace("a Word file", "slides"))
    return res["ok"], (res.get("info") or {})


def _pages_word(k):
    return "1 page" if k == 1 else "%d pages" % k


def pdf_to_docx(src_path, out_dir, style="clean"):
    """6.4: PDF to Word is made in pdf2word.py (the owner, 19 Nov 2026: "the word pdf feature, it's validity was very
    low please raise it to the best it can be"; "never add anything I mean anything at all to converted files").
    The Word file looks like the PDF (fonts, sizes, colours, alignment, tables, pictures, columns, page headers and
    footers, footnotes, links) and holds only what the PDF holds: no title, no note, no style of the app's own.
    `style` is not used any more: a converted file is given no look that its source did not have.

    It runs in a process of its own (python3 pdf2word.py): the memory a long PDF needs goes back to the server when it
    ends (the converter before 6.4 ran inside the web worker and took 390 MB for 100 pages, on a 512 MB server), a
    PDF that is too much stops that process and not the worker with everybody's requests, and it can be stopped on
    time. One at a time."""
    path, info = _p2w_run(src_path, out_dir)
    ocr, pics = int(info.get("ocr") or 0), int(info.get("pictures") or 0)
    if ocr:
        _note("%s scanned: the words were read from the picture, so check them against the original."
              % (_pages_word(ocr).capitalize() + (" was" if ocr == 1 else " were")))
    if pics:
        _note("%s kept as %s." % (_pages_word(pics).capitalize() + (" was" if pics == 1 else " were"), "a picture" if pics == 1 else "pictures"))
    return path


def _add_fitted_picture(prs, slide, img_path, top=0, bottom=0):
    """Adds a picture scaled to fit the slide (below `top`, above `bottom`) and
    centred, keeping its proportions."""
    from PIL import Image
    with Image.open(img_path) as im:
        iw, ih = im.size
    W, H = prs.slide_width, prs.slide_height - top - bottom
    scale = min(W / iw, H / ih)
    pw, ph = int(iw * scale), int(ih * scale)
    return slide.shapes.add_picture(img_path, (W - pw) // 2, top + (H - ph) // 2, pw, ph)


def _ocr_page_with_headings(img_path):
    """OCR one page image using tesseract's word boxes, so a scan — which
    carries no font information — still yields headings. Plain OCR text made
    every heading look like body text (one byline ended up titling six
    slides in a row). Two clues, measured on each line:
      - size: its tallest word against a typical body line (catches titles);
      - spacing: extra white space above it and a normal gap below — how
        headings sit in almost every document, and the clue that survives
        scanning (at scan resolution a 14pt heading and 11pt text can measure
        the same height).
    Also turns the bullet marks OCR tends to misread ("¢", "«", "°") back
    into bullets. Returns (text, {line_text: level})."""
    try:
        r = subprocess.run(["tesseract", img_path, "-", "--psm", "3", "tsv"],
                           capture_output=True, text=True, timeout=45)
    except Exception:
        return "", {}
    lines, order = {}, []
    for row in (r.stdout or "").splitlines()[1:]:
        parts = row.split("\t")
        if len(parts) < 12 or parts[0] != "5" or not parts[11].strip():
            continue
        try:
            if float(parts[10]) < 0:
                continue
            key = (int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]))
            top, h = int(parts[7]), int(parts[9])
        except ValueError:
            continue
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append((parts[11].strip(), top, h))
    if not order:
        return "", {}
    info = []
    for k in order:
        ws = lines[k]
        info.append({
            "words": [w for w, _t, _h in ws],
            "tall": max(h for _w, _t, h in ws),
            "top": min(t for _w, t, _h in ws),
            "bottom": max(t + h for _w, t, h in ws),
        })
    body_tall = sorted(i["tall"] for i in info if len(i["words"]) >= 5) or sorted(i["tall"] for i in info)
    body = body_tall[len(body_tall) // 2] or 1
    gaps = [None] + [max(0, info[j]["top"] - info[j - 1]["bottom"]) for j in range(1, len(info))]
    normal_gaps = sorted(g for g in gaps[1:] if g is not None) or [0]
    gap_typ = normal_gaps[len(normal_gaps) // 2] or 1
    BULLET_MISREADS = {"¢", "«", "»", "°", "©", "*", "e", "o", "+"}
    text_lines, headings = [], {}
    big_line_before = False
    for j, i in enumerate(info):
        words = list(i["words"])
        if len(words) > 3 and words[0] in BULLET_MISREADS and words[1][:1].isupper():
            words[0] = "\u2022"
        t = " ".join(words)
        text_lines.append(t)
        letters = sum(ch.isalpha() for ch in t)
        looks_like_words = (letters >= 0.6 * len(t.replace(" ", ""))
                            and any(len(w) >= 3 and w[:1].isalpha() for w in words)
                            and words[0] != "\u2022")
        if not looks_like_words or len(words) > 12:
            continue
        if i["tall"] >= 1.2 * body and (t[:1].isupper() or big_line_before):
            # Large type starting in lowercase only counts when it directly
            # continues a large heading line — the second line of a wrapped
            # title ("and Supply"), joined back up later — never on its own,
            # where it's usually stray OCR from inside a picture.
            headings[t] = 1 if i["tall"] >= 1.7 * body else 2
            big_line_before = True
            continue
        big_line_before = False
        if not t[:1].isupper():
            continue
        nxt = info[j + 1]["words"] if j + 1 < len(info) else []
        nxt_text = "".join(nxt)
        if nxt_text and sum(ch.isdigit() for ch in nxt_text) >= 0.5 * len(nxt_text):
            continue   # a line followed by rows of numbers is a table's header row, not a heading
        gap_above = gaps[j] if gaps[j] is not None else 0
        gap_below = gaps[j + 1] if j + 1 < len(gaps) else gap_typ
        if (len(words) <= 10 and gap_above >= 1.8 * gap_typ + 4 and gap_below <= 1.3 * gap_typ + 2
                and not t.rstrip().endswith((".", ",", ";", ":"))):
            headings[t] = 2
    return "\n".join(text_lines), headings

def _pdf_pages_to_editable_deck(src_path, out_dir, page_images, style):
    """Text per page (the PDF's own text, else OCR of the rendered page) → a
    structured Word document → the Notes → Slides engine. Returns the .pptx
    path, or None when there isn't enough readable text for it to be worth it."""
    reader = _safe_load(pypdf.PdfReader, src_path)
    try:   # real font sizes for pages that have a text layer
        with pdfplumber.open(src_path) as ppdf:
            font_headings_by_page, _body = _extract_pdf_font_size_headings(ppdf)
    except Exception:
        font_headings_by_page = {}
    MAX_OCR = 15
    ocr_used, page_items = 0, []
    for idx, img_name in enumerate(page_images):
        text, headings = "", font_headings_by_page.get(idx, {})
        if idx < len(reader.pages):
            try:
                text = reader.pages[idx].extract_text() or ""
            except Exception:
                text = ""
        if len(text.strip()) < 25 and ocr_used < MAX_OCR:
            ocr_used += 1
            text, headings = _ocr_page_with_headings(os.path.join(out_dir, img_name))
        text = _sanitize_xml_text(text)
        page_items.append(_merge_wrapped_headings(_reconstruct_paragraphs(text, headings)) if text.strip() else [])
    if sum(len(t) for items in page_items for t, _k in items) < 80:
        return None
    notes = Document()
    title_done = False
    for items in page_items:
        for text, kind in items:
            if not text:
                continue
            if kind.startswith("heading"):
                if not title_done:
                    notes.add_heading(text, 0)
                    title_done = True
                else:
                    tail = kind[len("heading"):]
                    notes.add_heading(text, min(int(tail), 3) if tail.isdigit() else 2)
            elif kind == "bullet":
                notes.add_paragraph(text, style="List Bullet")
            elif kind == "number":
                notes.add_paragraph(text, style="List Number")
            else:
                notes.add_paragraph(text)
    notes_path = os.path.join(out_dir, "_page_text.docx")
    notes.save(notes_path)
    look = style or "plain"
    deck_path = docx_to_pptx(notes_path, out_dir, style=look)
    prs = Presentation(deck_path)
    layout = prs.slide_layouts[5] if len(prs.slide_layouts) > 5 else prs.slide_layouts[-1]
    look_style = PPTX_TEMPLATES.get(look, PPTX_TEMPLATES["plain"])
    # R22: each original page is titled with its own heading (or the heading it falls under,
    # else a topic in its own words) — never an invented "Original page N"
    page_titles, last = [], ""
    for items in page_items:
        head = next((t for t, k in items if t and k.startswith("heading")), "")
        last = head or last
        page_titles.append(head or last or _topic_from_text(next((t for t, _k in items if t), "")))
    for n, img_name in enumerate(page_images, 1):
        s = prs.slides.add_slide(layout)
        page_title = page_titles[n - 1] if n - 1 < len(page_titles) else ""
        top = PptxInches(0.35)
        if s.shapes.title is not None and page_title:
            s.shapes.title.text = page_title
            _style_pptx_slide(s, look_style)
            _slide_tag(s, "Topic")
            top = s.shapes.title.top + s.shapes.title.height + PptxInches(0.1)
        elif s.shapes.title is not None:
            title_el = s.shapes.title._element
            title_el.getparent().remove(title_el)
        _add_fitted_picture(prs, s, os.path.join(out_dir, img_name), top=top, bottom=PptxInches(0.3))
    prs.save(deck_path)
    return deck_path


def pdf_to_pptx(src_path, out_dir, style=None):
    """6.4: PDF to PowerPoint is made in pdf2word.py: one slide a page, each looking like its page (what is drawn on it
    is one picture at the back; every paragraph is a text box at its place, in its font, size and colour, and can be
    changed). Nothing is added: no notes, no second copy of the pages, no design of the app's own.
    Before 6.4 a PDF of slides became one picture a slide, with nothing to change and the page's words (or "No text
    detected") written into the speaker notes; a PDF of pages was re-told on slides in the app's design, tables as
    running words, with the pages' pictures added once more at the end; and 50 pages was the most.
    `style` is not used: a converted file is given no look that its source did not have."""
    path, info = _p2w_run(src_path, out_dir, slides=True)
    pics = int(info.get("pictures") or 0)
    if pics:
        _note("%s: on %s the page is a picture, and its words cannot be changed. (PDF to Word reads the words of a scan.)"
              % (_pages_word(pics).capitalize() + (" is a scan" if pics == 1 else " are scans"), "its slide" if pics == 1 else "their slides"))
    return path


def _count_format_decimals(fmt):
    """Counts decimal placeholder digits (0 or #) after the last '.' in an
    Excel number format string, e.g. '0.00' -> 2, '#,##0' -> 0. Stops at
    the first character that isn't a placeholder digit, so a trailing '%'
    or literal text doesn't get miscounted as more decimals."""
    if "." not in fmt:
        return 0
    after_dot = fmt.rsplit(".", 1)[1]
    count = 0
    for ch in after_dot:
        if ch in "0#":
            count += 1
        else:
            break
    return count


_XL_LOCALE_RE = re.compile(r"\[\$([^\]-]*)(?:-[0-9A-Fa-f]+)?\]")


def _xl_literal_text(part):
    """The literal text of an Excel number-format fragment, as Excel shows
    it: quoted text ("GH¢"), backslash-escaped characters, and currency from
    locale codes ([$€-2] → €) kept; colour/condition codes ([Red]), spacing
    (_)) and fill (*-) codes removed."""
    part = _XL_LOCALE_RE.sub(lambda m: m.group(1), part)
    part = re.sub(r"\[[^\]]*\]", "", part)
    part = re.sub(r"_.", "", part)
    part = re.sub(r"\*.", "", part)
    out, i = [], 0
    while i < len(part):
        ch = part[i]
        if ch == '"':
            j = part.find('"', i + 1)
            j = len(part) if j == -1 else j
            out.append(part[i + 1:j])
            i = j + 1
            continue
        if ch == "\\" and i + 1 < len(part):
            out.append(part[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _xl_split_number_format(fmt):
    """(prefix, digits, suffix) around a format's digit placeholders,
    ignoring anything inside quotes or [brackets]."""
    in_q = in_b = False
    first = last = None
    i = 0
    while i < len(fmt):
        ch = fmt[i]
        if in_q:
            in_q = ch != '"'
        elif in_b:
            in_b = ch != "]"
        elif ch == '"':
            in_q = True
        elif ch == "[":
            in_b = True
        elif ch == "\\":
            i += 1
        elif ch in "0#?":
            first = i if first is None else first
            last = i
        i += 1
    if first is None:
        return fmt, "", ""
    return fmt[:first], fmt[first:last + 1], fmt[last + 1:]


_XL_DATE_TOKENS = re.compile(r'"[^"]*"|\\.|yyyy|yy|mmmmm|mmmm|mmm|mm|m|dddd|ddd|dd|d|hh|h|ss|s|am/pm|a/p|.', re.I)


def _excel_date_format_to_strftime(fmt):
    """Translates an Excel date/time display format into a strftime pattern,
    or None when it isn't one. Reports used to print every date as
    2026-09-05 whatever the sheet said; now "dd mmm yyyy" gives 05 Sep 2026
    and "dd/mm/yyyy hh:mm" gives 30/08/2026 14:05. "m"/"mm" means minutes
    right after an hour or right before seconds, months everywhere else —
    the same rule Excel uses."""
    if not fmt or fmt == "General":
        return None
    f = re.sub(r"\[[^\]]*\]", "", fmt.split(";")[0])
    if not re.search(r"[dmyhs]", re.sub(r'"[^"]*"', "", f), re.I):
        return None
    tokens = _XL_DATE_TOKENS.findall(f)
    has_ampm = bool(re.search(r"am/pm|a/p", f, re.I))
    is_code = lambda t: bool(re.fullmatch(r"yyyy|yy|mmmmm|mmmm|mmm|mm|m|dddd|ddd|dd|d|hh|h|ss|s|am/pm|a/p", t, re.I))
    table = {"yyyy": "%Y", "yy": "%y", "mmmmm": "%b", "mmmm": "%B", "mmm": "%b", "mm": "%m", "m": "%-m",
             "dddd": "%A", "ddd": "%a", "dd": "%d", "d": "%-d", "ss": "%S", "s": "%-S", "am/pm": "%p", "a/p": "%p",
             "hh": "%I" if has_ampm else "%H", "h": "%-I" if has_ampm else "%-H"}
    out = []
    for idx, tok in enumerate(tokens):
        t = tok.lower()
        if not is_code(tok):
            lit = tok[1:-1] if tok.startswith('"') else (tok[1:] if tok.startswith("\\") else tok)
            out.append(lit.replace("%", "%%"))
            continue
        if t in ("m", "mm"):
            prev = next((x.lower() for x in reversed(tokens[:idx]) if is_code(x)), "")
            nxt = next((x.lower() for x in tokens[idx + 1:] if is_code(x)), "")
            if prev in ("h", "hh") or nxt in ("s", "ss"):
                out.append("%M")
                continue
        out.append(table[t])
    return "".join(out)


def _format_cell_value(val, number_format=None):
    """openpyxl hands back raw Python values — a date becomes a datetime
    object, and floating-point arithmetic in the sheet often leaves noise
    like 3.140000000000001. str()'ing these directly is what the old code
    did, and it looked exactly as raw as that implies. This renders them
    the way a person actually reads a spreadsheet — including honoring
    the cell's actual display format for the common cases (percentage,
    currency, thousands separator), since the raw stored value and what
    Excel actually shows can be completely different: a cell storing 0.15
    with a percentage format displays as '15%', not '0.15'."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (datetime.datetime, datetime.date)):
        pattern = _excel_date_format_to_strftime(number_format)
        if pattern:
            try:
                return val.strftime(pattern)
            except (ValueError, TypeError):
                pass   # an unusual pattern — fall back to the unambiguous form below
        if isinstance(val, datetime.datetime) and (val.hour or val.minute or val.second):
            return val.strftime("%Y-%m-%d %H:%M")
        return val.strftime("%Y-%m-%d")
    if isinstance(val, (int, float)) and number_format and number_format != "General":
        # Excel format strings can have up to 4 semicolon-separated
        # sections: positive;negative;zero;text. When an explicit negative
        # section exists (accounting-style '#,##0.00;(#,##0.00)' is the
        # common case), Excel uses THAT section's own formatting for
        # negative numbers — usually wrapping them in parentheses instead
        # of a plain minus sign — rather than just prepending '-' to the
        # positive format.
        sections = number_format.split(";")
        fmt = sections[0]
        work_val = val
        use_parens = False
        if val < 0 and len(sections) > 1:
            fmt = sections[1]
            use_parens = "(" in fmt
            if use_parens:
                # Only strip the sign when parentheses are what convey it —
                # otherwise leave work_val negative so the normal formatting
                # below (Python's own '-', or the currency-sign handling)
                # produces the negative sign itself, instead of a section
                # like '0%;-0%' or '0.00;-0.00' silently losing the sign
                # entirely because nothing was left to represent it.
                work_val = -val
        elif val == 0 and len(sections) > 2:
            fmt = sections[2]

        decimals = _count_format_decimals(fmt)
        result = None
        if fmt.strip().startswith('"') and fmt.strip().endswith('"'):
            # A section that's entirely a quoted literal — e.g. a
            # zero-section of just '"-"', a standard Excel convention for
            # hiding zeros — should show as that literal text. This is
            # deliberately narrower than 'no 0 or # present', which would
            # also (wrongly) match an unquoted, unusual format pattern
            # like a date format string on a raw number openpyxl didn't
            # auto-convert to a real datetime — showing that literal
            # format template ('yyyy-mm-dd') would be worse than falling
            # through to a plain number.
            result = fmt.strip().strip('"')
        elif "%" in fmt:
            result = f"{work_val * 100:.{decimals}f}%"
        else:
            # Whatever the format puts around the digits — a currency in
            # quotes ("GH¢"), a code ([$€-2]), a unit (" kg") — is shown as
            # the sheet shows it. Only $, £, € and ¥ used to be recognised,
            # so a cedi amount lost its "GH¢".
            prefix, core, suffix = _xl_split_number_format(fmt)
            if core:
                decimals = _count_format_decimals(core)
                digits = f"{abs(work_val):,.{decimals}f}" if "," in core else f"{abs(work_val):.{decimals}f}"
                sign = "-" if work_val < 0 else ""
                result = f"{sign}{_xl_literal_text(prefix)}{digits}{_xl_literal_text(suffix)}"
        if result is not None:
            return f"({result})" if use_parens else result
    if isinstance(val, float):
        if val == int(val):
            return str(int(val))
        return f"{val:.6f}".rstrip("0").rstrip(".")
    return str(val)


def _xlsx_with_computed_values(src_path, out_dir):
    """A spreadsheet only carries formula *results* if the program that saved
    it calculated and stored them. Excel does; files made by scripts, some
    web tools and exports often don't — and the report then showed the
    formula itself ("=ROUND(AVERAGE(C2:E2),1)") where the number belonged.
    When any result is missing, LibreOffice opens the file, calculates it,
    and saves a copy with every result stored; otherwise the file is used
    as it is."""
    try:
        wb_f = openpyxl.load_workbook(src_path, data_only=False)
        wb_v = openpyxl.load_workbook(src_path, data_only=True)
    except Exception:
        return src_path
    missing = any(
        c.data_type == "f" and wb_v[ws.title][c.coordinate].value is None
        for ws in wb_f.worksheets for row in ws.iter_rows() for c in row
    )
    if not missing:
        return src_path
    recalc_dir = os.path.join(out_dir, "recalculated")
    os.makedirs(recalc_dir, exist_ok=True)
    try:
        return _soffice_convert(src_path, "xlsx", recalc_dir)
    except Exception:
        return src_path   # still convertible — formulas are shown, as before


_ID_LIKE_HEADER = re.compile(r"\b(id|no\.?|number|num|#|phone|tel|code|year|index)\b", re.I)


def _xlsx_numeric_column_stats(rows):
    """[(header, average, lowest, highest, is_whole_numbers)] for each column
    of numbers under a text header — skipping ID-like columns (student number,
    phone, year), where an average means nothing."""
    if len(rows) < 6:   # a header and at least 5 rows — a 3-line summary needs no summary
        return []
    header = rows[0]
    stats = []
    for c in range(max(len(r) for r in rows)):
        h = header[c].value if c < len(header) and header[c] is not None else None
        if not isinstance(h, str) or not h.strip() or _ID_LIKE_HEADER.search(h):
            continue
        vals, fmt = [], None
        for row in rows[1:]:
            cell = row[c] if c < len(row) else None
            v = cell.value if cell is not None else None
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals.append(v)
                fmt = fmt or getattr(cell, "number_format", None)
        if len(vals) >= 3:
            whole = all(float(v).is_integer() for v in vals)
            stats.append((h.strip(), sum(vals) / len(vals), min(vals), max(vals), whole, fmt))
    return stats


def _fmt_stat(v, whole):
    if whole and float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.1f}" if abs(v) >= 1 else f"{v:,.2f}"


# ---------------------------------------------------------------- Word ⇄ Excel helpers
_XLSX_LAYOUT_PROP = "docente.layout"


def _docx_comment_map(doc):
    """{comment id: (author, text)} for a Word document's review comments."""
    out = {}
    try:
        for part in doc.part.package.iter_parts():
            if part.partname == "/word/comments.xml":
                root = _safe_xml(part.blob)
                for c in root.findall(qn("w:comment")):
                    text = _all_text_including_deletions(c).strip()
                    if text:
                        out[c.get(qn("w:id"))] = ((c.get(qn("w:author")) or "").strip(), text)
    except Exception:
        pass
    return out


def _docx_comment_ids(el):
    ids = []
    for tag in ("w:commentRangeStart", "w:commentReference"):
        for c in el.iter(qn(tag)):
            cid = c.get(qn("w:id"))
            if cid not in ids:
                ids.append(cid)
    return ids


def _docx_header_footer_lines(doc):
    heads, foots = [], []
    for section in doc.sections:
        for container, bucket in ((section.header, heads), (section.footer, foots)):
            try:
                for p in container.paragraphs:
                    t = _full_paragraph_text(p).strip()
                    if t and t not in bucket:
                        bucket.append(t)
            except Exception:
                pass
    return heads, foots


def _xlsx_layout(path):
    """The original document's order, if this workbook was made by Word → Excel."""
    try:
        wb = openpyxl.load_workbook(path, read_only=False)
        for prop in wb.custom_doc_props.props:
            if prop.name == _XLSX_LAYOUT_PROP:
                data = _json.loads(prop.value)
                return data if isinstance(data, dict) and data.get("v") == 1 else None
    except Exception:
        return None
    return None


def xlsx_to_docx(src_path, out_dir, style="clean"):
    """Excel → Word, faithfully: each sheet's cells as a table, numbers shown
    exactly as Excel shows them, and nothing invented — no summaries, labels
    or titles. A sheet with a name of its own (not Excel's "Sheet1") keeps it
    as a heading above its table; every table also carries its sheet's name
    invisibly (its alt-text title), so converting back names the tabs the
    same. A workbook made by Word → Excel goes back into the document's own
    order, with the document's own styles."""
    layout = _xlsx_layout(src_path)
    src_path = _xlsx_with_computed_values(src_path, out_dir)
    wb = _safe_load(openpyxl.load_workbook, src_path, data_only=True)
    wb_formulas = _safe_load(openpyxl.load_workbook, src_path, data_only=False)
    sheets, names, max_cols = {}, [], 0
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        ws_formulas = wb_formulas[sheet_name]
        merged_ranges = list(ws.merged_cells.ranges)
        rows = list(ws.iter_rows())
        formula_rows = list(ws_formulas.iter_rows())

        def has_content(row_idx, row):
            for c_idx, c in enumerate(row):
                if c.value is not None and str(c.value).strip():
                    return True
                if c_idx < len(formula_rows[row_idx]) and formula_rows[row_idx][c_idx].data_type == "f":
                    return True
            return False
        if not merged_ranges:
            keep = [i for i, r in enumerate(rows) if has_content(i, r)]
            rows = [rows[i] for i in keep]
            formula_rows = [formula_rows[i] for i in keep]
        # Columns that are empty all the way down (Excel's unused width) aren't part of the data.
        if rows and not merged_ranges:
            last = max((max((i for i, c in enumerate(r) if c.value is not None and str(c.value).strip() != ""), default=-1) for r in rows), default=-1)
            rows = [r[:last + 1] for r in rows]
            formula_rows = [r[:last + 1] for r in formula_rows]
        sheets[sheet_name] = (rows, formula_rows, merged_ranges, ws)
        names.append(sheet_name)
        if rows:
            max_cols = max(max_cols, max(len(r) for r in rows))
    doc = Document()
    if max_cols > 6:
        section = doc.sections[0]
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = section.page_height, section.page_width
    try:
        wb_title = (wb.properties.title or "").strip()
        if wb_title:
            doc.core_properties.title = wb_title[:250]   # the file's title property, not text on the page
    except Exception:
        pass

    def add_table(sheet_name):
        rows, formula_rows, merged_ranges, ws = sheets[sheet_name]
        if not rows:
            return None
        n_cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=n_cols)
        table.style = "Table Grid"
        for r_idx, (doc_row, row) in enumerate(zip(table.rows, rows)):
            doc_cells = doc_row.cells
            for c_idx in range(n_cols):
                src_cell = row[c_idx] if c_idx < len(row) else None
                val = src_cell.value if src_cell is not None else None
                if val is None and c_idx < len(formula_rows[r_idx]) and formula_rows[r_idx][c_idx].data_type == "f":
                    val = formula_rows[r_idx][c_idx].value
                cell = doc_cells[c_idx]
                cell.text = _format_cell_value(val, src_cell.number_format if src_cell is not None else None)
                if src_cell is None:
                    continue
                try:
                    if src_cell.font is not None and src_cell.font.b:
                        for p in cell.paragraphs:
                            for run in p.runs:
                                run.bold = True
                except Exception:
                    pass
                fill_hex = _xlsx_conditional_fill_hex(ws, src_cell) or _xlsx_cell_fill_hex(src_cell)
                if fill_hex:
                    _set_docx_cell_shading(cell, fill_hex)
                if src_cell.comment is not None and (src_cell.comment.text or "").strip() and hasattr(doc, "add_comment"):
                    runs = cell.paragraphs[0].runs or [cell.paragraphs[0].add_run("")]
                    try:
                        doc.add_comment(runs, text=src_cell.comment.text.strip(), author=(src_cell.comment.author or "").strip() or "Excel")
                    except Exception:
                        pass
        for mr in merged_ranges:
            try:
                table.cell(mr.min_row - 1, mr.min_col - 1).merge(table.cell(mr.max_row - 1, mr.max_col - 1))
            except IndexError:
                continue
        _docx_set_table_caption(table, sheet_name)
        return table

    def add_text(text, style_name):
        try:
            p = doc.add_paragraph(style=style_name)
        except KeyError:
            p = doc.add_paragraph()
        for k, seg in enumerate(str(text).split("\n")):
            if k:
                p.add_run().add_break()
            if seg:
                p.add_run(_sanitize_xml_text(seg))
        return p

    used = set()
    if layout and layout.get("text") in sheets or (layout and not layout.get("text")):
        text_rows = []
        if layout.get("text"):
            rows = sheets[layout["text"]][0]
            text_rows = [str(r[0].value) for r in rows if r and r[0].value is not None and str(r[0].value).strip()]
        n_p = sum(1 for e in layout.get("b", []) if e and e[0] == "p")
        tables_ok = all(e[1] in sheets for e in layout.get("b", []) if e and e[0] in ("t", "c"))
        if n_p == len(text_rows) and tables_ok:
            k = 0
            for e in layout["b"]:
                if e[0] == "p":
                    add_text(text_rows[k], e[1] if len(e) > 1 else "Normal")
                    k += 1
                elif e[0] in ("t", "c"):
                    if len(e) >= 4 and e[3]:
                        add_text(e[3], e[2])
                    add_table(e[1])
                    used.add(e[1])
            if layout.get("text"):
                used.add(layout["text"])
        else:
            layout = None
    for name in names:
        if name in used or not sheets[name][0]:
            continue
        if not re.fullmatch(r"(?i)sheet\s*\d*", name.strip()):
            doc.add_heading(_sanitize_xml_text(name), level=1)   # the sheet's own name, as on its tab
        add_table(name)

    # Excel's own page header/footer → the document's page header/footer.
    first_ws = wb[wb.sheetnames[0]] if wb.sheetnames else None
    if first_ws is not None:
        for hf, container in ((first_ws.oddHeader, doc.sections[0].header), (first_ws.oddFooter, doc.sections[0].footer)):
            try:
                parts = [x.text for x in (hf.left, hf.center, hf.right) if x is not None and x.text]
            except Exception:
                parts = []
            lines = [ln for part in parts for ln in re.sub(r"&[A-Za-z]", "", part).split("\n") if ln.strip()]
            if lines:
                p = container.paragraphs[0]
                for k, ln in enumerate(lines):
                    if k:
                        p.add_run().add_break()
                    p.add_run(_sanitize_xml_text(ln))
    apply_docx_style(doc, style)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "converted.docx")
    doc.save(out_path)
    return out_path


# --------------------------------------------------------------- DOCX -> XLSX
def _xlsx_sheet_title(wb, text, fallback):
    """A valid, unique sheet-tab name taken from the document's own words
    (Excel's own "SheetN" only when there are none) — never added labels."""
    name = re.sub(r"[:\\/?*\[\]]", " ", str(text or ""))
    name = re.sub(r"\s+", " ", name).strip()
    if len(name) > 31:   # Excel's limit: cut at a whole word, never mid-word
        cut = name[:31]
        name = (cut.rsplit(" ", 1)[0] if " " in cut else cut).strip()
    name = name or fallback
    taken = {w.title.lower() for w in wb.worksheets}
    base, n = name, 2
    while name.lower() in taken:
        suffix = f" {n}"
        name = base[:31 - len(suffix)].rstrip() + suffix
        n += 1
    return name


def docx_to_xlsx(src_path, out_dir):
    doc = _safe_load(Document, src_path)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    def autosize_columns(ws, n_cols):
        for col_idx in range(1, n_cols + 1):
            letter = get_column_letter(col_idx)
            longest = max(
                (len(str(cell.value)) for cell in ws[letter] if cell.value is not None),
                default=10,
            )
            ws.column_dimensions[letter].width = min(max(longest + 2, 10), 60)

    def coerce_numeric(text):
        """A table cell that reads '42' or '3.5' should become an actual
        number in the spreadsheet, not a text string that looks like one —
        otherwise SUM/sort/filter in Excel silently don't work on it. Only
        coerces values that are unambiguously numeric; anything else is
        left as text exactly as written."""
        cleaned = text.strip().replace(",", "")
        if re.fullmatch(r"-?\d+", cleaned):
            return int(cleaned)
        if re.fullmatch(r"-?\d+\.\d+", cleaned):
            return float(cleaned)
        return text

    _CUR = r"GH¢|GH₵|GHS|GHC|₵|¢|\$|€|£|¥|₦|NGN|USD|EUR|GBP"
    _NUM_RE = re.compile(
        r"(?P<s1>-)?\s*(?P<pre>" + _CUR + r")?\s*(?P<s2>-)?\s*(?P<int>\d{1,3}(?:,\d{3})+|\d+)"
        r"(?P<frac>\.\d+)?\s*(?P<post>" + _CUR + r")?")

    def coerce_value(text):
        """(value, number_format) for a table cell. Money in any common
        form (GH¢1,450.50, ₵9,800, GHS 200, $12, 1,200 USD), percentages
        (64%, 92.5%) and accounting negatives ((1,200)) become real numbers
        that still display exactly as written — they used to stay text,
        which Excel can't add up or chart and flags with a green warning on
        every cell. Anything that isn't clearly a number stays as written."""
        s = text.strip()
        m = re.fullmatch(r"(-)?\s*(\d+(?:\.\d+)?)\s*%", s)
        if m:
            frac = m.group(2).split(".")[1] if "." in m.group(2) else ""
            val = float(m.group(2)) / 100 * (-1 if m.group(1) else 1)
            return val, "0%" if not frac else "0." + "0" * len(frac) + "%"
        bracketed = bool(re.fullmatch(r"\(\s*[^()]+\s*\)", s))
        inner = s[1:-1].strip() if bracketed else s
        m = _NUM_RE.fullmatch(inner)
        if not m or (m.group("pre") and m.group("post")):
            return coerce_numeric(text), None
        symbol = m.group("pre") or m.group("post")
        if not symbol and not bracketed:
            return coerce_numeric(text), None
        number = float(m.group("int").replace(",", "") + (m.group("frac") or ""))
        if m.group("s1") or m.group("s2") or bracketed:
            number = -number
        decimals = len(m.group("frac")) - 1 if m.group("frac") else 0
        num_fmt = "#,##0" + ("." + "0" * decimals if decimals else "")
        if symbol:
            num_fmt = f'"{symbol}"{num_fmt}' if m.group("pre") else f'{num_fmt} "{symbol}"'
        if bracketed:
            num_fmt = f"{num_fmt};({num_fmt})"
        value = int(number) if not decimals and float(number).is_integer() else number
        return value, num_fmt

    # The document in its own order: each table on a tab of its own, the
    # paragraphs (in order) on one tab, and the order itself kept invisibly in
    # the workbook's properties, so Excel → Word puts it all back. A heading
    # straight above a table names that table's tab instead of being repeated.
    blocks = list(_iter_block_items(doc))
    comment_map = _docx_comment_map(doc)
    layout = []
    text_rows = []          # (text, comment ids)
    chart_data_list = []
    for bi, block in enumerate(blocks):
        if isinstance(block, DocxTable):
            table = block
            heading = None
            prev = blocks[bi - 1] if bi else None
            if (prev is not None and not isinstance(prev, DocxTable) and layout and layout[-1][0] == "p" and text_rows
                    and re.match(r"(heading \d+|title)$", (prev.style.name or "").lower())):
                heading = (prev.style.name, text_rows.pop()[0])
                layout.pop()
            first_cell = next((c.text.strip() for row in table.rows for c in row.cells if c.text.strip()), "")
            name_src = _docx_table_caption(table) or (heading[1] if heading else first_cell)
            ws = wb.create_sheet(title=_xlsx_sheet_title(wb, name_src, f"Sheet{len(wb.worksheets) + 1}"))
            src_rows = [list(row.cells) for row in table.rows]
            n_cols = len(table.columns)
            merges = _find_docx_merges(src_rows, n_cols)
            skip_cells = {(r, c) for (min_r, min_c, max_r, max_c) in merges
                          for r in range(min_r, max_r + 1) for c in range(min_c, max_c + 1)
                          if (r, c) != (min_r, min_c)}
            for r_idx, row in enumerate(table.rows, 1):
                for c_idx, cell in enumerate(row.cells, 1):
                    if (r_idx - 1, c_idx - 1) in skip_cells:
                        continue  # covered by a merge origin elsewhere — left blank, filled via the merge below
                    text = _full_cell_text(cell).strip()
                    value, num_fmt = (text, None) if r_idx == 1 else coerce_value(text)
                    xlsx_cell = ws.cell(row=r_idx, column=c_idx, value=value)
                    if num_fmt:
                        xlsx_cell.number_format = num_fmt
                    for cid in _docx_comment_ids(cell._tc):
                        if cid in comment_map:
                            author, ctext = comment_map[cid]
                            xlsx_cell.comment = XlsxComment(ctext, author or "Word")
                    shade = _get_docx_cell_shading(cell)
                    if shade:
                        xlsx_cell.fill = XlsxPatternFill(start_color=shade, end_color=shade, fill_type="solid")
            for min_r, min_c, max_r, max_c in merges:
                try:
                    ws.merge_cells(start_row=min_r + 1, start_column=min_c + 1, end_row=max_r + 1, end_column=max_c + 1)
                except Exception:
                    pass
            for cell in ws[1]:
                cell.font = XlsxFont(bold=True)
            autosize_columns(ws, len(table.columns))
            entry = ["t", ws.title]
            if heading:
                entry += [heading[0], heading[1]]
            layout.append(entry)
            continue
        p = block
        full_text = _full_paragraph_text(p).strip()
        if full_text:
            text_rows.append((full_text, _docx_comment_ids(p._p)))
            layout.append(["p", p.style.name or "Normal"])
        for tb_para in _iter_textbox_paragraphs(p):
            tb_text = _full_paragraph_text(tb_para).strip()
            if tb_text:
                text_rows.append((tb_text, []))
                layout.append(["p", "Normal"])
        for chart_title, chart_cats, chart_series, _chart_type in _iter_docx_charts(p, doc):
            chart_data_list.append((chart_title, chart_cats, chart_series))
            layout.append(["c", len(chart_data_list) - 1])
    text_sheet = None
    if text_rows:
        ws = wb.create_sheet(title=_xlsx_sheet_title(wb, text_rows[0][0], f"Sheet{len(wb.worksheets) + 1}"))
        ws.column_dimensions["A"].width = 100
        for r, (line, cids) in enumerate(text_rows, 1):
            c = ws.cell(row=r, column=1, value=line)
            if "\n" in line:
                c.alignment = XlsxAlignment(wrap_text=True)
            for cid in cids:
                if cid in comment_map:
                    author, ctext = comment_map[cid]
                    c.comment = XlsxComment(ctext, author or "Word")
        text_sheet = ws.title
    chart_sheet_names = []
    for i, (chart_title, chart_cats, chart_series) in enumerate(chart_data_list, 1):
        ws = wb.create_sheet(title=_xlsx_sheet_title(wb, chart_title or (chart_cats[0] if chart_cats else ""), f"Sheet{len(wb.worksheets) + 1}"))
        chart_sheet_names.append(ws.title)
        ws.cell(row=1, column=1, value="")
        for s_idx, (name, _values) in enumerate(chart_series, 2):
            ws.cell(row=1, column=s_idx, value=name).font = XlsxFont(bold=True)
        for cat_idx, cat_name in enumerate(chart_cats, 2):
            ws.cell(row=cat_idx, column=1, value=cat_name)
            for s_idx, (_name, values) in enumerate(chart_series, 2):
                val = values[cat_idx - 2] if cat_idx - 2 < len(values) else None
                try:
                    val = float(val)
                except (ValueError, TypeError):
                    pass
                ws.cell(row=cat_idx, column=s_idx, value=val)
        autosize_columns(ws, len(chart_series) + 1)

    footnotes = _get_docx_footnotes(doc)
    if footnotes:
        ws = wb.create_sheet(title=_xlsx_sheet_title(wb, footnotes[0], f"Sheet{len(wb.worksheets) + 1}"))
        ws.column_dimensions["A"].width = 100
        for r, note in enumerate(footnotes, 1):
            ws.cell(row=r, column=1, value=f"{r}. {note}")

    endnotes = _get_docx_endnotes(doc)
    if endnotes:
        ws = wb.create_sheet(title=_xlsx_sheet_title(wb, endnotes[0], f"Sheet{len(wb.worksheets) + 1}"))
        ws.column_dimensions["A"].width = 100
        for r, note in enumerate(endnotes, 1):
            ws.cell(row=r, column=1, value=f"{r}. {note}")

    heads, foots = _docx_header_footer_lines(doc)
    for ws in wb.worksheets:
        if heads:
            ws.oddHeader.center.text = "\n".join(heads)[:250]
        if foots:
            ws.oddFooter.center.text = "\n".join(foots)[:250]
    for e in layout:
        if e[0] == "c":
            e[1] = chart_sheet_names[e[1]] if e[1] < len(chart_sheet_names) else ""
    try:
        wb.custom_doc_props.append(XlsxStringProperty(name=_XLSX_LAYOUT_PROP, value=_json.dumps({"v": 1, "text": text_sheet, "b": layout}, ensure_ascii=False)))
    except Exception:
        pass
    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")   # Excel's own default; nothing written into it

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "converted.xlsx")
    wb.save(out_path)
    return out_path



# ======================================================================== 3.1: the PDF editor
import logging
_PDFED_MAX_PAGES = 500
_PDFED_MAX_ITEMS = 4000
_PDFED_OCR_PAGES = 12
_PDFED_RASTER_PAGES = 40
_PDFED_FONT_FILES = {
    # regular, bold, italic, bold italic — metric twins of the fonts most documents use
    "calibri": ("Carlito-Regular.ttf", "Carlito-Bold.ttf", "Carlito-Italic.ttf", "Carlito-BoldItalic.ttf"),
    "cambria": ("Caladea-Regular.ttf", "Caladea-Bold.ttf", "Caladea-Italic.ttf", "Caladea-BoldItalic.ttf"),
    "sans": ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
    "serif": ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"),
    "mono": ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf"),
    "dejavu": ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
}
_PDFED_FONT_DIRS = ("/usr/share/fonts/truetype/crosextra", "/usr/share/fonts/truetype/liberation",
                    "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu")
_PDFED_BUILTIN = {"sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"),
                  "serif": ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"),
                  "mono": ("Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique")}
_pdfed_fonts = {}
_pdfed_font_paths = {}


def _pdfed_num(v, lo=-1e6, hi=1e6, default=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f or f in (float("inf"), float("-inf")):
        return default
    return max(lo, min(hi, f))


def _pdfed_rect(r):
    """[x0, y0, x1, y1] in page points, in order; None unless four numbers."""
    if not isinstance(r, (list, tuple)) or len(r) != 4:
        return None
    a = [_pdfed_num(v) for v in r]
    x0, x1 = sorted((a[0], a[2]))
    y0, y1 = sorted((a[1], a[3]))
    return [x0, y0, x1, y1]


def _pdfed_rgb(h, default=(0, 0, 0)):
    h = str(h or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6}", h):
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return default


def _pdfed_family(name):
    """The kind of font a PDF font name is (or a hint the editor sends): calibri, cambria, serif, mono, sans."""
    n = str(name or "").lower().split("+", 1)[-1]
    if "calibri" in n or "carlito" in n:
        return "calibri"
    if "cambria" in n or "caladea" in n:
        return "cambria"
    if any(k in n for k in ("courier", "mono", "consol", "menlo", "code")):
        return "mono"
    if "sans" not in n and any(k in n for k in ("serif", "times", "roman", "georgia", "garamond", "antiqua", "palatino", "minion", "book")):
        return "serif"
    return "sans"


def _pdfed_font_file(name):
    if name in _pdfed_font_paths:
        return _pdfed_font_paths[name]
    found = None
    for d in _PDFED_FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            found = p
            break
    if found is None:
        for root in ("/usr/share/fonts", "/usr/local/share/fonts"):
            for dirpath, _dirs, files in os.walk(root):
                if name in files:
                    found = os.path.join(dirpath, name)
                    break
            if found:
                break
    _pdfed_font_paths[name] = found
    return found


def _pdfed_ttf(family, style):
    """(reportlab font name, TTFont) for a family and style (0 regular, 1 bold, 2 italic, 3 both); None if missing."""
    key = (family, style)
    if key in _pdfed_fonts:
        return _pdfed_fonts[key]
    result = None
    files = _PDFED_FONT_FILES.get(family)
    if files:
        path = _pdfed_font_file(files[style]) or _pdfed_font_file(files[0])
        if path:
            try:
                from reportlab.pdfbase import pdfmetrics
                from reportlab.pdfbase.ttfonts import TTFont
                name = "Ded-%s-%d" % (family, style)
                font = TTFont(name, path)
                pdfmetrics.registerFont(font)
                result = (name, font)
            except Exception:
                result = None
    _pdfed_fonts[key] = result
    return result


def _pdfed_font(family, text, bold=False, italic=False):
    """The font to write `text` in: the family asked for when it has every character, else Liberation
    Sans, else DejaVu (which has almost every alphabet), else the PDF built-ins."""
    style = (1 if bold else 0) + (2 if italic else 0)
    chars = {ord(ch) for ch in str(text) if ch not in " \t\r\n"}
    for fam in dict.fromkeys((family, "sans" if family in ("calibri",) else family, "dejavu")):
        f = _pdfed_ttf(fam, style)
        if f and chars <= set(f[1].face.charToGlyph):
            return f[0]
    base = {"cambria": "serif", "serif": "serif", "mono": "mono"}.get(family, "sans")
    return _PDFED_BUILTIN[base][style]


def _pdfed_wrap(text, fontname, size, width):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    out = []
    for para in str(text).replace("\r\n", "\n").split("\n"):
        line = ""
        for word in para.split(" "):
            trial = (line + " " + word) if line else word
            if line and stringWidth(trial, fontname, size) > width:
                out.append(line)
                line = word
            else:
                line = trial
        out.append(line)
    return out


def _pdfed_draw(c, it, assets, cover_rects):
    """Draws one item onto the page's overlay canvas."""
    from reportlab.lib.utils import ImageReader
    t = it.get("type")
    r = _pdfed_rect(it.get("rect"))
    color = _pdfed_rgb(it.get("color"), (0, 0, 0))
    if t in ("whiteout", "edit") and r:
        c.saveState()
        c.setFillColorRGB(*_pdfed_rgb(it.get("bg"), (1, 1, 1)))
        pad = _pdfed_num(it.get("pad"), 0, 6, 0.8)
        c.rect(r[0] - pad, r[1] - pad, (r[2] - r[0]) + 2 * pad, (r[3] - r[1]) + 2 * pad, stroke=0, fill=1)
        c.restoreState()
    if t == "edit" and r:
        text = str(it.get("text") or "")[:4000]
        if text.strip():
            size = _pdfed_num(it.get("size"), 2, 300, 11)
            fam = _pdfed_family(it.get("font"))
            fname = _pdfed_font(fam, text, it.get("bold"), it.get("italic"))
            x = _pdfed_num(it.get("x"), -1e5, 1e5, r[0])
            base = _pdfed_num(it.get("baseline"), -1e5, 1e5, r[1] + (r[3] - r[1]) * 0.22)
            c.setFont(fname, size)
            c.setFillColorRGB(*color)
            c.drawString(x, base, text)
    elif t == "text" and r:
        text = str(it.get("text") or "")[:8000]
        if text.strip():
            size = _pdfed_num(it.get("size"), 2, 300, 14)
            fam = _pdfed_family(it.get("font") or "sans")
            fname = _pdfed_font(fam, text, it.get("bold"), it.get("italic"))
            width = max(r[2] - r[0], size)
            lines = _pdfed_wrap(text, fname, size, width)
            leading = size * 1.2
            y = r[3] - size * 0.95
            align = it.get("align") or "left"
            c.setFont(fname, size)
            c.setFillColorRGB(*color)
            for line in lines:
                if align == "center":
                    c.drawCentredString(r[0] + width / 2, y, line)
                elif align == "right":
                    c.drawRightString(r[0] + width, y, line)
                else:
                    c.drawString(r[0], y, line)
                y -= leading
    elif t in ("image", "replace_image") and r:
        path = assets.get(str(it.get("file") or ""))
        if path and os.path.exists(path):
            try:
                c.drawImage(ImageReader(path), r[0], r[1], r[2] - r[0], r[3] - r[1], mask="auto")
            except Exception:
                pass
    elif t == "highlight":
        c.saveState()
        try:
            c.setBlendMode("Multiply")
        except Exception:
            c.setFillAlpha(0.4)
        c.setFillColorRGB(*_pdfed_rgb(it.get("color"), (1.0, 0.89, 0.30)))
        for q in (it.get("rects") or ([r] if r else []))[:500]:
            q = _pdfed_rect(q)
            if q:
                c.rect(q[0], q[1], q[2] - q[0], q[3] - q[1], stroke=0, fill=1)
        c.restoreState()
    elif t in ("underline", "strike"):
        c.saveState()
        c.setStrokeColorRGB(*color)
        for q in (it.get("rects") or ([r] if r else []))[:500]:
            q = _pdfed_rect(q)
            if not q:
                continue
            h = q[3] - q[1]
            c.setLineWidth(max(0.6, h * 0.07))
            y = q[1] + h * (0.12 if t == "underline" else 0.42)
            c.line(q[0], y, q[2], y)
        c.restoreState()
    elif t == "ink":
        c.saveState()
        c.setStrokeColorRGB(*color)
        c.setLineWidth(_pdfed_num(it.get("width"), 0.3, 40, 2))
        c.setLineCap(1)
        c.setLineJoin(1)
        for path in (it.get("paths") or [])[:300]:
            pts = [(_pdfed_num(p[0]), _pdfed_num(p[1])) for p in (path or [])[:4000] if isinstance(p, (list, tuple)) and len(p) == 2]
            if len(pts) == 1:
                pts.append((pts[0][0] + 0.01, pts[0][1]))
            if len(pts) < 2:
                continue
            p = c.beginPath()
            p.moveTo(*pts[0])
            for q in pts[1:]:
                p.lineTo(*q)
            c.drawPath(p, stroke=1, fill=0)
        c.restoreState()
    elif t in ("check", "cross", "dot") and r:
        w, h = r[2] - r[0], r[3] - r[1]
        c.saveState()
        c.setStrokeColorRGB(*color)
        c.setFillColorRGB(*color)
        c.setLineWidth(max(1.0, min(w, h) * 0.12))
        c.setLineCap(1)
        c.setLineJoin(1)
        if t == "check":
            p = c.beginPath()
            p.moveTo(r[0] + w * 0.12, r[1] + h * 0.52)
            p.lineTo(r[0] + w * 0.40, r[1] + h * 0.20)
            p.lineTo(r[0] + w * 0.88, r[1] + h * 0.84)
            c.drawPath(p, stroke=1, fill=0)
        elif t == "cross":
            c.line(r[0] + w * 0.18, r[1] + h * 0.18, r[2] - w * 0.18, r[3] - h * 0.18)
            c.line(r[0] + w * 0.18, r[3] - h * 0.18, r[2] - w * 0.18, r[1] + h * 0.18)
        else:
            c.circle(r[0] + w / 2, r[1] + h / 2, min(w, h) * 0.22, stroke=0, fill=1)
        c.restoreState()
    elif t == "redact" and r:
        c.saveState()
        c.setFillColorRGB(0, 0, 0)
        c.rect(r[0], r[1], r[2] - r[0], r[3] - r[1], stroke=0, fill=1)
        c.restoreState()
    for q in cover_rects:          # pictures that couldn't be taken out: painted over
        c.saveState()
        c.setFillColorRGB(1, 1, 1)
        c.rect(q[0], q[1], q[2] - q[0], q[3] - q[1], stroke=0, fill=1)
        c.restoreState()


_PDFED_TURNABLE = ("text", "image", "replace_image", "check", "cross", "dot")


def _pdfed_frame(c, rect, rot):
    """Turns the canvas so that (0, 0)–(w, h) is `rect` as it's seen on a page turned by `rot`
    (0, 90, 180 or 270, clockwise, as /Rotate turns it); returns (w, h)."""
    x0, y0, x1, y1 = rect
    c.translate(*{0: (x0, y0), 90: (x1, y0), 180: (x1, y1), 270: (x0, y1)}[rot])
    if rot:
        c.rotate(rot)
    return (x1 - x0, y1 - y0) if rot in (0, 180) else (y1 - y0, x1 - x0)


def _pdfed_overlay(wpage, items, cover, assets, k, total, numbers, watermark, view_rot=0, box=None):
    """One page's drawing, as a one-page PDF to lay over it; None when there's nothing to draw.
    Items added while the page was seen turned carry that turn ("rot") and are drawn upright as seen;
    page numbers and the watermark go where they're seen on the page as it will be shown (view_rot,
    and `box`: the page's new crop, if it has one)."""
    drawn = [it for it in items if it.get("type") not in ("note", "remove_image")]
    if not drawn and not cover and not numbers and not watermark:
        return None
    from reportlab.pdfgen import canvas as rl_canvas
    mb = wpage.mediabox
    cb = wpage.cropbox
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(max(float(mb.right), 1.0), max(float(mb.top), 1.0)))
    if cover:          # pictures that couldn't be taken out are painted over first, under anything new
        _pdfed_draw(c, {"type": "none"}, assets, cover)
    for it in drawn:
        rot = int(_pdfed_num(it.get("rot"), 0, 359, 0)) // 90 * 90
        r = _pdfed_rect(it.get("rect"))
        if rot and r and it.get("type") in _PDFED_TURNABLE:
            c.saveState()
            w, h = _pdfed_frame(c, r, rot)
            _pdfed_draw(c, dict(it, rect=[0, 0, w, h]), assets, [])
            c.restoreState()
        else:
            _pdfed_draw(c, it, assets, [])
    frame = box or [float(cb.left), float(cb.bottom), float(cb.right), float(cb.top)]
    vr = int(view_rot or 0) // 90 * 90 % 360
    if watermark:
        text = str(watermark.get("text") or "")[:120]
        if text.strip():
            size = _pdfed_num(watermark.get("size"), 8, 200, 60)
            fname = _pdfed_font("sans", text, True, False)
            c.saveState()
            W, H = _pdfed_frame(c, frame, vr)
            c.setFillColorRGB(*_pdfed_rgb(watermark.get("color"), (0.5, 0.5, 0.5)))
            c.setFillAlpha(_pdfed_num(watermark.get("opacity"), 0.05, 1, 0.18))
            c.translate(W / 2, H / 2)
            c.rotate(_pdfed_num(watermark.get("angle"), -180, 180, 45))
            from reportlab.pdfbase.pdfmetrics import stringWidth
            long_side = 0.8 * (W * W + H * H) ** 0.5          # a long watermark is made to fit across the page
            wide = stringWidth(text, fname, size)
            if wide > long_side:
                size = max(8, size * long_side / wide)
            c.setFont(fname, size)
            c.drawCentredString(0, -size / 3, text)
            c.restoreState()
    if numbers:
        n = k + int(_pdfed_num(numbers.get("start"), -9999, 99999, 1))
        fmt = str(numbers.get("format") or "{n}")[:60]
        label = fmt.replace("{n}", str(n)).replace("{total}", str(total + int(_pdfed_num(numbers.get("start"), -9999, 99999, 1)) - 1))
        size = _pdfed_num(numbers.get("size"), 6, 40, 11)
        pos = str(numbers.get("position") or "bottom-center")
        fname = _pdfed_font("sans", label)
        c.saveState()
        W, H = _pdfed_frame(c, frame, vr)
        y = 24 if pos.startswith("bottom") else (H - 24 - size * 0.7)
        c.setFillColorRGB(0, 0, 0)
        c.setFont(fname, size)
        if pos.endswith("left"):
            c.drawString(36, y, label)
        elif pos.endswith("right"):
            c.drawRightString(W - 36, y, label)
        else:
            c.drawCentredString(W / 2, y, label)
        c.restoreState()
    c.showPage()
    c.save()
    buf.seek(0)
    return pypdf.PdfReader(buf).pages[0]


def _pdfed_mult(m, n):
    a, b, c_, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return [a * a2 + b * c2, a * b2 + b * d2, c_ * a2 + d * c2, c_ * b2 + d * d2, e * a2 + f * c2 + e2, e * b2 + f * d2 + f2]


def _pdfed_box_of(ctm):
    pts = [(0, 0), (1, 0), (0, 1), (1, 1)]
    xs = [ctm[0] * x + ctm[2] * y + ctm[4] for x, y in pts]
    ys = [ctm[1] * x + ctm[3] * y + ctm[5] for x, y in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def _pdfed_overlap(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _pdfed_clean(wpage, image_rects, text_rects, writer):
    """Takes things out of the page's own content, so they're really gone (not just covered):
      * pictures: the drawing of each picture found in one of image_rects;
      * words: every piece of text that starts inside one of text_rects (the lines that were edited
        — their old words would otherwise still be found by search and copy).
    Text is followed through the page's text positioning (Tm, Td, TD, T*, TL, ' and "), which is all a
    start point needs. Returns the image boxes where no picture was found (to be painted over)."""
    image_rects = [r for r in image_rects if r]
    text_rects = [[r[0] - 1.5, r[1] - 2.0, r[2] + 1.5, r[3] + 2.0] for r in text_rects if r]
    if not image_rects and not text_rects:
        return []
    try:
        from pypdf.generic import ContentStream
        contents = wpage.get_contents()
        if contents is None:
            return image_rects
        cs = ContentStream(contents, writer)
        res = wpage.get("/Resources")
        res = res.get_object() if res is not None else {}
        xobjs = res.get("/XObject") if hasattr(res, "get") else None
        xobjs = xobjs.get_object() if xobjs is not None else {}
        ident = [1, 0, 0, 1, 0, 0]
        ctm, stack, found, keep, changed, dropped = ident[:], [], set(), [], False, set()
        tm, tlm, leading, rise = ident[:], ident[:], 0.0, 0.0

        def text_start():
            m = _pdfed_mult(tm, ctm)
            return m[2] * rise + m[4], m[3] * rise + m[5]

        def in_text_rects(pt):
            return any(r[0] <= pt[0] <= r[2] and r[1] <= pt[1] <= r[3] for r in text_rects)
        for operands, op in cs.operations:
            if op == b"q":
                stack.append(ctm[:])
            elif op == b"Q":
                ctm = stack.pop() if stack else ident[:]
            elif op == b"cm" and len(operands) == 6:
                ctm = _pdfed_mult([float(v) for v in operands], ctm)
            elif op == b"BT":
                tm, tlm = ident[:], ident[:]
            elif op == b"Tm" and len(operands) == 6:
                tm = [float(v) for v in operands]
                tlm = tm[:]
            elif op in (b"Td", b"TD") and len(operands) == 2:
                tx, ty = float(operands[0]), float(operands[1])
                if op == b"TD":
                    leading = -ty
                tlm = _pdfed_mult([1, 0, 0, 1, tx, ty], tlm)
                tm = tlm[:]
            elif op == b"TL" and operands:
                leading = float(operands[0])
            elif op == b"Ts" and operands:
                rise = float(operands[0])
            elif op in (b"T*", b"'", b'"'):
                tlm = _pdfed_mult([1, 0, 0, 1, 0, -leading], tlm)
                tm = tlm[:]
            if text_rects and op in (b"Tj", b"TJ", b"'", b'"') and in_text_rects(text_start()):
                changed = True
                if op in (b"'", b'"'):
                    keep.append(([], b"T*"))      # the move to the next line stays; only the words go
                continue
            if image_rects and op in (b"Do", b"INLINE IMAGE"):
                is_image = op == b"INLINE IMAGE"
                if op == b"Do" and operands:
                    xo = xobjs.get(operands[0]) if hasattr(xobjs, "get") else None
                    xo = xo.get_object() if xo is not None else None
                    is_image = bool(xo is not None and xo.get("/Subtype") == "/Image")
                if is_image:
                    box = _pdfed_box_of(ctm)
                    hit = next((i for i, r in enumerate(image_rects) if i not in found and _pdfed_overlap(box, r) > 0.6), None)
                    if hit is not None:
                        found.add(hit)
                        changed = True
                        if op == b"Do":
                            dropped.add(operands[0])
                        continue
            keep.append((operands, op))
        if changed:
            cs.operations = keep
            wpage.replace_contents(cs)
        # a picture taken out leaves the file too (not only the page's drawing): it's dropped from this
        # page's own copy of its resources — other pages sharing them keep theirs — and, no longer used
        # anywhere, it isn't written (see pdf_apply_plan)
        unused = dropped - {ops[0] for ops, o in keep if o == b"Do" and ops}
        if unused:
            from pypdf.generic import DictionaryObject, NameObject
            new_res = DictionaryObject(dict(res.items()))
            new_res[NameObject("/XObject")] = DictionaryObject({k: v for k, v in xobjs.items() if k not in unused})
            wpage[NameObject("/Resources")] = new_res
            writer._pdfed_dropped = True
        return [r for i, r in enumerate(image_rects) if i not in found]
    except Exception:
        logging.getLogger(__name__).warning("PDF editor: couldn't take something out of a page; painting over it", exc_info=True)
        return image_rects


def _pdfed_note(writer, k, it):
    from pypdf.annotations import Text
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                               NumberObject, TextStringObject)
    r = _pdfed_rect(it.get("rect"))
    if not r:
        return
    x, top = r[0], r[3]
    rgb = _pdfed_rgb(it.get("color"), (1.0, 0.84, 0.25))
    annot = Text(rect=(x, top - 22, x + 22, top), text=str(it.get("text") or "")[:8000], open=False)
    annot[NameObject("/C")] = ArrayObject([FloatObject(v) for v in rgb])
    annot[NameObject("/T")] = TextStringObject(str(it.get("author") or "Note")[:80])
    annot[NameObject("/Name")] = NameObject("/Comment")
    annot[NameObject("/F")] = NumberObject(4)
    ap = DecodedStreamObject()
    ap.set_data(("q %.3f %.3f %.3f rg 0.15 0.15 0.15 RG 1 w 1 1 20 20 re B "
                 "0.15 0.15 0.15 RG 1.2 w 5 15 m 17 15 l S 5 11 m 17 11 l S 5 7 m 13 7 l S Q" % rgb).encode("ascii"))
    ap.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
               NameObject("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(22), FloatObject(22)])})
    annot[NameObject("/AP")] = DictionaryObject({NameObject("/N"): writer._add_object(ap)})
    writer.add_annotation(k, annot)


def _pdfed_field_name(annot):
    parts, node, guard = [], annot, 0
    while node is not None and guard < 20:
        t = node.get("/T")
        if t is not None:
            parts.append(str(t))
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        guard += 1
    return ".".join(reversed(parts))


def _pdfed_field_attr(annot, key):
    node, guard = annot, 0
    while node is not None and guard < 20:
        if key in node:
            return node[key]
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
        guard += 1
    return None


def _pdfed_fill_form(writer, answers, flatten=False):
    """Writes the answers into the PDF's own form fields (matched by full name or short name): text,
    ticks (their own "on" state) and choices."""
    if not answers:
        return
    for page in writer.pages:
        annots = page.get("/Annots")
        annots = annots.get_object() if annots is not None else []
        values = {}
        for ref in annots or []:
            a = ref.get_object()
            if a.get("/Subtype") != "/Widget":
                continue
            full = _pdfed_field_name(a)
            short = full.rsplit(".", 1)[-1]
            key = full if full in answers else (short if short in answers else None)
            if key is None:
                continue
            v = answers[key]
            ft = _pdfed_field_attr(a, "/FT")
            if ft == "/Btn":
                ap = a.get("/AP")
                ap = ap.get_object() if ap is not None else {}
                states = [str(s) for s in ((ap.get("/N").get_object().keys()) if ap.get("/N") is not None else []) if str(s) != "/Off"]
                if isinstance(v, bool) or v in ("true", "false", "on", "off", "", None):
                    on = v in (True, "true", "on")
                    val = (states[0] if states else "/Yes") if on else "/Off"
                else:
                    want = "/" + str(v).lstrip("/")
                    val = want if want in states else "/Off"
                if val == "/Off" and values.get(short, "/Off") != "/Off":
                    continue        # a group of choices: the chosen button's state wins over the others' "off"
                values[short] = val
            else:
                values[short] = str(v)[:2000]
        if values:
            try:
                writer.update_page_form_field_values(page, values, auto_regenerate=False, flatten=flatten)
            except Exception:
                logging.getLogger(__name__).warning("PDF editor: a form answer couldn't be written", exc_info=True)
    try:
        writer.set_need_appearances_writer(True)
    except Exception:
        pass


def _pdfed_render(pdf_path, k, dpi, unrotated=True):
    """Page k as a PIL picture (RGB) of its visible area; with unrotated=True as stored, not as turned."""
    import pypdfium2 as pdfium
    with _PDFIUM_LOCK:                                  # 7.9: one PDFium document at a time in this process
        doc = pdfium.PdfDocument(pdf_path)
        try:
            page = doc[k]
            try:
                rot = page.get_rotation()
                if unrotated and rot:
                    page.set_rotation(0)
                img = _pdfium_picture(page, dpi, forms=True)
            finally:
                page.close()
            return img, rot
        finally:
            doc.close()


def _pdfed_ocr_layer(img, dpi, work_dir, tag):
    """An invisible, searchable text layer for a page picture (Tesseract); None when it can't be made."""
    png = os.path.join(work_dir, "ocr_%s.png" % tag)
    img.save(png, dpi=(dpi, dpi))
    base = os.path.join(work_dir, "ocr_%s" % tag)
    try:
        subprocess.run(["tesseract", png, base, "-l", "eng", "--dpi", str(dpi), "-c", "textonly_pdf=1", "pdf"],
                       capture_output=True, timeout=90, check=True)
        return pypdf.PdfReader(base + ".pdf").pages[0]
    except Exception:
        return None


def _pdfed_lay_text(page, layer, box):
    """Lays a text layer (made from a picture of the box) over the page, stretched to the box."""
    from pypdf import Transformation
    lw, lh = float(layer.mediabox.width), float(layer.mediabox.height)
    if lw <= 0 or lh <= 0:
        return
    t = Transformation().scale(box[2] / lw, box[3] / lh).translate(box[0], box[1])
    page.merge_transformed_page(layer, t)


def _pdfed_rasterize(path, pages, work_dir, dpi=200, ocr=True):
    """Turns these pages into pictures of themselves (redaction: nothing under a black box survives),
    with their visible words made searchable again. Returns the new file's path."""
    from reportlab.pdfgen import canvas as rl_canvas
    reader = pypdf.PdfReader(path)
    writer = pypdf.PdfWriter(clone_from=reader)
    for n, k in enumerate(sorted(set(pages))[:_PDFED_RASTER_PAGES]):
        src = writer.pages[k]
        cb = src.cropbox
        x0, y0, w, h = float(cb.left), float(cb.bottom), float(cb.width), float(cb.height)
        img, rot = _pdfed_render(path, k, dpi)
        jpg = os.path.join(work_dir, "raster_%d.jpg" % k)
        img.save(jpg, "JPEG", quality=90)
        buf = io.BytesIO()
        c = rl_canvas.Canvas(buf, pagesize=(w, h))
        c.drawImage(jpg, 0, 0, w, h)
        c.showPage()
        c.save()
        buf.seek(0)
        newp = pypdf.PdfReader(buf).pages[0]
        if ocr and n < _PDFED_OCR_PAGES:
            layer = _pdfed_ocr_layer(img, dpi, work_dir, "r%d" % k)
            if layer is not None:
                _pdfed_lay_text(newp, layer, (0, 0, w, h))
        added = writer.insert_page(newp, k)
        if rot:
            added.rotate(rot)
        writer.remove_page(k + 1)
    out = os.path.join(work_dir, "rasterized.pdf")
    with open(out, "wb") as f:
        writer.write(f)
    return out


def pdf_has_text(path, k):
    try:
        with pdfplumber.open(path) as pdf:
            return len((pdf.pages[k].extract_text() or "").strip()) >= 12
    except Exception:
        return True


def _pdfed_ocr(writer, path, work_dir, dpi=200):
    """Makes scanned pages searchable: pages with no words of their own get Tesseract's invisible
    text layer over them (the page itself isn't changed). Returns how many pages were done."""
    done = 0
    for k, page in enumerate(writer.pages):
        if done >= _PDFED_OCR_PAGES:
            break
        if pdf_has_text(path, k):
            continue
        img, _rot = _pdfed_render(path, k, dpi)
        layer = _pdfed_ocr_layer(img, dpi, work_dir, "o%d" % k)
        if layer is None:
            continue
        cb = page.cropbox
        _pdfed_lay_text(page, layer, (float(cb.left), float(cb.bottom), float(cb.width), float(cb.height)))
        done += 1
    return done


def pdf_plan_needs_pro(plan):
    """Whether this plan uses a Pro tool: redaction, or a password / limits on what readers may do."""
    if not isinstance(plan, dict):
        return False
    if any(isinstance(it, dict) and it.get("type") == "redact" for it in (plan.get("items") or [])):
        return True
    out = plan.get("output") or {}
    perms = out.get("permissions") or {}
    return bool(out.get("password")) or any(v is False for v in perms.values()) if isinstance(perms, dict) else bool(out.get("password"))


def pdf_apply_plan(src_path, plan, out_dir, assets=None, password=None):
    """The PDF editor's Save: the original PDF plus the editor's plan → the edited PDF.
    Returns (path, notes) — notes says what couldn't be done in full (e.g. OCR page limit)."""
    from pypdf.constants import UserAccessPermissions as UAP
    assets = assets or {}
    notes = []
    if not isinstance(plan, dict):
        raise PdfEditError("The changes couldn't be read — please try again.")
    os.makedirs(out_dir, exist_ok=True)

    sources = [src_path] + [assets.get(str(n)) for n in (plan.get("sources") or [])[:20]]
    readers, src_encrypted = [], False
    for k, p in enumerate(sources):
        if not p or not os.path.exists(p):
            raise PdfEditError("A PDF you added is missing — please add it again.")
        r = _safe_load(pypdf.PdfReader, p)
        if r.is_encrypted:
            ok = False
            for pw in ([password] if (k == 0 and password) else []) + [""]:
                try:
                    if r.decrypt(pw):
                        ok = True
                        break
                except Exception:
                    pass
            if not ok:
                raise PdfEditError("This PDF has a password — type it to open the file." if k == 0
                                   else "A PDF you added has a password — open it on its own and save it first.")
            if k == 0:
                src_encrypted = True
        readers.append(r)

    pages = plan.get("pages")
    if not isinstance(pages, list) or not pages:
        raise PdfEditError("There are no pages left to save.")
    if len(pages) > _PDFED_MAX_PAGES:
        raise PdfEditError(f"That's more than {_PDFED_MAX_PAGES} pages — please split the PDF first.")

    # ---- the pages, in their new order (runs from one file go in together: links and forms keep working)
    plain_order = all(isinstance(p, dict) and not p.get("blank") and int(_pdfed_num(p.get("src"), 0, 99, 0)) == 0
                      and int(_pdfed_num(p.get("i"), 0, 1e6, -1)) == n for n, p in enumerate(pages)) \
        and len(pages) == len(readers[0].pages)
    if plain_order:
        writer = pypdf.PdfWriter(clone_from=readers[0])
    else:
        writer = pypdf.PdfWriter()
        seg = {"src": None, "pages": []}

        def flush():
            if seg["pages"]:
                writer.append(readers[seg["src"]], pages=list(seg["pages"]), import_outline=False)
            seg["src"], seg["pages"] = None, []
        for p in pages:
            if not isinstance(p, dict):
                raise PdfEditError("The changes couldn't be read — please try again.")
            if p.get("blank"):
                flush()
                writer.add_blank_page(_pdfed_num(p.get("w"), 72, 14400, 595.3), _pdfed_num(p.get("h"), 72, 14400, 841.9))
                continue
            s = int(_pdfed_num(p.get("src"), 0, len(readers) - 1, 0))
            i = int(_pdfed_num(p.get("i"), 0, 1e6, 0))
            if i >= len(readers[s].pages):
                raise PdfEditError("The changes refer to a page that isn't in the file.")
            if seg["src"] != s:
                flush()
                seg["src"] = s
            seg["pages"].append(i)
        flush()
    if len(writer.pages) != len(pages):
        raise PdfEditError("The pages couldn't be put together — please try again.")

    # ---- what's drawn on each page
    items = [it for it in (plan.get("items") or []) if isinstance(it, dict)]
    if len(items) > _PDFED_MAX_ITEMS:
        raise PdfEditError("That's a lot of changes for one save — please save part of them first.")
    by_page = {}
    for it in items:
        by_page.setdefault(int(_pdfed_num(it.get("page"), -1, 1e6, -1)), []).append(it)
    out_opts = plan.get("output") if isinstance(plan.get("output"), dict) else {}
    numbers = out_opts.get("page_numbers") if isinstance(out_opts.get("page_numbers"), dict) else None
    watermark = out_opts.get("watermark") if isinstance(out_opts.get("watermark"), dict) else None
    redact_pages, note_items = [], []
    total = len(writer.pages)
    for k in range(total):
        wpage = writer.pages[k]
        its = by_page.get(k, [])
        drops = [_pdfed_rect(it.get("rect")) for it in its if it.get("type") in ("remove_image", "replace_image")]
        edited = [_pdfed_rect(it.get("rect")) for it in its if it.get("type") == "edit"]
        cover = _pdfed_clean(wpage, drops, edited, writer) if (drops or edited) else []
        p = pages[k]
        rot = (int(_pdfed_num(p.get("rotate"), -3600, 3600, 0)) // 90 * 90) % 360
        crop = _pdfed_rect(p.get("crop"))
        if not (crop and crop[2] - crop[0] >= 18 and crop[3] - crop[1] >= 18):
            crop = None
        try:
            seen = (int(wpage.rotation or 0) + rot) % 360
        except Exception:
            seen = rot
        overlay = _pdfed_overlay(wpage, its, cover, assets, k, total, numbers, watermark, view_rot=seen, box=crop)
        if overlay is not None:
            wpage.merge_page(overlay)
        for it in its:
            if it.get("type") == "note":
                note_items.append((k, it))
            elif it.get("type") == "redact":
                redact_pages.append(k)
        if rot:
            wpage.rotate(rot)
        if crop:
            from pypdf.generic import RectangleObject
            wpage.cropbox = RectangleObject(crop)
    if getattr(writer, "_pdfed_dropped", False):
        try:
            writer.compress_identical_objects(remove_identicals=False, remove_orphans=True)
        except Exception:
            logging.getLogger(__name__).warning("PDF editor: unused pictures couldn't be left out of the file", exc_info=True)
    for k, it in note_items[:500]:
        try:
            _pdfed_note(writer, k, it)
        except Exception:
            logging.getLogger(__name__).warning("PDF editor: a note couldn't be added", exc_info=True)
    form = plan.get("form")
    if isinstance(form, dict) and form:
        _pdfed_fill_form(writer, dict(list(form.items())[:1000]), flatten=bool(plan.get("flatten_form")))

    stage = os.path.join(out_dir, "stage_a.pdf")
    with open(stage, "wb") as f:
        writer.write(f)

    # ---- redaction: those pages become pictures of themselves (their words searchable again)
    if redact_pages:
        if len(set(redact_pages)) > _PDFED_RASTER_PAGES:
            raise PdfEditError(f"Redaction works on up to {_PDFED_RASTER_PAGES} pages at a time — please save in parts.")
        stage = _pdfed_rasterize(stage, redact_pages, out_dir)

    ocr = bool(out_opts.get("ocr"))
    compress = bool(out_opts.get("compress"))
    pw = out_opts.get("password")
    perms = out_opts.get("permissions") if isinstance(out_opts.get("permissions"), dict) else {}
    keep_old_pw = src_encrypted and "password" not in out_opts and password
    protect = None
    if pw or keep_old_pw or any(v is False for v in perms.values()):
        flags = UAP(0xFFFFFFFC)          # everything allowed (the reserved bits set, as the PDF rules ask)
        if perms.get("print") is False:
            flags &= ~(UAP.PRINT | UAP.PRINT_TO_REPRESENTATION)
        if perms.get("copy") is False:
            flags &= ~(UAP.EXTRACT | UAP.EXTRACT_TEXT_AND_GRAPHICS)
        if perms.get("edit") is False:
            flags &= ~(UAP.MODIFY | UAP.ADD_OR_MODIFY | UAP.ASSEMBLE_DOC | UAP.FILL_FORM_FIELDS)
        protect = (str(pw if pw else (password if keep_old_pw else ""))[:128], flags)
    groups = _pdfed_groups(out_opts.get("split"), total)

    final = os.path.join(out_dir, "edited.pdf")
    if not (ocr or compress or protect):
        os.replace(stage, final)
    else:
        writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(stage))
        if ocr:
            done = _pdfed_ocr(writer, stage, out_dir)
            if done >= _PDFED_OCR_PAGES:
                notes.append(f"The first {_PDFED_OCR_PAGES} scanned pages were made searchable — save again to do more.")
        if compress:
            for page in writer.pages:
                for img in page.images:
                    try:
                        img.replace(img.image, quality=int(_pdfed_num(out_opts.get("quality"), 20, 95, 65)))
                    except Exception:
                        continue
                try:
                    page.compress_content_streams()
                except Exception:
                    pass
            try:
                writer.compress_identical_objects()
            except Exception:
                pass
        if protect and not groups:
            writer.encrypt(user_password=protect[0], owner_password=os.urandom(16).hex(), permissions_flag=protect[1], algorithm="AES-256")
        with open(final, "wb") as f:
            writer.write(f)
        if compress and os.path.getsize(final) > os.path.getsize(stage) and not ((protect and not groups) or ocr):
            os.replace(stage, final)        # compressing didn't make it smaller: the uncompressed one is kept
    if groups:
        return _pdfed_split(final, groups, out_dir, protect), notes
    return final, notes


def _pdfed_groups(raw, total):
    """The editor's 'split': lists of page numbers (from 0, in the saved order), one list per file."""
    if raw is None or raw == []:
        return None
    if not isinstance(raw, list):
        raise PdfEditError("The split couldn't be read — please try again.")
    groups = []
    for g in raw[:500]:
        if not isinstance(g, list):
            raise PdfEditError("The split couldn't be read — please try again.")
        idx = []
        for v in g[:_PDFED_MAX_PAGES]:
            try:
                n = int(v)
            except (TypeError, ValueError):
                raise PdfEditError("The split couldn't be read — please try again.")
            if not 0 <= n < total:
                raise PdfEditError("The split refers to a page that isn't in the file.")
            idx.append(n)
        if idx:
            groups.append(idx)
    if len(groups) < 2:
        raise PdfEditError("Splitting needs at least two parts.")
    return groups


def _pdfed_split(path, groups, out_dir, protect=None):
    """The edited PDF as several files — one per group of pages, each protected like the whole would be.
    Files are named 'page N.pdf' when every part is a single page, otherwise 'part N.pdf'."""
    reader = pypdf.PdfReader(path)
    singles = all(len(g) == 1 for g in groups)
    used, out = set(), []
    for n, g in enumerate(groups, 1):
        w = pypdf.PdfWriter()
        w.append(reader, pages=list(g), import_outline=False)
        if protect:
            w.encrypt(user_password=protect[0], owner_password=os.urandom(16).hex(), permissions_flag=protect[1], algorithm="AES-256")
        name = ("page %d.pdf" % (g[0] + 1)) if singles else ("part %d.pdf" % n)
        if name in used:
            name = "part %d.pdf" % n
        used.add(name)
        p = os.path.join(out_dir, "split-" + name)
        with open(p, "wb") as f:
            w.write(f)
        out.append(p)
    return out


def pdf_to_images(src_path, out_dir, dpi=150, max_pages=60, password=None):
    """Each page as a JPG picture (as it's shown, turned pages included). Returns the paths."""
    import pypdfium2 as pdfium
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for k in range(max_pages + 1):
        # 7.9: one page drawn at a time under PDFium's lock (it is not safe in two threads at once); the picture is saved
        # outside it, so two people's PDFs take turns page by page instead of one waiting for the other's whole file
        with _PDFIUM_LOCK:
            try:
                doc = pdfium.PdfDocument(src_path, password=password or None)
            except Exception:
                raise PdfEditError("This PDF couldn't be opened — if it has a password, type it first.")
            try:
                n = len(doc)
                if n > max_pages:
                    raise PdfEditError(f"That's more than {max_pages} pages — please split the PDF first.")
                if k >= n:
                    break
                page = doc[k]
                try:
                    img = _pdfium_picture(page, dpi)
                finally:
                    page.close()
            finally:
                doc.close()
        p = os.path.join(out_dir, "page-%03d.jpg" % (k + 1))
        img.save(p, "JPEG", quality=88)
        out.append(p)
    return out


# ======================= 3.1: the Word editor (R17) =======================
# Opening: the .docx as the blocks the editor shows — paragraphs (their words in runs, with the look each
# run really has), tables, pictures — and, kept exactly as they are, the things that can't be typed over
# safely ("atoms": footnote marks, fields, shapes, equations, page breaks). Paragraphs with tracked
# changes or comments, a table of contents and content controls are shown but not editable here.
# Every block has an id from its place in the file, so the same file read again gives the same ids.
# Saving: the same file plus the editor's list of blocks. A block sent back by its id alone is kept
# exactly; a changed paragraph is rebuilt from its own properties and its runs' own properties (fonts
# and sizes kept), with only what was changed set; a new paragraph copies the one it came from. The rest
# of the file — headers, footers, footnotes, comments, styles, settings — is left as it was.
import base64 as _wd_b64
import copy as _wd_copy
import hashlib as _wd_hash
import io as _wd_io


class WordEditError(ConversionError):
    pass


_WD_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_WD_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_WD_V = "urn:schemas-microsoft-com:vml"
_WD_MATH = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_WD_MAX_BLOCKS = 8000
_WD_MAX_PICS = 80
_WD_PIC_BUDGET = 9 * 1024 * 1024
_WD_OFFER = ["Title", "Subtitle", "Heading1", "Heading2", "Heading3", "Caption", "TOCHeading",   # 3.15: captions, a contents title
             "NoSpacing", "Heading4", "Quote", "IntenseQuote", "ListParagraph"]                  # 5.8: Word's other everyday styles
_WD_BAD = "The changes don't match this file — please open it again."
_WD_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow",
                 "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern",
                 "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
                 "em", "lang", "eastAsianLayout", "specVanish", "oMath", "rPrChange"]
_WD_PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
                 "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
                 "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid",
                 "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
                 "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr", "pPrChange"]
_WD_TBLPR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize", "tblW", "jc",
                   "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption",
                   "tblDescription", "tblPrChange"]
_WD_TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar", "textDirection",
                  "tcFitText", "vAlign", "hideMark", "headers", "cellIns", "cellDel", "cellMerge", "tcPrChange"]
# 5.8: the looks a table can be given in the editor: which lines it has (t l b r: its edges; h, v: between rows, columns)
_WD_TBL_LOOKS = {"grid": "t l b r h v", "lines": "t b h", "academic": "t b", "banded": "t b h", "none": ""}
_WD_TSIDES = (("t", ("top",)), ("l", ("left", "start")), ("b", ("bottom",)), ("r", ("right", "end")), ("h", ("insideH",)), ("v", ("insideV",)))
_WD_ALIGN = {"center": "center", "right": "right", "end": "right", "both": "justify", "distribute": "justify",
             "lowKashida": "justify", "mediumKashida": "justify", "highKashida": "justify", "thaiDistribute": "justify"}


def _wd_qn(tag):
    from docx.oxml.ns import qn
    return qn(tag)


def _wd_tag(el):
    """(namespace URI, local name) of an element ('' for comments and the like)."""
    t = el.tag
    if not isinstance(t, str) or not t.startswith("{"):
        return ("", "")
    uri, local = t[1:].split("}", 1)
    return (uri, local)


def _wd_is(el, local, uri=_WD_W):
    return _wd_tag(el) == (uri, local)


def _wd_val(el, attr="w:val", default=None):
    if el is None:
        return default
    v = el.get(_wd_qn(attr))
    return default if v is None else v


def _wd_toggle(el):
    """<w:b/> and the like: None when absent, else on — unless its value says off."""
    if el is None:
        return None
    return (el.get(_wd_qn("w:val")) or "true").lower() not in ("0", "false", "off", "none")


def _wd_num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _wd_text(el):
    out = []
    for e in el.iter():
        uri, t = _wd_tag(e)
        if (uri == _WD_W and t == "t") or (uri == _WD_MATH and t == "t"):
            out.append(e.text or "")
        elif uri == _WD_W and t == "tab":
            out.append(" ")
    return "".join(out).strip()


def _wd_new(tag, **attrs):
    from docx.oxml import OxmlElement
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(_wd_qn("w:" + k), str(v))
    return e


def _wd_drop(parent, local):
    for e in parent.findall(_wd_qn("w:" + local)):
        parent.remove(e)


def _wd_place(parent, el, order):
    """Puts `el` into a properties element where the file format wants it (Word is strict about the order)."""
    uri, local = _wd_tag(el)
    _wd_drop(parent, local)
    rank = order.index(local) if local in order else len(order)
    for i, c in enumerate(parent):
        cu, cl = _wd_tag(c)
        cr = order.index(cl) if (cu == _WD_W and cl in order) else len(order) + 1
        if cr > rank:
            parent.insert(i, el)
            return el
    parent.append(el)
    return el


def _wd_clean(text):
    import re
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]", "", str(text or ""))[:100000]


def _wd_href(h):
    h = str(h or "").strip()[:2000]
    low = h.lower()
    if low.startswith(("http://", "https://", "mailto:", "tel:")) or (h.startswith("#") and len(h) > 1):
        return h
    return None


def _wd_load(path):
    from docx import Document
    try:
        return Document(path)
    except Exception:
        raise WordEditError("This Word file couldn't be opened — it may be damaged, or not a .docx file.")


def _wd_sig(path, doc):
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            return _wd_hash.sha256(z.read(str(doc.part.partname).lstrip("/"))).hexdigest()[:32]
    except Exception:
        return ""


_WD_TEMPLATE = []


def _wd_template():
    if not _WD_TEMPLATE:
        from docx import Document
        _WD_TEMPLATE.append(Document())
    return _WD_TEMPLATE[0]


class _WdStyles:
    def __init__(self, doc):
        self.root = doc.styles.element
        self.el, self.default_p = {}, None
        for s in self.root.findall(_wd_qn("w:style")):
            sid = s.get(_wd_qn("w:styleId"))
            if not sid:
                continue
            self.el[sid] = s
            if s.get(_wd_qn("w:type")) == "paragraph" and (s.get(_wd_qn("w:default")) or "").lower() in ("1", "true", "on"):
                self.default_p = sid
        dd = self.root.find(_wd_qn("w:docDefaults"))
        self.rpr0 = dd.find(_wd_qn("w:rPrDefault") + "/" + _wd_qn("w:rPr")) if dd is not None else None
        self.ppr0 = dd.find(_wd_qn("w:pPrDefault") + "/" + _wd_qn("w:pPr")) if dd is not None else None
        self.theme = _wd_theme_fonts(doc)

    def chain(self, sid):
        out, seen = [], set()
        while sid and sid in self.el and sid not in seen:
            seen.add(sid)
            out.append(self.el[sid])
            sid = _wd_val(self.el[sid].find(_wd_qn("w:basedOn")))
        return out

    def name(self, sid):
        s = self.el.get(sid)
        return _wd_val(s.find(_wd_qn("w:name")) if s is not None else None) or sid

    def font(self, e):
        for a in ("w:ascii", "w:hAnsi"):
            v = e.get(_wd_qn(a))
            if v:
                return v
        for a in ("w:asciiTheme", "w:hAnsiTheme"):
            v = e.get(_wd_qn(a))
            if v:
                return self.theme.get("major" if v.startswith("major") else "minor")
        return None

    def rlayers(self, pstyle, rpr=None, rstyle=None):
        out = [rpr] if rpr is not None else []
        if rstyle is None and rpr is not None:
            rstyle = _wd_val(rpr.find(_wd_qn("w:rStyle")))
        for s in self.chain(rstyle) + self.chain(pstyle or self.default_p):
            x = s.find(_wd_qn("w:rPr"))
            if x is not None:
                out.append(x)
        if self.rpr0 is not None:
            out.append(self.rpr0)
        return out

    def players(self, pstyle, ppr=None):
        out = [ppr] if ppr is not None else []
        for s in self.chain(pstyle or self.default_p):
            x = s.find(_wd_qn("w:pPr"))
            if x is not None:
                out.append(x)
        if self.ppr0 is not None:
            out.append(self.ppr0)
        return out

    def look(self, layers):
        """How words look: bold, italic, underline, strike-out, size (pt), font, colour, highlight, raised/lowered."""
        def first(tag, fn):
            for L in layers:
                e = L.find(_wd_qn("w:" + tag))
                if e is not None:
                    v = fn(e)
                    if v is not None:
                        return v
            return None
        sz = first("sz", lambda e: _wd_num(e.get(_wd_qn("w:val"))))
        col = first("color", lambda e: "" if (e.get(_wd_qn("w:val")) or "auto").lower() == "auto" else e.get(_wd_qn("w:val")).upper())
        hl = first("highlight", lambda e: "" if (e.get(_wd_qn("w:val")) or "none") == "none" else e.get(_wd_qn("w:val")))
        va = first("vertAlign", lambda e: {"superscript": "sup", "subscript": "sub"}.get(e.get(_wd_qn("w:val")) or "", ""))
        uk = first("u", lambda e: e.get(_wd_qn("w:val")) or "single")
        sp = first("spacing", lambda e: _wd_num(e.get(_wd_qn("w:val"))))
        return {"b": bool(first("b", _wd_toggle)), "i": bool(first("i", _wd_toggle)),
                "u": bool(uk and uk != "none"),
                "s": bool(first("strike", _wd_toggle) or first("dstrike", _wd_toggle)),
                "sz": round(sz / 2.0, 2) if sz else 10.0, "f": first("rFonts", self.font),
                "c": col or None, "hl": hl or None, "va": va or None, "caps": bool(first("caps", _wd_toggle)),
                # 5.8: small capitals, a double strike-out, the kind of underline (double, thick, dotted…), the space
                # between letters in points
                "sc": bool(first("smallCaps", _wd_toggle)), "ds": bool(first("dstrike", _wd_toggle)),
                "uk": uk if uk in _WD_UNDERLINES and uk != "single" else None, "sp": round(sp / 20.0, 2) if sp else None}

    def plook(self, layers):
        def attr(tag, a):
            for L in layers:
                e = L.find(_wd_qn("w:" + tag))
                if e is not None and e.get(_wd_qn("w:" + a)) is not None:
                    return e.get(_wd_qn("w:" + a))
            return None

        def child(tag, sub):
            for L in layers:
                e = L.find(_wd_qn("w:" + tag))
                s = e.find(_wd_qn("w:" + sub)) if e is not None else None
                if s is not None:
                    return _wd_val(s)
            return None
        line, rule = _wd_num(attr("spacing", "line")), attr("spacing", "lineRule") or "auto"
        hang = _wd_num(attr("ind", "hanging"))
        first_line = -hang if hang else _wd_num(attr("ind", "firstLine"), 0.0)
        return {"align": _WD_ALIGN.get(attr("jc", "val") or "", "left"),
                "before": _wd_num(attr("spacing", "before"), 0.0) / 20.0, "after": _wd_num(attr("spacing", "after"), 0.0) / 20.0,
                "line": (round(line / 240.0, 3) if rule == "auto" else -round(line / 20.0, 2)) if line else None,
                "left": _wd_num(attr("ind", "left") or attr("ind", "start"), 0.0) / 20.0, "first": (first_line or 0.0) / 20.0,
                "num": child("numPr", "numId"), "ilvl": int(_wd_num(child("numPr", "ilvl"), 0) or 0),
                # 5.8: the right indent, and whether the line spacing is exact or at least (the line is negative then)
                "right": _wd_num(attr("ind", "right") or attr("ind", "end"), 0.0) / 20.0,
                "rule": "atLeast" if (line and rule == "atLeast") else ("exact" if line and rule != "auto" else None)}

    def list_of(self, pstyle):
        """The list a paragraph style makes its paragraphs part of: (numId, level), or None."""
        pl = self.plook(self.players(pstyle))
        return (pl["num"], pl["ilvl"]) if pl["num"] and pl["num"] != "0" else None


def _wd_theme_fonts(doc):
    out = {"minor": None, "major": None}
    try:
        from docx.oxml import parse_xml
        for rel in doc.part.rels.values():
            if rel.reltype.endswith("/theme") and not rel.is_external:
                root = parse_xml(rel.target_part.blob)
                a = "http://schemas.openxmlformats.org/drawingml/2006/main"
                for kind in ("minor", "major"):
                    e = root.find(".//{%s}%sFont/{%s}latin" % (a, kind, a))
                    if e is not None:
                        out[kind] = e.get("typeface")
    except Exception:
        pass
    return out


class _WdNumbering:
    def __init__(self, doc, create=False):
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        self.root = None
        try:
            self.root = doc.part.part_related_by(RT.NUMBERING).element
        except KeyError:
            if create:
                self.root = doc.part.numbering_part.element
        self.made = {}
        self.read()

    def read(self):
        self.abstract, self.nums = {}, {}
        if self.root is None:
            return
        for a in self.root.findall(_wd_qn("w:abstractNum")):
            self.abstract[a.get(_wd_qn("w:abstractNumId"))] = a
        for n in self.root.findall(_wd_qn("w:num")):
            over = {}
            for o in n.findall(_wd_qn("w:lvlOverride")):
                so = o.find(_wd_qn("w:startOverride"))
                if so is not None:
                    over[int(_wd_num(o.get(_wd_qn("w:ilvl")), 0))] = int(_wd_num(_wd_val(so), 1))
            self.nums[n.get(_wd_qn("w:numId"))] = (_wd_val(n.find(_wd_qn("w:abstractNumId"))), over)

    def level(self, num_id, ilvl):
        """(format, text, start) of one level of a list — e.g. ('decimal', '%1.', 1) or ('bullet', '•', 1)."""
        got = self.nums.get(str(num_id))
        a = self.abstract.get(got[0]) if got else None
        if a is None:
            return None
        for lv in a.findall(_wd_qn("w:lvl")):
            if int(_wd_num(lv.get(_wd_qn("w:ilvl")), 0)) == ilvl:
                return (_wd_val(lv.find(_wd_qn("w:numFmt")), default="decimal"), _wd_val(lv.find(_wd_qn("w:lvlText")), default=""),
                        got[1].get(ilvl, int(_wd_num(_wd_val(lv.find(_wd_qn("w:start"))), 1))))
        return None

    def kind(self, num_id):
        lv = self.level(num_id, 0)
        return None if lv is None else ("bullet" if lv[0] in ("bullet", "none") else "number")

    def pick(self, kind, num):
        """The list a paragraph goes in: the one asked for, or a list of the right kind (a numbered list
        asked for as new starts again at 1)."""
        num = str(num) if num is not None else ""
        if num in self.nums and self.kind(num) == kind:
            return num
        if num in self.made:
            return self.made[num]
        abstract = next((self.nums[n][0] for n in sorted(self.nums, key=lambda v: int(_wd_num(v, 0))) if self.kind(n) == kind), None)
        if kind == "bullet" and abstract is not None:
            got = next(n for n in sorted(self.nums, key=lambda v: int(_wd_num(v, 0))) if self.kind(n) == "bullet")
            self.made[num] = got
            return got
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        if abstract is None:
            abstract = str(max([int(_wd_num(a, 0)) for a in self.abstract] + [0]) + 1)
            levels = []
            for i in range(9):
                if kind == "bullet":
                    ch = ["•", "◦", "▪"][i % 3]
                    levels.append('<w:lvl w:ilvl="%d"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="%s"/><w:lvlJc w:val="left"/>'
                                  '<w:pPr><w:ind w:left="%d" w:hanging="360"/></w:pPr></w:lvl>' % (i, ch, 720 * (i + 1)))
                else:
                    fmt = ["decimal", "lowerLetter", "lowerRoman"][i % 3]
                    levels.append('<w:lvl w:ilvl="%d"><w:start w:val="1"/><w:numFmt w:val="%s"/><w:lvlText w:val="%%%d."/><w:lvlJc w:val="left"/>'
                                  '<w:pPr><w:ind w:left="%d" w:hanging="360"/></w:pPr></w:lvl>' % (i, fmt, i + 1, 720 * (i + 1)))
            el = parse_xml('<w:abstractNum %s w:abstractNumId="%s"><w:multiLevelType w:val="hybridMultilevel"/>%s</w:abstractNum>'
                           % (nsdecls("w"), abstract, "".join(levels)))
            first_num = self.root.find(_wd_qn("w:num"))
            if first_num is not None:
                first_num.addprevious(el)
            else:
                self.root.append(el)
        nid = str(max([int(_wd_num(n, 0)) for n in self.nums] + [0]) + 1)
        el = parse_xml('<w:num %s w:numId="%s"><w:abstractNumId w:val="%s"/>%s</w:num>' % (
            nsdecls("w"), nid, abstract, '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>' if kind == "number" else ""))
        nums = self.root.findall(_wd_qn("w:num"))
        if nums:
            nums[-1].addnext(el)
        else:
            self.root.append(el)
        self.read()
        self.made[num] = nid
        return nid


_WD_NOTE_RT = {"foot": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes",
               "end": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/endnotes"}
_WD_NOTE_CT = {"foot": "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
               "end": "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"}
_WD_NOTE_STYLES = {
    "FootnoteText": '<w:style w:type="paragraph" w:styleId="FootnoteText"><w:name w:val="footnote text"/><w:basedOn w:val="Normal"/><w:uiPriority w:val="99"/><w:unhideWhenUsed/>'
                    '<w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr></w:style>',
    "FootnoteReference": '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/><w:basedOn w:val="DefaultParagraphFont"/>'
                         '<w:uiPriority w:val="99"/><w:unhideWhenUsed/><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>',
    "EndnoteText": '<w:style w:type="paragraph" w:styleId="EndnoteText"><w:name w:val="endnote text"/><w:basedOn w:val="Normal"/><w:uiPriority w:val="99"/><w:unhideWhenUsed/>'
                   '<w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr></w:style>',
    "EndnoteReference": '<w:style w:type="character" w:styleId="EndnoteReference"><w:name w:val="endnote reference"/><w:basedOn w:val="DefaultParagraphFont"/>'
                        '<w:uiPriority w:val="99"/><w:unhideWhenUsed/><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'}


# ---------------------------------------------------------------- 5.8: the person's sources, as Word keeps them
# Word keeps a document's sources in a part of its own (customXml, the "bibliography" namespace): its References >
# Manage Sources lists them. Write keeps the person's sources there too, so Word shows them, and so they come back when
# the file is opened in Write again. Each field is one Word knows; a source Write did not change keeps its own element
# (with every field Word gave it).
_WD_BIB = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"
_WD_BIB_TYPES = {"book": "Book", "chapter": "BookSection", "article": "JournalArticle", "web": "InternetSite",
                 "report": "Report", "thesis": "Report"}
_WD_BIB_FROM = {"Book": "book", "ElectronicSource": "book", "BookSection": "chapter", "JournalArticle": "article",
                "ArticleInAPeriodical": "article", "ConferenceProceedings": "article", "InternetSite": "web",
                "DocumentFromInternetSite": "web", "Report": "report"}
_WD_DEG_WORDS = {"phd": "Doctoral dissertation", "masters": "Master’s thesis", "bachelors": "Bachelor’s thesis"}
_WD_BIB_STYLES = {"apa": "APA 7", "harvard": "Harvard", "mla": "MLA 9", "chicago": "Chicago (author-date)",
                  "ieee": "IEEE", "vancouver": "Vancouver"}
_WD_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]


def _wd_bq(local):
    return "{%s}%s" % (_WD_BIB, local)


def _wd_sources_part(doc):
    """(part, root) of the document's sources, or (None, None)."""
    from lxml import etree
    for rel in list(doc.part.rels.values()):
        if rel.is_external or not str(rel.reltype).endswith("/customXml"):
            continue
        part = rel.target_part
        try:
            root = _safe_xml(part.blob)
        except Exception:
            continue
        if root.tag == _wd_bq("Sources"):
            return part, root
    return None, None


def _wd_bib_text(el, local):
    x = el.find(_wd_bq(local))
    return re.sub(r"\s+", " ", x.text or "").strip()[:400] if x is not None and x.text else ""


def _wd_bib_names(el, role):
    """The people (or the organisation) of one role ("Author", "Editor") of a source."""
    holder = el.find(_wd_bq("Author"))
    r = holder.find(_wd_bq(role)) if holder is not None else None
    if r is None:
        return []
    corp = r.find(_wd_bq("Corporate"))
    if corp is not None and (corp.text or "").strip():
        return [{"o": re.sub(r"\s+", " ", corp.text).strip()[:200]}]
    out = []
    for per in r.iter(_wd_bq("Person")):
        f = _wd_bib_text(per, "Last")
        g = " ".join(x for x in (_wd_bib_text(per, "First"), _wd_bib_text(per, "Middle")) if x)
        if f or g:
            out.append({"f": f[:120], "g": g[:120]})
        if len(out) >= 60:
            break
    return out


def _wd_sources_view(doc):
    """{"style": one of Write's styles or "", "list": [source]} from the file, or None."""
    part, root = _wd_sources_part(doc)
    if root is None:
        return None
    name = (root.get("StyleName") or "").lower()
    style = next((k for k, v in (("apa", "apa"), ("harvard", "harvard"), ("mla", "mla"), ("chicago", "chicago"),
                                 ("ieee", "ieee"), ("vancouver", "vancouver")) if name.startswith(k)), "")
    out = []
    for el in root.findall(_wd_bq("Source"))[:500]:
        tag = re.sub(r"[^A-Za-z0-9_]", "", _wd_bib_text(el, "Tag"))[:40]
        if not tag or any(x["id"] == tag for x in out):
            continue
        st = _wd_bib_text(el, "SourceType")
        kind = _WD_BIB_FROM.get(st, "report")
        if kind == "report" and _wd_bib_text(el, "ThesisType"):
            kind = "thesis"
        v = {"id": tag, "type": kind, "au": _wd_bib_names(el, "Author"), "title": _wd_bib_text(el, "Title"),
             "year": _wd_bib_text(el, "Year")[:12]}
        if st not in _WD_BIB_FROM:
            v["wtype"] = st[:40]
        for key, local in (("vol", "Volume"), ("iss", "Issue"), ("pages", "Pages"), ("edn", "Edition"), ("pub", "Publisher"),
                           ("place", "City"), ("url", "URL"), ("doi", "DOI"), ("rno", "StandardNumber"), ("inst", "Institution"),
                           ("deg", "ThesisType")):
            t = _wd_bib_text(el, local)
            if t:
                v[key] = t
        cont = {"article": ("JournalName", "PeriodicalTitle", "ConferenceName"), "chapter": ("BookTitle",),
                "web": ("InternetSiteTitle", "ProductionCompany")}.get(kind, ())
        for local in cont:
            t = _wd_bib_text(el, local)
            if t:
                v["cont"] = t
                break
        if v.get("deg"):                         # Word's words for the degree back to Write's codes (its styles word them)
            low = v["deg"].lower()
            v["deg"] = ("phd" if re.search(r"doctor|ph\.?\s?d|dissertation", low) else "masters" if low.startswith("master")
                        else "bachelors" if low.startswith("bachelor") else v["deg"])
        if kind == "chapter":
            ed = _wd_bib_names(el, "Editor")
            if ed:
                v["ed"] = ed
        y, m, d = _wd_bib_text(el, "YearAccessed"), _wd_bib_text(el, "MonthAccessed"), _wd_bib_text(el, "DayAccessed")
        if re.fullmatch(r"\d{4}", y):
            mi = next((i + 1 for i, n in enumerate(_WD_MONTHS) if m and n.lower().startswith(m.lower()[:3])), None)
            if mi is None and re.fullmatch(r"\d{1,2}", m or ""):
                mi = int(m)
            if mi and 1 <= mi <= 12 and re.fullmatch(r"\d{1,2}", d or "") and 1 <= int(d) <= 31:
                v["acc"] = "%s-%02d-%02d" % (y, mi, int(d))
        ro = _wd_bib_text(el, "RefOrder")
        if ro.isdigit():
            v["n"] = int(ro)
        out.append(v)
    return {"style": style, "list": out}


def _wd_sources_el(v, n):
    """One source as Word's bibliography writes it."""
    from lxml import etree
    import uuid
    S = lambda local, parent=None, text=None: (etree.SubElement(parent, _wd_bq(local)) if parent is not None
                                                else etree.Element(_wd_bq(local)))
    el = S("Source")

    def put(local, text):
        text = re.sub(r"\s+", " ", str(text or "")).strip()[:400]
        if text:
            S(local, el).text = text

    kind = v.get("type") if v.get("type") in _WD_BIB_TYPES else "book"
    put("Tag", v["id"])
    put("SourceType", _WD_BIB_TYPES[kind])
    put("Guid", "{%s}" % str(uuid.uuid4()).upper())

    def names(role, lst):
        lst = [a for a in (lst or []) if isinstance(a, dict)][:60]
        if not lst:
            return
        holder = el.find(_wd_bq("Author"))
        if holder is None:
            holder = S("Author", el)
        r = S(role, holder)
        if lst[0].get("o"):
            S("Corporate", r).text = re.sub(r"\s+", " ", str(lst[0]["o"]))[:200]
            return
        nl = S("NameList", r)
        for a in lst:
            per = S("Person", nl)
            if str(a.get("f") or "").strip():
                S("Last", per).text = re.sub(r"\s+", " ", str(a["f"])).strip()[:120]
            if str(a.get("g") or "").strip():
                S("First", per).text = re.sub(r"\s+", " ", str(a["g"])).strip()[:120]

    names("Author", v.get("au"))
    if kind == "chapter":
        names("Editor", v.get("ed"))
    put("Title", v.get("title"))
    put("Year", v.get("year"))
    cont = {"article": "JournalName", "chapter": "BookTitle", "web": "InternetSiteTitle"}.get(kind)
    if cont:
        put(cont, v.get("cont"))
    for key, local in (("vol", "Volume"), ("iss", "Issue"), ("pages", "Pages"), ("edn", "Edition"), ("pub", "Publisher"),
                       ("place", "City"), ("url", "URL"), ("doi", "DOI"), ("rno", "StandardNumber")):
        put(local, v.get(key))
    if kind == "thesis":
        put("Institution", v.get("inst"))
        # the words Word's own styles print ("Master’s thesis"), not Write's short code for them
        put("ThesisType", _WD_DEG_WORDS.get(v.get("deg"), v.get("deg")) or "Thesis")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(v.get("acc") or ""))
    if m and 1 <= int(m.group(2)) <= 12:
        put("YearAccessed", m.group(1))
        put("MonthAccessed", _WD_MONTHS[int(m.group(2)) - 1])
        put("DayAccessed", str(int(m.group(3))))
    if n:
        put("RefOrder", n)
    return el


def _wd_sources_save(doc, data):
    """The person's sources into the file (or out of it, when there are none left). data: {"style", "list"}; a source
    with "keep" (not changed in Write) keeps the file's own element when it has one."""
    from lxml import etree
    import copy as _cp
    from docx.opc.part import Part
    from docx.opc.packuri import PackURI
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        return
    part, root = _wd_sources_part(doc)
    old = {}
    if root is not None:
        for el in root.findall(_wd_bq("Source")):
            old.setdefault(re.sub(r"[^A-Za-z0-9_]", "", _wd_bib_text(el, "Tag")), el)
    new = etree.Element(_wd_bq("Sources"), nsmap={"b": _WD_BIB, None: _WD_BIB})
    style = _WD_BIB_STYLES.get(str(data.get("style") or ""))
    if style:
        new.set("StyleName", style)
    elif root is not None and root.get("StyleName"):
        new.set("StyleName", root.get("StyleName"))
    if root is not None:
        for a in ("SelectedStyle", "Version", "URI"):
            if root.get(a) and not style:
                new.set(a, root.get(a))
    seen = set()
    for v in data["list"][:500]:
        if not isinstance(v, dict):
            continue
        tag = re.sub(r"[^A-Za-z0-9_]", "", str(v.get("id") or ""))[:40]
        if not tag or tag in seen:
            continue
        seen.add(tag)
        v = dict(v, id=tag)
        n = v.get("n") if isinstance(v.get("n"), int) and 0 < v.get("n") < 10000 else None
        if v.get("keep") and tag in old:
            el = _cp.deepcopy(old[tag])
            ro = el.find(_wd_bq("RefOrder"))
            if n and ro is not None:
                ro.text = str(n)
            new.append(el)
        else:
            new.append(_wd_sources_el(v, n))
    blob = etree.tostring(new, xml_declaration=True, encoding="UTF-8", standalone=True)
    if part is not None:
        part._blob = blob
        return
    if not len(new):
        return
    pkg = doc.part.package
    names = {str(p.partname) for p in pkg.iter_parts()}
    i = 1
    while "/customXml/item%d.xml" % i in names or "/customXml/itemProps%d.xml" % i in names:
        i += 1
    import uuid
    item = Part(PackURI("/customXml/item%d.xml" % i), "application/xml", blob, pkg)
    props = Part(PackURI("/customXml/itemProps%d.xml" % i), "application/vnd.openxmlformats-officedocument.customXmlProperties+xml",
                 ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n<ds:datastoreItem ds:itemID="{%s}" '
                  'xmlns:ds="http://schemas.openxmlformats.org/officeDocument/2006/customXml"><ds:schemaRefs>'
                  '<ds:schemaRef ds:uri="%s"/></ds:schemaRefs></ds:datastoreItem>' % (str(uuid.uuid4()).upper(), _WD_BIB)).encode("utf-8"), pkg)
    item.relate_to(props, RT.CUSTOM_XML_PROPS)
    doc.part.relate_to(item, RT.CUSTOM_XML)


class _WdNotes:
    """5.8: a document's footnotes (kind "foot") or endnotes ("end"): their words by id; a new note added at the end with
    Word's own look (the note's number in its reference style, a space, the words); a note's words rewritten; notes no
    longer referred to anywhere taken away. The part (and its separator line) is made when a document has none yet."""

    def __init__(self, doc, kind):
        self.doc, self.kind = doc, kind
        self.tag = "footnote" if kind == "foot" else "endnote"
        self.part, self.root = None, None
        for rel in doc.part.rels.values():
            if rel.reltype == _WD_NOTE_RT[kind] and not rel.is_external:
                self.part = rel.target_part
                break
        if self.part is not None:
            el = getattr(self.part, "_element", None)
            self.root = el if el is not None else _safe_xml(self.part.blob)

    def notes(self):
        if self.root is None:
            return []
        return [n for n in self.root.findall(_wd_qn("w:" + self.tag)) if n.get(_wd_qn("w:type")) not in ("separator", "continuationSeparator", "continuationNotice")]

    def texts(self):
        out = {}
        for n in self.notes():
            out[str(n.get(_wd_qn("w:id")))] = "\n".join(_wd_ptext(p).strip() for p in n.findall(_wd_qn("w:p"))).strip()[:4000]
        return out

    def ensure(self):
        if self.root is not None:
            return
        from docx.opc.part import Part
        from docx.opc.packuri import PackURI
        w = _WD_W
        sep = ('<w:%s w:type="separator" w:id="-1"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:separator/></w:r></w:p></w:%s>'
               '<w:%s w:type="continuationSeparator" w:id="0"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:continuationSeparator/></w:r></w:p></w:%s>'
               % (self.tag, self.tag, self.tag, self.tag))
        xml = '<w:%ss xmlns:w="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">%s</w:%ss>' % (self.tag, w, sep, self.tag)
        name = "/word/%ss.xml" % self.tag
        self.part = Part(PackURI(name), _WD_NOTE_CT[self.kind], xml.encode("utf-8"), self.doc.part.package)
        self.doc.part.relate_to(self.part, _WD_NOTE_RT[self.kind])
        self.root = _safe_xml(self.part.blob)
        # Word's settings name the two separator notes
        try:
            st = self.doc.settings.element
            tag = self.tag + "Pr"
            if st.find(_wd_qn("w:" + tag)) is None:
                pr = _wd_new("w:" + tag)
                for i in ("-1", "0"):
                    pr.append(_wd_new("w:" + self.tag, id=i))
                later = _WD_SETTINGS_AFTER[_WD_SETTINGS_AFTER.index(tag) + 1:] if tag in _WD_SETTINGS_AFTER else _WD_SETTINGS_AFTER
                after = [st.find(_wd_qn("w:" + t)) for t in later if st.find(_wd_qn("w:" + t)) is not None]
                if after:
                    after[0].addprevious(pr)
                else:
                    st.append(pr)
        except Exception:
            pass

    def styles(self):
        root = self.doc.styles.element
        have = {x.get(_wd_qn("w:styleId")) for x in root.findall(_wd_qn("w:style"))}
        for sid in (("FootnoteText", "FootnoteReference") if self.kind == "foot" else ("EndnoteText", "EndnoteReference")):
            if sid not in have:
                root.append(etree.fromstring('<w:styles xmlns:w="%s">%s</w:styles>' % (_WD_W, _WD_NOTE_STYLES[sid]))[0])

    def _content(self, note, text):
        ref = "FootnoteReference" if self.kind == "foot" else "EndnoteReference"
        ptxt = "FootnoteText" if self.kind == "foot" else "EndnoteText"
        for c in list(note):
            note.remove(c)
        for i, line in enumerate((_wd_clean(text)[:4000].split("\n") or [""])[:40]):
            p = _wd_new("w:p")
            ppr = _wd_new("w:pPr")
            ppr.append(_wd_new("w:pStyle", val=ptxt))
            p.append(ppr)
            if i == 0:
                r = _wd_new("w:r")
                rpr = _wd_new("w:rPr")
                rpr.append(_wd_new("w:rStyle", val=ref))
                r.append(rpr)
                r.append(_wd_new("w:" + self.tag + "Ref"))
                p.append(r)
                line = " " + line
            r = _wd_new("w:r")
            t = _wd_new("w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = line
            r.append(t)
            p.append(r)
            note.append(p)

    def add(self, text):
        self.ensure()
        self.styles()
        ids = [int(_wd_num(n.get(_wd_qn("w:id")), 0) or 0) for n in self.root.findall(_wd_qn("w:" + self.tag))]
        nid = str(max(ids + [0]) + 1)
        note = _wd_new("w:" + self.tag, id=nid)
        self._content(note, text)
        self.root.append(note)
        return nid

    def rewrite(self, nid, text):
        for n in self.notes():
            if str(n.get(_wd_qn("w:id"))) == str(nid):
                self._content(n, text)
                return True
        return False

    def tidy(self, body_root):
        """Notes no longer referred to from the document are taken away, as Word takes them away."""
        if self.root is None:
            return
        used = {str(r.get(_wd_qn("w:id"))) for r in body_root.iter(_wd_qn("w:" + self.tag + "Reference"))}
        for n in self.notes():
            if str(n.get(_wd_qn("w:id"))) not in used:
                self.root.remove(n)

    def save(self):
        if self.part is not None and getattr(self.part, "_element", None) is None:
            self.part._blob = etree.tostring(self.root, xml_declaration=True, encoding="UTF-8", standalone=True)


class _WdCtx:
    """What a Word file has, by id: blocks, paragraphs, the runs words come from, atoms, bookmarks."""

    def __init__(self, doc, view=True, assets=None):
        self.doc, self.view, self.assets = doc, view, assets or {}
        self.styles = _WdStyles(doc)
        self.blocks, self.paras, self.runs, self.atoms, self.marks, self.locked = {}, {}, {}, {}, {}, set()
        self.field_open, self.notes, self.endnotes, self.pics, self.pic_bytes = 0, 0, 0, 0, 0
        self.used_styles, self.used_lists = set(), set()
        self._num, self.link_rids, self.known_links = None, {}, set()

    def numbering(self, create=False):
        if self._num is None or (create and self._num.root is None):
            self._num = _WdNumbering(self.doc, create=create)
        return self._num

    def notes_of(self, kind):
        """5.8: the footnotes or endnotes part (made on first use)."""
        if not hasattr(self, "_notes"):
            self._notes = {}
        if kind not in self._notes:
            self._notes[kind] = _WdNotes(self.doc, kind)
        return self._notes[kind]

    def note_view(self, kind, x, label):
        """5.8: a note's mark: its number, which note it is, and its words (Write lists them under the document)."""
        nid = str(x.get(_wd_qn("w:id")) or "")
        v = {"k": "note", "label": label, "nt": kind, "fn": nid}
        try:
            words = self.notes_of(kind).texts().get(nid)
            if words is not None:
                v["text"] = words
        except Exception:
            pass
        return v

    # ---------------------------------------------------------------- reading
    def link_target(self, h):
        rid = h.get(_wd_qn("r:id"))
        if rid:
            rel = self.doc.part.rels.get(rid)
            if rel is not None and rel.is_external:
                self.known_links.add(rel.target_ref)
                return rel.target_ref
        anchor = h.get(_wd_qn("w:anchor"))
        return "#" + anchor if anchor else None

    def preview(self, rid):
        if not self.view or not rid or self.pics >= _WD_MAX_PICS:
            return None
        part = self.doc.part.related_parts.get(rid)
        blob = getattr(part, "blob", None)
        if not blob:
            return None
        try:
            from PIL import Image
            im = Image.open(_wd_io.BytesIO(blob))
            im.load()
            if max(im.size) > 1200:
                im.thumbnail((1200, 1200))
            buf = _wd_io.BytesIO()
            if im.mode in ("RGBA", "LA", "P"):
                im.convert("RGBA").save(buf, "PNG", optimize=True)
                mime = "image/png"
            else:
                im.convert("RGB").save(buf, "JPEG", quality=80)
                mime = "image/jpeg"
        except Exception:
            return None
        data = buf.getvalue()
        if self.pic_bytes + len(data) > _WD_PIC_BUDGET:
            return None
        self.pic_bytes += len(data)
        self.pics += 1
        return "data:%s;base64,%s" % (mime, _wd_b64.b64encode(data).decode("ascii"))

    def atom_view(self, x):
        uri, t = _wd_tag(x)
        if (uri, t) in ((_WD_W, "drawing"), (_WD_W, "pict"), (_WD_MC, "AlternateContent"), (_WD_W, "object")):
            blip = x.find(".//" + _wd_qn("a:blip"))
            rid = blip.get(_wd_qn("r:embed")) or blip.get(_wd_qn("r:link")) if blip is not None else None
            if rid is None:
                vimg = x.find(".//{%s}imagedata" % _WD_V)
                rid = vimg.get(_wd_qn("r:id")) if vimg is not None else None
            ext = x.find(".//" + _wd_qn("wp:extent"))
            out = {"k": "chip", "label": "Picture"}
            if ext is not None:
                out["w"] = round(_wd_num(ext.get("cx"), 0) / 12700.0, 1)
                out["h"] = round(_wd_num(ext.get("cy"), 0) / 12700.0, 1)
            if x.find(".//" + _wd_qn("wp:anchor")) is not None:
                out["float"] = True
            dp = x.find(".//" + _wd_qn("wp:docPr"))     # 5.8: the picture's words for people who can't see it
            if dp is not None and (dp.get("descr") or "").strip():
                out["alt"] = _wd_alt_clean(dp.get("descr"))
            if rid is None:
                gd = x.find(".//" + _wd_qn("a:graphicData"))
                uri2 = (gd.get("uri") or "") if gd is not None else ""
                txt = _wd_text(x)
                out["label"] = ("Text box: " + txt[:80]) if txt else ("Chart" if "chart" in uri2 else ("Diagram" if "diagram" in uri2 else
                                                                                                        ("Embedded object" if t == "object" else "Shape")))
                return out
            src = self.preview(rid)
            if src:
                out.update({"k": "img", "src": src})
            return out
        if (uri, t) == (_WD_W, "footnoteReference"):
            self.notes += 1
            return self.note_view("foot", x, str(self.notes))
        if (uri, t) == (_WD_W, "endnoteReference"):
            self.endnotes += 1
            return self.note_view("end", x, "i ii iii iv v vi vii viii ix x".split()[(self.endnotes - 1) % 10])
        if (uri, t) == (_WD_W, "br"):
            return {"k": "break", "label": "Page break" if x.get(_wd_qn("w:type")) == "page" else "Column break"}
        if (uri, t) in ((_WD_MATH, "oMath"), (_WD_MATH, "oMathPara")):
            return {"k": "math", "label": _wd_text(x)[:200] or "Equation"}
        if (uri, t) == (_WD_W, "fldSimple"):
            return {"k": "field", "label": _wd_text(x)[:200] or _wd_field_word(x.get(_wd_qn("w:instr")))}
        if (uri, t) == (_WD_W, "sdt"):              # 5.8: a citation made in Write, or one of Word's own
            spr = x.find(_wd_qn("w:sdtPr"))
            tag = (_wd_val(spr.find(_wd_qn("w:tag"))) or "") if spr is not None else ""
            if tag.startswith("ah58c|"):
                return {"k": "cite", "c": tag[:400], "label": _wd_text(x)[:400] or "Citation"}
            if spr is not None and spr.find(_wd_qn("w:citation")) is not None:
                instr = " ".join([i.text or "" for i in x.iter(_wd_qn("w:instrText"))] +
                                 [f.get(_wd_qn("w:instr")) or "" for f in x.iter(_wd_qn("w:fldSimple"))])
                tags = [a or b for a, b in re.findall(r"CITATION\s+([^\s\\]+)|\\m\s+([^\s\\]+)", instr)]
                return {"k": "cite-w", "tags": [t2[:60] for t2 in tags[:20]], "label": _wd_text(x)[:400] or "Citation"}
        if (uri, t) == (_WD_W, "sym"):
            return {"k": "chip", "label": "◆"}
        if (uri, t) == (_WD_W, "ptab"):
            return {"k": "chip", "label": "⇥"}
        return {"k": "chip", "label": _wd_text(x)[:200] or "•"}

    def items(self, parent, ppr, href=None):
        """A paragraph's content as one flat list: (kind, value, run properties, link, element)."""
        out = []
        for c in parent:
            if c is ppr:
                continue
            uri, t = _wd_tag(c)
            if uri != _WD_W:
                out.append(("xel", None, None, None, c))
            elif t == "r":
                rpr = c.find(_wd_qn("w:rPr"))
                for x in c:
                    if x is rpr:
                        continue
                    xu, xt = _wd_tag(x)
                    if xu == _WD_W and xt == "t":
                        out.append(("t", x.text or "", rpr, href, x))
                    elif xu == _WD_W and xt == "tab":
                        out.append(("t", "\t", rpr, href, x))
                    elif xu == _WD_W and (xt == "cr" or (xt == "br" and x.get(_wd_qn("w:type")) in (None, "textWrapping"))):
                        out.append(("t", "\n", rpr, href, x))
                    elif xu == _WD_W and xt == "softHyphen":
                        out.append(("t", "­", rpr, href, x))
                    elif xu == _WD_W and xt == "noBreakHyphen":
                        out.append(("t", "‑", rpr, href, x))
                    elif xu == _WD_W and xt == "lastRenderedPageBreak":
                        continue
                    elif xu == _WD_W and xt == "fldChar":
                        out.append(("fld", x.get(_wd_qn("w:fldCharType")), rpr, href, x))
                    elif xu == _WD_W and xt == "instrText":
                        out.append(("instr", x.text or "", rpr, href, x))
                    elif xu == _WD_W and xt in ("commentReference",):
                        out.append(("lock", "comments", rpr, href, x))
                    elif xu == _WD_W and xt in ("delText", "delInstrText"):
                        out.append(("lock", "changes", rpr, href, x))
                    else:
                        out.append(("x", None, rpr, href, x))
            elif t == "hyperlink" and href is None and self.simple_link(c):
                out.extend(self.items(c, None, href=self.link_target(c) or ""))
            elif t in ("bookmarkStart", "bookmarkEnd"):
                out.append(("mark", None, None, None, c))
            elif t in ("proofErr", "permStart", "permEnd"):
                continue
            elif t in ("ins", "del", "moveFrom", "moveTo", "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"):
                out.append(("lock", "changes", None, None, c))
            elif t in ("commentRangeStart", "commentRangeEnd"):
                out.append(("lock", "comments", None, None, c))
            else:
                out.append(("xel", None, None, None, c))
        return out

    @staticmethod
    def simple_link(h):
        for r in h:
            uri, t = _wd_tag(r)
            if uri == _WD_W and t == "proofErr":
                continue
            if uri != _WD_W or t != "r":
                return False
            for x in r:
                xu, xt = _wd_tag(x)
                if xu != _WD_W or xt not in ("rPr", "t", "tab", "cr", "br", "softHyphen", "noBreakHyphen", "lastRenderedPageBreak"):
                    return False
                if xt == "br" and x.get(_wd_qn("w:type")) not in (None, "textWrapping"):
                    return False
        return True

    def para(self, p, pid):
        self.blocks[pid] = self.paras[pid] = p
        ppr = p.find(_wd_qn("w:pPr"))
        pstyle = _wd_val(ppr.find(_wd_qn("w:pStyle")) if ppr is not None else None)
        if pstyle not in self.styles.el:
            pstyle = self.styles.default_p
        why = "field" if self.field_open > 0 else None
        toc = getattr(self, "toc_kind", None) if self.field_open > 0 else None    # 3.15: inside a table of contents
        if ppr is not None:
            prpr = ppr.find(_wd_qn("w:rPr"))
            if ppr.find(_wd_qn("w:pPrChange")) is not None or (prpr is not None and any(
                    prpr.find(_wd_qn("w:" + t)) is not None for t in ("ins", "del", "moveFrom", "moveTo"))):
                why = why or "changes"
        items = self.items(p, ppr)
        pieces, marks, k, i, n = [], [], 0, 0, len(items)
        base = self.styles.look(self.styles.rlayers(pstyle)) if self.view else None
        while i < n:
            kind, val, rpr, href, x = items[i]
            if kind == "mark":
                marks.append(x)
                i += 1
                continue
            if kind == "lock":
                why = why or val
                i += 1
                continue
            o = "%s:%d" % (pid, k)
            if kind == "fld" and val == "begin":
                depth, j = 0, i
                while j < n:
                    if items[j][0] == "fld" and items[j][1] == "begin":
                        depth += 1
                    elif items[j][0] == "fld" and items[j][1] == "end":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                fi = _wd_group_instr(items, i)     # 3.15: what the field is
                if depth > 0:                      # it goes on into the next paragraphs (a table of contents)
                    why = why or "field"
                    if not toc and re.match(r"\s*TOC\b", fi, re.I):
                        toc = self.toc_kind = _wd_toc_kind(fi)
                    break
                group = items[i:j + 1]
                if re.match(r"\s*TOC\b", fi, re.I):      # 3.15: a table of contents all in one paragraph (one entry)
                    why = why or "field"
                    toc = toc or _wd_toc_kind(fi)
                self.atoms[o] = ("items", group)
                if self.view:
                    v = {"a": o, "k": "field", "label": _wd_field_label(group)}
                    m_seq = re.match(r"\s*SEQ\s+\"?([^\s\"\\]+)", fi, re.I)
                    if m_seq:                      # 3.15: a caption's number (SEQ Table): the editor numbers it live
                        v["seq"] = m_seq.group(1)[:40]
                    pieces.append(v)
                k += 1
                i = j + 1
                continue
            if kind == "fld" and val == "end" and self.field_open > 0:
                self.field_open -= 1
                why = why or "field"
                i += 1
                continue
            if kind == "t":
                text, j = val, i + 1
                while j < n and items[j][0] == "t" and items[j][2] is rpr and items[j][3] == href:
                    text += items[j][1]
                    j += 1
                self.runs[o] = rpr
                if self.view:
                    look = self.styles.look(self.styles.rlayers(pstyle, rpr))
                    piece = {"x": text, "o": o}
                    if href:
                        piece["h"] = href
                    for key in ("b", "i", "u", "s"):
                        if look[key] != base[key]:
                            piece[key] = look[key]
                    for key in ("sz", "f", "c", "hl", "va"):
                        if look[key] != base[key] and look[key] is not None:
                            piece[key] = look[key]
                    dc = rpr.find(_wd_qn("w:color")) if rpr is not None else None
                    if dc is not None and (dc.get(_wd_qn("w:val")) or "auto").lower() != "auto":
                        piece["dc"] = dc.get(_wd_qn("w:val")).upper()
                    if look["caps"]:
                        piece["caps"] = True
                    for key in ("sc", "ds"):              # 5.8
                        if look[key] != base[key]:
                            piece[key] = look[key]
                    for key in ("uk", "sp"):
                        if look[key] != base[key] and look[key] is not None:
                            piece[key] = look[key]
                    pieces.append(piece)
                k += 1
                i = j
                continue
            # anything else is kept exactly as it is
            self.atoms[o] = ("items", [items[i]]) if kind in ("x", "fld", "instr") else ("els", [x])
            if self.view:
                v = self.atom_view(x) if kind in ("x", "xel") else {"k": "field", "label": "Field"}
                v["a"] = o
                pieces.append(v)
            k += 1
            i += 1
        # the rest of a field that started earlier still counts its ends
        while i < n:
            if items[i][0] == "fld" and items[i][1] == "begin":
                self.field_open += 1
            elif items[i][0] == "fld" and items[i][1] == "end" and self.field_open > 0:
                self.field_open -= 1
            i += 1
        self.marks[pid] = marks
        if why:
            self.locked.add(pid)
        if self.field_open <= 0:
            self.toc_kind = None
        if not self.view:
            return None
        self.used_styles.add(pstyle)
        blk = {"id": pid, "t": "p", "style": pstyle, "runs": pieces}
        if why:
            blk["locked"] = why
            blk["text"] = _wd_text(p)[:3000]
            tx = _wd_ptext(p)
            if "\t" in tx:
                blk["tx"] = tx[:3000]           # 3.15: its tabs, for a table of contents' dotted line to the page
        if toc:
            blk["toc"] = toc[0]
            if toc[1]:
                blk["lab"] = toc[1]
        if ppr is not None:
            d = self.styles.plook([ppr])
            if ppr.find(_wd_qn("w:jc")) is not None:
                blk["align"] = d["align"]
            if ppr.find(_wd_qn("w:ind")) is not None:
                blk["ind"] = [d["left"], d["first"]]
            if ppr.find(_wd_qn("w:spacing")) is not None:
                full = self.styles.plook(self.styles.players(pstyle, ppr))
                blk["sp"] = [full["before"], full["after"], full["line"]]
            if ppr.find(_wd_qn("w:sectPr")) is not None:
                blk["sect"] = True
                # 3.15: the kind of section break: the next section starts on a new page unless it's "continuous"
                blk["st"] = _wd_val(ppr.find(_wd_qn("w:sectPr")).find(_wd_qn("w:type"))) or "nextPage"
        tsp = getattr(self, "tsp_stack", None) and self.tsp_stack[-1]
        if tsp and "sp" not in blk and not any(s.find(_wd_qn("w:pPr") + "/" + _wd_qn("w:spacing")) is not None for s in self.styles.chain(pstyle)):
            blk["sp"] = [tsp["before"], tsp["after"], tsp["line"] or 1.0]     # 3.15: in a table, its style's spacing
        lay = self.styles.players(pstyle, ppr)
        for key, tag in (("kn", "keepNext"), ("kl", "keepLines"), ("pbb", "pageBreakBefore")):   # 3.15
            if _wd_first_on(lay, tag):
                blk[key] = True
        # 5.8: what the Paragraph window shows and the page draws
        if ppr is not None:
            d5 = self.styles.plook([ppr])
            if d5["right"]:
                blk["ri"] = d5["right"]
            if "sp" in blk and blk["sp"][2] and blk["sp"][2] < 0:
                blk["lr"] = self.styles.plook(lay)["rule"] or "exact"
        bd = _wd_borders(lay)
        if bd:
            blk["bdr"] = bd
        shd = _wd_shading(lay)
        if shd:
            blk["shd"] = shd
        if not _wd_widow(lay):
            blk["wc"] = False
        if _wd_first_on(lay, "contextualSpacing"):
            blk["cs"] = True
        pl = self.styles.plook(self.styles.players(pstyle, ppr))
        if pl["num"] and pl["num"] != "0":
            lv = self.numbering().level(pl["num"], pl["ilvl"])
            if lv is not None:
                self.used_lists.add(pl["num"])
                blk["list"] = {"kind": "bullet" if lv[0] in ("bullet", "none") else "number", "level": pl["ilvl"], "num": pl["num"]}
        return blk

    def table(self, tbl, tid):
        self.blocks[tid] = tbl
        why = None
        tsp = None                                 # 3.15: the table style's paragraph spacing
        tpr = tbl.find(_wd_qn("w:tblPr"))
        tsid = _wd_val(tpr.find(_wd_qn("w:tblStyle")) if tpr is not None else None)
        for st in self.styles.chain(tsid):
            sp_ = st.find(_wd_qn("w:pPr") + "/" + _wd_qn("w:spacing"))
            if sp_ is not None:
                tsp = self.styles.plook([st.find(_wd_qn("w:pPr"))])
                break
        if not hasattr(self, "tsp_stack"):
            self.tsp_stack = []
        self.tsp_stack.append(tsp)
        if any(_wd_tag(c)[1] in ("sdt", "customXml") for c in tbl) or tbl.find(_wd_qn("w:tblPr") + "/" + _wd_qn("w:tblPrChange")) is not None:
            why = "controls"
        rows = []
        trs = [c for c in tbl if _wd_is(c, "tr")]
        for r, tr in enumerate(trs):
            if any(_wd_tag(c)[1] in ("sdt", "customXml") for c in tr):
                why = why or "controls"
            trpr = tr.find(_wd_qn("w:trPr"))
            col = int(_wd_num(_wd_val(trpr.find(_wd_qn("w:gridBefore")) if trpr is not None else None), 0) or 0)
            cells = []
            for c, tc in enumerate([x for x in tr if _wd_is(x, "tc")]):
                tcpr = tc.find(_wd_qn("w:tcPr"))
                span = int(_wd_num(_wd_val(tcpr.find(_wd_qn("w:gridSpan")) if tcpr is not None else None), 1) or 1)
                vm = tcpr.find(_wd_qn("w:vMerge")) if tcpr is not None else None
                cell = {"r": r, "c": c, "col": col, "span": span, "blocks": self.container(tc, "%s.%d.%d." % (tid, r, c))}
                if vm is not None:
                    cell["vm"] = "restart" if (vm.get(_wd_qn("w:val")) or "") == "restart" else "continue"
                shd = tcpr.find(_wd_qn("w:shd")) if tcpr is not None else None
                if shd is not None and (shd.get(_wd_qn("w:fill")) or "auto").lower() not in ("auto", "ffffff"):
                    cell["fill"] = shd.get(_wd_qn("w:fill")).upper()
                tcb = tcpr.find(_wd_qn("w:tcBorders")) if tcpr is not None else None
                if tcb is not None:                # 5.8: a cell's own lines (on, or taken off)
                    on, off = [], []
                    for k, sides in _WD_TSIDES[:4]:
                        e = next((tcb.find(_wd_qn("w:" + x)) for x in sides if tcb.find(_wd_qn("w:" + x)) is not None), None)
                        if e is not None:
                            (off if (e.get(_wd_qn("w:val")) or "nil") in ("nil", "none") else on).append(k)
                    if on:
                        cell["bd"] = " ".join(on)
                    if off:
                        cell["bn"] = " ".join(off)
                va = _wd_val(tcpr.find(_wd_qn("w:vAlign")) if tcpr is not None else None)
                if va in ("center", "bottom"):
                    cell["va"] = va
                cells.append(cell)
                col += span
            rows.append(cells)
        self.tsp_stack.pop()
        if why:
            self.locked.add(tid)
        if not self.view:
            return None
        for r, cells in enumerate(rows):          # merged cells, as rows they cover
            for cell in cells:
                if cell.get("vm") == "restart":
                    n = 1
                    for below in rows[r + 1:]:
                        if any(x.get("vm") == "continue" and x["col"] == cell["col"] for x in below):
                            n += 1
                        else:
                            break
                    cell["rows"] = n
        blk = {"id": tid, "t": "table", "rows": rows}
        # 5.8: the table's own lines (Word's "Normal Table" has none: then the editor draws faint guides, as Word does)
        layers = [tpr] + [st.find(_wd_qn("w:tblPr")) for st in self.styles.chain(tsid)]
        blk["tb"] = _wd_tbl_lines(layers)
        if trs and trs[0].find(_wd_qn("w:trPr") + "/" + _wd_qn("w:tblHeader")) is not None:
            blk["hdr"] = True
        if why:
            blk["locked"] = why
        return blk

    def container(self, parent, prefix):
        out = []
        for n, el in enumerate(parent):
            uri, t = _wd_tag(el)
            if uri != _WD_W:
                continue
            bid = prefix + str(n)
            if t == "p":
                b = self.para(el, bid)
            elif t == "tbl":
                b = self.table(el, bid)
            elif t in ("sdt", "customXml", "altChunk"):
                self.blocks[bid] = el
                self.locked.add(bid)
                b = self.locked_view(el, bid) if self.view else None
            else:
                continue
            if b is not None:
                out.append(b)
            if len(self.blocks) > _WD_MAX_BLOCKS:
                raise WordEditError("This document is too long to edit here — more than %d paragraphs." % _WD_MAX_BLOCKS)
        return out

    def locked_view(self, el, bid):
        """3.15: a block kept as it is, as it reads: line by line (each paragraph's style and words, tabs kept), and
        whether it's a table of contents or a list of tables or figures (Word's gallery, or the TOC field inside)."""
        b = {"id": bid, "t": "locked", "text": _wd_text(el)[:3000], "why": "control"}
        lines = []
        for p in el.iter(_wd_qn("w:p")):
            if len(lines) >= 400:
                break
            ppr = p.find(_wd_qn("w:pPr"))
            sid = _wd_val(ppr.find(_wd_qn("w:pStyle")) if ppr is not None else None)
            if sid not in self.styles.el:
                sid = self.styles.default_p
            if sid:
                self.used_styles.add(sid)
            line = {"s": sid, "x": _wd_ptext(p)[:600]}
            jc = _wd_val(ppr.find(_wd_qn("w:jc")) if ppr is not None else None)
            if jc:
                line["al"] = _WD_ALIGN.get(jc, "left")
            lines.append(line)
        if lines:
            b["lines"] = lines
        gal = el.find(".//" + _wd_qn("w:docPartGallery"))
        gv = (_wd_val(gal) or "") if gal is not None else ""
        instr = next((x.text for x in el.iter(_wd_qn("w:instrText")) if re.match(r"\s*TOC\b", x.text or "", re.I)), None)
        if "Table of Contents" in gv or instr:
            kind, lab = _wd_toc_kind(instr or "")
            b["toc"] = kind
            if lab:
                b["lab"] = lab
        elif "Bibliograph" in gv:
            b["bib"] = True
        return b

    # ---------------------------------------------------------------- writing
    def ensure_style(self, sid):
        if sid in self.styles.el:
            return
        if sid == "Bibliography":                 # 5.8: a list of references (Word's own style name; a hanging indent)
            st = _wd_new("w:style", type="paragraph", styleId="Bibliography")
            st.append(_wd_new("w:name", val="Bibliography"))
            base = self.styles.default_p
            if base:
                st.append(_wd_new("w:basedOn", val=base))
                st.append(_wd_new("w:next", val=base))
            st.append(_wd_new("w:uiPriority", val="37"))
            st.append(_wd_new("w:unhideWhenUsed"))
            ppr = _wd_new("w:pPr")
            ppr.append(_wd_new("w:ind", left="720", hanging="720"))
            st.append(ppr)
            self.styles.root.append(st)
            self.styles.el[sid] = st
            return
        tpl = _wd_template().styles.element
        todo, have = [sid], dict((s.get(_wd_qn("w:styleId")), s) for s in tpl.findall(_wd_qn("w:style")))
        if sid not in have:
            raise WordEditError("That style isn't in this document — please choose another.")
        while todo:
            s = todo.pop()
            if s in self.styles.el or s not in have:
                continue
            copy = _wd_copy.deepcopy(have[s])
            self.styles.root.append(copy)
            self.styles.el[s] = copy
            for ref in ("w:basedOn", "w:link", "w:next"):
                v = _wd_val(copy.find(_wd_qn(ref)))
                if v and v not in self.styles.el:
                    todo.append(v)

    def build(self, items, used, within=None):
        out = []
        if not isinstance(items, list):
            raise WordEditError(_WD_BAD)
        for it in items[:_WD_MAX_BLOCKS * 2]:
            if not isinstance(it, dict):
                raise WordEditError(_WD_BAD)
            bid = it.get("id")
            if bid is not None:
                bid = str(bid)
                el = self.blocks.get(bid)
                if el is None or bid in used or (within and not (bid.startswith(within) and "." not in bid[len(within):])) \
                        or (not within and "." in bid):
                    raise WordEditError(_WD_BAD)
                used.add(bid)
                if "p" in it:
                    if not _wd_is(el, "p") or bid in self.locked:
                        raise WordEditError(_WD_BAD)
                    self.fill(el, it["p"], bid)
                elif "rows" in it:                 # 5.8: rows or columns added or taken away
                    if not _wd_is(el, "tbl") or bid in self.locked:
                        raise WordEditError(_WD_BAD)
                    cx = self.restructure(el, bid, it, used)
                    self.table_look(el, dict(it, cellx=dict(it.get("cellx") or {}, **cx)))
                elif "cells" in it or any(k in it for k in ("look", "hdr", "eq", "cellx")):
                    if not _wd_is(el, "tbl") or bid in self.locked:
                        raise WordEditError(_WD_BAD)
                    self.cells(el, bid, it.get("cells") or {}, used)
                    self.table_look(el, it)        # 5.8
                out.append((el, bid))
                continue
            if "tbl" in it:                       # 3.14: a table made in the editor
                out.append((self.new_table(it.get("tbl"), used), None))
                continue
            if "toc" in it and not within:        # 3.15: a table of contents, a list of tables or figures
                for el in self.new_toc(it):
                    out.append((el, None))
                continue
            p = _wd_new("w:p")
            model = self.paras.get(str(it.get("from"))) if it.get("from") is not None else None
            mp = model.find(_wd_qn("w:pPr")) if model is not None else None
            if mp is not None:
                np_ = _wd_copy.deepcopy(mp)
                for t in ("sectPr", "pPrChange"):
                    _wd_drop(np_, t)
                prpr = np_.find(_wd_qn("w:rPr"))
                if prpr is not None:
                    for t in ("ins", "del", "moveFrom", "moveTo", "rPrChange"):
                        _wd_drop(prpr, t)
                p.append(np_)
            self.fill(p, it.get("p") or {}, None)
            out.append((p, None))
        return out

    def toc_styles(self, sids):
        """3.15: Word's own styles for a table of contents (toc 1, toc 2, ...) and a list of figures, made when the file
        doesn't have them (Word knows them by their names)."""
        base = self.styles.default_p or "Normal"
        for sid in sids:
            if sid in self.styles.el:
                continue
            try:
                self.ensure_style(sid)
                continue
            except WordEditError:
                pass
            if sid.startswith("TOC") and sid[3:].isdigit():
                name, left, after = "toc " + sid[3:], 220 * (int(sid[3:]) - 1), 100
            else:
                name, left, after = "table of figures", 0, 0
            st = _wd_new("w:style", type="paragraph", styleId=sid)
            st.append(_wd_new("w:name", val=name))
            st.append(_wd_new("w:basedOn", val=base))
            st.append(_wd_new("w:next", val=base))
            st.append(_wd_new("w:uiPriority", val=39))
            st.append(_wd_new("w:unhideWhenUsed"))
            ppr = _wd_new("w:pPr")
            ppr.append(_wd_new("w:spacing", after=after))
            if left:
                ppr.append(_wd_new("w:ind", left=left))
            st.append(ppr)
            self.styles.root.append(st)
            self.styles.el[sid] = st

    def new_toc(self, it):
        """3.15: a table of contents (in Word's content control, its title inside), or a list of tables or of figures
        (a TOC field with \\c straight in the text, as Word puts it in): each entry its words, a dotted tab and its
        page number. Word fills the numbers in again when the file opens (updateFields)."""
        kind = it.get("toc") if it.get("toc") in ("toc", "tables", "figures") else "toc"
        lab = re.sub(r"[^\w -]", "", str(it.get("lab") or ("Table" if kind == "tables" else "Figure")))[:40].strip() or "Figure"
        entries = it.get("entries") if isinstance(it.get("entries"), list) else []
        rows = []
        for e in entries[:600]:
            if not isinstance(e, list) or len(e) < 2:
                raise WordEditError(_WD_BAD)
            lvl = max(1, min(9, int(_wd_num(e[0], 1) or 1)))
            text = _wd_clean(e[1])[:400].strip()
            page = re.sub(r"[^0-9ivxlcdmIVXLCDM-]", "", str(e[2] if len(e) > 2 else ""))[:8]
            if text:
                rows.append((lvl, text, page))
        tw = int(self.text_width() * 20)
        if kind == "toc":
            levels = max([r[0] for r in rows] + [3])
            instr = ' TOC \\o "1-%d" \\h \\z \\u ' % min(9, levels)
            styles = ["TOC%d" % r[0] for r in rows] or ["TOC1"]
            empty = "No table of contents entries found."
        else:
            instr = ' TOC \\h \\z \\c "%s" ' % lab
            styles = ["TableofFigures"]
            empty = "No table of figures entries found."
        self.toc_styles(sorted(set(styles)))
        self.fields_dirty = True

        def run(text=None, fld=None, instr_text=None, tab=False):
            r = _wd_new("w:r")
            if fld:
                r.append(_wd_new("w:fldChar", fldCharType=fld))
            elif instr_text is not None:
                e = _wd_new("w:instrText")
                e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                e.text = instr_text
                r.append(e)
            elif tab:
                r.append(_wd_new("w:tab"))
            else:
                e = _wd_new("w:t")
                e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                e.text = text
                r.append(e)
            return r

        paras = []
        for n, (lvl, text, page) in enumerate(rows or [(1, empty, "")]):
            p = _wd_new("w:p")
            ppr = _wd_new("w:pPr")
            ppr.append(_wd_new("w:pStyle", val=("TOC%d" % lvl) if kind == "toc" else "TableofFigures"))
            tabs = _wd_new("w:tabs")
            tabs.append(_wd_new("w:tab", val="right", leader="dot", pos=tw))
            ppr.append(tabs)
            p.append(ppr)
            if n == 0:
                for r in (run(fld="begin"), run(instr_text=instr), run(fld="separate")):
                    p.append(r)
            p.append(run(text))
            if page:
                p.append(run(tab=True))
                p.append(run(page))
            paras.append(p)
        paras[-1].append(run(fld="end"))
        if kind != "toc":
            return paras
        title = _wd_clean(it.get("title") or "Contents")[:120].strip()
        sdt = _wd_new("w:sdt")
        spr = _wd_new("w:sdtPr")
        dpo = _wd_new("w:docPartObj")
        dpo.append(_wd_new("w:docPartGallery", val="Table of Contents"))
        dpo.append(_wd_new("w:docPartUnique"))
        spr.append(dpo)
        sdt.append(spr)
        sc = _wd_new("w:sdtContent")
        if title:
            self.ensure_style("TOCHeading")
            tp = _wd_new("w:p")
            tpp = _wd_new("w:pPr")
            tpp.append(_wd_new("w:pStyle", val="TOCHeading"))
            tp.append(tpp)
            tp.append(run(title))
            sc.append(tp)
        for p in paras:
            sc.append(p)
        if it.get("pb") is True:                   # 5.8: the contents start a page (a ready-made research proposal)
            first = sc.find(_wd_qn("w:p"))
            _wd_place(first.find(_wd_qn("w:pPr")), _wd_new("w:pageBreakBefore"), _WD_PPR_ORDER)
        sdt.append(sc)
        return [sdt]

    def new_table(self, T, used):
        """3.14: a table made in the editor — Word's Table Grid, its columns sharing the text's width."""
        rows = T.get("rows") if isinstance(T, dict) else None
        if not isinstance(rows, list) or not rows or len(rows) > 300 or not all(isinstance(r, list) for r in rows) \
                or not all(isinstance(c, (list, dict)) for r in rows for c in r):
            raise WordEditError(_WD_BAD)
        ncols = max(len(r) for r in rows)
        if ncols < 1 or ncols > 40:
            raise WordEditError(_WD_BAD)
        tbl = _wd_new("w:tbl")
        tpr = _wd_new("w:tblPr")
        try:
            self.ensure_style("TableGrid")
            tpr.append(_wd_new("w:tblStyle", val="TableGrid"))
        except WordEditError:
            borders = _wd_new("w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                borders.append(_wd_new("w:" + side, val="single", sz=4, space=0, color="auto"))
            tpr.append(borders)
        tpr.append(_wd_new("w:tblW", w=0, type="auto"))
        tpr.append(_wd_new("w:tblLook", val="04A0", firstRow=1, lastRow=0, firstColumn=1, lastColumn=0, noHBand=0, noVBand=1))
        tbl.append(tpr)
        cw = max(200, int(self.text_width() * 20) // ncols)
        grid = _wd_new("w:tblGrid")
        for _ in range(ncols):
            grid.append(_wd_new("w:gridCol", w=cw))
        tbl.append(grid)
        cellx = {}
        for i, r in enumerate(rows):
            tr = _wd_new("w:tr")
            for j, items in enumerate((r + [[]] * (ncols - len(r)))[:ncols]):
                if isinstance(items, dict):        # 5.8: {items, shd, va}
                    x = {k: items[k] for k in ("shd", "va") if k in items}
                    if x:
                        cellx["%d.%d" % (i, j)] = x
                    items = items.get("items")
                tc = _wd_new("w:tc")
                tcpr = _wd_new("w:tcPr")
                tcpr.append(_wd_new("w:tcW", w=cw, type="dxa"))
                tc.append(tcpr)
                built = self.build(items if isinstance(items, list) else [], used, within="new.")
                for el, _ in built:
                    tc.append(el)
                if not built or not _wd_is(built[-1][0], "p"):
                    tc.append(_wd_new("w:p"))
                tr.append(tc)
            tbl.append(tr)
        self.table_look(tbl, dict({k: T[k] for k in ("look", "hdr", "eq") if k in T}, cellx=cellx))
        return tbl

    def cells(self, tbl, tid, cells, used):
        if not isinstance(cells, dict):
            raise WordEditError(_WD_BAD)
        trs = [c for c in tbl if _wd_is(c, "tr")]
        for key, items in list(cells.items())[:20000]:
            try:
                r, c = [int(v) for v in str(key).split(".")]
                tc = [x for x in trs[r] if _wd_is(x, "tc")][c]
            except (ValueError, IndexError):
                raise WordEditError(_WD_BAD)
            self.fill_cell(tc, items, used, "%s.%d.%d." % (tid, r, c))

    def fill_cell(self, tc, items, used, within):
        built = self.build(items if isinstance(items, list) else [], used, within=within)
        tcpr = tc.find(_wd_qn("w:tcPr"))
        extras = [x for x in tc if x is not tcpr and _wd_tag(x)[1] not in ("p", "tbl", "sdt", "customXml", "altChunk")]
        for x in list(tc):
            if x is not tcpr:
                tc.remove(x)
        for x in extras:
            tc.append(x)
        for el, _ in built:
            tc.append(el)
        if not built or not _wd_is(built[-1][0], "p"):
            tc.append(_wd_new("w:p"))          # a cell always ends with a paragraph

    def restructure(self, tbl, tid, it, used):
        """5.8: a table of the file with rows or columns added or taken away. Every cell of the plan is a cell of the
        file ({"c": "r.c"}, moved with its look, its words changed if "items" says) or a new one ({"like": "r.c"}: the
        look of that cell, empty, or with "items"). A column keeps its width; a new one takes the mean; the table keeps its
        width. A table with joined cells can't be rebuilt this way (the editor doesn't offer it)."""
        rows = it.get("rows")
        if not isinstance(rows, list) or not rows or len(rows) > 300 or not all(isinstance(r, list) and r for r in rows):
            raise WordEditError(_WD_BAD)
        ncols = len(rows[0])
        if ncols > 40 or any(len(r) != ncols for r in rows) or not all(isinstance(c, dict) for r in rows for c in r):
            raise WordEditError(_WD_BAD)
        trs = [c for c in tbl if _wd_is(c, "tr")]
        orig = {}
        for r, tr in enumerate(trs):
            for c, tc in enumerate([x for x in tr if _wd_is(x, "tc")]):
                tcpr = tc.find(_wd_qn("w:tcPr"))
                span = _wd_num(_wd_val(tcpr.find(_wd_qn("w:gridSpan")) if tcpr is not None else None), 1) or 1
                if span > 1 or (tcpr is not None and tcpr.find(_wd_qn("w:vMerge")) is not None):
                    raise WordEditError("This table has joined cells — add or take away its rows and columns in Word.")
                orig["%d.%d" % (r, c)] = (tr, tc, c)
        grid = tbl.find(_wd_qn("w:tblGrid"))
        widths = [_wd_num(g.get(_wd_qn("w:w")), 0) or 0 for g in grid.findall(_wd_qn("w:gridCol"))] if grid is not None else []
        total = sum(widths) or self.text_width() * 20
        seen, new_trs, col_src, cellx = set(), [], [None] * ncols, {}
        for i, row in enumerate(rows):
            model, tcs = None, []
            for j, cell in enumerate(row):
                cid = cell.get("c")
                if cid is not None:
                    cid = str(cid)
                    if cid not in orig or cid in seen:
                        raise WordEditError(_WD_BAD)
                    seen.add(cid)
                    tr0, tc, c0 = orig[cid]
                    model = model if model is not None else tr0
                    if col_src[j] is None:
                        col_src[j] = c0
                    if "items" in cell:
                        self.fill_cell(tc, cell["items"], used, "%s.%s." % (tid, cid))
                else:
                    like = orig.get(str(cell.get("like") or ""))
                    tc = _wd_new("w:tc")
                    if like is not None:
                        bp = like[1].find(_wd_qn("w:tcPr"))
                        if bp is not None:
                            bp = _wd_copy.deepcopy(bp)
                            for t in ("gridSpan", "vMerge", "hMerge", "cellIns", "cellDel", "cellMerge", "tcPrChange"):
                                _wd_drop(bp, t)
                            tc.append(bp)
                        # the new cell's words take the look of the first paragraph of the cell it is like
                        fp = like[1].find(_wd_qn("w:p"))
                        model = model if model is not None else like[0]
                    self.fill_cell(tc, cell.get("items") or [], used, "new.")
                    if like is not None and fp is not None and fp.find(_wd_qn("w:pPr")) is not None:
                        for p_ in tc.findall(_wd_qn("w:p")):
                            if p_.find(_wd_qn("w:pPr")) is None:
                                np_ = _wd_copy.deepcopy(fp.find(_wd_qn("w:pPr")))
                                for t in ("sectPr", "pPrChange", "numPr"):
                                    _wd_drop(np_, t)
                                p_.insert(0, np_)
                x = {k: cell[k] for k in ("shd", "va") if k in cell}
                if x:
                    cellx["%d.%d" % (i, j)] = x
                tcs.append(tc)
            tr = _wd_new("w:tr")
            if model is not None and model.find(_wd_qn("w:trPr")) is not None:
                tp = _wd_copy.deepcopy(model.find(_wd_qn("w:trPr")))
                for t in ("ins", "del", "trPrChange") + (("tblHeader",) if i > 0 else ()):
                    _wd_drop(tp, t)
                tr.append(tp)
            for tc in tcs:
                tr.append(tc)
            new_trs.append(tr)
        ws = [widths[c] if c is not None and c < len(widths) and widths[c] else None for c in col_src]
        known = [w for w in ws if w]
        mean = (sum(known) / len(known)) if known else total / ncols
        ws = [w or mean for w in ws]
        k = total / (sum(ws) or 1)
        ws = [max(200, int(round(w * k))) for w in ws]
        if grid is None:
            grid = _wd_new("w:tblGrid")
            tpr = tbl.find(_wd_qn("w:tblPr"))
            tbl.insert(list(tbl).index(tpr) + 1 if tpr is not None else 0, grid)
        for g in list(grid):
            grid.remove(g)
        for w in ws:
            grid.append(_wd_new("w:gridCol", w=w))
        at = list(tbl).index(trs[0]) if trs else len(tbl)
        for tr in trs:
            tbl.remove(tr)
        for n, tr in enumerate(new_trs):
            tbl.insert(at + n, tr)
            for j, tc in enumerate(x for x in tr if _wd_is(x, "tc")):
                tcpr = tc.find(_wd_qn("w:tcPr"))
                if tcpr is None:
                    tcpr = _wd_new("w:tcPr")
                    tc.insert(0, tcpr)
                _wd_place(tcpr, _wd_new("w:tcW", w=ws[j], type="dxa"), _WD_TCPR_ORDER)
        return cellx                               # the cells' shading and alignment, in their new places

    def table_look(self, tbl, it):
        """5.8: the look chosen for a table (its lines; a header row with a line under it for "academic"; banded rows),
        its header row repeated on every page, equal column widths, and a cell's shading and vertical alignment."""
        tpr = tbl.find(_wd_qn("w:tblPr"))
        if tpr is None:
            tpr = _wd_new("w:tblPr")
            tbl.insert(0, tpr)
        trs = [c for c in tbl if _wd_is(c, "tr")]
        tcs = lambda tr: [x for x in tr if _wd_is(x, "tc")]
        def tcpr_of(tc):
            p_ = tc.find(_wd_qn("w:tcPr"))
            if p_ is None:
                p_ = _wd_new("w:tcPr")
                tc.insert(0, p_)
            return p_
        look = it.get("look")
        if look in _WD_TBL_LOOKS:
            _wd_drop(tpr, "tblStyle")             # a style's own header and banding would fight the look chosen
            sides = _WD_TBL_LOOKS[look].split()
            bd = _wd_new("w:tblBorders")
            for k, names in _WD_TSIDES:
                if k in sides:
                    bd.append(_wd_new("w:" + names[0], val="single", sz=8 if (look == "academic" and k in "tb") else 4, space=0,
                                      color="BFBFBF" if (look == "banded" and k == "h") else "auto"))
                else:
                    bd.append(_wd_new("w:" + names[0], val="nil"))
            _wd_place(tpr, bd, _WD_TBLPR_ORDER)
            for r, tr in enumerate(trs):
                for tc in tcs(tr):
                    p_ = tcpr_of(tc)
                    _wd_drop(p_, "tcBorders")
                    if look == "academic" and r == 0:
                        cb = _wd_new("w:tcBorders")
                        cb.append(_wd_new("w:bottom", val="single", sz=4, space=0, color="auto"))
                        _wd_place(p_, cb, _WD_TCPR_ORDER)
                    if look == "banded":
                        _wd_drop(p_, "shd")
                        fill = "DEEAF6" if r == 0 else ("F2F2F2" if r % 2 == 0 else None)
                        if fill:
                            _wd_place(p_, _wd_new("w:shd", val="clear", color="auto", fill=fill), _WD_TCPR_ORDER)
        if isinstance(it.get("hdr"), bool):
            for r, tr in enumerate(trs):
                tp = tr.find(_wd_qn("w:trPr"))
                if r == 0 and it["hdr"]:
                    if tp is None:
                        tp = _wd_new("w:trPr")
                        tr.insert(0, tp)
                    _wd_drop(tp, "tblHeader")
                    tp.append(_wd_new("w:tblHeader"))
                elif tp is not None and not it["hdr"]:
                    _wd_drop(tp, "tblHeader")
        if it.get("eq") is True:
            grid = tbl.find(_wd_qn("w:tblGrid"))
            gcs = grid.findall(_wd_qn("w:gridCol")) if grid is not None else []
            if gcs and not any(_wd_num(_wd_val(tcpr_of(tc).find(_wd_qn("w:gridSpan"))), 1) > 1 for tr in trs for tc in tcs(tr)):
                total = sum(_wd_num(g.get(_wd_qn("w:w")), 0) or 0 for g in gcs) or self.text_width() * 20
                w = max(200, int(total // len(gcs)))
                for g in gcs:
                    g.set(_wd_qn("w:w"), str(w))
                for tr in trs:
                    for tc in tcs(tr):
                        _wd_place(tcpr_of(tc), _wd_new("w:tcW", w=w, type="dxa"), _WD_TCPR_ORDER)
        cellx = it.get("cellx")
        if isinstance(cellx, dict):
            for key, x in list(cellx.items())[:20000]:
                try:
                    r, c = [int(v) for v in str(key).split(".")]
                    tc = tcs(trs[r])[c]
                except (ValueError, IndexError):
                    raise WordEditError(_WD_BAD)
                if not isinstance(x, dict):
                    continue
                p_ = tcpr_of(tc)
                if "shd" in x:
                    f = str(x.get("shd") or "").lstrip("#").upper()
                    _wd_drop(p_, "shd")
                    if re.fullmatch(r"[0-9A-F]{6}", f):
                        _wd_place(p_, _wd_new("w:shd", val="clear", color="auto", fill=f), _WD_TCPR_ORDER)
                if "va" in x:
                    _wd_drop(p_, "vAlign")
                    if x.get("va") in ("center", "bottom"):
                        _wd_place(p_, _wd_new("w:vAlign", val=x["va"]), _WD_TCPR_ORDER)

    def fill(self, p, P, pid):
        if not isinstance(P, dict):
            raise WordEditError(_WD_BAD)
        ppr = p.find(_wd_qn("w:pPr"))
        if ppr is None:
            ppr = _wd_new("w:pPr")
            p.insert(0, ppr)
        cur = _wd_val(ppr.find(_wd_qn("w:pStyle"))) or self.styles.default_p
        style = P.get("style")
        if style is not None and str(style)[:120] != cur:
            sid = str(style)[:120]
            if sid == self.styles.default_p:
                _wd_drop(ppr, "pStyle")
            else:
                self.ensure_style(sid)
                _wd_place(ppr, _wd_new("w:pStyle", val=sid), _WD_PPR_ORDER)
        pstyle = _wd_val(ppr.find(_wd_qn("w:pStyle"))) or self.styles.default_p
        if "align" in P:
            _wd_drop(ppr, "jc")
            al = P.get("align")
            if al in ("left", "center", "right", "justify") and al != self.styles.plook(self.styles.players(pstyle))["align"]:
                _wd_place(ppr, _wd_new("w:jc", val={"justify": "both"}.get(al, al)), _WD_PPR_ORDER)
        if "list" in P:
            self.set_list(ppr, pstyle, P.get("list"))
        # 3.14: line spacing, a page break before the paragraph, and (outside a list) its left indent
        ls = _wd_num(P.get("ls"))
        if ls and 0.5 <= ls <= 5:
            sp = ppr.find(_wd_qn("w:spacing"))
            if sp is None:
                sp = _wd_new("w:spacing")
                _wd_place(ppr, sp, _WD_PPR_ORDER)
            sp.set(_wd_qn("w:line"), str(int(round(240 * ls))))
            sp.set(_wd_qn("w:lineRule"), "auto")
        if "pb" in P:
            _wd_drop(ppr, "pageBreakBefore")
            if P.get("pb"):
                _wd_place(ppr, _wd_new("w:pageBreakBefore"), _WD_PPR_ORDER)
        ind = _wd_num(P.get("ind"))
        if ind is not None and 0 <= ind <= 720 and not P.get("list"):
            el = ppr.find(_wd_qn("w:ind"))
            if el is None:
                el = _wd_new("w:ind")
                _wd_place(ppr, el, _WD_PPR_ORDER)
            for a in ("w:start", "w:left"):
                if el.get(_wd_qn(a)) is not None:
                    del el.attrib[_wd_qn(a)]
            el.set(_wd_qn("w:left"), str(int(round(ind * 20))))
        first = _wd_num(P.get("first"))
        if first is not None and -720 <= first <= 720 and not P.get("list"):    # 3.15: first-line (or hanging) indent
            el = ppr.find(_wd_qn("w:ind"))
            if el is None:
                el = _wd_new("w:ind")
                _wd_place(ppr, el, _WD_PPR_ORDER)
            for a in ("w:firstLine", "w:hanging", "w:firstLineChars", "w:hangingChars"):
                if el.get(_wd_qn(a)) is not None:
                    del el.attrib[_wd_qn(a)]
            if first > 0:
                el.set(_wd_qn("w:firstLine"), str(int(round(first * 20))))
            elif first < 0:
                el.set(_wd_qn("w:hanging"), str(int(round(-first * 20))))
        self.fill58(ppr, pstyle, P)
        keep = self.marks.get(pid, []) if pid else []
        for c in list(p):
            if c is not ppr:
                p.remove(c)
        for m in keep:
            if _wd_is(m, "bookmarkStart"):
                p.append(m)
        for r in self.runs_xml(P.get("runs") or [], pstyle):
            p.append(r)
        for m in keep:
            if _wd_is(m, "bookmarkEnd"):
                p.append(m)
        if len(ppr) == 0 and not ppr.attrib:
            p.remove(ppr)

    def fill58(self, ppr, pstyle, P):
        """5.8: the Paragraph window (space before and after, exact or at-least line spacing, the right indent, keep with
        next, keep lines together, a page break before, widow and orphan control, no space between paragraphs of the
        same style) and the Borders and Shading buttons. Only what the plan names is touched; a setting the paragraph's
        style already has is not written again on the paragraph."""
        def spacing():
            sp = ppr.find(_wd_qn("w:spacing"))
            if sp is None:
                sp = _wd_place(ppr, _wd_new("w:spacing"), _WD_PPR_ORDER)
            return sp
        for key, att in (("sb", "before"), ("sa", "after")):
            if key in P:
                v = _wd_num(P.get(key))
                if v is not None and 0 <= v <= 1584:
                    sp = spacing()
                    for a in (att + "Autospacing", att + "Lines"):
                        sp.attrib.pop(_wd_qn("w:" + a), None)
                    sp.set(_wd_qn("w:" + att), str(int(round(v * 20))))
        for key, rule in (("lx", "exact"), ("ll", "atLeast")):
            v = _wd_num(P.get(key))
            if v is not None and 1 <= v <= 1584:
                sp = spacing()
                sp.set(_wd_qn("w:line"), str(int(round(v * 20))))
                sp.set(_wd_qn("w:lineRule"), rule)
        if "ri" in P and not P.get("list"):
            v = _wd_num(P.get("ri"))
            if v is not None and 0 <= v <= 720:
                el = ppr.find(_wd_qn("w:ind"))
                if el is None:
                    el = _wd_place(ppr, _wd_new("w:ind"), _WD_PPR_ORDER)
                el.attrib.pop(_wd_qn("w:end"), None)
                el.attrib.pop(_wd_qn("w:rightChars"), None)
                el.set(_wd_qn("w:right"), str(int(round(v * 20))))
        style_layers = self.styles.players(pstyle)
        for key, tag in (("kn", "keepNext"), ("kl", "keepLines"), ("pbb", "pageBreakBefore"), ("wc", "widowControl"), ("cs", "contextualSpacing")):
            if key not in P or not isinstance(P.get(key), bool):
                continue
            _wd_drop(ppr, tag)
            if P[key] != (_wd_widow(style_layers) if key == "wc" else _wd_first_on(style_layers, tag)):
                _wd_place(ppr, _wd_new("w:" + tag) if P[key] else _wd_new("w:" + tag, val="0"), _WD_PPR_ORDER)
        if "bdr" in P:
            sides = set(str(P.get("bdr") or "").split()) & {"t", "l", "b", "r"}
            _wd_drop(ppr, "pBdr")
            if sides or _wd_borders(style_layers):
                bd = _wd_new("w:pBdr")
                for k, side in _WD_SIDES:
                    if k in sides:
                        bd.append(_wd_new("w:" + side, val="single", sz="6", space="1" if k in "tb" else "4", color="auto"))
                    else:
                        bd.append(_wd_new("w:" + side, val="nil"))
                _wd_place(ppr, bd, _WD_PPR_ORDER)
        if "shd" in P:
            f = str(P.get("shd") or "").lstrip("#").upper()
            _wd_drop(ppr, "shd")
            if re.fullmatch(r"[0-9A-F]{6}", f):
                _wd_place(ppr, _wd_new("w:shd", val="clear", color="auto", fill=f), _WD_PPR_ORDER)
            elif _wd_shading(style_layers):
                _wd_place(ppr, _wd_new("w:shd", val="clear", color="auto", fill="auto"), _WD_PPR_ORDER)

    def set_list(self, ppr, pstyle, lst):
        sl = self.styles.list_of(pstyle)
        _wd_drop(ppr, "numPr")
        if not lst:
            if sl:
                np_ = _wd_new("w:numPr")
                np_.append(_wd_new("w:numId", val="0"))
                _wd_place(ppr, np_, _WD_PPR_ORDER)
            return
        if not isinstance(lst, dict) or lst.get("kind") not in ("bullet", "number"):
            raise WordEditError(_WD_BAD)
        level = max(0, min(8, int(_wd_num(lst.get("level"), 0) or 0)))
        num = self.numbering(create=True).pick(lst["kind"], lst.get("num"))
        if sl and sl[0] == num and sl[1] == level:
            return
        np_ = _wd_new("w:numPr")
        np_.append(_wd_new("w:ilvl", val=level))
        np_.append(_wd_new("w:numId", val=num))
        _wd_place(ppr, np_, _WD_PPR_ORDER)

    def runs_xml(self, runs, pstyle):
        out, link = [], None
        for rs in runs[:50000]:
            if not isinstance(rs, dict):
                continue
            if "a" in rs:
                at = self.atoms.get(str(rs["a"]))
                if at is None:
                    raise WordEditError(_WD_BAD)
                xs = _wd_atom_xml(at)
                if isinstance(rs.get("alt"), str):      # 5.8: a picture given new alt text in Write
                    _wd_set_alt(xs, rs["alt"])
                out.extend(xs)
                link = None
                continue
            if "pic" in rs:
                out.append(self.picture(rs))
                link = None
                continue
            if rs.get("note") in ("foot", "end"):      # 5.8: a new footnote or endnote, its words in the notes part
                kind = rs["note"]
                nid = self.notes_of(kind).add(str(rs.get("text") or ""))
                r = _wd_new("w:r")
                rpr = _wd_new("w:rPr")
                rpr.append(_wd_new("w:rStyle", val="FootnoteReference" if kind == "foot" else "EndnoteReference"))
                r.append(rpr)
                r.append(_wd_new("w:" + ("footnote" if kind == "foot" else "endnote") + "Reference", id=nid))
                out.append(r)
                link = None
                continue
            if isinstance(rs.get("cite"), dict):   # 5.8: a citation of the person's own sources
                out.append(self.cite_xml(rs["cite"], pstyle))
                link = None
                continue
            if "seq" in rs:                        # 3.15: a caption's number (SEQ Table), Word numbers it again on opening
                lab = re.sub(r"[^\w-]", "", str(rs.get("seq") or ""))[:40] or "Figure"
                num = re.sub(r"[^0-9]", "", str(rs.get("x") or ""))[:6] or "1"
                for kind, val in (("begin", None), ("instr", " SEQ %s \\* ARABIC " % lab), ("separate", None), ("text", num), ("end", None)):
                    r = _wd_new("w:r")
                    if kind == "instr":
                        e = _wd_new("w:instrText")
                        e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        e.text = val
                    elif kind == "text":
                        e = _wd_new("w:t")
                        e.text = val
                    else:
                        e = _wd_new("w:fldChar", fldCharType=kind)
                    r.append(e)
                    out.append(r)
                self.fields_dirty = True
                link = None
                continue
            text = _wd_clean(rs.get("x"))
            if not text:
                continue
            base = self.runs.get(str(rs.get("o"))) if rs.get("o") is not None else None
            h = str(rs.get("h") or "")
            href = h if h in self.known_links else _wd_href(h)
            r = self.run_xml(text, base, rs, pstyle, href)
            if href:
                if link is not None and link[0] == href:
                    link[1].append(r)
                else:
                    hl = self.hyperlink(href)
                    hl.append(r)
                    out.append(hl)
                    link = (href, hl)
            else:
                out.append(r)
                link = None
        return out

    def cite_xml(self, c, pstyle):
        """5.8: a citation as Word keeps it: a content control (named "Citation") holding its words, its tag saying
        which sources it cites ("ah58c|Smi20,Jon19|p=12|n=1"), so Write knows it again when the file comes back.
        Words between asterisks are in italics (a title cited for want of an author)."""
        import random as _rnd
        tag = str(c.get("c") or "")
        if not re.fullmatch(r"ah58c\|[A-Za-z0-9_,]{1,300}(?:\|[a-z]=[^|]{0,60}){0,4}", tag):
            raise WordEditError(_WD_BAD)
        text = _wd_clean(c.get("x"))[:600] or "(citation)"
        fmt = {k: c[k] for k in ("b", "i", "u", "s", "f", "sz", "c", "hl", "va") if k in c}
        sdt = _wd_new("w:sdt")
        spr = _wd_new("w:sdtPr")
        spr.append(_wd_new("w:alias", val="Citation"))
        spr.append(_wd_new("w:tag", val=tag))
        spr.append(_wd_new("w:id", val=_rnd.randint(1, 2 ** 31 - 2)))
        sdt.append(spr)
        sc = _wd_new("w:sdtContent")
        for n, seg in enumerate(re.split(r"\*", text)):
            if seg:
                f = dict(fmt)
                if n % 2:
                    f["i"] = True
                sc.append(self.run_xml(seg, None, f, pstyle, None))
        if not len(sc):
            sc.append(self.run_xml(text, None, fmt, pstyle, None))
        sdt.append(sc)
        return sdt

    def run_xml(self, text, base, fmt, pstyle, href):
        import re
        r = _wd_new("w:r")
        rpr = _wd_copy.deepcopy(base) if base is not None else _wd_new("w:rPr")
        _wd_drop(rpr, "rPrChange")
        if href and base is None:
            # a new link looks like one (Word's own link colour, underlined)
            _wd_place(rpr, _wd_new("w:color", val="0563C1"), _WD_RPR_ORDER)
            _wd_place(rpr, _wd_new("w:u", val="single"), _WD_RPR_ORDER)
        rstyle = _wd_val(rpr.find(_wd_qn("w:rStyle")))
        d = self.styles.look(self.styles.rlayers(pstyle, None, rstyle))
        for key, tag in (("b", "b"), ("i", "i"), ("s", "strike")):
            if key not in fmt:
                continue
            want = fmt.get(key)
            _wd_drop(rpr, tag)
            if key == "s":
                _wd_drop(rpr, "dstrike")
            if want is not None and bool(want) != d[key]:
                _wd_place(rpr, _wd_new("w:" + tag) if want else _wd_new("w:" + tag, val="0"), _WD_RPR_ORDER)
        if "u" in fmt and not (href and base is None):
            want, cur = fmt.get("u"), rpr.find(_wd_qn("w:u"))
            had = cur is not None and (cur.get(_wd_qn("w:val")) or "single") != "none"
            if want is None or bool(want) == d["u"]:
                _wd_drop(rpr, "u")
            elif want and not had:
                _wd_place(rpr, _wd_new("w:u", val="single"), _WD_RPR_ORDER)
            elif not want:
                _wd_place(rpr, _wd_new("w:u", val="none"), _WD_RPR_ORDER)
        if "c" in fmt and not (href and base is None):
            c = str(fmt.get("c") or "").lstrip("#").upper()
            cur = rpr.find(_wd_qn("w:color"))
            if not re.fullmatch("[0-9A-F]{6}", c):
                _wd_drop(rpr, "color")
            elif cur is None or (cur.get(_wd_qn("w:val")) or "").upper() != c:
                _wd_place(rpr, _wd_new("w:color", val=c), _WD_RPR_ORDER)
        # 5.8: capitals, small capitals and a double strike-out as the Font window set them; a double strike-out
        # replaces a single one (Word has one or the other)
        for key, tag in (("caps", "caps"), ("sc", "smallCaps"), ("ds", "dstrike")):
            if key not in fmt or not isinstance(fmt.get(key), bool):
                continue
            want = fmt[key]
            _wd_drop(rpr, tag)
            if key == "ds" and want:
                _wd_drop(rpr, "strike")
            if want != d[key]:
                _wd_place(rpr, _wd_new("w:" + tag) if want else _wd_new("w:" + tag, val="0"), _WD_RPR_ORDER)
        uk = str(fmt.get("uk") or "")
        if uk in _WD_UNDERLINES and fmt.get("u") and not (href and base is None):
            _wd_place(rpr, _wd_new("w:u", val=uk), _WD_RPR_ORDER)
        if "sp" in fmt:
            v = _wd_num(fmt.get("sp"))
            _wd_drop(rpr, "spacing")
            if v and -20 <= v <= 100 and abs(v - (d.get("sp") or 0)) > 0.01:
                _wd_place(rpr, _wd_new("w:spacing", val=int(round(v * 20))), _WD_RPR_ORDER)
        if "va" in fmt:
            _wd_drop(rpr, "vertAlign")
            if fmt.get("va") in ("sup", "sub"):
                _wd_place(rpr, _wd_new("w:vertAlign", val="superscript" if fmt["va"] == "sup" else "subscript"), _WD_RPR_ORDER)
        # 3.14: a font, a size and a highlight the editor set (absent or null: the run keeps its own)
        fam = str(fmt.get("f") or "").strip()
        if fam and re.fullmatch(r"[\w .\-]{1,60}", fam):
            _wd_drop(rpr, "rFonts")
            _wd_place(rpr, _wd_new("w:rFonts", ascii=fam, hAnsi=fam, cs=fam, eastAsia=fam), _WD_RPR_ORDER)
        z = _wd_num(fmt.get("z"))
        if z and 1 <= z <= 400:
            _wd_drop(rpr, "sz")
            _wd_drop(rpr, "szCs")
            _wd_place(rpr, _wd_new("w:sz", val=int(round(z * 2))), _WD_RPR_ORDER)
            _wd_place(rpr, _wd_new("w:szCs", val=int(round(z * 2))), _WD_RPR_ORDER)
        if fmt.get("hl") is not None:
            _wd_drop(rpr, "highlight")
            if fmt.get("hl") in _WD_HIGHLIGHTS:
                _wd_place(rpr, _wd_new("w:highlight", val=fmt["hl"]), _WD_RPR_ORDER)
        if len(rpr):
            r.append(rpr)
        for part in re.split("(\t|\n)", text):
            if part == "\t":
                r.append(_wd_new("w:tab"))
            elif part == "\n":
                r.append(_wd_new("w:br"))
            elif part:
                t = _wd_new("w:t")
                t.text = part
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                r.append(t)
        return r

    def hyperlink(self, href):
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        hl = _wd_new("w:hyperlink")
        if href.startswith("#"):
            hl.set(_wd_qn("w:anchor"), href[1:200])
        else:
            rid = self.link_rids.get(href)
            if rid is None:
                rid = self.link_rids[href] = self.doc.part.relate_to(href, RT.HYPERLINK, is_external=True)
            hl.set(_wd_qn("r:id"), rid)
        hl.set(_wd_qn("w:history"), "1")
        return hl

    def text_width(self):
        sp = self.doc.element.body.find(_wd_qn("w:sectPr"))
        pg = sp.find(_wd_qn("w:pgSz")) if sp is not None else None
        mar = sp.find(_wd_qn("w:pgMar")) if sp is not None else None
        w = _wd_num(pg.get(_wd_qn("w:w")), 12240) if pg is not None else 12240
        m = (_wd_num(mar.get(_wd_qn("w:left")), 1440) + _wd_num(mar.get(_wd_qn("w:right")), 1440)) if mar is not None else 2880
        return max(72.0, (w - m) / 20.0)

    def picture(self, rs):
        from docx.shared import Emu
        name = str(rs.get("pic") or "")
        path = self.assets.get(name)
        if not path or not os.path.exists(path):
            raise WordEditError("A picture you added is missing — please add it again.")
        try:
            from PIL import Image
            with Image.open(path) as im:
                iw, ih = im.size
        except Exception:
            raise WordEditError("A picture you added couldn't be read — please add another.")
        w = _wd_num(rs.get("w")) or 0
        w = min(w if w > 0 else 300.0, self.text_width())
        h = w * ih / max(1, iw)
        inline = self.doc.part.new_pic_inline(path, Emu(int(w * 12700)), Emu(int(h * 12700)))
        if isinstance(rs.get("alt"), str):       # 5.8: its alt text, from Write
            _wd_set_alt([inline], rs["alt"])
        r = _wd_new("w:r")
        d = _wd_new("w:drawing")
        d.append(inline)
        r.append(d)
        return r


def _wd_alt_clean(v):
    """5.8: a picture's alt text as Word keeps it: one line of plain words, at most 1,000 characters."""
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(v or ""))
    return re.sub(r"\s+", " ", v).strip()[:1000]


def _wd_set_alt(elements, alt):
    """5.8: every picture in these elements says these words to those who can't see it (an empty text: none)."""
    alt = _wd_alt_clean(alt)
    for el in elements:
        if el is None or not hasattr(el, "iter"):
            continue
        for dp in el.iter(_wd_qn("wp:docPr")):
            if alt:
                dp.set("descr", alt)
            elif "descr" in dp.attrib:
                del dp.attrib["descr"]


def _wd_ptext(el):
    """3.15: the words of a paragraph with its tabs kept (an entry in a table of contents: the title, a tab, the page) —
    a field's result counts, its instruction doesn't; deleted words don't."""
    out = []
    for r in el.iter(_wd_qn("w:r")):
        for x in r:
            uri, t = _wd_tag(x)
            if uri != _WD_W:
                continue
            if t == "t":
                out.append(x.text or "")
            elif t in ("tab", "ptab"):
                out.append("\t")
            elif t in ("br", "cr") and x.get(_wd_qn("w:type")) in (None, "textWrapping"):
                out.append(" ")
    return "".join(out).strip()


def _wd_toc_kind(instr):
    """3.15: what a TOC field lists — the headings ("toc"), or the captions of one label (\\c "Table": "tables";
    any other label: "figures") — and that label."""
    m = re.search(r'\\[ca]\s+(?:"([^"]*)"|(\S+))', str(instr or ""))
    if not m:
        return ("toc", "")
    lab = (m.group(1) if m.group(1) is not None else m.group(2) or "").strip()[:40]
    return ("tables" if lab.lower().startswith("tab") else "figures", lab)


def _wd_group_instr(items, i):
    """3.15: a field's instruction (its words before the result), from the item where it begins."""
    depth, out = 0, []
    for kind, val, rpr, href, x in items[i:]:
        if kind == "fld":
            if val == "begin":
                depth += 1
            elif val == "end":
                depth -= 1
                if depth <= 0:
                    break
            elif val == "separate" and depth == 1:
                break
        elif kind == "instr" and depth == 1:
            out.append(val)
    return "".join(out)


def _wd_first_on(layers, tag):
    """3.15: a paragraph setting that is on or off (keep with next, ...): the nearest layer that says."""
    for L in layers:
        e = L.find(_wd_qn("w:" + tag)) if L is not None else None
        if e is not None:
            return bool(_wd_toggle(e))
    return False


_WD_UNDERLINES = ("single", "double", "thick", "dotted", "dottedHeavy", "dash", "dashedHeavy", "dashLong", "dotDash",
                  "dotDotDash", "wave", "wavyHeavy", "wavyDouble", "words")
_WD_SIDES = (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right"))


def _wd_tbl_lines(layers):
    """5.8: which lines a table has ("t l b r h v"), side by side from the nearest layer (the table, then its style)."""
    out = []
    for k, sides in _WD_TSIDES:
        for L in layers:
            bd = L.find(_wd_qn("w:tblBorders")) if L is not None else None
            e = next((bd.find(_wd_qn("w:" + x)) for x in sides if bd is not None and bd.find(_wd_qn("w:" + x)) is not None), None)
            if e is not None:
                if (e.get(_wd_qn("w:val")) or "nil") not in ("nil", "none"):
                    out.append(k)
                break
    return " ".join(out)


def _wd_widow(layers):
    """5.8: widow and orphan control: the nearest layer that says; Word keeps it on when none does."""
    for L in layers:
        e = L.find(_wd_qn("w:widowControl")) if L is not None else None
        if e is not None:
            return bool(_wd_toggle(e))
    return True


def _wd_borders(layers):
    """5.8: the sides of a paragraph that have a line ("t l b r"), from the nearest layer that sets borders."""
    for L in layers:
        bd = L.find(_wd_qn("w:pBdr")) if L is not None else None
        if bd is None:
            continue
        out = []
        for k, side in _WD_SIDES:
            e = bd.find(_wd_qn("w:" + side))
            if e is None and side in ("left", "right"):
                e = bd.find(_wd_qn("w:" + {"left": "start", "right": "end"}[side]))
            if e is not None and (e.get(_wd_qn("w:val")) or "nil") not in ("nil", "none"):
                out.append(k)
        return " ".join(out)
    return ""


def _wd_shading(layers):
    """5.8: a paragraph's background colour (RRGGBB), or ''."""
    for L in layers:
        e = L.find(_wd_qn("w:shd")) if L is not None else None
        if e is not None:
            f = (e.get(_wd_qn("w:fill")) or "auto").upper()
            return f if re.fullmatch(r"[0-9A-F]{6}", f) and f != "FFFFFF" else ""
    return ""


def _wd_field_word(instr):
    word = (str(instr or "").strip().split() or ["Field"])[0].upper()
    return {"PAGE": "Page number", "NUMPAGES": "Number of pages", "DATE": "Date", "TIME": "Time", "TOC": "Table of contents",
            "REF": "Cross-reference", "PAGEREF": "Page reference", "HYPERLINK": "Link", "SEQ": "Number", "CITATION": "Citation",
            "BIBLIOGRAPHY": "Bibliography"}.get(word, "Field")


def _wd_field_label(group):
    depth, shown, result, instr = 0, False, [], []
    for kind, val, rpr, href, x in group:
        if kind == "fld":
            if val == "begin":
                depth += 1
            elif val == "end":
                depth -= 1
            elif val == "separate" and depth == 1:
                shown = True
        elif kind == "instr" and depth == 1:
            instr.append(val)
        elif kind == "t" and shown and depth == 1:
            result.append(val)
    text = "".join(result).strip()
    return text[:200] if text else _wd_field_word("".join(instr))


def _wd_atom_xml(atom):
    """An atom back as file content: the elements it was, or its pieces each in a run of their own."""
    kind, data = atom
    if kind == "els":
        return [_wd_copy.deepcopy(e) for e in data]
    out = []
    for k, val, rpr, href, x in data:
        if k == "mark":
            out.append(_wd_copy.deepcopy(x))
            continue
        r = _wd_new("w:r")
        if rpr is not None:
            r.append(_wd_copy.deepcopy(rpr))
        r.append(_wd_copy.deepcopy(x))
        out.append(r)
    return out


def _wd_page(body):
    """The first section's page (where a document's words mostly start)."""
    out = {"w": 612.0, "h": 792.0, "ml": 72.0, "mr": 72.0, "mt": 72.0, "mb": 72.0}
    sp = next(iter(body.iter(_wd_qn("w:sectPr"))), None)
    pg = sp.find(_wd_qn("w:pgSz")) if sp is not None else None
    mar = sp.find(_wd_qn("w:pgMar")) if sp is not None else None
    if pg is not None:
        out["w"] = _wd_num(pg.get(_wd_qn("w:w")), 12240) / 20.0
        out["h"] = _wd_num(pg.get(_wd_qn("w:h")), 15840) / 20.0
    if mar is not None:
        for k, a in (("ml", "w:left"), ("mr", "w:right"), ("mt", "w:top"), ("mb", "w:bottom")):
            out[k] = abs(_wd_num(mar.get(_wd_qn(a)), 1440)) / 20.0
        for k, a in (("hd", "w:header"), ("fd", "w:footer")):     # 3.15: the header's and footer's distance from the edge
            out[k] = abs(_wd_num(mar.get(_wd_qn(a)), 720)) / 20.0
    return out


def _wd_hf_part(el, ctx):
    """3.15: a header or footer as the pages show it: each paragraph's style, alignment and pieces (words with their
    tabs; {"f": "PAGE"} or {"f": "NUMPAGES"}), and whether it holds only those (then it can be changed here)."""
    lines, state = [], {"simple": True}

    def token(instr):
        w = (str(instr or "").strip().split() or [""])[0].upper()
        return {"PAGE": {"f": "PAGE"}, "NUMPAGES": {"f": "NUMPAGES"}, "SECTIONPAGES": {"f": "NUMPAGES"}}.get(w)

    def para(p):
        parts, depth, instr, shown, done = [], 0, [], False, False

        def put(x):
            if isinstance(x, str) and parts and isinstance(parts[-1], str):
                parts[-1] += x
            elif x != "":
                parts.append(x)

        def walk(node):
            nonlocal depth, instr, shown, done
            for c in node:
                uri, t = _wd_tag(c)
                if uri != _WD_W:
                    state["simple"] = False
                    continue
                if t in ("pPr", "bookmarkStart", "bookmarkEnd", "proofErr", "permStart", "permEnd"):
                    continue
                if t == "r":
                    for x in c:
                        xu, xt = _wd_tag(x)
                        if xu != _WD_W or xt == "rPr":
                            continue
                        if xt == "fldChar":
                            ft = x.get(_wd_qn("w:fldCharType"))
                            if ft == "begin":
                                depth += 1
                                if depth == 1:
                                    instr, shown, done = [], False, False
                            elif ft == "separate" and depth == 1:
                                shown = True
                                tk = token("".join(instr))
                                if tk:
                                    put(tk)
                                    done = True
                                else:
                                    state["simple"] = False
                            elif ft == "end":
                                if depth == 1 and not shown:
                                    tk = token("".join(instr))
                                    if tk:
                                        put(tk)
                                    else:
                                        state["simple"] = False
                                depth = max(0, depth - 1)
                        elif xt == "instrText":
                            if depth == 1:
                                instr.append(x.text or "")
                        elif xt == "t":
                            if depth == 0 or (depth == 1 and shown and not done):
                                put(x.text or "")
                        elif xt in ("tab", "ptab"):
                            if depth == 0:
                                put("\t")
                        elif xt in ("br", "cr"):
                            put(" ")
                        elif xt in ("lastRenderedPageBreak", "noBreakHyphen", "softHyphen"):
                            continue
                        else:
                            state["simple"] = False   # a picture, a shape, a symbol...
                elif t == "fldSimple":
                    tk = token(c.get(_wd_qn("w:instr")))
                    if tk:
                        put(tk)
                    else:
                        state["simple"] = False
                        walk(c)
                elif t in ("hyperlink", "smartTag"):
                    walk(c)
                elif t == "sdt":
                    state["simple"] = False
                    sc = c.find(_wd_qn("w:sdtContent"))
                    if sc is not None:
                        walk(sc)
                else:
                    state["simple"] = False

        walk(p)
        ppr = p.find(_wd_qn("w:pPr"))
        sid = _wd_val(ppr.find(_wd_qn("w:pStyle")) if ppr is not None else None)
        if sid not in ctx.styles.el:
            sid = ctx.styles.default_p
        if sid:
            ctx.used_styles.add(sid)
        al = ctx.styles.plook(ctx.styles.players(sid, ppr))["align"]
        return {"s": sid, "al": al, "x": parts}

    for c in el:
        uri, t = _wd_tag(c)
        if uri != _WD_W:
            continue
        if t == "p":
            lines.append(para(c))
        elif t in ("tbl", "sdt"):
            state["simple"] = False
            for p in c.iter(_wd_qn("w:p")):
                lines.append(para(p))
        if len(lines) >= 12:
            state["simple"] = False
            break
    words = [l for l in lines if any((isinstance(x, str) and x.strip()) or isinstance(x, dict) for x in l["x"])]
    if len(words) > 1:
        state["simple"] = False                # more than one line: kept as it is
    return {"lines": words, "edit": state["simple"]}


def _wd_hf_view(doc, ctx):
    """3.15: every section's header and footer (and the first page's, when it has its own)."""
    out, prev = [], {}
    for s in list(doc.sections)[:40]:
        cur = {"tp": bool(s.different_first_page_header_footer)}
        for key, hf in (("h", s.header), ("f", s.footer), ("h1", s.first_page_header), ("f1", s.first_page_footer)):
            if hf.is_linked_to_previous:               # Word's "Link to Previous": the section before's
                cur[key] = dict(prev[key], lk=True) if prev.get(key) else None
            else:
                cur[key] = _wd_hf_part(hf._element, ctx)
        out.append(cur)
        prev = cur
    return out


def _wd_style_view(ctx, sid, missing=False):
    st = ctx.styles if not missing else _WdStyles(_wd_template())
    rl = st.look(st.rlayers(sid))
    pl = st.plook(st.players(sid))
    nxt = _wd_val(st.el[sid].find(_wd_qn("w:next"))) if sid in st.el else None
    lst = None
    if not missing and pl["num"] and pl["num"] != "0":
        lv = ctx.numbering().level(pl["num"], pl["ilvl"])
        if lv is not None:
            ctx.used_lists.add(pl["num"])
            lst = {"kind": "bullet" if lv[0] in ("bullet", "none") else "number", "level": pl["ilvl"], "num": pl["num"]}
    v = {"name": st.name(sid), "b": rl["b"], "i": rl["i"], "u": rl["u"], "sz": rl["sz"], "f": rl["f"], "c": rl["c"],
         "caps": rl["caps"], "align": pl["align"], "before": pl["before"], "after": pl["after"], "line": pl["line"],
         "left": pl["left"], "first": pl["first"], "next": nxt if nxt in st.el else None, "list": lst}
    if rl["sc"]:
        v["sc"] = True                        # 5.8
    if pl["right"]:
        v["right"] = pl["right"]
    for L in st.players(sid):                 # 3.15: the outline level (Heading 1: 0) — what a table of contents lists
        ol = L.find(_wd_qn("w:outlineLvl")) if L is not None else None
        if ol is not None:
            lvl = _wd_num(ol.get(_wd_qn("w:val")), 9)
            lvl = 9 if lvl is None else int(lvl)
            if lvl < 9:
                v["ol"] = lvl
            break
    if missing:
        v["missing"] = True
    return v


def word_open(path):
    """A .docx for the Word editor: its blocks, styles, lists and page, as plain data (see _WdCtx)."""
    if path:
        doc = _wd_load(path)
    else:
        from docx import Document
        doc = Document()
    ctx = _WdCtx(doc, view=True)
    blocks = ctx.container(doc.element.body, "b")
    try:
        hf = _wd_hf_view(doc, ctx)             # 3.15: headers and footers
    except Exception:
        hf = []
    styles = {}
    offer = [ctx.styles.default_p] + [s for s in _WD_OFFER if s != ctx.styles.default_p]
    for sid in [s for s in offer if s] + sorted(s for s in ctx.used_styles if s):
        if sid in styles:
            continue
        if sid in ctx.styles.el:
            styles[sid] = _wd_style_view(ctx, sid)
        elif sid in _WdStyles(_wd_template()).el:
            styles[sid] = _wd_style_view(ctx, sid, missing=True)
    lists = {}
    num = ctx.numbering()
    for nid in sorted(ctx.used_lists):
        lists[nid] = {str(l): list(num.level(nid, l) or ("decimal", "%" + str(l + 1) + ".", 1)) for l in range(9)}
    out = {"sig": _wd_sig(path, doc) if path else "", "blocks": blocks, "styles": styles, "default": ctx.styles.default_p,
           "offer": [s for s in offer if s in styles], "lists": lists, "page": _wd_page(doc.element.body), "hf": hf}
    try:
        src = _wd_sources_view(doc) if path else None     # 5.8: the person's sources (and Word's), kept in the file
    except Exception:
        src = None
    if src and src["list"]:
        out["sources58"] = src
    return out


_WD_HIGHLIGHTS = ("yellow", "green", "cyan", "magenta", "blue", "red", "darkBlue", "darkCyan", "darkGreen", "darkMagenta",
                  "darkRed", "darkYellow", "darkGray", "lightGray", "black")
_WD_SIZES = {"a4": (595.3, 841.9), "letter": (612.0, 792.0), "legal": (612.0, 1008.0), "a5": (419.5, 595.3)}


# ---------------------------------------------------------------- 5.7: a document's design, chosen in the editor
_WD_FONT_OK = re.compile(r"^[A-Za-z][A-Za-z0-9 .\-]{1,39}$")
_WD_ALIGNS = {"left": "left", "center": "center", "centre": "center", "right": "right", "both": "both", "justify": "both"}


def _wd_ensure_styles(doc, sids):
    """5.8: Word's own styles (Quote, No Spacing, Heading 4…) a file doesn't have yet, copied in from Word's template
    with the styles they rest on, before anything is done to them."""
    root = doc.styles.element
    have = {s.get(_wd_qn("w:styleId")) for s in root.findall(_wd_qn("w:style"))}
    tpl = {s.get(_wd_qn("w:styleId")): s for s in _wd_template().styles.element.findall(_wd_qn("w:style"))}
    todo = [s for s in sids if s not in have and s in tpl]
    while todo:
        sid = todo.pop()
        if sid in have or sid not in tpl:
            continue
        copy = _wd_copy.deepcopy(tpl[sid])
        root.append(copy)
        have.add(sid)
        for ref in ("w:basedOn", "w:link", "w:next"):
            v = _wd_val(copy.find(_wd_qn(ref)))
            if v and v not in have:
                todo.append(v)


def _wd_restyle(doc, restyle):
    """5.7 (the owner, 13 Nov 2026: "Upgrade the word features and make them look good as well"): the design the editor
    showed, written into the file's own styles, so the Word file opens the way the page looked.
    restyle: {style id: {f, sz, b, i, u, caps, c, align, before, after, line}} (the editor's own names: font, size in
    points, bold, italic, underline, capitals, colour as RRGGBB or None for automatic, alignment, points before and
    after, line spacing as a multiple). Only paragraph styles the file already has are touched; every value is checked
    and anything else is ignored. A restyled style lets go of its theme font and theme colour (they would win over what
    was chosen) and of the line Word 2007 drew under a title (the editor never showed it). Returns how many styles."""
    if not isinstance(restyle, dict) or not restyle:
        return 0
    from docx.shared import Pt, RGBColor
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    aligns = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT, "both": WD_ALIGN_PARAGRAPH.JUSTIFY}
    _wd_ensure_styles(doc, [str(k) for k in list(restyle)[:40]])    # 5.8: a style of Word's own the file didn't have yet
    by_id = {s.style_id: s for s in doc.styles if s.type == WD_STYLE_TYPE.PARAGRAPH}
    done = 0
    for sid, v in list(restyle.items())[:40]:
        st = by_id.get(str(sid))
        if st is None or not isinstance(v, dict):
            continue
        font, pf = st.font, st.paragraph_format
        f = v.get("f")
        if isinstance(f, str) and _WD_FONT_OK.match(f.strip()):
            f = f.strip()
            font.name = f
            rf = st.element.rPr.find(_wd_qn("w:rFonts"))
            if rf is not None:
                for a in ("w:cs", "w:eastAsia"):
                    rf.set(_wd_qn(a), f)
                for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                    rf.attrib.pop(_wd_qn(a), None)
        sz = _wd_num(v.get("sz"))
        if sz is not None and 6 <= sz <= 96:
            half = int(round(sz * 2))
            font.size = Pt(half / 2.0)
            cs = st.element.rPr.find(_wd_qn("w:szCs"))
            if cs is not None:
                cs.set(_wd_qn("w:val"), str(half))
        for k, attr, twin in (("b", "bold", "w:bCs"), ("i", "italic", "w:iCs"), ("u", "underline", None), ("caps", "all_caps", None)):
            if isinstance(v.get(k), bool):
                setattr(font, attr, v[k])
                if twin and st.element.rPr is not None:
                    for x in st.element.rPr.findall(_wd_qn(twin)):
                        st.element.rPr.remove(x)
        if "c" in v:
            c = v.get("c")
            if c is None or (isinstance(c, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", c)):
                font.color.rgb = RGBColor.from_string((c or "000000").upper())
                col = st.element.rPr.find(_wd_qn("w:color"))
                if col is not None:
                    for a in ("w:themeColor", "w:themeTint", "w:themeShade"):
                        col.attrib.pop(_wd_qn(a), None)
                    if c is None:
                        col.set(_wd_qn("w:val"), "auto")
        al = aligns.get(_WD_ALIGNS.get(str(v.get("align") or "").lower(), ""))
        if al is not None:
            pf.alignment = al
        for k, attr in (("before", "space_before"), ("after", "space_after")):
            n = _wd_num(v.get(k))
            if n is not None and 0 <= n <= 96:
                setattr(pf, attr, Pt(round(n * 2) / 2.0))
        ln = _wd_num(v.get("line"))
        if ln is not None and 0.8 <= ln <= 3:
            pf.line_spacing = round(float(ln), 2)
        # 5.8 (Modify style): the indents, small capitals, keep with next
        for k, attr in (("left", "left_indent"), ("right", "right_indent")):
            n = _wd_num(v.get(k))
            if n is not None and 0 <= n <= 720:
                setattr(pf, attr, Pt(round(n * 2) / 2.0) if n else None)
        n = _wd_num(v.get("first"))
        if n is not None and -720 <= n <= 720:
            pf.first_line_indent = Pt(round(n * 2) / 2.0) if n else None
        if isinstance(v.get("sc"), bool):
            font.small_caps = v["sc"]
        if isinstance(v.get("kn"), bool):
            pf.keep_with_next = v["kn"]
        ppr = st.element.find(_wd_qn("w:pPr"))
        if ppr is not None:
            for x in ppr.findall(_wd_qn("w:pBdr")):
                ppr.remove(x)
        done += 1
    return done


def _wd_page_setup(doc, page):
    """3.14: the page the editor chose — its size, way round and margins — for every section."""
    if not isinstance(page, dict):
        return
    size = _WD_SIZES.get(str(page.get("size") or "").lower())
    orient = page.get("orient") if page.get("orient") in ("portrait", "landscape") else None
    margins = page.get("margins")
    if isinstance(margins, list) and len(margins) == 4 and all(_wd_num(m) is not None and 0 <= _wd_num(m) <= 288 for m in margins):
        margins = [int(round(_wd_num(m) * 20)) for m in margins]
    else:
        margins = None
    body = doc.element.body
    sects = list(body.iter(_wd_qn("w:sectPr")))
    if not sects:
        sp = _wd_new("w:sectPr")
        body.append(sp)
        sects = [sp]
    for sp in sects:
        pg = sp.find(_wd_qn("w:pgSz"))
        if pg is None:
            pg = _wd_new("w:pgSz", w=12240, h=15840)
            sp.insert(0, pg)
        if size or orient:
            w = _wd_num(pg.get(_wd_qn("w:w")), 12240) / 20.0
            h = _wd_num(pg.get(_wd_qn("w:h")), 15840) / 20.0
            if size:
                w, h = size
            land = (orient == "landscape") if orient else (w > h)
            short, long_ = sorted((w, h))
            w, h = (long_, short) if land else (short, long_)
            pg.set(_wd_qn("w:w"), str(int(round(w * 20))))
            pg.set(_wd_qn("w:h"), str(int(round(h * 20))))
            if land:
                pg.set(_wd_qn("w:orient"), "landscape")
            elif pg.get(_wd_qn("w:orient")) is not None:
                del pg.attrib[_wd_qn("w:orient")]
        if margins:
            mar = sp.find(_wd_qn("w:pgMar"))
            if mar is None:
                mar = _wd_new("w:pgMar", header=708, footer=708, gutter=0)
                pg.addnext(mar)
            for a, v in zip(("w:top", "w:right", "w:bottom", "w:left"), margins):
                mar.set(_wd_qn(a), str(v))


def _wd_page_numbers(doc, where, fmt=None):
    """3.14: page numbers, as a PAGE field Word fills in, in the footer (or the header) of every section that has its
    own — where there isn't one already."""
    where = str(where or "")
    if where not in ("bottom-center", "bottom-right", "bottom-left", "top-right", "top-center"):
        return
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    for n, s in enumerate(doc.sections):
        hf = s.header if where.startswith("top") else s.footer
        if n and hf.is_linked_to_previous:
            continue
        if hf.is_linked_to_previous:
            hf.is_linked_to_previous = False
        if any("PAGE" in (t.text or "") for t in hf._element.iter(_wd_qn("w:instrText"))) or \
                any("PAGE" in (f.get(_wd_qn("w:instr")) or "") for f in hf._element.iter(_wd_qn("w:fldSimple"))):
            continue
        p = hf.paragraphs[0] if hf.paragraphs and not hf.paragraphs[0].text.strip() and len(hf.paragraphs) == 1 else hf.add_paragraph()
        p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT, "left": WD_ALIGN_PARAGRAPH.LEFT}[where.split("-")[1]]
        pieces = [("begin", None), ("instr", " PAGE "), ("separate", None), ("text", "1"), ("end", None)]
        if fmt in ("page", "pageof"):               # 3.15: "Page 3", "Page 3 of 9"
            pieces = [("words", "Page ")] + pieces
        if fmt == "pageof":
            pieces += [("words", " of "), ("begin", None), ("instr", " NUMPAGES "), ("separate", None), ("text", "1"), ("end", None)]
        for kind, val in pieces:
            r = _wd_new("w:r")
            if kind == "words":
                e = _wd_new("w:t")
                e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                e.text = val
                r.append(e)
                p._p.append(r)
                continue
            if kind == "instr":
                e = _wd_new("w:instrText")
                e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                e.text = val
            elif kind == "text":
                e = _wd_new("w:t")
                e.text = val
            else:
                e = _wd_new("w:fldChar", fldCharType=kind)
            r.append(e)
            p._p.append(r)


_WD_SETTINGS_AFTER = ("hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids", "mathPr", "attachedSchema",
                      "themeFontLang", "clrSchemeMapping", "doNotIncludeSubdocsInStats", "doNotAutoCompressPictures",
                      "forceUpgrade", "captions", "readModeInkLockDown", "smartTagType", "schemaLibrary", "shapeDefaults",
                      "doNotEmbedSmartTags", "decimalSymbol", "listSeparator")


def _wd_update_fields(doc):
    """3.15: Word fills in the fields again when the file opens (a new table of contents' page numbers, new captions'
    numbers) — settings' updateFields, in its place among the settings."""
    st = doc.settings.element
    if st.find(_wd_qn("w:updateFields")) is not None:
        return
    uf = _wd_new("w:updateFields", val="true")
    for c in st:
        if _wd_tag(c)[1] in _WD_SETTINGS_AFTER:
            c.addprevious(uf)
            return
    st.append(uf)


def _wd_hf_write(doc, ctx, edits):
    """3.15: a section's header and footer as the editor set them: one line each — left, middle and right ({page} and
    {pages} are Word's PAGE and NUMPAGES fields), at the tab stops Word's Header and Footer styles use — and "different
    first page"."""
    if not isinstance(edits, list):
        return
    secs = list(doc.sections)
    tw = int(ctx.text_width() * 20)

    def runs(text, p):
        for piece in re.split(r"(\{page\}|\{pages\})", text):
            if not piece:
                continue
            if piece in ("{page}", "{pages}"):
                for kind, val in (("begin", None), ("instr", " PAGE " if piece == "{page}" else " NUMPAGES "), ("separate", None),
                                  ("text", "1"), ("end", None)):
                    r = _wd_new("w:r")
                    if kind == "instr":
                        e = _wd_new("w:instrText")
                        e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        e.text = val
                    elif kind == "text":
                        e = _wd_new("w:t")
                        e.text = val
                    else:
                        e = _wd_new("w:fldChar", fldCharType=kind)
                    r.append(e)
                    p.append(r)
                continue
            for k, part in enumerate(piece.split("\t")):
                if k:
                    r = _wd_new("w:r")
                    r.append(_wd_new("w:tab"))
                    p.append(r)
                if part:
                    r = _wd_new("w:r")
                    e = _wd_new("w:t")
                    e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    e.text = part
                    r.append(e)
                    p.append(r)

    def write(hf, slots, style):
        if not isinstance(slots, dict):
            return
        l, c, r = [_wd_clean(slots.get(k) or "")[:300].replace("\t", " ").strip() for k in ("l", "c", "r")]
        el = hf._element
        for x in list(el):
            if _wd_tag(x)[1] in ("p", "tbl", "sdt"):
                el.remove(x)
        p = _wd_new("w:p")
        ppr = _wd_new("w:pPr")
        try:
            ctx.ensure_style(style)
            ppr.append(_wd_new("w:pStyle", val=style))
        except WordEditError:
            pass
        filled = [s for s in (l, c, r) if s]
        if len(filled) > 1:
            tabs = _wd_new("w:tabs")
            tabs.append(_wd_new("w:tab", val="center", pos=tw // 2))
            tabs.append(_wd_new("w:tab", val="right", pos=tw))
            ppr.append(tabs)
            text = l + "\t" + c + "\t" + r if c or not r else l + "\t\t" + r
        else:
            text = filled[0] if filled else ""
            if c:
                ppr.append(_wd_new("w:jc", val="center"))
            elif r:
                ppr.append(_wd_new("w:jc", val="right"))
        if len(ppr):
            p.append(ppr)
        runs(text.rstrip("\t"), p)
        el.append(p)

    for e in edits[:40]:
        if not isinstance(e, dict):
            continue
        i = int(_wd_num(e.get("i"), 0) or 0)
        if i < 0 or i >= len(secs):
            continue
        s = secs[i]
        if "tp" in e:
            s.different_first_page_header_footer = bool(e.get("tp"))
        for key, style in (("h", "Header"), ("f", "Footer")):
            if key in e:
                hf = s.header if key == "h" else s.footer
                if hf.is_linked_to_previous:
                    hf.is_linked_to_previous = False
                write(hf, e.get(key), style)


def word_save(src_path, plan, out_dir, assets=None, name=""):
    """The Word editor's Save: the original .docx (or none, for a new document) plus the plan → the new .docx.
    5.7: a new document says its own name and today's date about itself (Word's File > Info showed "python-docx" and
    23 December 2013, from the empty file it grew from); a file that was opened keeps what it says, with today as the
    day it was last changed."""
    from docx import Document
    if not isinstance(plan, dict) or not isinstance(plan.get("body"), list):
        raise WordEditError(_WD_BAD)
    if src_path:
        doc = _wd_load(src_path)
        if plan.get("sig") and plan.get("sig") != _wd_sig(src_path, doc):
            raise WordEditError("This isn't the file that was opened — please open it again.")
    else:
        doc = Document()
    _wd_restyle(doc, plan.get("restyle"))            # 5.7: the design chosen in the editor (before anything reads the styles)
    ctx = _WdCtx(doc, view=False, assets=assets)
    body = doc.element.body
    original = [c for c in body]
    sect = original[-1] if original and _wd_is(original[-1], "sectPr") else None
    ctx.container(body, "b")
    follow, pending = {}, []                     # bookmarks and the like between blocks stay before the next block
    for n, c in enumerate(original):
        if c is sect:
            continue
        bid = "b%d" % n
        if bid in ctx.blocks:
            follow[bid], pending = pending, []
        else:
            pending.append(c)
    used = set()
    built = ctx.build(plan["body"], used)
    for c in original:
        body.remove(c)
    kept = set()
    for el, bid in built:
        for x in follow.get(bid, []):
            body.append(x)
        body.append(el)
        kept.add(bid)
    for bid, xs in follow.items():
        if bid not in kept:
            for x in xs:
                body.append(x)
    for x in pending:
        body.append(x)
    if not any(_wd_is(c, "p") or _wd_is(c, "tbl") for c in body):
        body.append(_wd_new("w:p"))
    if sect is not None:
        body.append(sect)
    notes = plan.get("notes")                       # 5.8: a note's words changed in Write ({"foot:3": words})
    if isinstance(notes, dict):
        for key, words in list(notes.items())[:2000]:
            kind, _, nid = str(key).partition(":")
            if kind in ("foot", "end") and re.fullmatch(r"-?\d{1,6}", nid):
                ctx.notes_of(kind).rewrite(nid, str(words or ""))
    for kind in ("foot", "end"):
        if kind in getattr(ctx, "_notes", {}) or isinstance(notes, dict) or plan.get("tidy_notes"):
            nt = ctx.notes_of(kind)
            nt.tidy(doc.element)
            nt.save()
    if isinstance(plan.get("sources58"), dict):     # 5.8: the person's sources, where Word keeps a document's own
        _wd_sources_save(doc, plan["sources58"])
    _wd_page_setup(doc, plan.get("page"))           # 3.14: size, orientation and margins
    _wd_hf_write(doc, ctx, plan.get("hf"))           # 3.15: headers and footers
    _wd_page_numbers(doc, plan.get("numbers"), plan.get("numfmt"))       # 3.14: page numbers (3.15: how they read)
    if getattr(ctx, "fields_dirty", False) or plan.get("fields"):     # 3.15: Word fills in new tables of contents, captions
        _wd_update_fields(doc)
    if src_path:
        try:
            import datetime as _dt
            doc.core_properties.modified = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, tzinfo=None)
        except Exception:
            pass
    else:
        _finish_docx(doc, title=str(name or "")[:120])
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "edited.docx")
    doc.save(out)
    return out


CONVERTERS = {
    ("docx", "pdf"): docx_to_pdf,
    ("docx", "pptx"): docx_to_pptx,
    ("pptx", "docx"): pptx_to_docx,
    ("pdf", "docx"): pdf_to_docx,
    ("pdf", "pptx"): pdf_to_pptx,
    ("xlsx", "docx"): xlsx_to_docx,
    ("docx", "xlsx"): docx_to_xlsx,
    ("pptx", "pptx"): pptx_to_pptx,
    ("pptx", "pdf"): pptx_to_pdf,
    ("xlsx", "pdf"): xlsx_to_pdf,
}


def convert(src_path, from_fmt, to_fmt, out_dir, style=None, pptx_options=None):
    # Confirmed directly: a zero-byte upload doesn't fail at all for
    # some conversion pairs (docx->pdf via LibreOffice happily produces
    # a "successful," completely blank PDF from an empty source) —
    # arguably worse than an error, since the user has no idea their
    # own file was the problem rather than the tool. One check here
    # covers every conversion pair, since they all route through this
    # single function.
    if os.path.getsize(src_path) == 0:
        raise ConversionError("This file appears to be empty — there's nothing to convert.")
    key = (from_fmt.lower(), to_fmt.lower())
    if key not in CONVERTERS:
        raise ConversionError(f"Unsupported conversion: {from_fmt} -> {to_fmt}")
    # pptx_options is deliberately only ever forwarded for the pptx->pptx
    # ("Fix Slides") pair specifically, not passed generically to
    # whichever converter `key` happens to resolve to — every other
    # converter function has no matching keyword arguments at all, so
    # passing this through unconditionally would be a hard TypeError on
    # every other conversion pair the moment a caller supplied it.
    if key == ("pptx", "pptx") and pptx_options:
        return CONVERTERS[key](src_path, out_dir, **pptx_options)
    if style:
        return strip_tool_marks(CONVERTERS[key](src_path, out_dir, style=style))
    return strip_tool_marks(CONVERTERS[key](src_path, out_dir))


# ------------------------------------------------------- raw text -> PPTX
_SUMMARY_CHART_TYPES = {
    "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "line": XL_CHART_TYPE.LINE,
    "pie": XL_CHART_TYPE.PIE,
}


# 5.3: the Summary deck, finished. The owner, 11 Nov 2026: "I want the slides to be a perfectly completed, matured, and
# well line spaced with perfect fonts PowerPoint" and "And remove the emojis".
#
# The file is a real PowerPoint deck now, not text boxes on blank slides: a theme with its two fonts, a master, named
# layouts, and every slide's heading and words in the layout's own placeholders (so PowerPoint's outline, "Reset", a
# change of font or layout, and a screen reader all work). It stays plain: white, black words, nothing drawn (R4);
# a chart is the one thing in colour (the owner, 12 Nov 2026: "Keep the charts colored.").
#   - Fonts every phone and computer has, so the deck looks the same wherever it is opened: Times New Roman for
#     headings, Arial for the words. (The old deck named no font and got Calibri, which an iPhone doesn't have: it
#     showed another font there, with other line breaks.) Liberation Serif and Sans, on the server, have their widths.
#   - Line spacing is set, not left to chance: headings close-set, 1.1 lines inside a point, a clear gap between
#     points, a wider one above a sub-heading. (All of it is space ABOVE a line: Slide Studio draws that, and a
#     slide's first line is told to take none, since PowerPoint would add it and LibreOffice would not.)
#   - Complete: a cover with a line under the title, the fixed order of slides, the deck's title and the slide's number
#     at the foot of every slide, "(continued)" beside a heading that carries on.
#   - Nothing is shrunk to fit (R7). Words are measured with the fonts' own widths; a slide takes what it holds and
#     the rest carries on, shared evenly: a sub-heading stays with its points, and no slide is left with a stray line.
#   - No emoji anywhere, whatever the plan holds.
_SD_HEAD_FONT = "Times New Roman"
_SD_TEXT_FONT = "Arial"
_SD_IN = 914400
_SD_SLIDE_W, _SD_SLIDE_H = 12192000, 6858000          # PowerPoint's own widescreen: 13.333 in x 7.5 in
_SD_LEFT = 0.95                                        # inches: the left and right margins
_SD_WIDTH = _SD_SLIDE_W / _SD_IN - 2 * _SD_LEFT        # 11.43 in of words
_SD_TITLE_TOP, _SD_TITLE_STEP = 0.62, 0.6              # a heading's top; what a second line of heading takes
_SD_BODY_TOP, _SD_BODY_BOTTOM = 1.8, 6.75              # the words, under a one-line heading
_SD_FOOT_TOP, _SD_FOOT_H = 6.93, 0.3
_SD_COVER_LEFT, _SD_COVER_TOP, _SD_COVER_H, _SD_COVER_GAP = 1.4, 1.3, 2.45, 0.32
_SD_TITLE_PT, _SD_COVER_PT, _SD_FOOT_PT, _SD_CHART_PT = 40, 54, 12, 16
_SD_LINE = 1.2                                         # one line at 100%, in ems (PowerPoint's rule, and LibreOffice's)
_SD_INK, _SD_INK_2, _SD_INK_3, _SD_LINK = "000000", "404040", "595959", "1F3A5F"
# A chart keeps its colours (the owner, 12 Nov 2026, on 5.3's first pictures, where the chart was drawn in greys: "Keep
# the charts colored."). Eight hues in a fixed order, checked for people who see colours differently (neighbours stay
# apart for protanopia and deuteranopia) and for ordinary sight; three of them are light on white, so every mark also
# carries its value in black and a pie has its legend. The words stay black: colour is for the marks only.
_SD_CHART_COLOURS = ("2A78D6", "EB6834", "1BAF7A", "EDA100", "E87BA4", "008300", "6250D6", "E34948")
_SD_PIE_MAX = len(_SD_CHART_COLOURS)       # a pie with more slices than colours is drawn as bars: one hue, every slice named
# a line's kind: font (h heading, t text), size, line spacing, space above it (none on a slide's first line), where its
# words start (inches)
_SD_STYLE = {
    "sub": ("h", 28, 1.0, 24, 0.0),            # a sub-heading
    "pt": ("t", 22, 1.1, 10, 0.34),            # a point under it
    "bul": ("t", 22, 1.1, 10, 0.34),           # a point on a slide without sub-headings
    "num": ("t", 22, 1.1, 10, 0.5),            # a numbered line (the outline, questions)
    "line": ("t", 24, 1.1, 12, 0.0),           # a plain line (a presenter's name)
    "ref": ("t", 20, 1.1, 11, 0.45),           # a reference, its second line set in
}
_SD_STYLE["subc"] = _SD_STYLE["sub"]           # a sub-heading again, on the slide its section carries on to
# Character widths, " " to "~", in thousandths of an em (Arial's and Times New Roman's own tables)
_SD_W_TEXT = (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
              556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
              1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
              667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
              333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
              556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584)
_SD_W_HEAD = (250, 333, 408, 500, 500, 833, 778, 180, 333, 333, 500, 564, 250, 333, 250, 278,
              500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 278, 278, 564, 564, 564, 444,
              921, 722, 667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889, 722, 722,
              556, 722, 667, 556, 611, 722, 722, 944, 722, 722, 611, 333, 278, 333, 469, 500,
              333, 444, 500, 444, 500, 444, 333, 500, 500, 278, 278, 500, 278, 778, 500, 500,
              500, 500, 333, 389, 278, 500, 500, 722, 500, 500, 444, 480, 200, 480, 541)
_SD_W_MORE = {"t": {"‘": 222, "’": 222, "‚": 222, "“": 333, "”": 333, "„": 333, "—": 1000, "–": 556, "•": 350, "…": 1000,
                    "·": 333, "°": 400, "±": 549, "×": 584, "÷": 549, "€": 556, "£": 556, "™": 1000, "−": 584, "\u00a0": 278},
              "h": {"‘": 333, "’": 333, "‚": 333, "“": 444, "”": 444, "„": 444, "—": 1000, "–": 500, "•": 350, "…": 1000,
                    "·": 333, "°": 400, "±": 549, "×": 564, "÷": 549, "€": 500, "£": 500, "™": 980, "−": 564, "\u00a0": 250}}
# Emoji: every pictograph of the emoji planes; the older symbols that phones draw as emoji by themselves; any symbol
# asked to be drawn as one (followed by U+FE0F); and what joins or colours them. Signs that mean something in study
# notes are NOT emoji and stay: ♀ ♂ ♯ ♭ ♠ ♥ ✓ ✗ ✔ ✖ ★ ● □ △ ⌊ ⌋ → ➡ © ™ and the like.
_SD_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U000E0020-\U000E007F]"
    "|[\u203C-\u2121\u2123-\u3299]\uFE0F"
    "|[\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615\u2648-\u2653\u267F\u2693\u26A1\u26AA\u26AB\u26BD\u26BE\u26C4\u26C5\u26CE"
    "\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705\u270A\u270B\u2728\u274C\u274E\u2753-\u2755\u2757\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55]"
    "|[\u2600-\u2604\u260E\u2618\u261D\u2620\u2639\u263A\u2668\u267B\u2692-\u2694\u2696\u2697\u2699\u26A0\u26B0\u26B1\u26C8\u26CF\u26D1\u26D3\u26E9"
    "\u26F0\u26F1\u26F4\u26F7-\u26F9\u2702\u2708\u2709\u270C\u270D\u270F\u2712\u2733\u2734\u2744\u2747\u2763\u2764\u2328\u23CF\u23ED-\u23EF\u23F1\u23F2"
    "\u23F8-\u23FA]"
    "|[\uFE00-\uFE0F\u200D\u20E3]")
_SD_CONT = " (continued)"


def _sd_clean(text, cap=600):
    """Words as they go on a slide: no emoji or pictographs, no Markdown marks, single spaces."""
    raw = str(text or "")
    t = _SD_EMOJI.sub("", raw)
    if t != raw:
        t = re.sub(r"\s+([.,;:!?])", r"\1", t)             # no space left before the full stop where one stood
    t = re.sub(r"\*{1,3}(?=\S)(.+?)(?<=\S)\*{1,3}", r"\1", t)
    t = re.sub(r"(?<![\w/])_{1,2}(?=\S)(.+?)(?<=\S)_{1,2}(?![\w/])", r"\1", t)
    t = re.sub(r"`([^`\n]+)`", r"\1", t)
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", t)
    t = re.sub(r"^\s*(?:[•▪●◦‣⁃∙·]+\s*|[-–—*]\s+)", "", t)                                   # a bullet typed into the words
    t = re.sub(r"\s+", " ", t).strip()
    return t[:cap].rstrip()


def _sd_pt(text, size, face):
    """How wide `text` is, in points, in the heading font ("h") or the text font ("t") at `size`."""
    table, more = (_SD_W_HEAD, _SD_W_MORE["h"]) if face == "h" else (_SD_W_TEXT, _SD_W_MORE["t"])
    total = 0
    for ch in text:
        o = ord(ch)
        if 32 <= o <= 126:
            total += table[o - 32]
            continue
        w = more.get(ch)
        if w is None:
            base = unicodedata.normalize("NFD", ch)[:1]
            bo = ord(base) if base else 0
            if 32 <= bo <= 126:
                w = table[bo - 32]                       # é is as wide as e
            elif unicodedata.combining(ch):
                w = 0
            elif 0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFF60:
                w = 1000
            else:
                w = 620
        total += w
    return total * size / 1000.0


def _sd_wrap(text, size, width_pt, face, slack=0.98):
    """(lines, width of the last one) for `text` in `width_pt`, broken at spaces as a slide breaks it (a word longer
    than a line breaks where it must). The width is taken a little short: a line that only just fits may not."""
    width_pt = max(width_pt * slack, size)
    space = _sd_pt(" ", size, face)
    lines, cur, started = 1, 0.0, False
    for word in str(text).replace("\u00a0", " ").split():
        w = _sd_pt(word, size, face)
        if started and cur + space + w <= width_pt:
            cur += space + w
            continue
        if started:
            lines += 1
        started = True
        while w > width_pt:
            lines += 1
            w -= width_pt
        cur = w
    return lines, cur


def _sd_height(line, width_in):
    """(points of height, space above) for one line of a slide's words: (kind, words)."""
    face, size, spacing, above, indent = _SD_STYLE[line[0]]
    words = line[1]                  # 7.7: a sub-heading that carries on is written again without "(continued)"
    n = _sd_wrap(words, size, (width_in - indent) * 72.0, face)[0]
    return n * size * _SD_LINE * spacing, above


def _sd_used(lines, width_in):
    """What these lines take on a slide, top to bottom (no space above the first)."""
    used = 0.0
    for i, line in enumerate(lines):
        h, above = _sd_height(line, width_in)
        used += h + (above if i else 0)
    return used


def _sd_split(block, room, width_in):
    """A section too tall for one slide, in parts that fit: its sub-heading again on each, marked."""
    parts, cur = [], [block[0]]
    for p in block[1:]:
        if len(cur) > 1 and _sd_used(cur + [p], width_in) > room:
            parts.append(cur)
            cur = [("subc", block[0][1])]
        cur.append(p)
    parts.append(cur)
    return parts


def _sd_pages(blocks, room_of, width_in):
    """Blocks of lines (a sub-heading with its points; or one line of a list) into slides: as few as hold them, and
    then shared evenly, so that no slide is left with a stray line or two. room_of(n) is the room on the n-th slide,
    in points. A sub-heading stays with its points; only a section too tall for a slide is carried over."""
    tight = min(room_of(0), room_of(1))
    parts = []                                           # (lines, must it start a slide?)
    for block in blocks:
        if not block:
            continue
        if block[0][0] == "sub" and len(block) > 2 and _sd_used(block, width_in) > tight:
            parts.extend((piece, n > 0) for n, piece in enumerate(_sd_split(block, tight, width_in)))
        else:
            parts.append((list(block), False))
    if not parts:
        return [[]]
    n = len(parts)
    used = {}

    def take(i, j):                                      # what parts i..j-1 need together
        if (i, j) not in used:
            used[(i, j)] = _sd_used([line for part, _ in parts[i:j] for line in part], width_in)
        return used[(i, j)]

    def fits(i, j, page):
        if any(forced for _, forced in parts[i + 1:j]):
            return False
        return j - i == 1 or take(i, j) <= room_of(page)

    # the fewest slides, filling each in turn
    count, i = 0, 0
    while i < n:
        j = i + 1
        while j < n and fits(i, j + 1, count):
            j += 1
        i, count = j, count + 1
    if count == 1:
        return [[line for part, _ in parts for line in part]]
    # the same number of slides, the emptiest of them as full as can be (then the fullest as light as can be)
    best = [[None] * (count + 1) for _ in range(n + 1)]
    best[0][0] = (1e9, 0.0, None)
    for j in range(1, n + 1):
        for page in range(1, min(j, count) + 1):
            for i in range(page - 1, j):
                prev = best[i][page - 1]
                if prev is None or not fits(i, j, page - 1):
                    continue
                h = take(i, j)
                cand = (min(prev[0], h), max(prev[1], h), i)
                cur = best[j][page]
                if cur is None or (cand[0], -cand[1]) > (cur[0], -cur[1]):
                    best[j][page] = cand
    pages, j, page = [], n, count
    while page > 0:
        i = best[j][page][2]
        pages.append([line for part, _ in parts[i:j] for line in part])
        j, page = i, page - 1
    return pages[::-1]


def _sd_heading_fit(text, continued=False):
    """(size, lines) of a slide's heading: 40 pt on one line or two; a longer one is set a little smaller."""
    width = _SD_WIDTH * 72.0
    for size in (_SD_TITLE_PT, 34, 30):
        n, last = _sd_wrap(text, size, width, "h", 0.99)
        if continued and last + _sd_pt(_SD_CONT, size * 0.6, "h") > width * 0.99:
            n += 1
        if n <= 2:
            break
    return size, min(n, 3)


def _sd_body_top(text, continued=False):
    size, n = _sd_heading_fit(text, continued)
    return _SD_BODY_TOP + (n - 1) * _SD_TITLE_STEP * size / _SD_TITLE_PT


# ---------------------------------------------------------------- the deck's own theme, master and layouts
def _sd_el(tag, parent=None, **attrs):
    el = etree.SubElement(parent, pptx_qn(tag)) if parent is not None else etree.Element(pptx_qn(tag))
    for k, v in attrs.items():
        el.set(k, str(v))
    return el


def _sd_emu(inches):
    return int(round(inches * _SD_IN))


def _sd_fill(parent, colour):
    fill = _sd_el("a:solidFill", parent)
    if re.fullmatch(r"[0-9A-Fa-f]{6}", colour):
        _sd_el("a:srgbClr", fill, val=colour.upper())
    else:
        _sd_el("a:schemeClr", fill, val=colour)
    return fill


def _sd_level(parent, n, size, font="+mn-lt", colour="tx1", mar=0.0, hang=0.0, bullet=None, spacing=None, above=0, algn="l"):
    """<a:lvlNpPr>: how level n of a text looks."""
    lv = _sd_el("a:lvl%dpPr" % n, parent, marL=_sd_emu(mar), indent=-_sd_emu(hang), algn=algn, defTabSz=914400, rtl=0, eaLnBrk=1, latinLnBrk=0, hangingPunct=1)
    if spacing:
        _sd_el("a:spcPct", _sd_el("a:lnSpc", lv), val=int(round(spacing * 100000)))
    _sd_el("a:spcPts", _sd_el("a:spcBef", lv), val=int(above * 100))
    _sd_el("a:spcPts", _sd_el("a:spcAft", lv), val=0)
    if bullet:
        _sd_el("a:buFont", lv, typeface="Arial")
        _sd_el("a:buChar", lv, char=bullet)
    else:
        _sd_el("a:buNone", lv)
    rpr = _sd_el("a:defRPr", lv, sz=int(size * 100), b=0, i=0, kern=1200)
    _sd_fill(rpr, colour)
    _sd_el("a:latin", rpr, typeface=font)
    _sd_el("a:ea", rpr, typeface=font.replace("-lt", "-ea"))
    _sd_el("a:cs", rpr, typeface=font.replace("-lt", "-cs"))
    return lv


def _sd_body_levels(parent, sections=False):
    """The levels of a slide's words: points (or, on a slide in sections, a sub-heading and then its points)."""
    n = 1
    if sections:
        face, size, spacing, above, _ = _SD_STYLE["sub"]
        _sd_level(parent, 1, size, font="+mj-lt", spacing=spacing, above=above)
        n = 2
    face, size, spacing, above, indent = _SD_STYLE["pt"]
    _sd_level(parent, n, size, mar=indent, hang=indent, bullet="•", spacing=spacing, above=above)
    _sd_level(parent, n + 1, 20, mar=indent + 0.36, hang=0.3, bullet="–", spacing=1.1, above=8)
    _sd_level(parent, n + 2, 18, mar=indent + 0.7, hang=0.28, bullet="•", spacing=1.1, above=6)
    for k in range(n + 3, 10):
        _sd_level(parent, k, 16, mar=indent + 0.7 + 0.32 * (k - n - 2), hang=0.26, bullet="–" if (k - n) % 2 else "•", spacing=1.1, above=6)


def _sd_place(sp, x, y, w, h, anchor=None):
    """Puts a placeholder where it belongs, with no inner margins (its words start exactly at the margin) and no
    shrinking to fit."""
    sppr = sp.find(pptx_qn("p:spPr"))
    for old in sppr.findall(pptx_qn("a:xfrm")):
        sppr.remove(old)
    xfrm = _sd_el("a:xfrm")
    _sd_el("a:off", xfrm, x=_sd_emu(x), y=_sd_emu(y))
    _sd_el("a:ext", xfrm, cx=_sd_emu(w), cy=_sd_emu(h))
    sppr.insert(0, xfrm)
    bp = sp.find(pptx_qn("p:txBody")).find(pptx_qn("a:bodyPr"))
    for k in ("lIns", "tIns", "rIns", "bIns"):
        bp.set(k, "0")
    if anchor:
        bp.set("anchor", anchor)
    bp.set("wrap", "square")
    for child in list(bp):
        bp.remove(child)
    _sd_el("a:noAutofit", bp)


def _sd_ph(tree, ph_type=None, idx=None):
    """The placeholder of this type (or this idx) in a master, a layout or a slide."""
    for sp in tree.iter(pptx_qn("p:sp")):
        ph = sp.find(".//" + pptx_qn("p:ph"))
        if ph is None:
            continue
        if (ph_type is None or ph.get("type") == ph_type) and (idx is None or ph.get("idx") == str(idx)):
            return sp
    return None


def _sd_list_style(sp):
    """The placeholder's own list style, emptied (to be written)."""
    tx = sp.find(pptx_qn("p:txBody"))
    ls = tx.find(pptx_qn("a:lstStyle"))
    if ls is None:
        ls = _sd_el("a:lstStyle")
        tx.find(pptx_qn("a:bodyPr")).addnext(ls)
    for child in list(ls):
        ls.remove(child)
    return ls


def _sd_prompt(sp, lines):
    """The words a layout shows in PowerPoint's "Slide Master" view and in an empty placeholder (never printed)."""
    tx = sp.find(pptx_qn("p:txBody"))
    for p in tx.findall(pptx_qn("a:p")):
        tx.remove(p)
    for lvl, words in lines:
        p = _sd_el("a:p", tx)
        if lvl:
            _sd_el("a:pPr", p, lvl=lvl)
        r = _sd_el("a:r", p)
        _sd_el("a:rPr", r, lang="en-US")
        _sd_el("a:t", r).text = words


def _sd_presentation(head_font=None, text_font=None):
    """A new presentation with the deck's theme, master and layouts. Returns (prs, layouts by name)."""
    head_font, text_font = head_font or _SD_HEAD_FONT, text_font or _SD_TEXT_FONT
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(_SD_SLIDE_W), Emu(_SD_SLIDE_H)
    master = prs.slide_master
    # ---- the theme: two fonts, black on white, the chart's colours for anything drawn (a chart, a shape someone adds)
    part = master.part.part_related_by(_PPTX_RT.THEME)
    theme = _safe_xml(part.blob)
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    theme.set("name", "Academic-Home Plain")
    scheme = theme.find(".//" + ns + "clrScheme")
    scheme.set("name", "Academic-Home Plain")
    colours = {"dk1": _SD_INK, "lt1": "FFFFFF", "dk2": _SD_INK_2, "lt2": "F2F2F2", "accent1": _SD_CHART_COLOURS[0], "accent2": _SD_CHART_COLOURS[1],
               "accent3": _SD_CHART_COLOURS[2], "accent4": _SD_CHART_COLOURS[3], "accent5": _SD_CHART_COLOURS[4], "accent6": _SD_CHART_COLOURS[5],
               "hlink": _SD_LINK, "folHlink": _SD_INK_2}
    for el in scheme:
        name = etree.QName(el).localname
        if name in colours:
            for child in list(el):
                el.remove(child)
            etree.SubElement(el, ns + "srgbClr", val=colours[name])
    fonts = theme.find(".//" + ns + "fontScheme")
    fonts.set("name", "Academic-Home Plain")
    for tag, face in (("majorFont", head_font), ("minorFont", text_font)):
        f = fonts.find(ns + tag)
        for child in list(f):
            f.remove(child)
        etree.SubElement(f, ns + "latin", typeface=face)
        etree.SubElement(f, ns + "ea", typeface="")
        etree.SubElement(f, ns + "cs", typeface="")
    part._blob = etree.tostring(theme, xml_declaration=True, encoding="UTF-8", standalone=True)

    # ---- the master: where the heading, the words and the foot of a slide sit, and how each level of text looks
    m = master._element
    _sd_place(_sd_ph(m, "title"), _SD_LEFT, _SD_TITLE_TOP, _SD_WIDTH, _SD_BODY_TOP - _SD_TITLE_TOP - 0.1, anchor="t")
    _sd_place(_sd_ph(m, "body"), _SD_LEFT, _SD_BODY_TOP, _SD_WIDTH, _SD_BODY_BOTTOM - _SD_BODY_TOP, anchor="t")
    for kind, x, w, algn in (("ftr", _SD_LEFT, 8.4, "l"), ("dt", _SD_LEFT + 8.5, 1.8, "r"), ("sldNum", _SD_LEFT + _SD_WIDTH - 1.0, 1.0, "r")):
        sp = _sd_ph(m, kind)
        _sd_place(sp, x, _SD_FOOT_TOP, w, _SD_FOOT_H, anchor="ctr")
        _sd_level(_sd_list_style(sp), 1, _SD_FOOT_PT, colour=_SD_INK_3, algn=algn)
    styles = m.find(pptx_qn("p:txStyles"))
    for child in list(styles):
        styles.remove(child)
    _sd_level(_sd_el("p:titleStyle", styles), 1, _SD_TITLE_PT, font="+mj-lt", spacing=0.9)
    _sd_body_levels(_sd_el("p:bodyStyle", styles))
    other = _sd_el("p:otherStyle", styles)
    for k in range(1, 10):
        _sd_level(other, k, 18, mar=0.5 * (k - 1))

    # ---- the layouts (python-pptx's own eleven, re-set; three are made into this deck's, three go)
    lay = list(prs.slide_layouts)
    names = {}

    def name_it(layout, name, kind=None):
        el = layout._element
        el.find(pptx_qn("p:cSld")).set("name", name)
        if kind is None:
            el.attrib.pop("type", None)
            el.set("userDrawn", "1")
        el.set("preserve", "1")
        names[name] = layout

    def like_content(layout):
        """Gives a layout its own copy of what "Title and Content" holds."""
        src = lay[1]._element.find(pptx_qn("p:cSld")).find(pptx_qn("p:spTree"))
        cs = layout._element.find(pptx_qn("p:cSld"))
        cs.remove(cs.find(pptx_qn("p:spTree")))
        cs.insert(0, copy.deepcopy(src))
        return layout._element

    cover_w = _SD_SLIDE_W / _SD_IN - 2 * _SD_COVER_LEFT

    def big_title(sp):
        _sd_place(sp, _SD_COVER_LEFT, _SD_COVER_TOP, cover_w, _SD_COVER_H, anchor="b")
        _sd_level(_sd_list_style(sp), 1, _SD_COVER_PT, font="+mj-lt", spacing=0.9, algn="ctr")

    # Title Slide: the title large and centred, a line or two of words under it, nothing at the foot
    cover = lay[0]._element
    big_title(_sd_ph(cover, "ctrTitle"))
    sub = _sd_ph(cover, "subTitle")
    _sd_place(sub, _SD_COVER_LEFT, _SD_COVER_TOP + _SD_COVER_H + _SD_COVER_GAP, cover_w, 1.7, anchor="t")
    ls = _sd_list_style(sub)
    _sd_level(ls, 1, 24, colour="tx2", spacing=1.1, algn="ctr")
    for k in range(2, 10):
        _sd_level(ls, k, 20, colour="tx2", spacing=1.1, above=8, algn="ctr")
    name_it(lay[0], "Title Slide", "title")
    name_it(lay[1], "Title and Content", "obj")
    # Sub-headings and Points: level 1 is a sub-heading in the heading font, level 2 its points
    b = _sd_ph(like_content(lay[2]), idx=1)
    _sd_body_levels(_sd_list_style(b), sections=True)
    _sd_prompt(b, [(0, "Sub-heading"), (1, "A point about it"), (1, "Another point"), (2, "A detail")])
    name_it(lay[2], "Sub-headings and Points")
    # Two Content: two columns of points
    half = (_SD_WIDTH - 0.5) / 2
    for idx, x in ((1, _SD_LEFT), (2, _SD_LEFT + half + 0.5)):
        sp = _sd_ph(lay[3]._element, idx=idx)
        _sd_place(sp, x, _SD_BODY_TOP, half, _SD_BODY_BOTTOM - _SD_BODY_TOP, anchor="t")
        _sd_body_levels(_sd_list_style(sp))
    name_it(lay[3], "Two Content", "twoObj")
    # References: each one a paragraph, its second line set in
    b = _sd_ph(like_content(lay[4]), idx=1)
    ls = _sd_list_style(b)
    face, size, spacing, above, indent = _SD_STYLE["ref"]
    for k in range(1, 10):
        _sd_level(ls, k, size, mar=indent + 0.3 * (k - 1), hang=indent, spacing=spacing, above=above)
    _sd_prompt(b, [(0, "Author, A. (Year). Title of the work. Publisher or journal.")])
    name_it(lay[4], "References")
    name_it(lay[5], "Title Only", "titleOnly")
    name_it(lay[6], "Blank", "blank")
    # Closing: one large line, where the cover's title sits
    end = lay[7]._element
    tree = end.find(pptx_qn("p:cSld")).find(pptx_qn("p:spTree"))
    for sp in list(tree.findall(pptx_qn("p:sp"))):
        if sp.find(".//" + pptx_qn("p:ph")).get("type") not in ("title", "dt", "ftr", "sldNum"):
            tree.remove(sp)
    big_title(_sd_ph(end, "title"))
    name_it(lay[7], "Closing")
    for extra in lay[8:]:
        prs.slide_layouts.remove(extra)
    # no layout shrinks its heading or its words to fit
    for layout in prs.slide_layouts:
        for bp in layout._element.iter(pptx_qn("a:bodyPr")):
            for child in list(bp):
                if etree.QName(child).localname in ("normAutofit", "spAutoFit"):
                    bp.remove(child)
    return prs, names


def _sd_notes(sd):
    """5.7: a defence slide's presenter's notes as the words of the file's notes pane (server/defence.py writes them)."""
    notes = sd.get("notes") if isinstance(sd, dict) else None
    if not isinstance(notes, dict):
        return ""
    try:
        from defence import notes_text
        return _sd_clean_notes(notes_text(notes, len(sd.get("marks") or [])))
    except Exception:
        return ""


def _sd_clean_notes(text):
    # (what XML cannot hold is taken out; the lines stay)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text or ""))[:3000]


def _sd_run(p, words, size=None, colour=None):
    r = p.add_run()
    r.text = words
    if size:
        r.font.size = Pt(size)
    if colour:
        r.font.color.rgb = PptxRGBColor.from_string(colour)
    return r


def _sd_text(shape, lines):
    """Writes a slide's lines into a placeholder: [(kind, words[, number])]. A paragraph carries only what it needs
    beyond its layout's level: a number, "no bullet", and, on the first line, "no space above"."""
    tf = shape.text_frame
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = True
    body = tf._txBody
    for p in body.findall(pptx_qn("a:p"))[1:]:
        body.remove(p)
    for i, line in enumerate(lines):
        kind, words = line[0], line[1]
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if kind == "pt":
            p.level = 1
        if i == 0:
            # (as a percentage: Slide Studio reads a level's space above in points, from the layout, for the lines
            # after this one; and when it writes the slide again it keeps this mark on the first line only)
            _sd_el("a:spcPct", _sd_el("a:spcBef", p._p.get_or_add_pPr()), val=0)
        if kind in ("num", "line"):
            indent = _SD_STYLE[kind][4]
            ppr = p._p.get_or_add_pPr()
            ppr.set("marL", str(_sd_emu(indent)))
            ppr.set("indent", str(-_sd_emu(indent)))
            if kind == "num":
                auto = _sd_el("a:buAutoNum", ppr, type="arabicPeriod")
                if len(line) > 2 and line[2] > 1:
                    auto.set("startAt", str(line[2]))
            else:
                _sd_el("a:buNone", ppr)
        _sd_run(p, words, size=_SD_STYLE[kind][1] if kind == "line" else None)
        if kind == "ref":
            _link_urls_in_runs(p)
    return tf


def _sd_foot(slide, layout, title, number):
    """The deck's title and the slide's number at the foot, in the layout's own places for them. Their look is
    written on them as well: LibreOffice (the app's preview) doesn't take a footer's from the master."""
    tree = slide.shapes._spTree
    ids = [int(x) for x in tree.xpath(".//p:cNvPr/@id") if str(x).isdigit()]
    nxt = max(ids + [1]) + 1
    for kind, algn in (("ftr", "l"), ("sldNum", "r")):
        src = _sd_ph(layout._element, kind)
        if src is None or (kind == "ftr" and not title):
            continue
        el = copy.deepcopy(src)
        el.find(".//" + pptx_qn("p:cNvPr")).set("id", str(nxt))
        nxt += 1
        sppr = el.find(pptx_qn("p:spPr"))
        for child in list(sppr):
            sppr.remove(child)                           # its place comes from the layout
        tx = el.find(pptx_qn("p:txBody"))
        for p in tx.findall(pptx_qn("a:p")):
            tx.remove(p)
        p = _sd_el("a:p", tx)
        _sd_el("a:pPr", p, algn=algn)
        holder = _sd_el("a:r", p) if kind == "ftr" else _sd_el("a:fld", p, id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", type="slidenum")
        rpr = _sd_el("a:rPr", holder, lang="en-US", sz=_SD_FOOT_PT * 100, b=0, dirty=0)
        _sd_fill(rpr, _SD_INK_3)
        _sd_el("a:latin", rpr, typeface="+mn-lt")
        _sd_el("a:t", holder).text = title if kind == "ftr" else str(number)
        tree.append(el)


def _sd_heading(slide, text, continued=False, body=None):
    """The slide's heading in its place; "(continued)" beside it, small and grey, when the slide carries on from the
    one before. A heading too long for one line takes a second, and the words under it start a line lower. Returns
    where the words start (inches from the top)."""
    t = slide.shapes.title
    # 7.7 (the owner, 4 Dec 2026: "I don't want you to add anything extra to a result … Absolutely nothing at all"):
    # a slide that carries on from the one before has its heading as it was written, without "(continued)" beside it
    size, n = _sd_heading_fit(text, False)
    tf = t.text_frame
    tf.auto_size = MSO_AUTO_SIZE.NONE
    p = tf.paragraphs[0]
    _sd_run(p, text, size=size if size != _SD_TITLE_PT else None)
    top = _SD_BODY_TOP + (n - 1) * _SD_TITLE_STEP * size / _SD_TITLE_PT
    if n > 1:
        t.left, t.top, t.width, t.height = (Emu(_sd_emu(v)) for v in (_SD_LEFT, _SD_TITLE_TOP, _SD_WIDTH, top - _SD_TITLE_TOP - 0.1))
        if body is not None:
            body.left, body.top, body.width, body.height = (Emu(_sd_emu(v)) for v in (_SD_LEFT, top, _SD_WIDTH, _SD_BODY_BOTTOM - top))
    return top


def _sd_list_kind(sd):
    """What a slide of plain lines is: the presenters' names, the outline, references, questions, or points."""
    kind = str(sd.get("list") or "").lower()
    if kind in ("names", "outline", "refs", "numbered", "points"):
        return kind
    h = re.sub(r"\s+", " ", str(sd.get("header") or "")).strip().lower()
    if h == "presented by":
        return "names"
    if h in ("presentation outline", "outline"):
        return "outline"
    if h.startswith("references"):
        return "refs"
    if h == "discussion":
        return "numbered"
    return "points"


def _sd_chart_plan(chart):
    """A slide's chart as it can be drawn (its kind, names and numbers), or None."""
    if not isinstance(chart, dict) or chart.get("type") not in _SUMMARY_CHART_TYPES:
        return None
    cats, vals = chart.get("categories"), chart.get("values")
    if not isinstance(cats, list) or not isinstance(vals, list) or not cats or len(cats) != len(vals) or len(cats) > 24:
        return None
    try:
        vals = [float(v) for v in vals]
    except (TypeError, ValueError):
        return None
    if any(v != v or v in (float("inf"), float("-inf")) for v in vals) or (chart["type"] == "pie" and (min(vals) < 0 or sum(vals) <= 0)):
        return None
    return {"type": chart["type"], "categories": [str(c) for c in cats], "values": vals, "series_name": str(chart.get("series_name") or "")}


def _sd_chart(slide, chart, top, text_font):
    """The chart: coloured marks on white (_SD_CHART_COLOURS), the value on each in black, the words' own font.
    One series is one colour (the bars of a chart name things, they aren't different series); a pie's slices take the
    colours in their fixed order."""
    ink = [PptxRGBColor.from_string(c) for c in _SD_CHART_COLOURS]
    data = CategoryChartData()
    cats = [_sd_clean(c, 60) or "-" for c in chart["categories"]]
    data.categories = cats
    name = _sd_clean(chart.get("series_name") or "", 90) or "Value"
    data.add_series(name, chart["values"])
    kind = chart["type"]
    if kind == "pie" and len(cats) > _SD_PIE_MAX:
        kind = "bar"
    gf = slide.shapes.add_chart(_SUMMARY_CHART_TYPES[kind], _sd_emu(_SD_LEFT), _sd_emu(top), _sd_emu(_SD_WIDTH), _sd_emu(_SD_BODY_BOTTOM - top), data)
    gf.name = "Chart: " + name
    said = ", ".join("%s %s" % (cat, ("%d" % v) if float(v).is_integer() else ("%.1f" % v)) for cat, v in zip(cats, chart["values"]))
    gf._element.find(".//" + pptx_qn("p:cNvPr")).set("descr", ("%s chart. %s: %s" % ({"bar": "Bar", "line": "Line", "pie": "Pie"}[kind], name, said))[:900])
    c = gf.chart
    c.font.size = Pt(_SD_CHART_PT)
    c.font.name = text_font
    c.font.color.rgb = PptxRGBColor.from_string(_SD_INK)
    c.has_title = True
    c.chart_title.include_in_layout = False
    tf = c.chart_title.text_frame
    tf.text = name
    for r in tf.paragraphs[0].runs:
        r.font.size, r.font.bold, r.font.name = Pt(20), False, text_font
    plot = c.plots[0]
    whole = all(float(v).is_integer() for v in chart["values"])
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.font.size = Pt(_SD_CHART_PT)
    labels.font.name = text_font
    labels.number_format_is_linked = False
    labels.number_format = "#,##0" if whole else "#,##0.0"
    ser = plot.series[0]
    if kind == "pie":
        plot.vary_by_categories = True
        labels.number_format = "0%"
        labels.show_percentage, labels.show_value = True, False
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
        for i in range(len(chart["values"])):
            point = ser.points[i]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = ink[i]
            point.format.line.color.rgb = PptxRGBColor(0xFF, 0xFF, 0xFF)
            point.format.line.width = Pt(2)
        c.has_legend = True
        c.legend.position = XL_LEGEND_POSITION.RIGHT
        c.legend.include_in_layout = False
        c.legend.font.size = Pt(_SD_CHART_PT + 2)
        c.legend.font.name = text_font
        return gf
    c.has_legend = False
    if kind == "bar":
        plot.gap_width = 80
        plot.vary_by_categories = False
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = ink[0]
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
    else:
        ser.smooth = False
        ser.format.line.color.rgb = ink[0]
        ser.format.line.width = Pt(2.5)
        ser.marker.style = XL_MARKER_STYLE.CIRCLE
        ser.marker.size = 8
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = ink[0]
        ser.marker.format.line.color.rgb = ink[0]
        labels.position = XL_LABEL_POSITION.ABOVE
    va, ca = c.value_axis, c.category_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = PptxRGBColor(0xD9, 0xD9, 0xD9)
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(_SD_CHART_PT)
    va.tick_labels.font.name = text_font
    ca.format.line.color.rgb = PptxRGBColor(0x8C, 0x8C, 0x8C)
    ca.format.line.width = Pt(1)
    ca.tick_labels.font.size = Pt(_SD_CHART_PT)
    ca.tick_labels.font.name = text_font
    ca.has_major_gridlines = False
    return gf


def _sd_file_details(prs, title, slides):
    """What the file says about itself: its title, widescreen, how many slides; and nothing left over from the blank
    file it grew from (another program's name, an old printer's settings, a picture of an empty slide)."""
    cp = prs.core_properties
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    cp.title, cp.subject, cp.author, cp.last_modified_by, cp.keywords, cp.comments, cp.category = title[:250], "", "", "", "", "", ""
    cp.created, cp.modified, cp.revision = now, now, 1
    size = prs.part._element.find(pptx_qn("p:sldSz"))
    if size is not None:
        size.attrib.pop("type", None)                    # it said "4:3 screen"
    try:
        pkg = prs.part.package
        for rel in list(pkg._rels.values()):
            if rel.reltype == _PPTX_RT.THUMBNAIL:
                pkg._rels.pop(rel.rId)
            elif rel.reltype == _PPTX_RT.EXTENDED_PROPERTIES:
                rel.target_part._blob = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                    "<PresentationFormat>Widescreen</PresentationFormat>"
                    "<Slides>%d</Slides><Notes>0</Notes><HiddenSlides>0</HiddenSlides></Properties>" % slides).encode("utf-8")
        for rel in list(prs.part.rels.values()):
            if rel.reltype == _PPTX_RT.PRINTER_SETTINGS:
                prs.part.rels.pop(rel.rId)
            elif rel.reltype == _PPTX_RT.VIEW_PROPS:
                part = rel.target_part                   # its guides marked the middle of a 4:3 slide
                part._blob = part.blob.replace(b'<p:guide pos="2880"/>', b'<p:guide pos="3840"/>')
    except Exception:
        pass                                             # details only: the deck itself is whole without them


def summary_slides_to_pptx(slides, out_dir, style="plain", filename="Summary.pptx", head_font=None, text_font=None):
    """Builds the deck from Smart Summarize's slide plan: a finished PowerPoint, plain white with black words (see
    the note above). `style` is kept for older callers; there is one look."""
    if not slides:
        raise ConversionError("No slides to build a presentation from.")
    # ---- the plan, tidied: words cleaned, and a list that was cut into slides of six made whole again
    plan = []
    for sd in slides:
        if not isinstance(sd, dict):
            continue
        header = _sd_clean(sd.get("header"), 140)
        kind = sd.get("kind") if sd.get("kind") in ("cover", "thanks") else None
        if kind:
            plan.append({"kind": kind, "header": header or ("Thank you" if kind == "thanks" else "Presentation"),
                         "lines": [x for x in (_sd_clean(b, 200) for b in (sd.get("bullets") or [])) if x][:3]})
            continue
        if not header:
            continue
        chart = _sd_chart_plan(sd.get("chart"))
        if chart:
            plan.append({"kind": "chart", "header": header, "chart": chart})
            continue
        blocks = []
        for sec in (sd.get("sections") or []):
            if not isinstance(sec, dict):
                continue
            sh = _sd_clean(sec.get("subheading"), 140)
            pts = [("pt", x) for x in (_sd_clean(p, 400) for p in (sec.get("points") or [])) if x]
            if sh:
                blocks.append([("sub", sh)] + pts)
            else:
                blocks.extend([p] for p in pts)
        if blocks:
            if not any(b[0][0] == "sub" for b in blocks):
                blocks = [[("bul", b[0][1])] for b in blocks]
            plan.append({"kind": "words", "header": header, "blocks": blocks, "notes": _sd_notes(sd)})
            continue
        items = [x for x in (_sd_clean(b, 700) for b in (sd.get("bullets") or [])) if x]
        lk = _sd_list_kind(sd)
        if plan and plan[-1]["kind"] == "list" and plan[-1]["list"] == lk and plan[-1]["header"].lower() == header.lower():
            plan[-1]["items"].extend(items)
        elif items:
            plan.append({"kind": "list", "list": lk, "header": header, "items": items})
    if not plan:
        raise ConversionError("No slides to build a presentation from.")

    prs, layouts = _sd_presentation(head_font, text_font)
    text_font = text_font or _SD_TEXT_FONT
    deck_title = next((p["header"] for p in plan if p["kind"] == "cover"), "")
    # 7.7: the deck's title is on its cover, and no longer said again at the foot of every slide (only the slide's
    # number stands there)
    foot = ""
    count = [0]

    def new_slide(layout_name):
        count[0] += 1
        return prs.slides.add_slide(layouts[layout_name])

    def words_slide(layout_name, header, continued, lines, notes=""):
        slide = new_slide(layout_name)
        body = slide.placeholders[1]
        _sd_heading(slide, header, continued, body)
        _sd_text(body, lines)
        _sd_foot(slide, layouts[layout_name], foot, count[0])
        if notes:
            # 5.7: the presenter's notes of a defence slide (what to say, the questions a panel may ask): in the file's
            # notes pane, where only the presenter sees them
            try:
                slide.notes_slide.notes_text_frame.text = notes
            except Exception:
                pass

    last_header = None
    for item in plan:
        kind, header = item["kind"], item["header"]
        if kind in ("cover", "thanks"):
            slide = new_slide("Title Slide" if kind == "cover" else "Closing")
            size = _SD_COVER_PT
            for smaller in (46, 40, 34):
                if _sd_wrap(header, size, (_SD_SLIDE_W / _SD_IN - 2 * _SD_COVER_LEFT) * 72, "h")[0] > 3:
                    size = smaller
            t = slide.shapes.title
            t.text_frame.auto_size = MSO_AUTO_SIZE.NONE
            _sd_run(t.text_frame.paragraphs[0], header, size=size if size != _SD_COVER_PT else None)
            under = slide.placeholders[1] if kind == "cover" else None
            if under is not None and item["lines"]:
                tf = under.text_frame
                tf.auto_size = MSO_AUTO_SIZE.NONE
                for i, words in enumerate(item["lines"]):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    if i:
                        p.level = 1
                    _sd_run(p, words)
            else:
                # nothing under the title: it stands in the middle of the slide
                if under is not None:
                    under._element.getparent().remove(under._element)
                t.left, t.top, t.width, t.height = (Emu(_sd_emu(v)) for v in (_SD_COVER_LEFT, 2.0, _SD_SLIDE_W / _SD_IN - 2 * _SD_COVER_LEFT, 3.1))
                t.text_frame._txBody.find(pptx_qn("a:bodyPr")).set("anchor", "ctr")
            last_header = None
            continue
        same = last_header is not None and header.lower() == last_header.lower()
        last_header = header
        room_of = lambda n: (_SD_BODY_BOTTOM - _sd_body_top(header, same or n > 0)) * 72.0 * 0.97
        if kind == "chart":
            slide = new_slide("Title Only")
            top = _sd_heading(slide, header, same)
            try:
                _sd_chart(slide, item["chart"], top, text_font)
            except Exception:
                for sh in [x for x in slide.shapes if getattr(x, "has_chart", False) and x.has_chart]:
                    sh._element.getparent().remove(sh._element)
                _add_chart_as_table_fallback(slide, item["chart"]["categories"], [(item["chart"].get("series_name") or "Value", item["chart"]["values"])],
                                             prs.slide_width, prs.slide_height)
            _sd_foot(slide, layouts["Title Only"], foot, count[0])
            continue
        if kind == "words":
            sectioned = any(b[0][0] == "sub" for b in item["blocks"])
            layout_name = "Sub-headings and Points" if sectioned else "Title and Content"
            for n, page in enumerate(_sd_pages(item["blocks"], room_of, _SD_WIDTH)):
                words_slide(layout_name, header, same or n > 0, page, item.get("notes") if n == 0 else "")
            continue
        lk = item["list"]
        line_kind = {"names": "line", "outline": "num", "numbered": "num", "refs": "ref", "points": "bul"}[lk]
        layout_name = "References" if lk == "refs" else "Title and Content"
        done = 0
        for n, page in enumerate(_sd_pages([[(line_kind, x)] for x in item["items"]], room_of, _SD_WIDTH)):
            words_slide(layout_name, header, same or n > 0, [(k, w, done + i + 1) for i, (k, w) in enumerate(page)])
            done += len(page)

    _sd_file_details(prs, deck_title, count[0])
    result_path = os.path.join(out_dir, filename)
    prs.save(result_path)
    return result_path


def text_to_pptx(raw_text, out_dir):
    """Turn pasted plain text into a slide deck. Blocks separated by a
    blank line become slides; each block's first line is the slide title,
    remaining lines become bullets. No AI involved — pure structural rules,
    same spirit as docx_to_pptx but for text with no formatting to read."""
    blocks = [b.strip() for b in raw_text.strip().split("\n\n") if b.strip()]
    if not blocks:
        raise ConversionError("No text provided")

    prs = Presentation()
    prs.slide_width = PptxInches(13.333)
    prs.slide_height = PptxInches(7.5)
    _fit_layouts_to_widescreen(prs)  # same off-centre, 29%-empty-slide fix as Notes → Slides
    title_layout = prs.slide_layouts[1]
    MAX_BULLETS_PER_SLIDE = 8

    for block in blocks:
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        title = _BULLET_RE.sub("", lines[0]).strip()
        body_lines = [_BULLET_RE.sub("", l).strip() for l in lines[1:]]

        def set_slide_title(slide, text):
            tf = slide.shapes.title.text_frame
            tf.clear()
            _add_markdown_aware_pptx_text(tf.paragraphs[0], text[:120])

        slide = None
        tf = None
        count = 0
        for i, line in enumerate(body_lines):
            if slide is None or count >= MAX_BULLETS_PER_SLIDE:
                slide_title = title   # continuation slides keep the original title, nothing added
                slide = prs.slides.add_slide(title_layout)
                set_slide_title(slide, slide_title)
                tf = slide.placeholders[1].text_frame
                tf.clear()
                count = 0
            p = tf.paragraphs[0] if count == 0 else tf.add_paragraph()
            _add_markdown_aware_pptx_text(p, line)
            count += 1
        if slide is None:
            slide = prs.slides.add_slide(title_layout)
            set_slide_title(slide, title)
            slide.placeholders[1].text_frame.clear()

    if not prs.slides:
        raise ConversionError("No usable text found")

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "Presentation.pptx")
    prs.save(out_path)
    return out_path


def _set_run_font(run, bold=False, italic=False):
    run.font.name = "Times New Roman"
    run.font.size = DocxPt(12)
    run.font.color.rgb = DocxRGBColor(0, 0, 0)
    run.bold = bold
    run.italic = italic
    # Word can silently fall back to a different font for East-Asian text
    # runs unless this is set explicitly alongside the Latin font name above.
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), "Times New Roman")


_MARKDOWN_EMPHASIS_RE = re.compile(
    r"\*\*\*(\S(?:.*?\S)?)\*\*\*"           # ***bold italic*** — must be tried before
    r"|(?<!\w)___(\S(?:.*?\S)?)___(?!\w)"   # ** or *, or a double-marker alternative
    r"|\*\*(\S(?:.*?\S)?)\*\*"              # would consume only 2 of the 3 leading
    r"|(?<!\w)__(\S(?:.*?\S)?)__(?!\w)"     # markers and leave a stray one behind as
    r"|\*(\S(?:.*?\S)?)\*"                  # literal text in the output.
    r"|(?<!\w)_(\S(?:.*?\S)?)_(?!\w)"       # *italic* — content can't start/end with
)                                            # whitespace, so '3 * 4 = 12 and separately
                                              # 5 * 6' (academic multiplication notation)
                                              # isn't mistaken for italic markup.
                                              # _italic_ additionally requires a word
                                              # boundary outside each underscore — the
                                              # same rule CommonMark itself uses — so a
                                              # variable name like 'user_id' is never
                                              # mistaken for emphasis and corrupted.


_XML_ILLEGAL_CHARS_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")

# ---------------------------------------------- PPTX sentence-splitting
# Long, multi-sentence source paragraphs read as a dense wall of text once
# dropped onto a slide — the single biggest reason a converted deck still
# needed manual cleanup before it was presentation-ready. These split such
# paragraphs into separate, shorter bullets at real sentence boundaries.
_SENTENCE_SPLIT_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "rev", "sen", "rep", "gen", "st", "ave",
    "jr", "sr", "vs", "etc", "eg", "ie", "us", "uk", "am", "pm", "no", "vol",
    "fig", "approx", "inc", "corp", "co", "ltd", "dept",
}
_SENTENCE_SPLIT_RE = re.compile(r'([.!?]["\')\]]*)\s+(?=[A-Z"\'(])')
_SENTENCE_TRAILING_END_RE = re.compile(r'[.!?]["\')\]]*\s*$')
_STARTS_NEW_SENTENCE_RE = re.compile(r'^\s*[A-Z"\'(]')
_CHARS_PER_LINE_ESTIMATE = 48  # calibrated against rendered output at 26pt on a 16:9 content placeholder


def _estimate_line_count(text):
    """A flat bullet-count cap doesn't account for how much a given
    bullet's text will actually wrap — six short bullets fit comfortably
    on a slide, but six two-to-three-line bullets (a realistic outcome
    once long paragraphs are being split into sentence-level bullets)
    can overflow it even though the count is the same. This estimates
    wrapped line count from character length as a proportional-font
    approximation; it doesn't need to be exact, just conservative enough
    to trigger a "(cont.)" slide before real overflow happens rather
    than after."""
    if not text.strip():
        return 1
    return max(1, -(-len(text) // _CHARS_PER_LINE_ESTIMATE))  # ceiling division

_SENTENCE_SPLIT_WORD_THRESHOLD = 22  # below this, even a 2-sentence paragraph reads fine as one bullet
_MIN_WORDS_PER_SPLIT_BULLET = 4      # avoids spinning off an awkward, near-empty trailing fragment


def _split_runs_at_sentence_boundaries(runs_data):
    """runs_data is a list of (text, *metadata) tuples — one per source
    run, in order, all belonging to a single source paragraph. Returns a
    list of groups (each itself a list of the same kind of tuples); each
    group becomes one bullet. Splitting operates on run text directly
    rather than the paragraph's plain-text concatenation, so a run's own
    formatting metadata carries over correctly to both sides of a split
    (a run split mid-sentence produces two runs sharing the same
    bold/italic/color, not a loss of formatting). Hyperlink runs are
    never split internally — a link's display text spans one run, and
    breaking it across two bullets would split the link itself.

    Checks both within a single run's text AND across a run boundary —
    a formatting change (bold, italic starting) very often lands exactly
    at a sentence boundary, so "sentence ends in run N, next sentence
    starts in run N+1" is at least as common as an in-run split and is
    not just an edge case to shrug off."""
    groups = []
    current_group = []
    current_word_count = 0
    n = len(runs_data)
    for idx, entry in enumerate(runs_data):
        text = entry[0]
        is_link = entry[4]
        if is_link:
            current_group.append(entry)
            current_word_count += len(text.split())
            continue
        pos = 0
        for m in _SENTENCE_SPLIT_RE.finditer(text):
            split_at = m.end(1)
            preceding = text[pos:split_at - 1]
            words_before = re.split(r"\s+", preceding.strip())
            last_word = words_before[-1].lower().rstrip(".") if preceding.strip() else ""
            if last_word in _SENTENCE_SPLIT_ABBREVIATIONS:
                continue
            chunk = text[pos:split_at]
            if not current_group:
                chunk = chunk.lstrip()
            if chunk:
                current_group.append((chunk,) + entry[1:])
                current_word_count += len(chunk.split())
            pos = split_at
            if current_word_count >= _MIN_WORDS_PER_SPLIT_BULLET and current_group:
                groups.append(current_group)
                current_group = []
                current_word_count = 0
        remainder = text[pos:]
        if not current_group:
            remainder = remainder.lstrip()
        if remainder:
            current_group.append((remainder,) + entry[1:])
            current_word_count += len(remainder.split())
        # Cross-run boundary: this run's remainder ends a sentence, and
        # the NEXT run starts a new one.
        if remainder and _SENTENCE_TRAILING_END_RE.search(remainder):
            trailing_words = re.split(r"\s+", remainder.strip())
            last_word = trailing_words[-1].lower().rstrip(".") if trailing_words else ""
            if last_word not in _SENTENCE_SPLIT_ABBREVIATIONS and idx + 1 < n:
                next_text, next_is_link = runs_data[idx + 1][0], runs_data[idx + 1][4]
                if not next_is_link and _STARTS_NEW_SENTENCE_RE.match(next_text) and \
                        current_word_count >= _MIN_WORDS_PER_SPLIT_BULLET and current_group:
                    # trim the trailing space this run's text carried
                    # before the next sentence, matching the leading-space
                    # trim already applied when a new group starts
                    last_text, last_meta = current_group[-1][0], current_group[-1][1:]
                    current_group[-1] = (last_text.rstrip(),) + last_meta
                    groups.append(current_group)
                    current_group = []
                    current_word_count = 0
    if current_group:
        if groups and current_word_count < _MIN_WORDS_PER_SPLIT_BULLET:
            groups[-1].extend(current_group)
        else:
            groups.append(current_group)
    return groups if len(groups) > 1 else [runs_data]


def _sanitize_xml_text(text):
    """Strips characters that are illegal in XML 1.0 (control characters
    other than tab/newline/carriage return, which are fine) — python-docx
    raises immediately when text containing one of these is assigned, not
    just at save time, and these are a real possibility in AI-generated
    text (an encoding artifact, a copy-paste quirk), not just a
    theoretical edge case. Confirmed directly: a bare null byte or a
    vertical-tab character in otherwise normal text crashes the core
    essay-generation feature outright without this."""
    return _XML_ILLEGAL_CHARS_RE.sub("", text)


def _add_markdown_aware_text(paragraph, text, base_bold=False):
    """Adds text to a paragraph, converting basic markdown emphasis
    (***bold italic***, **bold**, __bold__, *italic*, _italic_) into real
    Word formatting instead of leaving literal asterisks/underscores in
    the output. The text here is AI-generated — LLMs commonly reach for
    markdown emphasis as a natural writing habit even when nothing asked
    for markdown specifically, and literal '**word**' in a finished
    academic Word document reads as broken, not as emphasis. base_bold
    lets a heading's own bold styling combine correctly with an *italic*
    span inside it, rather than the emphasis parsing accidentally
    clearing it."""
    text = _sanitize_xml_text(text)
    pos = 0
    for m in _MARKDOWN_EMPHASIS_RE.finditer(text):
        if m.start() > pos:
            _set_run_font(paragraph.add_run(text[pos:m.start()]), bold=base_bold)
        both_inner = m.group(1) if m.group(1) is not None else m.group(2)
        bold_inner = m.group(3) if m.group(3) is not None else m.group(4)
        if both_inner is not None:
            _set_run_font(paragraph.add_run(both_inner), bold=True, italic=True)
        elif bold_inner is not None:
            _set_run_font(paragraph.add_run(bold_inner), bold=True)
        else:
            italic_inner = m.group(5) if m.group(5) is not None else m.group(6)
            _set_run_font(paragraph.add_run(italic_inner), bold=base_bold, italic=True)
        pos = m.end()
    if pos < len(text):
        _set_run_font(paragraph.add_run(text[pos:]), bold=base_bold)


_PPTX_URL_RE = re.compile(r"https?://[^\s<>\"]+[^\s<>\".,;:)\]]")


def _link_urls_in_runs(paragraph):
    """Web addresses in a paragraph's runs become live links (each in a run of its own)."""
    for r in list(paragraph.runs):
        text = r.text or ""
        if not _PPTX_URL_RE.search(text):
            continue
        pieces, pos = [], 0
        for m in _PPTX_URL_RE.finditer(text):
            if m.start() > pos:
                pieces.append((text[pos:m.start()], None))
            pieces.append((m.group(0), m.group(0)))
            pos = m.end()
        if pos < len(text):
            pieces.append((text[pos:], None))
        anchor = r._r
        r.text = pieces[0][0]
        if pieces[0][1]:
            r.hyperlink.address = pieces[0][1]
        for words, url in pieces[1:]:
            new = copy.deepcopy(anchor)
            for h in new.findall(".//" + pptx_qn("a:hlinkClick")):
                h.getparent().remove(h)
            anchor.addnext(new)
            nr = _Run(new, paragraph)
            nr.text = words
            if url:
                nr.hyperlink.address = url
            anchor = new


def _add_markdown_aware_pptx_text(paragraph, text):
    """The pptx equivalent of _add_markdown_aware_text — same shared
    regex (it's pure text pattern matching, format-agnostic), building
    pptx runs instead of docx ones. Used for pasted text that may itself
    contain markdown emphasis syntax — plausible whenever someone copies
    content from a notes app, a README, or an AI chat response into the
    paste-to-slides feature, not just for AI-authored text."""
    pos = 0
    for m in _MARKDOWN_EMPHASIS_RE.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run()
            r.text = text[pos:m.start()]
        both_inner = m.group(1) if m.group(1) is not None else m.group(2)
        bold_inner = m.group(3) if m.group(3) is not None else m.group(4)
        if both_inner is not None:
            r = paragraph.add_run()
            r.text = both_inner
            r.font.bold = True
            r.font.italic = True
        elif bold_inner is not None:
            r = paragraph.add_run()
            r.text = bold_inner
            r.font.bold = True
        else:
            italic_inner = m.group(5) if m.group(5) is not None else m.group(6)
            r = paragraph.add_run()
            r.text = italic_inner
            r.font.italic = True
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run()
        r.text = text[pos:]
    _link_urls_in_runs(paragraph)


def _add_page_number_footer(doc, where=None, font=None, size=None, prefix=""):
    """Adds a centered auto-updating page number to the footer — standard
    for academic documents. 5.0: or at the bottom right, at the top right (APA's place), or none; prefix goes before
    the number (MLA's header: the author's surname)."""
    where = where or "bottom-center"
    if where == "none":
        return
    sec = doc.sections[0]
    part = sec.header if where == "top-right" else sec.footer
    p = part.paragraphs[0] if part.paragraphs else part.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if where == "bottom-center" else WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.line_spacing = 1.0
    if prefix:
        pre = p.add_run(prefix + " ")
        pre.font.name = font or "Times New Roman"
        pre.font.size = DocxPt(size or 12)
        pre.font.color.rgb = DocxRGBColor(0, 0, 0)
    run = p.add_run()
    run.font.name = font or "Times New Roman"
    run.font.size = DocxPt(size or 12)
    run.font.color.rgb = DocxRGBColor(0, 0, 0)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


# ------------------------------------------------ 3.0: Word downloads like the preview
# A Word file built from Remy's or the writing tool's answer: APA look, real headings, a real
# clickable Table of Contents / List of Tables / List of Figures (with page numbers), real
# tables with captions, in-text citations linked to their references, live reference links.
_DOC_FONT = "Times New Roman"
_LINK_BLUE = "0563C1"
# 5.0 (the owner, 10 Nov 2026: "The Word file stays formal… — remove that limitation by asking users how they want it"):
# the person chooses how the Word file looks. "style" is what their citation style asks (APA, MLA and Chicago: text to
# the left margin, ragged on the right); the others are looks people ask for; "custom" is their own choices.
DOC_FONTS = ("Times New Roman", "Arial", "Calibri", "Cambria", "Georgia", "Garamond", "Book Antiqua", "Palatino Linotype",
             "Century Gothic", "Verdana", "Tahoma", "Segoe UI")
DOC_LOOKS = {
    "style": {"font": "Times New Roman", "size": 12, "spacing": 2.0, "align": "left", "indent": True, "numbers": "bottom-center", "rule": False},
    "classic": {"font": "Times New Roman", "size": 12, "spacing": 1.5, "align": "justify", "indent": True, "numbers": "bottom-center", "rule": False},
    "clean": {"font": "Calibri", "size": 11, "spacing": 1.15, "align": "left", "indent": False, "numbers": "bottom-right", "rule": False},
    "elegant": {"font": "Garamond", "size": 12, "spacing": 1.5, "align": "justify", "indent": True, "numbers": "bottom-center", "rule": True},
}
# 5.5: a chat answer or study notes saved as Word are NOTES, not a paper: the title at the left with a fine line under
# it, headings at the left, closer lines with room between paragraphs, tables with every line drawn. (Until 5.5 they
# were set out as an APA paper: double-spaced, first lines set in, "Table 1" over each table, a contents page.)
# The app says what the writing is (kind: "answer", "notes"); an app that doesn't gets the look it had.
NOTE_LOOK = {"font": "Times New Roman", "size": 12, "spacing": 1.3, "align": "left", "indent": False, "numbers": "bottom-center",
             "rule": False, "note": True, "margin_left": 1.0}
NOTE_KINDS = ("answer", "notes")
TOC_MIN_PAGES = 4           # a contents list (and the lists of tables and figures) only where the writing runs to four pages
_LOOK = threading.local()


def _look():
    return getattr(_LOOK, "v", None) or DOC_LOOKS["style"]


def doc_look(raw, style=None):
    """The look asked for, made safe: a known font, 9-16 pt, line spacing 1-2, left or justified, first-line indents or a
    space between paragraphs, where the page numbers go. With no choice: what the citation style asks (left-aligned for
    APA, MLA and Chicago; the page number at the top right for APA 7, and with the author's surname for MLA 9), or for
    a style with no layout of its own, the usual academic one (justified, as most university guides show)."""
    raw = raw if isinstance(raw, dict) else {}
    preset = str(raw.get("preset") or "style")
    base = dict(DOC_LOOKS.get(preset) or DOC_LOOKS["style"])
    if preset == "style" and str(style or "apa") not in ("apa", "mla", "chicago"):
        base["align"] = "justify"
    if preset == "style" and str(style or "apa") in ("apa", "mla"):
        base["numbers"] = "top-right"
        base["surname"] = str(style or "apa") == "mla"
    if preset == "custom" or preset not in DOC_LOOKS:
        f = str(raw.get("font") or "")
        base["font"] = f if f in DOC_FONTS else base["font"]
        try:
            base["size"] = max(9, min(16, float(raw.get("size") or base["size"])))
        except (TypeError, ValueError):
            pass
        try:
            base["spacing"] = max(1.0, min(2.0, float(raw.get("spacing") or base["spacing"])))
        except (TypeError, ValueError):
            pass
        if raw.get("align") in ("left", "justify"):
            base["align"] = raw["align"]
        if isinstance(raw.get("indent"), bool):
            base["indent"] = raw["indent"]
        if raw.get("numbers") in ("bottom-center", "bottom-right", "top-right", "none"):
            base["numbers"] = raw["numbers"]
    base["margin_left"] = 1.5 if raw.get("binding") is True else 1.0
    return base
_MD_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_MD_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")
_MD_CAPTION = re.compile(r"^\s*(?:\*\*|__)?\s*(table|figure)\s*(\d+)?\s*(?:\*\*|__)?\s*[:.\-–—]?\s*(?:\*\*|__)?\s*(.*?)\s*(?:\*\*|__)?\s*$", re.I)
_MD_IMAGE = re.compile(r"^\s*!\[([^\]]*)\]\((data:image/(?:png|jpe?g);base64,[A-Za-z0-9+/=]+)\)\s*$")
_MD_HEADING_LINE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_MD_BOLD_HEADING = re.compile(r"^\*\*([^*].{0,110}?)\*\*:?\s*$")
_MD_BULLET_LINE = re.compile(r"^\s*[-*+•]\s+(.+)$")
_MD_QUOTE_LINE = re.compile(r"^\s*>\s+(?=[\"\u201c'\u2018*_A-Za-z\u00C0-\u024F])")      # "> words", never "> 7" (greater than)
_MD_RULE_LINE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,}|(?:[-*_]\s+){2,}[-*_])$")
_PLAIN_HEAD_END = set(".,;:!?)\"'”’")
# 5.9 (the owner, 14 Nov 2026 16:28: "Is there a reason the research results (including, the format, fonts, line
# spacing, table of contents, list of tables and so on) doesn't look nice?"): a table's or a figure's title is read
# however it is written. Until 5.9 only "Table 1: Its title" on the line right above the table was: APA's own way ("Table
# 1" on one line, the title on the next) made "Table 1" a heading of the contents and the title a stray line, a title
# written under the table stayed a line of the text, and the table took its section's heading ("Table 2 3 Methodology").
_MD_CAP59 = re.compile(r"^(table|figure|fig\.)(?:\s+(\d{1,3}(?:\.\d{1,3})*[a-z]?))?\s*(?:([:.\-–—])\s*(.*)|(.*))$", re.I)
_MD_TNOTE = re.compile(r"^[*_]{0,3}(notes?|sources?)[*_]{0,3}\s*([.:])[*_]{0,3}\s+\S", re.I)


def _md_cap(line):
    """(title, numbered) when a line names a table or a figure: "Table 1: Its title", "Table 1. Its title", "**Table 1.**
    Its title", "Table 1 Its title", "Table: Its title", "### Table 1: Its title"; title "" for "Table 1" alone (APA's
    own way: the title on the next line). None for anything else, "Table 1 shows that …" (a sentence) included."""
    s = re.sub(r"^#{1,6}\s+", "", str(line or "").strip())
    s = re.sub(r"\*{1,3}|(?<!\w)_{1,3}|_{1,3}(?!\w)", "", s).strip()
    m = _MD_CAP59.match(s)
    if not m:
        return None
    num, sep = m.group(2), m.group(3)
    if sep is not None:
        title = (m.group(4) or "").strip()
        if not num and not title:
            return None
    else:
        title = (m.group(5) or "").strip()
        if not num or (title and not (title[0].isupper() or title[0].isdigit())):
            return None
    return re.sub(r"\s*\.$", "", title).strip(), bool(num)


def _md_cap_title(line):
    """A title written on a line of its own (under "Table 1"): its marks and a full stop at its end taken off."""
    s = re.sub(r"^#{1,6}\s+", "", str(line or "").strip())
    s = re.sub(r"\*{1,3}|(?<!\w)_{1,3}|_{1,3}(?!\w)", "", s).strip()
    return re.sub(r"\s*\.$", "", s).strip()


def _md_next(lines, i, ahead=2):
    """The index of the next line with words after line i, looking at most `ahead` lines on (one empty line may stand
    between), or None."""
    for k in range(i + 1, min(i + 1 + ahead, len(lines))):
        if lines[k].strip():
            return k
    return None


def _md_table_at(lines, k):
    return k is not None and k + 1 < len(lines) and bool(_MD_TABLE_ROW.match(lines[k].strip())) and bool(_MD_TABLE_SEP.match(lines[k + 1].strip()))


_SECTION_NAMES = re.compile(
    r"^(?:abstract|introduction|background(?: (?:of|to) the study)?|overview|summary|executive summary|literature review|"
    r"review of (?:the )?literature|methods?|methodology|materials and methods|results|findings|discussion|conclusions?|"
    r"recommendations?|references|bibliography|works cited|reference list|acknowledge?ments?|preface|foreword|aims?|"
    r"objectives?|purpose|scope|keywords?|contents|table of contents|appendix(?: \w+)?|limitations?|résumé|resumen|"
    r"resumo|introducción|introdução|einleitung)$", re.I)


def _title_like(line):
    """5.9: a writing's first line that is its title: a line of its own (not a sentence, not a numbered section, not a
    section's usual name such as "Introduction")."""
    t = re.sub(r"[*_`]+", "", re.sub(r"^#{1,6}\s+", "", str(line or ""))).strip()
    if not t or len(t) > 160 or len(t.split()) > 25 or (t[-1] in ".!?;," and not re.search(r"\b(?:etc|al)\.$", t)):
        return False
    if re.match(r"^(?:\d{1,3}(?:\.\d{1,3})*\.?\s|[IVXLC]{1,6}\.\s|chapter\b|part\b|[-*•+]\s|\||>)", t, re.I):
        return False
    if t[0] != t[0].upper():
        return False
    return not _SECTION_NAMES.match(t.rstrip(":"))


def _sec_name(head):
    """A section's name without its number ("2.1 Peer tutoring" → "Peer tutoring"; "Chapter Two: Methods" → "Methods")."""
    s = re.sub(r"^\s*chapter\s+[\w-]+\s*[:.\-–—]?\s*", "", str(head or ""), flags=re.I)
    s = re.sub(r"^\s*(?:\d{1,3}(?:\.\d{1,3})*|[IVXLC]{1,6})\.?\s+(?=\S)", "", s)
    return s.strip() or str(head or "").strip()


def _plain_heading(line):
    # 3.15: a heading written as plain words: short, no closing punctuation, not a list item, no citation
    t = line.strip()
    if not t or len(t) > 90 or len(t.split()) > 12 or t[-1] in _PLAIN_HEAD_END or "(" in t:
        return False
    if re.match(r"^[-*•]\s", t) or t.startswith("|"):
        return False
    return t[0].isupper() or t[0].isdigit()
_MD_NUMBER_LINE = re.compile(r"^\s*(\d{1,3})[.)]\s+(.+)$")


def _emphasis_runs(text):
    """[(text, bold, italic)] for a line of markdown."""
    text = _sanitize_xml_text(str(text or ""))
    out, pos = [], 0
    for m in _MARKDOWN_EMPHASIS_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False, False))
        both = m.group(1) if m.group(1) is not None else m.group(2)
        bold = m.group(3) if m.group(3) is not None else m.group(4)
        if both is not None:
            out.append((both, True, True))
        elif bold is not None:
            out.append((bold, True, False))
        else:
            out.append((m.group(5) if m.group(5) is not None else m.group(6), False, True))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False, False))
    return [r for r in out if r[0]]


def _xrun(text, bold=False, italic=False, color=None, underline=None, size=None, sup=False, font=None, sub=False):
    """One run of text, in the document's font (the look's) or the one named; sup: raised (a citation number, x²);
    sub: lowered (H₂O)."""
    lk = _look()
    size = size or lk["size"]
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(a), font or lk["font"])
    rpr.append(fonts)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    c = OxmlElement("w:color")
    c.set(qn("w:val"), color or "000000")
    rpr.append(c)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size * 2)))
    rpr.append(sz)
    if underline:
        u = OxmlElement("w:u")
        u.set(qn("w:val"), underline)
        rpr.append(u)
    if sup or sub:
        va = OxmlElement("w:vertAlign")
        va.set(qn("w:val"), "superscript" if sup else "subscript")
        rpr.append(va)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _xfield(kind):
    r = OxmlElement("w:r")
    f = OxmlElement("w:fldChar")
    f.set(qn("w:fldCharType"), kind)
    r.append(f)
    return r


def _xinstr(text):
    r = OxmlElement("w:r")
    t = OxmlElement("w:instrText")
    t.set(qn("xml:space"), "preserve")
    t.text = f" {text} "
    r.append(t)
    return r


def _xbookmark(p_el, name, bid):
    """A bookmark around a whole paragraph (a heading, a caption, a reference)."""
    s = OxmlElement("w:bookmarkStart")
    s.set(qn("w:id"), str(bid))
    s.set(qn("w:name"), name)
    e = OxmlElement("w:bookmarkEnd")
    e.set(qn("w:id"), str(bid))
    ppr = p_el.find(qn("w:pPr"))
    if ppr is not None:
        ppr.addnext(s)
    else:
        p_el.insert(0, s)
    p_el.append(e)


_SUP_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹˒⁻", "0123456789,–")
_SUP_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹˒⁻]+")


class _CiteLinks:
    """Where the in-text citations are in a piece of text, and which reference each points at:
    "(Mensah & Boateng, 2023)" (also inside a group, or narrative "Mensah and Boateng (2023)"),
    or Remy's numbers "[1]", "[2, 3]"."""

    def __init__(self, references, numbered, marks=None):
        self.numbered = numbered
        self.marks = marks
        self.pats = []
        if numbered:
            self.count = len(references)
            return
        for i, r in enumerate(references):
            key = str(r.get("key") or "").strip()
            if not (key.startswith("(") and key.endswith(")")):
                continue
            inner = key[1:-1].strip()
            esc = re.escape(inner).replace("\\&", "(?:&|and)").replace("\\ ", r"\s+")
            self.pats.append((re.compile(r"(?<![\w])" + esc + r"(?![\w])"), f"ref_{i + 1}"))
            name, _, year = inner.rpartition(",") if "," in inner else inner.rpartition(" ")
            name, year = name.strip(), year.strip()
            if name and year:
                n_esc = re.escape(name).replace("\\&", "(?:&|and)").replace("\\ ", r"\s+")
                self.pats.append((re.compile(r"(?<![\w])" + n_esc + r"\s*\(" + re.escape(year) + r"\)"), f"ref_{i + 1}"))

    def spans(self, text):
        found = []
        if self.numbered and self.marks == "raised":
            for m in re.finditer(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", text):
                k = int(m.group(0).translate(_SUP_DIGITS))
                if 1 <= k <= self.count:
                    found.append((m.start(), m.end(), f"ref_{k}"))
        elif self.numbered:
            rx = r"\((\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*)\)" if self.marks == "parens" else r"\[(\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*)\]"
            for m in re.finditer(rx, text):
                for n in re.finditer(r"\d{1,3}", m.group(1)):
                    k = int(n.group(0))
                    if 1 <= k <= self.count:
                        s = m.start(1) + n.start()
                        found.append((s, s + len(n.group(0)), f"ref_{k}"))
        else:
            for pat, anchor in self.pats:
                for m in pat.finditer(text):
                    found.append((m.start(), m.end(), anchor))
        found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        out, last = [], -1
        for s, e, a in found:
            if s >= last:
                out.append((s, e, a))
                last = e
        return out


def _plain_or_raised(p, text, b, it):
    """Text, with any raised citation numbers ("¹˒²") written as real superscript (digits and their commas)."""
    pos = 0
    for m in _SUP_RUN.finditer(text):
        if m.start() > pos:
            p._p.append(_xrun(text[pos:m.start()], b, it))
        p._p.append(_xrun(m.group(0).translate(_SUP_DIGITS), b, it, sup=True))
        pos = m.end()
    if pos < len(text):
        p._p.append(_xrun(text[pos:], b, it))


# 5.5: what RamzAI writes inside a line besides bold and italics. Until 5.5 these reached the Word file as their signs
# ("`2^n`", "[Khan Academy](https://…)", "H<sub>2</sub>O").
_CODE_FONT = "Courier New"          # every phone and computer has it
_INLINE_ATOM = re.compile(
    r"`([^`\n]+)`"                                                                   # 1: `code`
    r"|\[([^\[\]\n]{1,200})\]\((https?://[^\s()<>]+(?:\([^\s()<>]*\)[^\s()<>]*)*)\)"      # 2, 3: [words](address)
    r"|<(sub|sup)>([^<>\n]{1,60})</\4>", re.I)                                        # 4, 5: <sub>2</sub>
_ATOM_MARK = re.compile("\ue000(\\d+)\ue001")


def _inline_spans(text):
    """A line's words as runs: [(text, bold, italic, extra)]; extra is None, ("code",), ("link", address), ("sub",) or
    ("sup",)."""
    text = _sanitize_xml_text(str(text or "")).replace("\ue000", "").replace("\ue001", "")
    atoms = []

    def stash(m):
        atoms.append(m)
        return "\ue000%d\ue001" % (len(atoms) - 1)
    out = []
    for seg, b, it in _emphasis_runs(_INLINE_ATOM.sub(stash, text)):
        pos = 0
        for m in _ATOM_MARK.finditer(seg):
            if m.start() > pos:
                out.append((seg[pos:m.start()], b, it, None))
            a = atoms[int(m.group(1))]
            if a.group(1) is not None:
                out.append((a.group(1), b, it, ("code",)))
            elif a.group(2) is not None:
                out.append((a.group(2), b, it, ("link", a.group(3))))
            else:
                out.append((a.group(5), b, it, (a.group(4).lower(),)))
            pos = m.end()
        if pos < len(seg):
            out.append((seg[pos:], b, it, None))
    return [r for r in out if r[0]]


def _write_link(p, url, words, bold=False, italic=False):
    """Words that open a web address: blue with a line under them, as Word shows a link."""
    from docx.opc.constants import RELATIONSHIP_TYPE as _RT
    rid = p.part.relate_to(url, _RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    h.set(qn("w:history"), "1")
    h.append(_xrun(words, bold, italic, color=_LINK_BLUE, underline="single"))
    p._p.append(h)


def _write_rich(p, text, links=None, bold=False, italic=False):
    """Markdown emphasis as Word formatting; each in-text citation a link to its reference; 5.5: code in its own
    font, a link Ramz wrote as a live link, lowered and raised letters as such."""
    raised = bool(links and getattr(links, "marks", None) == "raised")
    for seg, b, it, extra in _inline_spans(text):
        b, it = b or bold, it or italic
        if extra:
            if extra[0] == "code":
                p._p.append(_xrun(seg, b, it, font=_CODE_FONT, size=max(8, _look()["size"] - 1)))
            elif extra[0] == "link":
                _write_link(p, extra[1], seg, b, it)
            else:
                p._p.append(_xrun(seg, b, it, sup=extra[0] == "sup", sub=extra[0] == "sub"))
            continue
        pos = 0
        for s, e, anchor in (links.spans(seg) if links else []):
            if s > pos:
                (_plain_or_raised(p, seg[pos:s], b, it) if raised else p._p.append(_xrun(seg[pos:s], b, it)))
            if getattr(links, "plain", False):
                # 5.9: on a paper the citation is plain words (raised numbers stay raised)
                p._p.append(_xrun(seg[s:e].translate(_SUP_DIGITS), b, it, sup=raised))
                pos = e
                continue
            h = OxmlElement("w:hyperlink")
            h.set(qn("w:anchor"), anchor)
            h.set(qn("w:history"), "1")
            h.append(_xrun(seg[s:e].translate(_SUP_DIGITS), b, it, underline="dotted", sup=raised))
            p._p.append(h)
            pos = e
        if pos < len(seg):
            (_plain_or_raised(p, seg[pos:], b, it) if raised else p._p.append(_xrun(seg[pos:], b, it)))


def _write_url(p, url, plain=False):
    """A live link (a reference's DOI or PDF), blue and underlined as Word shows links; plain: in the words' own colour
    with no line under it (APA 7 allows either), as a proposal handed in on paper reads best."""
    from docx.opc.constants import RELATIONSHIP_TYPE as _RT
    rid = p.part.relate_to(url, _RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    h.set(qn("w:history"), "1")
    h.append(_xrun(url) if plain else _xrun(url, color=_LINK_BLUE, underline="single"))
    p._p.append(h)


def _apa_styles(doc):
    """Normal and Heading 1-3 in APA's look (theme fonts and colours taken off, so they hold)."""
    lk = _look()

    def plain(st, bold=False, italic=False):
        st.font.name = lk["font"]
        st.font.size = DocxPt(lk["size"])
        st.font.bold = bold
        st.font.italic = italic
        st.font.color.rgb = DocxRGBColor(0, 0, 0)
        rpr = st.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        for a in list(rf.attrib):
            if a.endswith("Theme") or a.endswith("theme"):
                del rf.attrib[a]
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), lk["font"])
        col = rpr.find(qn("w:color"))
        if col is not None:
            for a in list(col.attrib):
                if "theme" in a:
                    del col.attrib[a]
        pf = st.paragraph_format
        pf.space_before = DocxPt(0)
        pf.space_after = DocxPt(0)
        pf.line_spacing = lk["spacing"]
    plain(doc.styles["Normal"])
    note = bool(lk.get("note"))
    for lvl in (1, 2, 3):
        st = doc.styles[f"Heading {lvl}"]
        plain(st, bold=True, italic=(lvl == 3))
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER if (lvl == 1 and not note) else WD_ALIGN_PARAGRAPH.LEFT
        if note:                # notes: a heading a little larger than the words, with room above it
            st.font.size = DocxPt((14, 12.5, 12)[lvl - 1])
            st.paragraph_format.space_before = DocxPt((14, 10, 8)[lvl - 1])
            st.paragraph_format.space_after = DocxPt(4)
            st.paragraph_format.line_spacing = 1.15
    try:
        cap = doc.styles["Caption"]
        plain(cap)
        cap.paragraph_format.keep_with_next = True
    except KeyError:
        pass


def _md_blocks(text, skip_heading=None):
    """The answer's markdown as blocks: ("h", level, text) headings, ("p", text) paragraphs,
    ("li", text, numbered, depth, number) list items (depth 0 to 3: a point under a point is one deeper; number: the
    one it was written with), ("table", caption, rows), ("img", caption, bytes), and since 5.5 ("quote", text) a
    quotation and ("code", text) a block of code with its lines; since 5.9 ("tnote", text) a table's note ("Note. …",
    "Source: …") right after its table."""
    lines = (text or "").splitlines()
    blocks, buf = [], []
    skip = (skip_heading or "").strip().lower()
    pending_caption = None
    depths = []                 # where the open list's levels start (spaces from the margin)

    def flush():
        if buf:
            blocks.append(("p", " ".join(buf)))
            buf.clear()

    def depth_of(raw):
        if not blocks or blocks[-1][0] != "li":          # a list after anything else starts from the margin again
            depths.clear()
        indent = len(raw.expandtabs(4)) - len(raw.expandtabs(4).lstrip(" "))
        while depths and indent < depths[-1]:
            depths.pop()
        if not depths or indent > depths[-1]:
            depths.append(indent)
        return min(len(depths) - 1, 3)

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        if not line:
            flush()
            i += 1
            continue
        # 5.5: a fenced block of code keeps its lines
        if line.startswith("```"):
            flush()
            j, code = i + 1, []
            while j < len(lines) and not re.match(r"^\s*```\s*$", lines[j]):
                code.append(lines[j].rstrip())
                j += 1
            while code and not code[0].strip():
                code.pop(0)
            while code and not code[-1].strip():
                code.pop()
            if code:
                blocks.append(("code", "\n".join(code)))
            i = j + 1
            continue
        # 5.5: a ruled line between two parts says nothing
        if _MD_RULE_LINE.match(line) and not (i + 1 < len(lines) and _MD_TABLE_ROW.match(lines[i + 1].strip()) and _MD_TABLE_ROW.match(line)):
            flush()
            i += 1
            continue
        # 5.5: a quotation ("> words"; lines that follow each other are one quotation)
        if _MD_QUOTE_LINE.match(line):
            flush()
            said = []
            while i < len(lines) and _MD_QUOTE_LINE.match(lines[i]):
                said.append(re.sub(r"^\s*(?:>\s?)+", "", lines[i]).strip())
                i += 1
            said = " ".join(x for x in said if x)
            if said:
                blocks.append(("quote", said))
            continue
        # a table: | a | b | then |---|---|
        if _MD_TABLE_ROW.match(line) and i + 1 < len(lines) and _MD_TABLE_SEP.match(lines[i + 1].strip()):
            flush()
            rows = []
            j = i
            while j < len(lines) and _MD_TABLE_ROW.match(lines[j].strip()):
                if not _MD_TABLE_SEP.match(lines[j].strip()):
                    cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    rows.append(cells)
                j += 1
            width = max(len(r) for r in rows) if rows else 0
            rows = [r + [""] * (width - len(r)) for r in rows]
            cap = pending_caption
            notes = []
            if rows:
                # 5.9: its title written under it ("Table: Its title", "Table 1. Its title"), unless that line is the title
                # of a table or a picture that follows; then its notes ("Note. …", "Source: …"), each to its empty line
                k = _md_next(lines, j - 1)
                if cap is None and k is not None and len(lines[k].strip()) <= 160:
                    c2 = _md_cap(lines[k])
                    k2 = _md_next(lines, k)
                    if c2 and c2[0] and not (_md_table_at(lines, k2) or (k2 is not None and _MD_IMAGE.match(lines[k2].strip()))):
                        cap, j = c2[0], k + 1
                        k = _md_next(lines, j - 1)
                while k is not None and len(notes) < 3 and _MD_TNOTE.match(lines[k].strip()):
                    said = []
                    while k < len(lines) and lines[k].strip() and not _MD_TABLE_ROW.match(lines[k].strip()):
                        said.append(lines[k].strip())
                        k += 1
                    notes.append(" ".join(said))
                    j = k
                    k = _md_next(lines, j - 1)
                blocks.append(("table", cap, rows))
                blocks.extend(("tnote", n) for n in notes)
            pending_caption = None
            i = j
            continue
        m = _MD_IMAGE.match(line)
        if m:
            flush()
            try:
                import base64 as _b64
                data = _b64.b64decode(m.group(2).split(",", 1)[1])
                blocks.append(("img", pending_caption or m.group(1).strip() or None, data))
            except Exception:
                pass
            pending_caption = None
            i += 1
            continue
        # a table's or a picture's title over it: on one line, or (5.9) APA's way, "Table 1" and its title on the next line
        cap = _md_cap(line) if len(line) <= 160 else None
        if cap is not None:
            starts = lambda k: _md_table_at(lines, k) or (k is not None and bool(_MD_IMAGE.match(lines[k].strip())))
            k1 = _md_next(lines, i)
            if starts(k1):
                flush()
                pending_caption = cap[0] or None
                i = k1
                continue
            n1 = lines[k1].strip() if k1 is not None else ""
            if (not cap[0] and cap[1] and n1 and len(n1) <= 160 and _md_cap(n1) is None and not _MD_TABLE_ROW.match(n1)
                    and not _MD_BULLET_LINE.match(n1) and not _MD_NUMBER_LINE.match(n1) and starts(_md_next(lines, k1))):
                flush()
                pending_caption = _md_cap_title(n1) or None
                i = _md_next(lines, k1)
                continue
        m = _MD_HEADING_LINE.match(line)
        if m:
            flush()
            h = re.sub(r"[*_`]+", "", m.group(2)).strip()
            if skip and h.lower() == skip:
                skip = ""          # the title repeated as a heading — already at the top
            else:
                n = len(m.group(1))
                blocks.append(("h", 1 if n <= 2 else (2 if n == 3 else 3), h))
            i += 1
            continue
        m = _MD_BOLD_HEADING.match(line)
        if m and len(m.group(1).split()) <= 12:
            flush()
            blocks.append(("h", 1, m.group(1).strip()))
            i += 1
            continue
        # 3.15: a heading written as a short line of its own (blank lines around it, no full stop, a few words)
        prev_blank = i == 0 or not lines[i - 1].strip()
        next_blank = i + 1 >= len(lines) or not lines[i + 1].strip()
        if prev_blank and next_blank and not buf and _plain_heading(line) and any(l.strip() for l in lines[i + 1:]):
            flush()
            m2 = re.match(r"^(\d+(?:\.\d+)*)\.?\s+(.+)$", line)
            level = min(3, m2.group(1).count(".") + 1) if m2 else 1
            h = line
            if skip and h.lower() == skip:
                skip = ""
            else:
                blocks.append(("h", level, h))
            i += 1
            continue
        m = _MD_BULLET_LINE.match(raw)
        if m:
            if buf:
                flush()
            blocks.append(("li", m.group(1).strip(), False, depth_of(raw), None))
            i += 1
            continue
        m = _MD_NUMBER_LINE.match(raw)
        if m:
            if buf:
                flush()
            blocks.append(("li", m.group(2).strip(), True, depth_of(raw), int(m.group(1))))
            i += 1
            continue
        # 5.5: a point's words carried on to the next line, set in under it, are still that point
        if not buf and blocks and blocks[-1][0] == "li" and i > 0 and lines[i - 1].strip() and re.match(r"^(?: {2,}|\t)", raw):
            b = blocks[-1]
            blocks[-1] = ("li", b[1] + " " + line) + b[2:]
            i += 1
            continue
        buf.append(line)
        i += 1
    flush()
    return blocks


def _norm_words(s):
    s = str(s or "").replace("ﬁ", "fi").replace("ﬂ", "fl").replace("­", "")
    s = re.sub(r"[‘’“”'\"`*_]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _laid_out_pages(docx_path, work_dir, headings, captions):
    """The page each heading and caption lands on, from LibreOffice's layout of the document:
    headings by the PDF's outline, captions by their words (searched after the contents)."""
    pdf = _soffice_convert(docx_path, "pdf", work_dir)
    reader = pypdf.PdfReader(pdf)
    flat = []

    def walk(items):
        for it in items:
            if isinstance(it, list):
                walk(it)
            else:
                try:
                    flat.append((_norm_words(it.title), reader.get_destination_page_number(it)))
                except Exception:
                    pass
    try:
        walk(reader.outline)
    except Exception:
        pass
    pages, k = {}, 0
    for bm, text in headings:
        t = _norm_words(text)[:60]
        for j in range(k, len(flat)):
            if flat[j][0][:60] == t:
                pages[bm] = flat[j][1] + 1
                k = j + 1
                break
    if captions:
        texts = []
        for pg in reader.pages:
            try:
                texts.append(_norm_words(pg.extract_text() or ""))
            except Exception:
                texts.append("")
        first_heading = min(pages.values()) - 1 if pages else None
        if first_heading is None:
            fm = [i for i, t in enumerate(texts) if re.search(r"(?:^| )(?:contents|list of tables|list of figures)(?: |$)", t)]
            first_heading = (max(fm) + 1) if fm else 0
        for bm, label, title in captions:
            want = _norm_words(f"{label} {title}")[:40]
            for i in range(first_heading, len(texts)):
                if want and want in texts[i]:
                    pages[bm] = i + 1
                    break
    pages["#pages"] = len(reader.pages)          # 5.5: how long the whole document is
    return pages


def _table_widths(rows, total, size):
    """5.5: how wide each column of a table is (inches; together the width of the text): as wide as what it holds and
    never narrower than its longest word, so a column of sentences gets the room a column of "Yes" doesn't need.
    (Until 5.5 every column was as wide as the others: a quotation ran down seven lines beside an empty column.)"""
    ncol = max(len(r) for r in rows)
    per = float(size) / 72.0 * 0.5                 # about one letter
    pad = 0.2
    words = lambda c: re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"[*_`]|</?su[bp]>", "", str(c or "")))
    natural, least = [], []
    for k in range(ncol):
        cells = [words(r[k]) if k < len(r) else "" for r in rows]
        natural.append(min(max([len(c) for c in cells] + [1]), 80) * per + pad)
        longest = max([len(w) for c in cells for w in re.split(r"[\s\-/]+", c)] + [1])
        least.append(max(0.55, min(longest, 22) * per * 1.08 + pad))
    if sum(natural) <= total:                      # everything fits on one line: share out what is left
        spare = total - sum(natural)
        return [n + spare * n / sum(natural) for n in natural]
    if sum(least) >= total:                        # too many columns for the page: each its share
        return [total * m / sum(least) for m in least]
    want = [max(n - m, 0.0) for n, m in zip(natural, least)]
    spare = total - sum(least)
    return [m + (spare * w / sum(want) if sum(want) else spare / ncol) for m, w in zip(least, want)]


class _Lists:
    """5.5: real Word lists that keep what was written: how deep a point is, and the number a numbered list starts at.
    A second numbered list starts at its own number (until 5.5 it carried on from the list before: "5." where "1."
    was written), and a point under a point is set further in (until 5.5 every point stood at the margin)."""
    BULLETS = ("1", "2", "3", "4")          # the template's four bullet lists, each set further in than the one before
    NUMBERS = ("5", "6", "7", "8")

    def __init__(self, doc):
        self.el = doc.part.numbering_part.element
        self.next_id = max([int(n.get(qn("w:numId"))) for n in self.el.findall(qn("w:num"))] or [0]) + 1
        self.open = {}              # depth -> [the list's id, the number last given]
        self.before = None          # (depth, numbered) of the point before; None after anything that isn't a point
        # a point under a point has its own sign, as Word's own lists do: a dot, then a small circle, then a dash
        # (the template gives every depth the same dot). "o" in Courier New and a dash in the words' font are in
        # every program; Word's third sign is a Wingdings square, which a phone may not have.
        for num_id, sign, font in ((self.BULLETS[1], "o", _CODE_FONT), (self.BULLETS[2], "\u2013", _look()["font"])):
            for a in self.el.findall(qn("w:abstractNum")):
                if a.get(qn("w:abstractNumId")) != self._abstract(num_id):
                    continue
                lvl = a.find(qn("w:lvl"))
                lvl.find(qn("w:lvlText")).set(qn("w:val"), sign)
                rpr = lvl.find(qn("w:rPr"))
                if rpr is None:
                    rpr = OxmlElement("w:rPr")
                    lvl.append(rpr)
                for old in list(rpr):
                    rpr.remove(old)
                rf = OxmlElement("w:rFonts")
                for k in ("w:ascii", "w:hAnsi", "w:cs"):
                    rf.set(qn(k), font)
                rf.set(qn("w:hint"), "default")
                rpr.append(rf)

    def _abstract(self, num_id):
        for n in self.el.findall(qn("w:num")):
            if n.get(qn("w:numId")) == num_id:
                return n.find(qn("w:abstractNumId")).get(qn("w:val"))
        return "0"

    def _new(self, depth, start):
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(self.next_id))
        a = OxmlElement("w:abstractNumId")
        a.set(qn("w:val"), self._abstract(self.NUMBERS[depth]))
        num.append(a)
        ov = OxmlElement("w:lvlOverride")
        ov.set(qn("w:ilvl"), "0")
        so = OxmlElement("w:startOverride")
        so.set(qn("w:val"), str(start))
        ov.append(so)
        num.append(ov)
        self.el.append(num)
        self.next_id += 1
        return str(self.next_id - 1)

    def other(self):
        """Something that isn't a point was written (a paragraph, a table…)."""
        self.before = None

    def give(self, p, numbered, depth, number):
        """Makes paragraph p a point of the right list."""
        depth = max(0, min(int(depth or 0), 3))
        for d in [k for k in self.open if k > depth]:        # the lists under a point end when a point above them comes
            del self.open[d]
        if not numbered:
            num_id = self.BULLETS[depth]
        else:
            n = number if isinstance(number, int) and 0 < number < 1000 else None
            cur, prev = self.open.get(depth), self.before
            straight = prev is not None and (prev[0] > depth or (prev[0] == depth and prev[1]))
            if cur is not None and (straight or (n is not None and n == cur[1] + 1)):
                cur[1] += 1                     # the same list carries on
            else:
                start = n or 1
                cur = self.open[depth] = [self._new(depth, start), start]
            num_id = cur[0]
        self.before = (depth, bool(numbered))
        ppr = p._p.get_or_add_pPr()
        old = ppr.find(qn("w:numPr"))
        if old is not None:
            ppr.remove(old)
        npr = OxmlElement("w:numPr")
        il = OxmlElement("w:ilvl")
        il.set(qn("w:val"), "0")
        npr.append(il)
        ni = OxmlElement("w:numId")
        ni.set(qn("w:val"), num_id)
        npr.append(ni)
        _insert_pPr_child_in_order(ppr, npr)


def _para_border(p, edge, sz, color, space):
    """A line on one side of a paragraph (under a title, beside a quotation)."""
    ppr = p._p.get_or_add_pPr()
    bdr = ppr.find(qn("w:pBdr"))
    if bdr is None:
        bdr = OxmlElement("w:pBdr")
        _insert_pPr_child_in_order(ppr, bdr)
    e = OxmlElement(f"w:{edge}")
    for k, v in (("w:val", "single"), ("w:sz", str(sz)), ("w:space", str(space)), ("w:color", color)):
        e.set(qn(k), v)
    bdr.append(e)


def _para_shade(p, fill):
    ppr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", fill)):
        shd.set(qn(k), v)
    _insert_pPr_child_in_order(ppr, shd)


def _toc_table(doc, entries, text_w, spacing, deep, pages):
    """5.9 (the owner, 14 Nov 2026 18:10, with the app's file and his own document open in his iPhone's Files: "Does mine
    look good outside the app?"): a contents list or a list of tables as two columns without lines, the entry and its
    page number in a column of its own at the right, so every viewer lines them up. (Built on a dotted tab, it came out
    ragged in the iPhone's Files and in Google Docs, which draw no dotted tab.) In Word the dotted line is still drawn
    to the number. The entries are plain words (a link is drawn blue and underlined there); the numbers are PAGEREF
    fields, already filled in, that Word keeps right if the pages move."""
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    num_w = 0.5
    t = _prop_table(doc, [text_w - num_w, num_w], len(entries), grid=False, header=False)
    pr = t._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:w"), "0")
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    look = pr.find(qn("w:tblLook"))
    if look is not None:
        look.addprevious(mar)
    else:
        pr.append(mar)
    for i, (bm, text, level) in enumerate(entries):
        strong = deep and level == 1
        a, b = t.cell(i, 0), t.cell(i, 1)
        a.width, b.width = DocxInches(text_w - num_w), DocxInches(num_w)
        pa, pb = a.paragraphs[0], b.paragraphs[0]
        for pp in (pa, pb):
            pf = pp.paragraph_format
            pf.line_spacing, pf.space_before, pf.space_after = spacing, DocxPt(0), DocxPt(0)
        pa.paragraph_format.left_indent = DocxInches(0.25 * (level - 1)) if level > 1 else DocxInches(0)
        pa.paragraph_format.tab_stops.add_tab_stop(DocxInches(text_w - num_w - 0.06), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        for seg, bb, it in _emphasis_runs(text):
            pa._p.append(_xrun(seg, bb or strong, it))
        tab = OxmlElement("w:r")
        tab.append(OxmlElement("w:tab"))
        pa._p.append(tab)
        pb.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for r in (_xfield("begin"), _xinstr(f"PAGEREF {bm}"), _xfield("separate"), _xrun(str(pages.get(bm, "")), strong), _xfield("end")):
            pb._p.append(r)
    return t


def _breaks_before(doc):
    """5.9: a page that begins after a page break begins with "page break before" on its first paragraph. (A paragraph that
    held only a page break showed as a small box in the iPhone's Files viewer, where a title page ends and where the
    contents end.)"""
    body = doc.element.body
    for p in list(body.iter(qn("w:p"))):
        if p.getparent() is not body:
            continue
        runs = p.findall(qn("w:r"))
        brs = [br for r in runs for br in r.findall(qn("w:br")) if br.get(qn("w:type")) == "page"]
        if not brs or len(runs) != 1 or any(x.tag not in (qn("w:br"), qn("w:rPr")) for x in runs[0]):
            continue
        # only a paragraph that holds the break and nothing else (no section's end, no bookmark, no link) goes
        if any(x.tag not in (qn("w:pPr"), qn("w:r")) for x in p) or any(x.tag == qn("w:pPr") and x.find(qn("w:sectPr")) is not None for x in p):
            continue
        nxt = p.getnext()
        if nxt is None or nxt.tag != qn("w:p"):
            continue
        ppr = nxt.find(qn("w:pPr"))
        if ppr is None:
            ppr = OxmlElement("w:pPr")
            nxt.insert(0, ppr)
        if ppr.find(qn("w:pageBreakBefore")) is None:
            _insert_pPr_child_in_order(ppr, OxmlElement("w:pageBreakBefore"))
        body.remove(p)


def _build_word(payload, pages, front_matter=True):
    """The document itself; pages maps each heading/caption bookmark to its page number. front_matter: the contents
    and the lists of tables and figures, when the writing has the headings and tables for them (5.5: left out of a
    short piece, and of notes)."""
    doc = Document()
    lk = _look()
    note = bool(lk.get("note"))
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = DocxInches(1)
    sec.left_margin = DocxInches(lk.get("margin_left", 1.0))
    front = payload.get("front") if isinstance(payload.get("front"), dict) else {}
    surname = re.sub(r"\s+", " ", str(front.get("author") or "")).strip().split(" ")[-1][:40] if lk.get("surname") else ""
    _add_page_number_footer(doc, lk["numbers"], lk["font"], lk["size"], prefix=surname)
    _apa_styles(doc)
    # 5.0: numbered citations in the look the person chose: IEEE "[1]", "[1,2]", "(1)" or raised numbers
    marks = payload.get("marks") if payload.get("marks") in ("ieee", "brackets", "parens", "raised") else None
    numbered = bool(payload.get("numbered")) or bool(marks)
    references = [r for r in (payload.get("references") or []) if isinstance(r, dict) and (r.get("text") or r.get("url"))]
    # the list comes in the order its style asks (worked out on the server: n.d. first, one author before several, …)
    links = _CiteLinks(references, numbered, marks) if references else None
    if links is not None:
        # 5.9: a citation is plain words in every Word file, a paper's and notes' alike (a link to its reference was
        # drawn as a blue web link in the iPhone's Files viewer; the owner, 14 Nov 2026: "Does mine look good outside
        # the app?")
        links.plain = True
    # 7.7 (the owner, 4 Dec 2026, of "Written response" over his writing: "I don't want you to add anything extra to a
    # result … Absolutely nothing at all"): a writing with no title of its own has none in its file. Until 7.7 the app
    # sent a stand-in ("Written response") and this file printed it, or "Academic Response" when nothing was sent. An
    # app from before 7.7 still sends the stand-in: it is taken for what it is.
    title = re.sub(r"\s+", " ", str(payload.get("title") or "")).strip()[:200]
    if title.lower() in ("written response", "academic response"):
        title = ""

    # ---- the body as blocks
    body = []
    sections = payload.get("sections")
    if sections and isinstance(sections, list) and any(isinstance(s, dict) for s in sections):
        for s in sections:
            if not isinstance(s, dict):
                continue
            head = f"{s.get('number', '')} {s.get('heading', '')}".strip()
            if head:
                try:
                    lvl = max(1, min(int(s.get("level") or 1), 3))
                except (TypeError, ValueError):
                    lvl = 1
                body.append(("h", lvl, head))
            body.extend(_md_blocks(s.get("text") or ""))
    else:
        body = _md_blocks(str(payload.get("text") or "").strip(), skip_heading=title)
        # 5.5, notes: an outline whose one top point is the title again (a Mind map's centre) starts at its branches
        if (note and len(body) > 1 and all(b[0] == "li" for b in body) and body[0][3] == 0 and all(b[3] >= 1 for b in body[1:])
                and _norm_words(body[0][1]) == _norm_words(title)):
            body = [("li", b[1], b[2], b[3] - 1, b[4]) for b in body[1:]]
        # 5.9: the writing's own first line, when it is its title: never said twice (a long title is not a heading's
        # shape, so it stayed as the first paragraph under the same title), and the document's title when the app could
        # only give a stand-in ("Written response": until 5.9 a research writing on a long topic had that on its title page)
        if body and not note and body[0][0] in ("h", "p"):
            first = body[0][2] if body[0][0] == "h" else body[0][1]
            if _norm_words(first) == _norm_words(title):
                body = body[1:]
            elif not title and _title_like(first):
                title = re.sub(r"[*_`]+", "", re.sub(r"\s+", " ", first)).strip()[:200]
                body = body[1:]

    # numbers and bookmarks for headings, tables and figures
    heads, tables, figures = [], [], []
    current_head = None
    for k, b in enumerate(body):
        if b[0] == "h":
            bm = f"_Toc{100000 + len(heads)}"
            heads.append((bm, b[2], b[1]))
            body[k] = ("h", b[1], b[2], bm)
            current_head = b[2]
        elif b[0] == "table":
            # 7.7 (the owner, 4 Dec 2026: "I don't want you to add anything extra to a result … Absolutely nothing at all"):
            # a table has a number and a title only when it was WRITTEN with one. Until 7.7 a table without a title took
            # "Table N" and its section's name (or "Summary", or its columns' names): words the writing did not hold.
            # (Notes and a research report never had them.) The writer is told to title its tables (app.py
            # WRITE_TABLE_RULE), so this is the rare table it left bare: it stands as it was written.
            if not b[1]:
                body[k] = ("table", None, b[2], None, None)
                continue
            n = len(tables) + 1
            cap = b[1]
            bm = f"_Tbl{n}"
            tables.append((bm, n, cap))
            body[k] = ("table", cap, b[2], n, bm)
        elif b[0] == "img":
            # 7.7: the same for a picture: "Figure N" and a title only where the writing gave it one
            if not b[1]:
                body[k] = ("img", None, b[2], None, None)
                continue
            n = len(figures) + 1
            cap = b[1]
            bm = f"_Fig{n}"
            figures.append((bm, n, cap))
            body[k] = ("img", cap, b[2], n, bm)
    want_toc = len(heads) >= 3 and front_matter and not note
    bid = [1]

    def next_id():
        bid[0] += 1
        return bid[0]

    def para(align=None, indent_first=False, spacing=None):
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = spacing or lk["spacing"]
        if align is not None:
            p.alignment = align
        if indent_first:
            p.paragraph_format.first_line_indent = DocxInches(0.5)
        return p

    # ---- 5.0: a title page when the person said who the work is by or for (the APA student/professional title page:
    # the title in bold three or four lines down, then one centred line each for the name, the institution or
    # organisation, the purpose and the date; the writing starts on the next page under its title)
    front = payload.get("front") if isinstance(payload.get("front"), dict) else {}
    front_lines = [re.sub(r"\s+", " ", str(front.get(k) or "")).strip()[:120] for k in ("author", "affiliation", "purpose", "date")]
    front_lines = [x for x in front_lines if x]
    if front_lines:
        for _ in range(3):
            para(WD_ALIGN_PARAGRAPH.CENTER)
        fp = para(WD_ALIGN_PARAGRAPH.CENTER)
        if title:
            _write_rich(fp, title, bold=True)
        if title and lk.get("rule"):          # the elegant look: a short, fine line under the title
            ppr = fp._p.get_or_add_pPr()
            bdr = OxmlElement("w:pBdr")
            bt = OxmlElement("w:bottom")
            for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "10"), ("w:color", "8A6D2B")):
                bt.set(qn(k), v)
            bdr.append(bt)
            ppr.append(bdr)
            fp.paragraph_format.left_indent = DocxInches(1.6)
            fp.paragraph_format.right_indent = DocxInches(1.6)
        para(WD_ALIGN_PARAGRAPH.CENTER)
        for line in front_lines:
            lp = para(WD_ALIGN_PARAGRAPH.CENTER)
            lp._p.append(_xrun(line))
        from docx.enum.text import WD_BREAK as _WDB
        doc.add_paragraph().add_run().add_break(_WDB.PAGE)

    # ---- the title
    # 5.9: after a title page, a contents page holds the contents alone, and the writing begins on the next page under
    # its title, as APA 7 sets it out (until 5.9 the title stood over "Contents" and the writing began without it)
    lists_here = not note and (want_toc or ((tables or figures) and front_matter))
    title_after_lists = bool(front_lines) and lists_here

    def write_title():
        if not title:           # 7.7: a writing with no title of its own starts with its own first line
            return
        if note:                # notes: the title at the left, larger, a fine line under it
            tp = para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.1)
            for seg, _b, it in _emphasis_runs(title):
                tp._p.append(_xrun(seg, True, it, size=17))
            tp.paragraph_format.space_after = DocxPt(12)
            _para_border(tp, "bottom", 4, _PROP_LINE, 6)
        else:
            tp = para(WD_ALIGN_PARAGRAPH.CENTER)
            _write_rich(tp, title, bold=True)
            tp.paragraph_format.keep_with_next = True
    if not title_after_lists:
        write_title()

    # ---- contents, list of tables, list of figures: real Word fields, already filled in
    # 5.9: their lines at 1.5 at most (double-spaced, a contents list ran over two pages), a top-level line in bold when
    # lines sit under it, as the proposal's contents has them
    def contents(heading, entries, instr, gap=False):
        hp = para(WD_ALIGN_PARAGRAPH.CENTER)
        hp._p.append(_xrun(heading, bold=True))
        hp.paragraph_format.keep_with_next = True
        hp.paragraph_format.space_after = DocxPt(lk["size"] * 0.5)
        if gap:
            hp.paragraph_format.space_before = DocxPt(lk["size"] * 1.5)
        # 5.9: two columns (the entry; its page number at the right), so every viewer lines them up (_toc_table)
        _toc_table(doc, entries, text_width, min(float(lk["spacing"]), 1.5), any(level > 1 for _, _, level in entries), pages)

    text_width = sec.page_width.inches - lk.get("margin_left", 1.0) - 1.0
    front = False
    if want_toc:
        contents("Contents", [(bm, text, lvl) for bm, text, lvl in heads], 'TOC \\o "1-3" \\h \\z \\u')
        front = True
    if tables and front_matter and not note:
        contents("List of Tables", [(bm, f"Table {n}: {cap}", 1) for bm, n, cap in tables], 'TOC \\h \\z \\c "Table"', gap=front)
        front = True
    if figures and front_matter and not note:
        contents("List of Figures", [(bm, f"Figure {n}: {cap}", 1) for bm, n, cap in figures], 'TOC \\h \\z \\c "Figure"', gap=front)
        front = True
    if front:
        from docx.enum.text import WD_BREAK
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    if title_after_lists:
        write_title()

    # ---- the body
    def caption(label, n, cap, bm):
        p = doc.add_paragraph(style="Caption")
        p.paragraph_format.line_spacing = lk["spacing"]
        p._p.append(_xrun(f"{label} ", bold=True))
        # 5.9: the number's field in bold all through (a program that works the number out again drew it plain)
        for r in (_xfield("begin"), _xinstr(f"SEQ {label} \\* ARABIC"), _xfield("separate")):
            rpr = OxmlElement("w:rPr")
            rpr.append(OxmlElement("w:b"))
            r.insert(0, rpr)
            p._p.append(r)
        p._p.append(_xrun(str(n), bold=True))
        end = _xfield("end")
        rpr = OxmlElement("w:rPr")
        rpr.append(OxmlElement("w:b"))
        end.insert(0, rpr)
        p._p.append(end)
        br = OxmlElement("w:r")
        br.append(OxmlElement("w:br"))
        p._p.append(br)
        for seg, b, it in _emphasis_runs(cap):
            p._p.append(_xrun(seg, b, True))
        _xbookmark(p._p, bm, next_id())

    lists = _Lists(doc)
    was = None                  # the block before: (kind, its paragraph, numbered, depth)
    report = payload.get("kind") == "report"
    for bi, b in enumerate(body):
        kind = b[0]
        # 5.9: the words a research report puts right under its evidence table ("Quotes are word for word …") are the
        # table's note, set as one
        if report and kind == "p" and bi and body[bi - 1][0] == "table" and len(b[1]) <= 300:
            b = ("tnote", b[1])
            kind = "tnote"
        then = body[bi + 1][0] if bi + 1 < len(body) else ""
        if report and kind == "table" and then == "p" and len(body[bi + 1][1]) <= 300:
            then = "tnote"
        if kind != "li":
            lists.other()
        if note and was is not None and was[1] is not None:
            # notes: a list stands with the line that leads into it ("A good answer:"), and has room after its last
            # point (before a paragraph, a heading's own room aside, or the next list)
            if kind == "li" and was[0] == "p" and was[1].text.rstrip().endswith(":"):
                was[1].paragraph_format.space_after = DocxPt(2)
                was[1].paragraph_format.keep_with_next = True
            elif was[0] == "li" and (kind != "li" or ((b[3] if len(b) > 3 else 0) == 0 and was[3] == 0 and bool(b[2]) != bool(was[2]))):
                was[1].paragraph_format.space_after = DocxPt(9)
        p = None
        if kind == "h":
            _, lvl, text, bm = b
            p = doc.add_paragraph(style=f"Heading {lvl}")
            _write_rich(p, text, links, bold=True, italic=(lvl == 3))
            _xbookmark(p._p, bm, next_id())
        elif kind == "p":
            p = para(WD_ALIGN_PARAGRAPH.JUSTIFY if lk["align"] == "justify" else WD_ALIGN_PARAGRAPH.LEFT, indent_first=lk["indent"])
            if not lk["indent"]:
                p.paragraph_format.space_after = DocxPt(round(lk["size"] * 0.8))
            _write_rich(p, b[1], links)
        elif kind == "li":
            # 5.5: a real list that keeps how deep the point is and the number its list starts at
            p = doc.add_paragraph(style="List Number" if b[2] else "List Bullet")
            p.paragraph_format.line_spacing = lk["spacing"]
            if note:
                p.paragraph_format.space_after = DocxPt(3)
            lists.give(p, b[2], b[3] if len(b) > 3 else 0, b[4] if len(b) > 4 else None)
            _write_rich(p, b[1], links)
            was = ("li", p, bool(b[2]), b[3] if len(b) > 3 else 0)
            continue
        elif kind == "quote":
            # 5.5: a quotation: set in from the margin (APA's block quotation); in notes with a line beside it
            p = para(WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.left_indent = DocxInches(0.5)
            if note:
                p.paragraph_format.left_indent = DocxInches(0.3)
                p.paragraph_format.space_before = DocxPt(4)
                p.paragraph_format.space_after = DocxPt(10)
                _para_border(p, "left", 12, "8C8C8C", 10)
            elif not lk["indent"]:
                p.paragraph_format.space_after = DocxPt(round(lk["size"] * 0.8))
            _write_rich(p, b[1], links)
        elif kind == "code":
            # 5.5: code keeps its lines and its spaces, in a font whose letters are all as wide as each other
            p = para(WD_ALIGN_PARAGRAPH.LEFT, spacing=1.0)
            p.paragraph_format.space_before = DocxPt(4)
            p.paragraph_format.space_after = DocxPt(10)
            _para_shade(p, _PROP_HEAD_FILL)
            for k, ln in enumerate(b[1].split("\n")[:400]):
                if k:
                    br = OxmlElement("w:r")
                    br.append(OxmlElement("w:br"))
                    p._p.append(br)
                p._p.append(_xrun(_sanitize_xml_text(ln.expandtabs(4)), font=_CODE_FONT, size=max(8, lk["size"] - 2)))
        elif kind == "table":
            _, cap, rows, n, bm = b
            if n:
                caption("Table", n, cap, bm)
            # 5.5: as wide as the text, each column as wide as what it holds; in the middle of the page (set at the
            # left, Word stands a table a cell's padding outside the margin)
            widths = _table_widths(rows, text_width, lk["size"])
            t = _prop_table(doc, widths, len(rows), grid=note, header=True, centre=True)
            if not note:        # APA's table: a line above, a line below, one under the column headings
                tb = t._tbl.tblPr.find(qn("w:tblBorders"))
                for edge in ("top", "bottom"):
                    e = tb.find(qn(f"w:{edge}"))
                    e.set(qn("w:val"), "single")
                    e.set(qn("w:sz"), "8")
                    e.set(qn("w:space"), "0")
                    e.set(qn("w:color"), "000000")
            for ri, row in enumerate(rows):
                for ci, cell_text in enumerate(row):
                    cell = t.cell(ri, ci)
                    cell.width = DocxInches(widths[ci])
                    cp = cell.paragraphs[0]
                    cp.paragraph_format.line_spacing = 1.0
                    cp.paragraph_format.space_before = DocxPt(3)
                    cp.paragraph_format.space_after = DocxPt(3)
                    _write_rich(cp, cell_text, links, bold=(ri == 0))
                    if ri == 0 and note:
                        _set_docx_cell_shading(cell, _PROP_HEAD_FILL)
                    elif ri == 0:      # a line under the column headings, as APA tables have
                        tcpr = cell._tc.get_or_add_tcPr()
                        tb = OxmlElement("w:tcBorders")
                        bt = OxmlElement("w:bottom")
                        bt.set(qn("w:val"), "single")
                        bt.set(qn("w:sz"), "8")
                        bt.set(qn("w:color"), "000000")
                        tb.append(bt)
                        tcpr.append(tb)
            _prop_keep(t)          # a short table stays whole on one page; a long one keeps its first rows together
            if then == "tnote":    # 5.9: its note stands right under it, on the same page
                for c in t.rows[-1].cells:
                    for pp in c.paragraphs:
                        pp.paragraph_format.keep_with_next = True
            else:
                para(spacing=1.0)  # a little room after the table
            p = None
        elif kind == "tnote":
            # 5.9: a table's note, as APA sets it: right under the table, at the margin (no first line set in), "Note." in
            # italics; then the room a table has after it
            p = para(WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.space_before = DocxPt(3)
            m = re.match(r"^\s*[*_]{0,3}(notes?)[*_]{0,3}\s*[.:][*_]{0,3}\s*", b[1], re.I)
            if m:
                p._p.append(_xrun(m.group(1)[0].upper() + m.group(1)[1:].lower() + ".", italic=True))
                p._p.append(_xrun(" "))
                _write_rich(p, b[1][m.end():], links)
            else:
                _write_rich(p, b[1], links)
            if then == "tnote":
                p.paragraph_format.keep_with_next = True
            else:
                p.paragraph_format.space_after = DocxPt(lk["size"])
            p = None
        elif kind == "img":
            _, cap, data, n, bm = b
            if n:
                caption("Figure", n, cap, bm)
            try:
                doc.add_paragraph().add_run().add_picture(io.BytesIO(data), width=DocxInches(6.0))
            except Exception:
                pass
            p = None
        was = (kind, p if kind == "p" else None, False, 0)

    # ---- the references: each one a place the citations link to, with its live link
    if references:
        if note:                # notes: a heading like the others
            rh = doc.add_paragraph(style="Heading 1")
            rh._p.append(_xrun(str(payload.get("references_title") or "References")[:40], bold=True, size=14))
        else:
            doc.add_paragraph()
            rh = para(WD_ALIGN_PARAGRAPH.CENTER)
            rh._p.append(_xrun(str(payload.get("references_title") or "References")[:40], bold=True))
            rh.paragraph_format.keep_with_next = True       # 5.5: never alone at the foot of a page, its list over the leaf
        for i, ref in enumerate(references):
            p = para()
            p.paragraph_format.left_indent = DocxInches(0.5)
            p.paragraph_format.first_line_indent = DocxInches(-0.5)
            p.paragraph_format.keep_together = True         # 5.5: a reference is never cut in two by a page
            text = str(ref.get("text") or "").strip()
            if numbered:     # IEEE (and RamzAI's own notes) number in brackets; Vancouver and the others "1."
                p._p.append(_xrun(f"[{i + 1}] " if marks in (None, "ieee") else f"{i + 1}. "))
            if text:
                _write_rich(p, text + " ")
            url = str(ref.get("url") or "").strip()
            if url.startswith("http"):
                _write_url(p, url)
            after = str(ref.get("after") or "").strip()[:80]
            if after:
                p._p.append(_xrun(" " + after))
            _xbookmark(p._p, f"ref_{i + 1}", next_id())

    doc._ah_title = title          # 5.9: the title it was given (the writing's own, when the app had only a stand-in)
    _breaks_before(doc)
    return doc, [(bm, text) for bm, text, _ in heads], [(bm, "Table", n, cap) for bm, n, cap in tables] + [(bm, "Figure", n, cap) for bm, n, cap in figures]


def _ask_word_to_update(doc):
    """Word refreshes the contents' page numbers when the file opens (used only when they
    couldn't be worked out here)."""
    st = doc.settings.element
    if st.find(qn("w:updateFields")) is None:
        u = OxmlElement("w:updateFields")
        u.set(qn("w:val"), "true")
        st.append(u)


def academic_essay_to_docx(payload, out_dir):
    """The Word file for a written answer: APA look (Times New Roman 12, black, double-spaced,
    1-inch margins, justified paragraphs with a first-line indent, page numbers), real
    headings; a real clickable Table of Contents / List of Tables / List of Figures when the
    piece has them (page numbers worked out from the laid-out document); tables with
    captions; in-text citations linked to their references; live reference links.

    5.5 (the owner, 12 Nov 2026: "make every research product and results, and other products … very high quality"):
    payload["kind"] says what the writing is. "answer" and "notes" are set out as notes (NOTE_LOOK); "report" and
    "writing", and a payload that doesn't say (an app before 5.5), as a paper. Whatever the kind: the contents and the
    lists of tables and figures only where the writing runs to TOC_MIN_PAGES pages; lists that keep their depth and
    their numbers; quotations, code, links and small letters drawn as what they are; a table's columns as wide as what
    they hold; a file that says the right things about itself (_finish_docx)."""
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "Academic_Response.docx")
    if str(payload.get("kind") or "") in NOTE_KINDS and not isinstance(payload.get("look"), dict):
        _LOOK.v = dict(NOTE_LOOK)          # 5.5: a chat answer, study notes: set out as notes
    else:
        _LOOK.v = doc_look(payload.get("look"), payload.get("style"))
    try:
        return _essay_docx(payload, out_dir, out_path)
    finally:
        _LOOK.v = None


def _bidi_of(text):
    """The direction a paragraph's words begin in: "rtl" (Arabic, Hebrew…), "ltr", or "" when it has no letters."""
    import unicodedata
    for ch in text or "":
        b = unicodedata.bidirectional(ch)
        if b in ("R", "AL"):
            return "rtl"
        if b == "L":
            return "ltr"
    return ""


def _rpr_child_in_order(rPr, new_el):
    new_local = new_el.tag.split("}")[-1]
    order = _WD_RPR_ORDER
    new_idx = order.index(new_local) if new_local in order else len(order)
    for child in rPr:
        local = child.tag.split("}")[-1]
        if (order.index(local) if local in order else len(order)) > new_idx:
            child.addprevious(new_el)
            return
    rPr.append(new_el)


def _rtl_cs(rPr):
    """A run's complex-script font and size the same as its own (Word sizes Arabic text by w:szCs, 10 pt when missing)."""
    fonts = rPr.find(qn("w:rFonts"))
    if fonts is not None and fonts.get(qn("w:ascii")) and not fonts.get(qn("w:cs")):
        fonts.set(qn("w:cs"), fonts.get(qn("w:ascii")))
    sz = rPr.find(qn("w:sz"))
    if sz is not None and rPr.find(qn("w:szCs")) is None:
        el = OxmlElement("w:szCs")
        el.set(qn("w:val"), sz.get(qn("w:val")))
        _rpr_child_in_order(rPr, el)
    for a, b in (("w:b", "w:bCs"), ("w:i", "w:iCs")):
        src = rPr.find(qn(a))
        if src is not None and rPr.find(qn(b)) is None:
            el = OxmlElement(b)
            if src.get(qn("w:val")) is not None:          # <w:b w:val="0"/> is "not bold": the same for its script twin
                el.set(qn("w:val"), src.get(qn("w:val")))
            _rpr_child_in_order(rPr, el)


def _rtl_keep_ltr(p):
    """A citation in a left-to-right script inside a right-to-left paragraph ("(Mensah, 2021)" in Arabic) the right way
    round: the whole citation, brackets and all, is embedded left to right."""
    ts = list(p._p.iter(qn("w:t")))
    text, at = "", []
    for t in ts:
        for k in range(len(t.text or "")):
            at.append((t, k))
        text += t.text or ""
    edits = []          # (position, what): "<" the embedding starts before it, ">" it ends after it
    for m in re.finditer(r"\(([^()]{1,200})\)", text):
        if _bidi_of(m.group(1)) != "ltr":
            continue
        edits.append((m.start(), "<"))
        edits.append((m.end() - 1, ">"))
    for pos, what in sorted(edits, key=lambda e: -e[0]):
        t, k = at[pos]
        s = t.text
        if what == "<":
            t.text = s[:k] + "\u202a" + s[k:]          # left-to-right embedding, from the opening bracket…
        else:
            t.text = s[:k + 1] + "\u202c" + s[k + 1:]  # …to the closing one


def _rtl_pass(doc):
    """5.0: a piece written in Arabic (or another right-to-left language) reads right to left in Word. Each paragraph whose
    words begin in such a script becomes a right-to-left paragraph (its alignment stays logical: "left" is where its
    lines start), with its script's font and size set as the rest. A paragraph in a left-to-right script (a reference,
    a quotation) stays as it is. Nothing changes for a piece with no right-to-left words."""
    paras = list(doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                paras.extend(cell.paragraphs)
    rtl = [p for p in paras if _bidi_of(p.text) == "rtl"]
    if not rtl:
        return False
    for p in rtl:
        pPr = p._p.get_or_add_pPr()
        if pPr.find(qn("w:bidi")) is None:
            _insert_pPr_child_in_order(pPr, OxmlElement("w:bidi"))
        _rtl_keep_ltr(p)
        # (each run's script formatting follows its own letters; no run is forced right to left, so a bracket next to an
        # English citation keeps its side)
        for r in p._p.iter(qn("w:r")):
            _rtl_cs(r.get_or_add_rPr())
    # the styles too: text with no size of its own takes the style's
    for st in doc.styles.element.iter(qn("w:style")):
        rPr = st.find(qn("w:rPr"))
        if rPr is not None:
            _rtl_cs(rPr)
    return True


def _v91_black12(doc):
    """9.1 (the owner, 21 Dec 2026: "font color black, size 12, style Times New Roman, throughout … also applied to Ramz's
    Word results"): on a file in the usual look (Times New Roman 12), every style and every run is set in black Times New
    Roman 12: titles, cover lines, headings, captions, tables, notes and links included. Left as they are: code (its own
    font), raised or lowered marks (² ₁, reference numbers), the text of a table too wide for 12 point (7 columns or
    more), and every file whose look the person chose themselves (another font or size)."""
    lk = _look()
    if str(lk.get("font")) != "Times New Roman" or float(lk.get("size") or 12) != 12:
        return
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    font = "Times New Roman"

    def fix_rpr(rpr, size=True):
        if rpr is None:
            return
        if rpr.find(W + "vertAlign") is not None:
            size = False
        rf = rpr.find(W + "rFonts")
        if rf is not None and _CODE_FONT in (rf.get(W + "ascii") or ""):
            return
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(1 if rpr.find(W + "rStyle") is not None else 0, rf)
        for a in list(rf.attrib):
            if "heme" in a:
                del rf.attrib[a]
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), font)
        col = rpr.find(W + "color")
        if col is not None:
            for a in list(col.attrib):
                if "heme" in a:
                    del col.attrib[a]
            col.set(qn("w:val"), "000000")
        if size:
            for tag in ("sz", "szCs"):
                e = rpr.find(W + tag)
                if e is not None:
                    e.set(qn("w:val"), "24")

    try:
        for st in doc.styles.element.iter(W + "style"):
            rpr = st.find(W + "rPr")
            if rpr is None:
                continue
            col = rpr.find(W + "color")
            if col is not None:
                for a in list(col.attrib):
                    if "heme" in a:
                        del col.attrib[a]
                col.set(qn("w:val"), "000000")
            if st.get(W + "type") in ("paragraph", "character"):
                for tag in ("sz", "szCs"):
                    e = rpr.find(W + tag)
                    if e is not None:
                        e.set(qn("w:val"), "24")
        wide = set()
        for tbl in doc.element.body.iter(W + "tbl"):
            grid = tbl.find(W + "tblGrid")
            if grid is not None and len(grid.findall(W + "gridCol")) >= 7:
                wide.update(id(r) for r in tbl.iter(W + "r"))
        parts = [doc.element.body]
        for sec in doc.sections:
            for hf in (sec.header, sec.footer):
                try:
                    parts.append(hf._element)
                except Exception:
                    pass
        for part in parts:
            for r in part.iter(W + "r"):
                rpr = r.find(W + "rPr")
                if rpr is None:
                    if r.find(W + "t") is None:
                        continue
                    rpr = OxmlElement("w:rPr")
                    r.insert(0, rpr)
                fix_rpr(rpr, size=id(r) not in wide)
            for ppr in part.iter(W + "pPr"):
                fix_rpr(ppr.find(W + "rPr"))
    except Exception as e:
        import logging as _logging
        _logging.getLogger("academic-home").warning(f"Word file: black Times New Roman 12 not set throughout ({_why_c(e)})")


def _finish_docx(doc, title="", subject="", author=""):
    """5.5: what a Word file says about itself, and nothing left over from the empty file it grew from. Until 5.5 every
    file but the proposal said its author was "python-docx", its comment "generated by python-docx" and its date 23
    December 2013, carried a picture of a blank page as its preview (some phones show that picture as the file), and
    a zoom setting that Word's own format calls incomplete."""
    import datetime as _dt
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
    cp.title = re.sub(r"[*_`]+", "", re.sub(r"\s+", " ", str(title or "")).strip())[:250]
    # 7.7 (the owner, 4 Dec 2026: "I don't want you to add anything extra to a result … Absolutely nothing at all"):
    # no label of the app's own in the file's details either ("Notes", "Study notes", "Research report" stood under
    # Subject); and the empty file it grew from no longer says it was made by "Microsoft Macintosh Word"
    cp.subject, cp.keywords, cp.comments, cp.category = "", "", "", ""
    _blank_app_props(doc)
    cp.author = re.sub(r"\s+", " ", str(author or "")).strip()[:250]
    cp.last_modified_by = ""
    cp.created = cp.modified = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, tzinfo=None)
    cp.revision = 1


_DOC_SUBJECTS = {"answer": "Notes", "notes": "Study notes", "report": "Research report"}      # 7.7: no longer written (_finish_docx)


def _blank_app_props(doc):
    """7.7: python-docx's empty file says, in its details, that it was made by "Microsoft Macintosh Word" (version 14),
    on 1 page with 0 words. None of it is true of a file the app made: the part stays (programs expect it) and says
    nothing, as strip_tool_marks does for converted files since 6.4."""
    try:
        for part in doc.part.package.iter_parts():
            if str(part.partname) == "/docProps/app.xml":
                part._blob = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                              b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"/>')
    except Exception:
        pass


def _rough_pages(payload):
    """About how many pages the writing fills, from its words (used only when the layout couldn't be worked out)."""
    lk = _look()
    parts = [str(payload.get("text") or "")]
    for sct in payload.get("sections") or []:
        if isinstance(sct, dict):
            parts.append(str(sct.get("heading") or "") + " " + str(sct.get("text") or ""))
    words = len(re.findall(r"\S+", " ".join(parts)))
    per_page = 550.0 / max(1.0, float(lk.get("spacing") or 2.0)) * (12.0 / float(lk.get("size") or 12)) ** 2
    return words / per_page + 0.5


# 7.7: NO LONGER USED (the owner, 4 Dec 2026 09:09: "the margin notes go"). Kept only as the record of what 6.2 did:
# 6.2 (the owner, 15 Nov 2026 12:25, his answer "Comments in the Word file"): a few notes in the margin, as a supervisor
# would leave them, for the person to check before handing the work in. They are Word comments: they never print, and
# Review > Delete > Delete All Comments takes them all away. Only when the app asks (notes: true): research writing, a
# research report, a proposal.
REVIEW_AUTHOR = "Ramz"
_REVIEW_FIG = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*\s?(?:%|percent\b|per cent\b)|\b\d{2,}(?:[.,]\d+)*\s+(?:students|participants|respondents|"
                         r"people|patients|children|adults|women|men|nurses|teachers|pupils|schools|hospitals|cases|households)\b", re.I)
_REVIEW_CITE = re.compile(r"\(([^()]*?[A-Za-z][^()]*?\b(?:1[5-9]|20)\d{2}[a-z]?)\)")
_REVIEW_NARR = re.compile(r"\b([A-Z][\w'\u2019-]+(?:\s+et\s+al\.)?(?:\s+(?:and|&)\s+[A-Z][\w'\u2019-]+)?)\s+\(((?:1[5-9]|20)\d{2}[a-z]?)\)")


def _review_notes(doc, papers=0, kind="writing"):
    paras = [p for p in doc.paragraphs if p.text.strip()]
    def style(p):
        try:
            return (p.style.name or "").lower()
        except Exception:
            return ""
    def runs(p):
        r = [x for x in p.runs if x.text.strip()]
        return r if r else None
    def note(p, words):
        r = runs(p)
        if not r:
            return False
        try:
            doc.add_comment(r, text=words, author=REVIEW_AUTHOR, initials="R")
            return True
        except Exception:
            return False
    heads = [p for p in paras if style(p).startswith(("heading", "title"))]
    first = heads[0] if heads else (paras[0] if paras else None)
    if first is not None:
        note(first, ("Written with Ramz" + (" from " + str(papers) + (" paper" if papers == 1 else " papers") if papers else "") + ". Before you hand it in: read "
                     "the papers it cites, check each figure, and put the ideas in your own words where you can. When you are done, "
                     "Review > Delete > Delete All Comments takes these notes away."))
    figures = 0
    for p in paras:
        if figures >= 6:
            break
        if style(p).startswith(("heading", "title", "toc", "caption")) or p in heads:
            continue
        t = p.text
        if _REVIEW_FIG.search(t):
            # the paper behind the first figure: the citation of the sentence it is in ("Mensah (2021)" or "(Mensah, 2021)")
            sent = next((x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", t) if _REVIEW_FIG.search(x)), t)
            # (a narrative citation is named as it is written, "in Adeyemi and Okoro (2022)": made into "(… , 2022)" it
            # would need the style's own "&" or "and")
            n = _REVIEW_NARR.search(sent)
            c = ((_REVIEW_CITE.findall(sent) or [""])[0].strip()) if not n else ""
            where = ("in " + n.group(1) + " (" + n.group(2) + ")") if n else ("in the paper (" + c + ")" if c else "in the paper cited")
            if note(p, "Check the figures here " + where + " before you rely on them."):
                figures += 1
    if kind == "writing" and len(heads) >= 3:
        # the end of the first part: a place for what the person knows of their own setting
        k = paras.index(heads[2]) if heads[2] in paras else -1
        before = [p for p in paras[:k] if p not in heads and not style(p).startswith(("toc", "caption"))] if k > 0 else []
        if before:
            note(before[-1], "If you can, add a line about your own setting here (your school, town or country), with its source.")
    ref = next((p for p in paras if p.text.strip().lower() in ("references", "reference list", "bibliography", "works cited", "sources")), None)
    if ref is not None:
        note(ref, "Each reference opens its paper. Read the ones you rely on most, and check that each says what your sentence says.")


def _essay_docx(payload, out_dir, out_path):
    note = bool(_look().get("note"))
    doc, heads, caps = _build_word(payload, {}, front_matter=not note)
    fronted = (not note) and (len(heads) >= 3 or bool(caps))
    if fronted:
        pages = {}
        try:
            probe = os.path.join(out_dir, "layout")
            os.makedirs(probe, exist_ok=True)
            first = os.path.join(probe, "probe.docx")
            _v91_black12(doc)
            doc.save(first)
            pages = _laid_out_pages(first, probe, heads,
                                    [(bm, label, f"{n} {cap}") for bm, label, n, cap in caps])
        except Exception as e:
            import logging as _logging
            _logging.getLogger("academic-home").warning(f"Contents page numbers not worked out: {_why_c(e)}")
        # 5.5: a contents page only where the writing is long. (Until 5.5 any piece with three headings or one table
        # opened on a page that held its title, "Contents" and "List of Tables" and nothing else: a one-page answer
        # became two pages, the first almost empty.)
        total = pages.pop("#pages", None)
        begins = min(pages.values()) if pages else None
        long_enough = ((total - begins + 1) if (total and begins) else _rough_pages(payload)) >= TOC_MIN_PAGES
        if not long_enough:
            doc, heads, caps = _build_word(payload, {}, front_matter=False)
        else:
            doc, heads, caps = _build_word(payload, pages)
            wanted = [bm for bm, _ in heads] if len(heads) >= 3 else []
            wanted += [bm for bm, _, _, _ in caps]
            if any(bm not in pages for bm in wanted):
                _ask_word_to_update(doc)
    _rtl_pass(doc)
    if not note:
        # 5.9: on a paper a citation reads as plain words (it still opens its reference in Word), as the proposal's do;
        # until 5.9 every citation of a research writing or report was printed with a dotted line under it
        for h in doc.element.body.iter(qn("w:hyperlink")):
            if str(h.get(qn("w:anchor")) or "").startswith("ref_"):
                for u in list(h.iter(qn("w:u"))):
                    u.getparent().remove(u)
    front = payload.get("front") if isinstance(payload.get("front"), dict) else {}
    # 7.7 (the owner, 4 Dec 2026 09:09: "the margin notes go"): research writing and research reports no longer carry
    # 6.2's notes in the margin, whatever an older app asks for (notes: true). The file holds the writing only.
    # (7.7: the title the file really has: one with none of its own names none in its details either, not a stand-in)
    _finish_docx(doc, getattr(doc, "_ah_title", None) if hasattr(doc, "_ah_title") else (payload.get("title") or ""), _DOC_SUBJECTS.get(str(payload.get("kind") or ""), ""), front.get("author") or "")
    _v91_black12(doc)
    doc.save(out_path)
    return out_path


# ------------------------------------------------ 5.4: a research proposal's Word file
# The owner, 12 Nov 2026, with a nursing school's proposal as the model: "Make everything beautifully and high quality
# like or than it." The file follows that document: a cover, a contents list with real page numbers, a structured
# abstract, each chapter on a new page under its title in capitals, numbered headings, the sample size set out as a
# worked formula, references with hanging indents, and the appendices (the instrument as real tables, the consent
# form with its signature lines, the budget, the work plan as a Gantt chart). Where it could be better than the model
# it is: one contents line for each chapter, no number on the cover, tables that never break a row across pages, a
# formula that every program draws (the model's equations are objects that some programs leave blank), a Gantt chart
# with its bars in colour, and every in-text citation a link to its reference.
PROPOSAL_LOOK = {"font": "Times New Roman", "size": 12, "spacing": 2.0, "align": "justify", "indent": False, "numbers": "bottom-right", "rule": False}
_PROP_ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII")
_PROP_BAR = "3F5E8C"          # the work plan's bars: a calm navy (coloured, as the owner asked; it prints as a clear dark grey)
_PROP_HEAD_FILL = "F2F2F2"    # a table's heading row
_PROP_LINE = "595959"         # a table's lines: fine and dark grey (a heavy black grid reads as a cage round the words)
_PROP_SCALES = {"agreement": (("SD", "Strongly disagree"), ("D", "Disagree"), ("A", "Agree"), ("SA", "Strongly agree")),
                "frequency": (("N", "Never"), ("R", "Rarely"), ("S", "Sometimes"), ("O", "Often"), ("A", "Always"))}


def proposal_to_docx(payload, out_dir):
    """The Word file of a research proposal: payload = {title, plan, sections, references, references_title, extras,
    date, marks, look, style}. sections are those the app was given, part by part (kind: chapter, cited, plan, sample);
    extras holds the abstract and the appendices once the last part is written. A proposal still being written gives
    a file of what there is so far."""
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "Research_Proposal.docx")
    raw = payload.get("look") if isinstance(payload.get("look"), dict) else {}
    if str(raw.get("preset") or "style") == "style":
        look = dict(PROPOSAL_LOOK)
        look["margin_left"] = 1.5 if raw.get("binding") is True else 1.0
    else:
        look = doc_look(raw, payload.get("style"))
    _LOOK.v = look
    try:
        doc, heads = _build_proposal(payload, {})
        pages = {}
        try:
            probe = os.path.join(out_dir, "layout")
            os.makedirs(probe, exist_ok=True)
            first = os.path.join(probe, "probe.docx")
            _v91_black12(doc)
            doc.save(first)
            pages = _laid_out_pages(first, probe, heads, [])
        except Exception as e:
            import logging as _logging
            _logging.getLogger("academic-home").warning(f"Proposal: the contents' page numbers were not worked out: {_why_c(e)}")
        doc, heads = _build_proposal(payload, pages)
        if any(bm not in pages for bm, _ in heads):
            _ask_word_to_update(doc)
        # (7.7, the owner, 4 Dec 2026: "the margin notes go": a proposal carries no notes in its margin either)
        _v91_black12(doc)
        doc.save(out_path)
        return out_path
    finally:
        _LOOK.v = None


def _prop_cell(cell, text="", bold=False, italic=False, align=None, size=None, fill=None, width=None, valign=None, runs=None):
    """One cell of a proposal's table: its words (or runs: [(text, bold, italic)]), single-spaced, with a little room."""
    p = cell.paragraphs[0]
    pf = p.paragraph_format
    pf.line_spacing, pf.space_before, pf.space_after = 1.0, DocxPt(3), DocxPt(3)
    if align is not None:
        p.alignment = align
    for t, b, i in (runs if runs is not None else [(text, bold, italic)]):
        if t:
            p._p.append(_xrun(_sanitize_xml_text(str(t)), b, i, size=size))
    tcpr = cell._tc.get_or_add_tcPr()
    if width is not None:
        w = tcpr.find(qn("w:tcW"))
        if w is None:
            w = OxmlElement("w:tcW")
            tcpr.insert(0, w)
        w.set(qn("w:w"), str(int(round(width * 1440))))
        w.set(qn("w:type"), "dxa")
    if fill:
        sh = OxmlElement("w:shd")
        for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", fill)):
            sh.set(qn(k), v)
        tcpr.append(sh)
    if valign:
        va = OxmlElement("w:vAlign")
        va.set(qn("w:val"), valign)
        tcpr.append(va)
    return p


def _prop_table(doc, widths, n_rows, grid=True, header=True, centre=False):
    """A table of fixed column widths (inches): the same in Word, Google Docs and LibreOffice. grid: every line drawn."""
    t = doc.add_table(rows=n_rows, cols=len(widths))
    pr = t._tbl.tblPr
    look = pr.find(qn("w:tblLook"))
    for el in list(pr):                                          # written again below, in the order Word's format asks
        pr.remove(el)
    tw = OxmlElement("w:tblW")
    tw.set(qn("w:w"), str(int(round(sum(widths) * 1440))))
    tw.set(qn("w:type"), "dxa")
    pr.append(tw)
    if centre:
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "center")
        pr.append(jc)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single" if grid else "nil")
        if grid:
            e.set(qn("w:sz"), "4")
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), _PROP_LINE)
        borders.append(e)
    pr.append(borders)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    pr.append(lay)
    if look is not None:
        pr.append(look)
    grid_el = t._tbl.find(qn("w:tblGrid"))
    if grid_el is not None:
        for col, w in zip(grid_el.findall(qn("w:gridCol")), widths):
            col.set(qn("w:w"), str(int(round(w * 1440))))
    for ri, row in enumerate(t.rows):
        trpr = row._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))                 # a row never breaks across two pages
        if header and ri == 0:
            trpr.append(OxmlElement("w:tblHeader"))             # the heading row comes again on a new page
    return t


def _prop_keep(t, whole_up_to=16, first=3):
    """Call when a table is filled: a short table stays whole on one page (it moves to the next page rather than break);
    a long one keeps at least its heading and first rows together."""
    n = len(t.rows)
    upto = n - 1 if n <= whole_up_to else min(first, n - 1)
    for ri, row in enumerate(t.rows):
        if ri >= upto:
            break
        for c in row.cells:
            for pp in c.paragraphs:
                pp.paragraph_format.keep_with_next = True


def _prop_merge(a, b):
    """Two cells made one, with one paragraph left in it (merging keeps each cell's empty paragraph)."""
    c = a.merge(b)
    for extra in c.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    return c


def _prop_cell_border(cell, edge, val="single", sz="6"):
    tcpr = cell._tc.get_or_add_tcPr()
    tb = tcpr.find(qn("w:tcBorders"))
    if tb is None:
        tb = OxmlElement("w:tcBorders")
        tcpr.append(tb)
    e = OxmlElement(f"w:{edge}")
    e.set(qn("w:val"), val)
    if val != "nil":
        e.set(qn("w:sz"), sz)
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "000000")
    tb.append(e)


def _prop_formula(doc, line):
    """One line of a formula. "n = A / B" is set out as a fraction, A over B with a bar between (a small table without
    lines, so that every program draws it); a line without a division is centred as it is. Letters that stand for
    quantities are in italics, as mathematics is written."""
    def runs(expr):
        out = []
        for tok in re.findall(r"[A-Za-z]+|[^A-Za-z]+", expr):
            out.append((tok, False, bool(re.fullmatch(r"[A-Za-z]", tok))))     # a single letter is a quantity (n, N, e, Z, p)
        return out
    m = re.match(r"^\s*(.+?[=≈])\s*(.+?)\s+/\s+(.+?)\s*$", line)
    if not m:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before, p.paragraph_format.space_after = DocxPt(6), DocxPt(14)
        for t, b, i in runs(line.strip()):
            p._p.append(_xrun(t, b, i))
        return
    left, num, den = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    size = _look()["size"]
    per = size * 0.5 / 72.0                                       # about one character's width, in inches
    wl = max(0.5, len(left) * per + 0.2)
    wr = max(0.8, max(len(num), len(den)) * per + 0.35)
    t = _prop_table(doc, [wl, wr], 2, grid=False, header=False, centre=True)
    a = _prop_merge(t.cell(0, 0), t.cell(1, 0))
    _prop_cell(a, align=WD_ALIGN_PARAGRAPH.RIGHT, valign="center", width=wl, runs=runs(left + " "))
    _prop_cell(t.cell(0, 1), align=WD_ALIGN_PARAGRAPH.CENTER, width=wr, runs=runs(num))
    _prop_cell(t.cell(1, 1), align=WD_ALIGN_PARAGRAPH.CENTER, width=wr, runs=runs(den))
    _prop_cell_border(t.cell(0, 1), "bottom")
    for c in (a, t.cell(0, 1), t.cell(1, 1)):
        for pp in c.paragraphs:
            pp.paragraph_format.space_before, pp.paragraph_format.space_after = DocxPt(1), DocxPt(1)
            pp.paragraph_format.keep_with_next = True
    gap = doc.add_paragraph()
    gap.paragraph_format.line_spacing = 1.0
    gap.paragraph_format.space_after = DocxPt(0)
    for r_ in gap.runs:
        r_.font.size = DocxPt(4)


def _prop_math_runs(text):
    """Words in which a letter standing alone for a quantity (n, N, e, Z, p) is set in italics: [(text, bold, italic)]."""
    out = []
    for tok in re.split(r"(?<![A-Za-z’'])([nNeZp])(?![A-Za-z’'])", text):
        if tok:
            out.append((tok, False, tok in ("n", "N", "e", "Z", "p")))
    return out


def _build_proposal(payload, pages):
    """The proposal itself; pages maps each heading's bookmark to its page. Returns (doc, [(bookmark, heading text)])."""
    doc = Document()
    lk = _look()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = DocxInches(1)
    sec.left_margin = DocxInches(lk.get("margin_left", 1.0))
    text_w = 8.5 - lk.get("margin_left", 1.0) - 1.0               # the width of the words, in inches
    sec.different_first_page_header_footer = True                  # the cover carries no page number
    _add_page_number_footer(doc, lk["numbers"], lk["font"], lk["size"])
    _apa_styles(doc)
    doc.styles["Heading 3"].font.italic = False                    # bold, as the model has its third level
    plan = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
    extras = payload.get("extras") if isinstance(payload.get("extras"), dict) else {}
    marks = payload.get("marks") if payload.get("marks") in ("ieee", "brackets", "parens", "raised") else None
    numbered = bool(marks)
    references = [r for r in (payload.get("references") or []) if isinstance(r, dict) and (r.get("text") or r.get("url"))]
    links = _CiteLinks(references, numbered, marks) if references else None
    if links is not None:
        links.plain = True         # 5.9: citations as plain words (a link is drawn as a blue web link in phone viewers)
    title = re.sub(r"\s+", " ", str(payload.get("title") or plan.get("title") or "Research Proposal")).strip()[:300]
    just = WD_ALIGN_PARAGRAPH.JUSTIFY if lk["align"] == "justify" else WD_ALIGN_PARAGRAPH.LEFT
    after = DocxPt(0 if lk["indent"] else round(lk["size"] * 0.67))
    bid, heads, toc = [1], [], []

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

    def body(text, cited=False):
        p = para(just)
        if lk["indent"]:
            p.paragraph_format.first_line_indent = DocxInches(0.5)
        p.paragraph_format.space_after = after
        _write_rich(p, text, links if cited else None)
        return p

    def heading(text, level, toc_text=None, new_page=False, match=None, after_pt=0):
        """A real heading (Word's own Heading 1-3: the navigation pane, the contents, a screen reader), in the contents.
        after_pt: the room under a title that stands alone at the top of its page (a chapter's has its name under it)."""
        p = doc.add_paragraph(style=f"Heading {level}")
        pf = p.paragraph_format
        pf.line_spacing = lk["spacing"] if level > 1 else 1.5
        pf.space_before, pf.space_after = DocxPt(0 if new_page else (12 if level == 2 else 6)), DocxPt(after_pt)
        pf.page_break_before = bool(new_page)
        _write_rich(p, text, None, bold=True)
        bm = f"_Toc{200000 + len(heads)}"
        _xbookmark(p._p, bm, next_id())
        heads.append((bm, match or text))
        toc.append((bm, toc_text or text, level))
        return p

    def items(text, cited=False):
        """A plan's words: paragraphs, numbered lines ("1. To…"), bullet lines, and a short line standing alone as a label."""
        blocks = [b for b in re.split(r"\n\s*\n", str(text or "").strip()) if b.strip()]
        for b in blocks:
            lines = [l.strip() for l in b.split("\n") if l.strip()]
            buf = []
            for l in lines:
                m = re.match(r"^(\d{1,2})[.)]\s+(.+)$", l)
                u = re.match(r"^[-•*]\s+(.+)$", l)
                if m or u:
                    if buf:
                        body(" ".join(buf), cited)
                        buf = []
                    p = para(WD_ALIGN_PARAGRAPH.LEFT)
                    p.paragraph_format.left_indent = DocxInches(0.5)
                    p.paragraph_format.first_line_indent = DocxInches(-0.25)
                    p.paragraph_format.tab_stops.add_tab_stop(DocxInches(0.5))
                    p._p.append(_xrun((m.group(1) + "." if m else "•")))
                    tab = OxmlElement("w:r")
                    tab.append(OxmlElement("w:tab"))
                    p._p.append(tab)
                    _write_rich(p, m.group(2) if m else u.group(1), links if cited else None)
                elif re.match(r"^(?:inclusion|exclusion) criteria:?$", l, re.I) or (len(l) <= 40 and not re.search(r"[.!?:;,]$", l) and len(l.split()) <= 4 and len(lines) > 1):
                    if buf:
                        body(" ".join(buf), cited)
                        buf = []
                    lp = para(WD_ALIGN_PARAGRAPH.LEFT, keep=True)       # "Inclusion criteria", "Exclusion criteria"
                    lp._p.append(_xrun(l.rstrip(":"), bold=True))
                else:
                    buf.append(l)
            if buf:
                body(" ".join(buf), cited)

    # ---------------------------------------------------------------- the cover
    # The institution at the top, the title in the upper middle, who it is by under it, the date at the foot. Every
    # line's height is counted, so that the date can be set at the bottom of the page whatever the cover holds.
    used = [0.0]
    PAGE_PT = 9 * 72.0                                                 # the height of the words on a page

    def cover_line(text, size=None, before=0, after_pt=0, bold=True, spacing=1.5):
        p = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=spacing, before=before, after_pt=after_pt)
        p._p.append(_xrun(_sanitize_xml_text(text), bold, size=size))
        sz = size or lk["size"]
        lines = max(1, -(-int(len(text) * sz * 0.66) // int(text_w * 72)))      # capitals in bold are wide
        used[0] += before + after_pt + lines * sz * 1.15 * spacing
        return p

    inst = [str(x).strip() for x in (plan.get("institution") or []) if str(x).strip()][:4]
    authors = [a for a in (plan.get("authors") or []) if isinstance(a, dict) and a.get("name")][:12]
    for i, line in enumerate(inst):
        cover_line(line.upper(), size=13 if i == 0 else 12, spacing=1.3)
    lines_below = (len(authors) + 2 if authors else 0) + (2 if plan.get("programme") else 0) + (2 if plan.get("supervisor") else 0)
    # the institution's logo, if the person gave one: under the institution's name, as on a school's own documents
    has_logo = False
    logo = payload.get("logo") if isinstance(payload.get("logo"), (bytes, bytearray)) else None
    if logo:
        try:
            from PIL import Image as _Im
            lw, lh = _Im.open(io.BytesIO(logo)).size
            k = min(1.25 / lh, 2.6 / lw)                           # no taller than 1.25 inches, no wider than 2.6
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
    gap_above = ((40 if lines_below > 8 else 54) if has_logo else (96 if lines_below > 8 else 120)) if (inst or has_logo) else 170
    cover_line("RESEARCH PROPOSAL", size=14, before=gap_above, after_pt=18)
    cover_line(title.upper(), size=14)
    if authors:
        cover_line("BY", before=56 if lines_below <= 8 else 40, after_pt=10)
        if any(a.get("id") for a in authors):
            t = _prop_table(doc, [3.2, 1.7], len(authors), grid=False, header=False, centre=True)
            for i, a in enumerate(authors):
                _prop_cell(t.cell(i, 0), str(a["name"]).upper(), bold=True, width=3.2)
                _prop_cell(t.cell(i, 1), str(a.get("id") or "").upper(), bold=True, width=1.7, align=WD_ALIGN_PARAGRAPH.RIGHT)
            used[0] += len(authors) * (lk["size"] * 1.15 + 6)
        else:
            for a in authors:
                cover_line(str(a["name"]).upper(), spacing=1.15, after_pt=4)
    if plan.get("programme"):
        cover_line(str(plan["programme"]).upper(), before=44)
    if plan.get("supervisor"):
        cover_line("SUPERVISOR: " + str(plan["supervisor"]).upper(), before=22 if plan.get("programme") else 44)
    date = re.sub(r"\s+", " ", str(plan.get("date") or payload.get("date") or "")).strip()[:40]
    if date:
        last = lk["size"] * 1.15 * 1.5
        cover_line(date.upper(), before=max(28, int(PAGE_PT - used[0] - last - 30)))

    # ---------------------------------------------------------------- the contents (filled in below, once every heading is known)
    toc_title = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=6)
    toc_title.paragraph_format.page_break_before = True
    toc_title._p.append(_xrun("TABLE OF CONTENTS", bold=True))
    toc_anchor = toc_title

    # ---------------------------------------------------------------- the abstract
    ab = extras.get("abstract") if isinstance(extras.get("abstract"), dict) else None
    if ab and any(ab.get(k) for k in ("introduction", "aim", "methodology", "analysis")):
        heading("ABSTRACT", 1, new_page=True, after_pt=10)
        for key, label in (("introduction", "Introduction"), ("aim", "Aim"), ("methodology", "Methodology"), ("analysis", "Analysis")):
            t = re.sub(r"\s+", " ", str(ab.get(key) or "")).strip()
            if not t:
                continue
            p = para(just, after_pt=after.pt if after else 0)
            p._p.append(_xrun(label + ": ", bold=True))
            _write_rich(p, t)
        kw = re.sub(r"\s+", " ", str(ab.get("keywords") or "")).strip().strip(".")
        if kw:
            p = para(WD_ALIGN_PARAGRAPH.LEFT)
            p._p.append(_xrun("Keywords: ", bold=True))
            p._p.append(_xrun(kw, italic=True))

    # ---------------------------------------------------------------- the chapters
    sample = extras.get("sample") if isinstance(extras.get("sample"), dict) else None
    for s in payload.get("sections") or []:
        if not isinstance(s, dict):
            continue
        kind, head, num, text = s.get("kind"), str(s.get("heading") or "").strip(), str(s.get("number") or "").strip(), str(s.get("text") or "")
        if kind == "chapter":
            a, _, b = head.partition(":")
            heading(a.strip().upper(), 1, toc_text=head.upper(), new_page=True)
            if b.strip():
                sub = para(WD_ALIGN_PARAGRAPH.CENTER, spacing=1.5, after_pt=10, keep=True)
                sub._p.append(_xrun(b.strip().upper(), bold=True))
            continue
        try:
            lvl = max(2, min(int(s.get("level") or 2), 3))
        except (TypeError, ValueError):
            lvl = 2
        heading((num + " " + head).strip(), lvl)
        if kind == "sample" and sample and sample.get("steps") and sample.get("formula") and len(sample.get("text") or []) >= 4:
            t = sample["text"]
            body(t[0]).paragraph_format.keep_with_next = True
            _prop_formula(doc, sample["formula"])
            for line in (t[1], t[2]):
                mp = para(just, after_pt=after.pt if after else 0)
                for seg, b, it in _prop_math_runs(line):
                    mp._p.append(_xrun(seg, b, it))
            mp.paragraph_format.keep_with_next = True
            for step in sample["steps"]:
                _prop_formula(doc, step)
            body(t[3])
            for line in t[4:8]:                              # 11: a design effect, and whether this many can show what is looked for
                body(line)
        else:
            items(text, cited=(kind == "cited"))

    # ---------------------------------------------------------------- the references
    if references:
        heading(str(payload.get("references_title") or "References").upper()[:40], 1, new_page=True, after_pt=10)
        for i, ref in enumerate(references):
            p = para(WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.left_indent = DocxInches(0.5)
            p.paragraph_format.first_line_indent = DocxInches(-0.5)
            text = str(ref.get("text") or "").strip()
            if numbered:
                p._p.append(_xrun(f"[{i + 1}] " if marks in (None, "ieee") else f"{i + 1}. "))
            if text:
                _write_rich(p, text + " ")
            url = str(ref.get("url") or "").strip()
            if url.startswith("http"):
                _write_url(p, url, plain=True)
            tail = str(ref.get("after") or "").strip()[:80]
            if tail:
                p._p.append(_xrun(" " + tail))
            _xbookmark(p._p, f"ref_{i + 1}", next_id())

    # ---------------------------------------------------------------- the appendices
    app_n = [0]

    def appendix(name):
        app_n[0] += 1
        heading(f"APPENDIX {_PROP_ROMAN[app_n[0] - 1]}: {name}", 1, new_page=True, after_pt=10)

    def small(text, bold=False, italic=False, align=WD_ALIGN_PARAGRAPH.LEFT, before=0, after_pt=6, keep=False, size=None):
        p = para(align, spacing=1.15, before=before, after_pt=after_pt, keep=keep)
        if text:
            p._p.append(_xrun(_sanitize_xml_text(text), bold, italic, size=size))
        return p

    tool = extras.get("instrument") if isinstance(extras.get("instrument"), dict) else None
    if tool and tool.get("sections"):
        guide = tool.get("kind") == "guide"
        appendix("INTERVIEW GUIDE" if guide else "QUESTIONNAIRE")
        small(title.upper(), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after_pt=10)
        if tool.get("intro"):
            small(str(tool["intro"]), align=just, after_pt=8)
        if guide:
            for sct in tool["sections"]:
                small(str(sct.get("title") or ""), bold=True, before=8, keep=True)
                for qi, q in enumerate(sct.get("questions") or []):
                    p = small("", after_pt=5)
                    p.paragraph_format.left_indent = DocxInches(0.4)
                    p.paragraph_format.first_line_indent = DocxInches(-0.3)
                    p._p.append(_xrun(f"{qi + 1}.  " + _sanitize_xml_text(str(q))))
        else:
            ip = small("", after_pt=8, align=just)
            ip._p.append(_xrun("Instructions: ", bold=True))
            ip._p.append(_xrun("Please tick (✓) the answer that fits you best. There are no right or wrong answers, and no name is needed."))
            bg = tool.get("background") or []
            if bg:
                small("Section A: Background", bold=True, before=6, keep=True)
                for qi, q in enumerate(bg):
                    qp = small(f"{qi + 1}.  {q.get('q')}", after_pt=2, keep=bool(q.get("options")))
                    qp.paragraph_format.left_indent = DocxInches(0.3)
                    qp.paragraph_format.first_line_indent = DocxInches(-0.3)
                    if q.get("options"):
                        op = small("     ".join("☐ " + str(o) for o in q["options"]), after_pt=7)
                        op.paragraph_format.left_indent = DocxInches(0.3)
                    else:
                        lp = small("______________________________", after_pt=7)
                        lp.paragraph_format.left_indent = DocxInches(0.3)
            for sct in tool["sections"]:
                scale = _PROP_SCALES["frequency" if sct.get("scale") == "frequency" else "agreement"]
                small(str(sct.get("title") or ""), bold=True, before=10, after_pt=3, keep=True)
                small("Tick one box for each statement: " + ", ".join(f"{i + 1} = {name}" for i, (_, name) in enumerate(scale)) + ".", italic=True, after_pt=5, keep=True)
                ws = 0.52
                wq = text_w - 0.42 - ws * len(scale)
                rows = sct.get("items") or []
                t = _prop_table(doc, [0.42, wq] + [ws] * len(scale), len(rows) + 1, centre=True)
                _prop_cell(t.cell(0, 0), "No.", bold=True, fill=_PROP_HEAD_FILL, width=0.42, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                _prop_cell(t.cell(0, 1), "Statement", bold=True, fill=_PROP_HEAD_FILL, width=wq, size=10.5, valign="center")
                for ci, (abbr, _) in enumerate(scale):
                    _prop_cell(t.cell(0, 2 + ci), abbr, bold=True, fill=_PROP_HEAD_FILL, width=ws, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                for ri, it in enumerate(rows):
                    _prop_cell(t.cell(ri + 1, 0), str(ri + 1), width=0.42, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                    _prop_cell(t.cell(ri + 1, 1), str(it), width=wq, size=10.5, valign="center")
                    for ci in range(len(scale)):
                        _prop_cell(t.cell(ri + 1, 2 + ci), str(ci + 1), width=ws, align=WD_ALIGN_PARAGRAPH.CENTER, size=10.5, valign="center")
                _prop_keep(t)
                small("", after_pt=2)
            small("Thank you for taking part.", italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, before=8)

    consent = [c for c in (extras.get("consent") or []) if isinstance(c, dict) and c.get("p")]
    if consent:
        appendix("INFORMED CONSENT FORM")
        small(title.upper(), bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after_pt=8)
        for c in consent:
            if c.get("h"):
                small(str(c["h"]), bold=True, before=3, after_pt=1, keep=True)
            small(str(c["p"]), align=just, after_pt=5)
        # the two signature lines, kept on one page with the words of consent above them
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
        cw = [text_w * 0.42, text_w * 0.33, text_w * 0.25]
        # 6.6, round 64: for children, the parent or guardian's consent, the child's assent and the researcher (three lines)
        whos = (("parent or guardian", "child", "researcher") if any(c.get("h") == "Assent of the child" for c in consent)
                else ("participant", "researcher"))
        t = _prop_table(doc, cw, 2 * len(whos), grid=False, header=False, centre=True)
        for k, who in enumerate(whos):
            for ci, label in enumerate((f"Name of {who}", "Signature" if who != "child" else "Signature or mark", "Date")):
                top = _prop_cell(t.cell(2 * k, ci), "", width=cw[ci])
                top.paragraph_format.space_before = DocxPt(18)
                _prop_cell(t.cell(2 * k + 1, ci), label, width=cw[ci], size=10.5)
                _prop_cell_border(t.cell(2 * k + 1, ci), "top")
        _prop_keep(t)

    budget = extras.get("budget") if isinstance(extras.get("budget"), dict) else None
    if budget and budget.get("rows"):
        appendix("BUDGET")
        cur = str(budget.get("currency") or "").strip()
        unit = f" ({cur})" if cur else ""
        cw = [text_w - 3.3, 0.85, 1.3, 1.15]                       # "Unit cost (GH₵)" stays on one line, and so does a usual item
        rows = [r for r in budget["rows"] if isinstance(r, dict)]
        t = _prop_table(doc, cw, len(rows) + 2, centre=True)
        for ci, h in enumerate(("Item", "Quantity", "Unit cost" + unit, "Total" + unit)):
            _prop_cell(t.cell(0, ci), h, bold=True, fill=_PROP_HEAD_FILL, width=cw[ci], size=11, valign="center",
                       align=WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else WD_ALIGN_PARAGRAPH.CENTER)
        money = lambda v: "" if v is None else "{:,.2f}".format(float(v))
        for ri, r in enumerate(rows):
            if r.get("head"):
                c = _prop_merge(t.cell(ri + 1, 0), t.cell(ri + 1, 3))
                _prop_cell(c, str(r["head"]), bold=True, size=11)
            else:
                _prop_cell(t.cell(ri + 1, 0), str(r.get("item") or ""), width=cw[0], size=11)
                _prop_cell(t.cell(ri + 1, 1), str(r.get("qty") or ""), width=cw[1], size=11, align=WD_ALIGN_PARAGRAPH.CENTER)
                _prop_cell(t.cell(ri + 1, 2), str(r.get("unit") or ""), width=cw[2], size=11, align=WD_ALIGN_PARAGRAPH.RIGHT)
                _prop_cell(t.cell(ri + 1, 3), money(r.get("total")), width=cw[3], size=11, align=WD_ALIGN_PARAGRAPH.RIGHT)
        last = len(rows) + 1
        c = _prop_merge(t.cell(last, 0), t.cell(last, 2))
        _prop_cell(c, "Total", bold=True, size=11, fill=_PROP_HEAD_FILL)
        _prop_cell(t.cell(last, 3), money(budget.get("total")), bold=True, width=cw[3], size=11, align=WD_ALIGN_PARAGRAPH.RIGHT, fill=_PROP_HEAD_FILL)
        _prop_keep(t, whole_up_to=24)
        if not budget.get("filled"):
            small("The amounts are left for the researcher to fill in.", italic=True, before=8, size=10.5)

    gantt = extras.get("gantt") if isinstance(extras.get("gantt"), dict) else None
    if gantt and gantt.get("rows") and gantt.get("months"):
        appendix("WORK PLAN")
        months = [str(m) for m in gantt["months"]][:36]
        step = max(1, -(-len(months) // 12))                       # more than twelve months: two or three to a column
        cols = [months[i:i + step] for i in range(0, len(months), step)]
        wa = 2.05
        wm = (text_w - wa) / len(cols)
        rows = [r for r in gantt["rows"] if isinstance(r, dict)]
        t = _prop_table(doc, [wa] + [wm] * len(cols), len(rows) + 1, centre=True)
        _prop_cell(t.cell(0, 0), "Activity", bold=True, fill=_PROP_HEAD_FILL, width=wa, size=10, valign="center")
        for ci, grp in enumerate(cols):
            a, b = grp[0].split(" "), grp[-1].split(" ")
            label = (a[0] + ("–" + b[0] if len(grp) > 1 else "")) if len(a) > 1 and not a[0].startswith("Month") else ("M" + a[-1] + ("–" + b[-1] if len(grp) > 1 else ""))
            year = a[1] if len(a) > 1 and not a[0].startswith("Month") else ""
            cell = t.cell(0, 1 + ci)
            p = _prop_cell(cell, label, bold=True, fill=_PROP_HEAD_FILL, width=wm, size=8.5 if len(cols) > 9 else 9.5, align=WD_ALIGN_PARAGRAPH.CENTER, valign="center")
            if year:
                br = OxmlElement("w:r")
                br.append(OxmlElement("w:br"))
                p._p.append(br)
                p._p.append(_xrun(year, bold=True, size=8.5 if len(cols) > 9 else 9.5))
        for ri, r in enumerate(rows):
            _prop_cell(t.cell(ri + 1, 0), str(r.get("activity") or ""), width=wa, size=10, valign="center")
            try:
                f, to = int(r.get("from")), int(r.get("to"))
            except (TypeError, ValueError):
                f, to = -1, -1
            for ci in range(len(cols)):
                on = f <= ci * step + step - 1 and to >= ci * step
                _prop_cell(t.cell(ri + 1, 1 + ci), "", width=wm, fill=_PROP_BAR if on else None)
        _prop_keep(t)
        small("A shaded box is a month in which the activity is planned." + ("" if gantt.get("dated") else " M1 is the first month of the study."),
              italic=True, before=8, size=10.5)

    # ---------------------------------------------------------------- the contents, now that every heading is known
    # 5.9: the contents as two columns (the entry; its page number at the right), so every viewer lines them up, the
    # iPhone's Files and Google Docs too (_toc_table); right under its heading
    if toc:
        t = _toc_table(doc, [(bm, _sanitize_xml_text(text), level) for bm, text, level in toc], text_w, 1.5, True, pages)
        toc_anchor._p.addnext(t._tbl)

    # a citation is a link to its reference, and reads as plain words on paper (no line under it)
    for h in doc.element.body.iter(qn("w:hyperlink")):
        if str(h.get(qn("w:anchor")) or "").startswith("ref_"):
            for u in list(h.iter(qn("w:u"))):
                u.getparent().remove(u)

    # what the file says about itself (and nothing left over from the empty file it grew from: its picture of a blank
    # page, a zoom setting that Word's own format calls incomplete)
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
    cp.title, cp.subject, cp.keywords, cp.comments, cp.category = title[:250], "", "", "", ""      # 7.7: no "Research proposal" label
    cp.author = ", ".join(str(a["name"]) for a in authors)[:250]
    _blank_app_props(doc)
    cp.last_modified_by = ""
    import datetime as _dt          # 5.5: the day it was made (it said 23 December 2013, the empty file's own date)
    cp.created = cp.modified = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, tzinfo=None)
    return doc, heads


_QUIZ_STAND_INS = ("practice quiz", "quiz")      # 7.7: the app's stand-ins for a quiz with no title of its own
_QUIZ_FONT = "Times New Roman"      # every phone and computer has it (until 5.5 the file asked for Calibri, which an iPhone has not)
_QUIZ_INK = DocxRGBColor(0x00, 0x00, 0x00)
_QUIZ_SOFT = DocxRGBColor(0x40, 0x40, 0x40)       # explanations: dark enough to read in print (they were a pale grey)
_QUIZ_RIGHT = DocxRGBColor(0x1A, 0x6B, 0x43)      # the right answer: a calm green
_QUIZ_LINE = DocxRGBColor(0x80, 0x80, 0x80)       # lines to write on


def _quiz_letter(q):
    """The right option of a multiple-choice question as (its letter, its words): ("C", "Anaphase"), whether the answer
    was given as the option's words, as its letter ("C") or as both ("C. Anaphase"); None when it is none of the options."""
    opts = [str(o) for o in (q.get("options") or [])][:8] if isinstance(q.get("options"), list) else []
    ans = str(q.get("correct_answer") or "").strip()
    if not opts or not ans:
        return None
    bare = lambda t: re.sub(r"^[a-hA-H][).:]\s+", "", str(t).strip())
    norm = lambda t: re.sub(r"\s+", " ", bare(t)).lower()
    for k, o in enumerate(opts):
        if norm(o) == norm(ans):
            return "ABCDEFGH"[k], bare(o)
    m = re.match(r"^([A-Ha-h])(?:[).:]|$)", ans)
    if m and "ABCDEFGH".index(m.group(1).upper()) < len(opts):
        k = "ABCDEFGH".index(m.group(1).upper())
        return "ABCDEFGH"[k], bare(opts[k])
    return None


def quiz_to_docx(title, questions, out_dir, filename="Practice_Quiz.docx"):
    """A practice quiz to print and write on, and its answer key on a page of its own. No AI here: the questions are
    set out as they were made.

    5.5 (the owner, 12 Nov 2026: "make every research product and results, and other products … very high
    quality"): the file is finished like the app's other files. Times New Roman 12 (it named Calibri 11, which an
    iPhone has not), a title with a fine line under it, a line for the name, the date and the score, every question
    kept whole on one page with its options, wrapped lines standing under their words (not under the number or the
    letter), real lines to write on, and an answer key that says the letter and explains in letters dark enough to read.

    questions: dicts with "type" ("multiple_choice" or "short_answer"), "question", "options" (multiple choice),
    "correct_answer", "explanation" (shown only in the key), and for a case study "case_study" and "case".
    """
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    if not questions:
        raise ConversionError("No questions were generated.")
    asked = [q for q in questions if isinstance(q, dict) and str(q.get("question") or "").strip()]
    if not asked:
        raise ConversionError("No questions were generated.")

    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = DocxInches(1)
    width = section.page_width.inches - 2.0
    _add_page_number_footer(doc, "bottom-center", _QUIZ_FONT, 10)

    normal = doc.styles["Normal"]
    normal.font.name = _QUIZ_FONT
    normal.font.size = DocxPt(12)
    normal.font.color.rgb = _QUIZ_INK
    rpr = normal.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in list(rf.attrib):
        if a.lower().endswith("theme"):
            del rf.attrib[a]
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), _QUIZ_FONT)
    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_before = DocxPt(0)
    normal.paragraph_format.space_after = DocxPt(0)

    def run(p, text, size=12, bold=False, italic=False, color=None):
        r = p.add_run(_sanitize_xml_text(str(text)))
        r.font.name = _QUIZ_FONT
        r.font.size = DocxPt(size)
        r.font.color.rgb = color or _QUIZ_INK
        r.bold = bold
        r.italic = italic
        rp = r._r.get_or_add_rPr()
        f = rp.find(qn("w:rFonts"))
        if f is not None:
            for a in ("w:cs", "w:eastAsia"):
                f.set(qn(a), _QUIZ_FONT)
        return r

    def hang(p, left, by):
        """A numbered or lettered line: its other lines stand under its words."""
        pf = p.paragraph_format
        pf.left_indent = DocxInches(left + by)
        pf.first_line_indent = DocxInches(-by)
        pf.tab_stops.add_tab_stop(DocxInches(left + by))

    def heading(text):
        hp = doc.add_paragraph()
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hp.paragraph_format.space_after = DocxPt(14)
        hp.paragraph_format.keep_with_next = True
        run(hp, text, size=18, bold=True)
        _para_border(hp, "bottom", 4, _PROP_LINE, 8)
        return hp

    # 7.7 (the owner, 4 Dec 2026: "I don't want you to add anything extra to a result … Absolutely nothing at all"):
    # the quiz's own title when it has one (never the stand-in "Practice quiz"), and no lines of the app's own for a
    # name, a date and a score (5.5 drew them)
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    title = re.sub(r"\s*[:–—-]\s*Practice Quiz$", "", title, flags=re.I)      # (a quiz named before 7.7: "Osmosis: Practice Quiz")
    if title.lower() in _QUIZ_STAND_INS:
        title = ""
    if title:
        heading(title[:200])

    for i, q in enumerate(asked, 1):
        q_type = q.get("type") or "short_answer"
        q_text = str(q.get("question") or "").strip()
        options = [str(o) for o in q["options"][:8]] if q_type == "multiple_choice" and isinstance(q.get("options"), list) and q["options"] else []
        case = str(q.get("case") or "").strip() if q.get("case_study") else ""
        if case:
            # a case study: its label, the case set in with a line beside it, then the question under it
            lab = doc.add_paragraph()
            lab.paragraph_format.space_before = DocxPt(16)
            lab.paragraph_format.space_after = DocxPt(4)
            lab.paragraph_format.keep_with_next = True
            hang(lab, 0, 0.35)
            run(lab, f"{i}.\t", bold=True)
            run(lab, "Case study", bold=True)
            case_p = doc.add_paragraph()
            case_p.paragraph_format.left_indent = DocxInches(0.5)
            case_p.paragraph_format.space_after = DocxPt(6)
            _para_border(case_p, "left", 12, "8C8C8C", 8)
            run(case_p, case)
        q_p = doc.add_paragraph()
        q_p.paragraph_format.space_before = DocxPt(4 if case else 16)
        q_p.paragraph_format.space_after = DocxPt(5)
        q_p.paragraph_format.keep_with_next = True
        q_p.paragraph_format.keep_together = True
        if case:
            q_p.paragraph_format.left_indent = DocxInches(0.35)
        else:
            hang(q_p, 0, 0.35)
            run(q_p, f"{i}.\t", bold=True)
        run(q_p, q_text, bold=True)

        if options:
            for j, opt in enumerate(options):
                opt_p = doc.add_paragraph()
                hang(opt_p, 0.35, 0.3)
                opt_p.paragraph_format.space_after = DocxPt(3)
                opt_p.paragraph_format.keep_together = True
                opt_p.paragraph_format.keep_with_next = j < len(options) - 1      # a question is never cut from its options
                run(opt_p, "ABCDEFGH"[j] + ".\t")
                run(opt_p, re.sub(r"^[A-Ha-h][).:]\s+", "", opt.strip()))
        else:
            # lines to write on: each drawn from the question's words to the right margin
            for k in range(3):
                line_p = doc.add_paragraph()
                line_p.paragraph_format.left_indent = DocxInches(0.35)
                line_p.paragraph_format.space_before = DocxPt(13)
                line_p.paragraph_format.keep_with_next = k < 2
                line_p.paragraph_format.tab_stops.add_tab_stop(DocxInches(width), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.LINES)
                run(line_p, "\t", color=_QUIZ_LINE)

    # the answer key on a page of its own: a tutor hands over the questions, or the whole file
    doc.add_page_break()
    heading("Answer key")
    for i, q in enumerate(asked, 1):
        ans = str(q.get("correct_answer") or "").strip()
        expl = str(q.get("explanation") or "").strip()
        right = _quiz_letter(q) if (q.get("type") or "") == "multiple_choice" else None
        ans_p = doc.add_paragraph()
        ans_p.paragraph_format.space_before = DocxPt(10)
        ans_p.paragraph_format.space_after = DocxPt(2)
        ans_p.paragraph_format.keep_with_next = bool(expl)
        hang(ans_p, 0, 0.35)
        run(ans_p, f"{i}.\t", bold=True)
        if right:              # the letter a person circled, then the option's own words
            run(ans_p, right[0] + ". ", bold=True, color=_QUIZ_RIGHT)
            ans = right[1]
        if ans:
            run(ans_p, ans, bold=True, color=_QUIZ_RIGHT)       # 7.7: no "See the explanation." of the app's own
        if expl:
            expl_p = doc.add_paragraph()
            expl_p.paragraph_format.left_indent = DocxInches(0.35)
            expl_p.paragraph_format.keep_together = True
            run(expl_p, expl, size=11.5, color=_QUIZ_SOFT)

    _breaks_before(doc)        # 5.9: the answer key's page begins with "page break before" (no box in a phone's viewer)
    _finish_docx(doc, title, "Practice quiz")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, filename)
    doc.save(out_path)
    return out_path


# --------------------------------------------------------- extract raw text
_PHOTO_EXTS = {"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff", "heic", "heif"}


def _prepare_photo_for_ocr(src_path, out_path):
    """Phone photos read far better after a little preparation: turned
    upright using the camera's orientation tag (a sideways photo reads as
    gibberish), greyscale, contrast stretched, and scaled down to at most
    2200px — a 12-megapixel photo takes several times longer to read and
    isn't read any better."""
    from PIL import Image, ImageOps
    with Image.open(src_path) as im:
        im = ImageOps.exif_transpose(im).convert("L")
        w, h = im.size
        scale = 2200 / max(w, h)
        if scale < 1:
            im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        im = ImageOps.autocontrast(im, cutoff=1)
        im.save(out_path, "PNG")
    # The camera's orientation tag is often missing — WhatsApp strips it
    # from forwarded photos, which is how a lot of study material travels —
    # so the text direction is also checked directly, and the page turned
    # if it's sideways or upside down (a sideways page reads as gibberish).
    # If the check can't run, the photo is simply read as it is.
    try:
        r = subprocess.run(["tesseract", out_path, "-", "--psm", "0"], capture_output=True, text=True, timeout=20)
        info = dict(l.split(":", 1) for l in r.stdout.splitlines() if ":" in l)
        turn = int(info.get("Rotate", "0").strip())
        confidence = float(info.get("Orientation confidence", "0").strip())
        if turn in (90, 180, 270) and confidence >= 1.0:
            with Image.open(out_path) as im2:
                im2.rotate(-turn, expand=True).save(out_path, "PNG")
    except Exception:
        pass
    return out_path


def _ocr_photo_text(src_path):
    work = tempfile.mkdtemp(prefix="ocr_")
    try:
        try:
            prepared = _prepare_photo_for_ocr(src_path, os.path.join(work, "page.png"))
        except Exception:
            raise ConversionError(
                "That photo couldn't be opened. JPG or PNG photos work best — on an iPhone, "
                "Settings › Camera › Formats › Most Compatible saves photos that way."
            )
        text, _headings = _ocr_page_with_headings(prepared)
        return text
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ocr_scanned_pdf_text(src_path, max_pages=10):
    """Text from a scanned PDF (pages that are pictures, with no text layer),
    by rendering each page and reading it — the first `max_pages` pages,
    to keep the wait reasonable."""
    work = tempfile.mkdtemp(prefix="ocrpdf_")
    try:
        subprocess.run(["pdftoppm", "-png", "-r", "150", "-l", str(max_pages), src_path, os.path.join(work, "p")],
                       capture_output=True, timeout=90)
        texts = []
        for name in sorted(os.listdir(work)):
            if name.endswith(".png"):
                t, _h = _ocr_page_with_headings(os.path.join(work, name))
                if t.strip():
                    texts.append(t.strip())
        return "\n\n".join(texts)
    except Exception:
        return ""
    finally:
        shutil.rmtree(work, ignore_errors=True)


def extract_text(src_path, ext):
    """Pull plain text out of an uploaded file for use in the AI tools.
    Supports the same four formats the converter already handles, plus .txt."""
    ext = ext.lower()
    if ext in _PHOTO_EXTS:
        # Photos of textbook pages, handwritten or printed notes, the
        # whiteboard, past questions — the most common "document" a
        # student has, and the AI tools used to refuse them outright.
        text = _ocr_photo_text(src_path)
        if len(text.strip()) < 3:
            raise ConversionError("No readable text was found in that photo. A sharp, well-lit photo taken straight on works best.")
        return text
    if ext == "txt":
        with open(src_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    if ext == "docx":
        doc = _safe_load(Document, src_path)
        parts = []
        for p in doc.paragraphs:
            full_text = _full_paragraph_text(p).strip()
            if full_text:
                parts.append(full_text)
            for tb_para in _iter_textbox_paragraphs(p):
                tb_text = _full_paragraph_text(tb_para).strip()
                if tb_text:
                    parts.append(tb_text)
            for chart_title, chart_cats, chart_series, _chart_type in _iter_docx_charts(p, doc):
                parts.append(f"Chart: {chart_title}" if chart_title else "Chart data:")
                for name, values in chart_series:
                    row = [name] + list(values)
                    parts.append(" | ".join(row))
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(_full_cell_text(c) for c in row.cells))
        footnotes = _get_docx_footnotes(doc)
        if footnotes:
            parts.append("Footnotes:")
            parts.extend(f"{i}. {note}" for i, note in enumerate(footnotes, 1))
        endnotes = _get_docx_endnotes(doc)
        if endnotes:
            parts.append("Endnotes:")
            parts.extend(f"{i}. {note}" for i, note in enumerate(endnotes, 1))
        comments = _get_docx_comments(doc)
        if comments:
            parts.append("Comments:")
            parts.extend(f"{author}: {comment_text}" for author, comment_text in comments)
        header_footer = _get_docx_header_footer_text(doc)
        if header_footer:
            parts.append("Header/Footer:")
            parts.extend(header_footer)
        return "\n".join(parts)
    if ext == "pdf":
        reader = _safe_load(pypdf.PdfReader, src_path)
        if reader.is_encrypted:
            raise ConversionError("This PDF is password-protected and can't be read until it's unlocked.")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if len(text.strip()) < 40:
            # A scan: pages that are pictures with no text layer. This used
            # to hand the AI an empty document; now the pages are read.
            text = _ocr_scanned_pdf_text(src_path) or text
        return text
    if ext in PPT_EXTS:          # 3.13: every kind of PowerPoint, read as a .pptx
        if ext != "pptx" or presentation_kind(src_path) != "pptx":
            src_path = as_pptx(src_path, os.path.dirname(src_path))
        prs = _safe_load(Presentation, src_path)
        parts = []
        for slide in prs.slides:
            for shape in _iter_flat_shapes(slide.shapes):
                if shape.has_text_frame and shape.text_frame.text.strip():
                    parts.append(shape.text_frame.text)
        return "\n".join(parts)
    if ext == "xlsx":
        wb = _safe_load(openpyxl.load_workbook, src_path, data_only=True)
        wb_formulas = _safe_load(openpyxl.load_workbook, src_path, data_only=False)
        parts = []
        for sheet in wb.sheetnames:
            ws = wb[sheet]
            ws_formulas = wb_formulas[sheet]
            for row, formula_row in zip(ws.iter_rows(), ws_formulas.iter_rows()):
                cells = []
                for cell, fcell in zip(row, formula_row):
                    val = cell.value
                    if val is None and fcell.data_type == "f":
                        val = fcell.value  # uncalculated formula — show the formula itself, not blank
                    text = _format_cell_value(val, cell.number_format)
                    if text:
                        cells.append(text)
                if cells:
                    parts.append(" | ".join(cells))
            for row in ws.iter_rows():
                for cell in row:
                    if cell.comment is not None:
                        note_text = (cell.comment.text or "").strip()
                        if note_text:
                            author = (cell.comment.author or "").strip() or "Comment"
                            parts.append(f"[{cell.coordinate} comment by {author}: {note_text}]")
        return "\n".join(parts)
    raise ConversionError(f"Can't extract text from .{ext} files")


# ============================================================
# PDF EDITING ENGINE
# ============================================================
# A real, chainable set of PDF editing operations — merge, split,
# reorder, delete/extract pages, rotate, page numbers, watermark,
# password protect/remove, compress, images-to-PDF, and page
# thumbnails for a page-picker UI. Deliberately does NOT include a
# generic form-filler or true content-removing redaction: form-filling
# (per the pdf skill's own FORMS.md workflow) requires visually
# analyzing each unique form's layout — there's no deterministic,
# one-click version of that for arbitrary uploaded PDFs. Genuine
# redaction requires removing the underlying text object, not just
# drawing a box over it, which is a materially different, higher-risk
# feature than everything else here; it isn't included until it can be
# verified to actually strip the underlying text, not just visually
# cover it.

import reportlab.pdfgen.canvas as _rl_canvas
from reportlab.lib.pagesizes import letter as _RL_LETTER
from reportlab.lib.utils import ImageReader


class PdfEditError(ConversionError):
    """Raised for a PDF-edit-specific problem (an invalid page number,
    an operation applied to the wrong kind of document) — a subclass of
    ConversionError so it's caught the same way everywhere else, with a
    name that's clearer in a traceback when several edit operations are
    chained together in one call."""
    pass


def _parse_pdf_page_spec(spec, total_pages):
    """Parses a page specification into a 0-indexed list of page
    numbers, in the order given (callers that don't care about order —
    delete, most extracts — can sort the result themselves; callers
    that do — reorder, an extract meant to reshuffle pages — get
    exactly the order the caller specified, not an auto-sorted one).
    Accepts: the string "all"; a comma-separated string of 1-indexed
    page numbers and ranges ("1-3,5,7-9"); or a list/tuple of 1-indexed
    ints. Every page number is validated against total_pages — an
    out-of-range or non-numeric entry raises PdfEditError immediately
    with the offending value named, rather than silently clamping or
    skipping it, since a silently-dropped page is a worse surprise in
    an editing tool than a loud, specific error."""
    if spec == "all" or spec is None:
        return list(range(total_pages))
    if isinstance(spec, (list, tuple)):
        raw_numbers = list(spec)
    elif isinstance(spec, str):
        raw_numbers = []
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part and not part.startswith("-"):
                bounds = part.split("-")
                if len(bounds) != 2 or not all(b.strip().isdigit() for b in bounds):
                    raise PdfEditError(f"'{part}' isn't a valid page range (expected e.g. '2-5').")
                start, end = int(bounds[0]), int(bounds[1])
                if start > end:
                    raise PdfEditError(f"'{part}' is a backwards range — start page is after end page.")
                raw_numbers.extend(range(start, end + 1))
            else:
                if not part.lstrip("-").isdigit():
                    raise PdfEditError(f"'{part}' isn't a valid page number.")
                raw_numbers.append(int(part))
    else:
        raise PdfEditError(f"Unrecognized page specification: {spec!r}")

    indices = []
    for n in raw_numbers:
        if not isinstance(n, int) or n < 1 or n > total_pages:
            raise PdfEditError(
                f"Page {n} doesn't exist — this PDF has {total_pages} page"
                f"{'s' if total_pages != 1 else ''}."
            )
        indices.append(n - 1)
    return indices


def _pdf_build_from_indices(reader, indices_0based):
    """The core rebuild primitive every structural page operation
    (reorder, delete, extract, split) reduces to: build a fresh
    PdfWriter containing exactly these pages from reader, in this
    order. A fresh writer plus add_page, not an in-place reorder of an
    existing writer's own page list — confirmed directly that
    PdfWriter.pages (a _VirtualList) doesn't support slice
    reassignment, so building a new writer from the source reader is
    the reliable path, not a shortcut taken for convenience."""
    writer = pypdf.PdfWriter()
    for idx in indices_0based:
        writer.add_page(reader.pages[idx])
    return writer


def _pdf_writer_to_file(writer, out_dir, filename="edited.pdf"):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, filename)
    with open(out_path, "wb") as f:
        writer.write(f)
    return out_path


def _check_pdf_not_encrypted(reader, action="edited"):
    """action is the full past-participle word ("compressed", "split",
    "watermarked"), not a bare verb — a naive action+"d" suffix was
    tried here originally and confirmed broken for most of the actual
    call sites ("compress"+"d" reads as "compressd", "split"+"d" as
    "splitd"), since English past participles don't form from a
    single fixed rule. Passing the whole correct word avoids needing
    one."""
    if reader.is_encrypted:
        raise PdfEditError(
            f"This PDF is password-protected and can't be {action} until it's unlocked "
            f"— use the remove-password tool first, with the correct password."
        )


def pdf_merge(pdf_paths, out_dir, filename="merged.pdf"):
    """Merges multiple PDFs, in the given order, into one document."""
    if len(pdf_paths) < 2:
        raise PdfEditError("Merging needs at least two PDF files.")
    writer = pypdf.PdfWriter()
    for path in pdf_paths:
        reader = _safe_load(pypdf.PdfReader, path)
        _check_pdf_not_encrypted(reader, "merged")
        for page in reader.pages:
            writer.add_page(page)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_reorder_pages(pdf_path, out_dir, order_spec, filename="reordered.pdf"):
    """Reorders every page in the document according to order_spec — a
    page spec (see _parse_pdf_page_spec) that must reference every
    existing page exactly once. Rejected (rather than silently
    dropping or duplicating pages) if it doesn't — a partial reorder
    spec is far more likely to be a mistake (a page the user forgot to
    include) than an intentional page deletion, and delete_pages is
    the explicit, named tool for that."""
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "reordered")
    total = len(reader.pages)
    indices = _parse_pdf_page_spec(order_spec, total)
    if sorted(indices) != list(range(total)):
        missing = sorted(set(range(total)) - set(indices))
        dup_check = len(indices) != len(set(indices))
        if dup_check:
            raise PdfEditError("The new page order lists the same page more than once.")
        raise PdfEditError(
            f"The new page order is missing page(s) "
            f"{', '.join(str(i + 1) for i in missing)} — every page needs a new position, "
            f"not just some of them. Use delete_pages first if you actually want to drop pages."
        )
    writer = _pdf_build_from_indices(reader, indices)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_delete_pages(pdf_path, out_dir, pages_spec, filename="deleted.pdf"):
    """Removes the specified pages, keeping the rest in their original
    order."""
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "edited")
    total = len(reader.pages)
    to_remove = set(_parse_pdf_page_spec(pages_spec, total))
    if len(to_remove) >= total:
        raise PdfEditError("That would delete every page — a PDF can't be left with zero pages.")
    keep = [i for i in range(total) if i not in to_remove]
    writer = _pdf_build_from_indices(reader, keep)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_extract_pages(pdf_path, out_dir, pages_spec, filename="extracted.pdf"):
    """Keeps only the specified pages, in the order given — e.g.
    extracting "5,2" produces a 2-page document with the original page
    5 first, then the original page 2, which is deliberate: this is
    also how a user reorders while dropping pages in one step, rather
    than needing reorder and delete as two separate operations."""
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "edited")
    total = len(reader.pages)
    indices = _parse_pdf_page_spec(pages_spec, total)
    if not indices:
        raise PdfEditError("No pages were specified to extract.")
    writer = _pdf_build_from_indices(reader, indices)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_split(pdf_path, out_dir, ranges=None):
    """Splits a PDF into multiple files. With ranges=None, splits into
    one file per page. With ranges given (a list of page specs, e.g.
    ["1-3", "4-6", "7"]), produces one file per range instead. Returns
    a list of output paths, in order."""
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "split")
    total = len(reader.pages)
    os.makedirs(out_dir, exist_ok=True)
    out_paths = []
    if ranges is None:
        pad = len(str(total))
        for i in range(total):
            writer = _pdf_build_from_indices(reader, [i])
            out_paths.append(_pdf_writer_to_file(writer, out_dir, f"page_{str(i + 1).zfill(pad)}.pdf"))
        return out_paths
    if len(ranges) < 2:
        raise PdfEditError("Splitting by ranges needs at least two ranges — a single range is just an extract.")
    pad = len(str(len(ranges)))
    for i, r in enumerate(ranges, 1):
        indices = _parse_pdf_page_spec(r, total)
        if not indices:
            raise PdfEditError(f"Range '{r}' didn't resolve to any pages.")
        writer = _pdf_build_from_indices(reader, indices)
        out_paths.append(_pdf_writer_to_file(writer, out_dir, f"part_{str(i).zfill(pad)}.pdf"))
    return out_paths


def pdf_rotate_pages(pdf_path, out_dir, pages_spec, degrees, filename="rotated.pdf"):
    """Rotates the specified pages (pages_spec, or "all") clockwise by
    degrees, which must be a multiple of 90 — pypdf's own rotate()
    requires this, and a non-multiple would silently produce a subtly
    skewed page rather than a clean quarter/half/three-quarter turn."""
    if degrees % 90 != 0:
        raise PdfEditError("Rotation must be a multiple of 90 degrees.")
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "rotated")
    total = len(reader.pages)
    targets = set(_parse_pdf_page_spec(pages_spec, total))
    writer = pypdf.PdfWriter()
    for i in range(total):
        page = reader.pages[i]
        added = writer.add_page(page)
        if i in targets:
            added.rotate(degrees % 360)
    return _pdf_writer_to_file(writer, out_dir, filename)


_PDF_NUMBER_POSITIONS = {
    "bottom-center": lambda w, h: (w / 2, 0.4 * 72, "center"),
    "bottom-right": lambda w, h: (w - 0.6 * 72, 0.4 * 72, "right"),
    "bottom-left": lambda w, h: (0.6 * 72, 0.4 * 72, "left"),
    "top-center": lambda w, h: (w / 2, h - 0.6 * 72, "center"),
    "top-right": lambda w, h: (w - 0.6 * 72, h - 0.6 * 72, "right"),
    "top-left": lambda w, h: (0.6 * 72, h - 0.6 * 72, "left"),
}


def pdf_add_page_numbers(pdf_path, out_dir, position="bottom-center", start_at=1,
                          fmt="{n}", pages_spec="all", filename="numbered.pdf"):
    """Overlays a page number on each targeted page. fmt is a template
    with {n} (this page's number, starting from start_at) and {total}
    (the count of numbered pages) — e.g. "Page {n} of {total}". Built
    per-page rather than with one fixed overlay, since pages in a real
    PDF can have different sizes (a merged document combining a
    portrait worksheet with a landscape scan, for instance), and a
    single fixed-size overlay would misplace the number on any page
    that doesn't match it."""
    if position not in _PDF_NUMBER_POSITIONS:
        raise PdfEditError(f"Unknown position '{position}' — choose one of {', '.join(_PDF_NUMBER_POSITIONS)}.")
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "numbered")
    total_pages = len(reader.pages)
    targets = set(_parse_pdf_page_spec(pages_spec, total_pages))
    total_numbered = len(targets)
    writer = pypdf.PdfWriter()
    numbered_so_far = 0
    for i in range(total_pages):
        page = reader.pages[i]
        if i in targets:
            numbered_so_far += 1
            n = start_at + numbered_so_far - 1
            label = fmt.format(n=n, total=total_numbered)
            w, h = float(page.mediabox.width), float(page.mediabox.height)
            buf = io.BytesIO()
            c = _rl_canvas.Canvas(buf, pagesize=(w, h))
            c.setFont("Helvetica", 10)
            c.setFillColorRGB(0.3, 0.3, 0.3)
            x, y, align = _PDF_NUMBER_POSITIONS[position](w, h)
            if align == "center":
                c.drawCentredString(x, y, label)
            elif align == "right":
                c.drawRightString(x, y, label)
            else:
                c.drawString(x, y, label)
            c.save()
            buf.seek(0)
            overlay_page = pypdf.PdfReader(buf).pages[0]
            page.merge_page(overlay_page)
        writer.add_page(page)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_add_watermark(pdf_path, out_dir, text, pages_spec="all", opacity=0.3,
                       angle=45, font_size=60, color="808080", filename="watermarked.pdf"):
    """Overlays diagonal (or any angle) semi-transparent watermark text
    across the targeted pages, sized to each page individually for the
    same reason page numbering is — a mixed-size document shouldn't get
    a watermark positioned for the wrong page size."""
    if not (0 < opacity <= 1):
        raise PdfEditError("Watermark opacity must be greater than 0 and at most 1.")
    try:
        rgb = tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, IndexError):
        raise PdfEditError(f"'{color}' isn't a valid hex color (expected e.g. '808080').")
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "watermarked")
    total_pages = len(reader.pages)
    targets = set(_parse_pdf_page_spec(pages_spec, total_pages))
    writer = pypdf.PdfWriter()
    for i in range(total_pages):
        page = reader.pages[i]
        if i in targets:
            w, h = float(page.mediabox.width), float(page.mediabox.height)
            buf = io.BytesIO()
            c = _rl_canvas.Canvas(buf, pagesize=(w, h))
            c.saveState()
            c.setFillAlpha(opacity)
            c.setFillColorRGB(*rgb)
            c.setFont("Helvetica-Bold", font_size)
            c.translate(w / 2, h / 2)
            c.rotate(angle)
            c.drawCentredString(0, 0, text)
            c.restoreState()
            c.save()
            buf.seek(0)
            overlay_page = pypdf.PdfReader(buf).pages[0]
            page.merge_page(overlay_page)
        writer.add_page(page)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_set_password(pdf_path, out_dir, user_password, owner_password=None, filename="protected.pdf"):
    """Encrypts the PDF — user_password is required to open it at all;
    owner_password (defaults to the same as user_password if not given)
    governs permissions like printing/editing in readers that enforce
    that distinction."""
    if not user_password:
        raise PdfEditError("A password is required to protect a PDF.")
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "password-protected")
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(user_password, owner_password or user_password)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_remove_password(pdf_path, out_dir, password, filename="unlocked.pdf"):
    """Decrypts a password-protected PDF given the correct password."""
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    if not reader.is_encrypted:
        raise PdfEditError("This PDF isn't password-protected — there's nothing to remove.")
    try:
        result = reader.decrypt(password)
    except Exception:
        result = 0
    if not result:
        raise PdfEditError("That password didn't unlock this PDF — check it and try again.")
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    return _pdf_writer_to_file(writer, out_dir, filename)


def pdf_compress(pdf_path, out_dir, image_quality=60, filename="compressed.pdf"):
    """Shrinks file size primarily by recompressing embedded images at
    a lower JPEG quality (most of a scanned-worksheet PDF's size is
    almost always its images, not its text/vector content) — pypdf's
    own compress_content_streams also runs, which helps vector-heavy
    pages but does little for an image-heavy scan on its own."""
    if not (1 <= image_quality <= 100):
        raise PdfEditError("Image quality must be between 1 and 100.")
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "compressed")
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    for page in writer.pages:
        for img in page.images:
            try:
                img.replace(img.image, quality=image_quality)
            except Exception:
                continue  # an image pypdf can't safely re-encode is left as-is, not dropped
    try:
        writer.compress_identical_objects()
    except Exception:
        pass
    for page in writer.pages:
        try:
            page.compress_content_streams()
        except Exception:
            pass
    out_path = _pdf_writer_to_file(writer, out_dir, filename)
    # A PDF whose images were already simple/well-compressed (a
    # screenshot, a flat-color diagram) can come out of a JPEG
    # re-encode *larger* than the source, confirmed directly — a
    # "compress" feature that sometimes makes the file bigger is a
    # real defect, not a rare edge case worth ignoring, so fall back to
    # the original file whenever the result doesn't actually shrink it.
    if os.path.getsize(out_path) >= os.path.getsize(pdf_path):
        os.remove(out_path)
        fallback_path = os.path.join(out_dir, filename)
        with open(pdf_path, "rb") as src, open(fallback_path, "wb") as dst:
            dst.write(src.read())
        return fallback_path
    return out_path
    return _pdf_writer_to_file(writer, out_dir, filename)


# 3.8: Make a PDF smaller — step by step until it fits (see server_shrink38.py)
SHRINK_STEPS = [(2000, 75), (1700, 66), (1450, 58), (1250, 50), (1050, 43), (900, 36), (760, 30)]


def _pdf_shrink_once(pdf_path, out_path, max_px, quality):
    """One try: every big picture at most max_px on its long side, saved as JPEG at `quality`. Returns how many
    pictures were redone."""
    from PIL import Image as _PILImage
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    writer = pypdf.PdfWriter(clone_from=reader)
    done, redone = set(), 0
    for page in writer.pages:
        try:
            images = list(page.images)
        except Exception:
            continue
        for img in images:
            ref = getattr(img, "indirect_reference", None)
            key = getattr(ref, "idnum", None)
            if key is None or key in done:
                continue
            done.add(key)
            try:
                xobj = ref.get_object()
                if "/SMask" in xobj or "/Mask" in xobj or xobj.get("/ImageMask"):
                    continue                     # see-through parts would be lost
                if len(img.data or b"") < 24 * 1024:
                    continue                     # already small: not worth touching
                pic = img.image
                if pic is None or pic.mode in ("1",):
                    continue                     # fax-style black-and-white scans are already tiny
                if pic.mode not in ("RGB", "L"):
                    pic = pic.convert("RGB")
                w, h = pic.size
                k = min(1.0, float(max_px) / max(w, h))
                if k < 1.0:
                    pic = pic.resize((max(1, int(w * k)), max(1, int(h * k))), _PILImage.LANCZOS)
                img.replace(pic, quality=quality)
                redone += 1
            except Exception:
                continue                         # a picture that can't be redone safely stays as it was
    try:
        writer.compress_identical_objects()
    except Exception:
        pass
    for page in writer.pages:
        try:
            page.compress_content_streams()
        except Exception:
            pass
    with open(out_path, "wb") as f:
        writer.write(f)
    return redone


def pdf_shrink(pdf_path, out_dir, target_bytes=None, filename="smaller.pdf", time_budget=55.0):
    """Makes a PDF smaller, aiming at no more than target_bytes (None: as small as the steps go). Returns
    (path, info) with info = {"before", "after", "fits", "pictures"}; the original comes back unchanged when nothing
    makes it smaller (a PDF of text and drawings)."""
    import time as _time
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "made smaller")
    before = os.path.getsize(pdf_path)
    os.makedirs(out_dir, exist_ok=True)
    start = _time.monotonic()
    best_path, best_size, pictures = None, before, 0
    steps = SHRINK_STEPS
    i = 0
    while i < len(steps):
        max_px, q = steps[i]
        trial = os.path.join(out_dir, "try-%d.pdf" % i)
        try:
            n = _pdf_shrink_once(pdf_path, trial, max_px, q)
        except Exception:
            break
        pictures = max(pictures, n)
        size = os.path.getsize(trial)
        if size < best_size:
            if best_path and os.path.exists(best_path):
                os.remove(best_path)
            best_path, best_size = trial, size
        elif os.path.exists(trial):
            os.remove(trial)
        if n == 0:
            break                                # no pictures to work on: more steps change nothing
        if target_bytes and best_size <= target_bytes:
            break
        if _time.monotonic() - start > time_budget:
            break
        # far from the target: skip a step (each step is about a quarter smaller)
        i += 2 if (target_bytes and best_size > target_bytes * 2.2 and i + 2 < len(steps)) else 1
    out_path = os.path.join(out_dir, filename)
    if best_path:
        os.replace(best_path, out_path)
    else:
        shutil.copyfile(pdf_path, out_path)
    after = os.path.getsize(out_path)
    return out_path, {"before": before, "after": after, "fits": bool(target_bytes is None or after <= target_bytes),
                      "pictures": pictures}


def images_to_pdf(image_paths, out_dir, filename="images.pdf", display_names=None):
    """Combines one or more images into a PDF, one image per page,
    each page sized to that image's own aspect ratio (letter-width,
    scaled) rather than forcing every image into one fixed page size
    and distorting or letterboxing it. display_names, if given, is a
    list parallel to image_paths holding the user's original filenames
    — used only for the error message below, since image_paths itself
    is a list of randomized server-side temp paths (see
    safe_upload_filename in app.py) that mean nothing to the user and
    shouldn't appear in anything shown to them. The underlying PIL
    exception is deliberately not included in that message either — it
    embeds the same server-side path in its own text."""
    from PIL import Image
    if not image_paths:
        raise PdfEditError("No images were given to combine into a PDF.")
    display_names = display_names or [os.path.basename(p) for p in image_paths]
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, filename)
    page_w = _RL_LETTER[0]
    c = _rl_canvas.Canvas(out_path)
    for i, img_path in enumerate(image_paths):
        display_name = display_names[i] if i < len(display_names) else os.path.basename(img_path)
        try:
            with Image.open(img_path) as im:
                im = im.convert("RGB")
                iw, ih = im.size
                page_h = page_w * ih / iw
                c.setPageSize((page_w, page_h))
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=90)
                buf.seek(0)
                c.drawImage(ImageReader(buf), 0, 0, width=page_w, height=page_h)
                c.showPage()
        except Exception:
            raise PdfEditError(f"'{display_name}' doesn't look like a valid image file — couldn't add it to the PDF.")
    c.save()
    return out_path


def pdf_get_page_thumbnails(pdf_path, out_dir, max_pages=200, dpi=40):
    """Rasterizes each page to a small JPEG thumbnail, for a page-picker
    UI where a user selects/reorders pages visually rather than by
    typing page numbers. Capped at max_pages for a very long document,
    since rendering hundreds of thumbnails at once isn't a reasonable
    single request regardless of how fast any one page is.

    dpi=40, not the 80 this used originally: measured directly against
    the actual on-screen thumbnail size (a 3-column grid on a typical
    phone puts each one around 110 CSS px, ~220px accounting for a 2x
    display) — at that real display size, a side-by-side render of 80
    vs. 40 DPI was visually indistinguishable, while 40 cut the
    rasterization time by roughly a quarter and, more importantly, the
    JPEG payload size by about 70% (7.0MB -> 2.0MB across 50 pages in
    testing) — the more significant win on a mobile connection, where
    transferring that payload back to the client usually costs more
    time than generating it server-side ever did.
    """
    reader = _safe_load(pypdf.PdfReader, pdf_path)
    _check_pdf_not_encrypted(reader, "previewed")
    total = len(reader.pages)
    if total > max_pages:
        raise PdfEditError(
            f"This PDF has {total} pages — thumbnail preview is limited to {max_pages} "
            f"pages at a time. Split it first if you need to work with all of it."
        )
    os.makedirs(out_dir, exist_ok=True)
    prefix = os.path.join(out_dir, "thumb")
    subprocess.run(
        ["pdftoppm", "-jpeg", "-r", str(dpi), pdf_path, prefix],
        capture_output=True, text=True, timeout=60, check=True
    )
    # pdftoppm zero-pads its numeric suffix to the width of the total
    # page count (page 1 of a 12-page PDF becomes "thumb-01.jpg", but
    # "thumb-1.jpg" for a 5-page one) — confirmed directly against both
    # a single-digit and a double-digit page count, rather than assumed.
    pad = len(str(total))
    thumbs = [f"{prefix}-{str(i).zfill(pad)}.jpg" for i in range(1, total + 1)]
    missing = [p for p in thumbs if not os.path.exists(p)]
    if missing:
        raise PdfEditError(f"Thumbnail generation produced {total - len(missing)} of {total} expected pages.")
    return thumbs


def apply_pdf_operations(pdf_path, operations, out_dir, extra_files=None):
    """Applies a list of edit operations in sequence to build one final
    PDF — the real editing-pipeline experience (merge, then number the
    pages, then watermark, all exported together in one pass) rather
    than requiring a separate round-trip download/re-upload between
    each step. Each operation is a dict with a "type" key and whatever
    parameters that type needs:

      {"type": "merge_append", "files": ["key1", "key2"]}
        appends the named files (looked up in extra_files) to the end
        of the current document, in the order given
      {"type": "reorder_pages", "order": "3,1,2,4"}
      {"type": "delete_pages", "pages": "2,4"}
      {"type": "extract_pages", "pages": "1-3,5"}
      {"type": "rotate", "pages": "all", "degrees": 90}
      {"type": "add_page_numbers", "position": "bottom-center",
       "start_at": 1, "fmt": "Page {n} of {total}", "pages": "all"}
      {"type": "add_watermark", "text": "DRAFT", "pages": "all",
       "opacity": 0.3, "angle": 45, "font_size": 60, "color": "808080"}
      {"type": "set_password", "user_password": "...", "owner_password": "..."}
      {"type": "remove_password", "password": "..."}
      {"type": "compress", "image_quality": 60}

    extra_files maps a name referenced by a merge_append operation to
    an actual file path — the additional PDFs being merged in, kept
    separate from pdf_path so the caller doesn't need to pre-merge
    anything before building the operation list. Raises PdfEditError
    (naming which operation, by position, failed) on an unknown
    operation type or invalid parameters — a chain of edits failing
    silently partway through and returning a half-edited file would be
    far worse than stopping with a clear error."""
    if not operations:
        raise PdfEditError("No edit operations were specified.")
    extra_files = extra_files or {}

    # set_password is deferred to the end of the chain regardless of
    # where the caller placed it — confirmed directly that queuing it
    # before any other operation (compress, watermark, anything) fails
    # with an encrypted-file error, since every other operation needs
    # to read the PDF's actual content. The frontend's tool grid lets
    # someone tap "Add password" and "Compress" in either order, and
    # there's exactly one order that ever makes sense regardless of
    # which was tapped first — so the system enforces it rather than
    # relying on the user to have gotten the sequence right themselves.
    # remove_password is deliberately untouched: it has to run first,
    # not last, to unlock the file for whatever follows it.
    password_ops = [op for op in operations if op.get("type") == "set_password"]
    other_ops = [op for op in operations if op.get("type") != "set_password"]
    operations = other_ops + password_ops

    current_path = pdf_path
    os.makedirs(out_dir, exist_ok=True)
    for step_num, op in enumerate(operations, 1):
        op_type = op.get("type")
        try:
            if op_type == "merge_append":
                file_keys = op.get("files") or []
                if not file_keys:
                    raise PdfEditError("merge_append needs at least one file to append.")
                paths = [current_path]
                for key in file_keys:
                    if key not in extra_files:
                        raise PdfEditError(f"merge_append referenced '{key}', which wasn't provided.")
                    paths.append(extra_files[key])
                current_path = pdf_merge(paths, out_dir, filename=f"step{step_num}.pdf")
            elif op_type == "reorder_pages":
                current_path = pdf_reorder_pages(current_path, out_dir, op["order"], filename=f"step{step_num}.pdf")
            elif op_type == "delete_pages":
                current_path = pdf_delete_pages(current_path, out_dir, op["pages"], filename=f"step{step_num}.pdf")
            elif op_type == "extract_pages":
                current_path = pdf_extract_pages(current_path, out_dir, op["pages"], filename=f"step{step_num}.pdf")
            elif op_type == "rotate":
                current_path = pdf_rotate_pages(
                    current_path, out_dir, op.get("pages", "all"), op["degrees"], filename=f"step{step_num}.pdf"
                )
            elif op_type == "add_page_numbers":
                current_path = pdf_add_page_numbers(
                    current_path, out_dir,
                    position=op.get("position", "bottom-center"),
                    start_at=op.get("start_at", 1),
                    fmt=op.get("fmt", "{n}"),
                    pages_spec=op.get("pages", "all"),
                    filename=f"step{step_num}.pdf",
                )
            elif op_type == "add_watermark":
                if "text" not in op:
                    raise PdfEditError("add_watermark needs 'text'.")
                current_path = pdf_add_watermark(
                    current_path, out_dir, text=op["text"],
                    pages_spec=op.get("pages", "all"),
                    opacity=op.get("opacity", 0.3),
                    angle=op.get("angle", 45),
                    font_size=op.get("font_size", 60),
                    color=op.get("color", "808080"),
                    filename=f"step{step_num}.pdf",
                )
            elif op_type == "set_password":
                if "user_password" not in op:
                    raise PdfEditError("set_password needs 'user_password'.")
                current_path = pdf_set_password(
                    current_path, out_dir, op["user_password"], op.get("owner_password"),
                    filename=f"step{step_num}.pdf",
                )
            elif op_type == "remove_password":
                if "password" not in op:
                    raise PdfEditError("remove_password needs 'password'.")
                current_path = pdf_remove_password(current_path, out_dir, op["password"], filename=f"step{step_num}.pdf")
            elif op_type == "compress":
                current_path = pdf_compress(
                    current_path, out_dir, op.get("image_quality", 60), filename=f"step{step_num}.pdf"
                )
            else:
                raise PdfEditError(f"Unknown edit operation '{op_type}'.")
        except KeyError as e:
            raise PdfEditError(f"Step {step_num} ('{op_type}') is missing required field {e}.")
        except PdfEditError as e:
            raise PdfEditError(f"Step {step_num} ('{op_type}'): {e}")
    final_path = os.path.join(out_dir, "edited_final.pdf")
    if current_path != final_path:
        with open(current_path, "rb") as src, open(final_path, "wb") as dst:
            dst.write(src.read())
    return final_path




