"""Agent ke tools (function calling) + 2 sub-agents (Quiz Agent, Planner Agent)."""
import json
from datetime import date, datetime
from . import db, rag, llm

# ---------------- tool implementations ----------------

def search_notes(user_id, query):
    hits = rag.search(user_id, query, k=5)
    if not hits:
        return {"found": False, "message": "Student ke notes mein is topic ka kuch nahi mila."}
    return {"found": True, "results": [
        {"text": h["text"], "source": f'{h["source"]} (page {h["page"]})'} for h in hits]}


def list_documents(user_id):
    return {"documents": [d["filename"] for d in db.list_documents(user_id)]}


def generate_quiz(user_id, topic, n=5):
    """QUIZ AGENT: notes se MCQs banata hai (sirf retrieved context se)."""
    n = max(1, min(int(n), 10))
    hits = rag.search(user_id, topic, k=6)
    if not hits:
        return {"error": "Notes mein is topic ka content nahi mila, quiz nahi ban sakta."}
    context = "\n\n".join(f'[{h["source"]} p.{h["page"]}] {h["text"]}' for h in hits)
    system = ("You are a Quiz Agent. Create multiple-choice questions ONLY from the provided "
              "context. Never use outside knowledge. Respond with JSON: "
              '{"questions":[{"question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},'
              '"answer":"A","explanation":"...","source":"file name","page":1}]}')
    data = llm.json_call(system, f"Topic: {topic}\nNumber of questions: {n}\n\nCONTEXT:\n{context}")
    questions = data.get("questions", [])[:n]
    if not questions:
        return {"error": "Quiz generate nahi hua, dobara try karein."}
    quiz_id = db.save_quiz(user_id, topic, questions)
    # Answers student ko nahi bhejte, sirf questions
    public = [{"number": i + 1, "question": q["question"], "options": q["options"]}
              for i, q in enumerate(questions)]
    return {"quiz_id": quiz_id, "topic": topic, "questions": public,
            "instruction": "Show these questions to the student and ask them to answer with A/B/C/D."}


def check_answer(user_id, question_number, answer):
    quiz = db.latest_quiz(user_id)
    if not quiz:
        return {"error": "Koi active quiz nahi hai. Pehle quiz generate karein."}
    idx = int(question_number) - 1
    if idx < 0 or idx >= len(quiz["questions"]):
        return {"error": f"Question number 1 se {len(quiz['questions'])} ke beech hona chahiye."}
    q = quiz["questions"][idx]
    given = str(answer).strip().upper()[:1]
    correct = given == str(q["answer"]).strip().upper()[:1]
    db.record_result(user_id, quiz["topic"], correct)     # weak topic tracking
    return {"correct": correct, "your_answer": given, "right_answer": q["answer"],
            "explanation": q.get("explanation", ""),
            "source": f'{q.get("source", "")} (page {q.get("page", "?")})',
            "topic_recorded": quiz["topic"]}


def update_weak_topics(user_id, topic, correct):
    db.record_result(user_id, topic, bool(correct))
    return {"ok": True}


def get_weak_topics(user_id):
    return {"topics": db.get_weak_topics(user_id)}


def make_revision_plan(user_id, exam_date, hours_per_day=2):
    """PLANNER AGENT: weak topics + notes se day-by-day plan."""
    try:
        exam = datetime.strptime(exam_date, "%Y-%m-%d").date()
    except ValueError:
        return {"error": "exam_date format YYYY-MM-DD hona chahiye."}
    days_left = (exam - date.today()).days
    if days_left < 1:
        return {"error": "Exam date aaj ke baad ki honi chahiye."}
    weak = db.get_weak_topics(user_id)
    docs = [d["filename"] for d in db.list_documents(user_id)]
    if not docs:
        return {"error": "Pehle notes upload karein."}
    focus = [w["topic"] for w in weak if w["weak"]] or [w["topic"] for w in weak]
    snippets = []
    for t in focus[:6]:
        for h in rag.search(user_id, t, k=2):
            snippets.append(f'[{t}] ({h["source"]} p.{h["page"]}) {h["text"][:300]}')
    system = ("You are a Planner Agent. Create a realistic day-by-day revision plan in Markdown. "
              "Prioritise weak topics (lowest accuracy first), schedule revision + a mini quiz, "
              "and leave the last day for a full review. If there are more than 14 days, give "
              "daily plan for the first 7 days and weekly plan after that. Mention page references "
              "only if present in the provided notes. Do not invent topics that are not provided.")
    user = (f"Today: {date.today()}\nExam date: {exam} ({days_left} days left)\n"
            f"Hours per day: {hours_per_day}\nUploaded documents: {docs}\n"
            f"Topic performance: {json.dumps(weak)}\nNotes snippets:\n" + "\n".join(snippets))
    plan = llm.text_call(system, user)
    db.save_plan(user_id, str(exam), plan)
    return {"days_left": days_left, "plan_markdown": plan}


# ---------------- registry ----------------

def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": required or []}}}


TOOL_SCHEMAS = [
    _fn("search_notes", "Search the student's uploaded notes (RAG). Use for ANY question about "
        "course content. Returns text chunks with source and page.",
        {"query": {"type": "string"}}, ["query"]),
    _fn("list_documents", "List the files the student has uploaded."),
    _fn("generate_quiz", "Generate MCQ quiz from the student's notes on a topic.",
        {"topic": {"type": "string"}, "n": {"type": "integer", "description": "number of questions, default 5"}},
        ["topic"]),
    _fn("check_answer", "Check the student's answer to a question of the latest quiz. Also "
        "records the result in weak-topic tracking automatically.",
        {"question_number": {"type": "integer"}, "answer": {"type": "string", "description": "A, B, C or D"}},
        ["question_number", "answer"]),
    _fn("update_weak_topics", "Manually record that the student got a topic right or wrong.",
        {"topic": {"type": "string"}, "correct": {"type": "boolean"}}, ["topic", "correct"]),
    _fn("get_weak_topics", "Get the student's topics with accuracy; weak=true means below 70%."),
    _fn("make_revision_plan", "Create and save a day-by-day revision plan before an exam, "
        "prioritising weak topics.",
        {"exam_date": {"type": "string", "description": "YYYY-MM-DD"},
         "hours_per_day": {"type": "number"}}, ["exam_date"]),
]

IMPLS = {
    "search_notes": search_notes, "list_documents": list_documents,
    "generate_quiz": generate_quiz, "check_answer": check_answer,
    "update_weak_topics": update_weak_topics, "get_weak_topics": get_weak_topics,
    "make_revision_plan": make_revision_plan,
}


def run_tool(name, args, user_id):
    fn = IMPLS.get(name)
    if not fn:
        return {"error": f"Unknown tool {name}"}
    try:
        return fn(user_id, **args)      # user_id server se aata hai, LLM se nahi (security)
    except TypeError as e:
        return {"error": f"Bad arguments: {e}"}
    except Exception as e:
        return {"error": str(e)}
