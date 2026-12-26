"""Make the invented resumes of app/examples.json as PDF and Word files, for a demo and for the tests. No real person.   python samples.py <folder>"""
import json
import sys
from pathlib import Path

import docx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

EXAMPLES = json.loads((Path(__file__).parent / "app" / "examples.json").read_text("utf-8"))
JOB: str = EXAMPLES["jobs"][0]["text"]
RESUMES: dict[str, str] = EXAMPLES["jobs"][0]["resumes"]


def make(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in RESUMES.items():
        if name.endswith(".docx"):
            d = docx.Document()
            for line in text.strip().split("\n"):
                d.add_paragraph(line)
            d.save(str(folder / name))
        else:
            c = canvas.Canvas(str(folder / name), pagesize=A4, invariant=1)
            y = 800
            for line in text.strip().split("\n"):
                c.setFont("Helvetica-Bold" if line and (line.isupper() or y == 800) else "Helvetica", 10.5)
                c.drawString(50, y, line)
                y -= 16
            c.save()
    c = canvas.Canvas(str(folder / "scan0001.pdf"), pagesize=A4, invariant=1)  # a page with no text, like a scan
    c.rect(60, 60, 400, 600, fill=1)
    c.save()


if __name__ == "__main__":
    make(Path(sys.argv[1]))
