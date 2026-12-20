"""Plan 6 audit report tool.

Usage (repo root): api/.venv/bin/python eval/audit/report.py import
  --results FILE --input FILE --kind originals|variants
       api/.venv/bin/python eval/audit/report.py render  (TABLES.md, misses.jsonl)
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit.data import read_jsonl, split_by_partition, write_jsonl  # noqa: E402
from whypoint.audit.grade import grader_validity  # noqa: E402
from whypoint.audit.score import (  # noqa: E402
    latest_ok,
    orig_candidates,
    outcomes,
    render_tables,
    tuning_misses,
)

_HERE = Path(__file__).resolve().parent


def cmd_import(results: Path, input_: Path, kind: str) -> None:
    parts = split_by_partition(read_jsonl(results), read_jsonl(input_))
    for name, recs in parts.items():
        write_jsonl(_HERE / "runs" / name / f"judge_{kind}.jsonl", recs)
        print(f"{name}: {len(recs)} lines")


def cmd_render(root: Path = _HERE) -> None:
    def runs(kind: str) -> list[dict]:
        return [
            r
            for p in ("tuning", "holdout")
            for r in read_jsonl(root / "runs" / p / f"judge_{kind}.jsonl")
        ]

    originals = read_jsonl(root / "data" / "originals.jsonl")
    variants = read_jsonl(root / "data" / "variants.jsonl")
    discards = json.loads((root / "data" / "discards.json").read_text(encoding="utf-8"))
    orig_recs, var_recs = runs("originals"), runs("variants")
    orig_ok = latest_ok(orig_recs)
    outs = outcomes(
        variants, latest_ok(var_recs), orig_candidates(orig_ok, [o["id"] for o in originals])
    )
    files = [root / "runs" / p / "grade.jsonl" for p in ("tuning", "holdout")]
    grades = [g for f in files for g in read_jsonl(f)] if all(f.exists() for f in files) else None
    validity = None if grades is None else grader_validity(grades, grades)
    text = render_tables(outs, originals, orig_ok, orig_recs + var_recs, discards, validity)
    (root / "TABLES.md").write_text(text, encoding="utf-8")
    write_jsonl(root / "runs" / "tuning" / "misses.jsonl", tuning_misses(outs))
    print(f"TABLES.md written; tuning misses: {len(tuning_misses(outs))}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("--results", type=Path, required=True)
    imp.add_argument("--input", type=Path, required=True)
    imp.add_argument("--kind", choices=["originals", "variants"], required=True)
    sub.add_parser("render")
    args = ap.parse_args(argv)
    if args.cmd == "render":
        cmd_render()
    else:
        cmd_import(args.results, args.input, args.kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
