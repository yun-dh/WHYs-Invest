# Plan 3b: Reason-Weaken Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn shadow-mode weaken candidates into user-visible "이유 약화" alert cards with a "다시 볼 필요" badge that only a user response clears.

**Architecture:** A new pipeline step (`create_weaken_alerts`) runs after the LLM step, gated by the `WEAKEN_ALERTS_SINCE` setting, and either converts the same disclosure's `disclosure` alert into `reason_weaken` or creates one. The badge is computed from alerts (`needs_review`), never stored. Responses are recorded in `Alert.user_action` by a new keep endpoint and by the existing reason / sell-rule save endpoints.

**Tech Stack:** FastAPI, SQLAlchemy 2, pytest, ruff (api/); Next.js 16, React 19, Tailwind v4, vitest (web/).

**Spec:** `docs/superpowers/specs/2026-12-11-plan-3b-reason-weaken-alerts-design.md`

## Global Constraints

- No migration: use existing `Alert.judgment_id`, `Alert.user_action`, `Judgment.created_at`.
- Candidate rule is the existing `whypoint.judge.verify.is_candidate(label, confidence, verified)`; do not redefine it.
- Judge prompt `judge_v1` and the model are unchanged. Do not touch eval data or prompts.
- Alert `kind` value is exactly `"reason_weaken"`. `user_action` values are exactly `"keep"`, `"edit_reason"`, `"edit_rule"`.
- The first response wins: never overwrite a non-null `user_action`.
- Never expose `judgment_id`, `confidence` or `rationale` through the API or UI. Cards show facts only: title, date, verbatim quote. No buy/sell wording, no sell button.
- Switch off (`WEAKEN_ALERTS_SINCE` empty or invalid) stops new alerts only; reads are never gated by it.
- Pipeline logs and errors never include secrets (existing rule: exception type names only on unknown errors).
- api checks: `cd api && .venv/bin/pytest -q && .venv/bin/ruff check .`. Run `ruff format` only on files you touched.
- web checks: `cd web && npm run lint && npm run typecheck && npx vitest run && npm run build`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Another user's position on the same stock: alerts go to each position's own `user_id`; one user can never act on or see another's weaken alert.
2. A judgment for an older reason version (user edited the reason since): no alert, and it never makes the badge `review`.
3. Re-running the pipeline: zero new or converted alerts the second time (idempotent).
4. A closed position, or `notify_on_weaken=False`: no alert. A position with no sell rule: alert (default True).
5. `WEAKEN_ALERTS_SINCE` that is invalid, empty or has no timezone: treated as off, warning logged, pipeline still succeeds.

Each line has a test in the owning task.

---

### Task 1: Weaken-alert core (`whypoint/alerts/weaken.py`)

**Files:**
- Create: `api/whypoint/alerts/weaken.py`
- Test: `api/tests/test_weaken_alerts.py`

**Interfaces:**
- Produces:
  - `WEAKEN_KIND = "reason_weaken"`
  - `parse_since(raw: str | None) -> datetime | None` — ISO 8601 with offset → aware datetime; `None`, blank, unparsable, or naive → `None` and (for non-blank input) `logger.warning("WEAKEN_ALERTS_SINCE invalid, weaken alerts off")`. The message is fixed text.
  - `create_weaken_alerts(session: Session, since: datetime) -> int` — returns created + converted count; does not commit.
  - `needs_review(position: Position) -> bool` — pure, no queries beyond loaded relationships.
  - `record_weaken_response(session: Session, position_id: str, action: str) -> int` — sets `user_action=action` on that position's `reason_weaken` alerts whose `user_action` is null; returns count; does not commit.
- Payload of every `reason_weaken` alert: keys `title`, `url`, `label` (as the disclosure alert has them; for a new alert `title=news.title`, `url=news.url`, `label=important_label(news.title)`), plus `quote` (= `judgment.quote`) and `reason_card_id` (= `judgment.reason_card_id`).

Selection in `create_weaken_alerts`: judgments with `created_at >= since`, `is_candidate(...)` true, whose `reason_card_id` is the latest-version card of an **open** position (`latest_reason`), where that position's `sell_rule` is None or `notify_on_weaken` is True, and no alert has `judgment_id == judgment.id`. For each, `rcept_no = news.content_hash.removeprefix("dart:")`; look for that position's alert with `basis == rcept_no` and `kind in ("disclosure", "reason_weaken")`:
- `reason_weaken` exists → skip (covers the "edited reason, same disclosure" rule).
- `disclosure` exists → convert: `kind`, `judgment_id`, `read_at=None`, `created_at=now(UTC)`, payload = old payload + `quote` + `reason_card_id`.
- none → new `Alert(user_id=position.user_id, position_id=position.id, kind=WEAKEN_KIND, basis=rcept_no, trade_date=news.published_at, judgment_id=judgment.id, payload=...)`.

`needs_review`: latest card = `position.reason_cards[-1]` (existing convention); True iff any alert in `position.alerts` has `kind == WEAKEN_KIND`, `user_action is None`, and `payload.get("reason_card_id") == latest.id`. False when there is no card.

- [ ] **Step 1: Write the failing tests** in `api/tests/test_weaken_alerts.py`, building rows directly (Stock, Position with ReasonCard, NewsItem with `content_hash="dart:R1"`, Judgment with `label="weaken", quote_verified=True, confidence=0.9, created_at` after `SINCE`):

```python
SINCE = datetime(2026, 12, 12, tzinfo=UTC)

def test_creates_alert_for_candidate_without_disclosure_alert(session): ...
    # n == 1; alert.kind == "reason_weaken", basis == "R1", trade_date == news.published_at,
    # judgment_id == j.id, payload["quote"] == j.quote, payload["reason_card_id"] == card.id,
    # read_at is None, user_id == position.user_id
def test_converts_existing_disclosure_alert_and_marks_unread(session): ...
    # pre-existing kind="disclosure", basis="R1", read_at set, payload {"title","url","label"}
    # after: same alert id, kind "reason_weaken", read_at None, created_at > old, label kept, quote added
def test_rerun_is_idempotent(session): ...            # second call returns 0, alert count unchanged
def test_skips_non_candidates(session): ...            # support; weaken+unverified; weaken conf 0.69 → 0
def test_skips_judgments_before_since(session): ...    # created_at = SINCE - 1s → 0
def test_skips_older_reason_version(session): ...      # judgment on v1, position has v2 → 0
def test_skips_closed_position_and_opt_out(session): ...  # status "closed" → 0; SellRule(notify_on_weaken=False) → 0
def test_no_sell_rule_means_notify(session): ...       # sell_rule None → 1
def test_same_disclosure_after_reason_edit_is_not_realerted(session): ...
    # existing reason_weaken for R1 from v1; new candidate judgment for v2 on same news → 0
def test_each_user_gets_own_alert(session): ...        # two users' positions on same stock → 2 alerts, user_ids match
def test_needs_review(session): ...
    # True with unresponded weaken alert on latest card; False after user_action="keep";
    # False when alert's reason_card_id is an older card; False with no reason card
def test_record_response_sets_only_unresponded(session): ...
    # one null, one "keep" → record_weaken_response(..., "edit_rule") returns 1; "keep" unchanged;
    # price alerts untouched
@pytest.mark.parametrize("raw", [None, "", "  ", "not-a-date", "2026-12-12T00:00:00"])
def test_parse_since_off(raw): assert parse_since(raw) is None
def test_parse_since_aware(): assert parse_since("2026-12-12T00:00:00+09:00") == datetime(2026, 12, 11, 15, tzinfo=UTC)
```

- [ ] **Step 2: Run** `cd api && .venv/bin/pytest tests/test_weaken_alerts.py -q` — Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `api/whypoint/alerts/weaken.py` with the interfaces above. Reuse `latest_reason`, `is_candidate`, `important_label`.
- [ ] **Step 4: Run** the test file, then the full api checks — Expected: all pass, ruff clean.
- [ ] **Step 5: Commit** `feat(alerts): reason-weaken alert core`.

### Task 2: Pipeline wiring and the switch

**Files:**
- Modify: `api/whypoint/core/config.py` (add `weaken_alerts_since: str | None = None`)
- Modify: `api/whypoint/pipeline/run.py` (`RunResult.weaken_alerts: int = 0`; `run_pipeline(..., weaken_since: datetime | None = None)`; `main` passes `parse_since(settings.weaken_alerts_since)`; summary log line adds `weaken_alerts=%d`)
- Modify: `.github/workflows/pipeline.yml` (run-step env `WEAKEN_ALERTS_SINCE: ${{ vars.WEAKEN_ALERTS_SINCE }}`; header comment says what it does)
- Modify: `README.md` (one line under the existing LLM variables: what `WEAKEN_ALERTS_SINCE` does, that empty = off, example value)
- Test: `api/tests/test_pipeline.py`

**Interfaces:**
- Consumes: `create_weaken_alerts`, `parse_since` (Task 1).
- Placement: after the LLM step's try/except (so it runs even if that step raised or stopped early), only when `weaken_since is not None`; own `try` with `session.commit()`, on exception `session.rollback()` and `logger.warning("weaken alert step aborted: %s", type(e).__name__)`.

- [ ] **Step 1: Write failing tests** in `api/tests/test_pipeline.py` (reuse the file's existing LLM-step setup with `FakeLlm([ENRICH, VERDICT])`; make VERDICT a candidate weaken if the existing one is not, in a new local constant):

```python
def test_weaken_step_creates_alert_when_switched_on(session): ...
    # run_pipeline(..., weaken_since=<before now>) → result.weaken_alerts == 1, one reason_weaken alert
def test_weaken_step_off_by_default(session): ...      # weaken_since omitted → 0 reason_weaken alerts
def test_weaken_step_runs_after_llm_step_failure(session): ...
    # pre-seed a candidate Judgment; llm that raises → weaken_alerts == 1
def test_main_passes_parsed_switch(engine, monkeypatch, caplog): ...
    # WEAKEN_ALERTS_SINCE="garbage" → pipeline exit 0, warning logged, no reason_weaken alerts
```

Update the existing settings stub in this file with `weaken_alerts_since=None`.

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_pipeline.py -q` — Expected: new tests FAIL.
- [ ] **Step 3: Implement** the config field, `run_pipeline` parameter and step, `main` wiring, workflow env, README line.
- [ ] **Step 4: Run** full api checks — Expected: pass.
- [ ] **Step 5: Commit** `feat(pipeline): weaken-alert step behind WEAKEN_ALERTS_SINCE`.

### Task 3: API — computed badge, alert fields, responses

**Files:**
- Modify: `api/whypoint/api/positions.py` (`reason_status` in `list_positions` and `ReasonOut.status` in `to_detail` come from `needs_review`: `"review"` if True else `"keep"`; null when no reason, as now)
- Modify: `api/whypoint/reasons/service.py` (`add_reason_version` calls `record_weaken_response(session, position_id, "edit_reason")`, `set_sell_rule` calls it with `"edit_rule"`, both before their existing commit)
- Modify: `api/whypoint/schemas.py` (`AlertOut.quote: str | None = None`, `AlertOut.user_action: str | None = None`; new `AlertActionIn(action: Literal["keep"])`)
- Modify: `api/whypoint/api/alerts.py` (`_out` fills `quote` from payload and `user_action`; new `POST /alerts/{alert_id}/action`)
- Test: `api/tests/test_alerts_api.py`, `api/tests/test_positions_api.py`

**Interfaces:**
- Consumes: `needs_review`, `record_weaken_response`, `WEAKEN_KIND` (Task 1).
- Produces: `POST /alerts/{alert_id}/action` body `{"action": "keep"}` → 204. Own alert only (404 otherwise, same as `/read`). Non-`reason_weaken` alert → 400. Already responded → 204, unchanged. Sets `read_at` if null. Declared so it never collides with `/unread-count`.

- [ ] **Step 1: Write failing tests:**

```python
def test_keep_action_records_and_marks_read(client, auth_as, session): ...  # 204; user_action "keep"; read_at set
def test_keep_does_not_overwrite_first_response(...): ...                   # pre "edit_rule" → stays
def test_keep_on_price_alert_is_400(...): ...
def test_keep_on_other_users_alert_is_404(...): ...
def test_action_rejects_unknown_value(...): ...                              # {"action": "sell"} → 422
def test_alert_out_has_quote_and_user_action(...): ...                       # and has no "judgment_id"/"confidence"/"rationale" keys
def test_position_list_reason_status_review_until_keep(...): ...            # review → POST keep → keep
def test_detail_reason_status_review(...): ...
def test_saving_new_reason_records_edit_reason_and_clears_badge(...): ...   # PUT /reason → alert user_action "edit_reason", status keep
def test_saving_sell_rule_records_edit_rule(...): ...
```

- [ ] **Step 2: Run** them — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** full api checks — Expected: pass (existing positions/alerts tests still pass).
- [ ] **Step 5: Commit** `feat(api): weaken alert responses and computed review status`.

### Task 4: Web — reason-weaken card on the alerts screen

**Files:**
- Modify: `web/lib/types.ts` (`AlertItem.kind` adds `"reason_weaken"`; add `quote: string | null; user_action: "keep" | "edit_reason" | "edit_rule" | null;`)
- Modify: `web/lib/alertText.ts` (`alertMessage` treats `reason_weaken` like `disclosure`; new `weakenResponseText(action: AlertItem["user_action"]): string | null` → `"유지함"`, `"이유를 고침"`, `"팔 조건을 고침"`, null)
- Modify: `web/app/alerts/page.tsx`
- Test: `web/lib/alertText.test.ts`

Card (`kind === "reason_weaken"`), top to bottom: stock name/code with the tag `산 이유를 약하게 할 수 있음`; `alertMessage` line; the user's reason (serif, `marked` while unread, as now); the quote in quotation marks (`“…”`, plain text, verbatim); then either the response text (`weakenResponseText`) or four controls: `공시 원문 보기 (DART)` (existing `isDartUrl` link), `이유 유지` (POST `/alerts/{id}/action` `{action:"keep"}`, then reload the list), `이유 고치기` (→ `/positions/{position_id}?edit=reason`, marks read like the existing open), `팔 조건 고치기` (→ `?edit=sell-rule`). Buttons use existing tokens (`rounded-sm border border-rule`, `bg-ink text-paper` for the primary one is the implementer's call). The tap-to-open-position behaviour of other cards is unchanged.

- [ ] **Step 1: Write failing tests** in `alertText.test.ts`: `alertMessage` of a `reason_weaken` alert with title equals the disclosure form (`"<day> 공시: <title>"`); `weakenResponseText` for each of the three actions and null.
- [ ] **Step 2: Run** `cd web && npx vitest run lib/alertText.test.ts` — Expected: FAIL.
- [ ] **Step 3: Implement** types, helpers, card.
- [ ] **Step 4: Run** full web checks — Expected: pass.
- [ ] **Step 5: Commit** `feat(web): reason-weaken alert card with responses`.

### Task 5: Web — open the right editor from `?edit=`

**Files:**
- Modify: `web/app/positions/[id]/page.tsx`
- Create (if a helper is extracted): `web/lib/editParam.ts` + `web/lib/editParam.test.ts`

**Interfaces:**
- Consumes: URLs from Task 4: `?edit=reason`, `?edit=sell-rule`.
- `parseEditParam(value: string | null): "reason" | "sell-rule" | null` (anything else → null).

When the position is open and `edit=reason`, the detail screen starts with the reason editor open (same initial state as pressing 이유 고치기/이유 추가하기); `edit=sell-rule` starts with the sell-rule editor open. Closed positions ignore it. Read the query with `useSearchParams` (wrap in `Suspense` if `next build` requires it). After a save the badge reflects the server's recomputed `reason.status` via the existing reload.

- [ ] **Step 1: Write failing test** for `parseEditParam`: `"reason"`, `"sell-rule"`, `null`, `"x"`.
- [ ] **Step 2: Run** it — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** full web checks — Expected: pass, `next build` succeeds.
- [ ] **Step 5: Commit** `feat(web): open reason or sell-rule editor from alert`.
