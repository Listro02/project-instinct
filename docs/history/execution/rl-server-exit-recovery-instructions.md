# RL event39 서버 시작 실패의 진단·명시적 복구·완주 지시문

사용자가 이 문서를 실행 과제로 전달하면 아래 제한된 진단·복구·잔여 RL 완주 범위를 승인한 것으로 본다. 정상 단계마다 승인을 반복 요청하지 않는다. 상태나 조건이 다르거나 같은 기동 실패가 다시 발생하면 중단·보고한다.

작업 경로는 `프로젝트 루트`다. AGENTS.md, docs/history/execution/learning-agent-operations.md, docs/history/execution/rl-server-exit-review-2026-11-26.md 및 기존 실행 명세를 먼저 읽어라. 원고는 열거나 수정하지 않는다.

## 1. 독립 확인·백업

RL root `work/learning-runs/rl-main-v7-20261126`의 실제 상태를 확인한다. 예상은 event39/cycle5 batch7/부착2전39판단/누적15250.004초이며, latest SHA256은 `f71dbeca59eb99ddf2bb51c38ced475d826ffe40353401072f560c6775d52498`이다. operation은 `rl_train/c5/T10-T26/r1`의 battle_intent/output이다.

현재 프로세스 생존·포트·잠금을 확인하고 소유자를 모르는 Node나 Codex 내부 프로세스를 종료하지 않는다. latest·제어 상태·로그·실패 output·원래seed plan을 백업하고 경로/해시를 남긴다. 이미 부착된2전·가중치·두 optimizer·난수·pending 경험·대진/시드·평가/선택 결과·누적 시간을 보존한다. 새 초기화나 완료 대전 재수집은 금지한다.

## 2. 미시작 여부와 서버 기동을 확인

실패 output `battles/20261126-234458-4be1ab31`의 summary뿐 아니라 파일·engine event·worker 유무를 대조한다. 서버 ready는 있지만 클라이언트·행동·종료 증거는 없다는 검토 결과와 일치하는지 확인한다. 실제 대전 시작 흔적이 있으면 이 지시문의 미시작 복구를 적용하지 않는다.

기존 소스/엔진/환경을 바꾸지 않고 실제 실행 하네스에서 **서버 기동 probe 1회**를 한다. 새 진단 디렉터리·새 seed plan/ready 경로를 쓰고, 실제 게임·클라이언트·모델을 실행하지 않는다. 이전 ready 파일을 재사용하지 않는다. 기존60초 준비 상한을 유지하고, 준비 후 짧은 생존 확인(예:5초) 및 명시적 정상 종료·포트/자식 정리를 확인한다.

실제 Node 명령·경로·버전·PID·시각·준비 상태·stdout/stderr·원시 반환 코드를 보존한다. probe를 정상 종료시켰다면 자발적 종료와 구별한다. 기존 running_server의 오류 문구만으로 반환 코드를 추정하지 않는다. 관측은 별도 운영 래퍼로 남기고 학습 중인 instinct/나 외부 Showdown 소스를 임의 수정하지 않는다. probe 비용도 분리 기록한다.

probe가 실패하면 반복하지 말고 증거를 보고한다. 메모리/외부 강제 종료/하네스 문제 등을 근거 없이 단정하지 않는다. 소스 수정이 필요하면 엄격한 checkpoint 소스 검사에 대한 별도 개정·이주를 논의한다. 영구 자동 재시도 정책을 추가하거나 검사를 완화하지 않는다. probe가 통과해도 근본 원인이 규명됐다고 쓰지 않는다.

## 3. 통과 시 명시적으로 복구

`operator-logs/recovery-rl-seg11-server-exit.json`에 기존 state/checkpoint/operation의 해시·사본, 실패 증거, 미시작 판단, probe 결과, 복구 사유와 변경 전후 상태를 영구 기록한다. 기존 checkpoint의 모델 해시·외부 경험·코드/입력 identity가 일치하고 operation이 정확히 이 미시작 조건임을 확인한다.

그 뒤에만 intent를 해소한 운영 checkpoint를 원자적으로 저장하고, failed 제어 상태를 명시적인 recovered_after_server_exit로 갱신한다. 정상 pause로 위장하지 않는다. 원본 checkpoint는 보존하고 이주 전후 모델·optimizer·RNG·부착2전·진행·누적 시간이 보존됐음을 대조한다. operation을 먼저 지워 증거 연결을 잃지 않는다. 잠금이 예상과 다르면 자동 삭제하지 않는다.

## 4. 잔여2이벤트 실행

프로젝트 루트에서 기존 checkpoint를 일반 --resume로 이어간다. 새 세그먼트 ID와 별도 stdout/stderr/metadata를 쓰고 실제 종료 코드를 회수한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m instinct.learning_run rl --resume work/learning-runs/rl-main-v7-20261126/latest.pt --output work/learning-runs/rl-main-v7-20261126 --events 2
```

`--bc-checkpoint`나 `--resume-stopped`를 쓰지 않는다. event39의 세 번째 조건 `rl_train/c5/T10-T26/r1`부터 동일 수집 모델·팀·엔진/행동 seed로 새 시도 ID를 부여한다. 앞의2전을 재실행/재부착하지 않는다. 첫 실패는 서버 시작 실패로 보존하고 정상 전투/무승부로 집계하지 않는다. 이것은 검토 후 승인된 재실행이며 무제한 transient retry가 아니다.

정상 진행 시 남은6전→고정 old-policy 검사→예정된 마지막 PPO2 epoch→event40 개발12전으로41/41에 도달한다. 사용자 중단·예산 만료로 일부만 끝나면 저장된 진행 위치를 기준으로 잔여량을 계산하고 완료했다고 보고하지 않는다. 같은 서버 시작 실패가 다시 나타나면 추가 재실행하지 말고 중단한다.

## 5. 유지 조건과 최종 보고

기존 CPU/FP32·2 threads·모델/입력·보상/PPO·시드·원래6시간 누적 예산·저장 상한을 유지한다. 실패/진단/복구 비용을 별도 기록하고 예산을 초기화하거나 종료를 위해 늘리지 않는다. 현재 잔여 약6350초가 있고 예상8~10분은 보장값이 아니다. 안전 중단은 기존 request-stop/status/영수증/프로세스 종료 확인 절차를 따른다.

완료 확인: event41, pending=None, operation=None, cycle5 개발12전 정상 결과, 기대한 PPO 완료, checkpoint·모델 선택·로그 저장, 잠금/서버 정리, 종료 코드0. 최고 모델은 정한 개발 점수 기준으로 선택하며 마지막 모델로 임의 대체하지 않는다. 원본 rl-selected.pt와 Pressure 운영 파생본 및 최신 best_rl을 구분해 실제 사용 가능한 선택 산출물·소스 일치·가중치·출처를 확인한다. 이번 서버 복구에는 소스 변경을 전제하지 않는다.

원인으로 확인한 사실과 미확정 가설, probe/복구/재실행 증거,41/41 여부, cycle0~5 결과·선택 주기·모델 해시, 누적 시간/메모리/저장량, 실패 비용·남은 한계를 보고한다. 최종108전·최종 지연 평가·추가 학습/수집·GPU/NPU 검증은 실행하지 않는다.
