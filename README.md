# Resume desk

This app sorts resumes for a job and shows the reason for each result. Fixed rules do the work, and the app learns better rules from the decisions of people. It runs on one computer. It needs no AI account, and it sends no resume out. It can take resumes out of Outlook, if you allow that.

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

## The way of a person

1. The rules sort the resumes: *Good fit*, *Maybe*, *Few matches* or *Not a fit*, with the proof.
2. HR, the CEO or an employee puts good people on the **shortlist**. There is one shared shortlist for each job.
3. An employee who knows the work checks the technical details: *technically good*, *not sure* or *not strong enough*. HR can skip this step.
4. The CEO reads the short text and says **I want to meet** or **Not this one**.
5. HR invites the person. The app writes the message, and HR sends it from the own email.

Nobody hands a person over. The next step starts by itself, and each home page shows what waits.

| | Employee | HR | CEO |
|---|---|---|---|
| Sees | the shortlist with the whole resume, and the own desk | a short text first, the own desk and the shortlist | a short text first, the people of HR and the shortlist |
| Does | the technical check | runs the jobs, makes the shortlist, invites | says who to meet |
| Other rules | asks HR | asks the CEO | asks HR |

## One person says yes to a rule

- Everybody can read all rules, all requests and the words on the page **Admin**.
- Everybody can ask for another rule. **HR** says yes or no. When HR asks, the **CEO** says yes or no.
- A person sees the effect of other rules at once, but only on the own desk. After the yes, the rule works for everybody.
- HR sets the rules of a new job alone, until the first resume is there.
- Nobody can delete a job. HR moves it to the archive with a reason, and can open it again.

## The app learns, without AI

- It compares its results with what people choose. When two people or more show the same thing, it proposes a better rule: a must-have that good people do not have, or a skill that they share.
- **This result is wrong** and **Does this sorting help you?** lead to a better rule in a few clicks.
- Mark words in a resume and choose what they count as.
- A new job starts from the needs that the company used for the same kind of job.
- **Admin**, **What I learned** shows every approved rule, who asked for it, why, and how often people decide the same as the app.

## How it feels

- **Home** shows what waits for this person, the requests, and a chair for each position.
- **All people** is the result page of a job: numbers, a summary, the table with filters, the top 3, two people side by side, and why the first ones are first.
- **Quick replies** at the bottom: `1` top 3, `2` compare, `3` Excel, `4` ideas, `+ Mandarin`, `~ Telecom`, `- Excel`, `R2 = 1-3y`, `off U3`, `trainable on`, `why 4`, `who has SAP`.
- **One by one:** first the short text, then the whole resume with a highlighter stroke on each line that proves something. Choose with S, A or N. **Undo** takes the last choice back.

The interface is in `app/static`: five files of JavaScript, one style file and two typefaces with an open license. It has no build step.

## How it decides

1. `reader.py` turns PDF, Word and text files into text. A scan shows as "Could not read".
2. `resume.py` finds the facts: work dates, education, location, languages. It does not use age, gender, race, religion, marital status or nationality.
3. `rules.py` checks each requirement and calculates the score. It keeps the line of the resume that proves each answer.
4. `summary.py` writes the sentences around a result: who the person is, strong points, open points, questions, and the summary of the list. Every sentence comes from the resume or from a check.
5. `pool.py` keeps the shortlist and says whose turn it is. `jobs.py` keeps the requests and who may say yes. `learn.py` proposes better rules.
6. `words.json` holds the words that mean the same, in English and Chinese. People can add words in the app.
7. `model.py` finds lines with a similar meaning when no word matches. It can only say "please check". It cannot decide.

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

## An AI model as a helper, if you want it

The app works without AI. The rules always work first and alone. A connected model helps only where they stop:

- It looks for a line in the resume that answers an open point. A person then says **Yes, it is met** or **This proves nothing**. A line that is not in the resume does not count.
- It reads scanned PDF files (Claude and Gemini only). After that, the rules check the text as usual.
- It writes an invitation, questions or a polite no in a nicer way than the fixed sentences.

Write these lines into a file `.env` beside this file, then start the app again:

| Model | Lines in `.env` |
|---|---|
| Small model on this computer, for example with Ollama or LM Studio | `HR_AI=openai`<br>`HR_AI_URL=http://localhost:11434/v1`<br>`HR_AI_MODEL=qwen3:4b-instruct` |
| Claude. First run `pip install anthropic`. | `HR_AI=claude`<br>`HR_AI_KEY=your-key` |
| Gemini | `HR_AI=gemini`<br>`HR_AI_KEY=your-key` |
| Every other service with the OpenAI format | `HR_AI=openai`<br>`HR_AI_URL=https://…/v1`<br>`HR_AI_MODEL=…`<br>`HR_AI_KEY=your-key` |

**Caution: with a cloud service, the text of the resume leaves the computer.** The app first takes out everything above the first heading, the name, the email address, the phone number, private facts and the references. A scan goes there as a whole file. For real people, first ask the person who looks after data protection. With a free Gemini key, Google can use the text for its own products.

With a model on this computer, nothing leaves it. Small models make mistakes: one of them took “exam planned for March 2027” as proof for a certificate. For this reason, a person confirms each line.

## Settings

| Variable | Use | Default |
|---|---|---|
| `HR_INBOX` | Folder with one subfolder for each job. New files are read automatically. It can be a synced OneDrive folder. | `client-data/app/inbox` |
| `HR_DATA` | Database and stored files | `client-data/app` |
| `HR_COMPANY` | First company rules. After a change in the app, the app uses its own copy. | `client-data/company.json` |
| `HR_LOGIN` | `on`: people sign in with an account | off on this computer, always on for a server |
| `HR_AI` | `claude`, `gemini` or `openai` (every service with this format, also on this computer) | off |
| `HR_AI_KEY`, `HR_AI_MODEL`, `HR_AI_URL` | The key, the model and the address. Claude and Gemini need only the key. | |
| `HR_AI_SECONDS` | How long the app waits for the model | `180` |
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
