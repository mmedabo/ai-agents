"""The same invented resume in the layouts that people use. Each one must give the same result."""
import docx
import pytest
from docx.oxml import parse_xml
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app import reader, rules
from app.resume import Resume

SIDE = ["CONTACT", "Singapore", "+65 9000 0009", "lena@example.com", "", "SKILLS", "Excel", "SAP", "", "LANGUAGES", "English (fluent)", "Mandarin (basic)", "", "EDUCATION", "Diploma in Logistics", "Example Polytechnic"]
MAIN = ["LENA KOH", "", "WORK EXPERIENCE", "Purchasing Executive", "Example Networks Pte Ltd", "Mar 2022 - Present", "- Raised purchase orders for 30 suppliers", "- Built Excel pivot tables each month", "", "Store Assistant", "Example Mart", "Jan 2020 - Feb 2022", "- Counted stock each week"]
WORD = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'


def pdf(path, pieces):
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica", 10)
    for x, row, text in pieces:
        (c.drawString if x < 500 else c.drawRightString)(x, 800 - row * 16, text)
    c.save()


def columns(path, line_by_line):
    pieces = [(230, i, t) for i, t in enumerate(MAIN)] + [(40, i, t) for i, t in enumerate(SIDE)]
    pdf(path, sorted(pieces, key=lambda p: (p[1], p[0])) if line_by_line else pieces)


def dates_at_the_right(path):
    rows = [("LENA KOH", ""), ("Singapore | lena@example.com", ""), ("WORK EXPERIENCE", ""), ("Purchasing Executive, Example Networks Pte Ltd", "Mar 2022 - Present"),
            ("- Raised purchase orders for 30 suppliers and checked each delivery", ""), ("- Built Excel pivot tables each month for the management team", ""),
            ("Store Assistant, Example Mart", "Jan 2020 - Feb 2022"), ("- Counted stock each week and reported the numbers to the manager", ""), ("EDUCATION", ""),
            ("Diploma in Logistics, Example Polytechnic", "2018"), ("LANGUAGES", ""), ("English (fluent), Mandarin (basic)", "")]
    pdf(path, [p for i, (a, b) in enumerate(rows) for p in ((40, i, a), (550, i, b))])


def word(path, layout):
    d = docx.Document()
    if layout == "table":
        table = d.add_table(1, 2)
        table.cell(0, 0).text, table.cell(0, 1).text = "\n".join(SIDE), "\n".join(MAIN)
    elif layout == "header":
        d.sections[0].header.paragraphs[0].text = "LENA KOH | Singapore | lena@example.com"
        for line in MAIN[1:] + SIDE[5:]:
            d.add_paragraph(line)
    else:
        for part in (MAIN, SIDE):
            box = "<w:txbxContent>" + "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in part) + "</w:txbxContent>"
            d.add_paragraph()._p.append(parse_xml(f"<w:r {WORD}><mc:AlternateContent><mc:Choice Requires='wps'>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r>"))
    d.save(str(path))


LAYOUTS = {
    "two-columns-line-by-line.pdf": lambda p: columns(p, True), "two-columns.pdf": lambda p: columns(p, False), "dates-right.pdf": dates_at_the_right,
    "table.docx": lambda p: word(p, "table"), "header.docx": lambda p: word(p, "header"), "text-boxes.docx": lambda p: word(p, "boxes")}


@pytest.mark.parametrize("name", LAYOUTS)
def test_layout(tmp_path, name):
    LAYOUTS[name](tmp_path / name)
    text = reader.read(tmp_path / name)
    r = Resume(text, name)
    criteria = [{"group": "must", "text": "3 years in procurement"}, {"group": "must", "text": "Excel"}, {"group": "nice", "text": "Mandarin"}]
    result = rules.screen(r, criteria, rules.COMPANY, [], {})
    assert r.name == "Lena Koh" and len(r.jobs) == 2 and text.count("Purchasing Executive") == 1
    assert {c["id"]: c["status"] for c in result["checks"]} == {"U1": "yes", "U2": "yes", "U3": "yes", "U4": "yes", "R1": "yes", "R2": "yes", "R3": "partly"}
