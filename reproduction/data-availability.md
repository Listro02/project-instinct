# 실험 자료의 공개 범위

이 문서는 Project Instinct에서 공개할 파일, 로컬에 보관하는 원본, 각 재현 절차의 입력 조건을 기록한다. 자체 소스 코드는 [MIT License](../LICENSE)를 적용한다. 외부 코드에 관한 고지는 [THIRD_PARTY.md](../THIRD_PARTY.md)에 있다. 논문·모델·전투 데이터에는 자체 코드의 MIT를 일괄 적용하지 않는다.

## 공개 대상

| 자료 | 위치와 이유 |
|---|---|
| 논문 PDF, 자체 코드와 고정 설정 | [논문](../output/Project_Instinct_paper.pdf)과 실행·검증 코드를 제공한다. |
| 표 재집계 입력과 스크립트 | [표 VI–XII 재집계](tables/README.md)는 전투·시간 집계에 필요한 수치와 계산을 담는다. |
| 팀 출처와 재현 식별자 | [팀 출처](team-sources.md), [팀 등록부의 SHA-256](../config/research/teams-v1.json), [대진 및 시드](battle-schedule.json)로 사용한 조건과 입력을 식별할 수 있다. |
| 최종 추론 가중치 두 개 | [재평가 안내](evaluation/README.md)의 `bc.pt`와 `bc_rl.pt`를 제공한다. 두 파일을 분리해 확인했으며 팀 원문이나 프로토콜 전문을 포함하지 않는다. 모델 가중치의 재라이선스 범위는 별도로 명시한다. |
| 검증 요약 | [공개 검증 기록](../docs/validation/public/README.md)과 재평가·학습 안내의 검증 기록으로 실시한 검사의 범위를 확인할 수 있다. |

## 로컬 보존 자료

| 자료 | 보관 위치와 공개 범위의 근거 |
|---|---|
| 외부 팀 원문 16개, 최종 평가의 T19 전달본, 상세 세트 조사·검증 카탈로그 | `work/team-review/` 및 해당 로컬 검증 기록에 보존한다. 현재 확인한 출처에서 원문과 전달본을 GitHub에 재게시할 권한이 확인되지 않았다. Smogon 약관은 게시자가 권리를 유지한다고 설명하며, T27의 Pastebin 약관은 서비스 밖 재게시에는 별도 허락이 필요하다고 명시한다. [Smogon 약관](https://www.smogon.com/forums/help/terms/) · [PokéPaste](https://pokepast.es/) · [Pastebin 약관](https://pastebin.com/doc_terms_of_service) |
| 원시 재생 기록 6전과 전체 재평가 묶음 | `work/reevaluation-inputs/`에 원본과 경로를 정리한 사본을 보존한다. 각 봇에게 전달된 요청에는 기술·특성·도구·능력치 등 외부 팀의 세트 정보가 포함된다. [Showdown 프로토콜 명세](https://github.com/smogon/pokemon-showdown/blob/master/sim/SIM-PROTOCOL.md) |
| 동결 교사 자료와 준비한 학습 ZIP | `work/training-inputs/`와 `work/release-prep/training-inputs-paper-v1-public.zip`에 보존한다. ZIP은 팀 원문 16개를 포함하며, 학습·개발 샤드에는 팀 정보가 반영된 관측과 교사 행동이 들어 있다. GitHub Release에도 같은 공개 범위를 적용한다. [GitHub 콘텐츠 이용약관](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service#d-user-generated-content) |

이 범위는 확인된 출처와 프로젝트의 공개 결정에 따른다. 전체 입력 묶음의 파일 이름과 해시는 [재평가 입력 목록](evaluation/assets.json), [학습 입력 목록](training/assets.json)에 남겨 원본을 식별한다. 경로를 정리한 사본의 해시는 각 안내에 연결되어 있다.

## 공개 파일로 실행할 수 있는 작업

- **기존 결과 확인**은 [표 재집계](tables/README.md)로 진행한다.
- **모델 로드와 행동 선택 점검**은 [합성 입력을 사용한 모델 점검](evaluation/README.md)으로 진행한다. Python 잠금 환경을 사용하며 외부 팀 파일이나 Showdown 서버가 필요하지 않다.
- **로컬 전투 환경 점검**은 고정 Showdown을 설치한 뒤 프로젝트가 작성한 점검 팀으로 실행한다. [환경 설정](../docs/environment-setup.md)
- **논문과 동일한 재평가**는 위 외부 팀과 원시 재생 기록을 확보해야 한다. **학습 재실행**은 팀 16개와 원본 카탈로그를 요구하고, 동결 입력에서 시작하는 경로는 샤드도 요구한다. [정식 재평가](evaluation/README.md#보존-입력으로-정식-재평가) · [학습 재실행](training/README.md)
