> 🇰🇷 한국어: [README.md](README.md)

# system1_benchmark

## Current Scope

A Python tool that compares condition judgment, classification, and priority selection over Korean text and images, using the same data and scoring rules.

> **Current status:** Synthetic v1 data and model reference answers have been generated, but the full model comparison is not complete. After confirming the OpenAI connection, the evaluation was stopped by HTTP 429. The Jev evaluation and the Astra re-check of mismatches are not complete. Do not interpret the partial run as a finished performance ranking. The default setting is `network_enabled: false`.

**Generation and consistency validation are complete for the v1 data of 4,500 cases and 3,300 comparison units of reference answers.** Codex CLI was used to request `gpt-6.1-sol`; the CLI did not report the actual service snapshot ID. The frozen answers and the public integrity specification are in `source/references/sol_v1/`. Consistency validation is not the same as semantic correctness validation.

- Primary reference answers: **GPT-6.1 Sol** (`gpt-6.1-sol`)
- Secondary re-check: **GPT-6 Astra** (`gpt-6-astra`) — only for mismatched or unresolved targets
- This generation had 0 unresolved items, so Astra was not called. Re-checking mismatches after the actual model comparison has not been run yet.
- Evaluation connection points: OpenAI Decisions (`gpt-6-luna`), TypeSafe Jev (`jev-1.14.0`)
- Actual data: 3,600 Korean text cases + 900 synthetic images, totaling 4,500 cases. They are in `source/datasets/v1/cases.jsonl` and `images/`. When Score candidates are grouped, the comparison units total 3,300.
- Score: five candidates are compared as one group. If the first place matches, it passes. For differences at second place or below, only the position of the first difference is recorded.
- Human review is not required for all items. The result name is **reference model agreement rate**, not actual accuracy.
- **The HTTP API evaluation path is disabled by default (`network_enabled: false`).** Codex CLI answer generation is separate from this setting and consumes network access and usage on the logged-in account.
- The small artificial inputs and responses used in tests exist only inside the test code and are removed from a managed temporary folder after use. They are not a benchmark dataset.

For current settings and how to run the tool, follow this document and `source/benchmark.json`. Model IDs are request settings for this version and do not guarantee availability on every account.

## 1. Execution Environment

The verified environment is Windows with Python 3.14.9. The API tool and the Codex connection parts use only the standard library. Regenerating the synthetic images and running the generator tests require Pillow and the Windows Malgun Gothic font. The version used at generation time was Pillow 13.0.0. Font files are not distributed. Checking the already included data does not require image regeneration.

Run the commands below from the project root. Relative paths are based on the project root.

```text
python source/bench.py status
python source/bench.py --help
```

- `status`: displays the settings, target quantities, and Python path. It does not query API permissions, balance, or connectivity.
- `--help`: displays only the command list.

Using a virtual environment is optional. `.venv` is not included in Git, so create it first.

```powershell
python -m venv --without-pip source/.venv
.\source\.venv\Scripts\python.exe .\source\bench.py status
```

The `.venv` commands below assume you created this optional environment. If you did not create one, use `python` in place of the executable path. Generator tests run with a Python that has Pillow installed.

## 2. File Structure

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

The public scope covers code, tests, settings, specifications, and the frozen synthetic v1 data and normalized reference answers. API keys, company account diagnostics, personal paths, raw execution responses and logs, virtual environments, and local ZIP files are excluded. New execution results are excluded from Git by default.

## 3. Commands That Are Currently Safe to Use

### Status check — no network

```text
source/.venv/Scripts/python.exe source/bench.py status
```

Target quantities shown by the status command are distinguished from actual data quantities. Check actual quantities with the validate command below. `api_connectivity: not_tested` means the status command does not perform a connection check. It does not prove a past connection or the current account's API availability.

### Local tests — no actual API calls

```bash
mkdir -p source/verification/test-home/cache/scratch
HERMES_HOME="$PWD/source/verification/test-home" PYTHONPATH=source python -B -m unittest discover -s source/tests -v
```

The `HERMES_HOME` used by the tests only specifies a temporary file location. It does not require a Hermes installation or login. To include the generator tests, use a Python that has Pillow. In PowerShell, prepare the temporary folder as follows.

```powershell
$env:HERMES_HOME = Join-Path $PWD 'source/verification/test-home'
New-Item -ItemType Directory -Force (Join-Path $env:HERMES_HOME 'cache/scratch') | Out-Null
$env:PYTHONPATH = 'source'
python -B -m unittest discover -s source/tests -v
```

The tests verify request format, response parsing, storage, scoring, and reports using artificial test values and mock transmission. This command does not measure actual model accuracy, speed, or cost.

### Inspecting existing data files — no data generation

The v1 files below were actually generated. This command performs local validation only.

```text
source/.venv/Scripts/python.exe source/bench.py validate source/datasets/v1/cases.jsonl
```

Inspection items:

- Required fields, unique IDs, types, choices, score levels
- Korean body text, questions, explanations, and level criteria. Internal IDs, API key names, and the language inside images are checked separately.
- Whether the same source family crosses from development into test
- Candidate counts in Score groups and agreement on common criteria
- Local image paths, file types, sizes, and content fingerprints
- Whether answer fields such as `answer` or `reference` are mixed into model input

The command only counts actual quantities. It does not reject a pilot just because the total is not 4,500 cases.

### Completed Codex reference generation and recovery commands

The published v1 reference was generated through **Codex CLI's ChatGPT login**. This is distinct from HTTP reference generation that uses a Platform API key directly. The commands below do not lift the HTTP evaluation disabled setting, but they can execute actual Codex network calls.

```bash
# 새 기준 생성 예시: Codex CLI 설치·로그인이 필요하며 사용량이 발생합니다.
# 공개 고정 v1을 덮어쓰지 않고 새 경로를 사용합니다.
PYTHONPATH=source python -B -m decisionbench.codex_reference source/datasets/v1/cases.jsonl --out source/references/sol_new_version --concurrency 2
```

v1 was generated as 135 requests for actual reference answers. Up to 10 images or up to 80 text candidates were grouped by the same type, and Score candidate groups of 5 were not split. When creating a different reference, use a new version. The public files are `results.jsonl` and `manifest.public.json`. Raw call records and personal execution metadata are excluded. For an interrupted new run, you can recover it by specifying `--resume` with the same output path.

- `configured_model` is `gpt-6.1-sol`, the model in the actual CLI request. Because the CLI does not report the actual service model snapshot, `model` is honestly left as `unknown`. Snapshots are not fabricated or recorded.
- Code, raw data, and result files are kept outside the Codex working folder. Only the necessary body text, criteria, and attached images are passed to the actual model. The computed check values in `facts.jsonl` are not shown.
- When Sol leaves an item as `unresolved`, it can be re-checked in a separate Astra file. Mismatch re-checks after evaluation are also kept as separate results and do not modify the fixed Sol reference.
- The data is **synthetic v1**, reusing 25 business contexts and 5 rule and phrasing families. It is not 4,500 independent practical documents. The images are also charts, tables, and schematics, not photos. Detailed limits are in the data `manifest.json`.
- Separate QA source data and model answers are different things. A model answer does not become a human-verified correct answer.

## 4. HTTP API Operation Commands — Disabled by Default

With default settings, the three command types below are blocked before any data file or API key is read. Actual calls require API usage permission, usage limits, and explicit network activation.

### 4.1 Writing Sol reference answers

```text
source/.venv/Scripts/python.exe source/bench.py reference source/datasets/v1/cases.jsonl --out source/runs/sol_reference_new_version
```

- By default, processes the entire development and test sets.
- The v1 reference answers have already been generated, so there is no need to write them again. This HTTP command is an example for creating a different reference version separately.
- Only the input and the Korean judgment criteria are passed. Answer fields are not allowed in the input data.
- Stores Sol's structured answers/rankings and short rationales.
- Does not overwrite a reference answer file at an existing path.

### 4.2 Running evaluation targets

```text
source/.venv/Scripts/python.exe source/bench.py evaluate source/datasets/v1/cases.jsonl --provider openai --out source/runs/openai_v1
source/.venv/Scripts/python.exe source/bench.py evaluate source/datasets/v1/cases.jsonl --provider jev --out source/runs/jev_v1
```

The default split is `test`. Specify `--split dev` or `--split all` when needed. All candidates belonging to one Score group are passed together, with the shared evidence and per-candidate questions in the same request. Different groups are not arbitrarily merged into the same context.

### 4.3 Re-checking only mismatches with Astra

```text
source/.venv/Scripts/python.exe source/bench.py recheck source/datasets/v1/cases.jsonl --reference source/references/sol_v1/results.jsonl --evaluations source/runs/openai_v1/results.jsonl source/runs/jev_v1/results.jsonl --out source/runs/astra_recheck_v1
```

- Mismatches from multiple evaluation targets are merged and de-duplicated by comparison unit ID.
- Passing cases where only lower ranks differ are not re-checked.
- Targets are first-place mismatches, first-place ambiguous ties, and unresolved or erroneous references.
- Astra also sees only the original input and evaluation criteria. It is not shown the Sol, Decision, or Jev answers to follow.
- If there is only agreement and nothing to re-check, the command exits without making calls or creating a result folder.
- The Sol reference is not modified. Astra results are a separate file.

### Activation and secrets

If you choose actual calls, change `source/benchmark.json` in `network_enabled` to `true`, and provide the required environment variables as secret settings in that terminal session. A successful connection does not guarantee sufficient usage limits.

- OpenAI: `OPENAI_API_KEY`
- TypeSafe: `TYPESAFE_API_KEY`

Do not put keys in chat, settings JSON, Git, or reports. No automatic `.env` loading feature has been built. This tool does not accept arbitrary API addresses. It uses only the fixed official API addresses and is configured to refuse redirects that would forward the authentication header to another host.

## 5. Offline Comparison and Reports from Stored Results

Use this command after actual response files have been prepared. **This command itself does not call any model.**

```text
source/.venv/Scripts/python.exe source/bench.py report source/datasets/v1/cases.jsonl --reference source/references/sol_v1/results.jsonl --evaluation source/runs/openai_v1/results.jsonl --out 보고서_OpenAI_v1
```

`--secondary` is optional. An existing report folder is not overwritten. If the output location is omitted, the final report folder is created in the project root and the raw execution results are created in `source/runs`.

Report files:

- `report.html`: summary and mismatch details, to be opened in a local browser
- `summary.json`: aggregates by type and input, plus the execution specification
- `comparison.jsonl`: unmodified comparison and evidence records
- `comparison.csv`: full comparison list
- `review.csv`: list of mismatches and unresolved items only, including the `human_decision` and `human_notes` columns

Values a person writes in the review CSV do not automatically change the reference answers. To apply changes, create a separate reference version and re-score all models' stored responses against that same reference.

The CSV escapes leading formula characters, and the HTML escapes input content. Raw model text is never inserted into HTML or scripts as executable content.

## 6. Scoring Rules

### Condition judgment and classification

A response passes if it matches the Sol reference answer. Condition-judgment probabilities are converted to true/false using a fixed threshold (default 0.5). Unresolved references, API errors, and missing responses are marked separately.

### Score

- Scores are written so that higher values take priority within the same rubric.
- After candidates are sorted by score, a group passes if the first place matches.
- Differences at second place or below are recorded through `first_difference` and the full ranking, and the group still passes.
- If the highest-scoring candidate is within the joint-first set the reference allows, it passes as an allowed joint first.
- If the reference has a single first place but another evaluated candidate ties at the top score, it is marked `top_tie`. An arbitrary first place is not created by ID order.
- The 1,500 Score candidates form 300 groups of 5, not 1,500 independent ranking problems.

The scorecard shows both the agreement rate against all reference-confirmed items and the agreement rate against valid responses. This distinction prevents the figure from being inflated by excluding failures. Metrics from entirely different tasks are not combined into a comprehensive intelligence score.

## 7. Execution Records and Limits

HTTP API runs leave `run.json`, `results.jsonl`, and `results.sqlite3` in a new folder. Codex reference generation uses JSONL and per-group JSON files and does not create SQLite. Records keep the settings and input fingerprints, the requested model ID, and the usage fields and status from the raw response. If the same input or image changes, comparison with earlier references or results is rejected.

- Default concurrency is 1 and default attempts is 1. The tool does not automatically make large numbers of parallel calls.
- When shared authentication, access, or usage errors HTTP 401/403/429 occur, submission of new jobs stops and completed results are preserved. Long `Retry-After` values are not shortened to retry early. Blocked runs are distinguished by CLI exit code 2.
- Failure records contain no raw server error bodies or secret strings. Instead they record the error type, HTTP status, and the file, function, and line where it occurred.
- `phase: complete` means all units have finished processing. It does not mean all API calls succeeded. You must check the success, unresolved, and error counts.
- Raw usage data is stored, but there is no automatic billing reconciliation feature. Actual charges for caching, images, and failed calls must be checked against official usage data and account billing.
- Codex reference generation is complete, but the full model comparison is not. Semantic accuracy, full human review, dollar cost, and actual service snapshots have not been verified.
- The tool does not use Jev's experimental image features, and it does not automatically resize images to match image size limits. The originals are not changed. Preparing images within the limits is in scope for later data work.

## 8. Next Steps

After API usage is secured, each model can be evaluated against the same frozen v1 reference, and the mismatch Astra re-check and comparison report can be completed. Publishing the repository or passing local tests does not imply additional model calls, billing, or completion of the full benchmark.
