# 16팀 기술 목록·4세대 효과·표현 쟁점 검토

검토일: 2026-11-18. 단계 1~3의 정적 자료 검토 결과다. 최종 입력 속성·추가 관측 범위는 미확정이며 실제 대전·모델 학습·선택 빈도·성능·지연 측정을 수행하지 않았다.

## 검토 범위와 근거

확정된 16팀, 96개 포켓몬 세트, 384개 기술 슬롯을 원문 해시와 대조했다. 기본 기술은 80종이며 잠재파워 불꽃·풀·땅·얼음을 구분하면 83항목이다. 각 등장 위치는 팀·분할·포켓몬·기술 슬롯으로 추적한다. 잠재파워는 원문을 가져온 뒤 고정 validator가 정규화한 자기 세트의 IV로 재계산했으며 모두 위력 70이었다. 원문 파일은 수정하지 않았다.

기준 엔진은 `gen4ou`, revision `c0845f33d381402dfcb18ce324c20a94f18af075`이다. 실제 Dex 상속은 `gen4 → gen5 → gen6 → gen7 → gen8 → base`이다. gen4 파일만 읽거나 최신 세대 자료를 그대로 쓰지 않았다. 엔진의 해석된 Move 자료·상속된 콜백·공통 피해/상태 처리를 열람하고 poke-env 0.16.1과 대조했다. 출처 열은 해당 기술의 상속 경로상 선언 위치이며 모든 선언·콜백이 모든 상황에서 실행된다는 뜻은 아니다. 원본/컴파일 파일 해시와 환경은 JSON에 기록했다.

팀 명단·배정·순서·세트·규칙·교사·현재 관측 추출기는 변경하지 않았다. 교사가 효과를 활용하는지로 팀을 재선정하지 않았다. 상대 팀 원문이나 서버 내부 비공개 상태는 정책 입력으로 채택하지 않았다.

## 데이터 파일

- [기술별 CSV](validation/2026-11-18-move-catalog.csv)는 기본 속성·효과·쟁점·관련 관측과 분할별 슬롯 수를 정리한다.
- 통합 JSON과 등장 위치 CSV는 팀별 기술 구성을 포함해 로컬에 보존한다. [자료 공개 범위](../reproduction/data-availability.md#로컬-보존-자료)

공개 자료는 기술의 사실 속성, 자체 검토 주석과 원출처를 제공한다. 팀 원문의 출처와 해시는 [팀 출처표](../reproduction/team-sources.md)와 등록부에서 확인할 수 있다.

## 표현 검토용 분류

아래 분류는 필요한 표현 종류를 정리한 검토안이다. 모델 학습 난도나 구현 지원 완료를 측정한 결과가 아니다. 주 분류는 항목마다 하나지만 효과 태그는 중복된다.

| 분류 | 항목 수 | 기준 |
| --- | --- | --- |
| 기본 속성 중심 | 6 | 이 목록에서 별도 핵심 효과 태그 없이 고정 위력·타입·분류 등을 중심으로 검토 |
| 공통 효과 추가 | 53 | 능력치 변화·상태이상·회복·반동·우선도·설치·교체 등 공유 효과 항목 추가 |
| 조건·복합·특수 처리 | 24 | 위력 공식·발동 조건·도구 교환·지속/이력·호출/지연·복합 효과를 따로 검토 |

‘기본 속성 중심’도 접촉 특성, 타입 무효, 대타출동, 방어, 상태·날씨 등 공통 규칙에서 자유롭다는 뜻은 아니다. 이 분류는 전체 전투 엔진을 대체하는 효과 명세가 아니다.

## 분할별 기술 분포

| 분할 | 팀 수 | 기술 슬롯 | 고유 기술 항목 |
| --- | --- | --- | --- |
| 학습 | 8 | 192 | 72 |
| 개발 검증 | 4 | 96 | 54 |
| 최종 평가 | 4 | 96 | 52 |

- 개발 검증에 있으나 학습 팀에 없는 항목: heatwave, hiddenpowergrass, hiddenpowerground, icywind, psychic.
- 최종 평가에 있으나 학습 팀에 없는 항목: firefang, gyroball, healbell, hiddenpowergrass, reflect, rest, sleeptalk.

이 비교는 자기 팀 세트의 정적 목록이다. 학습 상대 허용 범위와 수집 조건이 미정이므로 실제 미학습 기술·관측 노출을 확정하지 않는다. 최종 평가 팀의 공개 기술 지식을 표현 범위 조사에 사용한 사실을 명시하고, 해당 팀의 승률·행동 정답으로 표현을 조정하지 않는다. 사전·스키마·새 ID 처리는 성능 평가 전에 고정해야 한다.

특히 최종 평가의 Gyro Ball·Rest·Sleep Talk·Reflect 등은 이름뿐 아니라 속도 비례 위력·자기 수면·무작위 기술 호출·장벽 효과라는 의미 차이가 있다. 단순히 새 ID를 수치 속성으로 바꾼다고 해당 효과의 행동 가치까지 학습했다는 뜻은 아니다. 학습 자료에 어떤 효과를 경험하게 할지와 미지원 효과를 어떻게 보고할지는 후속 논의 항목이다.

## 반드시 구별할 데이터 의미

- `basePower=0`: 변화기뿐 아니라 풀묶기·자이로볼·지구던지기도 포함한다. 공격 효과 없음과 동치가 아니다.
- `accuracy=true`: 통상 명중 수치 계산을 생략한다는 표기다. 방어·타입 무효·실패 조건까지 무시하는 성공 보장이 아니다. API `accuracy=1.0`은 true와 숫자 100을 합치므로 원래 의미를 보존할 필요가 있다.
- `heal=0`: Rest·Wish는 콜백에 회복 효과가 있어 API 기본 heal 값만으로 분류하면 누락된다.
- 부가효과는 대상·확률·종류를 각각 보존한다. Fire Fang/Ice Fang의 두 10% 효과를 하나의 20% 효과로 합치지 않는다. Meteor Mash의 사용자 공격 상승은 대상 방어 하락과 다르다.
- 명목 부가효과 확률·명중률·기본 위력은 현재 상태의 최종 성공률·피해량이 아니다. 특성·도구·타입·효과·DPP OU 제한 등에서 달라지거나 막힐 수 있다.
- 자기 상태/공개 관측, 상대 미공개 값, 아직 결정되지 않은 이번 턴 결과를 구분한다. 상대 교체 선택·정확한 속도·엔진 대기열을 입력하는 안은 채택하지 않는다.

## 조건·복합·특수 처리 항목

| 기술 | 확인한 4세대 효과 | 표현 쟁점 | 관련 관측 후보·공개 범위 |
| --- | --- | --- | --- |
| Explosion | 위력 250 공격과 사용자 기절. 4세대 피해 계산은 상대 방어를 절반으로 계산한다. | 일반 반동 비율이나 위력 250만으로 효과를 표현할 수 없다. 사용자 기절과 세대별 방어 보정을 구분해야 한다. | own_hp, team_remaining, damage_context — 규칙은 공개. 효과의 가치는 현재 HP·남은 팀·피해 추정에 의존한다. |
| Grass Knot | 대상 체중에 따라 위력 20/40/60/80/100/120. 체중 경계는 10/25/50/100/200 kg이다. | basePower=0은 피해 없음이 아니다. 상대 종의 공개 체중을 추가하면 이 환경의 체중별 위력을 계산할 수 있다. | target_public_species_weight — 고정 엔진의 4세대 도구·특성·기술에서 ModifyWeight 처리 항목은 발견되지 않았다. 이 환경에서는 종의 공개 체중으로 충분하며 불필요한 미공개 체중 보정을 도입하지 않는다. |
| Gyro Ball | 위력=min(150, floor(25×대상 유효 속도/사용자 유효 속도)+1). 분모는 적어도 1이다. | basePower=0을 그대로 쓰면 공격 의미가 사라진다. 속도 종족값은 유효 속도가 아니다. | own_effective_speed, opponent_speed_uncertainty, speed_boosts_status_items — 상대 정확한 속도와 미공개 보정은 알 수 없다. 공식·범주 제공과 현재 위력 추정은 다른 설계다. |
| Hidden Power Fire | 잠재파워 불꽃. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | 엔진의 공통 ID hiddenpower로 합치면 타입을 잃는다. 자기 세트의 계산값과 API 기본값을 구분한다. | own_hidden_power_type_power — 자기 세트에서 정당하게 계산 가능. 상대 미공개 개체값을 입력하지 않는다. |
| Hidden Power Grass | 잠재파워 풀. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | 엔진의 공통 ID hiddenpower로 합치면 타입을 잃는다. 자기 세트의 계산값과 API 기본값을 구분한다. | own_hidden_power_type_power — 자기 세트에서 정당하게 계산 가능. 상대 미공개 개체값을 입력하지 않는다. |
| Hidden Power Ground | 잠재파워 땅. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | 엔진의 공통 ID hiddenpower로 합치면 타입을 잃는다. 자기 세트의 계산값과 API 기본값을 구분한다. | own_hidden_power_type_power — 자기 세트에서 정당하게 계산 가능. 상대 미공개 개체값을 입력하지 않는다. |
| Hidden Power Ice | 잠재파워 얼음. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | 엔진의 공통 ID hiddenpower로 합치면 타입을 잃는다. 자기 세트의 계산값과 API 기본값을 구분한다. | own_hidden_power_type_power — 자기 세트에서 정당하게 계산 가능. 상대 미공개 개체값을 입력하지 않는다. |
| Knock Off | 4세대 위력 20. 제거 가능한 상대 도구를 제거하며 이 엔진은 이후 새 도구 획득도 막는 itemKnockedOff 상태를 설정한다. | 현대 세대의 위력·도구 보유 시 증폭을 가져오면 안 된다. 제거 가능성·도구 가치까지 평가하려면 도구/특성 지식이 관련된다. | opponent_item_known_unknown_none, item_removal_constraints, item_knocked_off_evidence — 상대 도구가 공개되지 않았다면 실제 보유 도구를 채워 넣지 않는다. |
| Leech Seed | 대상에게 지속 효과 부여. 턴 종료 때 대상 기본 최대 HP의 1/8을 피해로 주고 실제 피해에 따라 사용자 쪽 해당 슬롯의 포켓몬을 회복한다. 풀 타입 대상에게 실패한다. | 즉시 흡수 공격과 다르다. 지속 상태·교체·회복 대상 슬롯·특성/도구 보정이 관련된다. | seed_effect_presence, own_hp, opponent_public_hp, target_types, residual_effect_context — 효과 유무와 타입은 공개 범위로 다룬다. 상대 정확한 최대 HP를 공개 비율과 혼동하지 않는다. |
| Magnet Rise | 5턴 지속하는 땅 타입 면역 효과. 중력·뿌리박기 등 효과와 상호작용하며 동일 효과 재사용의 성공 조건이 있다. | 단순 능력치 상승이 아니다. 임시 면역 종류와 지속 효과가 필요하다. 공통 코드의 후속 세대 기술 참조를 4세대 사용 가능 기술로 해석하지 않는다. | temporary_immunity_effects, public_field_effects, known_elapsed_duration — 공개된 발동·종료와 경과를 이용한다. 현재 관측에 잔여 기간이 자동 제공된다고 가정하지 않는다. |
| Outrage | 위력 120 공격을 통상 2~3턴 지속하도록 행동을 구속하고 종료 시 혼란을 유발한다. 종료·중단은 상태 및 명중 결과 등과 상호작용한다. | 한 턴 공격에 대한 확률적 부가효과가 아니다. 행동 구속은 합법 후보에도 반영되지만 이후 혼란과 지속 위험은 별도 의미다. | legal_actions, locked_move_effect, confusion_effect, public_move_history_summary — 진행 중 효과와 공개 이력만 사용하며 서버 내부 난수 지속 길이를 정답으로 제공하지 않는다. |
| Payback | 기본 위력 50. 실행 시 대상에게 대기 중인 기술 행동이 없으면 위력 100으로 증가한다. 4세대에는 교체로 나온 대상에도 증가할 수 있다. | 단순 속도 비교만으로 조건을 확정할 수 없다. 위력 분기 규칙과 지금 어느 분기가 될지는 구분해야 한다. | action_order_uncertainty, speed_context — 동시 선택 단계에서 상대 행동·서버 대기열은 비공개다. |
| Protect | 우선도 +3. 해당 턴의 방어 효과. 연속 사용 성공 확률은 4세대 stall 규칙에서 1, 1/2, 1/4, 이후 최저 1/8이다. 상대의 행동이 이미 끝난 경우 등 실패 조건도 있다. | 명중률 100%나 하나의 고정 성공률로 대체할 수 없다. 연속 사용 상태와 턴 내 조건을 구분한다. | own_stall_history, public_turn_context — 자기 행동 이력은 알 수 있다. 현재 선택 시점에 아직 결정되지 않은 상대 행동 결과를 제공하지 않는다. |
| Pursuit | 기본 위력 40. 교체하는 대상을 교체 전에 공격하는 별도 처리와 위력 2배·명중 판정 변경을 가진다. | 항상 위력 80인 공격이나 높은 고정 우선도로 바꾸면 안 된다. 엔진의 교체 처리와 효과를 분리해 표현할 필요가 있다. | opponent_switch_uncertainty, public_matchup_context — 상대가 이번 턴 교체를 골랐는지는 선택 시점에 비공개다. 조건의 공개 지식을 입력하는 것과 실제 발동 여부 누출은 다르다. |
| Rapid Spin | 4세대 위력 20 공격과 자기 측 설치기·씨뿌리기·부분 구속 제거. 속도 상승은 없다. 공격이 막히거나 무효화되는 경우 제거 성공도 영향을 받는다. | 공격과 자기 측 제거의 복합 효과다. 최신 세대의 위력 50·속도 상승을 가져오면 안 된다. API 기본 속성만으로 제거 대상이 열거되지 않는다. | own_side_hazards, own_seed_trap_effects, target_types, hit_success_uncertainty — 자기 측 공개 효과는 활용 가능. 상대 특성 등 미공개 방해 요인은 불확실하게 남는다. |
| Reflect | 자기 측 물리 피해를 싱글에서 통상 절반으로 줄인다. 기본 5턴, 빛의점토 조건에서는 8턴이며 급소 등 예외가 있다. | side_condition이라는 ID만으로 감소 비율·대상 피해 분류·도구 조건이 전달되지는 않는다. | own_side_screen, known_elapsed_duration, own_item_if_duration_used — 자기 도구는 알려져 있다. 상대 효과의 정확한 지속 기간은 공개 근거와 구분한다. |
| Rest | 성공하면 HP 전부를 회복하고 자기 상태를 잠으로 바꾼다. 엔진 수면 시간은 3으로 설정되어 통상 다음 두 행동 기회에 수면이 지속된다. HP가 가득 찼거나 이미 수면인 경우 등 실패 조건이 있다. | API heal=0이어도 회복이 없는 기술이 아니다. 전회복·상태 변경·수면 비용을 함께 표현해야 한다. | own_hp, own_status, sleep_history, sleep_related_effects — 자기 상태와 행동 이력은 관측 가능. 규칙의 수면 시간과 일반 수면의 숨은 잔여 시간을 구분한다. |
| Roost | 자기 최대 HP의 1/2 회복과 해당 턴 비행 타입 제거 효과가 결합된다. | 회복량만 같다고 Recover와 동일한 효과가 아니다. 임시 타입 변화와 턴 내 행동 순서가 관련된다. | own_hp, own_current_types, temporary_type_effects, action_order_uncertainty — 자기 타입·공개 효과를 기준으로 하며 앞으로 상대가 사용할 기술을 정답으로 넣지 않는다. |
| Seismic Toss | 사용자 레벨과 같은 고정 피해. 일반 위력·공격/방어 비율 계산을 사용하지 않으며 타입 무효 등 판정은 남는다. | basePower=0을 피해 없음으로 처리하면 안 된다. damage=level과 일반 위력을 구분한다. | own_level, target_types, damage_immunity_uncertainty — 자기 레벨은 알고 있다. 상대 정확한 HP를 알아야만 규칙을 표현할 수 있는 것은 아니다. |
| Sleep Talk | 사용자가 수면일 때 사용 가능한 기술 호출기. 자기 기술 중 호출 불가 조건에 해당하는 것을 제외하고 무작위 선택한다. 4세대 Choice 고정·Encore 등에 따른 실패 처리도 있다. | 기술 하나가 하나의 고정 효과가 아니다. 수면 여부와 자기 기술 집합 및 호출 제외 규칙이 필요하다. | own_status, own_full_moveset, move_call_exclusions, choice_encore_public_context — 자기 세트는 알 수 있다. 실제 추첨 결과나 서버 난수 상태를 입력하지 않는다. |
| Substitute | 자기 최대 HP의 1/4을 소모하여 분신을 만들고 공격을 대신 받게 한다. HP가 비용 이하이거나 이미 분신이 있으면 실패한다. | 피해 기반 반동과 다르며, 분신 체력과 방어·차단 규칙이 필요하다. 효과 ID만으로 남은 분신 HP가 제공되지는 않는다. | own_hp, substitute_presence, substitute_hp_uncertainty — 자기 소모량과 공개 생성·파괴는 알 수 있으나 모든 대상의 현재 내부 분신 HP를 자동으로 알 수 있는 것은 아니다. |
| Taunt | 대상의 변화기 사용을 제한한다. 4세대 엔진은 초기 지속 카운터를 3~5 중 무작위로 정하며 적용·경과 시점을 구분해야 한다. | 효과 부여와 행동 제약이다. API 효과 열거형은 존재하나 서버의 정확한 숨은 잔여 기간을 제공하는 것은 아니다. | taunt_effect, legal_actions, known_elapsed_duration, opponent_known_moves_if_value_estimated — 공개 발동·종료와 자기 합법 후보를 이용한다. 미공개 상대 기술 전체와 숨은 지속 카운터를 보충하지 않는다. |
| Trick | 양측 도구를 교환한다. 도구의 이전 가능성·특성·양쪽 도구 부재 등에 따른 실패 조건이 있다. | 교환이라는 범주만으로 Choice 도구를 주는 전략적 의미까지 전달되지는 않는다. 도구 효과를 입력에서 제외할 경우 정보 손실을 명시해야 한다. | own_item, opponent_item_known_unknown_none, item_transfer_constraints, item_effect_knowledge — 자기 도구와 공개된 상대 정보만 사용한다. 상대 원문 세트의 도구를 읽어 채우면 안 된다. |
| Wish | 다음 턴 종료 때 같은 슬롯에 있는 포켓몬을 회복한다. 4세대는 회복받는 포켓몬의 기본 최대 HP의 1/2이며 시전자 최대 HP 기준이 아니다. | 즉시 자기 회복과 다르다. 지연·슬롯 대상·교체와 연계되며 API heal=0을 회복 없음으로 해석하면 안 된다. | pending_wish_slot, known_elapsed_duration, own_team_hp, available_switches — 자기 시전과 슬롯은 관측 가능하지만 현재 기록에 전용 pending Wish 필드가 있는지 별도로 확인해야 한다. |

## 공통 효과로 묶을 수 있는 항목과 남는 관측 쟁점

| 효과군 | 예 | 분리할 의미 / 관련 관측 |
| --- | --- | --- |
| 능력치 변화 | Swords Dance, Calm Mind, Dragon Dance, Superpower, Draco Meteor, Meteor Mash | 대상·능력치·변화량·발동 확률. 교사의 move.boosts와 API self_boost/secondary는 서로 다른 경로다. |
| 상태이상·풀죽음 | Thunder Wave, Toxic, Will-O-Wisp, Thunderbolt, Iron Head | 상태 종류·확률·대상과 면역. 상태 종류는 교사가 직접 평가하지 않으므로 추가 입력 여부를 논의한다. 풀죽음은 행동 순서와 관련된다. |
| 회복·반동·치료 | Recover, Slack Off, Soft-Boiled, Brave Bird, Refresh, Heal Bell | 회복 비율의 기준·반동의 기준·회복 대상 범위·치료 상태. Heal Bell의 팀 전체 상태는 현재 최소 교사 입력보다 넓다. |
| 설치·제거 | Stealth Rock, Spikes, Toxic Spikes, Brick Break | 설치 대상·최대 겹수·효과 종류·제거 대상. 교사는 설치 존재/자기 side_conditions의 비어 있음을 보며 겹수 가치·장벽 제거 가치를 정밀 평가하지 않는다. |
| 우선도·교체 | Aqua Jet, Bullet Punch, Extreme Speed, Roar, Whirlwind, U-turn | 기술 우선도·사용자 교체·상대 강제교체 구분. U-turn 뒤 교체는 별도 의사결정 요청과 연결되므로 행동 정의와도 대조한다. |

이 표는 관측 범위 재선정을 요구하는 목록이 아니다. 교사 관련 관측이라는 채택 원칙 아래 기존 필드에 대응시킬 것과, 기술 의미를 더 표현하려면 추가 논의가 필요한 정보를 구분하기 위한 자료다. 현재 값을 계산해 제공할지, 조건 범주만 제공할지, 효과를 생략할지는 아직 결정하지 않았다.

## 교사와 기술 효과의 관계

교사는 설치·제거 ID 분기와 자기 강화 분기를 별도로 가지며, 그 밖에는 기본 위력·타입·분류·명중률·예상 타격 수 등을 공격 점수에 사용한다. 현재 교사의 일반 점수식에는 기본 위력이 곱해지므로 풀묶기·자이로볼·지구던지기의 실제 피해 의미가 반영되지 않는다. 이 사실은 팀을 바꾸는 근거가 아니라 교사 한계와 모방학습 신호를 해석할 자료다. 기술별 직접 사용 경로는 JSON/CSV에 기록했다. 어떤 기술을 실제로 몇 번 선택했는지는 측정하지 않았다.

## 현재 Python API와 기록의 차이

83항목의 14개 기본/정적 효과 속성을 의미 대응 후 대조했다. 불일치는 0건이다. 이는 비교한 필드의 정적 일치이며 엔진 전체나 특수 효과 구현 동등성을 검증한 것이 아니다. API의 기본 crit_ratio=0과 엔진 기본 critRatio=1은 기본 급소 단계라는 의미로 대응했다.

| 구분 | 확인 결과 |
| --- | --- |
| 현재 move_snapshot 저장 | ID·타입·분류·기본 위력·명중률·예상 타격 수·PP·boosts·대상. PP는 별도의 현재 요청/추적값이지 정적 최대 PP와 다르다. |
| API 조회 가능, 현 snapshot 미저장 | priority·heal·recoil·damage·self_boost·secondary·self_switch·force_switch·side_condition·status·volatile_status·crit_ratio·flags 등. |
| API만으로 완전 의미 제공 불가 | 가변 위력 공식, Rest/Wish 회복, 도구 교환/제거 조건, Rapid Spin 제거 대상, 지속/호출/연속 사용 규칙 등. 엔진 원출처·별도 의미 표가 필요하다. |
| 편의 속성 주의 | volatile_status는 직접/자기/부가 효과를 요약할 수 있다. 효과 대상과 확률을 보존하려면 원래 구조를 대조한다. |

## 기술별 전체 검토표

기술명은 고정 엔진의 영문명을 기준으로 한다. 위력은 정적 basePower이고, 명중 `true`는 수치 100과 구분한다. 잠재파워의 실제 위력은 이 세트들에서 70이다. `학/개/최`는 기술 슬롯의 정적 등장 수이며 행동 선택 수가 아니다. 모든 행의 상세 효과·관측 후보·원출처는 통합 JSON/CSV에 있다.

| 기술 | 타입·분류 | 위력 / 명중 / 우선도 | 학/개/최 | 주 분류 | 효과 요약 | 근거 |
| --- | --- | --- | --- | --- | --- | --- |
| Agility | Psychic/Status | 0 / true / 0 | 1/1/1 | 공통 효과 추가 | 변화 기술. 자기 속도 +2단계 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L219) |
| Aqua Jet | Water/Physical | 40 / 100 / 1 | 1/0/0 | 공통 효과 추가 | 공격 기본 위력 40. 우선도 +1 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L453) |
| Aqua Tail | Water/Physical | 90 / 90 / 0 | 1/0/0 | 기본 속성 중심 | 공격 기본 위력 90. 이 검토에서 별도 핵심 효과 태그 없음. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L511) |
| Body Slam | Normal/Physical | 85 / 100 / 0 | 2/2/2 | 공통 효과 추가 | 공격 기본 위력 85. 대상 마비 (명목 30%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L80) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L1585) |
| Brave Bird | Flying/Physical | 120 / 100 / 0 | 1/0/1 | 공통 효과 추가 | 입힌 피해의 1/3 반동. 최대 HP의 일정 비율을 지불하는 기술과 구분하며 피해·특성 등에 따라 실제 반동이 달라질 수 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L160) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L1775) |
| Brick Break | Fighting/Physical | 75 / 100 / 0 | 1/0/0 | 공통 효과 추가 | 공격과 상대 측 Reflect/Light Screen 제거. 제거 여부의 가치를 판단하려면 상대 측 장벽 상태가 관련된다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L1822) |
| Bullet Punch | Steel/Physical | 40 / 100 / 1 | 4/1/0 | 공통 효과 추가 | 공격 기본 위력 40. 우선도 +1 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L1991) |
| Calm Mind | Psychic/Status | 0 / true / 0 | 2/1/2 | 공통 효과 추가 | 변화 기술. 자기 특수공격 +1단계, 특수방어 +1단계 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L2136) |
| Close Combat | Fighting/Physical | 120 / 100 / 0 | 1/1/0 | 공통 효과 추가 | 공격 기본 위력 120. 자기 방어 -1단계, 특수방어 -1단계 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L2571) |
| Crunch | Dark/Physical | 80 / 100 / 0 | 4/1/1 | 공통 효과 추가 | 공격 기본 위력 80. 대상 방어 -1단계 (명목 20%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L3206) |
| Draco Meteor | Dragon/Special | 140 / 90 / 0 | 1/1/0 | 공통 효과 추가 | 공격 기본 위력 140. 자기 특수공격 -2단계 | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L186) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4005) |
| Dragon Dance | Dragon/Status | 0 / true / 0 | 4/2/2 | 공통 효과 추가 | 변화 기술. 자기 공격 +1단계, 속도 +1단계 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4103) |
| Dragon Pulse | Dragon/Special | 90 / 100 / 0 | 2/0/3 | 기본 속성 중심 | 공격 기본 위력 90. 이 검토에서 별도 핵심 효과 태그 없음. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L190) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4166) |
| Drill Peck | Flying/Physical | 80 / 100 / 0 | 1/0/0 | 기본 속성 중심 | 공격 기본 위력 80. 이 검토에서 별도 핵심 효과 태그 없음. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4270) |
| Earth Power | Ground/Special | 90 / 100 / 0 | 2/1/1 | 공통 효과 추가 | 공격 기본 위력 90. 대상 특수방어 -1단계 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4374) |
| Earthquake | Ground/Physical | 100 / 100 / 0 | 10/5/8 | 기본 속성 중심 | 공격 기본 위력 100. 이 검토에서 별도 핵심 효과 태그 없음. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4393) |
| Explosion | Normal/Physical | 250 / 100 / 0 | 6/3/5 | 조건·복합·특수 처리 | 위력 250 공격과 사용자 기절. 4세대 피해 계산은 상대 방어를 절반으로 계산한다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L4969) |
| Extreme Speed | Normal/Physical | 80 / 100 / 1 | 1/0/1 | 공통 효과 추가 | 4세대 우선도 +1. 후속 세대의 +2를 적용하지 않는다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L442) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5022) |
| Fire Blast | Fire/Special | 120 / 85 / 0 | 2/2/1 | 공통 효과 추가 | 공격 기본 위력 120. 대상 화상 (명목 10%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L235) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5324) |
| Fire Fang | Fire/Physical | 65 / 95 / 0 | 0/0/1 | 공통 효과 추가 | 화상 10%와 풀죽음 10%는 각각의 부가효과 항목이다. 하나의 효과나 단일 20% 확률로 합치지 않는다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5341) |
| Fire Punch | Fire/Physical | 75 / 100 / 0 | 4/1/1 | 공통 효과 추가 | 공격 기본 위력 75. 대상 화상 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5445) |
| Flamethrower | Fire/Special | 95 / 100 / 0 | 1/0/0 | 공통 효과 추가 | 공격 기본 위력 95. 대상 화상 (명목 10%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L250) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5611) |
| Flash Cannon | Steel/Special | 80 / 100 / 0 | 1/1/1 | 공통 효과 추가 | 공격 기본 위력 80. 대상 특수방어 -1단계 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5681) |
| Focus Blast | Fighting/Special | 120 / 70 / 0 | 1/1/1 | 공통 효과 추가 | 공격 기본 위력 120. 대상 특수방어 -1단계 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L5955) |
| Grass Knot | Grass/Special | 0 / 100 / 0 | 4/1/0 | 조건·복합·특수 처리 | 대상 체중에 따라 위력 20/40/60/80/100/120. 체중 경계는 10/25/50/100/200 kg이다. | [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L274) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L7540) |
| Gyro Ball | Steel/Physical | 0 / 100 / 0 | 0/0/1 | 조건·복합·특수 처리 | 위력=min(150, floor(25×대상 유효 속도/사용자 유효 속도)+1). 분모는 적어도 1이다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L340) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8050) |
| Haze | Ice/Status | 0 / true / 0 | 2/1/0 | 공통 효과 추가 | 양측 출전 포켓몬의 능력치 변화 단계를 초기화한다. 이 고정 엔진은 Focus Energy 일시 효과도 제거한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L612) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8159) |
| Heal Bell | Normal/Status | 0 / true / 0 | 0/0/1 | 공통 효과 추가 | 자기 편 팀의 주요 상태이상을 회복한다. 4세대 소리방음 특성 예외가 있다. 대상은 출전 포켓몬 하나에 한정되지 않는다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L622) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L349) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L303) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8243) |
| Heat Wave | Fire/Special | 100 / 90 / 0 | 0/1/0 | 공통 효과 추가 | 공격 기본 위력 100. 대상 화상 (명목 10%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L374) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8519) |
| Hidden Power Fire | Fire/Special | 70 / 100 / 0 | 3/1/1 | 조건·복합·특수 처리 | 잠재파워 불꽃. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L382) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L376) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8631) |
| Hidden Power Grass | Grass/Special | 70 / 100 / 0 | 0/1/1 | 조건·복합·특수 처리 | 잠재파워 풀. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L382) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L376) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8631) |
| Hidden Power Ground | Ground/Special | 70 / 100 / 0 | 0/1/0 | 조건·복합·특수 처리 | 잠재파워 땅. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L382) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L376) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8631) |
| Hidden Power Ice | Ice/Special | 70 / 100 / 0 | 5/1/3 | 조건·복합·특수 처리 | 잠재파워 얼음. 타입·위력은 개체값에 의존하며 이 목록의 실제 세트는 위력 70이다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L382) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L376) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L8631) |
| Ice Beam | Ice/Special | 95 / 100 / 0 | 3/1/3 | 공통 효과 추가 | 공격 기본 위력 95. 대상 얼음 (명목 10%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L471) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9304) |
| Ice Fang | Ice/Physical | 65 / 95 / 0 | 1/2/0 | 공통 효과 추가 | 얼음 10%와 풀죽음 10%는 각각의 부가효과 항목이다. 하나의 효과나 단일 20% 확률로 합치지 않는다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9349) |
| Ice Punch | Ice/Physical | 75 / 100 / 0 | 1/2/2 | 공통 효과 추가 | 공격 기본 위력 75. 대상 얼음 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9389) |
| Icy Wind | Ice/Special | 55 / 95 / 0 | 0/1/0 | 공통 효과 추가 | 공격 기본 위력 55. 대상 속도 -1단계 (명목 100%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9472) |
| Iron Head | Steel/Physical | 80 / 100 / 0 | 3/2/2 | 공통 효과 추가 | 공격 기본 위력 80. 대상 풀죽음 (명목 30%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9724) |
| Knock Off | Dark/Physical | 20 / 100 / 0 | 2/1/1 | 조건·복합·특수 처리 | 4세대 위력 20. 제거 가능한 상대 도구를 제거하며 이 엔진은 이후 새 도구 획득도 막는 itemKnockedOff 상태를 설정한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L718) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L485) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L9961) |
| Lava Plume | Fire/Special | 80 / 100 / 0 | 1/0/0 | 공통 효과 추가 | 공격 기본 위력 80. 대상 화상 (명목 30%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L10108) |
| Leech Seed | Grass/Status | 0 / 90 / 0 | 2/0/0 | 조건·복합·특수 처리 | 대상에게 지속 효과 부여. 턴 종료 때 대상 기본 최대 HP의 1/8을 피해로 주고 실제 피해에 따라 사용자 쪽 해당 슬롯의 포켓몬을 회복한다. 풀 타입 대상에게 실패한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L737) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L10204) |
| Magnet Rise | Electric/Status | 0 / true / 0 | 1/0/0 | 조건·복합·특수 처리 | 5턴 지속하는 땅 타입 면역 효과. 중력·뿌리박기 등 효과와 상호작용하며 동일 효과 재사용의 성공 조건이 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L831) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L10855) |
| Meteor Mash | Steel/Physical | 100 / 85 / 0 | 2/1/1 | 공통 효과 추가 | 공격 기본 위력 100. 자기 공격 +1단계 (명목 20%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L558) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L11765) |
| Outrage | Dragon/Physical | 120 / 100 / 0 | 2/0/2 | 조건·복합·특수 처리 | 위력 120 공격을 통상 2~3턴 지속하도록 행동을 구속하고 종료 시 혼란을 유발한다. 종료·중단은 상태 및 명중 결과 등과 상호작용한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L999) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L13079) |
| Overheat | Fire/Special | 140 / 90 / 0 | 1/1/0 | 공통 효과 추가 | 공격 기본 위력 140. 자기 특수공격 -2단계 | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L605) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L13107) |
| Payback | Dark/Physical | 50 / 100 / 0 | 2/0/1 | 조건·복합·특수 처리 | 기본 위력 50. 실행 시 대상에게 대기 중인 기술 행동이 없으면 위력 100으로 증가한다. 4세대에는 교체로 나온 대상에도 증가할 수 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1003) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L13183) |
| Protect | Normal/Status | 0 / true / 3 | 9/2/3 | 조건·복합·특수 처리 | 우선도 +3. 해당 턴의 방어 효과. 연속 사용 성공 확률은 4세대 stall 규칙에서 1, 1/2, 1/4, 이후 최저 1/8이다. 상대의 행동이 이미 끝난 경우 등 실패 조건도 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1040) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L13958) |
| Psychic | Psychic/Special | 90 / 100 / 0 | 0/1/0 | 공통 효과 추가 | 공격 기본 위력 90. 대상 특수방어 -1단계 (명목 10%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14038) |
| Pursuit | Dark/Physical | 40 / 100 / 0 | 3/2/0 | 조건·복합·특수 처리 | 기본 위력 40. 교체하는 대상을 교체 전에 공격하는 별도 처리와 위력 2배·명중 판정 변경을 가진다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1063) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L746) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14366) |
| Rapid Spin | Normal/Physical | 20 / 100 / 0 | 3/1/1 | 조건·복합·특수 처리 | 4세대 위력 20 공격과 자기 측 설치기·씨뿌리기·부분 구속 제거. 속도 상승은 없다. 공격이 막히거나 무효화되는 경우 제거 성공도 영향을 받는다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1103) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L772) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14691) |
| Recover | Normal/Status | 0 / true / 0 | 6/2/2 | 공통 효과 추가 | 변화 기술. 자기 최대 HP의 1/2 회복 | [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L569) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14803) |
| Reflect | Psychic/Status | 0 / true / 0 | 0/0/1 | 조건·복합·특수 처리 | 자기 측 물리 피해를 싱글에서 통상 절반으로 줄인다. 기본 5턴, 빛의점토 조건에서는 8턴이며 급소 등 예외가 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1126) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L703) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14839) |
| Refresh | Normal/Status | 0 / true / 0 | 1/0/0 | 공통 효과 추가 | 자기 독·맹독·마비·화상을 회복한다. 수면·얼음은 회복하지 않는다. | [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L781) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14912) |
| Rest | Psychic/Status | 0 / true / 0 | 0/0/1 | 조건·복합·특수 처리 | 성공하면 HP 전부를 회복하고 자기 상태를 잠으로 바꾼다. 엔진 수면 시간은 3으로 설정되어 통상 다음 두 행동 기회에 수면이 지속된다. HP가 가득 찼거나 이미 수면인 경우 등 실패 조건이 있다. | [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L577) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L14954) |
| Roar | Normal/Status | 0 / 100 / -6 | 3/0/2 | 공통 효과 추가 | 우선도 -6, 명중 100인 상대 강제교체. 교체 가능한 상대가 없는 경우나 기술·특성 등의 방해 조건에서 실패할 수 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1166) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L722) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L15154) |
| Rock Slide | Rock/Physical | 75 / 90 / 0 | 2/0/0 | 공통 효과 추가 | 공격 기본 위력 75. 대상 풀죽음 (명목 30%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L15236) |
| Roost | Flying/Status | 0 / true / 0 | 6/1/2 | 조건·복합·특수 처리 | 자기 최대 HP의 1/2 회복과 해당 턴 비행 타입 제거 효과가 결합된다. | [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L589) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L15424) |
| Seed Flare | Grass/Special | 120 / 85 / 0 | 1/0/0 | 공통 효과 추가 | 공격 기본 위력 120. 대상 특수방어 -2단계 (명목 40%) | [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L827) · [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L601) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L15968) |
| Seismic Toss | Fighting/Physical | 0 / 100 / 0 | 2/1/2 | 조건·복합·특수 처리 | 사용자 레벨과 같은 고정 피해. 일반 위력·공격/방어 비율 계산을 사용하지 않으며 타입 무효 등 판정은 남는다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L15987) |
| Shadow Ball | Ghost/Special | 80 / 100 / 0 | 2/2/2 | 공통 효과 추가 | 공격 기본 위력 80. 대상 특수방어 -1단계 (명목 20%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L16016) |
| Slack Off | Normal/Status | 0 / true / 0 | 1/2/1 | 공통 효과 추가 | 변화 기술. 자기 최대 HP의 1/2 회복 | [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L625) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L16805) |
| Sleep Talk | Normal/Status | 0 / true / 0 | 0/0/2 | 조건·복합·특수 처리 | 사용자가 수면일 때 사용 가능한 기술 호출기. 자기 기술 중 호출 불가 조건에 해당하는 것을 제외하고 무작위 선택한다. 4세대 Choice 고정·Encore 등에 따른 실패 처리도 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1227) · [gen6](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen6/moves.ts#L113) · [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L629) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L16862) |
| Sludge Bomb | Poison/Special | 90 / 100 / 0 | 1/0/0 | 공통 효과 추가 | 공격 기본 위력 90. 대상 독 (명목 30%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L16916) |
| Soft-Boiled | Normal/Status | 0 / true / 0 | 2/1/2 | 공통 효과 추가 | 변화 기술. 자기 최대 HP의 1/2 회복 | [gen8](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen8/moves.ts#L637) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L17205) |
| Spikes | Ground/Status | 0 / true / 0 | 2/1/2 | 공통 효과 추가 | 상대 측 최대 3겹 설치. 접지한 교체 대상에 최대 HP의 1/8, 1/6, 1/4 피해. 타입·특성 등 접지/피해 예외가 관련된다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1263) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L17496) |
| Stealth Rock | Rock/Status | 0 / true / 0 | 8/4/4 | 공통 효과 추가 | 상대 측 1회 설치. 교체 시 기본 최대 HP의 1/8에 바위 상성을 반영한 피해. Spikes처럼 겹수별 증가하지 않는다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1281) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L17810) |
| Stone Edge | Rock/Physical | 100 / 80 / 0 | 2/2/0 | 공통 효과 추가 | 높은 급소 단계(엔진 critRatio=2). 확정 급소가 아니며 최종 급소 확률은 다른 효과와 함께 결정된다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18092) |
| Substitute | Normal/Status | 0 / true / 0 | 1/1/1 | 조건·복합·특수 처리 | 자기 최대 HP의 1/4을 소모하여 분신을 만들고 공격을 대신 받게 한다. HP가 비용 이하이거나 이미 분신이 있으면 실패한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1305) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L850) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18300) |
| Superpower | Fighting/Physical | 120 / 100 / 0 | 2/2/2 | 공통 효과 추가 | 공격 기본 위력 120. 자기 공격 -1단계, 방어 -1단계 | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18473) |
| Surf | Water/Special | 95 / 100 / 0 | 5/3/1 | 기본 속성 중심 | 공격 기본 위력 95. 이 검토에서 별도 핵심 효과 태그 없음. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L895) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18522) |
| Swords Dance | Normal/Status | 0 / true / 0 | 4/0/0 | 공통 효과 추가 | 변화 기술. 자기 공격 +2단계 | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L909) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18687) |
| Taunt | Dark/Status | 0 / 100 / 0 | 5/4/2 | 조건·복합·특수 처리 | 대상의 변화기 사용을 제한한다. 4세대 엔진은 초기 지속 카운터를 3~5 중 무작위로 정하며 적용·경과 시점을 구분해야 한다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1401) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L18970) |
| Thunderbolt | Electric/Special | 95 / 100 / 0 | 6/5/4 | 공통 효과 추가 | 공격 기본 위력 95. 대상 마비 (명목 10%) | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L935) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L19463) |
| Thunder Wave | Electric/Status | 0 / 100 / 0 | 7/5/3 | 공통 효과 추가 | 4세대 명중 100의 마비 부여. 현재 세대와 달리 전기 타입이라는 이유만으로 마비 면역을 부여하지 않는다. 땅 타입 등의 무효 판정은 남는다. | [gen6](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen6/moves.ts#L160) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L19587) |
| Toxic | Poison/Status | 0 / 85 / 0 | 2/0/1 | 공통 효과 추가 | 4세대 명중 85의 맹독 부여. 독 타입 사용자의 현대 세대 필중 규칙을 적용하지 않는다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1440) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L939) · [gen7](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen7/moves.ts#L1031) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L19729) |
| Toxic Spikes | Poison/Status | 0 / true / 0 | 3/0/0 | 공통 효과 추가 | 상대 측 최대 2겹 설치. 접지한 대상에 1겹 독·2겹 맹독. 접지한 독 타입은 제거하며 강철·특성 등 예외가 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1444) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L19745) |
| Trick | Psychic/Status | 0 / 100 / 0 | 3/4/1 | 조건·복합·특수 처리 | 양측 도구를 교환한다. 도구의 이전 가능성·특성·양쪽 도구 부재 등에 따른 실패 조건이 있다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L19861) |
| U-turn | Bug/Physical | 70 / 100 / 0 | 3/4/0 | 공통 효과 추가 | 공격 후 자기 교체 효과. 일반 교체와 달리 기술 행동에서 시작한다. 교체 후보가 없다면 교체 효과가 제한된다. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20264) |
| Waterfall | Water/Physical | 80 / 100 / 0 | 3/2/1 | 공통 효과 추가 | 공격 기본 위력 80. 대상 풀죽음 (명목 20%) | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20484) |
| Whirlwind | Normal/Status | 0 / 100 / -6 | 1/0/0 | 공통 효과 추가 | 우선도 -6, 명중 100인 상대 강제교체. 교체 가능한 상대가 없는 경우나 기술·특성 등의 방해 조건에서 실패할 수 있다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1514) · [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L985) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20756) |
| Will-O-Wisp | Fire/Status | 0 / 75 / 0 | 1/1/0 | 공통 효과 추가 | 4세대 명중 75의 화상 부여. 상태이상 중복·타입/특성 면역 등 성공 조건은 별도다. | [gen5](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen5/moves.ts#L1000) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20883) |
| Wing Attack | Flying/Physical | 60 / 100 / 0 | 1/0/0 | 기본 속성 중심 | 공격 기본 위력 60. 이 검토에서 별도 핵심 효과 태그 없음. | [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20898) |
| Wish | Normal/Status | 0 / true / 0 | 2/1/2 | 조건·복합·특수 처리 | 다음 턴 종료 때 같은 슬롯에 있는 포켓몬을 회복한다. 4세대는 회복받는 포켓몬의 기본 최대 HP의 1/2이며 시전자 최대 HP 기준이 아니다. | [gen4](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts#L1518) · [base](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts#L20911) |

## 검증·해석의 한계와 다음 논의

검사 항목: all_16_source_hashes_match_catalog=True / all_83_have_source_and_review_class=True / all_83_times_14_core_api_fields_agree=True / four_hidden_power_types_preserved=True / all_selected_hidden_power_powers_70=True / rapid_spin_gen4_20_no_speed_boost=True / extreme_speed_gen4_priority_1=True / variable_and_fixed_damage_not_classed_basic=True / no_gen4_modify_weight_entries=True.

팀 원문 해시·16팀의 8/4/4 배정·384슬롯·출처 연결·4종 잠재파워 보존과 실제 위력·API 14항목 대조를 확인했다. 조건부 효과의 실제 대전 작동 검증은 수행하지 않았다.

다음에는 ① 공통 효과 속성의 포함 범위 ② 조건부 기술을 조건 범주로 표현할지 관측 기반 추정치를 만들지 ③ 도구·상태·지속 정보와 연결되는 항목의 지원/단순화/미지원 범위를 논의할 수 있다. 모든 효과를 입력에 넣기로 확정한 자료가 아니다.

## 재현과 원출처

```powershell
node scripts/review-team-moves.cjs
uv run --all-extras --locked --cache-dir work/uv-cache python scripts/review_move_api.py
uv run --all-extras --locked --cache-dir work/uv-cache python scripts/summarize_move_review.py
```

스크립트는 기존 로컬 팀 원문과 복원된 고정 엔진·가상환경을 읽는다. 외부 원문 다운로드·팀 수정·대전·학습·정책 변경을 수행하지 않는다. 함수 본문을 포함한 작업용 추출본은 Git 제외 `work/move-review/`에만 둔다.

- [확정 사항](decisions.md): 16팀·현재 분할·관측 원칙.
- [관측 설계](observation-design.md): 교사 의존성과 단계 1~3 검토 계획.
- [고정 엔진 기술 자료](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts): 기술별 상속 선언은 전체 표와 JSON의 링크를 따른다.
- [공통 피해 계산](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/sim/battle-actions.ts#L1765): 4세대 Explosion 방어 보정.
- [잠재파워 계산](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/sim/dex.ts#L324): 자기 세트의 실제 타입·위력.
- [4세대 상태/연속 방어 규칙](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/conditions.ts): 수면·마비·stall 등. 공통 lockedmove와 상속된 상태 처리도 함께 검토했다.
- poke-env: 프로젝트 `.venv/Lib/site-packages/poke_env/battle/move.py`와 gen4 자료. 버전·자료 해시는 통합 JSON에 보존한다. [라이선스·외부 코드](../THIRD_PARTY.md).
