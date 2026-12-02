# 정식 평가 준비·검증·실행 명령

**최신 운영 경로(치유의 방울 수정):** `--output work/research-runs/final-main-v7-healbellfix-20261127`을 명시한다. [발동 표지 복구·재개 안내](healbell-marker-recovery-2026-11-27.md)가 아래 T19 복구 안내보다 최신이다. 이전 두 root는 보존하고 재개하지 않는다.

**2026-11-27 팀 전송 오류 복구 이후:** 아래 기본 경로는 중단된 부모 실행이다. 이제 모든 운영 명령에 `--output work/research-runs/final-main-v7-hpfix-20261127`을 명시한다. 최초 재개도 run 대신 resume를 사용한다. [복구 결과와 정확한 명령](final-team-delivery-recovery-2026-11-27.md)을 먼저 읽는다. 부모 기록은 보존하며 그 상태에서 재실행하지 않는다.

2026-11-27. 작업 디렉터리는 `프로젝트 루트`다. 현재는 **준비 완료·평가 미실행** 상태다. 이 문서의 run/resume은 실제 전투·지연 평가를 실행하므로 사용자가 평가 수집 과제로 전달한 뒤에만 사용한다.

스크립트는 `scripts/final_evaluation.py`, 기본 실행 루트는 `work/research-runs/final-main-v7-20261127`이다. 아래 명령은 그 기본 경로를 사용하며 `--output`으로 명시할 수도 있다. 실환경/산출물 검증을 생략하기 위한 별도 fake 모드는 제공하지 않는다. 테스트만 가짜 transport를 주입한다.

## 현재 산출물

- `work/research-runs/final-main-v7-20261127/handoff.json`: 모델 descriptor·경로/해시·명령 배열·계획/표본/예산 위치.
- 같은 root의 `manifest.json`, `plan.json`, `samples.json`, `catalog.json`, `state.json`, `preparation.json`.
- `work/learning-runs/final-inference-v7-20261127/`: scope=selected인 BC/RL 추론 archive2개.

동결된 스크립트·핵심 소스·snapshot·표본·원본 증거를 변경하면 검사가 차단한다. 코드/명령을 수정한 뒤 해시만 맞추지 않는다. 현재 root에 prepare를 다시 실행해 덮어쓰지 않는다.

## 상태 확인: 읽기 전용

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py status
```

완료 작업 수·미해결 intent·실패·저장된 누적 시간·잠금·중단 요청을 표시한다. 모델을 로드하거나 평가를 실행하지 않고 파일을 변경하지 않는다. PID 생존과 원시 종료 코드는 별도로 확인한다.

## 검증 전용: 실제 평가 없음, 준비 예산은 누적

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py validate
```

계획/엔트리·원본/모델/표본 해시·엄격한 추론 모델 로드를 확인하고 저장된 최종1시간 장부에 startup/검증 시간을 더한다. model forward·대전·지연 호출·작업 step은 실행하지 않는다. 반복 검증도 무료가 아니다. 정상 pause 중에는 영수증 해시를 바꾸지 않도록 status만 사용하거나 명시적 resume를 한다.

## 최초 실행: 실제108전·288호출·보고

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py run
```

동결 순서인 전투→지연→보고를 따른다. `--max-jobs N`으로 작업 수를 제한할 수 있지만 **가짜 실행이 아니며 실제 평가 작업을 시작**한다. 진단용으로 run을 호출하지 않는다. 정상 구간 종료 뒤 계속하려면 resume를 쓴다.

## 안전 중단 요청

학습 프로세스를 직접 종료하지 말고 별도 명령 프로세스에서 요청한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py request-stop
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py status
```

현재 대전 또는 측정 작업을 감사/영수증/저장까지 마치고 다음 작업 전에 멈춘다. 전투의 원래600초 마감은 유지한다. status의 paused_by_user, acknowledged 요청, pause-receipt.json의 상태 해시 일치, pending=None·실패 없음, 잠금 해제, 실제 프로세스 종료 코드0을 확인한다. 오류가 난 작업을 정상 pause로 바꾸지 않는다. UI 강제 중지·절전·서버 재시작은 협력적 중단이 아니다.

## 명시적 재개

일반적인 작업 수 제한 등 정상 구간 종료:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py resume
```

중단 요청에 따른 정상 pause:

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py resume --resume-stopped
```

완료 ID와 원래 seed·누적 예산을 유지한다. 의도만 있고 영수증이 없으면 자동 재실행하지 않는다. 원래 영수증이 저장된 경계의 미커밋 결과만 기존 검증으로 회수한다. failed/running·잔여 잠금의 비정상 종료는 별도 근거·백업·복구 없이 재개할 수 없다. 학습용 learning_control과 다른 인터페이스이며 두 root의 상태 파일을 혼용하지 않는다.

## 준비 명령: 이미 완료, 현재 root에 재실행하지 않음

이번 작업에서 실행한 생성 명령은 다음과 같다. 모델 export·원본 재생·표본 동결과 계획/장부를 만들지만 실제 평가 작업은 실행하지 않는다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py prepare
```

준비 중 정상 pause가 난 경우에는 `prepare --resume-preparation --resume-stopped`로 저장한 단계/모델 export를 재사용할 수 있다. 실패·비정상 종료는 이 옵션의 대상이 아니다. 현재 root는 이미 실행 장부가 있어 prepare 재실행을 거절한다.

## 한계와 인계

최종 예산은 준비부터 누적3600초이며 status의 saved_consumed_seconds가 저장 경계의 기준이다. snapshot/표본 동결과 검증 비용이 이미 차감돼 있다. 명령 실행·재개 준비도 추가된다. 동결 직후 영수증에 적힌 초기 setup 값과 이후 누적 장부를 혼동하지 않는다.

이번에 실제 서버나 최종 전투를 검증하지 않았다. 실행 에이전트는 [인계 지시문](final-evaluation-handoff-instructions.md)과 handoff.json을 대조하고 실제 하네스의 로컬 서버 실행 가능성·전원/메모리/저장을 확인한다. 소스 변경이 필요하면 중단하고 동결 계보 영향을 검토한다. 원고·학습 checkpoint는 수정하지 않는다.
