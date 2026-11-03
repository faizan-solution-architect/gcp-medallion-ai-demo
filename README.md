# GCP Medallion + AI Data Platform

**A production-pattern data platform on Google Cloud: change data capture into a BigQuery medallion lakehouse, a governed semantic layer, AI enrichment, and a guarded analytics chatbot. Rebuildable from zero in minutes, running at $0/month on the free tier.**

[![ci](https://github.com/faizan-solution-architect/gcp-medallion-ai-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/faizan-solution-architect/gcp-medallion-ai-demo/actions/workflows/ci.yml)
![BigQuery](https://img.shields.io/badge/BigQuery-warehouse-4285F4)
![Dataform](https://img.shields.io/badge/Dataform-SQLX%20DAG-4285F4)
![Gemini](https://img.shields.io/badge/Gemini-enrichment%20%2B%20RAG-8E75B2)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![Cost](https://img.shields.io/badge/run%20cost-%240%2Fmonth-2EA44F)

<!-- Add these links once available:
**[▶ 4-minute demo video](#)** · **[Live chatbot](#)** · **[Dashboard](#)**
-->

---

## The problem this solves

Most analytics stacks fail in the same places: source changes are lost or double-counted, history is overwritten, bad records leak into reports, every team defines "revenue" differently, and AI assistants are given raw tables they can't safely use.

This platform shows the patterns that fix each of those, end to end, on one small and fully reproducible GCP project:

- **Correct ingestion:** an initial snapshot followed by CDC (inserts, updates, deletes), robust to duplicates and out-of-order events, reconciled against batch manifests.
- **Trustworthy history:** SCD Type 2 dimensions with point-in-time joins, so last year's numbers never change because a price changed today.
- **Quality you can prove:** data contracts, quarantine with reasons, schema-drift detection and assertions that stop bad data before it reaches a dashboard.
- **One definition per metric:** a semantic layer that BI tools and AI read in the same way.
- **AI that's safe to deploy:** structured, validated enrichment and a chatbot whose security is enforced by IAM, not by the model behaving.

## Architecture

```mermaid
flowchart LR
    SRC[("thelook_ecommerce<br/>public dataset")] -->|"snapshot + CDC"| EXT["Extractor<br/>(Python)"]
    EXT --> GCS[("Cloud Storage<br/>landing zone")]

    subgraph BQ["BigQuery · orchestrated by Dataform (SQLX DAG)"]
        BRZ["Bronze<br/>raw · append-only"] --> SLV["Silver<br/>CDC merge · SCD2 · quarantine"]
        SLV --> GLD["Gold<br/>star schema"]
        GLD --> SEM["Semantic<br/>authorized views"]
    end

    GCS -->|"external tables"| BRZ
    SLV -->|"new reviews"| AI["Gemini<br/>labels + embeddings"]
    AI -->|"ai dataset"| GLD
    SEM --> BOT["Chatbot<br/>Cloud Run · text-to-SQL + RAG"]
    SEM --> DASH["Looker Studio<br/>dashboard"]
```

| Layer | Responsibility | Key techniques |
| --- | --- | --- |
| **Bronze** | Exact, replayable copy of every record received | External tables over GCS, append-only, idempotent batch watermarks, manifest reconciliation |
| **Silver** | Clean, current and historical entities | Typed staging, rule-based quarantine, LSN-ordered dedupe, conditional `MERGE`, soft deletes, SCD2, GDPR erasure |
| **Gold** | Analytical model | Kimball star schema, surrogate keys, point-in-time joins, unknown members, incremental facts, aggregates |
| **Semantic** | The only interface for consumers and AI | Business-named views, column descriptions, metric definitions, authorized dataset, optional row-level security |

## Capabilities and where to find them

| Area | What's implemented | Code |
| --- | --- | --- |
| Ingestion | Snapshot + CDC replay, deliberate defect injection, batch manifests | [`extractor/`](extractor/) |
| CDC apply | Newest-LSN-wins `MERGE`, duplicates and stale events ignored, soft deletes | [`silver/orders.sqlx`](dataform/definitions/silver/orders.sqlx) |
| History | SCD2 from CDC and from full snapshots, delist detection, snapshot circuit breaker | [`silver/*_history.sqlx`](dataform/definitions/silver/) |
| Quality | Data contracts, quarantine, schema drift, reconciliation, 20 assertions | [`includes/contracts.js`](dataform/includes/contracts.js), [`assertions/`](dataform/definitions/assertions/) |
| Modelling | 3 facts, 3 SCD-aware dimensions, 2 aggregates | [`gold/`](dataform/definitions/gold/) |
| Semantic layer | 7 governed views + an LLM-readable semantic model | [`semantic/`](dataform/definitions/semantic/), [`semantic_model.yaml`](chatbot/semantic_model.yaml) |
| AI enrichment | Versioned prompts, JSON-schema output, Pydantic validation, idempotent loads | [`ai/`](ai/) |
| RAG | Review embeddings and cosine-distance retrieval in BigQuery | [`ai/embed_reviews.py`](ai/embed_reviews.py), [`chatbot/agent.py`](chatbot/agent.py) |
| Chatbot | Tool-using agent, layered SQL guardrails, visible SQL, charts, logging | [`chatbot/`](chatbot/) |
| Evaluation | 15 golden questions + 5 adversarial prompts with a scored runner | [`evals/`](evals/) |
| Operations | One-command runs, reset to zero, full teardown, health tables | [`ops/`](ops/), [`scripts/`](scripts/) |

## Data model

```mermaid
erDiagram
    DIM_CUSTOMER ||--o{ FACT_ORDER_LINE : customer_sk
    DIM_PRODUCT  ||--o{ FACT_ORDER_LINE : product_sk
    DIM_DATE     ||--o{ FACT_ORDER_LINE : order_date
    DIM_CUSTOMER ||--o{ FACT_ORDER_FULFILMENT : customer_sk
    DIM_CUSTOMER ||--o{ FACT_REVIEW : customer_sk
    DIM_PRODUCT  ||--o{ FACT_REVIEW : product_sk

    FACT_ORDER_LINE {
        int order_item_id PK
        date order_date
        int customer_sk FK
        int product_sk FK
        numeric net_revenue
        numeric gross_margin
    }
    DIM_CUSTOMER {
        int customer_sk PK
        int customer_id
        string country
        timestamp valid_from
        timestamp valid_to
    }
    DIM_PRODUCT {
        int product_sk PK
        int product_id
        string category
        numeric retail_price
        timestamp valid_from
        timestamp valid_to
    }
    FACT_REVIEW {
        int review_id PK
        int rating
        string sentiment
        string themes
    }
```

Grain, keys and measures for every table are documented in the SQLX `columns` blocks and pushed to BigQuery as column descriptions.

## How a run works

Nothing is scheduled. One command runs the full pipeline:

```bash
python -m ops.run_pipeline init      # first load: snapshot of the oldest 10% of history
python -m ops.run_pipeline advance   # next 30 days of changes, end to end
```

1. **Extract:** a batch of snapshot or CDC files lands in Cloud Storage with a manifest.
2. **Dataform stage 1:** `sources → bronze → silver`.
3. **AI step:** new or edited reviews are labelled and embedded.
4. **Dataform stage 2:** `gold → semantic → ops → assertions`.

Every step is idempotent, so a failed run is recovered by rerunning the step that failed.

## The chatbot

The assistant answers numeric questions with SQL over the semantic views and "why" questions with retrieval over review embeddings. Every answer shows its SQL and data.

Security is layered so that it never depends on the model behaving:

| Layer | Protection |
| --- | --- |
| SQL parser (`sqlglot`) | One `SELECT` only; semantic views only; automatic `LIMIT` |
| BigQuery dry run | Refuses queries above a byte budget before they run |
| `maximum_bytes_billed` | Hard cap on every executed query |
| IAM | The chatbot's service account can read only the `semantic` dataset |

**Evaluation:** `python -m evals.run_evals` scores 15 golden questions and 5 adversarial prompts.
<!-- Replace with your result, e.g.: Accuracy 14/15 (93%) · Adversarial 5/5 refused -->
Latest score: _to be published after the first full evaluation run._

## Design decisions

Each choice is recorded as a short Architecture Decision Record in [`docs/adr/`](docs/adr/):

| ADR | Decision |
| --- | --- |
| [001](docs/adr/001-snapshot-plus-cdc.md) | Snapshot + CDC for transactions; full snapshots for reference data |
| [002](docs/adr/002-dataform.md) | Dataform for transformations (maps one-to-one to dbt concepts) |
| [003](docs/adr/003-authorized-views.md) | Consumers and AI see only the semantic layer, enforced by IAM |
| [004](docs/adr/004-gemini-free-tier.md) | Gemini API free tier from an unbilled project instead of Vertex AI |
| [005](docs/adr/005-schema-drift.md) | Schema drift is logged as a warning, not a failure |

## Getting started

**Prerequisites:** a GCP project with billing (free trial is fine), a Gemini API key from Google AI Studio in a separate project **with no billing**, `gcloud`, Python 3.12, Node.js and the Dataform CLI.

```bash
git clone https://github.com/faizan-solution-architect/gcp-medallion-ai-demo.git
cd gcp-medallion-ai-demo
cp config.env.example config.env        # project id, bucket, email
cp .env.example .env                    # Gemini key, chatbot passcode
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                               # offline tests

gcloud auth login && gcloud auth application-default login
bash scripts/01_bootstrap.sh            # APIs, bucket, IAM, datasets, Dataform repository
bash scripts/02_secrets.sh              # Secret Manager
python -m ops.run_pipeline init         # first load, end to end
bash scripts/deploy_chatbot.sh          # chatbot on Cloud Run
```

| Command | Purpose |
| --- | --- |
| `python -m ops.run_pipeline advance` | Deliver and process the next batch of changes |
| `python -m ops.run_pipeline status` | Replay clock, batch reconciliation, data-quality scorecard |
| `python -m ops.reset --yes` | Delete all data and recreate empty datasets (infrastructure kept) |
| `bash scripts/99_teardown.sh` | Remove everything the project created |

## Cost model

Designed to run at **$0/month** after the trial, with hard limits rather than alerts alone:

- **Nothing scheduled:** compute only runs when you trigger it.
- **BigQuery on-demand** within the free 1 TiB/month of queries and 10 GiB of storage, with a project-level daily query quota.
- **Cloud Run** scales to zero, capped at one instance.
- **Lifecycle rules** on every bucket and an Artifact Registry cleanup policy.
- **Gemini** called from a project with no billing account, so it can't create charges.
- Everything runs in `us-central1`, where Cloud Storage's free tier applies.

## Repository structure

```
├── extractor/        Source replay: snapshot + CDC batches with manifests
├── dataform/         SQLX: sources, bronze, silver, gold, semantic, ops, assertions
├── ai/               Gemini enrichment and embeddings, versioned prompts
├── chatbot/          Streamlit agent, SQL guardrails, semantic model, Dockerfile
├── evals/            Golden questions and scorer
├── ops/              Pipeline runner, Dataform API client, reset, BigQuery setup
├── scripts/          Bootstrap, secrets, deploy, teardown
├── tests/            Offline unit and contract tests
└── docs/adr/         Architecture decision records
```

## Data

Source data is Google's public `bigquery-public-data.thelook_ecommerce` dataset (synthetic e-commerce data). Reviews, address changes, account deletions, price changes and data defects are generated deterministically by the extractor. No real customer data is used anywhere.

## Roadmap

- [ ] Retrieval evaluation set for the review search (RAG)
- [ ] Terraform for infrastructure
- [ ] Looker Studio dashboard template
- [ ] dbt version of the transformation layer

---

**Built by Faizan Zulfiqar**, Senior Data Engineer. Available for data platform, analytics engineering and AI-on-data projects.