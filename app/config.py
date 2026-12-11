import os
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
DATA_DIR = os.getenv("DATA_DIR", "./data")
MAX_DISTANCE = 0.95   # RAG: isse zyada "door" chunks ignore (irrelevant)
