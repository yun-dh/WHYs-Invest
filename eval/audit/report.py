"""Plan 6 audit report tool.

Usage (repo root): api/.venv/bin/python eval/audit/report.py import
  --results FILE --input FILE --kind originals|variants
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit.data import read_jsonl, split_by_partition, write_jsonl  # noqa: E402

_HERE = Path(__file__).resolve().parent


def cmd_import(results: Path, input_: Path, kind: str) -> None:
    parts = split_by_partition(read_jsonl(results), read_jsonl(input_))
    for name, recs in parts.items():
        write_jsonl(_HERE / "runs" / name / f"judge_{kind}.jsonl", recs)
        print(f"{name}: {len(recs)} lines")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("--results", type=Path, required=True)
    imp.add_argument("--input", type=Path, required=True)
    imp.add_argument("--kind", choices=["originals", "variants"], required=True)
    args = ap.parse_args(argv)
    cmd_import(args.results, args.input, args.kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
