"""
Generates a demo dataset for HireSight:
  dataset/jobs.csv            - 15 job openings
  dataset/resumes/*.txt       - 500 synthetic resumes (fictional people, strong / average / weak mix)
  dataset/resumes_labels.csv  - which profile and quality tier each resume was built from

Run:  python generate_dataset.py
Then: python seed_db.py
"""
import csv
import os
import random
import re

random.seed(2026)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset")
RES = os.path.join(OUT, "resumes")
os.makedirs(RES, exist_ok=True)
for old in os.listdir(RES):                     # start clean so the folder always holds exactly 500 files
    if old.endswith(".txt"):
        os.remove(os.path.join(RES, old))

# title, skills, education, experience, description
JOBS = [
    ("Python Developer", "python, flask, sql, git, rest api", "B.E / B.Tech", "1-3 years", "Build and maintain backend web applications and REST APIs using Python and Flask."),
    ("Data Analyst", "python, sql, excel, power bi, data analysis, pandas", "Bachelor degree", "0-2 years", "Analyse business data, build dashboards and present clear insights to managers."),
    ("Machine Learning Engineer", "python, machine learning, deep learning, tensorflow, scikit-learn, numpy", "B.E / M.Tech", "2-4 years", "Design, train and deploy machine learning models for production use."),
    ("Full Stack Developer", "javascript, react, node.js, mongodb, html, css, git", "B.E / B.Tech", "1-3 years", "Develop end-to-end web applications with React on the front end and Node.js on the back end."),
    ("NLP Engineer", "python, nlp, pytorch, deep learning, pandas, docker", "M.Tech / Master", "2-5 years", "Build NLP pipelines for text classification, search and information extraction."),
    ("MLOps Engineer", "python, docker, kubernetes, mlflow, aws", "B.E / B.Tech", "2-5 years", "Automate training, deployment and monitoring of machine learning models."),
    ("BI Developer", "power bi, sql, dax, data modeling, excel", "Bachelor degree", "1-4 years", "Model data and build interactive Power BI reports for business teams."),
    ("Business Analyst", "sql, excel, power bi, requirements gathering, communication", "Bachelor degree", "1-4 years", "Gather requirements, analyse processes and work with developers and stakeholders."),
    ("Cloud Engineer", "aws, terraform, linux, docker, python", "B.E / B.Tech", "2-5 years", "Design and run secure, scalable cloud infrastructure using infrastructure as code."),
    ("Cybersecurity Analyst", "networking, linux, security, siem, python", "B.E / B.Tech", "1-4 years", "Monitor systems, investigate alerts and improve the security of company networks."),
    ("QA Automation Engineer", "selenium, python, testing, git, sql", "B.E / B.Tech", "1-4 years", "Create automated test suites and improve the quality of web applications."),
    ("Android Developer", "kotlin, java, android, rest api, git", "B.E / B.Tech", "1-4 years", "Build and maintain Android apps that connect to REST services."),
    ("Node.js Backend Developer", "node.js, express, mongodb, rest api, javascript", "B.E / B.Tech", "1-4 years", "Create scalable backend services and APIs with Node.js and MongoDB."),
    ("Frontend Developer", "javascript, react, html, css, typescript", "B.E / B.Tech", "1-3 years", "Build fast, accessible and responsive user interfaces with React and TypeScript."),
    ("DevOps Engineer", "docker, kubernetes, linux, git, aws, terraform", "B.E / B.Tech", "2-5 years", "Automate builds, deployments and monitoring so teams can ship safely and often."),
]

# related skills a candidate may also list for each role
EXTRAS = {
    "Python Developer": ["Django", "MySQL", "Docker", "HTML", "Linux", "Pytest"],
    "Data Analyst": ["Tableau", "Statistics", "Matplotlib", "Communication", "Google Sheets"],
    "Machine Learning Engineer": ["Pandas", "Docker", "SQL", "Keras", "Git", "Jupyter"],
    "Full Stack Developer": ["TypeScript", "Express", "Docker", "REST API", "SQL", "Redux"],
    "NLP Engineer": ["Transformers", "spaCy", "NLTK", "SQL", "Git", "Scikit-learn"],
    "MLOps Engineer": ["Linux", "Git", "Terraform", "Jenkins", "Prometheus", "Airflow"],
    "BI Developer": ["Python", "Tableau", "SSIS", "Azure", "Communication"],
    "Business Analyst": ["Jira", "Tableau", "Agile", "Process mapping", "Python"],
    "Cloud Engineer": ["Kubernetes", "Git", "Ansible", "Networking", "Bash"],
    "Cybersecurity Analyst": ["AWS", "Wireshark", "Nmap", "Splunk", "Bash"],
    "QA Automation Engineer": ["Jenkins", "Postman", "Java", "Agile", "Docker"],
    "Android Developer": ["Firebase", "SQLite", "Jetpack Compose", "MVVM", "Retrofit"],
    "Node.js Backend Developer": ["TypeScript", "Redis", "Docker", "SQL", "AWS"],
    "Frontend Developer": ["Redux", "Tailwind CSS", "Git", "Figma", "Jest"],
    "DevOps Engineer": ["Python", "Jenkins", "Ansible", "Prometheus", "Grafana", "Bash"],
}

FIRST = ["Aarav", "Ananya", "Rohan", "Priya", "Karthik", "Sneha", "Vikram", "Divya", "Arjun", "Meera", "Rahul", "Kavya",
         "Nikhil", "Pooja", "Suresh", "Isha", "Manoj", "Lakshmi", "Varun", "Neha", "Aditya", "Shruti", "Harsha", "Deepa",
         "Pranav", "Riya", "Sanjay", "Anjali", "Tarun", "Nandini", "Gaurav", "Swati", "Mohan", "Bhavana", "Kiran", "Ritu",
         "Naveen", "Sowmya", "Dinesh", "Keerthi", "Vivek", "Madhuri", "Akash", "Pallavi", "Rakesh", "Sindhu", "Ajay", "Tanvi",
         "Yash", "Chaitra", "Ishaan", "Sahana", "Rohit", "Aishwarya", "Abhishek", "Jyoti", "Sagar", "Amrita", "Lokesh", "Vidya"]
LAST = ["Sharma", "Reddy", "Nair", "Iyer", "Patel", "Gowda", "Kumar", "Rao", "Singh", "Hegde", "Joshi", "Menon", "Shetty",
        "Verma", "Bhat", "Kulkarni", "Pillai", "Desai", "Naidu", "Chopra", "Mishra", "Gupta", "Banerjee", "Das", "Mehta",
        "Prasad", "Shenoy", "Acharya", "Kamath", "Jain", "Agarwal", "Bose", "Chandra", "Yadav", "Thakur", "Rangan", "Murthy",
        "Pandey", "Saxena", "Ghosh", "Srinivas", "Hosur", "Kaur", "Malhotra", "Sinha", "Raman", "Tiwari", "Dutta", "Fernandes", "Pereira"]
CITIES = ["Bengaluru", "Hyderabad", "Chennai", "Pune", "Mumbai", "Delhi", "Kolkata", "Ahmedabad", "Kochi", "Coimbatore",
          "Mysuru", "Jaipur", "Chandigarh", "Indore", "Noida", "Gurugram"]
COMPANIES = ["Nimbus Labs", "Brightwave Systems", "Quantix Digital", "Lumina Software", "Vertex Analytics", "Orbit Cloud",
             "Pinnacle Technologies", "Zenith Solutions", "Cobalt Networks", "Aurora Infotech", "Helix Data", "Skyline Apps"]
DEGREES_GOOD = ["B.E. in Computer Science", "B.Tech in Information Technology", "B.Tech in Computer Science and Engineering",
                "M.Tech in Computer Science", "Master of Computer Applications (MCA)", "B.Sc in Computer Science",
                "Bachelor of Engineering in Electronics and Communication"]
DEGREES_ANALYST = ["Bachelor of Science in Statistics", "Bachelor of Commerce", "B.Tech in Information Technology",
                   "Master of Business Administration (MBA)", "B.E. in Computer Science", "Bachelor of Business Administration"]
INSTITUTES = ["Bright Valley Institute of Technology", "Lakeview College of Engineering", "Sample University",
              "Greenfield University", "Riverside College", "Northstar University", "Hilltop College of Science"]
VERBS = ["Developed", "Built", "Implemented", "Designed", "Created"]
ACTIONS = ["Improved performance by {n}%", "Reduced manual work by {n}%", "Served {n}+ users", "Cut processing time by {n}%",
           "Automated {n}+ weekly tasks"]
PROJECT_TEMPLATES = ["{v} a {skill} based {thing} used by {n}+ people.", "{v} a {thing} with {skill} and documented the results.",
                     "{v} an end-to-end {thing} using {skill} and presented it to the team."]
THINGS = ["dashboard", "web application", "automation tool", "data pipeline", "internal tool", "mobile app", "report", "prototype"]
CERTS = ["Google Data Analytics Certificate", "AWS Certified Cloud Practitioner", "Microsoft PL-300", "CompTIA Security+",
         "Python for Everybody (Coursera)", "freeCodeCamp Responsive Web Design", "Certified Kubernetes Administrator (CKA)"]


def pretty_skill(s):
    special = {"sql": "SQL", "html": "HTML", "css": "CSS", "aws": "AWS", "nlp": "NLP", "dax": "DAX", "node.js": "Node.js",
               "power bi": "Power BI", "scikit-learn": "Scikit-learn", "mlflow": "MLflow", "pytorch": "PyTorch",
               "tensorflow": "TensorFlow", "javascript": "JavaScript", "typescript": "TypeScript", "mongodb": "MongoDB",
               "rest api": "REST API", "siem": "SIEM", "numpy": "NumPy", "pandas": "Pandas", "git": "Git"}
    return special.get(s, s.title() if " " in s else s.capitalize())


names = [f"{f} {l}" for f in FIRST for l in LAST]
random.shuffle(names)
name_iter = iter(names)


def years_for(job_range, tier):
    lo, hi = [int(x) for x in re.findall(r"\d+", job_range)]
    if tier == "strong":
        return random.randint(lo, hi + 2)
    if tier == "average":
        return max(0, random.randint(lo - 1, hi))
    return random.randint(0, 1)


def make_resume(job, idx, tier, switcher=False):
    title, skills, _edu, exp_range, _desc = job
    core = [s.strip() for s in skills.split(",")]
    if tier == "strong":
        chosen = list(core)
        extras = random.sample(EXTRAS[title], random.randint(2, 4))
    elif tier == "average":
        chosen = random.sample(core, max(2, round(len(core) * random.uniform(0.55, 0.85))))
        extras = random.sample(EXTRAS[title], random.randint(1, 3))
    else:
        chosen = random.sample(core, max(1, round(len(core) * random.uniform(0.15, 0.4))))
        extras = random.sample(["Communication", "MS Office", "Teamwork", "HTML", "C", "Java"], random.randint(1, 2))
    if switcher:                                     # career switcher: only a little of the target skills
        chosen = random.sample(core, max(1, len(core) // 3))
        extras = ["Communication", "Excel", "Project management"]
    years = 0 if switcher else years_for(exp_range, tier)
    name = next(name_iter)
    email = f"{name.lower().replace(' ', '.')}{idx}@example.com"
    phone = "+91 " + str(random.randint(70000, 99999)) + str(random.randint(10000, 99999))
    city = random.choice(CITIES)
    skill_line = ", ".join(pretty_skill(s) for s in chosen) + (", " + ", ".join(extras) if extras else "")

    # education: weak resumes sometimes have no recognised degree words (lower education score)
    if tier == "weak" and random.random() < 0.45:
        education = f"Diploma in Computer Applications, {random.choice(['Sample Polytechnic', 'City Training Centre'])}, {random.randint(2020, 2025)}"
    else:
        degree = random.choice(DEGREES_ANALYST if title in ("Data Analyst", "Business Analyst", "BI Developer") else DEGREES_GOOD)
        education = f"{degree}, {random.choice(INSTITUTES)}, {random.randint(2012, 2025)}"

    lines = [f"Name: {name}", f"Email: {email}", f"Phone: {phone}", f"Location: {city}", ""]
    lines += ["PROFESSIONAL SUMMARY"]
    if years:
        lines += [f"{title} with {years} years of experience in {pretty_skill(chosen[0])} and related tools."]
    elif switcher:
        lines += [f"Professional moving into {title} roles after a career in operations. Learning {pretty_skill(chosen[0])}."]
    else:
        lines += [f"Fresher looking for an entry-level {title} opportunity. Keen to learn."]
    lines += ["", "SKILLS", skill_line, ""]

    if tier == "weak":
        # weak resumes avoid project verbs on purpose so the project score stays low
        lines += ["INTERNSHIP", random.choice(["Short training programme at a local centre.", "Two-week workshop on computer basics."]),
                  "Participated in classroom exercises and group discussions.", "",
                  "COURSEWORK", "Basic programming, databases and computer networks.", ""]
    else:
        company = random.choice(COMPANIES)
        lines += ["EXPERIENCE" if years else "INTERNSHIP", f"{title if years else 'Intern'}, {company}" + (f" ({years} years)" if years else " (6 months)")]
        for _ in range(random.randint(2, 3)):
            skill = pretty_skill(random.choice(chosen))
            lines.append("- " + random.choice(VERBS) + f" features using {skill}. " + random.choice(ACTIONS).format(n=random.randint(10, 60)) + ".")
        lines += ["", "PROJECTS"]
        for _ in range(random.randint(1, 3) if tier == "strong" else random.randint(1, 2)):
            lines.append("- " + random.choice(PROJECT_TEMPLATES).format(v=random.choice(VERBS), skill=pretty_skill(random.choice(chosen)),
                                                                            thing=random.choice(THINGS), n=random.randint(20, 500)))
        lines += [""]
    lines += ["EDUCATION", education]
    if tier != "weak" and random.random() < 0.4:
        lines += ["", "CERTIFICATIONS", random.choice(CERTS)]
    return name, "\n".join(lines) + "\n", len(chosen), years


# ---- write jobs.csv ----
with open(os.path.join(OUT, "jobs.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["title", "skills", "education", "experience", "description"])
    w.writerows(JOBS)

# ---- write 500 resumes: 30 per job (450) + 30 fresher_weak + 20 career_switcher ----
plan = []
for job in JOBS:
    tiers = ["strong"] * 9 + ["average"] * 14 + ["weak"] * 7        # 30 per job: 30% / 47% / 23%
    random.shuffle(tiers)
    plan += [(job, t, False) for t in tiers]
for _ in range(30):
    plan.append((random.choice(JOBS), "weak", False))
for _ in range(20):
    plan.append((random.choice(JOBS), "average", True))
random.shuffle(plan)

rows = []
for i, (job, tier, switcher) in enumerate(plan, 1):
    name, text, n_skills, years = make_resume(job, i, tier, switcher)
    slug = re.sub(r"[^a-z0-9]+", "_", job[0].lower()).strip("_")
    kind = "career_switcher" if switcher else tier
    fn = f"resume_{i:03d}_{slug}_{kind}.txt"
    with open(os.path.join(RES, fn), "w", encoding="utf-8") as f:
        f.write(text)
    rows.append([fn, name, job[0], kind, n_skills, years])

with open(os.path.join(OUT, "resumes_labels.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["filename", "candidate_name", "target_role", "quality", "skills_listed", "years"])
    w.writerows(rows)

print(f"Created {len(JOBS)} jobs and {len(rows)} resumes in {OUT}")
