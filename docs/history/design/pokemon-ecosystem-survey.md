# 포켓몬 전투 환경 및 AI 공개 코드 조사

조사일: 2026-10-24. 상태: 공식 저장소·문서·일부 소스 확인. 설치, 대전, 성능 측정은 수행하지 않았다.

## 결론과 추천안

2026-10-25 갱신: 로컬 Pokémon Showdown 서버 + upstream poke-env + SimpleHeuristicsPlayer 기반 결정론적 교사·규칙 기반 비교군을 사용자가 채택했다. 이후 본문의 후보 비교는 조사 시점 기록이며, 세대·팀 규모는 추가 논의 중이다. 설치와 동작 검증은 아직 수행하지 않았다.

추가 비교 후보는 Foul Play, 관련 연구와 데이터·평가 설계 참고 후보는 Metamon이다. PokéChamp의 AbyssalPlayer도 기능상 후보이나, 현재 LICENSE에 지역 제한이 있어 일반 MIT 코드로 취급하지 않는다.

선택 이유는 최고 수준의 AI를 바로 재현하기보다 기술 선택·교체, 교사 데이터 생성, 모방 후 강화학습, 반복 평가를 같은 조건에서 구축하기에 연결 부담이 상대적으로 작아 보이기 때문이다. 이는 문서·소스에 근거한 판단이며 처리량은 실측이 필요하다.

## 환경을 구분하는 기준

- 전투 엔진: 행동을 받아 규칙대로 다음 상태를 계산한다.
- Python 인터페이스·RL 환경: 관측, 행동, 보상과 전투 접속을 제공한다.
- AI 정책: 관측을 보고 기술·교체 등의 행동을 선택한다.

Showdown과 poke-env는 경쟁 제품이 아니라 결합하는 계층이다. 또한 Showdown 서버에 서로 다른 AI 클라이언트를 연결하는 것과, 같은 Python 환경에서 AI 클래스를 import하는 것은 서로 다른 호환성 문제다.

## 전투 엔진·환경 비교

| 후보 | 역할과 확인한 지원 | AI 연결 | 프로젝트 판단 |
|---|---|---|---|
| [Pokémon Showdown](https://github.com/smogon/pokemon-showdown) | TypeScript/Node.js 전투 엔진·서버. README는 1–9세대, 싱글·더블·트리플 지원을 명시 | poke-env, Foul Play 및 Showdown 클라이언트형 AI | 공통 대전 기반의 1순위 |
| [poke-env](https://github.com/hsahovic/poke-env) | Showdown용 Python 인터페이스. SinglesEnv, 행동 마스크, 사용자 정의 관측·보상 | 내장 기준 AI, 자체 모델, Gymnasium 기반 학습 | 프로젝트의 Python 중심 인터페이스 1순위 |
| [Metamon](https://github.com/UT-Austin-RPL/metamon) | Showdown 위의 IL/RL 연구 프레임워크. README 기준 1·2·3·4·9세대 OU | 자체 규칙·학습형 정책과 수정한 poke-env | 관련 연구 및 확장 후보. Linux 테스트 중심 |
| [poke-engine](https://github.com/pmariglia/poke-engine) | Rust 기반 싱글 전투 시뮬레이션·탐색 엔진, Python 바인딩 | Foul Play 및 자체 상태 변환기 | 탐색용으로 적합. README가 Showdown보다 불완전하다고 명시하므로 기본 정답 환경으로는 후순위 |
| [pkmn/engine](https://github.com/pkmn/engine) | Zig 기반 저수준 엔진. 로드맵에서 1·2세대 구현 단계 진행 중 | 별도 Python 바인딩 [PyKMN](https://github.com/AnnikaCodes/PyKMN) 존재. 기존 Showdown 봇의 직접 연결은 확인 못함 | 오래된 세대의 고속 실험 대안. 필요한 세대·연산·바인딩 범위를 따로 확인해야 함 |

pkmn/engine의 향후 세대 로드맵을 현재 지원으로 해석하지 않는다. 또한 Python 바인딩의 존재만으로 현 Windows/Python 조합 설치를 보장하지 않는다.

별도 JAX 엔진 후보 [JerJer2465/pokejax](https://github.com/JerJer2465/pokejax)도 발견했으나, 이번 열람에서 지원 범위·사용 지침·라이선스와 Intel 가속 경로를 충분히 검증하지 못했다. 이름이 비슷한 논문의 엔진과 같은 프로젝트라고 간주하지 않으며 초기 후보에서 우선순위를 낮춘다. GPU 병렬화 성능 주장을 이 노트북의 처리량으로 옮기지 않는다.

## AI 후보 비교

| AI | 분류 | 기술 선택·교체에 관한 확인 | 연결 경로 및 용도 |
|---|---|---|---|
| poke-env RandomPlayer | 무작위 | 합법 행동을 무작위 선택하는 기반 정책 | upstream poke-env 내장. 환경·학습 동작 확인용 |
| poke-env MaxBasePowerPlayer | 단순 규칙 | 싱글에서는 기술의 base_power 최댓값을 선택하고 기술이 없으면 무작위 대체. 정교한 자발적 교체 정책은 아님 | upstream 내장. 쉬운 추가 평가 상대. 기술 위력과 실제 피해량은 구분해야 함 |
| poke-env SimpleHeuristicsPlayer | 규칙 기반 휴리스틱 | 타입·HP·속도 등을 평가하고, 교체·능력치 강화·설치기·제거기 등을 분기 처리 | upstream 내장. 첫 교사와 규칙 기반 비교군 추천 |
| PokéChamp AbyssalPlayer | 규칙 기반 휴리스틱 | 저장소에 교체와 전투 상태 평가 분기가 존재 | PokéChamp 내부 poke_env 코드에 위치. 최신 upstream과 직접 호환 여부 미검증. 라이선스 제한 확인 필요 |
| PokéChamp OneStepPlayer | 근사 예측·휴리스틱 | 별도 LocalSim 기반 평가와 기술 선택 코드 존재 | PokéChamp 내부 구현. SimpleHeuristics와 같은 API라고 가정하지 않음 |
| [Foul Play](https://github.com/pmariglia/foul-play) | 탐색형 AI | Showdown 싱글 봇. 소스에서 poke-engine의 MCTS 호출 확인 | 별도 Showdown 클라이언트로 상대 연결 후보. 단순 규칙 AI로 표기하지 않음 |
| Metamon Grunt / GymLeader / PokeEnvHeuristic / EmeraldKaizo | 여러 규칙 기반 정책 | README가 피해량 중심, HP·회복·강화 고려, poke-env 휴리스틱, 광범위 수동 규칙 등의 차이를 설명 | Metamon 자체 환경에서 우선 검증. upstream 이식에는 관측·행동 변환 점검 필요 |
| Metamon 사전학습 정책 | 학습형 IL/RL | 모델·관측·행동 구성이 함께 제공됨 | 추가 학습형 상대 및 관련 연구. 세 필수 비교군 중 규칙 기반 자리에 넣지 않음 |
| [PokéChamp](https://github.com/sethkarten/pokechamp) / [PokéLLMon](https://github.com/git-disl/PokeLLMon) | LLM 기반 | 공개 전투 에이전트 코드와 Showdown 실행 안내 존재 | 관련 연구 중심. LLM 추론·API 또는 모델 실행 비용을 별도 고려 |

AI 간 강함 순위는 이 조사에서 측정하지 않았다. 서로 다른 저장소의 승률이나 온라인 등급을 공통 평가 결과로 나열하지 않는다. SimpleHeuristics는 간단한 교사 후보이지 강력한 경쟁 AI로 보장된 것은 아니다.

2026-10-25 보충: 규칙 기반 후보를 결정론적 정책으로 일괄 분류하지 않는다. 열람한 SimpleHeuristicsPlayer는 일부 상황에 무작위 대체 선택 경로가 있고, Foul Play는 탐색 결과 후보의 확률적 선택을 포함한다. 해당 경로가 실제 전투에서 얼마나 발생하는지는 미측정이다. 결정론적 수정본을 채택하면 원본과 다른 정책이라는 한계를 명시한다. 현재 어느 교사나 수정 방식도 채택하지 않았다.

AI 소스:

- [upstream poke-env baselines.py](https://github.com/hsahovic/poke-env/blob/master/src/poke_env/player/baselines.py)
- [PokéChamp baselines.py](https://github.com/sethkarten/pokechamp/blob/main/poke_env/player/baselines.py)
- [Foul Play MCTS 실행 코드](https://github.com/pmariglia/foul-play/blob/main/fp/search/main.py)
- [Metamon README의 Baselines](https://github.com/UT-Austin-RPL/metamon#baselines)

## 연결 호환성

| 조합 | 확인 수준 | 필요한 작업 |
|---|---|---|
| Showdown + upstream poke-env + 내장 기준 AI | 공식 README·예제·소스 경로 확인 | 패키지·서버 버전 고정 후 최소 대전 |
| 같은 서버에서 poke-env 자체 모델 대 Foul Play | 양쪽의 Showdown 접속 경로 확인, 직접 대전 미실행 | 같은 서버·포맷·팀·계정, 도전 수락 흐름, 세대별 엔진 빌드 및 탐색 예산 검증 |
| upstream poke-env에서 AbyssalPlayer 직접 import | 직접 호환 미확인 | 내부 수정본과 API·의존성·라이선스 차이 검토. 이름만 같다고 pip 설치로 해결되지 않음 |
| Metamon 내장 기준 AI·사전학습 모델 | 자체 문서의 실행 경로 확인 | 자체 수정본·서버 revision·AMAGO 조합 유지, 대상 포맷 검증 |
| upstream poke-env와 Metamon을 단일 .venv에 설치 | 의존성 차이 확인 | 현재 upstream은 Gymnasium 1.3.0, Metamon은 <=0.29.1과 자체 poke-env Git 의존성을 선언. 이 상태를 그대로 합치는 구성은 피함 |
| pkmn/engine 또는 poke-engine에서 upstream 기준 AI 재사용 | 연결 코드 미확인 | 전투 상태·합법 행동·관측 정보·규칙 차이를 맞추는 어댑터 필요 |

핵심 구분: 같은 Showdown 서버에서 대결할 수 있어도, 모방학습 교사 라벨을 수집하기 위해 같은 관측 객체에 직접 질의할 수 있는 것은 아니다. 외부 봇은 자신의 관측과 선택을 별도로 기록하거나 서버 메시지에서 정렬해야 한다.

핵심 프로젝트의 .venv는 uv로 하나를 관리할 수 있다. 외부 AI를 실행할 경우 각 저장소는 별도 환경·프로세스로 두고 같은 로컬 서버에서 만나게 하는 방법을 제안한다. 이는 무조건 다중 환경을 먼저 만들자는 뜻이 아니라, 실제 의존성 충돌이 확인된 구성에 대한 분리다.

## 버전·실행 환경에서 확인한 사항

- upstream poke-env pyproject 기준 Python >=3.10이며 3.12가 분류에 포함된다. 현재 열람본은 0.16.1 표기지만 설치 릴리스·커밋은 아직 선정하지 않았다.
- 현재 Showdown package.json은 Node >=22.18.0을 요구한다. 일부 AI README의 Node 10+ 안내를 최신 서버 요구사항으로 사용하지 않는다.
- Foul Play는 Python 3.11+와 엔진의 Rust 소스 빌드를 요구한다. README는 모든 세대 싱글을 표방하지만 Z기술과 다이맥스는 미지원이라고 명시한다. 세대 변경 시 엔진 빌드 옵션도 확인해야 한다.
- Metamon은 Linux와 Python 3.10+에서 테스트되었다고 설명한다. 네이티브 Windows와 Intel XPU 지원은 이번 조사로 확인하지 못했다. 설치 가능성과 가속 가능성을 별도로 본다.
- 반복 학습은 로컬 서버에서 수행하는 안이다. 공개 서버 대전은 이번 조사나 검증 과정에서 수행하지 않았다.

의존성 근거:

- [Showdown package.json](https://github.com/smogon/pokemon-showdown/blob/master/package.json)
- [upstream poke-env pyproject.toml](https://github.com/hsahovic/poke-env/blob/master/pyproject.toml)
- [Metamon pyproject.toml](https://github.com/UT-Austin-RPL/metamon/blob/main/pyproject.toml)
- [Foul Play README](https://github.com/pmariglia/foul-play#readme)

## 공개 코드와 라이선스

| 저장소 | 이번 열람에서 확인한 표기·내용 | 취급 |
|---|---|---|
| Showdown, upstream poke-env | MIT | 채택할 revision의 LICENSE와 복사 파일 출처 보존 |
| poke-engine, pkmn/engine, Metamon | MIT | 코드·모델·데이터의 배포 조건은 각각 확인 |
| Foul Play | GPL-3.0 | 외부 평가 도구 사용과 코드의 복사·통합·배포를 구분하고 해당 조건 확인 |
| PokéChamp | 메타데이터는 MIT지만 LICENSE 말미에 일본에서의 사용·배포·재허가·판매 금지 문구 존재 | 일반 MIT로 기록하지 않음. 공개 저장소라는 이유만으로 자유로운 재사용 가능성을 확정하지 않음 |
| PokéLLMon | 열람한 최상위 목록에서 LICENSE 확인 못함 | 재사용 조건 확인 전 코드 복사·배포 후보로 확정하지 않음 |

이 표는 열람한 파일의 사실 기록이며 법률적 판단은 아니다. PokéChamp는 해당 조건이 바뀌거나 별도 확인되기 전 초기 코드 의존성으로 추천하지 않는다.

라이선스 원문:

- [Showdown](https://github.com/smogon/pokemon-showdown/blob/master/LICENSE)
- [poke-env](https://github.com/hsahovic/poke-env/blob/master/LICENSE)
- [poke-engine](https://github.com/pmariglia/poke-engine/blob/main/LICENSE)
- [pkmn/engine](https://github.com/pkmn/engine/blob/main/LICENSE)
- [Metamon](https://github.com/UT-Austin-RPL/metamon/blob/main/LICENSE)
- [Foul Play](https://github.com/pmariglia/foul-play/blob/main/LICENSE)
- [PokéChamp의 추가 조건](https://github.com/sethkarten/pokechamp/blob/main/LICENSE)

## 우리 프로젝트의 실험 구성 제안

1. 로컬 Showdown + upstream poke-env를 먼저 검증한다.
2. SimpleHeuristicsPlayer를 교사 및 비교군으로 사용하고, RandomPlayer·MaxBasePowerPlayer는 추가 평가 상대로 둔다. 추가 상대가 생겨도 필수 비교군 세 종류를 바꾸는 것은 아니다.
3. 동일한 관측·행동 정의로 교사 선택을 기록하고, 모방학습 직후 모델과 강화학습 이후 모델을 보존한다.
4. Foul Play는 구축 부담을 측정한 뒤 탐색형 추가 상대 후보로 둔다. 결과에는 탐색 시간과 스레드 수를 함께 제시한다.
5. Metamon은 관련 연구로 검토하고 팀·관측·평가 설계를 참고한다. 전체 대규모 학습 파이프라인의 재현은 필수 범위에 넣지 않는다.

전투 형식은 사전 구성 팀을 받을 수 있는 싱글을 제안한다. 예제의 gen9randombattle을 그대로 쓰면 팀을 고정하는 실험 계획과 달라지므로 사용 목적을 구분한다. 구체적인 세대·OU 또는 커스텀 포맷·추가 기믹·팀 프리뷰 처리 정책은 사용자와 논의해 정한다. 4세대는 현대 기믹의 범위를 줄이는 후보, 9세대는 최근 공개 에이전트와 비교하기 쉬운 후보로 검토하되 채택하지 않았다.

모델만 특정 기믹을 사용하지 않도록 하고 상대에게는 허용하는 식의 조건 차이를 만들지 않는다. 상대 미공개 팀·기술·도구 등은 서버 내부 상태를 학습 모델에 누출하지 않으며, 교사에게 제공되는 정보도 같은 기준으로 기록한다.

## 연구적 의미와 선행연구

Metamon에 이미 Transformer와 포켓몬 IL/RL 연구가 있으므로, '포켓몬에 Transformer를 처음 사용했다'는 식의 독창성을 주장하지 않는다. 이 프로젝트의 초점 후보는 제한된 노트북 자원에서 세 비교군의 성능·지연·학습 비용과 배포 가능성을 재현 가능한 조건으로 평가하는 것이다. 구체적인 기여 문장은 관련 연구 정리 후 확정한다.

## 채택 전 최소 확인 목록

- 실제 설치할 Showdown 커밋과 poke-env 릴리스 또는 커밋을 기록한다.
- 고정 팀으로 규칙 AI끼리 연속 대전하고 완주·교체·강제교체·행동 마스크·리플레이를 확인한다.
- 턴 관측, 교사 행동, 결과를 일관되게 저장할 수 있는지 확인한다.
- CPU에서 전투/초·행동/초와 시간초과를 측정해 학습 예산을 추정한다.
- 모델 추론 시간과 서버 통신·상태 구성·전체 행동 결정 시간을 분리한다.
- 외부 AI 도입 시 같은 포맷에서 로컬 대전과 기록을 먼저 확인한다.

이 목록은 향후 검증 계획이다. 이번 조사에서 환경 설치나 성능 검증을 수행한 것으로 해석하지 않는다.

## 기타 1차 자료

- [Showdown simulator API: BattleStream 및 표준 입출력](https://github.com/smogon/pokemon-showdown/blob/master/sim/SIMULATOR.md)
- [poke-env 강화학습 예제](https://poke-env.readthedocs.io/en/latest/examples/reinforcement_learning.html)
- [poke-env SinglesEnv 행동 변환 소스](https://github.com/hsahovic/poke-env/blob/master/src/poke_env/environment/singles_env.py)
- [PokéChamp 실행 안내](https://github.com/sethkarten/pokechamp#readme)
- [PokéLLMon 실행 안내](https://github.com/git-disl/PokeLLMon#readme)

URL은 조사 시점 기본 브랜치와 문서를 가리키며 영구 고정된 스냅샷이 아니다. 실제 채택 시 커밋·패키지 버전을 별도로 고정한다.
