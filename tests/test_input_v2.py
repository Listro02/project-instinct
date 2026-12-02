"""Semantic regressions from the observation-coverage audit; no battle or optimizer."""
import copy
import json
from pathlib import Path
import unittest
from instinct.model_input import InputSchema,KNOWN,UNKNOWN,NOT_APPLICABLE,known,na
from instinct.observation_input import ObservationInput
from instinct.public_state import PublicState
from instinct.visibility import Knowledge
from instinct.research import build_manifest
from poke_env.battle import Battle
from instinct.records import observation
import logging
from test_model_pipeline import fixture_observations,move_fixture

class InputV2Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.s=InputSchema();cls.a=ObservationInput(cls.s)
    def setUp(self): self.o=fixture_observations()[0]
    def cat(self,r,key):
        v=r.fields[key]
        if v.state!=KNOWN:return None
        spec=next(f for f in self.s.layouts[r.kind] if f['name']==key)
        return self.s.dictionaries[spec['dictionary']][v.value]
    def roots(self,sample,kind):
        return [r for r in sample.records if r.kind=='EFFECT' and self.cat(r,'effect_kind')==kind]
    def own(self):return self.o['team'][self.o['active']]
    def entity(self,sample,side):
        return next(r for r in sample.records if r.kind=='ENTITY' and self.cat(r,'side')==side)
    def feed(self,state,*messages):
        for msg in messages:state.feed(msg.split('|'))

    def test_new_profile_preserves_method_team_seed_schedule_and_widths(self):
        # This historical regression compares input-v2 against input-v1;
        # later execution-budget versions deliberately change other settings.
        new=build_manifest(Path('config/research/run-v2.json'),verify_runtime=False)
        old=build_manifest(Path('config/research/run-v1.json'),verify_runtime=False)
        self.assertEqual(new['schedule'],old['schedule']);self.assertEqual(new['teams'],old['teams'])
        for key in new['method']:
            if key not in {'version','input'}:self.assertEqual(new['method'][key],old['method'][key])
        self.assertEqual(self.s.vector['records']['ENTITY']['content_width'],448)
        self.assertEqual(self.s.vector['records']['EFFECT']['content_width'],1193)
        self.assertEqual(self.s.encoder['encoder_parameters_excluding_score_and_input'],595072)

    def test_weather_absence_is_known_zero_and_bad_weather_is_not_silent(self):
        sample=self.a(self.o);weather=next(r for r in sample.records if r.kind=='CURRENT_EFFECT')
        self.assertEqual(weather.fields['present'].value,0)
        self.assertEqual(weather.fields['present'].state,KNOWN)
        self.assertEqual(weather.fields['parameters_ref'].state,NOT_APPLICABLE)
        self.assertEqual(weather.fields['holder_ref'].value.namespace,'CONTEXT')
        for value in [{'rain':1},{'hail':1},None]:
            self.o['weather']=value
            with self.assertRaises(ValueError):self.a(self.o)
        del self.o['weather']
        with self.assertRaisesRegex(ValueError,'Missing public weather'):self.a(self.o)

    def test_weather_public_origin_permanent_and_rule_semantics(self):
        state=PublicState()
        self.feed(state,'|turn|1','|-weather|Sandstorm|[from] ability: Sand Stream|[of] p2a: Tyranitar',
                  '|turn|2','|-weather|Sandstorm|[upkeep]','|switch|p2a: Starmie|Starmie|100/100','|faint|p2a: Tyranitar')
        self.assertEqual(state.weather['start_turn'],1);self.assertTrue(state.weather['permanent'])
        self.o.update(weather={'sandstorm':999},public_state=state.snapshot())
        sample=self.a(self.o);weather=next(r for r in sample.records if r.kind=='CURRENT_EFFECT')
        self.assertEqual(weather.fields['expiry_turn_offset'].state,NOT_APPLICABLE)
        roots=self.roots(sample,'WEATHER');self.assertEqual(self.cat(roots[0],'duration_rule'),'UNTIL_REMOVED')
        self.assertEqual(self.cat(roots[0],'weather_kind'),'SANDSTORM')
        self.assertTrue(any(r.fields['ratio'].value==1/16 for r in self.roots(sample,'HP')))
        defense=self.roots(sample,'DEFENSE_FOR_DAMAGE_MODIFIER')[0]
        self.assertEqual(defense.fields['numeric_value'].value,1.5)
        self.assertEqual(self.cat(defense,'move_category_filter'),'SPECIAL')
        self.assertEqual(defense.fields['stage_delta'].state,NOT_APPLICABLE)
        self.o['public_state']={}
        roots=self.roots(self.a(self.o),'WEATHER')
        self.assertEqual(roots[0].fields['duration_rule'].state,UNKNOWN)

    def test_item_presence_zero_unknown_and_unselected_identity(self):
        mon=next(iter(self.o['opponent_team'].values()))
        cases=[(dict(status='known',value='focussash',evidence={'value':'focussash'}),1,KNOWN),
               (dict(status='none',value=None,evidence={'value':None}),0,KNOWN),
               (dict(status='unknown',value=None),0,UNKNOWN),
               (dict(status='known',value='lifeorb',evidence=None),0,UNKNOWN)]
        for item,value,state in cases:
            mon['item']=item
            field=self.entity(self.a(self.o),'OPPONENT').fields['item_present']
            self.assertEqual((field.value,field.state),(value,state))
        self.own()['item']=dict(status='none',value=None)
        field=self.entity(self.a(self.o),'SELF').fields['item_present']
        self.assertEqual((field.value,field.state),(0,KNOWN))

    def test_current_roost_root_is_type_change_not_missing_status(self):
        self.own()['effects']={'roost':0}
        sample=self.a(self.o)
        states=[r for r in sample.records if r.kind=='CURRENT_EFFECT' and self.cat(r,'effect_kind')=='TYPE_CHANGE']
        self.assertEqual(len(states),1)
        root=next(r for r in sample.records if r.fields['self_ref'].value==states[0].fields['parameters_ref'].value)
        self.assertEqual(self.cat(root,'type_filter'),'FLYING')
        self.assertEqual(states[0].fields['expiry_turn_offset'].value,0)

    def test_consumed_custap_public_activation_is_classified_without_new_rule(self):
        mon=next(iter(self.o['opponent_team'].values()))
        mon['effects']={'custap_berry':0}
        mon['item']=dict(status='none',value=None,evidence={'value':None})
        sample=self.a(self.o)
        self.assertIn('custapberry',sample.audit['omission_reasons'])
        item=self.entity(sample,'OPPONENT').fields['item_present']
        self.assertEqual((item.state,item.value),(KNOWN,0))
        self.assertFalse(any(self.cat(r,'effect_kind')=='CUSTAP' for r in sample.records if r.kind=='EFFECT'))

    def test_public_turn_age_updates_expiry_and_action_counter_is_not_a_turn(self):
        for effect in ['magnet_rise','taunt']:
            values=[]
            for age in [1,2]:
                self.own()['effects']={effect:age};sample=self.a(self.o)
                state=next(r for r in sample.records if r.kind=='CURRENT_EFFECT' and r.fields['holder_ref'].value.namespace=='ENTITY')
                values.append(state.fields['expiry_upper'].value)
            self.assertGreater(values[0],values[1])
        self.own()['effects']={'locked_move':99}
        sample=self.a(self.o)
        state=next(r for r in sample.records if r.kind=='CURRENT_EFFECT' and r.fields['holder_ref'].value.namespace=='ENTITY')
        self.assertEqual(state.fields['expiry_upper'].state,UNKNOWN)
        self.o.update(turn=3,public_state=dict(effect_timing={self.o['active']:{'lockedmove':{'start_turn':2,'confirmed':True}}}))
        sample=self.a(self.o)
        state=next(r for r in sample.records if r.kind=='CURRENT_EFFECT' and r.fields['holder_ref'].value.namespace=='ENTITY')
        self.assertEqual(state.fields['expiry_upper'].value,1/5)

    def test_struggle_activation_marker_keeps_generated_move_candidate(self):
        self.o=move_fixture(self.o,self.s,'struggle')
        self.own()['effects']={'struggle':0}
        sample=self.a(self.o)
        self.assertEqual(sample.commands,['/choose move struggle'])
        self.assertIn('struggle',sample.audit['omission_reasons'])
        self.assertTrue(any(r.kind=='MOVE' for r in sample.records))
        self.assertFalse(any(r.kind=='CURRENT_EFFECT' and r.fields['holder_ref'].state==KNOWN and
                             r.fields['holder_ref'].value.namespace=='ENTITY' for r in sample.records))

    def test_serene_grace_binds_separate_secondary_effects_without_changing_chance(self):
        self.o=move_fixture(self.o,self.s,'firepunch');mon=self.own();mon['ability']='serenegrace'
        mon['moves'].append(dict(id='ironhead',current_pp=24))
        sample=self.a(self.o);modifiers=self.roots(sample,'SECONDARY_PROBABILITY_MODIFIER')
        self.assertEqual(len(modifiers),2)
        effects={r.fields['self_ref'].value:r for r in sample.records if r.kind=='EFFECT'}
        chances=[]
        for modifier in modifiers:
            self.assertEqual(modifier.fields['numeric_value'].value,2)
            self.assertEqual(self.cat(modifier,'target_scope'),'RELATED_EFFECT')
            target=modifier.fields['target_ref'];self.assertEqual(target.state,KNOWN)
            chances.append(effects[target.value].fields['nominal_probability'].value)
        self.assertEqual(sorted(chances),[0.1,0.3])

    def test_pressure_binds_actual_owned_pp_slots_not_struggle_or_roost(self):
        mon=next(iter(self.o['opponent_team'].values()))
        mon.update(ability='pressure',ability_source='revealed')
        sample=self.a(self.o)
        opponent=self.entity(sample,'OPPONENT').fields['self_ref'].value
        extra=[r for r in self.roots(sample,'PP_COST') if self.cat(r,'operation')=='ADD' and r.fields['source_ref'].value==opponent]
        self.assertTrue(extra)
        for effect in extra:
            self.assertEqual(effect.fields['target_ref'].state,KNOWN)
            self.assertEqual(effect.fields['target_ref'].value.namespace,'MOVE')
            self.assertEqual(effect.fields['numeric_value'].value,1/40)
        self.o=move_fixture(self.o,self.s,'struggle');mon=next(iter(self.o['opponent_team'].values()))
        mon.update(ability='pressure',ability_source='revealed')
        sample=self.a(self.o)
        self.assertFalse(any(r.fields['target_ref'].state==KNOWN for r in self.roots(sample,'PP_COST') if self.cat(r,'operation')=='ADD'))

    def tracker(self):
        p=PublicState();p.feed(['','init','battle']);req=copy.deepcopy(self.o['request']);p.feed(['','request',json.dumps(req)])
        return p

    def test_public_pp_cache_preserves_bench_and_accounts_for_pressure(self):
        p=self.tracker()
        self.feed(p,'|switch|p2a: Zapdos|Zapdos|100/100','|-ability|p2a: Zapdos|Pressure','|move|p1a: Zapdos|Thunderbolt|p2a: Zapdos')
        self.assertEqual(p.find_pp('p1: Zapdos','thunderbolt')['value'],22)
        self.o['public_state']=p.snapshot()
        sample=self.a(self.o)
        bench=[r for r in sample.records if r.kind=='MOVE' and r.fields['owner_ref'].value.index==1]
        self.assertTrue(all(r.fields['own_current_pp'].state==KNOWN for r in bench))
        self.feed(p,'|switch|p2a: Aerodactyl|Aerodactyl|100/100','|move|p1a: Zapdos|Thunderbolt|p2a: Aerodactyl')
        self.assertIsNone(p.find_pp('p1: Zapdos','thunderbolt')['value'])

    def test_sleep_talk_consumes_caller_pp_only(self):
        p=self.tracker();p.pp['p1: Zapdos']['sleeptalk']=dict(value=16,max_pp=16,source='own_request')
        p.pp['p1: Zapdos']['surf']=dict(value=24,max_pp=24,source='own_request')
        self.feed(p,'|switch|p2a: Zapdos|Zapdos|100/100','|-ability|p2a: Zapdos|Pressure',
                  '|move|p1a: Zapdos|Sleep Talk|p1a: Zapdos','|move|p1a: Zapdos|Surf|p2a: Zapdos|[from] move: Sleep Talk')
        self.assertEqual(p.find_pp('p1: Zapdos','sleeptalk')['value'],14)
        self.assertEqual(p.find_pp('p1: Zapdos','surf')['value'],24)

    def test_pp_requires_observed_beginning_and_hidden_power_alias_is_not_stale(self):
        partial=PublicState();req=copy.deepcopy(self.o['request'])
        partial.feed(['','request',json.dumps(req)])
        self.assertIsNone(partial.find_pp('p1: Starmie','surf'))
        full=self.tracker()
        self.feed(full,'|switch|p2a: Gyarados|Gyarados|100/100','|move|p1a: Zapdos|Hidden Power|p2a: Gyarados')
        self.assertEqual(full.find_pp('p1: Zapdos','hiddenpowerice')['value'],23)
        req['active'][0]['moves'][1]['pp']=23
        full.feed(['','request',json.dumps(req)])
        self.assertEqual(full.find_pp('p1: Zapdos','hiddenpowerice')['value'],23)
        self.assertEqual(full.pp_disagreements,[])

    def test_wrong_confident_pp_stops_instead_of_silent_reconciliation(self):
        p=self.tracker();req=copy.deepcopy(self.o['request'])
        req['active'][0]['moves'][0]['pp']=1
        p.feed(['','request',json.dumps(req)])
        self.assertTrue(p.pp_disagreements)
        self.o['public_state']=p.snapshot()
        with self.assertRaisesRegex(ValueError,'PP tracking disagreed'):self.a(self.o)

    def test_weather_origin_reveals_only_public_setter_ability(self):
        battle=Battle('battle-gen4ou-weather','Tester',logging.getLogger('v2-weather'),gen=4)
        battle.parse_request(copy.deepcopy(self.o['request']))
        tracker=Knowledge()
        for text in ['|switch|p2a: Tyranitar|Tyranitar|100/100',
                     '|-weather|Sandstorm|[from] ability: Sand Stream|[of] p2a: Tyranitar','|turn|1']:
            message=text.split('|');tracker.feed(message,1,1);battle.parse_message(message)
        obs=observation(battle,tracker)
        mon=obs['opponent_team']['p2: Tyranitar']
        self.assertEqual((mon['ability'],mon['ability_source']),('sandstream','revealed'))
        sample=self.a(obs)
        self.assertTrue(any(self.cat(r,'trigger')=='ENTRY' for r in self.roots(sample,'WEATHER')))

    def test_knock_off_public_acquisition_restriction_is_not_item_absence_alone(self):
        p=self.tracker()
        self.feed(p,'|-enditem|p1a: Zapdos|Leftovers|[from] move: Knock Off|[of] p2a: Gyarados','|switch|p1a: Starmie|Starmie|300/300')
        self.assertIn('p1: Zapdos',p.blocked)
        self.o['public_state']=p.snapshot();self.own()['item']=dict(status='none',value=None)
        sample=self.a(self.o)
        self.assertTrue(any(self.cat(r,'operation')=='BLOCK_ACQUISITION' and self.cat(r,'lifecycle_phase')=='ACTIVE' for r in self.roots(sample,'ITEM_CHANGE')))

    def test_unknown_reason_and_omissions_are_explicit(self):
        sample=self.a(move_fixture(self.o,self.s,'gyroball'))
        move=next(r for r in sample.records if r.kind=='MOVE' and self.cat(r,'power_rule')=='SPEED_RATIO')
        self.assertEqual(move.fields['current_nominal_power'].reasons,(1,0))
        self.own()['effects']={'flash_fire':1}
        sample=self.a(self.o);self.assertIn('flashfire',sample.audit['omission_reasons'])
        self.own()['effects']={'unregistered_effect':1}
        with self.assertRaisesRegex(ValueError,'Unmapped current effect'):self.a(self.o)
        self.own()['effects']={};self.o['fields']={'gravity':1}
        with self.assertRaisesRegex(ValueError,'Unsupported battlefield'):self.a(self.o)

    def test_old_serialized_input_cannot_masquerade_as_new_schema(self):
        old=InputSchema(profile='config/research/run-v1.json')
        saved=old.serialize(ObservationInput(old)(self.o))
        with self.assertRaises(ValueError):self.s.deserialize(saved)
        saved=self.s.serialize(self.a(self.o));saved['fingerprint']='incorrect'
        with self.assertRaises(ValueError):self.s.deserialize(saved)

    def test_weather_holder_and_item_state_are_semantically_validated(self):
        sample=self.a(self.o)
        weather=next(r for r in sample.records if r.kind=='CURRENT_EFFECT')
        weather.fields['holder_ref']=self.entity(sample,'SELF').fields['self_ref']
        with self.assertRaisesRegex(ValueError,'Weather state'):self.s.validate(sample)
        sample=self.a(self.o);self.entity(sample,'SELF').fields['item_present']=na()
        with self.assertRaisesRegex(ValueError,'Item presence applies'):self.s.validate(sample)

    def test_a_new_paid_outrage_does_not_reuse_an_earlier_failed_episode_start(self):
        p=self.tracker();p.pp['p1: Zapdos']['outrage']=dict(value=24,max_pp=24,source='own_request')
        self.feed(p,'|turn|1','|switch|p2a: Gyarados|Gyarados|100/100','|move|p1a: Zapdos|Outrage|p2a: Gyarados')
        req=copy.deepcopy(self.o['request']);req['active'][0]['moves']=[dict(id='outrage',pp=23,maxpp=24)]
        self.feed(p,'|turn|2');p.feed(['','request',json.dumps(req)])
        self.feed(p,'|move|p1a: Zapdos|Outrage|p2a: Gyarados','|turn|3')
        req['active'][0]['moves']=[dict(id='outrage')];p.feed(['','request',json.dumps(req)])
        self.assertEqual(p.timing['p1: Zapdos']['lockedmove']['start_turn'],2)
        self.assertTrue(p.timing['p1: Zapdos']['lockedmove']['confirmed'])

if __name__=='__main__':unittest.main()
