"""Export collected disclosures to eval/data/items.jsonl (unlabeled candidates).

Usage (repo root, api venv):  api/.venv/bin/python eval/export_items.py [--out PATH] [--limit N]
   or:  ... --codes 005930,000660 [--per-stock 20] [--days 365]
Needs DATABASE_URL and DART_API_KEY exported in the shell (a .env file is only read from the
current directory, so `api/.env` works only if you run from api/). Read-only on the database.
Keys are never printed. items.jsonl is local scratch: do not commit it.
"""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from sqlalchemy.orm import sessionmaker  # noqa: E402

from whypoint.core.config import Settings, get_settings  # noqa: E402
from whypoint.core.db import make_engine  # noqa: E402
from whypoint.judge.export import export_items, export_universe  # noqa: E402
from whypoint.sources.dart import DartClient  # noqa: E402

_DEFAULT_OUT = Path(__file__).resolve().parent / "data" / "items.jsonl"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export disclosures as unlabeled eval items.")
    ap.add_argument("--out", type=Path, default=_DEFAULT_OUT)
    ap.add_argument("--limit", type=int, default=None, help="max rows to write")
    ap.add_argument("--codes", help="comma-separated stock codes (export their DART filings)")
    ap.add_argument("--per-stock", type=int, default=20, help="max rows per stock with --codes")
    ap.add_argument("--days", type=int, default=365, help="look-back window with --codes")
    args = ap.parse_args(argv)

    settings = get_settings()
    if not settings.dart_api_key:
        print("DART_API_KEY is not set; export it in the shell (or run from api/ with a .env).")
        return 1
    if settings.database_url == Settings.model_fields["database_url"].default:
        print("DATABASE_URL is not set; export it in the shell (or run from api/ with a .env).")
        return 1
    dart = DartClient(settings.dart_api_key, timeout=30.0)
    factory = sessionmaker(make_engine(settings.database_url))
    with factory() as session:
        if args.codes:
            codes = [c.strip() for c in args.codes.split(",") if c.strip()]
            end = date.today()
            count = export_universe(
                session, dart, codes, end - timedelta(days=args.days), end, args.out,
                args.per_stock, settings.doc_max_chars,
            )  # fmt: skip
        else:
            count = export_items(session, dart, args.out, args.limit, settings.doc_max_chars)
    print(f"wrote {count} items to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
