"""Plan 6 audit grader batches.

Usage (repo root): api/.venv/bin/python eval/audit/grade.py build | accept
  build:  runs/*/judge_*.jsonl -> work/grade_batch_NN.jsonl + work/grade_key.jsonl
  accept: work/grade_batch_NN(.out).jsonl + key -> runs/{tuning,holdout}/grade.jsonl
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit.data import read_jsonl, write_jsonl  # noqa: E402
from whypoint.audit.grade import accept_grades, build_items, grade_batches  # noqa: E402
from whypoint.audit.score import latest_ok  # noqa: E402

_HERE = Path(__file__).resolve().parent
PARTS = ("tuning", "holdout")


def build(root: Path = _HERE, size: int = 10) -> None:
    recs = [r for p in PARTS for k in ("originals", "variants")
            for r in read_jsonl(root / "runs" / p / f"judge_{k}.jsonl")]
    items, key = build_items(read_jsonl(root / "data" / "originals.jsonl"),
                             read_jsonl(root / "data" / "variants.jsonl"), latest_ok(recs))
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    for f in work.glob("grade_batch_[0-9][0-9].jsonl"):  # exact pattern: never *.out.jsonl
        f.unlink()
    batches = grade_batches(items, key, size)
    for n, b in enumerate(batches):
        write_jsonl(work / f"grade_batch_{n:02d}.jsonl", b)
    write_jsonl(work / "grade_key.jsonl", key)
    print(f"{len(items)} items in {len(batches)} batches")


def accept(root: Path = _HERE) -> None:
    work = root / "work"
    key = {k["gid"]: k for k in read_jsonl(work / "grade_key.jsonl")}
    rows: dict[str, list[dict]] = {p: [] for p in PARTS}
    for f in sorted(work.glob("grade_batch_[0-9][0-9].jsonl")):
        out = f.with_suffix(".out.jsonl")
        if not out.exists():
            raise SystemExit(f"missing {out.name}")
        for g in accept_grades(read_jsonl(f), read_jsonl(out)):
            k = key[g["gid"]]
            meta = {x: k[x] for x in ("role", "result_id", "repeat", "partition")}
            rows[k["partition"]].append({**g, **meta})
    for p, rs in rows.items():
        write_jsonl(root / "runs" / p / "grade.jsonl", rs)
        print(f"{p}: {len(rs)} grades")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["build", "accept"])
    args = ap.parse_args(argv)
    build() if args.cmd == "build" else accept()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
