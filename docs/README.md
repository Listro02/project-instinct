# Project Instinct 문서 색인

[프로젝트 README](../README.md) · [English README](README.en.md)

[논문 PDF](../output/Project_Instinct_paper.pdf) · [실험 재현 자료](../reproduction/README.md) · [자료 공개 범위](../reproduction/data-availability.md)

## 주요 경로

```text
docs/
├── README.md
├── README.en.md
├── environment-setup.md
├── gen4ou-rules.md
├── bc-rl-main-execution-spec.md
├── final-training-and-evaluation-report-2026-11-27.md
├── final-results-audit-2026-11-27.md
├── input-v2-implementation.md
├── research-plan.md
├── decisions.md
├── figures/
├── validation/
│   └── public/
└── history/
    ├── paper/
    ├── design/
    └── execution/
```

## 핵심 문서

| 문서 | 내용 |
|---|---|
| `README.md` | 현재 문서 색인. 핵심 문서의 용도와 검증·이력 자료의 위치를 안내한다. |
| [`README.en.md`](README.en.md) | 루트 README의 영문판. 연구 개요와 결과, 재현 절차, 라이선스를 설명한다. |
| [`environment-setup.md`](environment-setup.md) | Windows에서 Python 환경과 고정 버전의 Pokémon Showdown 서버를 설치하고 점검하는 방법을 설명한다. |
| [`gen4ou-rules.md`](gen4ou-rules.md) | 실험에 적용한 4세대 OU 싱글 전투 형식과 금지·제한 규칙을 설명한다. |
| [`bc-rl-main-execution-spec.md`](bc-rl-main-execution-spec.md) | 정식 모방학습과 후속 강화학습을 위해 작성한 실행 조건과 단계별 절차를 기록한다. |
| [`final-training-and-evaluation-report-2026-11-27.md`](final-training-and-evaluation-report-2026-11-27.md) | 교사 자료 수집부터 최종 평가까지의 실험 조건과 전투 성과, 판단 지연, 학습 비용을 종합한다. |
| [`final-results-audit-2026-11-27.md`](final-results-audit-2026-11-27.md) | 최종 보고서의 수치와 해석 범위를 원래 실행 기록 및 집계 값과 대조한 결과를 담는다. |
| [`input-v2-implementation.md`](input-v2-implementation.md) | 입력 명세 v0.6을 런타임 v2에 반영한 범위와 검증 결과를 기록한다. |
| [`research-plan.md`](research-plan.md) | 연구 범위, 단계별 계획과 진행 중 검토한 쟁점을 기록한다. |
| [`decisions.md`](decisions.md) | 연구 방법, 실험 조건, 공개 범위에 관해 확정한 사항과 그 근거를 기록한다. |

## 폴더 안내

| 폴더 | 내용 |
|---|---|
| [`figures/`](figures/) | 논문 그림의 구성과 제작 방법을 그림별로 정리한다. |
| [`validation/`](validation/) | 환경·입력·모델·평가 등 단계별 점검 결과를 구조화된 기록으로 보관한다. |
| [`validation/public/`](validation/public/README.md) | 작성 환경의 경로를 정리한 공개 검증 사본과 원본·사본의 SHA-256 목록을 제공한다. |
| [`history/`](history/README.md) | 집필·설계·실행 과정에서 작성한 이력 문서의 색인이다. |
| [`history/paper/`](history/paper/README.md) | 논문 구성안과 절별 집필 검토 기록을 모았다. |
| [`history/design/`](history/design/README.md) | 초기 설계 제안과 대안 비교, 채택 전 검토를 모았다. |
| [`history/execution/`](history/execution/README.md) | 완료된 작업 지시와 실행 기록, 장애 진단·복구 과정을 모았다. |

## 참조 문서

아래 문서는 실행 설정, 스크립트, 검증 기록 또는 해시로 고정된 문서에서 참조하므로 기존 경로에 둔다.

<details>
<summary>참조 문서 42개</summary>

```text
docs/
├── action-selection-proposal.md
├── bc-sharded-data-proposal.md
├── bc-shards-implementation.md
├── checkpoint-io-update.md
├── encoder-adoption-review.md
├── final-execution-implementation-plan.md
├── final-reporting-and-latency-proposal.md
├── fixed-memory-update.md
├── imitation-policy-discussion.md
├── input-effect-structure.md
├── input-effects-coverage.md
├── input-effects-dictionaries.md
├── input-effects-spec.md
├── input-spec-final-review.md
├── input-spec-integration.md
├── iv-implementation-validation-plan.md
├── learning-cost-budget-review.md
├── learning-runtime.md
├── model-architecture-proposal.md
├── model-pipeline.md
├── move-effects-spec.md
├── move-representation-review.md
├── numeric-modifier-review.md
├── observation-coverage-audit.md
├── observation-design.md
├── p5-live-validation.md
├── paper-metrics-and-claim-boundaries-2026-11-27.md
├── paper-outline.md
├── paper-section-2-references.md
├── paper-section-3-draft.md
├── paper-section-3-reviewed.md
├── paper-section-4-method-status.md
├── record-vectorization-spec.md
├── request-action-mapping.md
├── request-action-review.md
├── research-client.md
├── research-manifest.md
├── reuse-and-budget-review.md
├── rl-training-procedure-proposal.md
├── struggle-input-spec.md
├── variable-length-design-review.md
└── weather-and-input-gap-review.md
```

</details>
