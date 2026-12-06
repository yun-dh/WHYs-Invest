import json

import pytest

from whypoint.judge.evalset import load_dir
from whypoint.judge.review import agreement_report, apply_sheet, make_sheet


def _row(i, split="dev", draft="support", reviewed=False, human=None, body="본문 " * 10):
    return {
        "id": i,
        "split": split,
        "reason": {"types": ["theme"], "memo": f"이유 {i}", "source_title": None,
                   "summary": None, "keywords": [], "weaken_conditions": None},
        "title": f"공시 {i}",
        "body": body,
        "draft_label": draft,
        "draft_quote": "본문" if draft != "unrelated" else "",
        "human_label": human,
        "reviewed": reviewed,
    }  # fmt: skip


def _write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def _fill(sheet, labels):
    text = sheet.read_text("utf-8")
    for i, label in labels.items():
        head, tail = text.split(f"## {i}\n", 1)
        text = head + f"## {i}\n" + tail.replace("label:\n", f"label: {label}\n", 1)
    sheet.write_text(text, "utf-8")


def test_sheet_hides_drafts_and_skips_reviewed(tmp_path):
    _write(
        tmp_path / "a.jsonl",
        [_row("a1", draft="weaken"), _row("a2", reviewed=True, human="support")],
    )
    _write(tmp_path / "items.jsonl", [{"id": 1}])  # exporter file is ignored
    sheet = tmp_path / "review.md"

    assert make_sheet(tmp_path, sheet) == 1

    text = sheet.read_text("utf-8")
    assert "## a1" in text and "## a2" not in text
    assert "weaken" not in text.split("## a1")[1]  # draft label not shown


def test_apply_sets_human_label_and_reports_disagreement(tmp_path):
    _write(tmp_path / "a.jsonl", [_row("a1", draft="weaken"), _row("a2", draft="support"),
                                  _row("t1", split="test", draft="unrelated")])  # fmt: skip
    sheet = tmp_path / "review.md"
    make_sheet(tmp_path, sheet)
    _fill(sheet, {"a1": "unrelated", "a2": "support"})  # t1 left blank

    r = apply_sheet(tmp_path, sheet)

    assert (r.updated, r.unlabeled, r.already_reviewed) == (2, 1, 0)
    rows = {x.id: x for x in load_dir(tmp_path)}  # still a valid eval set
    assert rows["a1"].human_label == "unrelated" and rows["a1"].reviewed
    assert rows["t1"].human_label is None and not rows["t1"].reviewed
    report = agreement_report(tmp_path)
    assert "dev: draft != human 1/2 (50%)" in report
    assert "draft weaken -> human unrelated: 1" in report

    again = apply_sheet(tmp_path, sheet)  # idempotent: reviewed rows are not overwritten
    assert (again.updated, again.already_reviewed) == (0, 2)


def test_invalid_label_or_unknown_id_changes_nothing(tmp_path):
    path = tmp_path / "a.jsonl"
    _write(path, [_row("a1"), _row("a2")])
    sheet = tmp_path / "review.md"
    make_sheet(tmp_path, sheet)
    before = path.read_text("utf-8")
    _fill(sheet, {"a1": "support", "a2": "maybe"})

    with pytest.raises(ValueError, match="a2: invalid label"):
        apply_sheet(tmp_path, sheet)
    assert path.read_text("utf-8") == before  # all-or-nothing

    sheet.write_text("## zzz\nlabel: support\n", "utf-8")
    with pytest.raises(ValueError, match="zzz: id not in data files"):
        apply_sheet(tmp_path, sheet)


def test_long_body_is_folded_and_body_label_line_cannot_win(tmp_path):
    body = "가" * 1500 + "\nlabel: weaken\n" + "나" * 10
    _write(tmp_path / "a.jsonl", [_row("a1", body=body)])
    sheet = tmp_path / "review.md"
    make_sheet(tmp_path, sheet)
    assert "<details>" in sheet.read_text("utf-8")

    _fill(sheet, {"a1": "support"})
    assert apply_sheet(tmp_path, sheet).updated == 1
    assert load_dir(tmp_path)[0].human_label == "support"


def test_first_ids_go_to_the_top_in_given_order_others_keep_order(tmp_path):
    _write(tmp_path / "a.jsonl", [_row("a1"), _row("a2"), _row("a3"), _row("a4")])
    sheet = tmp_path / "review.md"

    make_sheet(tmp_path, sheet, first=("a3", "a1", "zzz"))  # unknown ids are ignored

    heads = [line for line in sheet.read_text("utf-8").splitlines() if line.startswith("## ")]
    assert heads == ["## a3", "## a1", "## a2", "## a4"]
