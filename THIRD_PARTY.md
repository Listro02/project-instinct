# 외부 코드와 실행 도구

- `instinct/teacher.py`: Haris Sahovic의 poke-env 0.16.1 `SimpleHeuristicsPlayer`를 기반으로 작성한 수정본. 원문: https://github.com/hsahovic/poke-env/blob/master/src/poke_env/player/baselines.py . MIT 라이선스 전문은 `LICENSES/poke-env.txt`에 보존한다.
- 주요 변경: 4세대 싱글 한정, 합법 행동으로 후보 제한, 행동 문자열 기준의 고정 우선순위, 무작위 대체 선택 제거, 강제교체 명시 처리. 무작위 함수 전역 교체나 upstream 패키지 직접 수정은 하지 않는다.
- 2026-11-18: 설치된 poke-env에서 기술 대상이 `Target` 열거형으로 반환되는 것을 확인해, 프로젝트 교사의 강화기 조건을 문자열 `"self"`에서 `Target.SELF` 비교로 수정했다. 의도된 강화 분기가 실제 실행되도록 한 호환성 수정이며 이전 환경 검증 당시 정책과 행동이 달라질 수 있다. 원본 패키지는 수정하지 않았다.
- Pokémon Showdown은 MIT 라이선스의 외부 저장소다. `config/showdown.json`에 revision을 기록하며, 소스·의존성·원래 LICENSE는 Git 제외 경로 `work/pokemon-showdown/`에서 관리한다.
- `docs/validation/2026-11-18-move-*`와 기술 검토 보고서는 고정 Showdown의 기술 속성·공개 규칙을 추출하고 자체 의미 주석과 원출처를 연결한 정적 검토 자료다. 전체 엔진 함수 본문과 팀 원문 세트는 포함하지 않는다. Showdown의 MIT 고지는 `LICENSES/pokemon-showdown.txt`에도 보존한다. 재현 스크립트는 `scripts/review-team-moves.cjs`, `scripts/review_move_api.py`, `scripts/summarize_move_review.py`이며 분류·의미 주석은 `scripts/move-review-notes.json`에 있다.
- 검증용 팀 두 파일은 이 프로젝트에서 작성한 실행 자료이며 최종 연구 팀이 아니다.
- 설치 패키지별 라이선스는 해당 배포물의 메타데이터와 LICENSE를 따른다. Project Instinct의 자체 소스 코드에는 [MIT License](LICENSE)를 적용한다. 외부 팀 원문 및 전투 기록과 모델·학습 자료는 각각의 공개 및 재이용 조건을 확인한다.
