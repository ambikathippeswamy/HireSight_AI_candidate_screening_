"""
AI Career Hub  -  extra feature for the AI Candidate Screening Pipeline
=======================================================================
1. AI chat board   : answers questions about YOUR screening data (jobs, shortlisted,
                      top candidates, skills) and about vacancies near you.
2. Nearby vacancies: the user adds a location (city name or "Use my location") and the
                      page lists the closest companies and their open roles.

Works fully offline. Optional: set the environment variable ANTHROPIC_API_KEY to let a
real LLM answer the questions that the built-in rules cannot.

VACANCIES: by default the companies below are DEMO data (fictional). For REAL vacancies set the
environment variables ADZUNA_APP_ID and ADZUNA_APP_KEY (free keys from developer.adzuna.com);
the app then shows live jobs and falls back to the demo data if the service is unreachable.

Hook it into app.py (see accounts.py for the login / roles part):
    from career_hub import career_bp
    app.register_blueprint(career_bp)

The chat is ROLE-AWARE: recruiters can ask about screening data (shortlisted, top
candidates); job seekers can not see any candidate data.
"""
import html
import json
import math
import os
import random
import re
import sqlite3
import time
import urllib.parse
import urllib.request

from flask import Blueprint, jsonify, render_template_string, request, session

from insights import ROLES, build_roadmap, find_skill, future_text, roadmap_text

career_bp = Blueprint("career", __name__, url_prefix="/career")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "screening.db")  # same database app.py uses

# ------------------------------------------------------------------
# 1. DEMO DATA: cities, roles, companies
# ------------------------------------------------------------------
CITIES = {  # key: (display name, latitude, longitude)
    "bengaluru": ("Bengaluru", 12.9716, 77.5946),
    "hyderabad": ("Hyderabad", 17.3850, 78.4867),
    "chennai": ("Chennai", 13.0827, 80.2707),
    "pune": ("Pune", 18.5204, 73.8567),
    "mumbai": ("Mumbai", 19.0760, 72.8777),
    "delhi": ("Delhi", 28.6139, 77.2090),
    "gurugram": ("Gurugram", 28.4595, 77.0266),
    "noida": ("Noida", 28.5355, 77.3910),
    "kolkata": ("Kolkata", 22.5726, 88.3639),
    "ahmedabad": ("Ahmedabad", 23.0225, 72.5714),
    "kochi": ("Kochi", 9.9312, 76.2673),
    "coimbatore": ("Coimbatore", 11.0168, 76.9558),
    "mysuru": ("Mysuru", 12.2958, 76.6394),
    "mangaluru": ("Mangaluru", 12.9141, 74.8560),
    "jaipur": ("Jaipur", 26.9124, 75.7873),
    "chandigarh": ("Chandigarh", 30.7333, 76.7794),
    "indore": ("Indore", 22.7196, 75.8577),
    "visakhapatnam": ("Visakhapatnam", 17.6868, 83.2185),
    "thiruvananthapuram": ("Thiruvananthapuram", 8.5241, 76.9366),
}
CITY_ALIASES = {
    "bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "gurgaon": "gurugram",
    "vizag": "visakhapatnam", "mysore": "mysuru", "cochin": "kochi", "calcutta": "kolkata",
    "new delhi": "delhi", "trivandrum": "thiruvananthapuram", "mangalore": "mangaluru",
}

_PREFIX = ["Nimbus", "Brightwave", "Quantix", "Lumina", "Vertex", "Orbit", "Pinnacle", "Zenith",
           "Cobalt", "Aurora", "Helix", "Nexora", "Skyline", "Evergreen", "Catalyst", "Ironwood"]
_SUFFIX = ["Labs", "Systems", "Technologies", "Software", "Analytics", "Cloud", "Digital", "Solutions"]

_COMPANIES = None


def build_companies():
    """Deterministic demo dataset: ~10 fictional companies around every city."""
    companies = []
    for key, (city, lat, lng) in CITIES.items():
        rng = random.Random(key)
        names = rng.sample([f"{p} {s}" for p in _PREFIX for s in _SUFFIX], 10)
        for i, name in enumerate(names):
            spread = 0.15 if i < 7 else 0.35          # last 3 are on the outskirts
            vacancies = []
            for role in rng.sample(list(ROLES), rng.randint(2, 4)):
                lo = rng.choice([4, 6, 8, 10, 12, 15])
                vacancies.append({
                    "title": role,
                    "role": role,
                    "skills": ROLES[role],
                    "experience": rng.choice(["0-2 years", "1-3 years", "2-5 years", "3-6 years"]),
                    "salary": f"{lo}-{lo + rng.choice([3, 4, 6, 8])} LPA",
                    "mode": rng.choice(["Onsite", "Hybrid", "Remote"]),
                })
                vacancies[-1]["level"] = "Fresher" if vacancies[-1]["experience"].startswith("0") else "Experienced"
            irng = random.Random(f"{key}:{name}:internships")      # separate generator: the data above stays the same
            for role in irng.sample(list(ROLES), 2):
                if irng.random() < 0.5:
                    k = irng.choice([10, 12, 15, 20])
                    vacancies.append({
                        "title": f"{role} Intern", "role": role, "skills": ROLES[role], "experience": "Internship",
                        "salary": f"Stipend {k}-{k + irng.choice([5, 8, 10])}k/month",
                        "mode": irng.choice(["Onsite", "Hybrid", "Remote"]), "level": "Internship",
                    })
            companies.append({
                "name": name, "city": city,
                "lat": lat + rng.uniform(-spread, spread),
                "lng": lng + rng.uniform(-spread, spread),
                "vacancies": vacancies,
            })
    return companies


def companies():
    global _COMPANIES
    if _COMPANIES is None:
        _COMPANIES = build_companies()
    return _COMPANIES


# ------------------------------------------------------------------
# 2. LOCATION HELPERS
# ------------------------------------------------------------------
def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def find_city(text):
    """Return a city key if the text mentions one (or an alias), else None."""
    t = text.lower()
    for alias, key in CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", t):
            return key
    for key in CITIES:
        if re.search(rf"\b{re.escape(key)}\b", t):
            return key
    return None


def city_location(key):
    name, lat, lng = CITIES[key]
    return {"lat": lat, "lng": lng, "label": name}


def nearest_city(lat, lng):
    key = min(CITIES, key=lambda k: haversine_km(lat, lng, CITIES[k][1], CITIES[k][2]))
    return CITIES[key][0], round(haversine_km(lat, lng, CITIES[key][1], CITIES[key][2]))


def level_from_text(text):
    """'internship' / 'fresher' when the message asks for them, else ''."""
    t = text.lower()
    if re.search(r"\b(interns?|internships?|trainees?)\b", t):
        return "internship"
    if re.search(r"\b(freshers?|fresh graduates?|entry[- ]level|campus|no experience|0 experience)\b", t):
        return "fresher"
    return ""


def role_terms(text):
    """Roles / skills mentioned in a message or filter, used to narrow vacancies."""
    t = text.lower()
    roles = [r for r in ROLES if r.lower() in t]
    skills = {s for sk in ROLES.values() for s in sk
              if re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", t)}
    return roles, skills


def search_vacancies(lat, lng, radius_km=40, query="", level=""):
    roles, skills = role_terms(query)
    want = {"fresher": "Fresher", "internship": "Internship"}.get(level)
    out = []
    for c in companies():
        d = haversine_km(lat, lng, c["lat"], c["lng"])
        if d > radius_km:
            continue
        vac = c["vacancies"]
        if want:
            vac = [v for v in vac if v.get("level") == want]
        if roles or skills:
            vac = [v for v in vac if v.get("role", v["title"]) in roles or skills & set(v["skills"])]
        if vac:
            out.append({"name": c["name"], "city": c["city"], "distance_km": round(d, 1), "vacancies": vac})
    out.sort(key=lambda x: x["distance_km"])
    return out


# ------------------------------------------------------------------
# 2b. LIVE VACANCIES (optional, Adzuna job-search API, India)
# ------------------------------------------------------------------
_LIVE_CACHE = {}          # (city, query, radius) -> (timestamp, jobs)   10 minute cache
_TAG_RE = re.compile(r"<[^>]+>")


def live_enabled():
    return bool(os.environ.get("ADZUNA_APP_ID") and os.environ.get("ADZUNA_APP_KEY"))


def _clean(text, limit=140):
    return _TAG_RE.sub("", str(text or "")).strip()[:limit]


def fetch_live_jobs(city_name, query="", radius_km=40, limit=15):
    """Returns a list of jobs, or None when live search is off or failed."""
    if not live_enabled():
        return None
    key = (city_name.lower(), query.lower().strip(), int(radius_km))
    hit = _LIVE_CACHE.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    params = {"app_id": os.environ["ADZUNA_APP_ID"], "app_key": os.environ["ADZUNA_APP_KEY"],
              "results_per_page": limit, "where": city_name, "distance": int(radius_km),
              "content-type": "application/json"}
    if query:
        params["what"] = query
    url = "https://api.adzuna.com/v1/api/jobs/in/search/1?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "HireSight/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode())
        jobs = []
        for j in data.get("results", []):
            link = str(j.get("redirect_url") or "")
            if not link.startswith(("http://", "https://")):
                link = ""                                   # never allow javascript: or other schemes
            lo, hi = j.get("salary_min"), j.get("salary_max")
            salary = f"est. {lo / 100000:.1f}-{hi / 100000:.1f} LPA" if lo and hi else ""
            jobs.append({"title": _clean(j.get("title")),
                         "company": _clean((j.get("company") or {}).get("display_name")),
                         "location": _clean((j.get("location") or {}).get("display_name")),
                         "salary": salary, "posted": str(j.get("created") or "")[:10], "url": link})
    except Exception:
        return None
    _LIVE_CACHE[key] = (time.time(), jobs)
    return jobs


LEVEL_WORD = {"fresher": "fresher", "internship": "intern"}      # added to the live search words


def vacancy_feed(loc, radius, query="", level=""):
    """Returns (source, items, fallback). source is 'live' or 'demo'; fallback=True when live was
    switched on but could not be reached.  level: '', 'fresher' or 'internship'."""
    city_name, _ = nearest_city(loc["lat"], loc["lng"])
    live = fetch_live_jobs(city_name, f"{query} {LEVEL_WORD.get(level, '')}".strip(), radius)
    if live is not None:
        return "live", live, False
    return "demo", search_vacancies(loc["lat"], loc["lng"], radius, query, level), live_enabled()


def query_from_message(message):
    roles, skills = role_terms(message)
    return roles[0] if roles else " ".join(sorted(skills))


# ------------------------------------------------------------------
# 3. DATABASE HELPERS (reads your existing screening.db)
# ------------------------------------------------------------------
def query(sql, args=()):
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, args).fetchall()
        conn.close()
        return rows
    except sqlite3.Error:
        return []


def stats_text():
    rows = query("SELECT status, COUNT(*) AS n FROM candidates GROUP BY status")
    jobs = query("SELECT COUNT(*) AS n FROM jobs")
    total = sum(r["n"] for r in rows)
    if not total:
        return "There are no screening results yet. Create a job and upload resumes first."
    by = {r["status"]: r["n"] for r in rows}
    return (f"You have {jobs[0]['n']} job openings and {total} screening results.\n"
            f"Shortlisted: {by.get('Shortlisted', 0)}\nReview: {by.get('Review', 0)}\n"
            f"Not shortlisted: {by.get('Not shortlisted', 0)}")


def find_job(text):
    t = text.lower()
    jobs = query("SELECT id, title, skills FROM jobs")
    best = None
    for j in jobs:
        if j["title"].lower() in t and (best is None or len(j["title"]) > len(best["title"])):
            best = j
    return best


def top_candidates_text(text):
    blind = session.get("role") == "recruiter" and bool(session.get("blind"))   # blind screening hides names
    job = find_job(text)
    if job:
        rows = query("SELECT id, name, score, status FROM candidates WHERE job_id=? ORDER BY score DESC LIMIT 5", (job["id"],))
        head = f"Top candidates for {job['title']}:"
    else:
        rows = query("SELECT c.id, c.name, c.score, c.status, j.title FROM candidates c JOIN jobs j ON j.id=c.job_id "
                     "ORDER BY c.score DESC LIMIT 5")
        head = "Top 5 matches across all jobs:"
    if not rows:
        return "No candidates found yet for that."
    lines = [head]
    for i, r in enumerate(rows, 1):
        extra = f" for {r['title']}" if "title" in r.keys() else ""
        who = f"Candidate #{r['id']}" if blind else r["name"]
        lines.append(f"{i}. {who} - score {r['score']}{extra} ({r['status']})")
    return "\n".join(lines)


def jobs_text(role="recruiter"):
    rows = query("SELECT title, experience, vacancies FROM jobs ORDER BY id DESC LIMIT 12")
    if not rows:
        return "No jobs created yet."
    title = "Your latest job openings:" if role == "recruiter" else "Open roles you can apply for:"
    return title + "\n" + "\n".join(f"- {r['title']} ({r['experience'] or 'any experience'}) - {r['vacancies']} vacanc{'y' if r['vacancies'] == 1 else 'ies'}" for r in rows)


def skills_text(text):
    job = find_job(text)
    if job:
        return f"Required skills for {job['title']}: {job['skills']}"
    roles, _ = role_terms(text)
    if roles:
        return f"Typical skills for {roles[0]}: " + ", ".join(ROLES[roles[0]])
    return "Tell me a role, for example: skills for Data Analyst."


# ------------------------------------------------------------------
# 4. THE CHATBOT (role-aware)
# ------------------------------------------------------------------
HELP_RECRUITER = ("Hi! I am the HireSight career assistant. Try:\n"
                  "- how many shortlisted\n"
                  "- top candidates for Data Analyst\n"
                  "- show my jobs  /  skills for Cloud Engineer\n"
                  "- roadmap for Docker  /  future roadmap for Data Analyst\n"
                  "- vacancies near me  /  jobs in Pune\n"
                  "- resume tips  /  interview tips")
HELP_USER = ("Hi! I am the HireSight career assistant. Try:\n"
             "- vacancies near me  /  jobs in Pune\n"
             "- python jobs near Bengaluru\n"
             "- fresher jobs near me  /  internships near Pune\n"
             "- show open roles  /  skills for Cloud Engineer\n"
             "- roadmap for Docker  /  future roadmap for Data Analyst\n"
             "- my applications\n"
             "- resume tips  /  interview tips")
RECRUITER_ONLY = "That information is only available to recruiters."

RESUME_TIPS = ("Resume tips:\n- Put the skills from the job description in a clear Skills section.\n"
               "- Write projects with action words (built, developed, implemented).\n"
               "- State your years of experience and degree clearly.\n- Keep it to 1-2 pages.")
INTERVIEW_TIPS = ("Interview tips:\n- Revise the required skills of the role.\n"
                  "- Prepare 2 projects you can explain end to end.\n- Practice answers with numbers and results.\n"
                  "- Ask the company about team, tools and growth.")

STATUS_LABEL = {"Shortlisted": "Shortlisted", "Review": "Under review", "Not shortlisted": "Not selected"}


def help_text(role):
    return HELP_RECRUITER if role == "recruiter" else HELP_USER


def applications_text(uid):
    if not uid:
        return "Sign in to see your applications."
    rows = query("SELECT j.title, c.status FROM applications a JOIN jobs j ON j.id=a.job_id "
                 "LEFT JOIN candidates c ON c.id=a.candidate_id WHERE a.user_id=? ORDER BY a.id DESC LIMIT 5", (uid,))
    if not rows:
        return "You have not applied to any role yet. Open 'Resume match' to find roles that fit you."
    return "Your latest applications:\n" + "\n".join(
        f"- {r['title']}: {STATUS_LABEL.get(r['status'], 'Under review')}" for r in rows)


def vacancies_text(loc, message):
    if not loc:
        return ("Please set your location first: type a city (for example 'vacancies near Pune') "
                "or press 'Use my location' on the right.")
    level = level_from_text(message)
    kind = {"fresher": " fresher", "internship": " internship"}.get(level, "")
    source, items, fallback = vacancy_feed(loc, 40, query_from_message(message), level)
    label = loc.get("label", "you")
    if source == "live":
        if not items:
            return f"I found no live{kind} vacancies near {label} for that search. Try a different role or city."
        lines = [f"{len(items)} live{kind} vacancies near {label} (source: Adzuna):"]
        for i, j in enumerate(items[:5], 1):
            lines.append(f"{i}. {j['title']} - {j['company']} - {j['location']}")
        if len(items) > 5:
            lines.append("See the full list on the right.")
        return "\n".join(lines)
    prefix = "Live search is unavailable right now, so these are demo results.\n" if fallback else ""
    if not items:
        city, km = nearest_city(loc["lat"], loc["lng"])
        return prefix + (f"I found no matching demo{kind} vacancies within 40 km of {label}. "
                         f"The nearest supported city is {city} (about {km} km away).")
    what = f" with{kind} vacancies" if kind else ""
    lines = [f"{len(items)} demo companies{what} near {label} (closest first):"]
    for i, co in enumerate(items[:5], 1):
        roles = ", ".join(f"{v['title']} ({v['salary']})" for v in co["vacancies"][:3])
        lines.append(f"{i}. {co['name']} - {co['distance_km']} km - {roles}")
    if len(items) > 5:
        lines.append("See the full list on the right.")
    return prefix + "\n".join(lines)


def future_reply(text):
    roles, _ = role_terms(text)
    if roles:
        return future_text(roles[0])
    return ("Tell me which role, for example: future roadmap for Data Analyst. "
            "You can also open 'Future roadmap' in the menu for a plan based on your resume.")


def roadmap_reply(text):
    roles, _ = role_terms(text)
    if roles:
        plan = build_roadmap(ROLES[roles[0]])
        lines = [f"Learning roadmap for {roles[0]} (about {sum(p['weeks'] for p in plan)} weeks at 5 hours a week):"]
        lines += [f"{i}. {p['label']} (about {p['weeks']} weeks): {p['steps'][0]}" for i, p in enumerate(plan, 1)]
        lines.append("Ask 'roadmap for <skill>' to get every step for one skill.")
        return "\n".join(lines)
    skill = find_skill(text)
    if skill:
        return roadmap_text(skill)
    return "Tell me which skill or role, for example: roadmap for Docker, or roadmap for Data Analyst."


def llm_reply(message, loc, role):
    """Optional: real AI answer. Returns None if no key / any error."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    # Candidate statistics are given to the model ONLY for recruiters.
    context = stats_text() if role == "recruiter" else "Role: job seeker. Do not discuss other candidates."
    if loc:
        context += "\nUser location: " + str(loc.get("label"))
        for c in search_vacancies(loc["lat"], loc["lng"], 40)[:5]:
            context += f"\n- {c['name']} ({c['distance_km']} km): " + ", ".join(v["title"] for v in c["vacancies"])
    system = ("You are the HireSight career assistant inside a resume-screening app. Answer in under 120 words, "
              "plain text, no markdown. Use only the context below for numbers and vacancies; vacancies are demo "
              "data. Context:\n" + context)
    body = json.dumps({"model": os.environ.get("CHAT_MODEL", "claude-sonnet-5-5"), "max_tokens": 400,
                       "system": system, "messages": [{"role": "user", "content": message}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode())
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip() or None
    except Exception:
        return None


def answer(message, loc, role="user", uid=None):
    """Returns (reply_text, new_location_or_None). role is 'recruiter' or 'user'."""
    recruiter = role == "recruiter"
    m = message.lower().strip()
    new_loc = None
    city = find_city(m)
    if city:
        new_loc = city_location(city)
        loc = new_loc

    near = re.search(r"\b(near|nearby|around|surround\w*|vacanc\w*|compan\w*|hiring|location|freshers?|internships?|interns)\b", m)
    if near or (city and re.search(r"\b(jobs?|roles?|openings?|work|career|positions?)\b", m)):
        return vacancies_text(loc, m), new_loc
    if re.search(r"\bmy (applications?|applied)\b|\bapplication status\b", m):
        return (applications_text(uid) if not recruiter else RECRUITER_ONLY.replace("recruiters", "job seekers")), new_loc
    if re.search(r"\b(top|best)\b.*\b(candidates?|resumes?|matches)\b|\bshortlisted for\b", m):
        return (top_candidates_text(m) if recruiter else RECRUITER_ONLY), new_loc
    if re.search(r"\b(future|career path|career roadmap|long.?term)\b", m):
        return future_reply(m), new_loc
    if re.search(r"\b(roadmap|how (do i|to|can i) learn|learn|study|upskill)\b", m):
        return roadmap_reply(m), new_loc
    if re.search(r"\b(skills?)\b", m):
        return skills_text(m), new_loc
    if re.search(r"\b(how many|stats?|summary|overview|shortlisted|results)\b", m):
        return (stats_text() if recruiter else RECRUITER_ONLY), new_loc
    if re.search(r"\b(jobs?|roles?|openings?|positions?)\b", m) and re.search(r"\b(list|show|which|what|all|configured|my|open)\b", m):
        return jobs_text(role), new_loc
    if re.search(r"\bresume\b.*\b(tips?|improve|better)\b|\b(tips?|improve)\b.*\bresume\b", m):
        return RESUME_TIPS, new_loc
    if "interview" in m:
        return INTERVIEW_TIPS, new_loc
    if re.fullmatch(r"(hi+|hello+|hey+|help|\?)\W*", m):
        return help_text(role), new_loc
    ai = llm_reply(message, loc, role)
    if ai:
        return ai, new_loc
    return "I did not understand that.\n\n" + help_text(role), new_loc


# ------------------------------------------------------------------
# 5. ROUTES
# ------------------------------------------------------------------
def parse_loc(d):
    try:
        lat, lng = float(d["lat"]), float(d["lng"])
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            return {"lat": lat, "lng": lng, "label": str(d.get("label") or "your location")[:60]}
    except (KeyError, TypeError, ValueError):
        pass
    return None


@career_bp.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", ""))[:500].strip()
    if not message:
        return jsonify(reply="Please type a message.")
    # least privilege: anything that is not explicitly a recruiter is treated as a job seeker
    role = "recruiter" if session.get("role") == "recruiter" else "user"
    reply, new_loc = answer(message, parse_loc(data.get("location") or {}), role, session.get("uid"))
    return jsonify(reply=reply, location=new_loc)


@career_bp.route("/api/geocode")
def api_geocode():
    key = find_city(request.args.get("q", ""))
    if not key:
        return jsonify(error="City not found. Supported: " + ", ".join(v[0] for v in CITIES.values())), 404
    return jsonify(city_location(key))


@career_bp.route("/api/vacancies")
def api_vacancies():
    loc = parse_loc(request.args)
    if not loc:
        return jsonify(error="Invalid location"), 400
    try:
        radius = min(200, max(5, float(request.args.get("radius", 40))))
    except ValueError:
        radius = 40
    level = request.args.get("level", "")
    level = level if level in ("fresher", "internship") else ""
    source, items, fallback = vacancy_feed(loc, radius, request.args.get("role", ""), level)
    city, km = nearest_city(loc["lat"], loc["lng"])
    payload = dict(location=loc, nearest_city=city, nearest_city_km=km, radius=radius,
                   source=source, fallback=fallback, count=len(items), level=level)
    payload["jobs" if source == "live" else "companies"] = items
    return jsonify(payload)


USER_CHIPS = ["vacancies near me", "fresher jobs near me", "internships near me", "show open roles", "future roadmap for Data Analyst", "my applications", "resume tips"]
RECRUITER_CHIPS = ["how many shortlisted", "top candidates", "vacancies near me", "roadmap for Docker", "resume tips"]


@career_bp.route("/")
def page():
    chips = RECRUITER_CHIPS if session.get("role") == "recruiter" else USER_CHIPS
    options = "".join(f"<option>{html.escape(r)}</option>" for r in ROLES)
    body = PAGE_BODY.replace("__OPTIONS__", options).replace("__CHIPS__", json.dumps(chips))
    template = ('{% extends "base.html" %}{% block title %}AI Career Hub | HireSight{% endblock %}'
                '{% block content %}{% raw %}' + body + '{% endraw %}{% endblock %}')
    return render_template_string(template)


# The page body is placed inside base.html, so it shares the sidebar of the rest of the app.
PAGE_BODY = r"""
<style>
.ch-grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;align-items:start}
@media(max-width:1000px){.ch-grid{grid-template-columns:1fr}}
#chat{height:380px;overflow:auto;display:flex;flex-direction:column;gap:8px;padding:4px}
.ch-msg{max-width:88%;padding:9px 12px;border-radius:12px;font-size:13px;line-height:1.45;white-space:pre-wrap}
.ch-bot{background:var(--brand-soft);align-self:flex-start}.ch-me{background:var(--brand);color:#fff;align-self:flex-end}
.ch-row{display:flex;gap:8px;margin-top:10px}.ch-row input,.ch-row select{flex:1;width:auto;min-width:0}
.ch-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.ch-chip{background:var(--brand-soft);color:var(--brand-dark);border-radius:20px;padding:5px 11px;font-size:12px;font-weight:600;cursor:pointer}
.ch-co{border:1px solid var(--line);border-radius:11px;padding:11px;margin-top:10px}
.ch-dist{float:right;color:var(--brand);font-weight:700;font-size:12px}
.ch-v{font-size:12px;color:var(--ink2);margin-top:6px}
.ch-tag{display:inline-block;background:var(--brand-soft);color:var(--brand-dark);border-radius:5px;padding:1px 6px;margin:2px 3px 0 0;font-size:11px}
#list{max-height:430px;overflow:auto}.ch-note{font-size:11px;color:var(--faint);margin-top:8px}.ch-err{color:var(--red);font-size:12px;margin-top:6px}
</style>
<div class="page-head"><div><h1>AI Career Hub</h1>
<p class="sub">Chat with the assistant and discover companies hiring around you.</p></div></div>
<div class="ch-grid">
 <section class="card"><h2>AI chat board</h2><div id="chat" style="margin-top:12px"></div>
  <div class="ch-chips" id="chips"></div>
  <div class="ch-row"><input id="msg" placeholder="Ask me anything..." autocomplete="off"><button class="btn" id="send" type="button">Send</button></div></section>
 <section class="card"><h2>Vacancies near you</h2>
  <div class="ch-row"><input id="city" placeholder="Type your city e.g. Bengaluru"><button class="btn" id="setCity" type="button">Set</button></div>
  <div class="ch-row"><button class="btn ghost" id="geo" type="button">Use my location</button>
   <select id="radius"><option value="20">20 km</option><option value="40" selected>40 km</option><option value="80">80 km</option></select>
   <select id="role"><option value="">All roles</option>__OPTIONS__</select>
   <select id="level"><option value="">All levels</option><option value="fresher">Fresher (0-2 yrs)</option><option value="internship">Internships</option></select></div>
  <div id="locLabel" class="sub" style="margin:10px 0 0">No location set yet.</div><div id="err" class="ch-err"></div>
  <div id="list"></div><div class="ch-note" id="srcNote">Set a location to see vacancies.</div></section>
</div>
<script>
var loc=null,$=function(i){return document.getElementById(i)};
function add(role,text){var d=document.createElement("div");d.className="ch-msg "+(role==="me"?"ch-me":"ch-bot");d.textContent=text;$("chat").appendChild(d);$("chat").scrollTop=1e9}
function post(text){add("me",text);fetch("/career/api/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:text,location:loc})})
 .then(function(r){return r.json()}).then(function(d){add("bot",d.reply||d.error||"Something went wrong.");if(d.location)setLoc(d.location)}).catch(function(){add("bot","Could not reach the server.")})}
function setLoc(l){loc=l;load()}
function load(){if(!loc)return;$("err").textContent="";
 var u="/career/api/vacancies?lat="+loc.lat+"&lng="+loc.lng+"&radius="+$("radius").value+"&role="+encodeURIComponent($("role").value)+"&level="+$("level").value+"&label="+encodeURIComponent(loc.label||"");
 fetch(u).then(function(r){return r.json()}).then(function(d){
  if(d.error){$("err").textContent=d.error;return}
  var live=d.source==="live";
  $("locLabel").textContent=(loc.label||"Your location")+" - nearest city: "+d.nearest_city+" ("+d.nearest_city_km+" km) - "+d.count+(live?" live jobs":" companies");
  $("srcNote").textContent=live?"Live vacancies from Adzuna. Check the details on the employer's website before you apply.":(d.fallback?"Live search is unavailable right now. Showing demo data (fictional companies).":"Demo data: fictional companies for project demonstration. Add Adzuna keys to see live vacancies.");
  var box=$("list");box.textContent="";
  if(!d.count){var p=document.createElement("div");p.className="ch-v";p.textContent="Nothing found. Try a bigger radius or a different role.";box.appendChild(p)}
  if(live){d.jobs.forEach(function(j){var el=document.createElement("div");el.className="ch-co";
   var h=document.createElement("div");var b=document.createElement("b");b.textContent=j.title;h.appendChild(b);
   if(j.posted){var s=document.createElement("span");s.className="ch-dist";s.textContent=j.posted;h.appendChild(s)}el.appendChild(h);
   var x=document.createElement("div");x.className="ch-v";x.textContent=[j.company,j.location,j.salary].filter(Boolean).join(" - ");el.appendChild(x);
   if(/^https?:\/\//.test(j.url)){var a=document.createElement("a");a.href=j.url;a.target="_blank";a.rel="noopener noreferrer";a.textContent="View and apply";a.className="ch-v";a.style.display="inline-block";el.appendChild(a)}
   box.appendChild(el)})}
  else{d.companies.forEach(function(c){var el=document.createElement("div");el.className="ch-co";
   var h=document.createElement("div");var b=document.createElement("b");b.textContent=c.name;var s=document.createElement("span");s.className="ch-dist";s.textContent=c.distance_km+" km";h.appendChild(b);h.appendChild(s);el.appendChild(h);
   c.vacancies.forEach(function(v){var x=document.createElement("div");x.className="ch-v";x.textContent=v.title+" - "+v.experience+" - "+v.salary+" - "+v.mode+" ";
    v.skills.forEach(function(k){var t=document.createElement("span");t.className="ch-tag";t.textContent=k;x.appendChild(t)});el.appendChild(x)});
   box.appendChild(el)})}})}
$("send").onclick=function(){var t=$("msg").value.trim();if(t){$("msg").value="";post(t)}};
$("msg").onkeydown=function(e){if(e.key==="Enter")$("send").click()};
$("setCity").onclick=function(){fetch("/career/api/geocode?q="+encodeURIComponent($("city").value)).then(function(r){return r.json()}).then(function(d){
 if(d.error){$("err").textContent=d.error}else setLoc(d)})};
$("city").onkeydown=function(e){if(e.key==="Enter")$("setCity").click()};
$("geo").onclick=function(){if(!navigator.geolocation){$("err").textContent="Location is not supported in this browser.";return}
 navigator.geolocation.getCurrentPosition(function(p){setLoc({lat:p.coords.latitude,lng:p.coords.longitude,label:"Your current location"})},
 function(){$("err").textContent="Location permission denied. Type your city instead."})};
$("radius").onchange=load;$("role").onchange=load;$("level").onchange=load;
__CHIPS__.forEach(function(t){var c=document.createElement("span");c.className="ch-chip";c.textContent=t;c.onclick=function(){post(t)};$("chips").appendChild(c)});
add("bot","Hi! I am the HireSight career assistant. Set your location on the right, then ask: vacancies near me, or python jobs near Pune.");
</script>
"""
