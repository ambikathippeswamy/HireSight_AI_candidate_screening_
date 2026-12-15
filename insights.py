"""
Insights  -  three extra features for HireSight
===============================================
1. LEARNING ROADMAP     : for every missing skill, a short study plan (steps, mini project, free resources).
2. INTERVIEW QUESTIONS  : recruiter page that turns a candidate's matched / missing skills into questions.
3. FUTURE ROADMAP      : long-term career plan (phases, career ladder, future skills, certifications).
4. BLIND SCREENING      : recruiter switch that hides candidate names and e-mails everywhere
                          (dashboard, lists, detail page, interview page, AI chat).

Hooks (see the steps in the chat):
    app.py      : from insights import MaskedRow      and      conn.row_factory = MaskedRow   (inside db())
    accounts.py : init_accounts() registers `recruiter_bp` automatically.
"""
import math
import os
import re
import sqlite3
from urllib.parse import urlparse

from flask import (Blueprint, flash, has_request_context, redirect, render_template_string,
                   request, session, url_for)

from screening import SKILL_ALIASES as _SCREEN_ALIASES, has_alias as _has_alias, normalize as _normalize

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "screening.db")


# ------------------------------------------------------------------
# 1. BLIND SCREENING
# ------------------------------------------------------------------
def blind_on():
    """True only for a signed-in recruiter who switched blind mode on."""
    return has_request_context() and session.get("role") == "recruiter" and bool(session.get("blind"))


class MaskedRow(sqlite3.Row):
    """Drop-in replacement for sqlite3.Row: hides `name` and `email` while blind mode is on."""

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if isinstance(key, str) and key.lower() in ("name", "email") and blind_on():
            if key.lower() == "email":
                return ""
            try:
                return f"Candidate #{super().__getitem__('id')}"
            except (IndexError, KeyError):
                return "Candidate"
        return value


# ------------------------------------------------------------------
# 2. SKILL KNOWLEDGE BASE (roadmap + interview questions)
# ------------------------------------------------------------------
# skill, weeks, steps (|), mini project, free resources, questions (|)
_RAW = [
    ("python", 4, "Learn syntax, data types and functions|Practise lists, dicts, files and classes|Build a small Flask or command-line app",
     "A to-do list web app with Flask and SQLite", "Official Python tutorial (docs.python.org), Real Python, freeCodeCamp",
     "Explain the difference between a list and a tuple and when you would use each.|How would you find and fix a slow loop in a Python script?"),
    ("java", 5, "Learn syntax, classes and interfaces|Practise collections and exceptions|Build a small console or Spring Boot app",
     "A library management console app", "Official Java tutorials (dev.java), freeCodeCamp, JetBrains Academy",
     "What is the difference between an interface and an abstract class?|How does garbage collection work in Java?"),
    ("c++", 6, "Learn syntax, pointers and references|Practise classes, STL containers and memory management|Solve 20 small problems",
     "A command-line contact manager", "learncpp.com, cppreference.com, freeCodeCamp",
     "What is the difference between a pointer and a reference?|When would you use a vector instead of a list?"),
    ("c", 5, "Learn syntax, arrays and pointers|Practise strings, structs and file handling|Solve 20 small problems",
     "A student record manager with file storage", "Beej's Guide to C, freeCodeCamp, CS50",
     "What happens if you use memory after freeing it?|Explain the difference between an array and a pointer."),
    ("sql", 3, "Learn SELECT, WHERE, ORDER BY and LIMIT|Practise JOINs, GROUP BY and HAVING|Write subqueries and create tables",
     "Analyse a sample sales database with 10 queries", "SQLBolt, Kaggle Learn (Intro to SQL), Mode SQL tutorial",
     "What is the difference between INNER JOIN and LEFT JOIN?|How would you find duplicate rows in a table?"),
    ("pandas", 3, "Learn Series and DataFrames|Practise filtering, grouping and merging|Clean a messy CSV file",
     "Clean and summarise a public CSV dataset", "Kaggle Learn (Pandas), official pandas getting-started guide",
     "How do you handle missing values in a DataFrame?|What is the difference between merge and concat?"),
    ("numpy", 2, "Learn arrays and indexing|Practise vectorised operations and broadcasting|Replace Python loops with NumPy",
     "Implement a simple linear regression with NumPy only", "Official NumPy beginner guide (numpy.org/learn), Kaggle Learn",
     "Why is a NumPy array faster than a Python list for maths?|Explain broadcasting with an example."),
    ("scikit-learn", 3, "Learn the fit / predict workflow|Practise train-test split and cross-validation|Compare 3 models on one dataset",
     "Predict house prices or Titanic survival", "scikit-learn user guide, Kaggle Learn (Intro to Machine Learning)",
     "What is overfitting and how do you detect it?|Why do we split data into train and test sets?"),
    ("machine learning", 8, "Learn regression, classification and evaluation metrics|Practise feature engineering and cross-validation|Complete one end-to-end project",
     "An end-to-end model with a small web demo", "Kaggle Learn, Andrew Ng's Machine Learning course, scikit-learn docs",
     "How do you choose between precision and recall?|Explain the bias-variance trade-off."),
    ("deep learning", 8, "Learn neural network basics and backpropagation|Practise with a framework on image or text data|Tune and evaluate a model",
     "An image classifier trained on a public dataset", "fast.ai course, Kaggle Learn (Intro to Deep Learning), deeplearning.ai",
     "What is a vanishing gradient?|When would you use a CNN instead of a plain dense network?"),
    ("tensorflow", 4, "Learn tensors and the Keras API|Build and train a small model|Save, load and evaluate it",
     "A digit classifier with Keras", "TensorFlow tutorials (tensorflow.org), Kaggle Learn",
     "What is the difference between a Keras Sequential and a functional model?|How do you stop a model from overfitting?"),
    ("pytorch", 4, "Learn tensors and autograd|Write a training loop|Train a small model and evaluate it",
     "A text or image classifier in PyTorch", "Official PyTorch tutorials (pytorch.org), fast.ai",
     "What does optimizer.zero_grad() do and why is it needed?|How do you move a model to the GPU?"),
    ("nlp", 6, "Learn text cleaning and tokenisation|Practise TF-IDF and embeddings|Build a text classifier",
     "A spam or sentiment classifier", "Kaggle Learn (Natural Language Processing), Hugging Face course, spaCy course",
     "What is the difference between stemming and lemmatisation?|How does TF-IDF represent a document?"),
    ("data analysis", 4, "Learn to clean and explore data|Practise summary statistics and charts|Write up findings for a non-technical reader",
     "Analyse a public dataset and present 3 insights", "Kaggle Learn, Google Data Analytics course, Mode tutorials",
     "How do you decide which chart to use?|Describe a time data changed your mind about an assumption."),
    ("excel", 3, "Learn formulas, sorting and filtering|Practise VLOOKUP / XLOOKUP and pivot tables|Build a simple dashboard",
     "A monthly expense dashboard", "Microsoft Excel training, ExcelJet, Chandoo.org",
     "What is the difference between VLOOKUP and XLOOKUP?|How would you summarise 10,000 rows quickly?"),
    ("power bi", 4, "Learn to import and clean data|Practise relationships and basic DAX measures|Build and publish a dashboard",
     "A sales dashboard with filters", "Microsoft Learn (Power BI), Guy in a Cube, SQLBI articles",
     "What is the difference between a calculated column and a measure?|How do you optimise a slow report?"),
    ("dax", 3, "Learn measures and calculated columns|Practise CALCULATE and filter context|Build time-intelligence measures",
     "Year-to-date and previous-year measures", "DAX Guide (dax.guide), SQLBI articles, Microsoft Learn",
     "Explain filter context versus row context.|What does CALCULATE do?"),
    ("data modeling", 3, "Learn star schema, facts and dimensions|Practise relationships and keys|Model a small sales database",
     "A star schema for an online shop", "Kimball dimensional modelling basics, Microsoft Learn, SQLBI",
     "What is the difference between a fact table and a dimension table?|Why prefer a star schema to one wide table?"),
    ("html", 2, "Learn tags, links, images and forms|Practise semantic structure|Build a simple page",
     "A personal portfolio page", "MDN Web Docs, freeCodeCamp, web.dev Learn HTML",
     "What is semantic HTML and why does it matter?|How do you make a page accessible?"),
    ("css", 3, "Learn selectors and the box model|Practise flexbox and grid|Make a page responsive",
     "A responsive landing page", "MDN Web Docs, CSS-Tricks, web.dev Learn CSS",
     "Explain the box model.|When would you use grid instead of flexbox?"),
    ("javascript", 5, "Learn variables, functions and arrays|Practise the DOM and events|Learn promises and fetch",
     "A to-do app that saves data via an API", "MDN Web Docs, javascript.info, freeCodeCamp",
     "What is the difference between let, const and var?|Explain how promises and async / await work."),
    ("typescript", 3, "Learn basic types and interfaces|Practise generics and type narrowing|Convert a small JavaScript project",
     "Convert a JavaScript to-do app to TypeScript", "TypeScript Handbook (typescriptlang.org), Total TypeScript free tutorials",
     "What is the difference between an interface and a type alias?|Why use unknown instead of any?"),
    ("react", 5, "Learn components, props and state|Practise hooks and forms|Fetch data and manage routing",
     "A weather or movie search app", "react.dev Learn, freeCodeCamp, Scrimba",
     "What is the difference between props and state?|When would you use useEffect and how do you avoid infinite loops?"),
    ("node.js", 4, "Learn the event loop and modules|Build a small HTTP server|Connect it to a database",
     "A REST API for notes", "Node.js official learn guides (nodejs.org), freeCodeCamp, The Odin Project",
     "How does the Node.js event loop work?|What is middleware?"),
    ("express", 3, "Learn routes and middleware|Practise validation and error handling|Add authentication",
     "A secured REST API with JWT login", "Express official guide (expressjs.com), freeCodeCamp",
     "How do you handle errors in Express?|What is the order of middleware and why does it matter?"),
    ("rest api", 3, "Learn HTTP methods and status codes|Design resource URLs|Build and test a small API",
     "A CRUD API tested with Postman", "MDN HTTP guides, restfulapi.net, Postman Learning Center",
     "What is the difference between PUT and PATCH?|How would you version an API?"),
    ("flask", 3, "Learn routes and templates|Practise forms and SQLite|Add login and deploy",
     "A small blog with login", "Flask official tutorial (flask.palletsprojects.com), Miguel Grinberg's Flask Mega-Tutorial",
     "What is a Flask blueprint?|How do you protect a route so only signed-in users can open it?"),
    ("django", 5, "Learn models, views and templates|Practise forms and the admin|Add authentication",
     "A polling app", "Official Django tutorial (djangoproject.com), Django Girls",
     "What is the Django ORM and why use it?|How do migrations work?"),
    ("mongodb", 3, "Learn documents and collections|Practise queries and indexes|Model one-to-many data",
     "A notes app backed by MongoDB", "MongoDB University free courses, official MongoDB docs",
     "When would you embed a document instead of referencing it?|What does an index do?"),
    ("git", 2, "Learn init, add, commit and log|Practise branches and merges|Use pull requests on GitHub",
     "Publish one of your projects to GitHub", "Pro Git book (git-scm.com), GitHub Skills, Learn Git Branching",
     "What is the difference between merge and rebase?|How do you undo the last commit?"),
    ("docker", 3, "Learn images and containers|Write a Dockerfile|Use docker-compose with a database",
     "Containerise a Flask app with its database", "Docker official Get Started guide, freeCodeCamp",
     "What is the difference between an image and a container?|How do you reduce an image's size?"),
    ("kubernetes", 5, "Learn pods, deployments and services|Practise on a local cluster|Add config maps and scaling",
     "Deploy a small app on a local cluster", "Kubernetes official tutorials (kubernetes.io), KodeKloud free labs",
     "What is the difference between a Deployment and a StatefulSet?|How does a Service find its pods?"),
    ("mlflow", 2, "Learn experiment tracking|Log parameters, metrics and models|Register a model",
     "Track 5 runs of one model", "MLflow official docs (mlflow.org), Databricks free tutorials",
     "What do you track for every experiment?|How would you promote a model to production?"),
    ("aws", 6, "Learn IAM, EC2 and S3|Practise VPC basics and RDS|Deploy a small app",
     "Host a static site on S3 and a small API on EC2", "AWS Skill Builder (free tier courses), AWS Cloud Practitioner Essentials",
     "What is the difference between a security group and an IAM role?|How would you make an app highly available?"),
    ("terraform", 3, "Learn providers, resources and variables|Practise state and modules|Provision a small stack",
     "Provision a VM and a storage bucket", "HashiCorp Terraform tutorials, official docs",
     "What is Terraform state and why is it sensitive?|How do modules help?"),
    ("linux", 3, "Learn the file system and permissions|Practise shell commands and pipes|Write simple shell scripts",
     "A backup script run by cron", "Linux Journey, OverTheWire Bandit, freeCodeCamp",
     "How do file permissions work?|How would you find which process is using port 8080?"),
    ("networking", 4, "Learn the OSI and TCP/IP models|Practise IP addressing, DNS and routing|Capture traffic with Wireshark",
     "Document and diagram your home network", "Professor Messer Network+, Cisco Networking Academy, Wireshark tutorials",
     "What happens when you type a URL in a browser?|What is the difference between TCP and UDP?"),
    ("security", 6, "Learn the CIA triad and common threats|Practise the OWASP Top 10 in a lab|Learn basic hardening",
     "Find and fix 3 issues in a deliberately vulnerable app", "OWASP Top 10 (owasp.org), TryHackMe, PortSwigger Web Security Academy",
     "Explain SQL injection and how to prevent it.|What is the principle of least privilege?"),
    ("siem", 4, "Learn log sources and parsing|Practise searches and alerts|Build a small dashboard",
     "Detect failed logins in sample logs", "Splunk free training, Elastic Security docs",
     "What makes a good detection rule?|How do you reduce false positives?"),
    ("selenium", 3, "Learn locators and waits|Practise the page-object pattern|Run tests in CI",
     "Automate a login and search flow", "Selenium official documentation, Test Automation University (free)",
     "How do you handle dynamic elements and waits?|What is the page-object pattern?"),
    ("testing", 3, "Learn unit, integration and end-to-end testing|Practise writing test cases|Measure coverage",
     "Add tests to one of your projects", "Test Automation University (free), Ministry of Testing, pytest docs",
     "What makes a good test case?|How do you decide what to automate?"),
    ("kotlin", 5, "Learn syntax, null safety and classes|Practise collections and coroutines|Build a small app",
     "A notes app in Kotlin", "Kotlin official docs (kotlinlang.org), Android Basics with Compose",
     "How does Kotlin handle null safety?|What is a coroutine?"),
    ("android", 8, "Learn activities and layouts or Jetpack Compose|Practise navigation and storage|Call a REST API",
     "A news reader app", "Android Developers training (developer.android.com), Android Basics with Compose",
     "Explain the Android activity lifecycle.|How do you keep data when the screen rotates?"),
    ("communication", 4, "Practise explaining your projects in 2 minutes|Write short, clear status updates|Do mock interviews with a friend",
     "Record a 2-minute project demo", "Toastmasters, mock interviews with peers, Coursera communication courses",
     "Describe a technical idea to a non-technical person.|Tell me about a disagreement in a team and how you resolved it."),
    ("requirements gathering", 3, "Learn to write user stories|Practise interviews and workshops|Create acceptance criteria",
     "Write requirements for a small booking app", "BABOK overview, Atlassian user-story guides, practice with a friend",
     "How do you handle conflicting requirements?|How do you know a requirement is complete?"),
]

SKILL_GUIDE = {}
for _skill, _weeks, _steps, _project, _res, _qs in _RAW:
    SKILL_GUIDE[_skill] = {"weeks": _weeks, "steps": _steps.split("|"), "project": _project,
                           "resources": _res, "questions": _qs.split("|")}

SKILL_ALIASES = {"reactjs": "react", "react.js": "react", "nodejs": "node.js", "sklearn": "scikit-learn",
                 "ml": "machine learning", "js": "javascript", "mysql": "sql", "postgresql": "sql",
                 "sqlite": "sql", "powerbi": "power bi", "github": "git", "amazon web services": "aws",
                 "data analytics": "data analysis", "natural language processing": "nlp"}

PRETTY = {"sql": "SQL", "html": "HTML", "css": "CSS", "aws": "AWS", "nlp": "NLP", "dax": "DAX", "c++": "C++",
          "c": "C", "node.js": "Node.js", "power bi": "Power BI", "scikit-learn": "scikit-learn",
          "mlflow": "MLflow", "pytorch": "PyTorch", "tensorflow": "TensorFlow", "javascript": "JavaScript",
          "typescript": "TypeScript", "mongodb": "MongoDB", "rest api": "REST API", "siem": "SIEM",
          "numpy": "NumPy", "pandas": "pandas", "git": "Git", "java": "Java", "python": "Python"}


def normalise(skill):
    s = (skill or "").strip().lower()
    return SKILL_ALIASES.get(s, s)


def pretty(skill):
    return PRETTY.get(skill, skill.title())


def find_skill(text):
    """Return the first known skill mentioned in free text (longest names win), else None."""
    t = (text or "").lower()
    names = sorted(set(SKILL_GUIDE) | set(SKILL_ALIASES), key=len, reverse=True)
    for name in names:
        if re.search(rf"(?<![a-z0-9+#.]){re.escape(name)}(?![a-z0-9+#])", t):
            return normalise(name)
    return None


def build_roadmap(skills):
    """Study plan for a list of skills. Unknown skills get a generic plan."""
    plan, seen = [], set()
    for raw in skills:
        key = normalise(raw)
        if not key or key in seen:
            continue
        seen.add(key)
        g = SKILL_GUIDE.get(key)
        if g:
            plan.append({"skill": key, "label": pretty(key), **g})
        else:
            plan.append({"skill": key, "label": pretty(key), "weeks": 3,
                         "steps": ["Read the official documentation and the getting-started guide",
                                   "Follow a beginner tutorial and take notes",
                                   "Build one small project that uses it"],
                         "project": f"A small project that uses {pretty(key)}",
                         "resources": "Official documentation, a beginner YouTube course, freeCodeCamp",
                         "questions": [f"Tell me about a project where you used {pretty(key)}."]})
    return plan


def plan_weeks(plan):
    return sum(p["weeks"] for p in plan)


def roadmap_text(skill_key):
    """Plain-text roadmap for one skill (used by the AI chat)."""
    p = build_roadmap([skill_key])[0]
    lines = [f"Learning roadmap for {p['label']} (about {p['weeks']} weeks at 5 hours a week):"]
    lines += [f"{i}. {s}" for i, s in enumerate(p["steps"], 1)]
    lines += [f"Mini project: {p['project']}", f"Free resources: {p['resources']}"]
    return "\n".join(lines)



# ------------------------------------------------------------------
# 2b. ROLES + FUTURE LEARNING ROADMAP
# ------------------------------------------------------------------
ROLES = {  # the 15 roles used everywhere (jobs, AI Career Hub, future roadmap): role -> required skills
    "Python Developer": ["python", "flask", "sql", "git", "rest api"],
    "Data Analyst": ["python", "sql", "excel", "power bi", "data analysis", "pandas"],
    "Machine Learning Engineer": ["python", "machine learning", "deep learning", "tensorflow", "scikit-learn", "numpy"],
    "Full Stack Developer": ["javascript", "react", "node.js", "mongodb", "html", "css", "git"],
    "NLP Engineer": ["python", "nlp", "pytorch", "deep learning", "pandas", "docker"],
    "MLOps Engineer": ["python", "docker", "kubernetes", "mlflow", "aws"],
    "BI Developer": ["power bi", "sql", "dax", "data modeling", "excel"],
    "Business Analyst": ["sql", "excel", "power bi", "requirements gathering", "communication"],
    "Cloud Engineer": ["aws", "terraform", "linux", "docker", "python"],
    "Cybersecurity Analyst": ["networking", "linux", "security", "siem", "python"],
    "QA Automation Engineer": ["selenium", "python", "testing", "git", "sql"],
    "Android Developer": ["kotlin", "java", "android", "rest api", "git"],
    "Node.js Backend Developer": ["node.js", "express", "mongodb", "rest api", "javascript"],
    "Frontend Developer": ["javascript", "react", "html", "css", "typescript"],
    "DevOps Engineer": ["docker", "kubernetes", "linux", "git", "aws", "terraform"],
}

# role -> (senior-most title, future skills to watch, optional certifications, adjacent roles)
_PATHS = {
    "Python Developer": ("Tech Lead / Software Architect", ["FastAPI and async programming", "Automated testing and CI/CD", "Calling LLM APIs from applications", "Cloud deployment"], ["PCEP / PCAP (Python Institute)", "AWS Certified Cloud Practitioner"], ["Backend Engineer", "Data Engineer", "DevOps Engineer"]),
    "Data Analyst": ("Analytics Manager / Head of Insights", ["Data storytelling", "The modern data stack (dbt, warehouses)", "AI-assisted analytics", "Statistics and experimentation"], ["Google Data Analytics Certificate", "Microsoft PL-300 (Power BI Data Analyst)"], ["BI Developer", "Data Scientist", "Business Analyst"]),
    "Machine Learning Engineer": ("Principal ML Engineer / AI Lead", ["MLOps and model monitoring", "Large language models and fine-tuning", "Feature stores and data pipelines", "Responsible and explainable AI"], ["DeepLearning.AI specializations (Coursera)", "A cloud ML certification (AWS, Azure or Google Cloud)"], ["MLOps Engineer", "NLP Engineer", "Data Scientist"]),
    "Full Stack Developer": ("Engineering Manager / Solutions Architect", ["TypeScript everywhere", "Server-side rendering frameworks", "Cloud and serverless", "Web performance and accessibility"], ["Meta Front-End or Back-End Developer certificate (Coursera)", "AWS Certified Cloud Practitioner"], ["Frontend Developer", "Node.js Backend Developer", "DevOps Engineer"]),
    "NLP Engineer": ("Principal NLP Scientist / AI Lead", ["Retrieval-augmented generation (RAG)", "Vector databases", "Evaluating language models", "Prompt engineering and agents"], ["Hugging Face course (free)", "DeepLearning.AI NLP specialization"], ["Machine Learning Engineer", "MLOps Engineer", "Data Scientist"]),
    "MLOps Engineer": ("Head of ML Platform", ["LLMOps", "Model monitoring and drift detection", "Infrastructure as code", "Kubernetes at scale"], ["Certified Kubernetes Administrator (CKA)", "HashiCorp Terraform Associate"], ["DevOps Engineer", "Machine Learning Engineer", "Cloud Engineer"]),
    "BI Developer": ("BI Architect / Analytics Lead", ["Data modelling at scale", "Microsoft Fabric and lakehouses", "Governed self-service analytics", "AI-assisted reporting"], ["Microsoft PL-300 (Power BI Data Analyst)", "Microsoft DP-600 (Fabric Analytics Engineer)"], ["Data Analyst", "Data Engineer", "Business Analyst"]),
    "Business Analyst": ("Senior Business Analyst / Product Manager", ["SQL and data literacy", "Product thinking", "Process automation", "AI-assisted requirements and documentation"], ["IIBA ECBA / CCBA / CBAP", "PMI-PBA"], ["Product Manager", "Data Analyst", "Project Manager"]),
    "Cloud Engineer": ("Cloud Architect / Platform Lead", ["Infrastructure as code", "FinOps (cloud cost management)", "Platform engineering", "Multi-cloud security"], ["AWS Certified Solutions Architect - Associate", "HashiCorp Terraform Associate"], ["DevOps Engineer", "Cybersecurity Analyst", "MLOps Engineer"]),
    "Cybersecurity Analyst": ("Security Architect / CISO track", ["Cloud security", "Threat hunting", "Security automation (SOAR)", "AI-driven threat detection"], ["CompTIA Security+", "(ISC)2 Certified in Cybersecurity (CC)"], ["Cloud Engineer", "Security Engineer", "Penetration Tester"]),
    "QA Automation Engineer": ("QA Architect / Head of Quality", ["API and performance testing", "CI/CD pipelines", "Shift-left testing", "AI-assisted test generation"], ["ISTQB Foundation Level", "Selenium or Playwright certification courses"], ["DevOps Engineer", "Software Engineer in Test", "Python Developer"]),
    "Android Developer": ("Mobile Architect / Engineering Manager", ["Jetpack Compose", "Kotlin Multiplatform", "App performance and security", "On-device AI"], ["Android Basics with Compose (free)", "Google Play developer courses"], ["Full Stack Developer", "iOS Developer", "Frontend Developer"]),
    "Node.js Backend Developer": ("Backend Architect / Engineering Manager", ["TypeScript", "Microservices and message queues", "Observability and monitoring", "Serverless"], ["OpenJS Node.js Application Developer (JSNAD)", "AWS Certified Developer - Associate"], ["Full Stack Developer", "DevOps Engineer", "Python Developer"]),
    "Frontend Developer": ("Frontend Architect / UI Engineering Lead", ["TypeScript", "Web performance", "Accessibility", "Design systems"], ["Meta Front-End Developer certificate (Coursera)", "Google web.dev learning paths (free)"], ["Full Stack Developer", "UI/UX Designer", "Android Developer"]),
    "DevOps Engineer": ("Platform Engineering Lead / SRE Manager", ["Platform engineering", "GitOps", "Observability", "DevSecOps"], ["Certified Kubernetes Administrator (CKA)", "AWS Certified DevOps Engineer - Professional"], ["Cloud Engineer", "MLOps Engineer", "Site Reliability Engineer"]),
}

HOURS_CHOICES = (3, 5, 10, 15, 20)


def skills_in_resume(text, skills):
    """Which of `skills` appear in the resume text (same whole-word matching as the screening score)."""
    n = _normalize(text or "")
    return [s for s in skills if any(_has_alias(n, a) for a in _SCREEN_ALIASES.get(s, [s]))]


def _months(weeks):
    return max(1, math.ceil(weeks / 4.3))


def build_future_roadmap(role, hours=5, resume_text=None):
    """A 4-phase long-term plan for `role`. Returns None for an unknown role."""
    if role not in ROLES:
        return None
    hours = hours if hours in HOURS_CHOICES else 5
    required = ROLES[role]
    has_resume = resume_text is not None
    have = skills_in_resume(resume_text, required) if has_resume else []
    missing = [s for s in required if s not in have]
    scale = 5.0 / hours                                   # guide weeks assume 5 hours a week

    plan = build_roadmap(missing)
    for p in plan:
        p["weeks"] = max(1, math.ceil(p["weeks"] * scale))
    half = math.ceil(len(plan) / 2)
    first, second = plan[:half], plan[half:]

    lead, future, certs, adjacent = _PATHS[role]
    start = 0
    phases = []

    # Phase 1 - foundations
    w1 = sum(p["weeks"] for p in first)
    m1 = _months(w1) if first else 1
    items1 = [{"title": f"Learn {p['label']}", "detail": " | ".join(p["steps"]), "weeks": p["weeks"],
               "extra": f"Mini project: {p['project']}"} for p in first]
    if not items1:
        items1 = [{"title": "Strengthen your core skills", "weeks": 2,
                   "detail": "Revise the fundamentals of " + ", ".join(pretty(s) for s in required[:3]) + " | Solve 20 practice problems | Read other people's code",
                   "extra": "Goal: explain each core skill in your own words."}]
    phases.append({"name": "Foundations", "goal": "Close the gaps between your resume and the role.", "tone": "indigo",
                   "when": f"Months {start + 1}-{start + m1}", "items": items1})
    start += m1

    # Phase 2 - proof of skill
    w2 = sum(p["weeks"] for p in second)
    m2 = max(2, _months(w2)) if second else 2
    items2 = [{"title": f"Learn {p['label']}", "detail": " | ".join(p["steps"]), "weeks": p["weeks"],
               "extra": f"Mini project: {p['project']}"} for p in second]
    for s in required[:2]:
        g = SKILL_GUIDE.get(s)
        if g:
            items2.append({"title": f"Portfolio project: {pretty(s)}", "weeks": 3,
                           "detail": g["project"] + " | Publish it on GitHub with a clear README | Add a short demo video or screenshots",
                           "extra": "Add the project to your resume with one line about the result."})
    phases.append({"name": "Build proof of skill", "goal": "Turn learning into projects a recruiter can see.", "tone": "green",
                   "when": f"Months {start + 1}-{start + m2}", "items": items2})
    start += m2

    # Phase 3 - specialise for the future
    items3 = [{"title": f"Explore: {f}", "weeks": 4, "detail": "Read an introduction | Build a small proof of concept | Write a short blog post or README about what you learned",
               "extra": ""} for f in future[:3]]
    items3.append({"title": "Optional certification", "weeks": 6, "detail": " | ".join(certs),
                   "extra": "Check current exam details and cost on the provider's website."})
    phases.append({"name": "Specialise for the future", "goal": "Add the skills the role is moving towards.", "tone": "amber",
                   "when": f"Months {start + 1}-{start + 6}", "items": items3})
    start += 6

    # Phase 4 - grow
    phases.append({"name": "Grow your career", "goal": "Move up the ladder and widen your impact.", "tone": "rose",
                   "when": f"After month {start}", "items": [
                       {"title": "Take ownership of a feature or system", "weeks": 0, "detail": "Design it, ship it and measure it", "extra": ""},
                       {"title": "Mentor and communicate", "weeks": 0, "detail": "Help juniors | Present your work | Write short design notes", "extra": ""},
                       {"title": "Learn system design and trade-offs", "weeks": 0, "detail": "Read case studies | Review architecture of tools you use", "extra": ""}]})

    ladder = [(f"Junior {role}", "0-2 years"), (role, "2-5 years"), (f"Senior {role}", "5-8 years"), (lead, "8+ years")]
    coverage = round(100 * len(have) / len(required)) if has_resume else 0
    return {"role": role, "hours": hours, "required": [pretty(s) for s in required], "have": [pretty(s) for s in have],
            "missing": [pretty(s) for s in missing], "coverage": coverage, "has_resume": has_resume,
            "phases": phases, "ladder": ladder, "future": future, "certs": certs, "adjacent": adjacent,
            "months_to_ready": start - 6}


def future_text(role):
    """Short plain-text version for the AI chat."""
    r = build_future_roadmap(role, 5, None)
    if not r:
        return None
    lines = [f"Future roadmap for {role} (assuming 5 hours a week):"]
    for ph in r["phases"]:
        lines.append(f"- {ph['when']}: {ph['name']} - {ph['goal']}")
    lines.append("Career ladder: " + " > ".join(t for t, _ in r["ladder"]))
    lines.append("Skills to watch: " + ", ".join(r["future"][:3]))
    lines.append("Open 'Future roadmap' in the menu to get the full plan based on your resume.")
    return "\n".join(lines)

# ------------------------------------------------------------------
# 3. INTERVIEW QUESTIONS
# ------------------------------------------------------------------
def _split(text):
    return [s.strip() for s in re.split(r"[,;\n]+", text or "") if s.strip()]


def build_interview(c):
    """c: a candidate row (needs matched_skills, missing_skills, scores, job_title)."""
    matched = _split(c["matched_skills"])
    missing = _split(c["missing_skills"])
    strengths, gaps, project = [], [], []

    for skill in matched[:4]:
        g = SKILL_GUIDE.get(normalise(skill))
        strengths.append(g["questions"][0] if g else
                         f"Tell me about a project where you used {pretty(normalise(skill))}. What was your role?")
    if matched:
        strengths.append(f"Which of your skills ({', '.join(pretty(normalise(s)) for s in matched[:3])}) "
                         "are you strongest in, and how can you show it?")

    for skill in missing[:3]:
        k = normalise(skill)
        gaps.append(f"This role needs {pretty(k)}, which is not visible in the resume. Have you used it or "
                    "something similar? How would you become productive in your first month?")
        g = SKILL_GUIDE.get(k)
        if g:
            gaps.append(f"Quick check on {pretty(k)}: {g['questions'][0]}")

    if (c["project_score"] or 0) < 60:
        project.append("The resume shows few projects. Walk me through one thing you built from start to finish.")
    if (c["experience_score"] or 0) < 60:
        project.append("What is the most complex task you handled on your own, and what did you learn?")
    project.append(f"Why do you want this {c['job_title']} role, and what would you do in your first 90 days?")

    sections = []
    if strengths:
        sections.append({"title": "Verify their strengths", "hint": "Skills the resume says they have. Ask for details and examples.", "questions": strengths})
    if gaps:
        sections.append({"title": "Probe the gaps", "hint": "Required skills that were not found. Look for related experience and learning speed.", "questions": gaps})
    sections.append({"title": "Experience and motivation", "hint": "Based on the project and experience scores.", "questions": project})
    sections.append({"title": "Behavioural", "hint": "Use the same questions for every candidate to keep it fair.", "questions": [
        "Tell me about a time you missed a deadline or made a mistake. What did you do?",
        "Describe a time you learned a new tool quickly. How did you go about it?",
        "How do you handle feedback you disagree with?"]})
    return sections


INTERVIEW_PAGE = """{% extends "base.html" %}
{% block title %}Interview questions | HireSight{% endblock %}
{% block content %}
<style>@media print{.sidebar,.topbar,.actions,.flash{display:none!important}main{padding:0!important}}</style>
<div class="page-head"><div>
 <div class="crumbs"><a href="{{ url_for('candidate_detail', candidate_id=c['id']) }}">Candidate</a> / Interview questions</div>
 <h1>Interview questions</h1>
 <p class="sub">{{ c['name'] }} for {{ c['job_title'] }} &middot; match {{ c['score'] }}%</p></div>
 <div class="actions"><a class="btn ghost" href="{{ url_for('candidate_detail', candidate_id=c['id']) }}">Back to candidate</a>
 <button class="btn" type="button" onclick="window.print()">Print</button></div></div>
{% for s in sections %}
<div class="card"><h2>{{ s.title }}</h2><p class="muted" style="margin:4px 0 12px">{{ s.hint }}</p>
<ol style="margin:0 0 0 18px;padding:0">{% for q in s.questions %}<li style="margin-bottom:9px">{{ q }}</li>{% endfor %}</ol></div>
{% endfor %}
<p class="muted">Generated from the screening result. These are suggestions, not a scored test.</p>
{% endblock %}"""


# ------------------------------------------------------------------
# 4. RECRUITER-ONLY ROUTES (the guard in accounts.py blocks everyone else)
# ------------------------------------------------------------------
recruiter_bp = Blueprint("recruiter", __name__, url_prefix="/recruiter")


def _back_url():
    ref = request.referrer
    if ref:
        p = urlparse(ref)
        if p.netloc == request.host:
            return p.path + (("?" + p.query) if p.query else "")
    return url_for("dashboard")


@recruiter_bp.route("/blind", methods=["POST"])
def toggle_blind():
    session["blind"] = not session.get("blind", False)
    flash("Blind screening is ON: names and e-mails are hidden." if session["blind"]
          else "Blind screening is OFF.", "success")
    return redirect(_back_url())


@recruiter_bp.route("/interview/<int:candidate_id>")
def interview(candidate_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = MaskedRow
    try:
        cand = conn.execute(
            "SELECT c.*, j.title AS job_title FROM candidates c JOIN jobs j ON j.id = c.job_id WHERE c.id = ?",
            (candidate_id,)).fetchone()
    finally:
        conn.close()
    if not cand:
        flash("Candidate not found.", "error")
        return redirect(url_for("all_candidates"))
    return render_template_string(INTERVIEW_PAGE, c=cand, sections=build_interview(cand))
