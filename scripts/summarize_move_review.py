"""Build review data/tables from static engine/API exports and authored notes."""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX = '2026-11-18'
OUT = ROOT / 'docs/validation'
LABELS = {'basic': '기본 속성 중심', 'common': '공통 효과 추가', 'special': '조건·복합·특수 처리'}
SPLITS = {'train': '학습', 'dev': '개발 검증', 'test': '최종 평가'}


def load(p):
    return json.loads((ROOT / p).read_text(encoding='utf-8'))


def digest(p):
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()


def text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def effects(raw):
    result = []
    def add(kind, value, recipient, chance=100, trigger='primary'):
        result.append(dict(kind=kind, value=value, recipient=recipient,
                           nominal_chance_percent=chance, trigger=trigger))
    for field, kind in [('boosts', 'stat_stages'), ('status', 'major_status'),
                        ('volatileStatus', 'volatile'), ('sideCondition', 'side_condition'),
                        ('slotCondition', 'slot_condition'), ('heal', 'heal_fraction'),
                        ('recoil', 'damage_based_recoil_fraction'), ('damage', 'fixed_damage'),
                        ('selfdestruct', 'self_faint'), ('selfSwitch', 'user_switch'),
                        ('forceSwitch', 'target_forced_switch')]:
        if field in raw:
            recipient = 'user' if field in {'heal', 'recoil', 'selfdestruct', 'selfSwitch'} else raw['target']
            add(kind, raw[field], recipient)
    for field, value in (raw.get('self') or {}).items():
        if field in {'boosts', 'volatileStatus', 'status'}:
            add({'boosts': 'stat_stages', 'volatileStatus': 'volatile', 'status': 'major_status'}[field], value, 'user', trigger='self_effect')
    for secondary in raw.get('secondaries') or ([raw['secondary']] if raw.get('secondary') else []):
        chance = secondary.get('chance', 100)
        for field in ('boosts', 'status', 'volatileStatus'):
            if field in secondary:
                add({'boosts': 'stat_stages', 'status': 'major_status', 'volatileStatus': 'volatile'}[field], secondary[field], 'target', chance, 'secondary')
        for field, value in secondary.get('self', {}).items():
            add({'boosts': 'stat_stages', 'status': 'major_status', 'volatileStatus': 'volatile'}.get(field, field), value, 'user', chance, 'secondary')
    if raw['priority']:
        add('priority', raw['priority'], 'action_order')
    if raw['critRatio'] > 1:
        add('critical_stage', raw['critRatio'], 'attack')
    return result


def effect_summary(records):
    stats = {'atk': '공격', 'def': '방어', 'spa': '특수공격', 'spd': '특수방어', 'spe': '속도', 'accuracy': '명중', 'evasion': '회피'}
    statuses = {'brn': '화상', 'par': '마비', 'psn': '독', 'tox': '맹독', 'frz': '얼음', 'slp': '수면', 'flinch': '풀죽음'}
    pieces = []
    for e in records:
        kind, value = e['kind'], e['value']
        who = '자기' if e['recipient'] in {'self', 'user'} else '대상'
        if kind == 'stat_stages':
            detail = who + ' ' + ', '.join(f'{stats.get(s, s)} {v:+}단계' for s, v in value.items())
        elif kind in {'major_status', 'volatile'}:
            detail = who + ' ' + statuses.get(value, str(value))
        elif kind == 'priority':
            detail = f'우선도 {value:+}'
        elif kind == 'critical_stage':
            detail = f'급소 단계 {value}'
        elif kind in {'heal_fraction', 'damage_based_recoil_fraction'}:
            detail = ('자기 최대 HP의 ' if kind == 'heal_fraction' else '입힌 피해의 ') + f'{value[0]}/{value[1]}' + (' 회복' if kind == 'heal_fraction' else ' 반동')
        elif kind == 'user_switch':
            detail = '공격 후 자기 교체'
        elif kind == 'target_forced_switch':
            detail = '상대 강제교체'
        elif kind == 'side_condition':
            detail = f'진영 효과 {value}'
        else:
            detail = f'{kind}: {value}'
        if e['trigger'] == 'secondary':
            detail += f" (명목 {e['nominal_chance_percent']}%)"
        pieces.append(detail)
    return '; '.join(pieces)


def table(headers, rows):
    escape = lambda x: str(x).replace('|', '\\|').replace('\n', ' ')
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
                     ['| ' + ' | '.join(escape(c) for c in row) + ' |' for row in rows])


def write_csv(name, rows):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: text(v) if isinstance(v, (dict, list)) else v for k, v in row.items()} for row in rows)


def main():
    engine = load('work/move-review/engine.json')
    api = load('work/move-review/api.json')
    notes = load('scripts/move-review-notes.json')
    api_by_id = {m['id']: m for m in api['moves']}
    ids = {m['id'] for m in engine['moves']}
    assert set(notes['basic_ids']) <= ids and set(notes['special']) <= ids and set(notes['common_notes']) <= ids
    assert len(engine['teams']) == 16 and len(engine['occurrences']) == 384 and len(ids) == 83
    assert Counter(t['split'] for t in engine['teams']) == {'train': 8, 'dev': 4, 'test': 4}
    assert all(o['hidden_power']['power'] == 70 for o in engine['occurrences'] if 'hidden_power' in o)
    recorded = ['id', 'type', 'category', 'base_power', 'accuracy', 'expected_hits', 'current_pp', 'boosts', 'target']
    compared = ['base_power', 'accuracy', 'priority', 'type', 'category', 'boosts', 'self_boost',
                'heal', 'recoil', 'damage', 'self_switch', 'force_switch', 'secondary', 'crit_ratio']
    differences, moves = [], []
    allowed = ['type', 'category', 'basePower', 'accuracy', 'pp', 'priority', 'target', 'critRatio', 'flags',
               'boosts', 'self', 'secondary', 'secondaries', 'heal', 'recoil', 'drain', 'damage', 'multihit',
               'selfdestruct', 'selfSwitch', 'forceSwitch', 'sideCondition', 'slotCondition', 'volatileStatus',
               'status', 'sleepUsable', 'callsMove', 'ignoreImmunity', 'condition']
    for source in engine['moves']:
        key, raw = source['id'], source['resolved']
        a = api_by_id[key]
        assert not a['property_errors'] and source['sources']
        props = a['properties']
        expected = {
            'base_power': raw['basePower'], 'accuracy': 1.0 if raw['accuracy'] is True else raw['accuracy'] / 100,
            'priority': raw['priority'], 'type': raw['type'].lower(), 'category': raw['category'].lower(),
            'boosts': raw.get('boosts'), 'self_boost': (raw.get('self') or {}).get('boosts'),
            'heal': raw['heal'][0] / raw['heal'][1] if raw.get('heal') else 0,
            'recoil': raw['recoil'][0] / raw['recoil'][1] if raw.get('recoil') else 0,
            'damage': raw.get('damage', 0), 'self_switch': raw.get('selfSwitch', False),
            'force_switch': raw.get('forceSwitch', False),
            'secondary': raw.get('secondaries') or ([raw['secondary']] if raw.get('secondary') else []),
            # API 0 means default, not an engine critical-stage value of zero.
            'crit_ratio': raw['critRatio'] if raw['critRatio'] > 1 else 0,
        }
        mismatches = {k: {'engine_expected': expected[k], 'api': props[k]} for k in compared if props[k] != expected[k]}
        if mismatches:
            differences.append({'id': key, 'fields': mismatches})
        occ = [o for o in engine['occurrences'] if o['move_id'] == key]
        group = 'special' if key in notes['special'] else 'basic' if key in notes['basic_ids'] else 'common'
        structured = effects(raw)
        annotation = notes['special'].get(key)
        summary = annotation['summary'] if annotation else notes['common_notes'].get(key)
        if not summary:
            summary = ('공격 기본 위력 ' + str(raw['basePower']) + '. ' if raw['category'] != 'Status' else '변화 기술. ')
            summary += effect_summary(structured) if structured else '이 검토에서 별도 핵심 효과 태그 없음.'
        requirements = annotation['requires'] if annotation else []
        if not annotation:
            kinds = {e['kind'] for e in structured}
            if kinds & {'stat_stages'}:
                requirements.append('affected_stat_stages')
            if kinds & {'major_status'} or key in {'healbell', 'refresh'}:
                requirements += ['public_status', 'status_immunity_uncertainty']
            if kinds & {'heal_fraction', 'damage_based_recoil_fraction'}:
                requirements.append('own_hp')
            if raw.get('sideCondition'):
                requirements += ['public_side_effects', 'hazard_layers_if_applicable']
            if key == 'uturn':
                requirements.append('available_switches')
            if key in {'roar', 'whirlwind'}:
                requirements.append('opponent_remaining_count_and_switch_uncertainty')
            if key == 'haze':
                requirements.append('both_active_stat_stages')
            if any(e['value'] == 'flinch' for e in structured):
                requirements.append('action_order_uncertainty')
            if key == 'brickbreak':
                requirements.append('opponent_side_screens')
        teacher_branches = []
        if key in api['teacher_static_lists']['entry_hazards']:
            teacher_branches.append('설치기 ID와 상대 설치 여부를 이용하는 조건부 우선 분기')
        if key in api['teacher_static_lists']['anti_hazards']:
            teacher_branches.append('제거기 ID와 자기 측 side_conditions 존재를 이용하는 조건부 우선 분기')
        if props['boosts'] and sum(props['boosts'].values()) >= 2 and props['target'] == 'self':
            teacher_branches.append('자기 강화의 변화량·현재 단계와 대면/HP 조건을 이용하는 분기')
        teacher_note = '; '.join(teacher_branches) or '별도 효과 분기 없음'
        teacher_note += '; 일반 공격점수에 기본 속성 사용'
        if props['base_power'] == 0:
            teacher_note += ' (일반 점수식에서는 기본 위력 0이 곱해짐)'
        moves.append({
            'id': key, 'name': raw['name'], 'engine_id': raw['id'], 'review_class': group,
            'occurrence_count': len(occ), 'teams': sorted({o['team'] for o in occ}),
            'split_occurrences': {s: sum(o['split'] == s for o in occ) for s in SPLITS},
            'gen4_static': {k: raw[k] for k in allowed if k in raw},
            'effect_records': structured, 'summary_ko': summary,
            'extra_effect_tags': annotation['tags'] if annotation else [],
            'representation_issue_ko': annotation['issue'] if annotation else notes['common_notes'].get(key,
                '효과 대상·명목 확률·단계 변화의 구분 필요.' if structured else '일반 피해 계산·공통 상호작용은 별도이며 기본 속성만으로 정확한 피해를 뜻하지 않는다.'),
            'related_observation_review': requirements,
            'teacher_direct_use_ko': teacher_note,
            'visibility_note_ko': annotation['knowledge'] if annotation else '타입·특성·도구·날씨·대타출동·순서 등 공통 상호작용은 별도이며, 상대 비공개 정보와 미래 결과는 보충하지 않는다.',
            'api_properties': props, 'api_additional_entry_keys': sorted(a['entry']),
            'api_comparison_differences': mismatches,
            'current_recorded_static_fields': recorded,
            'resolved_callback_paths': source['callbacks'],
            'source_declarations': [{k: v for k, v in s.items() if k != 'local_excerpt'} for s in source['sources']],
            'verification': '정적 엔진 정의·상속/콜백과 API 자료 대조. 실행 중 특수 효과 검증 아님.',
        })
    classes = Counter(m['review_class'] for m in moves)
    split_ids = {s: {o['move_id'] for o in engine['occurrences'] if o['split'] == s} for s in SPLITS}
    counts = {'teams': len(engine['teams']), 'pokemon_sets': 96, 'move_slots': len(engine['occurrences']),
              'base_moves_collapsing_hidden_power': len(ids) - 3, 'typed_move_entries': len(ids),
              'classes': dict(classes), 'unique_per_split': {s: len(v) for s, v in split_ids.items()},
              'dev_not_in_train': sorted(split_ids['dev'] - split_ids['train']),
              'test_not_in_train': sorted(split_ids['test'] - split_ids['train']),
              'not_in_train_union': sorted((split_ids['dev'] | split_ids['test']) - split_ids['train'])}
    # Semantic guardrails from independent pinned engine definitions and set-derived HP values.
    by_id = {m['id']: m for m in moves}
    checks = {
        'all_16_source_hashes_match_catalog': all(digest(t['team_file']) == t['sha256'] for t in engine['teams']),
        'all_83_have_source_and_review_class': all(m['source_declarations'] and m['review_class'] for m in moves),
        'all_83_times_14_core_api_fields_agree': not differences,
        'four_hidden_power_types_preserved': len([i for i in ids if i.startswith('hiddenpower')]) == 4,
        'all_selected_hidden_power_powers_70': all(o['hidden_power']['power'] == 70 for o in engine['occurrences'] if 'hidden_power' in o),
        'rapid_spin_gen4_20_no_speed_boost': by_id['rapidspin']['gen4_static']['basePower'] == 20 and not by_id['rapidspin']['api_properties']['self_boost'],
        'extreme_speed_gen4_priority_1': by_id['extremespeed']['gen4_static']['priority'] == 1,
        'variable_and_fixed_damage_not_classed_basic': all(by_id[k]['review_class'] == 'special' for k in ['grassknot', 'gyroball', 'seismictoss']),
        'no_gen4_modify_weight_entries': not any(engine['gen4_weight_modifier_entries'].values()),
    }
    # Callback text stays in ignored work/. Curated data contains facts, identifiers and references only.
    provenance = {k: v for k, v in engine.items() if k not in {'moves', 'occurrences', 'teams'}}
    result = {'schema_version': 1, 'date': PREFIX, 'status': '정적 검토 완료·입력 명세 미확정',
              'counts': counts, 'checks': checks, 'api_comparison': {'fields': compared, 'differences': differences,
                'critical_stage_note': 'API 기본 crit_ratio=0은 엔진 기본 단계 1과 의미 대응시켜 비교했다. 높은 단계는 그대로 비교.'},
              'provenance': provenance,
              'api_environment': {k: v for k, v in api.items() if k != 'moves'},
              'notes_sha256': digest('scripts/move-review-notes.json'),
              'report_script_sha256': digest('scripts/summarize_move_review.py'),
              'teams': engine['teams'], 'occurrences': engine['occurrences'], 'moves': moves,
              'limitations': ['실제 대전·모방학습·강화학습·성능/빈도/지연 측정 없음',
                  '효과 분류는 표현 논의용이며 학습 난도·지원 완료·효과의 전역 완전성을 의미하지 않음',
                  '명목 확률과 엔진 기본 속성은 현재 상태에서의 성공 확률·실제 피해·지속 잔여 시간과 다름',
                  '도구/특성/상태/날씨/방어 효과 등 공통 상호작용과 규칙 제한은 모든 기술에 관련될 수 있음',
                  '공통 속성·추가 관측·특수 처리의 최종 포함 범위는 미채택',
                  '분할별 빈도는 고정 자기 팀의 기술 슬롯 수이며 행동 선택 빈도나 실제 학습 노출량이 아님']}
    OUT.mkdir(exist_ok=True)
    (OUT / f'{PREFIX}-move-review.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    write_csv(f'{PREFIX}-move-occurrences.csv', [{**o, 'hidden_power': o.get('hidden_power')} for o in engine['occurrences']])
    write_csv(f'{PREFIX}-move-catalog.csv', [{
        'id': m['id'], 'name': m['name'], 'class': LABELS[m['review_class']], 'type': m['gen4_static']['type'],
        'category': m['gen4_static']['category'], 'base_power': m['gen4_static']['basePower'],
        'accuracy_raw': text(m['gen4_static']['accuracy']), 'priority': m['gen4_static']['priority'],
        'target': m['gen4_static']['target'], 'base_pp': m['gen4_static']['pp'],
        'slot_count': m['occurrence_count'], **m['split_occurrences'], 'teams': m['teams'],
        'effects': m['effect_records'], 'summary_ko': m['summary_ko'], 'issue_ko': m['representation_issue_ko'],
        'related_observations': m['related_observation_review'], 'visibility_ko': m['visibility_note_ko'],
        'teacher_direct_use_ko': m['teacher_direct_use_ko'],
        'source_urls': [s['url'] for s in m['source_declarations']],
    } for m in moves])
    make_report(result)
    print(text({'counts': counts, 'checks': checks, 'api_differences': differences}))
    if not all(checks.values()):
        raise SystemExit('Review validation failed; inspect outputs')


def make_report(d):
    c, moves = d['counts'], d['moves']
    lines = ['# 16팀 기술 목록·4세대 효과·표현 쟁점 검토', '',
        '검토일: 2026-11-18. 단계 1~3의 정적 자료 검토 결과다. 최종 입력 속성·추가 관측 범위는 미확정이며 실제 대전·모델 학습·선택 빈도·성능·지연 측정을 수행하지 않았다.', '',
        '## 검토 범위와 근거', '',
        f"확정된 16팀, 96개 포켓몬 세트, 384개 기술 슬롯을 원문 해시와 대조했다. 기본 기술은 {c['base_moves_collapsing_hidden_power']}종이며 잠재파워 불꽃·풀·땅·얼음을 구분하면 {c['typed_move_entries']}항목이다. 각 등장 위치는 팀·분할·포켓몬·기술 슬롯으로 추적한다. 잠재파워는 원문을 가져온 뒤 고정 validator가 정규화한 자기 세트의 IV로 재계산했으며 모두 위력 70이었다. 원문 파일은 수정하지 않았다.", '',
        f"기준 엔진은 `gen4ou`, revision `{d['provenance']['revision']}`이다. 실제 Dex 상속은 `{' → '.join(d['provenance']['inheritance_chain'])}`이다. gen4 파일만 읽거나 최신 세대 자료를 그대로 쓰지 않았다. 엔진의 해석된 Move 자료·상속된 콜백·공통 피해/상태 처리를 열람하고 poke-env 0.16.1과 대조했다. 출처 열은 해당 기술의 상속 경로상 선언 위치이며 모든 선언·콜백이 모든 상황에서 실행된다는 뜻은 아니다. 원본/컴파일 파일 해시와 환경은 JSON에 기록했다.", '',
        '팀 명단·배정·순서·세트·규칙·교사·현재 관측 추출기는 변경하지 않았다. 교사가 효과를 활용하는지로 팀을 재선정하지 않았다. 상대 팀 원문이나 서버 내부 비공개 상태는 정책 입력으로 채택하지 않았다.', '',
        '## 데이터 파일', '',
        f'- [통합 JSON](validation/{PREFIX}-move-review.json): 메타데이터·검사·83항목·384위치·API·원출처.',
        f'- [기술별 CSV](validation/{PREFIX}-move-catalog.csv): 기본 속성·효과·쟁점·관련 관측·분할별 슬롯 수.',
        f'- [등장 위치 CSV](validation/{PREFIX}-move-occurrences.csv): 팀·포켓몬·슬롯·기술·잠재파워 계산값. CSV는 Word/Excel 열람을 위해 UTF-8 BOM을 사용한다.', '',
        '공유 데이터에는 전체 팀 원문·도구/성격/EV/IV 세트·엔진 함수 본문을 복제하지 않는다. 기술의 사실 속성과 자체 검토 주석·원출처를 보존한다. 원문 팀의 출처·해시는 각 팀 기록에 연결되어 있다.', '',
        '## 표현 검토용 분류', '',
        '아래 분류는 필요한 표현 종류를 정리한 검토안이다. 모델 학습 난도나 구현 지원 완료를 측정한 결과가 아니다. 주 분류는 항목마다 하나지만 효과 태그는 중복된다.', '',
        table(['분류', '항목 수', '기준'], [
            [LABELS['basic'], c['classes']['basic'], '이 목록에서 별도 핵심 효과 태그 없이 고정 위력·타입·분류 등을 중심으로 검토'],
            [LABELS['common'], c['classes']['common'], '능력치 변화·상태이상·회복·반동·우선도·설치·교체 등 공유 효과 항목 추가'],
            [LABELS['special'], c['classes']['special'], '위력 공식·발동 조건·도구 교환·지속/이력·호출/지연·복합 효과를 따로 검토']]), '',
        '‘기본 속성 중심’도 접촉 특성, 타입 무효, 대타출동, 방어, 상태·날씨 등 공통 규칙에서 자유롭다는 뜻은 아니다. 이 분류는 전체 전투 엔진을 대체하는 효과 명세가 아니다.', '',
        '## 분할별 기술 분포', '',
        table(['분할', '팀 수', '기술 슬롯', '고유 기술 항목'], [[SPLITS[s], sum(t['split'] == s for t in d['teams']), sum(o['split'] == s for o in d['occurrences']), c['unique_per_split'][s]] for s in SPLITS]), '',
        '- 개발 검증에 있으나 학습 팀에 없는 항목: ' + (', '.join(c['dev_not_in_train']) or '없음') + '.',
        '- 최종 평가에 있으나 학습 팀에 없는 항목: ' + (', '.join(c['test_not_in_train']) or '없음') + '.', '',
        '이 비교는 자기 팀 세트의 정적 목록이다. 학습 상대 허용 범위와 수집 조건이 미정이므로 실제 미학습 기술·관측 노출을 확정하지 않는다. 최종 평가 팀의 공개 기술 지식을 표현 범위 조사에 사용한 사실을 명시하고, 해당 팀의 승률·행동 정답으로 표현을 조정하지 않는다. 사전·스키마·새 ID 처리는 성능 평가 전에 고정해야 한다.', '',
        '특히 최종 평가의 Gyro Ball·Rest·Sleep Talk·Reflect 등은 이름뿐 아니라 속도 비례 위력·자기 수면·무작위 기술 호출·장벽 효과라는 의미 차이가 있다. 단순히 새 ID를 수치 속성으로 바꾼다고 해당 효과의 행동 가치까지 학습했다는 뜻은 아니다. 학습 자료에 어떤 효과를 경험하게 할지와 미지원 효과를 어떻게 보고할지는 후속 논의 항목이다.', '',
        '## 반드시 구별할 데이터 의미', '',
        '- `basePower=0`: 변화기뿐 아니라 풀묶기·자이로볼·지구던지기도 포함한다. 공격 효과 없음과 동치가 아니다.',
        '- `accuracy=true`: 통상 명중 수치 계산을 생략한다는 표기다. 방어·타입 무효·실패 조건까지 무시하는 성공 보장이 아니다. API `accuracy=1.0`은 true와 숫자 100을 합치므로 원래 의미를 보존할 필요가 있다.',
        '- `heal=0`: Rest·Wish는 콜백에 회복 효과가 있어 API 기본 heal 값만으로 분류하면 누락된다.',
        '- 부가효과는 대상·확률·종류를 각각 보존한다. Fire Fang/Ice Fang의 두 10% 효과를 하나의 20% 효과로 합치지 않는다. Meteor Mash의 사용자 공격 상승은 대상 방어 하락과 다르다.',
        '- 명목 부가효과 확률·명중률·기본 위력은 현재 상태의 최종 성공률·피해량이 아니다. 특성·도구·타입·효과·DPP OU 제한 등에서 달라지거나 막힐 수 있다.',
        '- 자기 상태/공개 관측, 상대 미공개 값, 아직 결정되지 않은 이번 턴 결과를 구분한다. 상대 교체 선택·정확한 속도·엔진 대기열을 입력하는 안은 채택하지 않는다.', '',
        '## 조건·복합·특수 처리 항목', '',
        table(['기술', '확인한 4세대 효과', '표현 쟁점', '관련 관측 후보·공개 범위'], [[m['name'], m['summary_ko'], m['representation_issue_ko'], ', '.join(m['related_observation_review']) + ' — ' + m['visibility_note_ko']] for m in moves if m['review_class'] == 'special']), '',
        '## 공통 효과로 묶을 수 있는 항목과 남는 관측 쟁점', '',
        table(['효과군', '예', '분리할 의미 / 관련 관측'], [
            ['능력치 변화', 'Swords Dance, Calm Mind, Dragon Dance, Superpower, Draco Meteor, Meteor Mash', '대상·능력치·변화량·발동 확률. 교사의 move.boosts와 API self_boost/secondary는 서로 다른 경로다.'],
            ['상태이상·풀죽음', 'Thunder Wave, Toxic, Will-O-Wisp, Thunderbolt, Iron Head', '상태 종류·확률·대상과 면역. 상태 종류는 교사가 직접 평가하지 않으므로 추가 입력 여부를 논의한다. 풀죽음은 행동 순서와 관련된다.'],
            ['회복·반동·치료', 'Recover, Slack Off, Soft-Boiled, Brave Bird, Refresh, Heal Bell', '회복 비율의 기준·반동의 기준·회복 대상 범위·치료 상태. Heal Bell의 팀 전체 상태는 현재 최소 교사 입력보다 넓다.'],
            ['설치·제거', 'Stealth Rock, Spikes, Toxic Spikes, Brick Break', '설치 대상·최대 겹수·효과 종류·제거 대상. 교사는 설치 존재/자기 side_conditions의 비어 있음을 보며 겹수 가치·장벽 제거 가치를 정밀 평가하지 않는다.'],
            ['우선도·교체', 'Aqua Jet, Bullet Punch, Extreme Speed, Roar, Whirlwind, U-turn', '기술 우선도·사용자 교체·상대 강제교체 구분. U-turn 뒤 교체는 별도 의사결정 요청과 연결되므로 행동 정의와도 대조한다.']]), '',
        '이 표는 관측 범위 재선정을 요구하는 목록이 아니다. 교사 관련 관측이라는 채택 원칙 아래 기존 필드에 대응시킬 것과, 기술 의미를 더 표현하려면 추가 논의가 필요한 정보를 구분하기 위한 자료다. 현재 값을 계산해 제공할지, 조건 범주만 제공할지, 효과를 생략할지는 아직 결정하지 않았다.', '',
        '## 교사와 기술 효과의 관계', '',
        '교사는 설치·제거 ID 분기와 자기 강화 분기를 별도로 가지며, 그 밖에는 기본 위력·타입·분류·명중률·예상 타격 수 등을 공격 점수에 사용한다. 현재 교사의 일반 점수식에는 기본 위력이 곱해지므로 풀묶기·자이로볼·지구던지기의 실제 피해 의미가 반영되지 않는다. 이 사실은 팀을 바꾸는 근거가 아니라 교사 한계와 모방학습 신호를 해석할 자료다. 기술별 직접 사용 경로는 JSON/CSV에 기록했다. 어떤 기술을 실제로 몇 번 선택했는지는 측정하지 않았다.', '',
        '## 현재 Python API와 기록의 차이', '',
        f"83항목의 14개 기본/정적 효과 속성을 의미 대응 후 대조했다. 불일치는 {len(d['api_comparison']['differences'])}건이다. 이는 비교한 필드의 정적 일치이며 엔진 전체나 특수 효과 구현 동등성을 검증한 것이 아니다. API의 기본 crit_ratio=0과 엔진 기본 critRatio=1은 기본 급소 단계라는 의미로 대응했다.", '',
        table(['구분', '확인 결과'], [
            ['현재 move_snapshot 저장', 'ID·타입·분류·기본 위력·명중률·예상 타격 수·PP·boosts·대상. PP는 별도의 현재 요청/추적값이지 정적 최대 PP와 다르다.'],
            ['API 조회 가능, 현 snapshot 미저장', 'priority·heal·recoil·damage·self_boost·secondary·self_switch·force_switch·side_condition·status·volatile_status·crit_ratio·flags 등.'],
            ['API만으로 완전 의미 제공 불가', '가변 위력 공식, Rest/Wish 회복, 도구 교환/제거 조건, Rapid Spin 제거 대상, 지속/호출/연속 사용 규칙 등. 엔진 원출처·별도 의미 표가 필요하다.'],
            ['편의 속성 주의', 'volatile_status는 직접/자기/부가 효과를 요약할 수 있다. 효과 대상과 확률을 보존하려면 원래 구조를 대조한다.']]), '',
        '## 기술별 전체 검토표', '',
        '기술명은 고정 엔진의 영문명을 기준으로 한다. 위력은 정적 basePower이고, 명중 `true`는 수치 100과 구분한다. 잠재파워의 실제 위력은 이 세트들에서 70이다. `학/개/최`는 기술 슬롯의 정적 등장 수이며 행동 선택 수가 아니다. 모든 행의 상세 효과·관측 후보·원출처는 통합 JSON/CSV에 있다.', '',
        table(['기술', '타입·분류', '위력 / 명중 / 우선도', '학/개/최', '주 분류', '효과 요약', '근거'], [[
            m['name'], m['gen4_static']['type'] + '/' + m['gen4_static']['category'],
            f"{m['gen4_static']['basePower']} / {text(m['gen4_static']['accuracy'])} / {m['gen4_static']['priority']}",
            '/'.join(str(m['split_occurrences'][s]) for s in SPLITS), LABELS[m['review_class']], m['summary_ko'],
            ' · '.join(f"[{'base' if s['file'] == 'data/moves.ts' else s['file'].replace('data/mods/', '').replace('/moves.ts', '')}]({s['url']})" for s in m['source_declarations'])] for m in moves]), '',
        '## 검증·해석의 한계와 다음 논의', '',
        '검사 항목: ' + ' / '.join(f"{k}={v}" for k, v in d['checks'].items()) + '.', '',
        '팀 원문 해시·16팀의 8/4/4 배정·384슬롯·출처 연결·4종 잠재파워 보존과 실제 위력·API 14항목 대조를 확인했다. 조건부 효과의 실제 대전 작동 검증은 수행하지 않았다.', '',
        '다음에는 ① 공통 효과 속성의 포함 범위 ② 조건부 기술을 조건 범주로 표현할지 관측 기반 추정치를 만들지 ③ 도구·상태·지속 정보와 연결되는 항목의 지원/단순화/미지원 범위를 논의할 수 있다. 모든 효과를 입력에 넣기로 확정한 자료가 아니다.', '',
        '## 재현과 원출처', '',
        '```powershell', 'node scripts/review-team-moves.cjs',
        'uv run --all-extras --locked --cache-dir work/uv-cache python scripts/review_move_api.py',
        'uv run --all-extras --locked --cache-dir work/uv-cache python scripts/summarize_move_review.py', '```', '',
        '스크립트는 기존 로컬 팀 원문과 복원된 고정 엔진·가상환경을 읽는다. 외부 원문 다운로드·팀 수정·대전·학습·정책 변경을 수행하지 않는다. 함수 본문을 포함한 작업용 추출본은 Git 제외 `work/move-review/`에만 둔다.', '',
        '- [확정 사항](decisions.md): 16팀·현재 분할·관측 원칙.',
        '- [관측 설계](observation-design.md): 교사 의존성과 단계 1~3 검토 계획.',
        '- [고정 엔진 기술 자료](https://github.com/smogon/pokemon-showdown/blob/' + d['provenance']['revision'] + '/data/mods/gen4/moves.ts): 기술별 상속 선언은 전체 표와 JSON의 링크를 따른다.',
        '- [공통 피해 계산](https://github.com/smogon/pokemon-showdown/blob/' + d['provenance']['revision'] + '/sim/battle-actions.ts#L1765): 4세대 Explosion 방어 보정.',
        '- [잠재파워 계산](https://github.com/smogon/pokemon-showdown/blob/' + d['provenance']['revision'] + '/sim/dex.ts#L324): 자기 세트의 실제 타입·위력.',
        '- [4세대 상태/연속 방어 규칙](https://github.com/smogon/pokemon-showdown/blob/' + d['provenance']['revision'] + '/data/mods/gen4/conditions.ts): 수면·마비·stall 등. 공통 lockedmove와 상속된 상태 처리도 함께 검토했다.',
        '- poke-env: 프로젝트 `.venv/Lib/site-packages/poke_env/battle/move.py`와 gen4 자료. 버전·자료 해시는 통합 JSON에 보존한다. [라이선스·외부 코드](../THIRD_PARTY.md).', '']
    (ROOT / 'docs/move-representation-review.md').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    main()
