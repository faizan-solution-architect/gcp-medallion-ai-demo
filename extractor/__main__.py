"""Extractor CLI.

    python -m extractor init              # initial snapshot (first INITIAL_PCT % of history)
    python -m extractor advance           # next DEFAULT_STEP_DAYS days of changes
    python -m extractor advance --days 7
    python -m extractor status            # where is the replay clock?

Each run writes one batch: one JSONL file per entity plus a manifest, to
gs://<BUCKET>/landing/<entity>/ingest_date=<business date>/batch=<id>.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone

from google.cloud import bigquery, storage

from common.config import settings
from extractor import defects, sql, state

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _iso(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return value


def _clean(d: dict | None) -> dict | None:
    """Drop NULL fields: a missing key means NULL (keeps files small and shows drift clearly)."""
    if d is None:
        return None
    return {k: _iso(v) for k, v in d.items() if v is not None}


def _params(query: str, values: dict) -> list[bigquery.ScalarQueryParameter]:
    used = set(re.findall(r"@(\w+)", query))
    return [bigquery.ScalarQueryParameter(n, "TIMESTAMP", values[n]) for n in sorted(used)]


def _run(bq: bigquery.Client, query: str, values: dict):
    job = bq.query(query, job_config=bigquery.QueryJobConfig(query_parameters=_params(query, values)))
    return job.result()


def _to_events(entity: str, rows) -> list[dict]:
    events = []
    for r in rows:
        ts = r["event_ts"]
        micros = (ts - EPOCH) // timedelta(microseconds=1)
        ev = {
            "op": r["op"],
            "lsn": micros * 10 + int(r["kind"]),
            "source_ts": ts.isoformat(),
            "entity": entity,
            "key": r["key"],
            "schema_version": 1,
        }
        before, after = _clean(r["before"]), _clean(r["after"])
        if before is not None:
            ev["before"] = before
        if after is not None:
            ev["after"] = after
        events.append(ev)
    return events


def write_batch(kind: str, t1: datetime | None, t2: datetime, clock: state.Clock,
                bq: bigquery.Client, bucket: storage.Bucket) -> None:
    s = settings()
    clock.batch_seq += 1
    batch_id = f"b{clock.batch_seq:06d}"
    business_date = t2.date().isoformat()
    values = {
        "t1": t1 or t2,
        "t2": t2,
        "drift_ts": state.Clock.ts(clock.drift_ts),
        "delist_ts": state.Clock.ts(clock.delist_ts),
    }
    manifest_lines = []
    print(f"Batch {batch_id}: {kind} up to {t2:%Y-%m-%d %H:%M} (business date {business_date})")
    for entity in sql.ENTITIES:
        query = sql.snapshot_sql(entity) if kind == "snapshot" else sql.changes_sql(entity)
        events = _to_events(entity, _run(bq, query, values))
        extra: list[str] = []
        if kind == "cdc" and s.defects and entity != "products":
            events, extra = defects.inject(entity, events, clock.batch_seq)
        lines = [json.dumps(e, separators=(",", ":")) for e in events] + extra
        body = ("\n".join(lines) + "\n") if lines else ""
        path = f"landing/{entity}/ingest_date={business_date}/batch={batch_id}.jsonl"
        bucket.blob(path).upload_from_string(body, content_type="application/x-ndjson")
        pattern = "snapshot" if (kind == "snapshot" or entity == "products") else "cdc"
        manifest_lines.append(json.dumps({
            "batch_id": batch_id,
            "entity": entity,
            "load_pattern": pattern,
            "row_count": len(lines),
            "sha256": hashlib.sha256(body.encode()).hexdigest(),
            "sim_from": (t1 or t2).isoformat(),
            "sim_to": t2.isoformat(),
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }))
        print(f"  {entity:<12} {len(lines):>8,} rows -> gs://{s.bucket}/{path}")
    bucket.blob(f"landing/_manifests/ingest_date={business_date}/batch={batch_id}.jsonl") \
        .upload_from_string("\n".join(manifest_lines) + "\n", content_type="application/x-ndjson")
    clock.current_ts = t2.isoformat()
    state.save(bucket, clock)


def cmd_init(args) -> None:
    s = settings()
    bq = bigquery.Client(project=s.project_id)
    bucket = storage.Client(project=s.project_id).bucket(s.bucket)
    if state.load(bucket) and not args.force:
        sys.exit("Replay already started. Run the reset script first, or pass --force.")
    row = list(bq.query(sql.BOUNDS_SQL).result())[0]
    pct = row["pct"]
    clock = state.Clock(
        first_ts=row["first_ts"].isoformat(),
        data_end_ts=min(row["last_ts"], datetime.now(timezone.utc)).isoformat(),
        t0=pct[s.initial_pct].isoformat(),
        current_ts=pct[s.initial_pct].isoformat(),
        drift_ts=pct[s.drift_at_pct].isoformat(),
        delist_ts=pct[s.delist_at_pct].isoformat(),
        batch_seq=0,
    )
    print(f"Public data runs {clock.first_ts[:10]} -> {clock.data_end_ts[:10]}.")
    print(f"Initial snapshot = everything up to {clock.t0[:10]} (oldest {s.initial_pct}% of orders).")
    write_batch("snapshot", None, state.Clock.ts(clock.t0), clock, bq, bucket)


def cmd_advance(args) -> None:
    s = settings()
    bq = bigquery.Client(project=s.project_id)
    bucket = storage.Client(project=s.project_id).bucket(s.bucket)
    clock = state.load(bucket)
    if clock is None:
        sys.exit("No replay yet. Run: python -m extractor init")
    days = args.days or s.default_step_days
    for _ in range(args.steps):
        t1 = state.Clock.ts(clock.current_ts)
        end = state.Clock.ts(clock.data_end_ts)
        if t1 >= end:
            print("Replay finished: all public data has been delivered.")
            return
        t2 = min(t1 + timedelta(days=days), end)
        write_batch("cdc", t1, t2, clock, bq, bucket)


def cmd_status(args) -> None:
    s = settings()
    bucket = storage.Client(project=s.project_id).bucket(s.bucket)
    clock = state.load(bucket)
    if clock is None:
        print("No replay yet. Run: python -m extractor init")
        return
    first, end, cur = (state.Clock.ts(x) for x in (clock.first_ts, clock.data_end_ts, clock.current_ts))
    done = (cur - first) / (end - first) * 100
    print(f"Business clock: {cur:%Y-%m-%d}  ({done:.0f}% of history delivered)")
    print(f"Batches written: {clock.batch_seq}  (last = b{clock.batch_seq:06d})")
    print(f"Schema drift starts {clock.drift_ts[:10]}, delistings start {clock.delist_ts[:10]}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m extractor")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="write the initial snapshot")
    p_init.add_argument("--force", action="store_true")
    p_adv = sub.add_parser("advance", help="write the next CDC batch(es)")
    p_adv.add_argument("--days", type=int, default=None, help="days per batch")
    p_adv.add_argument("--steps", type=int, default=1, help="how many batches to write")
    sub.add_parser("status", help="show the replay clock")
    args = parser.parse_args()
    {"init": cmd_init, "advance": cmd_advance, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    main()
