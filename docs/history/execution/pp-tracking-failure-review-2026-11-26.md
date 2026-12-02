# PP 감사 오류의 원인·현황 검토

## 실제 확인한 상태

최신 RL checkpoint의 SHA256은 `7d67efd40012096579ac2f8876364d6ddb2fecf2435ecb5d3cd414dd79a52e5b`다. event1/cycle1 batch1/stage=collect이며 정상 부착3전, 외부 경험187판단, 정책·가치 optimizer state0건이다. 누적 활성 시간은287.282초다. 아직 PPO 갱신은 없다.

cycle0 개발12전은1승11패0무/평균 결과 점수-0.833333으로 보존돼 있다. 이는 작은 개발 기준선이며 최종 평가나 학습한 RL의 성과가 아니다.

네 번째 `rl_train/c1/T18-T03/r1` 전투는 원래 `audit.json`상 정상 완료·quarantined=false·errors=[]이다. 그러나 추가 공개 상태 재생 감사가 차단돼 경험을 부착하지 못했고 battle_intent/output이 남았다. 따라서 전투 실패·학습 손실 오류와 구분되는 **공개 상태 추적/검증 구현 오류**다. 부착된3전과 네 번째 종료 증거는 보존돼 있다.

## 구체 원인

기존 보고의 “후속 반복 턴에서 PP를 추가 차감했다”는 결과는 맞지만, 후속 반복을 전혀 처리하지 않았던 것은 아니다. 코드에는 PP 없는 고정 요청을 보고 `free` 표지를 세우는 처리가 있고 turn11은 정상이다.

| 순서 | 로그/추적 결과 |
|---|---|
| turn10, seq319 | 역린 최초 발동24→23 |
| turn11, seq329/339 | 고정 요청으로 free 표지 설정; `[from] lockedmove` 역린23 유지 |
| turn12, seq355 | 고정 요청으로 free 설정 |
| turn12, seq373/374 | 상대 Flygon 유턴 후 `wait=true`, 기술 목록 없는 요청이 들어오며 free가 지워짐 |
| turn12, seq388 | `[from] lockedmove` 역린을 일반 사용으로 오인해23→22; lockedmove timing도 새 시작으로 오인할 여지가 있음 |
| turn13, seq389 | 자기 request의 실제PP23과 비교해 confident mismatch 기록 |

읽기 전용 재생에서 p1 불일치0건, p2는 Dragonite/Outrage/turn13/predicted22/authoritative23의1건을 재현했다. 고정 엔진 `sim/battle-actions.ts`의 getLockedMove 분기는 최초 PP 차감과 lockedmove sourceEffect를 구분하고, 뒤의 추가 Pressure 차감 분기도 sourceEffect 조건을 사용한다. 단순히 모든 연속 기술을 무료 처리하는 수정은 적합하지 않다.

## 영향 검토가 필요한 이유

`PublicState`는 사후 감사만이 아니라 실시간 관측의 public_state에도 사용된다. own_pp는 자기 벤치 기술 PP 등에 연결되고 effect timing도 입력에 쓰인다. 따라서 p2에서 난 오류라는 사실만으로 BC 자료나 p1 모델 입력 전체에 영향이 없다고 단정하지 않는다.

또한 저장된 version3 관측과 재생한 public_state를 `public_prefix()`가 정확 비교한다. 해당 전투의 p2 관측8건에는 이미 잘못된 pp_disagreements가 저장돼 있다. 코드를 고쳐 재생하면 이 비교에서 먼저 막힐 수 있으므로, 원본을 덮어쓰거나 비교를 끄는 대신 명시적인 버전별 감사와 실제 모델 입력 영향 검증이 필요하다.

“동결 파일 해시가 같다”는 것은 파일이 보존됐다는 증거이며, 수정한 전처리와 기존 학습 입력이 의미적으로 같다는 증거는 아니다. 모델에 실제 사용된 레코드·후보·참조·값 상태를 따로 비교해야 한다. 기존 model-inputs/old_logp/old_value를 새로운 입력으로 바꾸어 경험을 만드는 것은 허용하지 않는다.

## 권고

최소 PP/대기 상태 수정 → 보존 로그·경계 회귀 검사 → BC170조건 및 개발12전/RL4전의 영향 검토 → 승인 변경만의 명시적 소스/체크포인트 이주 → 기존 네 번째 전투를 정확히 한 번 재부착 → event1 잔여4전부터 재개 순서가 적합하다. 실제 사용 입력이 달라져 기존 경험/학습과의 동등성을 입증하지 못하면 추가 수집·재학습을 자동 수행하지 말고 영향과 대안을 보고한다.

이번 세션은 읽기 전용 재생·checkpoint 확인·지시문 작성만 수행했다. 소스·원본 자료·checkpoint·제어 상태를 수정하거나 대전·학습을 실행하지 않았다. 증거는 `work/diagnostics/pp-review-20261126/read-only-review.json`에 있다. 후속 실행 지시문은 [PP 개선 지시문](pp-tracking-repair-instructions.md)에 보존한다.
