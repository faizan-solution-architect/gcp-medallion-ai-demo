"""AI enrichment: label reviews with sentiment, themes and a defect flag.

    python -m ai.enrich_reviews

Design (the parts a client should notice):
* Idempotent: only reviews whose CURRENT text version (review_lsn) has no label
  for the current PROMPT_VERSION are sent. Re-running sends nothing.
* Versioned prompt: prompts/review_v1.md. Change the prompt -> bump PROMPT_VERSION
  -> the next run relabels everything under the new version; old labels stay.
* Structured output: Gemini must return JSON matching a schema, and every item is
  validated again with Pydantic. Anything invalid goes to ai.enrichment_errors.
* Free tier: small batches, a minimum gap between calls, retries on 429.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from google.cloud import bigquery
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from ai import gemini
from common.config import settings

PROMPT_VERSION = "review_v1"
PROMPT = (Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md").read_text()


class Sentiment(str, Enum):
    positive = "positive"
    neutral = "neutral"
    negative = "negative"


class Theme(str, Enum):
    quality = "quality"
    sizing = "sizing"
    delivery = "delivery"
    price = "price"
    comfort = "comfort"
    style = "style"
    customer_service = "customer_service"
    other = "other"


# Schema sent to Gemini (simple types only).
class LabelOut(BaseModel):
    review_id: int
    sentiment: Sentiment
    sentiment_score: float
    themes: list[Theme]
    defect_flag: bool
    language: str
    summary: str


class BatchOut(BaseModel):
    items: list[LabelOut]


# Stricter checks applied after the response arrives.
class LabelChecked(LabelOut):
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    themes: list[Theme] = Field(min_length=1, max_length=3)
    summary: str = Field(max_length=300)


def _pending(bq: bigquery.Client, limit: int) -> list[dict]:
    p = settings().project_id
    sql = f"""
        SELECT r.review_id, r._lsn AS review_lsn, r.review_text
        FROM `{p}.silver.reviews` AS r
        LEFT JOIN `{p}.ai.review_enrichment` AS e
          ON e.review_id = r.review_id
         AND e.review_lsn = r._lsn
         AND e.prompt_version = @pv
        WHERE e.review_id IS NULL
          AND NOT r._is_deleted
        ORDER BY r.created_at DESC
        LIMIT @lim"""
    cfg = bigquery.QueryJobConfig(query_parameters=[
        bigquery.ScalarQueryParameter("pv", "STRING", PROMPT_VERSION),
        bigquery.ScalarQueryParameter("lim", "INT64", limit),
    ])
    return [dict(r) for r in bq.query(sql, job_config=cfg).result()]


def _label(batch: list[dict]) -> tuple[list[dict], dict | None]:
    s = settings()
    payload = json.dumps([{"review_id": r["review_id"], "text": r["review_text"]} for r in batch])
    resp = gemini.with_retry(
        gemini.client().models.generate_content,
        model=s.gemini_model,
        contents=f"<reviews>\n{payload}\n</reviews>",
        config=types.GenerateContentConfig(
            system_instruction=PROMPT,
            temperature=0,
            response_mime_type="application/json",
            response_schema=BatchOut,
        ),
    )
    raw = resp.text or ""
    lsn = {r["review_id"]: r["review_lsn"] for r in batch}
    now = datetime.now(timezone.utc).isoformat()
    try:
        items = json.loads(raw)["items"]
        rows = []
        for item in items:
            checked = LabelChecked.model_validate(item)
            if checked.review_id not in lsn:
                continue  # the model invented an id: ignore it
            rows.append({
                "review_id": checked.review_id,
                "review_lsn": lsn[checked.review_id],
                "prompt_version": PROMPT_VERSION,
                "model": s.gemini_model,
                "sentiment": checked.sentiment.value,
                "sentiment_score": checked.sentiment_score,
                "themes": [t.value for t in checked.themes],
                "defect_flag": checked.defect_flag,
                "language": checked.language,
                "summary": checked.summary,
                "enriched_at": now,
            })
        return rows, None
    except (ValueError, KeyError, ValidationError) as exc:
        return [], {
            "review_ids": list(lsn),
            "prompt_version": PROMPT_VERSION,
            "model": s.gemini_model,
            "error": str(exc)[:2000],
            "raw_response": raw[:10000],
            "failed_at": now,
        }


def _load(bq: bigquery.Client, table: str, rows: list[dict]) -> None:
    if rows:
        bq.load_table_from_json(
            rows, table,
            job_config=bigquery.LoadJobConfig(write_disposition="WRITE_APPEND"),
        ).result()


def main() -> None:
    s = settings()
    bq = bigquery.Client(project=s.project_id, location=s.bq_location)
    todo = _pending(bq, s.enrich_max_per_run)
    print(f"AI enrichment: {len(todo)} review(s) to label with {s.gemini_model} ({PROMPT_VERSION})")
    labelled, errors = [], []
    for i in range(0, len(todo), s.enrich_batch_size):
        batch = todo[i:i + s.enrich_batch_size]
        n = i // s.enrich_batch_size + 1
        try:
            rows, err = _label(batch)
        except gemini.DailyQuotaExceeded as exc:
            print(f"  {exc} Stopping here; the rest is labelled on a later run.")
            break
        except Exception as exc:  # any other API problem: log it and keep going
            rows, err = [], {"review_ids": [r["review_id"] for r in batch], "prompt_version": PROMPT_VERSION,
                             "model": s.gemini_model, "error": str(exc)[:2000], "raw_response": "",
                             "failed_at": datetime.now(timezone.utc).isoformat()}
        labelled += rows
        if err:
            errors.append(err)
        print(f"  batch {n}: {len(rows)}/{len(batch)} labelled" + (" (error logged)" if err else ""))
    # Load jobs are free; streaming inserts are not.
    _load(bq, f"{s.project_id}.ai.review_enrichment", labelled)
    _load(bq, f"{s.project_id}.ai.enrichment_errors", errors)
    print(f"AI enrichment done: {len(labelled)} labelled, {len(errors)} failed batch(es).")


if __name__ == "__main__":
    main()
