# RL event39 서버 시작 중 종료 검토

## 확인 결과

사용자 보고의 `rl-seg11-c5-ev8` 종료 코드는1이며 정상 완료가 아니다. `summary.json`은 halted_for_review, episodes=[], error=Server exited다. 이번 traceback은 PP/입력 검사가 아니라 `running_server()`의 준비 대기 도중 Node 프로세스 종료를 감지한 경로다.

실패 디렉터리는 `work/learning-runs/rl-main-v7-20261126/battles/20261126-234458-4be1ab31`이다. 서버 로그에는 listening 안내가 있고 engine/ready.json도 있다. 따라서 “아예 서버가 기동하지 못했다”보다 **준비 표시 이후 클라이언트 실행 단계에 도달하기 전에 종료됐다**고 서술하는 것이 정확하다.

실패 폴더에는 실행 metadata·팀·seed plan·server.log·ready.json만 있고, config.resolved.json·worker.log·프로토콜·관측·행동·결과·engine events/proof는 없다. 현재 실행 코드는 서버 컨텍스트 진입 이후에 client worker를 만들기 때문에 이 증거는 해당 대전 미시작과 일치한다. episodes=[]만 보고 결론을 내린 것은 아니다.

## 원인에 대한 한정

`Server exited`는 종료 감지 메시지이지 직접 원인명이 아니다. 현재 server.py는 그 경로에서 Node 반환 코드를 예외/영수증에 남기지 않는다. 해당 시각대의 확인 가능한 Windows Application1000 이벤트에서도 관련 Node/Python crash를 찾지 못했지만, 이것으로 OS/외부 종료가 없었다고 보장할 수는 없다.

“일시적 장애”, “메모리 부족”, “코드 수정 불필요”는 현재 확정된 원인/보증이 아니다. 현재 확인 범위에서 PP 오류의 증거는 없으며, 곧바로 모델·PP 추적기를 수정할 근거도 없다. 외부 실행/서버 수명 관리 층의 문제로 먼저 분리해 진단하는 것이 적합하다.

조회 시8000포트에는 리스너가 없었다. 발견된 Node2개는 Codex 내부 런타임 경로의 프로세스였고 이를 Showdown 잔여 프로세스로 간주하거나 종료하지 않았다.

## checkpoint와 계속 진행 가능성

최신 checkpoint SHA256은 `f71dbeca59eb99ddf2bb51c38ced475d826ffe40353401072f560c6775d52498`이다. ZIP CRC, 모델 유한 수치·저장 모델 해시, 현재 입력/방법 identity·구현 소스, 외부 경험 참조와 RNG 상태 설정 검사를 통과했다.

- event39/cycle5 batch7/stage=collect, 부착2전/39판단.
- 현재 묶음 PPO steps=0, operation은 `rl_train/c5/T10-T26/r1`의 intent/output 보존.
- 누적15250.004초, 원래21600초 예산의 잔여6349.996초.
- cycle0~4 개발 결과와 이전 완료 학습은 보존됨. best_cycle=2, 4승8패.

따라서 마지막 완전 저장 상태에서 재개할 근거가 있다. 실패가 재발하지 않을 것까지 검증한 것은 아니므로, 실제 하네스에서 단일 서버 기동·준비/생존/종료 확인 후 명시적으로 복구한다. 대전 미시작 intent와 증거를 영구 기록한 뒤에만 이를 해소하고, 부착2전을 유지한 채 동일 조건부터 새 실행 ID로 진행한다. 실패 시도를 정상 대전/무승부/학습 경험으로 만들지 않는다.

event39의6전과 PPO를 끝내고 event40의 개발12전을 완료하면41/41이다. --events 2는 현 상태와 각 단계가 정상 완료된 경우에 적합하다. 소요8~10분은 추정일 뿐 완료 보장이 아니며 실제 전투 길이와 기존 누적 예산을 따른다.

## 선택 모델의 운영 버전

원본 rl-selected.pt는 cycle2 당시 소스를 보존하므로 현행 public_state.py와 source hash가 다르다. 이것을 손상으로 해석하거나 검사를 끄지 않는다. 이미 존재하는 `rl-selected-pressure-repair-20261126.pt`는 현행 소스와 일치하며 best_rl Tensor가 최신 checkpoint의 보존된 cycle2 best_rl과 같음을 확인했다. SHA256은 `2ebf813927ed8567242a2c9aae9bd8646f67a01264067e85114ba59b14424cc1`이다.

학습 완료 후 최종 선택 모델을 확인할 때는 원본·운영 파생본·최신 best_rl의 계보를 구분한다. 마지막 cycle 가중치를 최선 모델로 임의 대체하지 않는다. 최종 전투 평가는 별도다.

## 이번 작업과 증거

읽기 전용 검토·checkpoint 로드 검사만 수행했고 서버·대전·학습·복구는 실행하지 않았다. 소스·checkpoint·제어 상태·원본 로그와 원고는 변경하지 않았다.

- `work/diagnostics/server-exit-review-20261126/read-only-audit.json`
- `work/diagnostics/server-exit-review-20261126/operational-selected-review.json`
- [후속 실행 프롬프트](rl-server-exit-recovery-instructions.md)
