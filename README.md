# Resume desk

This app sorts resumes for a job and shows the reason for each result. It runs on one computer. It sends no resume out and needs no AI account. It can take resumes out of Outlook, if you allow that.

## Start

You need Python 3.11 or later.

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.model              # one time: downloads the small language model (90 MB)
python -m app.server
```

Open http://localhost:8000. The window where the app started shows a setup code. Use it to make the first account.

To make invented resumes for a demo: `pip install -r requirements-dev.txt`, then `python samples.py demo-resumes`

To install it on a server or in Microsoft Teams, read [INSTALL.md](INSTALL.md).

## How it feels

- **Home** shows the pile of resumes that wait, and a chair for each position.
- **One by one:** the resume lies on the desk, with a highlighter stroke on each line that proves something. Choose **Shortlist** (S), **Ask first** (A) or **Not now** (N). **Undo** takes the last choice back.
- **Everyone** shows all people in columns, and the needs of the job as one sentence. Drag a need to make it more or less important.
- **Teach:** mark words in a resume and choose what they count as. The app uses them for all your resumes.

The interface is in `app/static`: `desk.js`, `desk.css` and two typefaces with an open license. It has no build step.

## Who sees what

- **Jobs** are shared. All HR people can add, change and copy them.
- **Resumes, results and added words** are private to each HR person.
- **The shortlist** goes to management. A person is on it only after HR sends them there.
- **Open positions** shows all jobs to HR and management, with numbers only.
- Nobody can delete a job. HR moves it to the archive when all its positions are filled, and can open it again.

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

- **Good fit:** all company rules and all must-haves are met.
- **Maybe:** something is not clear. The app gives the questions to ask.
- **Few matches:** none of the must-haves is clear, or the resume does not mention more than half of them. Nothing is proved against the person.
- **Not a fit:** the resume shows that a company rule or a must-have is not met.

The points only set the order inside a group. For a job without must-haves, 80 points give *Good fit* and less than 60 give *Few matches*.
A need that a resume cannot answer, such as "willing to travel", gives a question and never changes the result.

## Settings

| Variable | Use | Default |
|---|---|---|
| `HR_INBOX` | Folder with one subfolder for each job. New files are read automatically. It can be a synced OneDrive folder. | `client-data/app/inbox` |
| `HR_DATA` | Database and stored files | `client-data/app` |
| `HR_COMPANY` | First company rules. After a change in the app, the app uses its own copy. | `client-data/company.json` |
| `PORT` | Port | `8000` |
| `HR_HOST` | Address where the app answers | `127.0.0.1`, this computer only |
| `HR_HTTPS` | Set to `1` behind a proxy that gives https | off |
| `HR_MS_TENANT`, `HR_MS_CLIENT_ID`, `HR_MS_SECRET` | The Outlook connection. See [INSTALL.md](INSTALL.md#connect-outlook). | off |
| `HR_MAIL_EVERY` | Minutes between two looks into the mailboxes | `5` |

You can also write these settings to a file `.env` beside this file. Git ignores it.

## Version without a server

`docs/` holds the same app as a page that runs fully in the browser. It uses [Pyodide](https://pyodide.org). GitHub Pages can serve this folder.

- Files that a person adds stay in that browser. They are gone when the page closes or reloads.
- The small language model and the resume folders are not in this version.
- After a change in `app/` or `site/`, run `python build_site.py`.

## Test

```
pip install -r requirements-dev.txt
python -m pytest
node tests/browser.mjs           # needs Playwright: uses the app with real key presses and mouse clicks
```
