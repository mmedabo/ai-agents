"""Take resumes out of a person's Outlook mailbox, with the permission of that person.

The person signs in on the page of Microsoft. The app gets a permission to read mail, never the password.
It reads one folder. It never sends, changes or deletes mail.
"""
import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

CLIENT, SECRET = os.environ.get("HR_MS_CLIENT_ID", ""), os.environ.get("HR_MS_SECRET", "")
TENANT = os.environ.get("HR_MS_TENANT", "")
LOGIN, GRAPH = "https://login.microsoftonline.com", "https://graph.microsoft.com/v1.0"
FILES = {".pdf", ".docx", ".doc"}
MOST = 200  # new messages in one check; the next check continues
BACK = 60  # days
TRIES = 3  # then a message that cannot be opened is listed, and the reading goes on

# The token is useless without HR_MS_SECRET, and that is not in the database.
TABLES = """
    CREATE TABLE IF NOT EXISTS outlook(user INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, address TEXT, shared TEXT, token TEXT,
        folder TEXT, folder_name TEXT, begin TEXT, checked TEXT, problem TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS mail_seen(user INTEGER REFERENCES users(id) ON DELETE CASCADE, message TEXT, PRIMARY KEY(user, message));"""

_waiting: dict[str, dict] = {}  # sign-ins that started, by state
_access: dict[int, tuple[str, float]] = {}
_busy = threading.Lock()


class Problem(Exception):
    """The text is safe to show to the person. again: the person must connect again. busy: Microsoft or the network, not this message."""

    def __init__(self, text: str, again: bool = False, busy: bool = False):
        super().__init__(text)
        self.again, self.busy = again, busy


def ready() -> bool:
    return bool(CLIENT and SECRET and TENANT)


def _send(url: str, token: str = "", form: dict | None = None) -> bytes:
    headers = {"Prefer": 'IdType="ImmutableId"'} | ({"Authorization": f"Bearer {token}"} if token else {})
    request = urllib.request.Request(url, urllib.parse.urlencode(form).encode() if form else None, headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if form:
            reason = json.loads(e.read() or b"{}").get("error", "")
            if reason not in ("invalid_grant", "interaction_required", "consent_required"):
                raise Problem("The Outlook setup of this app is not correct. Please tell your IT administrator.") from None
        if form or e.code == 401:
            raise Problem("Microsoft ended the connection. Please connect Outlook again.", again=True) from None
        if e.code in (403, 404):
            raise Problem("Outlook does not let me read this mailbox or folder. Choose another folder, or ask your IT administrator.") from None
        raise Problem("Outlook is busy. I will try again.", busy=e.code in (429, 503, 504)) from None
    except http.client.HTTPException:  # the download stopped in the middle
        raise Problem("Outlook did not send the whole file.") from None
    except OSError:
        raise Problem("I cannot reach Outlook. I will try again.", busy=True) from None


# ---------- sign in at Microsoft ----------

def _scope(shared: str) -> str:
    return "openid profile offline_access " + ("Mail.Read.Shared" if shared else "Mail.Read")


def start(user_id: int, back: str, shared: str, days: int) -> str:
    """The address of the sign-in page. finish() accepts the answer one time, and only for the same person."""
    for old in [s for s, w in _waiting.items() if w["until"] < time.time()]:
        del _waiting[old]
    state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    _waiting[state] = {"user": user_id, "proof": proof, "back": back, "shared": shared, "days": days, "until": time.time() + 600}
    return f"{LOGIN}/{TENANT}/oauth2/v2.0/authorize?" + urllib.parse.urlencode({
        "client_id": CLIENT, "response_type": "code", "redirect_uri": back, "scope": _scope(shared), "state": state, "prompt": "select_account",
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).rstrip(b"=").decode(), "code_challenge_method": "S256"})


def _token(form: dict, shared: str) -> dict:
    return json.loads(_send(f"{LOGIN}/{TENANT}/oauth2/v2.0/token", form={"client_id": CLIENT, "client_secret": SECRET, "scope": _scope(shared), **form}))


def finish(con, user_id: int, state: str, code: str) -> None:
    w = _waiting.pop(state, None)
    if not w or w["user"] != user_id or w["until"] < time.time():
        raise Problem("This sign-in is too old, or it belongs to another person. Please try again.")
    if not code:
        raise Problem("You did not give the permission, so I did not connect.")
    t = _token({"grant_type": "authorization_code", "code": code, "redirect_uri": w["back"], "code_verifier": w["proof"]}, w["shared"])
    body = t["id_token"].split(".")[1]  # it comes directly from Microsoft, so the signature needs no check
    address = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).get("preferred_username", "")
    since = (datetime.now(timezone.utc) - timedelta(days=w["days"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    disconnect(con, user_id)
    con.execute("INSERT INTO outlook(user, address, shared, token, begin) VALUES (?,?,?,?,?)", (user_id, address, w["shared"], t["refresh_token"], since))
    _access[user_id] = t["access_token"], time.time() + t["expires_in"] - 120


def disconnect(con, user_id: int) -> None:
    _access.pop(user_id, None)
    con.execute("DELETE FROM outlook WHERE user = ?", (user_id,))


def _fresh(con, box) -> str:
    token, until = _access.get(box["user"], ("", 0))
    if until > time.time():
        return token
    if not box["token"]:
        raise Problem("Please connect Outlook again.", again=True)
    t = _token({"grant_type": "refresh_token", "refresh_token": box["token"]}, box["shared"])
    with con:
        con.execute("UPDATE outlook SET token = ? WHERE user = ?", (t.get("refresh_token", box["token"]), box["user"]))
    _access[box["user"]] = t["access_token"], time.time() + t["expires_in"] - 120
    return t["access_token"]


# ---------- read ----------

def _box(con, user_id: int):
    box = con.execute("SELECT * FROM outlook WHERE user = ?", (user_id,)).fetchone()
    if not box:
        raise Problem("Outlook is not connected.")
    return box, GRAPH + (f"/users/{urllib.parse.quote(box['shared'])}" if box["shared"] else "/me")


def _list(url: str, token: str):
    while url:
        page = json.loads(_send(url, token))
        yield from page["value"]
        url = page.get("@odata.nextLink", "")
        if url and not url.startswith(GRAPH + "/"):
            return


def folders(con, user_id: int) -> list[dict]:
    box, base = _box(con, user_id)
    token, pick = _fresh(con, box), "?$top=100&$select=id,displayName"
    inside = [{"id": f["id"], "name": "Inbox / " + f["displayName"]} for f in _list(f"{base}/mailFolders/inbox/childFolders{pick}", token)]
    return [{"id": "inbox", "name": "Inbox"}, *inside, *({"id": f["id"], "name": f["displayName"]} for f in _list(f"{base}/mailFolders{pick}", token) if f["displayName"] != "Inbox")]


def check(con, user_id: int, keep) -> int:
    """Give each new attachment to keep(message, file name, data). data is None for a file that the app cannot read.
    Return how many new messages were in the folder."""
    if not _busy.acquire(timeout=60):
        raise Problem("I am reading mail now. Please try again in a minute.")
    try:
        box, base = _box(con, user_id)
        if not box["folder"]:
            raise Problem("Please choose a folder first.")
        new = 0
        try:
            new = _read(con, box, base, keep)
            problem = None
        except Problem as e:
            problem = str(e)
            if e.again:
                with con:
                    con.execute("UPDATE outlook SET token = NULL WHERE user = ?", (user_id,))
        with con:
            con.execute("UPDATE outlook SET checked = ?, problem = ?, note = ? WHERE user = ?", (datetime.now().isoformat(timespec="seconds"), problem, str(new), user_id))
        return new
    finally:
        _busy.release()


def _read(con, box, base: str, keep) -> int:
    token = _fresh(con, box)
    # Always look at the whole time, not only after the last message: people move older messages to the folder.
    # In the Inbox the chosen start counts. In an own folder every message of the last 60 days counts: the person put it there.
    since = (datetime.now(timezone.utc) - timedelta(days=BACK)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if box["folder"] == "inbox":
        since = max(box["begin"], since)
    query = urllib.parse.urlencode({  # "hasAttachments" is not used: it is false for the PDF files that Apple Mail puts inside a message
        "$filter": f"receivedDateTime ge {since}", "$orderby": "receivedDateTime desc", "$top": 200,  # the newest first
        "$select": "id,subject,from,receivedDateTime,bodyPreview,webLink"}, quote_via=urllib.parse.quote)
    new = 0
    for m in _list(f"{base}/mailFolders/{urllib.parse.quote(box['folder'])}/messages?{query}", token):
        if con.execute("SELECT 1 FROM mail_seen WHERE user = ? AND message = ?", (box["user"], m["id"])).fetchone():
            continue
        where = f"{base}/messages/{urllib.parse.quote(m['id'])}/attachments"
        sender = (m.get("from") or {}).get("emailAddress", {})
        message = {"subject": m.get("subject") or "", "preview": m.get("bodyPreview") or "", "link": m.get("webLink") or "", "date": m["receivedDateTime"],
                   "sender": sender.get("name") or sender.get("address") or "Unknown"}
        try:
            found = _files(where, token)
        except Problem as e:
            if e.again or e.busy:
                raise
            key = (box["user"], m["id"])
            _failed[key] = _failed.get(key, 0) + 1
            if _failed[key] < TRIES:
                continue  # go on with the next message, and try this one again at the next look
            found = [("Attachment that I could not open", None)]
        with con:  # all files of one message, or none
            for name, data in found:
                keep(message, name, data)
            con.execute("INSERT INTO mail_seen VALUES (?,?)", (box["user"], m["id"]))
        new += 1
        if new == MOST:
            break
    return new


_failed: dict[tuple, int] = {}


def _files(where: str, token: str) -> list[tuple[str, bytes | None]]:
    found = []
    for a in _list(where + "?$select=id,name,size,isInline", token):
        name = re.sub(r"[\x00-\x1f/\\]", "_", a.get("name") or "file")
        readable = os.path.splitext(name)[1].lower() in FILES
        if a.get("isInline") and not readable:  # a logo or a picture in the text
            continue
        wanted = readable and a.get("size", 0) <= 15 * 1024 * 1024 and a.get("@odata.type", "").endswith("fileAttachment")
        found.append((name, _send(f"{where}/{urllib.parse.quote(a['id'])}/$value", token) if wanted else None))
    return found


# ---------- which job, and is it a resume ----------

def looks_like_resume(resume) -> bool:
    parts = {line.section for line in resume.lines} & {"experience", "education", "skills", "languages", "summary"}
    return len(parts) >= 2 or bool(resume.jobs and re.search(r"@|\+\d{2}|\b\d{8}\b", resume.text))


def find_job(jobs: list[dict], *texts: str) -> int | None:
    """The open job that a text names. None when no job fits, or when two fit equally well."""
    words = lambda t: re.findall(r"\w+", t.lower())
    for text in texts:
        plain, have, points = " ".join(words(text)), set(words(text)), []
        for job in jobs:
            title = words(job["title"])
            hits = sum(w in have for w in title)
            if title and (f" {' '.join(title)} " in f" {plain} " or not "".join(title).isascii() and " ".join(title) in plain):
                points.append((2, len(title), job["id"]))
            elif len(title) > 1 and hits >= 2 and hits / len(title) > .6:
                points.append((1, 0, job["id"]))  # part of the title: enough only when no other job fits too
        points.sort(reverse=True)
        if points and (len(points) == 1 or points[0][:2] > points[1][:2]):
            return points[0][2]
    return None
