# Jobx: send job application emails with OpenCode + Nemotron

You paste a job description (or a link to it). The AI then:

- checks that you haven't already applied for that job,
- picks the right resume and can tailor it,
- writes the email in your chosen style,
- shows you the email and sends it only after you say yes.

After that, it:

- checks your inbox every day for replies,
- reminds you to follow up,
- finds applications you sent from your phone and the ones you made on job sites (LinkedIn, Workday, Unstop...),
- tracks interview rounds and your selection result,
- shows everything on a dashboard.

**Cost: free.** Mail goes through your own Gmail account. Everything else runs on your computer.
**Safety:** it asks before every step, and it never sends an email until you have seen it and approved it.

---

## Contents
1. [What you need](#1-what-you-need)
2. [Setup (one time, about 15 minutes)](#2-setup-one-time-about-15-minutes)
3. [Applying for a job](#3-applying-for-a-job)
4. [All commands](#4-all-commands)
5. [Daily status check](#5-daily-status-check)
6. [Dashboard](#6-dashboard)
7. [Resumes (PDF and Word)](#7-resumes-pdf-and-word)
8. [How it learns and gets better](#8-how-it-learns-and-gets-better)
9. [Folder layout and command line](#9-folder-layout-and-command-line)
10. [Problems and fixes](#10-problems-and-fixes)
11. [Privacy and safety](#11-privacy-and-safety)
12. [Projects from your GitHub](#12-projects-from-your-github)
13. [Moving to a new computer](#13-moving-to-a-new-computer)
14. [Backups](#14-backups)
15. [Uploading Jobx to GitHub](#15-uploading-jobx-to-github-what-stays-private)

---

## 1. What you need

| Thing | Check it with | Install if missing (Ubuntu) |
|---|---|---|
| OpenCode | `opencode --version` | `curl -fsSL https://opencode.ai/install \| bash` |
| Nemotron in OpenCode (NVIDIA provider) | `opencode models nvidia \| grep nemotron-3-ultra` | see step 2.1 |
| Python 3 | `python3 --version` | `sudo apt install python3` |
| python-docx (for Word files) | `python3 -c "import docx"` | `sudo apt install python3-docx` |
| LibreOffice (for PDF files) | `soffice --version` | `sudo apt install libreoffice-writer` |
| pdftotext (to read PDF resumes) | `pdftotext -v` | `sudo apt install poppler-utils` |
| A Gmail account with 2-Step Verification | - | see step 2.2 |

**Which email accounts work**
- **Gmail (personal)**: everything works.
- **Google Workspace (college / company Gmail)**: works if your admin allows App Passwords. If https://myaccount.google.com/apppasswords says it is not available, use a personal Gmail.
- **Outlook, Yahoo, Zoho...**: sending and reply checking work (set `SMTP_HOST` / `IMAP_HOST` in `.env`). Finding applications you sent from your phone and the recruiter-email list need Gmail, so they are skipped.
- Job emails are recognised in **English**.
- Salary in emails is written in the currency you put in `profile.md` (₹ LPA style for Indian Rupees).

---

## 2. Setup (one time, about 15 minutes)

### 2.0 Get Jobx
```bash
git clone https://github.com/<user>/jobx.git Jobx
cd Jobx
```
All commands below are run inside this `Jobx` folder.

### 2.1 Connect Nemotron (skip if it already works)
1. Get a free API key at https://build.nvidia.com (sign in, open any model, click "Get API Key").
2. Run `opencode auth login`, choose **NVIDIA**, and paste the key.
3. Check it: `opencode models nvidia | grep nemotron-3-ultra` should print
   `nvidia/nvidia/nemotron-3-ultra-550b-a55b`.

This project already uses that model (set in `opencode.json`).

### 2.2 Make a Gmail App Password
This lets the project send email and read replies. It does **not** use your normal Gmail password.

1. Turn on 2-Step Verification: https://myaccount.google.com/security
2. Open https://myaccount.google.com/apppasswords
3. Type a name such as `Jobx` and click **Create**.
4. Copy the 16-letter password it shows. You will only see it once.

### 2.3 Put your login in the `.env` file
```bash
cd Jobx
cp .env.example .env
nano .env
```
Fill in these lines (spaces in the App Password are fine):
```
SMTP_USER=yourname@gmail.com
SMTP_PASS=abcd efgh ijkl mnop
FROM_NAME=Your Full Name
```
Save and exit: `Ctrl+O`, `Enter`, `Ctrl+X`.

> `.env` holds your password. Never share it or upload it anywhere. The AI is blocked from reading it.

### 2.4 Test the connection (sends nothing)
```bash
python3 scripts/send_mail.py --check
```
You should see:
```
OK: SMTP login works for yourname@gmail.com. Nothing was sent.
OK: IMAP login works (daily reply check can read your inbox).
```
If you see an error, go to [Problems and fixes](#10-problems-and-fixes).

### 2.5 Fill in your profile
```bash
cp profile.example.md profile.md
nano profile.md
```
Fill in every line you can: name, phone, LinkedIn, GitHub, portfolio, experience, notice period, salary, projects, and your email signature.
The AI only uses facts from this file and your resume. Anything you leave out, it won't mention.

### 2.6 Set up your resume
```bash
cd Jobx
opencode
```
Inside OpenCode type:
```
/resume
```
Choose **"Set up my master resume"**. You can:
- **Import** your current resume: put your PDF or Word file in the `resume/` folder first, then give the AI its name, or
- **Fill it in step by step**: the AI asks you section by section.

This creates `resume/master.md`, your full resume with everything you have done.

### 2.7 Make one folder for each kind of job
Still in `/resume`, choose **"Make or update a resume for a position folder"**, for example *Data Analyst* or *Python Developer*.
The AI builds a focused one-page resume for that role:
```
positions/Data Analyst/resume.md                <- source you can edit
positions/Data Analyst/Your_Name_Resume.pdf     <- attached to emails
positions/Data Analyst/Your_Name_Resume.docx    <- Word version
```
You can also make folders by hand: make a folder in `positions/` (e.g. `positions/Python Developer/`) and put your resume PDF inside. Then type **`/notes Python Developer`** in OpenCode: it reads that resume and writes the folder's `notes.md` (which jobs it fits, skills and projects to stress). You see it and approve it first. Jobx uses these notes to pick the right folder for each job; without them it only has the folder name.

> **Starting from the example:** instead of `/resume` you can copy `resume/master.example.md` to `resume/master.md`
> and replace the example text with your own.

### 2.8 (Optional) Add example emails you like
Put 3 to 5 good emails as `.txt` files in `examples/`. The AI copies their tone.

### 2.9 Turn on the daily check
```bash
bash scripts/install_daily.sh
```
This adds two small timers to your user account (no admin password): the daily inbox check at 10:00 and a 5-minute check for scheduled emails. See [section 5](#5-daily-status-check).

### 2.10 Fill the tracker from Gmail
```bash
python3 scripts/dashboard.py
```
The first time, the dashboard asks **how far back** to read your Gmail (3 months, 6 months, 1 year, 2 years or a date). It finds the applications you already sent (from Jobx, your phone or Gmail web), the ones you made on job sites, replies, interviews and recruiter emails. It only reads Gmail; it never changes or deletes anything.

**Setup is done.**

---

## 3. Applying for a job

```bash
cd Jobx
opencode
```
Type `/apply` and paste the job description (with the recruiter's email in it) or a link:
```
/apply We are hiring a Data Analyst at Acme ... send your CV to hr@acme.com
```
The AI then goes step by step. **You answer each step by ticking options:**

| Step | What happens |
|---|---|
| 1. Understand the JD | Shows company, role, email and top skills. **Checks whether you already applied** (company + position + email). |
| 2. Folder | Recommends the best position folder. You confirm or pick another. |
| 3. Resume | Attach it as it is, tailor a copy for this job (PDF or Word), or attach none. |
| 4. Style | **Short** (80 to 120 words), **Descriptive** (180 to 250 words) or **Customized**. It recommends one based on your past replies. |
| 5. What to include | Tick boxes: LinkedIn, GitHub, portfolio, phone, projects, notice period, salary, job ID, CC... |
| 6. Preview | Shows the full email with a quality check line. You choose **Send now / Schedule for later / Save as Gmail draft / Change something / Rewrite / Cancel**. |
| 7. Send | OpenCode asks one final "Allow?". Then it is sent, scheduled or saved as a draft (see below), and saved in the tracker. |

### When the JD asks for something
If the JD says "share your best prompt engineering examples", "answer: why us?" or "use this subject line", Jobx lists these **JD asks** in step 1 and makes sure the email answers each one. For examples or answers you choose the source:
- your saved examples in `samples/` (e.g. `samples/prompt-engineering.md`, fill it with prompts you really used),
- the real prompt or code from your GitHub repo,
- a draft from your real projects (marked DRAFT until you approve it; it never invents results),
- or you type it.

Short answers go in the email under their own label. Longer ones become an attached PDF (`document` tool), or both. Approved answers can be saved to `samples/` so the next job reuses them.

### Schedule for later
Pick a time (tomorrow 9:30 AM is suggested, since recruiters read email in the morning) or type your own.
**Gmail sends it, so your laptop can be off.** Until then it waits in **Gmail > Drafts** (resume attached) with a label like `Jobx-Scheduled/2026-11-27 09.30 +0530`. It goes out within 5 minutes of that time.

Scheduled emails show on the dashboard under **Scheduled & drafts**. You can **Send now**, **Change time** or **Cancel** there, or in `/status`. Cancelling only removes the label; the email stays in Drafts as a normal draft.

> Why not Gmail's own "Schedule send" button? Google does not let any program use it (no API for it). The small free script below does the same job on Google's servers.

#### One-time setup: "Schedule with Gmail" (5 minutes, free)
1. Open https://script.google.com and sign in with the **same Gmail** you put in `.env`.
2. Click **New project**. Delete the sample code.
3. Open `scripts/gmail_scheduler.gs` from this folder, copy all of it, paste it in, and press **Save** (the disk icon).
4. In the function menu at the top pick **setup**, then press **Run**.
5. Google asks for permission ("Review permissions" > your account > Advanced > Go to project > Allow). It needs access to your Gmail to send the drafts. The script runs in your own Google account; no one else gets access.
6. Done. It now checks every 5 minutes. (To stop it: pick **stop** and press **Run**.)

To test it, schedule an application to your own address 10 minutes ahead and check your inbox.

If the script is not set up, Jobx tells you and offers two other ways:
- **Save as Gmail draft**, then in the Gmail app open the draft, tap **⋮ > Schedule send**.
- **Schedule on this laptop**: the laptop sends it (only while it is on; if it was off, as soon as it is back on).

### Save as Gmail draft
Jobx puts the complete email into **Gmail > Drafts**: recipient, subject, text and the resume PDF attached. Nothing is sent. Open Gmail on your phone or the web, check it and press Send. On the next inbox check, Jobx sees it in your Sent folder and adds it to the tracker with the right company, position and style.

Everything for that job is saved in `applications/YYYY-MM-DD_Company_Role/`: the JD, the email, the tailored resume and a copy of the sent mail.

---

## 4. All commands

Type these inside OpenCode (started in the `Jobx` folder):

| Command | What it does |
|---|---|
| `/apply <JD text or link>` | Write and send a new application |
| `/followup` | Write follow-ups for emails with no reply after 6 days. They go in the same email thread. Max 2 per job. |
| `/status` | Check the inbox now, see all applications, change a status by hand, **retry failed emails**, see or cancel **scheduled emails** |
| `/resume` | Create, tailor, review or export a resume as PDF and/or Word |
| `/notes <folder>` | Write `notes.md` for a position folder from the resume inside it |
| `/dashboard` | Open the analytics dashboard |

Press **Tab** in OpenCode to switch between the two agents: **jobmail** (emails) and **resume** (resumes).

### Statuses

| Status | Meaning |
|---|---|
| sent | Sent, waiting for a reply |
| followed_up | You sent at least one follow-up |
| replied | They answered (not clearly an interview or a rejection) |
| interview | They want an interview, call, test or assignment |
| offer | Job offer |
| rejected | They said no |
| no_response | No reply after 30 days, or after 2 follow-ups and 14 more days |
| bounced | The email address doesn't exist |
| failed | The email could not be sent (the error is saved; retry from `/status`) |
| withdrawn | You set this yourself if you're no longer interested |
| not_relevant | You set this: not your field, wrong location, salary too low... (with an optional reason) |
| other | You set this: fraud, asked you to pay, fake recruiter... (with a reason) |

### What the AI can do (its tools)

The AI works only through these tools. The ones marked **asks** show you what they will do and wait for your OK.

| Tool | What it does | |
|---|---|---|
| `send_email` | Sends an application or follow-up (with the resume attached) and saves it in the tracker | asks |
| `schedule_email` | Schedules an email (Gmail sends it, or this laptop) | asks |
| `save_draft` | Puts the finished email in Gmail Drafts | asks |
| `tracker_check` | Have you applied to this company / position / address before? | |
| `tracker_list`, `tracker_show`, `tracker_due`, `tracker_insights` | Read the tracker, follow-ups due, what works best | |
| `tracker_update` | Changes a status by hand | asks |
| `tracker_refresh` | Checks the inbox now | asks |
| `tracker_scheduled`, `tracker_cancel_scheduled` | Lists, moves or cancels scheduled emails | cancel asks |
| `tracker_progress`, `tracker_outcome` | Selection result and interview rounds | outcome asks |
| `resume_build` | Builds a resume Markdown file into PDF / Word | asks |
| `document` | Turns an answer (e.g. prompt examples) into a PDF / Word attachment | asks |
| `learn` | Saves a lesson from your edit | asks |
| `github_sync`, `github_rank`, `github_project` | Reads your GitHub repos and ranks them for a job | sync asks |

It can also read files in the project (never `.env`), fetch a job link you give it, and run commands; editing files, web fetches and commands always ask first. These rules are in `opencode.json`.

---

## 5. Daily status check

After step 2.9, every day at **10:00** (or when you next start the PC, if it was off) it:
- reads your inbox (read-only; it never deletes or marks anything),
- finds replies and sets each one to replied, interview, rejected, offer or bounced,
- marks old applications with no reply as no_response,
- lists follow-ups that are due,
- finds **job applications you sent from your phone or Gmail web** and adds them (see below),
- finds **emails recruiters sent you first** (outreach, interview invites, "application received"),
- writes `applications/daily_report.md` and shows a desktop notification.

A second timer checks every 5 minutes for **scheduled emails** that are due and sends them.

### Older emails (history)
**First start** (new install, new computer, or an empty tracker): the dashboard asks how far back to read Gmail
(3 months, 6 months, 1 year, 2 years, or a date you pick). Replies are watched over that whole period.
Without the dashboard, the first check imports the last 90 days. On the dashboard, pick a longer **date range** (Custom, or **All time** = one year back) and Jobx imports that period from Gmail by itself. This takes about a minute. It only happens once per period.
Command line: `python3 scripts/check_replies.py --from 2025-06-01 --to 2026-08-31`

If you sent the same job email more than once (same company and position), the later ones count as follow-ups, not new applications.

### Applications sent from your phone or Gmail web
It looks at your Gmail **Sent** folder and gives each email points: resume or CV attached, words like "applying", "position" or "opening", and a work address on the other end. Points are taken away for personal mail: refunds, orders, complaints, customer care, family, and so on.
- **Clearly a job application:** added to the tracker, marked "from phone/web".
- **Not sure:** goes to **Needs your review** on the dashboard. Fix the company and position, then press **Add to tracker** or **Not a job email**.
- **Not job mail** (for example a complaint to customer care): ignored, never shown.

### Recruiter emails
It looks in your inbox for recruiter emails that are not replies to your applications: "came across your profile", interview invites, "your application was received", rejections. Job alerts, newsletters and promotions are skipped. On the dashboard you can **Open in Gmail**, **Track as application** (adds it to your tracker), **Done**, **Ignore** or **Ignore sender** (never show that address again).

**Applied on a job site?** Confirmations like LinkedIn's "Your application was sent to Acme" or "Thank you for applying" (Workday, Greenhouse, Lever, Workable, Unstop...) are **tracked by themselves** when the email names both the company and the job. Reminders ("complete your application", "window closing soon"), ads and unclear emails are never tracked; they wait in Recruiter emails for you. A second email about the same job is attached to it, not added twice. Don't want one? Mark it **Not relevant** or delete it.

Job sites send everyone's mail from one address (`jobs-noreply@linkedin.com`, Workday...), so those addresses are never read as a "reply" to one application. News about those jobs (rejection, test, interview) is matched by company name instead.

**Your own company is never the employer.** Your name, current and past employers and college (from `profile.md` and `resume/master.md`) and your own addresses are skipped when Jobx guesses which company an email is about.

| To do this | Run |
|---|---|
| Check right now | `python3 scripts/check_replies.py` |
| See what it would change, without changing anything | `python3 scripts/check_replies.py --dry-run` |
| See when it runs next | `systemctl --user list-timers jobx-status.timer` |
| See its logs | `journalctl --user -u jobx-status.service` (scheduled sends: `jobx-send.service`) |
| Send due scheduled emails right now | `python3 scripts/send_scheduled.py` |
| Turn it off | `bash scripts/install_daily.sh --remove` |
| Turn it on again | `bash scripts/install_daily.sh` |

> It guesses interview or rejection from words in the reply, so it can be wrong. If a status is wrong, fix it in `/status` or on the dashboard.

---

## 6. Dashboard

```bash
python3 scripts/dashboard.py
```
Your browser opens **http://127.0.0.1:8765**. It only works on your computer. Stop it with `Ctrl+C`.

You get:
- **Totals:** emails sent, response rate, interviews, rejections, waiting, follow-ups due, new recruiter emails
- **Needs your review:** phone/web emails that might be applications
- **Scheduled & drafts:** send now, change time or cancel; open Gmail Drafts
- **Recruiter emails:** with the type (interview, outreach, rejection...) and buttons to track or dismiss
- **Charts:** emails sent per day, where applications stand, response rate by email style and by position
- **Filters:** date range (7, 30 or 90 days, this month, all time, or custom dates), **Show**, position, search.
  - **Show** controls the whole page. "Everything" shows all sections.
  - An application filter (Waiting for reply, Got a reply, Interview, Not selected...) shows only those applications and hides the other sections.
  - "Recruiter emails", "Needs your review" and "Scheduled & drafts" show only that section.
  - Clicking a box at the top (e.g. **Waiting for reply**) does the same; click it again to show everything.
- **Table:** every application, with the last reply or error. Change a status from the dropdown. **Edit** fixes the company or position. 100 rows at a time (**Show 100 more / Show all**).
- **Long messages** show one or two lines; click **See more** for the rest. Links and tracking codes are hidden (use **Open in Gmail** for the original).
- **Your filters are remembered** when you refresh (in this browser). If a date range hides applications, the line under the title says so: "**30 more outside this date range** · Show all time".
- **First start:** with an empty tracker the page asks how far back to read Gmail. Picking a longer date range later imports that period by itself.
- **Buttons:** **Check inbox now**, and **Export CSV** (opens in Excel or Google Sheets)
- **Dark mode** button at the top.

### Selection & rounds (second tab)
Click **Selection & rounds** at the top of the dashboard (or open http://127.0.0.1:8765/progress).
- Every company with **Waiting / In process / Selected / Not selected / Withdrawn / Not relevant / Other**. One click changes it. The same choice is in the **Selected?** column on the Overview page.
- **Not relevant** (not your field, wrong location, salary too low...) and **Other** (fraud, asked you to pay, fake recruiter...) open a small box: pick a reason, add details if you like, and **Save**. The reason shows on the card and under **Selected?** on the Overview page; **Edit** changes it. Other needs a reason; for Not relevant it is optional. Both stop follow-ups, are left out of the "what works best" statistics, and are not changed by later emails. Filter them with **Show**.
- **Rounds** for each company: name (Online assessment, Technical round 1, HR round...), date, result (Upcoming, Waiting for result, Cleared, Not cleared) and notes. A bar shows how many rounds are cleared.
- **+ Add company** for jobs you applied to on LinkedIn, Naukri, a website, a referral or a campus drive.
- **Found from email:** interview invites, tests, offers and rejections are read from your Gmail.
  - For companies you already track, the round or result is added by itself.
  - Invited to a new round means the earlier one is marked cleared.
  - A rejection marks the last round not cleared.
  - An offer marks it cleared and sets Selected.
- Companies you don't track yet appear under **Found in your email**, grouped by company. Fix the name if needed, then **Add** or **Not relevant**.

In OpenCode, `/status` also shows this and can mark selected / not selected or add a round.

---

## 7. Resumes (PDF and Word)

Resumes are written in a simple text format (see `resume/README.md`) and turned into Word and PDF files.

In OpenCode type `/resume` (or press **Tab** to the **resume** agent). It asks what you want:
- **Set up my master resume:** import your PDF / Word resume, or fill it in step by step
- **Make or update a resume for a position folder:** a focused one-page version for one kind of job
- **Tailor a resume to a job description:** a copy for one job, saved in that job's `applications/` folder
- **Export** an existing `resume.md` to PDF / Word
- **Review my resume:** suggestions, nothing changed without your OK
- **Write notes for a position folder:** same as `/notes`

| Template | Look |
|---|---|
| classic | Black, name centered |
| modern | Blue headings, name on the left |

Both are one column with real text, so ATS (the software companies use to scan resumes) can read them.

If a resume is longer than one page, the builder shrinks spacing and font step by step (never below 9 pt) to fit one page.
All `[text](link)` links become clickable in both Word and PDF.

Build by hand, without the AI:
```bash
python3 scripts/resume_build.py "positions/AI Engineer/resume.md" --formats pdf,docx --template modern
```

Rules the AI follows:
- it never adds skills, numbers or jobs you didn't give it,
- resume files use **only your resume**. GitHub details are for emails, except a GitHub project you tick "Add it to this job's resume" in the project picker (its entry is written from its README only, and you approve it first),
- it never overwrites your master resume or a folder resume without asking,
- a tailored resume for one job goes in that job's `applications/` folder.

---

## 8. How it learns and gets better

- **From your edits:** when you choose "Change something", the AI saves the change and turns it into a rule in `learning/lessons.md`, for example `- [x3] Never use the word passionate`. The number counts how often you asked, and higher numbers weigh more. The AI reads these rules before every email. You can edit or delete lines yourself.
- **From results:** every email gets a score from what happened: interview or offer = 1, reply = 0.6, rejection = 0.3, silence = 0. At step 4 it recommends the style that gets the best results, and sometimes suggests a less-tried style to test it. This method is called a multi-armed bandit (UCB1).
- **From winners:** when an application reaches interview or offer, that email is saved in `examples/auto/`, and future emails learn from it.

The Nemotron model itself is not retrained (that needs paid GPUs). It learns through these files instead.

---

## 9. Folder layout and command line

```
Jobx/
├── README.md              this file
├── .env                   your Gmail login (secret, you create it from .env.example)
├── profile.md             your details, links and signature (you create it from profile.example.md)
├── opencode.json          model + permission settings
├── resume/master.md       your full master resume (example: resume/master.example.md)
├── positions/<Role>/      one folder per kind of job: resume.md / .pdf / .docx, notes.md
├── applications/          one folder per job you applied to
│   ├── jobx.db            the tracker database
│   └── daily_report.md    the latest daily check
│   ├── backups/           tracker backups
│   └── exports/           .zip files for moving to another computer
├── learning/lessons.md    rules learned from your edits
├── examples/              emails to copy the style of (auto/ = ones that got interviews)
├── samples/               your work samples (prompt examples, SQL...) reused when a JD asks
├── github/projects.json   cached copy of your GitHub repos (made by github_sync)
├── tests/                 a fictional job description for trying Jobx out
├── scripts/               the Python programs (sending, tracker, daily check, dashboard, resume builder)
└── .opencode/             agents, commands, tools and the email-writing skill
```

### Command line (without the AI)

Everything the AI does can also be done by hand. All commands print their result; nothing is sent without you running a send command.

**Tracker** (`python3 scripts/jobx.py ...`)

| Command | What it does |
|---|---|
| `list [--status interview] [--since 2026-11-01] [--until 2026-11-30] [--q acme]` | Applications, filtered |
| `show --id 3` | One application with its history |
| `check --company "Acme" --position "Data Analyst" --email hr@acme.com` | Already applied there? |
| `update --id 3 --status offer --note "offer by phone"` | Change a status |
| `outcome --id 3 --outcome selected` | Selection result: waiting, in_process, selected, not_selected, withdrawn, not_relevant, other |
| `outcome --id 7 --outcome other --reason "Fraud / scam: asked for a fee"` | With a reason |
| `round --id 3 --name "HR round" --date 2026-12-01 --result cleared` | Add an interview round |
| `progress` | Rounds and results for every company |
| `due` | Follow-ups due |
| `insights` | Which email style, length and position get the best replies |
| `delete --id 3` | Remove a test entry completely |
| `scheduled` / `drafts` | Scheduled emails / Gmail drafts made by Jobx |
| `cancel --id 2` / `reschedule --id 2 --at 2026-11-28T10:00` | Cancel or move a scheduled email |
| `backup` | Safe copy of the tracker |
| `export [--out file.zip]` / `import --file X.zip [--force]` | Move everything to another computer |

**Other scripts**

| Command | What it does |
|---|---|
| `python3 scripts/send_mail.py --check` | Test the Gmail login (sends nothing) |
| `python3 scripts/check_replies.py [--dry-run] [--from 2025-06-01 --to 2026-08-31]` | Inbox check now; `--dry-run` changes nothing; `--from/--to` imports a period |
| `python3 scripts/send_scheduled.py` | Send scheduled emails that are due |
| `python3 scripts/dashboard.py [--no-open] [--port 8800]` | The dashboard |
| `python3 scripts/resume_build.py <file.md> --formats pdf,docx --template modern` | Build a resume |
| `python3 scripts/doc_build.py <file.md> --out <folder> --formats pdf,docx --name <Name>` | Build a document (e.g. prompt examples) |
| `python3 scripts/github_projects.py sync / rank --jd <file> / show <repo>` | GitHub projects |
| `bash scripts/install_daily.sh [--remove]` | Turn the daily check on or off |

**Try it safely:** copy `tests/sample_jd_ai_engineer.md` to `tests/my_test.local.md`, put your own address in it, and `/apply` with it. Files ending in `.local.md` never go to GitHub.

---

## 10. Problems and fixes

| Problem | Fix |
|---|---|
| `.env not found` | Do step 2.3. The file must be named exactly `.env`, in the `Jobx` folder. |
| `Username and Password not accepted` (535) | Use the **App Password** from step 2.2, not your normal Gmail password. Check that `SMTP_USER` is the same Gmail account. |
| No App Passwords page | Turn on 2-Step Verification first. Work or school Google accounts may have App Passwords turned off by the admin. Use a personal Gmail instead. |
| IMAP login fails but sending works | In Gmail, go to Settings, then **Forwarding and POP/IMAP**, and turn on IMAP if you see that option. Then run the check again. |
| Email shows as **failed** | Open `/status` and choose "Retry a failed email". The saved error tells you why (password, bad address, attachment over 25 MB). |
| Email shows as **bounced** | The address is wrong or no longer exists. Find the right one and apply again. |
| Link in `/apply` doesn't work | LinkedIn and Naukri usually need a login. Copy and paste the job text instead. |
| PDF resume not made | Check that LibreOffice works: `soffice --version`. Close any open LibreOffice windows and try again. |
| Resume is 2 pages | In `/resume`, ask it to trim. It suggests what to cut. |
| Dashboard says the address is in use | It is already running. Just open http://127.0.0.1:8765 |
| No desktop notification | The check still ran. See `applications/daily_report.md` or the logs (section 5). |
| Changed a file in `.opencode/` and nothing happened | Quit OpenCode and start it again. Settings load only at startup. |
| Gmail sending limit | Personal Gmail allows about 500 emails a day. Send applications one by one, not in bulk. |
| Dashboard shows fewer applications than you expect | Check the date range at the top (pick **All time**), the **Show** filter and the search box. The line under the title says how many are outside the range. |
| A company name or position is wrong | **Edit** next to the company on the dashboard. Recruiters writing from a personal @gmail.com address often show as "Unknown company". |
| A job-site application was added that you don't want | Set it to **Not relevant** (or `python3 scripts/jobx.py delete --id N`). |
| "Could not import from Gmail" on the dashboard | Usually `.env` is missing or the App Password is wrong: run `python3 scripts/send_mail.py --check`. Then press **Try again**. |
| `profile.md not found` | `cp profile.example.md profile.md` and fill it in. |

## 11. Privacy and safety

- **Your data stays on your computer.** The tracker, resumes and emails are local files. Mail goes through your own Gmail; nothing is sent to any other service.
- **Nothing is sent without you.** Every email is shown in full first, and OpenCode asks "Allow?" once more before sending.
- **Gmail is only read.** The inbox check never deletes, moves or marks your mail.
- **The AI cannot read `.env`** (your password). This is blocked in `opencode.json`.
- **The dashboard** only answers on this computer (`127.0.0.1`), and other websites cannot make it do anything.
- **No made-up facts.** Emails and resumes use only `profile.md`, your resume and the GitHub projects you tick.

## 12. Projects from your GitHub

When you apply (`/apply`) or tailor a resume (`/resume`), Jobx ranks your projects for that job. It looks at your GitHub repos (their READMEs) and the projects and jobs in `resume/master.md`. Then it asks which ones to use:

| Fit | Project | Where | Shared skills |
|---|---|---|---|
| 100 | Project One | in your resume | python, fastapi, sql... |
| 45 | weather-app | GitHub only | react, api, charts... |

- **Tick** a project to include it, **untick** it to leave it out. The email mentions only the ticked projects, and the tailored resume drops the unticked ones (your master resume is never changed without asking).
- For a ticked **GitHub-only** project, you choose: mention it in the email, and/or add it to this job's resume. A resume entry is written from the repo's README only. You see it and approve it first, and you're asked for the dates.
- Left out automatically: forks (other people's code), your portfolio repo (it lists everything), and copies of a project already in your resume.
- Repos without a README can't be judged. Adding a short README to them helps.

**Access.** Public repos need nothing. Jobx reads them with GitHub's free API, using your username from `profile.md`. For **private** repos, add a read-only token to `.env`:

1. github.com → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate.
2. Repository access: *All repositories*. Permissions: **Contents: Read-only** (nothing else).
3. Add a line `GITHUB_TOKEN=github_pat_...` to `.env`.

Private repos are never linked in emails or resumes.

```bash
python3 scripts/github_projects.py sync                      # refresh (the agent offers this when it's over 7 days old)
python3 scripts/github_projects.py rank --jd applications/<dir>/jd.md
python3 scripts/github_projects.py show my-repo              # what Jobx knows about one repo
```
The saved copy is `github/projects.json`. It's kept off git because it may hold private READMEs.

## 13. Moving to a new computer

Reading Gmail again rebuilds most of the tracker, but **not what you decided by hand**: Not selected / Not relevant / Other and their reasons, company and position edits, ignored senders, Done / Ignore on recruiter emails. Move everything instead:

```bash
# old computer
python3 scripts/jobx.py export          # -> applications/exports/jobx-export-<time>.zip
# new computer (after cloning Jobx and making .env from .env.example)
python3 scripts/jobx.py import --file ~/Downloads/jobx-export-<time>.zip
```

The .zip has the tracker, `profile.md`, `resume/`, `positions/`, `samples/`, `examples/`, `learning/` and the application folders. It never has `.env` (your Gmail password), so make `.env` again on the new computer. The .zip holds your personal data: copy it by USB or your own drive, don't share it.

If the new computer already has applications, the import stops; add `--force` to replace them. A backup of the old tracker is made first, and any of your files that get replaced are kept in `applications/backups/before-import-<time>/`.

## 14. Backups

```bash
python3 scripts/jobx.py backup   # safe copy to applications/backups/, even while the dashboard is running
```

The tracker uses SQLite's WAL mode, so you will see `jobx.db-wal` and `jobx.db-shm` next to `jobx.db`.
They are part of the database: don't delete them, and don't copy `jobx.db` by hand while Jobx is running.
Use the backup command instead.

## 15. Uploading Jobx to GitHub (what stays private)

`.gitignore` keeps everything personal on your computer. Only the program, the agents and the example files are uploaded.

| Stays on your computer (never uploaded) | Uploaded instead |
|---|---|
| `.env` (Gmail App Password, GitHub token) | `.env.example` |
| `profile.md` (name, phone, links, salary, signature) | `profile.example.md` |
| `resume/` (master.md, your original PDF, built resumes) | `resume/README.md`, `resume/master.example.md` |
| `positions/<Role>/` (your resumes and notes) | `positions/_TEMPLATE/`, `positions/README.md` |
| `applications/` (every email, JD, the tracker database, backups, daily report) | `applications/.keep` (empty folder) |
| `examples/` (emails you sent) | `examples/README.md` |
| `samples/` (your work samples) | `samples/README.md`, `samples/prompt-engineering.example.md` |
| `learning/` (lessons from your edits) | `learning/.keep` (empty folder) |
| `github/` (cached copy of your repos) | nothing, it is made by `github_sync` |

Before every push, check what will be uploaded:
```bash
git status            # lists only the files that will go up
git check-ignore -v profile.md applications/jobx.db .env   # each line = safely ignored
```

**Someone who clones the repo** sets it up with:
```bash
cp .env.example .env                  # then put in their Gmail App Password
cp profile.example.md profile.md      # then fill in their details
cp resume/master.example.md resume/master.md   # or make it with /resume
```
The tracker database, `learning/` files and `applications/` folders are created by themselves on first use.
