"""Run the reason judge over the labeled eval set and print scores.

Usage (repo root, api venv):  api/.venv/bin/python eval/run_eval.py --split dev --model <id>
Thin script: argparse, loop, print. All scoring lives in whypoint.judge.metrics.
"""

import argparse
import os
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from whypoint.judge.core import judge_text  # noqa: E402
from whypoint.judge.evalset import load_dir, usable  # noqa: E402
from whypoint.judge.llm import LlmError, make_llm  # noqa: E402
from whypoint.judge.metrics import score  # noqa: E402

_DEFAULT_DATA = Path(__file__).resolve().parent / "data"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evaluate the reason judge on the labeled eval set.")
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--data", type=Path, default=_DEFAULT_DATA, help="dir of *.jsonl eval files")
    ap.add_argument("--model", required=True, help="model id to judge with")
    args = ap.parse_args(argv)

    provider = os.environ.get("LLM_PROVIDER", "anthropic")
    llm = make_llm(provider, os.environ.get("ANTHROPIC_API_KEY"), os.environ.get("OPENAI_API_KEY"))
    if llm is None:
        print(f"No API key for provider {provider}; export it and retry.", file=sys.stderr)
        return 2
    if args.split == "test":
        print(
            "WARNING: the test split must only be run for the 3b decision. "
            "Do not tune prompts or thresholds on it.",
            file=sys.stderr,
        )

    try:
        rows = load_dir(args.data)
    except ValueError as e:
        print(f"eval data error: {e}", file=sys.stderr)
        return 2
    rows = usable(rows, args.split)
    if not rows:
        print(f"no usable rows for split={args.split} under {args.data}", file=sys.stderr)
        return 1

    pairs, latencies, errors = [], [], []
    for row in rows:
        t0 = time.perf_counter()
        try:
            verdict = judge_text(llm, args.model, row.reason, row.title, row.body)
        except LlmError as e:
            errors.append((row.id, str(e)))
            continue
        latencies.append(time.perf_counter() - t0)
        pairs.append((row.human_label, verdict))

    print(f"split={args.split} model={args.model} usable={len(rows)} scored={len(pairs)}")
    print(f"LlmError rows (excluded): {len(errors)}")
    for rid, msg in errors:
        print(f"  {rid}: {msg}")
    print("gold class counts:", dict(Counter(r.human_label for r in rows)))
    with_draft = [r for r in rows if r.draft_label is not None]
    disagree = sum(1 for r in with_draft if r.draft_label != r.human_label)
    print(
        f"draft vs human disagreement: {disagree}/{len(with_draft)} "
        f"({disagree / len(with_draft):.1%}); rows without draft: {len(rows) - len(with_draft)}"
        if with_draft
        else f"draft vs human disagreement: n/a (rows without draft: {len(rows)})"
    )
    print(score(pairs, latencies))
    return 0


if __name__ == "__main__":
    sys.exit(main())
