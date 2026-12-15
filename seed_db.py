"""
Loads dataset/jobs.csv and every resume in dataset/resumes/ into screening.db,
scoring each resume against EVERY job with the same logic the web app uses.

Run:  python generate_dataset.py   (once)
      python seed_db.py
Then: python app.py
"""
import csv, os, shutil
from datetime import datetime

from app import db, init_db, extract_name, extract_email, UPLOAD_DIR
from screening import extract_text, analyze_resume

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "dataset")
RES = os.path.join(DATA, "resumes")

def status_for(score):
    return "Shortlisted" if score >= 75 else "Review" if score >= 50 else "Not shortlisted"

init_db()
now = lambda: datetime.now().isoformat(timespec="minutes")

# demo number of vacancies for each of the 15 dataset jobs (recruiters can change it on the job page)
DEMO_VACANCIES = {"Python Developer": 6, "Data Analyst": 4, "Machine Learning Engineer": 3, "Full Stack Developer": 5,
                  "NLP Engineer": 2, "MLOps Engineer": 2, "BI Developer": 3, "Business Analyst": 4, "Cloud Engineer": 4,
                  "Cybersecurity Analyst": 3, "QA Automation Engineer": 5, "Android Developer": 3,
                  "Node.js Backend Developer": 4, "Frontend Developer": 5, "DevOps Engineer": 4}

with db() as conn:
    if conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]:
        print("Database already has jobs - delete screening.db to re-seed.")
        raise SystemExit

    job_ids = []
    with open(os.path.join(DATA, "jobs.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            cur = conn.execute(
                "INSERT INTO jobs (title, skills, education, experience, description, vacancies, created_at) VALUES (?,?,?,?,?,?,?)",
                (r["title"], r["skills"], r["education"], r["experience"], r["description"],
                 DEMO_VACANCIES.get(r["title"], 3), now()))
            job_ids.append(cur.lastrowid)

    files = sorted(fn for fn in os.listdir(RES) if fn.lower().endswith((".txt", ".pdf", ".docx")))
    total = 0
    for fn in files:
        src = os.path.join(RES, fn)
        shutil.copy(src, os.path.join(UPLOAD_DIR, fn))   # so the Download link works
        text = extract_text(src)
        name, email = extract_name(text, fn), extract_email(text)
        for jid in job_ids:
            job = dict(conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
            r = analyze_resume(text, job)
            conn.execute(
                """INSERT INTO candidates (job_id,name,email,filename,score,skill_score,education_score,
                   experience_score,project_score,semantic_score,matched_skills,missing_skills,strengths,
                   summary,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (jid, name, email, fn, r["score"], r["skill_score"], r["education_score"],
                 r["experience_score"], r["project_score"], r["semantic_score"],
                 ", ".join(r["matched_skills"]), ", ".join(r["missing_skills"]),
                 " | ".join(r["strengths"]), r["summary"], status_for(r["score"]), now()))
            total += 1
print(f"Loaded {len(job_ids)} jobs, {len(files)} resumes, {total} screening results.")
