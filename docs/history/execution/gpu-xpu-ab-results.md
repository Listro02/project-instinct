# A/B 별도 Torch/XPU 환경의 최소 연산 검증

2026-11-25. 사용자 요청에 따라 기존 환경과 driver를 보존하면서 A(Torch2.14.1+xpu)와 B(Torch2.11.0+xpu)를 별도 설치하고 임베딩·softmax의 출력과 역전파만 검사했다.

**결과: A는 기존 실패를 재현했고 B는6개 조건 모두 통과했다.** 현재 GPU/driver를 유지한 채 Torch/runtime 묶음을 바꾸어 결과가 달라졌다. B를 실제 모델의 다음 G2 검증 후보로 권고한다. 주 환경 전환이나 GPU BC 차단 해제, 본학습 채택은 하지 않았다.

## 1. 설치와 격리

| 항목 | A | B |
|---|---|---|
| 환경 | `work/accelerator-envs/a` | `work/accelerator-envs/b` |
| Python | 3.12.11 | 3.12.11 |
| Torch | 2.14.1+xpu | 2.11.0+xpu |
| SYCL/DPC++·UR runtime 패키지 | 2026.1.0 | 2025.3.2 |
| oneMKL runtime | 2026.1.0 | 2025.3.1 |
| triton-xpu(필수 의존성, 이번에 compile 미사용) | 3.8.0 | 3.7.0 |
| Windows graphics driver | 32.0.101.8626 | 동일 |
| Level Zero에서 보고한 driver 표기 | 1.14.37111 | 동일 |
| 설치 패키지 수 | 30 | 30 |
| `uv pip check` | 통과 | 통과 |

Windows 드라이버 번호와 Level Zero 보고 번호는 계층이 다른 표기이며 서로 다르다는 이유로 오류라고 해석하지 않는다. 실제 장치는 양쪽 모두 Intel Arc140V, platform은 Level-Zero V2였다. runtime은 각 격리 환경에서, host driver DLL은 양쪽 같은 Windows DriverStore에서 읽었음을 확인했다.

A는 **원래 `uv.lock`에서 Torch의 필수 의존성 closure만 추출해 버전/해시를 그대로 고정**했다. Torch/triton wheel은 lock의 공식 직접 URL과 SHA256을 사용했다. B는 공식 XPU index의2.11.0+xpu를 uv로 해결하고 wheel이 요구하는 runtime을 해시 lock으로 고정했다. 현재2026.1 runtime을 B에 강제하지 않았다. 재현용 [A requirements](../../../config/diagnostics/xpu-ab-20261125/A-requirements.txt)와 [B requirements](../../../config/diagnostics/xpu-ab-20261125/B-requirements.txt)를 별도 보존했다. 주 `pyproject.toml`/`uv.lock`은 바꾸지 않았다.

두 환경은 같은 base Python을 사용하고 system-site-packages를 사용하지 않는다. 설치는 `--link-mode copy`·`--require-hashes`로 수행했다. 검사 child의 PATH에서 주 `.venv` 항목을 제외하고 VIRTUAL_ENV를 각각 지정했으며, user site/PYTHONPATH를 사용하지 않았다. 실제 로드된 관련 DLL에 주 `.venv`가 끼어 있지 않음을 확인했다. SYCL cache 경로도 환경별로 분리했다. host OS/driver와 driver 내부 cache까지 독립화한 것은 아니다.

설치 초기에 기본 cache 접근/네트워크 제한과 B의 index 우선순위 오류가 있었다. 작업 폴더의 명시적 cache와 허용된 네트워크 실행, XPU 우선 index로 수정하여 같은 요청 버전의 설치를 완료했다. A의 일시적 cache rename 경고도 재시도 후 설치가 완료됐다. 최종 hash 설치·의존성 검사 결과를 사용하며 초기 실패를 GPU 연산 결과로 취급하지 않는다.

## 2. 동일 입력·비교 기준

- 각 조건은 **새 프로세스**에서 명시적으로 XPU를 사용했다. 환경당6조건, 총12프로세스다. timeout/DEVICE_LOST는 발생하지 않았다.
- FP32, CPU2 threads, 기존 출력 허용치 `atol=2×10^-5, rtol=2×10^-4`, 기울기 `atol=3×10^-5, rtol=3×10^-4`를 유지했다. AMP·양자화·`torch.compile`·adapter 강제 전환은 사용하지 않았다.
- 폭4의 임베딩은3행 표/9개0 ID, 폭32는11행 표/9개 유효 혼합 ID를 사용했다. 표와 incoming gradient는 고정 arange 값이다. CPU native backward를 행별 합산 수식과 먼저 비교했다.
- softmax는 `[2,4,L,L]`, L=9/323을 사용했다. 첫 판단의 뒤쪽 key를 `-inf`로 마스킹했다. CPU generator seed537로 한 번 생성한 **같은 FP32 binary 파일**을 양쪽에서 읽고 SHA256을 확인했다. 버전별 RNG가 같은 seed에서 같을 것이라고 가정하지 않았다.
- CPU softmax backward를 해석적 기울기 \(p\odot(g-\sum(g\odot p))\)와 대조한 뒤 XPU를 비교했다. 모든 CPU 수식 대조는 통과했다. XPU 결과는 CPU로 복사하여 수치/유한성을 검사했다.
- NumPy·poke-env·OpenVINO 등 프로젝트의 추가 패키지는 설치하지 않았다. 이번 primitive에는 필요하지 않으며 두 환경의 Torch 필수 의존성은 완전했다. 모델/학습 검증에 필요한 프로젝트 패키지는 다음 단계다.

## 3. 결과

| 검사 | A 출력 | A 역전파 | B 출력 | B 역전파 |
|---|---|---|---|---|
| native 임베딩, 폭4·9 ID | 일치 | 예외 발생 | 일치 | 일치 |
| `index_select`, 폭4·9 ID | 일치 | 일치 | 일치 | 일치 |
| native 임베딩, 폭32·9 ID | 일치 | 예외 발생 | 일치 | 일치 |
| `index_select`, 폭32·9 ID | 일치 | 일치 | 일치 | 일치 |
| masked softmax, 길이9 | 일치 | 일치 | 일치 | 일치 |
| masked softmax, 길이323 | 일치 | **수치 불일치** | 일치 | 일치 |

A의 native 임베딩 오류는 `select(): index -1 out of range for tensor of size [0] at dimension 0`으로, 기존 역전파 실패와 같은 메시지였다. 조회 결과는 맞았고9개 ID는 모두 유효했다. 폭32에서도 재현하여 값 상태의4차원에만 한정된 증상으로 보지 않는다.

길이323 softmax의 최대 절대 오차:

| 비교 | A | B |
|---|---:|---:|
| 출력 vs CPU | `2.9802322×10^-8` | `2.9802322×10^-8` |
| 역전파 vs CPU | **`0.3032296896`** | `5.9604645×10^-8` |
| 역전파 vs 해석적 수식 | **`0.3032296896`** | `5.9604645×10^-8` |

A의 잘못된 기울기도 유한한 값이었다. loss/gradient의 finite 검사만으로 이 오류를 검출할 수 없으므로 출력·기울기 대조 관문을 유지해야 한다. B의 임베딩4조건은 모두 CPU/수식 기울기와 최대 오차0이었다. 길이9 softmax 역전파는 양쪽 약 `1.04×10^-7`로 통과했다.

## 4. 원인 해석

**확인한 사실:** GPU·Windows driver·Python·입력 파일을 유지한 상황에서 A/B 결과가 달랐다. 깨끗한 A에서도 기존 두 문제가 재현되었고, A와 주 환경의 핵심 `torch_xpu.dll`, `torch_cpu.dll`, `sycl9.dll`, `ur_loader.dll`4개는 SHA256이 같았다. 원래 설치만의 손상이나 주 프로젝트 코드의 입력 구성 오류라는 설명은 약해졌다.

**가능성이 높은 범위:** Torch의 XPU kernel, 함께 배포된 SYCL/UR/compiler/runtime, 그리고 driver와의 조합에 따른 문제다. A와 B에서 이 묶음들이 함께 바뀌었으므로 **Torch2.14.1 코드만의 결함인지,2026.1 runtime인지,8626 driver와의 상호작용인지 아직 나눌 수 없다.** 단일 라이브러리만 임의로 교체하여 묶음 의존성을 깨는 방법은 사용하지 않았다.

B가 같은 driver에서 통과했으므로 최소 검사 단계에서는 driver를 바꾸지 않고 진행할 수 있는 후보를 확보했다. GPU 물리 고장이나8626이 모든 XPU 계산을 잘못한다는 결론을 지지하지 않는다. 반대로8626이 A에 충분히 호환된다는 뜻도 아니다. driver 변경 비교(C)를 이번에 수행한 것은 아니다.

## 5. 다음 진행 여부

**권고: B를 별도 환경으로 유지한 채 G2의 실제 모델 검증으로 진행한다.** 순서는 다음과 같다.

1. 모델/전처리에 필요한 기존 프로젝트 의존성을 B에 고정해 추가하고, primitive 결과가 유지되는지 확인한다.
2. 같은 점검 가중치의 명시적 weights-only 진단으로 실제 단일/두 판단과 패딩의 출력·전체 기울기를 대조한다.
3. 통과하면 실제 배치32/마지막 작은 배치, 이후 dropout-on BC 소수 갱신·저장/cold 재개를 확인한다.

현재 채택한 `index_select`는 B에서도 통과했으므로 그대로 유지하여 다음 비교의 변경 변수를 줄이는 방향을 권고한다. B의 native 임베딩이 통과했다는 이유로 production 구현을 자동 되돌리지 않았다. B에서 모델 전체·dropout·optimizer가 아직 검증되지 않았으므로 주 환경 전환이나 정식 연구 Torch 버전 채택은 별도 판단이다.

원래2.14 checkpoint의 optimizer/RNG/훈련 상태를2.11에서 그대로 재개하지 않는다. source/runtime gate를 약화하지 않고 기록된 weights-only 출발점과 새 진단 상태를 사용한다. `XPU_BC_VALIDATED=False`는 유지했다. B의 primitive 통과만으로 전역 차단을 해제하여2.14 경로까지 허용해서는 안 된다.

## 6. 시간·보관·보존 확인

- A의6개 프로세스 wall 합계는 약49.071초, B는33.341초였다. import·장치 초기화/compile·CPU 비교·실패 처리가 섞이고 첫 프로세스 시간이 더 길다. **Torch 속도 비교나 학습 시간 추정으로 쓰지 않는다.** 각 조건1회이며 반복 통계는 없다.
- 설치 로그의 준비/설치 시간은 A56.64/22.51초, B47.66/10.98초다. cache 조건이 달라 성능 비교가 아니다.
- 검사 후 환경 파일 크기는 A약3.740GiB, B4.276GiB, 각 download cache는3.712/4.250GiB였다. 합계 약15.98GiB를 별도 설치/캐시로 보관했다. 실제 디스크 블록 크기와 다를 수 있다. 학습 산출물·RAM 예산과 구별하며 기존 예산을 바꾸거나 자료를 자동 삭제하지 않았다.
- 주 환경의46개 설치 패키지 METADATA·버전과6개 보존 파일(`pyproject.toml`, `uv.lock`, 주요 생산 소스, 주 pyvenv.cfg)의 SHA256 불변을 확인했다. 모든 probe에서 driver8626을 확인했다.
- 생산 코드·연구 설정·원본 가중치/학습 자료·원고는 수정하지 않았다. optimizer 갱신·모델 학습·새 대전·NPU 실행은0회다.

## 증거와 재현 설정

[통합 검증 JSON](../../validation/2026-11-25-xpu-ab-check.json)에 패키지·해시·입력·명령·실제 로드 DLL·오류/오차를 기록했다. 상세 설치/검사 로그와 고정 binary 입력은 `work/accelerator-envs/ab-20261125/`에 있다. `scripts/check_isolated_xpu.py`는 프로젝트 모델을 import하지 않는 독립 primitive runner다.

설치는 각 환경의 Python을 명시한 `uv pip sync --require-hashes --link-mode copy`를 사용했다. B lock 생성에는 XPU index를 우선순위 index로, PyPI를 default index로 지정했다. 재현 명령·정확한 lock·원시 입력이 함께 필요하며 기존 결과를 덮어쓰지 않는다. 이번 검증은 이 장비/driver·여섯 조건의 결과이며 모든 모델이나 장치에 대한 일반 보장이 아니다.
