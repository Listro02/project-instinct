"""Generate the adopted weather/item extension; preserve all prior input artifacts."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def read(p): return json.loads((ROOT/p).read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
def write(p, x): (ROOT/p).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def extend(rows, value, description):
    if value not in [r['value'] for r in rows]: rows.append(dict(id=len(rows),value=value,description=description))

def build():
    contract=read('docs/input-contract-v0.5.json'); schema=read('docs/input-effects-schema-v0.5.json')
    definitions=read('docs/input-effect-definitions-v0.5.json')
    schema.update(schema_version='input-effects-0.6',status='adopted_weather_item_runtime_extension')
    schema['previous_schema']=dict(path='docs/input-effects-schema-v0.5.json',sha256=sha('docs/input-effects-schema-v0.5.json'))
    for name,value,description in [
        ('effect_kind','WEATHER','전투 전체의 날씨 상태/설정'),('target_scope','BATTLE_FIELD','전투 전체 CONTEXT 대상'),
        ('expected_category','TYPE_ROCK','바위 타입'),('expected_category','TYPE_GROUND','땅 타입'),
        ('expected_category','CATEGORY_SPECIAL','특수 기술 분류')]:
        extend(schema['dictionaries'][name],value,description)
    schema['dictionaries']['weather_kind']=[dict(id=0,value='SANDSTORM',description='선정 환경의 모래바람')]
    schema['layouts']['EFFECT'].append(dict(name='weather_kind',type='category',dictionary='weather_kind',description='날씨 종류; 비날씨 효과는 비해당'))
    for prop,values in [('HAS_TYPE',['TYPE_ROCK','TYPE_GROUND','TYPE_STEEL']),('MOVE_CATEGORY',['CATEGORY_SPECIAL'])]:
        for value in values:
            if value not in schema['predicates'][prop]['values']: schema['predicates'][prop]['values'].append(value)
    base_fields=['effect_kind','operation','source_ref','target_ref','target_scope','trigger','timing','lifecycle_phase','condition_ref','argument_refs','nominal_probability']
    schema['mechanisms']['WEATHER']=dict(operations=['SET_PRESENT'],fields=['weather_kind','duration_rule'],allowed_fields=base_fields+['weather_kind','duration_rule'])
    schema['required_fields_by_operation']['WEATHER']={'SET_PRESENT':['weather_kind','duration_rule']}
    schema['effect_target_scopes']['WEATHER']=['BATTLE_FIELD']
    schema['target_namespaces_by_scope']['BATTLE_FIELD']=['CONTEXT']
    schema['effect_target_scopes']['DEFENSE_FOR_DAMAGE_MODIFIER'].append('EVENT_DAMAGE_RECIPIENT')
    schema['mechanisms']['DEFENSE_FOR_DAMAGE_MODIFIER']['allowed_fields'].append('move_category_filter')
    schema['mechanisms']['DEFENSE_FOR_DAMAGE_MODIFIER']['fields'].append('move_category_filter')
    schema['mechanisms']['ITEM_CHANGE']['allowed_fields'] += ['duration_rule','expiry_phase']
    schema['mechanisms']['ITEM_CHANGE']['fields'] += ['duration_rule','expiry_phase']
    schema['weather_contract']=dict(scope=['NONE','SANDSTORM'],none='CURRENT_EFFECT WEATHER present KNOWN(0), no parameters',
        permanent='public Sand Stream in generation4: UNTIL_REMOVED; no numeric expiry',
        source='public weather origin; no private roster completion',recipient='turn-end active recipients only',
        unsupported='fail input generation; never collapse another weather into NONE')
    schema['current_effect_timing']='Only public turn ages and derived expiry bounds. Action counters are not turn counts.'
    schema['extension_scope'].update(environment_entries=2,selected_reaction_entries=22,weather_scope=['NONE','SANDSTORM'])
    write('docs/input-effects-schema-v0.6.json',schema)
    contract.update(schema_version='input-contract-0.6',date='2026-11-25',status='adopted_weather_item_runtime_extension')
    contract['previous_contract']=dict(path='docs/input-contract-v0.5.json',sha256=sha('docs/input-contract-v0.5.json'))
    contract['dictionaries'].update(copy.deepcopy(schema['dictionaries']))
    contract['record_layouts']=copy.deepcopy(schema['layouts'])
    contract['field_groups']['effect_payload'].append('weather_kind')
    contract['accepted']['item_present']=dict(record='ENTITY',type='boolean',known_present=1,known_absent=0,unknown='zero placeholder/UNKNOWN/reason10',no_item_is_not_applicable=False)
    contract['freeze'].update(complete_runtime_contract=True,encoder_implemented=True)
    contract['weather_contract']=schema['weather_contract']
    contract['extension_scope']=copy.deepcopy(schema['extension_scope'])
    write('docs/input-contract-v0.6.json',contract)

    def e(key,kind,operation,**fields):
        return dict(kind='EFFECT',key=key,owner='CURRENT_EFFECT:0',fields=dict(effect_kind=kind,operation=operation,source_ref='CONTEXT:0',
                    target_ref=None,target_scope='EVENT_DAMAGE_RECIPIENT',trigger='TURN_END',timing='TURN_END',lifecycle_phase='ACTIVE',**fields))
    def c(key,role,prop,value,comparator='EQ'):
        return dict(kind='CONDITION',key=key,owner='CURRENT_EFFECT:0',fields=dict(condition_kind='ATOM',subject_role=role,property=prop,
                    comparator=comparator,**({'expected_category':value} if isinstance(value,str) else {'expected_numeric':value})))
    weather=[e('EFFECT:0','WEATHER','SET_PRESENT',weather_kind='SANDSTORM',duration_rule='UNTIL_REMOVED'),
        e('EFFECT:1','HP','DAMAGE',hp_effect_kind='RESIDUAL_DAMAGE',basis_ref='EFFECT_RECIPIENT',basis_measure='MAX_HP',ratio_rule='FIXED_RATIO',ratio=1/16,
          nominal_hp_amount={'unknown':'unresolved_execution_branch'},hp_damage_route='STANDARD_DAMAGE',condition_ref='CONDITION:3'),
        e('EFFECT:2','DEFENSE_FOR_DAMAGE_MODIFIER','MULTIPLY',numeric_value=1.5,move_category_filter='SPECIAL',condition_ref='CONDITION:6')]
    weather[0]['fields'].update(target_ref='CONTEXT:0',target_scope='BATTLE_FIELD',trigger='STATE_START',timing='AT_EVENT')
    weather[2]['fields'].update(trigger='DAMAGE_CALCULATION',timing='AT_EVENT')
    for i,typ in enumerate(['TYPE_ROCK','TYPE_GROUND','TYPE_STEEL']): weather.append(c(f'CONDITION:{i}','EVENT_RECIPIENT','HAS_TYPE',typ,'NOT_HAS'))
    weather += [dict(kind='CONDITION',key='CONDITION:3',owner='CURRENT_EFFECT:0',fields=dict(condition_kind='ALL_OF',argument_refs='SET:0')),
                c('CONDITION:4','EVENT_RECIPIENT','HAS_TYPE','TYPE_ROCK','HAS'),c('CONDITION:5','EVENT_MOVE','MOVE_CATEGORY','CATEGORY_SPECIAL'),
                dict(kind='CONDITION',key='CONDITION:6',owner='CURRENT_EFFECT:0',fields=dict(condition_kind='ALL_OF',argument_refs='SET:1'))]
    for i in [1,2]: weather.append(dict(kind='RELATION',key=f'RELATION:{len([n for n in weather if n["kind"]=="RELATION"])}',owner='CURRENT_EFFECT:0',fields=dict(relation_kind='RULE_OF',source_ref=f'EFFECT:{i}',target_ref='EFFECT:0')))
    for group,indices in [(0,[0,1,2]),(1,[4,5])]:
        for i in indices:
            weather.append(dict(kind='RELATION',key=f'RELATION:{sum(n["kind"]=="RELATION" for n in weather)}',owner='CURRENT_EFFECT:0',
                fields=dict(relation_kind='AND_MEMBER',source_ref=f'CONDITION:{i}',target_ref=f'SET:{group}')))
    ability=[dict(kind='EFFECT',key='EFFECT:0',owner='ENTITY:0',fields=dict(effect_kind='WEATHER',operation='SET_PRESENT',source_ref='ENTITY:0',
                 target_ref='CONTEXT:0',target_scope='BATTLE_FIELD',trigger='ENTRY',timing='ON_ENTRY',lifecycle_phase='ACTIVE',weather_kind='SANDSTORM',duration_rule='UNTIL_REMOVED'))]
    blocked=[dict(kind='EFFECT',key='EFFECT:0',owner='CURRENT_EFFECT:0',fields=dict(effect_kind='ITEM_CHANGE',operation='BLOCK_ACQUISITION',source_ref='ENTITY:0',
                 target_ref='ENTITY:0',target_scope='USER',trigger='TRY_APPLY',timing='AT_EVENT',lifecycle_phase='ACTIVE',duration_rule='UNTIL_REMOVED'))]
    def fragment(name,nodes,sets=0):
        namespace={r['value']:r['id'] for r in contract['dictionaries']['reference_namespace']}
        local={n['key'] for n in nodes}|{f'SET:{i}' for i in range(sets)}
        used={n['owner'] for n in nodes}
        for n in nodes:
            for f in schema['layouts'][n['kind']]:
                value=n['fields'].get(f['name'])
                if f['type']=='reference' and value: used.add(value)
        external=[]
        for key in sorted(used-local):
            ns,index=key.split(':');external.append(dict(namespace=namespace[ns],id=int(index)))
        return dict(audit_id=name,fragment_only=True,logical_for_audit=nodes,sets=[dict(namespace=namespace['SET'],id=i) for i in range(sets)],
                    bindings_for_audit=[],omissions_for_audit=[],coverage=[],required_external_refs=external,
                    source_for_audit=dict(revision=schema['revision'],basis='pinned gen4 weather/Sand Stream and Knock Off public rules'))
    definitions['environment']=[fragment('weather:sandstorm',weather,2),fragment('current:item_acquisition_blocked',blocked)]
    definitions['reactions'].append(fragment('ability:sandstream',ability))
    dictionaries={k:{r['value']:r['id'] for r in rows} for k,rows in contract['dictionaries'].items()}
    def ref(raw):
        if raw=='THIS_MOVE': raw='MOVE:0'
        ns,index=raw.split(':'); return dict(namespace=dictionaries['reference_namespace'][ns],id=int(index))
    for frag in definitions['moves']+definitions['generated_moves']+definitions['reactions']+definitions['environment']+definitions.get('composite_examples',[]):
        frag['records']=[]
        for node in frag['logical_for_audit']:
            values=[];states=[];reasons=[]
            for f in schema['layouts'][node['kind']]:
                raw=node['fields'].get(f['name']); zero=[0]*len(f['columns']) if f['type']=='vector' else 0
                value,state,why=zero,2,[0,0]
                if isinstance(raw,dict) and 'unknown' in raw:
                    state=1;why=[int(raw['unknown']=='missing_required_observation'),int(raw['unknown']=='unresolved_execution_branch')]
                elif raw is not None:
                    state=0
                    if f['type']=='category': value=dictionaries[f['dictionary']][raw]
                    elif f['type']=='reference': value=ref(raw)
                    else:
                        divisor=f['divisor']
                        if divisor=='by_effect_kind': divisor=40 if node['fields']['effect_kind']=='PP_COST' else 1
                        if divisor=='by_property': divisor=3 if node['fields']['property']=='LAYERS' else 5 if node['fields']['property']=='STATE_COUNTER' else 1
                        value=[v/divisor for v in raw] if isinstance(raw,list) else raw/divisor
                values.append(value);states.append(state);reasons.append(why)
            frag['records'].append(dict(record_kind=dictionaries['record_kind'][node['kind']],self_ref=ref(node['key']),owner_ref=ref(node['owner']),values=values,states=states,reasons=reasons))
    definitions.update(schema_version='input-effects-0.6',schema_sha256=sha('docs/input-effects-schema-v0.6.json'))
    definitions['extension_scope']=copy.deepcopy(schema['extension_scope'])
    write('docs/input-effect-definitions-v0.6.json',definitions)

    vector=read('docs/record-vectorization-v1.1.json')
    vector.update(version='record-vectorization-1.2',date='2026-11-25',status='ADOPTED_RUNTIME_EXTENSION')
    vector['adoption']=dict(date='2026-11-25',previous_version='docs/record-vectorization-v1.1.json',
        previous_sha256=sha('docs/record-vectorization-v1.1.json'),authority='사용자 채택 날씨와 item_present; 공통 폭/encoder/위치 설정 유지',
        generator_command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/build_input_v2.py')
    vector['scope_notes']=[n for n in vector['scope_notes'] if 'pending' not in n.lower() and 'No live observation' not in n]
    vector['scope_notes'].append('Input v2 binds public weather, item presence and selected current effects. Architecture settings remain in encoder-config-v1.1.json; learning remains P4/P5.')
    vector['total_model_parameters']='Measured separately in docs/validation/2026-11-25-input-v2-model-check.json; not a vectorization hyperparameter.'
    vector['source_files']={p:sha(p) for p in ['docs/input-contract-v0.6.json','docs/input-effects-schema-v0.6.json']}
    vector['records']['ENTITY']['fields'].append(dict(name='item_present',type='boolean',divisor=1))
    for kind in ['EFFECT','CONDITION','RELATION']:
        vector['records'][kind]['fields']=vector['records'][kind]['fields'][:2]+copy.deepcopy(schema['layouts'][kind])
    for kind,record in vector['records'].items():
        offset=0
        for f in record['fields']:
            if kind=='MOVE' and f['name']=='current_nominal_power_upper': f['divisor']=250
            width=(32 if f['type'] in ['category','reference'] else len(f['columns']) if f['type']=='vector' else 1)+6
            f.update(start=offset,end_exclusive=offset+width,width=width); offset+=width
        record.update(content_width=offset,logical_body_fields=len(record['fields'])-2,projection_weights=128*offset)
    vector['all_projection_weights']=sum(r['projection_weights'] for r in vector['records'].values())
    write('docs/record-vectorization-v1.2.json',vector)
    encoder=read('docs/encoder-config-v1.json');encoder.update(version='encoder-1.1',input_vectorization='docs/record-vectorization-v1.2.json')
    encoder['status']='ADOPTED_ARCHITECTURE_UNCHANGED_INPUT_BINDING_V1_2'
    encoder['pending']=['P4/P5 learning, resume and resource integration','XPU full-model verification']
    write('docs/encoder-config-v1.1.json',encoder)
    runtime=read('config/research/input-runtime-v1.json')
    runtime.update(version='input-runtime-2',date='2026-11-25',scope='adopted weather/item and public evidence repairs',vectorization_errata=[],deferred=[])
    runtime['paths']=dict(contract='docs/input-contract-v0.6.json',effects='docs/input-effects-schema-v0.6.json',definitions='docs/input-effect-definitions-v0.6.json',
                          vectorization='docs/record-vectorization-v1.2.json',encoder='docs/encoder-config-v1.1.json')
    # Same conservative host formula as v1, plus one global weather state/definition.
    runtime['reference_capacities']['CURRENT_EFFECT']+=1
    all_fragments=definitions['moves']+definitions['generated_moves']+definitions['reactions']+definitions['environment']
    hosts=runtime['reference_capacities']['MOVE']+12*2+runtime['reference_capacities']['CURRENT_EFFECT']
    for kind in ['EFFECT','CONDITION','RELATION']:
        runtime['reference_capacities'][kind]=hosts*max(sum(n['kind']==kind for n in f['logical_for_audit']) for f in all_fragments)
    # Known per-move expansions of the selected probability/PP modifiers.
    expanded=runtime['reference_capacities']['MOVE']*12
    for kind in ['EFFECT','CONDITION','RELATION']: runtime['reference_capacities'][kind]+=expanded
    runtime['reference_capacities']['SET']=hosts*max(len(f['sets']) for f in all_fragments)
    runtime['max_records']=sum(runtime['reference_capacities'][k] for k in ['CONTEXT','ENTITY','CURRENT_EFFECT','ACTION','MOVE','EFFECT','CONDITION','RELATION'])
    runtime['capacity_basis'].update(current_effects=runtime['reference_capacities']['CURRENT_EFFECT'],fragments_max=hosts,
        modifier_expansion_bound=expanded,rule='Per-fragment maximum times host bound, plus MOVE x12 known modifier expansions; no truncation or modulo reuse')
    runtime['source_sha256']={p:sha(p) for p in list(runtime['paths'].values())+['scripts/build_input_v2.py']}
    runtime['effect_exclusions']={'flashfire':'D2: activated Fire boost omitted','stall':'D4: exact repeated-protect odds omitted',
        'trapped':'choice constraints already in request','trapper':'choice constraints already in request','recharge':'engine bookkeeping; no selected owned recharge move'}
    runtime['field_exclusions']={'gravity':'outside selected team generators','trick_room':'outside selected team generators','trickroom':'outside selected team generators'}
    write('config/research/input-runtime-v2.json',runtime)
    method=read('config/research/method-v1.json');method['version']='research-method-2'
    method['input'].update(contract='input-contract-0.6',effects='input-effects-0.6',vectorization='record-vectorization-1.2',encoder='encoder-1.1',
                           field_encoding_authority='docs/record-vectorization-v1.2.json',
                           runtime_reference_capacities='config/research/input-runtime-v2.json: reference_capacities',
                           runtime_record_length_budget='config/research/input-runtime-v2.json: max_records (semantic bound, not a RAM guarantee)')
    write('config/research/method-v2.json',method)
    profile=read('config/research/run-v1.json');profile['version']='research-run-2'
    changed=dict(method='config/research/method-v2.json',input='docs/input-contract-v0.6.json',effect_schema='docs/input-effects-schema-v0.6.json',
                 effects='docs/input-effect-definitions-v0.6.json',vectorization='docs/record-vectorization-v1.2.json',encoder='docs/encoder-config-v1.1.json',runtime='config/research/input-runtime-v2.json')
    for key,p in changed.items():
        obj=read(p); version_key=profile['components'][key]['version_key']
        profile['components'][key].update(path=p,sha256=sha(p),version=obj[version_key])
    profile['pending']=['P4 BC/PPO/evaluation/checkpoint and budget enforcement','P5 small integrated learning/resource measurements',
                        'V final evaluation schedule; no final-team jobs generated','XPU full model remains unverified']
    write('config/research/run-v2.json',profile)
    return runtime

if __name__=='__main__':
    result=build();print(json.dumps(dict(version=result['version'],max_records=result['max_records'])))
