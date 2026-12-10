> 🇺🇸 English: [README.en.md](README.en.md)

# system1_benchmark

## 현재 완료 범위

한국어 텍스트·이미지의 조건 판단, 분류, 우선순위 선택을 동일한 데이터와 채점 규약으로 비교하는 Python 도구입니다.

> **현재 상태:** 합성 v1 데이터와 모델 기준 답안은 생성됐지만 전체 모델 비교는 완료되지 않았습니다. OpenAI 연결 확인 후 본 평가는 HTTP 429로 중지됐으며, Jev 평가와 불일치 Astra 재확인은 미완료입니다. 부분 실행을 완성된 성능 순위로 해석하지 마세요. 기본 설정은 `network_enabled: false`입니다.

**v1 데이터 4,500건과 기준 답안 3,300개 비교 단위의 생성·정합성 검증을 완료**했습니다. Codex CLI로 `gpt-6.1-sol`을 요청했으며, 실제 서비스 스냅샷 ID는 CLI가 보고하지 않았습니다. 고정 답안과 공개 무결성 명세는 `source/references/sol_v1/`에 있습니다. 정합성 검증은 의미 정답 검증과 다릅니다.

- 기준 답안 1차: **GPT-6.1 Sol** (`gpt-6.1-sol`)
- 2차 재확인: **GPT-6 Astra** (`gpt-6-astra`) — 불일치/기준 미확정 대상만
- 이번 생성은 미확정 0건으로 Astra를 호출하지 않았습니다. 실제 모델 비교 이후의 불일치 재확인은 아직 실행하지 않았습니다.
- 평가 연결부: OpenAI Decisions (`gpt-6-luna`), TypeSafe Jev (`jev-1.14.0`)
- 실제 데이터: 한국어 텍스트 3,600건 + 합성 이미지 900건, 합계 4,500건. `source/datasets/v1/cases.jsonl`과 `images/`에 있습니다. Score 후보를 묶으면 비교 단위는 3,300개입니다.
- Score: 후보 5개를 한 묶음으로 비교. 1위 일치면 통과, 2위 이하 차이는 첫 차이 위치만 기록.
- 사람 검수는 전량 필수 조건이 아닙니다. 결과 이름은 실제 정확도가 아닌 **기준 모델 일치율**입니다.
- **HTTP API 평가 경로는 기본 비활성(`network_enabled: false`)**입니다. Codex CLI 답안 생성은 이 설정과 별개로 네트워크와 로그인 계정의 사용량을 소비합니다.
- 테스트의 작은 인공 입력/응답은 시험 코드 안에만 있으며 관리형 임시 폴더에서 사용 후 제거됩니다. 벤치마크 데이터셋이 아닙니다.

현재 설정과 실행법은 이 문서 및 `source/benchmark.json`을 따릅니다. 모델 ID는 이 버전의 요청 설정이며 모든 계정에서의 제공 여부를 보장하지 않습니다.

## 1. 실행 환경

검증 환경은 Windows, Python 3.14.9입니다. API 도구·Codex 연결부는 표준 라이브러리만 사용합니다. 합성 이미지 재생성과 생성기 테스트에는 Pillow와 Windows 맑은 고딕이 필요하며, 생성 당시 버전은 Pillow 13.0.0입니다. 글꼴 파일은 배포하지 않습니다. 이미 포함된 데이터 검사에는 이미지 재생성이 필요하지 않습니다.

프로젝트 루트에서 아래 명령을 실행합니다. 상대 경로는 프로젝트 루트를 기준으로 합니다.

```text
python source/bench.py status
python source/bench.py --help
```

- `status`: 설정·목표 수량·Python 경로를 표시합니다. API 권한/잔액/접속을 조회하지 않습니다.
- `--help`: 명령 목록만 표시합니다.

가상환경을 선택적으로 사용할 수 있습니다. `.venv`는 Git에 포함하지 않으므로 먼저 생성합니다.

```powershell
python -m venv --without-pip source/.venv
.\source\.venv\Scripts\python.exe .\source\bench.py status
```

이하 `.venv` 명령은 이 선택적 환경을 만든 경우의 표기입니다. 환경을 만들지 않았다면 해당 실행 파일 경로 대신 `python`을 사용합니다. 생성기 테스트는 Pillow가 설치된 Python으로 실행합니다.

## 2. 파일 구조

```text
프로젝트 루트/
  README.md                         현재 사용 안내
  데이터_규격.md                     데이터·결과 파일 계약
  .gitignore
  source/
    benchmark.json                   Sol 우선/Astra 후속 및 API 비활성 설정
    bench.py                         명령행 진입점
    decisionbench/
      core.py                        데이터 검증·가족 분리 검사·동점/순위·일치율
      providers.py                   공식 API 요청·응답 변환 및 제한된 HTTPS 전송
      runner.py                      동시성·시도 기록·JSONL/SQLite 저장
      reporting.py                   정적 HTML·CSV·불일치 검토 목록
      cli.py                         명령 연결 및 API 비활성 보호
      generate.py                    한국어 합성 자료·이미지와 별도 QA 원자료 생성
      codex_reference.py             기존 Codex 로그인으로 실제 모델 기준 답안 생성·재개
    tests/                           인공 입력을 쓰는 로컬 자동 테스트
    datasets/v1/                     cases.jsonl, 이미지 900장, manifest.json, 별도 facts.jsonl
    references/sol_v1/                고정 정규화 답안·manifest.public.json
    .venv/                           로컬 전용 Python 환경, Git 제외
```

공개 범위는 코드·테스트·설정·규격과 고정 합성 v1 데이터·정규화 기준 답안입니다. API 키, 회사 계정 진단, 개인 경로, 원시 실행 응답·로그, 가상환경과 로컬 ZIP은 제외합니다. 새 실행 결과는 기본적으로 Git에서 제외됩니다.

## 3. 현재 안전하게 사용할 수 있는 명령

### 상태 확인 — 네트워크 없음

```text
source/.venv/Scripts/python.exe source/bench.py status
```

상태 명령의 목표 수량과 실제 데이터 수량은 구분합니다. 실제 수량은 아래 validate 명령으로 확인합니다. `api_connectivity: not_tested`는 상태 명령이 접속 검사를 하지 않는다는 뜻이며, 과거 연결 확인이나 현재 계정의 API 가용성을 증명하지 않습니다.

### 로컬 테스트 — 실제 API 호출 없음

```bash
mkdir -p source/verification/test-home/cache/scratch
HERMES_HOME="$PWD/source/verification/test-home" PYTHONPATH=source python -B -m unittest discover -s source/tests -v
```

테스트가 사용하는 `HERMES_HOME`은 임시 파일 위치 지정일 뿐 Hermes 설치·로그인을 요구하지 않습니다. 생성기 테스트까지 포함하려면 Pillow가 있는 Python을 사용합니다. PowerShell에서는 다음과 같이 임시 폴더를 준비합니다.

```powershell
$env:HERMES_HOME = Join-Path $PWD 'source/verification/test-home'
New-Item -ItemType Directory -Force (Join-Path $env:HERMES_HOME 'cache/scratch') | Out-Null
$env:PYTHONPATH = 'source'
python -B -m unittest discover -s source/tests -v
```

테스트는 인공 시험값·모의 전송으로 요청 형식, 응답 파싱, 저장, 채점, 보고서를 확인합니다. 실제 모델 정확도·속도·비용을 측정하는 명령이 아닙니다.

### 기존 데이터 파일 검사 — 데이터 생성 없음

아래 v1 파일은 실제로 생성됐습니다. 이 명령은 로컬 검증만 수행합니다.

```text
source/.venv/Scripts/python.exe source/bench.py validate source/datasets/v1/cases.jsonl
```

검사 항목:

- 필수 필드·고유 ID·유형·선택지·점수 수준
- 한국어 본문·질문·설명·수준 기준. 내부 ID/API 키 이름과 이미지 속 언어는 별도.
- 같은 원본 가족이 개발/테스트를 넘지 않는지
- Score 묶음의 후보 수와 공통 기준 일치
- 로컬 이미지 경로·파일 종류·크기·내용 지문
- 모델 입력에 `answer`/`reference` 같은 정답 필드가 섞이지 않는지

실제 수량을 집계할 뿐, 파일럿을 4,500건이 아니라는 이유로 거부하지 않습니다.

### 완료된 Codex 기준 답안 생성과 복구 명령

공개된 v1 기준은 **Codex CLI의 ChatGPT 로그인**을 통해 생성했습니다. Platform API 키를 직접 사용한 HTTP 기준 생성과 구분합니다. 아래 명령은 HTTP 평가 비활성 설정을 해제하지 않지만 실제 Codex 네트워크 호출을 실행할 수 있습니다.

```bash
# 새 기준 생성 예시: Codex CLI 설치·로그인이 필요하며 사용량이 발생합니다.
# 공개 고정 v1을 덮어쓰지 않고 새 경로를 사용합니다.
PYTHONPATH=source python -B -m decisionbench.codex_reference source/datasets/v1/cases.jsonl --out source/references/sol_new_version --concurrency 2
```

v1은 실제 기준 답안용 요청 135묶음으로 생성했습니다. 이미지 최대 10장 또는 텍스트 후보 최대 80건을 같은 유형끼리 묶었으며 Score 후보 5개는 분리하지 않았습니다. 다른 기준을 만들 때는 새 버전을 사용하세요. 공개 파일은 `results.jsonl`과 `manifest.public.json`이며 원시 호출 기록과 개인 실행 메타데이터는 제외했습니다. 중단된 새 실행은 같은 출력 경로에 `--resume`을 지정해 복구할 수 있습니다.

- `configured_model`은 실제 CLI 요청의 `gpt-6.1-sol`입니다. CLI가 실제 서비스 모델 스냅샷을 보고하지 않아 `model`은 정직하게 `unknown`으로 남깁니다. 임의로 스냅샷을 만들어 기록하지 않습니다.
- 코드·원자료·결과 파일은 Codex 작업 폴더 밖에 두고, 실제 모델에는 필요한 본문·기준·첨부 이미지만 전달합니다. `facts.jsonl`의 계산 점검값은 보지 않습니다.
- Sol이 `unresolved`로 남긴 경우는 별도 Astra 파일로 재확인할 수 있습니다. 평가 이후 불일치 재확인도 별도 결과로 남기며 고정 Sol 기준을 수정하지 않습니다.
- 데이터는 25개 업무 맥락과 5개 규칙·문구 계열을 재사용한 **합성 v1**입니다. 4,500개의 독립 실무 자료가 아닙니다. 이미지도 도표·표·모식도이며 사진이 아닙니다. 세부 한계는 데이터 `manifest.json`에 있습니다.
- 별도 QA 원자료와 모델 답안은 다릅니다. 모델 답안이 사람 검증 정답이 되지는 않습니다.

## 4. HTTP API 작업 명령 — 기본 비활성

기본 설정에서는 아래 세 종류가 데이터 파일이나 API 키를 읽기 전에 차단됩니다. 실제 호출에는 API 이용 권한·사용량 한도와 명시적인 네트워크 활성화가 필요합니다.

### 4.1 Sol 기준 답안 작성

```text
source/.venv/Scripts/python.exe source/bench.py reference source/datasets/v1/cases.jsonl --out source/runs/sol_reference_new_version
```

- 기본적으로 개발·테스트 전체를 처리합니다.
- 기존 v1 기준 답안은 이미 생성됐으므로 다시 작성할 필요가 없습니다. 이 HTTP 명령은 다른 기준 버전을 별도로 만들 때의 예시입니다.
- 입력과 한국어 판단 기준만 전달합니다. 정답 필드는 입력 데이터에 허용하지 않습니다.
- Sol의 구조화된 답/순위와 짧은 근거를 저장합니다.
- 기준 답안 파일을 기존 경로에 덮어쓰지 않습니다.

### 4.2 평가 대상 실행

```text
source/.venv/Scripts/python.exe source/bench.py evaluate source/datasets/v1/cases.jsonl --provider openai --out source/runs/openai_v1
source/.venv/Scripts/python.exe source/bench.py evaluate source/datasets/v1/cases.jsonl --provider jev --out source/runs/jev_v1
```

기본 분리는 `test`입니다. 필요한 경우 `--split dev` 또는 `--split all`을 명시합니다. 하나의 Score 묶음에 속한 모든 후보는 같은 요청의 공유 증거와 후보별 질문으로 전달합니다. 다른 묶음을 임의로 같은 문맥에 합치지 않습니다.

### 4.3 불일치만 Astra 재확인

```text
source/.venv/Scripts/python.exe source/bench.py recheck source/datasets/v1/cases.jsonl --reference source/references/sol_v1/results.jsonl --evaluations source/runs/openai_v1/results.jsonl source/runs/jev_v1/results.jsonl --out source/runs/astra_recheck_v1
```

- 여러 평가 대상의 불일치를 합치고 비교 단위 ID로 중복 제거합니다.
- 하위 순위만 다른 통과 사례는 재확인하지 않습니다.
- 1위 불일치·1위 모호 동점·기준 미확정/오류를 대상으로 합니다.
- Astra도 원래 입력과 평가 기준만 봅니다. Sol/Decision/Jev의 답을 제시해 따라가게 하지 않습니다.
- 일치만 있고 재확인할 것이 없으면 호출·결과 폴더 생성 없이 종료합니다.
- Sol 기준은 수정하지 않으며 Astra 결과는 별도 파일입니다.

### 활성화와 비밀정보

실제 호출을 선택한 경우 `source/benchmark.json`의 `network_enabled`를 `true`로 변경하고, 필요한 환경변수를 해당 터미널 세션의 비밀 설정으로 제공합니다. 연결 성공이 충분한 사용량 한도를 보장하지 않습니다.

- OpenAI: `OPENAI_API_KEY`
- TypeSafe: `TYPESAFE_API_KEY`

키를 채팅·설정 JSON·Git·보고서에 넣지 마세요. `.env` 자동 로딩 기능은 만들지 않았습니다. 이 도구는 임의 API 주소를 받지 않고 정해진 공식 API 주소만 사용하며, 인증 헤더가 다른 호스트로 전달되는 리다이렉트를 허용하지 않도록 구성합니다.

## 5. 저장된 결과의 오프라인 비교·보고서

실제 응답 파일이 준비된 이후 사용할 명령입니다. **이 명령 자체는 모델을 호출하지 않습니다.**

```text
source/.venv/Scripts/python.exe source/bench.py report source/datasets/v1/cases.jsonl --reference source/references/sol_v1/results.jsonl --evaluation source/runs/openai_v1/results.jsonl --out 보고서_OpenAI_v1
```

`--secondary`는 선택입니다. 기존 보고서 폴더를 덮어쓰지 않습니다. 출력 위치를 생략하면 최종 보고서 폴더는 프로젝트 루트에, 원시 실행 결과는 `source/runs`에 생성됩니다.

보고서 파일:

- `report.html`: 로컬 브라우저로 열어 보는 요약·불일치 상세
- `summary.json`: 유형/입력별 집계와 실행 명세
- `comparison.jsonl`: 변형하지 않은 비교·근거 기록
- `comparison.csv`: 전체 비교 목록
- `review.csv`: 불일치·미확정만 모은 검토 목록, `human_decision`/`human_notes` 열 포함

검토 CSV에서 사람이 적은 값으로 기준 답안을 자동 변경하지 않습니다. 변경을 반영하려면 별도 기준 버전을 만들고 모든 모델의 저장 응답을 같은 기준으로 다시 채점합니다.

CSV는 수식 시작 문자를 이스케이프하고 HTML은 입력 내용을 이스케이프합니다. 모델 원문을 실행 가능한 HTML/스크립트로 삽입하지 않습니다.

## 6. 채점 규칙

### 조건 판단·분류

Sol 기준 답과 같으면 통과합니다. 조건 판단 확률은 고정 임계값(기본 0.5)으로 참/거짓으로 변환합니다. 기준 미확정, API 오류, 응답 누락을 별도 표시합니다.

### Score

- 점수는 같은 루브릭 안에서 높을수록 우선하도록 작성합니다.
- 후보별 점수를 정렬했을 때 1위가 같으면 합격입니다.
- 2위 이하 차이는 `first_difference`와 전체 순위로 기록하고 합격을 유지합니다.
- 기준이 허용한 공동 1위 집합 안의 최고점 후보는 공동 1위 허용 통과입니다.
- 기준이 단독 1위인데 평가 대상이 다른 후보까지 최고점 동점이면 `top_tie`로 표시합니다. ID 순으로 임의의 1위를 만들지 않습니다.
- Score 후보 1,500건은 5개씩 300묶음이며 독립 순위 문제 1,500개가 아닙니다.

성적표는 기준 확정 전체 대비 일치율과 유효 응답 대비 일치율을 둘 다 표시합니다. 실패를 제외해 수치가 부풀려지는 것을 막기 위한 구분입니다. 전혀 다른 과제의 지표를 종합 지능 점수로 합산하지 않습니다.

## 7. 실행 기록과 제한

HTTP API 실행은 새 폴더에 `run.json`, `results.jsonl`, `results.sqlite3`를 남깁니다. Codex 기준 생성은 JSONL과 묶음별 JSON 파일을 사용하며 SQLite를 만들지 않습니다. 설정·입력 지문, 요청 모델 ID, 원본 응답의 사용량 필드와 상태를 보관합니다. 같은 입력·이미지가 바뀌면 예전 기준/결과와의 비교를 거부합니다.

- 동시성 기본 1, 시도 횟수 기본 1입니다. 자동으로 대량 병렬 호출하지 않습니다.
- 공유 인증·접근·사용량 오류 HTTP 401/403/429가 발생하면 새 작업 제출을 중지하고 완료 결과를 보존합니다. 긴 `Retry-After`를 짧게 잘라 조기 재시도하지 않습니다. 차단된 실행은 CLI 종료 코드 2로 구분합니다.
- 실패 기록에는 원시 서버 오류 본문/비밀 문자열 대신 오류 종류·HTTP 상태·발생 파일/함수/행을 남깁니다.
- `phase: complete`는 모든 단위의 처리가 끝났다는 뜻이지 모든 API 호출이 성공했다는 뜻이 아닙니다. 성공·미확정·오류 수를 확인해야 합니다.
- 사용량 원본은 저장하지만 자동 청구액 정산 기능은 없습니다. 캐시·이미지·실패 호출의 실제 과금은 공식 사용량/계정 청구와 대조해야 합니다.
- Codex 기준 생성은 완료됐지만 전체 모델 비교는 미완료입니다. 의미 정확성·전량 사람 검수·달러 비용·실제 서비스 스냅샷은 확인하지 않았습니다.
- Jev의 실험적 이미지 기능이나 이미지 크기 제한에 맞춘 자동 리사이즈는 하지 않습니다. 원본은 변경하지 않으며, 제한에 맞는 이미지 준비는 후속 데이터 작업 범위입니다.

## 8. 다음 작업

API 사용량을 확보한 뒤 동일한 고정 v1 기준으로 각 모델을 평가하고, 불일치 Astra 재확인과 비교 보고서를 완성할 수 있습니다. 저장소 공개나 로컬 테스트 통과가 추가 모델 호출·과금·전체 벤치마크 완료를 뜻하지 않습니다.
