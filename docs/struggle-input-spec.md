# 발버둥의 공통 입력 명세 적용 — v0.5

작성·검증일: 2026-11-21. 사용자가 요청한 발버둥의 속성·효과 등록을 기존 후보 정보 기반 입력 체계에 적용했다. 기존 16팀·83개 기술 항목은 유지하고, 엔진이 요청에 생성하는 기술 정의 1개를 추가한다. 팀 구성이나 연구용 기술 슬롯을 추가한 것이 아니다.

## 1. 적용 범위와 산출물

발버둥도 기존 `ACTION → MOVE → EFFECT/CONDITION`으로 연결한다. 별도의 행동 종류·출력층·출처 임베딩을 도입하지 않는다. 여러 후보가 있으면 같은 후보 점수화 구조를 사용하고, 후보 하나이면 채택한 모델 호출 생략 기준을 적용한다.

- [통합 계약 v0.5](input-contract-v0.5.json): 기존 계약과 확장 내용.
- [ECR 사전·필드 배치 v0.5](input-effects-schema-v0.5.json): 전체 사전과 EFFECT41/CONDITION8/RELATION3 논리 필드.
- [정의 레코드 v0.5](input-effect-definitions-v0.5.json): 기존83항목, 생성 기술1개, 기존 핵심 반응21종 및 합성 예제. 발버둥은 `generated_moves`에 구별해 기록한다.
- [명세·공개 요청 연결 검증](validation/2026-11-21-struggle-input-review.json), [엔진 동작 검증](validation/2026-11-21-struggle-mechanics-review.json).

기존 v0.4 JSON과 검증 기록은 변경하지 않았다. v0.5는 동일한 수치 정규화·값 상태·참조 규약을 사용하며, 기존 필드와 범주 번호를 보존한다. 전체 관측 추출기·입력 행렬 합성·모델 학습이 완성됐다는 뜻은 아니다.

## 2. 실제 속성과 입력 대응

고정 Showdown revision `c0845f33d381402dfcb18ce324c20a94f18af075`, 형식 `gen4ou`, poke-env0.16.1을 기준으로 한다. API에서 보이는 메타데이터와 실제 실행 규칙을 구분한다.

| 항목 | 4세대의 실제 의미 | 기존 공통 입력에 적용 |
|---|---|---|
| 공격 타입 | 실행 시 무타입 | `move_type=TYPELESS`, KNOWN. NORMAL·UNKNOWN·NOT_APPLICABLE과 구분 |
| 분류·피해 방식 | 물리, 일반 피해 공식 | `PHYSICAL`, `NORMAL_FORMULA` |
| 위력 | 고정50 | `power_rule=FIXED`, `fixed_power=50/250=0.2` |
| 명중 | 일반 명중률 검사 생략. 방어 등 다른 차단까지 무시하지 않음 | `accuracy_mode=BYPASS_STANDARD_CHECK`, `nominal_accuracy=NOT_APPLICABLE` |
| 대상·우선도 | `randomNormal`, 기술 우선도0 | 기존 대상 범주와 `priority=0/7=0`, KNOWN |
| 급소 | 기본 급소 단계 | `critical_mode=NORMAL` |
| 기술 속성 | 방어 차단 대상, 대타 우회 아님, 접촉 | 기존 열 순서 `[protect_blockable, bypasses_substitute, makes_contact]`에 `[1,0,1]` |
| 보유 PP | 발버둥에 해당하는 원래 보유 기술 슬롯이 없음 | `own_current_pp`, `own_max_pp`는 NOT_APPLICABLE. API의 더미1/1을 복사하지 않음 |
| 실제 PP 비용 | 보유 기술 PP 소모 없음 | 기존 `PP_COST/SET`의 `numeric_value=0/40=0`, KNOWN |
| 반동 | 자기 최대 HP의1/4, 내림, 최소1. 일반 피해량 기반 반동과 다름 | `HP/RECOIL`, `USER/MAX_HP`, `FIXED_RATIO`, `ratio=0.25` |
| 반동 경로 | `battle.directDamage` | 공통 `hp_damage_route=DIRECT_DAMAGE` |
| 반동 발동 | 상대 본체 또는 대타에 양수 피해를 처리한 경로 | 기존 `ACTUAL_DAMAGE_POSITIVE` 조건을 연결. 미래 피해 결과를 관측으로 제공하지 않음 |

고정 위력에는 `fixed_power`를 사용한다. 조건부 위력의 기준·현재값·하한·상한 필드는 발버둥에서 비해당으로 둔다. 명중 검사 생략의 범주 ID0은 KNOWN이며, 명목 명중률·PP의 자리값0은 NOT_APPLICABLE이다. 수치0만 보고 두 경우를 합치지 않는다.

발버둥의 원자료 ID는 엔진 정의 조회·검증·명령 변환에만 쓴다. 별도의 기술 이름 임베딩으로 넣지 않는다. 호출 제외 등 나머지 원본 flags는 기존 세 열 선정 범위 밖에 유지한다.

### PP 비용과 압박의 연결

`PP_COST/SET 0`은 남은 PP를0으로 만든다는 뜻이 아니라, 이 기술 후보가 보유 PP를 소모하지 않는다는 비용 규칙이다. 현재/최대 PP 필드는 실제 대응하는 자원이 없으므로 비해당이다. 일반 기술의 알려진 PP0과 구별한다.

압박의 추가 비용 조건 `PRESSURE_TARGET_PATH`는 기존 의미대로 **실제로 PP를 지불하는 보유 기술 슬롯이 있는 경로**를 전제로 한다. 발버둥에는 이 슬롯이 없어 추가 비용을 부과할 자원이 없다. 엔진은 추가 차감을 시도해도 대응 슬롯을 찾지 못한다. 더미 PP1에서 추가 비용을 빼거나, 관계없는 원래 기술 슬롯에서 빼는 전처리를 하지 않는다. 조건의 현재 참/거짓을 새 입력 필드로 추가하지 않는다.

## 3. 최소 공통 명세 보완

| 변경 | 범위와 이유 | 임베딩/배치 |
|---|---|---|
| `move_type`에 `TYPELESS` 추가 | 알려진 무타입과 노말·미관측을 구별 | 기존17범주 ID 보존, 끝에 ID17 추가. 같은 필드별 타입 임베딩 사용 |
| 공통 `hp_damage_route` 추가 | 일반 반동·간접 HP 피해와 직접 반동의 경로 구별 | EFFECT의 마지막 논리 필드, 0부터 센 인덱스40. 필드별 범주 임베딩 |
| `RECOIL` 설명 보정 | 기존 ‘실제 피해 기반’ 설명은 최대 HP 반동을 포괄하지 못함 | 기존 ID 유지. 기준은 `basis_ref/basis_measure`로 결정 |

`hp_damage_route`의 범주는 `STANDARD_DAMAGE=0`, `DIRECT_DAMAGE=1`이다. HP 효과의 `DAMAGE`, `RECOIL`, `REPLACE` 손실에 적용하고, `HEAL`, `HP_COST`, `FAINT` 및 비HP 효과에서는 NOT_APPLICABLE로 둔다. HP 비용·기절을 직접 반동과 같은 연산으로 바꾸지 않는다.

기존 브레이브버드·씨뿌리기 피해·설치기 피해·생명의구슬 등 해당 HP 손실에는 `STANDARD_DAMAGE`를 배치했다. 기존 회복·대타 HP 비용·대폭발 기절은 비해당이다. 기존83항목과 핵심 반응21종의 이전 필드 값·상태·사유·참조는 그대로 유지하고 새 마지막 열만 추가했다. 상태/조건/관계의 종류는 늘리지 않았다.

이 범주는 엔진의 모든 반응 규칙을 모델에 설명하는 표가 아니다. 범주와 관련 규칙의 활용을 모델이 학습하는지는 별도 검증 대상이다. D1~D4 생략 경계, 선택한 도구·특성의 핵심 반응만 제공하는 한계는 유지한다.

## 4. 공개 요청을 연결한 예시

실제 고정 엔진 요청을 사용했다. 자기 출전 개체의 공개 HP가 `383/383`이고 원래 네 기술의 PP가 모두0이면, 요청의 기술 목록에는 발버둥이 나타난다. 벤치5마리가 교체 가능하면 총 후보는 발버둥1+교체5=6이다. 아래 로컬 참조는 그 요청 안의 예시이며 원래 보유 기술 슬롯 번호가 아니다.

```text
ACTION:0 → MOVE:0       # 현재 요청의 발버둥 후보
원래 보유 기술 슬롯: 비해당 (매핑/감사용 메타데이터)

MOVE:0
  move_type            = TYPELESS(ID17), KNOWN
  fixed_power          = 0.2, KNOWN
  own_current_pp       = 0, NOT_APPLICABLE
  own_max_pp           = 0, NOT_APPLICABLE

EFFECT:0 (owner=MOVE:0)
  effect_kind          = HP
  operation            = RECOIL
  source_ref/target_ref= ENTITY:0 / ENTITY:0
  basis_ref/measure    = USER / MAX_HP
  ratio                = 0.25
  hp_damage_route      = DIRECT_DAMAGE
  nominal_hp_amount    = max(1, floor(383/4))/100 = 0.95, KNOWN
  condition_ref        = CONDITION:0

CONDITION:0 (owner=MOVE:0)
  subject_ref          = MOVE:0
  property             = ACTUAL_DAMAGE_POSITIVE
  comparator/expected  = EQ / 1

EFFECT:1 (owner=MOVE:0)
  effect_kind/operation= PP_COST / SET
  target_ref           = MOVE:0
  numeric_value        = 0/40 = 0, KNOWN
```

HP95는 현재 HP로 제한한 실제 손실량이 아니라 규칙이 요구하는 명목 반동량이다. 현재 HP가1이어도 명목량은95로 유지하며, 실제 HP 감소는 엔진이 처리한다.

정적 정의에는 자기 최대 HP가 아직 연결되지 않았으므로 명목 HP량을 UNKNOWN / missing_required_observation으로 둔다. 공개 요청을 연결하는 보조 함수 `bindStruggle`은 그 요청에 포함된 자기 최대 HP로 값을 채운다. 각 레코드에 속성·값 상태·참조를 담고 공통 record_kind 표현을 더하는 기존 설계를 유지한다. 참조 대상 벡터의 자동 조회를 도입하지 않았다.

## 5. 검증 결과와 재현

```powershell
node scripts/review-struggle-interface.cjs
uv run --cache-dir work/uv-cache --all-extras --locked --no-sync python scripts/review_struggle_interface.py
node scripts/extend-struggle-input.cjs
node scripts/review-struggle-mechanics.cjs
```

명세/연결 검증14개가 통과했다. 기존83항목·반응21종·합성 예제의 이전 열 보존, 범주 ID/필드 순서 보존, 모든 조각의 길이·값 상태·참조, 실제 요청 연결, PP 비해당/비용0 구별, 무타입/명중 검사 생략, HP 정수 경계, 잘못된 범주/참조 오류를 포함한다. v0.4 세 JSON의 해시도 보존됐다.

별도 구성한 엔진1턴 예제4개에 대한 확인8개가 통과했다. 매직가드 픽시의 최대 HP331에서 발버둥 반동82를 확인했고, 고스트 상대 본체 피해, 방어 시 피해/반동 부재, 대타 피해 시 반동, 압박 상대에서 보유 PP가 추가로 소모되지 않는 경우를 확인했다. 이 예제는 연구 팀·데이터 분할에 추가되지 않는다. 발생 빈도나 전투 성능을 추정한 실험이 아니다.

정수 처리 검증 중 공통 `sim/battle-actions.ts`의 반올림을 그대로 적용하면83이 되지만, 실제 4세대 전용 `data/mods/gen4/scripts.ts`의 `applyRecoilDamage`는 내림을 사용하여82가 되는 차이를 발견했다. 최종 전처리와 명세는 4세대 전용 구현에 맞췄다. 원본·컴파일 소스 해시는 엔진 검증 기록에 남겼다.

이번 작업은 선정 명세와 공개 요청의 제한된 연결 함수까지다. 실제 제어 계층·교사 점수식·전체 관측 추출기·Transformer는 변경하지 않았다. 특히 교사의 일반 타입 상성 점수식에 대한 발버둥 호환 검토는 남겨 두며, 명세 등록으로 학습 가능성이나 관계 이해가 입증됐다고 해석하지 않는다.

## 6. 근거

원출처는 아래 고정 revision의 실제 로컬 소스와 컴파일 실행이다. 웹 주소는 같은 소스를 찾아보기 위한 링크다.

- [4세대 기술 정의](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/moves.ts): 무타입 수정, 대타 피해 후 반동 경로.
- [4세대 행동 처리](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/scripts.ts): 반동량 내림과 직접 HP 피해.
- [공통 기술 정의](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/moves.ts): 위력·분류·명중·flags·명목 PP.
- [요청과 PP 슬롯](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/sim/pokemon.ts): 발버둥 요청 생성 및 `deductPP`의 슬롯 조회.
- [공통 피해 처리](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/sim/battle.ts): `damage`와 `directDamage`의 차이.
- [API 요청 파싱 검증](validation/2026-11-21-struggle-interface-review.json): 실제 설치한 poke-env0.16.1의 Move·명령 변환.
