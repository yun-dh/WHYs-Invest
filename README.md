# WHYs

매수할 때 적어 둔 **산 이유**를 기준으로, 보유 기간 내내 공시와 뉴스를 살펴 이유가 흔들릴 때만 원문 인용과 함께 알려 주고, 매도 후에는 이유별로 복기해 주는 투자 사후관리 서비스.

포트폴리오이자 개인 투자 도구로, 증권사와 연결하지 않는 단독 웹앱(PWA)으로 구현 중입니다.

> 투자 권유가 아닙니다. 산 이유와 원문을 보여 드릴 뿐, 판단은 직접 하세요.

## 배포 상태

[https://whys-invest.vercel.app](https://whys-invest.vercel.app)에 배포되어 있습니다(웹 Vercel, API Render 무료, DB·로그인 Supabase). 구글 로그인 → 삼성전자 매수 기록 → 보유 목록의 현재가·수익률 표시까지 실제 배포 환경에서 확인했습니다.

| 확인한 것 | 방법 |
|---|---|
| Alembic 마이그레이션이 Supabase Postgres에서 통과 | Render 배포 로그 |
| Supabase가 발급한 ES256 토큰을 API가 JWKS로 검증 | 실제 로그인 후 목록 조회 |
| 웹 → API 호출이 CORS를 통과(허용 출처는 웹 주소 하나) | 실제 로그인 후 목록 조회, `OPTIONS` 응답 헤더 |
| Render 서버에서 시세 조회 | 보유 카드의 현재가를 증권 사이트 종가와 직접 대조 |
| 종목 마스터 2,771개 적재 | 적재 스크립트 출력 |

아직 배포 환경에서 확인하지 않은 것: 이유·팔 조건 수정, 매도 기록, 복기 화면, 마지막 거래 취소(자동 테스트는 있음: API 404개, 웹 88개). Render 무료 플랜은 15분간 요청이 없으면 잠들어 첫 요청이 50초가량 느릴 수 있습니다.

## 지금 되는 것 / 아직 안 되는 것

**되는 것 (계획 1)**
- 매수 기록: 종목 검색 → 매수일·가격·수량 → 산 이유(유형 복수 선택 + 한 줄 메모) → 팔 조건(목표가·손절가·차트 조건·이유 약화 알림 설정)
- 보유 화면: 종목별 이유 한 줄, 이유 상태 배지, 평균단가(이동평균법), 수익률
- 이유 수정(새 버전으로 이력 보존), 팔 조건 수정, 부분·전량 매도 기록, 종목 기록 삭제
- 마지막 거래 취소(잘못 입력한 거래 바로잡기). 하나뿐인 거래를 취소하면 종목 기록이 함께 사라집니다
- 입력 검증: 같은 날 거래는 매수 후 매도로 처리하고, 과거 날짜로 매도를 끼워 넣어 보유 수량이 음수가 되는 입력은 거부합니다. 종목당 열린 보유 기록은 하나이며 추가 매수는 같은 기록에 합산됩니다
- 복기: 이유 유형별 건수·평균 수익률·평균 보유 기간, 처음 정한 조건대로 판 비율

**되는 것 (계획 2a, 배포 환경 미확인)**
- 가격·차트 알림: 매일 08:07 KST(GitHub 예약 실행이라 늦어질 수 있음)에 **직전 거래일 일봉**으로 팔 조건을 판정해 앱 안 알림 목록(`/alerts`, 헤더에 안 읽은 개수)에 쌓습니다. 목표가·손절가는 종가뿐 아니라 그날 장중 고가·저가로 닿았는지도 봅니다. 차트 조건(종가가 20일·60일 이동평균 아래, 평균 매수가 대비 -N%)은 종가 기준입니다
- 조건이 **새로 충족된 날만** 알립니다. 며칠째 유지되는 동안은 다시 알리지 않고, 하루라도 벗어났다가 다시 충족되면 다시 알립니다. 같은 날 같은 조건은 한 번만 기록됩니다
- 아침 실행이 빠지거나 실패해도 알림을 잃지 않도록 매번 최근 5거래일을 다시 판정합니다(이미 기록된 날은 건너뜀). 매수 전 날짜와 가격이 0인 날(거래정지 등)은 판정하지 않습니다
- 평일 16:37 KST 실행은 알림 없이 일봉 값만 `price_snapshots`에 기록합니다. 마감 후 값이 언제 고정되는지 관찰해 판정 시각을 정하기 위해서입니다
- 알림 문구는 조건·날짜·관측값과 사용자가 적은 산 이유만 보여 주고, 매도를 권하는 표현은 쓰지 않습니다

**되는 것 (계획 2b, DART 공시, 실제 DART로는 미확인)**
- 수집: 파이프라인(저녁·아침 모두)이 보유 종목의 DART 공시를 최근 5일치 `news_items`에 모읍니다. `DART_API_KEY`가 없으면 `dart: no key, skipped`를 로그에 남기고 건너뛰며, DART가 실패해도 그날 시세 기록은 잃지 않습니다. 실행 로그에 `disclosures`, `disclosure_alerts`, `dart_skipped`(corp_code 없음), `dart_failed`가 추가됩니다
- 알림: 제목 키워드로 고른 **중요 공시**가 접수일 당일 또는 그 전에 보유를 시작한 사용자에게 "중요 공시" 알림으로 생깁니다. 알림 목록에는 "{날짜} 공시: {제목}", "중요 공시 · {유형}" 배지, DART 원문 링크(새 탭)가 보입니다
- 중요 공시 유형: 유상증자, 감자, 최대주주 변경, 거래정지, 상장폐지, 공급계약(단일판매·공급계약 체결/해지)
- 일부러 뺀 것: 감사의견(제목만으로 적정과 비적정을 구분할 수 없어 실제 확인 전까지 제외), 제목에 "(자회사의 주요경영사항)"이 들어간 공시(회사 본체가 아닌 자회사 사안이라 제외하기로 한 개발자 기본값이며 확정 필요)
- 매수 화면: 종목을 고르면 최근 7일 DART 공시 제목을 최대 3개 "혹시 이 공시 때문인가요?"로 보여 주고, 하나를 고르면 이유의 `source_title`로 저장됩니다(이유 유형을 하나 이상 골라야 저장). API는 `GET /stocks/{code}/disclosures`이며 DART에 문제가 있으면 빈 목록을 돌려줍니다

**되는 것 (계획 3a, shadow mode, 실제 LLM·DART 본문으로는 미확인)**
- 사용자에게는 아무것도 보이지 않습니다. 화면, 알림, 이유 상태 배지는 그대로이며 결과는 DB에만 쌓입니다. 설계: [docs/superpowers/specs/2026-12-05-plan-3a-reason-judgment-shadow-design.md](docs/superpowers/specs/2026-12-05-plan-3a-reason-judgment-shadow-design.md)
- 저장되는 것: `judgments`(이유 카드 × 공시별 판정: label, 검증된 인용문, confidence, rationale, 프롬프트 버전, 원본 출력), `news_items.body_text`(공시 본문, 앞 `doc_max_chars`자), 이유 카드의 `ai_summary`·`keywords`·`weaken_conditions`(카드 버전별로 지연 생성)
- 파이프라인은 DART 단계 뒤에 이 LLM 단계를 돌립니다. 실패해도 시세 기록과 DART 수집은 이미 커밋된 상태로 남습니다
- 배포 순서: main에 머지 → Render 배포가 마이그레이션 0004를 적용 → 그 다음에 `OPENAI_API_KEY` GitHub 시크릿(과 변수 `LLM_PROVIDER=openai`, `JUDGE_MODEL=<모델 ID>`) 추가
- LLM 단계의 상한: 연속 3회 실패 시 중단, 인증 오류(401/403)는 즉시 중단, 실행당 호출 200회와 시작 후 8분이 넘으면 새 호출을 하지 않습니다. 중단돼도 그때까지 성공한 결과는 커밋됩니다. 중단 사유는 로그의 `llm_stopped`에 남습니다(`auth`, `consecutive_failures`, `call_cap`, `deadline`)
- 이유 카드의 `ai_summary`·`keywords`·`weaken_conditions`는 API 응답에 내보내지 않습니다(shadow mode). `judgments.raw_output`은 모델이 낸 원문이 아니라 파싱한 dict를 다시 직렬화한 JSON입니다
- **`OPENAI_API_KEY`**(또는 `LLM_PROVIDER=anthropic`일 때 `ANTHROPIC_API_KEY`): GitHub Actions Secrets에 직접 추가합니다. 공급자는 Variables의 `LLM_PROVIDER`(`openai`|`anthropic`, 기본 anthropic)로 고르고, 모델은 Variables의 `JUDGE_MODEL`로 정합니다(채팅·이슈·커밋에 붙여 넣지 않음). 없으면 이유 구조화와 판정 단계만 건너뛰고 워크플로는 실패하지 않습니다. 이 단계가 켜지면 **사용자가 적은 산 이유 메모와 공시 본문이 선택한 공급자(OpenAI 또는 Anthropic) API로 전송됩니다**
- **`WEAKEN_ALERTS_SINCE`**(Variables, 선택): 산 이유가 약해졌다는 알림(`reason_weaken`)을 켜는 스위치입니다. 오프셋이 있는 ISO 시각(예: `2026-12-12T00:00:00+09:00`)을 넣으면 그 시각 이후에 만들어진 판정만 알림이 됩니다. 비어 있으면 꺼지며, 끄면 새 알림만 멈추고 이미 만든 알림은 그대로 남습니다
- 평가 절차 (자세한 형식은 [eval/README.md](eval/README.md)):
  1. `api/.venv/bin/python eval/export_items.py`로 수집된 공시를 `eval/data/items.jsonl`로 내보냅니다(`DATABASE_URL`, `DART_API_KEY`를 셸에서 export해야 합니다. `.env`는 현재 디렉터리 것만 읽히므로 저장소 루트에서 실행하면 `api/.env`는 적용되지 않고, `api/`에서 실행할 때만 적용됩니다. DB는 읽기만 합니다). 이 파일은 실제 공시 본문이 든 로컬 작업 파일이라 **커밋하지 않습니다**(루트 `.gitignore`에 규칙이 있음)
  2. Claude Code 세션이 `items.jsonl`을 읽고 `draft_label`/`draft_quote` 초안과 합성 이유 카드를 만들어 `eval/data/*.jsonl`에 씁니다(API 호출 없음)
  3. 사용자가 직접 검수해 `human_label`을 채우고 `reviewed`를 `true`로 바꿉니다
  4. `api/.venv/bin/python eval/run_eval.py --split dev --model <model-id>` (`LLM_PROVIDER`와 그 공급자의 키 필요)
- 평가의 오염 주의 (설계 문서 §4.4): 초안 라벨러(Claude Code 세션 모델)와 판정기(Haiku 5.5)는 다르지만 같은 계열의 편향이 섞일 수 있습니다. 검수자가 초안에 끌려갈 수 있어 초안을 보기 전에 먼저 라벨을 매기고, 초안과 다르게 고친 비율을 함께 보고합니다. 평가 행은 프롬프트의 few-shot에 쓰지 않습니다. 프롬프트 수정은 dev만 보고 test는 3b 진입을 결정할 때 한 번만 엽니다. weaken 클래스는 일부러 많이 뽑고 이유 카드 일부는 합성이라, 수치는 실서비스 성능의 추정일 뿐입니다
- 3b(알림, 배지)로 넘어가는 기준값은 test를 처음 열기 전에 설계 문서에 적습니다(제안: weaken precision 0.8 이상, 확정은 사용자 승인)

**알려진 제약: LLM 판정 (계획 3a)**
지금까지 가짜 LLM·DART 응답으로만 검증했습니다. 실제 키를 넣은 뒤 아래를 확인해야 하며, 확인 전에는 판정 결과를 믿지 마세요.
- [ ] 실제 DART `document.xml`의 레이아웃, 인코딩, 길이, 응답 시간(본문 추출이 의미 있는 텍스트를 내는지)
- [ ] Haiku 5.5에서 `output_config`의 effort와 json_schema format을 함께 쓰는 조합이 실제 API에서 동작하는지(한 번도 호출해 보지 않음)
- [ ] 호출당 실제 비용(측정한 적 없음)
- [ ] LLM 단계가 실패해 롤백되면 다음 실행에서 같은 호출을 다시 하므로, 계속 실패하는 날에는 실행마다 비용이 다시 듭니다
- 실행 로그는 이유 구조화 실패(`enrich_failed`)와 판정 실패(`judge_failed`)를 따로 셉니다. 첫 실패는 예외 종류와 HTTP 상태만 로그에 남기며(키·본문은 남기지 않음), 실제 키로 어떤 오류가 나는지는 아직 확인하지 못했습니다

**아직 없는 것 (후속 계획)**
- 뉴스 수집(2c), 이유를 흔드는 소식 알림(3b), 판정 결과의 사용자 노출, 평가셋 라벨링 데이터(도구만 있음)
- 푸시 알림, 데모 계정, 장중 실시간 알림
- 증권사 API 연동, 미국 주식

팔 조건의 "이유가 약해지면 알려 주기"는 설정만 저장되고 실제 알림은 아직 연결되지 않았습니다.

**알려진 제약: 이유 상태 배지**
보유 화면의 `유지` 배지는 이유를 평가한 결과가 아닙니다. 이유를 저장할 때 기본값(`keep`)으로 붙는 표시이고, 공시가 이유를 약하게 하는지 판정하는 단계(계획 3, LLM)가 붙기 전까지는 `다시 볼 필요`로 바뀌는 경로가 없습니다. 지금은 DART 공시를 수집하고 중요 공시는 알림으로 알리지만, 그 알림이 배지를 바꾸지는 않습니다. 뉴스는 아직 가져오지 않습니다.

**알려진 제약: 시세**
현재가·수익률은 `FinanceDataReader`(네이버 금융 등, 로그인 불필요)로 종목별 최근 종가를 가져옵니다. 비공식 스크래핑이라 소스 쪽 변경으로 끊길 수 있고, 그 경우 보유 화면은 정상적으로 뜨고 현재가·수익률만 비어 있습니다. 10분간 캐시하며, 소스를 바꿀 때는 `api/whypoint/sources/prices.py`의 `_fetch_close` 한 곳만 고치면 됩니다. 시세는 일봉의 최신 `Close` 값이며 장중 실시간 시세가 아니고, 개인 학습·기록용입니다. 다만 장 마감 뒤에도 이 값이 움직이는 것을 관찰했습니다(2026-12-03 17:40 KST, 삼성전자 당일 행이 1분 간격 두 호출에서 200,500 → 200,000). 원인은 확인하지 못했으므로 "확정 종가"로 간주하지 마세요. 같은 이유로 가격 알림은 당일 봉이 아니라 하루 지난 직전 거래일 봉으로 판정합니다.

**알려진 제약: DART 공시 (계획 2b)**
지금까지 가짜 DART 응답으로만 검증했습니다. 실제 키를 넣은 뒤 아래를 확인해야 하며, 확인 전에는 분류 결과를 믿지 마세요.
- [ ] 키워드 문자열이 실제 DART 공시 제목과 맞는지(표기·띄어쓰기 차이로 놓치는 건 없는지)
- [ ] 감사의견 비적정을 제목만으로 구분할 수 있는지(지금은 제외)
- [ ] "매매거래정지 및 정지해제"처럼 거래 재개 공시도 `거래정지`에 걸리는지
- [ ] 상장폐지가 "실질심사" 같은 관련 공시에도 걸리는지
- [ ] 매수 화면 후보 조회의 응답 속도(타임아웃 3초)와 DART 일일 요청 한도
- [ ] 공시가 DART 목록 API에 올라오기까지 지연이 있는지

분류 대상은 유상증자(`유무상증자` 포함)·감자·최대주주 변경·거래정지·상장폐지·공급계약이고, 제목에 `자회사의 주요경영사항` 또는 `종속회사의 주요경영사항`이 들어간 공시는 제외합니다. 우선주 등 `corp_code`가 없는 종목은 공시 수집에서 빠집니다.

**알려진 제약: 알림 시점**
알림 파이프라인은 GitHub Actions cron으로 돌며, GitHub이 예약 실행을 늦게 시작할 수 있습니다(지연 폭은 측정하지 않음). 장중에 손절가에 닿아도 알림은 다음 날 아침 실행 때 생기고, 알림은 앱을 열어야 보입니다(푸시 없음).

## 구조

```
브라우저 / 설치된 PWA
   │  HTTPS, Authorization: Bearer <Supabase JWT>
   ▼
web  Next.js (Vercel) ──►  api  FastAPI (Render) ──►  Postgres (Supabase)
```

- `web/` — Next.js(App Router, TypeScript, Tailwind). 로그인은 Supabase Auth, 데이터는 모두 FastAPI 경유
- `api/` — FastAPI, SQLAlchemy 2, Alembic. 계산 로직은 `whypoint/holdings/calc.py`의 순수 함수
- 시세는 `PriceSource`(구현: `MarketPrices`, FinanceDataReader 종목별 조회 + TTL 캐시), 종목 마스터는 KRX KIND 공개 목록 다운로드 (`sources/stock_master.py`)
- 인증은 Supabase JWT를 API에서 검증합니다. 서명 키 설정이 없으면 500, JWKS 서버에 닿지 못하면 503, 토큰이 잘못됐으면 401을 반환합니다
- 설계: [docs/superpowers/specs/2026-12-02-why-point-mvp-design.md](docs/superpowers/specs/2026-12-02-why-point-mvp-design.md)
- 구현 계획: [docs/superpowers/plans/2026-12-02-plan-1-foundation-and-manual-flow.md](docs/superpowers/plans/2026-12-02-plan-1-foundation-and-manual-flow.md)

## 로컬 실행

API (Python 3.12 이상):

```bash
cd api
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env   # 아래 환경변수 표를 채운다
.venv/bin/alembic upgrade head
.venv/bin/python -m whypoint.sources.stock_master   # 종목 마스터 적재(약 2,770개)
.venv/bin/uvicorn whypoint.main:app --reload
```

웹:

```bash
cd web
cp .env.example .env.local   # 값을 채운다
npm install
npm run dev
```

테스트:

```bash
cd api && .venv/bin/ruff check . && .venv/bin/pytest
cd web && npm run lint && npm run typecheck && npm test && npm run build
```

### 환경변수

| 위치 | 이름 | 설명 |
|---|---|---|
| api | `DATABASE_URL` | Postgres 연결 문자열. 비우면 로컬 SQLite 파일 `whypoint.db` |
| api | `SUPABASE_JWT_SECRET` | Supabase 프로젝트가 HS256 시크릿으로 서명할 때 |
| api | `SUPABASE_JWKS_URL` | 비대칭 키로 서명할 때(설정하면 이쪽이 우선) |
| api | `CORS_ORIGINS` | 웹 주소, 쉼표로 여러 개 (예: `http://localhost:3000`) |
| api | `DART_API_KEY` | DART OpenAPI 인증키(선택). 없으면 공시 수집·후보 조회를 건너뜀. 로컬은 `api/.env`, 배포는 Render 환경변수와 GitHub Secrets |
| api | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER`, `JUDGE_MODEL` | 선택한 공급자의 API 키(선택). 없으면 이유 구조화·판정 단계를 건너뜀. 배포는 GitHub Secrets, 평가 실행은 로컬 셸 |
| api | `VAPID_PRIVATE_KEY` | Web Push 서명용 VAPID 비공개 키(선택, GitHub **Secret**). 비우면 푸시 단계를 `push: no key, skipped`로 건너뜀. 로그에 찍지 않음 |
| api | `VAPID_SUBJECT` | VAPID 연락처 사이트 주소(선택, GitHub **Variable**, 기본 `https://whys-invest.vercel.app`) |
| web | `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | VAPID 공개 키(Vercel 환경변수, 공개 키). 푸시 키 쌍의 공개 쪽을 그대로 넣는다 |
| web | `NEXT_PUBLIC_API_URL` | API 주소 (기본 `http://localhost:8000`) |
| web | `NEXT_PUBLIC_SUPABASE_URL` | Supabase 프로젝트 URL |
| web | `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon 키 (공개 키) |

시크릿은 저장소에 넣지 않습니다. `.env`와 `.env.local`은 git이 무시합니다.

## 배포

계정 생성과 키 입력은 직접 해야 합니다.

1. **Supabase** — 프로젝트 생성 → Postgres 연결 문자열 복사. Render 같은 IPv4 환경에서는 직접 연결 대신 **Session pooler** 연결 문자열(포트 5432, 사용자 `postgres.<프로젝트 ref>`)을 쓴다. 비밀번호에 특수문자가 있으면 URL 인코딩이 필요하다. 프로젝트의 JWT 서명 방식은 Project Settings → JWT Keys에서 확인한다. 새 프로젝트는 비대칭 키(ES256)가 기본이라 `SUPABASE_JWKS_URL`(`<프로젝트 URL>/auth/v1/.well-known/jwks.json`)을 쓰고, `SUPABASE_JWT_SECRET`은 쓰지 않는다.
2. **Render** — Web Service를 만들고 Root Directory `api`, Build Command `pip install .`, Start Command `alembic upgrade head && uvicorn whypoint.main:app --host 0.0.0.0 --port $PORT`로 지정한다(`render.yaml`은 같은 설정을 담은 Blueprint 정의이며, Blueprint 메뉴가 없으면 수동으로 만든다). 환경변수는 `DATABASE_URL`, `SUPABASE_JWKS_URL`, `CORS_ORIGINS`(웹 주소)를 입력한다. 무료 플랜은 15분간 요청이 없으면 잠들어 첫 요청이 느리다.
3. **Vercel** — `web/`을 Root Directory로 지정(저장소가 `render.yaml`을 포함해 모노레포로 인식되므로 `web` 행의 *Import single project*를 고른다)하고 환경변수 3개(`NEXT_PUBLIC_*`)를 입력한다. `NEXT_PUBLIC_*`는 빌드 때 박히므로 값을 바꾸면 재배포해야 한다.
4. **로그인 연결** — Google Cloud에서 OAuth 클라이언트(웹 애플리케이션)를 만든다. 승인된 자바스크립트 원본은 웹 주소, 승인된 리디렉션 URI는 `<Supabase 프로젝트 URL>/auth/v1/callback`이다. 동의 화면이 *테스트* 상태면 테스트 사용자에 본인 계정을 추가한다. 만든 클라이언트 ID와 보안 비밀번호를 Supabase → Authentication → Sign In / Providers → Google에 입력해 켠다. Supabase Authentication → URL Configuration의 Site URL은 웹 주소, Redirect URLs는 `<웹 주소>/**`로 한다.
5. **종목 마스터 적재** — Render 무료 플랜은 쉘이 없을 수 있으므로(확인 필요), 로컬에서 `DATABASE_URL`을 Supabase 주소로 지정해 `python -m whypoint.sources.stock_master`를 한 번 실행한다. `.env`를 고치지 않고 셸에서 일시적으로 지정하는 편이 안전하다.
6. 웹 주소에서 로그인 → 매수 기록 → 보유 목록에 현재가와 수익률이 보이는지 확인한다.
7. **알림 파이프라인** — GitHub 저장소 Settings → Secrets and variables → Actions에 `DATABASE_URL`(Render와 같은 Supabase 연결 문자열)을 추가한다. Actions 탭의 *pipeline* 워크플로를 *Run workflow*로 수동 실행해(먼저 `evening`, 다음 `morning`) 성공하는지 확인한다. 이후에는 평일 16:37 KST(기록)와 매일 08:07 KST(기록과 판정)에 자동 실행된다. 같은 날 다시 실행해도 알림은 중복되지 않는다.
8. **DART 공시 (계획 2b)** — 아래 순서로 진행한다. 키는 반드시 본인이 직접 입력하고, 채팅·이슈·커밋에 붙여 넣지 않는다.
   1. DB 마이그레이션: Render가 배포할 때 `alembic upgrade head`를 자동 실행한다(마이그레이션 0003이 `news_items` 테이블을 추가한다. `stocks.dart_corp_code` 컬럼은 0001부터 있다).
   2. Render 환경변수에 `DART_API_KEY`를 추가한다(매수 화면의 공시 후보용).
   3. 로컬 셸에서 `corp_code`를 한 번 적재한다. 종목 마스터 적재 뒤에 실행하고, 신규 상장 종목이 생기면 가끔 다시 실행한다. 키가 없으면 안내 메시지와 함께 종료 코드 1로 끝난다.
      ```bash
      cd api
      DATABASE_URL=<Supabase 연결 문자열> DART_API_KEY=<직접 입력> .venv/bin/python -m whypoint.sources.dart_corp_codes
      ```
      (`api/.env`에 두 값을 넣어 두었다면 환경변수 지정은 생략해도 된다.)
   4. GitHub Secrets에 `DART_API_KEY`를 추가한다. 워크플로는 이 키가 없어도 실패하지 않고 공시 단계만 건너뛴다.
   5. Actions의 *pipeline*을 *Run workflow*로 수동 실행하고 로그의 `disclosures`·`dart_failed` 값을 확인한다. 이어서 위 "알려진 제약: DART 공시"의 체크리스트를 실제 응답으로 확인한다.
9. **웹 푸시 (계획 4)** — 키 쌍은 로컬에서 한 번 만든다. 저장소에는 넣지 않는다.
   1. 키 생성: `npx web-push generate-vapid-keys` (Node 필요). `Public Key`와 `Private Key`가 둘 다 pywebpush와 브라우저가 쓰는 base64url 문자열로 출력된다. `api/.venv/bin/vapid --gen`(py-vapid)은 PEM 파일(`private_key.pem`, `public_key.pem`)을 만들고 `--applicationServerKey`로 공개 키를 보여 주지만, `VAPID_PRIVATE_KEY`에 PEM 파일 내용을 그대로 넣을 수 없어 이 문서에서는 쓰지 않는다.
   2. `Private Key`는 GitHub Secrets의 `VAPID_PRIVATE_KEY`에, `Public Key`는 Vercel의 `NEXT_PUBLIC_VAPID_PUBLIC_KEY`에 넣고 웹을 다시 배포한다. GitHub Variables에 `VAPID_SUBJECT`(예: `https://whys-invest.vercel.app`, 기본값과 같다)를 추가한다. 비공개 키는 채팅·이슈·커밋에 붙여 넣지 않는다.
   3. **배포 순서** — 마이그레이션 0005(`push_subscriptions` 테이블, `alerts.pushed_at`과 기존 알림 backfill)가 필요하다. 파이프라인이 도는 08:07·16:37 KST를 피해 머지하고, 다음 실행 전에 Render 배포(`alembic upgrade head`)가 끝났는지 확인한다. 키를 넣기 전에 만들어진 알림은 설계상 푸시하지 않는다(키가 없는 실행은 보내지 않고 발송 완료로만 표시한다).
   4. 켜고 끄기는 알림 화면의 버튼으로 한다. 같은 포지션의 알림은 한 번의 실행에 푸시 1개로 묶이고, 로그의 `pushes_sent`로 확인한다.

## 안전 원칙

- 매수·매도 추천이나 "팔라"는 표현을 쓰지 않고, 매도를 유도하는 버튼을 두지 않습니다. 매도 입력은 기록일 뿐입니다.
- 알림이 붙으면 사실(내가 정한 이유와 조건, 원문 문장)만 보여 주고, 근거를 확인하지 못하면 알리지 않는 쪽을 택합니다.
- 매수 이유는 투자 성향이 드러나는 정보로 보고, 본인만 접근하며 삭제할 수 있습니다.
