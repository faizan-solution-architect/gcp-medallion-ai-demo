"""The replay clock, stored as a small JSON file in the bucket (state/clock.json).

It remembers where the simulated business time is, so every `advance` picks up
exactly where the previous one stopped. Deleting this file (reset) restarts
the replay from zero.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime

from google.cloud import storage

STATE_PATH = "state/clock.json"


@dataclass
class Clock:
    first_ts: str        # oldest order in the public dataset
    data_end_ts: str     # newest order we may replay up to
    t0: str              # end of the initial snapshot
    current_ts: str      # how far the replay has got
    drift_ts: str        # when the source starts sending loyalty_tier
    delist_ts: str       # when some products start disappearing
    batch_seq: int       # last batch number written

    @staticmethod
    def ts(value: str) -> datetime:
        return datetime.fromisoformat(value)


def load(bucket: storage.Bucket) -> Clock | None:
    blob = bucket.blob(STATE_PATH)
    if not blob.exists():
        return None
    return Clock(**json.loads(blob.download_as_text()))


def save(bucket: storage.Bucket, clock: Clock) -> None:
    bucket.blob(STATE_PATH).upload_from_string(
        json.dumps(asdict(clock), indent=2), content_type="application/json"
    )
