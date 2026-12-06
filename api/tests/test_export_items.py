import json
from datetime import date

from sqlalchemy import select

from tests.conftest import FakeDart
from whypoint.judge.export import export_items
from whypoint.models import NewsItem
from whypoint.sources.dart import DartError


def _item(session, n, *, body=None, published=date(2026, 12, 1), title=None):
    item = NewsItem(
        id=f"n{n}",
        source="dart",
        stock_code="005930",
        title=title or f"공시 {n}",
        url=f"https://dart.example/{n}",
        published_at=published,
        body_text=body,
        content_hash=f"dart:R{n}",
    )
    session.add(item)
    session.commit()
    return item


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_writes_one_row_per_item_with_exact_keys(session, tmp_path):
    _item(session, 1)
    _item(session, 2, body="저장된 본문")
    dart = FakeDart(documents={"R1": "가져온 본문"})
    out = tmp_path / "items.jsonl"

    assert export_items(session, dart, out, None, 100) == 2

    rows = _rows(out)
    assert {tuple(r) for r in rows} == {("id", "stock_code", "title", "body")}
    assert {r["id"]: r["body"] for r in rows} == {"n1": "가져온 본문", "n2": "저장된 본문"}
    assert "공시 1" in out.read_text(encoding="utf-8")  # ensure_ascii=False


def test_bodies_truncated_to_max_chars(session, tmp_path):
    _item(session, 1, body="가" * 50)
    _item(session, 2)
    dart = FakeDart(documents={"R2": "나" * 50})
    out = tmp_path / "items.jsonl"

    export_items(session, dart, out, None, 10)

    assert all(len(r["body"]) == 10 for r in _rows(out))


def test_stored_body_used_without_dart_call(session, tmp_path):
    _item(session, 1, body="저장")
    dart = FakeDart()

    export_items(session, dart, tmp_path / "items.jsonl", None, 100)

    assert dart.document_calls == []


def test_dart_error_and_empty_items_skipped_not_counted(session, tmp_path, capsys):
    _item(session, 1)
    _item(session, 2)
    _item(session, 3)
    dart = FakeDart(documents={"R1": DartError("boom"), "R2": "  \n", "R3": "ok"})
    out = tmp_path / "items.jsonl"

    assert export_items(session, dart, out, None, 100) == 1

    assert [r["id"] for r in _rows(out)] == ["n3"]
    assert "skipped 2" in capsys.readouterr().err


def test_limit_caps_rows_newest_first(session, tmp_path):
    _item(session, 1, body="a", published=date(2026, 11, 1))
    _item(session, 2, body="b", published=date(2026, 12, 3))
    _item(session, 3, body="c", published=date(2026, 12, 2))
    out = tmp_path / "items.jsonl"

    assert export_items(session, FakeDart(), out, 2, 100) == 2

    assert [r["id"] for r in _rows(out)] == ["n2", "n3"]


def test_database_unchanged_and_parent_dir_created(session, tmp_path):
    _item(session, 1)
    dart = FakeDart(documents={"R1": "본문"})
    out = tmp_path / "nested" / "dir" / "items.jsonl"

    export_items(session, dart, out, None, 100)

    assert out.exists()
    session.expire_all()
    assert session.scalars(select(NewsItem)).one().body_text is None
    assert not session.dirty and not session.new


def test_universe_picks_informative_titles_important_first(session, tmp_path):
    from whypoint.judge.export import export_universe
    from whypoint.models import Stock
    from whypoint.sources.dart import Disclosure

    session.add(Stock(code="005930", name="삼성전자", market="KOSPI", dart_corp_code="C1"))
    session.add(Stock(code="000660", name="SK하이닉스", market="KOSPI", dart_corp_code=None))
    session.commit()

    def d(n, title, day):
        return Disclosure(f"R{n}", title, date(2026, 6, day), f"u{n}")

    dart = FakeDart(
        by_corp={
            "C1": [
                d(1, "임원ㆍ주요주주특정증권등소유상황보고서", 1),
                d(2, "영업(잠정)실적(공정공시)", 2),
                d(3, "단일판매ㆍ공급계약해지", 3),
                d(4, "[기재정정]단일판매ㆍ공급계약체결", 4),
            ]
        },
        documents={"R2": "실적 본문", "R3": "해지 본문"},  # R4 has no body
    )
    out = tmp_path / "u.jsonl"

    n = export_universe(
        session, dart, ["005930", "000660"], date(2026, 1, 1), date(2026, 12, 1), out, 2, 100
    )

    rows = _rows(out)
    assert n == 2
    assert [r["id"] for r in rows] == ["R3", "R2"]  # important first; noise R1 never fetched
    assert "R1" not in dart.document_calls
    assert {tuple(r) for r in rows} == {("id", "stock_code", "title", "body")}
