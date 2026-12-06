"""Export collected disclosures as unlabeled eval candidates (read-only on the database)."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.disclosures.rules import important_label
from whypoint.models import NewsItem, Stock
from whypoint.sources.dart import DartError, DartSource, Disclosure


def export_items(
    session: Session, dart: DartSource, out_path: Path, limit: int | None, max_chars: int
) -> int:
    """Write {id, stock_code, title, body} JSONL, newest first; returns rows written.

    Uses the stored body_text, else fetches it from DART. Never writes to or commits the
    database. Items whose body cannot be fetched or is empty are skipped and counted on stderr.
    """
    stmt = select(NewsItem).order_by(NewsItem.published_at.desc(), NewsItem.id)
    if limit is not None:
        stmt = stmt.limit(limit)
    written = 0
    skipped = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for item in session.scalars(stmt):
            text = item.body_text
            if not text:
                try:
                    text = dart.document_text(item.content_hash.removeprefix("dart:"))
                except DartError:
                    text = ""
            text = (text or "")[:max_chars]
            if not text.strip():
                skipped += 1
                continue
            row = {
                "id": item.id,
                "stock_code": item.stock_code,
                "title": item.title,
                "body": text,
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    print(f"exported {written} items, skipped {skipped} (no body)", file=sys.stderr)
    return written


# Titles worth judging against a buy reason. Routine filings (insider/major-holder reports,
# group status) are almost always "unrelated", so they are excluded to leave room for weaken cases.
_NOISE = ("소유상황보고서", "대량보유", "기업집단", "주주명부", "의결권대리행사")
_EXTRA = (
    "영업(잠정)실적", "손익구조", "소송", "합병", "분할", "자기주식", "신규시설투자",
    "타법인주식", "전환사채", "신주인수권", "투자판단관련", "횡령", "배임", "조회공시",
)  # fmt: skip
_WINDOW_DAYS = 60  # DART list.json is fetched one page (100 rows) per call


def _interest(title: str) -> int:
    """2 = rule-important, 1 = other informative, 0 = skip."""
    squeezed = "".join(title.split())
    if any(n in squeezed for n in _NOISE):
        return 0
    if important_label(title):
        return 2
    return 1 if any(e in squeezed for e in _EXTRA) else 0


def export_universe(
    session: Session,
    dart: DartSource,
    codes: list[str],
    start: date,
    end: date,
    out_path: Path,
    per_stock: int,
    max_chars: int,
) -> int:
    """Write {id, stock_code, title, body} JSONL for informative disclosures of `codes`.

    Per stock, rule-important titles come first, then other informative ones, newest first,
    up to per_stock. id is the DART rcept_no. Read-only; stocks without a dart_corp_code or
    whose DART list fails, and disclosures without a body, are skipped and counted on stderr.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    written = skipped = no_corp = 0
    with out_path.open("w", encoding="utf-8") as f:
        for code in codes:
            stock = session.get(Stock, code)
            if stock is None or not stock.dart_corp_code:
                no_corp += 1
                continue
            found: dict[str, Disclosure] = {}
            window_start = start
            try:
                while window_start <= end:
                    window_end = min(window_start + timedelta(days=_WINDOW_DAYS - 1), end)
                    for d in dart.disclosures(stock.dart_corp_code, window_start, window_end):
                        if start <= d.rcept_date <= end:
                            found[d.rcept_no] = d
                    window_start = window_end + timedelta(days=1)
            except DartError:
                skipped += 1
                continue
            ranked = sorted(
                (d for d in found.values() if _interest(d.report_nm)),
                key=lambda d: (-_interest(d.report_nm), -d.rcept_date.toordinal(), d.rcept_no),
            )
            taken = 0
            for d in ranked:
                if taken >= per_stock:
                    break
                try:
                    text = dart.document_text(d.rcept_no)
                except DartError:
                    text = ""
                text = (text or "")[:max_chars]
                if not text.strip():
                    skipped += 1
                    continue
                row = {"id": d.rcept_no, "stock_code": code, "title": d.report_nm, "body": text}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                written += 1
                taken += 1
    print(
        f"exported {written} items, skipped {skipped} (no body/list), "
        f"{no_corp} stocks without corp_code",
        file=sys.stderr,
    )
    return written
