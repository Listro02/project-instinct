# II절 참고문헌 [3]–[5] 연결

확인일: 2026-11-22. 사용자가 제공한 II절 원고의 출처 연결 자료다. 연구 방법을 새로 확정하거나 Word 원고를 수정한 기록이 아니다.

## 참고문헌 목록에 넣을 IEEE 형식

[3] A. Vaswani et al., “Attention is all you need,” in *Advances in Neural Information Processing Systems*, vol. 30, 2017, pp. 5998–6008.

- [공식 학회 논문 정보](https://proceedings.neurips.cc/paper/2017/hash/3f5ee243547dee91fbd053c1c4a845aa-Abstract.html)
- [공식 원문 PDF](https://proceedings.neurips.cc/paper_files/paper/2017/file/3f5ee243547dee91fbd053c1c4a845aa-Paper.pdf)
- [공식 메타데이터](https://proceedings.neurips.cc/paper_files/paper/2017/file/3f5ee243547dee91fbd053c1c4a845aa-Metadata.json): 권·연도·쪽 범위 확인.

[4] J. Grigsby, Y. Xie, J. Sasek, S. Zheng, and Y. Zhu, “Human-level competitive Pokémon via scalable offline reinforcement learning with Transformers,” *Reinforcement Learning Journal*, vol. 6, pp. 2685–2719, 2025.

- [학술지 공식 논문 정보 및 인용 정보](https://rlj.cs.umass.edu/2025/papers/Paper340.html)
- [학술지 원문 PDF](https://rlj.cs.umass.edu/2025/papers/RLJ_RLC_2025_340.pdf)
- Metamon은 시스템 이름이다. 참고문헌에는 위 정식 논문 제목을 사용한다. 공식 게재 정보는 RLJ이며 RLC 2025 발표를 명시한다. arXiv 주소만으로 기재할 필요는 없다.

[5] B. K. Demirdover, F. N. Alpaslan, and M. Tan, “DTCard: A framework for Decision Transformers in card games,” *Applied Sciences*, vol. 16, no. 7, Art. no. 3117, 2026, doi: 10.3390/app16073117.

- [출판사 원문](https://www.mdpi.com/2076-3417/16/7/3117)
- [DOI](https://doi.org/10.3390/app16073117)
- [저자 소속 대학의 논문 기록](https://avesis.metu.edu.tr/yayin/03e9389b-4cb0-48ae-9b57-30f5a84b5657/dtcard-a-framework-for-decision-transformers-in-card-games)
- 저자 이름은 출판사와 소속 대학의 논문 기록에 있는 Demirdover 표기를 따른다. 3117은 쪽수가 아니라 논문 번호다.

## 원고의 주장과 근거 위치

| 원고 내용 | 출처와 위치 | 검토 결과 |
| --- | --- | --- |
| 입력 임베딩에 위치 인코딩을 더해 순서를 표현 | [3], Sec. 3.5 | 원문 구조 설명과 부합 |
| 질의·키·값과 어텐션 가중합 | [3], Secs. 3.2.1, 3.2.3 | 원문 구조 설명과 부합 |
| 다중 헤드 어텐션 | [3], Sec. 3.2.2 | 원문 구조 설명과 부합 |
| 순방향 신경망, 잔차 연결, 층 정규화 | [3], Secs. 3.1, 3.3 | 원문 구조 설명과 부합 |
| Metamon의 대전 기록으로부터 플레이어 관측 복원 | [4], Sec. 3 | 관전자 기록을 플레이어 관점으로 복원하는 접근 |
| Metamon의 Transformer 정책과 모방학습·오프라인 강화학습 | [4], Sec. 4 및 Sec. 5 | 여러 학습 목적과 모델을 비교한 연구로 요약 가능 |
| Metamon의 자체 대전 데이터 추가 학습 | [4], Sec. 5.3 | 자체 대전으로 데이터를 생성해 재학습 또는 미세조정. 온라인 정책 경사 학습이라고 바꾸어 쓰지 않음 |
| DTCard의 규칙 기반 정책 등으로 생성한 데이터 | [5], Sec. 3.1 | 규칙 기반·무작위 정책 데이터를 다룸. 혼합 데이터 구성도 설명함 |
| DTCard의 목표 누적 보상 및 관측·행동 문맥 | [5], Sec. 3.2, Appendix B | return-to-go 조건부 시퀀스 모델링으로 설명함 |
| DTCard의 추론 시 합법 행동 필터링 | [5], Sec. 3.2 | 학습 시 마스킹과 구별하여 추론 시 필터링을 설명함 |
| DTCard의 추가 정책 개선 | [5], Sec. 3.3 | Selective Expert Iteration(SEI). 단순화한 요약인 ‘추가 정책 개선’도 가능 |

DTCard 출판사 본문 직접 열기는 일부 요청에서 HTTP 429로 제한되었다. 출판사 본문과 DOI 연결 페이지의 검색 수록 내용, 출판사 공개 심사 답변, 소속 대학 서지 기록으로 해당 항목을 교차 확인했다. 본문 전체의 실험 결과를 독립 재현하거나 검증한 것은 아니다.

## 본문 연결 시 주의점

- 본문 번호 [3]·[4]·[5]를 유지하고 논문 끝 참고문헌 목록에 위 항목을 추가한다. 페이지 아래 각주로 옮기지 않는다.
- 절 번호는 근거 위치 확인용이다. 모든 본문 인용에 절 번호를 붙일 필요는 없다.
- ‘행동 선택 문제에서는 이러한 구조로 … 사용할 수 있다’는 본 연구의 설계 설명이며, [3]이 게임 행동 선택 실험을 했다는 뜻으로 연결하지 않는다. 적용 사례의 근거는 다음 관련 연구에서 [4], [5]로 제시한다.
- 우리 연구와 선행 연구의 차이는 각 원문 방법과 현재 연구 설계의 비교 해석이다. 선행 연구가 우리 모델의 성능이나 활용 가능성을 이미 검증했다는 의미로 서술하지 않는다.
- 마지막 ‘본 연구는 … 활용 가능성을 검토한다’는 연구 목적이므로 별도 외부 인용은 필수가 아니다.
- 합의한 II절 소절 순서를 따르면 ‘Transformer 기반 의사결정 관련 연구’는 A가 아니라 C다.
