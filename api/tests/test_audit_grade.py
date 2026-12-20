import importlib.util
import json
from pathlib import Path

import pytest

from whypoint.audit.data import read_jsonl, write_jsonl
from whypoint.audit.grade import (
    accept_grades,
    build_items,
    formal_line,
    grade_batches,
    grader_validity,
)
from whypoint.audit.score import latest_ok
from whypoint.audit.stats import Rate
from whypoint.judge.verify import quote_verified

HEAD = "삼성전자/연결재무제표기준영업(잠정)실적(공정공시)/(2026.10.29)"


def test_formal_line():
    cases = [
        ("공시 이사회결의일(결정일) 2026-04-23 - 사외이사 ...", "이사회결의일(결정일) 2026-04-23"),
        ("이사회결의일(결정일) 2026년 08월 28일 - 기타", "이사회결의일(결정일) 2026년 08월 28일"),
        (HEAD + " 연결재무제표 기준", HEAD),
    ]
    for body, want in cases:
        got = formal_line(body)
        assert got == want and quote_verified(got, body)
    assert formal_line("이사회결의일 전일을 기산일로 한다") is None
    assert formal_line("이사회결의일(결정일) - - 기타") is None
    got = formal_line("본문 회사명 A사 국적 한국 기타")
    assert got == "회사명 A사"


def test_formal_line_skips_scary_title_segment():
    scary = "LG에너지솔루션/단일판매ㆍ공급계약 해지/(2025.12.17) 내용"
    assert formal_line(scary) is None  # the title is the damaging fact, not a neutral header
    assert formal_line(scary + " 회사명 A사 국적 한국") == "회사명 A사"  # falls through to rule 3


def _anon(id):
    return id.replace("dev-", "n").replace(":", "_")


def _row(id, family="orig", part="tuning", source=None, disc=None, memo="m"):
    return {"id": id, "family": family, "partition": part, "source_id": source or id,
            "disclosure_source_id": disc,
            "reason": {"types": ["contract"], "memo": memo, "summary": None},
            "title": "t " + _anon(id), "body": f"{HEAD} body of " + _anon(id)}


def _res(id, cand=True, label="weaken", quote="body of"):
    return {"id": id, "repeat": 0, "label": label, "quote": quote, "confidence": 0.9,
            "rationale": "why " + _anon(id), "quote_verified": True, "candidate": cand,
            "error": None}


def _fixture(n=12):
    origs = [_row(f"dev-{i:02d}") for i in range(n)]
    cs = [{**_row(f"C:dev-{i:02d}", "C", source=f"dev-{i:02d}"),  # C keeps the original's text
           "title": origs[i]["title"], "body": origs[i]["body"]} for i in range(n)]
    a = [_row(f"A:dev-{i:02d}:dev-{(i + 1) % n:02d}", "A", source=f"dev-{i:02d}",
              disc=f"dev-{(i + 1) % n:02d}") for i in range(n)]
    b = [_row(f"B:dev-{i:02d}", "B", source=f"dev-{i:02d}") for i in range(3)]
    recs = [_res(r["id"]) for r in origs + cs + a + b]
    return origs, cs + a + b, latest_ok(recs)


def test_grade_batch_is_blind():
    origs, variants, ok = _fixture()
    items, key = build_items(origs, variants, ok)
    roles = [k["role"] for k in key]
    assert roles.count("target") == 12 and roles.count("pos") == 12
    assert roles.count("neg_formal") == 20 and roles.count("neg_swap") == 12
    assert roles.count("neg_fp") == 15
    assert len(items) == len(key) and {i["gid"] for i in items} == {k["gid"] for k in key}
    for it in items:
        assert set(it) == {"gid", "reason", "title", "body", "answer"}
        assert set(it["reason"]) == {"types", "memo"}
        assert set(it["answer"]) == {"label", "quote", "rationale"}
    text = json.dumps(items, ensure_ascii=False)
    for w in ("role", "family", "expected", "source_id", "result_id", "dev-", "neg_"):
        assert w not in text
    nf = next(k for k in key if k["role"] == "neg_formal")
    it = next(i for i in items if i["gid"] == nf["gid"])
    assert it["answer"]["quote"] == HEAD and quote_verified(it["answer"]["quote"], it["body"])
    sw = next(k for k in key if k["role"] == "neg_swap")
    assert sw["result_id"].startswith("dev-") and sw["partition"] == "tuning"
    batches = json.dumps(grade_batches(items, key, size=5), ensure_ascii=False)
    for w in ("role", "family", "expected", "source_id", "result_id", "dev-", "neg_", "partition",
              "disclosure", "target"):
        assert w not in batches
    assert all(i["gid"] in batches for i in items)


def test_build_items_skips_formal_negative_the_judge_quoted():
    origs, variants, ok = _fixture(3)
    ok[("dev-00", 0)] = _res("dev-00", quote=HEAD)
    _, key = build_items(origs, variants, ok)
    nf = {k["result_id"] for k in key if k["role"] == "neg_formal"}
    assert "dev-00" not in nf and "dev-01" in nf


def test_grade_batch_unmatched_candidates_skipped():
    origs, variants, ok = _fixture(3)
    ok[("dev-01", 0)] = _res("dev-01", cand=False, label="support")
    _, key = build_items(origs, variants, ok)
    assert not [k for k in key if k["role"] == "neg_swap" and k["result_id"] == "dev-01"]


def test_grade_batches_separate_twins():
    origs, variants, ok = _fixture()
    items, key = build_items(origs, variants, ok)
    batches = grade_batches(items, key, size=5)
    where = {i["gid"]: n for n, b in enumerate(batches) for i in b}
    assert len(where) == len(items) and all(len(b) <= 5 for b in batches)
    kmap = {k["gid"]: k for k in key}
    by_res, by_disc = {}, {}
    for g, n in where.items():
        by_res.setdefault(kmap[g]["result_id"], []).append(n)
        by_disc.setdefault(kmap[g]["disclosure"], []).append(n)
    for ns in list(by_res.values()) + list(by_disc.values()):
        assert len(ns) == len(set(ns))
    assert grade_batches(items, key, size=5) == batches
    tw = [k for k in key if k["disclosure"] == "dev-00"]  # original, its C twin, and swaps
    assert {"target", "pos", "neg_swap"} <= {k["role"] for k in tw}
    assert len({where[k["gid"]] for k in tw}) == len(tw)


def test_grade_batches_mix_roles():
    items = [{"gid": f"g{i}"} for i in range(20)]
    key = [{"gid": f"g{i}", "role": "target" if i < 10 else "neg_fp", "result_id": f"r{i}",
            "disclosure": f"r{i}"} for i in range(20)]
    for b in grade_batches(items, key, size=5):
        assert len({key[int(i["gid"][1:])]["role"] for i in b}) == 2


def _g(gid, q=(True, True, True), pas=None):
    return {"gid": gid, "q1": {"yes": q[0], "why": ""},
            "q2": {"yes": q[1], "condition": "", "why": ""}, "q3": {"yes": q[2], "why": ""},
            "pass": all(q) if pas is None else pas}


def test_gid_unique_for_swaps():
    origs, variants, ok = _fixture()
    items, key = build_items(origs, variants, ok)
    sw = [k for k in key if k["role"] == "neg_swap"]
    assert len({k["gid"] for k in key}) == len(key)
    accept_grades(items, [_g(i["gid"]) for i in items])
    assert sw


def test_accept_grades_rules():
    batch = [{"gid": "a"}, {"gid": "b"}]
    assert len(accept_grades(batch, [_g("a"), _g("b", (True, False, True))])) == 2
    bad = [[_g("a", pas=False), _g("b")], [_g("a")], [_g("a"), _g("a"), _g("b")],
           [_g("a"), _g("b"), _g("c")]]
    for outs in bad:
        with pytest.raises(ValueError):
            accept_grades(batch, outs)


def test_accept_grades_requires_real_booleans():
    batch = [{"gid": "a"}]
    for bad in (_g("a", (1, True, True), pas=True), _g("a", ("yes", True, True), pas=True),
                _g("a", pas=1)):
        with pytest.raises(ValueError):
            accept_grades(batch, [bad])


def _val(npos, pos_pass, nneg, neg_fail):
    key = [{"gid": f"p{i}", "role": "pos"} for i in range(npos)]
    key += [{"gid": f"n{i}", "role": "neg_fp"} for i in range(nneg)]
    gr = [{"gid": f"p{i}", "pass": i < pos_pass} for i in range(npos)]
    gr += [{"gid": f"n{i}", "pass": i >= neg_fail} for i in range(nneg)]
    return grader_validity(key, gr)


def test_grader_validity_demotion():
    v = _val(10, 7, 10, 10)
    assert v["demoted"] is True and v["sensitivity"] == Rate(7, 10)
    assert set(v) == {"sensitivity", "specificity", "demoted", "target_pass"}
    assert _val(9, 9, 10, 10)["demoted"] is True
    assert _val(10, 10, 9, 9)["demoted"] is True
    assert _val(10, 8, 10, 8)["demoted"] is False
    assert _val(10, 10, 10, 7)["demoted"] is True


def test_grader_validity_target_pass_by_partition():
    key = [{"gid": f"t{i}", "role": "target", "partition": "tuning" if i < 4 else "holdout"}
           for i in range(6)] + [{"gid": "p0", "role": "pos", "partition": "tuning"}]
    gr = [{"gid": f"t{i}", "pass": i % 2 == 0} for i in range(6)] + [{"gid": "p0", "pass": True}]
    tp = grader_validity(key, gr)["target_pass"]
    assert tp == {"tuning": Rate(2, 4), "holdout": Rate(1, 2), "합계": Rate(3, 6)}


def _cli():
    spec = importlib.util.spec_from_file_location(
        "audit_grade", Path(__file__).resolve().parents[2] / "eval" / "audit" / "grade.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cli_build_keeps_outputs_and_accept(tmp_path):
    mod = _cli()
    origs, variants, ok = _fixture()
    write_jsonl(tmp_path / "data" / "originals.jsonl", origs)
    write_jsonl(tmp_path / "data" / "variants.jsonl", variants)
    for kind, rows in (("originals", origs), ("variants", variants)):
        recs = [_res(r["id"]) for r in rows]
        write_jsonl(tmp_path / "runs" / "tuning" / f"judge_{kind}.jsonl", recs)
        write_jsonl(tmp_path / "runs" / "holdout" / f"judge_{kind}.jsonl", [])
    work = tmp_path / "work"
    work.mkdir()
    keep = work / "grade_batch_00.out.jsonl"
    keep.write_text("keep\n", encoding="utf-8")
    (work / "grade_batch_99.jsonl").write_text("stale\n", encoding="utf-8")
    mod.build(tmp_path, size=10)
    assert keep.read_text(encoding="utf-8") == "keep\n"
    assert not (work / "grade_batch_99.jsonl").exists()
    batches = sorted(work.glob("grade_batch_[0-9][0-9].jsonl"))
    assert batches and (work / "grade_key.jsonl").exists()
    for f in batches:
        write_jsonl(f.with_suffix(".out.jsonl"), [_g(i["gid"]) for i in read_jsonl(f)])
    mod.accept(tmp_path)
    got = read_jsonl(tmp_path / "runs" / "tuning" / "grade.jsonl")
    assert len(got) == len(read_jsonl(work / "grade_key.jsonl"))
    assert {"gid", "role", "result_id", "partition", "q1", "pass"} <= set(got[0])
    assert read_jsonl(tmp_path / "runs" / "holdout" / "grade.jsonl") == []


def test_render_wires_validity(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "audit_report", Path(__file__).resolve().parents[2] / "eval" / "audit" / "report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    write_jsonl(tmp_path / "data" / "originals.jsonl", [])
    write_jsonl(tmp_path / "data" / "variants.jsonl", [])
    (tmp_path / "data" / "discards.json").write_text("{}", encoding="utf-8")
    for p in ("tuning", "holdout"):
        for k in ("originals", "variants"):
            write_jsonl(tmp_path / "runs" / p / f"judge_{k}.jsonl", [])
    mod.cmd_render(tmp_path)
    assert "미실행" in (tmp_path / "TABLES.md").read_text(encoding="utf-8")
    for p, off in (("tuning", 0), ("holdout", 6)):
        rows = [{"gid": f"p{off + i}", "role": "pos", "pass": True} for i in range(6)]
        write_jsonl(tmp_path / "runs" / p / "grade.jsonl", rows)
    mod.cmd_render(tmp_path)
    sec = (tmp_path / "TABLES.md").read_text(encoding="utf-8").split("## 10.")[1]
    assert "12/12 = 100.0%" in sec and "예" in sec  # no negatives -> demoted
