# 최종 평가 팀 전송 오류와 복구

2026-11-27. 최종 평가 열 번째 조건 `final_combat/original/T22-T19/r1`은 대전 시작 전 T19의 잠재파워 IV 불일치로 거절됐다. 원본 평가 실행은 보존하고, 실제 전송 형식 검증과 T19의 명시적 IV 파생본을 추가했다. 이 작업에서는 새 대전·지연 측정·학습을 실행하지 않았고 원고는 열거나 수정하지 않았다.

## 원인과 검증의 누락

실패 로그의 서버 메시지는 `Magnezone has Hidden Power Grass, but its IVs are for Hidden Power Steel.`이다. 해당 시도는 선택0건·수락0건이며 엔진 전투가 생성되지 않았다. 접속 장애나 정책의 행동 선택 실패가 아니다. 기존 worker는 이 WARNING을 치명 오류로 처리하지 않아600초 전투 마감까지 기다렸다. 실행기의 종료 코드0은 검토 대기 상태로 안전 종료했다는 뜻이며 평가 성공을 뜻하지 않는다.

원본 팀에 IV 줄이 없는 것은 Showdown 형식에서 가능한 생략이다. 고정 엔진의 텍스트 import/검증은 타입에 맞는 기본 IV를 채운다. 그러나 실제 제출에 사용하는 poke-env0.16.1의 `TeambuilderPokemon.HP_TO_IVS['grass']`는 HP/공격/방어/특공/특방/속도 순서로 `[30,31,31,31,30,31]`을 넣으며, 고정4세대 엔진은 이를 강철·위력70으로 계산한다. 따라서 단순히 원문이 불법이었다고 해석하면 부정확하다. 두 파서의 보정 결과가 달랐다.

기존 `scripts/audit_selected_hidden_power.cjs`와 `instinct.control.validate_team`은 엔진의 텍스트 import 결과를 검증했다. 실제 경로인 원문→poke-env ConstantTeambuilder→packed 문자열→엔진 unpack/검증과 달랐다. 이전 준비 단계에서 이 전송 경계 검증을 빠뜨렸다. 해시와 원문 검사만으로 실제 제출 내용의 의미를 보장할 수 없었던 사례다.

## 재현과 수정

`scripts/check_final_team_packing.cjs` 및 `work/diagnostics/final-team-repair-20261127/packing-audit.json`에 선정16팀의 원문 import/실제 packed 결과를 대조했다. 원문 import는16팀 모두 통과했고, 실제 packed 검증은 T19만 거절됐다. 학습8팀·개발4팀은 모두 실제 packed 검증을 통과했다. 이는 해당 팀의 제출 합법성 검사이며 과거 전체 학습 입력을 다시 검증한 것은 아니다.

T19의 자포코일에만 `IVs: 30 Atk / 30 SpA`를 명시한 파생본을 만들었다. 나머지 IV는31이다. 이 값은 고정 엔진이 원문을 검증할 때 채우는 기본 풀타입 IV와 같다. 성능에 맞춘 튜닝이나 새로운 팀 선택을 하지 않았다. 명시한 한 줄을 제거하면 원문의 텍스트와 같다. 원본 팀·teams-v1·카탈로그·학습 자료는 변경하지 않았다.

파생본은 `work/diagnostics/final-team-repair-20261127/T19-hp-grass-explicit-ivs.txt`이며 SHA256은 `f4c3523ec85b84ec6e34fbafa32390a3cb19b11daab7050170de0840518295ba`다. 실제 packed 경로로 최종4팀 모두 통과했고 T19는 풀·위력70으로 확인됐다. 다른 최종3팀의 packed 문자열은 바뀌지 않는다.

외부 `scripts/final_team_delivery.py`의 CorrectedTeamTransport가 서버 실행 전에 실제 packed 네 팀을 검사한다. 거절되면 모델/대전 실행 전에 중단한다. worker 실행 직전에는 원본·전달본·packed 해시를 확인하고, T19가 어느 진영에 있든 같은 파생본을 전달한다. 원문은 `p1.source.txt` 또는 `p2.source.txt`로 함께 보존하고 `team-delivery.json`과 결과 영수증에 연결한다. 설치 패키지·엔진·instinct 핵심 소스를 직접 수정하지 않았다.

## 기존 결과와 예산

부모 실행 `work/research-runs/final-main-v7-20261127`의 plan/state/영수증·실패 로그는 그대로 보존한다. 정상9전은 T22 대 T02의 세 방법×3반복으로 T19를 사용하지 않았다. 각 대전의 공개 기록·종료·엔진 시드·팀 파일을 다시 감사한 뒤 개정 실행으로 인계했다. 새 영수증은 부모 run/plan/영수증 해시를 포함하며 같은 전투를 다시 실행하지 않는다.

실패한 열 번째 시도는 부모 기록에 남기고 성공한 전투로 세지 않는다. 재개 대상은 해당 조건부터의99전과 지연288호출·보고1이다. 타임아웃 대기를 포함한 부모 소비879.687초를 그대로 상속하며 복구 준비·검증도 누적한다. 3600초 한도를 초기화하거나 실패 대기를 차감하지 않는다.

개정 실행은 `work/research-runs/final-main-v7-hpfix-20261127`이다. 선택 snapshot2개·표본24상태·학습 manifest·시드·일정·측정/집계 기준을 유지한다. plan의 별도 team_delivery 규약이 원문 팀과 실제 전달본의 차이를 명시한다. 모델의 학습 출처 identity를 최종 팀 파생본으로 조용히 교체하지 않는다. 원래 final_evaluation 엔트리 변경과 추가 어댑터는 부모/새 해시를 가진 명시적 개정으로 고정한다.

개정 실행의 검증 전용 명령도 종료 코드0으로 통과했다. 저장 소비994.750초, 잔여2605.250초(43분25.25초)이며 부모 실패 비용과 복구 준비/검증115.063초를 모두 포함한다. 397작업 중 인계된9개만 완료 상태이며 새로운 작업 실행은0이다. source pin은193파일이고 선택 snapshot2개의 엄격 로드를 확인했다. 보호 대상184파일 중 명시적으로 개정한 외부 final_evaluation.py를 제외한183파일은 동일하다. 부모 평가 plan/state/영수증·기존 핵심 소스/설정·학습 checkpoint·추론 snapshot은 유지됐다. 전체 해시·명령·검증 결과는 [구조화 복구 요약](../../validation/public/2026-11-27-final-team-recovery.json)에 있다.

## 검증과 남은 경계

기존 가짜 CLI 검사15건과 이번 전송/복구 검사6건이 통과했다. 이번6건은 실제 wire 거절 재현과 수정4팀 통과, 한 줄만 변경, 양측 진영 전달/원문 보존, 해시 변경 차단, 모델 로드 이전 거절, 가짜 영수증 인계의 예산·무실행을 확인한다. 새로운 실제 서버 대전의 성공이나 남은99전의1시간 예산 내 완료를 보장하는 검사는 아니다.

PP 추적 오류와는 직접 원인이 다르다. PP 사건은 전투 중 공개 상태의 누적 추적 문제였고, 이번 사건은 전투 이전 팀 인코딩의 파서 차이다. 공통점은 엔진·클라이언트 사이 전처리 경계의 검증·유지보수 부담이다. 확인된 오류는 고치되, 모든 규칙 조합을 검증했다는 주장으로 확장하지 않는다.

## 다음 에이전트의 재개 지시

부모 실행을 재개하거나 prepare/recovery 생성 명령을 반복하지 않는다. 개정 폴더의 handoff.json·recovery.json과 공유용 검증 JSON을 먼저 읽는다. 아래 명령은 개정 경로를 명시한다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py status --output work/research-runs/final-main-v7-hpfix-20261127
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py validate --output work/research-runs/final-main-v7-hpfix-20261127
```

실제 수집 재개 과제로 전달받은 에이전트는 검증 통과 후 다음을 실행한다. 이번 복구는 사용자 pause가 아니므로 최초 재개에 --resume-stopped를 붙이지 않는다.

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/final_evaluation.py resume --output work/research-runs/final-main-v7-hpfix-20261127
```

안전 중단은 같은 개정 root에 request-stop을 보낸다. 정상 pause 영수증을 확인한 이후의 재개에만 resume --resume-stopped를 사용한다. 기존 해시·예산·intent 보호를 완화하지 않으며 원고·학습 모델은 유지한다. 오류가 재발하면 로그/원시 종료 코드와 실제 전달본 해시를 보존하고 중단한다.
