# WHYs Plan 2b — DART 공시 수집·중요 공시 알림·산 이유 후보 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 보유 종목의 DART 공시를 수집해 `news_items`에 저장하고, 좁게 정한 중요 공시만 앱 안 알림으로 만들며, 매수 폼에서 최근 공시 제목을 산 이유 후보로 보여준다.

**Architecture:** DART 호출은 `sources/dart.py` 어댑터 하나(키·HTTP·파싱)에 가둔다. 중요 공시 판정은 순수 함수(`disclosures/rules.py`). 기존 파이프라인(`pipeline/run.py`)이 어댑터를 주입받아 두 모드 모두 공시를 수집·저장·알림 생성한다. 후보 목록은 API가 요청 시 어댑터로 실시간 조회하고, 실패하면 빈 목록을 돌려준다.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, httpx(이미 의존성), pytest(httpx `MockTransport`로 가짜 응답), Next.js/React, vitest.

**Spec:** [docs/superpowers/specs/2026-12-04-plan-2b-dart-disclosures-design.md](../specs/2026-12-04-plan-2b-dart-disclosures-design.md) (상위: [2026-12-02-why-point-mvp-design.md](../specs/2026-12-02-why-point-mvp-design.md) §5.4–5.5)

## Global Constraints

- 코드 규칙: Python ruff line length 100, 테스트는 키·네트워크 없이 돈다(실제 DART를 부르는 테스트 금지). `cd api && pytest -q && ruff check .`, `cd web && npm test && npm run typecheck && npm run lint`가 모두 통과해야 한다.
- 비밀: `DART_API_KEY`는 GitHub Secrets(파이프라인)와 Render(API)에만. `NEXT_PUBLIC_*`에 넣지 않는다. 로그·예외 메시지·테스트 출력에 키 값을 남기지 않는다(요청 URL 쿼리에 키가 들어가므로 httpx 예외를 그대로 로그에 찍지 않는다).
- 알림 문구는 사실(날짜·공시 제목·원문 링크)만. `팔|매도하|손절하` 등 권유 표현 금지(웹 테스트로 고정).
- 중요 공시 유형은 좁게: 유상증자·감자, 최대주주 변경, 감사의견 비적정, 거래정지·상장폐지 사유, 단일판매·공급계약 체결·해지.
- 조회 구간은 파이프라인 실행일 기준 최근 5일. `opened_at`(KST 날짜) 이전에 접수된 공시는 저장하되 알림은 만들지 않는다.
- DART 실패(오류 상태·타임아웃·키 없음)는 가격 수집·가격 알림을 막지 않는다. 후보 API 실패는 200과 빈 목록.
- 하루 두 번 실행 외에 새 스케줄을 만들지 않는다.

## Review Focus

- DART가 한도 초과(`status 020`)나 타임아웃을 내도 같은 실행의 가격 스냅샷·가격 알림은 저장되고, 실패한 종목은 로그에 남는다. (Task 6)
- 같은 공시를 두 번 수집해도 `news_items`·알림이 중복되지 않고, 같은 종목을 가진 두 사용자는 각자 알림을 받는다. (Task 6)
- `[기재정정]` 등 접두가 붙은 정정 공시, 가운뎃점 표기 차이(`ㆍ`/`·`), 공백 차이에도 유형이 맞게 판정되고, `(자회사의 주요경영사항)`이 붙은 공시는 알림 대상이 아니다. (Task 4)
- 포지션 `opened_at` 이전 접수 공시, 접수일 형식이 깨진 행, 같은 날 같은 유형의 서로 다른 접수번호가 각각 어떻게 되는지. (Task 3, 6)
- 후보 API가 키 없음·`corp_code` 없음·DART 오류·알 수 없는 종목코드에서 모두 200과 빈 목록이고, 응답에 키가 새지 않는다. (Task 7)

---

### Task 1: DART 어댑터 (`sources/dart.py`)

**Files:**
- Create: `api/whypoint/sources/dart.py`
- Modify: `api/whypoint/core/config.py` (설정 `dart_api_key: str | None = None`)
- Test: `api/tests/test_dart_source.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Disclosure(rcept_no: str, report_nm: str, rcept_date: date, url: str)` — `url`은 `https://dart.fss.or.kr/dsp/viewer.do?rcpNo={rcept_no}`.
  - `class DartError(Exception)`
  - `class DartSource(Protocol): def disclosures(self, corp_code: str, start: date, end: date) -> list[Disclosure]`
  - `class DartClient` — `__init__(self, api_key: str, *, client: httpx.Client | None = None, timeout: float = 5.0)`; 구현은 `list.json`(`crtfc_key, corp_code, bgn_de, end_de, page_count=100`)을 호출한다.
  - `parse_list_response(payload: dict) -> list[Disclosure]` — `status "000"`만 파싱, `"013"`(조회 없음)은 `[]`, 그 외 상태는 `DartError`(메시지에 상태코드와 DART의 `message`만, 키·URL 제외). `rcept_dt`가 `YYYYMMDD`가 아니거나 `rcept_no`/`report_nm`이 비면 그 행만 건너뛴다. 접수일 오름차순 정렬.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `parse_list_response` 단위 테스트: 정상 2건 파싱·정렬, `013`→`[]`, `020`→`DartError`(메시지에 상태코드 포함, `crtfc_key` 문자열 미포함), 깨진 `rcept_dt` 행 건너뜀. `DartClient` 테스트는 `httpx.MockTransport`로 요청 쿼리(`corp_code`, `bgn_de=YYYYMMDD`, `end_de`)를 단언하고, 타임아웃(`httpx.TimeoutException`)과 HTTP 500이 모두 `DartError`로 바뀌며 메시지에 API 키가 없음을 단언한다.
- [ ] **Step 2: 실행해 실패를 확인한다.** Run: `cd api && pytest tests/test_dart_source.py -q` — Expected: FAIL (`whypoint.sources.dart` 없음).
- [ ] **Step 3: 구현한다.** `prices.py`의 어댑터 모양(Protocol + 구현 + 순수 파서)을 따른다. httpx 예외는 `DartError("DART request failed")`로 감싸되 원 예외를 `from None`으로 끊어 URL 쿼리의 키가 트레이스백·로그에 남지 않게 한다.
- [ ] **Step 4: 통과를 확인한다.** Run: `cd api && pytest tests/test_dart_source.py -q && ruff check .` — Expected: PASS.
- [ ] **Step 5: 커밋한다.** `git add api/whypoint/sources/dart.py api/whypoint/core/config.py api/tests/test_dart_source.py && git commit -m "feat(api): DART disclosure list adapter"`

### Task 2: `corp_code` 매핑 적재

**Files:**
- Modify: `api/whypoint/sources/dart.py` (적재 함수 추가) 또는 Create `api/whypoint/sources/dart_corp_codes.py`(150줄을 넘으면 분리)
- Test: `api/tests/test_dart_corp_codes.py`

**Interfaces:**
- Consumes: Task 1의 `DartError`, `Settings.dart_api_key`.
- Produces:
  - `parse_corp_code_xml(xml_bytes: bytes) -> dict[str, str]` — 종목코드(6자리)→`corp_code`(8자리). `<stock_code>`가 비었거나(비상장) 공백인 항목은 제외한다.
  - `fetch_corp_code_map(api_key: str, *, client: httpx.Client | None = None) -> dict[str, str]` — `corpCode.xml`(zip) 내려받아 첫 XML을 파싱. 오류 시 `DartError`.
  - `load_corp_codes(session: Session, mapping: dict[str, str]) -> int` — `stocks`에 있는 코드만 `dart_corp_code`를 채우고(이미 같은 값이면 변경 없음), 채워진 개수를 반환. `stocks`에 없는 코드는 추가하지 않는다.
  - `main()` — `python -m whypoint.sources.dart_corp_codes`로 실행(종목 마스터 `main`과 같은 방식), 키가 없으면 안내 메시지를 내고 종료코드 1.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** (a) 샘플 XML(`<list>` 3개: 상장 2·비상장 1)에서 비상장이 빠진다. (b) zip 응답을 `MockTransport`로 줘서 `fetch_corp_code_map`이 풀어 파싱한다. (c) `load_corp_codes`가 `stocks`에 있는 종목만 채우고 없는 종목은 건드리지 않으며, 두 번 실행해도 개수가 같다. (d) 키 없음 → `main`이 1 반환.
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_dart_corp_codes.py -q` — Expected: FAIL.
- [ ] **Step 3: 구현한다.** 새 의존성 없이 `zipfile` + `xml.etree.ElementTree`를 쓴다. 입력은 DART 공식 응답이지만 압축 폭탄에 대비해 압축 해제 크기 상한(50MB)을 검사하고, 넘으면 `DartError`를 낸다(상한 초과 테스트 하나 추가).
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest tests/test_dart_corp_codes.py -q && ruff check .` — Expected: PASS.
- [ ] **Step 5: 커밋한다.** `git add api/whypoint/sources api/tests/test_dart_corp_codes.py && git commit -m "feat(api): load DART corp codes into the stock master"`

### Task 3: `news_items` 테이블과 마이그레이션

**Files:**
- Modify: `api/whypoint/models.py` (`NewsItem`)
- Create: `api/migrations/versions/0003_news_items.py` (autogenerate, `--rev-id 0003`, ruff 정리)
- Test: `api/tests/test_models.py`에 추가

**Interfaces:**
- Produces: `NewsItem(id, source: str, stock_code: str(6, index), title: str, url: str, published_at: date, body_text: str | None, content_hash: str (unique), fetched_at)` — 상위 설계 §5.3 `news_items`를 따르되 `published_at`은 접수일(Date)이다. DART는 `content_hash = "dart:" + rcept_no`.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 같은 `content_hash` 두 행은 `IntegrityError`, 다른 해시는 저장, `body_text` 기본 `None`.
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_models.py -q` — Expected: FAIL.
- [ ] **Step 3: 모델과 마이그레이션을 만든다.** 0002와 같은 절차: 스크래치 SQLite로 autogenerate → `upgrade head`, `alembic check`, `downgrade -1`을 모두 실행해 결과를 본다. Render 시작 명령이 `alembic upgrade head`이므로 다운그레이드·재업그레이드가 깨끗한지 확인한다.
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest -q && ruff check .` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add api/whypoint/models.py api/migrations api/tests/test_models.py && git commit -m "feat(api): news_items table for collected disclosures"`

### Task 4: 중요 공시 판정 (`disclosures/rules.py`)

**Files:**
- Create: `api/whypoint/disclosures/__init__.py`, `api/whypoint/disclosures/rules.py`
- Test: `api/tests/test_disclosure_rules.py`

**Interfaces:**
- Produces: `important_label(report_nm: str) -> str | None` — 중요 공시면 사용자에게 보일 짧은 유형 이름(`"유상증자"`, `"감자"`, `"최대주주 변경"`, `"감사의견"`, `"거래정지"`, `"상장폐지"`, `"공급계약"`), 아니면 `None`.

규칙: 비교 전에 공백 제거·가운뎃점 통일(`ㆍ`·`·`→`·`)·접두 `[기재정정]`·`[첨부정정]`·`[연장결정]` 등 대괄호 접두 제거. 키워드(정규화 후 부분 문자열): `유상증자결정`→유상증자, `감자결정`→감자, `최대주주변경`→최대주주 변경, `매매거래정지`→거래정지, `상장폐지`→상장폐지, `단일판매·공급계약체결`/`단일판매·공급계약해지`→공급계약. 제목에 `자회사의주요경영사항`이 있으면 항상 `None`(이 회사 자체 공시가 아님 — **내가 정한 기본값, 최종 보고에서 확인받는다**). **감사의견**은 제목만으로 적정/비적정을 가를 수 없으면 판정 대상에서 뺀다: 이번 Task에서는 `감사의견`을 키워드에 넣지 않고, 실제 DART 응답으로 확인되기 전까지 범위 밖으로 기록한다(스펙 §4.3). 키워드 문자열은 DART 실제 표기로 아직 검증되지 않았다 — 테스트 상단과 README에 "가짜 제목 기준"이라 적는다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 표 기반 테스트: 각 유형의 대표 제목 → 라벨; `[기재정정]유상증자결정` → `유상증자`; `단일판매ㆍ공급계약체결`과 `단일판매·공급계약체결`과 공백 낀 변형 → `공급계약`; `유상증자결정(자회사의 주요경영사항)` → `None`; `분기보고서(2026.09)`, `주주총회소집공고`, 빈 문자열 → `None`; `감사보고서 제출`은 `None`(감사의견 미지원 명시).
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_disclosure_rules.py -q` — Expected: FAIL.
- [ ] **Step 3: 구현한다.** 정규화 함수 + 키워드 튜플 `(정규화 키워드, 라벨)`을 모듈 상수로. 순수 함수만.
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest tests/test_disclosure_rules.py -q && ruff check .` — Expected: PASS.
- [ ] **Step 5: 커밋한다.** `git add api/whypoint/disclosures api/tests/test_disclosure_rules.py && git commit -m "feat(api): rule for important disclosure types"`

### Task 5: 알림 API·응답 스키마를 공시 알림까지 확장

**Files:**
- Modify: `api/whypoint/schemas.py` (`AlertOut`), `api/whypoint/api/alerts.py` (`_out`), `api/whypoint/models.py` (Alert.kind 주석만)
- Test: `api/tests/test_alerts_api.py`에 추가

**Interfaces:**
- Consumes: `Alert.kind == "disclosure"`일 때 `basis = rcept_no`, `trade_date = 접수일`, `payload = {"title": str, "url": str, "label": str}`.
- Produces: `AlertOut`의 `threshold`, `observed`, `close`를 `int | None`으로, `basis`는 그대로 문자열, 새 필드 `title: str | None = None`, `url: str | None = None`, `label: str | None = None`. 가격·차트 알림은 응답이 이전과 같고 새 필드는 `null`. 공시 알림은 가격 필드가 `null`, 새 필드가 채워진다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** (a) 공시 알림을 DB에 직접 넣고 `GET /alerts`가 200이며 `title/url/label`이 채워지고 `threshold`가 `null`. (b) 기존 가격 알림 응답에 `title`이 `null`이고 기존 필드 값은 그대로. (c) `/alerts/unread-count`가 공시 알림도 센다.
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_alerts_api.py -q` — Expected: FAIL (`KeyError: 'threshold'` 등).
- [ ] **Step 3: 구현한다.** `_out`에서 kind로 분기하고, 직접 `payload["..."]` 인덱싱 대신 `.get`을 쓴다(2a에서 미뤄 둔 minor 중 이 경로만 정리).
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest -q && ruff check .` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add api && git commit -m "feat(api): alert list carries disclosure alerts"`

### Task 6: 파이프라인 공시 수집과 알림 생성

**Files:**
- Modify: `api/whypoint/pipeline/run.py`
- Test: `api/tests/test_pipeline.py`에 추가

**Interfaces:**
- Consumes: `DartSource`/`Disclosure`/`DartError`(Task 1), `NewsItem`(Task 3), `important_label`(Task 4), `Stock.dart_corp_code`, `Position.opened_at`.
- Produces:
  - `run_pipeline(session, mode, bars, today, dart: DartSource | None = None) -> RunResult` — 기본 `None`이면 공시 단계를 건너뛴다(기존 호출 호환).
  - `RunResult`에 `disclosures: int = 0`(새로 저장한 `news_items`), `disclosure_alerts: int = 0`, `dart_skipped: list[str] = []`(`corp_code` 없는 종목코드), `dart_failed: list[str] = []`(조회 실패 종목코드)
  - `DART_DAYS = 5` 상수.
  - `main`: `get_settings().dart_api_key`가 있으면 `DartClient`를 만들어 넘기고, 로그 한 줄에 `disclosures`, `disclosure_alerts`, `dart_skipped`, `dart_failed`를 추가. 키가 없으면 "dart: no key, skipped"를 한 번 로그.

동작: open 포지션이 있는 종목마다(종목당 한 번) `corp_code`가 없으면 `dart_skipped`, 있으면 `[today-DART_DAYS, today]` 조회. `DartError`는 그 종목만 `dart_failed`에 넣고 계속한다(가격 단계는 이미 독립적으로 실행). 각 공시는 `content_hash="dart:"+rcept_no`가 DB에 없을 때만 `NewsItem`으로 저장(같은 실행 안 중복도 막는다). 알림: `important_label`이 라벨을 주고 `rcept_date >= position.opened_at`인 포지션마다 `kind="disclosure"`, `basis=rcept_no`, `trade_date=rcept_date`, `payload={"title","url","label"}`로, 같은 (position, kind, basis, trade_date)가 이미 있으면 건너뛴다. 커밋은 기존처럼 한 번.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `FakeDart`(`{corp_code: [Disclosure…]}` 또는 `DartError` 발생)를 추가해 다음을 각각 별도 테스트로: (a) 중요 공시 1건 + 비중요 1건 → `news_items` 2건, 알림 1건, payload에 제목·URL·라벨. (b) 같은 실행을 두 번 돌려도 `news_items`·알림 개수 불변. (c) 같은 종목을 가진 두 사용자 → 알림 2건(각 `user_id`), `news_items`는 1건. (d) `opened_at`보다 이른 접수일의 중요 공시 → 저장은 되고 알림은 없음. (e) `corp_code` 없는 종목 → `dart_skipped`에 들어가고 예외 없음. (f) `FakeDart`가 `DartError` → `dart_failed`에 종목이 들어가고, 같은 실행의 `price_snapshots` 1건과 가격 알림은 정상 저장. (g) `dart=None` → 공시 관련 결과 0이고 기존 테스트 전부 통과. (h) evening과 morning 둘 다 공시를 수집한다. (i) 서로 다른 접수번호의 같은 유형 공시 2건 → 알림 2건.
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_pipeline.py -q` — Expected: 새 테스트 FAIL, 기존 테스트 PASS.
- [ ] **Step 3: 구현한다.** 공시 단계를 `_collect_disclosures(session, positions_by_code, dart, today, result)` 같은 별도 함수로 두고 `run_pipeline`에서 가격 단계 뒤(또는 앞) 한 곳에서 호출한다. 시그니처만 위와 같으면 내부 분리는 자유.
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest -q && ruff check .` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add api/whypoint/pipeline/run.py api/tests/test_pipeline.py && git commit -m "feat(api): collect DART disclosures and raise important-disclosure alerts"`

### Task 7: 산 이유 후보 API (`GET /stocks/{code}/disclosures`)

**Files:**
- Modify: `api/whypoint/api/stocks.py`, `api/whypoint/api/deps.py` (`get_dart_source`), `api/whypoint/main.py`(필요 시)
- Modify: `api/tests/conftest.py` (`client` 픽스처가 `get_dart_source`를 `FakeDart`로 덮어써 네트워크를 막는다)
- Test: `api/tests/test_stocks.py`에 추가

**Interfaces:**
- Consumes: `DartSource`(Task 1), `Stock.dart_corp_code`.
- Produces:
  - `get_dart_source() -> DartSource | None` — 키가 있으면 `DartClient`(짧은 타임아웃 3초), 없으면 `None`.
  - `DisclosureOut(title: str, date: date, url: str)`; `GET /stocks/{code}/disclosures`(인증 필요, `get_current_user`) → `list[DisclosureOut]`: 최근 7일, 접수일 내림차순, 필터 없이 최대 3건. 키 없음·`corp_code` 없음·종목 없음·`DartError` 모두 200과 `[]`. 경로 `{code}`는 `search`와 충돌하지 않게 `/search` 선언 뒤에 둔다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `FakeDart`로: (a) 정상: 접수일 내림차순 3건 제한과 `title/date/url`. (b) 키 없음(`get_dart_source`→`None`) → `[]`. (c) `corp_code` 없는 종목 → `[]`. (d) 알 수 없는 코드 → `[]`. (e) `DartError` → 200 `[]`. (f) 인증 없이 호출 → 401. (g) 비중요 공시도 포함됨(필터 없음).
- [ ] **Step 2: 실패 확인.** Run: `cd api && pytest tests/test_stocks.py -q` — Expected: 새 테스트 FAIL.
- [ ] **Step 3: 구현한다.** 오류는 예외를 삼키되 로그에는 `DartError`의 안전한 메시지만 남긴다(키 금지).
- [ ] **Step 4: 통과 확인.** Run: `cd api && pytest -q && ruff check .` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add api && git commit -m "feat(api): recent-disclosure candidates for the buy form"`

### Task 8: 웹 — 알림 목록의 공시 알림

**Files:**
- Modify: `web/lib/types.ts` (`AlertItem`), `web/lib/alertText.ts`, `web/app/alerts/page.tsx`
- Test: `web/lib/alertText.test.ts`에 추가

**Interfaces:**
- Consumes: Task 5의 `AlertOut` 필드(`threshold/observed/close: number | null`, `title/url/label: string | null`, `kind: "disclosure"` 포함).
- Produces: `AlertItem`의 `kind`에 `"disclosure"`, 가격 필드 `number | null`, `title/url/label: string | null`. `alertMessage`는 공시 알림에 `${formatDateKR(trade_date)} 공시: ${title}`를 돌려준다(제목이 `null`이면 `"${날짜} 중요 공시"`). 가격·차트 문구는 기존과 완전히 같다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 공시 문구 정확한 문자열, 제목 `null` 폴백, 기존 가격 문구 6종이 변하지 않음, "never tells the user to sell" 테스트의 variants에 공시 변형 추가.
- [ ] **Step 2: 실패 확인.** Run: `cd web && npx vitest run lib/alertText.test.ts` — Expected: FAIL.
- [ ] **Step 3: 구현한다.** 타입은 가격 필드가 `null`이 될 수 있게 바꾸되, 가격 분기에서는 `null`을 단언 없이 처리하도록 분기 안에서 좁힌다. 알림 목록 행에: kind가 `disclosure`면 "중요 공시" 뱃지(`label`이 있으면 `중요 공시 · {label}`)를 종목명 옆에 보이고, 원문 링크(`url`, `target="_blank" rel="noopener noreferrer"`)를 행 아래 별도 앵커로 둔다(버튼 안에 링크를 넣지 않는다 — 현재 행 전체가 `<button>`이므로 행 구조를 `<li>` 안의 버튼 + 링크로 나눈다). 하단 안내문을 "가격 알림은 …기준으로 매일 아침 확인해요."에 "중요 공시는 아침·저녁 실행 때 모아서 확인해요."를 더해 갱신한다.
- [ ] **Step 4: 통과 확인.** Run: `cd web && npm test && npm run typecheck && npm run lint` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add web && git commit -m "feat(web): show important-disclosure alerts"`

### Task 9: 웹 — 매수 폼의 산 이유 후보 공시

**Files:**
- Create: `web/components/DisclosureCandidates.tsx`
- Modify: `web/lib/buyForm.ts` (`source_title`), `web/lib/types.ts` (`DisclosureHit`), `web/app/buy/page.tsx`
- Test: `web/lib/buyForm.test.ts`에 추가

**Interfaces:**
- Consumes: Task 7 `GET /stocks/{code}/disclosures` → `DisclosureHit[]` = `{ title: string; date: string; url: string }`.
- Produces: `BuyFormState`에 `sourceTitle: string`(기본 `""`). `toBuyPayload`는 이유가 있을 때(`hasReason`) `source_title: f.sourceTitle || null`을 보낸다(이유가 없거나 `later`면 보내지 않음). `DisclosureCandidates({ code, selectedTitle, onSelect })` — 마운트/코드 변경 시 목록을 조회하고, 로딩 중·실패·빈 목록이면 아무것도 그리지 않는다(폼을 막지 않음). 항목을 누르면 `onSelect(title)`, 선택된 항목을 다시 누르면 `onSelect("")`로 해제.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `buyForm.test.ts`: 이유가 있고 `sourceTitle`이 있으면 payload `reason.source_title`이 그 제목; `sourceTitle`이 빈 문자열이면 `null`; `later`이면 `reason`이 `null`; 기존 테스트 변경 없음. (컴포넌트는 기존 컴포넌트와 같이 렌더 테스트가 없으므로 위 순수 로직만 단위 테스트한다.)
- [ ] **Step 2: 실패 확인.** Run: `cd web && npx vitest run lib/buyForm.test.ts` — Expected: FAIL.
- [ ] **Step 3: 구현한다.** `StockSearch`와 같은 방식(`apiFetch`, stale 플래그)으로 조회한다. 종목을 바꾸거나 해제하면 `sourceTitle`을 `""`로 되돌린다(`patch({ stock, sourceTitle: "" })`). "왜 샀나요?" 섹션 위에 "혹시 이 공시 때문인가요? (선택)" 제목으로 후보를 둔다. 후보가 없으면 섹션 자체를 숨긴다.
- [ ] **Step 4: 통과 확인.** Run: `cd web && npm test && npm run typecheck && npm run lint` — Expected: 전체 PASS.
- [ ] **Step 5: 커밋한다.** `git add web && git commit -m "feat(web): pick a recent disclosure as the reason on the buy form"`

### Task 10: 워크플로·문서·실제 연동 절차

**Files:**
- Modify: `.github/workflows/pipeline.yml` (`DART_API_KEY: ${{ secrets.DART_API_KEY }}` env 추가 — 키가 없어도 실패하지 않음), `README.md`, `docs/superpowers/specs/2026-12-02-why-point-mvp-design.md`(§8에 감사의견 구분·키워드 표기 미검증 항목 한 줄)
- Test: 없음(문서·설정). 대신 YAML 유효성은 `python -c "import yaml,sys;yaml.safe_load(open('.github/workflows/pipeline.yml'))"`로 확인.

- [ ] **Step 1: README에 추가한다.** 2b 섹션(수집 범위, 중요 공시 유형, "가짜 응답으로만 검증됨" 한계), 키 설정(GitHub Secrets `DART_API_KEY`, Render 환경변수 `DART_API_KEY`, 로컬은 `api/.env`), `corp_code` 적재 명령 `cd api && python -m whypoint.sources.dart_corp_codes`(`DATABASE_URL`·`DART_API_KEY` 필요, 키는 사용자가 직접 입력), 배포 순서(마이그레이션 → Render 키 → 적재 → GitHub 키 → 수동 실행). 실제 DART로 확인할 체크리스트: 키워드 문자열, 감사의견 구분 가능 여부, 응답 속도·한도.
- [ ] **Step 2: 워크플로 env를 추가하고 YAML을 확인한다.** Expected: 파싱 오류 없음.
- [ ] **Step 3: 전체 검증.** Run: `cd api && pytest -q && ruff check . ; cd ../web && npm test && npm run typecheck && npm run lint` — Expected: 전체 PASS.
- [ ] **Step 4: 커밋한다.** `git add .github README.md docs && git commit -m "docs: Plan 2b setup, limits and live-check steps"`
