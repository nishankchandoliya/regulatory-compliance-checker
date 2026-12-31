import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = ROOT / "configs" / "settings.yaml"
load_dotenv(ROOT / ".env")   # variables already set in the shell win over the file
# same folder the Makefile uses. without it a plain python command downloads the models again into ~/.cache
os.environ.setdefault("HF_HOME", str(ROOT / "data" / "cache" / "huggingface"))
# langgraph brings langsmith along, which would send every step to its cloud if this was on
for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"):
    os.environ[name] = "false"


def load_settings(path=SETTINGS_PATH):
    with open(path) as f:
        out = yaml.safe_load(f)
    # inside docker the local model is not on localhost
    if os.environ.get("OLLAMA_URL"):
        out["llm"]["ollama"]["base_url"] = os.environ["OLLAMA_URL"]
    return out


settings = load_settings()


def database_url():
    db = settings["database"]
    return os.environ.get(db["url_env"], db["default_url"])  # env wins over the local default


def database_ro_url():
    db = settings["database"]
    return os.environ.get(db["ro_url_env"], db["default_ro_url"])
