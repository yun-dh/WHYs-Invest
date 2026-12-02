# Why:Point

매수할 때 적어 둔 **산 이유**를 기준으로, 보유 기간 내내 공시와 뉴스를 살펴 이유가 흔들릴 때만 원문 인용과 함께 알려 주고, 매도 후에는 이유별로 복기해 주는 투자 사후관리 서비스.

하나증권 청년 아이디어 공모전 기획에서 출발했고, 포트폴리오이자 개인 투자 도구로 증권사와 연결하지 않는 단독 웹앱(PWA)으로 구현 중입니다.

> 투자 권유가 아닙니다. 산 이유와 원문을 보여 드릴 뿐, 판단은 직접 하세요.

## 지금 되는 것 / 아직 안 되는 것

**되는 것 (계획 1)**
- 매수 기록: 종목 검색 → 매수일·가격·수량 → 산 이유(유형 복수 선택 + 한 줄 메모) → 팔 조건(목표가·손절가·차트 조건·이유 약화 알림 설정)
- 보유 화면: 종목별 이유 한 줄, 이유 상태 배지, 평균단가(이동평균법), 수익률
- 이유 수정(새 버전으로 이력 보존), 팔 조건 수정, 부분·전량 매도 기록, 종목 기록 삭제
- 복기: 이유 유형별 건수·평균 수익률·평균 보유 기간, 처음 정한 조건대로 판 비율

**아직 없는 것 (후속 계획)**
- 공시·뉴스 수집, 이유를 흔드는 소식 알림, LLM 판정과 인용 검증, 평가셋
- 푸시 알림, 데모 계정
- 증권사 API 연동, 미국 주식

팔 조건의 "이유가 약해지면 알려 주기"는 설정만 저장되고 실제 알림은 아직 연결되지 않았습니다.

**알려진 제약: 시세**
현재가·수익률은 `FinanceDataReader`(네이버 금융 등, 로그인 불필요)로 종목별 최근 종가를 가져옵니다. 비공식 스크래핑이라 소스 쪽 변경으로 끊길 수 있고, 그 경우 보유 화면은 정상적으로 뜨고 현재가·수익률만 비어 있습니다. 10분간 캐시하며, 소스를 바꿀 때는 `api/whypoint/sources/prices.py`의 `_fetch_close` 한 곳만 고치면 됩니다. 시세는 일봉 종가 기준이라 장중 실시간 값이 아니며, 개인 학습·기록용입니다.

## 구조

```
브라우저 / 설치된 PWA
   │  HTTPS, Authorization: Bearer <Supabase JWT>
   ▼
web  Next.js (Vercel) ──►  api  FastAPI (Render) ──►  Postgres (Supabase)
```

- `web/` — Next.js(App Router, TypeScript, Tailwind). 로그인은 Supabase Auth, 데이터는 모두 FastAPI 경유
- `api/` — FastAPI, SQLAlchemy 2, Alembic. 계산 로직은 `whypoint/holdings/calc.py`의 순수 함수
- 시세는 `PriceSource`, 종목 마스터는 KRX KIND 공개 목록 다운로드 (`sources/stock_master.py`)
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

1. **Supabase** — 프로젝트 생성 → Authentication에서 Google 로그인을 켜고, Site URL과 Redirect URL에 웹 주소(Vercel 도메인)를 추가 → 프로젝트의 JWT 서명 방식(HS256 시크릿 또는 JWKS)을 확인 → Postgres 연결 문자열을 복사. Render 같은 IPv4 환경에서 직접 연결이 안 되면 Supabase의 풀러(pooler) 연결 문자열을 쓴다(Supabase 문서 확인).
2. **Render** — 이 저장소를 연결하면 `render.yaml`을 읽는다. 환경변수 `DATABASE_URL`, `SUPABASE_JWT_SECRET` 또는 `SUPABASE_JWKS_URL`, `CORS_ORIGINS`(Vercel 주소)를 입력한다. 시작 명령이 `alembic upgrade head`를 먼저 실행한다. 무료 플랜은 15분간 요청이 없으면 잠들어 첫 요청이 느리다.
3. **Vercel** — `web/`을 Root Directory로 지정하고 환경변수 3개(`NEXT_PUBLIC_*`)를 입력한다.
4. **종목 마스터 적재** — Render 무료 플랜은 쉘이 없을 수 있으므로(확인 필요), 로컬에서 `api/.env`의 `DATABASE_URL`을 Supabase DB 주소로 바꿔 `python -m whypoint.sources.stock_master`를 한 번 실행한다.
5. 웹 주소에서 로그인 → 매수 기록 → 보유 목록이 보이는지 확인한다.

## 안전 원칙

- 매수·매도 추천이나 "팔라"는 표현을 쓰지 않고, 매도를 유도하는 버튼을 두지 않습니다. 매도 입력은 기록일 뿐입니다.
- 알림이 붙으면 사실(내가 정한 이유와 조건, 원문 문장)만 보여 주고, 근거를 확인하지 못하면 알리지 않는 쪽을 택합니다.
- 매수 이유는 투자 성향이 드러나는 정보로 보고, 본인만 접근하며 삭제할 수 있습니다.
