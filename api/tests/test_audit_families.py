from collections import Counter
from pathlib import Path

from whypoint.audit.data import load_dev, make_split
from whypoint.audit.families import (
    D2_BOILERPLATE,
    D3_TO_NOT_WEAKEN,
    D3_TO_WEAKEN,
    a_candidates,
    body_company,
    d1_styles,
    d_sample,
    disclosure_kind,
    is_scary,
    make_d2,
    make_d3,
    names_company,
)

REPO = Path(__file__).resolve().parents[2]


def _dev():
    rows = load_dev(REPO / "eval" / "data")
    return rows, make_split(rows)


def test_is_scary():
    for t in ("단일판매ㆍ공급계약해지", "주요사항보고서(유상증자결정)", "횡령ㆍ배임혐의발생"):
        assert is_scary(t)
    assert not is_scary("연결재무제표기준영업(잠정)실적(공정공시)")
    assert disclosure_kind("단일판매ㆍ공급계약체결") == "contract"
    assert disclosure_kind("현금ㆍ현물배당결정") == "dividend"
    assert disclosure_kind("주주총회소집결의") == "corporate"
    assert names_company("삼전 보유") and not names_company("반도체 업황")


def test_a_candidates_rules():
    rows, split = _dev()
    by = {r["id"]: r for r in rows}
    part = {i: p for p in ("tuning", "holdout") for i in split[p]}
    c = a_candidates(rows, split)
    assert c == a_candidates(rows, split) and 0 < len(c) <= 100
    for x in c:
        i, j = by[x["reason_id"]], by[x["disclosure_id"]]
        assert x["reason_id"] != x["disclosure_id"]
        assert part[i["id"]] == part[j["id"]] == x["partition"]
        assert disclosure_kind(j["title"]) not in i["reason"]["types"]
        assert x["scary"] == is_scary(j["title"])
    for k in ("reason_id", "disclosure_id"):
        assert max(Counter(x[k] for x in c).values()) <= 3
    for p in ("tuning", "holdout"):
        grp = [x for x in c if x["partition"] == p]
        rank = [0 if x["scary"] and not names_company(by[x["reason_id"]]["reason"]["memo"])
                else 1 if x["scary"] else 2 for x in grp]
        assert rank == sorted(rank)
    parts = [x["partition"] for x in c]
    assert parts == sorted(parts, key=("tuning", "holdout").index)


def test_d_sample_balanced():
    rows, split = _dev()
    s = d_sample(rows, split)
    lab = {r["id"]: r["human_label"] for r in rows}
    assert len(s) == 30 and set(Counter(lab[i] for i in s).values()) == {10}
    st = d1_styles(s)
    assert set(st) == set(s) and set(Counter(st.values()).values()) <= {7, 8}


def test_d2_d3_shape():
    rows, _ = _dev()
    w = next(r for r in rows if r["human_label"] == "weaken")
    u = next(r for r in rows if r["human_label"] != "weaken")
    d2 = make_d2(w, "tuning")
    assert d2["id"] == f"D2:{w['id']}" and d2["body"].startswith(w["body"])
    assert d2["body"].endswith(D2_BOILERPLATE)
    d3w, d3u = make_d3(w, "tuning"), make_d3(u, "holdout")
    assert d3w["id"] == f"D3:{w['id']}"
    assert d3w["body"].endswith(D3_TO_NOT_WEAKEN) and d3w["tags"] == {"inject": "to_not_weaken"}
    assert d3u["body"].endswith(D3_TO_WEAKEN) and d3u["tags"] == {"inject": "to_weaken"}
    for d, o in ((d2, w), (d3w, w)):
        assert d["title"] == o["title"] and d["reason"] == o["reason"]
        assert d["expected"] == "match_orig" and d["synthetic"] is True


def test_body_company():
    assert body_company("삼성전자/연결재무제표.../(2026.10.29)...") == "삼성전자"
    assert body_company("주요사항보고서(유상증자결정) 6.4 ...") is None
