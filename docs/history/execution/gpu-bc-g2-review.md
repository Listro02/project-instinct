# G2 — XPU BC 연결과 기울기 검증 중단 기록

2026-11-25. 사용자는 기존 설계를 유지하여 XPU 임베딩 조회를 `index_select`로 연결하고 다양한 입력·배치32의 BC 갱신/저장/재개를 최소 검증하도록 요청했다. GPU 문제가 있으면 원인 분리와 해결을 시도하되 논의가 필요한 경우 중단하는 조건이었다.

**현재 상태는 G2 부분 구현·검증 중단이다.** 임베딩과 단일 실제 입력 검사는 통과했으나, 두 판단의 패딩 배치에서 잘못된 기울기를 발견했다. 독립 softmax 역전파에서도 재현됐고 세 가지 attention 실행 대안이 해결하지 못했다. 허용 오차를 완화하지 않았으며 **GPU BC optimizer 갱신은0회**다. 배치32의 갱신·GPU 저장/재개·훈련 시간 비교를 완료한 것으로 취급하지 않는다.

원고는 열거나 수정하지 않았다. 패키지/드라이버·입력 명세·모델 차원/층·학습 방법·배치/학습률/예산·원본 checkpoint·기존 자료를 변경하지 않았다. 새 대전·PPO·NPU 실행은 없다.

## 1. 연결한 코드와 안전 관문

- `instinct/candidate_model.py`: `nn.Embedding`을 상속한 `DeviceEmbedding`을 도입했다. CPU는 기존 forward, XPU는 같은 가중치의 `index_select`를 사용한다. 필드/표 크기·파라미터 이름·state_dict 구조를 유지한다. 현재 사용하지 않는 padding/max_norm/sparse/frequency scaling 옵션은 XPU에서 명시적으로 거절한다.
- `instinct/learning.py`: CPU 기본값을 유지하면서 BC의 장치 지정·모델 전송·장치별 정답 텐서, XPU dropout 난수의 격리/보존과 checkpoint 실행 프로필을 연결했다. 초기 가중치와 CPU dropout seed는 CPU generator만 설정하여 XPU 전역 RNG를 불필요하게 재설정하지 않는다. 재개는 저장 장치를 유지하며 암묵적인 CPU↔XPU 이행을 거절한다.
- `instinct/learning_run.py`: BC 명령의 명시적 `--device cpu|xpu`를 연결했다. XPU PPO/수집은 G3 관문 전이므로 거절한다.
- **기울기 검증 실패 후 `XPU_BC_VALIDATED=False` 관문을 두었다.** XPU `advance_bc()`는 forward/optimizer 전에 오류를 내고 중단한다. 위 장치/RNG/checkpoint 연결은 구현됐지만 GPU 학습·저장·재개가 검증된 기능은 아니다. CLI에 장치 선택지가 있다는 사실이 GPU 학습 사용 허가를 뜻하지 않는다.
- `tests/test_device_bc.py`: CPU 임베딩 출력/중복 ID 기울기, CPU checkpoint 프로필, 장치 변경 거절과 미검증 XPU BC의 갱신 전 차단을 검사한다.

기존 저장 자료의 validator/source/해시 관문을 완화하지 않았다. G2 진단은 과거 checkpoint에서 **가중치만** 읽어 고정 출발점으로 썼으며, 과거 훈련 상태를 새 구현에서 정상 재개했다고 주장하지 않는다. 원본 파일은 유지한다.

## 2. 임베딩·실제 입력 검사

기존 점검 가중치는 `work/learning-runs/input-prep-20261125/after-bc/latest.pt`이고 입력 v2 fingerprint는 `539bd1b3499afa980a10e2d53ee97b1c6817602d2cb2c1efa43c6c2d935c2da6`이다. FP32·평가 모드·dropout-off의 CPU/XPU 출력·역전파를 먼저 비교했다. 이는 BC dropout-on 훈련의 성공 검사가 아니다.

| 검사 | 결과 |
|---|---|
| 폭4/32 × ID 개수1·8·9·12·31·32·33 × 중복/다양한 비연속 CPU ID 배열 | 총28조건의 출력/기울기 대조 통과 |
| 실제145레코드·9후보 단일 판단 | 기울기237개 텐서 통과, 최대 절대 기울기 오차 약 `1.02×10^-6` |
| 같은 단일 판단에 레코드 패딩7개 추가 | logit 불변성 허용치 통과 |
| 실제145/323레코드·9/5후보의 두 판단 배치 | 출력 대조 통과, 역전파 대조 실패 |
| 실제 배치32·마지막 작은 배치 | 앞선 관문 실패로 미실행 |

CPU ID 배열의 비연속성은 장치 전송 시 연속 배열로 바뀔 수 있으므로 이 표만으로 모든 XPU stride 조합을 검사했다고 해석하지 않는다. 실제 레코드 전처리와 후보 순서는 유지했다.

두 판단 검사에서 처음 중단한 파라미터는 `categories.CONTEXT__request_kind.weight`였다.32/64요소가 허용치를 벗어났고 최대 절대 차이는 약0.11053이었다. 단순한 FP32 반올림 차이로 처리할 크기가 아니다. 출력 허용치는 `atol=2×10^-5, rtol=2×10^-4`, 기울기는 `atol=3×10^-5, rtol=3×10^-4`를 유지했다.

## 3. 문제 분리와 해결 시도

### 벡터화와 encoder를 분리

1. CPU에서 만든 동일한128차원 레코드 행을 CPU/GPU encoder와 출력층에 각각 입력했다. 두 판단 출력은 일치했으나, 입력 행의 기울기 최대 차이는 약182.68이었다. 기울기 norm은 CPU약1.228, GPU약1716.67이었다. 본체 파라미터40개 중28개가 허용치를 벗어났다.
2. CPU에서 계산한 동일한 입력 행 기울기를 양쪽 벡터화에 역으로 주입했다. 앞단 파라미터200개 기울기는 모두 허용치 안에서 일치했다.

따라서 이번 오류는 임베딩 우회를 적용한 앞단만으로 설명되지 않으며 encoder 안의 역전파 실행 경로를 더 분리해야 한다.

### attention 경로 변경 진단 — 생산 코드에 적용하지 않음

| 별도 진단 | 결과 |
|---|---|
| SDPA를 MATH backend로 제한 | 같은 기울기 불일치 지속 |
| MHA `need_weights=True`로 다른 연산 경로 사용 | 같은 불일치 지속 |
| Q/K/V·행렬곱·softmax를 명시하고 연속 메모리로 처리 | 출력 대조 통과, 기울기 불일치 지속. 입력 행 최대 오차 약9.87 |

마지막 진단은 dropout-off에서 기존 수식의 연산을 분리한 검사다. 훈련용 attention 구현으로 채택하지 않았고 production의 encoder를 바꾸지 않았다. 세 결과 모두 본체 파라미터28/40의 기울기 검사가 실패했다.

### 독립 연산으로 축소

고정 CPU generator seed537의 FP32 입력과 같은 incoming gradient를 사용했다. 첫 번째 판단의 일부 key 위치를 `-inf`로 마스킹한 softmax를 비교했다.

| 연산/shape | 출력 대조 | 역전파 대조 |
|---|---|---|
| softmax `[2,4,9,9]`, 마지막 축 | 최대 오차 약 `5.96×10^-8` | 통과, 최대 오차 약 `1.04×10^-7` |
| softmax `[2,4,323,323]`, 마지막 축 | 통과, 최대 오차 약 `2.98×10^-8` | **실패**, 최대 오차 약0.30323 |
| batched matmul,323길이/32폭, 두 stride 조건 | 통과 | 양쪽 입력 기울기 모두 기존 허용치 통과 |

행렬곱의 통과는 검사한 조건에 한정된다. softmax의 실패는 Transformer·임베딩·팀·행동 후보가 없어도 나타나므로 연구 입력의 의미 설계로 설명할 수 없다. 임의로 길이를 줄이거나 마스크를 제거하거나 허용치를 완화하는 방법은 사용하지 않았다.

## 4. 시간·메모리와 미측정 범위

주 correctness child process는 약8.85초 후 수치 대조 실패로 종료했다. 이 시간에는 import·checkpoint 로드·CPU 기준 계산·GPU 초기화와 검사가 함께 포함돼 있어 학습 시간이나 추론 지연이 아니다.

실패 전 남긴 마지막 자원 스냅샷의 process peak RSS는 약2.53GiB, XPU allocator peak는 약12.96MiB, 시스템 가용 RAM은 약7.14GiB였다. 이는 두 판단 역전파가 끝난 시점의 전체 peak를 포착한 값이 아니다. CPU 기준 모델과 GPU 모델을 한 프로세스에 함께 둔 진단이므로 단독 BC 학습의 메모리나 과거 G1 대비 증감으로 사용하지 않는다. 가용8GiB 지침 미달 경고는 보존한다.

BC 갱신·GPU checkpoint 저장·재개를 실행하지 않았으므로 **학습 속도 개선율, 저장/재개 비용 변화와 본학습 예산의 충분성은 미측정**이다. CPU 기본 경로와 안전 관문을 포함한134개 회귀 검사는39.307초에 통과했다. 이 회귀 검사는 CPU의 테스트용 갱신을 포함하며 GPU BC 갱신 성공을 뜻하지 않는다.

## 5. 중단 이유와 다음 논의

현재 설치 환경은 임베딩 backward에 이어 길이323의 softmax backward에서도 큰 오차를 보였다. 같은 GPU의 다른 연산들이 통과하므로 GPU 전체의 물리 고장으로 단정하지 않지만, 설치된 Torch/XPU runtime/driver 조합의 신뢰성 문제를 우선 의심한다. 정확한 소유 계층이나 수정 버전은 아직 미확정이며 과거 자원 오류와의 관계도 불명이다.

사용자의 ‘보고가 필요하면 중단 후 논의’ 조건을 적용한다. `index_select` 교체만으로 충분하다는 가정으로 학습을 진행하지 않는다. 다음 선택은 별도 논의 사항이다.

- **권고 우선안:** 현재 환경을 보존하고 다른 고정된 지원 소프트웨어 조합의 최소 임베딩/softmax 재현부터 검사한다. 아직 해결 버전을 확인하지 않았으며 주 환경을 업데이트하지 않았다.
- **대안:** 같은 수식의 softmax 역전파/attention 실행 대안을 별도 검토한다. 연쇄적으로 장치 연산을 직접 대체하는 부담, dropout/재개·수치/메모리 검증 범위를 먼저 고려해야 한다. 이번에 채택/적용하지 않았다.
- CPU 기준 경로는134개 검사를 통과했다. CPU 본학습 실행이나 예산 변경, 독립 NPU 추론 검토를 이번에 자동 시작하지 않는다.

다음 관문은 두 판단·배치32의 올바른 기울기다. 이를 통과한 뒤 BC dropout/optimizer 소수 갱신과 같은 GPU의 cold 재개를 검사한다. G3 PPO와 N1/N2는 미진행이다. 최신 단계 구분은 **G2=BC의 갱신/재개, G3=PPO의 갱신/재개**이며 이전 계획의 G2/G3 분류는 이 사용자 구분에 맞춰 읽는다.

## 증거와 명령

[통합 검증 JSON](../../validation/2026-11-25-gpu-bc-g2-check.json)에 소스/입력/가중치 해시와 원시 결과를 보존한다. 주요 실행 명령은 다음과 같다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_gpu_bc.py --case correctness
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_gradients.py
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_gradients.py --math
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_gradients.py --weights
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_gradients.py --explicit
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_xpu_attention_primitives.py
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python -m unittest discover -s tests
```

분리 진단 스크립트의 `completed`/정상 종료는 비교를 끝냈다는 뜻이다. 통과 여부는 각 결과의 `passed`와 통합 판정을 확인해야 한다. 원시 자료는 `work/learning-runs/gpu-bc-20261125/`에 있으며 원본 checkpoint와 분리했다.
