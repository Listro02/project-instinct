# 실험 재현 자료

이 문서는 [논문](../output/Project_Instinct_paper.pdf)에서 별첨으로 안내한 자료의 위치를 정리한다. [자료 공개 범위](data-availability.md)에서 저장소에 포함된 파일, 로컬 원본과 보존 이유, 각 절차의 실행 조건을 확인할 수 있다. [팀 출처표](team-sources.md)와 [대진·시드 목록](battle-schedule.json)은 이 폴더에 있다.

## 논문과 자료의 대응

| 논문 위치 | 본문에서 안내한 자료 | 확인 위치 |
|---|---|---|
| III-A 전투 환경과 연구 범위 | 전체 금지 대상과 실행 버전 | [환경과 규칙](#환경과-규칙) |
| III-A 전투 환경과 연구 범위 | 16팀의 원문 출처 | [팀 출처표](team-sources.md) |
| V-A 실험 환경과 자료 분할 | 상세 실행 설정, 대진별 시드, 선택 모델 식별, 검증 기록 | [환경과 규칙](#환경과-규칙), [대진과 시드](#대진과-시드), [최종 모델 식별](#최종-모델-식별), [검증과 개정 계보](#검증과-개정-계보) |
| V-A 실험 환경과 자료 분할 | 팀별 원문 출처와 상세 구성 | [팀 출처표](team-sources.md)에 16팀의 원출처 링크, 선발 포켓몬과 여섯 포켓몬의 입력 순서를 제시한다. 기술·도구·특성·성격·노력치·개체값 등 개별 세트의 세부 설정은 팀 출처표에 연결된 각 팀의 원출처에서 확인한다. 실험에 사용한 원문은 [팀 목록의 파일 경로와 SHA-256](../config/research/teams-v1.json)으로 식별할 수 있으며, 보존 범위는 [자료 공개 범위](data-availability.md#로컬-보존-자료)에 명시한다. |
| V-B 학습 및 검증 설정 | 학습·개발 대진과 구체적인 시드 및 실행 설정 | [대진과 시드](#대진과-시드), [방법 설정](../config/research/method-v7.json) |
| V-C 전투 성과 평가 | 최종 평가 대진별 시드 | [대진·시드 목록](battle-schedule.json)의 `final_combat` |
| VI-D 학습·평가의 자원 사용과 중단·복구 결과 | 입력 비교와 회귀 검사의 대상·범위, 소스 및 파생 모델 계보 | [검증과 개정 계보](#검증과-개정-계보) |

## 환경과 규칙

- 전투 형식은 `gen4ou`다. [Showdown 고정 설정](../config/showdown.json)의 revision은 `c0845f33d381402dfcb18ce324c20a94f18af075`다. [규칙 설명](../docs/gen4ou-rules.md)과 [고정 엔진의 규칙 검증 JSON](../docs/validation/2026-11-18-gen4ou-rules.json)에 직접 금지와 상속된 제한이 있다. 전체 적용 항목은 `effective_rule_entries`, 종별 금지 대상은 `species_excluded_by_species_ban_rules`에 기록했다.
- Windows 11에서 Python `3.12.11`, PyTorch `2.14.1+xpu`, poke-env `0.16.1`, Node.js `v24.15.0`, uv `0.8.9`를 사용했다. 학습과 추론은 CPU에서 FP32로 실행했고 PyTorch 연산 스레드는 2개로 고정했다. 상세 버전과 실행 장비는 [최종 실험 보고서](../docs/final-training-and-evaluation-report-2026-11-27.md#11-하드웨어소프트웨어엔진-환경)에 기록했다.
- 연구에 사용한 정책 및 구성 요소 버전은 [실행 설정 `run-v7`](../config/research/run-v7.json), 학습·선택 방법 및 자원 한도는 [방법 설정 `method-v7`](../config/research/method-v7.json), Python 의존성은 [잠금 파일](../uv.lock)을 따른다. 정식 비교 정책과 교사는 poke-env의 원본 `SimpleHeuristicsPlayer`다.

## 대진과 시드

[대진·시드 목록](battle-schedule.json)은 실제 실행에 사용한 교사 자료 선정 기록, RL 학습 계보, 최종 평가 계획에서 필요한 항목을 추출한 것이다. 원본의 프로젝트 내 경로와 SHA256은 `source_artifacts`에 기록했다. 기준 시드는 `20261124`이며, 시드 영역은 [시드 생성 코드](../instinct/research.py)에서 확인할 수 있다.

| 필드 | 포함 내용 |
|---|---|
| `learning_seeds` | 모델 초기화, 모방학습 자료 섞기 및 dropout 시드 |
| `bc_train`, `bc_development` | 교사 자료 수집 대진 140전 및 30전, 반복과 양측 정책 및 엔진 시드 |
| `rl_batches` | 총 35개 수집 묶음의 280개 대진과 각 PPO 순회의 자료 섞기 시드 |
| `development_combat`, `rl_events` | RL에 공통으로 적용한 개발 대진 12조건과 시작 전·주기별 평가 및 갱신 순서 |
| `final_combat` | 세 정책의 최종 대진 108조건, 평가 정책과 상대의 팀, 반복, 엔진 및 정책 시드 |

목록의 시드는 원본의 정수값을 유지했다. 일부는 53비트 정수 범위를 넘으므로 Python의 JSON 파서처럼 큰 정수를 정확히 읽는 도구를 사용한다. 정책 시드의 `null`은 해당 경로가 별도의 확률적 정책 시드를 사용하지 않음을 나타낸다.

## 최종 모델 식별

아래 해시는 논문의 최종 평가에 사용한 원본 추론 스냅샷의 SHA-256이다. 모델 공개본은 `reproduction/evaluation/models/paper-v1/`에 있으며 가중치 해시는 원본과 같다. 파일 해시는 출처 경로 정리에 따라 달라진다. [모델 파일 해시](evaluation/public-assets.json), [로컬 원본·사본 대조](evaluation/public-verification.json), [감사 결과의 `model_checks`](../docs/validation/public/2026-11-27-final-results-audit.json)를 참고한다.

| 최종 평가 정책 | 선택 시점 | 추론 스냅샷 SHA256 |
|---|---|---|
| 모방학습 `bc` | 개발 교차 엔트로피가 가장 낮은 epoch 2 | `bd67c2887a8a92e5996953304bb2e43565b1dcd6b6916251b482d662ac8c15ff` |
| 모방 후 강화학습 `bc_rl` | 개발 전투 평균 결과가 가장 높은 학습 주기 2 | `5dc7c045f0b888277933d4d336bc24540930562a011d5d1072903b05ad56313b` |

## 검증과 개정 계보

[최종 결과 감사](../docs/final-results-audit-2026-11-27.md)와 [구조화 감사 기록](../docs/validation/public/2026-11-27-final-results-audit.json)은 최종 108전, 지연 호출 288회, 모델 및 원본 파일 해시, 인계한 결과의 중복 여부를 확인하는 근거다. 대전 포맷 검증, 팀 전송 검증, 입력 영향 검사는 각각 아래에 적힌 범위를 대상으로 했다.

작성 환경 경로를 정리한 [공개 검증 기록](../docs/validation/public/README.md)에는 열람본과 원본을 식별하는 SHA-256이 있다.

| 개정 대상 | 확인 범위와 기록 |
|---|---|
| 모방학습 중 에이전트 서버 재시작 | 마지막 완전 저장 체크포인트의 상태와 다음 갱신 위치를 확인한 뒤 재개했다. [모방학습 복구](../docs/history/execution/bc-crash-recovery-2026-11-26.md) |
| 강화학습 시작 시 추론 스냅샷 게시 접근 거부 | 실제 실행 환경에서 스냅샷 게시·로드를 확인하고 보존 상태에서 재개했다. [추론 스냅샷 게시 검토](../docs/history/execution/bc-completion-rl-publish-review-2026-11-26.md) |
| 역린 반복 시 PP 추적 | 보존 대전 186건을 스캔하고 문제가 발생한 전투의 관측 격차와 모델 측 입력 영향을 확인했다. [오류 분석과 재현 사례](../docs/history/execution/pp-tracking-failure-review-2026-11-26.md), [개정·검증 요약](../docs/final-training-and-evaluation-report-2026-11-27.md#6-운영-신뢰성사건수정복구-이력-및-입력-영향-감사) |
| 흑안개와 프레셔의 대상 해석 | 대전 422건을 스캔하고 실패 전투 이외 421건의 비교 입력에서 차이가 없음을 확인했다. [입력 영향과 회귀 검사](../docs/history/execution/pressure-failure-review-2026-11-26.md) |
| 강화학습 중 로컬 서버 기동 직후 종료 | 대전이 시작되지 않았음을 확인했다. 별도 기동 점검 후 기존 완료 대전을 보존한 상태에서 재개했다. [서버 종료 검토](../docs/history/execution/rl-server-exit-review-2026-11-26.md) |
| 최종 평가 팀 T19의 전송 | 선정 팀 16개의 실제 전송 형식을 대조하고 보정본 적용 뒤 최종 4팀을 검증했다. [전송 변경 및 복구](../docs/history/execution/final-team-delivery-recovery-2026-11-27.md), [구조화 검사 결과](../docs/validation/public/2026-11-27-final-team-recovery.json) |
| 치유의 방울 발동 표지 | 보존 시도 21건의 효과 이름을 스캔하고 대표 입력과 동결 지연 표본 24개의 입력 해시를 비교했다. 부모와 파생 모델의 가중치도 대조했다. [입력 비교 범위와 개정 계보](../docs/history/execution/healbell-marker-recovery-2026-11-27.md), [구조화 검사 결과](../docs/validation/public/2026-11-27-healbell-recovery.json) |

## 전달본 준비 상태

- **[논문 표 재집계](tables/README.md)**에는 입력 자료, 실행 명령 및 표별 출처가 있다. 이 폴더만 별도 위치에 복사해 실행하고, 논문 표 VI–XII의 181개 셀과 일치함을 확인했다. 표 XIII의 복구 사건은 위의 [검증과 개정 계보](#검증과-개정-계보)에 연결한다.
- **[최종 모델 점검과 재평가](evaluation/README.md)**에는 공개 가중치로 합성 입력을 처리하는 절차와, 전체 입력을 별도로 확보한 경우의 정식 재평가 절차가 있다. 로컬 전체 묶음에서 지연 표본 24개와 점검 대전 3전을 검증했다.
- **[학습 재실행](training/README.md)**에는 동결 BC 자료와 팀 원문에서 각각 시작하는 절차 및 소스 개정 이력이 있다. 동결 입력과 상세 카탈로그는 로컬에 보존한다. [검증 기록](training/verification.json)은 소규모 실행의 범위를 명시한다.
