# 다음 에이전트용 BC·RL 학습 운영 지침

이 문서 작성은 학습 실행 승인이 아니다. 사용자가 다음 에이전트에게 실행 과제로 전달한 범위만 수행한다. A·B 자료 수집은 완료됐으므로 다시 실행하지 않는다. 원고 파일은 열거나 수정하지 않는다.

## 실행 전 읽을 자료와 고정 조건

- `AGENTS.md`, `docs/decisions.md`, `docs/research-plan.md`
- `docs/bc-rl-main-execution-spec.md`와 그 2026-11-26 안전 중단 개정
- `docs/history/execution/learning-safe-stop-results-2026-11-26.md`
- `work/diagnostics/learning-safe-stop-20261126/revision.json`

프로젝트 경로는 `프로젝트 루트`다. 기존 `.venv`·uv 잠금·드라이버·CPU/FP32·2 threads 설정을 유지한다. 학습 140조건/7,922판단, 고정 개발 30조건/1,604판단의 동결 파일을 검증하고 사용한다. 테스트 팀은 학습·모델 선택에 사용하지 않는다. BC 최대6 epoch/누적6시간, RL 최대5주기/누적6시간 등 기존 예산·일정·손실·시드는 변경하지 않는다.

시작 전에 코드/입력/자료 manifest·해시, 실행 ID, 전체 명령, 환경, 루트 seed와 파생 seed, 시작 시각 및 예산을 보존한다. 새 학습 manifest는 현재 운영 코드의 해시를 사용하며, 수집 당시 manifest는 덮어쓰지 않는다. 새 계보는 점검 가중치를 승계하지 않는다. 정확한 계보 경로·자료 SHA256은 C 명세와 대조한다.

## 시작·구간 실행

PowerShell에서 위 프로젝트 디렉터리를 작업 경로로 사용한다. 실행 stdout/stderr는 별도 파일로 남기고 부모 프로세스가 실제 종료 코드·PID·시각을 기록한다. `$LASTEXITCODE`는 다른 native 명령을 실행하기 전에 기록한다. 로그에 `saved`가 찍혔다는 이유로 비정상 종료를 성공 처리하지 않는다. 숨겨진 background 프로세스를 사용하면 PID·로그·종료 코드 회수 경로도 먼저 마련한다.

승인된 경우의 최초 BC 1 epoch:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc --device cpu --train work/learning-runs/bc-formal-20261125/train --development work/learning-runs/bc-formal-20261125/development --output work/learning-runs/bc-main-v7-20261126 --steps 248
```

정상 구간 종료 후 남은 BC를 진행할 때(중단 요청으로 멈춘 경우에는 아래 별도 명령 사용):

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc --resume work/learning-runs/bc-main-v7-20261126/latest.pt --output work/learning-runs/bc-main-v7-20261126 --run-to-stop
```

첫 epoch의 실제 시간·메모리·저장량·검증 결과와 누적 예산을 보고한다. 성과가 낮다는 이유로 epoch/자료/계보를 자동 확대하지 않는다. RL까지 승인받은 경우 BC 선택 파일에서 초기 개발 검증 1이벤트를 시작한다:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl --bc-checkpoint work/learning-runs/bc-main-v7-20261126/bc-selected.pt --output work/learning-runs/rl-main-v7-20261126 --events 1
```

그 구간이 정상 완료됐을 때 첫 RL 주기는 `--resume .../rl-main-v7-20261126/latest.pt --output .../rl-main-v7-20261126 --events 8`로 진행한다. C 명세의 잔여32이벤트는 앞의1+8이 실제로 완료됐을 때만 해당한다. 중단 후에는 저장된 `rl_event`·pending 단계에 따라 잔여량을 계산한다. 애매하면 `--events 1`로 현재 이벤트부터 끝내고 확인한다. 새 RL 시작에 `--bc-checkpoint`를 재사용해 누적 상태를 초기화하지 않는다.

## 사용자 중단 요청

학습 프로세스를 강제로 끄지 않고 다른 명령 프로세스에서 요청한다. BC 예시:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_control request-stop --output work/learning-runs/bc-main-v7-20261126 --reason user_requested_safe_stop
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_control status --output work/learning-runs/bc-main-v7-20261126
```

RL은 `--output`을 `work/learning-runs/rl-main-v7-20261126`로 바꾼다. 요청 ID를 기록하고 기다린다. BC 배치·검증, RL 현재 대전의 감사/저장 또는 정책·가치 갱신은 끝낸다. 진행 중 대전은 기존600초 한도를 유지한다. 중단 요청 이후 새 작업·재시도를 시작하지 않는다. 이미 실패한 대전은 정상 pause로 포장하지 않고 검토 상태로 보존될 수 있다.

정상 중단 보고에는 다음을 모두 확인한다:

1. 상태 `paused_by_user`, 요청 `acknowledged`.
2. `pause-receipt.json`의 실행·요청 ID, checkpoint SHA256 및 `operation=None`.
3. `status`의 `receipt_matches_latest=true`와 잠금 해제.
4. 실제 학습 프로세스 종료 및 종료 코드0. 포트/자식 프로세스 정리도 확인.
5. epoch/step 또는 RL event/pending, 누적 시간, 다음 시작할 작업.

요청만 기록됐거나 영수증만 존재하는 동안 “안전하게 종료됐다”고 보고하지 않는다. 절전·앱 강제 중지·Ctrl+C를 정상 중단 방법으로 사용하지 않는다.

## 정상 중단 후 명시적 재개

기존 root·실행 ID·checkpoint·소스를 유지한다. 정상 중단 영수증을 확인한 뒤 다음과 같이 요청을 명시적으로 승인한다:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc --resume work/learning-runs/bc-main-v7-20261126/latest.pt --output work/learning-runs/bc-main-v7-20261126 --run-to-stop --resume-stopped
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl --resume work/learning-runs/rl-main-v7-20261126/latest.pt --output work/learning-runs/rl-main-v7-20261126 --events 1 --resume-stopped
```

두 명령은 서로 다른 단계의 예시다. 해당 단계 하나만 실행한다. 정상적인 `--steps`/`--events` 구간 종료는 `--resume-stopped` 없이 재개한다. 이 플래그는 정상 pause의 요청·영수증·checkpoint 해시가 맞을 때만 유효하다. 바뀐 run ID로 우회하거나 request/receipt/lock을 삭제하지 않는다.

## 오류·비정상 종료

코드가0이 아니거나 미해결 `operation`/잔여 잠금/자료 해시 불일치가 있으면 자동 재시작하지 않는다. 완료한 대전을 다시 실행하지 않는다. 로그·원시 종료 코드·Windows 이벤트·checkpoint·의도/결과 경로를 보존하고, 현재 프로세스 생존 여부와 마지막 완전 저장을 먼저 확인한다. 복구가 필요하면 부모 해시·수정 이유·검증·복구 명령을 별도 기록한다. 모델/optimizer/난수 상태나 누적 예산을 임의로 초기화하지 않는다.

## 보고 양식

- 수행 범위와 실행 ID / 명령 / PID / 실제 종료 코드.
- 코드·환경·입력·자료·checkpoint 해시 및 부모 계보.
- BC epoch/step/선택 검증값 또는 RL event/완료 주기/선택 주기.
- 실제·누적 시간, 최대 프로세스 메모리, 저장량과 한도 대비 잔여량.
- 중단 요청 ID·수신/확인 시점·경계·영수증·재개 명령.
- 실패·미완료·재시도·미검증 범위와 다음 동작.

최종108전·추가 학습·GPU/NPU 검증·자료 확대는 별도 승인 범위이며 자동으로 시작하지 않는다. 연구 결과와 점검 결과를 구별하고 원고를 수정하지 않는다.
