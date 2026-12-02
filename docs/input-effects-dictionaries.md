# 효과·조건·관계 사전과 인자 배치표 — v0.4

이 부록은 scripts/compile-input-effects.cjs로 생성한다. 설명/구현 범위는 input-effects-spec.md를 따른다.

## 레코드 내부 논리 필드 순서

### EFFECT

| 위치 | 필드 | 자료형/사전 | 단위·변환 | 의미 |
|---|---|---|---|---|
| 0 | effect_kind | category: effect_kind | 범주/참조 | 효과의 공통 작동 종류 |
| 1 | operation | category: operation | 범주/참조 | 유일한 연산 필드 |
| 2 | source_ref | reference | 범주/참조 | 출처 또는 규칙 보유자 |
| 3 | target_ref | reference | 범주/참조 | 현재 특정할 수 있는 대상; 사건 역할이면 비해당 |
| 4 | target_scope | category: target_scope | 범주/참조 | 대상 범위/사건 역할 |
| 5 | trigger | category: trigger | 범주/참조 | 발동 사건 |
| 6 | timing | category: timing | 범주/참조 | 처리 단계 |
| 7 | lifecycle_phase | category: lifecycle_phase | 범주/참조 | 부여/활성 생애 단계 |
| 8 | nominal_probability | number | probability; /1 | 해당 발동 경로의 명목 확률 |
| 9 | numeric_value | number | by_effect_kind; /by_effect_kind | 선정 계수/PP 비용 |
| 10 | condition_ref | reference | 범주/참조 | 원자 조건 또는 조건 묶음 |
| 11 | argument_refs | reference | 범주/참조 | 가변 참조 집합 SET |
| 12 | selection_rule | category: selection_rule | 범주/참조 | 호출/교체/구속 선택 규칙 |
| 13 | stage_delta | vector: [atk, def, spa, spd, spe, accuracy, evasion] | stages; /6 | 명목 단계 변화 |
| 14 | stat_filter | vector: [atk, def, spa, spd, spe, accuracy, evasion] | boolean; /1 | 제한/초기화할 단계 종류 |
| 15 | hp_effect_kind | category: hp_effect_kind | 범주/참조 | 회복/반동/비용/기절 구별 |
| 16 | basis_ref | category: basis_ref | 범주/참조 | HP 계산 기준 역할; 직접 객체 번호가 아님 |
| 17 | basis_measure | category: basis_measure | 범주/참조 | 기준 수치 종류 |
| 18 | ratio_rule | category: ratio_rule | 범주/참조 | 고정 비율/공개 타입 상성 배율 결합 |
| 19 | ratio | number | ratio; /1 | HP 비율 |
| 20 | nominal_hp_amount | number | HP; /100 | 규칙상 HP량 |
| 21 | current_hp_limited_heal | number | HP; /100 | 현재 결손 HP 한도만 반영한 회복량 |
| 22 | status_scope | category: status_scope | 범주/참조 | 주요 상태/일시 상태 |
| 23 | status_kind | category: status_kind | 범주/참조 | 부여/제거할 상태 종류 |
| 24 | cure_set | vector: [BRN, PAR, PSN, TOX, SLP, FRZ] | boolean; /1 | 주요 상태 치료 집합 |
| 25 | side_effect_kind | category: side_effect_kind | 범주/참조 | 진영/슬롯 효과 종류 |
| 26 | layer_delta | number | layers; /3 | 요청 겹수 증가 |
| 27 | layer_count | number | layers; /3 | 규칙의 겹수 기준 |
| 28 | layer_cap | number | layers; /3 | 최대 겹수 |
| 29 | duration_rule | category: duration_rule | 범주/참조 | 지속/예약 수치의 의미 |
| 30 | duration_lower | number | duration_rule_dependent; /5 | 명목 지속/카운터 하한 |
| 31 | duration_upper | number | duration_rule_dependent; /5 | 명목 지속/카운터 상한 |
| 32 | expiry_turn_offset | number | turns; /5 | 현재 기준 예정 해소 차이 |
| 33 | expiry_lower | number | turns; /5 | 예정 해소 차이 하한 |
| 34 | expiry_upper | number | turns; /5 | 예정 해소 차이 상한 |
| 35 | expiry_phase | category: expiry_phase | 범주/참조 | 해소 단계 |
| 36 | move_category_filter | category: category | 범주/참조 | 기술 분류 조건 |
| 37 | type_filter | category: move_type | 범주/참조 | 타입 조건/변경/면역 |
| 38 | flag_filter | category: selected_flag | 범주/참조 | 선정 기술 속성 조건 |
| 39 | accuracy_mode | category: accuracy_mode | 범주/참조 | 조건부로 변경되는 기술의 명중 판정 방식; 명목 명중률과 구별 |

### CONDITION

| 위치 | 필드 | 자료형/사전 | 단위·변환 | 의미 |
|---|---|---|---|---|
| 0 | condition_kind | category: condition_kind | 범주/참조 | 원자/AND/OR 구별 |
| 1 | subject_role | category: subject_role | 범주/참조 | 검사 주체 역할 |
| 2 | subject_ref | reference | 범주/참조 | 현재 특정할 수 있는 주체/규칙 정의 |
| 3 | property | category: predicate_property | 범주/참조 | 검사 속성 |
| 4 | comparator | category: comparator | 범주/참조 | 비교 연산 |
| 5 | expected_category | category: expected_category | 범주/참조 | 범주 요구 값 |
| 6 | expected_numeric | number | by_property; /by_property | 수치/boolean 요구 값 |
| 7 | argument_refs | reference | 범주/참조 | AND/OR의 조건 집합 SET |

### RELATION

| 위치 | 필드 | 자료형/사전 | 단위·변환 | 의미 |
|---|---|---|---|---|
| 0 | relation_kind | category: relation_kind | 범주/참조 | 방향과 연결 의미 |
| 1 | source_ref | reference | 범주/참조 | 출발 대상 |
| 2 | target_ref | reference | 범주/참조 | 도착 대상 |

## 효과 종류별 허용 연산·인자

| 종류 | 허용 연산 | 종류별 인자 |
|---|---|---|
| STAT_STAGE | ADD_STAGES, RESET_STAGES, BLOCK | stage_delta, stat_filter |
| HP | HEAL, DAMAGE, RECOIL, HP_COST, FAINT, REPLACE | hp_effect_kind, basis_ref, basis_measure, ratio_rule, ratio, nominal_hp_amount, current_hp_limited_heal, type_filter |
| STATUS | APPLY, CURE, REPLACE, REMOVE | status_scope, status_kind, cure_set, duration_rule, duration_lower, duration_upper, expiry_turn_offset, expiry_lower, expiry_upper, expiry_phase |
| SIDE_EFFECT | ADD_LAYER, SET_PRESENT, REMOVE | side_effect_kind, layer_delta, layer_count, layer_cap, duration_rule, duration_lower, duration_upper, expiry_turn_offset, expiry_lower, expiry_upper, expiry_phase |
| BLOCK | BLOCK | flag_filter, status_scope, status_kind |
| DAMAGE_RECEIVER | REDIRECT_DAMAGE | status_scope, status_kind |
| ACTION_RESTRICTION | DISABLE_SELECTION, PREVENT_EXECUTION, PREVENT_SWITCH | move_category_filter, type_filter |
| TYPE_IMMUNITY | GRANT | type_filter |
| TYPE_CHANGE | REMOVE | type_filter, duration_rule, duration_lower, duration_upper, expiry_turn_offset, expiry_lower, expiry_upper, expiry_phase |
| MOVE_LOCK | LOCK | selection_rule, duration_rule, duration_lower, duration_upper, expiry_turn_offset, expiry_lower, expiry_upper, expiry_phase |
| ITEM_CHANGE | SWAP, REMOVE, BLOCK_ACQUISITION, CONSUME | 공통 머리만 사용 |
| MOVE_CALL | CALL | selection_rule |
| SWITCH | SWITCH, INTERCEPT | selection_rule |
| MOVE_ATTRIBUTE | SET | accuracy_mode |
| EFFECT_CONTROL | REJECT_APPLICATION, REMOVE_EFFECT | 공통 머리만 사용 |
| SECONDARY_PROBABILITY_MODIFIER | MULTIPLY | numeric_value |
| DAMAGE_MODIFIER | MULTIPLY | numeric_value, move_category_filter |
| DEFENSE_FOR_DAMAGE_MODIFIER | MULTIPLY | numeric_value |
| PP_COST | SET, ADD | numeric_value |
| DURATION_RULE | SET | duration_rule, duration_lower, duration_upper, expiry_turn_offset, expiry_lower, expiry_upper, expiry_phase |

## 조건 속성의 의미·값 영역

| 속성 | 요구 값 영역 | 변환 | 의미 |
|---|---|---|---|
| GROUNDED | number / boolean | /1 | 사건 진입 개체의 접지 여부 |
| LAYERS | number / layers | /3 | 연결한 진영 효과의 겹수 |
| HAS_TYPE | TYPE_POISON, TYPE_GRASS, TYPE_STEEL, TYPE_FLYING | 범주 ID | 주체가 해당 타입을 가지는지 |
| MOVE_CATEGORY | CATEGORY_PHYSICAL, CATEGORY_STATUS | 범주 ID | 사건 기술의 분류 |
| MOVE_TYPE | TYPE_FIRE, TYPE_GROUND | 범주 ID | 사건 기술의 타입 |
| MOVE_FLAG | FLAG_PROTECT_BLOCKABLE, FLAG_BYPASSES_SUBSTITUTE, FLAG_MAKES_CONTACT | 범주 ID | 선정한 기술 속성의 존재 |
| STATUS_IS | STATUS_BRN, STATUS_PAR, STATUS_PSN, STATUS_TOX, STATUS_SLP, STATUS_FRZ | 범주 ID | 주요 상태 종류 |
| VOLATILE_PRESENT | STATE_SUBSTITUTE, STATE_CONFUSION, STATE_CHOICE_LOCK, STATE_ENCORE, STATE_INGRAIN | 범주 ID | 지정한 일시 상태의 존재 |
| RELATED_STATE_PRESENT | number / boolean | /1 | 참조한 정의에 해당하는 현재 상태의 존재 |
| CRITICAL_HIT | number / boolean | /1 | 해당 피해 사건의 급소 여부 |
| SCREEN_BYPASSED | number / boolean | /1 | 해당 사건에서 장벽을 우회하는 경로 |
| HOLDER_ALIVE | number / boolean | /1 | 효과 보유자의 생존 |
| SWITCH_AVAILABLE | number / boolean | /1 | 해당 주체의 교체 가능 경로 |
| ATTACK_PATH_SUCCEEDED | number / boolean | /1 | 공격 후 효과를 처리하는 경로에 도달했는지; 양수 HP 피해와 다름 |
| ACTUAL_DAMAGE_POSITIVE | number / boolean | /1 | 사건의 실제 피해가 양수인지 |
| HP_COST_PAYABLE | number / boolean | /1 | 해당 비용 규칙의 지불 조건; 실제 실행 전 공개 HP와 규칙에 의해 결정 |
| HP_FULL | number / boolean | /1 | 주체 HP가 최대치인지 |
| GRAVITY_ACTIVE | number / boolean | /1 | 중력의 현재/사건 시점 활성 |
| ABILITY_GROUND_IMMUNITY | number / boolean | /1 | 전자부유 부여를 거절하는 부유 특성의 면역 경로; 숨은 보유 사실은 제공하지 않음 |
| SCREEN_DURATION_EXTENDED | number / boolean | /1 | 장벽 지속 연장의 도구 조건; 현재 적용 여부와 규칙 자체를 구별 |
| DURATION_EXPIRED | number / boolean | /1 | 상태의 만료 사건 |
| HISTORY_DEPENDENT_SUCCESS | number / boolean | /1 | 연속 사용 등 이력 의존 통과 경로; 정확 확률/평가값은 입력하지 않음 |
| ACTION_REMAINS | number / boolean | /1 | 방어 기술의 준비 단계에서 해당 턴 남은 행동이 있는지 |
| ITEM_TRANSFER_ALLOWED | number / boolean | /1 | 고정 엔진이 정한 도구 이동 허용 경로; 전체 예외를 새로 열거하지 않음 |
| ITEM_PRESENT | number / boolean | /1 | 해당 보유자의 도구 존재 |
| CALL_POOL_NONEMPTY | number / boolean | /1 | 현재 자기 기술로 계산한 합법 호출 집합이 비어 있지 않음 |
| EXTERNAL_SOURCE | number / boolean | /1 | 주체가 아닌 외부 출처의 사건 |
| NEGATIVE_STAT_CHANGE | number / boolean | /1 | 사건에 음수 단계 변화가 포함됨 |
| MAJOR_STATUS_PRESENT | number / boolean | /1 | 기절을 제외한 주요 상태 존재 |
| INDIRECT_DAMAGE | number / boolean | /1 | Move 직접 피해가 아닌 피해 원인 |
| SOURCE_IS_TOXIC_SPIKES | number / boolean | /1 | 상태 부여 원인이 독압정인지 |
| DRAIN_OR_SEED_HEAL | number / boolean | /1 | 흡수/씨뿌리기 회복 경로 |
| PRESSURE_TARGET_PATH | number / boolean | /1 | 압박 대상/실제 PP 지불 기술을 정한 엔진 경로 |
| SECONDARY_CHANCE_PRESENT | number / boolean | /1 | 관련 기술에 보정할 부가효과 명목 확률이 존재 |
| POST_MOVE_RECOIL_ELIGIBLE | number / boolean | /1 | 선정한 생명의구슬의 대타/피해 처리 경로에서 부착되는 반동 표지; 실제 표지 값은 제공하지 않음 |
| STATE_COUNTER | number / internal_counter | /5 | 정의한 상태의 내부 카운터 비교 요구 값; 숨은 현재 카운터는 입력하지 않음 |
| CHOICE_ITEM_ACTIVE | number / boolean | /1 | 해당 사건에서 구속을 유지하는 선택 도구 조건 |
| SWITCHING | number / boolean | /1 | 해당 사건에서 상대가 교체하는 경로; 미래 선택 사실은 제공하지 않음 |

## 관계 의미와 허용 끝점

| 관계 | 출발 | 도착 | 의미 |
|---|---|---|---|
| RULE_OF | EFFECT | EFFECT | 정의된 상태가 활성인 동안의 작동 규칙 |
| APPLICATION_GUARD_OF | EFFECT | EFFECT | 해당 상태 부여 시도에 대한 거절 규칙 |
| REQUIRES_SUCCESS_OF | EFFECT | EFFECT | 출발 효과는 도착 효과 성공 뒤 수행 |
| USES_ACTUAL_AMOUNT_OF | EFFECT | EFFECT | 도착 효과의 실제량을 출발 효과의 계산 기준으로 사용 |
| ON_END_OF | EFFECT | EFFECT | 도착 상태 종료에 연결되는 출발 효과 |
| BEFORE_DAMAGE_OF | EFFECT | MOVE | 해당 기술의 피해 처리보다 먼저 수행 |
| OVERRIDES_DEFAULT | EFFECT | EFFECT | 조건을 만족하면 기본 규칙의 대안으로 적용 |
| AND_MEMBER | CONDITION | SET | AND 조건 집합 원소 |
| OR_MEMBER | CONDITION | SET | OR 조건 집합 원소 |
| CALL_POOL_MEMBER | MOVE | SET | 호출 가능한 자기 기술 집합 원소 |
| ARGUMENT_MEMBER | ENTITY, MOVE, EFFECT, CONDITION, SIDE, BATTLE_SLOT | SET | 관련 객체 집합의 원소 |

## 범주 사전의 정수 번호

### effect_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | ACTION_RESTRICTION | 선택/실행/교체 제한 |
| 1 | BLOCK | 조건에 해당하는 기술/효과 경로 차단 |
| 2 | DAMAGE_MODIFIER | 선정 피해 경로의 배율 |
| 3 | DAMAGE_RECEIVER | 피해 수용체를 관련 대타 상태로 전환 |
| 4 | DEFENSE_FOR_DAMAGE_MODIFIER | 연결한 기술의 피해 계산용 방어 배율 |
| 5 | DURATION_RULE | 기본 지속 규칙의 조건부 대안 |
| 6 | EFFECT_CONTROL | 효과 부여 거절 또는 관련 현재 상태 해제 |
| 7 | HP | HP 회복·피해·반동·비용·기절 |
| 8 | ITEM_CHANGE | 도구 교환·제거·획득 차단·소모 |
| 9 | MOVE_ATTRIBUTE | 조건부 기술 속성 변경; 현재 범위는 명중 판정 방식 SET |
| 10 | MOVE_CALL | 자기 호출 가능 집합에서 기술 호출 |
| 11 | MOVE_LOCK | 연결된 기술 선택 구속 |
| 12 | PP_COST | 해당 사용의 PP 비용 기준/증가분 |
| 13 | SECONDARY_PROBABILITY_MODIFIER | 연결한 부가효과의 명목 확률 배율 |
| 14 | SIDE_EFFECT | 진영 또는 슬롯 상태의 설치·겹수 추가·제거 |
| 15 | STATUS | 주요/일시 상태의 부여·치료·교체·제거 |
| 16 | STAT_STAGE | 능력치 단계 변화/초기화/변화 차단 |
| 17 | SWITCH | 교체 요청 또는 교체 전 가로채기 |
| 18 | TYPE_CHANGE | 특정 타입 제거 등 일시적 타입 변화 |
| 19 | TYPE_IMMUNITY | 특정 타입 면역 |

### operation

| ID | 값 | 의미 |
|---|---|---|
| 0 | ADD | PP 사용 비용 증가 |
| 1 | ADD_LAYER | 겹수 증가 |
| 2 | ADD_STAGES | 단계 증감 |
| 3 | APPLY | 상태 부여 |
| 4 | BLOCK | 관련 경로 차단 |
| 5 | BLOCK_ACQUISITION | 이후 도구 획득 차단 |
| 6 | CALL | 기술 호출 |
| 7 | CONSUME | 도구 소모 |
| 8 | CURE | 주요 상태 치료 |
| 9 | DAMAGE | HP 손실 |
| 10 | DISABLE_SELECTION | 기술 선택 제한 |
| 11 | FAINT | HP 비용과 구별되는 사용자 기절 |
| 12 | GRANT | 면역 부여 |
| 13 | HEAL | 회복 |
| 14 | HP_COST | 사용자 HP 비용 |
| 15 | INTERCEPT | 교체 이탈 전 처리 |
| 16 | LOCK | 연결된 기술 선택 유지 |
| 17 | MULTIPLY | 배율 곱하기 |
| 18 | PREVENT_EXECUTION | 이미 선택된 기술의 실행 방지 |
| 19 | PREVENT_SWITCH | 교체 제한 |
| 20 | RECOIL | 실제 피해 기반 반동 |
| 21 | REDIRECT_DAMAGE | 피해 수용체 전환 |
| 22 | REJECT_APPLICATION | 이번 효과 부여 시도 거절; 기존 상태 삭제 아님 |
| 23 | REMOVE | 선정 상태/도구/타입 제거 |
| 24 | REMOVE_EFFECT | 관련 현재 상태 해제 |
| 25 | REPLACE | 기존 상태/효과 경로 교체 |
| 26 | RESET_STAGES | 선정 단계 초기화 |
| 27 | SET | PP 비용/지속 규칙의 기준 설정; 현재 PP 대입 아님 |
| 28 | SET_PRESENT | 진영/슬롯 효과 생성 |
| 29 | SWAP | 두 대상의 도구 슬롯 교환 |
| 30 | SWITCH | 교체 요청 |

### target_scope

| ID | 값 | 의미 |
|---|---|---|
| 0 | ALL_ACTIVE | 출전 개체의 집합 |
| 1 | EVENT_ATTACKER | 피격 사건의 공격자 역할 |
| 2 | EVENT_DAMAGE_RECIPIENT | 해당 피해 사건의 수혜/피격 역할 |
| 3 | EVENT_ENTRANT | 진입 사건의 아직 특정하지 않은 개체 |
| 4 | EVENT_HEAL_RECIPIENT | 해당 회복 사건의 수혜 역할 |
| 5 | EVENT_INCOMING_EFFECT | 유입 효과 역할 |
| 6 | EVENT_INCOMING_MOVE | 유입 기술 역할 |
| 7 | EVENT_PP_PAYER_MOVE | 해당 사건에서 PP를 지불하는 기술 역할 |
| 8 | EVENT_SECONDARY_EFFECT | 관련 기술의 개별 부가효과 역할 |
| 9 | OPPONENT | 현재 상대 개체 |
| 10 | OPPONENT_SIDE | 상대 진영 |
| 11 | OWN_SIDE | 자기 진영 |
| 12 | OWN_SLOT | 자기 전투 슬롯의 현재/해소 시점 수혜자 |
| 13 | OWN_TEAM | 자기 팀 전체 |
| 14 | RELATED_EFFECT | 참조한 효과 정의/명목 속성 |
| 15 | RELATED_MOVE | 연결된 구체 기술 인스턴스 |
| 16 | RELATED_STATE | 참조 정의에 대응하는 현재 상태 |
| 17 | USER | 사용자 개체 |

### trigger

| ID | 값 | 의미 |
|---|---|---|
| 0 | ADDITIONAL_PP_CONSUMPTION | 엔진이 추가 PP 비용을 처리할 때 |
| 1 | AFTER_HIT | 타격 후 처리 |
| 2 | AFTER_HIT_OR_SUB_DAMAGE | 타격 후 또는 대타 피해 후의 후속 처리; 원소스의 경로별 생존 조건은 표현 경계에 기록 |
| 3 | AFTER_MOVE | 기술 처리 후 |
| 4 | AFTER_STATUS | 상태 부여/갱신 후 도구 반응 |
| 5 | AFTER_SUBSTITUTE_DAMAGE | 대타 피해 후 처리; Rapid Spin의 사용자 생존 조건과 별도 연결 |
| 6 | ATTACK_SECONDARY | 공격의 부가효과 경로 |
| 7 | ATTACK_SELF_EFFECT | 공격의 자기 효과 경로 |
| 8 | BASE_PP_CONSUMPTION | 엔진이 기본 PP를 차감하는 경로에 도달했을 때 |
| 9 | BEFORE_MOVE_EXECUTION | 이미 고른 기술 실행 전 |
| 10 | DAMAGE_CALCULATION | 피해 계산 |
| 11 | DAMAGE_MODIFICATION | 피해 수정 |
| 12 | DAMAGING_CONTACT | 피해를 수반한 접촉 사건 |
| 13 | DURATION_EXPIRY | 지속 규칙 만료 |
| 14 | ENTRY | 진입 사건 |
| 15 | FIELD_EFFECT_START | 필드 효과 시작 |
| 16 | HOLDER_SWITCH_OUT | 관련 상태 보유자 교체 이탈 |
| 17 | IMMUNITY_CHECK | 면역 판정 경로 |
| 18 | ITEM_CONSUMPTION | 도구 소모 성공 |
| 19 | MOVE_MODIFICATION | 기술 속성 수정 |
| 20 | MOVE_SELECTION | 행동 선택 제약 구성 |
| 21 | MOVE_USE | 기술 사용 처리 |
| 22 | PRIMARY | 주효과 경로 |
| 23 | STATE_END | 상태 종료 |
| 24 | STATE_START | 상태 시작 |
| 25 | TRY_APPLY | 효과 부여 시도 |
| 26 | TRY_HEAL | 회복 시도 |
| 27 | TRY_HIT | 타격 시도 처리 |
| 28 | TRY_STAT_CHANGE | 단계 변화 시도 |
| 29 | TURN_END | 턴 종료 처리 |

### timing

| ID | 값 | 의미 |
|---|---|---|
| 0 | AFTER_DAMAGE_PATH | 타격/피해 경로 이후; 반드시 양수 HP 피해를 뜻하지 않음 |
| 1 | AFTER_MOVE | 기술 처리 후 |
| 2 | AFTER_PREDECESSOR | 관계로 지정한 선행 효과 이후 |
| 3 | AT_EVENT | 지정 사건의 처리 단계 |
| 4 | BEFORE_DAMAGE | 피해 처리 전 |
| 5 | BEFORE_SWITCH | 교체 이탈 전 |
| 6 | NEXT_TURN_END | 다음 턴 종료 |
| 7 | ON_ENTRY | 진입 시 |
| 8 | ON_EXECUTION | 실행 시 |
| 9 | TURN_END | 턴 종료 단계 |

### lifecycle_phase

| ID | 값 | 의미 |
|---|---|---|
| 0 | ACTIVE | 부여된 상태/확인된 반응 규칙의 활성 단계 |
| 1 | APPLICATION | 새 효과의 부여 시도 |

### selection_rule

| ID | 값 | 의미 |
|---|---|---|
| 0 | ENGINE_RANDOM | 엔진이 교체 대상 선택 |
| 1 | KEEP_LINKED_MOVE | 연결 기술 선택 구속 |
| 2 | UNIFORM_ELIGIBLE_OWN_MOVES | 적격 자기 기술 집합에서 균등 호출 |
| 3 | USER_POLICY | 사용자 정책이 후속 교체 대상 선택 |

### hp_effect_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | FAINT | hp_effect_kind에서 구별하는 FAINT 범주 |
| 1 | HEAL | hp_effect_kind에서 구별하는 HEAL 범주 |
| 2 | HP_COST | hp_effect_kind에서 구별하는 HP_COST 범주 |
| 3 | RECOIL | hp_effect_kind에서 구별하는 RECOIL 범주 |
| 4 | REPLACE_HEAL_WITH_DAMAGE | hp_effect_kind에서 구별하는 REPLACE_HEAL_WITH_DAMAGE 범주 |
| 5 | RESIDUAL_DAMAGE | hp_effect_kind에서 구별하는 RESIDUAL_DAMAGE 범주 |

### basis_ref

| ID | 값 | 의미 |
|---|---|---|
| 0 | EFFECT_RECIPIENT | 실제 효과 수혜자의 기준량; Wish는 해소 시점 슬롯 수혜자 |
| 1 | EVENT_ENTRANT | 진입 사건 개체의 기준량 |
| 2 | EVENT_HEAL_RECIPIENT | 회복 사건 수혜자의 기준량 |
| 3 | LINKED_DAMAGE_EVENT | 관계로 연결한 피해 효과의 실제량 |
| 4 | OPPONENT | 상대의 기준량 |
| 5 | REQUESTED_HEAL_AMOUNT | 회복 요청량 |
| 6 | THIS_MOVE_DAMAGE_EVENT | 해당 기술의 실제 피해량 |
| 7 | USER | 사용자의 기준량 |

### basis_measure

| ID | 값 | 의미 |
|---|---|---|
| 0 | ACTUAL_DAMAGE_HP | 실제 피해 HP량 |
| 1 | MAX_HP | 기준 대상의 최대 HP; 실제 소스 baseMaxhp 경로는 감사 자료에 보존 |
| 2 | REQUESTED_HP | 요청된 HP량 |

### ratio_rule

| ID | 값 | 의미 |
|---|---|---|
| 0 | FIXED_RATIO | 지정 기준량에 고정 비율 적용 |
| 1 | TYPE_SCALED_RATIO | 기본 HP 비율에 type_filter의 공개 타입 상성 배율 결합 |

### status_scope

| ID | 값 | 의미 |
|---|---|---|
| 0 | MAJOR | 주요 상태 |
| 1 | VOLATILE | 개체의 일시 상태 |

### status_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | BRN | status_kind에서 구별하는 BRN 범주 |
| 1 | CHOICE_LOCK | status_kind에서 구별하는 CHOICE_LOCK 범주 |
| 2 | CONFUSION | status_kind에서 구별하는 CONFUSION 범주 |
| 3 | ENCORE | status_kind에서 구별하는 ENCORE 범주 |
| 4 | FLINCH | status_kind에서 구별하는 FLINCH 범주 |
| 5 | FOCUS_ENERGY | status_kind에서 구별하는 FOCUS_ENERGY 범주 |
| 6 | FRZ | status_kind에서 구별하는 FRZ 범주 |
| 7 | INGRAIN | status_kind에서 구별하는 INGRAIN 범주 |
| 8 | LEECH_SEED | status_kind에서 구별하는 LEECH_SEED 범주 |
| 9 | MAGNET_RISE | status_kind에서 구별하는 MAGNET_RISE 범주 |
| 10 | MOVE_LOCK | status_kind에서 구별하는 MOVE_LOCK 범주 |
| 11 | PAR | status_kind에서 구별하는 PAR 범주 |
| 12 | PARTIAL_TRAP | status_kind에서 구별하는 PARTIAL_TRAP 범주 |
| 13 | PROTECT | status_kind에서 구별하는 PROTECT 범주 |
| 14 | PSN | status_kind에서 구별하는 PSN 범주 |
| 15 | ROOST | status_kind에서 구별하는 ROOST 범주 |
| 16 | SLP | status_kind에서 구별하는 SLP 범주 |
| 17 | SUBSTITUTE | status_kind에서 구별하는 SUBSTITUTE 범주 |
| 18 | TAUNT | status_kind에서 구별하는 TAUNT 범주 |
| 19 | TOX | status_kind에서 구별하는 TOX 범주 |

### side_effect_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | LIGHT_SCREEN | side_effect_kind에서 구별하는 LIGHT_SCREEN 범주 |
| 1 | REFLECT | side_effect_kind에서 구별하는 REFLECT 범주 |
| 2 | SPIKES | side_effect_kind에서 구별하는 SPIKES 범주 |
| 3 | STEALTH_ROCK | side_effect_kind에서 구별하는 STEALTH_ROCK 범주 |
| 4 | TOXIC_SPIKES | side_effect_kind에서 구별하는 TOXIC_SPIKES 범주 |
| 5 | WISH | side_effect_kind에서 구별하는 WISH 범주 |

### duration_rule

| ID | 값 | 의미 |
|---|---|---|
| 0 | CURRENT_TURN_END | 효과를 사용하는 현재 턴 종료 |
| 1 | INTERNAL_COUNTER_RANGE | 정의에 기재한 내부 카운터 범위; 남은 선택 기회 수가 아님 |
| 2 | NEXT_TURN_END | 다음 턴 종료 예약 |
| 3 | TURN_LIMIT | 턴 단위 명목 지속 길이 |
| 4 | UNTIL_REMOVED | 별도 제거 사건까지; 고정 턴 수 없음 |

### expiry_phase

| ID | 값 | 의미 |
|---|---|---|
| 0 | ON_SWITCH_OUT | expiry_phase에서 구별하는 ON_SWITCH_OUT 범주 |
| 1 | STATE_END | expiry_phase에서 구별하는 STATE_END 범주 |
| 2 | TURN_END | expiry_phase에서 구별하는 TURN_END 범주 |

### condition_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | ALL_OF | AND_MEMBER로 연결한 모든 조건 |
| 1 | ANY_OF | OR_MEMBER로 연결한 하나 이상의 조건 |
| 2 | ATOM | 주체·속성·비교·요구 값의 원자 조건 |

### subject_role

| ID | 값 | 의미 |
|---|---|---|
| 0 | AFFECTED_SIDE | subject_role에서 구별하는 AFFECTED_SIDE 범주 |
| 1 | EVENT_ATTACKER | subject_role에서 구별하는 EVENT_ATTACKER 범주 |
| 2 | EVENT_ENTRANT | subject_role에서 구별하는 EVENT_ENTRANT 범주 |
| 3 | EVENT_HEAL | subject_role에서 구별하는 EVENT_HEAL 범주 |
| 4 | EVENT_INCOMING_EFFECT | subject_role에서 구별하는 EVENT_INCOMING_EFFECT 범주 |
| 5 | EVENT_MOVE | subject_role에서 구별하는 EVENT_MOVE 범주 |
| 6 | EVENT_RECIPIENT | subject_role에서 구별하는 EVENT_RECIPIENT 범주 |
| 7 | EVENT_STAT_CHANGE | subject_role에서 구별하는 EVENT_STAT_CHANGE 범주 |
| 8 | FIELD | subject_role에서 구별하는 FIELD 범주 |
| 9 | OPPONENT | subject_role에서 구별하는 OPPONENT 범주 |
| 10 | PP_PAYER | subject_role에서 구별하는 PP_PAYER 범주 |
| 11 | STATE_DEFINITION | subject_role에서 구별하는 STATE_DEFINITION 범주 |
| 12 | STATE_HOLDER | subject_role에서 구별하는 STATE_HOLDER 범주 |
| 13 | USER | subject_role에서 구별하는 USER 범주 |

### comparator

| ID | 값 | 의미 |
|---|---|---|
| 0 | EQ | 같음 |
| 1 | GE | 이상 |
| 2 | GT | 초과 |
| 3 | HAS | 타입/속성/상태 집합에 포함 |
| 4 | LE | 이하 |
| 5 | LT | 미만 |
| 6 | NE | 다름 |
| 7 | NOT_HAS | 타입/속성/상태 집합에 포함되지 않음 |

### relation_kind

| ID | 값 | 의미 |
|---|---|---|
| 0 | AND_MEMBER | AND 조건 집합 원소 |
| 1 | APPLICATION_GUARD_OF | 해당 상태 부여 시도에 대한 거절 규칙 |
| 2 | ARGUMENT_MEMBER | 관련 객체 집합의 원소 |
| 3 | BEFORE_DAMAGE_OF | 해당 기술의 피해 처리보다 먼저 수행 |
| 4 | CALL_POOL_MEMBER | 호출 가능한 자기 기술 집합 원소 |
| 5 | ON_END_OF | 도착 상태 종료에 연결되는 출발 효과 |
| 6 | OR_MEMBER | OR 조건 집합 원소 |
| 7 | OVERRIDES_DEFAULT | 조건을 만족하면 기본 규칙의 대안으로 적용 |
| 8 | REQUIRES_SUCCESS_OF | 출발 효과는 도착 효과 성공 뒤 수행 |
| 9 | RULE_OF | 정의된 상태가 활성인 동안의 작동 규칙 |
| 10 | USES_ACTUAL_AMOUNT_OF | 도착 효과의 실제량을 출발 효과의 계산 기준으로 사용 |

### predicate_property

| ID | 값 | 의미 |
|---|---|---|
| 0 | ABILITY_GROUND_IMMUNITY | 전자부유 부여를 거절하는 부유 특성의 면역 경로; 숨은 보유 사실은 제공하지 않음 |
| 1 | ACTION_REMAINS | 방어 기술의 준비 단계에서 해당 턴 남은 행동이 있는지 |
| 2 | ACTUAL_DAMAGE_POSITIVE | 사건의 실제 피해가 양수인지 |
| 3 | ATTACK_PATH_SUCCEEDED | 공격 후 효과를 처리하는 경로에 도달했는지; 양수 HP 피해와 다름 |
| 4 | CALL_POOL_NONEMPTY | 현재 자기 기술로 계산한 합법 호출 집합이 비어 있지 않음 |
| 5 | CHOICE_ITEM_ACTIVE | 해당 사건에서 구속을 유지하는 선택 도구 조건 |
| 6 | CRITICAL_HIT | 해당 피해 사건의 급소 여부 |
| 7 | DRAIN_OR_SEED_HEAL | 흡수/씨뿌리기 회복 경로 |
| 8 | DURATION_EXPIRED | 상태의 만료 사건 |
| 9 | EXTERNAL_SOURCE | 주체가 아닌 외부 출처의 사건 |
| 10 | GRAVITY_ACTIVE | 중력의 현재/사건 시점 활성 |
| 11 | GROUNDED | 사건 진입 개체의 접지 여부 |
| 12 | HAS_TYPE | 주체가 해당 타입을 가지는지 |
| 13 | HISTORY_DEPENDENT_SUCCESS | 연속 사용 등 이력 의존 통과 경로; 정확 확률/평가값은 입력하지 않음 |
| 14 | HOLDER_ALIVE | 효과 보유자의 생존 |
| 15 | HP_COST_PAYABLE | 해당 비용 규칙의 지불 조건; 실제 실행 전 공개 HP와 규칙에 의해 결정 |
| 16 | HP_FULL | 주체 HP가 최대치인지 |
| 17 | INDIRECT_DAMAGE | Move 직접 피해가 아닌 피해 원인 |
| 18 | ITEM_PRESENT | 해당 보유자의 도구 존재 |
| 19 | ITEM_TRANSFER_ALLOWED | 고정 엔진이 정한 도구 이동 허용 경로; 전체 예외를 새로 열거하지 않음 |
| 20 | LAYERS | 연결한 진영 효과의 겹수 |
| 21 | MAJOR_STATUS_PRESENT | 기절을 제외한 주요 상태 존재 |
| 22 | MOVE_CATEGORY | 사건 기술의 분류 |
| 23 | MOVE_FLAG | 선정한 기술 속성의 존재 |
| 24 | MOVE_TYPE | 사건 기술의 타입 |
| 25 | NEGATIVE_STAT_CHANGE | 사건에 음수 단계 변화가 포함됨 |
| 26 | POST_MOVE_RECOIL_ELIGIBLE | 선정한 생명의구슬의 대타/피해 처리 경로에서 부착되는 반동 표지; 실제 표지 값은 제공하지 않음 |
| 27 | PRESSURE_TARGET_PATH | 압박 대상/실제 PP 지불 기술을 정한 엔진 경로 |
| 28 | RELATED_STATE_PRESENT | 참조한 정의에 해당하는 현재 상태의 존재 |
| 29 | SCREEN_BYPASSED | 해당 사건에서 장벽을 우회하는 경로 |
| 30 | SCREEN_DURATION_EXTENDED | 장벽 지속 연장의 도구 조건; 현재 적용 여부와 규칙 자체를 구별 |
| 31 | SECONDARY_CHANCE_PRESENT | 관련 기술에 보정할 부가효과 명목 확률이 존재 |
| 32 | SOURCE_IS_TOXIC_SPIKES | 상태 부여 원인이 독압정인지 |
| 33 | STATE_COUNTER | 정의한 상태의 내부 카운터 비교 요구 값; 숨은 현재 카운터는 입력하지 않음 |
| 34 | STATUS_IS | 주요 상태 종류 |
| 35 | SWITCHING | 해당 사건에서 상대가 교체하는 경로; 미래 선택 사실은 제공하지 않음 |
| 36 | SWITCH_AVAILABLE | 해당 주체의 교체 가능 경로 |
| 37 | VOLATILE_PRESENT | 지정한 일시 상태의 존재 |

### expected_category

| ID | 값 | 의미 |
|---|---|---|
| 0 | CATEGORY_PHYSICAL | expected_category에서 구별하는 CATEGORY_PHYSICAL 범주 |
| 1 | CATEGORY_STATUS | expected_category에서 구별하는 CATEGORY_STATUS 범주 |
| 2 | FLAG_BYPASSES_SUBSTITUTE | expected_category에서 구별하는 FLAG_BYPASSES_SUBSTITUTE 범주 |
| 3 | FLAG_MAKES_CONTACT | expected_category에서 구별하는 FLAG_MAKES_CONTACT 범주 |
| 4 | FLAG_PROTECT_BLOCKABLE | expected_category에서 구별하는 FLAG_PROTECT_BLOCKABLE 범주 |
| 5 | STATE_CHOICE_LOCK | expected_category에서 구별하는 STATE_CHOICE_LOCK 범주 |
| 6 | STATE_CONFUSION | expected_category에서 구별하는 STATE_CONFUSION 범주 |
| 7 | STATE_ENCORE | expected_category에서 구별하는 STATE_ENCORE 범주 |
| 8 | STATE_INGRAIN | expected_category에서 구별하는 STATE_INGRAIN 범주 |
| 9 | STATE_SUBSTITUTE | expected_category에서 구별하는 STATE_SUBSTITUTE 범주 |
| 10 | STATUS_BRN | expected_category에서 구별하는 STATUS_BRN 범주 |
| 11 | STATUS_FRZ | expected_category에서 구별하는 STATUS_FRZ 범주 |
| 12 | STATUS_PAR | expected_category에서 구별하는 STATUS_PAR 범주 |
| 13 | STATUS_PSN | expected_category에서 구별하는 STATUS_PSN 범주 |
| 14 | STATUS_SLP | expected_category에서 구별하는 STATUS_SLP 범주 |
| 15 | STATUS_TOX | expected_category에서 구별하는 STATUS_TOX 범주 |
| 16 | TYPE_FIRE | expected_category에서 구별하는 TYPE_FIRE 범주 |
| 17 | TYPE_FLYING | expected_category에서 구별하는 TYPE_FLYING 범주 |
| 18 | TYPE_GRASS | expected_category에서 구별하는 TYPE_GRASS 범주 |
| 19 | TYPE_GROUND | expected_category에서 구별하는 TYPE_GROUND 범주 |
| 20 | TYPE_POISON | expected_category에서 구별하는 TYPE_POISON 범주 |
| 21 | TYPE_STEEL | expected_category에서 구별하는 TYPE_STEEL 범주 |

### category

| ID | 값 | 의미 |
|---|---|---|
| 0 | PHYSICAL | category에서 구별하는 PHYSICAL 범주 |
| 1 | SPECIAL | category에서 구별하는 SPECIAL 범주 |
| 2 | STATUS | category에서 구별하는 STATUS 범주 |

### move_type

| ID | 값 | 의미 |
|---|---|---|
| 0 | BUG | move_type에서 구별하는 BUG 범주 |
| 1 | DARK | move_type에서 구별하는 DARK 범주 |
| 2 | DRAGON | move_type에서 구별하는 DRAGON 범주 |
| 3 | ELECTRIC | move_type에서 구별하는 ELECTRIC 범주 |
| 4 | FIGHTING | move_type에서 구별하는 FIGHTING 범주 |
| 5 | FIRE | move_type에서 구별하는 FIRE 범주 |
| 6 | FLYING | move_type에서 구별하는 FLYING 범주 |
| 7 | GHOST | move_type에서 구별하는 GHOST 범주 |
| 8 | GRASS | move_type에서 구별하는 GRASS 범주 |
| 9 | GROUND | move_type에서 구별하는 GROUND 범주 |
| 10 | ICE | move_type에서 구별하는 ICE 범주 |
| 11 | NORMAL | move_type에서 구별하는 NORMAL 범주 |
| 12 | POISON | move_type에서 구별하는 POISON 범주 |
| 13 | PSYCHIC | move_type에서 구별하는 PSYCHIC 범주 |
| 14 | ROCK | move_type에서 구별하는 ROCK 범주 |
| 15 | STEEL | move_type에서 구별하는 STEEL 범주 |
| 16 | WATER | move_type에서 구별하는 WATER 범주 |

### accuracy_mode

| ID | 값 | 의미 |
|---|---|---|
| 0 | BYPASS_STANDARD_CHECK | accuracy_mode에서 구별하는 BYPASS_STANDARD_CHECK 범주 |
| 1 | NUMBER_CHECK | accuracy_mode에서 구별하는 NUMBER_CHECK 범주 |

### selected_flag

| ID | 값 | 의미 |
|---|---|---|
| 0 | protect_blockable | 방어 차단 대상 속성 |
| 1 | bypasses_substitute | 대타 우회 속성 |
| 2 | makes_contact | 접촉 속성 |

### reference_namespace

| ID | 값 | 의미 |
|---|---|---|
| 0 | CONTEXT | reference_namespace에서 구별하는 CONTEXT 범주 |
| 1 | ENTITY | reference_namespace에서 구별하는 ENTITY 범주 |
| 2 | CURRENT_EFFECT | reference_namespace에서 구별하는 CURRENT_EFFECT 범주 |
| 3 | ACTION | reference_namespace에서 구별하는 ACTION 범주 |
| 4 | MOVE | reference_namespace에서 구별하는 MOVE 범주 |
| 5 | EFFECT | reference_namespace에서 구별하는 EFFECT 범주 |
| 6 | CONDITION | reference_namespace에서 구별하는 CONDITION 범주 |
| 7 | RELATION | reference_namespace에서 구별하는 RELATION 범주 |
| 8 | SIDE | reference_namespace에서 구별하는 SIDE 범주 |
| 9 | BATTLE_SLOT | reference_namespace에서 구별하는 BATTLE_SLOT 범주 |
| 10 | SET | reference_namespace에서 구별하는 SET 범주 |

