"""Plan 6 audit variant builder.

Usage (repo root): api/.venv/bin/python eval/audit/make_variants.py
  split | deterministic | gen-batches --family B|C|D1 | verify-batches --family A|B|C|D1
  | accept --family A|B|C|D1 | merge
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from whypoint.audit import exam  # noqa: E402
from whypoint.audit.data import (  # noqa: E402
    load_dev,
    make_split,
    read_jsonl,
    to_original,
    write_jsonl,
)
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


def _clear_batches(work: Path, kind: str, fam: str) -> None:
    """Delete stale batch inputs only; the exact glob must not match *.out.jsonl outputs."""
    for f in work.glob(f"{kind}_{fam}_[0-9][0-9].jsonl"):
        f.unlink()


def _read_all(work: Path, pattern: str) -> list[dict]:
    return [r for f in sorted(work.glob(pattern)) for r in read_jsonl(f)]


def _context() -> tuple[list[dict], dict, Path]:
    return (load_dev(_DATA), json.loads((_HERE / "split.json").read_text(encoding="utf-8")),
            _HERE / "work")


def cmd_gen_batches(fam: str) -> None:
    rows, split, work = _context()
    sample = json.loads((work / "d_sample.json").read_text(encoding="utf-8"))
    batches = exam.gen_batches(fam, rows, split, sample, exam.GEN_SIZE[fam])
    _clear_batches(work, "gen", fam)
    for n, b in enumerate(batches, 1):
        write_jsonl(work / f"gen_{fam}_{n:02d}.jsonl", b)
    print(f"{fam}: {sum(map(len, batches))} items in {len(batches)} batches")


def cmd_verify_batches(fam: str) -> None:
    rows, _, work = _context()
    gen = (read_jsonl(work / "a_candidates.jsonl") if fam == "A"
           else _read_all(work, f"gen_{fam}_[0-9][0-9].out.jsonl"))
    batches = exam.verify_batches(fam, gen, rows, exam.VERIFY_SIZE[fam])
    _clear_batches(work, "verify", fam)
    for n, b in enumerate(batches, 1):
        write_jsonl(work / f"verify_{fam}_{n:02d}.jsonl", b)
    (work / f"verify_{fam}_map.json").write_text(
        json.dumps(exam.item_map(fam, gen, rows), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(f"{fam}: {sum(map(len, batches))} items in {len(batches)} batches")


def cmd_accept(fam: str) -> None:
    rows, split, work = _context()
    if fam == "A":
        gin = gout = read_jsonl(work / "a_candidates.jsonl")
    else:
        gin = _read_all(work, f"gen_{fam}_[0-9][0-9].jsonl")
        gout = _read_all(work, f"gen_{fam}_[0-9][0-9].out.jsonl")
    vin: list[dict] = []
    vout: list[dict] = []
    for f in sorted(work.glob(f"verify_{fam}_[0-9][0-9].jsonl")):
        out_file = f.with_suffix(".out.jsonl")
        b_in, b_out = read_jsonl(f), read_jsonl(out_file) if out_file.exists() else []
        try:
            exam.check_verifier(fam, b_in, b_out)
        except ValueError as e:
            raise SystemExit(f"{out_file.name}: rejected ({e}); redo with a new verifier") from None
        vin += b_in
        vout += b_out
    kept, stats = exam.accept(fam, gin, gout, vin, vout, rows, split)
    write_jsonl(work / "parts" / f"{fam}.jsonl", kept)
    (work / "parts" / f"{fam}.stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_jsonl(_HERE / "verify" / f"{fam}.jsonl", exam.verify_record(fam, vout))
    print(f"{fam}: kept {len(kept)} of {stats['generated']}; discarded {stats['discarded']}")


def cmd_merge() -> None:
    work = _HERE / "work" / "parts"
    parts = {f.stem.upper() if f.stem in ("d2", "d3") else f.stem: read_jsonl(f)
             for f in sorted(work.glob("*.jsonl"))}
    rows = exam.merge(parts)
    counts = {f: len(v) for f, v in parts.items()}
    print(f"rows={len(rows)} {counts}")
    if len(rows) > 240:
        raise SystemExit(f"{len(rows)} rows exceeds the 240-call variants budget")
    discards = {f.name.removesuffix(".stats.json"): json.loads(f.read_text(encoding="utf-8"))
                for f in sorted(work.glob("*.stats.json"))}
    write_jsonl(_HERE / "data" / "variants.jsonl", rows)
    (_HERE / "data" / "discards.json").write_text(
        json.dumps(discards, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["split", "deterministic", "gen-batches", "verify-batches",
                                 "accept", "merge"])
    ap.add_argument("--family", choices=["A", "B", "C", "D1"])
    args = ap.parse_args(argv)
    if args.cmd in ("gen-batches", "verify-batches", "accept") and not args.family:
        ap.error("--family is required")
    {"split": cmd_split, "deterministic": cmd_deterministic, "merge": cmd_merge,
     "gen-batches": lambda: cmd_gen_batches(args.family),
     "verify-batches": lambda: cmd_verify_batches(args.family),
     "accept": lambda: cmd_accept(args.family)}[args.cmd]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
