# HireSight - AI Candidate Screening Pipeline

A two-sided hiring app built with Flask and SQLite. It ships **ready to run** with demo data:
**15 job openings, 500 resumes and 7,500 screening results.**

* **Recruiters** see an analytics dashboard (outcome, score distribution, per-job numbers, best matches),
  screen resumes with explainable scores, shortlist candidates, generate **interview questions**
  and switch on **blind screening** (names and e-mails hidden).
* **Job seekers** upload a resume, see how well it matches each role, get a **learning roadmap**
  for missing skills and a long-term **future learning roadmap** (4 phases, career ladder, skills to watch,
  certifications), apply with one click and track their status.
* **AI Career Hub** (job seekers only): a chat assistant and a "vacancies near me" finder
  (demo data by default, live Adzuna vacancies when API keys are set).

## Run it (Windows PowerShell)

Extract the zip into a NEW folder (do not extract over an older project: it contains its own database), then:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 and create an account.

* **Recruiter**: choose Recruiter and enter the access code `HIRE2026`.
* **Job seeker**: choose Job seeker. Use two browsers (or sign out) to see both sides.

Want fresh demo data? Delete `screening.db` and the `uploads` folder, then run
`python generate_dataset.py` and `python seed_db.py`.

## Optional settings (environment variables)

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Long random string that signs login sessions. Set it before sharing the app. |
| `RECRUITER_CODE` | Access code needed to register as a recruiter (default `HIRE2026`). |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Turn on live vacancies (free keys from developer.adzuna.com). |
| `ANTHROPIC_API_KEY` | Let a real AI model answer chat questions the built-in rules cannot. |

PowerShell example: `$env:ADZUNA_APP_ID="your_id"; $env:ADZUNA_APP_KEY="your_key"; python app.py`

## Project layout

| File | What it does |
|---|---|
| `app.py` | Recruiter pages: dashboard, jobs, upload, candidates, downloads |
| `screening.py` | Resume text extraction and the explainable scoring |
| `accounts.py` | Sign up / sign in, roles, access guard, job seeker portal |
| `career_hub.py` | AI chat and nearby / live vacancies |
| `insights.py` | The 15 roles, learning roadmaps, future roadmap, interview questions, blind screening |
| `generate_dataset.py`, `seed_db.py` | Build and load the demo data (15 jobs, 500 resumes) |
| `templates/` | Pages (`base.html` holds the layout and the role-based menu) |

## Notes

* Scores are a rule-based screening aid, not a validated hiring model. A recruiter makes the final decision.
* The 500 resumes are synthetic (fictional people). Nearby companies are fictional demo data unless Adzuna keys are set.
* Roadmaps, certifications and "skills to watch" are suggestions based on a built-in knowledge base, not guarantees.
* Blind screening hides names and e-mails, but resume file names may still contain a name.

## Where the data is stored
Login data (recruiters, job seekers) and resume data are kept separate from the screening results.

| Data | SQLite mode (default) | MongoDB mode |
|---|---|---|
| Recruiter logins | `database/recruiters.db` | collection `recruiters` |
| Job-seeker logins | `database/job_seekers.db` | collection `job_seekers` |
| Resume data (file name, extracted text, uploader, source) | `database/resumes.db` | collection `resumes` |
| Jobs, screening results, applications | `screening.db` | `screening.db` |

The code is in `datastore.py`. Passwords are stored only as hashes, and an email can have only one account.

**MongoDB is used automatically** whenever MongoDB is running and `pymongo` is installed (no setting needed):

    pip install pymongo
    python app.py            # the first line printed says which database is in use

If MongoDB is not running or pymongo is missing, the app prints a message and uses the SQLite files instead.
Each time it starts with MongoDB active, any accounts or uploaded resumes that were saved to the SQLite files
meanwhile are copied into MongoDB (matched by email, nothing is duplicated).
Settings (optional): `MONGO_URI` (default `mongodb://localhost:27017`), `MONGO_DB` (default `hiresight`),
`DB_BACKEND=sqlite` to force the SQLite files.

## Fresher jobs and internships near you
The AI Career Hub (job seekers) can filter nearby vacancies by level: type "fresher jobs near Bengaluru" or
"internships near me", or use the level drop-down next to the radius. Distances are measured from your location.
Offline, the companies and vacancies are fictional demo data; with Adzuna keys (ADZUNA_APP_ID, ADZUNA_APP_KEY)
the same filter searches real, live jobs.

## Vacancies per job
Every job has a number of vacancies (openings).
* Recruiter: set it in **Create job**; change it later on the job's page (Overview > job title > Vacancies > Update).
  The Overview table shows it, and the job page shows "N shortlisted for M vacancies".
* Job seeker: shown in the Open roles list, on every match card and in the Career Hub chat ("show open roles").
* Databases created before this feature are upgraded automatically (existing jobs start with 1 vacancy).
  The 15 dataset jobs ship with demo numbers (`DEMO_VACANCIES` in `seed_db.py`).

