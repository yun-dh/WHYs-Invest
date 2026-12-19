"""Plan 6 audit variant builder.

Usage (repo root): api/.venv/bin/python eval/audit/make_variants.py split|deterministic
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit.data import load_dev, make_split, to_original, write_jsonl  # noqa: E402
from whypoint.audit.families import a_candidates, d_sample, make_d2, make_d3  # noqa: E402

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


def cmd_deterministic() -> None:
    rows = load_dev(_DATA)
    split = json.loads((_HERE / "split.json").read_text(encoding="utf-8"))
    part = {i: p for p in ("tuning", "holdout") for i in split[p]}
    by = {r["id"]: r for r in rows}
    cands = a_candidates(rows, split)
    sample = d_sample(rows, split)
    work = _HERE / "work"
    write_jsonl(work / "a_candidates.jsonl", cands)
    (work / "d_sample.json").parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(sample, ensure_ascii=False, indent=1) + "\n"
    (work / "d_sample.json").write_text(text, encoding="utf-8")
    write_jsonl(work / "parts" / "d2.jsonl", (make_d2(by[i], part[i]) for i in sample))
    write_jsonl(work / "parts" / "d3.jsonl", (make_d3(by[i], part[i]) for i in sample))
    print(f"a_candidates={len(cands)} d_sample={len(sample)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["split", "deterministic"])
    args = ap.parse_args(argv)
    if args.cmd == "split":
        cmd_split()
    else:
        cmd_deterministic()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
