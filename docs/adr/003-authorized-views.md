# ADR 003: Consumers (and AI) only see the semantic layer

**Decision.** The chatbot's service account can read only the `semantic`
dataset. The `semantic` dataset is authorized on `gold` and `ai`, so its views
work without giving anyone else access to those datasets.

**Why.** Prompt injection cannot be fully prevented inside a model. Security
therefore lives in IAM: even if the model were tricked into writing a query
against raw data, BigQuery itself would refuse it. SQL guardrails, byte caps
and the semantic model reduce the chance; IAM removes the impact.
