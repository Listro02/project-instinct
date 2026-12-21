# Project Instinct (소형 Transformer 기반 행동 선택 모델의 게임AI 활용 가능성에 대한 실험적 검토 : 포켓몬 4 세대 OU 싱글 전투를 대상으로 )

[English](docs/README.en.md) · [문서 색인](docs/README.md)

포켓몬 4세대 OU 싱글 전투에서 소형 Transformer 행동 선택 모델의 게임 AI 활용 가능성을 검토한 연구 프로젝트다. 같은 규칙 기반 상대를 상대로 원본 규칙 기반 정책, 모방학습 모델, 모방학습 후 강화학습 모델을 비교했다.

## 논문과 주요 결과

[논문 PDF](output/Project_Instinct_paper.pdf) · [실험 재현 자료](reproduction/README.md) · [자료 공개 범위](reproduction/data-availability.md)

최종 평가 108전에서 세 정책의 승률은 각각 50.00%, 11.11%, 8.33%였다. 고정 CPU 환경에서 동일한 24개 표본으로 측정한 대표 판단 지연은 각각 0.0838 ms, 21.5192 ms, 21.6719 ms였다. 두 학습 모델은 엔진의 행동 선택 요청을 처리했으며, 실험 조건에서 원본 정책을 대체할 성능상 이점은 확인되지 않았다. 학습·평가 시간과 해석 범위는 논문과 [최종 실험 보고서](docs/final-training-and-evaluation-report-2026-11-27.md)에 있다.

## 재현 절차

| 목적 | 시작 위치 | 필요한 입력 |
|---|---|---|
| 논문 표 VI–XII 재집계 | [표 재집계](reproduction/tables/README.md) | 폴더 내 집계 입력과 스크립트 |
| 최종 모델 로드와 합성 입력 추론 | [모델 점검](reproduction/evaluation/README.md) | 저장소의 추론 가중치 두 개와 합성 입력 |
| 논문과 동일한 재평가 | [정식 재평가](reproduction/evaluation/README.md#보존-입력으로-정식-재평가) | 별도로 확보한 팀 원문·재생 기록을 포함한 전체 입력 묶음 |
| 학습 재실행 | [학습 재실행](reproduction/training/README.md) | 별도로 확보한 팀·검증 카탈로그와 학습 경로에 해당하는 입력 |

고정 Showdown 설치와 Python 의존성 설정은 [환경 구축 안내](docs/environment-setup.md)를 따른다. 표 재집계는 Python 표준 라이브러리만 사용한다. 팀 원문·원시 재생 기록과 동결 학습 ZIP은 로컬에 보존한다. [자료 공개 범위](reproduction/data-availability.md)

## 저장소 구조

```text
project-instinct/
├── README.md                       # 연구 개요와 주요 결과
├── pyproject.toml                  # Python 프로젝트 설정
├── uv.lock                         # Python 의존성 버전 고정
├── instinct/                       # 전투 연동·행동 선택·학습 코드
├── config/                         # 실험 조건과 전투 서버 설정
├── scripts/                        # 자료 수집·평가·검증 스크립트
├── tests/                          # 코드와 실험 절차 검증
├── fixtures/                       # 합성 입력과 점검용 팀
├── docs/                           # 실험 근거와 연구·개발 이력
│   ├── README.md                   # 핵심 문서와 이력 색인
│   └── README.en.md                # 루트 README 영문판
├── reproduction/                   # 논문 실험 재현 자료
│   ├── README.md                   # 재현 절차·팀 출처·시드 안내
│   ├── tables/                     # 표 재집계 입력과 스크립트
│   ├── evaluation/                 # 모델 가중치·점검·재평가
│   └── training/                   # 학습 재실행 절차와 입력 목록
└── output/                         # 논문 산출물
    └── Project_Instinct_paper.pdf  # 최종 논문 PDF
```

새 실행 결과는 로컬 `work/`에 저장한다.

## 라이선스

Project Instinct가 작성한 소스 코드는 [MIT License](LICENSE)를 적용한다. 외부 코드와 도구는 [외부 코드 고지](THIRD_PARTY.md)와 해당 라이선스를 따른다. 논문, 모델 가중치, 팀 원문, 재생 기록과 학습 자료의 공개·재이용 조건은 각각의 자료에 적용되는 고지를 따른다.
