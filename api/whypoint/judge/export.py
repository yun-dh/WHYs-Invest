"""Export collected disclosures as unlabeled eval candidates (read-only on the database)."""

import json
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from whypoint.models import NewsItem
from whypoint.sources.dart import DartError, DartSource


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
