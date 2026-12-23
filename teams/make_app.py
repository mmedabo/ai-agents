"""Make the file that an IT administrator uploads to Microsoft Teams.

python teams/make_app.py hr.example.com "Example Company"
"""
import json
import re
import sys
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).parent


def manifest(domain: str, company: str) -> dict:
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", domain):
        raise SystemExit("Give the domain only, for example: hr.example.com")
    site = f"https://{domain}"
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/teams/v1.23/MicrosoftTeams.schema.json",
        "manifestVersion": "1.23",
        "version": "1.0.0",
        "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, domain)),  # the same domain always gives the same app
        "developer": {"name": company[:32], "websiteUrl": site, "privacyUrl": site, "termsOfUseUrl": site},
        "name": {"short": "Resume desk", "full": "Resume desk"},
        "description": {"short": "Sorts resumes for each job and shows the reasons.",
                        "full": "HR adds resumes for a job. The app sorts them with fixed rules and shows the proof in each resume. Management follows the open positions and the shortlist."},
        "icons": {"color": "color.png", "outline": "outline.png"},
        "accentColor": "#23408E",
        "staticTabs": [{"entityId": "desk", "name": "Resume desk", "contentUrl": f"{site}/?teams=1", "websiteUrl": site, "scopes": ["personal"]}],
        "validDomains": [domain],
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    out = HERE / "resume-desk-teams.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(sys.argv[1].lower(), sys.argv[2]), indent=2))
        z.write(HERE / "color.png", "color.png")
        z.write(HERE / "outline.png", "outline.png")
    print("Made", out)
