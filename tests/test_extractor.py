"""Offline tests: no GCP needed. Run with  pytest -q"""
from datetime import datetime, timezone

import sqlglot

from extractor import defects, sql
from extractor.__main__ import _clean, _to_events


def test_all_extractor_sql_parses():
    for entity in sql.ENTITIES:
        sqlglot.parse_one(sql.snapshot_sql(entity), read="bigquery")
        sqlglot.parse_one(sql.changes_sql(entity), read="bigquery")


def test_events_have_envelope_and_drop_nulls():
    ts = datetime(2022, 5, 1, 12, 0, tzinfo=timezone.utc)
    rows = [{"op": "u", "event_ts": ts, "kind": 1, "key": "7",
             "before": {"order_id": 7, "status": "Processing", "shipped_at": None},
             "after": {"order_id": 7, "status": "Shipped", "shipped_at": ts}}]
    ev = _to_events("orders", rows)[0]
    assert ev["op"] == "u" and ev["entity"] == "orders" and ev["key"] == "7"
    assert ev["lsn"] % 10 == 1                      # kind is the last digit
    assert "shipped_at" not in ev["before"]         # NULLs are dropped
    assert ev["after"]["shipped_at"].startswith("2022-05-01T12:00")


def test_clean_handles_none():
    assert _clean(None) is None


def test_defects_are_deterministic_and_add_duplicates():
    events = [{"op": "c", "key": str(i), "after": {"order_item_id": i, "sale_price": 10.0, "product_id": 1}}
              for i in range(500)]
    a, _ = defects.inject("order_items", [dict(e) for e in events], 3)
    b, _ = defects.inject("order_items", [dict(e) for e in events], 3)
    assert [e["key"] for e in a] == [e["key"] for e in b]
    assert len(a) == 505                            # 1% duplicates


def test_orders_can_get_a_broken_line():
    events = [{"op": "c", "key": str(i), "after": {"order_id": i}} for i in range(50)]
    got_broken = any(defects.inject("orders", list(events), seq)[1] for seq in range(1, 10))
    assert got_broken
