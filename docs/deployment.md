# 로컬 실행과 배포

[README](../README.md)에서 옮겨 온 운영 문서입니다.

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
   5. Actions의 *pipeline*을 *Run workflow*로 수동 실행하고 로그의 `disclosures`·`dart_failed` 값을 확인한다. 이어서 README "알려진 한계"의 DART 항목을 실제 응답으로 확인한다.
9. **웹 푸시 (계획 4)** — 키 쌍은 로컬에서 한 번 만든다. 저장소에는 넣지 않는다.
   1. 키 생성: `npx web-push generate-vapid-keys` (Node 필요). `Public Key`와 `Private Key`가 둘 다 pywebpush와 브라우저가 쓰는 base64url 문자열로 출력된다. `api/.venv/bin/vapid --gen`(py-vapid)은 PEM 파일(`private_key.pem`, `public_key.pem`)을 만들고 `--applicationServerKey`로 공개 키를 보여 주지만, `VAPID_PRIVATE_KEY`에 PEM 파일 내용을 그대로 넣을 수 없어 이 문서에서는 쓰지 않는다.
   2. `Private Key`는 GitHub Secrets의 `VAPID_PRIVATE_KEY`에, `Public Key`는 Vercel의 `NEXT_PUBLIC_VAPID_PUBLIC_KEY`에 넣고 웹을 다시 배포한다. GitHub Variables에 `VAPID_SUBJECT`(예: `https://whys-invest.vercel.app`, 기본값과 같다)를 추가한다. 비공개 키는 채팅·이슈·커밋에 붙여 넣지 않는다.
   3. **배포 순서** — 마이그레이션 0005(`push_subscriptions` 테이블, `alerts.pushed_at`과 기존 알림 backfill)가 필요하다. 파이프라인이 도는 08:07·16:37 KST를 피해 머지하고, 다음 실행 전에 Render 배포(`alembic upgrade head`)가 끝났는지 확인한다. 키를 넣기 전에 만들어진 알림은 설계상 푸시하지 않는다(키가 없는 실행은 보내지 않고 발송 완료로만 표시한다).
   4. 켜고 끄기는 알림 화면의 버튼으로 한다. 같은 포지션의 알림은 한 번의 실행에 푸시 1개로 묶이고, 로그의 `pushes_sent`로 확인한다.
10. **데모 계정 (계획 5)**
    1. Supabase → Authentication → Sign In / Providers → **Anonymous sign-ins**를 켠다. IP당 속도 제한은 기본값을 유지한다.
    2. 마이그레이션 0007(`demo_users`)은 Render 배포 때 `alembic upgrade head`로 적용된다.
    3. **배포 순서** — 파이프라인의 포지션 조회가 `demo_users`를 참조하므로 마이그레이션 0007이 먼저 적용돼 있어야 한다. 파이프라인이 도는 08:07·16:37 KST를 피해 머지하고, 다음 실행 전에 Render 배포(`alembic upgrade head`)가 끝났는지 확인한다.
