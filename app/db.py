"""SQLite: users, chat history, weak topics, quizzes, plans, documents.
Har function user_id leta hai -> har user ko sirf apna data milta hai."""
import os, json, sqlite3
from contextlib import contextmanager
from .config import DATA_DIR

os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "app.db")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, filename TEXT NOT NULL,
            chunks INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS weak_topics(
            user_id INTEGER NOT NULL, topic TEXT NOT NULL,
            attempts INTEGER DEFAULT 0, correct INTEGER DEFAULT 0,
            updated TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id, topic));
        CREATE TABLE IF NOT EXISTS quizzes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, topic TEXT NOT NULL,
            questions TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS plans(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, exam_date TEXT, plan TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP);
        """)


# ---------- users ----------
def create_user(email, name, pw_hash):
    with conn() as c:
        cur = c.execute("INSERT INTO users(email,name,password_hash) VALUES(?,?,?)",
                        (email, name, pw_hash))
        return cur.lastrowid


def get_user_by_email(email):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()


def get_user(uid):
    with conn() as c:
        return c.execute("SELECT id,email,name FROM users WHERE id=?", (uid,)).fetchone()


# ---------- documents ----------
def add_document(uid, filename, chunks):
    with conn() as c:
        c.execute("DELETE FROM documents WHERE user_id=? AND filename=?", (uid, filename))
        c.execute("INSERT INTO documents(user_id,filename,chunks) VALUES(?,?,?)",
                  (uid, filename, chunks))


def list_documents(uid):
    with conn() as c:
        rows = c.execute("SELECT filename,chunks,created FROM documents WHERE user_id=? "
                         "ORDER BY id DESC", (uid,)).fetchall()
        return [dict(r) for r in rows]


def delete_document(uid, filename):
    with conn() as c:
        c.execute("DELETE FROM documents WHERE user_id=? AND filename=?", (uid, filename))


# ---------- chat history ----------
def add_message(uid, role, content):
    with conn() as c:
        c.execute("INSERT INTO messages(user_id,role,content) VALUES(?,?,?)", (uid, role, content))


def recent_messages(uid, limit=10):
    with conn() as c:
        rows = c.execute("SELECT role,content FROM messages WHERE user_id=? "
                         "ORDER BY id DESC LIMIT ?", (uid, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def clear_messages(uid):
    with conn() as c:
        c.execute("DELETE FROM messages WHERE user_id=?", (uid,))


# ---------- weak topics ----------
def record_result(uid, topic, is_correct):
    topic = topic.strip().lower()
    with conn() as c:
        c.execute("""INSERT INTO weak_topics(user_id,topic,attempts,correct) VALUES(?,?,1,?)
                     ON CONFLICT(user_id,topic) DO UPDATE SET
                       attempts=attempts+1, correct=correct+?, updated=CURRENT_TIMESTAMP""",
                  (uid, topic, 1 if is_correct else 0, 1 if is_correct else 0))


def get_weak_topics(uid):
    with conn() as c:
        rows = c.execute("SELECT topic,attempts,correct FROM weak_topics WHERE user_id=?",
                         (uid,)).fetchall()
    out = []
    for r in rows:
        acc = r["correct"] / r["attempts"] if r["attempts"] else 0
        out.append({"topic": r["topic"], "attempts": r["attempts"], "correct": r["correct"],
                    "accuracy": round(acc * 100), "weak": acc < 0.7})
    return sorted(out, key=lambda x: x["accuracy"])


# ---------- quizzes ----------
def save_quiz(uid, topic, questions):
    with conn() as c:
        cur = c.execute("INSERT INTO quizzes(user_id,topic,questions) VALUES(?,?,?)",
                        (uid, topic, json.dumps(questions)))
        return cur.lastrowid


def latest_quiz(uid):
    with conn() as c:
        r = c.execute("SELECT * FROM quizzes WHERE user_id=? ORDER BY id DESC LIMIT 1",
                      (uid,)).fetchone()
    if not r:
        return None
    return {"id": r["id"], "topic": r["topic"], "questions": json.loads(r["questions"])}


# ---------- plans ----------
def save_plan(uid, exam_date, plan):
    with conn() as c:
        c.execute("INSERT INTO plans(user_id,exam_date,plan) VALUES(?,?,?)",
                  (uid, exam_date, plan))


def latest_plan(uid):
    with conn() as c:
        r = c.execute("SELECT exam_date,plan,created FROM plans WHERE user_id=? "
                      "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    return dict(r) if r else None
