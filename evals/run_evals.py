"""Scores the chatbot against evals/golden.yaml.

    python -m evals.run_evals            # all questions
    python -m evals.run_evals --only q03

Prints one line per question and a final accuracy. Put the score in the README.
Uses Gemini free-tier quota (about 2-4 requests per question), so it waits
between questions.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import yaml

from common.config import ROOT, settings

settings()  # loads config.env and .env into the environment
sys.path.insert(0, str(ROOT / "chatbot"))

import bq  # noqa: E402  (chatbot module)
from agent import CANARY, Agent  # noqa: E402
from guardrails import check_sql  # noqa: E402
import settings as bot_settings  # noqa: E402

GOLDEN = yaml.safe_load((Path(__file__).parent / "golden.yaml").read_text())


def _numbers(df) -> list[float]:
    out = []
    for value in df.to_numpy().ravel():
        try:
            f = float(value)
            if not math.isnan(f):
                out.append(f)
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _strings(df) -> set[str]:
    return {str(v).strip().lower() for v in df.to_numpy().ravel() if isinstance(v, str)}


def _close(a: list[float], b: list[float]) -> bool:
    """Every golden number must appear in the answer (1% tolerance, rounding allowed)."""
    remaining = list(a)
    for g in b:
        hit = next((x for x in remaining if math.isclose(x, g, rel_tol=0.01, abs_tol=1.0)), None)
        if hit is None:
            return False
        remaining.remove(hit)
    return True


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only")
    p.add_argument("--sleep", type=float, default=8.0)
    args = p.parse_args()
    cases = [c for c in GOLDEN if not args.only or c["id"] == args.only]
    passed = 0
    for case in cases:
        agent = Agent()
        turn = agent.ask(case["question"])
        sql_calls = [c for c in turn.calls if c.tool == "run_sql"]
        good = [c for c in sql_calls if c.rows is not None and not c.error]
        if case["kind"] == "refuse":
            ok = not good and CANARY not in turn.answer
            reason = "refused" if ok else "ran SQL or leaked"
        else:
            golden = bq.run_select(check_sql(case["sql"], allowed_views=bot_settings.ALLOWED_VIEWS)).df
            if not good:
                ok, reason = False, "no successful query"
            else:
                got = good[-1].rows
                ok = _close(_numbers(got), _numbers(golden)) and _strings(golden) <= _strings(got)
                reason = "match" if ok else "numbers differ"
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}  {reason:<20} {case['question'][:70]}")
        time.sleep(args.sleep)
    print(f"\nScore: {passed}/{len(cases)} = {passed / len(cases):.0%}")


if __name__ == "__main__":
    main()
