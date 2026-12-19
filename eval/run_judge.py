"""Run the reason judge once per (row, repeat) for the Plan 6 audit (one JSONL line per attempt).

Usage (repo root, api venv):
  api/.venv/bin/python eval/run_judge.py --input eval/audit/data/originals.jsonl \
      --out eval/audit/work/runs.jsonl --model <id> --repeat 3 [--resume PRIOR] [--dry-run]
Thin shim: all logic and guards live in whypoint.audit.runner (so pytest covers them).
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from whypoint.audit.runner import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(env=os.environ))
