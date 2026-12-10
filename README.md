# 📚 Smart Study Companion — Agentic AI + RAG SaaS

**Who is the user / pain?** A university student preparing for exams who is lost in piles of notes
and doesn't know what to study first or which topics are weak.

**Solution:** Upload your own notes (PDF/TXT). An AI agent answers *only from your notes* (RAG), quizzes you,
tracks weak topics, and builds a day-by-day revision plan before your exam.

## Architecture

```mermaid
flowchart LR
  U[Student - Web UI] -->|JWT| API[FastAPI]
  API --> AUTH[Auth: signup/login]
  API --> AG[Orchestrator Agent<br/>Groq Llama 3.3 - tool calling loop]
  AG -->|search_notes| RAG[(ChromaDB<br/>collection per user)]
  AG -->|generate_quiz| QA[Quiz Agent]
  AG -->|make_revision_plan| PA[Planner Agent]
  AG -->|check_answer / weak topics| DB[(SQLite)]
  QA --> RAG
  PA --> RAG
  PA --> DB
  U -->|upload PDF| ING[Ingest: pypdf -> chunks -> embeddings] --> RAG
```

## Agent design
- **Orchestrator agent**: decides which tool to call, loops until the task is done (max 8 steps).
- **Tools (7)**: `search_notes`, `list_documents`, `generate_quiz`, `check_answer`, `update_weak_topics`,
  `get_weak_topics`, `make_revision_plan`.
- **Sub-agents (multi-agent bonus)**: *Quiz Agent* (JSON MCQs from retrieved chunks) and *Planner Agent*
  (revision plan from weak topics + notes).
- **Multi-step example**: "Exam in 15 days, prepare me" → `get_weak_topics` → `generate_quiz` →
  `check_answer` (updates weak topics) → `make_revision_plan`.

## RAG
PDF → page-wise text (pypdf) → 900-char chunks with 150 overlap → embeddings (all-MiniLM-L6-v2 via ChromaDB)
→ cosine search. Chunks beyond a distance threshold are dropped, the system prompt forces answers from retrieved
text only, and every answer cites `file, page`.

## SaaS
Signup/login (PBKDF2 password hashing + JWT), per-user ChromaDB collection and per-user SQL rows
(`user_id` always comes from the token, never from the LLM), web UI, deployable on Render.

## Setup
```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                # then fill GROQ_API_KEY and JWT_SECRET
uvicorn app.main:app --reload
```
Open http://localhost:8000

## Deploy (Render)
Push to GitHub → Render → New Web Service → connect repo → build `pip install -r requirements.txt`,
start `uvicorn app.main:app --host 0.0.0.0 --port $PORT` → add env vars `GROQ_API_KEY`, `JWT_SECRET`.
Note: free tier disk is ephemeral; add a Render Disk mounted at `DATA_DIR` for permanent storage.
