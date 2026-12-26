"""The Outlook connection, against a stand-in for the servers of Microsoft."""
import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import pytest

import samples
from tests.test_app import client, decide, person, visitor, work  # noqa: F401


class Microsoft(BaseHTTPRequestHandler):
    """One mailbox with a folder. It refuses what the real service refuses."""
    mail, seen, tokens, broken = [], [], {}, None

    def log_message(self, *_):
        pass

    def answer(self, status, body):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        type(self).seen.append(("token", form))
        if self.broken:
            return self.answer(400, {"error": self.broken})
        if form["client_secret"] != "the-secret":
            return self.answer(401, {"error": "invalid_client"})
        if form["grant_type"] == "authorization_code":
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if self.tokens.get(form["code"]) != challenge:
                return self.answer(400, {"error": "invalid_grant"})
        who = base64.urlsafe_b64encode(json.dumps({"preferred_username": "nina@company.example"}).encode()).rstrip(b"=").decode()
        self.answer(200, {"access_token": "access", "refresh_token": f"refresh-{len(self.seen)}", "expires_in": 3600, "id_token": f"x.{who}.x"})

    def do_GET(self):
        url, query = urlparse(self.path), parse_qs(urlparse(self.path).query)
        path = unquote(url.path)
        type(self).seen.append(("get", path))
        if self.headers.get("Authorization") != "Bearer access":
            return self.answer(401, {})
        path = path.replace("/users/careers@company.example", "/me")
        if path == "/me/mailFolders/inbox/childFolders":
            return self.answer(200, {"value": [{"id": "f-resumes", "displayName": "Resumes"}]})
        if path == "/me/mailFolders":
            return self.answer(200, {"value": [{"id": "f-in", "displayName": "Inbox"}, {"id": "f-private", "displayName": "Private"}]})
        if path.endswith("/messages"):
            assert query["$filter"][0].startswith("receivedDateTime ge ") and query["$orderby"] == ["receivedDateTime desc"]
            since, folder = query["$filter"][0].split()[2], path.split("/")[3]
            found = [m for m in self.mail if m["folder"] == folder and m["receivedDateTime"] >= since]
            found.sort(key=lambda m: m["receivedDateTime"], reverse=True)
            skip = int(query.get("$skip", ["0"])[0])
            page = {"value": [{k: v for k, v in m.items() if k not in ("files", "folder")} for m in found[skip:skip + 2]]}
            if len(found) > skip + 2:  # small pages, to test the next link
                page["@odata.nextLink"] = f"http://127.0.0.1:{self.server.server_port}{url.path}?{url.query.split('&$skip')[0]}&$skip={skip + 2}"
            return self.answer(200, page)
        parts = path.split("/")
        files = next(m for m in self.mail if m["id"] == parts[3])["files"]
        if len(parts) == 5:
            return self.answer(200, {"value": [{"@odata.type": "#microsoft.graph." + ("referenceAttachment" if n.startswith("link") else "fileAttachment"), "id": str(i), "name": n, "size": len(d), "isInline": n in ("logo.png", "inside.docx")} for i, (n, d) in enumerate(files)]})
        if (data := files[int(parts[5])][1]) == b"REFUSED":
            return self.answer(403, {})
        if data == b"CUT":  # the connection ends in the middle of the file
            self.send_response(200); self.send_header("Content-Length", "5000"); self.end_headers(); self.wfile.write(b"half")
            return
        self.answer(200, data)


@pytest.fixture
def microsoft(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Microsoft)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    from app import outlook
    base = f"http://127.0.0.1:{server.server_port}"
    for name, value in {"LOGIN": base, "GRAPH": base, "CLIENT": "the-app", "SECRET": "the-secret", "TENANT": "company"}.items():
        monkeypatch.setattr(outlook, name, value)
    outlook._access.clear(), outlook._waiting.clear()
    Microsoft.mail, Microsoft.seen, Microsoft.tokens, Microsoft.broken = [], [], {}, None
    yield Microsoft
    server.shutdown()


def send(microsoft, subject, *files, folder="f-resumes", preview=""):
    n = len(microsoft.mail)
    microsoft.mail.append({"id": f"m{n}", "folder": folder, "subject": subject, "bodyPreview": preview, "receivedDateTime": f"2099-01-01T00:00:{n:02}Z",
                           "from": {"emailAddress": {"name": "Job Portal", "address": "x@portal.example"}}, "webLink": "https://outlook.example/m", "files": list(files)})


def connect(c, microsoft, folder="f-resumes", shared=""):
    url = urlparse(c.post("/api/outlook/connect", json={"shared": shared, "days": 7}).json()["url"])
    asked = {k: v[0] for k, v in parse_qs(url.query).items()}
    microsoft.tokens["the-code"] = asked["code_challenge"]
    back = c.get("/api/outlook/back", params={"state": asked["state"], "code": "the-code"}, follow_redirects=False)
    if folder:
        assert c.put("/api/outlook/folder", json={"folder": folder}).status_code == 200
    return asked, back.headers["location"]


def resume(name="Ann Lee", skill="Procurement"):
    return (work("Buyer Jan 2020 - Present", f"- {skill} in Excel") + "\nEducation\nDiploma in Business\nLanguages\nEnglish").replace("Ann Lee", name).encode()


def as_docx(tmp_path, text):
    import docx
    d = docx.Document()
    for line in text.decode().split("\n"):
        d.add_paragraph(line)
    d.save(str(tmp_path / "x.docx"))
    return (tmp_path / "x.docx").read_bytes()


def test_resumes_come_out_of_the_folder(client, microsoft, tmp_path):
    client.post("/api/jobs", data={"text": "Network Engineer, must have CCNA"})  # a second open job
    asked, back = connect(client, microsoft)
    assert back == "/#outlook" and "Mail.Read" in asked["scope"].split() and "Write" not in asked["scope"] and "Send" not in asked["scope"]
    assert asked["redirect_uri"] == "http://testserver/api/outlook/back"
    a, b = as_docx(tmp_path, resume("Mail One")), as_docx(tmp_path, resume("Mail Two"))
    invoice = as_docx(tmp_path, b"INVOICE 1002\nCables, 40 pieces, total 1200 dollars\nPlease pay before the end of the month. Thank you for your order.")
    send(microsoft, "Application: Sales Operations Executive", ("one.docx", a), ("logo.png", b"x"))
    send(microsoft, "New applicant", ("two.docx", b))
    send(microsoft, "Your order", ("invoice.docx", invoice), ("photos.zip", b"zip"))
    send(microsoft, "Family photos", ("private.docx", a), folder="f-private")
    assert client.post("/api/outlook/check").json() == {"came": 1, "loose": 1, "emails": 3}
    came = client.people()["Mail One"]
    assert came["origin"] == "Job Portal, “Application: Sales Operations Executive”, 2099-01-01"
    state = client.get("/api/state").json()
    assert [f["filename"] for f in state["loose"]] == ["two.docx"] and {k: state["outlook"][k] for k in ("ready", "on", "say")} == {"ready": True, "on": True, "say": "good"}
    assert {f["filename"]: f["reason"] for f in client.get("/api/outlook").json()["skipped"]} == {
        "invoice.docx": "This does not look like a resume.", "photos.zip": "I cannot read this. It is another file type, a link, an email inside an email, or larger than 15 MB."}
    assert not any("m3" in path for kind, path in microsoft.seen if kind == "get")  # the other folder was not read
    # a second look brings nothing twice
    assert client.post("/api/outlook/check").json() == {"came": 0, "loose": 0, "emails": 0}
    # HR chooses the job
    client.post("/api/loose", json={"ids": [state["loose"][0]["id"]], "job": client.job})
    assert client.people()["Mail Two"]["origin"].startswith("Job Portal") and client.get("/api/state").json()["loose"] == []
    from app import server
    assert len(list((server.DATA / "files").iterdir())) == 11  # 9 samples and 2 from mail: the invoice is not kept


def test_an_older_email_that_is_moved_later_is_read(client, microsoft, tmp_path):
    connect(client, microsoft)
    send(microsoft, "older, still in the inbox", ("old.docx", as_docx(tmp_path, resume("Older One"))), folder="inbox")
    send(microsoft, "newer", ("new.docx", as_docx(tmp_path, resume("Newer One"))))
    assert client.post("/api/outlook/check").json()["came"] == 1
    microsoft.mail[0]["folder"] = "f-resumes"
    assert client.post("/api/outlook/check").json()["came"] == 1 and "Older One" in client.people()


def test_files_inside_a_message_and_links(client, microsoft, tmp_path):
    connect(client, microsoft)
    send(microsoft, "Sent from Apple Mail", ("inside.docx", as_docx(tmp_path, resume("Apple User"))), ("logo.png", b"x"))
    send(microsoft, "Shared from OneDrive", ("link to cv.pdf", b""))
    send(microsoft, "No file at all")
    assert client.post("/api/outlook/check").json() == {"came": 1, "loose": 0, "emails": 3}  # one open job: it goes there
    assert "Apple User" in client.people()
    assert [f["filename"] for f in client.get("/api/outlook").json()["skipped"]] == ["link to cv.pdf"]


@pytest.mark.parametrize("bad", [b"REFUSED", b"CUT"])
def test_one_bad_email_does_not_stop_the_others(client, microsoft, tmp_path, bad):
    connect(client, microsoft)
    send(microsoft, "good", ("a.docx", as_docx(tmp_path, resume("First Good"))))
    send(microsoft, "bad", ("b.docx", bad))
    send(microsoft, "good", ("c.docx", as_docx(tmp_path, resume("Second Good"))))
    assert client.post("/api/outlook/check").json()["came"] == 2 and {"First Good", "Second Good"} <= set(client.people())
    client.post("/api/outlook/check"), client.post("/api/outlook/check")  # after three tries HR sees it in the list
    assert "could not open" in client.get("/api/outlook").json()["skipped"][0]["filename"]
    assert client.get("/api/state").json()["outlook"]["say"] == "good"


def test_a_short_job_title_does_not_match_inside_a_word(client, microsoft, tmp_path):
    client.post("/api/jobs", data={"text": "HR, must have Payroll"})
    connect(client, microsoft)
    send(microsoft, "Three new applications", ("a.docx", as_docx(tmp_path, resume("Some One"))))
    assert client.post("/api/outlook/check").json()["loose"] == 1


def test_nothing_is_read_before_a_folder_is_chosen(client, microsoft):
    connect(client, microsoft, folder=None)
    send(microsoft, "x", ("a.docx", b"x"), folder="inbox")
    assert "choose a folder" in client.post("/api/outlook/check").json()["detail"]
    assert not any("messages" in path for kind, path in microsoft.seen if kind == "get")
    assert [f["name"] for f in client.get("/api/outlook/folders").json()] == ["Inbox", "Inbox / Resumes", "Private"]


def test_another_person_cannot_finish_the_sign_in(client, microsoft):
    omar = person(client, "Omar", "hr")
    client.put(f"/api/users/{omar.get('/api/me').json()['user']['id']}", json={"role": "hr", "mail": True})
    url = parse_qs(urlparse(omar.post("/api/outlook/connect", json={}).json()["url"]).query)
    microsoft.tokens["the-code"] = url["code_challenge"][0]
    back = client.get("/api/outlook/back", params={"state": url["state"][0], "code": "the-code"}, follow_redirects=False)
    assert "another%20person" in back.headers["location"] and client.get("/api/outlook").json()["box"] is None
    assert not any(kind == "token" for kind, _ in microsoft.seen)


def test_mail_is_private(client, microsoft, tmp_path):
    omar = person(client, "Omar", "hr")
    client.post("/api/jobs", data={"text": "Network Engineer, must have CCNA"})
    connect(client, microsoft)
    send(microsoft, "Hello", ("two.docx", as_docx(tmp_path, resume())))
    client.post("/api/outlook/check")
    mine = client.get("/api/state").json()["loose"][0]["id"]
    assert omar.get("/api/state").json()["loose"] == [] and omar.get("/api/outlook").status_code == 403
    assert omar.post("/api/loose", json={"ids": [mine], "job": client.job}).status_code == 404
    assert person(client, "Boss", "viewer").post("/api/outlook/connect", json={}).status_code == 403


def test_the_administrator_decides_who_may_connect(client, microsoft, tmp_path):
    omar = person(client, "Omar", "hr")
    user = lambda: next(u for u in client.get("/api/users").json() if u["name"] == "Omar")
    right = lambda c, **what: c.put(f"/api/users/{user()['id']}", json={"role": "hr", "mail": False, **what})
    # off until the administrator switches it on
    assert user()["mail"] == 0 and omar.get("/api/state").json()["outlook"]["ready"] is False
    for method, path in [("GET", ""), ("GET", "/folders"), ("GET", "/back"), ("POST", "/connect"), ("POST", "/check"), ("PUT", "/folder"), ("DELETE", "")]:
        assert omar.request(method, "/api/outlook" + path, json={}).status_code == 403, path
    assert right(omar, mail=True).status_code == 403  # not by themselves
    assert right(client, mail=True).status_code == 200
    connect(omar, microsoft)
    assert (user()["address"], user()["folder_name"]) == ("nina@company.example", "Inbox / Resumes")  # the administrator sees which mailbox
    # off again: the app forgets the mailbox at once
    right(client, mail=False)
    from app import server
    with server.closing(server.db()) as con:
        assert con.execute("SELECT count(*) FROM outlook").fetchone()[0] == 0
    # only looks: no mail, no changes, also in the session that is open now
    right(client, role="viewer", mail=True)
    assert user()["mail"] == 0 and omar.post("/api/jobs", data={"text": "Clerk"}).json()["who"] == "HR"
    nina = next(u for u in client.get("/api/users").json() if u["name"] == "Nina")
    assert client.put(f"/api/users/{nina['id']}", json={"role": "hr", "mail": True}).status_code == 400  # one administrator must stay


def test_shared_mailbox(client, microsoft):
    asked, _ = connect(client, microsoft, shared="careers@company.example")
    assert "Mail.Read.Shared" in asked["scope"].split()
    client.post("/api/outlook/check")
    assert any(path.startswith("/users/careers@company.example/mailFolders/f-resumes") for kind, path in microsoft.seen if kind == "get")
    assert client.post("/api/outlook/connect", json={"shared": "../me"}).status_code == 400


def test_ended_permission_and_wrong_setup(client, microsoft):
    from app import outlook
    connect(client, microsoft)
    outlook._access.clear()
    microsoft.broken = "invalid_client"  # the company secret is too old: nobody has to connect again
    assert "IT administrator" in client.post("/api/outlook/check").json()["detail"]
    assert client.get("/api/outlook").json()["box"]["connected"]
    microsoft.broken = "invalid_grant"  # the person or the company took the permission back
    assert "connect Outlook again" in client.post("/api/outlook/check").json()["detail"]
    assert not client.get("/api/outlook").json()["box"]["connected"]


def test_new_refresh_token_is_kept_and_disconnect_forgets_it(client, microsoft):
    from app import outlook, server
    connect(client, microsoft)
    outlook._access.clear()
    client.post("/api/outlook/check")
    with server.closing(server.db()) as con:
        assert con.execute("SELECT token FROM outlook").fetchone()[0] == f"refresh-{[k for k, _ in microsoft.seen].index('get') and max(i for i, (k, _) in enumerate(microsoft.seen, 1) if k == 'token')}"
    assert "refresh" not in client.get("/api/outlook").text
    client.delete("/api/outlook")
    with server.closing(server.db()) as con:
        assert con.execute("SELECT count(*) FROM outlook").fetchone()[0] == 0


@pytest.mark.parametrize("text,job", [
    ("Application for Sales Operations Executive", 1), ("Fwd: Sales Ops Executive candidate", None), ("Sales Executive - Tan", 2), ("New applicant", None),
    ("Network engineer CV", 3), ("应聘 采购专员 李明", 4), ("Executive", None)])
def test_find_job(text, job):
    from app import outlook
    jobs = [{"id": 1, "title": "Sales Operations Executive"}, {"id": 2, "title": "Sales Executive"}, {"id": 3, "title": "Network Engineer"}, {"id": 4, "title": "采购专员"}]
    assert outlook.find_job(jobs, text) == job
    assert outlook.find_job(jobs[:1], "Sales Ops Executive candidate") == 1  # clear when no other job fits


def test_looks_like_resume():
    from app import outlook
    from app.resume import Resume
    assert all(outlook.looks_like_resume(Resume(t)) for t in samples.RESUMES.values() if "Pengalaman" not in t)
    assert not outlook.looks_like_resume(Resume("Dear HR, I want to apply for the job. I like working with people. Regards, Ann"))
