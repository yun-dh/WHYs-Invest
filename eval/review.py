"""Blind review of the eval set.

api/.venv/bin/python eval/review.py make [--split dev|test] [--out PATH]
    Writes a sheet (default eval/data/review.md) of unreviewed rows WITHOUT the draft labels.
api/.venv/bin/python eval/review.py apply [--sheet PATH]
    Merges the labels you filled in as human_label, sets reviewed=true, prints the
    draft-vs-human disagreement rate (report it with the results).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from whypoint.judge.review import agreement_report, apply_sheet, make_sheet  # noqa: E402

_DATA = Path(__file__).resolve().parent / "data"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--split", choices=("dev", "test"))
    mk.add_argument("--first", default="", help="comma-separated ids to put at the top")
    mk.add_argument("--out", type=Path, default=_DATA / "review.md")
    ap_ = sub.add_parser("apply")
    ap_.add_argument("--sheet", type=Path, default=_DATA / "review.md")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "make":
            n = make_sheet(
                _DATA, args.out, args.split, tuple(i for i in args.first.split(",") if i)
            )
            print(f"wrote {n} rows to {args.out}")
        else:
            r = apply_sheet(_DATA, args.sheet)
            print(
                f"updated {r.updated}, left blank {r.unlabeled}, "
                f"already reviewed (ignored) {r.already_reviewed}"
            )
            print(agreement_report(_DATA))
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
