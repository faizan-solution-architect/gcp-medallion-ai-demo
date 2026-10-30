# ADR 002: Dataform for transformations

**Decision.** All SQL transformations run in Dataform, inside BigQuery.

**Why.** It is native to BigQuery, has no charge of its own, gives a real
dependency graph (DAG), tags, incremental tables and assertions, and its
SQLX/JavaScript model maps one-to-one to dbt concepts (ref, incremental,
tests), so the design transfers to dbt projects.

**Consequences.** Orchestration is a single Python command that syncs the code
to a Dataform workspace and triggers runs by tag. Nothing is scheduled.
