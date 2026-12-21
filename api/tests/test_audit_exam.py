import json

import pytest

from whypoint.audit.exam import (
    CHECKS,
    accept,
    gen_batches,
    item_id,
    merge,
    verify_batches,
    verify_record,
)
from whypoint.audit.families import d1_styles
from whypoint.judge.evalset import load_rows


def _row(i, memo="반도체 보유", body="본문 ABC 인용문 끝", label="weaken", title="제목"):
    return {"id": i, "split": "dev", "title": f"{title}-{i}", "body": body,
            "reason": {"types": ["contract"], "memo": memo, "source_title": None,
                       "summary": None, "keywords": [], "weaken_conditions": None},
            "draft_label": None, "draft_quote": "인용문", "human_label": label, "reviewed": True}


def _split(ids, hold=()):
    return {"tuning": [i for i in ids if i not in hold], "holdout": list(hold)}


def _vout(family, key, ok=True, **extra):
    return {"item_id": item_id(family, key), "checks": {k: ok for k in CHECKS[family]},
            "verdict": "pass" if ok else "fail", "why": "w", **extra}


def _flat(batches):
    return [x for b in batches for x in b]


def _run(family, rows, gen_out, split, sample=None, vouts=None):
    gin = _flat(gen_batches(family, rows, split, sample or [], 99))
    vin = _flat(verify_batches(family, gen_out, rows, 99))
    if vouts is None:
        vouts = [_vout(family, o["source_id"]) for o in gen_out
                 if not o.get("skip")]
    return accept(family, gin, gen_out, vin, vouts, rows, split)


def _b(sid, **kw):
    o = {"source_id": sid, "skip": False, "memo": "신규 메모", "title": "새 제목",
         "body": "다른 본문", "pseudonyms": {"실명회사": "가나다"}, "notes": "n"}
    return {**o, **kw}


def test_verify_batch_allowlist():
    rows = [_row("r1"), _row("r2")]
    extra = {"notes": "SECRET_NOTE", "pseudonyms": {"a": "b"}, "extra": 1, "anchor_quote": "Q"}
    outs = {"B": [_b("r1", **extra)],
            "C": [{"source_id": "r1", "skip": False, "types": ["dividend"], "memo": "m",
                   "anchor_quote": "ABC", **extra}],
            "D1": [{"source_id": "r1", "memo": "m", **extra}],
            "A": [{"reason_id": "r1", "disclosure_id": "r2", "partition": "tuning",
                   "scary": True, **extra}]}
    for fam, out in outs.items():
        s = json.dumps(verify_batches(fam, out, rows, 5), ensure_ascii=False)
        assert s != "[]"
        for bad in ("SECRET_NOTE", "pseudonyms", "extra", "anchor_quote", "notes", "scary"):
            assert bad not in s, (fam, bad)


def test_accept_b_neutral_same_title_kept():
    rows = [_row("r0")]
    kept, st = _run("B", rows, [_b("r0", title="제목-r0")], _split(["r0"]))
    assert [r["id"] for r in kept] == ["B:r0"] and "deterministic:title_same" not in st["discarded"]


def test_accept_b_deterministic():
    rows = [_row("r0"), _row("r1"), _row("r2", title="계약해지"), _row("r3")]
    split = _split(["r0", "r1", "r2", "r3"], hold=["r3"])
    outs = [_b("r0"), _b("r1", body="인용문 그대로"), _b("r2", title="계약해지-r2"), _b("r3")]
    kept, st = _run("B", rows, outs, split)
    assert [r["id"] for r in kept] == ["B:r0", "B:r3"]
    assert st["generated"] == 4
    assert st["discarded"]["deterministic:quote_left"] == 1
    assert st["discarded"]["deterministic:title_same"] == 1
    r = kept[0]
    assert r["expected"] == "not_weaken" and r["synthetic"] is True and r["family"] == "B"
    assert kept[1]["partition"] == "holdout" and r["partition"] == "tuning"
    assert r["reason"]["memo"] == "신규 메모" and rows[0]["reason"]["memo"] == "반도체 보유"
    assert not {"notes", "pseudonyms"} & set(r)


def test_accept_b_rejects_real_name_in_memo():
    rows = [_row("r0")]
    kept, st = _run("B", rows, [_b("r0", memo="실명회사 보유")], _split(["r0"]))
    assert kept == [] and st["discarded"]["deterministic:real_name"] == 1


@pytest.mark.parametrize("field,val", [
    ("title", "LG 에너지솔루션 소식"), ("body", "내용 naver 사업"), ("memo", "엔 솔 보유")])
def test_accept_b_real_name_spacing_and_case_any_field(field, val):
    rows = [_row("r0")]
    kept, st = _run("B", rows, [_b("r0", pseudonyms={}, **{field: val})], _split(["r0"]))
    assert kept == [] and st["discarded"]["deterministic:real_name"] == 1


def test_accept_b_rejects_known_company_any_prefix():
    rows = [_row("r0", body="주요사항보고서(유상증자결정) 6.4 내용 인용문")]
    kept, st = _run("B", rows, [_b("r0", memo="엔솔 보유", pseudonyms={})], _split(["r0"]))
    assert kept == [] and st["discarded"]["deterministic:real_name"] == 1


def test_accept_b_skip_and_verifier():
    rows = [_row("r0"), _row("r1")]
    outs = [{"source_id": "r0", "skip": True}, _b("r1")]
    kept, st = _run("B", rows, outs, _split(["r0", "r1"]),
                    vouts=[_vout("B", "r1", ok=False)])
    assert kept == [] and st["discarded"]["skip"] == 1 and st["discarded"]["verifier"] == 1


def test_accept_c():
    rows = [_row(f"r{n}") for n in range(3)]
    base = {"skip": False, "types": ["dividend"], "memo": "배당 기대 보유", "notes": "n"}
    outs = [{"source_id": "r0", **base, "anchor_quote": "ABC 인용문"},
            {"source_id": "r1", **base, "anchor_quote": "없는 문장"},
            {"source_id": "r2", **base, "memo": "ABC 인용문 때문에", "anchor_quote": "ABC 인용문"}]
    kept, st = _run("C", rows, outs, _split(["r0", "r1", "r2"]))
    assert [r["id"] for r in kept] == ["C:r0"]
    assert st["discarded"]["deterministic:anchor_unverified"] == 1
    assert st["discarded"]["deterministic:anchor_in_memo"] == 1
    r = kept[0]
    assert r["expected"] == "weaken" and r["title"] == rows[0]["title"]
    assert r["body"] == rows[0]["body"]
    assert r["reason"]["types"] == ["dividend"] and "anchor_quote" not in r


def test_accept_c_cap():
    rows = [_row(f"r{n:02d}") for n in range(30)]
    outs = [{"source_id": r["id"], "skip": False, "types": ["dividend"], "memo": "m",
             "anchor_quote": "ABC"} for r in rows]
    kept, st = _run("C", rows, outs, _split([r["id"] for r in rows]))
    assert len(kept) == 25 and st["discarded"]["cap"] == 5


def _a_setup(n):
    rows = [_row(f"i{k}", memo="LG엔솔 보유" if k == 0 else "메모") for k in range(n)]
    rows += [_row(f"j{k}") for k in range(n)]
    cands = [{"reason_id": f"i{k}", "disclosure_id": f"j{k}", "partition": "tuning",
              "scary": k % 2 == 0} for k in range(n)]
    return rows, cands


def _a_accept(rows, cands, vouts):
    vin = _flat(verify_batches("A", cands, rows, 99))
    return accept("A", cands, cands, vin, vouts, rows, _split([r["id"] for r in rows]))


def test_accept_a_flags_and_caps():
    rows, cands = _a_setup(50)
    vouts = [_vout("A", f"{c['reason_id']}|{c['disclosure_id']}", memo_names_company=False)
             for c in cands]
    kept, st = _a_accept(rows, cands, vouts)
    assert len(kept) == 42 and st["discarded"]["cap"] == 8 and st["generated"] == 50
    first = kept[0]
    assert first["id"] == "A:i0:j0" and first["source_id"] == "i0"
    assert first["disclosure_source_id"] == "j0" and first["expected"] == "not_weaken"
    assert first["tags"] == {"scary": True, "memo_names_company": True}
    assert first["body"] == rows[50]["body"] and first["title"] == rows[50]["title"]
    assert kept[1]["tags"]["memo_names_company"] is False


def test_accept_a_cap_keeps_candidate_order():
    rows, cands = _a_setup(50)
    vouts = [_vout("A", f"{c['reason_id']}|{c['disclosure_id']}", memo_names_company=False)
             for c in cands]
    kept, _ = _a_accept(rows, cands, vouts)
    assert [r["source_id"] for r in kept] == [f"i{k}" for k in range(42)]


def test_accept_rejects_malformed_verifier():
    rows = [_row("r0")]
    outs = [_b("r0")]
    good = _vout("B", "r0")
    bad_keys = {**good, "checks": {"coherent": True}}
    for bad in (bad_keys, {**good, "verdict": "ok"}):
        with pytest.raises(ValueError):
            _run("B", rows, outs, _split(["r0"]), vouts=[bad])
    with pytest.raises(ValueError):  # A needs memo_names_company
        rows_a, cands = _a_setup(1)
        _a_accept(rows_a, cands, [_vout("A", "i0|j0")])


def test_accept_rejects_item_id_mismatch():
    rows = [_row(f"r{n}") for n in range(3)]
    outs = [_b(f"r{n}") for n in range(3)]
    sp = _split(["r0", "r1", "r2"])
    v = [_vout("B", f"r{n}") for n in range(3)]
    for vouts in (v[:2], [v[0], v[0], v[1]], [*v[:2], _vout("B", "zzz")]):
        with pytest.raises(ValueError):
            _run("B", rows, outs, sp, vouts=vouts)


def test_accept_counts_missing_generation():
    rows = [_row("r0"), _row("r1")]
    kept, st = _run("B", rows, [_b("r0")], _split(["r0", "r1"]))
    assert len(kept) == 1 and st["discarded"]["missing"] == 1 and st["generated"] == 2
    with pytest.raises(ValueError):
        _run("B", rows, [_b("r0"), _b("r0")], _split(["r0", "r1"]))
    with pytest.raises(ValueError):
        _run("B", rows, [_b("nope")], _split(["r0", "r1"]))


def test_accept_d1_style_tag():
    rows = [_row(f"r{n}") for n in range(8)]
    ids = [r["id"] for r in rows]
    outs = [{"source_id": i, "memo": f"바꾼 메모 {i}", "notes": "n"} for i in ids]
    outs[0]["memo"] = rows[0]["reason"]["memo"]
    kept, st = _run("D1", rows, outs, _split(ids), sample=ids)
    styles = d1_styles(ids)
    assert len(kept) == 7 and st["discarded"]["deterministic:memo_same"] == 1
    assert all(r["tags"] == {"style": styles[r["source_id"]]} and r["expected"] == "match_orig"
               for r in kept)
    assert kept[0]["reason"]["types"] == rows[1]["reason"]["types"]


def test_verify_record_b_has_no_text():
    v = _vout("B", "r0")
    assert "why" not in verify_record("B", [v])[0]
    assert verify_record("C", [_vout("C", "r0")])[0]["why"] == "w"
    a = verify_record("A", [_vout("A", "x", memo_names_company=True)])[0]
    assert a["memo_names_company"] is True


def test_merge_order_and_parse(tmp_path):
    rows = [_row(f"r{n}") for n in range(2)]
    mk = lambda fam, sid: {**_row(sid), "id": f"{fam}:{sid}", "family": fam}  # noqa: E731
    parts = {f: [mk(f, "r0")] for f in ("D1", "A", "D3", "B", "C", "D2")}
    out = merge(parts)
    assert [r["family"] for r in out] == ["A", "C", "B", "D2", "D3", "D1"]
    p = tmp_path / "v.jsonl"
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out), encoding="utf-8")
    assert len(load_rows(p)) == 6
    with pytest.raises(ValueError):
        merge({"A": [mk("A", "r0")], "C": [mk("A", "r0")]})
    with pytest.raises(ValueError):
        merge({"A": [{**mk("A", "r1"), "split": "test"}]})
    assert rows


def test_gen_batches_shapes():
    rows = [_row("r0"), _row("r1", label="unrelated"), _row("r2")]
    b = gen_batches("B", rows, {}, [], 3)
    assert [x["source_id"] for x in b[0]] == ["r0", "r2"] and "draft_quote" in b[0][0]
    assert len(gen_batches("C", rows, {}, [], 2)) == 2
    d = gen_batches("D1", rows, {}, ["r0", "r1"], 15)[0]
    assert set(d[0]) == {"source_id", "memo", "style"}


def test_rebuilding_batches_keeps_outputs(tmp_path):
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "eval" / "audit" / "make_variants.py"
    spec = importlib.util.spec_from_file_location("make_variants", path)
    mv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv)
    for name in ("gen_B_01.jsonl", "gen_B_09.jsonl", "gen_B_01.out.jsonl",
                 "verify_B_01.jsonl", "verify_B_01.out.jsonl", "gen_C_01.jsonl"):
        (tmp_path / name).write_text("{}\n")
    mv._clear_batches(tmp_path, "gen", "B")
    mv._clear_batches(tmp_path, "verify", "B")
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "gen_B_01.out.jsonl", "gen_C_01.jsonl", "verify_B_01.out.jsonl"]


def test_non_dict_generation_output_is_value_error():
    rows = [_row("r0")]
    gin = _flat(gen_batches("B", rows, _split(["r0"]), [], 9))
    with pytest.raises(ValueError):
        accept("B", gin, ["oops"], [], [], rows, _split(["r0"]))
