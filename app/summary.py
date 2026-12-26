"""The sentences around a result: who the person is, what is strong, what is open, what to do next.

Every sentence comes from the resume or from a check of rules.py. Nothing is guessed, and nothing here changes a result.
"""
import re

from .resume import _EDU, LEVELS, RANGE, Resume, _full_dates, months
from .rules import places_in

ACTION = {"good": "Shortlist", "maybe": "Call first", "few": "Check the details", "no": "Not now", "unread": "Open the file"}
_BULLET = " \t-–—•*·▪●:：|,;"
# A result with a number: 18%, $2M, 35 suppliers
_RESULT = re.compile(r"\d[\d,.]*\s*%|[$€£¥]\s?\d|(?:SGD|USD|MYR|RM|HKD|RMB)\s?\d|\b\d[\d,]*\+?\s+(?:\w+\s+){0,2}(?:staff|people|clients?|customers?|suppliers?|vendors?|orders?|sites?|projects?|employees?|accounts?|links?|"
                     r"countries|branches|stores|racks|servers|tickets|users|engineers|teams?|members|resumes|hires|positions|reports|invoices|events|campaigns)\b", re.I)


def _short(text: str, most: int) -> str:
    text = " ".join(text.split()).strip(_BULLET)
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


# ---------- one person ----------

def latest_job(r: Resume) -> str:
    """'Purchasing Executive, Northwind Telecom Pte Ltd': the lines above the dates of the last job."""
    if not r.jobs:
        return ""
    job = max(r.jobs, key=lambda j: (j.end, j.start))
    head = r.shown[job.at[0]:job.at[1]].split("\n")
    if not re.search(r"[^\W\d_]{2}", RANGE.sub("", _full_dates(" ".join(head)))):  # only dates: the title stands below them
        head = r.shown[job.at[1]:].split("\n")[1:3]
        head = head[:1] if len(head) > 1 and head[1][:1] in "-•*·▪" else head
    parts = []
    for text in map(_full_dates, head):
        if m := RANGE.search(text):  # the words before the dates, or the words after them
            text = text[:m.start()] if re.search(r"[^\W\d_]{2}", text[:m.start()]) else text[m.end():]
        parts.append(re.sub(r"\s*[(（](?:[^)）]*(?:year|yr|month|年|月)[^)）]*)?[)）]?\s*$", "", text))
    return _short(re.sub(r"(?i)\s+(?:from|since|dari|sejak)$", "", ", ".join(p.strip(_BULLET) for p in parts if p.strip(_BULLET))), 90)


def qualification(r: Resume) -> str:
    """'Bachelor of Business (Supply Chain)': the highest finished one."""
    done = [e for e in r.education() if e[1]]
    if not done:
        return ""
    level, _, line = max(done, key=lambda e: e[0])
    text = RANGE.sub("", _full_dates(r.shown[line.start:line.end]))
    text = re.sub(r"^\W*(?:19|20)\d\d\s*[-–—:]?\s*|[,，(\s]*(?:19|20)\d\d\)?\s*$", "", text).strip(_BULLET)
    parts = re.split(r"\s*[,，|]\s*", text)
    at = next((i for i, p in enumerate(parts) if any(n == level and re.search(rx, p, re.I) for n, rx in _EDU)), 0)  # the school can stand first
    return _short("，".join(parts[at:at + 2]) if re.search("[\u4e00-\u9fff]", parts[at]) and len(parts[at]) < 5 else parts[at], 70) or LEVELS[level]


def results_with_numbers(r: Resume, checks: list[dict]) -> list[str]:
    """Lines of the work history that show a result. Lines that also prove a need of the job come first."""
    proof = [c["start"] for c in checks if c["status"] == "yes" and c["group"] != "company" and c["start"] is not None]
    lines = [l for l in r.lines if l.section == "experience" and _RESULT.search(l.text) and not RANGE.search(_full_dates(l.text)) and len(l.text) > 15]
    lines.sort(key=lambda l: (not any(l.start <= p <= l.end for p in proof), -len(_RESULT.findall(l.text))))
    return [_short(r.shown[l.start:l.end], 120) for l in lines]


def _brief(c: dict, r: Resume) -> str:
    """A need in a few words: '3.9 years in Procurement', 'Excel'."""
    if c["kind"] == "education" and c["status"] == "yes":
        return qualification(r)
    if c["kind"] == "years" and (m := re.search(r"add up to ([\d.]+ years?(?: in [^.]+)?)", c["why"])):
        return m[1]
    return re.sub(r"\s*\(.*\)$", "", c["label"].replace(" or higher", ""))


def move(r: Resume, place: str) -> tuple[str, str]:
    """The person lives in one country, the job is in another: what HR should know, and the question to ask."""
    homes = list(dict.fromkeys(p for p, _ in r.places()[0]))
    if not homes or not places_in(place) or place in homes:
        return "", ""
    offers = " The person offers to relocate." if r.places()[1] else ""
    return f"Lives in {_and(homes)}. The job is in {place}.{offers}", f"The job is in {place}. Can you move there, and do you need a work pass?"


def about(r: Resume, result: dict, place: str = "") -> dict:
    """What stands around the result of one person."""
    checks, by = result["checks"], lambda *status: [c for c in result["checks"] if c["status"] in status]
    must, nice = [[c for c in checks if c["group"] == g] for g in ("must", "nice")]
    total, homes = months(r.jobs), list(dict.fromkeys(p for p, _ in r.places()[0]))
    line = [latest_job(r), f"{total / 12:.1f}".replace(".0", "") + " years of work" if total >= 18 else f"{total} months of work" if total else "", _and(homes), qualification(r)]

    met = [_brief(c, r) for c in must + nice if c["status"] == "yes"]
    time = [m for m in met if re.match(r"[\d.]+ years?", m)]
    other = [m for m in met if m not in time]
    has = _and(time) + (", and also " if time and other else "") + _and(other)
    wins = results_with_numbers(r, checks)
    strong = ([has] if met else []) + wins[:2]
    if (q := qualification(r)) and q not in met and not any(c["status"] == "no" and (c["kind"] == "education" or c["id"] == "U3") for c in checks):
        strong.append(q)
    if result["trainable"]:
        strong.append(f"Learns: “{_short(result['trainable'], 100)}”")

    moving, question = move(r, place)
    of = lambda cs, *status: [c for c in cs if c["status"] in status and c["kind"] != "ask"]
    company = [c for c in checks if c["group"] == "company"]
    gaps = list(dict.fromkeys(c["why"] for c in of(company, "no") + of(must, "no") + of(must, "missing", "partly") + of(company, "missing", "partly")))
    if moving and not any(c["id"] == "U1" and c["status"] == "no" for c in checks):
        gaps.append(moving)
    if left := [_brief(c, r) for c in of(nice, "no", "missing", "partly")]:
        gaps.append(f"Nice to have, but not clear: {_and(left)}")
    # A line in Chinese says nothing to a reader who does not read Chinese. The needs that are met do.
    readable = next((w for w in wins if w.isascii() or sum(ch > "\u2e7f" for ch in w) < 3), "")
    asks = [c["ask"] for c in must + company + nice if c["ask"]]  # the most important question first
    if question and result["tier"] != "no":
        asks = [a for a in asks if not a.startswith("Where do you live")] + [question]
    return {"line": " · ".join(p for p in line if p), "strong": strong[:4], "gaps": gaps, "asks": asks,
            "top": readable or (has or "Nothing that this job asks for"), "gap": gaps[0] if gaps else result["flags"][0] if result["flags"] else "",
            "action": ACTION[result["tier"]], "met": sum(c["status"] == "yes" for c in must if c["kind"] != "ask"), "musts": sum(c["kind"] != "ask" for c in must),
            "firm": sum(c["status"] == "yes" for c in company), "firms": len(company)}


# ---------- the whole list ----------

def batch(people: list[dict]) -> str:
    """Two to four sentences about all people of one job."""
    of = lambda *tiers: [p for p in people if p["tier"] in tiers]
    good, maybe, few, no, unread = (of(t) for t in ("good", "maybe", "few", "no", "unread"))
    out = [f"{len(people) - len(unread)} of {len(people)} resumes are checked."]
    if good:
        out.append(f"{good[0]['name']} is the first choice" + (f", and {_and([p['name'] for p in good[1:4]])}{' and others' if len(good) > 4 else ''} also meet{'s' if len(good) == 2 else ''} every must-have." if len(good) > 1 else ": every must-have is met."))
    if maybe:
        asks = _and([p["name"] for p in maybe[:3]]) + (f" and {len(maybe) - 3} more" if len(maybe) > 3 else "")
        out.append(("" if good else "Nobody meets every must-have yet. ") + f"Call {asks}: something is open.")
    if not good and not maybe and people:
        out.append("Nobody fits yet." if no or few else "")
    if unread:
        out.append(f"I cannot read {_and([p['file'] for p in unread[:3]])}. Ask for a Word or PDF copy.")
    return " ".join(s for s in out if s)


def best(people: list[dict], most: int = 3) -> list[dict]:
    """Why the first ones are first. The good fits, or the nearest person when nobody fits."""
    readable = [p for p in people if p["tier"] != "unread"]
    chosen = [p for p in readable if p["tier"] == "good"][:most] or [p for p in readable if p["tier"] == "maybe"][:1]
    out = []
    for p in chosen:
        after = next((q for q in readable if q["rank"] == p["rank"] + 1), None)
        stand = p.get("stands_out") or (f"More points than the next person: {p['score']} and {after['score']} of 100." if after and (p["score"] or 0) > (after["score"] or 0) else "")
        if p["strong"][1:2]:
            stand = (stand + " " if stand else "") + p["strong"][1].rstrip(".") + "."
        out.append({"id": p["id"], "match": (f"Meets {p['met']} of {p['musts']} must-haves and {p['firm']} of {p['firms']} company rules. " if p["musts"] else "") + (p["strong"][0] + "." if p["strong"] else ""),
                    "stand": stand or "Nothing special in this list.", "check": " ".join(g.rstrip(".") + "." for g in p["gaps"][:2]) or "Nothing is open."})
    return out
