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
bridge.seed(open("docs/samples.json", encoding="utf-8").read())
print(json.dumps({p["name"]: p["tier"] for p in json.loads(bridge.handle("GET", "/api/jobs/1")[2])["people"]}))
bridge.handle("POST", "/api/jobs/1/resumes", files=[(n, open(f"{sys.argv[1]}/{n}", "rb").read()) for n in ("Marcus Lee.pdf", "Aisyah_Rahman_CV.docx")])
print([p["tier"] for p in json.loads(bridge.handle("GET", "/api/jobs/1")[2])["people"]].count("unread"))
print(bridge.handle("GET", "/api/jobs/99")[0], len(bridge.handle("GET", "/api/jobs/1/excel")[2]) > 5000)
"""


def test_bridge_gives_the_same_groups(tmp_path):
    env = {**os.environ, "HR_DATA": str(tmp_path), "HR_COMPANY": str(tmp_path / "none"), "HR_MODEL": str(tmp_path / "none"), "PYTHONPATH": f"{ROOT}/site{os.pathsep}{ROOT}", "PYTHONIOENCODING": "utf-8"}
    samples.make(tmp_path / "cv")
    out = subprocess.run([sys.executable, "-c", SCRIPT, str(tmp_path / "cv")], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
    assert json.loads(out[0]) == {
        "Tan Wei Ling": "good", "Aisyah Rahman": "maybe", "李明": "maybe", "Marcus Lee": "maybe",
        "Priya Nair": "no", "Jason Goh": "no", "Nur Hidayah": "no", "Budi Santoso": "no", "scan0001.pdf": "unread"}
    assert out[1] == "1"  # only the scan: PDF and Word files are read
    assert out[2] == "404 True"


def test_docs_match_the_app():
    built = {f["path"]: f["text"] for f in json.loads((ROOT / "docs" / "python.json").read_text("utf-8"))}
    for f in (ROOT / "app").glob("*.*"):
        if f.suffix in (".py", ".json"):
            assert built[f"app/{f.name}"] == f.read_text("utf-8"), "Run python build_site.py"
