import os

API_KEY = os.getenv("OPENAI_API_KEY")

MODEL = "gpt-5.4-mini"
MODEL_CHAT = "gpt-5.4-mini"
MODEL_FILE = "gpt-4.1-mini"
MODEL_TASK = "gpt-5.4-mini"

if not API_KEY:
    raise ValueError("Chybí OPENAI_API_KEY")