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


PASSWORD = "correct horse"


def visitor():
    from app import server
    return TestClient(server.app, headers={"Origin": "http://testserver"})


def person(client, name, role):
    """Add a person, sign in, and choose an own password."""
    email = f"{name.lower()}@example.com"
    assert client.post("/api/users", json={"name": name, "email": email, "role": role, "password": "first-password"}).status_code == 200
    c = visitor()
    assert c.post("/api/login", json={"email": email, "password": "first-password"}).status_code == 200
    assert c.get("/api/state").status_code == 403  # not before the own password
    assert c.post("/api/password", json={"old": "first-password", "new": PASSWORD}).status_code == 200
    return c


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HR_LOGIN", "on")
    monkeypatch.setenv("HR_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("HR_COMPANY", str(tmp_path / "none.json"))
    monkeypatch.setenv("HR_MODEL", str(tmp_path / "none"))
    monkeypatch.delenv("HR_INBOX", raising=False)
    from app import login, model, server
    importlib.reload(rules), importlib.reload(model), importlib.reload(login), importlib.reload(server)
    assert login.COST == 2**15
    monkeypatch.setattr(login, "COST", 2**4)  # only to make the tests fast
    samples.make(tmp_path / "cv")
    c = visitor()
    assert c.post("/api/setup", json={"code": server.setup_code, "name": "Nina", "email": "nina@example.com", "password": PASSWORD}).status_code == 200
    c.put("/api/company", json=COMPANY)
    c.job = c.post("/api/jobs", data={"text": samples.JOB}).json()["id"]
    c.cv, c.inbox = tmp_path / "cv", server.INBOX
    c.people = lambda: {p["name"]: p for p in c.get(f"/api/jobs/{c.job}").json()["people"]}
    files = [("files", (f.name, f.read_bytes())) for f in sorted(c.cv.iterdir())]
    assert c.post(f"/api/jobs/{c.job}/resumes", files=files).json()["added"] == 9
    return c


def test_every_sample_lands_in_the_expected_group(client):
    assert {n: p["tier"] for n, p in client.people().items()} == {
        "Tan Wei Ling": "good", "Aisyah Rahman": "good", "李明": "maybe", "Marcus Lee": "good",
        "Priya Nair": "no", "Jason Goh": "no", "Nur Hidayah": "few", "Budi Santoso": "no", "scan0001.pdf": "unread"}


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
    assert got == {"title": "Sales Ops Executive", "criteria": [{"group": "must", "text": "2 to 5 years"}, {"group": "must", "text": "Excel"}, {"group": "must", "text": "procurement"}, {"group": "nice", "text": "Mandarin"}], "unused": [],
                   "place": "Singapore", "department": "Operations"}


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
    from app import server
    assert len(list((server.DATA / "files").iterdir())) == 9  # the content is gone too


def test_excel_has_everyone_and_no_formulas(client):
    client.post(f"/api/jobs/{client.job}/resumes", files=[("files", ("=1+1.txt", work("Buyer Jan 2020 - Present", "- x" * 40).replace("Ann Lee", "=HYPERLINK(1) Lee").encode()))])
    sheet = load_workbook(io.BytesIO(client.get(f"/api/jobs/{client.job}/excel").content)).active
    assert sheet.max_row == 11 and all(c.data_type != "f" for row in sheet.iter_rows() for c in row)


def test_other_sites_cannot_change_anything(client):
    path = f"/api/jobs/{client.job}/filled"
    assert client.post(path, json={"filled": True}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert TestClient(client.app, cookies=client.cookies).post(path, json={"filled": True}).status_code == 403  # no origin at all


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


def test_nothing_opens_without_sign_in(client):
    from app import server
    stranger = visitor()
    checked = 0
    for route in server.app.routes:
        path = route.path.replace("{job_id}", "1").replace("{resume_id}", "1").replace("{user_id}", "1")
        if path.startswith("/api/") and path not in server.NO_LOGIN:
            for method in route.methods - {"HEAD"}:
                assert stranger.request(method, path).status_code == 401, path
                checked += 1
    assert checked >= 18
    assert stranger.get("/api/me").json() == {"user": None, "first": False}


def test_first_account_needs_the_code_and_works_once(client):
    from app import server
    again = {"name": "Eve", "email": "eve@example.com", "password": PASSWORD}
    assert "not correct" in visitor().post("/api/setup", json={**again, "code": "x"}).json()["detail"]
    assert "already exists" in visitor().post("/api/setup", json={**again, "code": server.setup_code}).json()["detail"]


def test_passwords(client):
    v = visitor()
    wrong = lambda email: v.post("/api/login", json={"email": email, "password": "wrong password"}).json()["detail"]
    assert wrong("nina@example.com") == wrong("nobody@example.com")  # does not show which accounts exist
    for _ in range(8):
        wrong("nina@example.com")
    assert "wait" in v.post("/api/login", json={"email": "NINA@example.com", "password": PASSWORD}).json()["detail"]
    from app import server
    with server.closing(server.db()) as con:
        assert PASSWORD not in str([tuple(r) for r in con.execute("SELECT * FROM users")])
        assert client.cookies["desk"] not in str([tuple(r) for r in con.execute("SELECT * FROM sessions")])
    assert "10 characters" in client.post("/api/password", json={"old": PASSWORD, "new": "short"}).json()["detail"]
    old = client.cookies["desk"]
    client.post("/api/password", json={"old": PASSWORD, "new": "another good one"})
    assert TestClient(client.app, cookies={"desk": old}).get("/api/state").status_code == 401  # old sessions end
    client.post("/api/logout")
    assert client.get("/api/state").status_code == 401


def test_jobs_are_shared_and_results_are_private(client):
    omar = person(client, "Omar", "hr")
    job = omar.get(f"/api/jobs/{client.job}").json()
    assert job["people"] == [] and job["job"]["creator_name"] == "Nina" and "nina@example.com" not in str(job)
    theirs = client.people()["Marcus Lee"]["id"]
    assert omar.get(f"/api/resumes/{theirs}/file").status_code == 404
    assert omar.delete(f"/api/resumes/{theirs}").status_code == 404
    assert omar.post(f"/api/resumes/{theirs}/confirm", json={"key": "U4", "value": True}).status_code == 404
    assert omar.post(f"/api/resumes/{theirs}/decide", json={"decision": "shortlist"}).status_code == 404
    assert omar.get("/api/users").status_code == 403
    # the same file is a separate resume for each person
    data = (client.cv / "Marcus Lee.pdf").read_bytes()
    assert omar.post(f"/api/jobs/{client.job}/resumes", files=[("files", ("Marcus Lee.pdf", data))]).json()["added"] == 1
    assert len(omar.get(f"/api/jobs/{client.job}").json()["people"]) == 1 and len(client.people()) == 9
    # HR teaches the app for everybody
    status = lambda c: next(x["status"] for p in c.get(f"/api/jobs/{client.job}").json()["people"] if p["name"] == "Marcus Lee" for x in p["checks"] if x["label"] == "Telecom")
    client.post("/api/words", json={"label": "Telecom", "word": "Fabrikam"})
    assert (status(client), status(omar)) == ("yes", "yes")
    # a quick reply is a try-out: only Omar sees it, until he shares it
    omar.post(f"/api/jobs/{client.job}/ask", json={"text": "add SAP"})
    needs = lambda c: [x["text"] for x in c.get(f"/api/jobs/{client.job}").json()["job"]["criteria"]]
    assert "SAP" in needs(omar) and "SAP" not in needs(client)
    omar.post(f"/api/jobs/{client.job}/rules", json={})
    assert "SAP" in needs(client) and omar.get(f"/api/jobs/{client.job}").json()["job"]["changes"] == []


def decide(c, name, what):
    return c.post(f"/api/resumes/{c.people()[name]['id']}/decide", json={"decision": what})


def test_hr_decides_and_the_app_keeps_count(client):
    state = lambda: client.get("/api/state").json()
    assert state()["jobs"][0]["waiting"] == 9 and state()["week"] == {"reviewed": 0, "differed": 0}
    decide(client, "Tan Wei Ling", "shortlist"), decide(client, "Marcus Lee", "ask")
    assert state()["jobs"][0]["waiting"] == 7 and state()["week"] == {"reviewed": 2, "differed": 0}
    decide(client, "Priya Nair", "shortlist")  # the app said: not a fit
    assert state()["week"] == {"reviewed": 3, "differed": 1}
    decide(client, "Priya Nair", None)
    assert state()["jobs"][0]["waiting"] == 7 and client.people()["Priya Nair"]["decision"] is None
    assert decide(client, "Priya Nair", "hire").status_code == 400


def test_marked_words_teach_a_years_requirement_too(client):
    job = client.get(f"/api/jobs/{client.job}").json()["job"]
    assert {c["label"]: c["teach"] for c in job["criteria"]} == {"Diploma or higher in Business or Supply Chain": "", "2 to 5 years in Procurement or Order management": "Procurement", "Excel": "Excel", "Mandarin": "", "Telecom": "Telecom"}
    years = lambda: next(c["status"] for c in client.people()["Nur Hidayah"]["checks"] if c["kind"] == "years")
    assert years() == "missing"
    client.post("/api/words", json={"label": "Procurement", "word": "Bought office items"})
    assert years() == "no"  # the job counts now, and it lasted 8 months


def test_headings_are_marked(client):
    p = client.people()["Marcus Lee"]
    assert [p["text"][s:].split("\n")[0] for s in p["heads"]] == ["Employment History", "Education"]


def test_a_database_without_decisions_still_opens(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setenv("HR_DATA", str(tmp_path))
    con = sqlite3.connect(tmp_path / "desk.db")
    con.execute("CREATE TABLE resumes(id INTEGER PRIMARY KEY, job INTEGER, owner INTEGER, filename TEXT, sha TEXT, received TEXT, text TEXT, starts TEXT, vectors BLOB, shortlist INTEGER DEFAULT 0, removed INTEGER DEFAULT 0)")
    con.execute("INSERT INTO resumes(id, shortlist) VALUES (1, 1), (2, 0)")
    con.commit(), con.close()
    from app import server
    importlib.reload(server)
    with server.closing(server.db()) as con:
        assert [r[0] for r in con.execute("SELECT decision FROM resumes ORDER BY id")] == ["shortlist", None]


def test_viewer_sees_only_the_shortlist_and_changes_nothing(client):
    boss = person(client, "Boss", "viewer")
    assert boss.get(f"/api/jobs/{client.job}").json()["people"] == []  # a good fit does not go there by itself
    people = client.people()
    decide(client, "Marcus Lee", "shortlist")
    seen = boss.get(f"/api/jobs/{client.job}").json()["people"]
    assert [(p["name"], p["sender"]) for p in seen] == [("Marcus Lee", "Nina")]
    assert boss.get(f"/api/resumes/{people['Marcus Lee']['id']}/file").status_code == 200
    assert boss.get(f"/api/resumes/{people['Tan Wei Ling']['id']}/file").status_code == 404
    sheet = load_workbook(io.BytesIO(boss.get(f"/api/jobs/{client.job}/excel").content)).active
    assert sheet.max_row == 2
    assert "HR changes the rules" in boss.post(f"/api/jobs/{client.job}/ask", json={"text": "remove excel"}).json()["reply"]
    assert "Marcus Lee" in boss.post(f"/api/jobs/{client.job}/ask", json={"text": "why 1"}).json()["reply"]
    assert boss.put(f"/api/jobs/{client.job}", json={"title": "x"}).status_code == boss.put(f"/api/jobs/{client.job}/rules", json={"off": ["U1"]}).status_code == 403
    assert boss.put("/api/company", json=COMPANY).status_code == 403
    assert boss.post(f"/api/jobs/{client.job}/filled", json={"filled": True}).status_code == 403
    decide(client, "Marcus Lee", "no")
    assert boss.get(f"/api/jobs/{client.job}").json()["people"] == []


def count(c, job_id, positions, hired):
    job = c.get(f"/api/jobs/{job_id}").json()["job"]
    return c.put(f"/api/jobs/{job_id}", json={"title": job["title"], "criteria": job["criteria"], "off": job["off"], "positions": positions, "hired": hired})


def test_management_follows_the_open_positions(client):
    boss, omar = person(client, "Boss", "viewer"), person(client, "Omar", "hr")
    omar.post("/api/jobs", data={"text": "Clerk, must have Excel", "positions": 2})
    assert count(client, client.job, 3, 1).status_code == 200
    assert count(client, client.job, 2, 3).status_code == 400 and count(client, client.job, 0, 0).status_code == 400
    decide(client, "Tan Wei Ling", "shortlist")
    jobs = {j["title"]: (j["positions"], j["hired"], j["received"], j["listed"], j["days"], j["creator_name"]) for j in boss.get("/api/state").json()["jobs"]}
    assert jobs == {"Clerk": (2, 0, 0, 0, 0, "Omar"), "Sales Operations Executive": (3, 1, 9, 1, 0, "Nina")}
    assert "example.com" not in str(boss.get("/api/state").json()["jobs"])
    sheet = load_workbook(io.BytesIO(boss.get("/api/positions/excel").content)).active
    assert [c.value for c in sheet[3]][:7] == ["Sales Operations Executive", "Operations", "Singapore", 2, 1, 3, "Open"]


def test_a_job_goes_to_the_archive_and_nobody_can_delete_it(client):
    omar, boss = person(client, "Omar", "hr"), person(client, "Boss", "viewer")
    decide(client, "Tan Wei Ling", "shortlist")
    path = f"/api/jobs/{client.job}"
    assert client.delete(path).status_code == 405 and omar.delete(path).status_code == 405
    assert "1 position is still open" in omar.post(path + "/filled", json={"filled": True}).json()["detail"]
    count(omar, client.job, 1, 1)
    assert omar.post(path + "/filled", json={"filled": True}).status_code == 200
    job = client.get(path).json()
    assert job["job"]["filled_by"] == "Omar" and len(job["people"]) == 9  # the results stay
    assert boss.get(path).json()["people"] == []
    assert "archive" in client.post(path + "/ask", json={"text": "add SAP"}).json()["detail"]
    assert "archive" in client.put(path, json={"title": "x", "criteria": [], "off": [], "positions": 1, "hired": 0}).json()["detail"]
    assert "archive" in client.post(path + "/resumes", files=[("files", ("a.txt", b"x"))]).json()["detail"]
    client.post(path + "/filled", json={"filled": False})
    assert client.post(path + "/ask", json={"text": "add SAP"}).json()["changed"]


def test_remove_a_person(client):
    omar = person(client, "Omar", "hr")
    job = omar.post("/api/jobs", data={"text": "Clerk, must have Excel"}).json()["id"]
    omar.post(f"/api/jobs/{job}/resumes", files=[("files", ("a.txt", work("Clerk Jan 2020 - Present", "- Excel " * 20).encode()))])
    users = {u["name"]: u["id"] for u in client.get("/api/users").json()}
    assert "own account" in client.delete(f"/api/users/{users['Nina']}").json()["detail"]
    client.delete(f"/api/users/{users['Omar']}")
    assert omar.get("/api/state").status_code == 401
    assert job in [j["id"] for j in client.get("/api/state").json()["jobs"]]  # the shared job stays
    from app import server
    assert len(list((server.DATA / "files").iterdir())) == 9  # the private resume is gone


PASTED = """Full job description
Data Center Engineer
We are a network company in Singapore.
Requirements
Degree in Engineering preferred
At least 3 years of experience in data center operations
Good Excel and scheduling skills
Project management
CCNA is an advantage
Troubleshooting skills
Preferred qualifications
Mandarin
"""


def test_a_pasted_job_description():
    got = rules.suggest(PASTED)
    groups = {g: {rules.understand(c["text"])["label"] for c in got["criteria"] if c["group"] == g} for g in ("must", "nice")}
    assert got["title"] == "Data Center Engineer"
    assert groups == {"must": {"3+ years in Data center", "Excel", "Scheduling", "Project management", "Troubleshooting"}, "nice": {"Degree or higher in Engineering", "CCNA", "Mandarin"}}


@pytest.mark.parametrize("text,title", [
    ("Job Description\n\nWe look for a person who works hard and likes our team every day.\nRequirements\nExcel", "New job"), ("About the job\nBuyer\nRequirements\nExcel", "Buyer"),
    ("Job Summary:\nPosition: Sales Executive, Singapore\nRequirements\nExcel", "Sales Executive"), ("Buyer | Singapore\nRequirements\nExcel", "Buyer")])
def test_job_title(text, title):
    assert rules.suggest(text)["title"] == title


def test_a_typed_title_wins(client):
    assert client.post("/api/jobs", data={"text": PASTED, "title": " DC Engineer "}).json()["title"] == "DC Engineer"


def test_the_job_description_is_kept(client):
    job = client.post("/api/jobs", data={"text": PASTED}).json()
    path = f"/api/jobs/{job['id']}"
    boss = person(client, "Boss", "viewer")
    assert client.get(path).json()["job"]["description"] == boss.get(path).json()["job"]["description"] == PASTED.strip()
    assert client.post(path + "/copy").json()["description"] == PASTED.strip()
    change = lambda **what: client.put(path, json={"title": "DC", "criteria": [], "off": [], "positions": 1, "hired": 0, **what})
    change()  # a change of something else keeps the text
    assert client.get(path).json()["job"]["description"] == PASTED.strip() and client.get(path).json()["job"]["criteria"] == []
    change(description="Buyer\nRequirements\nExcel\nSAP")
    client.put(path + "/rules", json={"read_again": True})
    job = client.get(path).json()["job"]
    assert job["description"].startswith("Buyer") and [c["label"] for c in job["criteria"]] == ["Excel", "SAP"]
    assert "description" not in client.get("/api/state").json()["jobs"][0]


def test_a_database_without_descriptions_still_opens(client):
    from app import server
    with server.closing(server.db()) as con, con:
        con.execute("ALTER TABLE jobs DROP COLUMN description")
    server.start()
    assert client.get(f"/api/jobs/{client.job}").json()["job"]["description"] == ""


def test_one_word_is_one_need():
    labels = lambda text: [rules.understand(c["text"])["label"] for c in rules.suggest("Buyer\nRequirements\n" + text)["criteria"]]
    assert labels("SAP") == ["SAP"] and labels("ERP systems") == ["ERP"]


def test_a_deleted_resume_comes_back_by_hand_only(client):
    marcus = client.people()["Marcus Lee"]["id"]
    client.delete(f"/api/resumes/{marcus}")
    assert "Marcus Lee" not in client.people()
    with (client.cv / "Marcus Lee.pdf").open("rb") as f:
        assert client.post(f"/api/jobs/{client.job}/resumes", files={"files": ("Marcus Lee.pdf", f)}).json()["added"] == 1
    assert client.people()["Marcus Lee"]["decision"] is None


def test_administrator_sees_what_management_sees(client):
    omar, grace = person(client, "Omar", "hr"), person(client, "Grace", "viewer")
    with (client.cv / "Marcus Lee.pdf").open("rb") as f:
        omar.post(f"/api/jobs/{client.job}/resumes", files={"files": ("Marcus Lee.pdf", f)})
    theirs = omar.get(f"/api/jobs/{client.job}").json()["people"][0]
    omar.post(f"/api/resumes/{theirs['id']}/decide", json={"decision": "shortlist"})
    seen = lambda c, view="": c.get(f"/api/jobs/{client.job}{view}").json()["people"]
    assert [p["sender"] for p in seen(client, "?view=management")] == [p["sender"] for p in seen(grace)] == ["Omar"]
    assert client.get(f"/api/resumes/{theirs['id']}/file").status_code == 200
    # the same file from two HR people is one person
    client.post(f"/api/resumes/{client.people()['Marcus Lee']['id']}/decide", json={"decision": "shortlist"})
    assert [p["sender"] for p in seen(grace)] in (["Nina and Omar"], ["Omar and Nina"])
    assert len(seen(omar, "?view=management")) == 1


def test_people_to_call_are_counted(client):
    client.post(f"/api/resumes/{client.people()['李明']['id']}/decide", json={"decision": "ask"})
    assert client.get("/api/state").json()["jobs"][0]["asking"] == 1


def test_many_pdfs_at_the_same_time(client):
    from concurrent.futures import ThreadPoolExecutor
    files = [client.cv / n for n in ("Marcus Lee.pdf", "Tan Wei Ling.pdf", "Jason Goh.pdf")] * 20
    with ThreadPoolExecutor(8) as pool:
        assert all(len(t) > 200 for t in pool.map(reader.read, files))


def test_a_need_that_only_a_call_can_answer_changes_nothing(client):
    base = [{"group": "must", "text": "Excel"}]
    text = work("Buyer Jan 2020 - Present", "- Excel every day") + "\nEducation\nDiploma in Business\nLanguages\nEnglish"
    a, b = (rules.screen(Resume(text), c, COMPANY, [], {}) for c in (base, base + [{"group": "must", "text": "Willing to travel"}]))
    assert (a["tier"], a["score"]) == (b["tier"], b["score"]) and "travel" in b["checks"][-1]["ask"]
