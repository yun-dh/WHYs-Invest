# Why:Point Plan 1 — 기반과 수동 흐름 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** AI 없이, 사용자가 매수를 기록하고(이유 카드·팔 조건 포함), 보유 화면에서 수익률을 보고, 매도 후 이유별 복기를 볼 수 있는 배포된 웹앱(PWA).

**Architecture:** 모노레포. `api/`는 FastAPI + SQLAlchemy 2 + Alembic(Postgres, 테스트는 SQLite), `web/`는 Next.js(App Router, TS, Tailwind). 인증은 Supabase Auth가 발급한 JWT를 FastAPI가 검증. 모든 데이터는 FastAPI 경유. 시세는 `PriceSource` 어댑터 뒤에 둔다.

**Tech Stack:** Python 3.12, uv, FastAPI, SQLAlchemy 2, Alembic, PyJWT, pykrx, pytest, ruff / Next.js, TypeScript, Tailwind, @supabase/supabase-js, vitest / GitHub Actions, Vercel, Render, Supabase.

**Spec:** `docs/superpowers/specs/2026-12-02-why-point-mvp-design.md` (이 계획은 §5.2 저장소 구조, §5.3 중 `stocks·positions·trades·reason_cards·sell_rules·sell_reviews`, §5.4 기록·확인(보유 화면)·복기, §5.8, §5.9, §6의 1~2번을 구현). 파이프라인·LLM·푸시·데모 계정·`news_items·judgments·alerts·push_subscriptions`는 후속 계획.

## Global Constraints

- 반목표: 매수·매도 추천이나 "팔라"는 표현 금지, 화면 어디에도 매도 유도 버튼 없음. 매도 입력은 "기록"일 뿐이다.
- 모든 화면 하단 고정 문구: `투자 권유가 아닙니다. 산 이유와 원문을 보여 드릴 뿐, 판단은 직접 하세요.` (AI 고지 문구 "소식 판정과 요약에 생성형 AI를 사용합니다."는 AI가 붙는 계획 3에서 추가)
- 이유 유형 값(고정): `earnings`(실적·성장성), `contract`(계약·사업 소식), `theme`(테마), `dividend`(배당), `chart`(차트 흐름), `recommendation`(유튜브·지인 추천), `other`(기타). 복수 선택.
- 팔 때 이유 값(고정): `target_hit`, `reason_weak`, `stop`, `need_cash`, `other`.
- 차트 프리셋 값(고정): `below_ma20`, `below_ma60`, `drop_pct`(매수가 대비 -N%, N은 `chart_param`).
- 포지션 상태: `open` / `closed`. 한 사용자·한 종목에 open 포지션은 최대 1개(추가 매수는 기존 포지션에 붙는다).
- 이유 카드는 수정 시 새 `version` 행 추가(덮어쓰지 않음). 사용자 삭제 시 포지션·거래·이유 카드·팔 조건·복기 전부 삭제.
- 모든 API는 `user_id` 스코프. 남의 리소스는 404(403 아님).
- 가격은 원 단위 정수, 수량 정수. 날짜는 `date`, 생성 시각은 UTC.
- 시크릿은 저장소에 커밋하지 않는다. 웹 번들에는 Supabase anon 키와 API URL만.
- 외부 API는 CI 테스트에서 호출하지 않는다(가짜 구현 주입).
- 비밀·키 발급, 계정 생성(Supabase·Vercel·Render)은 사용자가 직접 한다. 에이전트는 환경변수 이름과 설정 방법만 문서화.

## Review Focus

1. 보유 수량보다 많이 매도 입력 → 400, 데이터 불변 (Task 5)
2. 시세 조회 실패·종목 거래정지로 현재가가 없음 → 보유 화면이 깨지지 않고 `current_price: null`, 수익률 null (Task 7)
3. 매수가·수량 0/음수, 매도일이 첫 매수일보다 이른 경우 → 422/400 (Task 5)
4. 다른 사용자의 포지션 ID로 조회·수정·삭제 → 404 (Task 6, 8)
5. 부분 매도 후 추가 매수 시 평균단가 = 이동평균(매도는 평균단가를 바꾸지 않음), 전량 매도 후 같은 종목 재매수는 새 포지션 (Task 4, 5)

---

## File Structure

```
why-point/
├─ .gitignore, README.md
├─ .github/workflows/ci.yml
├─ render.yaml
├─ api/
│  ├─ pyproject.toml, alembic.ini, .env.example
│  ├─ migrations/env.py, migrations/versions/0001_initial.py
│  ├─ whypoint/
│  │  ├─ main.py                  FastAPI 앱, 라우터 등록, CORS, /health
│  │  ├─ core/{config,db,auth}.py
│  │  ├─ models.py                SQLAlchemy 모델 6개
│  │  ├─ schemas.py               Pydantic 입출력 + 고정 값 Literal
│  │  ├─ holdings/calc.py         순수 계산(수량·평균단가·수익률·복기 지표)
│  │  ├─ holdings/service.py      record_buy / record_sell / 조회
│  │  ├─ reasons/service.py       이유 카드 버전, 팔 조건
│  │  ├─ sources/prices.py        PriceSource, PykrxPrices
│  │  ├─ sources/stock_master.py  종목 마스터 적재
│  │  └─ api/{stocks,positions,reviews,deps}.py
│  └─ tests/ (conftest.py + 모듈별 test_*.py)
└─ web/
   ├─ app/{layout.tsx, page.tsx, login/page.tsx, buy/page.tsx, positions/[id]/page.tsx, review/page.tsx}
   ├─ components/{Disclaimer,ReasonForm,PositionCard,SellForm}.tsx
   ├─ lib/{api.ts, supabase.ts, format.ts, constants.ts}
   ├─ public/{manifest.webmanifest, icons/}
   └─ vitest 설정
```

---

### Task 1: 저장소 스캐폴딩과 CI

**Files:**
- Create: 위 트리의 `.gitignore`, `README.md`, `api/pyproject.toml`, `api/whypoint/main.py`, `api/tests/test_health.py`, `web/`(create-next-app 산출물), `.github/workflows/ci.yml`

**Interfaces:**
- Produces: `whypoint.main.app: FastAPI` (`GET /health` → `{"status": "ok"}`), `uv run pytest`와 `uv run ruff check`가 `api/`에서 동작, `npm run lint|typecheck|test|build`가 `web/`에서 동작.

- [ ] **Step 1:** 디렉터리에서 `git init`, 기본 브랜치 `main`, `.gitignore`(Python, Node, `.env*` 단 `.env.example` 제외, `.next`, `.venv`). 설계 문서와 이 계획이 첫 커밋에 들어가도록 `docs/`를 포함.
- [ ] **Step 2: 실패하는 테스트** `api/tests/test_health.py::test_health_returns_ok` — `TestClient(app).get("/health")`가 200, `{"status": "ok"}`.
- [ ] **Step 3:** `api/pyproject.toml`(uv, Python 3.12, 의존성은 Tech Stack의 api 항목, dev: pytest·ruff·httpx), `whypoint/main.py`에 `app`과 `/health` 구현. 실행: `cd api && uv run pytest tests/test_health.py -v` → PASS.
- [ ] **Step 4:** `web/`에 `npx create-next-app@latest web --ts --tailwind --app --eslint --no-src-dir --use-npm`. `package.json`에 `typecheck`(`tsc --noEmit`)와 `test`(`vitest run`) 스크립트 추가, vitest 설치. `lib/format.ts`는 Task 9에서 만들므로 지금은 `vitest run --passWithNoTests`.
- [ ] **Step 5:** `ci.yml`: 두 잡. api(setup-uv → `uv sync` → `ruff check` → `pytest`), web(`npm ci` → lint → typecheck → test → build). 푸시와 PR에 실행. `README.md`에는 프로젝트 한 줄 소개와 "공모전 기획에서 출발" 정도만(상세는 Task 12).
- [ ] **Step 6:** 로컬에서 `uv run ruff check`, `uv run pytest`, `npm run lint && npm run typecheck && npm test && npm run build` 모두 통과 확인 후 커밋 `chore: scaffold monorepo with api, web, ci`.

---

### Task 2: DB 모델과 마이그레이션

**Files:**
- Create: `api/whypoint/core/config.py`, `api/whypoint/core/db.py`, `api/whypoint/models.py`, `api/alembic.ini`, `api/migrations/env.py`, `api/migrations/versions/0001_initial.py`, `api/.env.example`, `api/tests/conftest.py`, `api/tests/test_models.py`

**Interfaces:**
- Produces:
  - `Settings(database_url: str, supabase_jwt_secret: str | None, supabase_jwks_url: str | None, cors_origins: list[str])` + `get_settings() -> Settings` (lru_cache), 환경변수 `DATABASE_URL`, `SUPABASE_JWT_SECRET`, `SUPABASE_JWKS_URL`, `CORS_ORIGINS`(쉼표 구분).
  - `Base`(DeclarativeBase), `make_engine(url) -> Engine`, `get_session() -> Iterator[Session]`(FastAPI 의존성).
  - 모델(컬럼은 설계 §5.3과 동일, 리스트 컬럼은 이식성을 위해 `JSON`): `Stock(code PK str(6), name, market, dart_corp_code|None)`, `Position(id str uuid PK, user_id, stock_code FK, status, opened_at date, closed_at date|None)`, `Trade(id, position_id FK, side 'buy'|'sell', traded_at date, price int, qty int)`, `ReasonCard(id, position_id FK, version int, types JSON list, memo str|None, ai_summary str|None, keywords JSON list, weaken_conditions str|None, source_title str|None, status 'keep'|'review', created_at)`, `SellRule(position_id PK FK, target_price int|None, stop_price int|None, chart_preset str|None, chart_param int|None, notify_on_weaken bool default True)`, `SellReview(position_id PK FK, sell_reason, followed_rule bool, return_pct float, holding_days int)`.
  - 제약: `ReasonCard(position_id, version)` unique, `Position`은 `(user_id, stock_code)`에 `status='open'`일 때만 unique(Postgres partial unique index; SQLite도 partial index 지원).
  - `conftest.py` 픽스처: `session`(인메모리 SQLite에 `Base.metadata.create_all`), `client`(TestClient, `get_session` 오버라이드), `user_id`(고정 문자열), `other_user_id`. 인증 오버라이드는 Task 3.

- [ ] **Step 1: 실패하는 테스트** `test_models.py`: ① Position·Trade·ReasonCard를 저장하고 관계로 다시 읽힌다 ② 같은 `(user_id, stock_code)`에 open 포지션 두 개를 넣으면 `IntegrityError` ③ 둘째가 `closed`면 허용 ④ 같은 `(position_id, version)` 이유 카드 중복은 `IntegrityError`.
- [ ] **Step 2:** `uv run pytest tests/test_models.py -v` → FAIL(모델 없음).
- [ ] **Step 3:** `config.py`, `db.py`, `models.py` 구현(SQLAlchemy 2 `Mapped` 스타일, id는 `uuid4().hex` 문자열 기본값).
- [ ] **Step 4:** Alembic 초기화 후 `migrations/env.py`가 `Base.metadata`와 `get_settings().database_url`을 쓰게 하고, `alembic revision --autogenerate -m initial`로 `0001_initial` 생성·검토(partial unique index 포함 확인). `.env.example`에 환경변수 이름만 기재.
- [ ] **Step 5:** `uv run pytest -v` 전체 PASS, 로컬 SQLite로 `alembic upgrade head` 성공 확인, 커밋 `feat(api): db models and initial migration`.

---

### Task 3: 인증 (Supabase JWT 검증)

**Files:**
- Create: `api/whypoint/core/auth.py`, `api/whypoint/api/deps.py`, `api/tests/test_auth.py`
- Modify: `api/tests/conftest.py`(인증 오버라이드 픽스처 추가)

**Interfaces:**
- Consumes: `Settings`(Task 2).
- Produces: `@dataclass CurrentUser(id: str)`, `get_current_user(authorization: str | None = Header(None)) -> CurrentUser` (FastAPI 의존성). 헤더 없음·형식 오류·만료·서명 불일치·audience 불일치 → 401. `sub` 클레임이 `user.id`. audience는 `authenticated`.
  - 검증 방식: `supabase_jwks_url`이 설정돼 있으면 PyJWT `PyJWKClient`로 비대칭 키 검증, 아니면 `supabase_jwt_secret`으로 HS256. (Supabase 프로젝트가 어느 서명 방식인지는 대시보드의 JWT 설정에서 확인해야 한다 — 에이전트가 단정하지 말고 사용자에게 확인.)
  - 테스트 헬퍼: `conftest.py`의 `auth_as(user_id)` 픽스처가 `app.dependency_overrides[get_current_user]`를 설정.

- [ ] **Step 1: 실패하는 테스트** `test_auth.py`(HS256 모드, 테스트용 시크릿으로 `jwt.encode`): `test_valid_token_returns_sub`, `test_missing_header_401`, `test_expired_token_401`, `test_wrong_signature_401`, `test_wrong_audience_401`. 보호된 임시 엔드포인트가 필요하면 테스트 안에서 미니 FastAPI 앱에 `Depends(get_current_user)`를 달아 사용.
- [ ] **Step 2:** 실행 → FAIL.
- [ ] **Step 3:** `auth.py` 구현. JWKS 경로는 `PyJWKClient`를 주입 가능한 함수 인자로 두어 테스트 없이 두지 말고, 최소 1개 단위 테스트(가짜 클라이언트 주입)로 분기를 확인.
- [ ] **Step 4:** 실행 → PASS. `ruff check` 통과, 커밋 `feat(api): supabase jwt auth dependency`.

---

### Task 4: 순수 계산 모듈

**Files:**
- Create: `api/whypoint/holdings/__init__.py`, `api/whypoint/holdings/calc.py`, `api/tests/test_calc.py`

**Interfaces:**
- Produces(모두 순수 함수, `TradeLike = (side: str, traded_at: date, price: int, qty: int)` 튜플/dataclass `TradeRow`):
  - `held_qty(trades: list[TradeRow]) -> int` — 매수 합 − 매도 합.
  - `avg_cost(trades: list[TradeRow]) -> float | None` — **이동평균법**: 날짜·입력 순으로 순회, 매수 시 `(보유수량×평균 + 가격×수량)/(보유수량+수량)`, 매도는 평균을 바꾸지 않고 수량만 감소, 보유 0이면 None.
  - `return_pct(price: int | None, avg: float | None) -> float | None` — `(price-avg)/avg*100`, 둘 중 하나가 None이면 None.
  - `realized_return_pct(trades) -> float` — 전량 청산된 포지션용: `(매도금액 합 − 매수금액 합) / 매수금액 합 × 100`.
  - `holding_days(trades) -> int` — 첫 매수일부터 마지막 매도일까지 일수.
  - `followed_rule(sell_reason: str, price: int, rule: SellRuleRow | None) -> bool` — `target_hit`이면 `rule.target_price`가 있고 `price >= target_price`일 때 True, `stop`이면 `rule.stop_price`가 있고 `price <= stop_price`일 때 True, `reason_weak`이면 `rule.notify_on_weaken`일 때 True, 그 외 False.
  - `summarize_reviews(rows: list[ReviewRow]) -> list[ReasonTypeStat]` — `ReviewRow(types: list[str], return_pct: float, holding_days: int, followed_rule: bool)`, 결과 `ReasonTypeStat(type: str, count: int, avg_return_pct: float, avg_holding_days: float)` 이유 유형별(복수 유형이면 각 유형에 한 번씩 반영), `count` 내림차순. 별도로 `followed_rate(rows) -> float | None`(복기 건수 0이면 None).

- [ ] **Step 1: 실패하는 테스트** (각각 정확한 수치로):
  - `test_avg_cost_moving_average`: 매수 10주@1000, 매수 10주@2000 → 1500.0.
  - `test_sell_does_not_change_avg_cost`: 위에서 5주 매도 → 여전히 1500.0, `held_qty`=15.
  - `test_buy_after_partial_sell_uses_moving_average`: 10@1000, 매도 5, 매수 5@2000 → 보유 5×1000 + 5×2000 → 1500.0. 단순 평균(전체 매수 가중평균 1333.3)과 달라야 함을 단언.
  - `test_avg_cost_none_when_flat`, `test_return_pct_none_when_price_missing`, `test_return_pct_value`(1500 → 1650 = 10.0).
  - `test_realized_return_pct`, `test_holding_days`.
  - `test_followed_rule_*`: 목표가 도달/미도달, 손절 도달, reason_weak(알림 켬/끔), need_cash는 항상 False, rule이 None이면 `target_hit`도 False.
  - `test_summarize_reviews_multi_type_counts_each_type`, `test_followed_rate_none_when_empty`.
- [ ] **Step 2:** 실행 → FAIL. **Step 3:** `calc.py` 구현(추가 의존성 없이 표준 라이브러리). **Step 4:** PASS, 커밋 `feat(api): pure holdings calculations`.

---

### Task 5: 포지션 서비스 — 매수·매도 기록

**Files:**
- Create: `api/whypoint/holdings/service.py`, `api/tests/test_holdings_service.py`

**Interfaces:**
- Consumes: 모델(Task 2), `calc`(Task 4).
- Produces(예외는 `class DomainError(Exception)` 서브클래스 `NotFound`, `InvalidTrade`로 `holdings/service.py`에 정의):
  - `record_buy(session, user_id: str, stock_code: str, traded_at: date, price: int, qty: int) -> Position` — 해당 사용자·종목의 open 포지션이 있으면 거기에 buy Trade 추가, 없으면 새 Position(status open, opened_at=traded_at) 생성. 종목이 `stocks`에 없으면 `NotFound`. `price<=0` 또는 `qty<=0`이면 `InvalidTrade`.
  - `record_sell(session, user_id, position_id: str, traded_at: date, price: int, qty: int, sell_reason: str) -> Position` — 남의 포지션이거나 없으면 `NotFound`. `qty > held_qty`, `price<=0`, `qty<=0`, `traded_at < 첫 매수일`이면 `InvalidTrade`(데이터 변경 없음 — 같은 트랜잭션 안에서 검증 후 쓰기). 매도 후 `held_qty==0`이면 `status='closed'`, `closed_at=traded_at`, 그리고 `SellReview(sell_reason, followed_rule(...), realized_return_pct, holding_days)` 생성. 전량이 아니면 `sell_reason`은 저장하지 않고 마지막 전량 매도의 사유만 복기에 쓴다.
  - `delete_position(session, user_id, position_id) -> None` — 포지션과 딸린 거래·이유 카드·팔 조건·복기 삭제. 남의 것/없음은 `NotFound`.

- [ ] **Step 1: 실패하는 테스트**: `test_record_buy_creates_position`, `test_second_buy_same_stock_adds_to_open_position`(포지션 1개, trade 2개), `test_buy_unknown_stock_raises_notfound`, `test_buy_nonpositive_price_or_qty_raises`(0, -1 각각), `test_sell_more_than_held_raises_and_changes_nothing`(예외 후 trade 수·status 그대로), `test_sell_before_first_buy_date_raises`, `test_partial_sell_keeps_position_open_without_review`, `test_full_sell_closes_and_creates_review`(followed_rule, return_pct 수치 단언), `test_rebuy_after_close_creates_new_position`, `test_sell_other_users_position_raises_notfound`, `test_delete_position_removes_children`.
- [ ] **Step 2:** FAIL 확인. **Step 3:** 구현(한 함수 = 한 트랜잭션, `session.commit()`은 서비스 끝에서). **Step 4:** PASS, 커밋 `feat(api): record buy/sell service with validation`.

---

### Task 6: 이유 카드·팔 조건 서비스와 엔드포인트

**Files:**
- Create: `api/whypoint/reasons/service.py`, `api/whypoint/schemas.py`, `api/whypoint/api/positions.py`(이 태스크에서는 이유·팔 조건·삭제·매수·매도·단건 조회 라우트만), `api/tests/test_reasons_service.py`, `api/tests/test_positions_api.py`
- Modify: `api/whypoint/main.py`(라우터 등록, 도메인 예외 → HTTP 변환 핸들러: `NotFound`→404, `InvalidTrade`→400)

**Interfaces:**
- Consumes: Task 3 `get_current_user`, Task 5 서비스.
- Produces:
  - 서비스: `add_reason_version(session, user_id, position_id, types: list[str], memo: str | None, source_title: str | None) -> ReasonCard`(version = 기존 최댓값+1, `types`가 비었거나 고정 값 밖이면 `InvalidTrade`로 취급해 400; status는 `keep`), `latest_reason(session, position_id) -> ReasonCard | None`, `set_sell_rule(session, user_id, position_id, target_price: int | None, stop_price: int | None, chart_preset: str | None, chart_param: int | None, notify_on_weaken: bool) -> SellRule`(upsert; `target_price <= 0` 등 음수는 400, `chart_preset='drop_pct'`면 `chart_param` 필수).
  - 스키마: `BuyIn{stock_code, traded_at, price, qty, reason: ReasonIn|None, sell_rule: SellRuleIn|None}`, `ReasonIn{types, memo, source_title}`, `SellRuleIn{target_price, stop_price, chart_preset, chart_param, notify_on_weaken=True}`, `SellIn{traded_at, price, qty, sell_reason}`, 고정 값은 `Literal`로 검증(잘못된 값 → 422).
  - 라우트(전부 인증 필요): `POST /positions/buy`(BuyIn → PositionDetail 201), `GET /positions/{id}`, `PUT /positions/{id}/reason`(ReasonIn), `PUT /positions/{id}/sell-rule`(SellRuleIn), `POST /positions/{id}/sell`(SellIn), `DELETE /positions/{id}`(204). 응답 `PositionDetail`은 Task 7에서 정의하는 목록 항목 + `reason_history: list[ReasonOut]` 형태이므로, 이 태스크에서는 우선 `PositionDetail{id, stock_code, stock_name, status, held_qty, avg_cost, reason: ReasonOut|None, sell_rule: SellRuleOut|None, trades: list[TradeOut]}`로 만들고 Task 7에서 현재가 필드를 추가.

- [ ] **Step 1: 실패하는 테스트** (서비스): `test_reason_versions_increment_and_keep_history`(두 번 추가 → version 1,2, 둘 다 DB에 존재, `latest_reason`은 2), `test_reason_with_empty_types_raises`, `test_reason_with_unknown_type_raises`, `test_sell_rule_upsert`, `test_drop_pct_requires_param`.
  (API): `test_buy_with_reason_and_rule_one_shot`(한 번의 POST로 포지션·이유 v1·팔 조건 생성), `test_buy_without_reason_allowed`(나중에 하기), `test_buy_requires_auth_401`, `test_other_users_position_404_on_get_put_delete_sell`(네 경로 전부), `test_invalid_enum_422`, `test_sell_over_held_400`.
- [ ] **Step 2:** FAIL. **Step 3:** 구현. **Step 4:** PASS. 커밋 `feat(api): reason cards, sell rules, position endpoints`.

---

### Task 7: 시세 어댑터와 보유 목록

**Files:**
- Create: `api/whypoint/sources/prices.py`, `api/tests/test_prices.py`, `api/tests/test_holdings_list.py`
- Modify: `api/whypoint/api/positions.py`(`GET /positions` 추가), `api/whypoint/schemas.py`(`PositionListItem`, `PositionDetail`에 현재가 필드 추가), `api/whypoint/main.py`(PriceSource 의존성 `get_price_source`)

**Interfaces:**
- Produces:
  - `class PriceSource(Protocol): def latest_close(self, codes: list[str]) -> dict[str, int]` — 조회에 실패했거나 가격이 없는 종목은 **딕셔너리에서 빠진다**(예외를 던지지 않는다).
  - `PykrxPrices` — pykrx `stock.get_market_ohlcv_by_ticker(최근 영업일)`로 종가 조회. 어떤 예외든 잡아 로깅하고 빈 dict 반환(스크래핑 기반이라 깨질 수 있음). 실제 네트워크 호출은 테스트하지 않고 통합 확인은 Task 12의 수동 단계.
  - `get_price_source() -> PriceSource` FastAPI 의존성(테스트에서 `FakePrices`로 오버라이드; `FakePrices(prices: dict[str,int])`는 `tests/conftest.py`).
  - `GET /positions?status=open|closed`(기본 open) → `list[PositionListItem]`: `{id, stock_code, stock_name, status, held_qty, avg_cost, current_price: int|None, return_pct: float|None, reason_types: list[str], reason_memo: str|None, reason_status: 'keep'|'review'|None, has_sell_rule: bool}`. open일 때만 시세를 조회하고(종목 코드는 한 번에 묶어서), closed는 `current_price=null`.

- [ ] **Step 1: 실패하는 테스트**: `test_list_open_with_prices`(수치: avg 1500, 현재가 1650 → return_pct 10.0), `test_list_missing_price_returns_nulls_not_error`(FakePrices가 해당 종목을 빼면 200과 `current_price: null`, `return_pct: null`), `test_list_price_source_exception_returns_nulls`(소스가 예외를 던지는 가짜여도 200 — `PykrxPrices` 자체 방어와 별개로 엔드포인트도 try/except), `test_list_scopes_to_user`(다른 사용자 포지션 미노출), `test_list_closed_has_no_price`, `test_list_without_reason_has_nulls`, `test_pykrx_prices_swallows_exceptions`(내부 pykrx 호출을 monkeypatch로 예외 발생시켜 `{}` 확인).
- [ ] **Step 2:** FAIL. **Step 3:** 구현. **Step 4:** PASS, 커밋 `feat(api): price source adapter and holdings list`.

---

### Task 8: 복기 요약과 종목 검색

**Files:**
- Create: `api/whypoint/api/reviews.py`, `api/whypoint/api/stocks.py`, `api/whypoint/sources/stock_master.py`, `api/tests/test_reviews_api.py`, `api/tests/test_stocks.py`
- Modify: `api/whypoint/main.py`

**Interfaces:**
- Consumes: Task 4 `summarize_reviews`/`followed_rate`, 모델.
- Produces:
  - `GET /reviews/summary` → `{review_count: int, followed_rate: float|None, by_reason_type: list[{type, count, avg_return_pct, avg_holding_days}]}` — 사용자의 closed 포지션만, 유형은 각 포지션의 **최신 이유 카드** 기준(이유 카드가 없으면 `types=['other']`가 아니라 집계에서 제외하지 말고 `type='none'`으로 `count`에 포함).
  - `GET /stocks/search?q=` → `list[{code, name, market}]`, 최대 10개. 이름 부분 일치(대소문자 무시, 앞뒤 공백 제거)와 코드 접두 일치. `q`가 비어 있으면 빈 리스트. `%`·`_` 같은 LIKE 와일드카드는 이스케이프.
  - `load_stock_master(session, rows: list[StockRow]) -> int`(upsert, 처리 건수 반환), `fetch_stock_master_pykrx() -> list[StockRow]`(KOSPI·KOSDAQ), CLI `python -m whypoint.sources.stock_master`가 둘을 이어서 실행.

- [ ] **Step 1: 실패하는 테스트**: `test_reviews_summary_counts_by_type_and_followed_rate`(포지션 3개 직접 시드), `test_reviews_summary_empty`(`review_count 0`, `followed_rate null`, 빈 리스트), `test_reviews_summary_scoped_to_user`, `test_search_by_name_substring`, `test_search_by_code_prefix`, `test_search_empty_query_returns_empty`, `test_search_escapes_like_wildcards`(`q="%"`가 전체 매칭하지 않음), `test_load_stock_master_upserts_idempotently`(두 번 실행해도 행 수 동일, 이름 변경은 갱신).
- [ ] **Step 2:** FAIL. **Step 3:** 구현. **Step 4:** PASS, 커밋 `feat(api): review summary and stock search`.

---

### Task 9: 웹 기반 — 인증, API 클라이언트, 레이아웃, PWA

**Files:**
- Create: `web/lib/{supabase,api,format,constants}.ts`, `web/lib/format.test.ts`, `web/lib/api.test.ts`, `web/components/Disclaimer.tsx`, `web/app/login/page.tsx`, `web/public/manifest.webmanifest`, `web/public/icons/`(192·512 PNG), `web/.env.example`
- Modify: `web/app/layout.tsx`(Disclaimer 고정, manifest 링크, 모바일 viewport), `web/app/page.tsx`(로그인 안 됐으면 `/login`으로)

**Interfaces:**
- Produces:
  - `constants.ts`: `REASON_TYPES: {value, label}[]`, `SELL_REASONS`, `CHART_PRESETS`(Global Constraints의 값과 한국어 라벨 그대로).
  - `format.ts`: `formatKRW(n: number | null): string`(null → `-`, 예 `12,300원`), `formatPct(p: number | null): string`(null → `-`, 부호 포함 `+10.0%`, 소수 1자리), `formatDateKR(iso: string): string`.
  - `api.ts`: `apiFetch<T>(path: string, init?: RequestInit): Promise<T>` — Supabase 세션의 access token을 `Authorization: Bearer`로 붙이고 `NEXT_PUBLIC_API_URL`을 접두. 401이면 로그아웃 후 `/login` 이동, 그 외 비-2xx는 `ApiError(status, detail)` throw.
  - `supabase.ts`: 브라우저용 클라이언트(`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`).
  - 로그인: Google OAuth 버튼 + 이메일 매직링크 입력(둘 다 `supabase.auth`).
  - 환경변수 이름: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`.

- [ ] **Step 1: 실패하는 테스트**: `format.test.ts` — `formatKRW(12300) === "12,300원"`, `formatKRW(null) === "-"`, `formatPct(10) === "+10.0%"`, `formatPct(-2.345) === "-2.3%"`, `formatPct(null) === "-"`. `api.test.ts` — fetch를 모킹해 토큰 헤더 부착, 404 → `ApiError.status 404`, 401 → 로그아웃 콜백 호출(세션·라우터는 주입 가능하게).
- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** 구현. 매니페스트: `name: "Why:Point"`, `display: standalone`, `start_url: /`, 아이콘 두 개(임시 단색 아이콘이어도 됨). `Disclaimer`는 Global Constraints 문구 그대로, 모든 페이지 하단 고정. **Step 4:** `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` 통과. 커밋 `feat(web): auth, api client, layout, pwa manifest`.
- [ ] **Step 5(수동 확인, 사용자 협조):** Supabase 프로젝트가 준비돼 `.env.local`이 채워진 뒤 `npm run dev`로 로그인 화면이 뜨고 로그인이 되는지 브라우저에서 확인. 아직 준비 전이면 이 스텝은 Task 12로 미룬다.

---

### Task 10: 웹 — 기록 흐름 (`/buy`)

**Files:**
- Create: `web/app/buy/page.tsx`, `web/components/ReasonForm.tsx`, `web/components/StockSearch.tsx`, `web/lib/buyForm.ts`, `web/lib/buyForm.test.ts`

**Interfaces:**
- Consumes: `apiFetch`, `constants`, 엔드포인트 `GET /stocks/search`, `POST /positions/buy`(Task 6/8).
- Produces:
  - `buyForm.ts`: `validateBuyForm(f: BuyFormState): Record<string, string>`(필드별 에러 메시지, 빈 객체면 유효), `toBuyPayload(f: BuyFormState): BuyPayload`(빈 이유면 `reason: null`, 팔 조건이 모두 비면 `sell_rule: null`, 숫자 문자열 → 정수). `BuyFormState`는 `{stock: {code,name}|null, tradedAt: string, price: string, qty: string, reasonTypes: string[], memo: string, targetPrice: string, stopPrice: string, chartPreset: string, chartParam: string, notifyOnWeaken: boolean}`.
  - 화면: 종목 검색(입력 후 300ms debounce) → 매수일(기본 오늘)·가격·수량 → "산 이유" 유형 복수 선택 + 한 줄 메모(선택) → 팔 조건(이유가 약해지면 알려 주기 기본 켬, 목표가·손절가·차트 프리셋) → 저장. "나중에 하기" 체크 시 이유·팔 조건 섹션을 접고 `reason: null`로 저장. 저장 후 `/`로 이동. 모바일 우선(375px 폭에서 가로 스크롤 없음).
  - 이 계획에서는 "최근 공시·뉴스 제목 후보"와 "AI 요약 확인" UI는 만들지 않는다(계획 2·3).

- [ ] **Step 1: 실패하는 테스트** `buyForm.test.ts`: 종목 없음/가격 0/수량 음수/날짜 미래·빈 값 → 해당 필드 에러, 이유 유형을 하나도 고르지 않고 메모만 있으면 에러("이유 유형을 하나 이상 선택하세요"), 이유와 메모가 모두 비면 에러 없음(건너뛰기 허용), `toBuyPayload`가 `"12,300"`처럼 콤마가 섞인 입력을 정수로 변환, `drop_pct` 선택 시 `chartParam` 비면 에러.
- [ ] **Step 2:** FAIL. **Step 3:** `buyForm.ts` → 컴포넌트 → 페이지 순으로 구현. **Step 4:** `npm test` PASS + lint/typecheck/build. 커밋 `feat(web): buy record flow`.
- [ ] **Step 5(수동 확인):** 로컬 API와 웹을 띄워 브라우저에서 종목 검색 → 저장 → 보유 목록 노출까지 확인(DB에 종목 마스터를 `python -m whypoint.sources.stock_master`로 적재한 상태). 확인 못 하면 못 했다고 보고.

---

### Task 11: 웹 — 보유 화면, 상세·매도, 복기

**Files:**
- Create: `web/components/{PositionCard,SellForm}.tsx`, `web/app/positions/[id]/page.tsx`, `web/app/review/page.tsx`
- Modify: `web/app/page.tsx`(보유 목록), `web/lib/api.ts`(타입: `PositionListItem`, `PositionDetail`, `ReviewSummary`)

**Interfaces:**
- Consumes: Task 6~8 엔드포인트.
- Produces:
  - `/`: `GET /positions` 렌더. 카드 = 종목명, 이유 한 줄(유형 라벨 + 메모), 상태 배지(`keep` → "유지", `review` → "다시 볼 필요"; 이유가 없으면 "이유 없음 · 추가하기" 링크), 수익률(`formatPct`), 현재가 null이면 "시세를 불러오지 못했어요". 이유 상태가 `keep`인 종목이 있으면 하단에 "산 이유를 흔드는 소식은 아직 없어요"(계획 2의 알림이 붙기 전에도 문구는 이 시점에서 사실이 아니므로 **표시하지 않는다** — 알림 파이프라인 연결 후 계획 2에서 추가). 상단에 "매수 기록하기"(`/buy`)와 "복기"(`/review`) 링크.
  - `/positions/[id]`: 이유 카드 보기·수정(`PUT /positions/{id}/reason`, 이력 개수 표시), 팔 조건 보기·수정, 거래 내역, 삭제(확인 대화상자). 매도 입력 `SellForm`: 날짜·가격·수량·팔 때 이유 5개 중 선택 → `POST .../sell`. **"팔기" 같은 유도 문구·강조 버튼 스타일 금지** — 버튼 라벨은 "매도 기록 남기기", 시각적으로 보조(secondary) 스타일.
  - `/review`: `GET /reviews/summary` — 복기 건수, "처음 정한 조건대로 판 비율", 이유 유형별 표(건수·평균 수익률·평균 보유 기간). 데이터가 없으면 안내 문구.

- [ ] **Step 1:** 화면 로직 중 순수 부분은 `web/lib/`에 분리해 테스트: `reasonBadge(status, hasReason): {label, tone}`(`lib/reasonBadge.ts`)의 vitest — `keep`/`review`/`null` 세 경우. 실패 확인 → 구현 → 통과.
- [ ] **Step 2:** 세 화면 구현(페이지는 클라이언트 컴포넌트, 로딩·에러·빈 상태 모두 처리). 에러는 `ApiError.detail`을 사용자 문구로 표시.
- [ ] **Step 3:** `npm test`, lint, typecheck, build 통과. 커밋 `feat(web): holdings, position detail with sell record, review summary`.
- [ ] **Step 4(수동 확인):** 로컬에서 매수 → 보유 확인 → 부분 매도 → 전량 매도 → `/review` 반영, 초과 수량 매도 시 오류 문구, 시세 서버를 끈 상태(`PykrxPrices` 실패)에서도 보유 화면이 뜨는지 확인. 못 한 항목은 보고서에 명시.

---

### Task 12: 배포와 README

**Files:**
- Create: `render.yaml`
- Modify: `README.md`, `api/.env.example`, `web/.env.example`

**Interfaces:**
- Consumes: 앞선 모든 태스크.
- Produces: 공개 웹 URL과 API URL, 사용자가 본인 계정으로 실제로 기록·보유·복기를 쓸 수 있는 상태.

- [ ] **Step 1:** `render.yaml`: 웹 서비스 `whypoint-api`, `rootDir: api`, 빌드 `pip install uv && uv sync --frozen`(또는 동등), 시작 `uv run alembic upgrade head && uv run uvicorn whypoint.main:app --host 0.0.0.0 --port $PORT`, 환경변수는 이름만(`sync: false`).
- [ ] **Step 2: 사용자 작업 안내(에이전트는 계정 생성·키 입력을 대신하지 않는다)** — README의 "배포" 절에 번호 순서로 문서화: ① Supabase 프로젝트 생성 → Auth에서 Google 로그인 설정, Site URL·Redirect URL에 Vercel 도메인 추가, JWT 서명 방식(HS256 시크릿 / JWKS) 확인, Postgres 연결 문자열 복사 ② Render에 저장소 연결 후 환경변수 4개 입력(`DATABASE_URL`, `SUPABASE_JWT_SECRET` 또는 `SUPABASE_JWKS_URL`, `CORS_ORIGINS`=Vercel URL) ③ Vercel에 `web/`를 Root Directory로 연결, 환경변수 3개 입력 ④ Render 쉘에서 `python -m whypoint.sources.stock_master`로 종목 마스터 1회 적재. 각 단계에서 에이전트는 사용자가 값을 채웠는지 확인하고 막히면 에러 로그를 함께 본다.
- [ ] **Step 3:** README: 프로젝트 소개(문제 → 아이디어, 공모전 기획에서 출발했다는 맥락), 현재 상태(계획 1 완료 범위와 이후 로드맵), 아키텍처 다이어그램(텍스트 도식), 로컬 실행법(`uv sync`, `alembic upgrade head`, `uvicorn`, `npm run dev`, 환경변수 표), 배포 절 (Step 2), 반목표·면책 문구. 스크린샷 자리는 비워 두고 "계획 후속에서 추가"로 표시하지 않는다 — 실제 화면 캡처는 Step 4 이후 남긴다.
- [ ] **Step 4(수동 확인):** 배포 URL에서 로그인 → 매수 기록 → 보유 목록에서 실제 시세(pykrx)가 나오는지 확인. **pykrx가 Render에서 막히거나 빈 결과면** 그 사실을 사용자에게 보고하고 `FinanceDataReader` 대체를 후속 작업으로 제안(이 계획에서 임의로 교체하지 않는다).
- [ ] **Step 5:** 모든 CI 통과를 확인하고 커밋 `docs: readme and deployment config`. GitHub 원격 저장소 생성·푸시는 사용자 확인 후 진행(공개 저장소가 되므로 `.env*`·키가 없는지 `git ls-files`와 diff로 먼저 점검).

---

## Self-Review 결과

- **Spec 커버리지**: §5.2 구조·§5.3 해당 6개 테이블·§5.4 기록/보유/복기(이유 후보·AI 요약은 의도적으로 후속)·§5.8 스코프·삭제·고정 문구·§5.9 순수 로직 테스트·CI·§6 1~2번 → Task 1~12에 대응. 의도적 누락(후속 계획): 파이프라인, 뉴스·판정·알림 테이블, 푸시, 데모 계정, 평가, AI 고지 문구, "계정 전체 삭제"(포지션 단위 삭제만 이번에 구현).
- **타입 일관성**: `TradeRow`/`SellRuleRow`/`ReviewRow`(Task 4) ↔ 서비스(Task 5) ↔ 스키마(Task 6)의 필드명, `PositionListItem`(Task 7) ↔ 웹 타입(Task 11), 고정 값(Global Constraints) ↔ `constants.ts`(Task 9) 확인.
- **비율**: 코드 블록은 테스트 이름·시그니처 수준으로 제한.
