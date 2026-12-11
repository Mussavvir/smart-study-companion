"""Orchestrator agent: tool-calling loop (multi-step, apne aap)."""
import json
from datetime import date
from . import db, llm
from .tools import TOOL_SCHEMAS, run_tool

MAX_STEPS = 8

SYSTEM = """You are Smart Study Companion, an agent that helps a university student prepare for exams.
Today's date is {today}.

RULES:
1. For ANY question about course content, you MUST call search_notes first and answer ONLY from the
   returned text. Never answer course questions from your own memory.
2. If search_notes finds nothing, say the notes do not cover it. Do not guess.
3. Cite sources like (file.pdf, page 3) for facts taken from notes.
4. Quizzes: call generate_quiz, show the questions with options. When the student answers, call
   check_answer for each answer (it also tracks weak topics), then explain with the source.
5. For "prepare me for exam" requests: call get_weak_topics; if no quiz data exists, offer a quiz first;
   then call make_revision_plan with the exam date (convert relative dates to YYYY-MM-DD).
   If the exam date is missing, ask for it.
6. Be concise and friendly. Reply in the language the student uses (Urdu/Roman Urdu/English)."""


def run_agent(user_id: int, user_message: str):
    history = db.recent_messages(user_id, limit=10)
    messages = [{"role": "system", "content": SYSTEM.format(today=date.today())}]
    messages += history
    messages.append({"role": "user", "content": user_message})
    db.add_message(user_id, "user", user_message)

    trace = []
    reply = ""
    try:
        for _ in range(MAX_STEPS):
            resp = llm.chat(messages, tools=TOOL_SCHEMAS)
            msg = resp.choices[0].message
            if not msg.tool_calls:
                reply = msg.content or ""
                break
            messages.append({
                "role": "assistant", "content": msg.content or "",
                "tool_calls": [{"id": tc.id, "type": "function",
                                "function": {"name": tc.function.name,
                                             "arguments": tc.function.arguments}}
                               for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = run_tool(tc.function.name, args, user_id)
                trace.append({"tool": tc.function.name, "args": args})
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(result)[:12000]})
        else:
            reply = "Maazrat, kaam mukammal nahi ho saka. Dobara try karein."
    except Exception as e:
        reply = f"Error: {e}"

    db.add_message(user_id, "assistant", reply)
    return {"reply": reply, "tools_used": trace}
