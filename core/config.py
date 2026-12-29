import os
from pathlib import Path

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3-vl:8b-instruct")

REQUEST_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "180"))

# Ollama silently truncates prompts longer than the context window.
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
OLLAMA_NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", 2048))
MAX_CONCURRENCY = int(os.getenv("MAX_CONCURRENCY", 4))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
