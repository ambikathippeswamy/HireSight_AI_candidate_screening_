"""
Separate data stores for login data and resume data.

Two interchangeable backends (same functions, same data):

  sqlite   (default)  database/recruiters.db   recruiter logins
                      database/job_seekers.db  job-seeker logins
                      database/resumes.db      resume data

  mongodb             database "hiresight" with collections  recruiters, job_seekers, resumes
                      Used AUTOMATICALLY whenever MongoDB is running and pymongo is installed
                      (optional settings: MONGO_URI, MONGO_DB).  DB_BACKEND=sqlite forces the SQLite files.
                      If MongoDB (or the pymongo package) is not available, the app prints a message
                      and keeps using the SQLite files, so it never stops working.

screening.db (jobs, screening results, applications) stays in SQLite in both modes.
Run  python datastore.py  to create the stores, import the dataset resumes and print the row counts.
"""
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
STORE_DIR = os.path.join(BASE_DIR, "database")
LEGACY_DB = os.path.join(BASE_DIR, "screening.db")            # old shared `users` table lives here
RECRUITERS_DB = os.path.join(STORE_DIR, "recruiters.db")
JOB_SEEKERS_DB = os.path.join(STORE_DIR, "job_seekers.db")
RESUMES_DB = os.path.join(STORE_DIR, "resumes.db")

# session role -> (name of table / collection, SQLite file).  The job seeker role is called "user" in the app.
ACCOUNTS = {"recruiter": ("recruiters", RECRUITERS_DB), "user": ("job_seekers", JOB_SEEKERS_DB)}
RESUME_FIELDS = ["source", "owner_role", "owner_id", "owner_name", "candidate_name", "candidate_email", "job_id",
                 "original_name", "stored_name", "file_type", "text_length", "extracted_text", "created_at"]

WANTED_BACKEND = os.environ.get("DB_BACKEND", "auto").strip().lower()      # auto | mongodb | sqlite
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.environ.get("MONGO_DB", "hiresight")


class EmailTaken(Exception):
    pass


def _now():
    return datetime.now().isoformat(timespec="minutes")


def _account(role, r):
    return None if r is None else {"id": r["id"], "name": r["name"], "email": r["email"],
                                   "password_hash": r["password_hash"], "created_at": r["created_at"], "role": role}


# =====================================================================
# Backend 1: SQLite files
# =====================================================================
class _SQLite:
    label = "SQLite files (database/*.db)"

    @contextmanager
    def _conn(self, path):
        os.makedirs(STORE_DIR, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init(self):
        for table, path in ACCOUNTS.values():
            with self._conn(path) as c:
                c.execute(f"""CREATE TABLE IF NOT EXISTS {table} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL)""")
        with self._conn(RESUMES_DB) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS resumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,                -- Dataset / Job seeker upload / Recruiter upload
                owner_role TEXT, owner_id INTEGER, owner_name TEXT,
                candidate_name TEXT, candidate_email TEXT,
                job_id INTEGER,
                original_name TEXT,
                stored_name TEXT NOT NULL UNIQUE,    -- file name inside uploads/ or dataset/resumes/
                file_type TEXT, text_length INTEGER, extracted_text TEXT,
                created_at TEXT NOT NULL)""")

    def find_email(self, role, email):
        table, path = ACCOUNTS[role]
        with self._conn(path) as c:
            return _account(role, c.execute(f"SELECT * FROM {table} WHERE email=?", (email,)).fetchone())

    def get(self, role, uid):
        table, path = ACCOUNTS[role]
        with self._conn(path) as c:
            return _account(role, c.execute(f"SELECT * FROM {table} WHERE id=?", (uid,)).fetchone())

    def insert(self, role, name, email, pw, created, id=None):
        table, path = ACCOUNTS[role]
        try:
            with self._conn(path) as c:
                if id is None:
                    cur = c.execute(f"INSERT INTO {table} (name,email,password_hash,created_at) VALUES (?,?,?,?)",
                                    (name, email, pw, created))
                else:
                    cur = c.execute(f"INSERT INTO {table} (id,name,email,password_hash,created_at) VALUES (?,?,?,?,?)",
                                    (id, name, email, pw, created))
                return cur.lastrowid
        except sqlite3.IntegrityError:
            raise EmailTaken(email)

    def resume_insert(self, rec):
        cols = ",".join(RESUME_FIELDS)
        with self._conn(RESUMES_DB) as c:
            cur = c.execute(f"INSERT OR IGNORE INTO resumes ({cols}) VALUES ({','.join('?' * len(RESUME_FIELDS))})",
                            [rec.get(k) for k in RESUME_FIELDS])
            return cur.rowcount > 0

    def resume_count_source(self, source):
        with self._conn(RESUMES_DB) as c:
            return c.execute("SELECT COUNT(*) FROM resumes WHERE source=?", (source,)).fetchone()[0]

    def counts(self):
        out = {}
        for table, path in ACCOUNTS.values():
            with self._conn(path) as c:
                out[table] = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        with self._conn(RESUMES_DB) as c:
            out["resumes"] = c.execute("SELECT COUNT(*) FROM resumes").fetchone()[0]
            out["resumes_by_source"] = dict(c.execute("SELECT source, COUNT(*) FROM resumes GROUP BY source").fetchall())
        return out

    # used when switching to MongoDB: read whatever the SQLite files already hold
    def dump_accounts(self, role):
        table, path = ACCOUNTS[role]
        if not os.path.isfile(path):
            return []
        with self._conn(path) as c:
            try:
                return [_account(role, r) for r in c.execute(f"SELECT * FROM {table}").fetchall()]
            except sqlite3.OperationalError:
                return []

    def dump_uploaded_resumes(self):
        if not os.path.isfile(RESUMES_DB):
            return []
        with self._conn(RESUMES_DB) as c:
            try:
                return [dict(r) for r in c.execute("SELECT * FROM resumes WHERE source != 'Dataset'").fetchall()]
            except sqlite3.OperationalError:
                return []


# =====================================================================
# Backend 2: MongoDB  (needs: pip install pymongo  and a running MongoDB server)
# =====================================================================
class _Mongo:
    label = "MongoDB"

    def __init__(self, uri, dbname):
        from pymongo import MongoClient                    # ImportError if pymongo is not installed
        self.client = MongoClient(uri, serverSelectionTimeoutMS=3000)
        self.client.admin.command("ping")                  # raises if the server is not running
        self.db = self.client[dbname]
        self.label = f"MongoDB ({uri}, database '{dbname}')"

    def init(self):
        for table, _ in ACCOUNTS.values():
            self.db[table].create_index("email", unique=True)     # one account per email
            self.db[table].create_index("id", unique=True)
        self.db["resumes"].create_index("stored_name", unique=True)
        self.db["resumes"].create_index("source")

    def _next_id(self, name):
        from pymongo import ReturnDocument
        doc = self.db["counters"].find_one_and_update({"_id": name}, {"$inc": {"seq": 1}}, upsert=True,
                                                      return_document=ReturnDocument.AFTER)
        return doc["seq"]

    def find_email(self, role, email):
        return _account(role, self.db[ACCOUNTS[role][0]].find_one({"email": email}))

    def get(self, role, uid):
        return _account(role, self.db[ACCOUNTS[role][0]].find_one({"id": int(uid)}))

    def insert(self, role, name, email, pw, created, id=None):
        from pymongo.errors import DuplicateKeyError
        table = ACCOUNTS[role][0]
        new_id = id if id is not None else self._next_id(table)
        try:
            self.db[table].insert_one({"id": new_id, "name": name, "email": email,
                                       "password_hash": pw, "created_at": created})
        except DuplicateKeyError:
            raise EmailTaken(email)
        if id is not None:                                  # keep the id counter ahead of copied ids
            self.db["counters"].update_one({"_id": table}, {"$max": {"seq": id}}, upsert=True)
        return new_id

    def resume_insert(self, rec):
        from pymongo.errors import DuplicateKeyError
        try:
            self.db["resumes"].insert_one({k: rec.get(k) for k in RESUME_FIELDS})
            return True
        except DuplicateKeyError:
            return False

    def resume_count_source(self, source):
        return self.db["resumes"].count_documents({"source": source})

    def counts(self):
        out = {table: self.db[table].count_documents({}) for table, _ in ACCOUNTS.values()}
        out["resumes"] = self.db["resumes"].count_documents({})
        out["resumes_by_source"] = {s: self.db["resumes"].count_documents({"source": s})
                                    for s in self.db["resumes"].distinct("source")}
        return out


# =====================================================================
# Choosing the backend
# =====================================================================
_backend = _SQLite()


def backend_name():
    return _backend.label


def _choose_backend():
    global _backend
    if WANTED_BACKEND == "sqlite":
        _backend = _SQLite()
        return
    try:
        _backend = _Mongo(MONGO_URI, MONGO_DB)
    except ImportError:
        print("[datastore] pymongo is not installed (pip install pymongo). Using SQLite files instead.", file=sys.stderr)
        _backend = _SQLite()
    except Exception as exc:
        print(f"[datastore] Could not reach MongoDB at {MONGO_URI} ({exc.__class__.__name__}). "
              "Using SQLite files instead.", file=sys.stderr)
        _backend = _SQLite()


def init_stores():
    _choose_backend()
    _backend.init()
    print(f"[datastore] Login and resume data are stored in: {_backend.label}")
    if isinstance(_backend, _Mongo):
        moved = copy_sqlite_to_active()
        if any(moved.values()):
            print("[datastore] Copied from the SQLite files into MongoDB:", {k: v for k, v in moved.items() if v})
    migrate_legacy_users()
    import_dataset_resumes()


# =====================================================================
# Login data
# =====================================================================
def find_by_email(email):
    """Look in both stores; returns the account (with its role) or None."""
    for role in ACCOUNTS:
        found = _backend.find_email(role, email)
        if found:
            return found
    return None


def get_account(role, uid):
    if role not in ACCOUNTS or not uid:
        return None
    return _backend.get(role, uid)


def create_account(role, name, email, password_hash):
    if find_by_email(email):
        raise EmailTaken(email)
    new_id = _backend.insert(role, name, email, password_hash, _now())
    return get_account(role, new_id)


def migrate_legacy_users():
    """Accounts created before the split lived in screening.db -> users. Copy them across (same ids,
    so existing applications still match). The old table is left untouched."""
    if not os.path.isfile(LEGACY_DB):
        return 0
    old = sqlite3.connect(LEGACY_DB); old.row_factory = sqlite3.Row
    try:
        if not old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
            return 0
        users = old.execute("SELECT * FROM users").fetchall()
    finally:
        old.close()
    moved = 0
    for u in users:
        if u["role"] not in ACCOUNTS or find_by_email(u["email"]):
            continue
        try:
            _backend.insert(u["role"], u["name"], u["email"], u["password_hash"], u["created_at"], id=u["id"])
            moved += 1
        except EmailTaken:
            pass
    return moved


def copy_sqlite_to_active():
    """Runs on every start when MongoDB is active: anything that was saved to the SQLite files (for example while
    MongoDB was not running) is copied into MongoDB. Accounts are matched by email, so nothing is duplicated.
    An account keeps its id unless MongoDB already uses that id for someone else."""
    src = _SQLite()
    copied = {"recruiters": 0, "job_seekers": 0, "resumes": 0}
    for role, (table, _) in ACCOUNTS.items():
        for a in src.dump_accounts(role):
            if _backend.find_email(role, a["email"]):
                continue
            keep_id = a["id"] if _backend.get(role, a["id"]) is None else None
            try:
                _backend.insert(role, a["name"], a["email"], a["password_hash"], a["created_at"], id=keep_id)
                copied[table] += 1
            except EmailTaken:
                pass
    for r in src.dump_uploaded_resumes():
        copied["resumes"] += bool(_backend.resume_insert(r))
    return copied


# =====================================================================
# Resume data
# =====================================================================
def save_resume(source, original_name, stored_name, text, owner_role=None, owner_id=None, owner_name=None,
                candidate_name=None, candidate_email=None, job_id=None):
    """Never raises: a problem in the resume store must not break an upload."""
    try:
        return _backend.resume_insert({
            "source": source, "owner_role": owner_role, "owner_id": owner_id, "owner_name": owner_name,
            "candidate_name": candidate_name, "candidate_email": candidate_email, "job_id": job_id,
            "original_name": original_name, "stored_name": stored_name,
            "file_type": os.path.splitext(stored_name)[1].lstrip(".").lower(),
            "text_length": len(text or ""), "extracted_text": text, "created_at": _now()})
    except Exception:
        return False


def import_dataset_resumes():
    """Load the 500 dataset resumes into the resume store (once)."""
    folder = os.path.join(BASE_DIR, "dataset", "resumes")
    if not os.path.isdir(folder):
        return 0
    files = [fn for fn in sorted(os.listdir(folder)) if fn.lower().endswith(".txt")]
    if _backend.resume_count_source("Dataset") >= len(files):
        return 0                       # everything is already there
    n = 0                              # otherwise add the missing ones (files already stored are skipped)
    for fn in files:
        if fn.lower().endswith(".txt"):
            with open(os.path.join(folder, fn), encoding="utf-8", errors="ignore") as f:
                n += bool(save_resume("Dataset", fn, fn, f.read()))
    return n


def counts():
    return {"backend": _backend.label, **_backend.counts()}


if __name__ == "__main__":
    init_stores()
    for k, v in counts().items():
        print(f"  {k}: {v}")
