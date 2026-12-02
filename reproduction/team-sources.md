# 팀 출처 및 구성

논문 III-A와 V-A의 팀 출처표다. 표 IV와 같은 팀 ID와 구성군을 사용한다. 여섯 포켓몬은 팀 입력 순서로 나열했다.

| 팀 | 분할 | 구성군 | 팀 이름 | 선발 | 구성 순서 | 작성·개정 표기 | 원출처 |
|---|---|---|---|---|---|---|---|
| T01 | 학습 | A | Rhyperior + Celebi ZapMie | Zapdos | Zapdos, Celebi, Starmie, Tyranitar, Rhyperior, Jirachi | Philip7086; Excal revamp; Fakes edit | [PokéPaste](https://pokepast.es/47f6e794a017744d) |
| T26 | 학습 | A | Make Balance Great Again — Excal revision | Hippowdon | Hippowdon, Tentacruel, Celebi, Aerodactyl, Scizor, Heatran | Charmflash original; Excal public revision, 2018-08-08 | [Smogon](https://www.smogon.com/forums/threads/my-first-ou-team-make-balance-great-again.3622939/post-7874780) |
| T10 | 학습 | B | NidoMilo + Calm Mind Clef Mag Balance | Bronzong | Bronzong, Nidoqueen, Magnezone, Milotic, Latias, Clefable | crayon pop | [PokéPaste](https://pokepast.es/ff31d647b6bf3a6a) |
| T18 | 학습 | B | My Blue Heaven Magnezone Balance | Jirachi | Jirachi, Flygon, Milotic, Gliscor, Clefable, Magnezone | august | [PokéPaste](https://pokepast.es/677d87b2b0d89161) |
| T03 | 학습 | C | Azelf + Triple DD + Swords Dance Empoleon | Azelf | Azelf, Gyarados, Dragonite, Tyranitar, Metagross, Empoleon | Excal | [PokéPaste](https://pokepast.es/21c8fb9054102af8) |
| T15 | 학습 | C | Metagross + Swords Dance Scizor Offense | Metagross | Metagross, Scizor, Tyranitar, Infernape, Rotom-Wash, Latias | Vay | [PokéPaste](https://pokepast.es/581711bc6989f34a) |
| T11 | 학습 | D | I Crawled | Tyranitar | Tyranitar, Skarmory, Nidoqueen, Clefable, Jirachi, Rotom-Heat | BKC | [PokéPaste](https://pokepast.es/465e02ce29a9f2a2) |
| T27 | 학습 | D | Withering Away — original | Forretress | Forretress, Scizor, Gyarados, Shaymin, Heatran, Gengar | Highlord | [Pastebin](https://pastebin.com/raw/JNESB8Rr) |
| T09 | 개발 검증 | A | TrickScarf Uxie ZapMie | Uxie | Uxie, Tyranitar, Starmie, Swampert, Zapdos, Jirachi | Tamahome; Kristyl edit | [PokéPaste](https://pokepast.es/b811cb4727ce6a21) |
| T29 | 개발 검증 | B | Hippowdon + Milotic + Gengar Mag Balance | Hippowdon | Hippowdon, Jirachi, Magnezone, Milotic, Clefable, Gengar | Blåhaj Blast, 2026-10-20 | [PokéPaste](https://pokepast.es/aa03223377e0d7a1) |
| T16 | 개발 검증 | C | Zapdos Hyperoffense | Azelf | Azelf, Gyarados, Zapdos, Metagross, Tyranitar, Jirachi | Sakito | [PokéPaste](https://pokepast.es/b5cfc8cc9aedd2b5) |
| T04 | 개발 검증 | D | Skarmory Lead + Infernape | Skarmory | Skarmory, Heatran, Rotom-Heat, Scizor, Infernape, Latias | Sakito; Student of Sinnoh revamp | [PokéPaste](https://pokepast.es/c907e0088d9e9678) |
| T22 | 최종 평가 | A | Forretress + Zapdos Balance | Zapdos | Zapdos, Forretress, Latias, Jirachi, Swampert, Blissey | Tamahome; Kristyl edit | [PokéPaste](https://pokepast.es/78903338610b9fa1) |
| T02 | 최종 평가 | B | Double Ground Mag Balance | Hippowdon | Hippowdon, Jirachi, Magneton, Gliscor, Clefable, Latias | crayon pop | [PokéPaste](https://pokepast.es/894af897a657f7fa) |
| T19 | 최종 평가 | C | Dragonite Lead Boom Offense | Dragonite | Dragonite, Gengar, Bronzong, Metagross, Magnezone, Tyranitar | crayon pop | [PokéPaste](https://pokepast.es/3c1583eda59976b5) |
| T08 | 최종 평가 | D | Double Water | Skarmory | Skarmory, Dragonite, Suicune, Rotom-Wash, Swampert, Heatran | Pkel SweeTforU | [PokéPaste](https://pokepast.es/8a2a39746a1d6e46) |

기술, 도구, 특성, 노력치, 개체값의 상세 구성은 각 팀의 원출처와 보존 원문을 기준으로 한다. [팀 manifest](../config/research/teams-v1.json)의 `team_file`과 `sha256`은 실험에 사용한 로컬 원문을 식별한다. 점검 시 원문 16개가 모두 기록된 SHA256과 일치했다. 원문 출처에서 팀을 확보한 경우에는 manifest의 파일 해시를 확인한다.

최종 평가에서 T19 팀은 자포코일의 풀 타입 잠재파워를 고정하기 위해 `IVs: 30 Atk / 30 SpA`를 명시한 전달본을 사용했다. 보존 원문과 전달본의 해시 및 전송 검증 범위는 [T19 복구 기록](../docs/history/execution/final-team-delivery-recovery-2026-11-27.md)에 있다.

팀 원문과 상세 카탈로그의 보존 범위 및 이유는 [실험 자료의 공개 범위](data-availability.md#로컬-보존-자료)에 기록했다.
