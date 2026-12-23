"""Make invented resumes and one job, for a demo and for the tests. No real person.   python samples.py <folder>"""
import sys
from pathlib import Path

import docx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

JOB = """Sales Operations Executive
Location: Singapore
Responsibilities
- Process quotations and purchase orders
- Work with vendors in the region
Requirements
- Diploma or Degree in Business or Supply Chain
- 2 to 5 years of experience in procurement or order management
- Strong Excel skills
Nice to have
- Mandarin
- Experience in the telecom industry
"""

RESUMES = {
"Tan Wei Ling.pdf": """TAN WEI LING
Singapore | +65 9000 0001 | weiling@example.com

PROFESSIONAL SUMMARY
Operations executive with a telecom distributor.

WORK EXPERIENCE
Purchasing Executive, Northwind Telecom Pte Ltd
Mar 2023 - Present
- Raised 120 purchase orders a month and negotiated prices with 35 suppliers
- Cut delivery delays by 18% with a new checklist and SOP
- Built Excel reports with pivot tables for the monthly management report
Procurement Assistant, Harbour Supplies
Jan 2022 - Feb 2023
- Prepared documents for vendor sourcing and checked invoices

EDUCATION
Bachelor of Business (Supply Chain), Example University, 2021

SKILLS
Microsoft Excel, SAP

LANGUAGES
English (fluent), Mandarin (native)
""",
"Aisyah_Rahman_CV.docx": """Aisyah Rahman
Petaling Jaya, Selangor, Malaysia
aisyah@example.com | +60 12 000 0002

Experience
Order Administration Officer, Contoso Networks Sdn Bhd    06/2022 - Present
- Processed sales orders and RMA for 60 customers
- Wrote the order processing procedure for the team
- Tracked stock in Excel
Education
Diploma in Business Administration, Example Polytechnic, 2022
Languages
English and Malay, spoken and written
""",
"李明 简历.docx": """李明
现居：深圳
电话：+86 130 0000 0003

工作经历
2021年3月 - 至今  示例通信有限公司  采购专员
- 负责光传输设备采购，管理25家供应商
- 编写采购流程文档，成本降低12%
- 使用 Excel 制作采购报告

教育背景
本科，供应链管理，示例大学，2020

语言能力
普通话（母语），英语（流利，CET-6）
""",
"Marcus Lee.pdf": """Marcus Lee
Singapore

Employment History
Buyer
Fabrikam Components
Aug 2021 to Present
- Bought parts from 14 suppliers and kept the purchase records
- Reported spending each month in Excel
Education
Diploma in Logistics, Example Polytechnic
""",
"Priya Nair.pdf": """Priya Nair
Mumbai, India | Open to relocate to Singapore
+91 90000 00005

Work Experience
Procurement Executive, Adventure Works
Jan 2022 - Present
- Managed procurement for 40 vendors and saved 15%
- Wrote process documents and audit reports in Excel
Education
Bachelor of Commerce, Example College
Languages
English (fluent)
""",
"Jason Goh.pdf": """Jason Goh
Singapore

Experience
Barista, Example Coffee
Jan 2023 - Present
- Served customers and trained new staff
Education
GCE O Levels, Example Secondary School, 2019
Skills
I have no experience in procurement but I am keen to learn Excel
Languages: English, basic Mandarin
""",
"Nur Hidayah.docx": """Nur Hidayah
Address: Johor Bahru, Malaysia

Working Experience
Admin Assistant, Example Foods
Jan 2024 - Aug 2024
- Handled office filing and phone calls
Clerk, Example Trading
Feb 2023 - Sep 2023
- Bought office items from overseas suppliers and negotiated prices with them
Receptionist, Example Clinic
Jan 2020 - Jun 2020
- Front desk
Education
Diploma in Office Management, 2019
Languages
English, Malay
""",
"Budi Santoso.docx": """Budi Santoso
Jakarta, Indonesia

Pengalaman Kerja
Staf pembelian di perusahaan contoh dari 2020 - 2024
- Bertanggung jawab untuk pembelian barang dan kontrak dengan pemasok
- Membuat laporan bulanan untuk manajer dan tim yang ada di kantor pusat
Pendidikan
Sarjana Ekonomi di Universitas Contoh
""",
}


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
