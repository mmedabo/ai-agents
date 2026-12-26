"""The message box. Short messages in plain English, no AI needed."""
import re

from .resume import Resume, find
from .rules import COMPANY_LABELS, concept, split_requirements, understand

HELP = "You can type: + Mandarin · ~ Telecom · - Excel · R2 = 1-3y · off U3 · trainable on · why 4 · 1 vs 2 · top 3 · who has SAP · excel"


def answer(text: str, job: dict, people: list[dict], resumes: dict[int, Resume]) -> dict:
    """Return {reply, show: [resume ids], compare: [resume ids], open: id, download, ideas or all: True, job: changed job}."""
    text = " ".join(text.split())
    low = text.lower().rstrip("?.! ")
    criteria = [dict(c) for c in job["criteria"]]
    readable = [p for p in people if p["tier"] != "unread"]
    rank = {p["rank"]: p for p in readable}

    def person(word: str) -> dict | None:
        word = word.strip(" #")
        if word.isdigit():
            return rank.get(int(word))
        return next((p for p in readable if len(word) > 1 and word.lower() in p["name"].lower()), None)

    def criterion(word: str) -> int | None:
        if m := re.fullmatch(r"r(\d+)", word.strip(), re.I):
            return int(m[1]) - 1 if 0 < int(m[1]) <= len(criteria) else None
        label = understand(word)["label"].lower()
        return next((i for i, c in enumerate(criteria) if c["text"].lower() == word.lower().strip() or understand(c["text"])["label"].lower() == label), None)

    def changed(reply: str) -> dict:
        return {"reply": reply + " The list is sorted again.", "job": {**job, "criteria": criteria}}

    if low in ("0", "refresh", "re-read", "reread", "start", "go", "run"):
        return {"reply": f"Done. I read the rules again and checked all {len(readable)} resumes.", "all": True}
    if low in ("5", "continue", "all", "show all", "everyone", "re-check"):
        return {"reply": "", "all": True}
    if m := re.fullmatch(r"(?:trainable|high potential|people we can train) (on|off)", low):
        return {"reply": "I also show people who can learn the job as Maybe." if m[1] == "on" else "People who can learn the job are not shown as Maybe any more.", "job": {**job, "trainable": m[1] == "on"}}
    if low in ("help", "?", ""):
        return {"reply": HELP}
    if low in ("3", "excel", "export"):
        return {"reply": "Your Excel file is ready.", "download": True}
    if low in ("2", "compare"):
        low = "compare 1 2"
    if low == "1":
        low = "top 3"
    if m := re.fullmatch(r"(?:show (?:me )?)?(?:the )?top (\d+)", low):
        top = [p for p in readable if p["tier"] in ("good", "maybe")][: int(m[1])]
        return {"reply": "Best matches: " + ", ".join(f"{p['rank']}. {p['name']}" for p in top) + "." if top else "Nobody in this list is a good or possible match yet.",
                "show": [p["id"] for p in top]}
    if m := re.fullmatch(r"(?:compare\s+)?(.+?)\s*(?:\bvs\.?\b|\bversus\b|\band\b|\bwith\b|,|\s)\s*(.+)", low):
        if low.startswith("compare") or re.search(r"\bvs\b|versus", low):
            a, b = person(m[1]), person(m[2])
            if a and b and a is not b:
                return {"reply": f"{a['name']} and {b['name']}, side by side.", "compare": [a["id"], b["id"]]}
            return {"reply": "I could not find both people. Use their numbers in the list, for example: compare 1 and 2."}
    if m := re.match(r"why\s+(?:is |was |did |not )?#?(\d+|.+)", low):
        p = person(re.sub(r"\s+(?:not|a|an|excluded|rejected|lower|ranked|fit|here).*$", "", m[1]))
        return {"reply": f"{p['name']}: {p['verdict']}", "open": p["id"]} if p else {"reply": "I could not find that person. Use the number in the list, for example: why 4."}
    if re.match(r"suggest|ideas?$|4$", low):
        return {"reply": "", "ideas": True}
    if m := re.fullmatch(r"(?:turn )?(on|off) (u[1-4]|location|resume language|education|language)", low):
        key = m[2].upper() if m[2][0] == "u" else {"location": "U1", "resume language": "U2", "education": "U3", "language": "U4"}[m[2]]
        off = [k for k in job["off"] if k != key] + ([key] if m[1] == "off" else [])
        return {"reply": f"The company rule “{COMPANY_LABELS[key]}” is {m[1]} for this job. The list is sorted again.", "job": {**job, "off": off}}
    if m := re.fullmatch(r"(r\d+)\s*(?:=|:|to)?\s*(.+)", text, re.I):
        i = criterion(m[1])
        if i is None:
            return {"reply": f"There is no requirement {m[1].upper()}."}
        criteria[i]["text"] = m[2]
        return changed(f"{m[1].upper()} is now: {understand(m[2])['label']}.")
    if m := re.fullmatch(r"(?:-|remove|delete|drop)\s*(.+)", text, re.I):
        i = criterion(m[1])
        if i is None:
            return {"reply": f"“{m[1]}” is not in your requirements."}
        gone = criteria.pop(i)
        return changed(f"Removed: {understand(gone['text'])['label']}.")
    if m := re.fullmatch(r"(\+|~|add|must(?: have)?|nice(?: to have)?|bonus)\s*(.+)", text, re.I):
        group = "nice" if m[1][0] in "~nNbB" else "must"
        rest = m[2]
        if n := re.search(r"\s+as (?:a )?(nice|bonus|must)\S*(?: to have| have)?$", rest, re.I):
            group, rest = "must" if n[1].lower() == "must" else "nice", rest[:n.start()]
        labels = []
        for phrase in split_requirements(rest):
            i = criterion(phrase)
            if i is not None:
                criteria[i]["group"] = group
            else:
                criteria.append({"group": group, "text": phrase})
            labels.append(understand(phrase)["label"])
        return changed(f"Added as {'must-have' if group == 'must' else 'nice-to-have'}: {', '.join(labels)}.")
    if m := re.match(r"(?:who|which (?:people|candidates?)|show (?:me )?(?:people|candidates|everyone|those)?|find)\s*(?:has|have|knows?|speaks?|with|who|did|worked in)*\s+(.+)", low):
        req = understand(m[1])
        if req["kind"] == "skill":
            hits = [p for p in readable if find([t.lstrip("~") for t in (req["label"], *req["terms"])], resumes[p["id"]].text)]
        elif req["kind"] == "language":
            hits = [p for p in readable if resumes[p["id"]].speaks(req["language"])[0] == "yes"]
        else:
            return {"reply": "Add this as a requirement to check it, for example: add " + m[1]}
        return {"reply": f"{len(hits)} of {len(readable)} resumes mention {req.get('language') or req['label']}." + (" " + ", ".join(f"{p['rank']}. {p['name']}" for p in hits) + "." if hits else ""),
                "show": [p["id"] for p in hits]}
    if concept(text) or understand(text)["kind"] != "skill":
        return {"reply": f"Do you want to make this a requirement? Type: add {text}"}
    return {"reply": "I did not understand that. " + HELP}
