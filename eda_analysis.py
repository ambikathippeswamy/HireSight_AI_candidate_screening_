"""
Exploratory data analysis for HireSight (IDA Review 2).
Run from the project folder:  python eda_analysis.py
Needs: pandas, numpy, matplotlib.  Writes charts + CSV files to ./eda_output
"""
import os, csv
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from screening import extract_text, analyze_resume, find_skills

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "dataset")
OUT = os.path.join(BASE, "eda_output"); os.makedirs(OUT, exist_ok=True)
BRAND, GREEN, AMBER, RED, GREY = "#4F46E5", "#059669", "#D97706", "#DC2626", "#64748B"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False, "font.size": 11})

jobs = pd.read_csv(os.path.join(DATA, "jobs.csv")); labels = pd.read_csv(os.path.join(DATA, "resumes_labels.csv"))
jobmap = {r.title: r._asdict() for r in jobs.itertuples(index=False)}

# ---- 1. Build the dataset: score every resume against the role it applied for ----
rows = []
for r in labels.itertuples(index=False):
    text = extract_text(os.path.join(DATA, "resumes", r.filename))
    job = jobmap.get(r.target_role)
    if job is None: continue
    a = analyze_resume(text, job)
    rows.append({"filename": r.filename, "role": r.target_role, "quality": r.quality, "years_listed": r.years,
                 "skills_listed": r.skills_listed, "score": a["score"], "skill": a["skill_score"],
                 "education": a["education_score"], "experience": a["experience_score"],
                 "projects": a["project_score"], "similarity": a["semantic_score"],
                 "missing": a["missing_skills"], "found": sorted(find_skills(text))})
df = pd.DataFrame(rows)
df["decision"] = pd.cut(df["score"], [-1, 49, 74, 100], labels=["Not shortlisted", "Review", "Shortlisted"])
df.drop(columns=["missing", "found"]).to_csv(os.path.join(OUT, "scores.csv"), index=False)

# ---- 2. Data quality checks ----
quality = {"resumes": len(df), "jobs": len(jobs), "missing_values": int(df.drop(columns=["missing","found"]).isna().sum().sum()),
           "duplicate_files": int(df.filename.duplicated().sum()), "no_experience_found": int((df.experience == 35).sum())}

# ---- 3. Charts ----
def save(name): plt.tight_layout(); plt.savefig(os.path.join(OUT, name), dpi=170); plt.close()

plt.figure(figsize=(6.4, 4)); plt.hist(df.score, bins=20, color=BRAND, edgecolor="white")
plt.axvline(50, color=AMBER, ls="--"); plt.axvline(75, color=GREEN, ls="--")
plt.xlabel("Match score"); plt.ylabel("Number of resumes"); plt.title("Score distribution"); save("c1_score_hist.png")

order = ["Not shortlisted", "Review", "Shortlisted"]; counts = df.decision.value_counts().reindex(order)
plt.figure(figsize=(6.4, 4)); b = plt.bar(order, counts, color=[RED, AMBER, GREEN])
for x, v in zip(b, counts): plt.text(x.get_x() + x.get_width()/2, v + 3, int(v), ha="center", fontweight="bold")
plt.ylabel("Resumes"); plt.title("Decision groups"); save("c2_decisions.png")

q = ["weak", "career_switcher", "average", "strong"]
plt.figure(figsize=(6.4, 4)); plt.boxplot([df[df.quality == k].score for k in q], tick_labels=["Weak", "Career\nswitcher", "Average", "Strong"], patch_artist=True,
    boxprops=dict(facecolor="#C7D2FE"), medianprops=dict(color=BRAND, lw=2))
plt.ylabel("Match score"); plt.title("Score vs resume quality label"); save("c3_quality_box.png")

comp = ["skill", "education", "experience", "projects", "similarity", "score"]; corr = df[comp].corr()
plt.figure(figsize=(6.4, 4.6)); plt.imshow(corr, cmap="Purples", vmin=0, vmax=1); plt.colorbar(shrink=.8)
plt.xticks(range(6), comp, rotation=35, ha="right"); plt.yticks(range(6), comp)
for i in range(6):
    for j in range(6): plt.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center", fontsize=9, color="white" if corr.iloc[i, j] > .6 else "black")
plt.title("Correlation of score components"); save("c4_corr.png")

from collections import Counter
have = Counter(s for l in df.found for s in l).most_common(8); miss = Counter(s for l in df.missing for s in l).most_common(8)
fig, ax = plt.subplots(1, 2, figsize=(10, 4))
ax[0].barh([k for k, _ in have][::-1], [v for _, v in have][::-1], color=BRAND); ax[0].set_title("Most common skills in resumes")
ax[1].barh([k for k, _ in miss][::-1], [v for _, v in miss][::-1], color=RED); ax[1].set_title("Most often missing skills")
save("c5_skills.png")

plt.figure(figsize=(6.4, 4)); plt.scatter(df.years_listed, df.score, s=14, alpha=.45, color=BRAND)
m, c0 = np.polyfit(df.years_listed, df.score, 1); xs = np.linspace(df.years_listed.min(), df.years_listed.max(), 10)
plt.plot(xs, m * xs + c0, color=AMBER, lw=2); plt.xlabel("Years of experience"); plt.ylabel("Match score"); plt.title("Experience vs score"); save("c6_years.png")

byrole = df.groupby("role").score.mean().sort_values()
plt.figure(figsize=(7.5, 4.6)); plt.barh(byrole.index, byrole.values, color=BRAND); plt.xlabel("Average score"); plt.title("Average score by role"); save("c7_roles.png")

# ---- 4. Evaluation: does the model agree with the quality label? ----
clear = df[df.quality.isin(["weak", "average", "strong"])]
expect = clear.quality.map({"weak": "Not shortlisted", "average": "Review", "strong": "Shortlisted"})
acc = float((expect == clear.decision.astype(str)).mean())
nice = {"weak": "Weak", "career_switcher": "Career switcher", "average": "Average", "strong": "Strong"}
ct = pd.crosstab(df.quality.map(nice), df.decision, rownames=["Quality label"]).reindex(index=list(nice.values()), columns=order, fill_value=0)
ct.to_csv(os.path.join(OUT, "confusion.csv"))
strong_ok = float((df[df.quality == "strong"].score >= 75).mean()); weak_ok = float((df[df.quality == "weak"].score < 75).mean())
summary = {**quality, "mean": df.score.mean(), "median": df.score.median(), "std": df.score.std(), "min": int(df.score.min()), "max": int(df.score.max()),
           "accuracy_exact": acc, "strong_shortlisted": strong_ok, "weak_not_shortlisted": weak_ok, "corr_score_years": df.score.corr(df.years_listed),
           "corr_score_skills": df.score.corr(df.skill), "mean_by_quality": df.groupby("quality").score.mean().to_dict(),
           "decision_counts": counts.to_dict(), "top_have": have[:5], "top_missing": miss[:5],
           "best_role": byrole.index[-1], "worst_role": byrole.index[0], "best_avg": byrole.iloc[-1], "worst_avg": byrole.iloc[0]}
import json; json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=2, default=str)
print(json.dumps(summary, indent=2, default=str)); print(ct)
