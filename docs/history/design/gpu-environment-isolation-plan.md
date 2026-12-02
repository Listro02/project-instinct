# GPU 소프트웨어 조합·드라이버 원인 분리 계획

## 후속 A/B 실행 결과

사용자 요청으로 [A/B 최소 검증](../execution/gpu-xpu-ab-results.md)을 실행했다. A는 기존 오류를 재현했고 B는 같은8626 driver에서6개 primitive 조건을 모두 통과했다. 주 환경/driver는 유지했다. 다음은 B의 실제 모델/G2 검증 권고이며 아직 주 환경 전환·정식 학습 버전 채택을 하지 않았다. 아래 본문의 ‘설치 전/미실행’ 표시는 이 계획을 세운 당시 이력이다.

2026-11-25. 사용자는 현재 환경을 유지하고 별도 Torch/XPU 환경을 검토하며 드라이버까지 고려해 원인을 분석하는 방향을 채택했다. **이번 작업은 읽기 전용 조사와 계획 수립이다.** 환경 생성·패키지 설치/업데이트·드라이버 변경·추가 모델/기울기 검사는 실행하지 않았다. 장치 정보와 실제 로드 DLL 확인을 위해 별도 프로세스에서 XPU 초기화만 수행했다. 생산 코드·원고·연구 설정은 수정하지 않았다.

## 1. 현재 확인한 구성

| 계층 | 실측/확인 내용 |
|---|---|
| 장비 | Core Ultra7 258V / Intel Arc140V, Lunar Lake 계열 |
| Python·Torch | Python3.12.11, Torch2.14.1+xpu, 보고 commit `5c4886908584029761b579af026dcfb627c84070` |
| wheel 의존 런타임 | intel-sycl-rt·dpcpp-cpp-rt·주요 Intel runtime2026.1.0, triton-xpu3.8.0 |
| 실제 SYCL/UR DLL | `.venv/Library/bin/sycl9.dll`2026.1.0.0, `ur_loader.dll`0.12.0 및 Level Zero adapter DLL |
| 실제 호스트 DLL | Windows의 `ze_loader.dll`1.27.0, DriverStore의 `ze_intel_gpu64.dll`·`igc64.dll`32.0.101.8626 |
| 레지스트리 드라이버 | Intel Corporation32.0.101.8626, 날짜 원문 `3-11-2026` |
| OS | Python 판별 Windows11 build26300, 레지스트리 DisplayVersion26H2·UBR10075. ProductName은 Windows10 Home으로 남아 있어 개별 문자열만으로 OS를 재분류하지 않음 |
| 환경 변수/경로 | 확인한 ONEAPI/SYCL 선택 변수는 미설정, PATH의 Intel/oneAPI 항목은 없음 |

주요 런타임 패키지 버전은 Torch가 METADATA에서 요구한 버전과 일치했다. 조사한 DLL에서는 외부 oneAPI가 가상환경 런타임을 덮어 읽은 증거를 찾지 못했다. 모든 가능한 DLL 충돌을 배제한 것은 아니며, Level Zero V1/V2 DLL이 로드됐다는 사실만으로 실제 사용 adapter를 단정하지 않는다. 서로 다른 계층의 DLL 버전 숫자를 직접 비교하여 불일치라고 선언하지 않는다.

## 2. 공식 안내 및 유사 사례

### 버전별 드라이버 설치 안내

Intel의 [PyTorch2.14 전제조건](https://www.intel.com/content/www/us/en/developer/articles/tool/pytorch-prerequisites-for-intel-gpu/2-14.html)의 검색 색인 본문은 Windows 드라이버32.0.101.8801 이상을 안내하고 Lunar Lake를 확인 장비에 포함한다. 현재8626은 그 안내 수치보다 낮다. 직접 페이지 열기는 cache miss였으므로 전체 본문을 읽은 출처와 구별해 기록한다.

직접 읽은 [2.12 안내](https://www.intel.com/content/www/us/en/developer/articles/tool/pytorch-prerequisites-for-intel-gpu/2-12.html)는8724 이상, [2.11 안내](https://www.intel.com/content/www/us/en/developer/articles/tool/pytorch-prerequisites-for-intel-gpu/2-11.html)는 `32.0.101.6127_101.6044`를 제시한다. 이 문서들은 최신 드라이버를 권고하며 개정될 수 있다. 숫자 비교만으로 하위 버전 조합의 호환성이나 현재 드라이버가 오류의 원인이라는 결론을 보장하지 않는다. 특히2.12/2.13을 무조건 ‘안정판이니 현재 driver와 맞는다’고 선택할 수 없다.

wheel 사용자는 runtime 의존성이 설치되므로 전체 oneAPI/Deep Learning Essentials를 별도로 설치할 필요가 없다는 안내도 확인했다. 이전 Torch를 검증할 때 현재2026.1.0 runtime을 강제로 유지하지 않고 **해당 wheel이 요구하는 runtime 묶음**을 별도 환경에 설치해야 한다. 공식 배포 경로는 [PyTorch XPU 시작 안내](https://docs.pytorch.org/docs/stable/notes/get_start_xpu.html)와 [XPU wheel index](https://download.pytorch.org/whl/xpu/torch/)다.2.11.0+xpu의 Python3.12/Windows wheel을 확인했다.2.14.1은 로컬 lock/설치 METADATA로 확인했으며 이번 web index는 최신 내용이 모두 노출되지 않아 재설치 시 정확한 wheel 가용성/해시를 다시 확인한다.

### softmax와 매우 유사한 공개 보고

[Intel torch-xpu-ops #4772](https://github.com/intel/torch-xpu-ops/issues/4772)는 B70/Linux의 FP32 softmax에서 길이257~384는 출력이 맞아도 backward가 틀리는 현상을 보고했다. 우리 길이323의 실패와 양상이 유사하다. 후속 댓글에는 같은 Torch2.13.0과 더 새 Linux driver 조건에서 수치 검사가 통과한 결과가 있고, 이슈는 닫혔다. 정확한 원인 패치나 Windows 수정 버전을 확정한 근거는 아니다.

우리 환경은 Arc140V/Windows/Torch2.14.1로 하드웨어·OS·Torch 버전이 다르다. 별도 장비의 정상 결과는 driver만 통제하여 바꾼 우리의 실험이 아니다. 따라서 이는 **드라이버/컴파일 runtime 가설의 우선순위를 높이는 단서**로 사용하고 동일 결함이나 해결을 단정하지 않는다. 이슈의 큰 shape 전수 스캔/장치 손실 재현을 그대로 실행할 필요는 없다. 이미 확보한 작은 길이9/323 비교를 우선 사용한다.

### 현재와 같은 driver 버전의 다른 보고

[Intel Community의8626 학습 오류 보고](https://community.intel.com/t/graphics-driver-32-0-101-8626-issue-with-training-ai-models/137604)는 드라이버/oneAPI 변경 뒤 DEVICE_LOST가 발생하고 이전 driver에서 동작했다고 기록한다. 프레임워크/oneAPI 조건이 충분히 확정되지 않은 개별 보고다. 우리 softmax 오차나 과거 `OUT_OF_RESOURCES`와 같은 원인이라는 증거는 아니며,8509로 즉시 내리자는 권고 근거로 사용하지 않는다.

## 3. 우선순위가 달라진 가설

| 가설 | 현재 해석 | 구별할 방법 |
|---|---|---|
| Torch 연산 또는 묶음 runtime의 버전 의존 결함 | 가능성 높음. 기본 embedding/softmax에 최소 재현이 있음 | driver 고정, 별도 환경의 같은 버전/다른 버전 비교 |
| driver·IGC와 runtime의 조합 문제 | 우선 검토. 공식 안내와 현 driver 차이, 유사 사례 존재 | wheel/runtime 고정 후 driver만 바꾸는 별도 비교가 최종적으로 필요 |
| 설치 상태나 DLL 경로 오염 | 조사한 범위에서 뚜렷한 증거 없음 | 같은 wheel 묶음의 깨끗한 환경과 실제 DLL 경로 비교 |
| 모델/관측 설계 오류 | 독립 primitive에서도 실패해 설명력이 낮음 | 같은 고정 입력의 CPU·수식 기준과 대조 유지 |
| GPU 물리 고장/OS 문제 | 현재 근거로 단정 불가 | 문서 기준에 맞는 조합에서도 실패할 때 추가 검토. 정확 OS build 지원은 미확정 |

드라이버는 장치 인식뿐 아니라 GPU 코드의 컴파일·실행·메모리 동작과 연결된다. `.to('xpu')`나 작은 행렬곱이 통과해도 다른 연산의 정확성이 보장되지는 않는다. ‘소프트웨어 문제’에는 Torch 라이브러리뿐 아니라 driver/컴파일러와의 조합도 포함한다.

## 4. 별도 환경 비교안 — 아직 버전 채택/설치하지 않음

Python3.12와 driver8626을 고정하고 다음 두 조건부터 제안한다. 별도 환경은 `work/accelerator-envs/` 아래에 만들고 프로젝트 `.venv`, `pyproject.toml`, `uv.lock`은 유지한다. 각 환경은 독립된 실행 파일/의존성 목록/해시와 캐시 경로를 사용하며 현재 site-packages를 물려받지 않는다. 프로젝트 Python 관리 원칙에 따라 uv로 명시적인 환경 경로를 지정한다.

처음에는 Torch와 그 필수 의존성으로 eager 임베딩/softmax만 확인한다. `torch.compile`·IPEX·전역 oneAPI/SDK 추가 설치는 초기 범위에 넣지 않는다. 모델 검증이 가능한 환경에만 기존 프로젝트의 고정 의존성을 추가해 최소 연산 문제와 전체 프로젝트의 의존성 문제를 구별한다.

| 후보 | Torch/runtime 묶음 | 목적 | 해석의 주의점 |
|---|---|---|---|
| A | 현재와 같은2.14.1+xpu 공식 wheel 및 정확 의존성, 깨끗한 별도 환경 | 기존 설치 상태·DLL 선택의 영향 확인 | 같은 구버전 driver를 사용하므로 실패해도 Torch 코드 단독 결함으로 확정할 수 없음 |
| B | **2.11.0+xpu를 첫 이전 버전 후보**로 검토, wheel이 요구하는 runtime | driver를 바꾸지 않고 software 묶음 의존성 확인 | 문서/드라이버 사전 확인과 실제 테스트가 필요. 아직 해결 조합이 아님 |
| C | A/B의 환경을 그대로 두고 검토한 driver 한 버전만 변경 | driver 차이에 따른 결과 확인 | PC 전체 driver가 바뀌므로 ‘현재 환경 유지’ 범위를 넘어서는 별도 논의 단계 |

동일 버전 A는 환경 오염 원인을 분리하는 대조이고 B가 대체 묶음 후보다. 설치 용량을 먼저 확인하고 두 환경을 무조건 동시에 설치하지 않는다. 다운로드 wheel과 의존성 해시·기록 시점의 공식 안내를 고정한다. 현재 버전의 wheel을 구할 수 없으면 유사 버전으로 조용히 대체하지 않고 A를 수행하지 못한 이유를 기록한다.

가상환경은 Python 패키지를 나누지만 **Windows 그래픽 driver·OS·GPU 자체를 격리하지 않는다.** WSL도 host GPU driver를 사용하므로 driver를 바꾸지 않는 독립 대조로 취급하지 않는다. driver 설치/재부팅과 OEM/Intel 제공 버전의 선택은 이번 작업에 포함하지 않았다.8801을 우리 오류가 수정된 특정 버전으로 지정하거나 최신 driver면 해결된다고 주장하지 않는다.

## 5. 각 환경에서 수행할 최소 검사

1. Python/Torch/wheel·runtime·driver와 실제 로드 DLL을 기록한다. 비의도 CPU fallback 없이 XPU를 명시한다.
2. 고정 값으로 native 임베딩과 `index_select`를 각각 확인한다.4/32폭과 기존 실패9개 ID, 중복 ID의 출력/기울기를 검사한다.
3. 길이9/323 softmax의 같은 FP32 입력·마스크·incoming gradient를 CPU 및 해석적 기울기와 비교한다. 한 조건이라도 실패하면 모델 학습으로 확대하지 않는다.
4. 통과한 환경에서만 고정된 실제145/323레코드의 단일/두 판단을 대조하고, 이후 배치32로 확대한다.
5. 이 관문을 통과한 뒤에 G2의 dropout-on BC 소수 갱신·저장/cold 재개·시간/메모리를 검증한다. G3 PPO는 그다음이다.

이전 Torch에서 필요한 API가 없으면 수치 오류와 API 지원 부족을 구별한다. 버전이 다른 optimizer/checkpoint를 정상 재개하거나 old source 관문을 약화하지 않는다. 모델 대조는 기록된 CPU tensor 가중치의 명시적 weights-only 진단으로 시작하고 각 환경의 학습 상태는 새로 만든다. 모델 차원/층·마스크/후보·FP32·배치/학습법·허용 오차는 유지한다.

### 결과를 읽는 기준

- A가 실패하고 B가 통과하면 software 묶음/driver 조합 의존성이 확인된다. Torch 소스만의 원인으로 단정하지 않는다.
- A가 통과하면 설치된 package bytes/DLL/환경 변수를 비교하여 원인을 좁힌다. 주 환경을 즉시 덮어쓰지 않는다.
- A/B가 모두 실패하면 공통 driver/OS 영향은 여전히 남는다. 가능하면 C를 별도 논의한다.
- driver만 바꾼 C에서 같은 A의 결과가 달라지면 driver의 인과적 기여에 대한 근거가 강해진다. 다른 패키지를 동시에 바꾸지 않는다.

현재 `XPU_BC_VALIDATED=False`와 CPU 기본 경로는 유지한다. 이번에 새 환경/driver 조합의 통과나 학습 예산을 확정하지 않았다.

## 6. 기록

[조사 JSON](../../validation/2026-11-25-gpu-environment-review.json)에 설치 패키지·의존성/실제 DLL/driver·보존 해시·출처·미실행 범위를 기록한다. 상세 로컬 inventory는 `work/gpu-environment-review-20261125/`에 있다. 이번 작업에 optimizer 갱신·새 대전·본학습·원고 접근은 없다.
