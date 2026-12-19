"""Plan 6 audit variant builder.

Usage (repo root): api/.venv/bin/python eval/audit/make_variants.py split
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit.data import load_dev, make_split, to_original, write_jsonl  # noqa: E402

_HERE = Path(__file__).resolve().parent
_DATA = _HERE.parent / "data"


def cmd_split() -> None:
    rows = load_dev(_DATA)
    split = make_split(rows)
    text = json.dumps(split, ensure_ascii=False, indent=1) + "\n"
    (_HERE / "split.json").write_text(text, encoding="utf-8")
    hold = set(split["holdout"])
    write_jsonl(_HERE / "data" / "originals.jsonl",
                (to_original(r, "holdout" if r["id"] in hold else "tuning") for r in rows))
    print(f"dev={len(rows)} holdout={len(hold)} tuning={len(split['tuning'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["split"])
    args = ap.parse_args(argv)
    if args.cmd == "split":
        cmd_split()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
