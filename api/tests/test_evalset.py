import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from whypoint.judge.evalset import EvalRow, load_dir, load_rows, usable

REPO_ROOT = Path(__file__).resolve().parents[2]


def _obj(id_, split="dev", human="weaken", reviewed=True, label="support"):
    return {
        "id": id_,
        "split": split,
        "reason": {
            "types": ["growth"],
            "memo": "메모",
            "source_title": None,
            "summary": "요약",
            "keywords": ["a", "b"],
            "weaken_conditions": None,
        },
        "title": "제목",
        "body": "본문",
        "draft_label": label,
        "draft_quote": None,
        "human_label": human,
        "reviewed": reviewed,
    }


def _write(path, objs):
    path.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in objs) + "\n", "utf-8")


def test_load_rows_round_trip(tmp_path):
    p = tmp_path / "a.jsonl"
    _write(p, [_obj("r1"), _obj("r2", split="test", human=None, reviewed=False)])
    rows = load_rows(p)
    assert len(rows) == 2
    r = rows[0]
    assert isinstance(r, EvalRow)
    assert r.id == "r1" and r.split == "dev" and r.human_label == "weaken" and r.reviewed is True
    assert r.reason.keywords == ("a", "b")
    assert r.reason.types == ["growth"] and r.reason.memo == "메모"
    assert r.draft_label == "support" and r.draft_quote is None
    assert rows[1].split == "test" and rows[1].human_label is None and rows[1].reviewed is False


def test_load_rows_bad_label_names_line(tmp_path):
    p = tmp_path / "a.jsonl"
    _write(p, [_obj("r1"), _obj("r2", human="buy")])
    with pytest.raises(ValueError, match="line 2"):
        load_rows(p)


def test_load_rows_bad_draft_label(tmp_path):
    p = tmp_path / "a.jsonl"
    _write(p, [_obj("r1", label="nope")])
    with pytest.raises(ValueError, match="line 1"):
        load_rows(p)


def test_load_rows_bad_split(tmp_path):
    p = tmp_path / "a.jsonl"
    _write(p, [_obj("r1", split="train")])
    with pytest.raises(ValueError, match="line 1"):
        load_rows(p)


def test_load_rows_malformed_json(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text(json.dumps(_obj("r1")) + "\n{not json\n", "utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_rows(p)


def test_usable_filters(tmp_path):
    p = tmp_path / "a.jsonl"
    _write(
        p,
        [
            _obj("ok"),
            _obj("unreviewed", reviewed=False),
            _obj("nolabel", human=None),
            _obj("other", split="test"),
        ],
    )
    rows = load_rows(p)
    assert [r.id for r in usable(rows, "dev")] == ["ok"]
    assert [r.id for r in usable(rows, "test")] == ["other"]


@pytest.mark.parametrize("bad", ["false", "true", "no", 1, 0])
def test_reviewed_must_be_json_bool(tmp_path, bad):
    p = tmp_path / "a.jsonl"
    _write(p, [_obj("r1", reviewed=bad)])
    with pytest.raises(ValueError, match=r"line 1: reviewed must be true/false"):
        load_rows(p)


def test_reviewed_missing_is_false(tmp_path):
    o = _obj("r1")
    del o["reviewed"]
    p = tmp_path / "a.jsonl"
    _write(p, [o])
    assert load_rows(p)[0].reviewed is False


def test_load_dir_duplicate_id_within_file(tmp_path):
    _write(tmp_path / "a.jsonl", [_obj("x"), _obj("y"), _obj("x")])
    with pytest.raises(ValueError) as e:
        load_dir(tmp_path)
    msg = str(e.value)
    assert "'x'" in msg and "a.jsonl:1" in msg and "a.jsonl:3" in msg


def test_load_dir_duplicate_id_across_files(tmp_path):
    _write(tmp_path / "dev.jsonl", [_obj("x")])
    _write(tmp_path / "test.jsonl", [_obj("x", split="test")])
    with pytest.raises(ValueError) as e:
        load_dir(tmp_path)
    msg = str(e.value)
    assert "'x'" in msg and "dev.jsonl:1" in msg and "test.jsonl:1" in msg


def test_load_dir_skips_items_and_sorts(tmp_path):
    _write(tmp_path / "b.jsonl", [_obj("b")])
    _write(tmp_path / "a.jsonl", [_obj("a")])
    _write(tmp_path / "items.jsonl", [_obj("a")])
    assert [r.id for r in load_dir(tmp_path)] == ["a", "b"]


def test_load_dir_error_names_file(tmp_path):
    _write(tmp_path / "good.jsonl", [_obj("a")])
    _write(tmp_path / "bad.jsonl", [_obj("b", human="zzz")])
    with pytest.raises(ValueError, match=r"bad\.jsonl: line 1"):
        load_dir(tmp_path)


def test_run_eval_data_error_exits_2(tmp_path):
    _write(tmp_path / "a.jsonl", [_obj("x"), _obj("x")])
    cmd = [sys.executable, "eval/run_eval.py", "--split", "dev", "--model", "m"]
    proc = subprocess.run(
        [*cmd, "--data", str(tmp_path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "ANTHROPIC_API_KEY": "dummy"},
    )
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr and "duplicate" in proc.stderr


def test_run_eval_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, "eval/run_eval.py", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "--split" in proc.stdout
