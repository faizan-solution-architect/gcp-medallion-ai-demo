"""BigQuery access for the chatbot: dry run, capped execution, chat logging."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
from google.cloud import bigquery

import settings

_client: bigquery.Client | None = None


def client() -> bigquery.Client:
    global _client
    if _client is None:
        _client = bigquery.Client(project=settings.PROJECT_ID, location=settings.BQ_LOCATION)
    return _client


class QueryTooBig(ValueError):
    pass


@dataclass
class QueryResult:
    sql: str
    df: pd.DataFrame = field(default_factory=pd.DataFrame)
    bytes_processed: int = 0
    error: str | None = None


def run_select(sql: str, params: list | None = None, timeout: int = 30) -> QueryResult:
    """Dry-run first (free), refuse if too big, then run with a hard byte cap."""
    params = params or []
    dry = client().query(sql, job_config=bigquery.QueryJobConfig(
        dry_run=True, use_query_cache=False, query_parameters=params))
    estimate = dry.total_bytes_processed or 0
    if estimate > settings.MAX_BYTES:
        raise QueryTooBig(
            f"This query would scan {estimate / 1e6:.0f} MB, over the {settings.MAX_BYTES / 1e6:.0f} MB limit. "
            "Use the pre-aggregated daily_sales view or add filters."
        )
    job = client().query(sql, job_config=bigquery.QueryJobConfig(
        maximum_bytes_billed=settings.MAX_BYTES,
        query_parameters=params,
        labels={"app": "chatbot"},
    ))
    df = job.result(timeout=timeout).to_dataframe(create_bqstorage_client=False)
    return QueryResult(sql=sql, df=df, bytes_processed=job.total_bytes_processed or 0)


def log_event(**row) -> None:
    """Append one row to ops.chat_log with a DML insert (never blocks the app)."""
    cols = ["session_id", "event", "question", "answer", "sql", "tools",
            "bytes_processed", "latency_ms", "status", "feedback"]
    types = {"sql": "ARRAY", "tools": "ARRAY", "bytes_processed": "INT64", "latency_ms": "INT64"}
    params = []
    for c in cols:
        if types.get(c) == "ARRAY":
            params.append(bigquery.ArrayQueryParameter(c, "STRING", list(row.get(c) or [])))
        else:
            params.append(bigquery.ScalarQueryParameter(c, types.get(c, "STRING"), row.get(c)))
    sql = (f"INSERT INTO `{settings.PROJECT_ID}.ops.chat_log` (logged_at, {', '.join(cols)}) "
           f"VALUES (CURRENT_TIMESTAMP(), {', '.join('@' + c for c in cols)})")
    try:
        client().query(sql, job_config=bigquery.QueryJobConfig(query_parameters=params)).result()
    except Exception as exc:  # logging must never break the chat
        print(f"chat_log insert failed: {exc}")
