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

BATCH = 100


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
    out = []
    now = datetime.now(timezone.utc).isoformat()
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        vectors = embed([r.review_text for r in chunk], "RETRIEVAL_DOCUMENT")
        for r, v in zip(chunk, vectors):
            out.append({"review_id": r.review_id, "review_lsn": r.review_lsn, "model": s.embed_model,
                        "dims": len(v), "embedding": v, "embedded_at": now})
        print(f"  {min(i + BATCH, len(rows))}/{len(rows)}")
    if out:
        bq.load_table_from_json(out, f"{p}.ai.review_embeddings",
                                job_config=bigquery.LoadJobConfig(write_disposition="WRITE_APPEND")).result()
    print(f"Embeddings done: {len(out)} stored.")


if __name__ == "__main__":
    main()
