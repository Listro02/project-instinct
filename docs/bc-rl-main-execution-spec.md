# C: 정식 BC→RL 본학습 실행 명세 (미실행)

작성일: 2026-11-26(KST).  
**실행 여부: 이 문서의 학습·초기화·갱신·평가 명령은 단 하나도 실행하지 않았다.**  
이 문서는 B에서 동결한 140/30 교사 분할 자료를 기반으로, 별도의 본학습 승인 이후 사람이 검토·실행할 새 단일 계보(`root=20261124`)의 BC→BC 선택→RL 실행 절차·명령·중단/재개 기준을 고정한다.

**2026-11-26 운영 개정:** BC·RL의 지속성 있는 안전 중단 연결과 가짜 세션 검증을 완료했다. 아래5절을 개정했으며 현재 운영은 [안전 중단 결과](history/execution/learning-safe-stop-results-2026-11-26.md)와 [실행 지침](history/execution/learning-agent-operations.md)을 따른다. 정상 pause 후에는 `--resume-stopped`가 추가로 필요하다. 자료 SHA256·학습 설계는 유지하고 운영 코드/새 manifest 해시는 `work/diagnostics/learning-safe-stop-20261126/revision.json`에 명시한다. 기존의 manifest SHA256은 당시 작성 근거로 보존하며 현재 실행 manifest를 뜻하지 않는다. 이 개정으로 실제 학습 명령을 실행하지 않았다.

---

## 1. 기준 환경·코드·동결 자료 고정값

| 항목 | 확정 기준값 |
|---|---|
| Workspace | `프로젝트 루트` |
| Python / 런타임 | `.venv` Python `3.12.11`, PyTorch `2.14.1+xpu`, `poke-env 0.16.1`, Node `v24.15.0`, `uv 0.8.9` |
| 실행 프로필 | `device=cpu`, `dtype=float32`, `cpu_threads=2` (`instinct/learning_run.py`에서 `torch.set_num_threads(2)` 강제) |
| 기본 실행 접두 | `uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python ...` |
| 연구 설정 | `config/research/run-v7.json` (`research-run-7`), `config/research/method-v7.json` (`research-method-7`) |
| 엔진 revision | `c0845f33d381402dfcb18ce324c20a94f18af075` (`gen4ou`, `config/showdown.json`) |
| Input Fingerprint | `539bd1b3499afa980a10e2d53ee97b1c6817602d2cb2c1efa43c6c2d935c2da6` |
| Validator Identity | `dcd9a664f397608ca2010e53062804759994634bda56db0ad3c3822438b45d9b` |
| Semantic Identity | `5502ae315430e3fca3eb5f161716ee347d7a136206dd1379b530f610ccd521d5` |
| Manifest SHA256 (작성 시점) | `017ddf0644ed45235b8dd136b87286d7f8cf8e28dd307cf48b57d5c812a651ec` |

### 동결 BC 분할 자료 (B 산출물)

| 분할 | 경로 | 조건 수 | 유효 판단 수 | Shard 수 | 크기 (bytes) | Logical SHA256 | Manifest 파일 SHA256 |
|---|---|---:|---:|---:|---:|---|---|
| `train` | `work/learning-runs/bc-formal-20261125/train` | 140 | 7,922 | 4 | 129,139,303 | `285b7648989f2968ee0f1d0f7f8916e79774db1c05419476886f9bfe05fd2f4b` | `8f85892f2468a0aee1ca1ebe9c5d55b9b16c4b68f3936c87edee498f4e898e68` |
| `development` | `work/learning-runs/bc-formal-20261125/development` | 30 | 1,604 | 1 | 25,328,723 | `f49bddbbda0d97c9d064973279fb329c33e60db05d0e3e34601909beaa404b4d` | `2d62633c0a1cc726801a480177bf70bed64e692bf267d649ae6023c11814fb2d` |

- 출처·선정 명세: `work/learning-runs/bc-formal-20261125/dataset-selection.json` (SHA256: `98e6824785ef15f5537daa4af74388ce8b5d643bfcac79b826b3e838c8ccde9d`)
- 수집 계획 logical SHA256: `10c6a95b2e572f6ebba01bbb1b4397ec3d8760ec4e6b93e5c53d6e46643da06e`

> [!IMPORTANT]
> `LearningSession.load()`는 `instinct/` 아래 모든 소스 파일의 SHA256과 `torch` 버전·`cpu_threads`를 엄격히 대조한다. 본학습 계보 실행 중에는 `instinct/`와 `config/` 파일을 수정하지 않는다.

---

## 2. 새 학습 계보·출력 경로·시드

- **새 초기화 원칙**: 과거 점검용(P4/P5/F2/GPU 진단) checkpoint를 절대 출발점으로 사용하지 않는다. BC는 `LearningSession(manifest, device='cpu')`의 새 초기화에서 시작한다.
- **시드 규약** (`root=20261124`, `sha256-json-v1`, `instinct/research.py` 파생):
  - `actor_initialization`: `8876169900366156013`
  - `bc_shuffle`: `6558115344759176170`
  - `bc_dropout`: `830759188146562495`
  - RL 수집 엔진/행동/교사 시드 및 PPO epoch별 `shuffle_seeds`: `manifest['schedule']['rl_batches']` 및 `development_combat`에 고정.
- **권장 출력 경로** (`work/learning-runs/` 하위 필수 — `instinct/learning_run.py` 저장 상한 관문):
  - BC 실행 루트: `work/learning-runs/bc-main-v7-20261126`
    - 최신 재개 상태: `work/learning-runs/bc-main-v7-20261126/latest.pt`
    - 선택 모델(최저 개발 CE): `work/learning-runs/bc-main-v7-20261126/bc-selected.pt`
    - 진행 로그: `work/learning-runs/bc-main-v7-20261126/learning.jsonl`
  - RL 실행 루트: `work/learning-runs/rl-main-v7-20261126`
    - 최신 재개 상태: `work/learning-runs/rl-main-v7-20261126/latest.pt`
    - 주기별 종료 모델: `work/learning-runs/rl-main-v7-20261126/rl-cycle-01.pt` ~ `rl-cycle-05.pt`
    - 선택 모델(최고 개발 전투 평균 수익, cycle≥1): `work/learning-runs/rl-main-v7-20261126/rl-selected.pt`
    - 진행 로그: `work/learning-runs/rl-main-v7-20261126/learning.jsonl`
  - 최종 평가용 추론 스냅샷 출력 루트(학습·선택 완료 후): `work/learning-runs/eval-snapshots-v7-20261126`

---

## 3. 기존 확정 설정 대조 (`method-v7.json` ↔ `instinct/learning.py`)

### 3.1. BC 설정

| 항목 | `method-v7.json` 확정값 | 코드 구현 확인 |
|---|---|---|
| 손실·대상 | 동일 가중치 평균 CE, actor 전체 갱신 (`value.*` 제외) | `learning.py:bc_optimizer`, `advance_bc` |
| Optimizer | AdamW (`lr=1e-4`, `betas=(0.9,0.999)`, `eps=1e-8`, `wd=1e-4`, bias·LayerNorm 제외, `grad_clip=1.0`) | `learning.py:bc_optimizer`, `finite_step` |
| 배치·epoch | 배치 32 (`keep_last_batch=true`), epoch당 `ceil(7922/32)=248` 스텝, 최대 6 epoch (최대 1,488 스텝) | `learning.py:advance_bc` |
| Warmup·Dropout | 1 epoch 선형 warmup (`warmup_steps=248`), 훈련 dropout `0.1`, 검증 dropout 꺼짐 | `learning.py:advance_bc`, `evaluate_bc` |
| 검증·선택 | 매 epoch 종료 후 고정 개발 1,604판단 평가, **원시 최저 개발 CE** (`bc-selected.pt`, 동률 시 이른 epoch) | `learning.py:record_bc_validation`, `learning_run.py:advance_bc` |
| 조기 종료 | `patience=5`, `min_absolute_improvement=1e-4` (직전 유의미 개선 `meaningful_best` 기준) | `learning.py:record_bc_validation` |
| 시간·자원 예산 | 누적 6시간(`21,600초`, 재개 시 유지), BC 분할 reader 캐시 256MiB, 공유 저장 35GiB 상한 | `learning.py:allow_work`, `seal_bc_shards`, `save` |

### 3.2. RL 설정

| 항목 | `method-v7.json` 확정값 | 코드 구현 확인 |
|---|---|---|
| 출발점·상대 | `bc-selected.pt`의 `best_actor` 승계, `value` 층 0 초기화, 고정 원본 `simple_heuristics` 상대 (`p1` 학습, `p2` 교사) | `learning.py:start_rl` |
| 알고리즘·손실 | PPO-Clip (`epsilon=0.2`), `gamma=1`, 중간보상 0, 종료보상 승 `+1`/패 `-1`/무 `0`, `A = R - frozen_old_value`, 가치층 MSE (`detach(CONTEXT)`), GAE/정규화/가치클리핑/엔트로피/KL 없음 | `learning.py:ppo_objectives`, `advance_rl` |
| Optimizer | 별도 새 AdamW 2개: actor `lr=3e-5, wd=0`, value `lr=1e-3, wd=0`, `grad_clip=1.0`, 상수 LR, dropout 꺼짐 | `learning.py:start_rl`, `advance_rl` |
| 수집·갱신 일정 | 8전 정상 완료 수집 → `verify_old_policy` → PPO 2 epoch (배치 32) 갱신 = 1 batch; 7 batch/주기 × 최대 5주기 (35 batch, 최대 280전) | `research.py:schedules`, `learning_run.py:execute_event` |
| 개발 전투·선택 | RL 전(cycle 0, 참조 전용) 및 매 주기 종료 후 고정 개발 12조건 (`argmax`, 무갱신), `(wins-losses)/12` 최고치 선택 (`rl-selected.pt`, cycle≥1만 선택, 동률 시 이른 주기). 총 41개 `rl_events` | `learning.py:record_development`, `learning_run.py:execute_event` |
| 시간·자원 예산 | RL 별도 누적 6시간(`21,600초`, 수집·갱신·개발 전투 합산, 재개 시 유지), 대전당 600초/1000턴, 일시 연결 실패 추가 1회, 공유 저장 35GiB 상한 | `learning.py:allow_work`, `research_run.py:execute` |

---

## 4. 정확한 실행·검증·재개 명령 (문서 명세 전용 — 미실행)

### 4.1. 실행 직전 사전 점검 (읽기 전용)

본학습 시작 전 출력 경로 부재, 동결 자료 해시, 포트 8000 미점유, 가용 RAM(8GiB 지침) 및 공유 저장 여유(35GiB 상한)를 확인한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -c "
import json, shutil
from pathlib import Path
from instinct.research import ROOT, build_manifest, sha
from instinct.model_input import InputSchema
from instinct.bc_storage import ShardedBC
from instinct.learning_resources import artifact_bytes, memory_snapshot
from instinct.server import port_open

m = build_manifest()
schema = InputSchema()
train_ds = ShardedBC(ROOT/'work/learning-runs/bc-formal-20261125/train', schema,
                     expected_sha256='8f85892f2468a0aee1ca1ebe9c5d55b9b16c4b68f3936c87edee498f4e898e68')
dev_ds = ShardedBC(ROOT/'work/learning-runs/bc-formal-20261125/development', schema,
                   expected_sha256='2d62633c0a1cc726801a480177bf70bed64e692bf267d649ae6023c11814fb2d')
print(json.dumps({
    'train_rows': len(train_ds['rows']),
    'dev_rows': len(dev_ds['rows']),
    'port_8000_open': port_open(),
    'combined_bytes': artifact_bytes(ROOT/'work/learning-runs', m['method']['limits']),
    'limit_bytes': m['method']['limits']['new_bc_rl_artifacts_limit_gib'] * 1024**3,
    'disk_free_gib': round(shutil.disk_usage(ROOT).free / 1024**3, 3),
    'memory': memory_snapshot(m['method']['limits']),
}, indent=2))
"
```

### 4.2. BC 1단계: 첫 정식 1 epoch 실행 및 비용 확인 (부분 실행 권장)

`train` 7,922판단 기준 1 epoch은 **248 스텝**이다. `instinct/learning_run.py`는 248번째 스텝 직후 `validation_due=True`를 감지해 epoch 1 고정 개발 검증과 `bc-selected.pt`·`latest.pt` 저장까지 자동 완료한다. 첫 epoch의 실제 소요 시간·peak RSS·저장량을 확인한 뒤 나머지 epoch을 진행한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc `
  --device cpu `
  --train work/learning-runs/bc-formal-20261125/train `
  --development work/learning-runs/bc-formal-20261125/development `
  --output work/learning-runs/bc-main-v7-20261126 `
  --steps 248
```

### 4.3. BC 2단계: 잔여 epoch 재개 (최대 6 epoch / 21,600초 또는 조기 종료까지)

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc `
  --resume work/learning-runs/bc-main-v7-20261126/latest.pt `
  --output work/learning-runs/bc-main-v7-20261126 `
  --run-to-stop
```

> 참고: BC를 처음부터 한 번에 종료 조건까지 실행하려면 `--steps 248` 대신 `--run-to-stop`을 사용한다. 부분 구간(예: 1 epoch 단위)으로 나눠 실행하려면 `--resume ... --steps 248`을 반복한다. 재개 시 누적 시간(`consumed_seconds`)은 초기화되지 않는다.

### 4.4. BC 선택 근거·출력 확인 (읽기 전용)

BC 종료 후 `bc-selected.pt`와 `latest.pt`의 `bc['history']`, `bc['raw_best']`, `consumed_seconds`, 파일 SHA256을 확인한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -c "
import json, torch
from pathlib import Path
from instinct.research import ROOT, sha
p = ROOT / 'work/learning-runs/bc-main-v7-20261126'
sel = p / 'bc-selected.pt'
lat = p / 'latest.pt'
s = torch.load(lat, map_location='cpu', weights_only=False)
print(json.dumps({
    'bc_selected_exists': sel.exists(),
    'bc_selected_sha256': sha(sel) if sel.exists() else None,
    'latest_sha256': sha(lat),
    'epoch': s['bc']['epoch'],
    'step': s['bc']['step'],
    'raw_best_ce': s['bc']['raw_best'],
    'meaningful_best_ce': s['bc']['meaningful_best'],
    'wait': s['bc']['wait'],
    'stopped': s['bc']['stopped'],
    'consumed_seconds': s['consumed_seconds'],
    'history': s['bc']['history'],
}, indent=2))
"
```

### 4.5. RL 1단계: `bc-selected.pt` 승계 및 cycle 0 개발 전투 기준선 측정 (`--events 1`)

`rl_events[0]`은 `bc-selected`의 cycle 0 개발 전투 12전(참조 전용)이다. 먼저 `--events 1`로 승계·초기 개발 12전의 소요 시간과 자원을 확인한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl `
  --bc-checkpoint work/learning-runs/bc-main-v7-20261126/bc-selected.pt `
  --output work/learning-runs/rl-main-v7-20261126 `
  --events 1
```

### 4.6. RL 2단계: 첫 정식 RL 주기 1회 실행 및 비용 확인 (`--events 8`)

1개 RL 주기는 `collect_then_update` 7회 + 주기말 개발 전투 `evaluate` 1회 = **8개 이벤트**로 구성된다. 첫 주기 완료 후 `rl-cycle-01.pt`, `rl-selected.pt`, 실제 소요 시간·저장량을 확인한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl `
  --resume work/learning-runs/rl-main-v7-20261126/latest.pt `
  --output work/learning-runs/rl-main-v7-20261126 `
  --events 8
```

### 4.7. RL 3단계: 잔여 주기 재개 (총 41 이벤트 중 잔여 32 이벤트, 최대 5주기 / 21,600초)

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl `
  --resume work/learning-runs/rl-main-v7-20261126/latest.pt `
  --output work/learning-runs/rl-main-v7-20261126 `
  --events 32
```

> 참고: 주기 단위로 검토하며 진행하려면 `--events 8`을 최대 4회 반복한다. `rl_events`가 41개 모두 완료되거나 RL 누적 21,600초에 도달하면 조기 종료하고 `latest.pt`를 저장한다.

---

## 5. 중단·재개 경계와 상태 보존 원칙

> [!NOTE]
> 최초 C 위임에서는 문서 명세만 작성했다. 이후 사용자가 채택한 운영 연결은 2026-11-26 가짜 세션16검사로 검증했다. `instinct/learning.py`의 학습 계산은 유지하고 실행 드라이버·대전 시도 경계·별도 제어 모듈을 보완했다. 실제 본학습과 실제 모델 수치적 재개는 이번에 실행하지 않았다.

### 5.1. BC 중단·재개 경계
- **안전 경계**: 현재 미니배치(최대 32판단)의 순전파·역전파·기울기 클리핑·AdamW 갱신이 **완전히 끝난 뒤** (`session.operation = None`) `latest.pt`를 원자적으로 저장(`tmp` → `replace`)한다.
- **보존 상태**: 모델 가중치(`model`), `bc_optimizer` 상태, epoch/step/cursor/셔플 순서(`order`), 누적 통계(`stats`), `raw_best`/`meaningful_best`/`wait`/`best_actor`/`history`, 난수 상태(`dropout_rng`, `shuffle_rng`, `python_rng`, `torch_rng`), 분할 자료 참조 및 해시(`bc-shards-ref-1`), 누적 시간(`consumed_seconds`).
- **중단 경로**:
  - `--steps N` 구간 실행을 유지하면서 `python -m instinct.learning_control request-stop --output <기존 실행 루트>`로 실행 중 중단을 요청할 수 있다. 현재 배치 및 이미 예정된 검증·선택·저장을 완료한 뒤 중단한다.
  - `status`로 `paused_by_user`·영수증/checkpoint 해시 일치·잠금 해제를 확인하고 실제 프로세스 종료 코드도 따로 확인한다. 정상 pause 후 기존 `--resume` 명령에 `--resume-stopped`를 추가한다. 전체 명령은 운영 지침을 따른다. UI 강제 중지나 절전으로 정상 중단을 대체하지 않는다.

### 5.2. PPO 갱신 및 RL 경험 수집 중단·재개 경계
- **RL 경험 수집 경계**: 현재 진행 중인 대전은 원래 600초 마감 안에서 종료·양측/엔진 감사·경험 부착(`attach_experience`)·`latest.pt` 저장까지 마친 뒤 다음 대전을 시작하지 않는다.
  - 대전 시작 전 `session.operation = {'kind': 'battle_intent', ...}`가 디스크에 기록된다. 대전 도중 비정상 중단·오류·timeout이 발생하면 `operation`과 `output` 증거 경로가 그대로 남으며, 재개 시 `require(session.operation is None)`이 자동 중복 대전을 차단한다. 불명확한 `operation`을 임의로 삭제하지 않고 보존된 증거를 검토한다.
- **PPO 갱신 경계**: 현재 미니배치(최대 32판단)의 정책(`actor_opt`)과 가치(`value_opt`) 갱신이 **함께 완료된 일관된 경계** (`session.operation = None`)에서 `latest.pt`를 저장한다.
- **보존 상태**: 모델 가중치, 두 optimizer(`actor_optimizer`, `value_optimizer`), `rl` 진행(`event`, `pending`: `spec`, `model_version`, `episodes`, `stage`, `epoch`, `order`, `cursor`, `steps`, `targets_sha256`, 외부 불변 경험 파일 참조), 개발 평가 기록(`evaluation`, `best_score`, `best_cycle`, `best_rl`), 난수 상태, 누적 시간(`consumed_seconds`).
- **중단 경로**:
  - `--events N` 구간 실행을 유지하면서 별도 `learning_control request-stop/status` 명령으로 이벤트 중에도 안전 경계 중단을 요청할 수 있다. 현재 대전의 감사/경험 저장 또는 정책·가치 두 갱신/저장 후 다음 작업을 차단한다. 미완료 대전 후 중단 요청은 재시도를 막고 검토 상태로 보존한다.
  - 정상 pause의 명시적 재개는 기존 RL `--resume` 명령에 `--resume-stopped`를 추가하며, 완료한 event/pending 위치에서 이어 간다. 기존 정상 구간 종료에는 이 플래그를 쓰지 않는다.
  - 예산 만료(`>= 21,600초`) 또는 오류 시 새 대전·재시도·미니배치 갱신을 시작하지 않고 현재 상태를 저장한다.

---

## 6. 첫 정식 구간 비용 확인·예정값과 실측값 구분·최종 평가 연결

### 6.1. 첫 정식 BC epoch / RL 주기에서 확인할 항목
- **BC epoch 1 (`--steps 248`) 후**: 1 epoch 실제 소요 초, 6 epoch 외삽 vs 21,600초 예산, `learning.jsonl`의 `memory`(`process_peak_rss_bytes`, `available_system_bytes` 8GiB 지침 경고 여부), `work/learning-runs`+`work/research-runs` 합산 bytes(35GiB 상한 대비).
- **RL cycle 0 (`--events 1`) 및 cycle 1 (`--events 8`) 후**: 개발 12전 소요 초, 7 batch(56전 수집 + 14 PPO epoch) 소요 초, 5주기 외삽 vs 21,600초 예산, 외부 경험 파일·대전 로그 증가량(신규 25GiB 계획량·공유 35GiB 상한 대비), 미완료/재시도 발생 여부.

### 6.2. 예정값과 실측 실행 시 채울 값의 구분

| 항목 | 예정값 (설계/동결 기준) | 실측 시 채울 값 (미실행) |
|---|---|---|
| BC 학습/검증 표본 | train 7,922 / dev 1,604 (확정 실측) | — |
| BC 실제 종료 epoch·최저 개발 CE | 최대 6 epoch, `patience=5` | `실행 후 기록` (`bc-selected.pt` SHA256 포함) |
| BC 누적 시간·peak RAM·저장량 | 상한 21,600초 / 지침 16GiB | `실행 후 기록` |
| RL 실제 완료 주기·선택 주기·개발 점수 | 최대 5주기 / 41 이벤트 | `실행 후 기록` (`rl-selected.pt` SHA256 포함) |
| RL 누적 시간·peak RAM·저장량 | 상한 21,600초 / 공유 35GiB | `실행 후 기록` |

### 6.3. 알려진 한계와 최종 평가 연결
- **한계**: 단일 학습 계보(`root=20261124`, 다중 시드 분산 미측정), CPU/FP32 전용, BC 최대 6 epoch·6시간 상한(완전 수렴 미보장), 개발 전투 12전(RL 선택 정밀도 제한), 고정 원본 교사 상대 특화.
- **최종 평가 연결**: BC와 RL이 모두 완료되고 선택 모델이 확정된 뒤, `instinct.evaluation_inference.export_selected_snapshot()`으로 `bc-selected.pt`(`method='bc'`)와 `rl-selected.pt`(`method='bc_rl'`)의 정식 `scope='selected'` 추론 스냅샷을 `work/learning-runs/eval-snapshots-v7-20261126`에 동결한다. 이후 최종 테스트 4팀 108전 및 고정 개발 repeat1 최대 24상태 지연 측정(누적 3,600초)은 별도 승인 후 진행한다.
