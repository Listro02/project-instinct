# A·B 수행/C 실행 명세 인계 결과 보고 (2026-11-26)

## 1. 요약

- **작업 날짜/시간대·담당 하네스**: 2026-11-26 11:04~11:48 KST (`+09:00`), Antigravity 에이전트 하네스 (동일 로컬 Windows 11 workspace·주 `.venv` 실행)
- **상태**: **완료** (A·B 완료 및 자료 동결, C 본학습 실행 명세 작성 완료)
- **A 결과**: 동일 실험 환경·해시·103완료/67잔여 사전 검사 통과. 원본 `plan.json`·`scripts/collect_bc_formal.py`와 `instinct/`·`config/`를 보존한 채 협력적 중단/재개 래퍼 `scripts/collect_bc_formal_safe.py`를 추가하고 가짜 실행기/시계 단위 검사 7건(`tests/test_bc_formal_safe_stop.py`) 통과.
- **B 결과**: 잔여 학습 43전 + 개발 검증 24전 = **67전**을 기존 순서·팀·원본 교사·엔진·시드로 추가 수집(실패 0, 재시도 0, 거절 0). 전체 170고유 조건(학습 140/개발 30) 감사 후 `work/learning-runs/bc-formal-20261125/{train,development}` 분할 저장 자료 및 `dataset-selection.json` 동결(`status=frozen`).
- **C 명세 경로**: `docs/bc-rl-main-execution-spec.md`
- **본학습·모델 초기화/갱신·최종108전 실행 여부**: **실행하지 않음** (`main_training_started=false`, `final_108_started=false`)
- **원고 접근/수정 여부**: **열거나 수정하지 않음** (`manuscript_accessed_or_modified=false`)

---

## 2. 인계 상태와 종료 상태

| 항목 | 인계 기준 | 사전 실제 확인 | 종료 상태 |
|---|---:|---|---|
| 학습 조건 | 97/140 | 97/140 (일치) | **140/140** (재사용 2 + 신규 138) |
| 개발 조건 | 6/30 | 6/30 (일치) | **30/30** (재사용 2 + 신규 28) |
| 남은 신규 조건 | 43+24=67 | 43+24=67 (순서 일치) | **0** (170/170 완료) |
| 재사용 조건 | 4 | 4 (원본 해시 일치) | **4** (원본 불변) |
| 누적 수집/검토 초 | 1173.0933264999185 | 1173.0933264999185 (일치) | **3129.061326499912** / 7200초 |
| pending/lock/서버 | pending=None, lock 없음; 서버 재확인 | pending=None, lock 없음, 포트 8000 닫힘 | pending=None, lock 없음, 포트 8000 닫힘 |
| 자료 export | 미시작 | 미시작 (`exports={}`, dataset 루트 없음) | **`frozen`** (`train` 7,922행, `development` 1,604행) |

- **baseline과 차이가 있었다면 증거와 처리**: 사전 확인에서 `docs/validation/2026-11-26-handoff-baseline.json`과 100% 일치했으며 차이 없음.
- **완료 조건을 재실행하지 않았음을 확인한 방법/한계**: 재개 전 `state.json`을 `work/research-runs/bc-formal-v2-20261125/handoff-backup-20261126/state.json`에 보존하고, 종료 후 사후 감사(`post-freeze-audit-20261126.json`)에서 기존 103조건의 `directory`·`origin`·`rows`·`evidence_sha256`·`summary_sha256`가 바이트 단위 완전 일치(`old_103_unchanged=true`)하고, 이번 실행 `run_id=bc-safe-20261126-111145-6f8a7080`의 `accepted` 이벤트 67건이 `baseline['remaining_order']`와 정확히 일치(`new_67_order_matches_baseline=true`)함을 확인했다.
- **실행 중단 시 정확한 현재 조건/단계와 재개 명령**: N/A (중단 없이 B 동결까지 정상 완료).

---

## 3. 환경과 버전

- **workspace·Python 실행 파일·Python/Torch/poke-env/Node·CPU/스레드/정밀도**:
  - Workspace: `프로젝트 루트`
  - Python: `.venv\Scripts\python.exe` (`3.12.11`), PyTorch `2.14.1+xpu`, `poke-env 0.16.1`, Node `v24.15.0`, `uv 0.8.9`
  - OS/CPU: Windows 11 (`Windows-11-10.0.26300-SP0`), 8 논리 CPU, 실행 프로필 `cpu`/`float32`/`cpu_threads=2` (수집은 원본 규칙 교사 대전이며 모델 학습 미실행)
- **하네스 변경과 실험 환경 변경을 구분한 결과**: 에이전트 하네스만 교체되었으며, workspace·`.venv`·의존성 잠금·고정 Showdown 엔진·팀·연구 설정은 기존과 완전히 동일하다. (`.git` 디렉터리 소유자 차이로 `git` 호출 시 `instinct/research.py`가 사용하는 `-c safe.directory=...` 옵션 사용.)
- **Git commit/dirty 및 변경 전후 소스 해시 manifest 경로**:
  - `git_head`: `null` (기존과 동일, 미커밋 작업 트리)
  - 사후 감사·해시 manifest: `work/research-runs/bc-formal-v2-20261125/post-freeze-audit-20261126.json`, `work/research-runs/bc-formal-v2-20261125/safe-controller-revision.json`
- **엔진 revision·연구 run/method·입력/validator fingerprint**:
  - Showdown revision: `c0845f33d381402dfcb18ce324c20a94f18af075` (`gen4ou`, 일치)
  - 연구 설정: `config/research/run-v7.json`, `config/research/method-v7.json` (불변)
  - `input_fingerprint`: `539bd1b3499afa980a10e2d53ee97b1c6817602d2cb2c1efa43c6c2d935c2da6`
  - `validator_identity`: `dcd9a664f397608ca2010e53062804759994634bda56db0ad3c3822438b45d9b`
  - `semantic_identity`: `5502ae315430e3fca3eb5f161716ee347d7a136206dd1379b530f610ccd521d5`
- **plan 내부 해시·plan 파일 SHA·state SHA**:
  - `plan.json` logical SHA256: `10c6a95b2e572f6ebba01bbb1b4397ec3d8760ec4e6b93e5c53d6e46643da06e` (불변)
  - `plan.json` 파일 SHA256: `a3c72d22dec33c6682b15e5aaf6234288243a604fd5a1851b89c30575b5af9b9` (불변)
  - `state.json` 사전 SHA256: `2bd1186c29f025b06f7ecaae89ebb748711c567b6186227032283c882d44d075` (`handoff-backup-20261126/state.json` 보존)
  - `state.json` 종료 SHA256: `b26524868ab7d822fa4fde6fc04ccea27f957aa3dfd574b6fd337f3600a7fd28`
- **중단 처리 변경 전후 스크립트 SHA·부모 개정 참조**:
  - 원본 `scripts/collect_bc_formal.py` SHA256: `00367b35f00987d6fbab95a515488e34258900c88b2e72114d05734198fc8ee2` (**변경 없음**, `plan['script_sha256']`와 일치)
  - 신규 래퍼 `scripts/collect_bc_formal_safe.py` SHA256: `8410319fdc37232f48bdedc09f9ed315de579adfac55fbff9f7a5b948848295c`
  - 부모 개정 참조 기록: `work/research-runs/bc-formal-v2-20261125/safe-controller-revision.json` (SHA256: `8c99ca2046ce78c6772d8752b96c60f8f6e6a77c113016af5caba9f92e8ad103`)
- **의존성/driver/연구 설정 변경 여부**: 변경 없음 (`instinct/`·`config/` 전체 SHA256 불변, `pyproject.toml`·`uv.lock`·`.venv`·Showdown 소스 불변).

---

## 4. A 검증/개정 이력

| 변경 파일/기능 | 변경 이유 | 연구 의미 보존 근거 | 검증 명령/결과 | 원본/새 해시 |
|---|---|---|---|---|
| `scripts/collect_bc_formal_safe.py` (신규) | 원본 `collect_bc_formal.py`에 없던 지속성 있는 협력적 중단/재개 기능 보완 | 원본 `plan.json`·`collect_bc_formal.py`·`instinct/`·`config/` 불변, 기존 순서·시드·팀·예산·shard 형식·해시 검증 동일 유지 | `python -m unittest tests/test_bc_formal_safe_stop.py -v` 7/7 통과, `status` 읽기 전용 확인 | 신규 `8410319f...48295c` (원본 `collect_bc_formal.py` `00367b35...fc8ee2` 불변) |
| `tests/test_bc_formal_safe_stop.py` (신규) | A 안전 중단/재개 경계의 모의 검증 (실제 대전·모델 갱신 없음) | 임시 디렉터리 + 가짜 시계/실행기/export만 사용 | 7건 모두 통과 (`Ran 7 tests ... OK`) | 신규 `72ae62d6...ab56ec97` |

- **중단 신호→현재 대전·감사·저장 완료→다음 작업 차단**: 모의 검사 `test_1`, `test_2`, `test_3`으로 확인. 진행 중 대전은 원래 600초 마감 내에서 마치고 감사·저장까지 완료한 뒤 다음 대전을 차단한다.
- **준비/저장 경계 중단과 재개, 완료 중복 방지**: 모의 검사 `test_5`, `test_6`으로 확인. export 전·쓰기 중 중단 시 `.pending` 디렉터리를 안전하게 닫아 보존하고 `frozen`으로 표시하지 않으며, 재개 시 완료된 조건을 재실행하지 않고 새 `.pending`에서 원자적 publication을 완료한다.
- **누적 시간 유지, 예산 만료/오류/불명확한 의도 처리**: 모의 검사 `test_4`, `test_6`, `test_7`로 확인. 재시도 직전 중단 요청 시 `can_retry` 가드가 2차 시도를 차단하고 `pending`을 지우지 않은 채 `paused_with_unresolved_pending`으로 보존한다. 누적 시간은 단조 증가하며 7200초 만료 시 새 대전을 차단한다.
- **실제 검사와 모의 검사 구분**: 안전 중단 경로는 7개 모의 단위 검사로 검증했으며, 실제 B 실행 중에는 사용자 중단 요청이 발생하지 않아 실전 중단 분기는 미발생이다(실제 B 실행 자체는 `collect_bc_formal_safe.py resume`으로 67전 완료 및 동결까지 검증됨).

### 안전 중단 지원/발생 기록

- **기능 상태**: **구현·모의 검증** (실제 B 실행 중 중단 요청 미발생)
- **실제 중단 요청 경로/명령·실행 ID 연결 방식**:
  - 요청 파일: `work/research-runs/bc-formal-v2-20261125/stop-request.json` (이력 로그: `stop-request-history.jsonl`, 현재 실행 메타: `active-run.json`)
  - 중단 요청 명령: `uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/collect_bc_formal_safe.py request-stop --reason "user_requested_safe_stop"` (실행 중 `active-run.json`의 `run_id` 자동 연결, `--run-id` 지정 가능)
  - 상태 확인 명령: `uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/collect_bc_formal_safe.py status`
- **사용자가 요청할 문구와 현재 요청 접수/처리 확인 방법**: 인계 문서 5.1절의 안전 중단 요청 문구 전달 시 에이전트가 위 `request-stop`을 실행하고 `stop-request.json`의 `status`가 `pending` → `acknowledged`로 전이되고 `pause.json`이 생성되었는지 확인한다.
- **대전/감사/저장 중·대전 사이·재시도 전·export 중 요청 및 중복 요청의 모의 검사 결과**: `tests/test_bc_formal_safe_stop.py` 7건 전체 통과 (`test_1`~`test_7`). 중복 요청은 기존 `request_id`에 `duplicate_requests`로 누적되며 `stop-request-history.jsonl`에 기록된다.
- **요청 시각 → 마지막 안전 경계 → 저장 완료 → 프로세스 종료 확인 시각(시간대 포함)**: N/A (실제 B 실행 중 사용자 중단 요청 미발생).
- **마지막 완료 조건/시도·미해결 pending·새 작업 차단 확인**: N/A (정상 완주, 종료 시 170/170 완료, `pending=None`).
- **저장한 state/plan·중단 기록 경로/해시 및 다시 읽기 검사**: 모의 검사에서 `state_reread_verified=True` 확인; 실제 종료 상태도 사후 감사로 재검증 완료.
- **누적 시간/완료 목록 보존과 변환 `.pending`/publication 처리**: 모의 검사 `test_5`에서 중단된 `.pending` 보존·미공개 유지 및 재개 후 정상 publication 확인. 실제 B에서는 `.pending` 잔여물 없음.
- **자신이 시작한 worker/서버 종료·writer lock 해제 확인 방법**: `finally:` 블록에서 `writer.lock` 해제 후 존재 여부 확인 및 `instinct.server.port_open()`으로 포트 8000 닫힘 확인(다른 프로세스 강제 종료 없음).
- **비정상 종료/timeout/강제 중단과 정상 pause의 구별**: 정상 경계 중단은 `paused_by_user` + `pending=None`, 미완료/재시도 차단 시 `paused_with_unresolved_pending` + `pending` 보존, timeout/오류는 `halted_for_review`로 구별한다. UI 강제 중지·절전은 정상 중단을 보장하지 않는다.
- **사용자에게 전달한 정확한 재개 명령·중단 요청 해제 이력/필요 검토**: 중단 발생 시 `uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/collect_bc_formal_safe.py resume` (미처리 `pending` 요청을 명시 해제할 때 `--clear-stop-request` 추가, 해제 이력은 `stop-request-history.jsonl`에 기록). 현재 B는 `frozen` 완료 상태이므로 수집 재개 불필요.
- **중단 후 자동으로 수집/export/학습을 계속하지 않았는가**: 예 (실제 중단 미발생, 본학습 미시작).

---

## 5. B 자료 동결 결과

| 분할 | 예정 조건 | 실제 고유/정상 조건 | 재사용/신규 | 유효 판단 | 중복/제외/미완료 | 상태 |
|---|---:|---|---|---|---|---|
| 학습 (`train`) | 140 | 140 | 재사용 2 / 신규 138 | **7,922** (재사용 148 + 신규 7,774) | 구형 중복 3건 제외 유지, 신규 강제 단일후보 236건 제외, 거절 0, 미완료 0 | **`frozen`** |
| 고정 개발 검증 (`development`) | 30 | 30 | 재사용 2 / 신규 28 | **1,604** (재사용 117 + 신규 1,487) | 중복 0, 신규 강제 단일후보 40건 제외, 거절 0, 미완료 0 | **`frozen`** |

- **170조건 전체 coverage와 원래 seed/팀/교사/엔진 일치 검사**: `stream_bc` 및 `ShardedBC` 사후 감사 통과 (`matches_schedule_order=true`, `all_normal_not_quarantined=true`, 원본 `simple_heuristics`·Showdown revision·팀 바이트·시드 일치).
- **분할 혼합·테스트팀·중복 판단·거절/단일 후보 제외 검사**: `train_dev_overlap=0`, `final_team_leak=[]`, 판단 키 중복 0, 거절 0, 단일 후보 강제 실행 제외 검증 통과.
- **재사용4전과 구형 중복 제외 목록 보존**: `reused_unchanged=true`, 구형 T01-T26/r1 3건 `excluded_duplicates_preserved_out=true`.
- **원본 파일 변경 여부**: 변경 없음 (`reused_unchanged=true`, `old_103_unchanged=true`, `plan_unchanged=true`).

| 분할 | dataset 경로 | 판단 수 | logical SHA256 | manifest 파일 SHA256 | index/shard 검증 | bytes |
|---|---|---:|---|---|---|---:|
| `train` | `work/learning-runs/bc-formal-20261125/train` | 7,922 | `285b7648989f2968ee0f1d0f7f8916e79774db1c05419476886f9bfe05fd2f4b` | `8f85892f2468a0aee1ca1ebe9c5d55b9b16c4b68f3936c87edee498f4e898e68` | 통과 (4 shards, index SHA `36159919...695724`) | 129,139,303 |
| `development` | `work/learning-runs/bc-formal-20261125/development` | 1,604 | `f49bddbbda0d97c9d064973279fb329c33e60db05d0e3e34601909beaa404b4d` | `2d62633c0a1cc726801a480177bf70bed64e692bf267d649ae6023c11814fb2d` | 통과 (1 shard, index SHA `9d6d4194...f8d8311`) | 25,328,723 |

- **출처/selection manifest와 validator/input 버전**: `work/learning-runs/bc-formal-20261125/dataset-selection.json` (SHA256 `98e6824785ef15f5537daa4af74388ce8b5d643bfcac79b826b3e838c8ccde9d`), `validator=dcd9a664f397608ca2010e53062804759994634bda56db0ad3c3822438b45d9b`, `input_fingerprint=539bd1b3499afa980a10e2d53ee97b1c6817602d2cb2c1efa43c6c2d935c2da6`.
- **실제 저장 publication 성공 여부·실패 산출물 보존 위치**: 양 분할 모두 원자적 publication 성공, 잔여 `.pending` 디렉터리 0건.
- **기존 자료/가용 표본에서 추정한 값이 아닌 실제 수치인지**: 모두 실제 동결된 170조건·9,526판단에서 직접 계측한 실측 수치다.

---

## 6. 비용·운영 기록

- **재개 시작 누적/추가 활성 실행/최종 누적 시간(오프라인 대기 제외)**:
  - 재개 시작 누적: `1173.0933264999185`초
  - 이번 활성 실행 추가: `1955.9679999999935`초 (약 32.6분)
  - 최종 누적 시간: **`3129.061326499912`초** / 7200초 (잔여 `4070.938673500088`초)
- **과거 재사용 생성 16.531초 중복 가산 여부**: 중복 가산 없음 (재개 시작값 `1173.093초`에 이미 1회 포함된 상태를 그대로 이어 사용).
- **수집·감사·변환/저장 단계별 실제 시간**:
  - 잔여 67전 수집 + 전별 종료/입력 감사·상태 저장: `1337.328`초 (전당 평균 약 19.96초; 전별 수집과 전별 감사는 단일 루프 내 합산 측정)
  - 전체 170조건 분할 저장(export)·해시 검증·동결(`dataset-selection.json`): `618.640`초 (약 10.3분)
- **parent/worker 최대 메모리와 측정 범위·가용RAM 경고**:
  - 수집 제어기(parent) peak RSS (`state.json` 기록): `153,350,144` bytes (약 146.2 MiB)
  - 대전 worker 최대 peak RSS (신규 166전 `worker-result.json` 기준): `86,663,168` bytes (약 82.6 MiB)
  - 사후 감사 시점 시스템 가용 RAM: `12,771,536,896` bytes (약 11.89 GiB / 총 31.51 GiB), 8GiB 지침 경고 없음(`warnings=[]`).
- **원자료·dataset·공유 실행 루트 bytes와 남은 저장 한도**:
  - 수집 원자료 (`work/research-runs/bc-formal-v2-20261125`): `375,411,413` bytes (약 358.0 MiB)
  - 동결 dataset (`work/learning-runs/bc-formal-20261125`): `155,855,330` bytes (약 148.6 MiB)
  - 공유 실행 루트 합산 (`work/learning-runs` 5,843,578,034 + `work/research-runs` 478,428,248): **`6,322,006,282` bytes (약 5.89 GiB)** / 35 GiB (`37,580,963,840` bytes)
  - 남은 공유 저장 한도: `31,258,957,558` bytes (약 29.11 GiB), 디스크 여유 `328.699` GiB.
- **실패/재시도 횟수, 조건/seed/시도별 원인·처리·증거 경로**: 이번 67전 및 전체 신규 166전 모두 **실패 0건, 재시도 0건, 거절 0건**.
- **예산/저장 한도 초과·경고·수동 복구 여부**: 없음.

---

## 7. C 실행 명세의 검토 항목 — 실제 실행하지 않음

- **문서 경로, 실제 동결 dataset/해시 인용**: `docs/bc-rl-main-execution-spec.md`에 `train`(7,922행)·`development`(1,604행) 경로·logical/manifest SHA256·`dataset-selection.json` 해시를 정확히 인용.
- **새 학습 계보/초기화·출력 위치·seed/환경·버전 고정**: 새 초기화(`bc-main-v7-20261126`, `rl-main-v7-20261126`), `root=20261124` 파생 시드 3종, `cpu`/`float32`/`cpu_threads=2`, `input_fingerprint`/`validator_identity`/`semantic_identity` 고정.
- **BC 시작/검증·선택/중단·재개 명령**: 첫 1 epoch(`--steps 248`) → 잔여 `--resume ... --run-to-stop`, 최저 개발 CE(`bc-selected.pt`) 확인 명령 명시.
- **BC 선택 후 RL 시작/검증·선택/중단·재개 명령**: `--bc-checkpoint bc-selected.pt --events 1` (cycle 0 개발 12전) → `--resume ... --events 8` (1주기) → 잔여 `--events 32` (총 41 이벤트) 명시.
- **첫 정식 epoch/주기에서 확인할 자원·저장/검증 비용**: BC epoch 1 및 RL cycle 0/1 직후 확인할 소요 시간·peak RAM·저장 증가량 항목 명시.
- **기존 6 epoch/BC 6시간·RL 6시간 등 설정 대조 결과**: `config/research/method-v7.json`과 `instinct/learning.py` 대조표 포함, 변경 없음.
- **BC/PPO의 완전한 미니배치 경계 checkpoint와 RL 수집의 대전 경계 중단·재개 명세**: 5절에 문서로만 명시(학습 코드 미수정).
- **문서의 명령을 실제로 실행하지 않았는가**: **예 — 단 하나도 실행하지 않음.**

---

## 8. 구조화 증거 목록

별도 저장 파일: `work/research-runs/bc-formal-v2-20261125/handoff-ab-c-evidence-2026-11-26.json`

```json
{
  "status": "completed",
  "scope": "A_B_and_C_spec_only",
  "baseline": {
    "path": "docs/validation/2026-11-26-handoff-baseline.json",
    "sha256": "4a048af44b6daa7e7b3c8a1f85419506dfd040829bf618509de718f86fb6ed03"
  },
  "plan": {
    "path": "work/research-runs/bc-formal-v2-20261125/plan.json",
    "logical_sha256": "10c6a95b2e572f6ebba01bbb1b4397ec3d8760ec4e6b93e5c53d6e46643da06e",
    "file_sha256": "a3c72d22dec33c6682b15e5aaf6234288243a604fd5a1851b89c30575b5af9b9"
  },
  "state": {
    "path": "work/research-runs/bc-formal-v2-20261125/state.json",
    "sha256": "b26524868ab7d822fa4fde6fc04ccea27f957aa3dfd574b6fd337f3600a7fd28"
  },
  "environment_manifest": {
    "path": "work/research-runs/bc-formal-v2-20261125/post-freeze-audit-20261126.json",
    "semantic_identity": "5502ae315430e3fca3eb5f161716ee347d7a136206dd1379b530f610ccd521d5",
    "manifest_sha256": "017ddf0644ed45235b8dd136b87286d7f8cf8e28dd307cf48b57d5c812a651ec"
  },
  "changes": [
    {
      "path": "scripts/collect_bc_formal_safe.py",
      "kind": "added_orchestration_wrapper",
      "sha256": "8410319fdc37232f48bdedc09f9ed315de579adfac55fbff9f7a5b948848295c",
      "parent_script_sha256": "00367b35f00987d6fbab95a515488e34258900c88b2e72114d05734198fc8ee2"
    },
    {
      "path": "tests/test_bc_formal_safe_stop.py",
      "kind": "added_mock_unit_tests",
      "sha256": "72ae62d6cbbcc5b7462a87be70b5b6a3892a0a81ac210df906860818ab56ec97"
    },
    {
      "path": "docs/bc-rl-main-execution-spec.md",
      "kind": "added_c_execution_spec"
    },
    {
      "path": "docs/history/execution/handoff-ab-c-result-2026-11-26.md",
      "kind": "added_completion_report"
    },
    {
      "path": "docs/research-plan.md",
      "kind": "updated_progress_log"
    }
  ],
  "commands_log": "work/research-runs/bc-formal-v2-20261125/safe-controller-revision.json",
  "datasets": {
    "train": {
      "path": "work/learning-runs/bc-formal-20261125/train",
      "conditions": 140,
      "rows": 7922,
      "shards": 4,
      "bytes": 129139303,
      "logical_sha256": "285b7648989f2968ee0f1d0f7f8916e79774db1c05419476886f9bfe05fd2f4b",
      "manifest_sha256": "8f85892f2468a0aee1ca1ebe9c5d55b9b16c4b68f3936c87edee498f4e898e68"
    },
    "development": {
      "path": "work/learning-runs/bc-formal-20261125/development",
      "conditions": 30,
      "rows": 1604,
      "shards": 1,
      "bytes": 25328723,
      "logical_sha256": "f49bddbbda0d97c9d064973279fb329c33e60db05d0e3e34601909beaa404b4d",
      "manifest_sha256": "2d62633c0a1cc726801a480177bf70bed64e692bf267d649ae6023c11814fb2d"
    },
    "selection_manifest": {
      "path": "work/learning-runs/bc-formal-20261125/dataset-selection.json",
      "sha256": "98e6824785ef15f5537daa4af74388ce8b5d643bfcac79b826b3e838c8ccde9d"
    }
  },
  "costs": {
    "pre_resume_consumed_seconds": 1173.0933264999185,
    "historical_reuse_seconds": 16.53100000001723,
    "active_collection_67_seconds": 1337.3279999999795,
    "export_freeze_seconds": 618.640000000014,
    "final_consumed_seconds": 3129.061326499912,
    "limit_seconds": 7200
  },
  "failures": [],
  "validation_evidence": [
    "tests/test_bc_formal_safe_stop.py (7/7 mock tests passed)",
    "work/research-runs/bc-formal-v2-20261125/post-freeze-audit-20261126.json",
    "work/research-runs/bc-formal-v2-20261125/handoff-backup-20261126/"
  ],
  "main_training_spec": "docs/bc-rl-main-execution-spec.md",
  "main_training_started": false,
  "final_108_started": false,
  "manuscript_accessed_or_modified": false,
  "remaining": [
    "Review frozen 140/30 datasets and docs/bc-rl-main-execution-spec.md",
    "Separate user approval required before starting BC/RL main training",
    "Final 108-battle evaluation and latency measurement after BC/RL model selection"
  ]
}
```

---

## 9. 인수 검토와 남은 사항

> 2026-11-26 후속 정정: 아래 비정상 종료의 “torch+xpu 프로세스 종료 단계”라는 원인 특정은 확인되지 않았다. [후속 조사](process-exit-investigation-2026-11-26.md)에서 동일 수집 제어기 PID의 Windows `0xC0000008` 이벤트를 연결했으나 발생 함수는 미확정이며, 현재 수집기/검사 import는 Torch를 로드하지 않는다. 원래 오류 관측은 보존하고, 당시 해석과 확인된 사실을 구별한다.

- **검토할 항목**:
  1. `work/learning-runs/bc-formal-20261125/`의 동결 자료(`train` 7,922행 / `development` 1,604행)와 `post-freeze-audit-20261126.json`의 해시·coverage 대조.
  2. `docs/bc-rl-main-execution-spec.md`의 BC 1 epoch(`--steps 248`) 우선 실행 및 RL cycle 0(`--events 1`)→cycle 1(`--events 8`) 단계별 실행 계획 검토.
- **미검증 범위**:
  - 실제 B 실행 중에는 중단 요청이 없었으므로 안전 중단은 모의 단위 검사 7건으로만 검증했다.
  - `instinct/learning_run.py`의 BC/RL 본학습 명령은 금지 범위에 따라 단 하나도 실행하지 않았으며, BC/RL 학습 시간·peak RAM·수렴 성적은 본학습 승인 후 첫 정식 epoch/주기에서 실측해야 한다.
  - `tests/test_bc_formal_safe_stop.py` 실행 시 Windows `torch+xpu` 프로세스 종료 단계에서 테스트 전체 통과(`Ran 7 tests ... OK`) 직후 비정상 종료 코드(`-1073741816`)가 관측된 바 있으며, `collect_bc_formal_safe.py resume` 완료 후에도 최종 JSON `status=frozen` 출력 및 사후 감사 통과 이후 종료 코드 `1`이 반환됐다(수집·동결·파일 해시·lock 해제·포트 닫힘은 사후 감사에서 모두 정상 확인).
- **다음 동작**: 본학습(BC→RL)은 **사용자의 별도 승인 전 시작하지 않는다.**
