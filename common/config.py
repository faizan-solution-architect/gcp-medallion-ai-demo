"""Reads config.env (settings) and .env (secrets) once, for every Python tool.

Usage:
    from common.config import settings
    s = settings()
    print(s.project_id)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def _get(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise SystemExit(
            f"Missing setting {name}. Add it to config.env (or .env for secrets)."
        )
    # Allow inline comments in config.env:  KEY=value   # comment
    return value.split("#", 1)[0].strip()


@dataclass(frozen=True)
class Settings:
    project_id: str
    region: str
    bq_location: str
    bucket: str
    owner_email: str
    ai_project_id: str
    gemini_model: str
    embed_model: str
    embed_dim: int
    dataform_repo: str
    dataform_workspace: str
    initial_pct: int
    default_step_days: int
    defects: bool
    drift_at_pct: int
    delist_at_pct: int
    enrich_max_per_run: int
    enrich_batch_size: int
    embed_max_per_run: int
    gemini_min_seconds_between_calls: float
    chatbot_service: str
    max_questions_per_session: int
    max_bytes_per_query: int
    rls_demo_user: str
    orphan_threshold: str

    # Service accounts are derived from the project id.
    @property
    def dataform_sa(self) -> str:
        return f"sa-dataform@{self.project_id}.iam.gserviceaccount.com"

    @property
    def runner_sa(self) -> str:
        return f"sa-runner@{self.project_id}.iam.gserviceaccount.com"

    @property
    def chatbot_sa(self) -> str:
        return f"sa-chatbot@{self.project_id}.iam.gserviceaccount.com"

    @property
    def dataform_repo_path(self) -> str:
        return f"projects/{self.project_id}/locations/{self.region}/repositories/{self.dataform_repo}"

    def dataform_vars(self) -> dict[str, str]:
        """Values handed to Dataform as `dataform.projectConfig.vars`."""
        return {
            "landing_bucket": self.bucket,
            "owner_email": self.owner_email,
            "dataform_sa": self.dataform_sa,
            "runner_sa": self.runner_sa,
            "chatbot_sa": self.chatbot_sa,
            "rls_demo_user": self.rls_demo_user,
            "orphan_threshold": self.orphan_threshold,
        }


@lru_cache(maxsize=1)
def settings() -> Settings:
    load_dotenv(ROOT / "config.env")
    load_dotenv(ROOT / ".env")
    return Settings(
        project_id=_get("PROJECT_ID"),
        region=_get("REGION", "us-central1"),
        bq_location=_get("BQ_LOCATION", "us-central1"),
        bucket=_get("BUCKET"),
        owner_email=_get("OWNER_EMAIL"),
        ai_project_id=_get("AI_PROJECT_ID", "unset"),
        gemini_model=_get("GEMINI_MODEL", "gemini-2.5-flash"),
        embed_model=_get("EMBED_MODEL", "gemini-embedding-001"),
        embed_dim=int(_get("EMBED_DIM", "768")),
        dataform_repo=_get("DATAFORM_REPO", "fernhill-pipeline"),
        dataform_workspace=_get("DATAFORM_WORKSPACE", "main"),
        initial_pct=int(_get("INITIAL_PCT", "10")),
        default_step_days=int(_get("DEFAULT_STEP_DAYS", "30")),
        defects=_get("DEFECTS", "on").lower() in ("on", "true", "1", "yes"),
        drift_at_pct=int(_get("DRIFT_AT_PCT", "55")),
        delist_at_pct=int(_get("DELIST_AT_PCT", "50")),
        enrich_max_per_run=int(_get("ENRICH_MAX_PER_RUN", "200")),
        enrich_batch_size=int(_get("ENRICH_BATCH_SIZE", "20")),
        embed_max_per_run=int(_get("EMBED_MAX_PER_RUN", "500")),
        gemini_min_seconds_between_calls=float(_get("GEMINI_MIN_SECONDS_BETWEEN_CALLS", "7")),
        chatbot_service=_get("CHATBOT_SERVICE", "fernhill-chatbot"),
        max_questions_per_session=int(_get("MAX_QUESTIONS_PER_SESSION", "20")),
        max_bytes_per_query=int(_get("MAX_BYTES_PER_QUERY", str(200 * 1024 * 1024))),
        rls_demo_user=os.environ.get("RLS_DEMO_USER", "").split("#", 1)[0].strip(),
        orphan_threshold=_get("ORPHAN_THRESHOLD", "0.005"),
    )


def secret(name: str) -> str:
    """Read a secret from the environment (.env locally, Secret Manager on Cloud Run)."""
    settings()  # make sure .env is loaded
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing secret {name}. Put it in .env (local) or Secret Manager (Cloud Run).")
    return value
