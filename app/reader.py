"""Turn a resume file into plain text."""
import re
import unicodedata
from pathlib import Path

import docx
import pypdfium2
from docx.table import Table

READABLE = {".pdf", ".docx", ".txt"}
MAX_PAGES = 30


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
    return "\n".join(out)


def _pdf(path: Path) -> str:
    pdf = pypdfium2.PdfDocument(str(path))
    try:
        return "\n".join(pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), MAX_PAGES)))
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
