# 그림 2 행동 선택 구조

2026-11-30. 논문 IV-C의 그림 삽입용 자료이며 원고에는 직접 삽입하지 않았다. 모델·설정·가중치·평가 원장은 변경하지 않았다.

## 파일과 배치

- `figure-2-policy-architecture.svg`: 편집 가능한 벡터 원본. Word에서는 그림 삽입으로 사용한다.
- `figure-2-policy-architecture.png`: 2800픽셀 너비 미리보기/호환용. SVG와 같은 내용이다.
- [figure-2-policy-architecture.pdf](../../../output/pdf/figure-2-policy-architecture.pdf): 글자와 도형을 벡터로 보존한 한 페이지 PDF.
- `figure-2-policy-architecture.html`: 같은 SVG의 PDF 출력용 래퍼.

두 단 전체 너비17.8cm, 높이 약18.94cm를 기준으로 한다. 본문 일반 글자는 이 크기에서 약8.3~10.8pt이며 수식 위첨자는 더 작다. 한 단 너비로 축소하면 글자가 작아지므로 두 단 전체 너비에 배치한다. 캡션/번호는 파일에 넣지 않고 Word의 그림 아래에 별도로 작성한다.

## 캡션 제안

그림 2. 후보 정보 기반 Transformer의 행동 선택 구조와 Pre-LN encoder 블록. N은 실제 레코드 수, M은 현재 행동 후보 수이며 배치 축은 생략한다. 각 블록의 자기어텐션에는 레코드 패딩 마스크를 적용하고, 점수층 이후에는 패딩 후보의 logit을 −∞로 설정한다. 드롭아웃은 BC 훈련에서 0.1로 적용하며 개발 검증과 추론에서는 비활성화한다. 마지막 행동 선택은 주평가 경로이며, 모방학습 손실은 본문에서 별도로 설명한다.

## 구현 대응

- 종류별 편향 없는128차원 투영에 record_kind 임베딩을 더한다. 위치 인코딩은 없다.
- `instinct/candidate_model.py`의 세 encoder 층은 norm_first=True, 4heads, FFN512, ReLU다. 각 층은 자기어텐션과 FFN 이전에 각각 LayerNorm을 적용하고 두 잔차 연결을 사용한다.
- 그림의 attention 내부 Dropout은 어텐션 확률에 적용하는 Dropout이다. FFN의 ReLU 뒤 Dropout과 각 하위층 출력의 잔차 덧셈 전 Dropout도 표시했다. p=0.1은 BC 가중치 갱신에서만 활성화하고 평가 및 RL 수집/갱신에서는 끈다.
- 세 층 이후 최종 LayerNorm을 한 번 적용하고 ACTION 레코드만 추출한다. 공유 선형 점수층128→1의 후보 패딩 logit은−∞로 설정해 softmax에서 제외한다.
- 잔차 선은 각각 블록 입력 및 첫 잔차 덧셈 결과에서 출발한다. 점선 확대 연결은 데이터가 추가로 전달되는 경로가 아니다.
- 이 그림은 C의 행동 선택 경로다. 구현의 CONTEXT→detach→가치층 분기는 D의 강화학습 설명에서 다룬다. 마지막 argmax는 주평가 방식이며 RL 수집의 categorical 추출을 나타내지 않는다.

## 생성과 확인

SVG 생성은 `uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/build_figure2.py`를 사용한다. PDF/PNG 렌더링은 `scripts/render_figure2.cjs`와 Codex 번들 Playwright, 로컬 Edge를 사용했다. 패키지를 새로 설치하거나 연구 환경을 변경하지 않았다.

SVG의 화면 밖 텍스트 유무를 검사하고, PDF가1페이지인지 확인했으며 PDF를 PNG로 다시 렌더링해 글꼴·배치·연결선을 시각 검토했다. 그림은 실제 연산 경로와 대조한 설명용 도식이며 새 모델 실행이나 실험 결과가 아니다. 파일/근거 해시는 figure-2-manifest.json을 따른다.

## 2026-11-30 도식 보완

후보 패딩 마스크를 공유 점수층과 Softmax 사이의 독립 단계로 표시하고, N·M의 의미와 배치 축 생략, BC 훈련·개발 검증·추론의 드롭아웃 조건을 명시했다. 이전 산출물과 manifest는 `work/diagnostics/figure-2-before-mask-stage-20261130/`에 보존한다. 모델 구조와 학습·평가 설정의 변경은 없다.
