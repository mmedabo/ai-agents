# Resume desk

This app sorts resumes for a job and shows the reason for each result. It runs on one computer. It sends no data out and needs no AI account.

## Start

You need Python 3.11 or later.

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.model              # one time: downloads the small language model (90 MB)
python -m app.server
```

Open http://localhost:8000.

To make invented resumes for a demo: `python samples.py demo-resumes`

**Caution:** The app has no login. It answers only on the same computer. Add a login before you put it on a server.

## How it decides

1. `reader.py` turns PDF, Word and text files into text. A scan shows as "Could not read".
2. `resume.py` finds the facts: work dates, education, location, languages. It does not use age, gender, race, religion, marital status or nationality.
3. `rules.py` checks each requirement and calculates the score. It keeps the line of the resume that proves each answer.
4. `words.json` holds the words that mean the same, in English and Chinese. HR can add words in the app.
5. `model.py` finds lines with a similar meaning when no word matches. It can only say "please check". It cannot decide.

| Part of the score | Points |
|---|---|
| Must-haves | 50 |
| Nice-to-haves | 30 |
| Work background | 20 |

If a job has no nice-to-haves, the other parts share the 100 points.

- **Good fit:** 80 or more, all company rules met, all must-haves met.
- **Maybe:** 60 or more, or all must-haves met or nearly met.
- **Not a fit:** the resume shows that a company rule or a must-have is not met, or the score is below 60.

## Settings

| Variable | Use | Default |
|---|---|---|
| `HR_INBOX` | Folder with one subfolder for each job. New files are read automatically. It can be a synced OneDrive folder. | `client-data/app/inbox` |
| `HR_DATA` | Database and stored files | `client-data/app` |
| `HR_COMPANY` | First company rules. After a change in the app, the app uses its own copy. | `client-data/company.json` |
| `PORT` | Port | `8000` |

## Version without a server

`docs/` holds the same app as a page that runs fully in the browser. It uses [Pyodide](https://pyodide.org). GitHub Pages can serve this folder.

- Files that a person adds stay in that browser. They are gone when the page closes or reloads.
- The small language model and the resume folders are not in this version.
- After a change in `app/` or `site/`, run `python build_site.py`.

## Test

```
python -m pytest
```
