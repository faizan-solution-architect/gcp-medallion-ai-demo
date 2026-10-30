"""Chatbot settings, read from environment variables.

On Cloud Run they are set by scripts/deploy_chatbot.sh (secrets come from
Secret Manager). Locally, evals/run_evals.py loads config.env and .env first.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Environment variable {name} is not set.")
    return value.split("#", 1)[0].strip()


PROJECT_ID = env("PROJECT_ID")
BQ_LOCATION = env("BQ_LOCATION", "us-central1")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-2.5-flash")
EMBED_MODEL = env("EMBED_MODEL", "gemini-embedding-001")
EMBED_DIM = int(env("EMBED_DIM", "768"))
MAX_BYTES = int(env("MAX_BYTES_PER_QUERY", str(200 * 1024 * 1024)))
MAX_QUESTIONS = int(env("MAX_QUESTIONS_PER_SESSION", "20"))

SEMANTIC_MODEL_TEXT = (Path(__file__).parent / "semantic_model.yaml").read_text()
SEMANTIC_MODEL = yaml.safe_load(SEMANTIC_MODEL_TEXT)
ALLOWED_VIEWS = set(SEMANTIC_MODEL["views"])
