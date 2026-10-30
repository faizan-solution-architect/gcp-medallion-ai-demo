"""SQL guardrails: every query the AI writes passes through check_sql() first.

Layers of defence (each one alone would stop most attacks; together they make
the bot safe to put in front of a client):

1. check_sql()  - parse the SQL; allow exactly one SELECT; allow only views in
                  the `semantic` dataset; add a LIMIT.
2. dry run      - BigQuery estimates bytes; refuse queries over the cap (bq.py).
3. max bytes    - the real query runs with maximum_bytes_billed (bq.py).
4. IAM          - the chatbot's service account can read ONLY `semantic`.
                  Even a query that slipped past 1-3 would get "Access Denied".
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
    exp.Alter, exp.Command, exp.TruncateTable,
)


class GuardrailError(ValueError):
    """Raised when a query is not allowed. The message is shown to the AI so it can fix the query."""


def check_sql(sql: str, *, allowed_views: set[str], project: str | None = None,
              dataset: str = "semantic", default_limit: int = 1000) -> str:
    """Return a safe version of `sql` or raise GuardrailError."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise GuardrailError("Empty query.")
    try:
        statements = [s for s in sqlglot.parse(text, read="bigquery") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise GuardrailError(f"Could not parse the SQL: {str(exc)[:300]}") from exc
    if len(statements) != 1:
        raise GuardrailError("Send exactly one SELECT statement.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise GuardrailError("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise GuardrailError("Only read-only SELECT queries are allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    allowed = {v.lower() for v in allowed_views}
    for table in tree.find_all(exp.Table):
        name = (table.name or "").lower()
        db = (table.db or "").lower()
        catalog = (table.catalog or "")
        if not db and name in cte_names:
            continue  # a CTE defined in this query
        if "*" in name or "information_schema" in f"{db}.{name}":
            raise GuardrailError("Wildcard tables and INFORMATION_SCHEMA are not allowed.")
        if db != dataset:
            raise GuardrailError(
                f"Table '{table.sql(dialect='bigquery')}' is not allowed. "
                f"Use only {dataset}.<view> with one of: {', '.join(sorted(allowed))}."
            )
        if catalog and project and catalog != project:
            raise GuardrailError("Queries may only use this project's data.")
        if name not in allowed:
            raise GuardrailError(f"Unknown view '{dataset}.{name}'. Available: {', '.join(sorted(allowed))}.")

    if isinstance(tree, exp.Select):
        if not tree.args.get("limit"):
            tree = tree.limit(default_limit)
        return tree.sql(dialect="bigquery")
    # UNION / INTERSECT / EXCEPT: wrap to apply the limit safely.
    return f"SELECT * FROM ({tree.sql(dialect='bigquery')}) LIMIT {default_limit}"
