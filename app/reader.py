"""Turn a resume file into plain text."""
import re
import threading
import unicodedata
from pathlib import Path

import docx
import pypdfium2
from docx.oxml.ns import qn
from docx.table import Table

READABLE = {".pdf", ".docx", ".txt"}
MAX_PAGES = 30
_one_at_a_time = threading.Lock()  # PDFium stops the whole program when two threads use it together


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\ufffe\x02\xad]\r?\n?", "", text)  # pdfium's marks for a word split over two lines
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _docx(path: Path) -> str:
    document = docx.Document(str(path))
    out = [p.text for p in document.sections[0].header.paragraphs]
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = []
                for cell in row.cells:  # merged cells repeat
                    if cell.text.strip() and cell.text not in cells:
                        cells.append(cell.text)
                out.append(" | ".join(cells) if all("\n" not in c for c in cells) else "\n".join(cells))
        else:
            out.append(block.text)
    for box in document.element.body.iter(qn("w:txbxContent")):
        # Word stores a second copy of each box for old versions, in "Fallback"
        if not any(parent.tag.endswith("}Fallback") and parent.getprevious() is not None for parent in box.iterancestors()):
            out += ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in box.iter(qn("w:p"))]
    return "\n".join(out)


def _columns(page) -> str | None:
    """The text of a page with two columns, one column after the other. None for a normal page."""
    pieces = [page.get_rect(i) for i in range(page.count_rects())]
    if len(pieces) < 12:
        return None
    left_edge, right_edge = min(p[0] for p in pieces), max(p[2] for p in pieces)
    best = None
    for percent in range(20, 71, 2):
        x = left_edge + (right_edge - left_edge) * percent / 100
        sides = [p for p in pieces if p[2] < x], [p for p in pieces if p[0] > x]
        across = len(pieces) - len(sides[0]) - len(sides[1])
        if across <= len(pieces) * .15 and (best is None or across < best[0]):
            best = across, x, sides
    if not best:
        return None
    _, x, (left, right) = best
    area = lambda side: sum(p[2] - p[0] for p in side)
    # Dates at the right margin are not a column: they are short, and a real column has much more text.
    if min(area(left), area(right)) < .2 * area(pieces) or min(len(left), len(right)) < 5:
        return None
    text = lambda some: "\n".join(page.get_text_bounded(*p) for p in sorted(some, key=lambda p: (-round(p[3]), p[0])))
    return "\n".join([text([p for p in pieces if p not in left and p not in right]), text(left), text(right)])


def _pdf(path: Path) -> str:
    with _one_at_a_time:
        pdf = pypdfium2.PdfDocument(str(path))
        try:
            pages = [pdf[i].get_textpage() for i in range(min(len(pdf), MAX_PAGES))]
            return "\n".join(_columns(p) or p.get_text_range() for p in pages)
        finally:
            pdf.close()


def read(path: Path) -> str:
    """Return the text, or "" when the file holds no readable text (a scan, or a damaged file)."""
    try:
        kind = path.suffix.lower()
        raw = _pdf(path) if kind == ".pdf" else _docx(path) if kind == ".docx" else path.read_text("utf-8", "replace")
    except Exception:  # any damaged file must show up as "could not read", never stop the batch
        return ""
    text = clean(raw)
    return text if len(text) >= 80 else ""
