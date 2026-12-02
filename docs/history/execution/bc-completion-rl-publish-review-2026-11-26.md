# BC 완료와 RL 추론 스냅샷 게시 실패 검토

## 범위

사용자가 전달한 BC 완료·RL 실패 보고를 실제 로그·checkpoint·구현과 대조했다. 현재 학습·대전·RL 재개·제어 상태 복구는 실행하지 않았다. 실제 모델 생성/forward/가중치 갱신도 없으며 원고는 접근하지 않았다. 진단용 파일 게시만 수행했다.

## BC 완료와 모델 선택

BC 최신 checkpoint는 epoch6/step1488/stopped=true/operation=None이다. 운영 metadata의 종료 코드는0이며 잠금은 해제됐다. 선택 checkpoint는 epoch2/step496이고 SHA256은 `89dc17d7ed08b73150bef3b3e1fe6b0ddb32d7bd771decfe02235564824202c3`이다. 세 checkpoint(BC 최신·선택, RL 최신)의 ZIP CRC·로드·현재 입력/방법 identity·구현 소스 해시 일치를 확인했다.

| Epoch | 학습 CE | 개발 CE | 교사 선택 일치율 |
|---:|---:|---:|---:|
| 1 | 1.421882 | 1.114547 | 35.60% |
| 2 | 1.165188 | **1.019887** | **55.11%** |
| 3 | 0.949628 | 1.391050 | 48.32% |
| 4 | 0.831617 | 1.404932 | 45.39% |
| 5 | 0.755580 | 1.398286 | 42.71% |
| 6 | 0.700158 | 1.841973 | 45.76% |

개발 판단 수는 매회1604다. 학습 CE가 감소하는 반면 epoch2 이후 개발 CE는 악화됐다. 과적합을 시사하는 패턴이나, 이 표만으로 원인을 단정하거나 전투 성능을 평가할 수는 없다. 일치율은 승률이 아니다. 사전 기준인 최저 개발 CE에 따라 epoch2를 선택한 것은 타당하며, epoch6 최종 가중치로 바꾸거나 학습을 자동 확대하지 않는다.

비용의 기록 시점은 구별한다: BC 최신 checkpoint 안에는16760.391초, 제어 상태에는16761.891초, 최종 stdout에는16761.907초가 기록돼 있다. 저장 이후 로그·제어 기록까지의 약1.516초 차이를 구분하고, 이 차이만으로 데이터 손상이라고 해석하지 않는다. 이전 서버 중단의 별도 추정 비용13.86초는 기존 복구 기록을 유지한다.

## RL의 현재 상태

- `latest.pt` SHA256: `b8d18a866a7c73b6025906227da89f641d98bb9d1de17902f07b248b0cb3f149`.
- phase=rl, event=0, operation=None, pending=None, development_pending=[].
- 누적 활성 시간5.719초. 정책·가치 optimizer state 모두 비어 있어 아직 optimizer 갱신이 없다.
- RL actor Tensor는 선택된 BC의 해당 Tensor와 모두 동일하고 가치층은0으로 초기화돼 있다. 계보의 부모 해시는 선택 BC와 일치한다.
- 실제 추론 snapshot은 없고 battles 디렉터리도 없다. 코드의 export 순서는 battle_intent 생성·대전 실행보다 앞선다. 현재 증거는 **대전0건, RL 갱신0건인 게시 준비 실패**와 일치한다.
- 제어 상태failed, writer.lock 없음. 검토 중 상태·checkpoint를 변경하지 않았다.

## PermissionError의 해석과 최소 재현

원래 stderr는 `publish()`의 `os.link(temporary, target)`에서 WinError5가 발생했음을 확인해 준다. 다만 예외 코드만으로 샌드박스·ACL·일시적 경합 중 원인을 특정할 수 없다.

현재 세션의 기본 실행 권한에서 다음을 확인했다.

1. 진단 폴더와 **실제 실패한 inference 폴더 내부의 임시 하위 폴더**에서 파일 생성·하드링크·이름 변경 모두 성공.
2. 기존 `publish()`를 그대로 사용해 32바이트·6MiB 진단용 bytes payload를 각각2회 게시했다. 네 경우 모두 저장·로드·내용 일치가 확인됐고, 기존 이름에 다시 게시할 때 덮어쓰지 않는 동작도 통과했다.
3. 진단 파일은 정리했고 실제 snapshot·실행 상태·checkpoint는 변경하지 않았다. 실제 학습 모델의 export나 서버 실행을 수행한 것은 아니다.

따라서 **“샌드박스가 NTFS 하드링크를 차단한다”는 주장은 현재 미확정**이다. 다른 에이전트/하네스의 정책이 다를 가능성이나 일시적 파일 접근 문제는 남는다. 이번 통과는 당시 하네스에서도 항상 성공한다는 증거가 아니다. 관리자 권한이나 제한 없는 실행이 필수라는 결론도 아직 뒷받침되지 않는다. Showdown의 로컬 통신 허용 여부는 파일 게시와 별도이며 이번에는 검사하지 않았다.

오류가 난 하네스에서 학습 없는 동일 게시 검사를 먼저 수행하고, 실제로 허용되는 실행 환경을 선택하는 것이 적합하다. 권한은 해당 도구/하네스의 승인 절차를 따른다. 이 단계에서 `os.replace`로 임의 교체하면 동시 게시·불변 파일 덮어쓰기 방지 의미가 달라질 수 있고, 구현 변경은 기존 checkpoint의 소스 일치 검사에도 영향을 준다. 원인을 확인하기 전 학습 코드 변경이나 해시 검사 우회를 하지 않는다.

## 복구 계획에 대한 판단

보고된 백업·부모 해시·명시적 `recovered_after_failure` 상태 전환 후 **기존 RL latest.pt의 일반 --resume**로 진행하는 방향은 현재 보존 상태에 적합하다. 단, 게시가 실패했던 실행 환경에서 최소 검사 통과를 먼저 확인해야 한다.

- `--bc-checkpoint`를 다시 써서 RL 초기화·누적 시간을 초기화하지 않는다.
- 정상 pause가 아니므로 `--resume-stopped`를 쓰지 않는다.
- 처음에는 기존 event0의 `--events 1`을 끝내고 실제12전 결과·비용·종료를 확인한다. 초기 개발 검증과 첫 PPO 학습 주기를 구별한다.
- 원본 실패 stdout/stderr·metadata는 보존하고 새 세그먼트 이름을 사용한다.
- 소스를 수정해야 한다면 기존 checkpoint에 대한 엄격한 소스 검사를 우회하지 말고 명시적인 운영 개정/이주 논의가 먼저 필요하다.

이 검토에서는 복구 상태 전환이나 재개 명령을 실행하지 않았다.

## 증거

- `work/diagnostics/rl-publish-review-20261126/sandbox-file-probe.json`
- `work/diagnostics/rl-publish-review-20261126/exact-publish-probe.json`
- `work/diagnostics/rl-publish-review-20261126/checkpoint-review.json`
- BC/RL operator-logs의 해당 원본 stdout/stderr/meta와 두 실행 루트의 checkpoint/제어 상태
