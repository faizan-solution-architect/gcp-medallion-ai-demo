"""Embeddings for review search (the chatbot's "why" questions).

    python -m ai.embed_reviews

Each review's current text is turned into a vector and stored in
ai.review_embeddings. The chatbot embeds the user's question the same way and
finds the closest reviews with COSINE_DISTANCE in BigQuery (no vector database
needed at this size; the query costs only bytes scanned, inside the free tier).
"""
from __future__ import annotations

from datetime import datetime, timezone

from google.cloud import bigquery
from google.genai import types

from ai import gemini
from common.config import settings

BATCH = 50   # the free tier counts each text in a batch toward the per-minute limit


def embed(texts: list[str], task: str) -> list[list[float]]:
    s = settings()
    resp = gemini.with_retry(
        gemini.client().models.embed_content,
        model=s.embed_model,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task, output_dimensionality=s.embed_dim),
    )
    return [list(e.values) for e in resp.embeddings]


def main() -> None:
    s = settings()
    p = s.project_id
    bq = bigquery.Client(project=p, location=s.bq_location)
    rows = list(bq.query(f"""
        SELECT r.review_id, r._lsn AS review_lsn, r.review_text
        FROM `{p}.silver.reviews` AS r
        LEFT JOIN `{p}.ai.review_embeddings` AS e
          ON e.review_id = r.review_id AND e.review_lsn = r._lsn AND e.model = @m
        WHERE e.review_id IS NULL AND NOT r._is_deleted
        ORDER BY r.created_at DESC
        LIMIT @lim""", job_config=bigquery.QueryJobConfig(query_parameters=[
        bigquery.ScalarQueryParameter("m", "STRING", s.embed_model),
        bigquery.ScalarQueryParameter("lim", "INT64", s.embed_max_per_run),
    ])).result())
    print(f"Embeddings: {len(rows)} review(s) to embed with {s.embed_model}")
    now = datetime.now(timezone.utc).isoformat()
    stored = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        try:
            vectors = embed([r.review_text for r in chunk], "RETRIEVAL_DOCUMENT")
        except gemini.DailyQuotaExceeded as exc:
            print(f"  {exc} Stopping here; {stored} stored, the rest is embedded on a later run.")
            break
        except Exception as exc:
            print(f"  Embedding failed ({str(exc)[:200]}). Stopping here; {stored} stored.")
            break
        out = [{"review_id": r.review_id, "review_lsn": r.review_lsn, "model": s.embed_model,
                "dims": len(v), "embedding": v, "embedded_at": now}
               for r, v in zip(chunk, vectors)]
        # Save after every batch, so a rate-limit failure never loses finished work.
        bq.load_table_from_json(out, f"{p}.ai.review_embeddings",
                                job_config=bigquery.LoadJobConfig(write_disposition="WRITE_APPEND")).result()
        stored += len(out)
        print(f"  {stored}/{len(rows)} stored")
    print(f"Embeddings done: {stored} stored.")


if __name__ == "__main__":
    main()
