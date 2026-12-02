# G1 — GPU 실패 위치와 최소 연산 분리

2026-11-25. [장치 검증 계획](../design/accelerator-validation-plan.md)의 G1만 실행했다. **현재 재현되는 실패는 입력 필드의 XPU 임베딩 역전파이며, GPU 학습 사용을 승인할 상태는 아니다.** 과거 자원 오류와 이번 오류가 같은 원인인지는 미확정이다.

후속으로 [원인 해석·해결 후보 검토](gpu-embedding-remedies.md)를 진행했다. `index_select` 조회는 별도 진단에서 실제 모델의 출력/역전파 대조를 통과했으나 생산 코드에 적용한 해결책은 아니다. 아래는 최초 G1의 원래 실행 기록이다.

## 범위와 재현 자료

- 기존 점검용 BC 가중치 `work/learning-runs/input-prep-20261125/after-bc/latest.pt`를 읽었다. 파일 SHA256은 `f1e9150ddad2a50b880e30902dc0907ae21a66b4494cc8fc1f7524ff0b7a2502`, 모델 가중치 해시는 `879c08665229a26b36e9ee7d3ad6db649562b5b761ddca660164ca7d63da09b8`이다. 정식 학습 출발점으로 채택하지 않았다.
- 기존 학습 점검 자료148판단 중 최단145레코드/9후보와 최장323레코드/5후보를 고정 추출했다. 입력 v2 fingerprint는 `539bd1b3499afa980a10e2d53ee97b1c6817602d2cb2c1efa43c6c2d935c2da6`이다. 두 판단은 별도 배치 원소로 유지한다.
- FP32, 기존 구조/가중치, `eval()`과 dropout-off를 유지했다. no-grad 추론과 grad-enabled 진단을 구분했다. 가중치를 전부 불러오고 확률 추출을 하지 않아, 사용되지 않는 생성자 초기화 RNG가 계산 결과에 참여하지 않는다.
- 각 조건은 새 Python 프로세스로 실행하고 120초(미세 연산은60초) watchdog을 두었다. 모든 실행이 한도 안에 종료했다. 기본 forward에 hook이나 내부 동기화를 추가하지 않았다. 단계 분리·anomaly 검사는 별도 조건이다.
- optimizer 생성/갱신0회, 새 대전0전이다. NPU, 본학습/본평가, 패키지/드라이버 변경은 수행하지 않았다. 원고를 열거나 수정하지 않았다.
- [검증 JSON](../../validation/2026-11-25-gpu-g1-check.json)에 입력/가중치/소스 해시, 실행 명령, 단계별 자원 기록, 오류와 traceback, 원시 로그 경로를 보존했다. 원시 자료는 `work/accelerator-g1-20261125/`에 있다.

환경은 Python3.12.11·Torch2.14.1+xpu·Windows11 build26300·Intel Arc140V다. 레지스트리에서 확인한 그래픽 드라이버 버전은 `32.0.101.8626`, 날짜 원문은 `3-11-2026`이다. CIM 조회가 이 세션에서 불가능하여 읽기 전용 레지스트리 조회를 사용했다. 드라이버를 교체하지 않았다.

## 실제 모델에서 확인한 경계

| 조건 | 결과 | 확인 범위 |
|---|---|---|
| 전체 모델,145레코드1판단, no-grad | 통과 | 필드 벡터화→encoder→후보/가치 출력 |
| 전체 모델,323레코드1판단, no-grad | 통과 | 동일 경로, 실제 긴 입력 |
| 전체 모델,두 판단을323행으로 패딩, no-grad | 통과 | CPU 출력 비교, 짧은 후보 쪽 패딩 확률0 확인 |
| 전체 모델,145레코드, grad-enabled | 역전파 실패 | forward와 손실 계산 뒤 동기화까지 완료, `loss.backward()`에서 잘못된 음수 차원 오류 |
| 벡터화·각 encoder·출력 뒤 동기화, 동일 입력 | 역전파 실패 | 모든 forward 단계와 CPU 출력 대조는 통과, 추가 동기화만으로 해결되지 않음 |
| CPU 벡터화→GPU encoder/출력, 동일 입력 | 통과 | encoder/점수층 역전파와 선정한 두 가중치 기울기 비교 통과. GPU 앞단 임베딩/투영 기울기를 검사한 것은 아님 |
| 전체 모델+autograd anomaly 검사 | 역전파 실패 | 필드 값 상태 임베딩의 `EmbeddingBackward0`에서 오류 보고 |
| 실제 상태 임베딩을 필드별 독립 검사 | 역전파 실패 | `ACTION__self_ref`, 가중치3×4·유효 인덱스0이9개인 연산으로 범위 축소 |

통과한 전체 추론의 CPU 대비 최대 절대 logit 오차는 약 `1.91×10^-6`이었다. 기존 허용치 `atol=2×10^-5, rtol=2×10^-4`를 유지했다. CPU 벡터화/GPU 본체 진단의 `score.weight`와 `layers.0.linear1.weight` 기울기 최대 오차는 각각 약 `1.35×10^-6`, `2.83×10^-7`이었다. 선정한 기울기 허용치는 기존 `atol=3×10^-5, rtol=3×10^-4`다. CE 역전파 검사이며 가치 손실이나 optimizer 갱신 검사는 아니다.

실패 메시지는 조건에 따라 `Trying to create tensor with negative dimension ...` 또는 `select(): index -1 out of range for tensor of size [0] at dimension 0`였다. 음수 차원의 구체 숫자는 일정하지 않았다. anomaly 검사에서 확인한 forward 위치는 `CandidateTransformer.field_vectors()`의 `self.states[key](../../...)`다.

## encoder 없는 최소 재현

같은 점검 checkpoint의 `states.ACTION__self_ref.weight` 3×4 FP32 가중치만 사용했다. Transformer·레코드·후보 마스크 없이 각 조건을 새 프로세스에서 실행했다. CPU는 같은 입력/손실의 기준 기울기를 계산했다.

| 인덱스 수/값 | 들어오는 기울기 | XPU 결과 |
|---|---|---|
| 1개, 모두0 | 합계 손실의1 | 통과, CPU 기울기 일치 |
| 8개, 모두0 | 동일 | 통과, CPU 기울기 일치 |
| 9개, 모두0 | 동일 | 역전파 실패 |
| 12개, 모두0 | 동일 | 통과, CPU 기울기 일치 |
| 9개,0·1·2 반복 | 동일 | 역전파 실패 |
| 9개, 모두0 | 명시적인 연속 메모리의 서로 다른 FP32 기울기 | 역전파 실패 |

실패한9개 조건들도 forward의 CPU 대조는 통과했고 인덱스는 범위0~2 안이었다. 따라서 **잘못된 범주 인덱스, encoder/attention, 레코드 패딩, 후보 마스크가 이 최소 실패의 필수 조건은 아니다.** 합계 손실의 stride0 기울기만으로 설명할 수도 없다. 이 표 밖의 길이가 모두 성공/실패한다고 추정하지 않는다.

핵심 연산은 다음과 같다. 실제 진단 스크립트는 고정 가중치·CPU 비교·동기화·오류 로그를 함께 사용한다.

```python
embedding = torch.nn.Embedding.from_pretrained(existing_weight.to("xpu"), freeze=False)
indices = torch.zeros(9, dtype=torch.long, device="xpu")
embedding(indices).sum().backward()
torch.xpu.synchronize()
```

## 사실과 가설의 구분

**확인한 사실:** 현재 설치 환경의 XPU 임베딩 역전파에는 입력 길이에 따라 달라지는 재현 가능한 실패가 있다. CPU는 같은 가중치·입력·손실을 처리한다. 기존 모델의 실제 역전파도 해당 연산에서 실패하고, 이 GPU 앞단을 제외한 진단은 통과했다. 현재 모델 크기가 커서만 발생하는 오류로 해석할 근거는 없다.

**강하게 시사되지만 아직 소유 계층이 미확정인 원인:** 설치된 Torch/oneAPI/드라이버 경로의 embedding backward 구현 또는 그 하위 연산 문제다. 네이티브 커널 중 어디가 잘못됐는지, 다른 버전에서 해결되는지, 범주/참조의32차원 임베딩에도 같은 경계가 적용되는지는 검사하지 않았다. 특정 기술/효과의 의미를 잘못 설계해서 생긴 학습 문제로 볼 증거도 없다.

**과거 오류:** 2026-11-24 기록의 `UR_RESULT_ERROR_OUT_OF_RESOURCES`는 이번 최소 실행에서는 재현되지 않았다. 당시 기록에는 실패 단계/traceback이 없고 입력/소스도 지금과 다르다. 이번 임베딩 문제가 과거 오류의 원인이었다고 연결하거나 과거 오류가 해결됐다고 선언하지 않는다.

**메모리 해석:** 전체 모델 실패 직전 안전한 측정의 XPU allocator peak는 약10.9MiB, 프로세스 peak RSS는 약2.07GiB였다. 이 값은 실패한 backward 도중의 실제 peak나 드라이버 전체 사용량이 아니다. 시스템 가용 RAM이8GiB 지침 아래인 시점도 기록했다. 작은 독립 연산에서도 같은 오류가 나므로 단순한 모델 메모리 초과 가설의 우선순위는 낮아지지만, 이 기록만으로 모든 공유 메모리/드라이버 자원 문제를 배제하지 않는다.

## 다음 단계와 변경하지 않은 사항

G1의 실패 경계 분리는 완료했다. G2의 optimizer/배치32 학습 연결 전에는 이 임베딩 역전파 문제를 해결하거나, 같은 출력·기울기를 보존하는 대체 연산을 검증해야 한다. 범주 수·32/4/32 표현 폭·모델/배치·FP32·자료/예산을 변경하는 방식은 채택하지 않았다. one-hot/행렬곱 등 동등 연산이나 검증된 runtime 변경은 후속 검토 후보이며 현재 시스템에 적용한 해결책이 아니다.

이번 단일/두 판단 진단으로 BC dropout-on 학습, PPO 갱신, 장치 난수·저장/재개, 대규모 배치, GPU 속도 우위가 검증된 것은 아니다. 프로세스별 약6~10초에는 import·CPU checkpoint 로드·장치 초기화 등이 포함되므로 추론 지연이나 학습 처리량으로 사용하지 않는다.

검증 후 기존27개 생산 소스, checkpoint가 기록한6개 설정 파일, 원본 가중치와 추출 입력의 SHA256 불변을 확인했다. 기존 전체 자료/원고를 포괄하는 해시 순회는 수행하지 않았다.

## 재실행 도구

`scripts/diagnose_gpu_g1.py`는 실제 입력과 전체/분리 경로, `scripts/check_xpu_embedding_g1.py`는 최소 임베딩 연산을 검사한다. 기존 결과를 덮어쓰지 않도록 새 `work/` 폴더를 지정한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_g1.py --run-root work/accelerator-g1-repeat --prepare
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/diagnose_gpu_g1.py --run-root work/accelerator-g1-repeat --case grad --selection short
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_xpu_embedding_g1.py --run-root work/accelerator-g1-repeat
```

점검 checkpoint/분할 자료는 Git에서 제외된 로컬 의존 파일이다. 이 명령만으로 자료가 없는 외부 checkout에서 재현된다고 주장하지 않는다. 실행한 당시 명령과 스크립트 해시는 검증 JSON에 있으며, 이후 결과 덮어쓰기 방지를 위한 `--run-root` 인자를 추가했다.
