"""Back to zero, so you can show a client the whole thing starting from nothing.

    python -m ops.reset            # asks for confirmation
    python -m ops.reset --yes
    python -m ops.reset --yes --keep-ai   # keep AI labels + embeddings (saves free-tier quota)

What it deletes:  every file under landing/ and state/ in the bucket, and every
BigQuery dataset of the project (bronze, silver, gold, semantic, ai, ops,
dq_assertions). Then it re-creates the empty datasets, Python-owned tables and
permissions (ops.setup_bq), so `python -m ops.run_pipeline init` works right away.

What it keeps:    the bucket itself, service accounts, IAM, secrets, the Dataform
repository and the deployed chatbot. (scripts/99_teardown.sh removes those.)
"""
from __future__ import annotations

import argparse

from google.cloud import bigquery, storage

from common.config import settings
from ops import setup_bq


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--yes", action="store_true")
    p.add_argument("--keep-ai", action="store_true",
                   help="keep the ai dataset: the same reviews come back after init, so they are not re-sent to Gemini")
    args = p.parse_args()
    s = settings()
    if not args.yes:
        answer = input(f"Delete ALL data in project {s.project_id} and bucket {s.bucket}? Type 'reset': ")
        if answer.strip() != "reset":
            raise SystemExit("Cancelled.")

    bucket = storage.Client(project=s.project_id).bucket(s.bucket)
    deleted = 0
    for prefix in ("landing/", "state/"):
        for blob in bucket.list_blobs(prefix=prefix):
            blob.delete()
            deleted += 1
    print(f"Deleted {deleted} files from gs://{s.bucket}")

    bq = bigquery.Client(project=s.project_id, location=s.bq_location)
    for name in setup_bq.DATASETS:
        if args.keep_ai and name == "ai":
            print("Kept dataset ai (labels and embeddings are reused after init)")
            continue
        bq.delete_dataset(f"{s.project_id}.{name}", delete_contents=True, not_found_ok=True)
        print(f"Deleted dataset {name}")

    print("\nRe-creating empty datasets and permissions ...")
    setup_bq.main()
    print("\nReset complete. Start again with:  python -m ops.run_pipeline init")


if __name__ == "__main__":
    main()
