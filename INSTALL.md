# Put the app online

There are two ways. Both give the full app, with login, Outlook and saved data.

- **A: Render**, a hosting service. You need no server and no domain name.
- **B: Your own server.** Use this when the data must stay on a server of the company.

# A: Render

1. Open this link and sign in: https://render.com/deploy?repo=https://github.com/mmedabo/ai-agents/tree/claude/great-mendel-l26gec
2. Add a payment card. The free plan cannot keep data.
3. Check the region (Singapore) and the price, then start. The first build takes some minutes.
4. Open the service `resume-desk`, then **Logs**. Copy the setup code.
5. Open the address at the top of the page. It ends in `.onrender.com`. Make the first account with the setup code.
6. Make a job, click **Company rules**, and set the countries and languages of your company.

For Outlook, follow [Connect Outlook](#connect-outlook). Write the three values in **Environment** and not in a file `.env`. The redirect address is the address of the app, then `/api/outlook/back`.

To get a new version, click **Manual Deploy**. The data stays.

**Caution:** Render is another company. Tell the applicants and the client where the data is, if your privacy rules ask for this.

# B: Your own server

This guide is for the IT administrator. The app needs one small server.

## What you need

- A Linux server with 2 processors, 4 GB of memory and 20 GB of disk. A GPU is not necessary.
- Docker with Docker Compose.
- A domain name for the app, for example `hr.example.com`.
- Internet access during the installation. The build downloads the Python packages and the language model.

**Caution:** The app holds personal data. Put it only on a server that your company controls. Encrypt the disk and the backups.

## Start the app

1. Point the domain name to the server.
2. Open ports 80 and 443. The certificate service must reach the server from the internet.
3. Copy this repository to the server and go into its folder.
4. Write the domain name to the settings file:
   ```
   echo "HR_DOMAIN=hr.example.com" > .env
   ```
5. If you have a `company.json` file, make a folder `data` and copy the file into it.
6. Start the app:
   ```
   docker compose up -d --build
   ```
7. Read the setup code:
   ```
   docker compose logs app
   ```
8. Open `https://hr.example.com`. Make the first account with the setup code.
9. Click your name, then **People who can sign in**. Add the other people.

| Type of person | What this person can do |
|---|---|
| HR, and adds people | Works as HR. Adds and removes people. |
| HR | Makes and changes jobs for everybody. Sees only their own resumes and results, and the people that employees send. |
| Employee | Sorts own resumes with the shared rules. Asks for new jobs and other rules. Sends people to HR. |
| May connect Outlook (a check box, for HR people and employees) | Connects a mailbox, so that resumes come by themselves. It is off until you switch it on. |
| Management | Follows the open positions. Sees only the people that HR sent to the shortlist, and says who to meet. Says yes or no to requests. |

## Add the app to Microsoft Teams

**Caution:** The server must have a public address. Teams is a public site, and browsers can block a page from a private office address inside it.

1. Make the Teams file on a computer with Python:
   ```
   python teams/make_app.py hr.example.com "Example Company"
   ```
2. Open the Teams admin center. Go to **Teams apps**, then **Manage apps**.
3. Upload `teams/resume-desk-teams.zip`.
4. Allow the app for the HR and management people.

People sign in with their app password. Sign-in with the Microsoft account is not built yet.
Safari can block the sign-in inside Teams on the web. Use the Teams desktop app, Edge or Chrome.

## Connect Outlook

HR people can let the app take resumes out of one Outlook folder. The app can only read mail. It cannot send, change or delete it.

### 1. Register the app at Microsoft (one time, IT administrator)

1. Open https://entra.microsoft.com. Go to **App registrations**, then **New registration**.
2. Name: `Resume desk`. Account type: **this organizational directory only**.
3. Redirect URI: select **Web**. Type the address of the app, then `/api/outlook/back`:
   - On the server: `https://hr.example.com/api/outlook/back`
   - For a test on your own computer: `http://localhost:8000/api/outlook/back`
4. Copy the **Application (client) ID** and the **Directory (tenant) ID**.
5. Go to **Certificates & secrets**. Make a **New client secret** and copy its **Value** at once. Microsoft shows it only one time.
6. Go to **API permissions**, **Add a permission**, **Microsoft Graph**, **Delegated permissions**. Add `Mail.Read`. For a shared mailbox, also add `Mail.Read.Shared`.
7. If your company does not let people give permissions themselves, click **Grant admin consent**.

**Caution:** Use **Delegated** permissions, not **Application** permissions. Application permissions can open every mailbox in the company.

### 2. Tell the app

Add these lines to the file `.env`, then start the app again:

```
HR_MS_TENANT=the directory ID
HR_MS_CLIENT_ID=the client ID
HR_MS_SECRET=the secret value
```

The secret has an end date. Make a new one before that date, or the mail reading stops.

To test with a personal outlook.com account, register the app for **any organizational directory and personal Microsoft accounts**, and use `HR_MS_TENANT=common`.

### 3. Allow people

On your own computer without sign-in, there is nothing to allow: open the profile **HR**, then click **Outlook** at the top of the first page.

With sign-in:

1. Click your name, then **People who can sign in**.
2. Select **May connect Outlook** for each person who needs it. If you clear it, the app forgets that mailbox at once.
3. That person clicks their name, then **Outlook**, signs in at Microsoft, and chooses a folder.

In Outlook, make a rule that moves the emails from the job portals to one folder, for example `Resumes`. The app then never reads other mail.

The app looks into the folder every 5 minutes. To look every minute, add `HR_MAIL_EVERY=1` to `.env`. When a resume arrives, the page shows a message and a number in the browser tab. If you allow notifications, your computer tells you too, while the page is open.

### What happens with each file

| The file | What the app does |
|---|---|
| A resume, and the email names an open job | Puts it on the desk for that job |
| A resume, and you have only one open job | Puts it on the desk for that job |
| A resume, but the job is not clear | Asks you on the home page |
| Not a resume, or another file type | Does not keep it. It is in the list "files that I did not use" |

In a folder of your own, the app reads every email of the last 60 days. In the Inbox, it reads the emails from the start that you chose.

The app reads attachments only. If a portal sends a link and no file, set the portal to send the resume, or download the file.

## Daily resumes from a folder

Each job has a folder in `data/inbox`. New files go to the person who made the job. **Job settings** shows the folder.

## Back up

Stop the app, copy the folder `data`, then start the app:

```
docker compose stop app && cp -a data /your/backup/place && docker compose start app
```

## Update

```
git pull && docker compose up -d --build
```
