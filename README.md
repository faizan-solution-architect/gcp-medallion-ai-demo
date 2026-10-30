# GCP Medallion + AI Reference Platform

A complete, production-style data platform on Google Cloud that runs at **$0/month**
inside the free tier: CDC ingestion, a medallion lakehouse in BigQuery built with
Dataform, data contracts and quality gates, an AI enrichment step, and a governed
text-to-SQL chatbot. It can be wiped and rebuilt from zero in minutes.

```
public dataset ──► extractor ──► Cloud Storage ──► BRONZE ──► SILVER ──► GOLD ──► SEMANTIC ──► chatbot / dashboard
 (thelook)        (snapshot +     landing/          raw,      CDC merge,  star     authorized
                   CDC batches)                     append    SCD2, DQ    schema   views only
                                                              │
                                                              └─► AI step (Gemini): review sentiment, themes, embeddings
```

## What this demonstrates

| Capability | Where |
| --- | --- |
| Initial snapshot + CDC (insert/update/delete, out-of-order, duplicates) | `extractor/`, `dataform/definitions/silver/*.sqlx` |
| Full-load snapshot comparison with delist detection and a circuit breaker | `silver/products_history.sqlx` |
| SCD Type 2 with GDPR right-to-be-forgotten | `silver/customers_history.sqlx` |
| Idempotent, replayable bronze with manifest reconciliation | `bronze/`, `ops/batch_log.sqlx` |
| Data contracts, schema-drift detection, quarantine | `includes/contracts.js`, `ops/schema_drift.sqlx`, `silver/dq_quarantine.sqlx` |
| Kimball star schema with point-in-time joins, incremental facts | `gold/` |
| Semantic layer for BI and LLMs, authorized views, row-level security | `semantic/`, `chatbot/semantic_model.yaml`, `ops/setup_bq.py` |
| AI enrichment with versioned prompts, structured output, validation | `ai/` |
| Text-to-SQL + review search agent with layered guardrails | `chatbot/` |
| Evaluation set (accuracy + adversarial prompts) | `evals/` |
| One-command manual orchestration, reset to zero, teardown | `ops/run_pipeline.py`, `ops/reset.py`, `scripts/` |

## Quick start

```bash
cp config.env.example config.env   # fill in project, bucket, email
cp .env.example .env               # Gemini key + chatbot passcode
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
gcloud auth login && gcloud auth application-default login
bash scripts/01_bootstrap.sh       # infrastructure, IAM, datasets, Dataform repo
bash scripts/02_secrets.sh         # Secret Manager
python -m ops.run_pipeline init    # first load, end to end
python -m ops.run_pipeline advance # next batch of changes
bash scripts/deploy_chatbot.sh     # chatbot on Cloud Run
```

Start over: `python -m ops.reset --yes` then `python -m ops.run_pipeline init`.

## Cost guardrails

Everything runs in `us-central1` within Free Tier limits: BigQuery daily query
quota, Cloud Run max 1 instance and scale-to-zero, lifecycle rules on every
bucket, Artifact Registry cleanup, and Gemini called from a project with no
billing. Nothing is scheduled. See `docs/adr/`.

## Evaluation

`python -m evals.run_evals` → 15 numeric questions + 5 adversarial prompts.
Score: _fill in after your first run_.

## Data

Source: the public `bigquery-public-data.thelook_ecommerce` dataset (synthetic
e-commerce data). Reviews, address changes, deletions and price changes are
generated deterministically by the extractor. No real customer data is used.
