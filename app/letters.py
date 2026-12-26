"""Short messages to a person: an invitation, questions, a polite no. These fixed sentences always work.
When a model is connected, it can write the same facts in a nicer way. It never gets the name, and a person reads every message before it goes out."""
from . import ai

KINDS = ("invite", "ask", "no")
TASK = """You write short emails for the HR department of a company. Write in simple, friendly and correct English, in the active voice.
Use only the facts that you get. Never invent a fact, a date, a place, a salary or a name. Write [name] for the person and [date] where a date is necessary.
No more than 120 words. Answer with the email only: first a line that begins with "Subject: ", then an empty line, then the text. End with "Kind regards"."""
WISH = {"invite": "Invite the person to a first meeting, and ask which date is good.", "ask": "Ask these questions before the next step. A short answer by email is enough.",
        "no": "Say politely that the company goes on with other people for this position. Give no reason, and thank the person for the time."}


def plain(kind: str, person: dict, job: dict) -> dict:
    """The message in fixed sentences: {subject, text}."""
    title, asks = job["title"], [q for q in person["asks"][:4]]
    questions = "\n".join(f"{n}. {q}" for n, q in enumerate(asks, 1))
    thanks = f"thank you for your application for the position {title}."
    caught = f" One line in your resume caught our attention: “{person['top']}”." if person["met"] and person["top"][:1].isascii() and "Nothing that" not in person["top"] else ""
    text = {
        "invite": f"{thanks}{caught}\n\nWe would like to meet you. Which of these dates is good for you?\n- [date]\n- [date]" + (f"\n\nWe also have a question for you:\n{questions}" if len(asks) == 1 else f"\n\nWe also have some questions for you:\n{questions}" if asks else ""),
        "ask": f"{thanks} Before the next step, we have {'one question' if len(asks) == 1 else 'some questions'}:\n\n{questions or '1. When can you start?'}\n\nA short answer by email is enough.",
        "no": f"{thanks} We read your resume carefully. For this position, we go on with other people.\n\nThank you for your time and your interest. We wish you all the best."}[kind]
    return {"subject": {"invite": f"Your application: {title}", "ask": f"A question about your application: {title}", "no": f"Your application: {title}"}[kind], "text": f"Dear {person['name']},\n\n{text}\n\nKind regards"}


def nicer(kind: str, person: dict, job: dict) -> dict:
    """The same facts, written by the model."""
    facts = [f"The position: {job['title']}" + (f" in {job['place']}" if job["place"] else ""), f"Your task: {WISH[kind]}"]
    if kind == "invite" and person["strong"]:
        facts.append("What the company likes in the resume: " + "; ".join(person["strong"][:2]))
    if kind != "no" and person["asks"]:
        facts.append("Questions for the person: " + " ".join(person["asks"][:4]))
    first, _, rest = ai.write(TASK, "\n".join(facts)).replace(person["name"], "[name]").partition("\n")
    subject = first.split(":", 1)[1].strip() if first.lower().startswith("subject:") else ""
    text = (rest if subject else f"{first}\n{rest}").strip().replace("[name]", person["name"])
    return {"subject": subject or f"Your application: {job['title']}", "text": text}
