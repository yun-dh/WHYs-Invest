import json
from pathlib import Path

import pytest

from whypoint.audit import runner
from whypoint.audit.data import write_jsonl
from whypoint.audit.runner import execute, main, plan_calls
from whypoint.judge.evalset import load_rows
from whypoint.judge.llm import LlmError, LlmResult


class FakeLlm:
    """Counts calls; `script[n]` (1-based call number) is an exception to raise or a data dict."""

    def __init__(self, script=None, default=None):
        self.calls = 0
        self.script = script or {}
        self.default = default or {"label": "support", "quote": "q", "confidence": 0.9,
                                   "rationale": "r"}

    def complete_json(self, *, model, system, user, schema, max_tokens=1024):
        self.calls += 1
        item = self.script.get(self.calls, self.default)
        if isinstance(item, BaseException):
            raise item
        return LlmResult(data=item, input_tokens=100, output_tokens=10)


def _row(id, split="dev", body="the quote is here"):
    return {"id": id, "split": split, "reason": {"types": ["contract"], "memo": "m"},
            "title": "t", "body": body, "draft_label": None, "draft_quote": None,
            "human_label": None, "reviewed": False}


def _setup(tmp_path, ids=("a", "b", "c"), **kw):
    inp = tmp_path / "in.jsonl"
    write_jsonl(inp, [_row(i, **kw) for i in ids])
    return inp, tmp_path / "out.jsonl"


def _run(monkeypatch, llm, inp, out, *extra, env=None):
    monkeypatch.setattr(runner, "make_client", lambda provider, env: llm)
    argv = ["--input", str(inp), "--out", str(out), "--model", "m", *extra]
    return main(argv, env={} if env is None else env)


def _lines(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines()]


def test_repeat_major_order(tmp_path):
    rows = load_rows(_setup(tmp_path)[0])
    todo = plan_calls(rows, 2, [])
    assert [(r.id, k) for r, k in todo] == [("a", 0), ("b", 0), ("c", 0), ("a", 1), ("b", 1),
                                            ("c", 1)]


def test_refuses_over_cap(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path, ids=[f"r{i}" for i in range(5)])
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out, "--repeat", "3", "--max-calls", "14") == 2
    assert llm.calls == 0
    assert not out.exists()


def test_max_calls_above_hard_cap_is_argparse_error(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    with pytest.raises(SystemExit):
        _run(monkeypatch, FakeLlm(), inp, out, "--max-calls", "451")


def test_budget_guard(tmp_path):
    rows = load_rows(_setup(tmp_path, ids=[f"r{i}" for i in range(10)])[0])
    llm = FakeLlm()
    with (tmp_path / "o.jsonl").open("w") as f:
        s = execute(plan_calls(rows, 1, []), llm, "m", f, 4)
    assert llm.calls == 4 and s.calls == 4


def test_error_row_recorded_and_continues(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    llm = FakeLlm({2: LlmError("x", status_code=500)})
    assert _run(monkeypatch, llm, inp, out) == 0
    lines = _lines(out)
    assert len(lines) == 3
    assert lines[1]["error"] == "LlmError" and lines[1]["status"] == 500
    assert lines[1]["label"] is None and lines[1]["input_tokens"] is None
    assert lines[2]["label"] == "support" and lines[2]["error"] is None


def test_unexpected_exception_type_only(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    llm = FakeLlm({1: ValueError("sk-secret")})
    assert _run(monkeypatch, llm, inp, out) == 0
    assert _lines(out)[0]["error"] == "ValueError" and _lines(out)[0]["status"] is None
    assert "sk-secret" not in out.read_text()


def test_auth_error_aborts(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    llm = FakeLlm({1: LlmError("x", status_code=401)})
    assert _run(monkeypatch, llm, inp, out) == 3
    assert llm.calls == 1 and len(_lines(out)) == 1


def test_consecutive_errors_abort(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path, ids=[f"r{i}" for i in range(20)])
    llm = FakeLlm(default=LlmError("x", status_code=500))
    llm.script = {n: LlmError("x", status_code=500) for n in range(1, 21)}
    assert _run(monkeypatch, llm, inp, out) == 3
    assert llm.calls == 5 and len(_lines(out)) == 5


def test_success_resets_consecutive_errors(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path, ids=[f"r{i}" for i in range(12)])
    err = LlmError("x", status_code=500)
    llm = FakeLlm({n: err for n in (1, 2, 3, 4, 6, 7, 8, 9)})
    assert _run(monkeypatch, llm, inp, out) == 0
    assert llm.calls == 12


def _prior_lines(*specs):
    return [{"id": i, "repeat": r, "error": e, "status": None, "label": None} for i, r, e in specs]


def test_resume_counts_prior_attempts(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    prior = tmp_path / "prior.jsonl"
    write_jsonl(prior, _prior_lines(("a", 0, None), ("b", 0, "LlmError"), ("b", 0, "LlmError")))
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out, "--resume", str(prior), "--max-calls", "4") == 2
    assert llm.calls == 0 and not out.exists()
    assert _run(monkeypatch, llm, inp, out, "--resume", str(prior), "--max-calls", "5") == 0
    assert llm.calls == 2
    lines = _lines(out)
    assert len(lines) == 5 and lines[:3] == _lines(prior)
    assert [x["id"] for x in lines[3:]] == ["b", "c"]


def test_output_survives_abort(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    llm = FakeLlm({3: KeyboardInterrupt()})
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, llm, inp, out)
    assert len(_lines(out)) == 2


def test_refuses_test_split(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    write_jsonl(inp, [_row("a"), _row("t", split="test")])
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out) == 2
    assert llm.calls == 0 and not out.exists()


def test_dry_run_no_key_no_calls(tmp_path, monkeypatch, capsys):
    inp, out = _setup(tmp_path)

    def boom(*a, **k):
        raise AssertionError("make_client must not be called in dry-run")

    monkeypatch.setattr(runner, "make_client", boom)
    env = {"OPENAI_API_KEY": "k", "ANTHROPIC_API_KEY": "k"}
    argv = ["--input", str(inp), "--out", str(out), "--model", "m", "--repeat", "2", "--dry-run"]
    assert main(argv, env=env) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "planned_calls=6"
    assert [x.split("=")[0] for x in lines] == [
        "planned_calls", "est_input_tokens", "est_output_tokens", "worst_output_tokens",
        "prior_attempts"]
    assert lines[4] == "prior_attempts=0"
    assert lines[2] == f"est_output_tokens={6 * 165}"
    assert lines[3] == f"worst_output_tokens={6 * 3072}"
    assert out.exists() and out.read_text() == ""


def test_dry_run_same_prechecks(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path, ids=[f"r{i}" for i in range(5)])
    assert _run(monkeypatch, FakeLlm(), inp, out, "--repeat", "3", "--max-calls", "14",
                "--dry-run") == 2
    assert not out.exists()


def test_no_client_exits_2_without_creating_out(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    assert _run(monkeypatch, None, inp, out) == 2
    assert not out.exists()


def test_resume_same_path_refused(tmp_path, monkeypatch):
    inp, _ = _setup(tmp_path)
    x = tmp_path / "x.jsonl"
    write_jsonl(x, _prior_lines(("a", 0, None)))
    before = x.read_text()
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, x, "--resume", str(x)) == 2
    assert llm.calls == 0 and x.read_text() == before


def test_resume_unknown_id_refused(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    prior = tmp_path / "prior.jsonl"
    write_jsonl(prior, _prior_lines(("zzz", 0, None)))
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out, "--resume", str(prior)) == 2
    assert llm.calls == 0 and not out.exists()


def test_resume_malformed_line_refused(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path)
    prior = tmp_path / "prior.jsonl"
    prior.write_text('{"id": "a"}\n')
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out, "--resume", str(prior)) == 2
    assert llm.calls == 0 and not out.exists()


def test_duplicate_input_ids_refused(tmp_path, monkeypatch):
    inp, out = _setup(tmp_path, ids=("a", "a"))
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out) == 2 and llm.calls == 0


def test_client_has_no_retries():
    c = runner.make_client("openai", {"OPENAI_API_KEY": "k"})
    assert c._client.max_retries == 0
    c = runner.make_client("anthropic", {"ANTHROPIC_API_KEY": "k"})
    assert c._client.max_retries == 0
    assert runner.make_client("openai", {}) is None


@pytest.mark.parametrize("conf,expected", [(0.69, False), (0.7, True)])
def test_candidate_field_matches_is_candidate(tmp_path, monkeypatch, conf, expected):
    inp, out = _setup(tmp_path, ids=("a",))
    llm = FakeLlm(default={"label": "weaken", "quote": "the quote", "confidence": conf,
                           "rationale": "r"})
    assert _run(monkeypatch, llm, inp, out) == 0
    line = _lines(out)[0]
    assert line["quote_verified"] is True and line["candidate"] is expected


def test_dry_run_creates_missing_out_dir(tmp_path, monkeypatch):
    inp, _ = _setup(tmp_path)
    out = tmp_path / "new" / "dir" / "x.jsonl"
    assert _run(monkeypatch, FakeLlm(), inp, out, "--dry-run") == 0
    assert out.exists()


def test_refused_run_creates_no_out_dir(tmp_path, monkeypatch):
    inp, _ = _setup(tmp_path)
    out = tmp_path / "new" / "dir" / "x.jsonl"
    assert _run(monkeypatch, FakeLlm(), inp, out, "--max-calls", "1") == 2
    assert not out.parent.exists()


@pytest.mark.parametrize("extra", [(), ("--dry-run",)])
def test_non_resume_run_refuses_nonempty_out(tmp_path, monkeypatch, extra):
    inp, out = _setup(tmp_path)
    out.write_text("old\n")
    llm = FakeLlm()
    assert _run(monkeypatch, llm, inp, out, *extra) == 2
    assert llm.calls == 0 and out.read_text() == "old\n"


def test_dry_run_with_resume_reports_prior_attempts(tmp_path, monkeypatch, capsys):
    inp, out = _setup(tmp_path)
    prior = tmp_path / "prior.jsonl"
    write_jsonl(prior, _prior_lines(("a", 0, None), ("b", 0, "LlmError")))
    assert _run(monkeypatch, FakeLlm(), inp, out, "--resume", str(prior), "--dry-run") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "planned_calls=2" and lines[4] == "prior_attempts=2"
