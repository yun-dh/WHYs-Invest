# Plan 4 — Web Push Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The pipeline sends one Web Push per position per run for new reason-weaken and sell-rule alerts. The user turns push on and off from the alerts screen.

**Architecture:**
- **Storage:** the browser registers a service worker and posts its `PushSubscription` to FastAPI, which stores it in a new `push_subscriptions` table.
- **Sending:** a last pipeline step picks alerts with `pushed_at IS NULL`, groups them by position, and sends one fixed-template push with `pywebpush` (VAPID). It then stamps `pushed_at`.
- **Switch:** the step is off when `VAPID_PRIVATE_KEY` is empty.

**Tech Stack:**
- API: FastAPI, SQLAlchemy 2, Alembic, pytest, ruff, `pywebpush`.
- Web: Next.js 16, React 19, Tailwind v4, vitest.
- Pipeline: GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-12-plan-4-web-push-design.md`

## Global Constraints

**Which alerts push**
- Push kinds are exactly `reason_weaken`, `price_target`, `price_stop`, `chart`. `disclosure` is never pushed and its `pushed_at` is never touched.
- One push per position per pipeline run. When several alerts belong to one position, the priority order is `reason_weaken` > `price_stop` = `price_target` > `chart`. Every alert in the group gets `pushed_at`.
- An alert is a push target only when all of these hold: `pushed_at IS NULL`, the kind is a push kind, and the position status is `"open"`.
- `pushed_at` is still stamped without sending in three cases:
  - the alert was already read (`read_at` not null);
  - the user has no subscription;
  - every send for the group failed.
- There is no retry.

**Push content**
- Title is the stock name (`Position.stock.name`). The URL is `/alerts`.
- Body copy is verbatim:
  - `reason_weaken`: `산 이유를 약하게 할 수 있는 공시가 있어요`
  - `price_target` and `price_stop`: `정해 둔 목표가·손절가에 닿았어요`
  - `chart`: `정해 둔 차트 조건에 닿았어요 (종가 기준)`
- No amounts, no LLM text, no buy/sell advice.

**Failure handling**
- A push service response of 404 or 410 deletes that subscription. Any other send error logs the exception type name only and moves on.
- The push step runs last in every run, in both modes. It runs even when DART or the LLM is off or failed, and has its own commit. An exception rolls back and logs the type name only.
- With an empty `VAPID_PRIVATE_KEY` the step is skipped and logs `push: no key, skipped`.

**Data**
- Migration `0005` creates the `push_subscriptions` table, adds `alerts.pushed_at`, and backfills `pushed_at` on every existing alert.
- `create_weaken_alerts` sets `pushed_at = None` when it converts a disclosure alert.

**Security and privacy**
- Subscription endpoint and keys are never returned by the API and never logged. `VAPID_PRIVATE_KEY` is never logged.
- The web asks for notification permission only on the [켜기] click.

**Checks**
- API: `cd api && .venv/bin/pytest -q && .venv/bin/ruff check .`
- Web: `cd web && npm run lint && npm run typecheck && npx vitest run && npm run build`

**Commits:** end every commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Re-running the pipeline** (a manual rerun, or the second run of the day) must never push an alert twice. Test: Task 3, `test_second_run_sends_nothing`.
2. **Enabling push after weeks of use** must not flood the user with old alerts. The migration backfill covers this; Task 1 tests the converted-card reset.
3. **A user with two devices, one expired:** the live device still gets the push and the dead subscription is deleted. Test: Task 3, `test_gone_subscription_deleted_other_still_sent`.
4. **Another user's subscription** must never receive my alerts, and nobody can delete my subscription. Tests: Task 2 and Task 3.
5. **The pipeline with no DART key and no LLM key** must still push price alerts. Test: Task 4, `test_push_runs_without_dart`.

---

### Task 1: Data — subscriptions table, `pushed_at`, migration, weaken reset

**Files:**
- Modify: `api/whypoint/models.py` (new `PushSubscription`; `Alert.pushed_at`)
- Create: `api/migrations/versions/0005_push.py` (revision `"0005"`, down_revision `"0004"`, same header style as `0004_judgments.py`)
- Modify: `api/whypoint/alerts/weaken.py` (conversion sets `alert.pushed_at = None`)
- Test: `api/tests/test_weaken_alerts.py`

**Interfaces:**
- Produces `PushSubscription` with these columns:
  - `id: str` (uuid default);
  - `user_id: str` (index);
  - `endpoint: str` (unique);
  - `p256dh: str`;
  - `auth: str`;
  - `created_at: datetime` (tz, default now).
- Table name: `push_subscriptions`.
- Produces `Alert.pushed_at: Mapped[datetime | None]`, a nullable timezone-aware DateTime.

- [ ] **Step 1: Write the failing test.** In `test_weaken_alerts.py`, add `test_conversion_clears_pushed_at`:
  - Build a `disclosure` alert with `pushed_at` set, using the existing conversion test setup.
  - Run `create_weaken_alerts`.
  - Assert the converted alert's `kind == "reason_weaken"` and `pushed_at is None`.
- [ ] **Step 2: Run it.** Command: `cd api && .venv/bin/pytest -q tests/test_weaken_alerts.py -k pushed_at`. Expected: FAIL, because `Alert` has no `pushed_at`.
- [ ] **Step 3: Implement the models and the weaken reset.** Then write migration `0005`:
  - `upgrade` creates the table with a unique constraint on `endpoint` and an index on `user_id`.
  - It adds `pushed_at` with `nullable=True`.
  - It runs `UPDATE alerts SET pushed_at = CURRENT_TIMESTAMP`.
  - `downgrade` drops both.
- [ ] **Step 4: Run the tests.** Command: `cd api && .venv/bin/pytest -q && .venv/bin/ruff check .`. Expected: all pass.
- [ ] **Step 5: Check the migration against SQLite.** Command: `cd api && DATABASE_URL=sqlite:////tmp/m.db .venv/bin/alembic upgrade head && DATABASE_URL=sqlite:////tmp/m.db .venv/bin/alembic downgrade 0004 && rm /tmp/m.db`. Expected: no error. If a test fixture builds a temp DB, use that path instead of `/tmp`.
- [ ] **Step 6: Commit** with message `feat(push): subscriptions table and alerts.pushed_at`.

### Task 2: API — subscribe and unsubscribe

**Files:**
- Create: `api/whypoint/api/push.py` (`router = APIRouter(prefix="/push")`), registered in `api/whypoint/main.py`
- Modify: `api/whypoint/schemas.py`. Add these models:
  - `PushKeysIn(p256dh: str, auth: str)`;
  - `PushSubscriptionIn(endpoint: str, keys: PushKeysIn)`;
  - `PushUnsubscribeIn(endpoint: str)`.
- Test: `api/tests/test_push_api.py`

**Interfaces:**
- Consumes `PushSubscription` from Task 1.
- Produces `POST /push/subscriptions` and `DELETE /push/subscriptions`. Both return 204 with no body and both require auth, like the other routers.
- **POST:** upsert by `endpoint`. If the row exists, update `p256dh` and `auth` and set `user_id` to the caller.
- **DELETE:** remove the row only when `endpoint` matches and `user_id` is the caller. Otherwise do nothing; still 204.

- [ ] **Step 1: Write failing tests** in `test_push_api.py`. Use the existing `client`, `auth_as`, `user_id` and `other_user_id` fixtures.
  - `test_subscribe_creates_row`: one row with the caller's `user_id`.
  - `test_resubscribe_same_endpoint_updates_keys_and_owner`: the other user subscribes, then the caller posts the same endpoint with new keys. Expect one row, owned by the caller, with the new keys.
  - `test_unsubscribe_own`: the row is gone and the response is 204.
  - `test_unsubscribe_other_users_endpoint_keeps_row`: 204, and the other user's row still exists.
  - `test_unauthenticated_401`: POST without auth returns 401, matching how other routers reject.
  - `test_missing_keys_422`: a body without `keys` returns 422.
- [ ] **Step 2: Run them.** Command: `cd api && .venv/bin/pytest -q tests/test_push_api.py`. Expected: FAIL with 404, because the routes don't exist.
- [ ] **Step 3: Implement the router.** Use the same current-user dependency and session pattern as `api/whypoint/api/alerts.py`.
- [ ] **Step 4: Run the API checks.** Expected: all pass.
- [ ] **Step 5: Commit** with message `feat(push): subscribe and unsubscribe endpoints`.

### Task 3: Push sending core

**Files:**
- Create: `api/whypoint/alerts/push.py`
- Test: `api/tests/test_push_send.py`

**Interfaces:**
- Consumes `PushSubscription` and `Alert.pushed_at` from Task 1.
- Produces:
  - `PUSH_KINDS: tuple[str, ...] = ("reason_weaken", "price_target", "price_stop", "chart")`
  - `class PushGone(Exception)`: raised by a sender for an expired subscription (404/410).
  - `Sender = Callable[[PushSubscription, dict], None]`: sends one payload; raises `PushGone` when the subscription is expired, or any other exception on other failures.
  - `push_payload(kind: str, stock_name: str) -> dict`: returns `{"title": stock_name, "body": <verbatim copy>, "url": "/alerts"}`.
  - `send_pending_pushes(session: Session, sender: Sender) -> PushStats`: stamps and sends, does not commit.
  - `@dataclass class PushStats: sent: int = 0; gone: int = 0; failed: int = 0`. `sent` counts positions with at least one delivered send. `gone` counts deleted subscriptions. `failed` counts non-gone send errors.
  - `make_webpush_sender(private_key: str, subject: str) -> Sender`: a thin wrapper over `pywebpush.webpush` with payload `json.dumps(payload)` and `vapid_claims={"sub": subject}`. It maps a `WebPushException` whose response status is 404 or 410 to `PushGone`. It is not unit-tested; it is the only code that touches the network.
- Add `pywebpush` to `api/pyproject.toml` dependencies, then run `cd api && .venv/bin/pip install -e .`.

- [ ] **Step 1: Write failing tests** in `test_push_send.py`. Use a recording fake sender (a list of `(endpoint, payload)`), plus rows built directly the way `test_weaken_alerts.py` does.
  - `test_payload_copy`: `push_payload` returns the exact body string for each of the 4 kinds. The title is the stock name and the url is `"/alerts"`.
  - `test_one_push_per_position_highest_priority`:
    - Setup: one position with new `chart`, `price_stop` and `reason_weaken` alerts.
    - Expect exactly 1 send whose body is the `reason_weaken` copy.
    - Expect all 3 alerts to have `pushed_at` set.
  - `test_two_positions_two_pushes`: one send per position.
  - `test_disclosure_untouched`: a new `disclosure` alert is not sent and its `pushed_at` stays None.
  - `test_read_alert_stamped_not_sent`
  - `test_closed_position_not_sent`
  - `test_no_subscription_stamped`: the user has no subscription. Nothing is sent and the alert's `pushed_at` is set.
  - `test_other_users_subscription_not_used`: only the alert owner's endpoints receive the push.
  - `test_gone_subscription_deleted_other_still_sent`:
    - Setup: two subscriptions; the fake raises `PushGone` for one of them.
    - Expect that row deleted, the other one sent, and `stats.gone == 1`.
  - `test_send_error_logged_type_only`:
    - Setup: the fake raises `RuntimeError("secret-url")`.
    - Expect `pushed_at` stamped and `stats.failed == 1`.
    - Expect `"secret-url"` not in `caplog.text`.
  - `test_second_run_sends_nothing`: calling `send_pending_pushes` twice gives 1 send in total.
- [ ] **Step 2: Run them.** Command: `cd api && .venv/bin/pytest -q tests/test_push_send.py`. Expected: FAIL with an import error.
- [ ] **Step 3: Implement.** Query the targets in one select joined to `Position` and `Stock`. Group by `position_id` in Python, then send to every subscription of `alert.user_id`. Read alerts and closed positions are stamped without sending.
- [ ] **Step 4: Run the API checks.** Expected: all pass.
- [ ] **Step 5: Commit** with message `feat(push): send pending pushes, one per position`.

### Task 4: Pipeline wiring and config

**Files:**
- Modify: `api/whypoint/core/config.py`. Add:
  - `vapid_private_key: str | None = None`;
  - `vapid_subject: str = "https://whys-invest.vercel.app"`.
- Modify: `api/whypoint/pipeline/run.py`:
  - Rename the current `run_pipeline` body to `_run_steps(...)`, with the same parameters.
  - The new `run_pipeline(..., push_sender: Sender | None = None)` calls `_run_steps`, then the push step. This puts the push step after every early return.
  - Add `RunResult.pushes_sent: int = 0`.
  - `main` builds a sender with `make_webpush_sender` when `vapid_private_key` is set. Otherwise it logs `push: no key, skipped` and passes `None`. Add `pushes_sent=%d` to the summary log line.
- Modify: `.github/workflows/pipeline.yml`. Add run-step env vars `VAPID_PRIVATE_KEY: ${{ secrets.VAPID_PRIVATE_KEY }}` and `VAPID_SUBJECT: ${{ vars.VAPID_SUBJECT }}`.
- Test: `api/tests/test_pipeline.py`

**Interfaces:**
- Consumes `send_pending_pushes`, `Sender`, `make_webpush_sender` and `PushStats` from Task 3.
- Push step: when `push_sender is not None`, run it in its own try block:
  - success: `stats = send_pending_pushes(session, push_sender)`, then commit, then `result.pushes_sent = stats.sent`;
  - exception: roll back, set `pushes_sent = 0`, log `push step aborted: <TypeName>`.

- [ ] **Step 1: Write failing tests** in `test_pipeline.py`. Use the file's existing helpers and a recording fake sender.
  - `test_push_runs_without_dart`:
    - Setup: a morning run that creates a price alert, with `dart=None` and `llm=None`.
    - Expect the fake sender called once and `result.pushes_sent == 1`.
  - `test_push_after_weaken_step`: with weaken switched on, the converted `reason_weaken` card is pushed in the same run.
  - `test_push_step_failure_keeps_earlier_work`:
    - Setup: monkeypatch `run_module.send_pending_pushes` to raise.
    - Expect the alerts created this run still in the DB, `"push step aborted: RuntimeError"` in `caplog.text`, and `pushes_sent == 0`.
  - `test_no_sender_no_push`: with `push_sender=None`, nothing is stamped.
- [ ] **Step 2: Run them.** Command: `cd api && .venv/bin/pytest -q tests/test_pipeline.py`. Expected: the new tests fail.
- [ ] **Step 3: Implement**, including the config, workflow env and README.
  - **README, environment-variable table:** add `VAPID_PRIVATE_KEY` (Secret), `VAPID_SUBJECT` (Variable) and `NEXT_PUBLIC_VAPID_PUBLIC_KEY` (Vercel).
  - **README, key generation:** document the one-time key generation the user runs locally: `.venv/bin/vapid --gen` from `py-vapid`, installed with `pywebpush`. If that CLI is absent, use `npx web-push generate-vapid-keys`. Pick whichever works and write exactly that command.
  - **README, deploy order:** merge outside 08:07 and 16:37 KST, and confirm that the Render deploy (migration 0005) finished before the next run.
- [ ] **Step 4: Run the API checks.** Expected: all pass.
- [ ] **Step 5: Commit** with message `feat(pipeline): push step after every run`.

### Task 5: Web — service worker and push toggle

**Files:**
- Create: `web/public/sw.js`
  - `push` handler: `event.waitUntil(self.registration.showNotification(data.title, {body: data.body, data: {url: data.url}, icon: "/icons/icon-192.png"}))`.
  - `notificationclick` handler: close the notification. Focus an open same-origin window and navigate it to `data.url`; if there is none, call `clients.openWindow(data.url)`.
- Create: `web/lib/pushState.ts` (pure) plus `web/lib/pushState.test.ts`
- Create: `web/components/PushToggle.tsx`, rendered at the top of `web/app/alerts/page.tsx`
- Modify: `web/app/layout.tsx` (or a tiny client component in it) to register `/sw.js` on load. It does not request permission.
- `NEXT_PUBLIC_VAPID_PUBLIC_KEY` is read in `PushToggle`. When it is unset, the toggle shows the `unsupported` copy.

**Interfaces:**
- Consumes `POST /push/subscriptions` (body is `subscription.toJSON()`) and `DELETE /push/subscriptions` (body `{endpoint}`) via `apiFetch`.
- Produces
  `pushState(env: {supported: boolean; ios: boolean; standalone: boolean; permission: "default" | "granted" | "denied"; subscribed: boolean}): "unsupported" | "ios-install" | "denied" | "off" | "on"`.
- The rules are applied in order:
  1. `ios && !standalone` → `"ios-install"`
  2. `!supported` → `"unsupported"`
  3. `permission === "denied"` → `"denied"`
  4. `subscribed` → `"on"`
  5. otherwise → `"off"`
- `PushToggle` computes the `env` values as follows:
  - `supported`: `"serviceWorker" in navigator && "PushManager" in window && key set`;
  - `ios`: `/iPhone|iPad|iPod/.test(navigator.userAgent)`;
  - `standalone`: `matchMedia("(display-mode: standalone)").matches || navigator.standalone === true`;
  - `subscribed`: `!!(await reg.pushManager.getSubscription())`.
- Copy for each state (the builder may polish the wording but must not add buy/sell wording):
  - `unsupported`: `이 브라우저는 푸시 알림을 지원하지 않아요`
  - `ios-install`: `iPhone은 Safari 공유 → 홈 화면에 추가 후, 홈 화면 앱에서 켤 수 있어요`
  - `denied`: `알림 권한이 꺼져 있어요. 브라우저 설정에서 허용해 주세요`
  - `off`: text `푸시 알림 꺼짐` and button `[켜기]`. The click runs `Notification.requestPermission()`, then `reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: <base64url key decoded to Uint8Array>})`, then the POST.
  - `on`: text `푸시 알림 켜짐` and button `[끄기]`. The click runs the DELETE, then `subscription.unsubscribe()`.
- A failure shows a short error the way `alerts/page.tsx` does and re-enables the button.

- [ ] **Step 1: Write failing tests** in `pushState.test.ts`, one assertion per rule:
  - an iPhone that isn't installed gives `"ios-install"` even when `supported` is false;
  - unsupported gives `"unsupported"`;
  - denied gives `"denied"`;
  - subscribed gives `"on"`;
  - default and not subscribed gives `"off"`.
  - Also test `urlBase64ToUint8Array` (export it from `pushState.ts`): `"AQID"` gives `[1,2,3]`, and base64url `-`/`_` decode correctly.
- [ ] **Step 2: Run them.** Command: `cd web && npx vitest run lib/pushState.test.ts`. Expected: FAIL because the module is missing.
- [ ] **Step 3: Implement** `pushState.ts`, `sw.js`, the registration, and `PushToggle`.
- [ ] **Step 4: Run the web checks.** Expected: all pass.
- [ ] **Step 5: Commit** with message `feat(web): push toggle and service worker`.
