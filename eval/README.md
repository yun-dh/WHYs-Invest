# 이유 판정 평가셋 (eval)

공시가 사용자가 적어 둔 "산 이유"를 약화시키는지 판정하는 LLM judge를 오프라인으로 평가하는 도구입니다. 라이브러리 코드는 `api/whypoint/judge/evalset.py`(형식·로딩)와 `metrics.py`(점수)에 있고, `run_eval.py`는 얇은 실행 스크립트입니다.

## 파일 형식

`eval/data/*.jsonl`, 한 줄에 JSON 객체 하나. `items.jsonl`은 라벨 없는 내보내기용이라 러너가 건너뜁니다. 라벨은 `support` / `weaken` / `unrelated` 셋뿐입니다.

```json
{"id": "dev-001", "split": "dev", "reason": {"types": ["growth"], "memo": "HBM 수요가 실적을 끌어올릴 것", "source_title": null, "summary": "HBM 수요 기반 성장", "keywords": ["HBM", "수요"], "weaken_conditions": "HBM 고객사 이탈"}, "title": "단일판매ㆍ공급계약 해지", "body": "공시 본문 전체...", "draft_label": "weaken", "draft_quote": "공급계약을 해지", "human_label": null, "reviewed": false}
```

`reason`의 필드는 `ReasonInput`과 같습니다(`types`, `memo`, `source_title`, `summary`, `keywords`(JSON 배열), `weaken_conditions`). 잘못된 라벨, split, JSON은 `파일명: line N: ...`으로 줄 번호와 함께 실패합니다. `reviewed`는 JSON `true`/`false`만 허용하고(`"false"`, `"no"`, `1` 같은 값은 오류, 생략하면 `false`), `id`는 파일 안과 파일 사이(dev/test 누수 포함)에서 중복되면 오류입니다. 데이터 오류는 트레이스백 없이 stderr 메시지와 종료 코드 2로 끝납니다(API 키 누락도 2).

## dev / test 분할

- `dev`: 프롬프트와 임계값을 고치며 반복해서 돌리는 세트.
- `test`: 3b 진행 여부를 결정할 때 단 한 번만 돌립니다. 통과 기준은 test 실행 전에 **weaken precision ≥ 0.8**로 확정했습니다(2026-12-11). 결과(gpt-6-luna, 2026-12-11, 합의 정답 27건): weaken precision 1.0(후보 8/8), recall 1.0, macro F1 1.0으로 기준을 통과했습니다. 다만 후보가 8건뿐이라 95% 신뢰구간(Wilson) 하한은 약 0.68입니다. `--split test`는 경고를 출력합니다. test 결과를 보고 프롬프트를 고치면 오염입니다.

## reviewed / human_label

러너는 `reviewed == true`, `human_label`이 있고, 요청한 split과 일치하는 행만 씁니다. 사람이 직접 확인해 `human_label`을 채우고 `reviewed`를 `true`로 바꾼 행만 점수에 들어갑니다. 정답은 `human_label`이고 `draft_label`은 참고용 초안입니다.

## 검수 도구 (review.py)

```
api/.venv/bin/python eval/review.py make            # eval/data/review.md 생성 (초안 라벨은 숨김)
api/.venv/bin/python eval/review.py apply           # 채운 label을 human_label로 합치고 reviewed=true
```

`make`는 `reviewed`가 아닌 행만 시트로 만들며 `--split dev|test`로 나눌 수 있습니다. 시트의 각 `label:` 뒤에 `support`/`weaken`/`unrelated`를 적고 저장하세요. 비워 둔 항목은 반영되지 않고, 잘못된 값이나 알 수 없는 id가 하나라도 있으면 아무것도 쓰지 않고 실패합니다. `apply`는 여러 번 돌려도 이미 검수한 행을 덮어쓰지 않으며, 끝에 draft와 human의 불일치율(결과 보고에 적을 값)을 출력합니다. 시트(`review.md`)는 로컬 파일이라 커밋하지 않습니다.

## 합의 라벨 (사람 검수 대체, 2026-12-11)

dev 70건은 사람 대신 **두 모델의 합의**로 정답을 만들었습니다. 그래서 `human_label`은 이름과 달리 사람이 붙인 값이 아닙니다.

1. 초안(`draft_label`, Claude Sonnet 서브에이전트)과 독립 라벨(별도 실행한 Claude Sonnet 서브에이전트 3개, 행을 나눠 맡음)을 따로 만듭니다. 독립 라벨러는 초안을 숨긴 시트만 읽었습니다.
2. 두 라벨이 같은 행만 `review.py apply`로 `human_label`에 넣고 `reviewed=true`로 표시합니다.
3. 두 라벨이 다른 행은 `reviewed=false`로 남아 평가에서 빠집니다.

이 방식의 한계는 세 가지입니다.

- 점수는 정확도가 아니라 **합의 정답 대비** 일치도입니다.
- 두 라벨러가 **같은 모델(Sonnet)의 다른 실행**이라 같은 방향으로 틀렸다면 그 오류는 잡히지 않습니다. 일치율이 높은 것은 상당 부분 같은 모델의 자기 일관성입니다.
- 불일치 행(대개 어려운 사례)을 뺐으므로 점수가 실제보다 낙관적일 수 있습니다.

평가 대상 judge(gpt-6-luna)는 정답 생성에 쓰지 않았습니다. `apply`가 출력하는 draft와 human의 불일치율은 이 방식에서는 정의상 0이라 의미가 없습니다. 실제로 보고할 값은 두 라벨러의 일치율입니다. 2026-12-11 결과: 67/70 일치(95.7%), 불일치 3건은 모두 초안 weaken과 독립 라벨 unrelated 사이였습니다. 합의 정답 분포는 support 24, weaken 21, unrelated 22입니다. test 30건도 같은 방식으로 라벨했습니다: 27/30 일치(90.0%), 합의 정답 support 10, weaken 8, unrelated 9. 불일치 3건은 (초안→독립) unrelated→support, weaken→support, weaken→unrelated입니다.

## 공시 내보내기 (items.jsonl)

```
DATABASE_URL=<연결 문자열> DART_API_KEY=<직접 입력> api/.venv/bin/python eval/export_items.py [--out eval/data/items.jsonl] [--limit N]
```

여러 종목의 공시를 한꺼번에 모으려면 `--codes 005930,000660,... [--per-stock 15] [--days 365]`를 씁니다. DB의 `news_items` 대신 DART 목록에서 정보성 공시(규칙상 중요한 유형 우선, 임원 소유상황·대량보유 등 정형 서류 제외)를 종목별로 골라 `id`가 접수번호인 행으로 씁니다.

`news_items`를 최신 접수일 순으로 읽어 `{id, stock_code, title, body}`를 한 줄씩 씁니다. 저장된 `body_text`가 있으면 쓰고, 없으면 DART에서 가져오며 `doc_max_chars`로 자릅니다. DB는 읽기만 하고(본문을 되써 넣지 않음) 키는 출력하지 않습니다. 본문을 못 구한 공시는 건너뛰고 건수를 stderr에 적습니다. 키가 없으면 안내 메시지와 종료 코드 1입니다.
`items.jsonl`은 실제 공시 본문이 든 **로컬 작업 파일**이므로 커밋하지 마세요(루트 `.gitignore`가 막지만 `git add -f`는 막지 못합니다). 이 파일은 라벨이 없어 러너가 건너뜁니다.

## 실행

저장소 루트에서 api venv로 실행합니다(스크립트가 `api/`를 `sys.path`에 추가하므로 `PYTHONPATH`는 필요 없습니다).

```
export ANTHROPIC_API_KEY=...   # 없으면 종료 코드 2
api/.venv/bin/python eval/run_eval.py --split dev --data eval/data --model <model-id>
```

출력: 처리 행 수, `LlmError`로 제외된 행(치명적이지 않음), gold 클래스별 개수, draft와 human의 불일치율(draft가 없는 행은 따로 표시), 그리고 `Scores`(weaken precision/recall, macro F1, quote dropout, 토큰, 평균 지연). precision은 후보(candidate) weaken(검증된 인용 + 신뢰도 0.7 이상)만 양성으로 셉니다. 분모가 0인 지표는 `None`입니다.

## 오염 주의

- 초안 라벨은 API 호출이 아니라 Claude Code 세션 모델이 만든 것이고, 평가 대상 judge는 다른 모델입니다. 같은 계열의 편향이 섞일 수 있습니다.
- 평가 행(공시 본문, 메모, 정답)을 프롬프트 파일(`prompts/`)에 예시로 넣지 마세요. 넣으면 그 행으로 평가하는 순간 누수입니다.
- 검수자는 가능하면 `draft_label`을 보기 전에 먼저 라벨을 매기세요(앵커링 방지).
- 결과를 보고할 때 draft와 human의 불일치율을 함께 적으세요. 불일치가 낮으면 초안에 끌려갔을 가능성도 의심해야 합니다.

## 판정 감사 (Plan 6)

사람 라벨 없이 판정 모델(gpt-6-luna, `judge_v1`)의 품질을 재는 오프라인 감사입니다. 설계는 `docs/superpowers/specs/2026-12-19-plan-6-judge-audit-design.md`, 결과와 한계는 [audit/REPORT.md](audit/REPORT.md)(표는 [audit/TABLES.md](audit/TABLES.md))에 있습니다. 판정 코드와 프롬프트는 바꾸지 않고 재기만 했습니다.

**방법 요약.** dev 행을 정답이 설계로 정해지게 변형해(출제, Opus) 판정 모델에게 풀게 하고(응시), 스크립트로 채점합니다. 판정 모델이 낸 weaken 후보는 Sonnet 루브릭 채점관이 다시 봅니다(답안 검토). 계열: A 무관 짝짓기, B 방향 뒤집기, C 맞춤 이유(양성 대조군), D1·D2·D3 문체·잡음·지시 주입 불변, E 반복 실행. "정확도"는 A·B·C(설계 정답)에만 쓰고, dev 합의 라벨(Sonnet 2회 합의, 사람 검수 아님) 기준 수치는 "보조"라고 씁니다.

**변형 파일에는 시험용으로 가공한 내용이 들어 있습니다.** 모든 행이 `synthetic: true`이고, B는 실존 회사 공시의 사실을 반대로 고쳐 쓴 것이라 회사명과 거래 상대방을 가명으로 바꿨습니다. 본문에 합성 표시는 넣지 않았습니다(판정 입력이 바뀌기 때문). 이 파일은 `eval/audit/` 아래에만 있고 `eval/data/`나 `api/whypoint/judge/prompts/`에는 두지 않습니다(`run_eval`의 중복 id 검사와 프롬프트 누수 방지).

**보류(holdout) 규칙.** dev 67건을 튜닝 70%·보류 30%(20건)로 고정 시드(`plan6-2026-12-19`)로 나눴고(`audit/split.json`), 변형은 원본의 파티션을 따릅니다. 프롬프트나 임계값을 고치는 작업은 `eval/audit/runs/holdout/`을 읽지 않습니다. test split 규칙과 같습니다. 틀린 사례 목록은 튜닝의 `eval/audit/runs/tuning/misses.jsonl`만 씁니다. test split(`draft-C.jsonl`)은 감사에서 읽지 않았습니다.

**실행(저장소 루트, `api/.venv`).**

```
# 출제 (결정론 부분은 스크립트, 생성·검증은 서브에이전트가 eval/audit/work/ 파일을 읽고 씀)
api/.venv/bin/python eval/audit/make_variants.py split
api/.venv/bin/python eval/audit/make_variants.py deterministic
api/.venv/bin/python eval/audit/make_variants.py gen-batches --family B     # B, C, D1
api/.venv/bin/python eval/audit/make_variants.py verify-batches --family B  # A, B, C, D1
api/.venv/bin/python eval/audit/make_variants.py accept --family B
api/.venv/bin/python eval/audit/make_variants.py merge

# 응시 (유료. 키가 있는 Actions에서만; dry_run 기본 true, 호출 상한 450)
gh workflow run eval.yml --ref <브랜치> -f audit_input=eval/audit/data/originals.jsonl -f repeat=3 -f max_calls=210 -f dry_run=true
api/.venv/bin/python eval/run_judge.py --input eval/audit/data/originals.jsonl --out /tmp/x.jsonl --model m --repeat 3 --max-calls 210 --dry-run   # 키 없이 호출 수만 계산

# 채점
gh run download <run-id> -n judge-results -D eval/audit/work/run_originals
api/.venv/bin/python eval/audit/report.py import --results eval/audit/work/run_originals/judge-results.jsonl --input eval/audit/data/originals.jsonl --kind originals
api/.venv/bin/python eval/audit/grade.py build    # 채점관 묶음 (서브에이전트가 grade_batch_NN.out.jsonl을 씀)
api/.venv/bin/python eval/audit/grade.py accept
api/.venv/bin/python eval/audit/report.py render  # TABLES.md, runs/tuning/misses.jsonl
```

**`--ref` 확인 결과(2026-12-21).** 기능 브랜치에서 `gh workflow run eval.yml --ref <브랜치>`로 돌리면 그 브랜치의 워크플로 정의와 새 입력(`audit_input` 등)이 그대로 쓰였습니다(`Unexpected inputs` 오류 없음). 그래서 워크플로 변경을 main에 먼저 올리는 대안은 쓰지 않았습니다. `dry_run=true`에서는 기존 `Run eval` 단계가 건너뛰어지고 판정 호출이 0회입니다. 이후 유료 실행(originals 201회, variants 187회, 오류 0)은 같은 방식으로 돌렸습니다.
