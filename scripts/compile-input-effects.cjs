// Compile finite dictionaries, fixed layouts and static rule fragments. No live battle input is encoded.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),cp=require('child_process');
const root=path.resolve(__dirname,'..');
const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
const sha=p=>crypto.createHash('sha256').update(fs.readFileSync(path.join(root,p))).digest('hex');
const C=require('./input-effect-catalog.cjs');
const {buildMove,bindCallbackCoverage}=require('./input-effect-recipes.cjs');
const {buildReaction}=require('./input-reaction-recipes.cjs');
const base=read('docs/input-contract-v0.3.json'),raw=read('docs/validation/2026-11-18-move-review.json');
const prior=read('docs/validation/2026-11-20-input-integration-review.json'),engine=read('work/move-review/engine.json');
const config=read('config/showdown.json'),server=path.resolve(root,config.directory);
const {Dex}=require(path.join(server,'dist/sim/dex.js')),{Teams}=require(path.join(server,'dist/sim/teams.js'));
const dex=Dex.forFormat(config.format);
const git=args=>cp.execFileSync('git',['-c',`safe.directory=${server.replaceAll('\\','/')}`,...args],{cwd:server,encoding:'utf8'}).trim();
const dictionaries=Object.fromEntries(Object.entries(C.names).map(([k,v])=>[k,[...v].sort().map((value,id)=>({id,value}))]));
for(const name of ['category','move_type','accuracy_mode'])dictionaries[name]=base.dictionaries[name];
dictionaries.selected_flag=base.accepted.move_flags.map((value,id)=>({id,value}));
const refNamespaces=['CONTEXT','ENTITY','CURRENT_EFFECT','ACTION','MOVE','EFFECT','CONDITION','RELATION','SIDE','BATTLE_SLOT','SET'];
dictionaries.reference_namespace=refNamespaces.map((value,id)=>({id,value}));
const propertyDescriptions={
 GROUNDED:'사건 진입 개체의 접지 여부',LAYERS:'연결한 진영 효과의 겹수',HAS_TYPE:'주체가 해당 타입을 가지는지',MOVE_CATEGORY:'사건 기술의 분류',MOVE_TYPE:'사건 기술의 타입',MOVE_FLAG:'선정한 기술 속성의 존재',STATUS_IS:'주요 상태 종류',VOLATILE_PRESENT:'지정한 일시 상태의 존재',RELATED_STATE_PRESENT:'참조한 정의에 해당하는 현재 상태의 존재',CRITICAL_HIT:'해당 피해 사건의 급소 여부',SCREEN_BYPASSED:'해당 사건에서 장벽을 우회하는 경로',HOLDER_ALIVE:'효과 보유자의 생존',SWITCH_AVAILABLE:'해당 주체의 교체 가능 경로',ATTACK_PATH_SUCCEEDED:'공격 후 효과를 처리하는 경로에 도달했는지; 양수 HP 피해와 다름',ACTUAL_DAMAGE_POSITIVE:'사건의 실제 피해가 양수인지',HP_COST_PAYABLE:'해당 비용 규칙의 지불 조건; 실제 실행 전 공개 HP와 규칙에 의해 결정',HP_FULL:'주체 HP가 최대치인지',GRAVITY_ACTIVE:'중력의 현재/사건 시점 활성',ABILITY_GROUND_IMMUNITY:'전자부유 부여를 거절하는 부유 특성의 면역 경로; 숨은 보유 사실은 제공하지 않음',SCREEN_DURATION_EXTENDED:'장벽 지속 연장의 도구 조건; 현재 적용 여부와 규칙 자체를 구별',DURATION_EXPIRED:'상태의 만료 사건',HISTORY_DEPENDENT_SUCCESS:'연속 사용 등 이력 의존 통과 경로; 정확 확률/평가값은 입력하지 않음',ACTION_REMAINS:'방어 기술의 준비 단계에서 해당 턴 남은 행동이 있는지',ITEM_TRANSFER_ALLOWED:'고정 엔진이 정한 도구 이동 허용 경로; 전체 예외를 새로 열거하지 않음',ITEM_PRESENT:'해당 보유자의 도구 존재',CALL_POOL_NONEMPTY:'현재 자기 기술로 계산한 합법 호출 집합이 비어 있지 않음',EXTERNAL_SOURCE:'주체가 아닌 외부 출처의 사건',NEGATIVE_STAT_CHANGE:'사건에 음수 단계 변화가 포함됨',MAJOR_STATUS_PRESENT:'기절을 제외한 주요 상태 존재',INDIRECT_DAMAGE:'Move 직접 피해가 아닌 피해 원인',SOURCE_IS_TOXIC_SPIKES:'상태 부여 원인이 독압정인지',DRAIN_OR_SEED_HEAL:'흡수/씨뿌리기 회복 경로',PRESSURE_TARGET_PATH:'압박 대상/실제 PP 지불 기술을 정한 엔진 경로',SECONDARY_CHANCE_PRESENT:'관련 기술에 보정할 부가효과 명목 확률이 존재',POST_MOVE_RECOIL_ELIGIBLE:'선정한 생명의구슬의 대타/피해 처리 경로에서 부착되는 반동 표지; 실제 표지 값은 제공하지 않음',STATE_COUNTER:'정의한 상태의 내부 카운터 비교 요구 값; 숨은 현재 카운터는 입력하지 않음',CHOICE_ITEM_ACTIVE:'해당 사건에서 구속을 유지하는 선택 도구 조건',SWITCHING:'해당 사건에서 상대가 교체하는 경로; 미래 선택 사실은 제공하지 않음',
};
const dictionaryMeanings={
 effect_kind:{STAT_STAGE:'능력치 단계 변화/초기화/변화 차단',HP:'HP 회복·피해·반동·비용·기절',STATUS:'주요/일시 상태의 부여·치료·교체·제거',SIDE_EFFECT:'진영 또는 슬롯 상태의 설치·겹수 추가·제거',BLOCK:'조건에 해당하는 기술/효과 경로 차단',DAMAGE_RECEIVER:'피해 수용체를 관련 대타 상태로 전환',ACTION_RESTRICTION:'선택/실행/교체 제한',TYPE_IMMUNITY:'특정 타입 면역',TYPE_CHANGE:'특정 타입 제거 등 일시적 타입 변화',MOVE_LOCK:'연결된 기술 선택 구속',ITEM_CHANGE:'도구 교환·제거·획득 차단·소모',MOVE_CALL:'자기 호출 가능 집합에서 기술 호출',SWITCH:'교체 요청 또는 교체 전 가로채기',EFFECT_CONTROL:'효과 부여 거절 또는 관련 현재 상태 해제',SECONDARY_PROBABILITY_MODIFIER:'연결한 부가효과의 명목 확률 배율',DAMAGE_MODIFIER:'선정 피해 경로의 배율',DEFENSE_FOR_DAMAGE_MODIFIER:'연결한 기술의 피해 계산용 방어 배율',PP_COST:'해당 사용의 PP 비용 기준/증가분',DURATION_RULE:'기본 지속 규칙의 조건부 대안'},
 operation:{ADD_STAGES:'단계 증감',RESET_STAGES:'선정 단계 초기화',HEAL:'회복',DAMAGE:'HP 손실',RECOIL:'실제 피해 기반 반동',HP_COST:'사용자 HP 비용',FAINT:'HP 비용과 구별되는 사용자 기절',APPLY:'상태 부여',CURE:'주요 상태 치료',REPLACE:'기존 상태/효과 경로 교체',ADD_LAYER:'겹수 증가',SET_PRESENT:'진영/슬롯 효과 생성',REMOVE:'선정 상태/도구/타입 제거',BLOCK:'관련 경로 차단',REDIRECT_DAMAGE:'피해 수용체 전환',DISABLE_SELECTION:'기술 선택 제한',PREVENT_EXECUTION:'이미 선택된 기술의 실행 방지',PREVENT_SWITCH:'교체 제한',GRANT:'면역 부여',SWAP:'두 대상의 도구 슬롯 교환',BLOCK_ACQUISITION:'이후 도구 획득 차단',CONSUME:'도구 소모',CALL:'기술 호출',SWITCH:'교체 요청',INTERCEPT:'교체 이탈 전 처리',REJECT_APPLICATION:'이번 효과 부여 시도 거절; 기존 상태 삭제 아님',REMOVE_EFFECT:'관련 현재 상태 해제',MULTIPLY:'배율 곱하기',SET:'PP 비용/지속 규칙의 기준 설정; 현재 PP 대입 아님',ADD:'PP 사용 비용 증가',LOCK:'연결된 기술 선택 유지'},
 target_scope:{USER:'사용자 개체',OPPONENT:'현재 상대 개체',OWN_SIDE:'자기 진영',OPPONENT_SIDE:'상대 진영',OWN_TEAM:'자기 팀 전체',ALL_ACTIVE:'출전 개체의 집합',OWN_SLOT:'자기 전투 슬롯의 현재/해소 시점 수혜자',RELATED_EFFECT:'참조한 효과 정의/명목 속성',RELATED_STATE:'참조 정의에 대응하는 현재 상태',RELATED_MOVE:'연결된 구체 기술 인스턴스',EVENT_ENTRANT:'진입 사건의 아직 특정하지 않은 개체',EVENT_ATTACKER:'피격 사건의 공격자 역할',EVENT_DAMAGE_RECIPIENT:'해당 피해 사건의 수혜/피격 역할',EVENT_HEAL_RECIPIENT:'해당 회복 사건의 수혜 역할',EVENT_PP_PAYER_MOVE:'해당 사건에서 PP를 지불하는 기술 역할',EVENT_SECONDARY_EFFECT:'관련 기술의 개별 부가효과 역할',EVENT_INCOMING_EFFECT:'유입 효과 역할',EVENT_INCOMING_MOVE:'유입 기술 역할'},
 trigger:{MOVE_USE:'기술 사용 처리',PRIMARY:'주효과 경로',ATTACK_SELF_EFFECT:'공격의 자기 효과 경로',ATTACK_SECONDARY:'공격의 부가효과 경로',TRY_HIT:'타격 시도 처리',AFTER_HIT:'타격 후 처리',AFTER_HIT_OR_SUB_DAMAGE:'타격 후 또는 대타 피해 후의 후속 처리; 원소스의 경로별 생존 조건은 표현 경계에 기록',ENTRY:'진입 사건',TURN_END:'턴 종료 처리',DAMAGE_MODIFICATION:'피해 수정',DAMAGE_CALCULATION:'피해 계산',MOVE_MODIFICATION:'기술 속성 수정',BASE_PP_CONSUMPTION:'엔진이 기본 PP를 차감하는 경로에 도달했을 때',ADDITIONAL_PP_CONSUMPTION:'엔진이 추가 PP 비용을 처리할 때',TRY_APPLY:'효과 부여 시도',STATE_START:'상태 시작',STATE_END:'상태 종료',HOLDER_SWITCH_OUT:'관련 상태 보유자 교체 이탈',FIELD_EFFECT_START:'필드 효과 시작',DURATION_EXPIRY:'지속 규칙 만료',MOVE_SELECTION:'행동 선택 제약 구성',BEFORE_MOVE_EXECUTION:'이미 고른 기술 실행 전',IMMUNITY_CHECK:'면역 판정 경로',TRY_STAT_CHANGE:'단계 변화 시도',DAMAGING_CONTACT:'피해를 수반한 접촉 사건',TRY_HEAL:'회복 시도',AFTER_STATUS:'상태 부여/갱신 후 도구 반응',ITEM_CONSUMPTION:'도구 소모 성공',AFTER_MOVE:'기술 처리 후'},
 timing:{ON_EXECUTION:'실행 시',BEFORE_DAMAGE:'피해 처리 전',BEFORE_SWITCH:'교체 이탈 전',AFTER_DAMAGE_PATH:'타격/피해 경로 이후; 반드시 양수 HP 피해를 뜻하지 않음',AFTER_MOVE:'기술 처리 후',TURN_END:'턴 종료 단계',ON_ENTRY:'진입 시',AT_EVENT:'지정 사건의 처리 단계',AFTER_PREDECESSOR:'관계로 지정한 선행 효과 이후',NEXT_TURN_END:'다음 턴 종료'},
 lifecycle_phase:{APPLICATION:'새 효과의 부여 시도',ACTIVE:'부여된 상태/확인된 반응 규칙의 활성 단계'},
 selection_rule:{USER_POLICY:'사용자 정책이 후속 교체 대상 선택',ENGINE_RANDOM:'엔진이 교체 대상 선택',UNIFORM_ELIGIBLE_OWN_MOVES:'적격 자기 기술 집합에서 균등 호출',KEEP_LINKED_MOVE:'연결 기술 선택 구속'},
 basis_ref:{USER:'사용자의 기준량',OPPONENT:'상대의 기준량',EFFECT_RECIPIENT:'실제 효과 수혜자의 기준량; Wish는 해소 시점 슬롯 수혜자',EVENT_ENTRANT:'진입 사건 개체의 기준량',EVENT_HEAL_RECIPIENT:'회복 사건 수혜자의 기준량',THIS_MOVE_DAMAGE_EVENT:'해당 기술의 실제 피해량',LINKED_DAMAGE_EVENT:'관계로 연결한 피해 효과의 실제량',REQUESTED_HEAL_AMOUNT:'회복 요청량'},
 basis_measure:{MAX_HP:'기준 대상의 최대 HP; 실제 소스 baseMaxhp 경로는 감사 자료에 보존',ACTUAL_DAMAGE_HP:'실제 피해 HP량',REQUESTED_HP:'요청된 HP량'},
 ratio_rule:{FIXED_RATIO:'지정 기준량에 고정 비율 적용',TYPE_SCALED_RATIO:'기본 HP 비율에 type_filter의 공개 타입 상성 배율 결합'},
 condition_kind:{ATOM:'주체·속성·비교·요구 값의 원자 조건',ALL_OF:'AND_MEMBER로 연결한 모든 조건',ANY_OF:'OR_MEMBER로 연결한 하나 이상의 조건'},
 comparator:{EQ:'같음',NE:'다름',GT:'초과',GE:'이상',LT:'미만',LE:'이하',HAS:'타입/속성/상태 집합에 포함',NOT_HAS:'타입/속성/상태 집합에 포함되지 않음'},
 duration_rule:{TURN_LIMIT:'턴 단위 명목 지속 길이',INTERNAL_COUNTER_RANGE:'정의에 기재한 내부 카운터 범위; 남은 선택 기회 수가 아님',UNTIL_REMOVED:'별도 제거 사건까지; 고정 턴 수 없음',CURRENT_TURN_END:'효과를 사용하는 현재 턴 종료',NEXT_TURN_END:'다음 턴 종료 예약'},
 status_scope:{MAJOR:'주요 상태',VOLATILE:'개체의 일시 상태'},
 selected_flag:{protect_blockable:'방어 차단 대상 속성',bypasses_substitute:'대타 우회 속성',makes_contact:'접촉 속성'},
};
for(const [name,entries]of Object.entries(dictionaries))for(const e of entries)e.description=dictionaryMeanings[name]?.[e.value]||(name==='predicate_property'?propertyDescriptions[e.value]:name==='relation_kind'?C.relationRules[e.value].meaning:`${name}에서 구별하는 ${e.value} 범주`);
dictionaries.trigger.find(x=>x.value==='AFTER_SUBSTITUTE_DAMAGE').description='대타 피해 후 처리; Rapid Spin의 사용자 생존 조건과 별도 연결';
dictionaries.effect_kind.find(x=>x.value==='MOVE_ATTRIBUTE').description='조건부 기술 속성 변경; 현재 범위는 명중 판정 방식 SET';
const schema={schema_version:'input-effects-0.4',status:'closed_selected_effect_condition_relation_dictionaries_and_logical_layouts; not_live_encoder',
 base_contract:{path:'docs/input-contract-v0.3.json',sha256:sha('docs/input-contract-v0.3.json')},format:config.format,revision:config.revision,
 scope:'Only selected meanings from tasks 1-6 and adopted choices 1-4; no extra game mechanics inferred from arbitrary callbacks.',
 dictionaries,record_envelope:['record_kind','self_ref','owner_ref','values','states','reasons'],layouts:C.layouts,
 field_state_ids:base.dictionaries.value_state,unknown_reason_order:base.accepted.unknown_reasons,
 mechanisms:C.mechanisms,predicates:Object.fromEntries(Object.entries(C.properties).map(([k,v])=>[k,{...v,description:propertyDescriptions[k]}])),relations:C.relationRules,
 reference_fields:{condition_ref:['CONDITION'],argument_refs:['SET'],
  subject_ref:['CONTEXT','ENTITY','CURRENT_EFFECT','MOVE','EFFECT','SIDE','BATTLE_SLOT'],
  source_ref:refNamespaces,target_ref:refNamespaces},
 role_bound_scopes:C.names.target_scope.filter(x=>x.startsWith('EVENT_')),
 target_namespaces_by_scope:{USER:['ENTITY'],OPPONENT:['ENTITY'],OWN_SIDE:['SIDE'],OPPONENT_SIDE:['SIDE'],OWN_TEAM:['SIDE'],ALL_ACTIVE:['SET'],OWN_SLOT:['BATTLE_SLOT'],RELATED_EFFECT:['EFFECT'],RELATED_STATE:['EFFECT','CURRENT_EFFECT'],RELATED_MOVE:['MOVE']},
 resolved_event_role_namespaces:{EVENT_ENTRANT:['ENTITY'],EVENT_ATTACKER:['ENTITY'],EVENT_DAMAGE_RECIPIENT:['ENTITY'],EVENT_HEAL_RECIPIENT:['ENTITY'],EVENT_PP_PAYER_MOVE:['MOVE'],EVENT_SECONDARY_EFFECT:['EFFECT'],EVENT_INCOMING_EFFECT:['EFFECT'],EVENT_INCOMING_MOVE:['MOVE']},
 effect_target_scopes:{STAT_STAGE:['USER','OPPONENT','ALL_ACTIVE'],HP:['USER','OPPONENT','OWN_SLOT','EVENT_ENTRANT','EVENT_HEAL_RECIPIENT','EVENT_DAMAGE_RECIPIENT'],STATUS:['USER','OPPONENT','OWN_TEAM','ALL_ACTIVE','EVENT_ENTRANT','EVENT_ATTACKER'],SIDE_EFFECT:['OWN_SIDE','OPPONENT_SIDE','OWN_SLOT'],BLOCK:['USER','OPPONENT'],DAMAGE_RECEIVER:['RELATED_STATE'],ACTION_RESTRICTION:['USER','OPPONENT'],TYPE_IMMUNITY:['USER','OPPONENT'],TYPE_CHANGE:['USER','OPPONENT'],MOVE_LOCK:['USER'],ITEM_CHANGE:['USER','OPPONENT'],MOVE_CALL:['USER'],SWITCH:['USER','OPPONENT'],EFFECT_CONTROL:['RELATED_EFFECT','RELATED_STATE'],SECONDARY_PROBABILITY_MODIFIER:['RELATED_EFFECT','EVENT_SECONDARY_EFFECT'],DAMAGE_MODIFIER:['OWN_SIDE','OPPONENT_SIDE','EVENT_DAMAGE_RECIPIENT'],DEFENSE_FOR_DAMAGE_MODIFIER:['USER','OPPONENT'],PP_COST:['RELATED_MOVE','EVENT_PP_PAYER_MOVE'],DURATION_RULE:['RELATED_EFFECT']},
 role_binding_rule:'For event-bound scopes, target_ref is NOT_APPLICABLE and scope declares the future participant role. No future entity/move identity is fabricated. Concrete references are used when a current known effect/move is bound.',
 set_rule:'One fixed SET reference per argument_refs field; membership is encoded by typed RELATION records, not a variable-width list inside one record vector.',
 condition_rule:'ATOM compares the declared property and expected value. ALL_OF/ANY_OF use AND_MEMBER/OR_MEMBER links to a SET. No pre-evaluated condition truth value is introduced.',
 normalization:base.accepted.normalization_divisors,clipping:false,
 numeric_value_rule:'Only mechanisms with numeric metadata use numeric_value. PP cost /40, multipliers unchanged. Existing HP/stage/time fields stay separate.',
 applicability_rule:'Each kind has fixed layout. Inapplicable fields have zero placeholder, NOT_APPLICABLE state and reason00. Applicable unavailable quantities are UNKNOWN with registered reason.',
 duration_units:{TURN_LIMIT:'turns',INTERNAL_COUNTER_RANGE:'internal_counter',CURRENT_TURN_END:'same_turn_phase',NEXT_TURN_END:'next_turn_offset',UNTIL_REMOVED:'no_numeric_duration'},
 live_binding_requirements:['current_allowed_observations','public_evidence_gate_for_opponent_rules','current_pending_state_tracker','III-C_action_mapping','IV_dimensions_reference_capacity_tensor_dtypes'],
 limitations:['D1','D2','D3','D4','explosion_floor_and_minimum_omitted','no_guarantee_of_relation_or_arithmetic_learning'],
};
const required={
 STAT_STAGE:{ADD_STAGES:['stage_delta'],RESET_STAGES:['stat_filter'],BLOCK:['stat_filter']},
 STATUS:{APPLY:['status_scope','status_kind'],REPLACE:['status_scope','status_kind'],CURE:['status_scope'],REMOVE:['status_scope','status_kind']},
 SIDE_EFFECT:{ADD_LAYER:['side_effect_kind','layer_delta','layer_cap'],SET_PRESENT:['side_effect_kind'],REMOVE:['side_effect_kind']},
 DAMAGE_RECEIVER:{REDIRECT_DAMAGE:['status_scope','status_kind']},MOVE_ATTRIBUTE:{SET:['accuracy_mode']},TYPE_IMMUNITY:{GRANT:['type_filter']},TYPE_CHANGE:{REMOVE:['type_filter','duration_rule']},
 MOVE_LOCK:{LOCK:['argument_refs','selection_rule']},MOVE_CALL:{CALL:['argument_refs','selection_rule']},SWITCH:{SWITCH:['selection_rule'],INTERCEPT:['condition_ref']},
 SECONDARY_PROBABILITY_MODIFIER:{MULTIPLY:['numeric_value']},DAMAGE_MODIFIER:{MULTIPLY:['numeric_value']},DEFENSE_FOR_DAMAGE_MODIFIER:{MULTIPLY:['numeric_value']},PP_COST:{SET:['numeric_value'],ADD:['numeric_value']},DURATION_RULE:{SET:['duration_rule','duration_lower','duration_upper']},
};
schema.required_fields_by_operation=required;
schema.effect_target_scopes.MOVE_ATTRIBUTE=['RELATED_MOVE'];
schema.effect_target_scopes.DAMAGE_MODIFIER=['OWN_SIDE','OPPONENT_SIDE']; // selected Reflect binding is SIDE-based
const stateId=name=>base.dictionaries.value_state.find(x=>x.value===name).id;
function ensure(test,message){if(!test)throw Error(message);}
function dictionaryId(name,value){const x=dictionaries[name]?.find(e=>e.value===value);ensure(x,`Unregistered ${name}:${value}`);return x.id;}
const sets=raw.teams.flatMap(t=>Teams.import(fs.readFileSync(path.join(root,t.team_file),'utf8')).map((set,slot)=>{
 const occurrences=raw.occurrences.filter(o=>o.team===t.id&&o.member_slot===slot+1).sort((a,b)=>a.move_slot-b.move_slot);
 ensure(occurrences.length===set.moves.length&&occurrences.every((o,i)=>o.imported_name===set.moves[i]),'Own move source/order mismatch');
 return {team:t.id,slot,set,ids:occurrences.map(o=>o.move_id)};
}));
const graphs=raw.moves.map(m=>{const own=sets.find(s=>s.ids.includes(m.id));ensure(own,`No own source roster ${m.id}`);const g=buildMove(m,own.ids,dex);g.sourceForAudit={team:own.team,pokemon_slot:own.slot,move_slot:own.ids.indexOf(m.id)};return g;});
for(const g of graphs)bindCallbackCoverage(g,prior.coverage.find(x=>x.id_for_audit_only===g.auditId).additional_semantic_recipe);
const reactionGraphs=prior.d2_component_correspondence.filter(e=>e.core_correspondence_draft.length).map(e=>{
 const own=sets.find(s=>(e.kind==='ability'?dex.abilities.get(s.set.ability).id:dex.items.get(s.set.item).id)===e.id_for_audit_only);
 ensure(own,`No own reaction source ${e.id_for_audit_only}`);return buildReaction(e,own.ids);
});
function fieldDivisor(node,f){if(f.divisor==='by_effect_kind')return C.mechanisms[node.fields.effect_kind].numeric?.divisor;
 if(f.divisor==='by_property')return C.properties[node.fields.property]?.divisor;return f.divisor;}
function externalObjects(g){const map=new Map(['CONTEXT:0','ENTITY:0','ENTITY:1','SIDE:0','SIDE:1','BATTLE_SLOT:0','BATTLE_SLOT:1','ACTION:0',...g.ownMoves.map((_,i)=>`MOVE:${i}`),...g.sets].map(key=>[key,{key,kind:key.split(':')[0],id:Number(key.split(':')[1]),external:!key.startsWith('SET:')}]));return map;}
function compile(g){
 const registry=externalObjects(g), moveSlot=g.ownMoves.indexOf(g.auditId), thisMove=`MOVE:${moveSlot<0?0:moveSlot}`;
 for(const n of g.nodes){ensure(!registry.has(n.key),`Duplicate ${n.key}`);registry.set(n.key,{...n,id:Number(n.key.split(':')[1])});}
 const key=k=>k==='THIS_MOVE'?thisMove:k;
 const resolve=k=>{const x=registry.get(key(k));ensure(x,`${g.auditId}: missing reference ${k}`);return {namespace:dictionaryId('reference_namespace',x.kind),id:x.id};};
 for(const n of g.nodes){
  for(const name of Object.keys(n.fields))ensure(C.layouts[n.kind].some(f=>f.name===name),`Unknown field ${n.kind}.${name}`);
  if(n.kind==='EFFECT'){
   const m=C.mechanisms[n.fields.effect_kind];ensure(m&&m.operations.includes(n.fields.operation),`Invalid operation ${n.fields.effect_kind}.${n.fields.operation}`);
   for(const [f,v]of Object.entries(n.fields))if(v!==undefined&&v!==null)ensure(m.allowed_fields.includes(f),`Irrelevant field ${n.fields.effect_kind}.${f}`);
   const {target_ref:target,target_scope:scope}=n.fields;
   ensure(schema.effect_target_scopes[n.fields.effect_kind]?.includes(scope),'Effect kind and target scope mismatch');
   for(const f of required[n.fields.effect_kind]?.[n.fields.operation]||[])ensure(n.fields[f]!==undefined&&n.fields[f]!==null,`Required payload missing: ${n.fields.effect_kind}.${f}`);
   if(schema.role_bound_scopes.includes(scope))ensure(target===null||target===undefined,`Future role must not invent concrete target: ${scope}`);
   else {ensure(target!==null&&target!==undefined,`Concrete target required ${n.key}`);ensure(schema.target_namespaces_by_scope[scope]?.includes(registry.get(key(target))?.kind),'Target scope/reference namespace mismatch');}
  if(n.fields.operation==='RESET_STAGES')ensure(n.fields.stage_delta===undefined,`RESET is not zero delta`);
   if(n.fields.effect_kind==='STAT_STAGE'&&n.fields.operation==='ADD_STAGES')ensure(!n.fields.stat_filter,'Delta operation cannot use reset/block filter');
   if(n.fields.effect_kind==='STATUS'&&n.fields.operation==='CURE')ensure(n.fields.cure_set||n.fields.status_kind,'Cure requires an explicit set or status');
   if(n.fields.effect_kind==='HP'&&n.fields.operation!=='FAINT')for(const f of ['hp_effect_kind','basis_ref','basis_measure','ratio_rule','ratio','nominal_hp_amount'])ensure(n.fields[f]!==undefined,`HP rule missing ${f}`);
   if(n.fields.effect_kind==='HP'&&n.fields.operation==='FAINT')ensure(!n.fields.ratio&&!n.fields.basis_ref,'Faint is not a numeric HP cost');
   if(n.fields.numeric_value!==undefined)ensure(n.fields.numeric_value>=0,'Negative multiplier/PP cost not supported');
   if(n.fields.ratio_rule==='TYPE_SCALED_RATIO')ensure(n.fields.type_filter&&n.fields.ratio!==undefined,'Type-scaled ratio needs type and base ratio');
   if(n.fields.duration_rule==='UNTIL_REMOVED')ensure(n.fields.duration_lower===undefined&&n.fields.duration_upper===undefined,'No duration count for until-removed');
   if(n.fields.duration_lower!==undefined&&n.fields.duration_upper!==undefined)ensure(n.fields.duration_lower<=n.fields.duration_upper,'Duration range reversed');
  }
  if(n.kind==='CONDITION'){
   if(n.fields.condition_kind==='ATOM'){
    const p=C.properties[n.fields.property];ensure(p,'Missing predicate property');
    ensure(n.fields.comparator&&n.fields.subject_role,'Missing predicate role/comparator');
    ensure(p.type==='category'?p.values.includes(n.fields.expected_category)&&n.fields.expected_numeric===undefined:Number.isFinite(n.fields.expected_numeric)&&n.fields.expected_category===undefined,'Incorrect expected-value domain');
    ensure((p.type==='category'?['EQ','NE','HAS','NOT_HAS']:['EQ','NE','GT','GE','LT','LE']).includes(n.fields.comparator),'Comparator incompatible with property domain');
    if(p.unit==='boolean')ensure([0,1].includes(n.fields.expected_numeric),'Boolean expected value outside 0/1');
   }else{
    ensure(n.fields.argument_refs,'Group requires a set');
    for(const f of ['property','comparator','expected_category','expected_numeric','subject_ref','subject_role'])ensure(n.fields[f]===undefined,`Group has atom field ${f}`);
    const relation=n.fields.condition_kind==='ALL_OF'?'AND_MEMBER':'OR_MEMBER';
    const members=g.nodes.filter(x=>x.kind==='RELATION'&&x.fields.target_ref===n.fields.argument_refs);
    ensure(members.length&&members.every(x=>x.fields.relation_kind===relation),'Invalid condition group membership');
   }
  }
  if(n.kind==='RELATION'){
   const r=C.relationRules[n.fields.relation_kind];ensure(r,'Unknown relation');
   const s=registry.get(key(n.fields.source_ref)),t=registry.get(key(n.fields.target_ref));
   ensure(s&&t&&r.source.includes(s.kind)&&r.target.includes(t.kind),'Wrong relation endpoint type');
  }
 }
 const conditions=new Map(g.nodes.filter(n=>n.kind==='CONDITION').map(n=>[n.key,n]));
 function visitCondition(k,active=new Set()){
  ensure(!active.has(k),'Cyclic condition expression');const n=conditions.get(k);ensure(n,'Missing condition node');
  if(n.fields.condition_kind==='ATOM')return;const next=new Set(active);next.add(k);
  for(const r of g.nodes.filter(x=>x.kind==='RELATION'&&x.fields.target_ref===n.fields.argument_refs))visitCondition(r.fields.source_ref,next);
 }
 for(const k of conditions.keys())visitCondition(k);
 function ancestor(n,seen=new Set()){ensure(!seen.has(n.key),'Cyclic ownership');seen.add(n.key);const owner=registry.get(key(n.owner));ensure(owner,'Missing owner');return owner.external?key(n.owner):ancestor(owner,seen);}
 const order={EFFECT:0,CONDITION:1,RELATION:2};
 const nodes=[...g.nodes].sort((a,b)=>order[a.kind]-order[b.kind]||ancestor(a).localeCompare(ancestor(b))||(a.kind==='RELATION'?(key(a.fields.source_ref).localeCompare(key(b.fields.source_ref))||a.fields.relation_kind.localeCompare(b.fields.relation_kind)||key(a.fields.target_ref).localeCompare(key(b.fields.target_ref))):Number(a.key.split(':')[1])-Number(b.key.split(':')[1])));
 const rows=nodes.map(n=>{
  const values=[],states=[],reasons=[];
  for(const f of C.layouts[n.kind]){
   const raw=n.fields[f.name];let value=0,state='NOT_APPLICABLE',reason=[0,0];
   if(raw?.unknown){ensure(f.type==='number'||f.type==='vector','Unknown placeholder used outside selected numeric payload');state='UNKNOWN';const r=base.accepted.unknown_reasons.indexOf(raw.unknown);ensure(r>=0,'Unknown reason not registered');reason[r]=1;}
   else if(raw!==null&&raw!==undefined){state='KNOWN';
    if(f.type==='category')value=dictionaryId(f.dictionary,raw);
    else if(f.type==='reference'){value=resolve(raw);const accepted=schema.reference_fields[f.name];if(accepted)ensure(accepted.includes(registry.get(key(raw)).kind),'Reference field kind mismatch');}
    else if(f.type==='vector'){ensure(Array.isArray(raw)&&raw.length===f.columns.length&&raw.every(Number.isFinite),'Vector shape/value mismatch');if(f.unit==='boolean')ensure(raw.every(x=>x===0||x===1),'Non-binary mask value');if(f.unit==='stages')ensure(raw.every(Number.isInteger),'Non-integer stage value');value=raw.map(x=>x/f.divisor);}
    else {const divisor=fieldDivisor(n,f);ensure(Number.isFinite(raw)&&Number.isFinite(divisor)&&divisor>0,'Invalid numeric value/unit');value=raw/divisor;if(f.name==='nominal_probability')ensure(raw>=0&&raw<=1,'Probability outside range');if(f.name==='ratio')ensure(raw>=0,'Negative HP ratio');}
   }
   if(f.type==='vector'&&state!=='KNOWN')value=f.columns.map(()=>0);
   values.push(value);states.push(stateId(state));reasons.push(reason);
  }
  return {record_kind:base.dictionaries.record_kind.find(x=>x.value===n.kind).id,self_ref:resolve(n.key),owner_ref:resolve(n.owner),values,states,reasons};
 });
 const positionMap=Object.fromEntries(nodes.map((n,i)=>[n.key,i]));
 for(const c of g.coverage)for(const p of c.locations)ensure(p.startsWith('MOVE.')?Object.values(base.field_groups).flat().includes(p.slice(5)):Object.hasOwn(positionMap,p),`Unresolved coverage ${g.auditId}:${p}`);
 return {audit_id:g.auditId,source_for_audit:g.sourceForAudit||null,
  fragment_only:true,external_binding_policy:'ENTITY0=known user/holder, ENTITY1=current public opponent; own MOVE ids follow original slots. These host records are supplied by the full observation encoder.',
  this_move_local_slot:Number(thisMove.split(':')[1]),required_external_refs:[...registry.values()].filter(x=>x.external).map(x=>({namespace:dictionaryId('reference_namespace',x.kind),id:x.id})),
  sets:g.sets.map(resolve),records:rows,position_map_for_audit:positionMap,coverage:g.coverage,bindings_for_audit:g.bindings,omissions_for_audit:g.omissions,
  logical_for_audit:g.nodes};
}
const compiledMoves=graphs.map(compile),compiledReactions=reactionGraphs.map(compile);
// Demonstrate collision-free composition of several candidate fragments in one input scope.
function mergeGraphs(parts,auditId,ownMoves){
 const merged=new C.Graph(auditId,ownMoves);
 for(const part of parts){
  const mapping=new Map(),offsets=Object.fromEntries(['EFFECT','CONDITION','RELATION'].map(k=>[k,merged.nodes.filter(n=>n.kind===k).length]));
  for(const n of part.nodes)mapping.set(n.key,`${n.kind}:${offsets[n.kind]++}`);
  part.sets.forEach((k,i)=>mapping.set(k,`SET:${merged.sets.length+i}`));
  const move=part.ownMoves.indexOf(part.auditId),alias=`MOVE:${move<0?0:move}`;
  const remap=k=>k==='THIS_MOVE'?alias:mapping.get(k)||k;
  for(const n of part.nodes){const out=structuredClone(n);out.key=remap(n.key);out.owner=remap(n.owner);
   for(const f of C.layouts[n.kind])if(f.type==='reference'&&typeof out.fields[f.name]==='string')out.fields[f.name]=remap(out.fields[f.name]);
   merged.nodes.push(out);
  }
  merged.sets.push(...part.sets.map(remap));merged.omissions.push(...part.omissions);
 }
 return merged;
}
const graceSource=sets.find(s=>dex.abilities.get(s.set.ability).id==='serenegrace'&&s.ids.reduce((a,id)=>a+(raw.moves.find(m=>m.id===id)?.effect_records.filter(e=>e.trigger==='secondary').length||0),0)>=2);
ensure(graceSource,'No own Serene Grace example with multiple secondaries');
const graceEntry=prior.d2_component_correspondence.find(e=>e.id_for_audit_only==='serenegrace');
const compositeGraph=mergeGraphs([...graceSource.ids.map(id=>buildMove(raw.moves.find(m=>m.id===id),graceSource.ids,dex)),buildReaction(graceEntry,graceSource.ids)],graceSource.ids[0],graceSource.ids);
const secondaryTargets=compositeGraph.nodes.filter(n=>n.kind==='EFFECT'&&n.fields.trigger==='ATTACK_SECONDARY').map(n=>n.key);
const genericGrace=compositeGraph.nodes.find(n=>n.fields.effect_kind==='SECONDARY_PROBABILITY_MODIFIER');
genericGrace.fields.target_scope='RELATED_EFFECT';genericGrace.fields.target_ref=secondaryTargets[0];
for(const target of secondaryTargets.slice(1)){const n=structuredClone(genericGrace);n.key=`EFFECT:${compositeGraph.nodes.filter(x=>x.kind==='EFFECT').length}`;n.fields.target_ref=target;compositeGraph.nodes.push(n);}
const compositeExample=compile(compositeGraph);
const checks={};const check=(name,pass)=>{checks[name]=Boolean(pass);};
function hashRows(rows,basePath){return rows.every(e=>{const p=path.resolve(basePath,e.path||e.team_file);return fs.existsSync(p)&&crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex')===e.sha256;});}
check('fixed_engine_revision_and_format',git(['rev-parse','HEAD'])===config.revision&&config.format==='gen4ou'&&base.revision===config.revision&&git(['status','--porcelain','--untracked-files=no'])==='');
check('preserved_sources_and_compiled_files',hashRows(engine.engine_files,server)&&hashRows(engine.compiled_engine_files,server));
check('16_team_and_catalog_sources_unchanged',hashRows(raw.teams,root)&&hashRows(engine.catalogs,root));
check('83_moves_384_slots_accounted',compiledMoves.length===83&&raw.occurrences.length===384&&raw.occurrences.every(o=>compiledMoves.some(m=>m.audit_id===o.move_id)));
check('all_raw_effect_records_have_concrete_fields_or_records',graphs.every((g,i)=>raw.moves[i].effect_records.every((_,j)=>g.coverage.some(c=>c.source===`effect_records/${j}`))));
check('all_extra_tags_have_concrete_fields_or_records',graphs.every((g,i)=>raw.moves[i].extra_effect_tags.every(t=>g.coverage.some(c=>c.source===`tag:${t}`))));
check('manual_callback_recipes_have_concrete_field_and_record_bindings',graphs.every(g=>prior.coverage.find(x=>x.id_for_audit_only===g.auditId).additional_semantic_recipe.every(r=>g.coverage.some(c=>c.source===`callback:${r}`&&c.locations.length))));
check('21_selected_D2_objects_bound',compiledReactions.length===21&&reactionGraphs.every((g,i)=>g.coverage.length===prior.d2_component_correspondence.filter(e=>e.core_correspondence_draft.length)[i].core_correspondence_draft.length));
check('all_category_dictionaries_unique_dense_without_state_sentinels',Object.values(dictionaries).every(xs=>xs.length&&xs.every((x,i)=>x.id===i)&&new Set(xs.map(x=>x.value)).size===xs.length&&xs.every(x=>!['UNKNOWN','NOT_APPLICABLE'].includes(x.value))));
check('all_predicates_have_defined_meanings_and_units',Object.keys(C.properties).every(k=>propertyDescriptions[k]));
check('predicate_state_and_type_dependencies_have_registered_categories',C.properties.VOLATILE_PRESENT.values.every(v=>C.names.status_kind.includes(v.slice(6)))&&C.properties.HAS_TYPE.values.every(v=>dictionaries.move_type.some(x=>x.value===v.slice(5))));
check('effect_kinds_all_have_parameter_masks',C.names.effect_kind.every(k=>C.mechanisms[k]));
check('each_record_kind_has_fixed_order',Object.values(C.layouts).every(fs=>new Set(fs.map(f=>f.name)).size===fs.length));
check('prior_core_normalization_and_flags_preserved',JSON.stringify(schema.normalization)===JSON.stringify(base.accepted.normalization_divisors)&&JSON.stringify(dictionaries.selected_flag.map(x=>x.value))===JSON.stringify(base.accepted.move_flags));
check('no_move_or_species_name_dictionary',!Object.keys(dictionaries).some(k=>/species|move_name|item_name|ability_name/.test(k)));
check('all_fragments_have_fixed_shapes_and_valid_state_placeholders',[...compiledMoves,...compiledReactions,compositeExample].every(g=>g.records.every(r=>{
 const kind=base.dictionaries.record_kind.find(x=>x.id===r.record_kind).value,fields=C.layouts[kind];
 return r.values.length===fields.length&&r.states.length===fields.length&&r.reasons.length===fields.length&&r.states.every((s,i)=>{
  const zero=Array.isArray(r.values[i])?r.values[i].every(v=>v===0):r.values[i]===0;
  return s===stateId('KNOWN')?r.reasons[i].every(v=>v===0):zero&&(s===stateId('UNKNOWN')?r.reasons[i].some(v=>v===1):s===stateId('NOT_APPLICABLE')&&r.reasons[i].every(v=>v===0));
 });
})));
const fixtures=[],fixture=(name,pass)=>fixtures.push({name,pass:Boolean(pass)}),reject=fn=>{try{fn();return false;}catch{return true;}};
const get=id=>graphs.find(g=>g.auditId===id),copy=g=>Object.assign(Object.create(Object.getPrototypeOf(g)),structuredClone(g));
const fire=get('firefang').nodes.filter(n=>n.kind==='EFFECT'&&n.fields.trigger==='ATTACK_SECONDARY');
fixture('fire_fang_probabilities_separate',fire.length===2&&fire.every(n=>n.fields.nominal_probability===0.1)&&new Set(fire.map(n=>n.fields.status_kind)).size===2);
const rest=get('rest');fixture('rest_heal_requires_sleep_success',rest.nodes.some(n=>n.kind==='RELATION'&&n.fields.relation_kind==='REQUIRES_SUCCESS_OF'));
const taunt=get('taunt');fixture('taunt_both_selection_and_execution',taunt.nodes.some(n=>n.fields.operation==='DISABLE_SELECTION')&&taunt.nodes.some(n=>n.fields.operation==='PREVENT_EXECUTION'));
const seed=get('leechseed');fixture('seed_heal_uses_actual_damage',seed.nodes.some(n=>n.fields.relation_kind==='USES_ACTUAL_AMOUNT_OF'));
const hazard=get('spikes');fixture('spikes_three_discrete_ratios',JSON.stringify(hazard.nodes.filter(n=>n.fields.hp_effect_kind==='RESIDUAL_DAMAGE').map(n=>n.fields.ratio))===JSON.stringify([1/8,1/6,1/4]));
fixture('future_entrant_has_role_not_fabricated_entity',hazard.nodes.filter(n=>n.fields.target_scope==='EVENT_ENTRANT').every(n=>n.fields.target_ref===null));
const toxic=get('toxicspikes');fixture('toxic_spikes_absorption_priority',toxic.nodes.filter(n=>n.fields.relation_kind==='OVERRIDES_DEFAULT').length===2);
const protect=get('protect');fixture('protect_no_exact_history_probability_field',!C.layouts.EFFECT.some(f=>f.name==='final_success_probability')&&protect.nodes.some(n=>n.fields.property==='HISTORY_DEPENDENT_SUCCESS'));
fixture('no_substitute_hp_tracker',!Object.values(C.layouts).flat().some(f=>/substitute_hp/.test(f.name)));
const wish=get('wish');fixture('wish_recipient_is_slot_not_caster',wish.nodes.some(n=>n.fields.basis_ref==='EFFECT_RECIPIENT'&&n.fields.target_ref==='BATTLE_SLOT:0'&&n.fields.ratio===0.5));
const bad=copy(get('ironhead'));bad.nodes.find(n=>n.kind==='EFFECT').fields.numeric_value=2;fixture('reject_numeric_factor_in_status_payload',reject(()=>compile(bad)));
const wrong=copy(rest);wrong.nodes.find(n=>n.kind==='RELATION').fields.source_ref='ENTITY:0';fixture('reject_wrong_dependency_endpoint_kind',reject(()=>compile(wrong)));
const missing=copy(rest);missing.nodes.find(n=>n.kind==='EFFECT').fields.condition_ref='CONDITION:999';fixture('reject_dangling_condition',reject(()=>compile(missing)));
const unknown=copy(rest);unknown.nodes.find(n=>n.kind==='EFFECT').fields.effect_kind='UNREGISTERED';fixture('reject_unregistered_effect_kind',reject(()=>compile(unknown)));
const future=copy(hazard);future.nodes.find(n=>n.fields.target_scope==='EVENT_ENTRANT').fields.target_ref='ENTITY:1';fixture('reject_fabricated_future_entrant_binding',reject(()=>compile(future)));
const pp=compiledMoves[0],ppIndex=C.layouts.EFFECT.findIndex(f=>f.name==='numeric_value');fixture('base_pp_cost_uses_same_divisor40',pp.records.some(r=>r.record_kind===5&&r.values[0]===dictionaryId('effect_kind','PP_COST')&&r.values[ppIndex]===0.025));
const neq=copy(rest);neq.nodes.find(n=>n.kind==='CONDITION'&&n.fields.property==='STATUS_IS').fields.expected_category='TYPE_FIRE';fixture('reject_category_in_wrong_predicate_domain',reject(()=>compile(neq)));
const pool=get('sleeptalk');fixture('call_pool_does_not_include_sleep_talk',pool.bindings.find(x=>x.kind==='own_call_pool').members.every(id=>id!=='sleeptalk'));
fixture('compile_is_deterministic',JSON.stringify(compile(rest))===JSON.stringify(compile(rest)));
const badScope=copy(get('ironhead'));badScope.nodes.find(n=>n.kind==='EFFECT').fields.target_ref='SIDE:0';fixture('reject_entity_scope_pointing_to_side',reject(()=>compile(badScope)));
const badVector=copy(get('swordsdance'));badVector.nodes.find(n=>n.fields.stage_delta).fields.stage_delta=[2];fixture('reject_wrong_stage_vector_width',reject(()=>compile(badVector)));
const missingPayload=copy(get('swordsdance'));delete missingPayload.nodes.find(n=>n.fields.stage_delta).fields.stage_delta;fixture('reject_missing_required_stage_delta',reject(()=>compile(missingPayload)));
const badBool=copy(rest);badBool.nodes.find(n=>n.fields.property==='HP_FULL').fields.expected_numeric=2;fixture('reject_boolean_predicate_value_two',reject(()=>compile(badBool)));
const cyclic=copy(rest),group=cyclic.nodes.find(n=>n.fields.condition_kind==='ALL_OF');cyclic.nodes.find(n=>n.kind==='RELATION'&&n.fields.target_ref===group.fields.argument_refs).fields.source_ref=group.key;fixture('reject_cyclic_condition_group',reject(()=>compile(cyclic)));
fixture('base_cost_bound_to_original_move_slot',compiledMoves.every(g=>{const i=C.layouts.EFFECT.findIndex(f=>f.name==='target_ref');return g.records.filter(r=>r.record_kind===5&&r.values[0]===dictionaryId('effect_kind','PP_COST')).every(r=>r.values[i].id===g.source_for_audit.move_slot);}));
fixture('candidate_fragments_have_unique_composed_local_ids',new Set(compositeExample.records.map(r=>r.self_ref.namespace+':'+r.self_ref.id)).size===compositeExample.records.length);
fixture('serene_grace_bound_to_each_own_secondary',compositeGraph.nodes.filter(n=>n.fields.effect_kind==='SECONDARY_PROBABILITY_MODIFIER').length===secondaryTargets.length&&secondaryTargets.length>=2);
fixture('lockedmove_restart_not_false_duplicate_rejection',typeof dex.conditions.get('lockedmove').onRestart==='function'&&!get('outrage').nodes.some(n=>n.fields.operation==='REJECT_APPLICATION'));
fixture('life_orb_loss_not_direct_HP_cost',reactionGraphs.find(g=>g.auditId==='item:lifeorb').nodes.some(n=>n.fields.operation==='DAMAGE'&&n.fields.hp_effect_kind==='RESIDUAL_DAMAGE'));
fixture('singleton_screen_wish_and_rocks_have_duplicate_guards',['reflect','wish','stealthrock'].every(id=>get(id).nodes.some(n=>n.fields.relation_kind==='APPLICATION_GUARD_OF')));
fixture('rapid_spin_sub_damage_path_keeps_survival_condition',get('rapidspin').nodes.filter(n=>n.kind==='EFFECT'&&n.fields.trigger==='AFTER_SUBSTITUTE_DAMAGE').every(n=>n.fields.condition_ref)&&get('rapidspin').nodes.filter(n=>n.kind==='EFFECT'&&n.fields.trigger==='AFTER_HIT').length===5);
fixture('pursuit_has_conditional_accuracy_override',get('pursuit').nodes.some(n=>n.fields.effect_kind==='MOVE_ATTRIBUTE'&&n.fields.accuracy_mode==='BYPASS_STANDARD_CHECK'&&n.fields.condition_ref));
const badMask=copy(get('haze'));badMask.nodes.find(n=>n.fields.stat_filter).fields.stat_filter[0]=2;fixture('reject_nonbinary_stat_filter',reject(()=>compile(badMask)));
const badRatio=copy(get('recover'));badRatio.nodes.find(n=>n.fields.ratio).fields.ratio=-0.5;fixture('reject_negative_heal_ratio',reject(()=>compile(badRatio)));
check('boundary_and_negative_fixtures',fixtures.every(x=>x.pass));
if(Object.values(checks).some(x=>!x)){console.error(JSON.stringify({checks,fixtures}));process.exitCode=1;return;}
const schemaPath='docs/input-effects-schema-v0.4.json',definitionsPath='docs/input-effect-definitions-v0.4.json';
fs.writeFileSync(path.join(root,schemaPath),JSON.stringify(schema,null,2)+'\n');
const definitions={schema_version:'input-effect-definitions-0.4',schema_sha256:sha(schemaPath),scope:'static fragments and explicit external host bindings; not live observations',moves:compiledMoves,reactions:compiledReactions,composite_examples:[compositeExample]};
fs.writeFileSync(path.join(root,definitionsPath),JSON.stringify(definitions)+'\n');
const contract=structuredClone(base);
contract.schema_version='input-semantic-0.4';contract.previous_contract={path:'docs/input-contract-v0.3.json',sha256:sha('docs/input-contract-v0.3.json')};
contract.status='selected_ECR_dictionaries_and_logical_layouts_complete; not_complete_runtime_schema';
contract.effect_schema={path:schemaPath,sha256:sha(schemaPath)};
contract.dictionaries={...base.dictionaries,...dictionaries};
contract.dictionary_scope='Base record/value-state/move dictionaries plus closed selected EFFECT/CONDITION/RELATION vocabularies; remaining CONTEXT/ENTITY/ACTION runtime fields are separate.';
contract.record_layouts=schema.layouts;contract.record_envelope=schema.record_envelope;
contract.field_groups={move_categorical:base.field_groups.move_categorical,move_numeric:base.field_groups.move_numeric,
 effect_common:C.layouts.EFFECT.slice(0,13).map(f=>f.name),effect_payload:C.layouts.EFFECT.slice(13).map(f=>f.name),
 condition:C.layouts.CONDITION.map(f=>f.name),relation:C.layouts.RELATION.map(f=>f.name),current_effect:base.field_groups.current_effect};
contract.field_order_status='EFFECT/CONDITION/RELATION logical field order and envelope defined; complete host record/tensor layout pending III-C/IV';
contract.pending_runtime_schema=base.pending_runtime_schema.filter(x=>x!=='complete_effect_condition_relation_dictionaries_and_argument_layouts');
contract.freeze.selected_ECR_dictionary_and_layout_complete=true;contract.freeze.complete_runtime_contract=false;
contract.reference_rules.namespaces=refNamespaces;
contract.reference_rules.record_backed_namespaces=[...base.accepted.record_kinds];
contract.reference_field_semantics['EFFECT.basis_ref']=base.reference_field_semantics['hp_payload.basis_ref'];
contract.reference_field_semantics['EFFECT.basis_measure']=base.reference_field_semantics['hp_payload.basis_measure'];
delete contract.reference_field_semantics['hp_payload.basis_ref'];delete contract.reference_field_semantics['hp_payload.basis_measure'];
contract.reference_rules.argument_refs='one SET reference; members are represented in RELATION records';
contract.reference_rules.fragment_composition='rename internal EFFECT/CONDITION/RELATION/SET ids when combining candidate fragments; retain host entity/move identity and resolve aliases before sorting';
contract.role_bound_scopes=schema.role_bound_scopes;contract.role_binding_rule=schema.role_binding_rule;
const contractPath='docs/input-contract-v0.4.json';fs.writeFileSync(path.join(root,contractPath),JSON.stringify(contract,null,2)+'\n');
const coverage=compiledMoves.map(m=>({id_for_audit:m.audit_id,counts:Object.fromEntries(['EFFECT','CONDITION','RELATION'].map(k=>[k,m.logical_for_audit.filter(n=>n.kind===k).length])),source_for_audit:m.source_for_audit,coverage:m.coverage,omissions:m.omissions_for_audit}));
const reactionAliases=new Map();for(const g of compiledReactions){const fingerprint=crypto.createHash('sha256').update(JSON.stringify(g.records)).digest('hex');if(!reactionAliases.has(fingerprint))reactionAliases.set(fingerprint,[]);reactionAliases.get(fingerprint).push(g.audit_id);}
const report={schema_version:'input-effects-review-0.4',date:'2026-11-20',status:'selected_ECR_dictionary_and_parameter_layout_compiled; live_extraction_not_implemented',
 provenance:{command:'node scripts/compile-input-effects.cjs',revision:config.revision,format:config.format,node:process.version,
  sources:['scripts/input-effect-catalog.cjs','scripts/input-effect-recipes.cjs','scripts/input-reaction-recipes.cjs','scripts/compile-input-effects.cjs','docs/input-contract-v0.3.json','docs/validation/2026-11-18-move-review.json','docs/validation/2026-11-20-input-integration-review.json','work/move-review/engine.json'].map(p=>({path:p,sha256:sha(p)})),
  outputs:[schemaPath,definitionsPath,contractPath].map(p=>({path:p,sha256:sha(p)}))},
 counts:{moves:graphs.length,slots:raw.occurrences.length,selected_D2_objects:reactionGraphs.length,dictionaries:Object.keys(dictionaries).length,
  categories:Object.values(dictionaries).reduce((a,x)=>a+x.length,0),records:[...compiledMoves,...compiledReactions].reduce((a,x)=>a+x.records.length,0),composite_example_records:compositeExample.records.length,fields:Object.fromEntries(Object.entries(C.layouts).map(([k,v])=>[k,v.length]))},
 checks,fixtures,coverage,reaction_coverage:compiledReactions.map(x=>({id_for_audit:x.audit_id,coverage:x.coverage,omissions:x.omissions_for_audit})),
 selected_reaction_fragment_aliases:[...reactionAliases.values()].filter(xs=>xs.length>1),
 support_boundary:{included_reaction_object_ids_for_audit:prior.d2_component_correspondence.filter(x=>x.core_correspondence_draft.length).map(x=>x.id_for_audit_only),omitted_reaction_object_ids_for_audit:prior.d2_component_correspondence.filter(x=>!x.core_correspondence_draft.length).map(x=>x.id_for_audit_only)},
 not_claimed:['full_game_mechanics','runtime_observation_encoder','public_evidence_and_pending_state_tracker_verified','III-C_action_mapping_complete','IV_architecture_fixed','relation_learning','combat_performance_or_latency'],
};
fs.writeFileSync(path.join(root,'docs/validation/2026-11-20-input-effects-review.json'),JSON.stringify(report,null,2)+'\n');
// Generate the readable dictionary/layout appendix from the exact same registries.
const lines=['# 효과·조건·관계 사전과 인자 배치표 — v0.4','','이 부록은 scripts/compile-input-effects.cjs로 생성한다. 설명/구현 범위는 input-effects-spec.md를 따른다.','','## 레코드 내부 논리 필드 순서',''];
for(const [kind,fields]of Object.entries(C.layouts)){lines.push(`### ${kind}`,'','| 위치 | 필드 | 자료형/사전 | 단위·변환 | 의미 |','|---|---|---|---|---|');fields.forEach((f,i)=>lines.push(`| ${i} | ${f.name} | ${f.type}${f.dictionary?': '+f.dictionary:f.columns?': ['+f.columns.join(', ')+']':''} | ${f.unit||'범주/참조'}${f.divisor?'; /'+f.divisor:''} | ${f.description} |`));lines.push('');}
lines.push('## 효과 종류별 허용 연산·인자','', '| 종류 | 허용 연산 | 종류별 인자 |','|---|---|---|');for(const [k,v]of Object.entries(C.mechanisms))lines.push(`| ${k} | ${v.operations.join(', ')} | ${v.fields.join(', ')||'공통 머리만 사용'} |`);
lines.push('','## 조건 속성의 의미·값 영역','', '| 속성 | 요구 값 영역 | 변환 | 의미 |','|---|---|---|---|');for(const [k,v]of Object.entries(schema.predicates))lines.push(`| ${k} | ${v.values?v.values.join(', '):v.type+' / '+v.unit} | ${v.divisor?'/'+v.divisor:'범주 ID'} | ${v.description} |`);
lines.push('','## 관계 의미와 허용 끝점','', '| 관계 | 출발 | 도착 | 의미 |','|---|---|---|---|');for(const [k,v]of Object.entries(C.relationRules))lines.push(`| ${k} | ${v.source.join(', ')} | ${v.target.join(', ')} | ${v.meaning} |`);
lines.push('','## 범주 사전의 정수 번호','');for(const [k,v]of Object.entries(dictionaries)){lines.push(`### ${k}`,'', '| ID | 값 | 의미 |','|---|---|---|');v.forEach(x=>lines.push(`| ${x.id} | ${x.value} | ${x.description} |`));lines.push('');}
fs.writeFileSync(path.join(root,'docs/input-effects-dictionaries.md'),lines.join('\n')+'\n');
const mapLines=['# 83항목·선정 반응의 실제 배치 검토 — v0.4','','이 표는 동일한 직렬화 결과에서 생성한다. 개수는 정적 정의 조각의 수이며 한 판단의 입력 길이가 아니다.','','## 기술별 배치','','| 감사용 기술 ID | EFFECT | CONDITION | RELATION | 원자료/태그 대응 수 | 명시한 생략 |','|---|---|---|---|---|---|'];
coverage.forEach(m=>mapLines.push(`| ${m.id_for_audit} | ${m.counts.EFFECT} | ${m.counts.CONDITION} | ${m.counts.RELATION} | ${m.coverage.length} | ${m.omissions.join('; ')||'공통 D1~D4/소스 정수 처리 경계 적용'} |`));
mapLines.push('','## 기존에 선정한 D2 구성요소','','| 감사용 객체 ID | EFFECT | CONDITION | RELATION | 표현 경계 |','|---|---|---|---|---|');
compiledReactions.forEach(m=>mapLines.push(`| ${m.audit_id} | ${m.logical_for_audit.filter(n=>n.kind==='EFFECT').length} | ${m.logical_for_audit.filter(n=>n.kind==='CONDITION').length} | ${m.logical_for_audit.filter(n=>n.kind==='RELATION').length} | ${m.omissions_for_audit.join('; ')} |`));
mapLines.push('','## 핵심 반응 추가가 선정되지 않은 감사 객체','',report.support_boundary.omitted_reaction_object_ids_for_audit.join(', '),'','이들은 전체 기믹 지원으로 처리하지 않는다. 감사 목록이 존재한다는 사실과 모델에 규칙을 제공한다는 사실은 다르다.');
fs.writeFileSync(path.join(root,'docs/input-effects-coverage.md'),mapLines.join('\n')+'\n');
console.log(JSON.stringify({schema:schemaPath,definitions:definitionsPath,passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,fixtures_passed:fixtures.filter(x=>x.pass).length,fixtures_total:fixtures.length,counts:report.counts},null,2));
module.exports={schema,compile};
