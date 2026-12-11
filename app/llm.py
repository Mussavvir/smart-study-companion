import json
from groq import Groq
from .config import GROQ_API_KEY, GROQ_MODEL

client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None


def _need_key():
    if client is None:
        raise RuntimeError("GROQ_API_KEY set nahi hai. .env file ya hosting env vars check karein.")


def chat(messages, tools=None, temperature=0.1):
    _need_key()
    kwargs = dict(model=GROQ_MODEL, messages=messages, temperature=temperature,
                  max_completion_tokens=700, timeout=25)
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    return client.chat.completions.create(**kwargs)


def json_call(system, user, temperature=0.3):
    """Sub-agents ke liye: LLM se strict JSON mangta hai."""
    _need_key()
    r = client.chat.completions.create(
        model=GROQ_MODEL, temperature=temperature,
        response_format={"type": "json_object"}, timeout=30,
        max_completion_tokens=1600,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return json.loads(r.choices[0].message.content)


def text_call(system, user, temperature=0.3):
    _need_key()
    r = client.chat.completions.create(
        model=GROQ_MODEL, temperature=temperature,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        timeout=30, max_completion_tokens=1600)
    return r.choices[0].message.content
