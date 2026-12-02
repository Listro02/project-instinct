# Pressure 추적 오류 개선·검증·이주·RL 재개 지시문

사용자가 이 지시문을 실행 과제로 전달하면 아래 조건부 수정·검증·복구·잔여 RL 재개 범위를 승인한 것으로 본다. 정상 단계마다 승인을 반복해 요청하지 않는다. 영향 검사를 통과하지 못하면 해당 경계에서 멈추고 보고한다.

작업 경로: `프로젝트 루트`.

## 1. 문서·증거 확인과 보존

`AGENTS.md`, `docs/decisions.md`, `docs/research-plan.md`, `docs/history/execution/learning-agent-operations.md`, `docs/history/execution/pressure-failure-review-2026-11-26.md`, 이전 역린 수정의 revision/이주·영향 감사 기록을 읽어라. 원고는 열거나 수정하지 않는다.

RL 루트 `work/learning-runs/rl-main-v7-20261126`의 현재 상태를 확인한다. 예상은 event29/cycle4 batch5 수집 중, 부착3전/84판단, operation은 `rl_train/c4/T18-T01/r1`, 누적9754.378초, failed/잠금 없음이다. latest SHA256은 `85c3b68e3f1d3320dbe7d3ec13917631b9655ef4a53da4e4111e9026ca83740e`다. 차이가 있으면 덮어쓰지 않는다.

원본 소스·계보·설정·checkpoint·제어 상태·실패 전투/worker/감사 로그를 백업·해시 기록한다. 이미 완료한 PPO·개발 결과와 cycle2 선택 모델을 보존한다. 새 초기화, 완료 조건 재수집, 자료/예산 초기화, 실패 기록 삭제는 금지한다.

## 2. 대상 규칙에 근거한 최소 수정

후보는 `work/diagnostics/pressure-review-20261126/public_state_candidate.py`, 부모/후보 해시는 같은 폴더의 candidate-provenance.json에 있다. 현재 본 소스는 아직 수정되지 않았다. 후보를 무조건 복사하지 말고 부모 해시 일치와 고정 엔진 근거를 검토한다.

원인은 Haze의 로그상 표시 대상이 자신인데 실제 all 범위에 상대 Pressure 개체가 포함된다는 점이다. 고정 엔진 `sim/pokemon.ts:getMoveTargets`, `sim/battle-actions.ts`, Gen4 Pressure override와 move flags를 근거로 Gen4 singles의 Pressure 대상 규칙표를 만든다. all/allAdjacent/allAdjacentFoes, foeSide와 mustpressure, 일반 단일 대상, 자기·아군 기술, no-target/기절·교체, 능력 미확정을 구별한다. 모든 기술을 무조건 상대에게 연결하지 않는다. 정의상 알 수 없는 것은 UNKNOWN으로 보존하고 실제 오류를 UNKNOWN으로 숨기지 않는다.

이번 Haze 로그, 이전 Outrage+wait/U-turn 로그, 일반 사용·Pressure·Sleep Talk·lockedmove·반복 종료 후 새 사용을 회귀 검사한다. 적합한 범위의 기존 회귀 검사와 작은 합성 검사만 수행한다. 실제 본학습 갱신과 진단용 검사를 구별한다. 기존 mismatch 검출과 공개 정보 경계를 약화하지 않는다.

## 3. 과거 자료/이미 학습한 경험 영향 검사

BC170조건과 cycle0~3/현재까지 완료한 모든 개발·RL 대전을 전수 식별한다. 관련 기술/대상/Pressure 가능성의 프로토콜 스캔으로 영향 후보를 골라 재생하고, 제외 근거와 전체 커버리지를 기록한다. 이전처럼 아직 PPO 갱신이 없는 상황이 아님을 유의한다.

원래 관측·실제로 저장된 model-inputs·동결 BC 레코드와 교정 후 입력을 비교한다. 레코드·후보 순서·참조·값 상태·수치·효과가 실제로 같아야 하며, 파일 해시 불변만으로 결론 내리지 않는다. 과거 old_logp/old_value·선택 행동·결과에 교정된 새 입력을 끼워 넣지 않는다. 미래 request나 상대 비공개 정보로 당시 입력을 보완하지 않는다.

version3 public_state의 원본 정확 일치 감사가 수정된 재생과 충돌하면, 원본 버전 재현 검증 및 명시적인 필드별 차이/실제 입력 동등성 검증을 갖춘 감사 경로를 사용한다. 기존 관측을 덮어쓰거나 assertion을 전역 해제하지 않는다.

**이미 BC/PPO에 사용된 입력이 실질적으로 달라지거나, 완료한 개발 결과의 비교 조건이 달라지면 자동 재개하지 말고 영향 범위와 대안을 보고한다.** 재학습·자료 재생성·기준선 재평가를 임의 실행하지 않는다. 모델과 무관한 진단 필드 차이와 실제 학습 입력 차이를 구분한다.

## 4. 명시적 소스·checkpoint 이주

영향 검사를 통과한 경우에만 본 소스에 최소 수정하고 부모/새 해시·diff·회귀·영향 근거를 revision으로 남긴다. 기존 source 검사와 일반 로더는 유지한다. 승인된 변경 목록만 허용하는 일회성 이주로 운영용 파생 checkpoint를 만들고, 원본과 이전 이주 계보를 보존한다.

가중치·best actor/선택 모델·가치층·두 optimizer·난수·pending의3전·입력/old targets·완료 event/평가 이력·대진/시드·누적 시간을 보존한다. 자료 참조·경로·해시를 검증하고 이주 전후 동등성과 일반 엄격 로더 통과를 기록한다. latest뿐 아니라 후속 평가/재개에 필요한 rl-selected/주기 checkpoint/BC 운영 파생본도 출처와 이주 필요성을 검토한다. 과거 원본 manifest나 checkpoint를 새 버전인 것처럼 조용히 덮어쓰지 않는다.

## 5. 미완료 전투 처리와 조건부 재개

이번 전투 `battles/20261126-215251-2c5e584a/episode-0001-attempt-1`은 **미완료·격리**다. 이전 역린 사건처럼 경험을 재부착하면 안 된다. 보상/무승부를 만들어 붙이거나 중간 관측을 완전한 RL 경험으로 쓰지 않는다.

실패 intent와 증거 경로를 복구 영수증에 영구 연결하고, 앞선3전의 경험이 한 번씩만 부착돼 있음을 확인한다. 그 뒤 명시적으로 failed/operation을 복구하고 네 번째 조건 `rl_train/c4/T18-T01/r1`부터 같은 수집 모델·팀·엔진/행동 seed로 재실행한다. 실패 시도는 보존하고 새 시도 ID를 부여한다. 이는 구현 수정 후의 승인된 재실행이지 transient_connection 자동 재시도라고 기록하지 않는다.

가짜 상태·대전으로 복구 중 중단과 재실행에서 완료3전의 중복 및 실패 시도의 잘못된 완료 처리를 차단하는지 검사한다. 일반 --resume --events 1로 event29의 남은5전 수집과 예정된 PPO를 먼저 마친다. `--bc-checkpoint`나 `--resume-stopped`를 쓰지 않는다. 정상 완료·old policy 검증·저장/종료 코드·누적 예산을 확인하면 cycle4 잔여3이벤트와 cycle5의8이벤트를 실제 진행 상태에 맞춰 이어간다.

## 6. 운영·보고

기존 CPU/FP32·2 threads·입력/모델·보상·하이퍼파라미터·최대5주기/RL누적6시간·저장 예산을 유지한다. 손실/복구/검증 비용을 구분하고 예산을 초기화하지 않는다. 사용자의 중단 요청은 기존 협력적 중단 절차로 처리한다. 비정상 종료·미해결 작업은 자동 재시작하지 않는다.

원인/엔진 근거, 이전 오류와의 차이, 변경·테스트, 영향 조사 커버리지와 차이, 이주 전후 대조, 미완료 전투 제외·재실행/중복 방지 증거, 최종 event/선택 모델·비용·남은 한계를 보고한다. 원고·최종108전·최종 지연 평가·추가 학습·GPU/NPU 검증은 실행하지 않는다.
