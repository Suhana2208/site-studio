"""Settings, read from environment variables and an optional .env file."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        value = value.strip().strip("\"'")
        if separator and value and not key.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value)


_load_env_file(ROOT / ".env")

DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT / "data")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

# "auto" uses Claude when credentials are found and Ollama otherwise.
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto").lower()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-6")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")

# Set in downloaded sites: serve this one project and switch the studio off.
SITE_ONLY = os.environ.get("SITE_ONLY", "")

MAX_FILE_MB = 20
MAX_FILES = 8

# The chatbot is open to anyone who can open the site, so cap what it can cost.
CHAT_PER_MINUTE = int(os.environ.get("CHAT_PER_MINUTE", "12"))  # for each visitor
CHAT_PER_DAY = int(os.environ.get("CHAT_PER_DAY", "500"))  # for all visitors together
