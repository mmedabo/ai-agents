# Install on a server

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
5. Make the data folder. The app runs as user 1000, so this user must own the folder:
   ```
   mkdir -p data && sudo chown 1000 data
   ```
6. If you have a `company.json` file, copy it to `data/company.json`.
7. Start the app:
   ```
   docker compose up -d --build
   ```
8. Read the setup code:
   ```
   docker compose logs app
   ```
9. Open `https://hr.example.com`. Make the first account with the setup code.
10. Click your name, then **People who can sign in**. Add the other people.

| Type of person | What this person can do |
|---|---|
| HR, and adds people | Works as HR. Adds and removes people. |
| HR | Sees and changes all jobs. Sees only their own resumes and results. |
| Sees the shortlist only | Follows the open positions. Sees only the people that HR sent to the shortlist. Changes nothing. |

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
