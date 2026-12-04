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

아직 배포 환경에서 확인하지 않은 것: 이유·팔 조건 수정, 매도 기록, 복기 화면, 마지막 거래 취소(자동 테스트는 있음: API 142개, 웹 71개). Render 무료 플랜은 15분간 요청이 없으면 잠들어 첫 요청이 50초가량 느릴 수 있습니다.

## 지금 되는 것 / 아직 안 되는 것

**되는 것 (계획 1)**
- 매수 기록: 종목 검색 → 매수일·가격·수량 → 산 이유(유형 복수 선택 + 한 줄 메모) → 팔 조건(목표가·손절가·차트 조건·이유 약화 알림 설정)
- 보유 화면: 종목별 이유 한 줄, 이유 상태 배지, 평균단가(이동평균법), 수익률
- 이유 수정(새 버전으로 이력 보존), 팔 조건 수정, 부분·전량 매도 기록, 종목 기록 삭제
- 마지막 거래 취소(잘못 입력한 거래 바로잡기). 하나뿐인 거래를 취소하면 종목 기록이 함께 사라집니다
- 입력 검증: 같은 날 거래는 매수 후 매도로 처리하고, 과거 날짜로 매도를 끼워 넣어 보유 수량이 음수가 되는 입력은 거부합니다. 종목당 열린 보유 기록은 하나이며 추가 매수는 같은 기록에 합산됩니다
- 복기: 이유 유형별 건수·평균 수익률·평균 보유 기간, 처음 정한 조건대로 판 비율

**되는 것 (계획 2a, 배포 환경 미확인)**
- 가격·차트 알림: 매일 08:00 KST에 **직전 거래일 일봉**으로 팔 조건을 판정해 앱 안 알림 목록(`/alerts`, 헤더에 안 읽은 개수)에 쌓습니다. 목표가·손절가는 종가뿐 아니라 그날 장중 고가·저가로 닿았는지도 봅니다. 차트 조건(종가가 20일·60일 이동평균 아래, 평균 매수가 대비 -N%)은 종가 기준입니다
- 조건이 **새로 충족된 날만** 알립니다. 며칠째 유지되는 동안은 다시 알리지 않고, 하루라도 벗어났다가 다시 충족되면 다시 알립니다. 같은 날 같은 조건은 한 번만 기록됩니다
- 아침 실행이 빠지거나 실패해도 알림을 잃지 않도록 매번 최근 5거래일을 다시 판정합니다(이미 기록된 날은 건너뜀). 매수 전 날짜와 가격이 0인 날(거래정지 등)은 판정하지 않습니다
- 평일 16:30 KST 실행은 알림 없이 일봉 값만 `price_snapshots`에 기록합니다. 마감 후 값이 언제 고정되는지 관찰해 판정 시각을 정하기 위해서입니다
- 알림 문구는 조건·날짜·관측값과 사용자가 적은 산 이유만 보여 주고, 매도를 권하는 표현은 쓰지 않습니다

**아직 없는 것 (후속 계획)**
- 공시·뉴스 수집(2b·2c), 이유를 흔드는 소식 알림, LLM 판정과 인용 검증, 평가셋
- 푸시 알림, 데모 계정, 장중 실시간 알림
- 증권사 API 연동, 미국 주식

팔 조건의 "이유가 약해지면 알려 주기"는 설정만 저장되고 실제 알림은 아직 연결되지 않았습니다.

**알려진 제약: 이유 상태 배지**
보유 화면의 `유지` 배지는 이유를 평가한 결과가 아닙니다. 이유를 저장할 때 기본값(`keep`)으로 붙는 표시이고, 공시·뉴스 수집과 판정이 붙기 전까지는 `다시 볼 필요`로 바뀌는 경로가 없습니다. 현재 데이터 소스는 시세(일봉 종가)와 종목 목록뿐이며 뉴스·공시는 가져오지 않습니다.

**알려진 제약: 시세**
현재가·수익률은 `FinanceDataReader`(네이버 금융 등, 로그인 불필요)로 종목별 최근 종가를 가져옵니다. 비공식 스크래핑이라 소스 쪽 변경으로 끊길 수 있고, 그 경우 보유 화면은 정상적으로 뜨고 현재가·수익률만 비어 있습니다. 10분간 캐시하며, 소스를 바꿀 때는 `api/whypoint/sources/prices.py`의 `_fetch_close` 한 곳만 고치면 됩니다. 시세는 일봉의 최신 `Close` 값이며 장중 실시간 시세가 아니고, 개인 학습·기록용입니다. 다만 장 마감 뒤에도 이 값이 움직이는 것을 관찰했습니다(2026-12-03 17:40 KST, 삼성전자 당일 행이 1분 간격 두 호출에서 200,500 → 200,000). 원인은 확인하지 못했으므로 "확정 종가"로 간주하지 마세요. 같은 이유로 가격 알림은 당일 봉이 아니라 하루 지난 직전 거래일 봉으로 판정합니다.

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
7. **알림 파이프라인** — GitHub 저장소 Settings → Secrets and variables → Actions에 `DATABASE_URL`(Render와 같은 Supabase 연결 문자열)을 추가한다. Actions 탭의 *pipeline* 워크플로를 *Run workflow*로 수동 실행해(먼저 `evening`, 다음 `morning`) 성공하는지 확인한다. 이후에는 평일 16:30 KST(기록)와 매일 08:00 KST(기록과 판정)에 자동 실행된다. 같은 날 다시 실행해도 알림은 중복되지 않는다.

## 안전 원칙

- 매수·매도 추천이나 "팔라"는 표현을 쓰지 않고, 매도를 유도하는 버튼을 두지 않습니다. 매도 입력은 기록일 뿐입니다.
- 알림이 붙으면 사실(내가 정한 이유와 조건, 원문 문장)만 보여 주고, 근거를 확인하지 못하면 알리지 않는 쪽을 택합니다.
- 매수 이유는 투자 성향이 드러나는 정보로 보고, 본인만 접근하며 삭제할 수 있습니다.
