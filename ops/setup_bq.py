"""Creates (or repairs) everything inside BigQuery that Dataform does NOT create:

1. The datasets, all in BQ_LOCATION.
2. The tables written by Python (ai.*, ops.chat_log).
3. Dataset-level access for the service accounts.
4. "Authorized dataset": views in `semantic` may read `gold` and `ai`
   even though the chatbot itself has no access to those datasets.
5. Table-level access so the chatbot can append to ops.chat_log and nothing else.

Safe to run as often as you like:  python -m ops.setup_bq
"""
from __future__ import annotations

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from common.config import settings

DATASETS = {
    "bronze": "Raw, append-only copies of every source record.",
    "silver": "Cleaned, typed, deduplicated current state + SCD2 history + quarantine.",
    "gold": "Star schema: dimensions, facts and aggregates.",
    "semantic": "Business-friendly views. The ONLY dataset consumers can read.",
    "ai": "Outputs of the AI step: review enrichment and embeddings.",
    "ops": "Pipeline health: batch log, schema drift, DQ scorecard, chat log.",
    "dq_assertions": "Views created by Dataform assertions.",
}

S = bigquery.SchemaField
TABLES = {
    "ai.review_enrichment": [
        S("review_id", "INT64", "REQUIRED"),
        S("review_lsn", "INT64", "REQUIRED", description="Which version of the review text was labelled."),
        S("prompt_version", "STRING", "REQUIRED"),
        S("model", "STRING"),
        S("sentiment", "STRING"),
        S("sentiment_score", "FLOAT64"),
        S("themes", "STRING", "REPEATED"),
        S("defect_flag", "BOOL"),
        S("language", "STRING"),
        S("summary", "STRING"),
        S("enriched_at", "TIMESTAMP"),
    ],
    "ai.review_embeddings": [
        S("review_id", "INT64", "REQUIRED"),
        S("review_lsn", "INT64", "REQUIRED"),
        S("model", "STRING"),
        S("dims", "INT64"),
        S("embedding", "FLOAT64", "REPEATED"),
        S("embedded_at", "TIMESTAMP"),
    ],
    "ai.enrichment_errors": [
        S("review_ids", "INT64", "REPEATED"),
        S("prompt_version", "STRING"),
        S("model", "STRING"),
        S("error", "STRING"),
        S("raw_response", "STRING"),
        S("failed_at", "TIMESTAMP"),
    ],
    "ops.chat_log": [
        S("logged_at", "TIMESTAMP"),
        S("session_id", "STRING"),
        S("event", "STRING", description="question or feedback"),
        S("question", "STRING"),
        S("answer", "STRING"),
        S("sql", "STRING", "REPEATED"),
        S("tools", "STRING", "REPEATED"),
        S("bytes_processed", "INT64"),
        S("latency_ms", "INT64"),
        S("status", "STRING"),
        S("feedback", "STRING"),
    ],
}


def ensure_datasets(bq: bigquery.Client, project: str, location: str) -> None:
    for name, desc in DATASETS.items():
        ds = bigquery.Dataset(f"{project}.{name}")
        ds.location = location
        ds.description = desc
        bq.create_dataset(ds, exists_ok=True)
        print(f"dataset  {name:<14} ok")


def ensure_tables(bq: bigquery.Client, project: str) -> None:
    for name, schema in TABLES.items():
        table = bigquery.Table(f"{project}.{name}", schema=schema)
        bq.create_table(table, exists_ok=True)
        print(f"table    {name:<24} ok")


def _add_entries(bq: bigquery.Client, dataset_id: str, wanted: list[bigquery.AccessEntry]) -> None:
    ds = bq.get_dataset(dataset_id)
    entries = list(ds.access_entries)
    changed = False
    for entry in wanted:
        if entry not in entries:
            entries.append(entry)
            changed = True
    if changed:
        ds.access_entries = entries
        bq.update_dataset(ds, ["access_entries"])
    print(f"access   {dataset_id.split('.')[-1]:<14} ok")


def ensure_access(bq: bigquery.Client, project: str) -> None:
    s = settings()

    def user(email: str, role: str) -> bigquery.AccessEntry:
        return bigquery.AccessEntry(role=role, entity_type="userByEmail", entity_id=email)

    authorized_semantic = bigquery.AccessEntry(
        role=None,
        entity_type="dataset",
        entity_id={
            "dataset": {"projectId": project, "datasetId": "semantic"},
            "targetTypes": ["VIEWS"],
        },
    )
    # The runner reads silver (to find reviews for the AI step) and writes ai.
    _add_entries(bq, f"{project}.silver", [user(s.runner_sa, "READER")])
    _add_entries(bq, f"{project}.ai", [user(s.runner_sa, "WRITER"), authorized_semantic])
    # Dataform owns gold so it can create row access policies (RLS demo).
    _add_entries(bq, f"{project}.gold", [authorized_semantic, user(s.dataform_sa, "OWNER")])
    # The chatbot reads ONLY the semantic dataset. The runner reads it for evals.
    _add_entries(bq, f"{project}.semantic", [user(s.chatbot_sa, "READER"), user(s.runner_sa, "READER")])
    _add_entries(bq, f"{project}.ops", [user(s.runner_sa, "READER")])

    # Table-level: the chatbot may append to ops.chat_log, nothing else in ops.
    table = f"{project}.ops.chat_log"
    policy = bq.get_iam_policy(table)
    member = f"serviceAccount:{s.chatbot_sa}"
    role = "roles/bigquery.dataEditor"
    if not any(b["role"] == role and member in b["members"] for b in policy.bindings):
        policy.bindings.append({"role": role, "members": {member}})
        bq.set_iam_policy(table, policy)
    print("access   ops.chat_log (chatbot can append) ok")


def main() -> None:
    s = settings()
    bq = bigquery.Client(project=s.project_id, location=s.bq_location)
    ensure_datasets(bq, s.project_id, s.bq_location)
    ensure_tables(bq, s.project_id)
    try:
        ensure_access(bq, s.project_id)
    except NotFound as exc:
        raise SystemExit(f"A service account or dataset is missing ({exc}). Run scripts/01_bootstrap.sh first.")
    print("BigQuery setup complete.")


if __name__ == "__main__":
    main()
