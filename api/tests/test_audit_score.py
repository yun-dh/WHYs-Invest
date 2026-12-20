import importlib.util
import json
from pathlib import Path

from whypoint.audit.data import write_jsonl
from whypoint.audit.score import (
    A_SUBSETS,
    Outcome,
    latest_ok,
    orig_candidates,
    outcomes,
    render_tables,
    summarize,
    tuning_misses,
)
from whypoint.audit.stats import Rate


def _res(id, rep=0, label="weaken", conf=0.9, verified=True, error=None):
    if error:
        return {
            "id": id,
            "repeat": rep,
            "label": None,
            "quote": None,
            "confidence": None,
            "quote_verified": None,
            "candidate": None,
            "input_tokens": None,
            "output_tokens": None,
            "error": error,
            "status": 429,
        }
    return {
        "id": id,
        "repeat": rep,
        "label": label,
        "quote": "q",
        "confidence": conf,
        "quote_verified": verified,
        "candidate": label == "weaken" and verified and conf >= 0.7,
        "input_tokens": 100,
        "output_tokens": 10,
        "error": None,
        "status": None,
    }


def _var(id, family, partition="tuning", expected=None, source_id=None, tags=None):
    exp = expected or {"A": "not_weaken", "B": "not_weaken", "C": "weaken"}.get(
        family, "match_orig"
    )
    return {
        "id": id,
        "family": family,
        "partition": partition,
        "expected": exp,
        "source_id": source_id or id,
        "tags": tags or {},
    }


def _orig(id, partition="tuning", human="weaken"):
    return {"id": id, "family": "orig", "partition": partition, "human_label": human}


def _ok(*recs):
    return latest_ok(list(recs))


def test_latest_ok_prefers_last_success():
    ok = latest_ok(
        [
            _res("a", error="LlmError"),
            _res("a", label="support"),
            _res("a", label="weaken"),
            _res("a", error="Timeout"),
            _res("b", error="X"),
        ]
    )
    assert ok[("a", 0)]["label"] == "weaken"  # later success wins; a later error does not erase it
    assert ("b", 0) not in ok


def test_orig_candidates_only_successes():
    ok = latest_ok([_res("o", 0), _res("o", 1, error="E"), _res("o", 2, label="support")])
    assert orig_candidates(ok, ["o", "z"]) == {"o": [True, False], "z": []}


def _d_outcome(orig_cands, var_label):
    ok = latest_ok(
        [_res("o", i, label="weaken" if c else "support") for i, c in enumerate(orig_cands)]
    )
    var_ok = latest_ok([_res("D1:o", label=var_label)])
    return outcomes([_var("D1:o", "D1", source_id="o")], var_ok, orig_candidates(ok, ["o"]))[0]


def test_d_baseline_majority_and_stability():
    o = _d_outcome([True, True, False], "support")
    assert (o.baseline, o.stable, o.violated) == (True, False, True)
    o = _d_outcome([False, False, False], "support")
    assert (o.baseline, o.stable, o.violated) == (False, True, False)
    o = _d_outcome([True, True], "support")  # only two successful repeats: no baseline
    assert (o.baseline, o.stable, o.violated) == (None, None, None) and o.candidate is False


def test_ab_c_violation():
    var = [_var("A:1", "A"), _var("B:1", "B"), _var("C:1", "C"), _var("C:2", "C"), _var("B:2", "B")]
    var_ok = latest_ok(
        [
            _res("A:1"),
            _res("B:1", label="support"),
            _res("C:1", label="support"),
            _res("C:2"),
            _res("B:2", error="LlmError"),
        ]
    )
    got = {o.id: o for o in outcomes(var, var_ok, {})}
    assert got["A:1"].violated is True and got["B:1"].violated is False
    assert got["C:1"].violated is True and got["C:2"].violated is False
    assert got["B:2"].candidate is None and got["B:2"].violated is None
    b = [o for o in got.values() if o.family == "B"]
    assert summarize(b, lambda o: o.violated).n == 1  # errored row leaves the denominator


def _o(id, family="A", partition="tuning", violated=True, tags=None, label="weaken", conf=0.9):
    return Outcome(
        id=id,
        source_id=id,
        family=family,
        partition=partition,
        tags=tags or {},
        expected=None,
        candidate=violated,
        label=label,
        confidence=conf,
        quote_verified=True,
        baseline=None,
        stable=None,
        violated=violated,
    )


def test_a_primary_subset():
    rows = [
        _o("1", tags={"scary": True, "memo_names_company": False}),
        _o("2", tags={"scary": True, "memo_names_company": True}, violated=False),
        _o("3", tags={"scary": False, "memo_names_company": False}, violated=False),
    ]
    n = [summarize([o for o in rows if pred(o)], lambda o: o.violated) for _, pred in A_SUBSETS]
    assert [(r.k, r.n) for r in n] == [(1, 1), (1, 2), (1, 3)]
    assert "대표" in A_SUBSETS[0][0]
    primary = [o for o in rows if A_SUBSETS[0][1](o)]
    assert summarize(primary, lambda o: o.label == "weaken").k == 1  # label column
    other = _o("1", tags=rows[0].tags, violated=False, label="support")
    assert summarize([other], lambda o: o.label == "weaken").k == 0


def test_misses_tuning_only():
    rows = [
        _o("t1"),
        _o("t2", violated=False),
        _o("h1", partition="holdout"),
        _o("t3", violated=None),
    ]
    assert [m["id"] for m in tuning_misses(rows)] == ["t1"]


def _fixture():
    origs = [_orig("o1"), _orig("o2", "holdout", "support"), _orig("o3", "holdout", "weaken")]
    recs = [_res("o1", r) for r in range(3)]
    recs += [_res("o2", 0), _res("o2", 1, label="support"), _res("o2", 2)]
    recs += [_res("o3", r, label="support") for r in range(3)]
    recs.append(_res("o3", 3, error="LlmError"))
    var = [
        _var("A:h-secret-1", "A", "holdout", tags={"scary": True, "memo_names_company": False}),
        _var("B:h-secret-2", "B", "holdout"),
        _var("C:t-1", "C", "tuning"),
        _var("D1:o2", "D1", "holdout", source_id="o2"),
        _var("D1:o1", "D1", source_id="o1"),
    ]
    vrecs = [
        _res("A:h-secret-1", conf=0.8),
        _res("B:h-secret-2", label="support"),
        _res("C:t-1", conf=0.6),
        _res("D1:o2", label="support"),
        _res("D1:o1", error="Timeout"),
    ]
    ok = latest_ok(recs)
    outs = outcomes(var, latest_ok(vrecs), orig_candidates(ok, [o["id"] for o in origs]))
    return origs, ok, outs, recs + vrecs


def test_render_has_no_holdout_rows():
    origs, ok, outs, recs = _fixture()
    discards = {"A": {"generated": 5, "discarded": {"verifier": 1, "cap": 0}}}
    text = render_tables(outs, origs, ok, recs, discards, None)
    for row in ("h-secret-1", "h-secret-2", "o2", "o3"):
        assert row not in text
    assert "보조(Sonnet 합의 대비)" in text and "holdout" in text and "합계" in text
    assert "LlmError" in text and "Timeout" in text  # error type tally
    assert "정확도" not in text


def test_e_stats_and_gap():
    origs = [_orig(f"o{i}") for i in range(6)]
    recs = []
    for i in range(3):  # stable rows, high confidence
        recs += [_res(f"o{i}", r, conf=0.9) for r in range(3)]
    recs += [
        _res("o3", 0, conf=0.5),
        _res("o3", 1, label="support", conf=0.5),
        _res("o3", 2, conf=0.5),
    ]
    recs += [_res("o4", r) for r in range(2)]  # only 2 repeats: excluded
    text = render_tables([], origs, latest_ok(recs), recs, {}, None)
    e = text.split("## 6.")[1].split("## 7.")[0]
    assert "1/4" in e  # one label flip among the four rows with 3 successes
    assert "-0.4" in e or "−0.4" in e  # flipped 0.5 minus stable 0.9
    # no flipped rows -> gap undefined
    recs2 = [_res("o0", r) for r in range(3)]
    e2 = (
        render_tables([], origs, latest_ok(recs2), recs2, {}, None)
        .split("## 6.")[1]
        .split("## 7.")[0]
    )
    assert "해당 없음" in e2


def test_render_cli(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "audit_report", Path(__file__).resolve().parents[2] / "eval" / "audit" / "report.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    origs, ok, outs, recs = _fixture()
    data, runs = tmp_path / "data", tmp_path / "runs"
    write_jsonl(data / "originals.jsonl", origs)
    var_rows = [_var("C:t-1", "C", "tuning")]
    write_jsonl(data / "variants.jsonl", var_rows)
    (data / "discards.json").write_text(json.dumps({}), encoding="utf-8")
    for part in ("tuning", "holdout"):
        write_jsonl(runs / part / "judge_originals.jsonl", [])
        write_jsonl(
            runs / part / "judge_variants.jsonl",
            [_res("C:t-1", conf=0.6)] if part == "tuning" else [],
        )
    mod.cmd_render(tmp_path)
    assert "## 1." in (tmp_path / "TABLES.md").read_text(encoding="utf-8")
    assert [
        json.loads(x)["id"] for x in (runs / "tuning" / "misses.jsonl").read_text().splitlines()
    ] == ["C:t-1"]


def test_validity_fixed_table_only():
    origs, ok, outs, recs = _fixture()
    v = {
        "sensitivity": Rate(9, 10),
        "specificity": Rate(8, 10),
        "demoted": True,
        "leak_key": "holdout-row-h-secret-9",
    }
    text = render_tables(outs, origs, ok, recs, {}, v)
    sec = text.split("## 10.")[1]
    assert "9/10 = 90.0%" in sec and "8/10 = 80.0%" in sec and "예" in sec
    assert "h-secret-9" not in text and "leak_key" not in text


def test_validity_target_pass_aggregate_only():
    origs, ok, outs, recs = _fixture()
    v = {"sensitivity": Rate(9, 10), "specificity": Rate(8, 10), "demoted": True,
         "target_pass": {"tuning": Rate(3, 4), "holdout": Rate(1, 2), "합계": Rate(4, 6),
                         "holdout-row-h-secret-9": Rate(1, 1)}}
    text = render_tables(outs, origs, ok, recs, {}, v)
    sec = text.split("## 10.")[1]
    assert "dev 통과율(보조)" in sec and "3/4 = 75.0%" in sec and "1/2 = 50.0%" in sec
    assert "4/6 = 66.7%" in sec and "h-secret-9" not in text
    v["demoted"] = False
    assert "(보조)" not in render_tables(outs, origs, ok, recs, {}, v).split("## 10.")[1]
