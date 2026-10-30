"""Realistic mess, injected on purpose so the pipeline has something to catch.

Only CDC batches get defects (the initial snapshot is clean). Everything is
seeded by the batch number, so the same batch always gets the same defects.

| Defect                      | Where         | Caught by                         |
|-----------------------------|---------------|-----------------------------------|
| Duplicate events (1%)       | all entities  | silver dedupe (latest lsn wins)   |
| Shuffled event order        | all entities  | silver dedupe (ordered by lsn)    |
| Broken email (0.5%)         | customers     | quarantine: invalid_email         |
| Negative price (0.2%)       | order_items   | quarantine: negative_price        |
| Unknown product (0.1%)      | order_items   | gold: mapped to product_sk = -1   |
| Truncated JSON line         | orders        | quarantine: unparseable_json      |
| New field loyalty_tier      | customers     | ops.schema_drift (warning)        |
"""
from __future__ import annotations

import copy
import random


def inject(entity: str, events: list[dict], batch_seq: int) -> tuple[list[dict], list[str]]:
    """Returns (events, extra_raw_lines). extra_raw_lines are written as-is (broken JSON)."""
    rng = random.Random(f"{entity}-{batch_seq}")
    out = list(events)
    extra_lines: list[str] = []

    if entity == "customers":
        for ev in out:
            after = ev.get("after")
            if ev["op"] == "c" and after and after.get("email") and rng.random() < 0.005:
                ev["after"] = dict(after, email=after["email"].replace("@", "#"))

    if entity == "order_items":
        for ev in out:
            after = ev.get("after")
            if ev["op"] != "c" or not after:
                continue
            roll = rng.random()
            if roll < 0.002 and after.get("sale_price") is not None:
                ev["after"] = dict(after, sale_price=-abs(after["sale_price"]))
            elif roll < 0.003:
                ev["after"] = dict(after, product_id=9999999)

    if entity == "orders" and out and rng.random() < 0.5:
        extra_lines.append('{"op": "c", "lsn": 1, "entity": "orders", "after": {"order_id": ')

    # At-least-once delivery: 1% of events arrive twice.
    if out:
        dupes = rng.sample(out, k=max(1, len(out) // 100)) if len(out) >= 20 else []
        out.extend(copy.deepcopy(d) for d in dupes)

    # Events arrive out of order.
    rng.shuffle(out)
    return out, extra_lines
