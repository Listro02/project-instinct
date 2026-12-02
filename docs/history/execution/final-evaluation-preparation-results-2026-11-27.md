# 정식 평가 명령·모델·표본 준비 결과

2026-11-27. 사용자가 요청한 세 항목의 구체화·구현·검증을 수행했다. 준비 순서는 외부 CLI 구현/가짜 검증 → 정식 setup 장부 시작 → 선택 snapshot export/엄격 로드 → 개발 원본 재생·표본 동결 → 계획·원본 증거 고정 → 검증 전용 명령이었다.

**현재 상태는 prepared_not_executed다. 실제 최종 전투와 지연 측정, 학습은 실행하지 않았다.** 원본 교사의 과거 행동 재현과 모델 로드는 준비 검증으로 수행했으며 이를 평가 호출/학습으로 집계하지 않는다. 원고는 접근하지 않았다.

## 1. 실행 명령과 가짜 검증

`scripts/final_evaluation.py`에 prepare/validate/run/status/request-stop/resume를 구현했다. 외부 script에서 기존 FinalExecution/FinalTransport API를 사용하며 instinct/ 핵심 소스·학습 설정을 바꾸지 않았다. 정확한 명령과 의미는 [명령 안내](final-evaluation-commands.md)에 있다.

- prepare: export·재생·동결·계획·장부 생성만 수행한다.
- validate: 파일/소스/역할·모델 엄격 로드만 수행한다. 평가 작업은0개이며 startup/검증 시간을 누적한다.
- run/resume: 이 경로에서만 실제 작업 step을 호출한다. 이번에는 호출하지 않았다.
- request-stop: 실행 ID에 묶인 요청을 보존하고 작업/영수증·저장 완료 후 멈춘다. 최종 context 저장 이후에 중단 영수증 해시를 기록한다.
- status: 파일 읽기만 수행하고 실제 프로세스 생존/종료 코드와는 구별한다.

가짜 transport/controller 검증15건이 통과했다. 검증 전용의 작업 호출0, 상태 조회 불변, 구간 재개/중복 방지/seed·누적 시간, 작업 도중 및 이전 중단, 준비 단계 재개/완료 export 재사용, 원본 증거·엔트리·모델 변경 차단, 실행 실패 intent 보존, 영수증 복구, 예산 종료 경계, writer lock, 전역 state ID 분리를 포함한다. 모델 생성/추론/optimizer 갱신·서버 없이 수행한 테스트다.

초기 가짜 검사에는 실제 공유 트리 저장량 스캔이 반복 혼입돼120초 시간 제한이 발생했다. 가짜 fixture에서 그 외부 I/O만 모의 대체해 최종15건이5.625초에 통과했다. 실제 prepare/validate/실행기의 저장량 관문은 유지했다. 이 개발/회귀 비용은 정식 setup과 구분한다. 전체 기존 회귀를 다시 실행하거나 그 안의 실제 합성 모델 갱신을 실행하지 않았다.

## 2. 동결된 선택 모델

| 역할 | 선택 | snapshot SHA256 | 크기 |
|---|---|---|---:|
| BC | epoch2, 개발 CE1.0198865921 | 7cc5756d16f6c85e99f7609ec8db1ff3d80f180976665f36d831ee4f398bd484 | 6,199,575 bytes |
| BC→RL | cycle2, 개발 평균결과−1/3 | 2d3ba41503d638fc6d62359bbea9df08273c86ccfa9d08a9174eac731e7d0ac5 | 6,199,639 bytes |

둘 다 scope=selected인 inference archive다. 출처는 기존 Pressure 운영 파생 checkpoint이며 부모 해시·선택 기준·모델 버전·입력·현재 핵심 소스·CPU/FP32/2threads metadata를 연결했다. snapshot은 각각 약5.912MiB이고 worker가 optimizer/학습 자료를 로드하는 파일이 아니다. export 후 엄격 재로드·동일 가중치 검증을 통과했다.

model_version은 BC `38ed249cb80b8252f984bf024b7566ffec7c18b9809f055dd27a115ace41dfd6`, RL `38233fa899e12e3cd0717ee617ea3e528588273414f973e683b1041d8cafcf54`다. 원본/운영 checkpoint를 덮어쓰거나 마지막 주기로 선택을 변경하지 않았다.

전체 파일명·경로·부모 해시는 handoff.json 및 [검증 JSON](../../validation/2026-11-27-formal-evaluation-preparation.json)에 있다. snapshot 폴더는 `work/learning-runs/final-inference-v7-20261127`이다.

## 3. 지연 표본24상태

동결 개발 교사 repeat1의6전에서 양측12역할을 만들고, 수락된 비강제 판단의 첫/중앙을 선정했다. 실제24상태/12역할/역할당2상태이며 전역 state ID가 모두 다르다. 후보 수는3~9개, 레코드 수는152~297개다.

각 표본에서 다음을 확인/기록했다.

- 해당 판단까지만의 공개 프로토콜 prefix와 원래 교사의 입력·과거 선택·난수 문맥 재현.
- 공개 관측 경계·후보 집합 및 교사 행동의 후보 내 존재.
- 레코드/참조의 유효성 및 isolation UUID를 제외한 canonical 입력의 반복 생성 일치.
- 원본 source/관측 해시, 재생 관측/입력 해시, 역할/decision/전역 ID, 후보·레코드 수.

과거 visibility 구현에 따른 상태이상 출처 메타데이터 차이가 있었다. 기존 재생 검증기가 허용한 turn/batch/message 출처 차이를 선행 공개 근거로 검증했고, 각 표본까지의 재생 prefix에서 총97회 나타났다. 반복 prefix를 포함하는 횟수로서97개의 고유 입력 오류를 뜻하지 않는다. 차이는 표본별 provenance_differences에 보존했다. 추가로 원본 관측에서 만든 canonical 입력과 재생 관측의 입력을24상태 모두 비교해 동일함을 확인했다. 결과는 original-canonical-check.json에 기록했다.

이 표본은 선정 규칙에 따른 제한된 상태 집합이다. 모든 요청 종류·최대 길이·최종팀의 모든 상황을 대표한다고 주장하지 않는다. 새 대전이나 지연 결과를 보고 표본을 골라 넣지 않았다.

## 4. 계획·원본 증거·예산 장부

정식 실행 root는 `work/research-runs/final-main-v7-20261127`이다. manifest/catalog/samples/plan/handoff와 상태 장부를 생성했다. 전체397작업은 전투108, 지연288(준비72+측정216), 보고1이다. 완료 작업은0, pending=None, failures=[]이며 writer lock은 해제돼 있다.

원본 프로토콜/관측/engine 증거 등의 변경도 실행 전후 검증하도록 source pin을 확장했다. 최초 동결 이후 발견한 이 보완은 평가 작업0인 상태에서 이전 plan/state/handoff/preparation/script를 별도 보관하고, 부모/새 해시·이유·테스트를 pre-evaluation-evidence-pin-amendment.json에 기록해 반영했다. 핵심 소스·모델·표본은 바꾸지 않았으며 비용도 기존 장부에 가산했다. 최종 pin은176파일이다. 테스트 파일 추가 변경은 이 개정의 별도 개발 증거로 남겼으며 snapshot 생성 당시 manifest는 덮어쓰지 않았다.

최종 계획의 내용 SHA256은 `2a031de14f52011877459095e1832779bc9b846598f06836ca3c9852b2136ae4`, 표본 파일 SHA256은 `b256ae71759027ed2e7caf42518415c2287add4d32617ac395d1d7e6c8e8c557`이다. 이것은 plan JSON 전체 파일 SHA256과 구별한다.

정식 준비·모델 export/표본 재생·검증 전용 실행은 기존 최종3600초 예산에서 누적했다. 최신 저장 소비/잔여는 검증 JSON과 state.json을 기준으로 읽는다. handoff의 setup_seconds_at_receipt는 그 영수증 생성 시점 값이며 이후 검증 시간이 추가될 수 있다. 오프라인 대기와 개발 테스트 시간을 정식 실행 시간으로 혼합하지 않는다.

마지막 canonical 입력 대조까지의 저장 소비는77.172초, 잔여는3522.828초(약58분43초)다. 다음 프로세스의 시작/검증 비용도 여기에 추가한다.

기존 핵심 소스·설정·학습 checkpoint/제어 상태49파일의 해시 불변을 검사했다. 생성한 것은 평가 준비 산출물과 외부 실행기·가짜 테스트·연구 문서다.

## 5. 남은 사항과 실행 범위

실제 수집 전 동일 하네스의 로컬 서버·파일 권한·전원·메모리/저장을 확인해야 한다. 이번에 서버 probe/새 대전/학습/지연 측정은 수행하지 않았다. 가짜 검사와24상태 재생이 실제 네트워크/모든600초 timeout/OS 강제 종료/전체1시간 비용 충족을 입증하지 않는다.

이제 다음 에이전트는 handoff.json과 [실행 지시문](final-evaluation-handoff-instructions.md)을 대조해 검증한 뒤, 사용자가 실제 평가 수집 과제로 전달한 범위에서 run을 실행할 수 있다. source/hash/관측 오류가 나면 임의 수정·재측정·범위 확장을 하지 않는다. 원고와 학습 산출물은 유지한다.

## 증거

- `work/research-runs/final-main-v7-20261127/handoff.json` 및 plan/state/samples/catalog/manifest/preparation.
- `work/diagnostics/formal-preparation-20261127/cli-tests.json` 및 stdout/stderr.
- `work/diagnostics/formal-preparation-20261127/formal-validation-final.json` 및 stdout/stderr.
- 같은 폴더의 original-canonical-check.json, protected-before.json, before-evidence-pin-amendment.
- [공유용 준비 검증 JSON](../../validation/2026-11-27-formal-evaluation-preparation.json).
