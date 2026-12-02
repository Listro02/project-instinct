# 2026-11-26 BC 비정상 중단 검토와 재개 준비

## 사건과 범위

사용자는 에이전트 서버 재시작으로 `bc-seg02-to-stop`이 2026-11-26 15:08:11 KST에 중단됐다고 보고하고, 손상 없이 이어 진행할 수 있는지 검토와 복구를 요청했다. 원시 종료 코드는 미확보이며 서버 재시작 시각·원인은 운영자 보고로 구분한다. 과거 `0xC0000008` 오류와 같은 원인이라고 단정하지 않는다.

이번에는 checkpoint를 읽어 검사하고, 원본 백업과 명시적 제어 상태 복구만 했다. 학습 갱신·추론·새 대전·RL 시작은 없고 원고는 접근하지 않았다. 원본 checkpoint·학습 자료·소스·환경·설정은 변경하지 않았다.

## 읽기 전용 검증

복구 직전 `Get-Process`에서 Python/uv 프로세스가 없었고, 보고된 PID 45352/55500도 존재하지 않았다. CIM 프로세스 조회는 환경에서 거절돼 이를 근거로 사용하지 않았으며, 실제 확인한 프로세스 목록은 별도 JSON으로 보존했다.

| 항목 | 결과 |
|---|---|
| `latest.pt` SHA256 | `524b5ac5e8a1766f1c547af009c34a4437fd0e636a849d063169b4f20d0570df` |
| checkpoint ZIP CRC·로드 | 통과 |
| 미해결 `operation` | `null` |
| 학습 진행 | 완료 epoch 3, 네 번째 epoch 진행 중, step 990, cursor 7,872/7,922 |
| optimizer step | 저장된 optimizer state의 step 값 모두 990 |
| 모델·optimizer 수치 | 검사한 Tensor에 NaN/Inf 없음 |
| 자료 순열 | 길이·고유 항목 수 모두 7,922 |
| Python·shuffle·Torch·dropout RNG | 각각의 난수 생성기에 저장 상태 설정 가능 |
| 구현 소스·입력·방법/대진 identity | 현재 코드·명세와 일치 |
| 외부 학습/개발 자료 참조 | 기존 복원 코드 및 shard 해시 검증 통과, 7,922/1,604판단 |
| 미완성 `.tmp` 파일 | 없음 |
| `bc-selected.pt` | epoch 2, step 496, 최저 개발 CE `1.0198865920825493`, 정상 보존 |

선택 checkpoint SHA256은 `89dc17d7ed08b73150bef3b3e1fe6b0ddb32d7bd771decfe02235564824202c3`이다. 학습 재개에는 `latest.pt`를 쓰며, `bc-selected.pt`로 학습 위치를 되돌리지 않는다.

## 복구에 따른 변경

잠금만 제거해도 제어 상태 `running`이 남으면 `TrainingControl.start()`가 재개를 거절한다. 이를 숨기거나 정상 pause로 위장하지 않고 다음을 수행했다.

1. 기존 제어 상태·잠금·두 checkpoint·학습 로그·세그먼트 metadata/stdout/stderr를 전용 백업 디렉터리에 복사하고 SHA256 일치를 확인했다.
2. `operator-logs/recovery-bc-seg02.json`에 중단 경위, 원시 종료 코드 미확보, 검사 결과·백업·부모 해시와 복구 이유를 기록했다.
3. 제어 상태를 명시적인 `recovered_after_crash`로 바꾸고, 검증한 checkpoint 해시·step·누적 시간과 복구 기록을 연결했다. 기존 제어 상태 사본은 그대로 보존했다.
4. 제어 상태 기록 후 기존 잠금을 백업의 `writer.lock.retired`로 이동했다. 원본 잠금의 내용은 보존했다.
5. 임시 디렉터리에 복구 상태를 복제하여 실제 `TrainingControl.start(resume=True)` 관문이 통과하는지 확인했다. 모델 생성·checkpoint 덮어쓰기·학습은 하지 않았다.

현재는 `recovered_after_crash`, 잠금 없음, checkpoint 해시 불변의 **재개 준비 상태**다. 정상 중단 영수증을 새로 만들지 않았으며 `--resume-stopped` 대상이 아니다.

## 보존 범위와 비용 해석

“모델·optimizer·RNG·시간이 손실 없이 이어진다”는 표현은 마지막 완전 저장 지점에 한정해야 한다. step 990까지의 상태는 보존됐으나 이후 미저장 계산은 재수행될 수 있다. 이 계산을 완료한 학습 스텝으로 집계하지 않는다.

checkpoint의 누적 활성 시간은 `9642.688000000024`초다. 마지막 로그는 `9644.093999999983`초, checkpoint mtime은 15:07:58.550861 KST다. 보고된 중단 시각과 결합하면 checkpoint에 없는 활성 비용은 약 **13.86초로 추정**된다. 이는 엄밀한 상한이나 실측 종료 시간이 아니며, 보고 시각·파일 시각에 근거한 추정치다.

원본 checkpoint 시간을 임의로 수정하지 않았다. 후속 에이전트는 저장된 활성 시간 외에 손실 계산·복구 검증 비용을 별도 기록하고, 필요한 시간 여유를 남겨 원래6시간 예산을 준수해야 한다. 종료돼 있던 대기 시간을 전부 학습 시간으로 가산하지 않는다. 예산을 새6시간으로 초기화하지 않는다.

## 다음 에이전트에 전달할 재개 지시

> BC 서버 재시작 사건의 검사와 원본 백업·제어 상태 복구를 완료했다. `operator-logs/recovery-bc-seg02.json`과 이 문서를 먼저 읽고, checkpoint 해시·프로세스 부재·재개 준비 상태를 재확인하라. 기존 최신 checkpoint step990에서 일반 `--resume`로 이어가며 `--resume-stopped`는 쓰지 마라. 새 초기화·잠금 임의 삭제·예산 초기화는 하지 않는다. 새 세그먼트 ID와 로그를 사용하고 과거 `bc-seg02-to-stop` metadata를 정상 종료로 덮어쓰지 않는다. 이미 승인받은 BC→선택→RL 범위와 기존 예산을 유지하라. 재발 시 자동 재시작하지 말고 증거를 보존한다.

작업 디렉터리: `프로젝트 루트`

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run bc --resume work/learning-runs/bc-main-v7-20261126/latest.pt --output work/learning-runs/bc-main-v7-20261126 --run-to-stop
```

이 명령은 이번 복구 과정에서 실행하지 않았다. 실제 모델/optimizer 복원과 다음 갱신은 이후 이 명령의 엄격한 로더 검사와 본학습에서 확인된다. 현재 제어 계층·파일 검증 통과를 수치적 무중단 실행 동등성 실험으로 표현하지 않는다.

에이전트 서버가 관리하는 백그라운드 작업은 서버 재시작으로 강제 종료될 수 있다. 협력적 중단 요청은 이런 강제 종료를 막지 못한다. 장시간 실행은 운영자가 별도 Windows 터미널에서 시작하는 방식도 고려하되, 단순히 숨겨진 자식 프로세스로 띄우는 것만으로 서버 재시작과 분리된다고 보장하지 않는다.

## 증거

- `work/diagnostics/bc-recovery-20261126/read-only-audit.json`
- `work/diagnostics/bc-recovery-20261126/processes-before-audit.json`
- `work/diagnostics/bc-recovery-20261126/processes-before-recovery.json`
- `work/learning-runs/bc-main-v7-20261126/operator-logs/recovery-bc-seg02.json`
- 위 기록이 가리키는 원본 백업 디렉터리
