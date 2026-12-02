# 최종 모델 점검과 재평가

논문의 최종 평가에서는 모방학습 epoch 2 모델과 모방 후 강화학습 주기 2 모델을 사용했다. 저장소에는 두 모델의 추론 가중치, 입력 버전과 해시, 합성 점검 입력을 둔다. 팀 원문과 원시 재생 기록의 보존 범위는 [실험 자료의 공개 범위](../data-availability.md)에 있다.

## 공개 파일로 모델 점검

Windows의 잠금 환경에서 실행한다. 모델 두 개는 `reproduction/evaluation/models/paper-v1/`에 있다. 점검은 파일 SHA-256, 모델 가중치 해시와 소스·입력 버전을 대조한 뒤 [합성 입력](../../fixtures/model-check-input.json)의 행동 후보 중 하나를 선택한다. 팀 원문, 원시 재생 기록, Showdown 설치 없이 이 명령을 실행할 수 있다.

```powershell
uv sync --all-extras --locked
uv run --all-extras --locked python -m reproduction.evaluation.check_models
```

[모델과 입력의 해시](public-assets.json)는 [원본 목록](assets.json)과 연결된다. 합성 입력의 선택은 실행 확인용이다. 논문에 기록된 표의 값을 확인하려면 [표 재집계](../tables/README.md)를 사용한다.

## 보존 입력으로 정식 재평가

논문의 대진과 지연 표본을 그대로 재평가하려면 최종 팀 원문 네 개와 T19 전달본, 개발 대전 6건의 재생 증거, 표본 24개를 포함한 전체 입력 묶음이 필요하다. 저장소에서는 기존 입력의 이름과 해시를 확인할 수 있다. 보존 묶음은 로컬 `work/reevaluation-inputs/`에 있다. 원본 입력을 사용할 때는 아래 예시의 `--public`을 생략하고 그 원본 묶음의 경로를 지정한다. `--public`은 경로를 정리한 전체 사본의 해시 목록을 선택한다.

```powershell
$bundle = 'work/reevaluation-inputs/paper-v1-public'
uv run --all-extras --locked python -m instinct.server setup
uv run --all-extras --locked python reproduction/evaluation/reevaluate.py prepare --public --bundle $bundle --output work/research-runs/reevaluation-paper-v1
uv run --all-extras --locked python scripts/final_evaluation.py validate --output work/research-runs/reevaluation-paper-v1
uv run --all-extras --locked python scripts/final_evaluation.py run --output work/research-runs/reevaluation-paper-v1
```

`prepare`는 새 폴더에 108전, 지연 호출 288회, 결과 보고 1건의 계획과 빈 장부를 만든다. `run --max-jobs 1`은 첫 작업만 실행한다. 새 계획의 누적 예산은 3,600초이며, 논문 당시의 연장 계측은 [기존 감사 기록](../../docs/final-results-audit-2026-11-27.md)에 있다. 작은 재평가만 수행하려면 별도의 새 출력 폴더에서 `reevaluate.py smoke --public --bundle $bundle --output <새 경로>`를 실행한다.

이전 검증에서 원본과 경로를 정리한 전체 사본의 가중치, 24개 모델 입력, 세 정책의 행동 72개가 일치했다. 전체 묶음을 사용한 개발 기록 재생과 T19 포함 점검 대전의 범위는 [기존 검증](verification.json)과 [원본·사본 대조](public-verification.json)에 있다.
