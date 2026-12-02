# F2 선택 모델 추론 전용 스냅샷과 공통 행동 반환 검증

2026-11-25. 기존 점검용 가중치와 F1의 검증 교사 로그 3상태로 export/load 및 행동 반환 연결을 확인했다. 새 대전이나 본학습·새 점검 모델 학습을 수행하지 않았다. 회귀 검사 내부의 기존 합성 표본 갱신은 연구 학습과 구분한다. 본학습 출발점·입력/구조·학습/평가 설정·환경/driver는 변경하지 않았고 원고는 열거나 수정하지 않았다.

## 1. 구현한 연결

`instinct/evaluation_inference.py`에 다음 경계를 추가했다. 기존 PPO 수집용 `inference-state-1` 경로와 일반 학습 checkpoint loader는 변경하지 않았다.

```text
선택 checkpoint + 고정 파일 해시
→ 선택 가중치 추출(일회성 export)
→ 가중치·입력/방법/소스/런타임·출처만 담은 불변 스냅샷
→ CPU 모델 로드, eval + requires_grad_(False)
→ 현재 공개 관측·후보 → 기존 ObservationInput → 기존 Transformer
→ 후보 점수 → 고정 후보 순서의 argmax → 공통 명령 문자열 반환
```

`export_selected_snapshot`은 기존 `LearningSession.load(..., restore_rng=False)`의 입력/방법/소스/런타임 검사를 그대로 통과해야 한다. BC는 최저 개발 CE의 `best_actor`, RL은 개발 전투로 선택한 양의 주기의 `best_rl`을 사용한다. 마지막 갱신 가중치를 자동으로 선택 모델로 바꾸지 않는다. BC export를 위해 `start_rl()`을 호출하지 않는다. BC에 의미 없는 가치층은 0으로 두며 행동 선택에는 관여하지 않는다.

추론 파일은 가중치 외에 역할(BC/BC+RL), 선택 근거, 원본 checkpoint 경로/해시, 입력 fingerprint, 방법 identity, export 당시 manifest 해시, 구현 소스 해시, Torch/CPU/FP32/thread 정보를 가진다. 자료·경험·optimizer·shuffle/dropout 난수·학습 cursor는 포함하지 않는다. export 시 학습 파일을 한 번 읽을 수 있으나 **추론 worker는 스냅샷만 읽는다.** 가치층 가중치는 기존 모델 구조/출력 보존용으로 포함한다.

파일명은 가중치 해시를 포함한 메타데이터의 내용 해시로 정하며 기존 내용을 덮어쓰지 않는다. publish는 기존 두 실행 경로 공유 35GiB 관문을 사용한다. 반환한 파일 SHA256을 controller가 보존해야 한다. load 시 파일 해시·역할·입력/방법 identity·현재 구현 소스 파일·런타임을 검사하고 가중치의 키/shape/dtype/유한성과 모델 해시를 검사한다. 변경/손상은 중단 사유다. 최종 선택 파일/조건을 한 실행 명세로 동결하고 저장·재개하는 것은 F4에서 연결한다.

`EvaluationPolicy.choose`의 학습 모델 분기는 기존 공통 클라이언트가 사용하는 공개 관측 callback으로 연결할 수 있다. `__call__`은 F1의 재현 객체를 받아 세 방법을 같은 명령 반환 형태로 감싼다. 원본 교사는 재현 Battle과 전용 RNG 문맥으로 원본 `choose_move`를 호출하며 전략을 재작성하지 않는다. 단일 후보 우회·요청/대기·수락/거절·명령 전송은 기존 공통 클라이언트의 책임으로 유지한다. 최종 서버 runner를 이번에 개방한 것은 아니다.

## 2. 기존 점검 파일의 선택 상태와 진단 경계

| 방법 | 이번 원본 | 확인된 상태 | 이번 처리 |
|---|---|---|---|
| BC | `work/learning-runs/input-prep-20261125/after-bc/selected.pt` | 점검 실행의 최저 개발 CE 가중치 존재, CE 1.0341734600882244 | 기록된 `best_actor`와 저장 모델의 actor가 같은지 확인 후 진단 export |
| BC+RL | `work/learning-runs/input-prep-20261125/after-rl/latest.pt` | PPO 점검 갱신 후 모델, `best_rl=None`, `best_cycle=None` | **선택되지 않은 RL 점검 후보**로 명시해 진단 export |

이 파일들은 과거 소스/설정 아래의 점검 결과다. 현재의 정식 학습 checkpoint로 위장하거나 일반 loader를 완화하지 않았다. 별도의 `export_diagnostic_snapshot`이 원본 파일 해시·기록된 모델 해시·동일한 입력/모델 구성·CPU/Torch를 확인하고 역사적 identity를 출처로 보존한다. 만들어진 두 파일 모두 `scope=diagnostic`이며, 기본 최종용 loader는 거절한다. 점검 코드만 명시적으로 `allow_diagnostic=True`를 사용한다.

정식 BC/RL 선택 export/load 분기는 합성 checkpoint로 검사했다. 합성 선택 메타데이터와 가중치는 테스트 전용이며 전투 성과나 실제 모델 선택의 증거가 아니다. 특히 **이번에 실제 개발 전투로 선택된 RL 모델을 확보했다고 주장하지 않는다.** 본학습 이후 정식 선택 checkpoint를 같은 엄격한 경로로 export해야 한다.

## 3. 실제 관측 3상태의 결과

자료는 F1과 같은 기존 개발 검증 교사 대전 `episode-0001-attempt-1`이며 테스트 팀은 사용하지 않았다.

| 상태 | 판단 ID | 후보 수 | 레코드 수 | BC 반환 | RL 점검 반환 |
|---|---|---:|---:|---|---|
| 초기 일반 선택 | p1-000001 | 9 | 225 | 기술 stealthrock | 기술 stealthrock |
| 기절 후 강제교체 | p1-000018 | 5 | 245 | Starmie로 교체 | Starmie로 교체 |
| 반대 관점 중간 선택 | p2-000022 | 8 | 237 | 기술 slackoff | 기술 slackoff |

원본 학습 파일의 `model`을 직접 읽은 독립 reference와 스냅샷 로드 모델을 비교했다. BC 원본은 별도로 `best_actor`와의 일치를 먼저 확인했다. 두 모델 모두 후보별 logits·확률·value·후보/레코드 mask 및 반환 명령이 **torch.equal 기준 정확히 일치**했다. 같은 입력 재호출과 별도 새 Python 프로세스에서도 점수/선택이 같았다. 이는 현재 CPU/Torch/2threads/FP32 조건의 동치이며 다른 장치/버전의 비트 동일성을 뜻하지 않는다.

원본 교사도 세 상태에서 F1의 기록 행동/다음 RNG와 일치했다. BC와 RL이 이 작은 세 상태에서 같은 행동을 했다는 사실은 성능 차이나 충분한 학습을 뜻하지 않는다. 과거 p2 관측의 상태 증거 좌표 차이와 그 제한적 검증 범위는 [F1 결과](f1-observation-replay-results.md)를 그대로 따른다.

## 4. 무갱신·격리·실패 검사

- export/load/반복 호출 전후 부모 및 새 worker의 Python/Torch 전역 RNG와 모델 가중치 해시가 같았다.
- worker는 `eval`, 모든 parameter의 `requires_grad=False`/`grad=None`, 출력의 `requires_grad=False` 상태였다. 입력 공개 관측과 후보도 바뀌지 않았다.
- 새 프로세스에서 `torch.load`를 감시해 **해당 스냅샷 1회만** 읽는지 검사했다. `LearningSession.load`와 AdamW 생성을 금지한 상태에서 추론이 통과했다. 원본 checkpoint·자료·경험은 worker에 로드하지 않았다.
- 원본 두 checkpoint와 기존 대전 증거 파일의 바이트 해시가 전후 같았다. optimizer/RNG/진행 상태를 원본 파일에 다시 저장하지 않았다.
- 단위 검사에서 마지막 가중치를 의도적으로 바꿔도 BC/RL의 선택 가중치가 export되는지, BC export가 RL 초기화를 호출하지 않는지 확인했다.
- RL 선택 가중치 부재, 진단 파일의 기본 로드, 잘못된 파일 해시/BC-RL 역할/런타임/소스/identity/가중치 shape는 거절했다. 일반 학습 loader의 과거 파일 이주 검사는 완화하지 않았다.

이번 검증에는 가중치 갱신이나 checkpoint 재개 학습이 없다. F2의 저장/로드 일치는 **추론 스냅샷**에 관한 것이며 F4의 최종 실행 진행 상태 재개를 대신하지 않는다.

## 5. 증거와 비용

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_evaluation_inference.py
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m unittest discover -s tests -v
```

첫 명령은 새 출력 디렉터리 `work/learning-runs/f2-inference-20261125`에 두 스냅샷, 당시 manifest, 새 프로세스 입력/출력과 결과를 남겼다. 같은 경로를 덮어쓰지 않으므로 재실행 시 `--output`에 새 경로를 지정한다. [결과 JSON](../../validation/public/2026-11-25-f2-inference-check.json)에 원본/스냅샷/스크립트 해시·버전·실제 점수/후보·자원 정보를 보존한다.

| 항목 | BC | BC+RL 점검 후보 |
|---|---:|---:|
| 원본 checkpoint | 24,982,167 bytes | 24,997,223 bytes |
| 추론 스냅샷 | 6,199,319 bytes (5.91MiB) | 6,199,319 bytes (5.91MiB) |
| 일회성 진단 export | 1.410초 | 1.296초 |
| 새 프로세스 내부 load+3상태 각2회 검사 | 0.408초 | 0.441초 |
| 프로세스 시작/라이브러리 import 포함 child 경과 | 5.900초 | 5.950초 |

전체 진단은17.278초, 부모 peak RSS 약482.87MiB, 각 worker peak 약336.32MiB였다. 메모리 지침 경고는 없었다. 값은 각1회 점검의 절차 비용이며 회귀 검사와 동시 실행되었으므로 장치 성능 비교/정식 판단 지연/본 규모 예산 추정에 사용하지 않는다. worker 내부 시간도 load·반복·검사를 포함하므로 행동1회의 시간으로 나누어 해석하지 않는다. 용량 감소는 optimizer/학습 상태를 제외한 결과이며 모델 정밀도나 입력 정보를 줄인 것이 아니다.

전체162개 회귀 검사가97.260초에 모두 통과했다. 신규4개는 선택 가중치/마지막 가중치 구분, worker의 추론 전용·무갱신, RL 선택 부재와 선택 export, 잘못된 입력 파일/역할/런타임/소스/shape 거절을 다룬다. [회귀 증거](../../validation/2026-11-25-f2-inference-tests.json)에 명령·결과/소스 해시를 보존한다. 기존 회귀 검사에 포함된 optimizer 갱신은 격리된 합성 표본 테스트이며 F2 점검 가중치를 재학습한 것이 아니다.

## 6. 남은 범위

F2의 최소 추론 연결 관문은 통과했다. 실제 본학습 선택 모델 확보는 이후 학습/개발 검증에 달려 있으며, 미선택 RL 점검 파일을 최종 평가 모델로 승격하지 않는다. 현재는 F1의 세 상태에 한정하고 전체24상태/긴 입력 전반·단일 후보/거절 처리를 최종 runner와 함께 새로 실행하지 않았다. 기존 공통 처리의 회귀 검사를 유지한다.

다음은 F3의 전처리 포함 측정 경계와 보조 forward/메모리, 준비 제외·성과/지연 집계다. 이후 F4에서 선택 파일/평가 명세의 동결·누적1시간·진행 상태 저장/재개, F5에서 작은 통합 검증을 연결한다. 최종108전이나 최대288호출, 새 대전·본학습을 이번에 실행하지 않았다.
