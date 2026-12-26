"""The browser version must give the same result as the server version."""
import json
import os
import subprocess
import sys
from pathlib import Path

import samples

ROOT = Path(__file__).parent.parent
SCRIPT = """
import json, sys, bridge
bridge.seed()
call = lambda *a, **k: json.loads(bridge.handle(*a, **k)[2])
print([p["label"] for p in call("GET", "/api/me")["profiles"]])
call("POST", "/api/profile", json.dumps({"name": "hr"}))
sales = "/api/jobs/" + str(next(j["id"] for j in call("GET", "/api/state")["jobs"] if j["title"].startswith("Sales")))
print(json.dumps({p["name"]: p["tier"] for p in call("GET", sales)["people"]}))
call("POST", sales + "/resumes", files=[(n, open(f"{sys.argv[1]}/{n}", "rb").read()) for n in ("Marcus Lee.pdf", "Aisyah_Rahman_CV.docx")])
print([p["tier"] for p in call("GET", sales)["people"]].count("unread"), [(p["name"], p["turn"]) for p in call("GET", sales + "?which=shortlist")["people"]], len(call("GET", "/api/admin")["requests"]))
print(bridge.handle("GET", "/api/jobs/99")[0], len(bridge.handle("GET", sales + "/excel")[2]) > 5000)
job = call("POST", "/api/jobs", fields=json.dumps({"title": "Buyer", "positions": "3", "place": "Malaysia"}))
print(job["title"], job["positions"], job["place"])
"""


def test_bridge_gives_the_same_groups(tmp_path):
    env = {**os.environ, "HR_DATA": str(tmp_path), "HR_COMPANY": str(tmp_path / "none"), "HR_MODEL": str(tmp_path / "none"), "PYTHONPATH": f"{ROOT}/site{os.pathsep}{ROOT}", "PYTHONIOENCODING": "utf-8"}
    samples.make(tmp_path / "cv")
    out = subprocess.run([sys.executable, "-c", SCRIPT, str(tmp_path / "cv")], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
    assert out[0] == "['Employee', 'HR', 'CEO']"
    assert json.loads(out[1]) == {
        "Tan Wei Ling": "good", "Aisyah Rahman": "good", "李明": "maybe", "Marcus Lee": "good",
        "Priya Nair": "no", "Jason Goh": "no", "Nur Hidayah": "few", "Budi Santoso": "no", "scan0001.pdf": "unread"}
    assert out[2] == "1 [('Tan Wei Ling', 'invite')] 4"  # only the scan: PDF and Word files are read
    assert out[3:] == ["404 True", "Buyer 3 Malaysia"]


def test_docs_match_the_app():
    built = {f["path"]: f["text"] for f in json.loads((ROOT / "docs" / "python.json").read_text("utf-8"))}
    for f in (ROOT / "app").glob("*.*"):
        if f.suffix in (".py", ".json"):
            assert built[f"app/{f.name}"] == f.read_text("utf-8"), "Run python build_site.py"
