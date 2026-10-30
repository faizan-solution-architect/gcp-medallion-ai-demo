"""The chatbot's semantic_model.yaml must match the Dataform semantic views."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODEL = yaml.safe_load((ROOT / "chatbot" / "semantic_model.yaml").read_text())


def _view_sql(name: str) -> str:
    return (ROOT / "dataform" / "definitions" / "semantic" / f"{name}.sqlx").read_text()


def test_every_view_has_a_dataform_file():
    for view in MODEL["views"]:
        assert (ROOT / "dataform" / "definitions" / "semantic" / f"{view}.sqlx").exists(), view


def test_every_column_is_produced_by_the_view():
    for view, spec in MODEL["views"].items():
        body = _view_sql(view)
        for column in spec["columns"]:
            pattern = rf"(\bAS\s+{column}\b|[.\s]{column},|[.\s]{column}\n)"
            assert re.search(pattern, body), f"{view}.{column} not found in {view}.sqlx"
