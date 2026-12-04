# WHYs Plan 2a — 가격·차트 알림과 알림 목록 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 보유 종목의 목표가·손절가·차트 조건을 매일 아침 직전 거래일 일봉으로 판정해 앱 안 알림 목록에 쌓고, 하루 두 번 일봉 값을 기록한다.

**Architecture:** GitHub Actions cron이 `python -m whypoint.pipeline.run <morning|evening>`을 실행해 Supabase Postgres에 직접 쓴다. 판정은 DB·네트워크 없는 순수 함수(`whypoint/alerts/rules.py`)이고, 시세는 기존 FinanceDataReader 어댑터에 일봉 이력 조회를 추가한다. 사용자는 FastAPI `/alerts` API와 웹 `/alerts` 화면으로 본다.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, FinanceDataReader, pytest, ruff / Next.js 16 App Router, TypeScript, Tailwind, vitest / GitHub Actions

**Spec:** `docs/superpowers/specs/2026-12-04-plan-2a-price-chart-alerts-design.md` (상위: `docs/superpowers/specs/2026-12-02-why-point-mvp-design.md`)

## Global Constraints

- 알림 문구에 권유·유도 표현("팔라", "손절하라", "매도하세요") 금지. 조건, 관측값, 날짜, 사용자가 적은 산 이유만 보여 준다.
- 데이터가 부족하거나(이동평균 기간 미달, 시세 실패) 판정 거래일 봉이 없으면 알림을 만들지 않는다.
- 같은 사실을 반복해 알리지 않는다: 조건이 **새로 충족된 날**만 알리고, `(position_id, kind, basis, trade_date)`는 유니크.
- 판정 시각: 08:00 KST 실행(morning)에서 **KST 오늘 날짜보다 이전인 마지막 봉**으로 판정한다. 16:30 KST 실행(evening)은 기록만 한다.
- CI와 테스트에서 외부 네트워크(시세) 호출 금지. 시세는 가짜를 주입한다.
- 시크릿(DB 비밀번호)은 저장소에 넣지 않는다. GitHub 시크릿 `DATABASE_URL`은 사용자가 직접 입력한다.
- Python 3.12, 기존 ruff 설정 통과. 웹은 `npm run lint && npm run typecheck && npm test && npm run build` 통과.
- 사용자 노출 이름은 `WHYs`. 내부 패키지명 `whypoint`는 유지.

## Review Focus

1. **조건이 며칠째 유지될 때** — 손절가 아래에 사흘 머물면 첫날 한 번만 알려야 한다(전날 충족이면 알리지 않음). Task 3 `test_stop_not_repeated_while_condition_holds`.
2. **아침 실행 시 오늘 날짜 봉이 이미 있을 때**(대체거래소 프리마켓 등으로 당일 행이 생기는 경우) — 오늘 봉으로 판정하면 흔들리는 값으로 알림이 나간다. Task 4 `test_morning_ignores_todays_bar`.
3. **같은 날 파이프라인을 두 번 실행할 때**(cron 재시도, 수동 실행) — 알림이 중복되면 안 된다. Task 4 `test_rerun_does_not_duplicate_alerts`.
4. **한 종목 시세가 실패할 때** — 다른 종목은 계속 처리되고 파이프라인은 0이 아닌 종료 코드로 죽지 않아야 한다. Task 4 `test_one_failed_code_does_not_stop_others`.
5. **다른 사용자의 알림** — 목록·개수·읽음 처리 모두 본인 것만. Task 5 `test_other_users_alerts_are_invisible`, `test_cannot_mark_other_users_alert_read`.

---

### Task 1: 데이터 모델과 마이그레이션 (`alerts`, `price_snapshots`)

**Files:**
- Modify: `api/whypoint/models.py`
- Create: `api/migrations/versions/0002_alerts_and_price_snapshots.py`
- Test: `api/tests/test_models.py`

**Interfaces:**
- Produces:
  - `class Alert(Base)`, `__tablename__ = "alerts"`: `id: str`(uuid hex, PK), `user_id: str`(index), `position_id: str`(FK `positions.id`, index), `kind: str`(`price_target`|`price_stop`|`chart`), `basis: str`(`close`|`touch`), `trade_date: date`, `payload: dict`(JSON), `judgment_id: str | None`, `created_at: datetime`(tz, default now), `read_at: datetime | None`, `user_action: str | None`. `UniqueConstraint("position_id", "kind", "basis", "trade_date", name="uq_alert_per_condition_day")`.
  - `Position.alerts: list[Alert]` relationship, `cascade="all, delete-orphan"` (종목 기록 삭제·마지막 거래 취소로 포지션이 지워지면 알림도 지워진다).
  - `class PriceSnapshot(Base)`, `__tablename__ = "price_snapshots"`: `id: str`(PK), `code: str`(String(6), index), `trade_date: date`, `open/high/low/close: int`, `fetched_at: datetime`(tz, default now), `run: str`(`morning`|`evening`).

- [ ] **Step 1: 실패하는 테스트 작성** (`api/tests/test_models.py`에 추가, 기존 `_stock`/`_position` 헬퍼 사용, import에 `Alert, PriceSnapshot` 추가)

```python
def test_duplicate_alert_for_same_condition_and_day_is_rejected(session, user_id):
    _stock(session)
    position = _position(user_id)
    session.add(position)
    session.flush()
    for _ in range(2):
        session.add(Alert(user_id=user_id, position_id=position.id, kind="price_stop",
                          basis="close", trade_date=date(2026, 12, 3), payload={}))
    with pytest.raises(IntegrityError):
        session.flush()


def test_deleting_position_deletes_its_alerts(session, user_id):
    _stock(session)
    position = _position(user_id)
    position.alerts.append(Alert(user_id=user_id, kind="chart", basis="close",
                                 trade_date=date(2026, 12, 3), payload={"preset": "below_ma20"}))
    session.add(position)
    session.commit()
    session.delete(position)
    session.commit()
    assert session.query(Alert).count() == 0


def test_price_snapshot_roundtrip(session):
    session.add(PriceSnapshot(code="005930", trade_date=date(2026, 12, 3), open=195500,
                              high=202000, low=194500, close=200000, run="evening"))
    session.commit()
    row = session.query(PriceSnapshot).one()
    assert (row.close, row.run) == (200000, "evening")
    assert row.fetched_at is not None
```

- [ ] **Step 2: 실패 확인**

Run: `cd api && .venv/bin/pytest tests/test_models.py -q`
Expected: FAIL — `ImportError: cannot import name 'Alert'`

- [ ] **Step 3: `Alert`, `PriceSnapshot`, `Position.alerts`를 `api/whypoint/models.py`에 구현** (위 Interfaces 그대로, 기존 `_uuid`/`_now` 사용)

- [ ] **Step 4: 통과 확인**

Run: `cd api && .venv/bin/pytest tests/test_models.py -q`
Expected: PASS

- [ ] **Step 5: 마이그레이션 0002 생성과 검증** (스크래치 SQLite에서 0001까지 올린 뒤 autogenerate, `revision = "0002"`, `down_revision = "0001"`로 파일명·리비전을 고정하고 내용 검토)

```bash
cd api
export DATABASE_URL=sqlite:////private/tmp/claude-501/s/591937603057/scratchpad/mig.db
rm -f /private/tmp/claude-501/s/591937603057/scratchpad/mig.db
.venv/bin/alembic upgrade 0001
.venv/bin/alembic revision --autogenerate --rev-id 0002 -m "alerts and price snapshots"
.venv/bin/alembic upgrade head && .venv/bin/alembic check && .venv/bin/alembic downgrade 0001
unset DATABASE_URL
```
Expected: `upgrade head` 성공, `alembic check` → `No new upgrade operations detected.`, `downgrade 0001` 성공. 생성 파일 이름을 `0002_alerts_and_price_snapshots.py`로 맞춘다.

- [ ] **Step 6: 전체 테스트·린트 후 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
git add api/whypoint/models.py api/migrations/versions/0002_alerts_and_price_snapshots.py api/tests/test_models.py
git commit -m "feat(api): add alerts and price_snapshots tables"
```

---

### Task 2: 일봉 이력 조회 (`Bar`, `BarSource`, `MarketBars`)

**Files:**
- Modify: `api/whypoint/sources/prices.py`
- Test: `api/tests/test_bars.py`

**Interfaces:**
- Produces (모두 `whypoint.sources.prices`):
  - `@dataclass(frozen=True) class Bar: trade_date: date; open: int; high: int; low: int; close: int`
  - `class BarSource(Protocol): def daily_bars(self, code: str, start: date) -> list[Bar]: ...` — 날짜 오름차순. 조회 실패·잘못된 코드는 예외 대신 `[]`.
  - `class MarketBars` — `BarSource` 구현. `_CODE` 정규식으로 코드 검증, `fdr.DataReader(code, start.isoformat())`의 `Open/High/Low/Close` 열을 `Bar`로 변환, 예외는 `logger.warning` 후 `[]`. 캐시 없음(파이프라인은 하루 두 번).
  - 내부 함수 `_frame_to_bars(frame) -> list[Bar]` (테스트용 분리).

- [ ] **Step 1: 실패하는 테스트 작성** (`api/tests/test_bars.py`, pandas DataFrame을 직접 만들어 `fdr.DataReader`를 monkeypatch)

```python
import pandas as pd
from datetime import date
from whypoint.sources import prices
from whypoint.sources.prices import Bar, MarketBars


def _frame():
    idx = pd.to_datetime(["2026-12-02", "2026-12-03"])
    return pd.DataFrame({"Open": [197300, 195500], "High": [202500, 202000],
                         "Low": [191600, 194500], "Close": [192000, 200000],
                         "Volume": [1, 1], "Change": [0.0, 0.0]}, index=idx)


def test_frame_rows_become_bars_in_date_order(monkeypatch):
    monkeypatch.setattr(prices, "_read_frame", lambda code, start: _frame())
    bars = MarketBars().daily_bars("005930", date(2026, 11, 1))
    assert bars == [Bar(date(2026, 12, 2), 197300, 202500, 191600, 192000),
                    Bar(date(2026, 12, 3), 195500, 202000, 194500, 200000)]


def test_source_failure_returns_empty(monkeypatch):
    def boom(code, start):
        raise RuntimeError("blocked")
    monkeypatch.setattr(prices, "_read_frame", boom)
    assert MarketBars().daily_bars("005930", date(2026, 11, 1)) == []


def test_malformed_code_is_not_fetched(monkeypatch):
    calls = []
    monkeypatch.setattr(prices, "_read_frame", lambda code, start: calls.append(code))
    assert MarketBars().daily_bars("bad", date(2026, 11, 1)) == []
    assert calls == []
```

- [ ] **Step 2: 실패 확인**

Run: `cd api && .venv/bin/pytest tests/test_bars.py -q`
Expected: FAIL — `ImportError: cannot import name 'Bar'`

- [ ] **Step 3: `Bar`, `BarSource`, `MarketBars`, `_read_frame(code, start) -> DataFrame`(fdr 호출만 담당) 구현.** 기존 `MarketPrices`와 `_fetch_close`는 건드리지 않는다.

- [ ] **Step 4: 통과 확인**

Run: `cd api && .venv/bin/pytest tests/test_bars.py tests/test_prices.py -q`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
git add api/whypoint/sources/prices.py api/tests/test_bars.py
git commit -m "feat(api): daily bar history source for alert rules"
```

---

### Task 3: 조건 판정 규칙 (순수 함수)

**Files:**
- Create: `api/whypoint/alerts/__init__.py`, `api/whypoint/alerts/rules.py`
- Test: `api/tests/test_alert_rules.py`

**Interfaces:**
- Consumes: `Bar` (Task 2)
- Produces (`whypoint.alerts.rules`):
  - `@dataclass(frozen=True) class RuleSpec: target_price: int | None; stop_price: int | None; chart_preset: str | None; chart_param: int | None`
  - `@dataclass(frozen=True) class Trigger: kind: str; basis: str; trade_date: date; threshold: int; observed: int; close: int; preset: str | None`
    - `threshold`: 넘은 기준값(목표가, 손절가, D의 이동평균 반올림, 하락 기준가 반올림). `observed`: 기준을 넘은 관측값(`close` 기준이면 종가, `touch`면 고가 또는 저가).
  - `def evaluate(bars: list[Bar], rule: RuleSpec, avg_cost: float | None, opened_at: date, as_of: date) -> list[Trigger]`

판정 규칙 (설계 §4.3):
- `as_of` 봉이 없으면 `[]`. 입력은 날짜순으로 정렬해 사용한다.
- 목표가: 종가 ≥ 목표가 → `close`, 아니면 고가 ≥ 목표가 → `touch`. 손절가: 종가 ≤ 손절가 → `close`, 아니면 저가 ≤ 손절가 → `touch`.
- `below_ma20`/`below_ma60`: 종가 < D까지 n개 종가 평균. **n+1개 봉이 없으면 이 조건은 판정하지 않는다**(D와 D−1 둘 다 이동평균이 있어야 "새로 충족"을 판단할 수 있다).
- `drop_pct`: 종가 ≤ `avg_cost × (1 − chart_param/100)`. `avg_cost` 또는 `chart_param`이 None이면 판정하지 않는다.
- 새로 충족: D에서 충족이고 D 직전 봉에서 같은 조건이 비충족일 때만. **직전 봉이 없거나 직전 봉 날짜가 `opened_at`보다 이르면 직전은 비충족으로 본다**(보유 시작 전의 상태로 알림을 막지 않는다).

- [ ] **Step 1: 실패하는 테스트 작성** (`api/tests/test_alert_rules.py`)

```python
from datetime import date, timedelta
from whypoint.alerts.rules import RuleSpec, Trigger, evaluate
from whypoint.sources.prices import Bar

D0 = date(2026, 11, 1)
OPEN = date(2026, 1, 1)


def bars(*closes, lows=None, highs=None):
    out = []
    for i, c in enumerate(closes):
        lo = lows[i] if lows else c
        hi = highs[i] if highs else c
        out.append(Bar(D0 + timedelta(days=i), c, hi, lo, c))
    return out


def rule(**kw):
    return RuleSpec(**{"target_price": None, "stop_price": None,
                       "chart_preset": None, "chart_param": None, **kw})


def last(b):
    return b[-1].trade_date


def test_stop_close_basis():
    b = bars(100, 95)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == [
        Trigger("price_stop", "close", last(b), 96, 95, 95, None)]


def test_stop_touch_basis_when_close_recovers():
    b = bars(100, 98, lows=[99, 94])
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == [
        Trigger("price_stop", "touch", last(b), 96, 94, 98, None)]


def test_stop_equal_to_close_counts():
    b = bars(100, 96)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b))[0].basis == "close"


def test_stop_not_repeated_while_condition_holds():
    b = bars(100, 95, 94)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b)) == []


def test_stop_realerts_after_a_day_above():
    b = bars(95, 100, 95)
    assert len(evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b))) == 1


def test_target_close_and_touch():
    b = bars(100, 110)
    assert evaluate(b, rule(target_price=110), 100.0, OPEN, last(b))[0].basis == "close"
    b = bars(100, 105, highs=[100, 112])
    t = evaluate(b, rule(target_price=110), 100.0, OPEN, last(b))[0]
    assert (t.kind, t.basis, t.observed, t.close) == ("price_target", "touch", 112, 105)


def test_ma20_cross_down():
    # 21 bars. MA20 at D = (19*100 + 90) / 20 = 99.5; at D-1 the close 100 is not below MA 100.
    b = bars(*([100] * 20), 90)
    assert evaluate(b, rule(chart_preset="below_ma20"), 100.0, OPEN, last(b)) == [
        Trigger("chart", "close", last(b), round(99.5), 90, 90, "below_ma20")]


def test_ma_skipped_when_history_too_short():
    b = bars(*([100] * 19), 90)  # 20 bars < n+1
    assert evaluate(b, rule(chart_preset="below_ma20"), 100.0, OPEN, last(b)) == []


def test_drop_pct():
    b = bars(95, 89)
    t = evaluate(b, rule(chart_preset="drop_pct", chart_param=10), 100.0, OPEN, last(b))
    assert t == [Trigger("chart", "close", last(b), 90, 89, 89, "drop_pct")]


def test_drop_pct_skipped_without_avg_cost():
    b = bars(95, 89)
    assert evaluate(b, rule(chart_preset="drop_pct", chart_param=10), None, OPEN, last(b)) == []


def test_previous_day_before_opening_counts_as_not_met():
    b = bars(95, 94)
    assert len(evaluate(b, rule(stop_price=96), 100.0, last(b), last(b))) == 1


def test_missing_as_of_bar_gives_nothing():
    b = bars(100, 95)
    assert evaluate(b, rule(stop_price=96), 100.0, OPEN, last(b) + timedelta(days=1)) == []


def test_no_rule_gives_nothing():
    b = bars(100, 50)
    assert evaluate(b, rule(), 100.0, OPEN, last(b)) == []
```

(`threshold`는 `round()`로 정수화한다. 테스트도 같은 `round(99.5)`를 기대값으로 쓴다.)

- [ ] **Step 2: 실패 확인**

Run: `cd api && .venv/bin/pytest tests/test_alert_rules.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'whypoint.alerts'`

- [ ] **Step 3: `RuleSpec`, `Trigger`, `evaluate` 구현** (조건별 `_met(bar, history) -> basis | None` 헬퍼를 두고 D와 D−1에 같은 함수를 적용)

- [ ] **Step 4: 통과 확인**

Run: `cd api && .venv/bin/pytest tests/test_alert_rules.py -q`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
git add api/whypoint/alerts api/tests/test_alert_rules.py
git commit -m "feat(api): pure rules for price and chart alert conditions"
```

---

### Task 4: 파이프라인 실행기 (`morning`, `evening`)

**Files:**
- Create: `api/whypoint/pipeline/__init__.py`, `api/whypoint/pipeline/run.py`
- Test: `api/tests/test_pipeline.py`

**Interfaces:**
- Consumes: `Alert`, `PriceSnapshot`, `Position.alerts` (Task 1), `Bar`, `BarSource`, `MarketBars` (Task 2), `RuleSpec`, `evaluate` (Task 3), `avg_cost` (`whypoint.holdings.calc`), `trade_rows` (`whypoint.holdings.service`)
- Produces (`whypoint.pipeline.run`):
  - `@dataclass class RunResult: snapshots: int; alerts: int; failed_codes: list[str]`
  - `def run_pipeline(session: Session, mode: str, bars: BarSource, today: date) -> RunResult` — `mode`는 `"morning"` 또는 `"evening"`, 그 외는 `ValueError`.
  - `def main(argv: list[str] | None = None) -> int` — `argv[0]`이 mode. `today`는 `datetime.now(ZoneInfo("Asia/Seoul")).date()`, 세션은 `make_engine(get_settings().database_url)`. 결과를 한 줄 로그로 남기고 0 반환. `if __name__ == "__main__": raise SystemExit(main())`.

동작:
- 대상: `status == "open"` 포지션. 종목 코드별로 `bars.daily_bars(code, today - timedelta(days=120))`를 **한 번만** 호출한다.
- 이력이 비면 `failed_codes`에 넣고 그 종목은 건너뛴다(예외 없음).
- 기록(두 모드 공통): 코드별 최신 봉 1개(오늘 날짜 봉 포함)를 `PriceSnapshot(run=mode)`로 저장.
- 판정(morning만): `trade_date < today`인 마지막 봉을 D로. 포지션마다 `evaluate(...)`. 이미 같은 `(position_id, kind, basis, trade_date)` 알림이 있으면 건너뛰고(먼저 조회), 없으면 `Alert`를 만든다. `payload = {"threshold", "observed", "close", "preset"}`. 팔 조건이 없는 포지션은 건너뛴다.
- 끝에 한 번 commit.

- [ ] **Step 1: 실패하는 테스트 작성** (`api/tests/test_pipeline.py`; `session` 픽스처 사용, 포지션은 `Position`+`Trade`+`SellRule`을 직접 만든다)

```python
TODAY = date(2026, 12, 4)
Y = date(2026, 12, 3)

class FakeBars:
    def __init__(self, by_code): self.by_code, self.calls = by_code, []
    def daily_bars(self, code, start):
        self.calls.append(code)
        return self.by_code.get(code, [])

# helper: open_position(session, user, code, stop=None, target=None, preset=None, param=None, status="open")
# helper: bar(d, close, low=None, high=None)

def test_morning_creates_alert_for_yesterdays_bar(session):
    p = open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    alert = session.query(Alert).one()
    assert (alert.position_id, alert.kind, alert.basis, alert.trade_date) == (p.id, "price_stop", "close", Y)
    assert alert.payload == {"threshold": 96, "observed": 95, "close": 95, "preset": None}
    assert result.alerts == 1


def test_morning_ignores_todays_bar(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 100), bar(TODAY, 90)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0


def test_rerun_does_not_duplicate_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 95)]})
    run_pipeline(session, "morning", fake, TODAY)
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert session.query(Alert).count() == 1


def test_one_failed_code_does_not_stop_others(session):
    open_position(session, "u1", "000660", stop=96)
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert result.failed_codes == ["000660"] and result.alerts == 1


def test_closed_positions_are_ignored(session):
    open_position(session, "u1", "005930", stop=96, status="closed")
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 95)]})
    assert run_pipeline(session, "morning", fake, TODAY).alerts == 0
    assert fake.calls == []


def test_evening_records_snapshot_including_today_and_makes_no_alerts(session):
    open_position(session, "u1", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y, 100), bar(TODAY, 90)]})
    result = run_pipeline(session, "evening", fake, TODAY)
    snap = session.query(PriceSnapshot).one()
    assert (snap.trade_date, snap.close, snap.run) == (TODAY, 90, "evening")
    assert result.alerts == 0 and session.query(Alert).count() == 0


def test_same_stock_held_by_two_users_is_fetched_once(session):
    open_position(session, "u1", "005930", stop=96)
    open_position(session, "u2", "005930", stop=96)
    fake = FakeBars({"005930": [bar(Y - timedelta(days=1), 100), bar(Y, 95)]})
    result = run_pipeline(session, "morning", fake, TODAY)
    assert fake.calls == ["005930"]
    assert result.alerts == 2 and session.query(PriceSnapshot).count() == 1


def test_unknown_mode_is_rejected(session):
    with pytest.raises(ValueError):
        run_pipeline(session, "noon", FakeBars({}), TODAY)
```

- [ ] **Step 2: 실패 확인**

Run: `cd api && .venv/bin/pytest tests/test_pipeline.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'whypoint.pipeline'`

- [ ] **Step 3: `RunResult`, `run_pipeline`, `main` 구현**

- [ ] **Step 4: 통과 확인**

Run: `cd api && .venv/bin/pytest tests/test_pipeline.py -q`
Expected: PASS

- [ ] **Step 5: 로컬 스모크 실행** (로컬 SQLite, 실제 시세. 네트워크가 필요한 수동 확인이며 CI에서는 하지 않는다)

Run: `cd api && .venv/bin/python -m whypoint.pipeline.run evening`
Expected: 종료 코드 0, `snapshots=... alerts=0 failed_codes=[...]` 형태의 로그 한 줄. 로컬 DB에 open 포지션이 없으면 `snapshots=0`.

- [ ] **Step 6: 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
git add api/whypoint/pipeline api/tests/test_pipeline.py
git commit -m "feat(api): daily pipeline that records bars and creates alerts"
```

---

### Task 5: 알림 API

**Files:**
- Create: `api/whypoint/api/alerts.py`
- Modify: `api/whypoint/schemas.py`, `api/whypoint/main.py`
- Test: `api/tests/test_alerts_api.py`

**Interfaces:**
- Consumes: `Alert` (Task 1), `get_current_user`, `get_session` (`whypoint.api.deps`)
- Produces:
  - `class AlertOut(BaseModel)`: `id: str`, `position_id: str`, `stock_code: str`, `stock_name: str`, `kind: str`, `basis: str`, `trade_date: date`, `threshold: int`, `observed: int`, `close: int`, `preset: str | None`, `reason_types: list[str]`, `reason_memo: str | None`(포지션의 **현재** 최신 버전 이유), `created_at: datetime`, `read_at: datetime | None`
  - `GET /alerts` → `list[AlertOut]`, 본인 것만, `created_at` 내림차순 후 `trade_date` 내림차순, 최대 100개
  - `GET /alerts/unread-count` → `{"count": int}`
  - `POST /alerts/{alert_id}/read` → 204. 본인 것이 아니거나 없으면 404(`NotFound` 예외 재사용). 이미 읽은 알림은 `read_at` 유지.

- [ ] **Step 1: 실패하는 테스트 작성** (`api/tests/test_alerts_api.py`; `client`, `auth_as`, `session`/`engine` 픽스처, 알림은 DB에 직접 삽입)

```python
def test_lists_own_alerts_newest_first_with_stock_and_reason(client, auth_as, ...):
    # u1: 두 알림(어제·오늘 생성), 이유 types=["earnings"], memo="HBM"
    auth_as("user-1")
    body = client.get("/alerts").json()
    assert [a["trade_date"] for a in body] == ["2026-12-03", "2026-12-02"]
    assert body[0]["stock_name"] == "삼성전자"
    assert body[0]["reason_types"] == ["earnings"] and body[0]["reason_memo"] == "HBM"
    assert body[0]["threshold"] == 96 and body[0]["read_at"] is None


def test_other_users_alerts_are_invisible(client, auth_as, ...):
    # user-2의 알림 1개만 존재
    auth_as("user-1")
    assert client.get("/alerts").json() == []
    assert client.get("/alerts/unread-count").json() == {"count": 0}


def test_mark_read_reduces_unread_count(client, auth_as, ...):
    auth_as("user-1")
    assert client.get("/alerts/unread-count").json() == {"count": 2}
    assert client.post(f"/alerts/{alert_id}/read").status_code == 204
    assert client.get("/alerts/unread-count").json() == {"count": 1}


def test_cannot_mark_other_users_alert_read(client, auth_as, ...):
    auth_as("user-1")
    assert client.post(f"/alerts/{user2_alert_id}/read").status_code == 404


def test_unknown_alert_is_404(client, auth_as):
    auth_as("user-1")
    assert client.post("/alerts/nope/read").status_code == 404
```

(`...`는 데이터 삽입용 픽스처. 기존 `test_positions_api.py`의 픽스처 스타일을 따른다.)

- [ ] **Step 2: 실패 확인**

Run: `cd api && .venv/bin/pytest tests/test_alerts_api.py -q`
Expected: FAIL — `/alerts`가 404

- [ ] **Step 3: `AlertOut`, `api/whypoint/api/alerts.py` 라우터(`prefix="/alerts"`) 구현, `main.py`에 `include_router`.** 고정 경로 `/unread-count`가 `/{alert_id}` 경로보다 먼저 매칭되도록 선언 순서를 둔다.

- [ ] **Step 4: 통과 확인**

Run: `cd api && .venv/bin/pytest tests/test_alerts_api.py -q`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
git add api/whypoint/api/alerts.py api/whypoint/schemas.py api/whypoint/main.py api/tests/test_alerts_api.py
git commit -m "feat(api): alerts list, unread count and mark-read endpoints"
```

---

### Task 6: 웹 알림 화면과 헤더 미읽음 표시

**Files:**
- Modify: `web/lib/types.ts`, `web/components/AppHeader.tsx`
- Create: `web/lib/alertText.ts`, `web/lib/alertText.test.ts`, `web/app/alerts/page.tsx`

**Interfaces:**
- Consumes: Task 5 API, 기존 `apiFetch`, `useApi`, `AuthGate`, `AppHeader`, `formatKRW`, `formatDateKR`, `reasonLine`, `CHART_PRESETS`/`labelOf`
- Produces:
  - `type AlertItem` (`web/lib/types.ts`) — `AlertOut`과 같은 필드
  - `export function alertMessage(a: AlertItem): string` (`web/lib/alertText.ts`)

문구(고정 틀, 날짜는 `formatDateKR`, 금액은 `formatKRW`):

| kind / basis | 문구 |
|---|---|
금액 뒤에 조사가 붙지 않게(받침에 따라 "원으로/원가"가 어색해지는 문제를 피함) 사실을 나열하는 형식으로 쓴다.

| kind / basis | 문구 |
|---|---|
| price_stop / close | `손절가 {threshold} · {날짜} 종가 {observed} (손절가 이하)` |
| price_stop / touch | `손절가 {threshold} · {날짜} 장중 저가 {observed} (종가 {close})` |
| price_target / close | `목표가 {threshold} · {날짜} 종가 {observed} (목표가 이상)` |
| price_target / touch | `목표가 {threshold} · {날짜} 장중 고가 {observed} (종가 {close})` |
| chart / below_ma20, below_ma60 | `{날짜} 종가 {close} · {20|60}일 이동평균 {threshold} 아래` |
| chart / drop_pct | `{날짜} 종가 {close} · 평균 매수가 대비 하락 기준 {threshold} 이하` |

- [ ] **Step 1: 실패하는 테스트 작성** (`web/lib/alertText.test.ts`)

```ts
import { describe, expect, it } from "vitest";
import { alertMessage } from "./alertText";
import type { AlertItem } from "./types";

const base: AlertItem = {
  id: "a", position_id: "p", stock_code: "005930", stock_name: "삼성전자",
  kind: "price_stop", basis: "close", trade_date: "2026-12-03",
  threshold: 96000, observed: 95000, close: 95000, preset: null,
  reason_types: ["earnings"], reason_memo: null, created_at: "2026-12-04T00:00:00Z", read_at: null,
};

describe("alertMessage", () => {
  it("states a stop hit on the close", () => {
    expect(alertMessage(base)).toBe("손절가 96,000원 · 2026년 12월 3일 종가 95,000원 (손절가 이하)");
  });
  it("states an intraday touch with the close", () => {
    expect(alertMessage({ ...base, basis: "touch", observed: 94000, close: 98000 })).toBe(
      "손절가 96,000원 · 2026년 12월 3일 장중 저가 94,000원 (종가 98,000원)");
  });
  it("states a target touch", () => {
    expect(alertMessage({ ...base, kind: "price_target", basis: "touch", threshold: 110000, observed: 112000, close: 105000 }))
      .toBe("목표가 110,000원 · 2026년 12월 3일 장중 고가 112,000원 (종가 105,000원)");
  });
  it("states a moving-average cross", () => {
    expect(alertMessage({ ...base, kind: "chart", preset: "below_ma20", threshold: 99500, close: 90000 })).toBe(
      "2026년 12월 3일 종가 90,000원 · 20일 이동평균 99,500원 아래");
  });
  it("states a drop below the percent level", () => {
    expect(alertMessage({ ...base, kind: "chart", preset: "drop_pct", threshold: 90000, close: 89000 })).toBe(
      "2026년 12월 3일 종가 89,000원 · 평균 매수가 대비 하락 기준 90,000원 이하");
  });
  it("never tells the user to sell", () => {
    for (const kind of ["price_stop", "price_target", "chart"] as const) {
      expect(alertMessage({ ...base, kind, preset: kind === "chart" ? "drop_pct" : null })).not.toMatch(/팔|매도하|손절하/);
    }
  });
});
```

- [ ] **Step 2: 실패 확인**

Run: `cd web && npm test -- alertText`
Expected: FAIL — `Cannot find module './alertText'`

- [ ] **Step 3: `AlertItem` 타입, `alertMessage` 구현**

- [ ] **Step 4: 통과 확인**

Run: `cd web && npm test -- alertText`
Expected: PASS

- [ ] **Step 5: `/alerts` 화면과 헤더 구현**
  - `web/app/alerts/page.tsx`: `AuthGate` + `AppHeader title="알림"`, `useApi<AlertItem[]>("/alerts")`. 항목마다 종목명, `alertMessage`, `reasonLine(reason_types, reason_memo)`(있을 때 "산 이유: …"), 안 읽은 항목 강조. 누르면 `POST /alerts/{id}/read` 후 `router.push(\`/positions/${position_id}\`)`(이미 읽은 것은 바로 이동). 빈 목록이면 "아직 알림이 없어요." 목록 아래에 고정 안내 한 줄: "가격 알림은 직전 거래일 일봉(종가·장중 고가·저가) 기준으로 매일 아침 확인해요."
  - `AppHeader`: nav에 "알림" 링크 추가, `useApi<{count: number}>("/alerts/unread-count")`로 1 이상이면 개수 표시. 실패하면 개수 없이 링크만.

- [ ] **Step 6: 웹 전체 검증 후 커밋**

```bash
cd web && npm run lint && npm run typecheck && npm test && npm run build
git add web/lib/types.ts web/lib/alertText.ts web/lib/alertText.test.ts web/app/alerts web/components/AppHeader.tsx
git commit -m "feat(web): alerts page and unread count in header"
```
Expected: 모두 통과, 빌드 라우트 목록에 `/alerts` 포함.

---

### Task 7: 스케줄 워크플로와 문서

**Files:**
- Create: `.github/workflows/pipeline.yml`
- Modify: `README.md`

**Interfaces:**
- Consumes: `python -m whypoint.pipeline.run <mode>` (Task 4)

워크플로 요구:
- `on.schedule`: `"30 7 * * 1-5"`(16:30 KST 평일, evening), `"0 23 * * *"`(08:00 KST 매일, morning). `on.workflow_dispatch.inputs.mode`(choice: morning/evening).
- mode 결정: `workflow_dispatch`면 입력값, schedule이면 `github.event.schedule == '30 7 * * 1-5'` → evening, 그 외 morning.
- job: ubuntu-latest, `working-directory: api`, Python 3.12, `pip install .`, `env: DATABASE_URL: ${{ secrets.DATABASE_URL }}`, `concurrency: pipeline`(동시 실행 방지), `timeout-minutes: 15`.
- 시크릿이 비어 있으면 명확한 메시지로 실패(`test -n "$DATABASE_URL"`).

- [ ] **Step 1: 워크플로 작성 후 YAML 구조 확인**

Run: `cd /Users/yun/Study/Why_Point && api/.venv/bin/python -c "import yaml,sys; d=yaml.safe_load(open('.github/workflows/pipeline.yml')); on=d[True] if True in d else d['on']; print(sorted(on), [s['cron'] for s in on['schedule']])"`
Expected: `['schedule', 'workflow_dispatch'] ['30 7 * * 1-5', '0 23 * * *']`

- [ ] **Step 2: README 갱신** — "지금 되는 것"에 가격·차트 알림과 알림 목록 추가(판정 시각·종가/장중 기준·새로 충족 시에만 알림), "배포"에 GitHub 시크릿 `DATABASE_URL` 입력과 Actions의 수동 실행(workflow_dispatch)으로 첫 확인하는 단계 추가, 알려진 제약에 cron 지연과 `price_snapshots` 관찰 목적 추가.

- [ ] **Step 3: 전체 검증 후 커밋**

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest -q
cd ../web && npm run lint && npm run typecheck && npm test && npm run build
cd .. && git add .github/workflows/pipeline.yml README.md
git commit -m "ci: schedule the alert pipeline and document setup"
```

- [ ] **Step 4: 사용자 작업 안내 (에이전트는 시크릿을 입력하지 않는다)**
  1. GitHub 저장소 Settings → Secrets and variables → Actions → `DATABASE_URL`에 Render와 같은 Supabase 연결 문자열 입력.
  2. 푸시 후 Render 배포가 `alembic upgrade head`로 0002를 적용하는지 Render 로그로 확인.
  3. Actions → pipeline → Run workflow(mode=evening)로 한 번 실행해 성공 확인, 이어 mode=morning 실행.
  4. 웹 `/alerts` 화면이 열리는지(알림이 없으면 빈 목록) 확인.
