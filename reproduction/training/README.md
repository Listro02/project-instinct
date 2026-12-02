# 학습 재실행

`run-v7`의 고정 대진·시드와 현재 보정 소스로 새 학습을 시작하는 절차다. 논문에 사용한 교사 자료를 유지하려면 **경로 A**, 팀 원문에서 교사 자료까지 새로 만들려면 **경로 B**를 따른다. 두 경로 모두 새 CPU 모방학습(BC)을 시작하고, 새로 선택한 BC 모델을 강화학습(RL)의 출발점으로 사용한다. 논문 실행 중 적용한 개정 순서는 아래에 기록한다.

두 경로는 별도로 확보한 입력을 전제로 한다. 팀 원문과 상세 카탈로그, 동결 학습 ZIP의 보존 범위는 [실험 자료의 공개 범위](../data-availability.md)에 있다. 공개 파일로는 [가중치 점검](../evaluation/README.md)을 실행할 수 있다.

## 공통 파일과 환경

Windows에서 프로젝트 루트에 서서 명령을 실행한다. `instinct/`, `scripts/`, `config/`, `docs/`, `tests/`, `reproduction/training/`, `pyproject.toml`, `uv.lock`, `.python-version`을 함께 둔다. 실행 명세는 [run-v7](../../config/research/run-v7.json), [method-v7](../../config/research/method-v7.json), [팀 원문 등록부](../../config/research/teams-v1.json)와 여기서 지정한 하위 설정·출처 문서를 검증한다. 팀 등록부의 원문 16개와 검증 카탈로그 2개는 두 경로에 공통으로 필요하다. BC와 RL 전투에는 학습·개발 팀만 쓰며, 최종 4팀 원문도 실행 명세의 전체 분할 검사에 필요하다. T19는 이 단계에서 팀 등록부의 원문을 사용한다.

```powershell
uv sync --all-extras --locked
uv run --all-extras --locked python -m instinct.server setup
```

[환경 복원](../../docs/environment-setup.md)의 Windows 잠금 환경과 `config/showdown.json`의 Showdown revision `c0845f33d381402dfcb18ce324c20a94f18af075`를 사용한다. 프로젝트 소스를 아카이브로 받았다면 Git 메타데이터가 없는 루트에서 `git init`을 한 번 실행한다. CPU FP32, PyTorch 스레드 2개 및 원본 poke-env 0.16.1 `SimpleHeuristicsPlayer`가 기준이다. 로컬 서버는 실행기가 시작하므로 전투 명령 전에 `127.0.0.1:8000`을 비워 둔다. `uv` 캐시 접근이 제한된 이미 설치된 환경에서는 `uv run`에 `--cache-dir work/uv-cache --no-sync`를 추가할 수 있다.

## 경로 A. 동결 교사 자료에서 시작

논문에 사용한 분할은 학습 140조건 7,922판단과 개발 30조건 1,604판단이다. 두 디렉터리의 `manifest.json`, `index.json`, `.zrec` 파트 5개와 교사 자료의 `dataset-selection.json`을 묶어 둔다. 파일별 SHA256은 [입력 목록](assets.json)에 있다. `dataset-selection.json`과 샤드에 기록된 과거 경로는 출처로 남기고, 학습에는 아래에서 지정한 복사본의 경로를 사용한다.

경로를 정리한 ZIP은 로컬 `work/release-prep/training-inputs-paper-v1-public.zip`에 보존한다. 이 ZIP을 확보한 환경에서 프로젝트 루트에 풀면 `work/training-inputs/paper-v1-public`이 생긴다. `restore --public`은 [원본 목록](assets.json)과 [사본 해시](public-assets.json)를 대조하고 팀 원문과 카탈로그를 필요한 위치에 복원한다. 학습·개발의 인덱스와 샤드는 원본과 바이트가 일치한다. 전체 행의 내용·순서와 ZIP 해시는 [로컬 사본 검증](public-verification.json)에 있다.

```powershell
$bundle = 'work/training-inputs/paper-v1-public'
uv run --all-extras --locked python -m reproduction.training.training_setup restore --public --bundle $bundle
$source = Join-Path $bundle 'frozen-bc'
$tag = 'from-frozen-v1'
```

이어서 **공통 BC·RL 실행**으로 진행한다. 동결 자료에서 첫 BC epoch는 배치 크기 32에서 248회 갱신으로 구성된다.

원래 기록이 있는 환경에서는 `stage --bundle <새 경로>`로 원본 묶음을 복원할 수 있다. 원본 묶음의 `restore`에서는 `--public`을 생략한다.

## 경로 B. 팀 원문에서 교사 자료를 다시 수집

이 경로에 필요한 묶음은 `teams/<ID>.txt` 16개와 `catalogs/`의 원본 카탈로그 2개다. 카탈로그에는 상세 세트가 포함되므로 팀 원문과 함께 로컬에 보존한다. 원본을 가진 쪽은 `--teams-only`로 이 파일들만 모을 수 있다. [팀 출처표](../team-sources.md)와 [팀 원문 등록부](../../config/research/teams-v1.json)를 사용해 입력을 식별하고, 기존과 같은 바이트인지 확인한다. 원문 개행과 팀 순서도 해시에 포함된다. 묶음이 이미 있으면 `stage`를 건너뛰며, 전체 묶음에 `restore --teams-only`를 적용해도 된다.

```powershell
$teams = 'work/training-inputs/teams-v1'
uv run --all-extras --locked python -m reproduction.training.training_setup stage --bundle $teams --teams-only
uv run --all-extras --locked python -m reproduction.training.training_setup restore --bundle $teams --teams-only
$base = 'work/research-runs/recollect-teacher-v1'
$source = 'work/learning-runs/recollect-teacher-v1'
$tag = 'from-teams-v1'
uv run --all-extras --locked python -m reproduction.training.training_setup prepare-collection --base $base --data $source
uv run --all-extras --locked python -m scripts.collect_bc_formal_safe resume --base $base --data $source --max-conditions 1
uv run --all-extras --locked python -m scripts.collect_bc_formal_safe status --base $base --data $source
```

준비 명령은 신규 장부를 만들고 [고정 대진·시드](../battle-schedule.json)의 BC 조건을 계획한다. 첫 반복의 학습 28전과 개발 6전을 처리한 뒤 나머지 학습 112전과 개발 24전을 처리한다. 위의 1전 점검은 `paused_max_conditions`에서 정지한다. 전체 수집을 시작할 때 같은 `resume` 명령에서 `--max-conditions 1`을 뺀다. 수집과 샤드 내보내기의 누적 한도는 7,200초다. `status`가 `frozen`이고 `$source`에 `train/`, `development/`, `dataset-selection.json`이 모두 생성된 뒤 공통 학습을 시작한다. 장부에 정상 완료되지 않은 대전이 남으면 원인과 증거를 검토한다.

논문의 동결 자료는 사전 점검 4전의 검증된 기록을 재사용하고 166전을 새로 수집해 만들었다. 위 절차에서는 같은 조건 170전을 모두 새로 실행한다. 교사 자료의 조건·시드와 유효 판단의 포함 기준은 고정하며, 새 샤드의 해시와 판단 수는 생성 장부로 확인한다.

## 공통 BC·RL 실행

위에서 지정한 `$source`, `$tag`를 사용한다. 첫 BC 명령은 1개 배치의 갱신과 저장을 점검한다. 그 체크포인트에서 1개 배치만 추가로 확인하려면 두 번째 명령에 `--run-to-stop` 대신 `--steps 1`을 사용한다. 처음부터 전체 학습을 시작하려면 첫 번째 명령의 `--steps 1`을 `--run-to-stop`으로 바꾼다.

```powershell
$bc = "work/learning-runs/$tag-bc"
$rl = "work/learning-runs/$tag-rl"
uv run --all-extras --locked python -m instinct.learning_run bc --device cpu --train "$source/train" --development "$source/development" --output $bc --steps 1
uv run --all-extras --locked python -m instinct.learning_run bc --resume "$bc/latest.pt" --output $bc --run-to-stop
uv run --all-extras --locked python -m instinct.learning_run rl --bc-checkpoint "$bc/bc-selected.pt" --output $rl --events 1
uv run --all-extras --locked python -m instinct.learning_run rl --resume "$rl/latest.pt" --output $rl --events 8
```

BC는 개발 교차 엔트로피로 `bc-selected.pt`를 선택하며, 정해진 조기 종료 조건이나 최대 6 epoch·누적 21,600초에서 정지한다. RL의 첫 이벤트는 BC 모델의 개발 대전 12전이다. 이후 8개 이벤트가 한 주기이며, 8전씩 7개 수집 묶음의 PPO 갱신과 주기말 개발 대전 12전으로 구성된다. 첫 주기를 검토한 뒤 필요한 주기마다 마지막 명령의 `--events 8`을 반복한다. 최대 5주기, 총 41개 이벤트 또는 RL 누적 21,600초까지 진행하며 `rl-selected.pt`가 선택 모델이다. [학습 실행 명세](../../docs/bc-rl-main-execution-spec.md)에 선택·예산과 중단 절차가 있다.

실행 중에는 소스와 잠금 환경, 출력 폴더와 입력 위치를 유지한다. 입력 묶음을 옮길 때는 새 프로젝트에서 학습을 시작하기 전에 옮긴다. 명시적 안전 중단 뒤에는 해당 중단 영수증을 확인하고 재개 명령에 `--resume-stopped`를 추가한다. 체크포인트와 `learning.jsonl`, 데이터 선정 장부, 실행 명령·장치·버전·소스 해시를 함께 보관한다.

## 논문 실행 당시 소스 개정 순서

아래 순서는 당시 학습을 해석하고 원본 체크포인트를 식별하기 위한 것이다. 파일별 해시와 확인된 백업 위치는 [소스 개정 목록](source-revisions.json)에 있다.

| 순서 | 적용 범위와 확인 자료 |
|---|---|
| 1. 교사 수집·동결 | 동결 `dataset-selection.json`의 실행 명세가 최초의 `public_state.py`와 `observation_input.py`, 당시 수집·학습 실행기 해시를 식별한다. |
| 2. BC와 RL 시작 | BC·RL 시작 `lineage-manifest.json`에는 보완된 실행기가 기록돼 있다. 공개 상태·입력 어댑터는 당시 교사 수집과 같은 버전에서 시작했다. [BC 중단 복구](../../docs/history/execution/bc-crash-recovery-2026-11-26.md) |
| 3. 역린 PP 추적 수정 | RL 도중 `public_state.py`의 역린 반복 처리 개정 및 체크포인트 계보 이주를 수행했다. 검증한 정상 p1 경험 25판단을 한 번 재부착했다. [역린 PP 분석](../../docs/history/execution/pp-tracking-failure-review-2026-11-26.md) |
| 4. 흑안개·프레셔 대상 해석 수정 | RL 도중 `public_state.py`를 다시 개정했다. 실패 시도의 경험을 제외하고 이주 후 같은 조건과 시드로 새 시도를 실행했다. 이후의 event 39 서버 종료는 소스 개정 없이 복구했다. [프레셔 분석](../../docs/history/execution/pressure-failure-review-2026-11-26.md), [서버 복구](../../docs/history/execution/rl-server-exit-recovery-instructions.md) |
| 5. 최종 평가의 전송·입력 보정 | 학습 완료 뒤 T19 전송을 수정하고, 이후 `observation_input.py`의 치유의 방울 표지 인식을 수정했다. 최종 추론 스냅샷은 선택 모델 가중치를 유지했다. [T19 전송 복구](../../docs/history/execution/final-team-delivery-recovery-2026-11-27.md), [치유의 방울 보정](../../docs/history/execution/healbell-marker-recovery-2026-11-27.md) |

새 실행은 이미 보정된 소스에서 초기화한다. 당시 과정을 그대로 재연하려면 단계별 명세에 일치하는 전체 소스와 복구 증거를 준비하고, 별도 작업 사본에서 해시 검사를 통과한 버전만 사용해야 한다. 최초 수집 명세의 `research_run.py`는 기대 해시를 확인했으며 일치하는 백업은 확인하지 못했다. 과거 복구 스크립트는 당시 실행 경로의 이력 자료다. 원본 체크포인트 로더의 소스 검사를 유지한다. 최종 추론 모델 두 개를 그대로 평가하는 절차는 [최종 모델 재평가](../evaluation/README.md)에 있다.

## 확인한 범위

코드와 입력 묶음을 별도 임시 경로에 복사하고 기존 잠금 Python 환경과 빌드한 고정 Showdown을 사용했다. 경로 A에서는 동결 학습·개발 샤드의 해시와 표본 수를 확인하고, BC 한 배치를 저장한 다음 새 프로세스에서 다음 배치를 실행했다. 경로 B의 새 계획에서 170조건의 대진 ID와 시드가 논문 목록과 일치했다. 그중 고정 학습 1전과 개발 1전을 실행해 각각 120·86판단을 내보냈다. 논문에 쓴 같은 대전과 판단 ID로 맞춰 대조한 결과, 206건의 모델 입력과 교사 행동이 일치했다. 파일 내 판단 순서와 기록의 출처 범위를 식별하는 `scope` 값에는 차이가 있었다.

재수집한 소규모 자료의 BC 1 epoch와 개발 검증을 마치고, 선택 모델에서 RL을 초기화해 첫 개발 대전 1전을 수행했다. 저장한 RL 상태를 다시 읽어 같은 대진·시드, 모델 가중치 및 완료 기록을 확인했다.

[소규모 점검 기록](verification.json)에 실행 시간과 각 프로세스에서 측정된 메모리 범위를 기록했다. 상세 로그는 로컬 `work/training-checks/relocated-20261202/`에 있다. 전체 170전 재수집, 전체 BC·PPO 학습, 당시 소스 전환을 포함한 재연은 후속 검증 범위다. 학습 묶음은 로컬 `work/`에 보관하며 외부 전달 범위는 공개 전에 확정한다.
