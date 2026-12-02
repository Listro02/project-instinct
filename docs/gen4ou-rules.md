# 4세대 OU 싱글의 의미와 적용 규칙

규칙 조사일: 2026-11-18. 목적은 III-A 집필과 연구 환경의 규칙 고정이다. 이 문서는 연구 성능 측정 결과가 아니다.

## 2026-11-21 — 사용 가능 범위의 간결한 설명 검토

사용자는 낮은 사용 빈도에 관한 설명을 본문에서 생략하고 금지 대상 외의 사용 가능 범위로 설명할 수 있는지 확인하도록 요청했다. 이는 규칙 변경이 아니라 서술 방식의 검토다. 아래11월18일의 인용은 당시 채택 문구로 보존하며 다음 문장은 새 제안이다.

> Smogon은 포켓몬 대전의 규칙과 전략 자료를 제공하는 커뮤니티이다. 본 연구에서 사용하는 DPP OU는4세대 전투 체계에 적용되는 대전 형식으로, 해당 세대에서 가능한 구성 중 사용이 금지된 포켓몬을 제외하고 기술·특성·도구 및 팀 구성에 관한 제한을 충족하여 팀을 구성한다.

사용률이 낮은 포켓몬도 쓸 수 있다는 별도 문장 없이 허용 범위를 설명하는 안이다. ‘금지된 포켓몬 외에는 사용할 수 있다’만 단독으로 쓰면 그 포켓몬의 어떤 기술/도구/특성 조합도 허용되는 것처럼 읽힐 수 있어 구성의 적법성과 다른 제한을 함께 명시한다. OU에 분류된 종의 목록만 허용하는 방식으로 설명하지 않는다.

확인 근거와 범위:

- [Smogon Tiering FAQ](https://www.smogon.com/ingame/battle/tiering-faq)는 OU와 그 금지 목록의 관계 및 낮은 분류의 포켓몬도 상위 형식에서 사용할 수 있다는 원칙을 설명한다. 이번에는 그 허용 원칙만 확인했으며 오래된 통계 기준 수치는 인용하지 않는다.
- 프로젝트가 고정한 `config/formats.ts`의 `[Gen 4] OU`는 `Standard` 등의 규칙 묶음과 `AG`, `Uber`, `Arena Trap`, `Quick Claw`, `Soul Dew`, `Swagger` 금지 목록을 사용한다. `data/mods/gen4/rulesets.ts`의 상속 규칙은 `Obtainable`과 종 중복·기술 등 추가 제한을 포함한다.
- `sim/team-validator.ts`는 종, 도구, 특성, 기술을 각각 검사한다. 따라서 종의 금지 여부만으로 팀 전체의 적법성을 설명할 수 없다는 문장상 한정을 둔다.
- Smogon의 DPP OU 동적 페이지는 이번 웹 도구에서 Loading만 표시되어 전체 규칙의 최신 내용을 다시 읽은 근거로 사용하지 않았다. 고정 revision 웹 원문 조회도 캐시 실패여서 동일 revision의 로컬 소스를 대조했다. 최신 upstream 전체와의 일치 여부를 이번 작업에서 새로 확인했다고 주장하지 않는다. 새 팀 검사·전투 실행이나 엔진 설정 변경은 하지 않았다.

## 정의와 독자를 위한 설명

Smogon은 포켓몬 대전의 규칙·전략 자료를 제공하고 대회를 운영하는 커뮤니티다. 여기서 공식 규칙은 Smogon의 해당 대전 형식에 적용되는 규칙을 뜻하며 닌텐도·포켓몬의 공식 대회 형식인 VGC와 구분한다.

4세대 OU 싱글은 4세대의 전투 체계를 적용하고, 양측이 한 번에 한 마리씩 출전시키며, Smogon의 OU 규칙을 따르는 형식이다. 프로젝트에서는 사전 구성한 6마리 팀 전체를 운용한다. 세대는 게임 내 규칙과 사용 가능한 콘텐츠, 싱글은 동시 출전 형태, OU는 사용 가능 대상과 추가 제한을 정하는 대전 형식을 가리킨다.

OU(OverUsed)는 사용률 기반 분류의 이름이자 대전 형식의 명칭이다. 본문에서는 사용률 분류와 사용 금지를 다음처럼 풀어 설명한다.

> OU는 포켓몬의 대전 사용률을 바탕으로 하는 Smogon의 대전 형식이다. 해당 형식에서는 대전의 균형이나 경쟁성에 관한 커뮤니티의 판단에 따라 사용이 금지된 포켓몬과 일부 기술·특성·도구를 제외하고 팀을 구성한다. 자주 사용되는 포켓몬만으로 팀을 구성해야 하는 것은 아니며, 사용 빈도가 낮게 분류된 포켓몬도 금지 대상에 해당하지 않으면 사용할 수 있다.

사용률은 강함의 절대적인 순위가 아니다. AG(Anything Goes)·Uber라는 엔진의 분류명을 독자의 선행 지식으로 요구하지 않는다. 필요할 때 사용 금지 목록의 기술적 식별자로 함께 표기하며, 정확한 대상은 고정된 엔진의 종별 자료와 팀 검사기를 기준으로 한다. 전설 포켓몬이라는 설정만으로 일괄 금지하는 규칙으로 설명하지 않는다.

2026-11-18 사용자는 위 Smogon·OU 설명 문단과 다음 선정 이유 문장을 A절의 서술 기준으로 채택했다.

> 본 연구는 기존 커뮤니티에서 운영하는 대전 형식과 공개 자료를 활용하면서 비교 조건을 통제하기 위해 DPP OU 규칙을 채택한다. 모든 비교 정책에 동일한 전투 규칙과 사용 제한을 적용한다.

## 채택 이유

사용자가 명시한 네 가지 이유를 유지한다.

1. 사전 구성 팀으로 팀 구성 문제를 분리하고 전투 중 기술·교체 선택에 집중한다.
2. 후속 세대에 도입된 변신·특수 행동 등 추가 기믹의 범위를 제한한다.
3. 공개 전투 엔진·Python 인터페이스·규칙 기반 정책을 활용해 비교 실험을 구축한다.
4. OU의 기존 규칙과 공개 전략 자료를 참고해 시험 환경과 팀을 구성한다.

사용자는 기존에 사용되는 대전 형식을 활용하면서 비교 조건을 통제한다는 점도 명시하기로 했다. '보편적인 환경'은 게임 AI 전반을 대표한다는 뜻으로 확대하지 않고, 커뮤니티가 기존에 운영하는 대전 형식과 자료를 활용한다는 의미로 구체화한다. 금지 규칙이 특정 전략·상태 전이의 범위를 제한한다는 것과 학습 난도·필요 데이터·결과 변동성이 실제로 감소했다는 주장은 구분한다.

## 최신 정의 대조와 적용 상태

2026-11-18에 Smogon의 DPP OU 페이지, 수면 금지 채택 공지, 공식 Showdown 저장소의 공개 `gen4ou` 정의를 확인했다. 확인한 직접 규칙 및 직접 금지 목록은 현재 고정 revision의 정의와 일치했다. 엔진 전체가 최신 upstream HEAD와 동일하다는 뜻은 아니다.

- 실행 형식: `gen4ou`
- 고정 revision: `c0845f33d381402dfcb18ce324c20a94f18af075`
- 직접 규칙: Standard; Evasion Abilities Clause; Baton Pass Stat Trap Clause; Freeze Clause Mod; Sleep Moves Clause; !Sleep Clause Mod.
- 직접 금지: AG; Uber; Arena Trap; Quick Claw; Soul Dew; Swagger.
- Standard 등으로부터 상속된 규칙도 실제 적용된다. 실행 엔진이 계산한 전체 목록과 대표 종별 금지 목록은 검증 JSON에 보존한다.
- 현재 `config/showdown.json`과 대전 설정은 이미 이 규칙을 사용한다. 별도 사용자 정의 금지나 외부 소스 변경은 추가하지 않았다. 팀 검사도 동일한 `gen4ou`로 수행한다.

| 규칙 | 의미와 주요 대상 |
|---|---|
| Obtainable 관련 | 해당 세대에서 가능한 포켓몬·기술·특성·형태 등의 조합과 능력치 설정을 검사한다. |
| Species Clause | 전국도감 번호 기준으로 동일 종의 중복 구성을 금지한다. |
| Nickname Clause | 같은 닉네임을 중복 사용하지 못한다. |
| OHKO Clause | Fissure·Guillotine·Horn Drill·Sheer Cold를 금지한다. 보통 기술로 한 번에 기절시키는 것은 금지하지 않는다. |
| Evasion Moves Clause | Acupressure·Minimize·Double Team을 금지한다. |
| Evasion Items Clause | Bright Powder·Lax Incense를 금지한다. |
| Evasion Abilities Clause | Sand Veil·Snow Cloak를 금지한다. |
| Sleep Moves Clause | Dark Void·Grass Whistle·Hypnosis·Lovely Kiss·Sing·Sleep Powder·Spore·Yawn을 금지한다. Rest 및 수면 상태 전체를 금지하는 규칙은 아니다. |
| Freeze Clause Mod | 상대 한 마리가 얼어 있는 동안 상대의 다른 포켓몬을 추가로 얼리는 것을 방지한다. |
| Baton Pass Stat Trap Clause | 바톤터치와 능력치 상승·교체 봉쇄 수단의 지정된 조합을 같은 포켓몬이 갖지 못한다. 바톤터치 자체의 전면 금지는 아니다. |
| Endless Battle Clause | 상대가 항복 외의 방법으로 끝낼 수 없는 무한 전투를 강제하는 것을 막는다. |
| 별도 금지 | Arena Trap 특성, Quick Claw·Soul Dew 도구, Swagger 기술 및 AG·Uber로 분류된 포켓몬을 금지한다. |

HP Percentage Mod, Cancel Mod, Beat Up Nicknames Mod도 실행 규칙 목록에 있다. 전체 규칙을 금지 목록만으로 설명하지 않는다. Team Preview와 예전 Sleep Clause Mod는 현재 실행 규칙에 포함되지 않는다.

### 자료 시점의 차이

과거 DPP OU 소개나 일부 대회 공지는 수면을 동시에 여러 마리에게 부여하지 못하게 하는 Sleep Clause Mod를 설명한다. 확인한 현재 정의와 프로젝트 설정은 이를 해제하고 지정된 수면 유발 변화기를 금지하는 Sleep Moves Clause를 적용한다. 수면 금지 채택은 공지 두 번째 페이지의 최종 발표로 확인했다. 옛 팀의 Spore 등은 현재 validator에서 거절될 수 있으므로 연구 팀 후보 원문을 별도로 검사해야 한다.

## 실행 검증

### 팀 순서와 선발 — 2026-11-18 확인

사용자는 정책이 현재 전투 상황의 판단을 담당하고, 파티 구성·사용할 팀의 선정 등 전투 이전 준비는 범위 밖임을 명확히 했다. 확보된 네 샘플의 원문에는 팀원이 순서대로 나열되어 있다. poke-env 0.16.1의 ConstantTeambuilder는 이 순서를 유지해 서버에 전달한다. 고정 gen4ou에는 Team Preview가 없으며 엔진의 기본 싱글 시작 처리는 `side.pokemon[0]`을 출전시킨다.

| 후보 | 저장된 팀 원문의 순서 | 현재 실행의 선발 |
|---|---|---|
| A | Zapdos / Celebi / Starmie / Tyranitar / Rhyperior / Jirachi | Zapdos |
| B | Hippowdon / Jirachi / Magneton / Gliscor / Clefable / Latias | Hippowdon |
| C | Azelf / Gyarados / Dragonite / Tyranitar / Metagross / Empoleon | Azelf |
| D | Skarmory / Heatran / Rotom-Heat / Scizor / Infernape / Latias | Skarmory |

저장 원문을 패킹·복원한 순서와 기존 파일럿의 첫 수신 switch 사건을 대조했다. 각 후보 6경기씩 24경기 모두 원문 첫 항목이 선발이었다. 새 대전을 수행한 것은 아니다. 근거는 [팀 순서·선발 검증](validation/2026-11-18-team-leads.json)이다.

Smogon 게시물의 아이콘 나열 순서는 팀 파일 순서와 다를 수 있다. D의 제목은 Skarmory Lead로 선발을 명시하지만, 모든 원문이 별도 lead 필드를 제공하거나 모든 상대에 대한 최적 선발을 보장하는 것은 아니다. 팀의 두 번째 이후 순서는 전투 중 교체 순서를 미리 지정하는 정책이 아니다. 이번 확인에서 팀 원문·순서·기본 실행 설정을 변경하지 않았다. 개별 PokePaste의 웹 재열람은 실패하여 이전에 확보해 해시를 보존한 원문을 기준으로 검사했고, Smogon 샘플 게시물의 제목·설명은 다시 확인했다.

### 규칙·팀 합법성 확인 명령

```powershell
uv run --all-extras --locked --cache-dir work/uv-cache python -m instinct.control --check
node scripts/check-gen4ou-rules.cjs
```

첫 명령은 기존 실행 설정·고정 서버·양측 팀의 검사를 수행한다. 두 번째 명령은 고정 revision과 실행 엔진의 실제 규칙을 확인하고, 대표적인 허용·금지 팀 15건을 검사해 `work/gen4ou-rules-review.json`에 결과를 저장한다. 2026-11-18 실행의 공유 결과는 `validation/2026-11-18-gen4ou-rules.json`에 보존했다.

얼음·무한 전투의 실제 발생을 새 대전에서 유도한 검사는 아니며 해당 항목은 규칙 활성화와 소스 확인 범위다. 규칙·팀 합법성 검사와 전투 성능·지연 평가는 구분한다.

## 원출처

- [Smogon 소개](https://www.smogon.com/about)
- [Smogon 티어 설명](https://www.smogon.com/ingame/battle/tiering-faq): 사용률과 금지 목록, 낮은 사용률 분류의 포켓몬 사용 가능 여부를 참고. 과거 수치 기준을 현재 DPP에 그대로 인용하지 않는다.
- [DPP OU](https://www.smogon.com/dex/dp/formats/ou/): 동적으로 표시되는 최신 규칙 페이지. 중첩된 상위 규칙 표시보다 실행 시 해제 규칙까지 반영한 결과를 우선 대조한다.
- [DPP OU 수면 금지 최종 발표가 있는 두 번째 페이지](https://www.smogon.com/forums/threads/dpp-ou-sleep-suspect-test-sleep-banned.3775522/page-2)
- [공식 Showdown 공개 형식 정의](https://raw.githubusercontent.com/smogon/pokemon-showdown/master/config/formats.ts): 조사 당시 DPP OU 직접 규칙·금지 목록 대조. 변경 가능한 링크다.
- [프로젝트 고정 형식 정의](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/config/formats.ts)
- [고정 4세대 상속 규칙](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/mods/gen4/rulesets.ts)
- [고정 세부 규칙 구현](https://github.com/smogon/pokemon-showdown/blob/c0845f33d381402dfcb18ce324c20a94f18af075/data/rulesets.ts)
