# Plan 5: 데모 계정 (둘러보기) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 로그인 화면의 "데모로 둘러보기" 한 번으로, 방문자 전용 익명 계정에 예시 데이터(보유·약화 알림·가격 알림·복기)가 채워진 앱을 보여 준다.

**Architecture:** Supabase 익명 로그인 → `POST /demo/seed`가 그 사용자를 `demo_users`에 표시하고 예시 데이터를 한 트랜잭션으로 넣는다. pipeline은 `demo_users`의 포지션을 모든 단계에서 빼고, 마지막에 24시간 지난 데모 사용자를 지운다. 웹은 익명 세션이면 안내 띠를 띄우고 푸시 줄을 숨긴다.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, pytest / Next.js 16, React 19, supabase-js 2.120, vitest

**Spec:** `docs/superpowers/specs/2026-12-19-plan-5-demo-account-design.md`

## Global Constraints

- 데모 사용자의 포지션은 시세 판정, DART 수집, LLM 이유 구조화·판정, 약화 알림, 푸시 대상이 아니다. 방문자 수에 비례해 LLM·DART 호출이 늘면 실패다.
- `POST /demo/seed`는 JWT의 `is_anonymous`가 true가 아니면 403이며 데이터를 만들지 않는다.
- 예시 데이터는 코드 상수로만 만든다. 실사용 DB에서 복사하지 않는다.
- 예시 약화 알림의 공시 값은 그대로 쓴다.
  - 종목 `373220`(LG에너지솔루션)
  - 접수번호 `20251217800800`
  - 제목 `단일판매ㆍ공급계약해지`
  - 링크 `https://dart.fss.or.kr/dsp/viewer.do?rcpNo=20251217800800`
  - 공시일 `2025-12-17`
  - 인용문 `거래 상대방의 일부 EV모델 생산 중단 결정 및 이에 따른 계약 해지 통보에 따른 사항입니다`
  - 근거는 평가셋 `eval/data/draft-B.jsonl`의 `dev-B-001` 본문이다.
- 안내 띠 문구는 `데모 계정입니다 · 준비된 예시 데이터`로 한다. 매수·매도를 권하는 표현은 쓰지 않는다.
- 데모 보관은 만든 지 24시간이 지나면 정리한다. `auth.users`는 `is_anonymous = true`인 행만, Postgres에서만 지운다.
- 로그에는 사용자 id, 토큰, 메모를 남기지 않는다. 예외는 타입 이름만 남긴다.
- 새 의존성은 추가하지 않는다.

## Review Focus

1. **익명 사용자가 시드 없이 바로 `POST /positions/buy`를 부를 때:** 그 포지션도 pipeline에서 빠져야 한다 → Task 2 `test_anonymous_buy_without_seed_is_excluded`
2. **시드를 두 번(더블클릭·재시도) 부를 때:** 예시 데이터는 한 벌뿐이어야 한다 → Task 3 `test_seed_twice_creates_one_set`
3. **실사용 사용자의 데이터:** 정리 단계에서 절대 지워지면 안 된다. 24시간이 안 된 데모 데이터도 남아야 한다 → Task 4 `test_cleanup_only_old_demo_users`
4. **시드된 알림:** 다음 pipeline에서 푸시로 나가면 안 된다 → Task 3 `test_seeded_alerts_are_not_pushed`
5. **정리 뒤에도 토큰이 살아 있는 데모 세션:** 빈 목록이면 한 번만 다시 시드하고, 무한 반복하지 않아야 한다 → Task 5 `shouldReseed` 테스트

---

### Task 1: 데모 사용자 표시와 익명 claim

**Files:**
- Modify: `api/whypoint/models.py` (add `DemoUser`)
- Create: `api/migrations/versions/0007_demo_users.py`
- Modify: `api/whypoint/core/auth.py`
- Test: `api/tests/test_auth.py`, `api/tests/test_models.py`

**Interfaces:**
- Produces:
  - `DemoUser` 테이블 `demo_users`: `user_id: str` PK, `created_at: datetime` tz, 기본값 now, `seeded: bool` 기본 False
  - `CurrentUser(id: str, is_anonymous: bool = False)`

- [ ] **Step 1: 실패하는 테스트**
  - `test_auth.py::test_anonymous_claim`: `is_anonymous: True`가 든 HS256 토큰이면 `CurrentUser.is_anonymous is True`이다. claim이 없으면 False다. `/me` 테스트 앱이 `{"id", "is_anonymous"}`를 돌려주게 확장한다.
  - `test_models.py::test_demo_user_defaults`: `DemoUser(user_id="u")`를 저장하면 `seeded is False`이고 `created_at`이 채워져 있다.
- [ ] **Step 2: 실행해서 실패를 확인한다.** `cd api && .venv/bin/pytest tests/test_auth.py tests/test_models.py -q` → FAIL
- [ ] **Step 3: 구현한다**
  - `get_current_user`가 `bool(claims.get("is_anonymous", False))`를 담는다.
  - 0007 migration:
    - `demo_users`를 만든다. down_revision은 `"0006"`이다.
    - Postgres에서만 `alter table public.demo_users enable row level security`를 실행한다. 0006과 같은 방식으로 dialect를 확인한다.
    - downgrade는 테이블을 지운다.
- [ ] **Step 4: 통과를 확인한다.** 같은 명령 → PASS. `DATABASE_URL=sqlite:////private/tmp/m7.db .venv/bin/alembic upgrade head`도 통과해야 한다.
- [ ] **Step 5: 커밋한다.** `feat(demo): demo_users table and is_anonymous claim`

### Task 2: 익명 사용자 등록과 pipeline 제외

**Files:**
- Create: `api/whypoint/demo/__init__.py`, `api/whypoint/demo/users.py`
- Modify:
  - `api/whypoint/api/positions.py`, `api/whypoint/api/alerts.py`, `api/whypoint/api/push.py`: 라우터 `dependencies`
  - `api/whypoint/pipeline/run.py`: `_run_steps`의 포지션 쿼리
  - `api/whypoint/judge/service.py`: `_open_positions`
- Test: `api/tests/test_demo_users.py`

**Interfaces:**
- Produces:
  - `ensure_demo_user(session: Session, user_id: str) -> DemoUser`: 없으면 만들고 flush한다. 있으면 그대로 돌려준다.
  - `not_demo_position()`: `Position.user_id.not_in(select(DemoUser.user_id))` 조건식이다. 쿼리 두 곳이 `.where(..., not_demo_position())`로 쓴다.
  - `track_anonymous(user: CurrentUser = Depends(get_current_user), session = Depends(get_session)) -> None`: FastAPI 의존성이다. 익명이면 `ensure_demo_user` 후 commit하고, 아니면 아무것도 하지 않는다.

- [ ] **Step 1: 실패하는 테스트** (`auth_as`를 익명용으로 쓰려면 `CurrentUser(id=uid, is_anonymous=True)`를 넣는 fixture를 이 파일에 둔다)
  - `test_anonymous_buy_without_seed_is_excluded`
    - 익명 사용자가 `POST /positions/buy`를 하면 `demo_users`에 그 사용자 행이 생긴다.
    - 같은 날 `run_pipeline(..., mode="morning")`을 `tests/test_pipeline.py`의 `FakeBars` 방식과 conftest의 `FakeDart`, `FakeLlm`으로 돌리면 그 종목에 대한 `daily_bars`, DART, LLM 호출이 0건이다.
    - 실사용자 포지션은 평소처럼 호출된다.
  - `test_real_user_not_registered`: 익명이 아닌 사용자의 요청은 `demo_users`에 행을 만들지 않는다.
  - `test_judge_skips_demo_positions`: 데모 사용자의 open 포지션과 이유 카드가 있어도 `enrich_pending`·`judge_pending`이 LLM을 부르지 않는다.
- [ ] **Step 2: 실행해서 실패를 확인한다.** `.venv/bin/pytest tests/test_demo_users.py -q` → FAIL
- [ ] **Step 3: 구현한다**
  - `track_anonymous`를 positions, alerts, push 세 라우터의 `APIRouter(dependencies=[...])`에 건다.
  - 두 포지션 쿼리에 `not_demo_position()`을 더한다.
  - `create_weaken_alerts`는 판정에서 출발하는데, 판정이 데모 포지션에 생기지 않으므로 고치지 않는다.
- [ ] **Step 4: 통과를 확인한다.** `.venv/bin/pytest -q` 전체가 PASS여야 한다(기존 테스트가 실사용자 경로를 지킨다).
- [ ] **Step 5: 커밋한다.** `feat(demo): register anonymous users and skip them in the pipeline`

### Task 3: 예시 데이터 시드와 `POST /demo/seed`

**Files:**
- Create: `api/whypoint/demo/seed.py`, `api/whypoint/api/demo.py`
- Modify: `api/whypoint/main.py` (include router)
- Test: `api/tests/test_demo_seed.py`

**Interfaces:**
- Consumes: `ensure_demo_user`, `DemoUser.seeded` (Task 1·2), `holdings/calc.py`의 `realized_return_pct`, `holding_days`, `followed_rule`, `SellRuleRow`, `TradeRow`
- Produces:
  - `DEMO_WEAKEN: dict`: Global Constraints의 공시 값(stock_code, rcept_no, title, url, published, quote)
  - `seed_demo(session: Session, user_id: str, today: date) -> bool`: 이번 호출에서 넣었으면 True, 이미 시드됐으면 False
  - `POST /demo/seed`: 익명이 아니면 403(`{"detail": "demo only"}`). 성공하면 `200 {"seeded": bool}`

- [ ] **Step 1: 실패하는 테스트** (각 테스트는 Stock `373220`, `005930`, `005380`, `035420`을 먼저 넣는다)
  - `test_non_anonymous_forbidden`: 실사용자의 `POST /demo/seed`는 403이고 포지션 0건이다.
  - `test_seed_contents`: 익명 사용자로 호출하면 다음이 모두 맞아야 한다.
    - `GET /positions`가 open 2건(`373220`, `005930`)을 돌려준다.
    - `373220`의 `reason_status == "review"`이다.
    - `GET /alerts`에 `kind == "reason_weaken"`이 1건 있다. `quote`, `url`, `title`은 `DEMO_WEAKEN`과 같고 `user_action is None`이다.
    - 가격·차트 알림이 1건 이상 있다.
    - `GET /reviews/summary`에 매도 완료 2건이 반영된다.
  - `test_seed_twice_creates_one_set`: 두 번 호출하면 두 번째는 `{"seeded": false}`이고, 포지션·알림 수가 첫 호출 뒤와 같다.
  - `test_seeded_alerts_are_not_pushed`: 시드 후 `send_pending_pushes(session, sender)`의 sender 호출이 0건이다. 시드 알림의 `pushed_at`은 모두 not null이다.
  - `test_demo_quote_in_eval_body`: `dev-B-001` 행 본문을 공백 정규화하면 `DEMO_WEAKEN["quote"]`가 들어 있다(`judge/verify.quote_verified` 사용).
  - `test_sell_reviews_match_calc`: 시드한 각 매도의 `SellReview`의 `return_pct`, `holding_days`, `followed_rule`이 그 거래로 calc 함수를 돌린 값과 같다.
- [ ] **Step 2: 실행해서 실패를 확인한다.** `.venv/bin/pytest tests/test_demo_seed.py -q` → FAIL
- [ ] **Step 3: 구현한다**
  - **동시 호출 방지:**
    - `ensure_demo_user` 다음에 `update(DemoUser).where(user_id==, seeded==False).values(seeded=True)`를 실행한다.
    - rowcount가 1이 아니면 False를 돌려준다. 이렇게 해야 동시 호출에도 한 번만 넣는다.
    - 그 뒤 ORM 객체를 직접 만들어 **한 번만 commit**한다. 서비스 함수는 중간에 commit하므로 쓰지 않는다.
  - **데이터 구성** (가격·메모 문구는 구현자 판단, 안전 원칙 준수):
    - **A `373220` open:**
      - 매수일 `2025-11-03`
      - 이유 카드 v1, types `["contract"]`, 메모는 dev-B-001 메모
      - 팔 조건 `notify_on_weaken=True` + 손절가
      - 약화 알림: `kind="reason_weaken"`, `basis=rcept_no`, `trade_date=2025-12-17`, `payload={"title","url","label": important_label(title),"quote","reason_card_id": <A 카드 id>}`, `judgment_id=None`, 안 읽음
    - **B `005930` open:** 매수일 `today-20`. 이유 카드 `["earnings"]`, 팔 조건 `chart_preset="below_ma20"`. 차트 알림 1건(읽음, `trade_date=today-5`, payload `threshold`·`observed`·`close`·`preset`)과 목표가 알림 1건(안 읽음, `basis="touch"`)
    - **C `005380` closed:** 매수 `today-120`, 매도 `today-30`, `sell_reason="target_hit"`, 목표가에 닿은 가격
    - **D `035420` closed:** 매수 `today-90`, 매도 `today-10`, `sell_reason="reason_weak"`
    - 모든 알림의 `pushed_at`은 now다.
  - **라우터:** `api/demo.py`는 `get_current_user`로 익명 여부를 보고 `seed_demo(session, user.id, date.today())`를 호출한다.
- [ ] **Step 4: 통과를 확인한다.** `.venv/bin/pytest -q && .venv/bin/ruff check .` → PASS
- [ ] **Step 5: 커밋한다.** `feat(demo): seed endpoint with a real-disclosure weaken alert`

### Task 4: 오래된 데모 사용자 정리

**Files:**
- Modify: `api/whypoint/demo/users.py`, `api/whypoint/pipeline/run.py` (`run_pipeline`)
- Test: `api/tests/test_demo_users.py`

**Interfaces:**
- Produces:
  - `cleanup_demo_users(session: Session, now: datetime, max_age: timedelta = timedelta(hours=24)) -> int`: 지운 데모 사용자 수
  - `RunResult.demo_cleaned: int`

- [ ] **Step 1: 실패하는 테스트**
  - `test_cleanup_only_old_demo_users`
    - 준비: 25시간 된 데모 사용자 X(시드 데이터와 푸시 구독 포함), 1시간 된 데모 사용자 Y, 실사용자 Z
    - 기대: 정리 뒤 X의 포지션·거래·카드·알림·구독·`demo_users` 행이 0건이다. Y와 Z는 그대로다. 반환값은 1이다.
  - `test_cleanup_failure_keeps_earlier_steps`
    - 준비: 정리를 예외로 만든다(monkeypatch).
    - 기대: `run_pipeline`이 예외 없이 끝나고, 같은 실행의 시세 스냅샷이 남는다. 로그에는 `demo cleanup aborted: <Type>`만 찍힌다.
- [ ] **Step 2: 실행해서 실패를 확인한다.** → FAIL
- [ ] **Step 3: 구현한다**
  - **삭제 순서:** 대상 사용자의 포지션은 `session.delete`(ORM cascade가 거래·카드·팔 조건·복기·알림을 지운다)로 지운다. 이어서 `PushSubscription`, `DemoUser` 행을 지운다.
  - **auth.users:** `session.get_bind().dialect.name == "postgresql"`일 때만 `delete from auth.users where id = any(:ids) and is_anonymous`를 실행한다. id는 uuid로 캐스팅한다.
  - **pipeline 연결:** `run_pipeline`에서 push 단계 다음에 자기 try/commit/rollback으로 붙인다.
- [ ] **Step 4: 통과를 확인한다.** `.venv/bin/pytest -q && .venv/bin/ruff check .` → PASS
- [ ] **Step 5: 커밋한다.** `feat(demo): pipeline removes demo users older than 24h`

### Task 5: 웹 데모 진입, 안내 띠, 문서

**Files:**
- Create: `web/lib/demo.ts`, `web/lib/demo.test.ts`
- Modify:
  - `web/app/login/page.tsx`: 버튼
  - `web/components/AppHeader.tsx`: 안내 띠
  - `web/components/PushToggle.tsx`: 데모면 숨김
  - `web/app/page.tsx`: 빈 목록 재시드
- Modify docs:
  - `README.md`: "알려진 한계"의 데모 문장과 상단 링크 줄
  - `docs/deployment.md`: 익명 로그인 켜기 단계

**Interfaces:**
- Consumes: `POST /demo/seed` → `{"seeded": boolean}` (Task 3)
- Produces:
  - `isDemoUser(user: { is_anonymous?: boolean } | null | undefined): boolean`
  - `shouldReseed(isDemo: boolean, count: number, alreadyTried: boolean): boolean`: `isDemo && count === 0 && !alreadyTried`
  - `startDemo(): Promise<void>`: `signInAnonymously()` 다음에 `apiFetch("/demo/seed", { method: "POST" })`
  - `useIsDemo(): boolean`: 세션 user로 계산한다.

- [ ] **Step 1: 실패하는 테스트** `demo.test.ts`
  - `isDemoUser`가 `{is_anonymous: true}`면 true이고, false·undefined·null이면 false다.
  - `shouldReseed(true, 0, false)`는 true이다. `(true, 0, true)`, `(false, 0, false)`, `(true, 2, false)`는 false다.
- [ ] **Step 2: 실행해서 실패를 확인한다.** `cd web && npx vitest run lib/demo.test.ts` → FAIL
- [ ] **Step 3: 구현한다**
  - **로그인 화면:** Google 버튼 아래에 테두리 보조 버튼 `데모로 둘러보기`를 둔다. 누르면 `startDemo()`가 끝난 뒤 `router.replace("/")`로 이동한다. 실패하면 기존 에러 문단에 메시지를 보여 준다.
  - **AppHeader:**
    - `useIsDemo()`가 true면 헤더 위에 `데모 계정입니다 · 준비된 예시 데이터` 띠를 띄운다. 기존 색 토큰을 쓴다.
    - 로그아웃 버튼 문구는 데모에서 `나가기`로 바꾼다.
  - **PushToggle:** 데모면 `null`을 렌더링한다.
  - **Holdings:** `shouldReseed`가 true면 seed를 한 번 호출하고 목록을 다시 불러온다. 시도 여부는 ref로 기억한다.
  - **문서:**
    - README "알려진 한계"의 "데모 계정은 아직 없어" 문장을 데모 안내로 바꾼다. 로그인 화면의 "데모로 둘러보기"와 하루 뒤 정리를 적는다.
    - `docs/deployment.md` 배포 절에 단계를 추가한다: "Supabase → Authentication → Sign In / Providers → Anonymous sign-ins 켜기(IP당 속도 제한은 기본값 유지)" 및 "migration 0007이 Render 배포 때 적용됨".
- [ ] **Step 4: 통과를 확인한다.** `cd web && npm run lint && npm run typecheck && npm test && npm run build` → PASS
- [ ] **Step 5: 커밋한다.** `feat(web): demo entry, banner and reseed`
