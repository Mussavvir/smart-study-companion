import os
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import db, auth, rag
from .agent import run_agent

app = FastAPI(title="Smart Study Companion")
db.init_db()

MAX_UPLOAD_MB = 15


class SignupIn(BaseModel):
    name: str
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class ChatIn(BaseModel):
    message: str


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/signup")
def signup(body: SignupIn):
    email = body.email.strip().lower()
    if "@" not in email or len(body.password) < 6:
        raise HTTPException(400, "Valid email aur kam az kam 6 character password dein")
    if db.get_user_by_email(email):
        raise HTTPException(400, "Ye email pehle se registered hai")
    uid = db.create_user(email, body.name.strip(), auth.hash_password(body.password))
    return {"token": auth.create_token(uid), "name": body.name.strip()}


@app.post("/api/login")
def login(body: LoginIn):
    user = db.get_user_by_email(body.email.strip().lower())
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Email ya password ghalat hai")
    return {"token": auth.create_token(user["id"]), "name": user["name"]}


@app.get("/api/me")
def me(uid: int = Depends(auth.current_user_id)):
    user = db.get_user(uid)
    if not user:
        raise HTTPException(401, "User not found")
    return dict(user)


@app.post("/api/documents")
async def upload(file: UploadFile = File(...), uid: int = Depends(auth.current_user_id)):
    name = os.path.basename(file.filename or "file")
    if not name.lower().endswith((".pdf", ".txt", ".md")):
        raise HTTPException(400, "Sirf PDF, TXT ya MD files allowed hain")
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(400, f"File {MAX_UPLOAD_MB}MB se choti honi chahiye")
    chunks = rag.add_document(uid, name, data)
    if chunks == 0:
        raise HTTPException(400, "File se text nahi nikla (scanned PDF ho sakti hai)")
    db.add_document(uid, name, chunks)
    return {"filename": name, "chunks": chunks}


@app.get("/api/documents")
def documents(uid: int = Depends(auth.current_user_id)):
    return db.list_documents(uid)


@app.delete("/api/documents/{filename}")
def remove_document(filename: str, uid: int = Depends(auth.current_user_id)):
    rag.delete_document(uid, filename)
    db.delete_document(uid, filename)
    return {"ok": True}


@app.post("/api/chat")
def chat(body: ChatIn, uid: int = Depends(auth.current_user_id)):
    if not body.message.strip():
        raise HTTPException(400, "Empty message")
    return run_agent(uid, body.message.strip())


@app.get("/api/chat/history")
def history(uid: int = Depends(auth.current_user_id)):
    return db.recent_messages(uid, limit=50)


@app.delete("/api/chat/history")
def clear_history(uid: int = Depends(auth.current_user_id)):
    db.clear_messages(uid)
    return {"ok": True}


@app.get("/api/weak-topics")
def weak_topics(uid: int = Depends(auth.current_user_id)):
    return db.get_weak_topics(uid)


@app.get("/api/plan/latest")
def latest_plan(uid: int = Depends(auth.current_user_id)):
    return db.latest_plan(uid) or {}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
