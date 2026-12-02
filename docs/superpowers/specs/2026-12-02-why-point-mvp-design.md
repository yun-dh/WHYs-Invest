# Why:Point MVP 설계 문서

- 작성일: 2026-12-02
- 원본 기획: Claude Docs 「내 투자 이유 노트 기획서 (초안)」 (하나증권 청년 아이디어 공모전 제출안) — 기획서 탭, 2-1·2-3 구체화 메모 탭
- 상태: 사용자 검토 대기

표기: **[결정]** = 사용자가 대화에서 정한 것, **[제안]** = 작성자(Claude)가 정한 것으로 사용자가 바꿀 수 있음.

---

## 1. 의도와 이유

### 무엇을 만드나
매수할 때 "산 이유"를 남겨 두면, 보유하는 동안 공시와 뉴스를 그 이유 기준으로 살펴 **이유가 흔들릴 때만** 원문 인용과 함께 알려 주고, 매도 후에는 이유별로 복기해 주는 투자 사후관리 서비스.

공모전에서는 하나증권V 안의 기능이었지만, MVP는 **증권사와 연결하지 않고 혼자 작동하는 웹앱(PWA)** 이다. 체결·보유 정보는 사용자가 직접 입력하고, 공시·뉴스·시세는 공개 API에서 가져온다.

### 왜 만드나
1. **포트폴리오** — 목표 직무는 AI/ML Engineer·Applied AI Engineer. "아이디어 공모전 기획"을 "실제로 돌아가고 평가 수치가 있는 AI 서비스"로 바꿔 보여 준다. 핵심 볼거리는 *개인의 매수 이유 ↔ 새 소식* 관련성 판정 파이프라인과, 근거 인용 검증으로 환각을 막는 설계, 그리고 그 품질을 수치로 측정하는 평가 체계다.
2. **본인 사용** — 사용자 본인이 매수 후 관리가 소홀해지는 문제를 겪고 있다(기획서 1-1). 실제로 매일 쓸 수 있어야 한다.

### 성공 기준
- 사용자가 자기 보유 종목으로 2주 이상 실제로 쓰고, 알림이 "쓸모 있다"고 느낀다.
- 공개 URL에서 면접관이 로그인 없이 데모 계정으로 핵심 흐름(기록 → 알림 → 복기)을 3분 안에 볼 수 있다.
- README에 판정 품질 수치(예: "약화" 판정 precision, 인용 검증 탈락률)가 근거 데이터와 함께 있다.

---

## 2. 목표 / 비목표 / 반목표

### 목표 (MVP 범위)
1. **기록**: 매수 입력 + 이유 카드 작성 (유형, 한 줄 메모, 최근 공시·뉴스 제목 후보 선택, AI 요약 확인 후 저장, 팔 조건)
2. **확인**: 하루 1~2회 파이프라인이 공시·뉴스·시세를 수집 → 규칙 필터 → LLM 판정 → 인용 검증 → 알림. 가격·차트 조건은 규칙으로 계산
3. **보유 화면**: 종목별 이유 상태(유지 / 다시 볼 필요) 표시, 알림 피드
4. **복기**: 매도 입력 시 판 이유 선택 → 이유 유형별 수익률·보유 기간·"정한 조건대로 판 비율"
5. **푸시**: PWA 설치 시 Web Push
6. **평가**: 라벨링한 평가셋으로 판정 품질을 측정하는 오프라인 스크립트 + 모든 판정 기록 보관
7. **배포**: GitHub 공개 저장소, 웹 공개 URL, 데모 계정

### 비목표 (이번에 안 함, 나중에 가능)
- 증권사 API 연동 (토스증권 Open API 등) — 단, 보유 정보 입력부를 교체 가능하게 설계 (§5.6)
- 미국 주식 — 데이터 소스 추가로 확장 가능하게만 설계
- 월간 점검 리포트 (기획서의 "점검") — 시간이 남으면 추가
- 앱스토어 출시 (Capacitor 래핑) — PWA로 먼저
- 장중 실시간 알림 — 장 마감 후 배치로 충분 (기획서 2-1 "장 마감 후 규칙으로 계산"과 일치)
- 증권사 리서치 리포트 — 공개 API로 대체 불가

### 반목표 (기술적으로 돌아가도 이러면 실패)
- **투자 권유처럼 보이는 것**: 매수·매도 추천, "팔라"는 표현, 알림 안의 매도 버튼. 사실(내가 정한 이유·조건, 원문 문장)만 보여 준다.
- **알림 폭탄**: 관련 약한 소식으로 푸시를 보내 결국 무시하게 되는 것. 틀린 알림보다 알림 없음을 택한다.
- **지어낸 근거**: 원문에 없는 문장을 인용하는 것.
- **비밀 유출**: API 키가 저장소나 클라이언트 번들에 들어가는 것.
- **데모가 안 되는 포트폴리오**: 면접관이 가입·인증 장벽 때문에 아무것도 못 보는 것.

---

## 3. 제약

- **비용**: 무료 티어 중심. 유료는 LLM API만 (개인 규모에서 월 수천 원 이하 예상 — 미계산 추정, 구현 후 실측해 README에 기록).
- **데이터 소스 (전부 무료, 키 발급 필요한 것 표시)**
  - 공시: Open DART API (키 필요, 일 20,000회) — 공시 목록 + 공시 원문(document.xml)
  - 뉴스: 네이버 뉴스 검색 API (키 필요, 일 25,000회) — **제목과 요약 스니펫만 제공, 본문 없음**. 기사 본문 스크래핑은 하지 않는다(저작권·약관). 따라서 뉴스 인용 검증은 제목+스니펫 범위 안에서만 한다.
  - 시세·종목 목록: pykrx (KRX 웹 스크래핑 기반이라 깨질 수 있음 → FinanceDataReader를 대체 경로로)
- **배포 환경**: Vercel(웹), Render 무료(API — 15분 무요청 시 슬립, 첫 요청 지연), GitHub Actions(파이프라인 cron).
- **규제 성격의 원칙** (실제 금융사가 아니므로 법적 의무는 아니지만, 기획 의도를 지키기 위해 그대로 적용): 모든 알림·화면에 "투자 권유 아님" 표시, 생성형 AI 요약 사실 고지, 매수 이유는 민감 정보로 취급(사용자 본인만 접근, 삭제 가능).
- **사용자 기술 배경**: Python·PyTorch 주력, Vercel·Render 배포 경험(금융 SOS). TypeScript/Next.js 숙련도는 미확인 → 프론트는 관례적인 구조로 단순하게.

---

## 4. 접근 방식 (Approaches)

| | 구성 | 장점 | 단점 |
|---|---|---|---|
| **1. Next.js PWA + FastAPI** ✅ | 웹 Next.js(Vercel), API·파이프라인 Python FastAPI(Render), Postgres, GitHub Actions cron | 금융 SOS와 같은 배포 구조. AI 파이프라인·평가를 Python으로 → ML 역량이 드러남. PWA로 설치·푸시, 나중에 Capacitor로 스토어 | 저장소 안에 앱 2개, 배포 2곳. Render 슬립 |
| 2. Expo(React Native) + FastAPI | 네이티브 앱 우선 | 진짜 앱, 기기 기능 자연스러움 | 웹이 부가물. 빌드·심사로 느림, iOS 연 $99. MVP엔 과함 |
| 3. Next.js 단일 (TS 전체) | API Routes + Vercel Cron | 배포 하나, 가장 단순 | 파이프라인이 TS → ML 역량이 덜 보임. 국내 시세 라이브러리가 Python 쪽에 많음 |

**[결정] 1번.** 웹 배포와 앱 확장을 둘 다 만족하면서 AI 파이프라인을 Python으로 보여 줄 수 있어서.

보유 정보 입력 방식도 두 가지를 비교했다: **A. 직접 입력** vs B. 증권사 Open API 연동(토스증권 등). **[결정] A로 먼저**, B는 나중에 "자동 가져오기" 옵션으로. B는 특정 증권사 계좌에 묶이고, 허용 IP 등록(고정 IP 서버) 필요, 키 관리, 데모 어려움이 있어서.

---

## 5. 설계

### 5.1 전체 구조

```
[사용자 브라우저 / 설치된 PWA]
        │  HTTPS (Supabase JWT)
        ▼
[web: Next.js on Vercel] ──► [api: FastAPI on Render] ──► [Postgres (Supabase)]
                                                               ▲
[GitHub Actions cron: 평일 16:30, 08:00 KST]                    │
   └─ python -m whypoint.pipeline ──────────────────────────────┘
        ├─ collect: DART / 네이버 뉴스 / pykrx
        ├─ filter: 규칙 (보유 종목 × 이유 키워드)
        ├─ judge: LLM (지원 / 약화 / 무관 + 인용 + 확신도)
        ├─ verify: 인용 문장 원문 대조
        └─ notify: alerts 테이블 + Web Push
```

- **[제안]** 파이프라인은 Render의 API를 거치지 않고 GitHub Actions가 Python 패키지를 직접 실행해 DB에 쓴다. Render 슬립과 무관하게 돌고, 실행 로그가 Actions에 남는다.
- **[제안]** 인증·DB는 Supabase 하나로 (Auth + Postgres). FastAPI는 Supabase가 발급한 JWT를 검증해 `user_id`를 얻는다. 웹은 Supabase JS로 로그인만 하고, 데이터는 전부 FastAPI를 통해 읽고 쓴다(비즈니스 로직을 한곳에).

### 5.2 저장소 구조 [제안]

```
why-point/                 (GitHub 공개 저장소, 모노레포)
├─ web/                    Next.js (App Router, TypeScript, Tailwind), PWA manifest + service worker
├─ api/
│  ├─ whypoint/
│  │  ├─ api/              FastAPI 라우터
│  │  ├─ core/             설정, DB 세션, 인증
│  │  ├─ models/           SQLAlchemy 모델
│  │  ├─ sources/          dart.py, naver_news.py, prices.py   ← 데이터 소스 어댑터
│  │  ├─ holdings/         manual.py (+ 나중에 toss.py)        ← 보유 정보 어댑터
│  │  ├─ pipeline/         collect, filter, judge, verify, notify
│  │  ├─ llm/              클라이언트, 프롬프트(버전 관리)
│  │  └─ eval/             평가셋 실행·지표 계산
│  ├─ migrations/          Alembic
│  └─ tests/
├─ eval/data/              라벨링 평가셋 (JSONL)
├─ .github/workflows/      ci.yml, pipeline.yml (cron)
└─ docs/
```

### 5.3 데이터 모델 [제안]

기획 메모의 "이유 카드에 담을 정보"(종목, 이유 유형, 한 줄 메모, AI 요약, 핵심 키워드, 이유가 약해지는 조건, 팔 조건, 현재 상태, 기록일과 수정 이력)를 그대로 옮겼다.

| 테이블 | 주요 컬럼 | 비고 |
|---|---|---|
| `stocks` | code(PK, 6자리), name, market(KOSPI/KOSDAQ), dart_corp_code | 종목 마스터. 하루 1회 갱신 |
| `positions` | id, user_id, stock_code, status(open/closed), opened_at, closed_at | 한 사용자·한 종목에 open은 1개 |
| `trades` | id, position_id, side(buy/sell), traded_at, price, qty | 추가 매수·부분 매도 허용. 평균단가는 계산 |
| `reason_cards` | id, position_id, version, types[], memo, ai_summary, keywords[], weaken_conditions, source_item_id(선택한 후보 소식), status(keep/review), created_at | **수정 시 새 version 행 추가** (수정 이력 = 행 이력) |
| `sell_rules` | position_id, target_price, stop_price, chart_preset(nullable), notify_on_weaken(기본 true) | |
| `news_items` | id, source(dart/naver), stock_code, title, url, published_at, body_text, content_hash(unique) | DART는 원문 텍스트, 네이버는 제목+스니펫 |
| `judgments` | id, reason_card_id(버전 고정), news_item_id, label(support/weaken/unrelated), quote, confidence, quote_verified, model, prompt_version, raw_output, created_at | **모든 판정 보관** — 평가·디버깅용 |
| `alerts` | id, user_id, position_id, kind(reason_weaken/price_target/price_stop/chart), judgment_id(nullable), payload(json), created_at, read_at, user_action(keep/edit_reason/edit_rule/null) | user_action은 평가 신호로도 사용 |
| `sell_reviews` | position_id, sell_reason(target_hit/reason_weak/stop/need_cash/other), followed_rule(bool), return_pct, holding_days | 매도 완료 시 생성 |
| `push_subscriptions` | user_id, endpoint, keys(json) | Web Push |

### 5.4 사용자 흐름

**기록** (매수 입력 → 이유 카드, 한 화면 아래로 이어지는 시트)
1. 종목 검색(이름/코드) → 매수일, 매수가, 수량
2. 이유 유형 선택(복수): 실적·성장성 / 계약·사업 소식 / 테마 / 배당 / 차트 흐름 / 유튜브·지인 추천 / 기타
3. "혹시 이 소식 때문인가요?" — 그 종목의 최근 7일 공시·뉴스 제목 2~3개를 보여 주고, 누르면 이유가 됨. 한 줄 메모 직접 입력도 가능
4. AI가 이유를 한 문장 요약 + 키워드 + "이유가 약해지는 조건"으로 정리 → 사용자가 확인/수정 후 저장
5. 팔 조건: "이유가 약해지면 알려 주기"(기본 켬), 목표가, 손절가, 차트 프리셋(종가가 20일·60일 이동평균 아래 / 매수가 대비 -N%)
6. "나중에 하기" 가능 — 보유 화면에서 언제든 추가

**확인** (보유 중)
- 보유 화면: 종목 카드마다 이유 한 줄 + 상태 배지(유지 / 다시 볼 필요) + 수익률
- 알림 카드: 내가 적은 이유 / 새 소식 출처·제목·날짜 / 원문 인용 문장 / "산 이유를 약하게 할 수 있음" 표시 / 버튼: 원문 보기, 이유 유지, 이유 고치기, 팔 조건 고치기. **매도 버튼 없음.**
- 가격·차트 조건 알림도 가격만이 아니라 산 이유를 함께 보여 줌
- 알림이 없을 때 보유 화면에 "산 이유를 흔드는 소식은 아직 없어요" 표시

**복기** (매도 입력)
- 매도일·가격·수량 입력 → 판 이유 선택(목표가 도달 / 이유가 약해짐 / 손절 / 돈이 필요해서 / 기타)
- 정한 조건과 다르게 팔았을 때만 한 줄 더 묻기
- 복기 화면: 이유 유형별 평균 수익률·보유 기간·건수, 정한 조건대로 판 비율

**데모 계정 [제안]**: 랜딩의 "데모로 둘러보기" 버튼 → 시드 데이터가 들어 있는 공용 계정으로 로그인. 쓰기는 허용하되 매일 시드로 초기화. 파이프라인은 데모 계정에 대해 LLM을 실제로 호출하지 않고, 미리 생성해 둔 판정 결과를 보여 준다(비용·남용 방지).

**가입 [제안]**: Supabase Auth (Google 로그인 + 이메일 매직 링크). LLM 비용 때문에 **허용 목록(allowlist)에 있는 이메일만** 파이프라인 대상. 그 외 가입자는 기록·복기는 쓰되 AI 판정은 비활성("베타" 표시).

### 5.5 파이프라인 상세

평일 16:30 KST(장 마감 후 메인), 08:00 KST(밤사이 공시·뉴스) 실행. 공휴일에도 공시는 있을 수 있으므로 08:00 실행은 매일. **[제안]**

1. **collect**
   - open 포지션이 있는 종목 목록만 대상
   - DART: 마지막 실행 이후 공시 목록 → 원문 텍스트 추출(HTML/XML → 텍스트, 길면 앞부분 N자 + 표 제거)
   - 네이버 뉴스: 종목명으로 검색, 최근 순 20건 → 제목+스니펫 (HTML 태그 제거)
   - pykrx: 종가, 20·60일 이동평균
   - `content_hash`로 중복 제거
2. **filter (규칙)**
   - 같은 종목이고, 제목/본문에 이유 카드의 keywords 중 하나 이상이 들어가거나 DART 공시 유형이 "중요 공시 목록"(예: 단일판매·공급계약 체결/해지, 유상증자, 최대주주 변경, 감사의견, 거래정지 등)에 해당하는 것만 통과
   - 목적: LLM 호출 수를 줄여 비용·지연 관리
3. **judge (LLM)**
   - 입력: 이유 카드(요약, 키워드, 약해지는 조건) + 소식(출처, 제목, 본문/스니펫)
   - 출력(JSON 스키마 강제): `label`(support/weaken/unrelated), `quote`(소식 원문에서 그대로 복사한 문장), `confidence`(0~1), `rationale`(한 줄, 사용자에게는 노출 안 함)
   - 모델: Claude Haiku 계열 기본(`claude-haiku-5-5`), 환경변수로 교체 가능. 프롬프트는 파일로 버전 관리하고 `prompt_version`을 판정에 기록
4. **verify (인용 검증)**
   - 공백·따옴표·전각/반각 정규화 후 `quote`가 원문 텍스트의 부분 문자열인지 확인
   - 실패하거나 `confidence < 임계값(초기 0.7, 평가로 조정)`이면 알림 안 함 — 판정 기록은 남김
5. **notify**
   - `weaken` + 검증 통과 → `alerts` 생성, 이유 카드 상태 `review`로, Web Push 발송
   - `support`는 푸시 없이 보유 화면 타임라인에만
   - 가격·차트 조건 충족 → `alerts`(kind=price_*/chart) + 푸시
   - 같은 포지션에 하루 최대 푸시 수 제한 **[제안: 2회]**, 문구는 고정 틀의 빈칸만 채움(자유 생성 문장을 푸시로 보내지 않음)

### 5.6 확장 지점

- **보유 정보 어댑터** (`holdings/`): `HoldingsSource` 인터페이스(`list_positions`, `list_trades_since`). MVP는 `manual`(DB 그대로). 나중에 `toss`가 체결 내역을 가져와 trades에 넣고 "이 종목 왜 샀어요?" 요청을 만든다.
- **데이터 소스 어댑터** (`sources/`): 미국 주식은 SEC EDGAR + 뉴스 소스 추가로 확장.
- **앱**: PWA → 필요 시 Capacitor로 감싸 스토어 배포. 푸시는 그때 FCM/APNs로 교체.

### 5.7 평가 (포트폴리오 핵심)

- **평가셋**: 사용자가 직접 라벨링한 (이유 카드, 소식, 정답 label) 쌍 100~200개로 시작. 실제 보유·관심 종목의 과거 공시·뉴스로 구성. `eval/data/*.jsonl`로 저장소에 포함(공개 정보만, 개인 보유 내역은 익명화).
- **지표**: "약화" 판정 precision / recall, 3-class macro F1, 인용 검증 탈락률, 소식당 평균 비용·지연
- **절차**: `python -m whypoint.eval --model ... --prompt v3` → 결과를 `eval/results/`에 기록. 프롬프트·모델·임계값 변경은 이 수치로 비교
- **섀도 모드**: 새 프롬프트는 알림 없이 판정만 돌려 기존 버전과 비교 (기획서 2단계와 동일한 원칙)
- **실사용 신호**: 알림 카드의 user_action(이유 유지 / 고치기) 비율을 보조 지표로
- **누수 주의**: 평가셋에 쓴 예시는 프롬프트의 few-shot 예시로 쓰지 않는다

### 5.8 보안·안전

- 비밀(DART·네이버·LLM 키, DB URL, VAPID 키)은 Vercel/Render/GitHub Secrets에만. 웹 번들에는 Supabase anon 키와 API URL만
- 모든 API는 `user_id`로 스코프. 데모 계정은 다른 사용자 데이터 접근 불가
- 이유 카드·판정 데이터 삭제 기능 (계정 삭제 시 전부 삭제)
- 화면 하단 고정 문구: "투자 권유가 아닙니다. 산 이유와 원문을 보여 드릴 뿐, 판단은 직접 하세요." + "소식 판정과 요약에 생성형 AI를 사용합니다."

### 5.9 테스트

- 순수 로직 단위 테스트(필수): 인용 검증 정규화, 규칙 필터, 차트 조건 계산, 복기 지표 계산, 평균단가 계산
- 데이터 소스: 실제 응답을 저장한 fixture로 테스트 (CI에서 외부 API 호출 안 함)
- LLM: 판정 함수는 클라이언트를 주입받아 테스트에서 가짜 응답 사용. 품질은 테스트가 아니라 평가 스크립트로 본다
- CI: GitHub Actions에서 api(pytest, ruff) + web(lint, typecheck, build)

---

## 6. 구현 순서 [제안]

1. 저장소·스캐폴딩, DB 스키마, 인증, 배포 파이프라인(빈 앱이라도 먼저 공개 URL)
2. 기록 + 보유 화면 + 복기 (AI 없이) — 이 시점부터 본인 사용 시작 (기획서 1단계와 같은 순서)
3. 데이터 수집 + 규칙 필터 + 가격·차트 알림
4. LLM 판정 + 인용 검증 + 평가셋·평가 스크립트 (섀도 모드로 먼저)
5. Web Push, PWA 설치
6. 데모 계정, README(아키텍처 그림, 평가 수치, 스크린샷/GIF)

---

## 7. 빌더에게 맡기는 것

- UI 세부 디자인(색, 컴포넌트 라이브러리 선택은 shadcn/ui 등 관례적인 것으로)
- 프롬프트 문구 자체, 중요 공시 유형 목록의 정확한 범위
- DART 원문 텍스트 추출 방식과 길이 제한
- 이동평균 계산 시 데이터 부족(신규 상장 등) 처리
- 정확한 cron 시각 미세 조정

## 8. 열린 질문

- 사용자가 실제로 쓰는 증권사 (B 연동 시 어느 API부터 붙일지 결정용 — MVP에는 영향 없음)
