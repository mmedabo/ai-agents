import importlib
import io
import shutil

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import samples
from app import reader, rules
from app.resume import Resume, months

COMPANY = {"places": ["Singapore", "Malaysia", "Indonesia", "China"], "written_in": ["English", "Chinese"], "education": 2, "speaks": ["English"]}


def one(text, criterion, vectors=None):
    result = rules.screen(Resume(text), [{"group": "must", "text": criterion}], COMPANY, [], {}, vectors)
    return result["checks"][-1]


def work(*lines):
    return "Ann Lee\nSingapore\nWork Experience\n" + "\n".join(lines)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HR_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("HR_COMPANY", str(tmp_path / "none.json"))
    monkeypatch.setenv("HR_MODEL", str(tmp_path / "none"))
    monkeypatch.delenv("HR_INBOX", raising=False)
    from app import model, server
    importlib.reload(rules), importlib.reload(model), importlib.reload(server)
    samples.make(tmp_path / "cv")
    c = TestClient(server.app)
    c.put("/api/company", json=COMPANY)
    c.job = c.post("/api/jobs", data={"text": samples.JOB}).json()["id"]
    c.cv, c.inbox = tmp_path / "cv", server.INBOX
    c.people = lambda: {p["name"]: p for p in c.get(f"/api/jobs/{c.job}").json()["people"]}
    files = [("files", (f.name, f.read_bytes())) for f in sorted(c.cv.iterdir())]
    assert c.post(f"/api/jobs/{c.job}/resumes", files=files).json()["added"] == 9
    return c


def test_every_sample_lands_in_the_expected_group(client):
    assert {n: p["tier"] for n, p in client.people().items()} == {
        "Tan Wei Ling": "good", "Aisyah Rahman": "maybe", "李明": "maybe", "Marcus Lee": "maybe",
        "Priya Nair": "no", "Jason Goh": "no", "Nur Hidayah": "no", "Budi Santoso": "no", "scan0001.pdf": "unread"}


def test_every_quote_is_really_in_the_resume(client):
    for p in client.people().values():
        for c in p["checks"]:
            if c["start"] is not None:
                assert c["quote"] and c["quote"].split(" · ")[0] in p["text"]


def test_same_input_gives_same_result(client):
    assert client.people() == client.people()


@pytest.mark.parametrize("line,status", [
    ("- Managed procurement for 4 sites", "yes"), ("- Vendor sourcing for cables", "yes"), ("- Sourcing of new talent", "partly"),
    ("- No experience in procurement", "no"), ("- Not familiar with sales or procurement", "no"), ("- Keen to learn procurement", "missing"),
    ("- Basic procurement", "partly"), ("- Worked without supervision. Handled procurement", "yes"), ("- Sold shoes", "missing")])
def test_skill_wording(line, status):
    assert one(work("Officer Jan 2020 - Present", line), "procurement")["status"] == status


def test_excel_is_the_program_not_the_verb():
    assert one(work("Clerk Jan 2020 - Present", "- I excel in teamwork", "- Excel at sales"), "excel")["status"] == "missing"


def test_advanced_excel_needs_proof_of_the_level():
    text = "Advanced Excel (pivot tables, formulas)"
    assert one(work("Clerk Jan 2020 - Present", "- Tracked stock in Excel"), text)["status"] == "partly"
    assert one(work("Clerk Jan 2020 - Present", "- Tracked stock in Excel", "- Built pivot tables"), text)["status"] == "yes"
    assert one(work("Clerk Jan 2020 - Present", "- Tracked stock in Excel"), "advanced excel")["status"] == "partly"


def test_brackets_stay_together():
    assert rules.split_requirements("Excel (pivot tables, formulas), SAP") == ["Excel (pivot tables, formulas)", "SAP"]


def test_race_or_nationality_is_not_a_language_or_location():
    r = Resume("Ann Lee\nNationality: Indian\nRace: Chinese\nPlace of birth: Mumbai, India\nSkills\nSAP")
    assert r.speaks("Mandarin")[0] == "none" and r.places()[0] == []


def test_private_details_do_not_change_the_result():
    base = work("Buyer Jan 2020 - Present", "- Procurement of parts in Excel")
    extra = base.replace("Singapore\n", "Singapore\nAge: 58\nGender: Female\nMarital status: Married\nReligion: None\nNationality: Indian\n")
    result = lambda t: (lambda x: (x["tier"], x["score"], x["verdict"]))(rules.screen(Resume(t), [{"group": "must", "text": "procurement"}], COMPANY, [], {}))
    assert result(base) == result(extra)


def test_employer_location_is_not_home():
    assert Resume("Ann Lee\nExperience\nBuyer, Acme, Mumbai, India\nJan 2020 - Jan 2022").places()[0] == []


def test_overlapping_jobs_count_once():
    r = Resume(work("Buyer Jan 2020 - Dec 2021", "- x", "Tutor Jan 2021 - Dec 2021", "- y"))
    assert len(r.jobs) == 2 and months(r.jobs) == 24


@pytest.mark.parametrize("dates,total", [("01/2020 - 12/2020", 12), ("2018 - 2020", 24), ("2020年1月 - 2020年6月", 6), ("Jan'20 to Jun'20", 6), ("2020.01 – 2020.12", 12)])
def test_date_formats(dates, total):
    assert months(Resume(work("Buyer " + dates)).jobs) == total


@pytest.mark.parametrize("line,status", [
    ("High School Diploma", "no"), ("Bachelor of Science, expected 2027", "partly"), ("Diploma in Business", "yes"), ("MBA, Example University", "yes"), ("Scrum Master certificate", "missing")])
def test_education(line, status):
    checks = rules.screen(Resume("Ann Lee\nSingapore\nEducation\n" + line), [], COMPANY, [], {})["checks"]
    assert next(c for c in checks if c["id"] == "U3")["status"] == status


@pytest.mark.parametrize("text,kind,label", [
    ("2 to 5 years", "years", "2 to 5 years of work"), ("1-3y", "years", "1 to 3 years of work"), ("at least 3 years in purchasing", "years", "3+ years in Procurement"),
    ("3+ years' experience in sales or marketing", "years", "3+ years in Sales or Marketing"), ("fluent Mandarin", "language", "Mandarin"), ("Degree in Accounting", "education", "Degree or higher in Accounting"),
    ("SAP or Oracle", "skill", "SAP or Oracle"), ("purchasing", "skill", "Procurement"), ("forklift licence", "skill", "Forklift licence"),
    ("Advanced Excel (pivot tables, formulas)", "skill", "Excel (pivot tables, formulas)"), ("Mandarin Chinese (for China suppliers)", "language", "Mandarin"),
    ("Procurement / Vendor Sourcing experience", "skill", "Procurement"), ("Experience with CRM systems", "skill", "CRM"), ("Good negotiation skills", "skill", "Negotiation"),
    ("2–5 years in Sales Ops / Order Admin", "years", "2 to 5 years in Sales operations or Order management")])
def test_understand(text, kind, label):
    got = rules.understand(text)
    assert (got["kind"], got["label"]) == (kind, label)


def test_one_line_job():
    got = rules.suggest("Sales Ops Executive, Singapore, 2 to 5 years, Must-Have Excel and procurement, Nice-to-Have Mandarin, Top 5")
    assert got == {"title": "Sales Ops Executive", "criteria": [{"group": "must", "text": "2 to 5 years"}, {"group": "must", "text": "Excel"}, {"group": "must", "text": "procurement"}, {"group": "nice", "text": "Mandarin"}]}


def test_message_box(client):
    ask = lambda t: client.post(f"/api/jobs/{client.job}/ask", json={"text": t}).json()
    criteria = lambda: [(c["group"], c["text"]) for c in client.get(f"/api/jobs/{client.job}").json()["job"]["criteria"]]
    before = criteria()
    assert "Priya" in ask("why Priya")["reply"] and ask("why 1")["open"]
    assert len(ask("2")["compare"]) == 2 and len(ask("compare 1 and 3")["compare"]) == 2 and len(ask("1 vs 2")["compare"]) == 2
    assert len(ask("1")["show"]) == 3 and len(ask("top 2")["show"]) == 2
    assert ask("excel")["download"]
    assert criteria() == before
    ask("+ SAP"); assert ("must", "SAP") in criteria()
    ask("add SAP as nice to have"); assert ("nice", "SAP") in criteria() and ("must", "SAP") not in criteria()
    ask("R2 = 1 to 3y"); assert criteria()[1] == ("must", "1 to 3y")
    ask("remove sap"); assert ("nice", "SAP") not in criteria()
    ask("off U1"); assert client.people()["Priya Nair"]["tier"] != "no"
    assert "did not understand" in ask("purple monkeys")["reply"]


def test_hr_answer_replaces_not_stated_and_can_be_undone(client):
    p = client.people()["Marcus Lee"]
    assert next(c for c in p["checks"] if c["key"] == "U4")["status"] == "missing"
    client.post(f"/api/resumes/{p['id']}/confirm", json={"key": "U4", "value": True})
    assert next(c for c in client.people()["Marcus Lee"]["checks"] if c["key"] == "U4")["status"] == "yes"
    client.post(f"/api/resumes/{p['id']}/confirm", json={"key": "U4", "value": None})
    assert client.people()["Marcus Lee"] == p


def test_hr_can_teach_a_word_and_take_it_back(client):
    status = lambda: next(c for c in client.people()["Marcus Lee"]["checks"] if c["label"] == "Telecom")["status"]
    assert status() == "missing"
    client.post("/api/words", json={"label": "Telecom", "word": "Fabrikam"})
    assert status() == "yes"
    client.post("/api/words", json={"label": "Telecom", "word": "Fabrikam", "forget": True})
    assert status() == "missing"


def test_folder_and_delete(client):
    folder = client.inbox / "Sales Operations Executive"
    shutil.copy(client.cv / "Marcus Lee.pdf", folder)  # same file as an upload: not added twice
    (folder / "new.txt").write_text(work("Buyer Jan 2020 - Present", "- Procurement for a hotel, with weekly Excel reports"))
    assert len(client.people()) == 10
    client.delete(f"/api/resumes/{client.people()['Ann Lee']['id']}")
    assert "Ann Lee" not in client.people()  # the folder scan does not bring it back
    client.delete(f"/api/jobs/{client.job}")
    from app import server
    assert not list((server.DATA / "files").iterdir())


def test_excel_has_everyone_and_no_formulas(client):
    client.post(f"/api/jobs/{client.job}/resumes", files=[("files", ("=1+1.txt", work("Buyer Jan 2020 - Present", "- x" * 40).replace("Ann Lee", "=HYPERLINK(1) Lee").encode()))])
    sheet = load_workbook(io.BytesIO(client.get(f"/api/jobs/{client.job}/excel").content)).active
    assert sheet.max_row == 11 and all(c.data_type != "f" for row in sheet.iter_rows() for c in row)


def test_other_sites_cannot_change_anything(client):
    assert client.delete(f"/api/jobs/{client.job}", headers={"Origin": "https://evil.example"}).status_code == 403


def test_damaged_file_does_not_stop_the_batch(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    assert reader.read(tmp_path / "bad.pdf") == ""


def test_difficult_resumes():
    """Cases that a simple word search gets wrong."""
    criteria = [{"group": "must", "text": "Procurement / Vendor Sourcing experience"}, {"group": "must", "text": "Excel"}]
    look = lambda text: (lambda x: ({c["id"]: c["status"] for c in x["checks"]}, x["tier"]))(rules.screen(Resume(text), criteria, COMPANY, [], {}))
    ben, tier = look("Ben Ong\nSingapore\nWork Experience\nShop Assistant, Example Mart\nJan 2022 - Present\n- I excel in teamwork\n"
                     "Other\nI have no experience in procurement or telecom. I am keen to learn Mandarin.\nLanguages: English")
    assert (ben["R1"], ben["R2"], tier) == ("no", "missing", "no")
    dev, tier = look("Dev Kumar\nMumbai, India\nWork Experience\nBuyer, Example Pte Ltd, Singapore\nJan 2022 - Present\n- Excel reports")
    assert (dev["U1"], dev["R1"], tier) == ("no", "yes", "no")
    carol, _ = look("Carol Lim\nNationality: Singaporean\nWork Experience\nBuyer\nJan 2022 - Present\n- Excel reports")
    assert carol["U1"] == "missing"
