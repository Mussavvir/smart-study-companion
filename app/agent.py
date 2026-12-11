"""Orchestrator agent: tool-calling loop (multi-step, apne aap)."""
import json
import re
from datetime import date, timedelta
from . import db, llm
from .tools import TOOL_SCHEMAS, run_tool

MAX_STEPS = 5

SYSTEM = """You are Smart Study Companion, a concise exam-preparation agent.
Today's date is {today}.

Rules:
- Call search_notes before answering any course or note question.
- Answer only from retrieved note text. Never use outside knowledge.
- Cite every factual answer as (filename, page n).
- For quizzes, call generate_quiz, display numbered questions and A-D options, and explain answers after the student responds.
- For preparation requests, check weak topics and the exam date. Do not invent a date.
- For ordinary greetings or general app help, answer without tools.
- Be short, practical, and respond in the student's language."""


def run_agent(user_id: int, user_message: str):
    message = user_message.strip()
    lower = message.lower()
    db.add_message(user_id, "user", message)

    trace = []

    if lower in {"hi", "hello", "hey", "assalam o alaikum", "salam"}:
        reply = "Hi! Upload your notes, ask a question, take a quiz, or request a revision plan."
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    if any(word in lower for word in ["document", "file", "notes list", "documents"]):
        result = run_tool("list_documents", {}, user_id)
        trace.append({"tool": "list_documents", "args": {}})
        docs = result.get("documents", [])
        reply = "You have no uploaded documents yet." if not docs else "**Your documents**\n\n" + "\n".join(f"- {name}" for name in docs)
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    if "weak" in lower or "performance" in lower:
        result = run_tool("get_weak_topics", {}, user_id)
        trace.append({"tool": "get_weak_topics", "args": {}})
        topics = result.get("topics", [])
        if not topics:
            reply = "No quiz data yet. Take a quiz first, then I can track weak topics."
        else:
            lines = [f"- **{t['topic']}** — {t['accuracy']}% ({t['correct']}/{t['attempts']} correct)" for t in topics]
            reply = "**Your topic performance**\n\n" + "\n".join(lines)
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    answer_matches = re.findall(r"(?:^|[,\s])(\d+)\s*[:=]\s*([A-D])", message, re.I)
    if answer_matches:
        checks = []
        for number, answer in answer_matches:
            result = run_tool("check_answer", {"question_number": int(number), "answer": answer}, user_id)
            trace.append({"tool": "check_answer", "args": {"question_number": int(number), "answer": answer}})
            checks.append(result)
        lines = []
        for i, (number, answer) in enumerate(answer_matches, 1):
            result = checks[i - 1]
            if result.get("error"):
                lines.append(f"**{number}.** {result['error']}")
            else:
                status = "Correct ✅" if result["correct"] else "Incorrect ❌"
                lines.append(f"**{number}.** {status} — Right answer: **{result['right_answer']}**\n{result.get('explanation', '')}\nSource: {result.get('source', '')}")
        reply = "\n\n".join(lines)
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    if "quiz" in lower:
        topic_match = re.search(r"(?:quiz\s+(?:about|on|for)|(?:about|on)\s+(?:the\s+)?(?:topic\s+)?)([a-zA-Z][a-zA-Z0-9 &_-]+)", message, re.I)
        topic = topic_match.group(1).strip(" .") if topic_match else "general review"
        topic = re.sub(r",?\s*\d+\s*(?:questions?|qs?)", "", topic, flags=re.I).strip() or "general review"
        n_match = re.search(r"(\d+)\s*(?:questions?|qs?)", lower)
        n = int(n_match.group(1)) if n_match else 5
        result = run_tool("generate_quiz", {"topic": topic, "n": n}, user_id)
        trace.append({"tool": "generate_quiz", "args": {"topic": topic, "n": n}})
        if result.get("error"):
            reply = result["error"]
        else:
            lines = [f"**Quiz: {result['topic']}**"]
            for q in result["questions"]:
                lines.append(f"\n**{q['number']}. {q['question']}**")
                for key, value in q["options"].items():
                    lines.append(f"{key}. {value}")
            lines.append("\nReply like: `1:A, 2:C, 3:B`")
            reply = "\n".join(lines)
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    if "revision plan" in lower or "prepare me" in lower or "exam" in lower:
        exam_match = re.search(r"(\d{4}-\d{2}-\d{2})", message)
        if not exam_match:
            relative = re.search(r"(\d+)\s*(?:days?|din)", lower)
            if relative:
                exam_match_date = date.today() + timedelta(days=int(relative.group(1)))
                exam_date = exam_match_date.isoformat()
            else:
                reply = "Please tell me your exam date in YYYY-MM-DD format, for example `2026-12-25`."
                db.add_message(user_id, "assistant", reply)
                return {"reply": reply, "tools_used": trace}
        else:
            exam_date = exam_match.group(1)
        result = run_tool("make_revision_plan", {"exam_date": exam_date, "hours_per_day": 2}, user_id)
        trace.append({"tool": "make_revision_plan", "args": {"exam_date": exam_date, "hours_per_day": 2}})
        reply = result.get("plan_markdown") or result.get("error", "Could not create the revision plan.")
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    knowledge = run_tool("search_notes", {"query": message}, user_id)
    trace.append({"tool": "search_notes", "args": {"query": message}})
    if not knowledge.get("found"):
        reply = "Your uploaded notes do not cover this question. Upload relevant notes or ask another topic."
        db.add_message(user_id, "assistant", reply)
        return {"reply": reply, "tools_used": trace}

    context = "\n\n".join(f"[{r['source']}] {r['text']}" for r in knowledge["results"])
    try:
        reply = llm.text_call(
            "Answer only from the provided notes. Be concise, accurate, and cite sources as (filename, page n).",
            f"Question: {message}\n\nRetrieved notes:\n{context}",
        )
    except Exception as e:
        reply = f"Error: {str(e)}"

    db.add_message(user_id, "assistant", reply)
    return {"reply": reply, "tools_used": trace}
