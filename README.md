# Resume desk

This app sorts resumes for a job and shows the reason for each result. It runs on one computer. It needs no AI account, and it sends no resume out. It can take resumes out of Outlook, if you allow that.

## Start

You need Python 3.11 or later.

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.model              # one time: downloads the small language model (90 MB)
python -m app.server
```

Open http://localhost:8000 and click a profile: **Employee**, **HR** or **CEO**. There is no sign-in for now. The switch in the top bar shows the same place with other eyes.
**Fill the desk with examples** gives each profile invented jobs and people. To start again with an empty desk, stop the app and use another data folder: `HR_DATA=test-2 python -m app.server`

Without sign-in, only this computer can open the app. On a server the sign-in is always on. To use it here too: `HR_LOGIN=on python -m app.server`. The first account takes over the desk of the profile HR.

To make the invented resumes as PDF and Word files: `pip install -r requirements-dev.txt`, then `python samples.py demo-resumes`

To install it on a server or in Microsoft Teams, read [INSTALL.md](INSTALL.md).

## The three profiles

| | Employee | HR | CEO |
|---|---|---|---|
| Resumes and results | own desk | own desk, and people from employees | only the people that HR chose |
| Jobs | asks for a job or a change | makes and changes jobs for everybody | says yes or no to requests |
| Other rules for a job | tries them alone, then asks for a yes | tries them alone, then shares them | |
| A good person | **Send to HR** | **Shortlist**: the CEO sees the person | **I want to meet** or **Not this one** |

- One yes is enough, from HR or from the CEO. Each job keeps its history.
- Nobody can delete a job. HR moves it to the archive with a reason, and can open it again.
- Words that HR adds work for everybody. Words of an employee work only for that employee.

## How it feels

- **Home** shows the pile of resumes that wait, the requests, and a chair for each position.
- **All people** is the result page of a job: numbers, a summary, the table with filters, the top 3, two people side by side, and why the first ones are first. Click a row to see the proof, the strong points, the open points and the questions.
- **Quick replies** at the bottom: `1` top 3, `2` compare, `3` Excel, `4` ideas, `+ Mandarin`, `~ Telecom`, `- Excel`, `R2 = 1-3y`, `off U3`, `trainable on`, `why 4`, `who has SAP`.
- **One by one:** the resume lies on the desk, with a highlighter stroke on each line that proves something. Choose with S, A or N. **Undo** takes the last choice back.
- **Teach:** mark words in a resume and choose what they count as.
- **Words** shows all words that mean the same, in English and Chinese, by department. It also makes a rules file for Microsoft Copilot.

The interface is in `app/static`: four files of JavaScript, one style file and two typefaces with an open license. It has no build step.

## How it decides

1. `reader.py` turns PDF, Word and text files into text. A scan shows as "Could not read".
2. `resume.py` finds the facts: work dates, education, location, languages. It does not use age, gender, race, religion, marital status or nationality.
3. `rules.py` checks each requirement and calculates the score. It keeps the line of the resume that proves each answer.
4. `summary.py` writes the sentences around a result: who the person is, strong points, open points, questions, and the summary of the list. Every sentence comes from the resume or from a check.
5. `words.json` holds the words that mean the same, in English and Chinese. HR can add words in the app.
6. `model.py` finds lines with a similar meaning when no word matches. It can only say "please check". It cannot decide.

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
With **Also people who can learn the job**, a person who misses something is *Maybe* when the resume shows that they learn: a finished course, a training job, "fast learner". Never when the resume says "no experience" or a company rule is not met.

A need that a resume cannot answer, such as "willing to travel", gives a question and never changes the result.

## A second opinion from Gemini, if you want it

The app works without an AI service. With a key for the Gemini API, HR and employees also see the button **Ask Gemini**:

- Gemini looks for a line in the resume that answers an open point. A person then says **Yes, it is met** or **This proves nothing**.
- Gemini reads scanned PDF files. After that, the fixed rules check the text as usual.
- Gemini never changes a result. A line that is not in the resume does not count.

**Caution: the text of the resume goes to Google.** The app first takes out everything above the first heading, the name, the email address, the phone number, private facts and the references. A scan goes there as a whole file. With a free key, Google can use the text for its own products. Do not use a free key for real people.

1. Make a key for the Gemini API in Google AI Studio.
2. Write this line into the file `.env` beside this file: `HR_GEMINI_KEY=your-key`
3. Start the app again.

## Settings

| Variable | Use | Default |
|---|---|---|
| `HR_INBOX` | Folder with one subfolder for each job. New files are read automatically. It can be a synced OneDrive folder. | `client-data/app/inbox` |
| `HR_DATA` | Database and stored files | `client-data/app` |
| `HR_COMPANY` | First company rules. After a change in the app, the app uses its own copy. | `client-data/company.json` |
| `HR_LOGIN` | `on`: people sign in with an account | off on this computer, always on for a server |
| `HR_GEMINI_KEY` | Key for the Gemini API. Without it, no text goes to Google. | off |
| `HR_GEMINI_MODEL` | Gemini model | `gemini-flash-latest` |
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
