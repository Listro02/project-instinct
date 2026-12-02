# 논문 표 VI–XII 재집계

[입력 자료](inputs.json)와 [집계 스크립트](rebuild_tables.py)로 논문의 결과 표 일곱 개를 다시 만들 수 있다. 입력에는 저장된 학습 요약, 정상 완료한 최종 전투 108전의 결과와 메모리 수치, 지연 호출 288회의 계측값 및 단계별 시간이 들어 있다.

## 실행

이 폴더를 복사한 뒤 해당 위치에서 실행한다. Python 표준 라이브러리를 사용한다.

```powershell
python rebuild_tables.py --output-dir rebuilt
```

기본 입력은 스크립트와 같은 폴더의 `inputs.json`이다. 다른 입력을 지정하려면 `--input`을 사용한다. 결과는 `table-vi.csv`부터 `table-xii.csv`까지 UTF-8 CSV 7개로 저장된다. 프로젝트의 `work/` 기록이나 모델 가중치를 읽지 않고, 새 대전·학습·계측도 실행하지 않는다.

## 표별 출처와 집계 방법

아래 `training_summary`, `collection_state`, `final_plan`, `final_state`, `evaluation_summary`는 `inputs.json`의 `sources`에 원래 프로젝트 경로와 파일 SHA256이 기록되어 있다. 이 경로는 출처를 확인하는 데 사용한다.

| 논문 표 | 집계 입력 | 원본 기록과 계산 |
|---|---|---|
| VI 모방학습의 epoch별 학습 및 개발 검증 결과 | `bc_history` | `training_summary.bc_history`에 기록한 epoch 1–6의 `train_ce`, `ce`, `accuracy`를 사용한다. 교사 선택 일치율은 백분율로 표시한다. |
| VII 강화학습 전후의 개발 검증 전투 결과 | `rl_development` | `training_summary.rl_development`의 강화학습 시작 전과 주기 1–5의 승·패·무를 사용한다. 각 검증 시점의 평균 전투 결과 점수는 `(승 − 패) / 12`다. |
| VIII 최종 테스트의 정책별 전투 성과 | `combat` | `final_plan.conditions`와 `final_state.completed`를 조건 ID로 연결한다. 정상 완료한 108전을 대상으로 정책별 승·패·무, 승률, 승률의 95% Wilson 구간 및 `(승 − 패) / 전체 전투 수`를 계산한다. 승률의 분모에는 무승부가 포함된다. |
| IX 최종 테스트의 대진별 승·패·무 | `combat`, `team_order` | 표 VIII의 전투를 평가 정책·평가 팀·상대 팀별로 집계한다. 서로 다른 두 팀의 방향을 구분하고 각 대진은 3회 반복한다. |
| X 동일 표본에서 측정한 정책별 판단 지연 | `latency` | `final_state.completed`의 예산 구간 호출 161회와 별도 연장 계측 `receipts/receipt-*.json`의 127회를 결합한다. 준비 호출 72회를 제외한 실측 216회를 사용한다. 정책별 대표 지연은 24개 표본 각각의 3회 중앙값을 다시 중앙값으로 집계한다. 95백분위수는 정책별 실측 72회에서 선형 보간하며, 최댓값도 같은 실측을 사용한다. 원본 `decision_ns`를 밀리초로 환산한다. |
| XI 최종 전투 평가의 worker 메모리와 시스템 가용 메모리 | `combat`의 메모리 필드 | 각 정상 완료 전투의 `worker-result.json`에서 `resources.process_peak_rss_bytes`와 `resources.available_system_bytes`를 읽었다. 정책별 최고 RSS와 최저 가용 메모리를 각각 MiB와 GiB로 환산한다. |
| XII 모델 준비 및 평가 단계별 시간 기록 | `stage_times_seconds`, `combat`, `latency` | 교사 자료 수집·동결은 `collection_state.consumed_seconds`, BC와 RL은 `training_summary.costs.bc_final_stdout_seconds` 및 `training_summary.costs.time_values_seconds.rl_stdout`, 최종 평가는 `evaluation_summary.timing_accounting`의 `within_budget_consumed_seconds`와 `post_budget_extension_seconds`를 사용한다. 포함 범위의 전투 및 호출 수는 해당 입력에서 센다. |

`combat`의 `worker_result_sha256`은 메모리를 추출한 전투별 worker 파일의 SHA256이다. `latency`의 `job_id`와 `receipt_sha256`은 원래 호출 기록과 그 봉인 해시를 식별하며, `session`은 예산 구간과 별도 연장 계측을 구분한다. 학습 요약과 시간 장부에서 가져온 소수는 문자열로 보존했다. 표시 단계에서 십진수 반올림을 적용한다.

교사 자료 수집·동결에는 최종 실행 장부의 3,129.061초를 사용했다. `dataset-selection.json`에 남은 3,129.030초는 이전 저장 시점의 기록이다. BC와 RL의 시간도 논문에 사용한 최종 출력 기록을 따르며, 체크포인트에 저장된 중간 누적 시간과 구분한다.

## 원고 대조 결과

2026-12-02에 이 폴더의 세 파일만 프로젝트 밖 임시 폴더로 복사하고, Python 3.12.11을 `-I -S` 옵션으로 격리해 실행했다. 생성한 CSV 7개의 머리행과 본문을 `output/Project_Instinct_paper.docx`의 표 VI–XII와 셀 단위로 대조했다. 181개 셀이 모두 일치했다. 다른 작업 위치에서 `--input`으로 경로를 직접 지정한 실행도 같은 CSV를 생성했다.
