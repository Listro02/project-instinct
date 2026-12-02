// Only components already enumerated by the adopted D2 review are represented.
const {Graph,STAT,CURE,U,self,hp,status,persistent}=require('./input-effect-catalog.cjs');
function buildReaction(entry,ownMoves){
 const id=entry.id_for_audit_only,g=new Graph(`${entry.kind}:${id}`,ownMoves,'ENTITY:0');let refs=[];
 const event={target_ref:null,target_scope:'EVENT_INCOMING_EFFECT',trigger:'TRY_APPLY',timing:'AT_EVENT',lifecycle_phase:'ACTIVE'};
 switch(id){
 case 'clearbody':case 'hypercutter':case 'keeneye':{
  const filter=STAT.map(s=>id==='clearbody'||s===(id==='hypercutter'?'atk':'accuracy')?1:0);
  refs=[g.e('STAT_STAGE','BLOCK',{...self,stat_filter:filter,trigger:'TRY_STAT_CHANGE',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.and(g.c('EXTERNAL_SOURCE',1,'EVENT_STAT_CHANGE',null),g.c('NEGATIVE_STAT_CHANGE',1,'EVENT_STAT_CHANGE',null))})];break;
 }
 case 'innerfocus':refs=[g.e('BLOCK','BLOCK',{...self,status_scope:'VOLATILE',status_kind:'FLINCH',trigger:'TRY_APPLY',timing:'AT_EVENT',lifecycle_phase:'ACTIVE'})];break;
 case 'poisonpoint':refs=[g.e('STATUS','APPLY',{target_ref:null,target_scope:'EVENT_ATTACKER',status_scope:'MAJOR',status_kind:'PSN',nominal_probability:0.3,trigger:'DAMAGING_CONTACT',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.and(g.c('ACTUAL_DAMAGE_POSITIVE',1,'EVENT_MOVE',null),g.c('MOVE_FLAG','FLAG_MAKES_CONTACT','EVENT_MOVE',null,'HAS'))})];break;
 case 'naturalcure':refs=[g.e('STATUS','CURE',{...self,status_scope:'MAJOR',cure_set:CURE.map(()=>1),trigger:'HOLDER_SWITCH_OUT',timing:'AT_EVENT',lifecycle_phase:'ACTIVE'})];break;
 case 'liquidooze':refs=[g.e('HP','REPLACE',{target_ref:null,target_scope:'EVENT_HEAL_RECIPIENT',hp_effect_kind:'REPLACE_HEAL_WITH_DAMAGE',basis_ref:'REQUESTED_HEAL_AMOUNT',basis_measure:'REQUESTED_HP',ratio_rule:'FIXED_RATIO',ratio:1,nominal_hp_amount:U('unresolved_execution_branch'),trigger:'TRY_HEAL',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.c('DRAIN_OR_SEED_HEAL',1,'EVENT_HEAL',null)})];break;
 case 'levitate':refs=[g.e('TYPE_IMMUNITY','GRANT',{...self,type_filter:'GROUND',trigger:'IMMUNITY_CHECK',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.and(g.c('GRAVITY_ACTIVE',0,'FIELD',null),g.c('VOLATILE_PRESENT','STATE_INGRAIN','USER','ENTITY:0','NOT_HAS'))})];break;
 case 'flashfire':refs=[g.e('TYPE_IMMUNITY','GRANT',{...self,type_filter:'FIRE',trigger:'TRY_HIT',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.and(g.c('MOVE_TYPE','TYPE_FIRE','EVENT_MOVE',null),g.c('STATUS_IS','STATUS_FRZ','USER','ENTITY:0','NE'))})];g.omissions.push('발동 후 화염 피해 증폭은 기존 선정 핵심 반응에 포함하지 않음');break;
 case 'magicguard':refs=[g.e('BLOCK','BLOCK',{...self,trigger:'DAMAGE_MODIFICATION',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.c('INDIRECT_DAMAGE',1,'EVENT_INCOMING_EFFECT',null)}),g.e('BLOCK','BLOCK',{...self,status_scope:'MAJOR',trigger:'TRY_APPLY',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.c('SOURCE_IS_TOXIC_SPIKES',1,'EVENT_INCOMING_EFFECT',null)})];break;
 case 'serenegrace':refs=[g.e('SECONDARY_PROBABILITY_MODIFIER','MULTIPLY',{target_ref:null,target_scope:'EVENT_SECONDARY_EFFECT',numeric_value:2,trigger:'MOVE_MODIFICATION',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.c('SECONDARY_CHANCE_PRESENT',1,'EVENT_MOVE',null)})];g.bindings.push({kind:'expand_per_related_secondary_effect',policy:'bind to each selected known own-move secondary EFFECT; retain separate probabilities and effect ownership'});break;
 case 'intimidate':refs=[g.e('STAT_STAGE','ADD_STAGES',{stage_delta:STAT.map(s=>s==='atk'?-1:0),trigger:'ENTRY',timing:'ON_ENTRY',lifecycle_phase:'ACTIVE',condition_ref:g.c('VOLATILE_PRESENT','STATE_SUBSTITUTE','OPPONENT','ENTITY:1','NOT_HAS')})];g.omissions.push('D2: U-turn이 방금 대타를 파괴한 직후의 세부 예외 표지는 별도 입력/추적하지 않음');break;
 case 'magnetpull':refs=[g.e('ACTION_RESTRICTION','PREVENT_SWITCH',{trigger:'MOVE_SELECTION',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',type_filter:'STEEL',condition_ref:g.c('HAS_TYPE','TYPE_STEEL','OPPONENT','ENTITY:1','HAS')})];break;
 case 'pressure':refs=[g.e('PP_COST','ADD',{target_ref:null,target_scope:'EVENT_PP_PAYER_MOVE',numeric_value:1,trigger:'ADDITIONAL_PP_CONSUMPTION',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.c('PRESSURE_TARGET_PATH',1,'PP_PAYER',null)})];g.bindings.push({kind:'PP_payer_move',policy:'bind caller when engine consumes caller PP; selected flags mustpressure can be preprocessing-only; do not change legal candidates'});break;
 case 'lumberry':{
  const consume=g.e('ITEM_CHANGE','CONSUME',{...self,trigger:'AFTER_STATUS',timing:'AT_EVENT',lifecycle_phase:'ACTIVE',condition_ref:g.or(g.c('MAJOR_STATUS_PRESENT',1),g.c('VOLATILE_PRESENT','STATE_CONFUSION','USER','ENTITY:0','HAS'))});
  const cure=g.e('STATUS','CURE',{...self,status_scope:'MAJOR',cure_set:CURE.map(()=>1),trigger:'ITEM_CONSUMPTION',timing:'AFTER_PREDECESSOR',lifecycle_phase:'ACTIVE'});
  const confusion=g.e('STATUS','REMOVE',{...self,status_scope:'VOLATILE',status_kind:'CONFUSION',trigger:'ITEM_CONSUMPTION',timing:'AFTER_PREDECESSOR',lifecycle_phase:'ACTIVE'});
  g.rel('REQUIRES_SUCCESS_OF',cure,consume);g.rel('REQUIRES_SUCCESS_OF',confusion,consume);refs=[consume,cure,confusion];break;
 }
 case 'leftovers':refs=[hp(g,'HEAL',1/16,'USER',{trigger:'TURN_END',timing:'TURN_END',lifecycle_phase:'ACTIVE'})];break;
 case 'blacksludge':refs=[hp(g,'HEAL',1/16,'USER',{trigger:'TURN_END',timing:'TURN_END',lifecycle_phase:'ACTIVE',condition_ref:g.c('HAS_TYPE','TYPE_POISON','USER','ENTITY:0','HAS')}),hp(g,'DAMAGE',1/8,'USER',{hp_effect_kind:'RESIDUAL_DAMAGE',trigger:'TURN_END',timing:'TURN_END',lifecycle_phase:'ACTIVE',condition_ref:g.c('HAS_TYPE','TYPE_POISON','USER','ENTITY:0','NOT_HAS')})];break;
 case 'lifeorb':refs=[hp(g,'DAMAGE',1/10,'USER',{hp_effect_kind:'RESIDUAL_DAMAGE',trigger:'AFTER_MOVE',timing:'AFTER_MOVE',lifecycle_phase:'ACTIVE',condition_ref:g.c('POST_MOVE_RECOIL_ELIGIBLE',1)})];g.omissions.push('기존 D2 핵심 반응은 조건부 간접 HP 피해뿐이며 피해 배율1.3은 이번 입력 규칙에 추가하지 않음; 대타의 직접 HP 비용과 구별');break;
 case 'choiceband':case 'choicescarf':case 'choicespecs':{
  const parent=persistent(g,'CHOICE_LOCK',{...self,trigger:'AFTER_MOVE',timing:'AFTER_MOVE',duration_rule:'UNTIL_REMOVED'});
  const lock=g.rule(parent,'MOVE_LOCK','LOCK',{...self,argument_refs:g.set(['THIS_MOVE']),selection_rule:'KEEP_LINKED_MOVE',trigger:'MOVE_SELECTION',timing:'AT_EVENT',condition_ref:g.c('CHOICE_ITEM_ACTIVE',1)});
  refs=[parent,lock];g.omissions.push('기존 D2 핵심 반응은 기술 선택 구속뿐이며 공격/속도/특수공격 배율1.5는 추가하지 않음');break;
 }
 default:if(entry.core_correspondence_draft.length)throw Error(`Missing adopted component recipe: ${id}`);
 }
 entry.core_correspondence_draft.forEach((c,i)=>g.mark(`selected_component/${i}:${c}`,refs));
 if(refs.length)g.omissions.push('D2: 위에 배치한 선정 핵심 반응만 표현; 전체 도구/특성 기믹 지원이 아님');
 return g;
}
module.exports={buildReaction};
