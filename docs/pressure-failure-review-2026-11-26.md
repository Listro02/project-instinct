# Pressure 대상 추적 오류 검토와 격리 수정본

## 확인한 현황

사용자 첨부 보고와 보존 checkpoint/로그를 대조했다. RL latest SHA256은 `85c3b68e3f1d3320dbe7d3ec13917631b9655ef4a53da4e4111e9026ca83740e`, event29/cycle4 batch5/stage=collect, 부착3전/84판단, 누적9754.378초다. operation은 네 번째 조건 `rl_train/c4/T18-T01/r1`의 battle_intent와 output을 보존한다.

cycle1~3과 cycle4의 앞4개 수집/PPO 묶음은 완료돼 있다. 개발 결과는 cycle0:1승11패, cycle1:1승11패, cycle2:4승8패, cycle3:0승12패이며 선택 모델은 cycle2다. 작은 개발 결과와 최종 테스트 결과를 구별한다.

이번 실패 전투는 `normal_completion=false`, `quarantined=true`, worker reason=implementation_error다. 이전 역린 사건과 달리 **정상 종료된 전투가 아니므로 최종 승패 기반 RL 경험으로 재부착하지 않는다.** 이미 부착된3전과 완료 PPO 결과는 보존하되 수정 전후 입력 영향 검사가 필요하다.

## 원인과 엔진 근거

현행 추적기로 프로토콜을 재생해 p1 Milotic/Haze/turn10의 predicted47, authoritative46 불일치를 재현했다. p2는0건이다. Haze의 Gen4 기본 최대PP는48이다. 전투의 move 로그가 사용자 자신을 표시하지만 기술의 실제 target은all이므로 상대 활성 Zapdos도 Pressure 대상이다. 현재 코드는 표시된 자기 자신을 그대로 Pressure 능력 판정에 넘겨 추가 비용을0으로 계산한다.

고정 Showdown `sim/pokemon.ts:getMoveTargets`는 로그의 표시 대상과 별개로 기술 target에 따라 대상을 확장한다. `all`은 양측, `allAdjacent/allAdjacentFoes`는 해당 상대를 포함하고, `foeSide`는 기본 Pressure 대상을 비우되 `mustpressure` flag가 있으면 상대들을 사용한다. Gen4 Pressure의 onDeductPP는 대상과 사용자가 같으면 추가 차감하지 않는다. 따라서 단순히 모든 기술의 대상을 상대 활성 개체로 바꾸거나 모든 foeSide를 무료 처리하는 수정은 부정확하다.

## 앞선 역린 오류와 비교

| 구분 | 이전 역린 | 이번 Haze/Pressure |
|---|---|---|
| 공통 | 공개 프로토콜을 PP 상태로 해석하는 구현 오류이며, 엄격한 검사로 중단됨 | 동일 |
| 직접 원인 | wait 요청이 강제 반복의 무료 표지를 지워 추가 차감 | 표시 대상과 실제 Pressure 대상 혼동으로 추가 차감 누락 |
| 불일치 | p2,22 대23 | p1,47 대46 |
| 발견 | 교사 측이므로 주로 전투 종료 후 공개 상태 감사 | 모델 p1의 실시간 ObservationInput 검사 |
| 전투 종료 | 정상 완료 | 중도 중단·격리 |
| 복구 | 입력 영향·종료 감사 통과 시 보존 경험 재부착 가능 | 미완료 경험 제외, 수정 후 동일 조건을 명시적으로 재실행해야 함 |

이전 역린 수정의 재발로 단정할 근거는 없다. 이전 보완이 해결하지 않은 별도의 Pressure 대상 결정 오류다. 이번에는 PPO 갱신이 이미 누적돼 있으므로 과거 사용 입력의 영향 확인을 더 신중히 해야 한다.

## 이번에 진행한 개선과 검증

현재 학습 소스를 바꾸면 checkpoint의 엄격한 소스 일치 검사와 이주가 필요하다. 이를 우회하지 않고 다음 위치에 **격리된 수정 후보**를 작성했다.

- `work/diagnostics/pressure-review-20261126/public_state_original.py`
- `work/diagnostics/pressure-review-20261126/public_state_candidate.py`
- `work/diagnostics/pressure-review-20261126/candidate-provenance.json`

후보는 Gen4 singles 범위에서 별도 pressure_recipient 함수를 두고 mustpressure/all/인접 범위 기술은 공개된 상대 활성 개체, 일반 기술은 표시 대상, 자기/아군 기술과 mustpressure 없는 foeSide는 비해당으로 구분한다. 능력 확정/미확정 판정과 기존 lockedmove/Sleep Talk 비용 경로는 유지한다. 전투 엔진·학습 모델·입력 필드를 바꾸지 않는다.

Haze/양측 Pressure 구분, Earthquake, Stealth Rock의 mustpressure, Recover, Protect, Thunderbolt, Perish Song 등8개 합성 조합을 통과했다. 실제 이번 실패 프로토콜은 현행 코드에서 불일치1건, 후보에서 양측0건이었다. 이전 역린 프로토콜도 현행·후보 모두 양측0건이었다.

이는 국소 회귀 결과이며 모든 과거 경험의 입력 불변성이나 규칙 완전성의 증명은 아니다. 실제 소스 반영·checkpoint 이주·제어 복구·새 대전·학습 재개는 하지 않았다. 보호한 소스·checkpoint·상태·원본 로그의 해시 불변을 확인한다.

## 재개 조건

고정 엔진 근거에 따른 대상 규칙표·회귀를 보완하고, BC170조건 및 완료 RL/개발 대전의 관련 패턴을 전수 식별해 실제 모델 입력 영향을 확인한다. 기존 파일 해시가 같다는 사실과 새 전처리의 의미적 입력 동등성을 구분한다. 결과에 따라 명시적 소스/체크포인트 이주 후, 미완료 전투를 격리한 채 event29의 네 번째 조건부터 재실행한다. 기존3전은 재실행/재부착하지 않는다.

이미 학습에 쓰인 입력이 달라지는 사례가 있으면 영향 범위를 보고하고 자동 이주·재개·재학습을 중단한다. 과거 old_logp/old_value에 새 입력을 끼워 넣지 않는다. 과거 version3 public_state 정확 일치 검사를 전역적으로 끄지 않는다.

실행 지시는 [후속 개선 프롬프트](pressure-repair-execution-instructions.md)에 있다. 증거는 `work/diagnostics/pressure-review-20261126/review-results.json`이다.
