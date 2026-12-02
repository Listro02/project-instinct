# 공통 폭128의 Transformer encoder 설계 — 채택

작성일: 2026-11-23. **상태: 사용자 채택.** 사용자는 블록 역할/흐름과 설정 근거를 검토한 뒤 ‘제안한3층·4헤드·FFN512·Pre-LN 구성을 채택하자’고 명시하고 우려점 검토를 요청했다. 직전 제안의 상세 시작값도 [설정v1](../../encoder-config-v1.json)에 정리했다. [합성 검사와 남은 문제](../../encoder-adoption-review.md)는 실제 학습/성능 검증과 구별한다.

## 1. 채택한 시작 설정

공통 모델 폭128, 레코드8종의 고정 내부 규격/가변 행 수, 종류/참조 임베딩, 별도 위치 인코딩 생략, 독립 판단의 배치 패딩/마스크, ACTION 출력의 공유 선형 점수층/softmax는 기존 합의다. 이 문서는 그 사이의encoder 본체를 구체화한다.

| 항목 | 채택한 시작 설정 | 근거의 성격 |
|---|---|---|
| d_model | 128 | 기존 채택 유지 |
| 블록 수D | 3 | 여러 차례 관계/표현을 갱신하면서 깊이를 제한하는 과제별 시작값. 최적성 미검증 |
| attention head 수 | 4 | 헤드당32차원. 복수 표현 공간과 헤드별 폭을 절충한 시작값. 최적성 미검증 |
| FFN 내부 폭 | 512 | 원논문의4배 확장 비율을128에 적용. 모든 과제의 최적 비율이라는 뜻은 아님 |
| FFN 활성화 | ReLU | 원논문의 기본 FFN과 공식 참조 구현을 따르는 단순 시작값 |
| 정규화 | Pre-LN | 각attention/FFN 앞에LayerNorm. 초기 기울기 안정성에 대한 연구가 근거 |
| 마지막 정규화 | encoder 전체 뒤LayerNorm(128) | Pre-LN 잔차 누적 후 후보 점수층 전 공통 정규화 |
| LayerNorm 설정 | eps=1e-5, affine=True | 명시적으로 기록할 참조 구현의 통상 설정 |
| dropout | 0.1, 평가/추론 때 비활성 | 원논문base와 참조 구현을 출발점으로 선택. 본 과제 적정성 미검증 |
| 정보 접근 | 한 판단의 전체 실제 레코드에 양방향self-attention | 기존encoder 방향 유지. 인과/행위치 마스크를 추가하지 않음 |
| 초기화 | encoder의 행렬 가중치Xavier Uniform(gain1), 편향0, LayerNorm gamma1/beta0 | 재현 가능한 시작 규약 제안. 층별 파라미터와 초기 난수 추출은 독립 |

입력용 종류별 투영의bias=False는 유지한다. encoder 내부QKV/output/FFN 선형층은bias=True이고LayerNorm의 학습 가능한shift를 사용하며 서로 다른 층의 설정을 혼동하지 않는다. 임베딩 표 등 전체 모델 초기화의 나머지 값과 실제 학습 시드는 후속 학습 설정에서 기록한다. 구조를 넘어서는 최적화기/학습률/워밍업/보상은 이번에 확정하지 않는다.

## 2. 한 블록의 역할과 정확한 흐름

판단 하나의 입력을 X_l∈R^(L×128)이라 한다. 모든 블록은 실제 레코드 수L을 유지한다. 배치 표기는 B×Lmax×128이며 각 판단은 독립이다.

1. **LayerNorm1:** 각 레코드의128개 성분 통계를 정규화한다. 다른 판단이나 다른 레코드의 통계와 섞지 않는다. 전처리의HP/위력 정규화와는 다른 연산이다.
2. **Multi-head self-attention:** 같은 판단의 개체·후보·효과·조건·관계 레코드가 서로의 표현을 참고하게 한다. 패딩key/value는 모든 층에서 제외한다.
3. **잔차 덧셈1:** attention의 갱신량을 해당 레코드의 이전 표현에 더한다. 기존 표현과 기울기 경로를 유지하는 역할이다.
4. **LayerNorm2와FFN:** 정규화한 각 레코드를128→512→128의 비선형 변환으로 처리한다. FFN 자체는 행 사이의 정보를 교환하지 않으며 attention으로 모은 특징을 행별로 가공한다.
5. **잔차 덧셈2:** FFN 갱신량을 더해 다음 블록으로 보낸다.

핵심 수식은 다음과 같다. Drop은 훈련 때만 적용하고 FFN은 내부dropout을 포함한다.

`T_l = LN_(l,1)(X_l)`

`U_l = X_l + Drop_res1(MHA_l(T_l,T_l,T_l; padding_mask))`

`X_(l+1) = U_l + Drop_res2(FFN_l(LN_(l,2)(U_l)))`

`FFN_l(T) = Drop_hidden(ReLU(T W_(l,1) + b_(l,1))) W_(l,2) + b_(l,2)`

`W_(l,1)∈R^(128×512)`, `W_(l,2)∈R^(512×128)`

3층을 마친 뒤 `H_out=LN_final(X_3)`로 정규화하고 기존 후보 행 추출·점수층·softmax로 연결한다.

위 식에서 Drop_hidden은 활성화 뒤에, Drop_res1/2는 각 하위층의 출력과 잔차 덧셈 사이에 둔다. MHA 내부의 어텐션 확률에도 dropout0.1을 적용한다. 입력 임베딩 자체에 새로운 dropout층은 추가하지 않는 안이다.

후속 검토: 이 설정의 합성 순전파/역전파·마스크·독립 판단·행 재배치·초기화 검사는 [채택 검토](../../encoder-adoption-review.md)에 기록했다. 기존의 ‘파라미터 개수만 확인’은 그 이전 실행 범위이며, 추가 합성 검사도 실제 학습/전투 검증 완료를 의미하지 않는다.

## 3. 네 헤드와32차원의 의미

헤드r=1,...,4에서 `Q_r=T_l W_(Q,r)`, `K_r=T_l W_(K,r)`, `V_r=T_l W_(V,r)`로 둔다. 각W는128×32이고 전체128개 입력 성분에서 각 헤드의32개 성분을 학습한다. 입력 필드를 네 묶음으로 나누는 연산이 아니다.

`head_r = softmax(Q_r K_r^T/sqrt(32) + M) V_r ∈R^(L×32)`

네 출력을 연결해L×128로 만들고128×128 출력 투영을 적용한다. 헤드 수4는 값 상태의 표현 폭4와 별개이며, 헤드 안의32차원도 범주/참조 임베딩32차원과 역할이 다르다. 각 헤드에 ‘타입 담당’이나 ‘HP 담당’ 같은 의미를 사전 배정하지 않는다.

## 4. 선정 근거와 한계

- **3층:** 어텐션은1층부터 모든 실제 레코드를 참조할 수 있다.3층은 고정된3단계 이웃 제한을 해결하기 위해서가 아니라, 다른 레코드로 갱신한 표현을 다시 조합하는 여러 차례의 처리를 허용하기 위한 시작값이다.1층으로 불가능하거나3층으로 충분하다는 검증은 없다. 층의 구조는 같아도 파라미터는 독립하며, 각 층 안에서는 모든 종류/행이 같은 연산 가중치를 공유한다.
- **4헤드:** 128/4=32는 내부 차원의 정합 조건이다.2헤드면64,8헤드면16이 되어 표현 공간 수와 헤드별 폭의 배분이 달라진다.4가 최적이라는 실험 근거는 없다. 고정된d에서 헤드 수를 늘린다고 주요QKV 선형 파라미터가 그 비율대로 늘지는 않지만 어텐션 행렬의 헤드 축과 실제 실행 특성에는 영향을 줄 수 있다.
- **FFN512/ReLU:** 원논문Sec.3.3의512→2048→512와ReLU를 참고해4배 확장 비율을 적용한다. 번역 과제의 성과를 게임의 성과로 전용하는 주장은 아니다.
- **Pre-LN과 마지막LN:** Xiong 등의 초기 기울기 분석/실험을 참고해 처음부터 학습하는 모델의 안정적인 시작 구성을 제안한다. 우리 환경에서Post-LN보다 승률이 높다거나 학습률 워밍업이 필요 없다는 결론은 아니다.
- **dropout0.1:** 훈련 중 과도한 공동 적응을 줄이는 정규화의 시작값이다. 원논문의 번역 설정이 본 과제에도 최적이라고 주장하지 않는다. 후속 강화학습의 확률 계산과train/eval 모드는 알고리즘에 맞춰D에서 정한다.

## 5. 규모 확인과 구현 주의점

제안 설정을 프로젝트의torch2.14.1+xpu에서CPU에 생성해 파라미터 수만 확인했다.1층198,272개,3층594,816개,마지막LN256개로encoder 합계595,072개다. [기록](../../validation/2026-11-23-encoder-parameter-count.json)은 구성/개수 확인이며forward·학습·실제 전투·XPU 실행·지연 검증이 아니다. 파라미터 수는 초기화 방법과 무관하므로 이 계산 실행에서는 라이브러리 기본 초기값을 사용했다.

이 수에는 입력 임베딩 표·종류별 투영·종류 임베딩·후보 점수층·critic이 포함되지 않는다. 기존 입력 투영416,768개와 구별한다. 비용은L·패딩 비율·층 수·실행 환경에도 의존하므로 이 개수만으로 응답 시간이나 길이 상한을 결정하지 않는다.

PyTorch의TransformerEncoder는 원형층을 복제하므로 층별 파라미터는 독립이어도 초기값은 같아진다. 공식 문서의 주의에 따라 층마다 다시 초기화하거나 독립적으로 생성하여 의도하지 않은 동일 초기값을 피한다. 참고API 설정은norm_first=True, batch_first=True, dim_feedforward=512, activation='relu', bias=True와최종LayerNorm(128)이다. 기본FFN2048을 그대로 사용하지 않도록 명시한다. 기존 명시적 패딩 규약을 적용하고nested tensor 자동 변환은 사용하지 않는 안이다.

패딩query의 출력이 자동으로0이 된다고 가정하지 않으며 후보 추출·향후 가치층 요약·손실에서 제외한다. 평가/추론에서는eval로dropout을 끈다. 이Pre-LN 제안은 위치 인코딩 생략이나 참조 의미·독립 배치의 정보 경계를 변경하지 않는다.

## 6. 한 층의 도식

```mermaid
flowchart TB
    X["입력 X_l<br/>L×128"] --> N1["LayerNorm 1"]
    N1 --> A["Self-Attention<br/>4헤드 × 32 → 128"]
    A --> D1["Dropout"]
    X --> S1["잔차 덧셈 U_l"]
    D1 --> S1
    S1 --> N2["LayerNorm 2"]
    N2 --> F["FFN<br/>128 → 512 → 128<br/>ReLU · 내부Dropout"]
    F --> D2["Dropout"]
    S1 --> S2["잔차 덧셈 X_(l+1)<br/>L×128"]
    D2 --> S2
```

서로 다른 가중치를 가진 이 블록3층을 통과시킨 뒤 마지막LayerNorm을 적용해ACTION 출력/공유 점수층으로 연결한다.

## 7. 원자료

- Vaswani 등, [Attention Is All You Need](https://proceedings.neurips.cc/paper/2017/file/3f5ee243547dee91fbd053c1c4a845aa-Paper.pdf), NeurIPS2017. Sec.3.1/3.2/3.3의 잔차·어텐션·FFN, Sec.5.4의base dropout0.1을 참고한다.
- Xiong 등, [On Layer Normalization in the Transformer Architecture](https://proceedings.mlr.press/v119/xiong20b/xiong20b.pdf), ICML2020. 서두/그림1과 이론·실험에서Pre-LN 및 마지막LayerNorm을 설명한다.
- [PyTorch TransformerEncoderLayer 공식 문서](https://docs.pytorch.org/docs/2.13/generated/torch.nn.TransformerEncoderLayer.html), [TransformerEncoder 공식 문서](https://docs.pytorch.org/docs/2.13/generated/torch.nn.TransformerEncoder.html), [LayerNorm 공식 문서](https://docs.pytorch.org/docs/2.13/generated/torch.nn.LayerNorm.html). 확인한 공개 문서는2.13, 실제 구성 생성/개수 확인 환경은2.14.1+xpu다. 제안 인자는 실환경에서 받아들여지는 것을 확인했다.
