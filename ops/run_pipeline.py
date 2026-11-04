"""The ONE command that runs the platform. Nothing is scheduled: you run this.

    python -m ops.run_pipeline init                 # from zero: snapshot + full DAG + AI
    python -m ops.run_pipeline advance              # next batch of changes, end to end
    python -m ops.run_pipeline advance --steps 3    # three batches, then the DAG once
    python -m ops.run_pipeline dag                  # re-run the DAG only (no new data)
    python -m ops.run_pipeline ai                   # run only the AI step
    python -m ops.run_pipeline status               # clock + batch log + DQ scorecard

Stages:
    1. extractor           -> new files in the landing bucket
    2. Dataform stage 1    -> tags: sources, bronze, silver
    3. AI step (Python)    -> ai.review_enrichment, ai.review_embeddings
    4. Dataform stage 2    -> tags: gold, semantic, ops, assertions
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

from google.cloud import bigquery

from common.config import ROOT, settings

STAGE_1 = ["sources", "bronze", "silver"]
STAGE_2 = ["gold", "semantic", "ops", "assertions"]


def _dag(tags: list[str], engine: str, full_refresh: bool) -> None:
    if engine == "api":
        from ops import dataform_runner
        dataform_runner.ensure_repository()
        dataform_runner.run(tags, full_refresh=full_refresh)
    else:
        # Local fallback: the Dataform CLI runs the same code from your laptop.
        s = settings()
        cmd = ["dataform", "run", str(ROOT / "dataform")]
        for t in tags:
            cmd += ["--tags", t]
        cmd += ["--vars=" + ",".join(f"{k}={v}" for k, v in s.dataform_vars().items())]
        if full_refresh:
            cmd.append("--full-refresh")
        print("$", " ".join(cmd))
        subprocess.run(cmd, check=True)


def _ai() -> None:
    """AI enrichment + embeddings. Failures here are reported but never stop the pipeline:
    gold and the chatbot work without fresh labels, and the next run catches up."""
    from ai import embed_reviews, enrich_reviews
    for name, job in (("AI enrichment", enrich_reviews.main), ("Embeddings", embed_reviews.main)):
        try:
            job()
        except Exception as exc:
            print(f"  WARNING: {name} did not finish ({str(exc)[:200]}). Continuing without it.")


def _extract(args: list[str]) -> None:
    subprocess.run([sys.executable, "-m", "extractor", *args], check=True, cwd=ROOT)


def full_run(args, extract_args: list[str] | None) -> None:
    started = time.time()
    if extract_args:
        _extract(extract_args)
    _dag(STAGE_1, args.engine, args.full_refresh)
    if not args.skip_ai:
        _ai()
    _dag(STAGE_2, args.engine, args.full_refresh)
    print(f"\nPipeline finished in {time.time() - started:.0f}s.")
    status(args)


def status(_args) -> None:
    s = settings()
    subprocess.run([sys.executable, "-m", "extractor", "status"], cwd=ROOT)
    bq = bigquery.Client(project=s.project_id, location=s.bq_location)
    try:
        print("\nLatest batches (ops.batch_log):")
        for r in bq.query(f"""
            SELECT batch_id, entity, load_pattern, manifest_rows, bronze_rows, quarantined_rows, reconciled
            FROM `{s.project_id}.ops.batch_log`
            WHERE batch_id = (SELECT MAX(batch_id) FROM `{s.project_id}.ops.batch_log`)
            ORDER BY entity""").result():
            print(f"  {r.batch_id} {r.entity:<12} {r.load_pattern:<8} manifest={r.manifest_rows:>7,} "
                  f"bronze={r.bronze_rows:>7,} quarantined={r.quarantined_rows:>5,} "
                  f"{'OK' if r.reconciled else 'MISMATCH'}")
        print("\nData-quality scorecard (latest run):")
        for r in bq.query(f"""
            SELECT check_name, problem_rows, status
            FROM `{s.project_id}.ops.dq_scorecard`
            WHERE run_at = (SELECT MAX(run_at) FROM `{s.project_id}.ops.dq_scorecard`)
            ORDER BY check_name""").result():
            print(f"  {r.status:<5} {r.check_name:<32} {r.problem_rows}")
    except Exception as exc:  # tables do not exist before the first run
        print(f"  (no pipeline output yet: {str(exc)[:120]})")


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m ops.run_pipeline")
    p.add_argument("--engine", choices=["api", "cli"], default="api",
                   help="api = Dataform in GCP (default), cli = Dataform CLI on this machine")
    p.add_argument("--skip-ai", action="store_true")
    p.add_argument("--full-refresh", action="store_true", help="rebuild incremental tables from scratch")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    a = sub.add_parser("advance")
    a.add_argument("--days", type=int)
    a.add_argument("--steps", type=int, default=1)
    d = sub.add_parser("dag")
    d.add_argument("--stage", choices=["1", "2", "all"], default="all")
    sub.add_parser("ai")
    sub.add_parser("status")
    args = p.parse_args()

    if args.cmd == "init":
        full_run(args, ["init"])
    elif args.cmd == "advance":
        extra = ["advance", "--steps", str(args.steps)] + (["--days", str(args.days)] if args.days else [])
        full_run(args, extra)
    elif args.cmd == "dag":
        if args.stage in ("1", "all"):
            _dag(STAGE_1, args.engine, args.full_refresh)
        if args.stage in ("2", "all"):
            _dag(STAGE_2, args.engine, args.full_refresh)
    elif args.cmd == "ai":
        _ai()
    elif args.cmd == "status":
        status(args)


if __name__ == "__main__":
    main()
