"""The three profiles without sign-in: an employee, HR and the CEO, and what goes from one to the other."""
import importlib

import pytest
from fastapi.testclient import TestClient

import samples


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for name in ("HR_LOGIN", "HR_HOST", "HR_HTTPS", "HR_INBOX"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HR_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("HR_COMPANY", str(tmp_path / "none.json"))
    monkeypatch.setenv("HR_MODEL", str(tmp_path / "none"))
    from app import model, server
    importlib.reload(model), importlib.reload(server)

    class Desk:
        cv = tmp_path / "cv"

        def __init__(self):
            samples.make(self.cv)
            self.employee, self.hr, self.ceo = (self.sit(p) for p in ("employee", "hr", "ceo"))
            self.job = self.hr.post("/api/jobs", data={"text": samples.JOB, "positions": 2}).json()["id"]

        def sit(self, profile):
            c = TestClient(server.app, base_url="http://localhost", headers={"Origin": "http://localhost"})
            if profile:
                assert c.post("/api/profile", json={"name": profile}).status_code == 200
            return c

        def add(self, who, *names):
            return who.post(f"/api/jobs/{self.job}/resumes", files=[("files", (n, (self.cv / n).read_bytes())) for n in names]).json()

        def page(self, who, job=None):
            return who.get(f"/api/jobs/{job or self.job}").json()

        def people(self, who):
            return {p["name"]: p for p in self.page(who)["people"]}

        def decide(self, who, name, what):
            return who.post(f"/api/resumes/{self.people(who)[name]['id']}/decide", json={"decision": what})

        def needs(self, who):
            return [c["label"] for c in self.page(who)["job"]["criteria"]]
    return Desk()


def test_requests_of_other_people_and_second_requests(desk):
    url = f"/api/jobs/{desk.job}"
    desk.employee.post("/api/requests", json={"job": desk.job, "change": {"place": "Malaysia"}, "note": "We move."})
    desk.employee.post(f"{url}/ask", json={"text": "+ SAP"})
    assert desk.page(desk.employee)["asked"]["changes"] == [{"sign": "=", "text": "Place: Singapore → Malaysia"}]
    desk.employee.post(f"{url}/rules", json={"note": "New system."})
    [waiting] = desk.hr.get("/api/state").json()["requests"]  # both changes, in one request
    assert waiting["note"] == "We move. New system." and [c["text"] for c in waiting["changes"]] == ["Place: Singapore → Malaysia", "Must-have: SAP"]
    desk.hr.post(f"{url}/ask", json={"text": "+ Python"})
    assert desk.page(desk.hr)["job"]["changes"] and desk.page(desk.hr)["asked"] is None  # HR did not ask for it
    desk.ceo.post(f"/api/requests/{waiting['id']}", json={"yes": True})
    assert "SAP" in desk.needs(desk.employee) and desk.page(desk.employee)["job"]["place"] == "Malaysia"


def test_one_click_opens_a_profile(desk):
    visitor = desk.sit(None)
    me = visitor.get("/api/me").json()
    assert me["user"] is None and [p["label"] for p in me["profiles"]] == ["Employee", "HR", "CEO"]
    assert visitor.get("/api/state").status_code == 401
    for profile, role in (("employee", "employee"), ("hr", "admin"), ("ceo", "viewer")):
        visitor.post("/api/profile", json={"name": profile})
        assert visitor.get("/api/state").json()["me"]["role"] == role
    assert visitor.post("/api/profile", json={"name": "root"}).status_code == 400


def test_without_sign_in_only_this_computer_gets_in(desk, monkeypatch):
    from app import server
    outside = TestClient(server.app, base_url="http://desk.example", headers={"Origin": "http://desk.example"})
    assert outside.get("/api/me").status_code == 403 and outside.post("/api/profile", json={"name": "hr"}).status_code == 403
    for name, value in (("HR_HOST", "0.0.0.0"), ("HR_HTTPS", "1"), ("HR_LOGIN", "on")):
        with monkeypatch.context() as m:
            m.setenv(name, value)
            assert importlib.reload(server).OPEN is False
    assert importlib.reload(server).OPEN is True


def test_the_first_account_takes_over_the_desk_of_hr(desk, monkeypatch):
    desk.add(desk.hr, "Marcus Lee.pdf")
    monkeypatch.setenv("HR_LOGIN", "on")
    from app import login, server
    importlib.reload(server)
    monkeypatch.setattr(login, "COST", 2**4)
    c = TestClient(server.app, headers={"Origin": "http://testserver"})
    assert c.get("/api/me").json() == {"user": None, "first": True}
    assert c.post("/api/login", json={"email": "hr@this-computer", "password": ""}).status_code == 400
    assert c.post("/api/setup", json={"code": server.setup_code, "name": "Nina", "email": "nina@example.com", "password": "correct horse"}).status_code == 200
    assert [p["name"] for p in c.get(f"/api/jobs/{desk.job}").json()["people"]] == ["Marcus Lee"] and c.get("/api/me").json()["first"] is False


def test_an_employee_asks_for_a_job_and_one_yes_is_enough(desk):
    asked = desk.employee.post("/api/jobs", data={"title": "Data Center Technician", "text": "Requirements\nDiploma\n2 years in data center", "place": "Malaysia", "note": "Two people leave in March"}).json()
    assert "asked" in asked and len(desk.employee.get("/api/state").json()["jobs"]) == 1  # not a job yet
    waits = desk.hr.get("/api/state").json()["requests"]
    assert waits == desk.ceo.get("/api/state").json()["requests"] and waits[0]["title"] == "Data Center Technician" and waits[0]["note"].startswith("Two people")
    assert {"sign": "=", "text": "Place: Malaysia"} in waits[0]["changes"] and {"sign": "+", "text": "Must-have: 2+ years in Data center"} in waits[0]["changes"]
    assert desk.employee.post(f"/api/requests/{asked['asked']}", json={"yes": True}).status_code == 403  # not to oneself
    assert desk.ceo.post(f"/api/requests/{asked['asked']}", json={"yes": True}).status_code == 200
    assert desk.hr.post(f"/api/requests/{asked['asked']}", json={"yes": False}).status_code == 404  # answered already
    job = desk.employee.get("/api/state").json()["jobs"][0]
    assert (job["title"], job["place"], job["department"]) == ("Data Center Technician", "Malaysia", "Engineering")
    mine = desk.employee.get("/api/state").json()["requests"][0]
    assert (mine["state"], mine["answered_by"]) == ("yes", "CEO")
    desk.employee.delete(f"/api/requests/{mine['id']}")
    assert desk.employee.get("/api/state").json()["requests"] == []


def test_each_person_tries_rules_alone(desk):
    for who in (desk.employee, desk.hr):
        desk.add(who, "Aisyah_Rahman_CV.docx")
    shared = desk.needs(desk.hr)
    desk.employee.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ SAP"})
    page = desk.page(desk.employee)
    assert page["job"]["changes"] == [{"sign": "+", "text": "Must-have: SAP"}] and page["people"][0]["musts"] == 4
    assert desk.needs(desk.hr) == shared and desk.people(desk.hr)["Aisyah Rahman"]["musts"] == 3
    assert desk.employee.put(f"/api/jobs/{desk.job}", json={"title": "Mine"}).status_code == 403
    # ask, get a no, ask again, get a yes
    first = desk.employee.post(f"/api/jobs/{desk.job}/rules", json={"note": "We use SAP"}).json()["asked"]
    desk.hr.post(f"/api/requests/{first}", json={"yes": False, "text": "Too hard to find"})
    assert desk.employee.get("/api/state").json()["requests"][0]["answer"] == "Too hard to find" and "SAP" in desk.needs(desk.employee)
    desk.employee.post(f"/api/jobs/{desk.job}/ask", json={"text": "~ SAP"})
    second = desk.employee.post(f"/api/jobs/{desk.job}/rules", json={}).json()["asked"]
    desk.hr.post(f"/api/requests/{second}", json={"yes": True})
    assert "SAP" in desk.needs(desk.hr) and desk.page(desk.employee)["job"]["changes"] == []  # the try-out became the shared rule
    assert [h["what"] for h in desk.page(desk.hr)["history"]] == ["Yes to Employee: + Nice to have: SAP", "No to Employee: Too hard to find", "New job"]


def test_try_and_go_back(desk):
    shared = desk.needs(desk.hr)
    desk.hr.put(f"/api/jobs/{desk.job}/rules", json={"criteria": [{"group": "must", "text": "Python"}], "off": ["U1"], "trainable": True})
    job = desk.page(desk.hr)["job"]
    assert (job["off"], job["trainable"]) == (["U1"], True) and {"sign": "-", "text": "Company rule: Location"} in job["changes"]
    assert desk.hr.get("/api/state").json()["jobs"][0]["changes"] and not desk.employee.get("/api/state").json()["jobs"][0]["changes"]
    desk.hr.delete(f"/api/jobs/{desk.job}/rules")
    assert desk.needs(desk.hr) == shared and desk.employee.post(f"/api/jobs/{desk.job}/rules", json={}).status_code == 400  # nothing to ask for


def test_a_person_goes_from_the_employee_to_hr_to_the_ceo_and_the_answer_comes_back(desk):
    desk.add(desk.employee, "Marcus Lee.pdf", "Tan Wei Ling.pdf")
    marcus = desk.people(desk.employee)["Marcus Lee"]
    desk.employee.post(f"/api/resumes/{marcus['id']}/confirm", json={"key": "U4", "value": True})  # the employee called him
    desk.decide(desk.employee, "Marcus Lee", "shortlist")
    assert desk.people(desk.employee)["Marcus Lee"]["sent"] == "waiting" and desk.page(desk.ceo)["people"] == []
    at_hr = desk.people(desk.hr)
    assert list(at_hr) == ["Marcus Lee"] and at_hr["Marcus Lee"]["sender"] == "Employee" and at_hr["Marcus Lee"]["decision"] is None
    assert next(c for c in at_hr["Marcus Lee"]["checks"] if c["id"] == "U4")["confirmed"] is True
    assert desk.employee.get(f"/api/resumes/{at_hr['Marcus Lee']['id']}/file").status_code == 404  # the copy belongs to HR
    desk.decide(desk.hr, "Marcus Lee", "shortlist")
    seen = desk.people(desk.ceo)["Marcus Lee"]
    assert seen["sender"] == "HR" and desk.ceo.get("/api/state").json()["jobs"][0]["waiting"] == 1
    assert desk.hr.post(f"/api/resumes/{seen['id']}/answer", json={"value": "meet"}).status_code == 403
    assert desk.ceo.post(f"/api/resumes/{seen['id']}/answer", json={"value": "meet", "note": "Monday"}).status_code == 200
    for who in (desk.employee, desk.hr, desk.ceo):
        answer = desk.people(who)["Marcus Lee"]["answer"]
        assert (answer["value"], answer["note"]) == ("meet", "Monday")
    job = desk.hr.get("/api/state").json()["jobs"][0]
    assert (job["received"], job["listed"], job["meet"]) == (2, 1, 1)  # the copy does not count as another resume
    assert desk.ceo.get("/api/state").json()["jobs"][0]["waiting"] == 0


def test_an_employee_can_take_a_person_back_until_hr_decides(desk):
    desk.add(desk.employee, "Marcus Lee.pdf", "Tan Wei Ling.pdf")
    for name in ("Marcus Lee", "Tan Wei Ling"):
        desk.decide(desk.employee, name, "shortlist")
    desk.decide(desk.hr, "Tan Wei Ling", "ask")
    for name in ("Marcus Lee", "Tan Wei Ling"):
        desk.decide(desk.employee, name, None)
    assert list(desk.people(desk.hr)) == ["Tan Wei Ling"]


def test_words_of_an_employee_are_private_and_words_of_hr_are_for_everybody(desk):
    for who in (desk.employee, desk.hr):
        desk.add(who, "Marcus Lee.pdf")
    telecom = lambda who: next(c["status"] for c in desk.people(who)["Marcus Lee"]["checks"] if c["label"] == "Telecom")
    desk.employee.post("/api/words", json={"label": "Telecom", "word": "Fabrikam"})
    assert (telecom(desk.employee), telecom(desk.hr)) == ("yes", "missing")
    desk.hr.post("/api/words", json={"label": "Telecom", "word": "Fabrikam"})
    assert telecom(desk.hr) == "yes"


def test_the_word_guide_and_the_rules_file(desk):
    desk.hr.post("/api/words", json={"label": "LoRaWAN", "word": "LoRa"})
    guide = desk.employee.get("/api/words").json()
    assert guide[0]["groups"] == [{"name": "LoRaWAN", "english": [], "chinese": [], "added": [{"word": "LoRa", "mine": False}]}]
    buying = next(g for d in guide for g in d["groups"] if g["name"] == "Procurement")
    assert "purchasing" in buying["english"] and "采购" in buying["chinese"]
    text = desk.hr.get("/api/rules").text
    assert "| U1 Location" in text and "| Procurement | purchasing" in text and "LoRa" in text


def test_a_job_can_close_with_a_reason(desk):
    close = lambda **body: desk.hr.post(f"/api/jobs/{desk.job}/filled", json={"filled": True, **body})
    assert "still open" in close().json()["detail"] and close(reason="bored").status_code == 400
    assert desk.employee.post(f"/api/jobs/{desk.job}/filled", json={"filled": True, "reason": "stopped"}).status_code == 403
    assert close(reason="stopped").status_code == 200
    job = desk.ceo.get("/api/state").json()["jobs"][0]
    assert job["filled"] and job["reason"] == "stopped" and job["hired"] == 0
    desk.hr.post(f"/api/jobs/{desk.job}/filled", json={"filled": False})
    assert desk.page(desk.hr)["history"][0]["what"] == "Open again" and not desk.page(desk.hr)["job"]["filled"]


def test_the_page_says_it_in_words(desk):
    desk.hr.put("/api/company", json={"places": ["Singapore", "Malaysia", "Indonesia", "China"], "written_in": ["English", "Chinese"], "education": 2, "speaks": ["English"]})
    desk.add(desk.hr, *[f.name for f in desk.cv.iterdir()])
    page = desk.page(desk.hr)
    tan = page["people"][0]
    assert tan["line"].startswith("Purchasing Executive, Northwind Telecom Pte Ltd · ") and tan["line"].endswith("Singapore · Bachelor of Business (Supply Chain)")
    assert (tan["action"], tan["top"], tan["gap"]) == ("Shortlist", "Raised 120 purchase orders a month and negotiated prices with 35 suppliers", "")
    assert page["note"].startswith("8 of 9 resumes are checked. Tan Wei Ling is the first choice") and "scan0001.pdf" in page["note"]
    assert page["best"][0]["match"].startswith("Meets 3 of 3 must-haves and 4 of 4 company rules.")
    li = next(p for p in page["people"] if p["name"] == "李明")
    assert "Lives in China. The job is in Singapore." in li["gaps"] and "work pass" in li["asks"][-1]
    assert page["ideas"] == {"must": ["Quotation"], "nice": ["CRM"]}


def test_a_title_alone_gives_ideas(desk):
    job = desk.hr.post("/api/jobs", data={"title": "Finance Manager"}).json()
    assert (job["title"], job["department"], job["criteria"]) == ("Finance Manager", "Finance", [])
    assert desk.page(desk.hr, job["id"])["ideas"]["must"][:2] == ["Degree in Accounting or Finance", "2 years in accounting"]


def test_people_who_can_learn_the_job(desk):
    from app import rules
    from app.resume import Resume
    text = "Dana Lim\nSingapore\n\nWork Experience\nOrder Clerk, Example Mart\nJan 2026 - Present\n- Processed sales orders in Excel\n\nEducation\nDiploma in Business\n\nAbout\nFast learner, completed an SAP course\nLanguages\nEnglish"
    needs = [{"group": "must", "text": t} for t in ("3 years in order management", "Excel")]
    look = lambda text, on: rules.screen(Resume(text), needs, rules.COMPANY, [], {}, None, on)
    assert (look(text, False)["tier"], look(text, True)["tier"]) == ("no", "maybe") and look(text, True)["trainable"].startswith("Fast learner")
    assert look(text.replace("in Excel", "").replace("SAP course", "SAP course. I have no experience in Excel"), True)["tier"] == "no"  # the resume says no
    assert look(text.replace("Singapore", "Mumbai, India"), True)["tier"] == "no"  # a company rule fails


def test_the_examples_fill_each_desk(desk):
    assert desk.hr.post("/api/examples").status_code == 400  # there is a job already
    from app import server
    with server.closing(server.db()) as con, con:
        con.execute("DELETE FROM jobs")
    visitor = desk.sit(None)
    assert visitor.get("/api/me").json()["empty"] is True and visitor.post("/api/examples").status_code == 200
    cards = {p["key"]: p for p in visitor.get("/api/me").json()["profiles"]}
    assert (cards["employee"]["read"], cards["hr"]["read"], cards["hr"]["requests"], cards["ceo"]["meet"], cards["ceo"]["requests"]) == (5, 12, 2, 1, 2)
    jobs = desk.employee.get("/api/state").json()["jobs"]
    assert [j["title"] for j in jobs] == ["Finance Executive", "Optical Network Engineer", "Sales Operations Executive", "Office Clerk"] and jobs[1]["changes"]


def test_a_career_break_is_no_job_and_no_gap():
    from app import rules
    from app.resume import Resume
    r = Resume("Ann Lee\nSingapore\n\nWork Experience\nAccountant, Example Ltd\nJan 2024 - Present\n- Excel\nCareer break, care of my children\nJan 2021 - Dec 2023\nAccountant, Sample Ltd\nJan 2018 - Dec 2020\n- Excel")
    assert len(r.jobs) == 2 and len(r.breaks) == 1 and rules._flags(r) == []
