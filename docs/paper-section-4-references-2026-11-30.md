# III·IV절 참고문헌 연결 검토

2026-11-30. Word 원고의 텍스트와 기존 참고문헌, 프로젝트의 고정 환경·방법 기록 및 외부 원출처를 대조했다. 후속 사용자 동의로 아래 [10]~[13]과 인용 위치를 채택했으며, 원고 반영은 사용자가 수행한다. 본 검토는 내용·출처 연결에 한정하며 Word의 수식 표시·페이지 배치를 검증한 것은 아니다.

## 검토 기준과 현재 상태

- 대상: `docs/paper_진행중.docx`. 읽은 바이트의 SHA256은 `82740b27d95ac605f63e0d9489fc132fa9be1cb029a71b40ac4c4bc067dfcac9`이며 검토 전후 동일했다.
- 원고에는 참고문헌 9개가 있다. III절의 OU·Smogon·엔진·인터페이스 설명에는 [6]~[9]가 연결돼 있다. IV-B에는 [9]가 있고 IV-C·D의 방법 설명에는 인용이 없다.
- 기존 [3] Transformer와 [9] poke-env는 IV에서 같은 번호로 재사용한다. 같은 문헌을 새 번호로 중복 등록하지 않는다.
- IV-C의 Pre-LN·AdamW, IV-D의 PPO-Clip·누적 보상·가치 baseline에 네 문헌을 추가하는 최소안을 제안한다. 구체적인 차원·보상값·초기화·학습률·detach 등은 본 연구 설정과 구분한다.
- 원고의 I~III 인용 순서를 유지하고 IV에서 아래 순서로 처음 인용한다는 조건에서 [10]~[13]을 제안한다. 앞 절에 새로운 인용을 추가하면 첫 등장 순서에 맞춰 다시 번호를 매긴다.

## 기존 인용 검토

| 위치 | 현재 연결 | 제안 |
|---|---|---|
| III-A OU 정의·허용 구성 | [6] Tiering FAQ, [7] 고정 엔진 | 유지. [6]은 등급과 허용 범위의 일반 설명, 구체 Gen4 제한은 [7]이 근거다. |
| III-A Smogon 소개 | [8] About Smogon | 유지. |
| III-A 엔진·poke-env / III-B 관측 / III-C 행동 제약 | [7], [9] | 유지. 표와 문장마다 같은 인용을 무조건 추가할 필요는 없다. |
| III-C 단일 후보·오류·재선택 처리 | 외부 인용 없음 | 본 연구의 공통 실행 기준이므로 외부 규칙으로 귀속하지 않는다. |
| IV-B SimpleHeuristicsPlayer | [9] | 유지. 두 번째 평가 규칙 문단과 세 번째 동점·fallback 문단도 [9]로 연결하는 것이 좋다. 실제 설치 0.16.1 소스와 해시는 재현 자료로 보완한다. |

[9]의 `stable` 문서는 현재 API 안내이며 과거 0.16.1 소스의 불변 증거가 아니다. 본문과 V절/재현 자료에 고정 버전·설치 파일 해시를 유지한다. 고정 엔진 revision은 `config/showdown.json`과 원고 [7]이 일치하며 Gen4 OU 형식은 `config/formats.ts`의 고정 원본과 대조했다.

## IV절 인용 위치 제안

| 위치와 문장 | 표기 | 근거와 범위 |
|---|---|---|
| C-3 첫 encoder 소개의 MHA·FFN 설명 끝 | [3] | 기본 Transformer 연산의 재사용. 본 연구의 전체 입력·후보 구조를 원논문의 구조라고 쓰지 않는다. |
| C-3 `각 블록에는 하위 연산 이전에 층 정규화를 적용하는 Pre-LN 구성을 사용한다.` | [10] | Pre-LN과 추가 최종 LayerNorm의 설명·분석 자료. [3]의 원형은 Post-LN이며 구분한다. |
| C-4 `AdamW를 사용하여 매개변수를 갱신한다.` | [11] | optimizer 출처. 본 연구의 학습률·감쇠 설정을 이 논문에서 그대로 검증한 것으로 표현하지 않는다. |
| D 도입 `PPO-Clip을 사용하여 행동 선택 모델 전체의 가중치를 갱신한다.` | [12] | PPO의 최초 등장 위치에 연결하여 아래 [13]보다 먼저 인용한다. |
| D-1 누적 보상(return)과 할인율 정의 | [13, Sec. 3.3] | 일반적인 개념 정의. 승패 +1/−1/무0과 gamma=1은 본 연구의 선택이다. |
| D-2 baseline 목적과 가치 예측의 역할 설명 | [13, Sec. 13.4] | 행동에 의존하지 않는 baseline과 정책경사 변동의 관계, 가치 예측을 기준값으로 쓰는 일반 원리. 실제 분산 감소를 측정했다는 주장은 하지 않는다. |
| D-2 PPO-Clip 정의 문장 끝 | [12] | 기존 [12] 재사용. |
| D-2 확률비와 clipped 정책 손실을 도입하는 문장 끝 | [12, Sec. 3] | 원논문 Eq. (7). 원문의 최대화 목적함수에 음수를 적용하여 최소화 손실로 쓴다. |
| D-2 두 매개변수 집합에 별도 AdamW를 적용하는 문장 끝 | [11] | 이미 정의한 optimizer의 재사용. 모든 문단에 반복해서 붙일 필요는 없다. |

## 원문 문장에 붙일 인용 위치

아래는 동일 SHA256의 Word 원문을 재확인한 결과다. 인용은 문헌이 뒷받침하는 문장 또는 연속된 설명의 마지막 문장에서 마침표 앞에 붙인다. 뒤에 본 연구의 설정이 이어지면 문단 마지막까지 미루지 않는다. 수식 출처는 수식 자체의 번호와 구분되도록 소개 문장에 붙인다.

### IV-B

기존 첫 문장의 [9]는 유지한다. 아래 두 문장은 해당 설명의 출처를 다시 명확히 하는 위치다.

> 교체 후보는 상대와의 전투에서 개체의 유불리를 기준으로 평가하며, 기술 후보는 위력과 타입 상성 등을 이용하여 공격 효과를 근사적으로 평가한다 [9].

> 반면 출전 개체 정보가 없거나 일반 선택 경로에서 행동을 반환하지 못하는 일부 예외 상황에서는 무작위 대체 선택을 사용한다 [9].

### IV-C

> 각 블록은 multi-head self-attention(MHA)과 feed-forward network(FFN)로 구성되며, 동일한 판단에 포함된 레코드의 정보를 함께 반영하여 표현을 갱신한다 [3].

> 각 블록에는 하위 연산 이전에 층 정규화를 적용하는 Pre-LN 구성을 사용한다 [10].

> 이후, 이 손실을 역전파하여 행동 선택 모델의 매개변수에 대한 기울기를 계산하고, AdamW를 사용하여 매개변수를 갱신한다 [11].

### IV-D

> 입력 표현과 후보 평가 구조는 C와 동일하게 유지하며, PPO-Clip을 사용하여 행동 선택 모델 전체의 가중치를 갱신한다 [12].

> 할인율 γ는 이후에 받는 보상을 얼마나 반영할지 정하는 계수이다 [13, Sec. 3.3].

직전의 누적 보상 정의와 연결되는 마지막 문장이므로 위 위치의 [13]이 해당 정의 문단을 뒷받침한다. gamma=1을 채택하는 다음 문단은 본 연구 설정이다.

> 이는 상황에 따른 예상 결과를 고려하여 정책경사 신호의 변동을 줄이기 위한 구성이다 [13, Sec. 13.4].

위 문장이 속한 baseline 문단에서는 기존 의미 오류부터 고친다. `실제 누적 보상과 예상 누적 보상의 차이를 이용하는 baseline을 도입한다`를 `예상 누적 보상을 정책 갱신의 기준값인 baseline으로 사용한다`로 바꾸어, 차이인 advantage와 구별한다.

> PPO-Clip은 Proximal Policy Optimization(PPO)의 한 방식으로, 정책이 수집한 경험을 반복 활용하면서 행동 선택 확률의 지나친 변화에 대한 유인을 줄이도록 목적함수를 구성하는 정책경사 방법이다 [12].

> 미니배치의 유효 판단 수를 B라 하면 최소화할 정책 손실은 다음과 같다 [12, Sec. 3].

> 각 매개변수 집합에는 별도의 AdamW를 적용한다 [11].

마지막 [11]은 optimizer의 출처이며, 별도 optimizer·detach·손실의 연결 자체를 AdamW 논문에서 가져왔다는 의미는 아니다.

## 추가 참고문헌: IEEE 표기안

[10] R. Xiong et al., “On layer normalization in the Transformer architecture,” in *Proc. 37th Int. Conf. Mach. Learn. (ICML)*, vol. 119, 2020, pp. 10524–10533.

- 학회 공식 서지 정보: https://proceedings.mlr.press/v119/xiong20b.html
- 원문: https://proceedings.mlr.press/v119/xiong20b/xiong20b.pdf
- 근거 위치: Pre-LN 설명과 마지막 LayerNorm, Fig. 1 및 Table 1. Pre-LN 최초 제안자라는 주장은 하지 않는다. 이 논문의 warmup 관련 결과를 본 연구의 학습 시간·안정성 보장으로 옮기지 않는다.

[11] I. Loshchilov and F. Hutter, “Decoupled weight decay regularization,” in *Proc. Int. Conf. Learn. Represent. (ICLR)*, 2019.

- 학회 주소: https://openreview.net/forum?id=Bkg6RiCqY7
- 저자 원문: https://arxiv.org/pdf/1711.05101
- 원문 표지에서 ICLR2019 게재와 저자·제목을 확인했다. OpenReview 본문은 브라우저 검증 페이지로 전환돼 arXiv 저자 원문으로 대조했다. 2017은 초기 preprint 연도이며 위 항목은 게재 연도2019를 사용한다.
- RL 설정은 weight decay=0이므로 AdamW의 감쇠 효과로 성과가 개선됐다고 주장하지 않는다.

[12] J. Schulman, F. Wolski, P. Dhariwal, A. Radford, and O. Klimov, “Proximal policy optimization algorithms,” 2017, arXiv:1707.06347, doi: 10.48550/arXiv.1707.06347.

- 저자·연도·DOI: https://arxiv.org/abs/1707.06347
- 원문: https://arxiv.org/pdf/1707.06347
- 근거 위치: Sec. 2.1 정책경사, Sec. 3 확률비와 clipped 목적함수 Eq. (7), Sec. 5 자료 수집·반복 최적화. 실제 누적 보상 기반 advantage와 detach를 사용하는 가치층은 본 연구의 구체 구성이다.

[13] R. S. Sutton and A. G. Barto, *Reinforcement Learning: An Introduction*, 2nd ed. Cambridge, MA, USA: MIT Press, 2018.

- 출판사 서지 정보: https://mitpress.mit.edu/9780262039246/reinforcement-learning/
- 개념 위치: Sec. 3.3 Returns and Episodes, Sec. 3.5 Policies and Value Functions, Sec. 13.4 REINFORCE with Baseline.
- 본문의 인용은 필요한 절을 붙이며 참고문헌에는 책 전체를 한 번 등록한다. Williams1992·GAE·TRPO를 필수로 추가하지 않아도 현재의 개념 설명을 이 책과 PPO 원논문으로 뒷받침할 수 있다.

## 인용을 억지로 추가하지 않을 부분

- 본 연구의 레코드 종류·참조·값 상태, 임베딩32/4/32·공통128차원, 가변 후보 점수층의 구체 결합.
- 사용한 팀 분할, 단일 후보 제외, 정상 완료 전투 포함, 보상값·gamma=1, 초기화, 자료 보존·재선택 규칙.
- 가치 손실에 대한 detach와 두 optimizer 구성, dropout을 RL에서 끄는 실행 조건, 개발 검증 모델 선택 기준.
- 기초적인 softmax·교차 엔트로피·MSE 수식마다 별도 논문을 추가할 필요는 없다. 기존 지도학습 설명의 [2]와 방법의 정의를 유지한다.
- dropout의 이론이나 LayerNorm 자체의 새 설명을 확장하지 않는 현재 범위에서는 추가 원논문을 필수로 넣지 않는다. 향후 정규화 효과를 별도 주장한다면 해당 근거를 보완한다.

## 인용 점검 중 발견한 기존 반영 대기 사항

1. IV-B의 `poke-env 0.16.`은 고정 환경에 맞게 `poke-env 0.16.1`로 고친다.
2. D-2 제목이 D-1과 같은 `경험 수집과 보상`으로 남아 있다. 채택한 `가치 추정과 PPO-Clip 갱신`으로 바꾼다.
3. D-2의 `차이를 이용하는 baseline`은 이전 정정이 아직 반영되지 않았다. 가치 예측이 baseline이고, 실제 누적 보상과의 차이가 advantage임을 구분한다.
4. D 도입 등에 남아 있는 `기대 수익`은 채택 용어인 `기대 누적 보상`으로 통일한다.

이 검토로 Word 원고나 그 참고문헌 목록을 편집하지 않았다. 읽기 전용 추출 근거는 `work/diagnostics/paper-iv-citations-20261130/source-review.json`에 보존했다.
