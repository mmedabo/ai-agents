"""The three profiles without sign-in: an employee, HR and the CEO. The shared shortlist, the rules that everybody can ask for, and what the app learns."""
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

        def page(self, who, job=None, which=""):
            return who.get(f"/api/jobs/{job or self.job}", params={"which": which}).json()

        def people(self, who, which=""):
            return {p["name"]: p for p in self.page(who, which=which)["people"]}

        def decide(self, who, name, what):
            return who.post(f"/api/resumes/{self.people(who)[name]['id']}/decide", json={"decision": what})

        def needs(self, who):
            return [c["label"] for c in self.page(who)["job"]["criteria"]]

        def used(self):
            """The rules sort somebody now: from here on, a change needs a yes."""
            self.add(self.hr, "Aisyah_Rahman_CV.docx")

        def say(self, who, name, step, value, note=""):
            return who.post(f"/api/resumes/{self.people(who, 'shortlist')[name]['id']}/opinion", json={"step": step, "value": value, "note": note})

        def requests(self, who):
            return who.get("/api/state").json()["requests"]

        def answer(self, who, yes=True, text=""):
            [r] = [r for r in self.requests(who) if r["may"]]
            return who.post(f"/api/requests/{r['id']}", json={"yes": yes, "text": text}).status_code
    return Desk()


def test_a_second_request_joins_the_first_one(desk):
    url = f"/api/jobs/{desk.job}"
    desk.used()
    desk.employee.post("/api/requests", json={"job": desk.job, "change": {"place": "Malaysia"}, "note": "We move."})
    desk.employee.post(f"{url}/ask", json={"text": "+ SAP"})
    assert desk.page(desk.employee)["asked"]["changes"] == [{"sign": "=", "text": "Place: Singapore → Malaysia"}]
    desk.employee.post(f"{url}/rules", json={"note": "New system."})
    [waiting] = desk.requests(desk.hr)  # both changes, in one request
    assert waiting["note"] == "We move. New system." and [c["text"] for c in waiting["changes"]] == ["Place: Singapore → Malaysia", "Must-have: SAP"]
    desk.hr.post(f"{url}/ask", json={"text": "+ Python"})
    assert desk.page(desk.hr)["job"]["changes"] and desk.page(desk.hr)["asked"] is None  # HR did not ask for it
    assert desk.answer(desk.hr) == 200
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


def test_hr_answers_everybody_and_the_ceo_answers_hr(desk):
    desk.used()
    asked = desk.employee.post("/api/jobs", data={"title": "Data Center Technician", "text": "Requirements\nDiploma\n2 years in data center", "place": "Malaysia", "note": "Two people leave in March"}).json()
    assert asked["who"] == "HR" and len(desk.employee.get("/api/state").json()["jobs"]) == 1  # not a job yet
    [r] = desk.requests(desk.hr)
    assert (r["title"], r["kind"], r["may"], r["who"]) == ("Data Center Technician", "new", True, "HR") and r["note"].startswith("Two people")
    assert {"sign": "=", "text": "Place: Malaysia"} in r["changes"] and {"sign": "+", "text": "Must-have: 2+ years in Data center"} in r["changes"]
    assert desk.requests(desk.ceo) == []  # one person is accountable: HR
    for who in (desk.employee, desk.ceo):
        assert who.post(f"/api/requests/{r['id']}", json={"yes": True}).json()["detail"] == "HR answers this."
    assert desk.answer(desk.hr) == 200 and desk.hr.post(f"/api/requests/{r['id']}", json={"yes": False}).status_code == 404  # answered already
    job = desk.employee.get("/api/state").json()["jobs"][0]
    assert (job["title"], job["place"], job["department"]) == ("Data Center Technician", "Malaysia", "Engineering")
    # HR asks: only the CEO can say yes
    desk.hr.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ SAP"})
    assert desk.hr.post(f"/api/jobs/{desk.job}/rules", json={"note": "New system"}).json()["who"] == "CEO"
    mine = next(r for r in desk.requests(desk.hr) if r["mine"])
    assert mine["may"] is False and "The CEO answers this" in desk.hr.post(f"/api/requests/{mine['id']}", json={"yes": True}).json()["detail"]
    assert "SAP" not in desk.needs(desk.employee)
    assert desk.answer(desk.ceo) == 200 and "SAP" in desk.needs(desk.employee)
    # the CEO can ask too, and HR answers
    assert desk.ceo.post("/api/requests", json={"job": desk.job, "change": {"criteria": [{"group": "must", "text": "Excel"}]}, "note": "Too strict"}).json()["who"] == "HR"
    assert desk.answer(desk.hr) == 200 and desk.needs(desk.employee) == ["Excel"]


def test_everybody_reads_the_rules_and_the_requests(desk):
    desk.used()
    desk.employee.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ SAP"})
    desk.employee.post(f"/api/jobs/{desk.job}/rules", json={"note": "We use it"})
    pages = [who.get("/api/admin").json() for who in (desk.employee, desk.hr, desk.ceo)]
    assert [[(r["name"], r["what"], r["who"], r["may"], r["mine"]) for r in p["requests"]] for p in pages] == [[("Employee", "+ Must-have: SAP", "HR", may, mine)] for may, mine in ((False, True), (True, False), (False, False))]
    assert all(p["jobs"][0]["needs"][2] == {"group": "must", "label": "Excel"} for p in pages)
    desk.answer(desk.hr)
    [r] = desk.requests(desk.employee)
    assert (r["state"], r["answered_by"], r["mine"]) == ("yes", "HR", True)
    desk.employee.delete(f"/api/requests/{r['id']}")  # put away: it leaves the home page, and stays in the knowledge of the company
    assert desk.requests(desk.employee) == [] and [r["what"] for r in desk.employee.get("/api/admin").json()["requests"]] == ["+ Must-have: SAP"]


def test_company_rules_and_words_need_one_yes_too(desk):
    rules = {"places": ["Singapore", "Vietnam"], "written_in": ["English", "Chinese"], "education": 3, "speaks": ["English"]}
    company = lambda: desk.employee.get("/api/state").json()["company"]
    alone = lambda who: who.get("/api/state").json()["alone"]
    assert (alone(desk.hr), alone(desk.employee), alone(desk.ceo)) == (True, False, False)
    assert desk.hr.put("/api/company", json={**rules, "education": 2}).json() == {"done": True}  # nobody is sorted yet: HR sets the rules alone
    desk.used()
    assert desk.hr.put("/api/company", params={"note": "Law"}, json=rules).json()["who"] == "CEO" and company()["education"] == 2 and not alone(desk.hr)
    [r] = desk.requests(desk.ceo)
    assert (r["title"], r["note"], r["what"]) == ("Company rules", "Law", "Education: diploma → degree or higher")
    desk.answer(desk.ceo)
    assert company()["education"] == 3
    # words
    telecom = lambda who: next(c["status"] for c in desk.people(who)["Marcus Lee"]["checks"] if c["label"] == "Telecom")
    for who in (desk.employee, desk.hr):
        desk.add(who, "Marcus Lee.pdf")
    desk.employee.post("/api/words", json={"label": "Telecom", "word": "Fabrikam"})
    assert (telecom(desk.employee), telecom(desk.hr)) == ("yes", "missing")  # first only for this person
    assert desk.employee.post("/api/words/ask", json={"words": {"Telecom": ["Fabrikam"]}, "note": "A telecom company"}).json()["who"] == "HR"
    assert desk.requests(desk.hr)[0]["what"] == "+ “Fabrikam” counts as Telecom"
    desk.answer(desk.hr)
    assert telecom(desk.hr) == "yes" and desk.employee.get("/api/admin").json()["mine"] == {}  # everybody has it now
    assert desk.ceo.post("/api/words/ask", json={"forget": {"Telecom": ["Fabrikam"]}}).json()["who"] == "HR"
    desk.answer(desk.hr)
    assert telecom(desk.hr) == telecom(desk.employee) == "missing"


def test_hr_sets_the_rules_of_a_new_job_alone(desk):
    desk.hr.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ SAP"})
    assert "SAP" in desk.needs(desk.employee) and desk.page(desk.hr)["job"]["changes"] == []
    desk.used()
    desk.hr.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ Python"})
    assert "Python" not in desk.needs(desk.employee) and desk.page(desk.hr)["job"]["changes"]
    assert "CEO says yes or no" in desk.hr.put(f"/api/jobs/{desk.job}", json={"criteria": []}).json()["detail"]
    assert desk.hr.put(f"/api/jobs/{desk.job}", json={"title": "Buyer"}).status_code == 200  # the title is no rule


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
    desk.employee.post(f"/api/jobs/{desk.job}/rules", json={"note": "We use SAP"})
    desk.answer(desk.hr, False, "Too hard to find")
    assert desk.requests(desk.employee)[0]["answer"] == "Too hard to find" and "SAP" in desk.needs(desk.employee)
    desk.employee.post(f"/api/jobs/{desk.job}/ask", json={"text": "~ SAP"})
    desk.employee.post(f"/api/jobs/{desk.job}/rules", json={})
    desk.answer(desk.hr)
    assert "SAP" in desk.needs(desk.hr) and desk.page(desk.employee)["job"]["changes"] == []  # the try-out became the shared rule
    assert [h["what"] for h in desk.page(desk.hr)["history"]] == ["Yes to Employee: + Nice to have: SAP", "No to Employee: Too hard to find", "New job"]


def test_try_and_go_back(desk):
    desk.used()
    shared = desk.needs(desk.hr)
    desk.hr.put(f"/api/jobs/{desk.job}/rules", json={"criteria": [{"group": "must", "text": "Python"}], "off": ["U1"], "trainable": True})
    job = desk.page(desk.hr)["job"]
    assert (job["off"], job["trainable"]) == (["U1"], True) and {"sign": "-", "text": "Company rule: Location"} in job["changes"]
    assert desk.hr.get("/api/state").json()["jobs"][0]["changes"] and not desk.employee.get("/api/state").json()["jobs"][0]["changes"]
    desk.hr.delete(f"/api/jobs/{desk.job}/rules")
    assert desk.needs(desk.hr) == shared and desk.employee.post(f"/api/jobs/{desk.job}/rules", json={}).status_code == 400  # nothing to ask for


def test_the_way_of_a_person_shortlist_check_meet_invite(desk):
    desk.add(desk.hr, "Marcus Lee.pdf", "Tan Wei Ling.pdf")
    numbers = lambda: {k: v for k, v in desk.ceo.get("/api/state").json()["jobs"][0].items() if k in ("listed", "check", "ceo", "invite", "invited", "stopped") and v}
    assert desk.people(desk.employee, "shortlist") == {} and numbers() == {}
    desk.decide(desk.hr, "Marcus Lee", "shortlist"), desk.decide(desk.hr, "Tan Wei Ling", "shortlist")
    assert numbers() == {"listed": 2, "check": 2}
    marcus = desk.people(desk.employee, "shortlist")["Marcus Lee"]  # the technical colleague sees the person, with the file
    assert (marcus["turn"], marcus["by"]) == ("check", "HR") and desk.employee.get(f"/api/resumes/{marcus['id']}/file").status_code == 200
    # the colleague knows better about one need, and says what the resume is worth
    desk.employee.post(f"/api/resumes/{marcus['id']}/confirm", json={"key": "Telecom", "value": True, "shortlist": True})
    assert desk.say(desk.ceo, "Marcus Lee", "check", "good").status_code == desk.say(desk.employee, "Marcus Lee", "ceo", "meet").status_code == 403
    assert desk.say(desk.employee, "Marcus Lee", "check", "great").status_code == 400
    desk.say(desk.employee, "Marcus Lee", "check", "good", "Real work"), desk.say(desk.employee, "Tan Wei Ling", "check", "no", "Only theory")
    assert numbers() == {"listed": 2, "ceo": 1, "stopped": 1}
    seen = desk.people(desk.ceo, "shortlist")["Marcus Lee"]
    assert seen["opinions"]["check"]["note"] == "Real work" and next(c["status"] for c in seen["checks"] if c["label"] == "Telecom") == "yes"
    assert next(c["status"] for c in desk.people(desk.hr)["Marcus Lee"]["checks"] if c["label"] == "Telecom") == "missing"  # the own desk of HR stays as it was
    desk.say(desk.ceo, "Marcus Lee", "ceo", "meet", "Monday")
    assert numbers() == {"listed": 2, "invite": 1, "stopped": 1}
    assert desk.people(desk.hr)["Marcus Lee"]["opinions"]["ceo"]["note"] == "Monday"  # HR reads it on the own desk too
    desk.say(desk.hr, "Marcus Lee", "hr", "invited")
    assert numbers() == {"listed": 2, "invited": 1, "stopped": 1}
    # the CEO wants to meet a person that the colleague did not like: the CEO decides
    desk.say(desk.ceo, "Tan Wei Ling", "ceo", "meet")
    assert numbers()["invite"] == 1
    desk.say(desk.ceo, "Tan Wei Ling", "ceo", None)
    assert numbers()["stopped"] == 1
    desk.decide(desk.hr, "Marcus Lee", "no")  # off the list
    assert list(desk.people(desk.ceo, "shortlist")) == ["Tan Wei Ling"]


def test_everybody_can_make_the_shortlist(desk):
    desk.add(desk.employee, "Marcus Lee.pdf")
    desk.add(desk.hr, "Marcus Lee.pdf", "Tan Wei Ling.pdf")
    assert desk.decide(desk.employee, "Marcus Lee", "shortlist").status_code == 200
    assert desk.people(desk.ceo, "shortlist")["Marcus Lee"]["by"] == "Employee"
    desk.decide(desk.hr, "Marcus Lee", "shortlist")  # the same file from two people is one person
    assert [(p["by"]) for p in desk.people(desk.ceo, "shortlist").values()] == ["HR and Employee"]
    # the CEO skims the people of HR, and chooses one
    skim = desk.people(desk.ceo)
    assert set(skim) == {"Marcus Lee", "Tan Wei Ling"}
    assert desk.decide(desk.ceo, "Tan Wei Ling", "no").status_code == 404 and desk.decide(desk.ceo, "Tan Wei Ling", "shortlist").status_code == 200
    assert desk.people(desk.employee, "shortlist")["Tan Wei Ling"]["by"] == "CEO" and desk.people(desk.hr)["Tan Wei Ling"]["decision"] == "shortlist"
    assert desk.decide(desk.ceo, "Marcus Lee", None).status_code == 403  # HR put this person there
    desk.decide(desk.ceo, "Tan Wei Ling", None)
    assert "Tan Wei Ling" not in desk.people(desk.employee, "shortlist") and desk.people(desk.hr)["Tan Wei Ling"]["decision"] is None


def test_a_desk_stays_private_until_somebody_uses_the_shortlist(desk):
    desk.add(desk.hr, "Marcus Lee.pdf"), desk.add(desk.employee, "Tan Wei Ling.pdf")
    marcus, tan = desk.people(desk.hr)["Marcus Lee"], desk.people(desk.employee)["Tan Wei Ling"]
    assert list(desk.people(desk.employee)) == ["Tan Wei Ling"] and list(desk.people(desk.ceo)) == ["Marcus Lee"]  # the CEO sees the people of HR, not the desk of an employee
    assert desk.employee.get(f"/api/resumes/{marcus['id']}/file").status_code == 404 and desk.ceo.get(f"/api/resumes/{tan['id']}/file").status_code == 404
    for path, body in (("opinion", {"step": "check", "value": "good"}), ("confirm", {"key": "Telecom", "value": True, "shortlist": True})):
        assert desk.employee.post(f"/api/resumes/{marcus['id']}/{path}", json=body).status_code == 404
    desk.hr.post(f"/api/jobs/{desk.job}/ask", json={"text": "+ Python"})  # HR tries another rule: the shared list keeps the shared rules
    desk.decide(desk.hr, "Marcus Lee", "shortlist")
    assert "Python" not in [c["label"] for c in desk.people(desk.employee, "shortlist")["Marcus Lee"]["checks"]] and "Python" in [c["label"] for c in desk.people(desk.hr)["Marcus Lee"]["checks"]]


def test_hr_can_skip_the_check_and_take_a_person_off(desk):
    desk.add(desk.hr, "Marcus Lee.pdf")
    desk.decide(desk.hr, "Marcus Lee", "shortlist")
    turn = lambda: desk.people(desk.ceo, "shortlist")["Marcus Lee"]["turn"]
    assert desk.say(desk.hr, "Marcus Lee", "check", "good").status_code == 403  # only a colleague can say that
    desk.say(desk.hr, "Marcus Lee", "check", "skip")
    assert turn() == "ceo"
    desk.say(desk.hr, "Marcus Lee", "hr", "out", "Has another job")
    assert turn() == "stopped"
    desk.say(desk.ceo, "Marcus Lee", "ceo", "meet")
    assert turn() == "invite"


def test_the_app_learns_from_decisions(desk):
    text = lambda n, more: f"Person Number{'ABCDEFGH'[n]}\nSingapore\n\nWORK EXPERIENCE\nBuyer, Example {n} Ltd, Jan 2021 - Dec 2024\n- Purchase orders and quotations\n{more}\n\nEDUCATION\nDiploma in Business\n\nLANGUAGES\nEnglish (fluent)"
    good, other = [text(n, "- Forecasting with Tableau for 20 suppliers") for n in range(4)], [text(n, "- Excel lists") for n in range(4, 7)]
    desk.hr.post(f"/api/jobs/{desk.job}/resumes", files=[("files", (f"{n}.txt", t.encode())) for n, t in enumerate([*good, *other])])
    noticed = lambda who=desk.hr: {n["key"]: n for n in desk.page(who)["noticed"]}
    assert noticed() == {}
    names = [f"Person Number{x}" for x in "ABCDEFG"]
    desk.decide(desk.hr, names[0], "shortlist")
    assert noticed() == {}  # one person proves nothing
    for name in names[1:4]:
        desk.decide(desk.hr, name, "shortlist")
    for name in names[4:]:
        desk.decide(desk.hr, name, "no")
    found = noticed()
    assert "“Excel” is no real must-have" in found["nice Excel"]["text"] and found["nice Excel"]["why"].startswith("4 of the 4 chosen people do not show it: Person NumberA")
    assert any("Tableau" in n["text"] or "Forecast" in n["text"] or "Data" in n["text"] for key, n in found.items() if key.startswith("add "))
    assert "nice Excel" in noticed(desk.employee) and "NumberE" not in str(noticed(desk.employee))  # the proof is only what this person may see
    desk.employee.post("/api/keep", json={"job": desk.job, "what": "nice Excel", "people": 4})
    assert "nice Excel" not in noticed(desk.employee) and "nice Excel" in noticed(desk.ceo)  # each person hides it alone
    # ask for it: after one yes, the rule works for everybody
    asked = desk.employee.post("/api/feedback", json={"job": desk.job, "helps": False, "note": found["nice Excel"]["why"], "change": found["nice Excel"]["change"]}).json()
    assert asked["who"] == "HR" and next(c["group"] for c in desk.page(desk.employee)["job"]["criteria"] if c["text"] == "Excel") == "nice"  # this person sees the effect at once
    assert next(c["group"] for c in desk.page(desk.hr)["job"]["criteria"] if c["text"] == "Excel") == "must"
    desk.answer(desk.hr)
    assert next(c["group"] for c in desk.page(desk.ceo)["job"]["criteria"] if c["text"] == "Excel") == "nice" and "nice Excel" not in noticed()
    # keep the rule: the proposal comes back only with more proof
    key, n = next((k, n) for k, n in noticed().items() if k.startswith("add "))
    desk.hr.post("/api/keep", json={"job": desk.job, "what": key, "people": n["people"]})
    assert key not in noticed()
    # the next job of this kind starts from what the company learned
    new = desk.hr.post("/api/jobs", data={"title": "Sales Operations Executive"}).json()
    ours = desk.page(desk.hr, new["id"])["ideas"]["ours"]
    assert {"text": "Excel", "group": "nice", "from": "Sales Operations Executive"} in ours


def test_feedback_on_one_result(desk):
    desk.add(desk.employee, "Marcus Lee.pdf"), desk.add(desk.hr, "Marcus Lee.pdf")
    p = desk.people(desk.employee)["Marcus Lee"]
    say = lambda who, **body: who.post("/api/feedback", json={"job": desk.job, "helps": False, **body}).json()
    assert say(desk.employee, resume=p["id"], word={"label": "Telecom", "word": "Fabrikam"}, note="A telecom company")["who"] == "HR"
    telecom = lambda who: next(c["status"] for c in desk.people(who)["Marcus Lee"]["checks"] if c["label"] == "Telecom")
    assert (telecom(desk.employee), telecom(desk.hr)) == ("yes", "missing")
    desk.answer(desk.hr)
    assert telecom(desk.hr) == "yes"
    assert say(desk.ceo, change={"off": ["U1"]})["who"] == "HR" and say(desk.hr, change={"off": ["U2"]})["who"] == "CEO"
    assert say(desk.ceo, helps=True, note="Good") == {"ok": True}
    page = desk.ceo.get("/api/admin").json()
    assert (page["agreement"]["helps"], page["agreement"]["not"]) == (1, 3) and [f["note"] for f in page["feedback"] if f["note"]] == ["Good", "A telecom company"]
    assert "Marcus" not in str(page["feedback"])  # everybody reads this page: no name of a person


def test_an_old_database_gets_the_new_flow(desk):
    from app import server
    desk.add(desk.hr, "Marcus Lee.pdf")
    with server.closing(server.db()) as con, con:
        sha = con.execute("SELECT sha FROM resumes").fetchone()[0]
        con.execute("CREATE TABLE answers(job INTEGER, sha TEXT, value TEXT, note TEXT, name TEXT, at TEXT, PRIMARY KEY(job, sha))")
        con.execute("INSERT INTO answers VALUES (?,?,'meet','Monday','CEO','2026-12-26T09:00:00')", (desk.job, sha))
        con.execute("DELETE FROM settings WHERE name = 'words shared'")
        hr = con.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()[0]
        con.execute("INSERT INTO settings VALUES (?, '{\"Telecom\": [\"Fabrikam\"]}')", (f"words {hr}",))
    server.start()
    desk.decide(desk.hr, "Marcus Lee", "shortlist")
    p = desk.people(desk.employee, "shortlist")["Marcus Lee"]
    assert (p["turn"], p["opinions"]["ceo"]["note"]) == ("invite", "Monday") and next(c["status"] for c in p["checks"] if c["label"] == "Telecom") == "yes"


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
    assert page["ideas"] == {"must": ["Quotation"], "nice": ["CRM"], "ours": []}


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
    assert {k: (c["read"], c["step"], c["people"], c["requests"]) for k, c in cards.items()} == {"employee": (3, "check", 2, 0), "hr": (11, "invite", 1, 2), "ceo": (0, "ceo", 2, 1)}
    assert [n["key"] for n in desk.ceo.get("/api/admin").json()["noticed"]] == ["nice CCNA or CCNP"]
    jobs = desk.employee.get("/api/state").json()["jobs"]
    assert [j["title"] for j in jobs] == ["Finance Executive", "Optical Network Engineer", "Sales Operations Executive", "Office Clerk"] and jobs[1]["changes"]


def test_a_career_break_is_no_job_and_no_gap():
    from app import rules
    from app.resume import Resume
    r = Resume("Ann Lee\nSingapore\n\nWork Experience\nAccountant, Example Ltd\nJan 2024 - Present\n- Excel\nCareer break, care of my children\nJan 2021 - Dec 2023\nAccountant, Sample Ltd\nJan 2018 - Dec 2020\n- Excel")
    assert len(r.jobs) == 2 and len(r.breaks) == 1 and rules._flags(r) == []
