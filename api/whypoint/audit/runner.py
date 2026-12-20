"""Plan 6 audit: per-row judge runner. The only code in the plan that spends money, so every
guard (call cap, resume accounting, auth/consecutive-error abort, dev-only) lives here."""

import argparse
import json
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

import anthropic
import openai

from whypoint.judge.core import JUDGE_PROMPT_VERSION, judge_text, load_prompt
from whypoint.judge.evalset import EvalRow, load_rows
from whypoint.judge.llm import AnthropicLlm, LlmClient, LlmError, OpenAiLlm
from whypoint.judge.verify import is_candidate

HARD_CAP = 450
MAX_CONSECUTIVE_ERRORS = 5
OUTPUT_TOKENS_PER_CALL = 165
WORST_OUTPUT_TOKENS_PER_CALL = 3072  # OpenAiLlm max_completion_tokens: 1024 + 2048 headroom
# 2026-12-11 dev run: 131,000 input tokens / 220,052 input_chars summed over the 67 dev rows
# (input_chars below, judge_v1 prompt) = 0.5953.
TOKENS_PER_CHAR = 0.5953
_PROGRESS_EVERY = 20


def make_client(provider: str, env: Mapping[str, str]) -> LlmClient | None:
    """Same provider rule as make_llm, but SDK retries off: one timeout must not bill twice."""
    if provider == "openai":
        key = env.get("OPENAI_API_KEY")
        sdk = openai.OpenAI(api_key=key, timeout=30.0, max_retries=0) if key else None
        return OpenAiLlm(key, client=sdk) if key else None
    key = env.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    return AnthropicLlm(key, client=anthropic.Anthropic(api_key=key, timeout=30.0, max_retries=0))


def input_chars(row: EvalRow, prompt: str) -> int:
    return len(prompt) + len(row.reason.memo or "") + len(row.title) + len(row.body) + 200


def plan_calls(rows: list[EvalRow], repeat: int, prior: list[dict]) -> list[tuple[EvalRow, int]]:
    """Repeat-major order; (id, repeat) pairs with a successful prior line are skipped."""
    done = {(p["id"], p["repeat"]) for p in prior if p.get("error") is None}
    return [(r, k) for k in range(repeat) for r in rows if (r.id, k) not in done]


@dataclass
class RunSummary:
    calls: int = 0
    errors: dict[str, int] = field(default_factory=dict)
    input_tokens: int = 0
    output_tokens: int = 0
    aborted: str | None = None


def execute(
    todo: list[tuple[EvalRow, int]], llm: LlmClient, model: str, out: TextIO, budget: int
) -> RunSummary:
    s = RunSummary()
    consecutive = 0
    for row, rep in todo:
        if s.calls >= budget:
            s.aborted = "budget"
            break
        s.calls += 1  # attempts count, errors included
        line = {
            "id": row.id, "repeat": rep, "model": model, "prompt_version": JUDGE_PROMPT_VERSION,
            "label": None, "quote": None, "confidence": None, "rationale": None,
            "quote_verified": None, "candidate": None, "raw_output": None, "input_tokens": None,
            "output_tokens": None, "latency_s": None, "error": None, "status": None,
        }
        auth = False
        t0 = time.perf_counter()
        try:
            v = judge_text(llm, model, row.reason, row.title, row.body)
        except Exception as e:  # noqa: BLE001  # type name only: messages may carry secrets
            line["error"] = type(e).__name__
            if isinstance(e, LlmError):
                line["status"] = e.status_code
                auth = e.is_auth
        else:
            line.update(
                label=v.label, quote=v.quote, confidence=v.confidence, rationale=v.rationale,
                quote_verified=v.quote_verified,
                candidate=is_candidate(v.label, v.confidence, v.quote_verified),
                raw_output=v.raw_output, input_tokens=v.input_tokens,
                output_tokens=v.output_tokens, latency_s=round(time.perf_counter() - t0, 3),
            )
            s.input_tokens += v.input_tokens
            s.output_tokens += v.output_tokens
        out.write(json.dumps(line, ensure_ascii=False) + "\n")
        out.flush()
        if line["error"]:
            s.errors[line["error"]] = s.errors.get(line["error"], 0) + 1
            consecutive += 1
        else:
            consecutive = 0
        if s.calls % _PROGRESS_EVERY == 0:
            print(f"calls={s.calls} errors={sum(s.errors.values())}", flush=True)
        if auth:
            s.aborted = "auth"
            break
        if consecutive >= MAX_CONSECUTIVE_ERRORS:
            s.aborted = "consecutive_errors"
            break
    return s


def _read_prior(path: Path) -> list[str]:
    """Raw non-blank lines, each validated to carry an `id` and an int `repeat`."""
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    for x in lines:
        obj = json.loads(x)
        if not (isinstance(obj, dict) and isinstance(obj.get("id"), str)
                and isinstance(obj.get("repeat"), int)):
            raise ValueError("bad prior line")
    return lines


def _refuse(why: str) -> int:
    print(f"refused: {why}", file=sys.stderr)
    return 2


def _cap(value: str) -> int:
    n = int(value)
    if not 0 <= n <= HARD_CAP:
        raise argparse.ArgumentTypeError(f"must be 0..{HARD_CAP}")
    return n


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the reason judge once per (row, repeat).")
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--max-calls", type=_cap, default=HARD_CAP)
    ap.add_argument("--resume", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.repeat < 1:
        ap.error("--repeat must be >= 1")
    env = {} if env is None else env

    # Prechecks: nothing below may call the API or open --out until all of them pass.
    try:
        rows = load_rows(args.input)
        prior_raw = _read_prior(args.resume) if args.resume else []
    except (OSError, ValueError) as e:  # type name only, never the message
        return _refuse(f"unreadable input or resume file ({type(e).__name__})")
    if any(r.split != "dev" for r in rows):
        return _refuse("input has non-dev rows")
    if len({r.id for r in rows}) != len(rows):
        return _refuse("duplicate ids in input")
    if args.resume and args.resume.resolve() == args.out.resolve():
        return _refuse("--resume and --out are the same file")
    if not args.resume and args.out.exists() and args.out.stat().st_size > 0:
        return _refuse("--out already has content; use --resume or a fresh path")
    prior = [json.loads(x) for x in prior_raw]
    if not {p["id"] for p in prior} <= {r.id for r in rows}:
        return _refuse("resume file has ids not in the input")
    todo = plan_calls(rows, args.repeat, prior)
    if len(prior) + len(todo) > args.max_calls:
        return _refuse(f"{len(prior)} prior + {len(todo)} planned > max-calls {args.max_calls}")

    llm = None
    if not args.dry_run:
        provider = env.get("LLM_PROVIDER", "anthropic")
        llm = make_client(provider, env)
        if llm is None:
            return _refuse(f"no API key for provider {provider}")

    args.out.parent.mkdir(parents=True, exist_ok=True)  # after prechecks: a refusal creates nothing
    with args.out.open("w", encoding="utf-8") as out:
        for x in prior_raw:
            out.write(x + "\n")
        out.flush()
        if args.dry_run:
            prompt = load_prompt(JUDGE_PROMPT_VERSION)
            chars = sum(input_chars(r, prompt) for r, _ in todo)
            print(f"planned_calls={len(todo)}")
            print(f"est_input_tokens={round(chars * TOKENS_PER_CHAR)}")
            print(f"est_output_tokens={len(todo) * OUTPUT_TOKENS_PER_CALL}")
            print(f"worst_output_tokens={len(todo) * WORST_OUTPUT_TOKENS_PER_CALL}")
            print(f"prior_attempts={len(prior)}")
            return 0
        s = execute(todo, llm, args.model, out, args.max_calls - len(prior))
    print(f"calls={s.calls} errors={sum(s.errors.values())} aborted={s.aborted}")
    return 3 if s.aborted else 0
