"""
Accounts  -  separate RECRUITER and JOB SEEKER areas
====================================================
* Sign up / sign in / sign out (passwords are hashed, never stored in plain text).
* Two roles:
    recruiter : the existing screening app (dashboard, jobs, upload resumes, candidates)
    user      : job seeker portal (/user) - resume match, apply, my applications
  The AI Career Hub (/career) is for job seekers only; recruiters do not see it.
* One guard (before_request) protects EVERY page. Any page that is not listed as public or
  job-seeker is recruiter-only by default, so new recruiter routes are protected automatically.
* A job seeker's "Apply" creates a normal candidate row, so the recruiter sees it in the dashboard.

Hook it into app.py (see the end of this file for the exact lines):
    from accounts import init_accounts
    init_accounts(app)

Recruiter sign-up needs an access code (environment variable RECRUITER_CODE, default HIRE2026).
"""
import hmac
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import urlparse

from flask import (Blueprint, flash, jsonify, redirect, render_template_string, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import datastore
from insights import HOURS_CHOICES, ROLES, build_future_roadmap, build_roadmap, plan_weeks, recruiter_bp
from screening import analyze_resume, extract_text

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "screening.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXT = {".pdf", ".docx", ".txt"}
RECRUITER_CODE = os.environ.get("RECRUITER_CODE", "HIRE2026")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

auth_bp = Blueprint("auth", __name__)
portal_bp = Blueprint("portal", __name__, url_prefix="/user")

PUBLIC_ENDPOINTS = {"auth.login", "auth.register", "static", "health"}


# ------------------------------------------------------------------
# Database
# ------------------------------------------------------------------
@contextmanager
def dbc():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_accounts_db():
    with dbc() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            candidate_id INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (user_id, job_id))""")
    datastore.init_stores()       # recruiters.db, job_seekers.db, resumes.db (+ one-time copy of old accounts)


def now():
    return datetime.now().isoformat(timespec="minutes")


# ------------------------------------------------------------------
# Session helpers + the guard
# ------------------------------------------------------------------
def home_for(role):
    return url_for("dashboard") if role == "recruiter" else url_for("portal.home")


def safe_next(target):
    """Only allow redirects to a path on this site (no open redirect)."""
    if not target:
        return None
    p = urlparse(target)
    if p.scheme or p.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def login_user(row):
    session.clear()
    session["uid"] = row["id"]
    session["role"] = row["role"]
    session["name"] = row["name"]


def guard():
    ep = request.endpoint
    if ep is None or ep in PUBLIC_ENDPOINTS:
        return None
    role = session.get("role")
    if not role:
        if request.path.startswith("/career/api/"):
            return jsonify(error="Please sign in."), 401
        nxt = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for("auth.login", next=nxt))
    if ep != "auth.logout" and not user_row(session.get("uid")):
        # The login cookie belongs to an account that is not in THIS database (for example the
        # project was re-extracted with a fresh screening.db). Sign out cleanly instead of crashing.
        session.clear()
        if request.path.startswith("/career/api/"):
            return jsonify(error="Your session expired. Please sign in again."), 401
        flash("Your session expired. Please sign in again.", "error")
        return redirect(url_for("auth.login"))
    if ep == "auth.logout":
        return None
    # Job-seeker pages and the AI Career Hub are for job seekers only; everything else is recruiter-only.
    user_only = ep.startswith("portal.") or ep.startswith("career.")
    allowed = (role == "user") if user_only else (role == "recruiter")
    if not allowed:
        flash("That page is not available for your account type.", "error")
        return redirect(home_for(role))
    return None


# ------------------------------------------------------------------
# Sign in / sign up pages
# ------------------------------------------------------------------
AUTH_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ 'Create account' if mode == 'register' else 'Sign in' }} | HireSight</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background-image:radial-gradient(circle at 15% 10%,#e0e7ff 0,transparent 40%),radial-gradient(circle at 90% 90%,#ede9fe 0,transparent 40%);background:#f5f6fa;color:#0f172a;font-family:Inter,system-ui,'Segoe UI',Arial,sans-serif;font-size:14px}
.shell2{display:grid;grid-template-columns:minmax(0,1fr) 430px;gap:48px;align-items:center;width:100%;max-width:1020px}
.hero h2{font-size:34px;line-height:1.15;letter-spacing:-.03em;margin:0 0 12px}.hero p{color:#475569;font-size:15px;margin:0 0 22px;max-width:460px}
.hero ul{list-style:none;margin:0;padding:0;display:grid;gap:12px}.hero li{display:flex;gap:12px;align-items:flex-start}
.hero li i{flex:0 0 34px;height:34px;border-radius:10px;background:#fff;border:1px solid #e5e8ef;display:grid;place-items:center;font-style:normal;box-shadow:0 2px 8px rgba(15,23,42,.05)}
.hero li b{display:block;font-size:14px}.hero li span{font-size:13px;color:#64748b}
@media(max-width:900px){.shell2{grid-template-columns:1fr}.hero{display:none}}
.wrap{width:100%;max-width:430px}.brand{display:flex;align-items:center;gap:11px;font-weight:800;font-size:20px;margin-bottom:18px;justify-content:center}
.mark{width:38px;height:38px;border-radius:11px;background:linear-gradient(135deg,#818cf8,#4f46e5);display:grid;place-items:center;color:#fff;box-shadow:0 6px 16px rgba(79,70,229,.4)}
.card{background:#fff;border:1px solid #e5e8ef;border-radius:16px;padding:26px;box-shadow:0 4px 16px rgba(15,23,42,.06)}
h1{margin:0;font-size:22px;letter-spacing:-.02em}.sub{color:#64748b;margin:6px 0 18px}
label.l{display:block;font-size:12.5px;font-weight:600;color:#334155;margin:0 0 6px}.field{margin-bottom:14px}
input[type=text],input[type=email],input[type=password]{width:100%;padding:10px 12px;border:1px solid #d9deea;border-radius:10px;font:inherit;outline:none}
input:focus{border-color:#4f46e5;box-shadow:0 0 0 4px #eef2ff}
.seg{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:14px}.seg label{position:relative}
.seg input{position:absolute;opacity:0;inset:0;cursor:pointer}
.seg span{display:block;border:1px solid #d9deea;border-radius:12px;padding:11px 12px;font-weight:700}
.seg small{display:block;font-weight:500;color:#64748b;font-size:12px;margin-top:2px}
.seg input:checked+span{border-color:#4f46e5;background:#eef2ff;color:#4338ca;box-shadow:0 0 0 3px #eef2ff}
.btn{width:100%;background:#4f46e5;color:#fff;border:0;border-radius:10px;padding:11px;font:700 14px Inter,sans-serif;cursor:pointer}
.btn:hover{background:#4338ca}.alt{text-align:center;margin-top:16px;color:#64748b}.alt a{color:#4f46e5;font-weight:600;text-decoration:none}
.flash{padding:10px 12px;border-radius:10px;margin-bottom:14px;font-weight:500;font-size:13px}
.flash.error{background:#fef2f2;color:#b91c1c;border:1px solid #fecaca}.flash.success{background:#ecfdf5;color:#047857;border:1px solid #a7f3d0}
.hint{font-size:12px;color:#94a3b8;margin-top:5px}
</style></head><body><div class="shell2">
<div class="hero"><div class="brand" style="justify-content:flex-start"><span class="mark">&#10022;</span>HireSight</div>
<h2>Hiring that is fair, fast and explainable.</h2>
<p>One platform for recruiters and job seekers: transparent resume screening on one side, career guidance on the other.</p>
<ul>
<li><i>&#128269;</i><div><b>Explainable scores</b><span>See why a resume matched, skill by skill.</span></div></li>
<li><i>&#128065;</i><div><b>Blind screening</b><span>Hide names and e-mails to judge on skills only.</span></div></li>
<li><i>&#128200;</i><div><b>Future roadmap</b><span>A step-by-step plan to reach your target role.</span></div></li>
<li><i>&#128205;</i><div><b>Jobs near you</b><span>An AI assistant that finds vacancies around you.</span></div></li>
</ul></div>
<div class="wrap">
<div class="brand"><span class="mark">&#10022;</span>HireSight</div>
<div class="card">
<h1>{{ 'Create your account' if mode == 'register' else 'Welcome back' }}</h1>
<p class="sub">{{ 'Choose how you will use HireSight.' if mode == 'register' else 'Sign in as a recruiter or a job seeker.' }}</p>
{% with messages = get_flashed_messages(with_categories=true) %}{% for cat, msg in messages %}<div class="flash {{ cat }}">{{ msg }}</div>{% endfor %}{% endwith %}
{% if mode == 'login' %}
<form method="post" action="{{ url_for('auth.login', next=next) }}">
 <div class="field"><label class="l" for="email">Email</label><input id="email" type="email" name="email" value="{{ form.email }}" required autofocus></div>
 <div class="field"><label class="l" for="pw">Password</label><input id="pw" type="password" name="password" required></div>
 <button class="btn" type="submit">Sign in</button>
</form>
<div class="alt">New here? <a href="{{ url_for('auth.register') }}">Create an account</a></div>
{% else %}
<form method="post" action="{{ url_for('auth.register') }}">
 <div class="seg">
  <label><input type="radio" name="role" value="user" {{ 'checked' if form.role != 'recruiter' }}><span>Job seeker<small>Match resume &amp; apply</small></span></label>
  <label><input type="radio" name="role" value="recruiter" {{ 'checked' if form.role == 'recruiter' }}><span>Recruiter<small>Screen candidates</small></span></label>
 </div>
 <div class="field"><label class="l" for="name">Full name</label><input id="name" type="text" name="name" value="{{ form.name }}" required></div>
 <div class="field"><label class="l" for="email">Email</label><input id="email" type="email" name="email" value="{{ form.email }}" required></div>
 <div class="field"><label class="l" for="pw">Password (min 6 characters)</label><input id="pw" type="password" name="password" minlength="6" required></div>
 <div class="field" id="codeBox" style="display:none"><label class="l" for="code">Recruiter access code</label><input id="code" type="password" name="code" autocomplete="off"><div class="hint">Given by your administrator.</div></div>
 <button class="btn" type="submit">Create account</button>
</form>
<div class="alt">Already have an account? <a href="{{ url_for('auth.login') }}">Sign in</a></div>
<script>
(function(){var box=document.getElementById("codeBox"),radios=document.querySelectorAll("input[name=role]");
function sync(){var r=document.querySelector("input[name=role]:checked");box.style.display=(r&&r.value==="recruiter")?"block":"none"}
radios.forEach(function(x){x.addEventListener("change",sync)});sync()})();
</script>
{% endif %}
</div></div></div></body></html>"""


def render_auth(mode, form=None):
    return render_template_string(AUTH_PAGE, mode=mode, next=safe_next(request.args.get("next")),
                                  form=form or {"name": "", "email": "", "role": "user"})


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("uid"):
        return redirect(home_for(session.get("role")))
    form = {"name": "", "email": "", "role": "user"}
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:80]
        email = request.form.get("email", "").strip().lower()[:120]
        password = request.form.get("password", "")
        role = request.form.get("role", "user")
        code = request.form.get("code", "").strip()
        form.update(name=name, email=email, role=role if role in ("recruiter", "user") else "user")
        error = None
        if len(name) < 2:
            error = "Please enter your full name."
        elif not EMAIL_RE.match(email):
            error = "Please enter a valid email address."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif role not in ("recruiter", "user"):
            error = "Please choose an account type."
        elif role == "recruiter" and not hmac.compare_digest(code, RECRUITER_CODE):
            error = "Wrong recruiter access code."
        if not error:
            try:
                row = datastore.create_account(role, name, email, generate_password_hash(password))
                login_user(row)
                flash(f"Welcome, {name}!", "success")
                return redirect(home_for(role))
            except datastore.EmailTaken:
                error = "An account with this email already exists. Please sign in."
        flash(error, "error")
    return render_auth("register", form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("uid"):
        return redirect(home_for(session.get("role")))
    form = {"name": "", "email": "", "role": "user"}
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        form["email"] = email
        row = datastore.find_by_email(email)
        if row and check_password_hash(row["password_hash"], password):
            login_user(row)
            return redirect(safe_next(request.args.get("next")) or home_for(row["role"]))
        flash("Invalid email or password.", "error")
    return render_auth("login", form)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


# ------------------------------------------------------------------
# Job seeker portal  (/user/...)
# ------------------------------------------------------------------
def split_skills(text):
    return [s.strip() for s in re.split(r"[,;\n]+", text or "") if s.strip()]


def band(score):
    return "high" if score >= 75 else "mid" if score >= 50 else "low"


def status_for(score):          # same thresholds as the recruiter side in app.py
    return "Shortlisted" if score >= 75 else "Review" if score >= 50 else "Not shortlisted"


def user_row(uid):
    if not uid:
        return None
    return datastore.get_account(session.get("role"), uid)      # looks in the recruiter or job-seeker store


HOME_PAGE = """{% extends "base.html" %}
{% block title %}Job seeker home | HireSight{% endblock %}
{% block content %}
<div class="page-head"><div><h1>Hi, {{ name }}</h1>
<p class="sub">Find roles that fit your resume and see who is hiring near you.</p></div>
<div class="actions"><a class="btn" href="{{ url_for('portal.resume') }}">Check my resume</a>
<a class="btn ghost" href="{{ url_for('portal.future') }}">Future roadmap</a>
<a class="btn ghost" href="{{ url_for('career.page') }}">AI Career Hub</a></div></div>
<div class="grid g3 stat-wrap">
 <div class="card stat-card"><div class="stat-label">Open roles</div><div class="stat">{{ jobs|length }}</div><div class="stat-note">You can apply to any of them</div></div>
 <div class="card stat-card"><div class="stat-label">My applications</div><div class="stat">{{ applied }}</div><div class="stat-note"><a href="{{ url_for('portal.applications') }}">View status</a></div></div>
 <div class="card stat-card"><div class="stat-label">Near you</div><div class="stat">&#128205;</div><div class="stat-note"><a href="{{ url_for('career.page') }}">Find nearby companies</a></div></div>
</div>
<div class="card flush"><div class="card-head"><div><h2>Open roles</h2><p class="muted">Upload your resume to see how well you match each one.</p></div></div>
<div class="table-wrap"><table><thead><tr><th>Role</th><th>Required skills</th><th>Experience</th><th>Vacancies</th></tr></thead><tbody>
{% for j in jobs %}<tr><td><b>{{ j.title }}</b></td>
<td>{% for s in j.skills[:5] %}<span class="chip">{{ s }}</span>{% endfor %}{% if j.skills|length > 5 %}<span class="chip more">+{{ j.skills|length - 5 }}</span>{% endif %}</td>
<td>{{ j.experience or 'Any' }}</td><td>{{ j.vacancies or 1 }}</td></tr>
{% else %}<tr><td colspan="4" class="muted">No open roles yet.</td></tr>{% endfor %}
</tbody></table></div></div>
{% endblock %}"""

RESUME_PAGE = """{% extends "base.html" %}
{% block title %}Resume match | HireSight{% endblock %}
{% block content %}
<div class="page-head"><div><h1>Resume match</h1>
<p class="sub">Upload your resume and see how well it fits each open role.</p></div></div>
<div class="card">
 <form method="post" enctype="multipart/form-data" action="{{ url_for('portal.resume') }}">
  <div class="field"><label for="resume">Your resume (PDF, DOCX or TXT)</label>
  <input id="resume" type="file" name="resume" accept=".pdf,.docx,.txt" required></div>
  <button class="btn" type="submit">Analyse my resume</button>
 </form>
</div>
{% if results is not none %}
 {% if results %}
 <h2 style="margin:6px 0 14px">Best matches for {{ filename }}</h2>
 {% for item in results %}
 <div class="card">
  <div class="card-head"><div><h2>{{ item.job.title }}</h2><p class="muted">{{ item.job.experience or 'Any experience' }} &middot; {{ item.job.vacancies or 1 }} vacanc{{ 'y' if (item.job.vacancies or 1) == 1 else 'ies' }}</p></div>
   <div class="score"><b>{{ item.r.score }}% match</b><div class="bar {{ item.band }}"><i style="width: {{ item.r.score }}%"></i></div></div></div>
  <p>{{ item.r.summary }}</p><div class="divider"></div>
  <div class="lbl">Skills you have</div>
  {% for s in item.r.matched_skills %}<span class="chip">{{ s }}</span>{% else %}<span class="muted">None found</span>{% endfor %}
  <div class="lbl" style="margin-top:10px">Skills to add</div>
  {% for s in item.r.missing_skills %}<span class="chip miss">{{ s }}</span>{% else %}<span class="muted">You cover every listed skill</span>{% endfor %}
  {% if item.roadmap %}
  <details style="margin-top:14px"><summary style="cursor:pointer;font-weight:600;color:var(--brand)">Learning roadmap: about {{ item.plan_weeks }} weeks at 5 hours a week</summary>
   {% for p in item.roadmap %}
   <div style="margin-top:14px"><b>{{ loop.index }}. {{ p.label }}</b> <span class="muted">(about {{ p.weeks }} weeks)</span>
    <ol style="margin:6px 0 6px 18px;padding:0">{% for st in p.steps %}<li>{{ st }}</li>{% endfor %}</ol>
    <div class="muted">Mini project: {{ p.project }}</div>
    <div class="muted">Free resources: {{ p.resources }}</div></div>
   {% endfor %}
  </details>
  {% endif %}
  <div class="actions" style="margin-top:14px">
   {% if item.applied %}<span class="badge b-Shortlisted">Applied</span>
   {% else %}<form method="post" action="{{ url_for('portal.apply') }}"><input type="hidden" name="job_id" value="{{ item.job.id }}"><button class="btn" type="submit">Apply with this resume</button></form>{% endif %}
  </div>
 </div>
 {% endfor %}
 {% else %}<div class="card empty"><h2>No open roles yet</h2><p class="muted">Check back when recruiters add jobs.</p></div>{% endif %}
{% endif %}
{% endblock %}"""

APPLICATIONS_PAGE = """{% extends "base.html" %}
{% block title %}My applications | HireSight{% endblock %}
{% block content %}
<div class="page-head"><div><h1>My applications</h1><p class="sub">Track the roles you applied to.</p></div>
<div class="actions"><a class="btn" href="{{ url_for('portal.resume') }}">Find more roles</a></div></div>
<div class="card flush"><div class="table-wrap"><table><thead><tr><th>Role</th><th>Applied on</th><th>Your match</th><th>Status</th></tr></thead><tbody>
{% for a in apps %}<tr><td><b>{{ a.title }}</b></td><td>{{ a.created_at }}</td>
<td>{{ a.score if a.score is not none else '-' }}{{ '%' if a.score is not none }}</td>
<td><span class="badge {{ a.badge }}">{{ a.label }}</span></td></tr>
{% else %}<tr><td colspan="4" class="muted">You have not applied to any role yet.</td></tr>{% endfor %}
</tbody></table></div></div>
{% endblock %}"""


FUTURE_PAGE = """{% extends "base.html" %}
{% block title %}Future roadmap | HireSight{% endblock %}
{% block content %}
<style>
.fr-ladder{display:flex;gap:10px;flex-wrap:wrap;align-items:stretch}
.fr-step{flex:1 1 160px;border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:#fff;position:relative}
.fr-step b{display:block;font-size:13.5px}.fr-step span{font-size:12px;color:var(--muted)}
.fr-step.now{border-color:var(--brand);background:var(--brand-soft)}
.fr-arrow{align-self:center;color:var(--faint);font-weight:700}
.fr-tl{position:relative;margin-left:14px;padding-left:26px;border-left:2px dashed var(--line)}
.fr-phase{position:relative;margin-bottom:22px}
.fr-dot{position:absolute;left:-39px;top:2px;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;color:#fff;font-weight:800;font-size:12px;box-shadow:0 0 0 4px var(--bg)}
.fr-indigo .fr-dot{background:#4f46e5}.fr-green .fr-dot{background:#059669}.fr-amber .fr-dot{background:#d97706}.fr-rose .fr-dot{background:#e11d48}
.fr-when{font-size:11.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.fr-item{border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-top:10px;background:#fff}
.fr-item b{font-size:13.5px}.fr-item .wk{float:right;font-size:12px;color:var(--brand);font-weight:700}
.fr-item ul{margin:6px 0 0 18px;padding:0;color:var(--ink2);font-size:13px}.fr-item .ex{margin-top:6px;font-size:12.5px;color:var(--muted)}
.fr-hero{display:flex;gap:22px;align-items:center;flex-wrap:wrap}
@media print{.sidebar,.topbar,.actions,.flash,form{display:none!important}main{padding:0!important}}
</style>
<div class="page-head"><div><h1>Future learning roadmap</h1>
<p class="sub">A long-term plan to reach a target role, from where your resume stands today.</p></div>
<div class="actions"><button class="btn ghost" type="button" onclick="window.print()">Print</button></div></div>

<div class="card">
 <form method="get" action="{{ url_for('portal.future') }}" class="form-row" style="align-items:end">
  <div><label for="role">Target role</label><select id="role" name="role">{% for r in roles %}<option {{ 'selected' if r == role }}>{{ r }}</option>{% endfor %}</select></div>
  <div style="display:grid;grid-template-columns:1fr auto;gap:12px;align-items:end">
   <div><label for="hours">Study time per week</label><select id="hours" name="hours">{% for h in hours_choices %}<option value="{{ h }}" {{ 'selected' if h == hours }}>{{ h }} hours</option>{% endfor %}</select></div>
   <button class="btn" type="submit">Build my roadmap</button></div>
 </form>
</div>

{% if plan %}
<div class="card">
 <div class="fr-hero">
  <div class="ring" style="--p:{{ plan.coverage }};--c:{{ '#059669' if plan.coverage >= 75 else '#d97706' if plan.coverage >= 40 else '#dc2626' }}"><span>{{ plan.coverage }}%</span></div>
  <div style="flex:1;min-width:240px"><h2>{{ plan.role }}: where you stand today</h2>
   {% if plan.has_resume %}<p class="muted" style="margin:4px 0 10px">Based on your latest uploaded resume. About {{ plan.months_to_ready }} months of study to be job-ready, then {{ 6 }} months to specialise.</p>
   {% else %}<p class="muted" style="margin:4px 0 10px">No resume uploaded yet, so every skill is shown as a gap. <a href="{{ url_for('portal.resume') }}">Upload your resume</a> for a personal plan.</p>{% endif %}
   <div class="lbl">Skills you already show</div>{% for s in plan.have %}<span class="chip">{{ s }}</span>{% else %}<span class="muted">None yet</span>{% endfor %}
   <div class="lbl" style="margin-top:10px">Skills to learn</div>{% for s in plan.missing %}<span class="chip miss">{{ s }}</span>{% else %}<span class="muted">You cover every core skill. Great!</span>{% endfor %}
  </div></div>
</div>

<div class="card"><h2 style="margin-bottom:12px">Career ladder</h2>
 <div class="fr-ladder">{% for t, y in plan.ladder %}<div class="fr-step {{ 'now' if loop.index == 2 }}"><b>{{ t }}</b><span>{{ y }}</span></div>{% if not loop.last %}<span class="fr-arrow">&rarr;</span>{% endif %}{% endfor %}</div>
 <p class="hint">Years are typical, not guaranteed. Progress depends on your results and the company.</p>
</div>

<h2 style="margin:6px 0 14px">Your roadmap, phase by phase</h2>
<div class="fr-tl">
{% for ph in plan.phases %}
 <div class="fr-phase fr-{{ ph.tone }}"><span class="fr-dot">{{ loop.index }}</span>
  <div class="fr-when">{{ ph.when }}</div><h2>{{ ph.name }}</h2><p class="muted">{{ ph.goal }}</p>
  {% for it in ph['items'] %}
  <div class="fr-item">{% if it.weeks %}<span class="wk">~{{ it.weeks }} wk</span>{% endif %}<b>{{ it.title }}</b>
   <ul>{% for line in it.detail.split(' | ') %}<li>{{ line }}</li>{% endfor %}</ul>
   {% if it.extra %}<div class="ex">{{ it.extra }}</div>{% endif %}</div>
  {% endfor %}
 </div>
{% endfor %}
</div>

<div class="grid g3" style="align-items:start">
 <div class="card"><h2 style="margin-bottom:8px">Skills to watch</h2><p class="muted" style="margin-bottom:10px">Trends in this field. They are suggestions, not predictions.</p>{% for f in plan.future %}<span class="chip">{{ f }}</span>{% endfor %}</div>
 <div class="card"><h2 style="margin-bottom:8px">Optional certifications</h2><ul style="margin:0 0 0 18px;padding:0">{% for c in plan.certs %}<li>{{ c }}</li>{% endfor %}</ul><p class="hint">Check current availability and cost with the provider.</p></div>
 <div class="card"><h2 style="margin-bottom:8px">Related roles to explore</h2>{% for r in plan.adjacent %}<span class="chip job">{{ r }}</span>{% endfor %}</div>
</div>
{% endif %}
{% endblock %}"""

STATUS_VIEW = {"Shortlisted": ("Shortlisted", "b-Shortlisted"),
               "Review": ("Under review", "b-Review"),
               "Not shortlisted": ("Not selected", "b-Not")}


@portal_bp.route("/")
def home():
    with dbc() as c:
        jobs = [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY id DESC")]
        applied = c.execute("SELECT COUNT(*) FROM applications WHERE user_id=?", (session["uid"],)).fetchone()[0]
    for j in jobs:
        j["skills"] = split_skills(j.get("skills"))
    return render_template_string(HOME_PAGE, jobs=jobs, applied=applied, name=session.get("name"))


def rank_jobs(text, uid):
    with dbc() as c:
        jobs = [dict(r) for r in c.execute("SELECT * FROM jobs ORDER BY id DESC")]
        applied = {r["job_id"] for r in c.execute("SELECT job_id FROM applications WHERE user_id=?", (uid,))}
    out = []
    for j in jobs:
        r = analyze_resume(text, j)
        plan = build_roadmap(r["missing_skills"][:4])
        out.append({"job": j, "r": r, "band": band(r["score"]), "applied": j["id"] in applied,
                    "roadmap": plan, "plan_weeks": plan_weeks(plan)})
    out.sort(key=lambda x: x["r"]["score"], reverse=True)
    return out


def remove_old_resume(old):
    """Delete a previous, unused upload (never one a recruiter can already see)."""
    if not old:
        return
    old = os.path.basename(old)
    with dbc() as c:
        used = c.execute("SELECT 1 FROM candidates WHERE filename=?", (old,)).fetchone()
    path = os.path.join(UPLOAD_DIR, old)
    if not used and old.startswith(f"u{session['uid']}_") and os.path.isfile(path):
        os.remove(path)


@portal_bp.route("/resume", methods=["GET", "POST"])
def resume():
    results, filename = None, None
    if request.method == "POST":
        f = request.files.get("resume")
        ext = os.path.splitext(f.filename)[1].lower() if f and f.filename else ""
        if not f or not f.filename:
            flash("Please choose a resume file.", "error")
        elif ext not in ALLOWED_EXT:
            flash("Only PDF, DOCX or TXT files are allowed.", "error")
        else:
            safe = secure_filename(f.filename) or f"resume{ext}"
            if not safe.lower().endswith(ext):
                safe += ext
            stored = f"u{session['uid']}_{uuid.uuid4().hex[:8]}_{safe}"
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            path = os.path.join(UPLOAD_DIR, stored)
            f.save(path)
            try:
                text = extract_text(path)
                if not text.strip():
                    raise ValueError("No readable text found. For scanned PDFs, use a text-based PDF.")
                results = rank_jobs(text, session["uid"])
                me = user_row(session["uid"])
                datastore.save_resume("Job seeker upload", f.filename, stored, text, owner_role="user",
                                      owner_id=session["uid"], owner_name=session.get("name"),
                                      candidate_name=session.get("name"), candidate_email=me["email"] if me else None)
                remove_old_resume(session.get("resume_file"))
                session["resume_file"] = stored
                filename = f.filename
            except Exception as exc:
                os.remove(path)
                flash(f"Could not read that file: {exc}", "error")
    return render_template_string(RESUME_PAGE, results=results, filename=filename)


@portal_bp.route("/apply", methods=["POST"])
def apply():
    stored = session.get("resume_file")
    path = os.path.join(UPLOAD_DIR, os.path.basename(stored)) if stored else None
    if not path or not os.path.isfile(path):
        flash("Upload your resume first.", "error")
        return redirect(url_for("portal.resume"))
    try:
        job_id = int(request.form.get("job_id", ""))
    except ValueError:
        flash("Invalid job.", "error")
        return redirect(url_for("portal.resume"))
    me = user_row(session["uid"])
    if not me:
        session.clear()
        flash("Your session expired. Please sign in again.", "error")
        return redirect(url_for("auth.login"))
    try:
        with dbc() as c:
            job = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                flash("That role no longer exists.", "error")
                return redirect(url_for("portal.resume"))
            if c.execute("SELECT 1 FROM applications WHERE user_id=? AND job_id=?", (me["id"], job_id)).fetchone():
                flash("You already applied for this role.", "error")
                return redirect(url_for("portal.applications"))
            r = analyze_resume(extract_text(path), dict(job))
            score = int(r["score"])
            cur = c.execute(
                """INSERT INTO candidates (job_id,name,email,filename,score,skill_score,education_score,
                   experience_score,project_score,semantic_score,matched_skills,missing_skills,strengths,
                   summary,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, me["name"], me["email"], os.path.basename(path), score, r["skill_score"],
                 r["education_score"], r["experience_score"], r["project_score"], r["semantic_score"],
                 ", ".join(r["matched_skills"]), ", ".join(r["missing_skills"]),
                 " | ".join(r["strengths"]), r["summary"], status_for(score), now()))
            c.execute("INSERT INTO applications (user_id, job_id, candidate_id, created_at) VALUES (?,?,?,?)",
                      (me["id"], job_id, cur.lastrowid, now()))
        flash(f"Application sent for {job['title']}.", "success")
    except sqlite3.IntegrityError:
        flash("You already applied for this role.", "error")
    return redirect(url_for("portal.applications"))


@portal_bp.route("/future")
def future():
    role = request.args.get("role", "")
    role = role if role in ROLES else next(iter(ROLES))
    try:
        hours = int(request.args.get("hours", 5))
    except ValueError:
        hours = 5
    text = None
    stored = session.get("resume_file")
    path = os.path.join(UPLOAD_DIR, os.path.basename(stored)) if stored else None
    if path and os.path.isfile(path):
        try:
            text = extract_text(path)
        except Exception:
            text = None
    plan = build_future_roadmap(role, hours, text)
    return render_template_string(FUTURE_PAGE, plan=plan, role=role, hours=plan["hours"], roles=list(ROLES),
                                  hours_choices=HOURS_CHOICES)


@portal_bp.route("/applications")
def applications():
    with dbc() as c:
        rows = c.execute(
            """SELECT a.created_at, j.title, c.score, c.status FROM applications a
               JOIN jobs j ON j.id = a.job_id LEFT JOIN candidates c ON c.id = a.candidate_id
               WHERE a.user_id=? ORDER BY a.id DESC""", (session["uid"],)).fetchall()
    apps = []
    for r in rows:
        label, badge = STATUS_VIEW.get(r["status"], ("Under review", "b-Review"))
        apps.append({"title": r["title"], "created_at": r["created_at"].replace("T", " "),
                     "score": r["score"], "label": label, "badge": badge})
    return render_template_string(APPLICATIONS_PAGE, apps=apps)


# ------------------------------------------------------------------
# Hook for app.py
# ------------------------------------------------------------------
def init_accounts(app):
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    init_accounts_db()
    app.register_blueprint(auth_bp)
    app.register_blueprint(portal_bp)
    app.register_blueprint(recruiter_bp)          # interview questions + blind screening (recruiter only)
    app.before_request(guard)
