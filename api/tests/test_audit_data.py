import json
from pathlib import Path

import pytest

from whypoint.audit.data import (
    hash_order,
    load_dev,
    make_row,
    make_split,
    split_by_partition,
    to_original,
    write_jsonl,
)
from whypoint.judge.evalset import LABELS, load_rows

REPO = Path(__file__).resolve().parents[2]


def _row(id, split="dev", label="support", reviewed=True, body="b"):
    return {"id": id, "split": split, "reason": {"types": ["contract"], "memo": "m"},
            "title": "t", "body": body, "draft_label": label, "draft_quote": None,
            "human_label": label, "reviewed": reviewed}


def test_load_dev_drops_test_rows(tmp_path):
    write_jsonl(tmp_path / "a.jsonl", [_row("dev-1"), _row("dev-2", reviewed=False),
                                       _row("test-1", split="test", body="SECRETBODY")])
    rows = load_dev(tmp_path)
    assert [r["id"] for r in rows] == ["dev-1"]
    assert "SECRETBODY" not in json.dumps(rows)


def test_split_stratified_and_stable():
    rows = [_row(f"dev-{lab}-{i}", label=lab) for lab in LABELS for i in range(10)]
    s = make_split(rows)
    assert s == make_split(rows)
    assert not set(s["tuning"]) & set(s["holdout"])
    for lab in LABELS:
        assert sum(i.startswith(f"dev-{lab}-") for i in s["holdout"]) == 3
    assert len(s["tuning"]) + len(s["holdout"]) == 30
    assert hash_order(["a", "b", "c"], "x") == hash_order(["c", "a", "b"], "x")


def test_split_on_real_dev():
    rows = load_dev(REPO / "eval" / "data")
    assert len(rows) == 67 and all(r["id"].startswith("dev-") for r in rows)
    s = make_split(rows)
    assert (len(s["holdout"]), len(s["tuning"])) == (20, 47)


def test_variant_row_parses_with_evalset(tmp_path):
    base = _row("dev-1")
    v = make_row(base, id="B:dev-1", family="B", expected="not_weaken", partition="tuning",
                 source_id="dev-1", body="new")
    o = to_original(base, "holdout")
    assert v["synthetic"] and v["human_label"] is None and not v["reviewed"]
    assert not o["synthetic"] and o["family"] == "orig" and o["human_label"] == "support"
    write_jsonl(tmp_path / "x.jsonl", [v, o])
    got = load_rows(tmp_path / "x.jsonl")
    assert got[0].body == "new" and got[0].title == "t" and got[1].reason.memo == "m"


def test_split_by_partition():
    rows = [{"id": "a", "partition": "tuning"}, {"id": "b", "partition": "holdout"}]
    recs = [{"id": "a", "repeat": 0}, {"id": "b", "repeat": 0}, {"id": "a", "repeat": 1}]
    out = split_by_partition(recs, rows)
    assert [r["repeat"] for r in out["tuning"]] == [0, 1]
    assert [r["id"] for r in out["holdout"]] == ["b"]
    with pytest.raises(ValueError):
        split_by_partition([{"id": "zzz"}], rows)
