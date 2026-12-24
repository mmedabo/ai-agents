"""74 invented resumes for 5 jobs. A person wrote the fair answer for each one before the app read it."""
import json
import re
from pathlib import Path

import pytest

from app import rules
from app.resume import PLACES, Resume

HERE = Path(__file__).parent
JOBS = json.loads((HERE / "cases" / "jobs.json").read_text("utf-8"))
FAR = {"India", "Pakistan", "Bangladesh", "United Kingdom", "United States", "Australia", "United Arab Emirates"}
COMPANY = {"places": [p for p in PLACES if p not in FAR], "written_in": ["English", "Chinese"], "education": 2, "speaks": ["English"]}


def cases():
    for file in sorted((HERE / "cases").glob("cases_*.txt")):
        for block in file.read_text("utf-8").split("=== ")[1:]:
            head, body = block.split("\n---\n", 1)
            first, *facts = head.split("\n")
            name, _, _, best, fair = [x.strip() for x in first.split("|")]
            side = next((f[6:].replace(" / ", "\n") for f in facts if f.startswith("side: ")), "")
            yield name, best, fair.split(","), side + "\n" + re.sub(r"(?m)^##$", "", body).replace(" | ", "\n") if side or "##" in body else body


def result(name, text):
    criteria = [{"group": g, "text": t} for g in ("must", "nice") for t in JOBS[name[0]][g]]
    return rules.screen(Resume(text, name), criteria, COMPANY, [], {})["tier"]


def test_no_suitable_person_is_put_away_and_nobody_is_praised_without_proof():
    got = [(name, best, fair, result(name, text)) for name, best, fair, text in cases()]
    assert len(got) == 74
    low = [g[0] for g in got if g[3] in ("no", "few") and "no" not in g[2]]
    high = [g[0] for g in got if g[3] == "good" and "good" not in g[2]]
    good = [g for g in got if g[1] == "good"]
    assert set(low) <= {"S23", "D21"} and set(high) <= {"S06"}, (low, high)  # known: see the reason in each case. The language model finds D21.
    assert sum(g[3] == "good" for g in good) >= 0.8 * len(good)


@pytest.mark.parametrize("file, title, must, nice", [
    ("1-indeed", "Finance Executive", ["Degree or higher in Accountancy or ACCA qualified", "3+ years of work", "Excel", "Mandarin"], ["SAP"]),
    ("2-linkedin", "Senior Network Engineer (Optical Transport)", ["5+ years in Optical transport", "BGP", "CCNP", "English"], ["Mandarin", "Python", "PMP"]),
    ("3-jobstreet", "Sales Coordinator (Chinese Speaking)", ["Diploma or higher", "2+ years of work", "Malay", "SQL Accounting"], []),
    ("4-paragraph", "Procurement Manager", ["8+ years in Procurement", "Degree or higher in Supply Chain or Business", "SAP", "Excel", "Mandarin"], []),
    ("5-chinese", "海外销售经理", ["Degree or higher", "5+ years in Telecom", "English", "Optical transport"], ["Cantonese"]),
    ("6-short-line", "HR Admin Executive in KL", ["2+ years of work", "Payroll", "Malay", "Mandarin", "Diploma or higher"], []),
    ("7-word-style", "Warehouse & Logistics Assistant", ["1+ years in Warehouse"], []),
    ("8-long-title", "Assistant Vice President, Regional Key Account Management and Strategic Partners", ["10 to 15 years in Account management", "Degree or higher in Business"], []),
    ("9-zh-linkedin-mixed", "技术支持工程师 (Technical Support Engineer)", ["Diploma or higher", "3+ years in Network engineering", "CCNA", "English", "Mandarin"], ["Data center"]),
])
def test_job_descriptions_from_real_places(file, title, must, nice):
    got = rules.suggest((HERE / "jobs" / f"{file}.txt").read_text("utf-8"))
    labels = lambda group: [rules.understand(c["text"])["label"] for c in got["criteria"] if c["group"] == group]
    assert got["title"] == title
    assert set(must) <= set(labels("must")), labels("must")
    assert set(nice) <= set(labels("nice")), labels("nice")
    assert not {"Budgeting", "Medical insurance"} & {*labels("must"), *labels("nice")}


def test_lines_that_are_not_used_are_shown():
    got = rules.suggest((HERE / "jobs" / "7-word-style.txt").read_text("utf-8"))
    assert "Class 3 driving licence" in got["unused"]


@pytest.mark.parametrize("line, name", [
    ("Michelle a/p Subramaniam", "Michelle a/p Subramaniam"), ("KUMAR S/O RAJAN", "Kumar S/O Rajan"), ("Lee Hsien-Wei @ Peter", "Lee Hsien-Wei @ Peter"),
    ("Muhammad Nur Aiman Hakimi Bin Abdul Rahman", "Muhammad Nur Aiman Hakimi Bin Abdul Rahman"), ("RESUME OF TAN AH KOW", "Tan Ah Kow"), ("阿卜杜拉·买买提", "阿卜杜拉·买买提"), ("陳大文", "陳大文")])
def test_names_of_every_group_are_read(line, name):
    assert Resume(f"{line}\nSingapore | +65 9000 0001 | x@example.com\n\nWORK EXPERIENCE\nBuyer Jan 2020 - Present", "FINAL v7.pdf").name == name


def test_traditional_chinese_counts_and_stays_as_written():
    r = Resume("陳大文\n香港\n\n工作經驗\n網絡工程師 2018年3月 - 現在\n負責機房佈線", "x.pdf")
    assert "工作經驗" in r.shown and "工作经验" in r.text and len(r.shown) == len(r.text)
    assert rules.check(r, rules.understand("Data center"), None)["status"] == "yes"
