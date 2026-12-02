"""Real observation records and trainable pipeline invariants (no optimizer updates)."""
import asyncio
import copy
import json
import logging
from pathlib import Path
import random
import unittest
from unittest.mock import AsyncMock

import torch
import torch.nn.functional as F
from poke_env.battle import Battle

from instinct.arena import RecordedHeuristics
from instinct.candidate_model import CandidateTransformer, ModelSelector
from instinct.model_input import InputSchema, Ref, Value, KNOWN, UNKNOWN, NOT_APPLICABLE, known, unknown, na
from instinct.observation_input import ObservationInput
from instinct.visibility import Knowledge
from instinct.records import Recorder, observation
from instinct.research import ROOT
import tempfile


def fixture_observations():
    """Self-contained public API fixtures; saved actual P2 traces are checked separately."""
    battle=Battle('battle-gen4ou-fixture','Tester',logging.getLogger('p3-fixture'),gen=4)
    tracker=Knowledge()
    stats=dict(atk=168,spa=286,spd=216,spe=247);stats['def']=284
    moves=[dict(id=n,move=n,pp=p,maxpp=p,disabled=False,target='normal') for n,p in
           [('thunderbolt',24),('hiddenpowerice',24),('thunderwave',32),('roost',16)]]
    moves[1].update(id='hiddenpower',move='Hidden Power Ice 70')
    request=dict(rqid=2,active=[dict(moves=moves)],side=dict(id='p1',name='Tester',pokemon=[
        dict(ident='p1: Zapdos',details='Zapdos',condition='383/383',active=True,stats=stats,
             moves=['thunderbolt','hiddenpowerice','thunderwave','roost'],baseAbility='pressure',item='leftovers'),
        dict(ident='p1: Starmie',details='Starmie',condition='300/300',active=False,stats=stats,
             moves=['surf','recover','rapidspin','thunderbolt'],baseAbility='naturalcure',item='leftovers')]))
    battle.parse_request(request)
    def event(text):
        message=text.split('|');tracker.feed(message,1,1);battle.parse_message(message)
    event('|switch|p2a: Gyarados|Gyarados, M|100/100');event('|turn|1')
    result=[observation(battle,tracker)]
    event('|move|p2a: Gyarados|Waterfall|p1a: Zapdos');event('|turn|2')
    result.append(observation(battle,tracker))
    event('|move|p2a: Gyarados|Taunt|p1a: Zapdos');event('|-start|p1a: Zapdos|Taunt')
    event('|-sidestart|p1: Tester|Spikes');event('|-sidestart|p1: Tester|Spikes')
    result.append(observation(battle,tracker))
    return result


def move_fixture(base, schema, name):
    obs = copy.deepcopy(base)
    mon = obs['team'][obs['active']]
    public = schema.runtime['public_moves'][name]
    raw, categories = public['raw'], public['categories']
    move = dict(id=name, type=categories['move_type'].lower(), category=raw['category'].lower(),
                current_pp=raw['pp'], max_pp=int(raw['pp']*8/5), pp_source='own_request')
    mon['moves'] = [move]
    obs['available_moves'] = [move]
    obs['legal_actions'] = [f'/choose move {name}']
    obs['available_switches'] = []
    obs['trapped'] = True
    obs['request']['active'][0] = dict(trapped=True, moves=[dict(id=name, move=name, pp=raw['pp'], maxpp=int(raw['pp']*8/5))])
    if name == 'sleeptalk':
        # A pool different from the recipe source team; references must bind here.
        for other in ['rest','surf']:
            mon['moves'].append(dict(id=other,current_pp=10))
    return obs


class ModelInputChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = InputSchema()
        cls.adapter = ObservationInput(cls.schema)
        cls.observations = fixture_observations()

    def test_public_api_fixture_inputs_and_canonical_candidate_command_correspondence(self):
        for obs in self.observations:
            sample = self.adapter(obs)
            self.assertEqual(set(sample.commands), set(obs['legal_actions']))
            self.assertEqual(len(sample.commands), len(sample.action_refs))
            for row in sample.records:
                if row.kind == 'ENTITY' and row.fields['side'].value == 1:
                    for name in ['current_hp','max_hp','own_stat_atk','own_stat_spe']:
                        self.assertEqual(row.fields[name].state, UNKNOWN)

    def test_all_83_moves_generated_struggle_and_21_selected_reactions_bind(self):
        for name in self.schema.runtime['public_moves']:
            sample = self.adapter(move_fixture(self.observations[0], self.schema, name))
            self.schema.validate(sample)
            self.assertIn(name, sample.audit['selected_moves'])
        for fragment in self.schema.definitions['reactions']:
            obs = copy.deepcopy(self.observations[0])
            kind, name = fragment['audit_id'].split(':')
            if kind == 'ability': obs['team'][obs['active']]['ability'] = name
            else: obs['team'][obs['active']]['item'] = dict(status='known',value=name)
            self.schema.validate(self.adapter(obs))

    def test_conditional_power_upper_uses_adopted_250_and_struggle_pp_is_inapplicable(self):
        sample = self.adapter(move_fixture(self.observations[0], self.schema, 'gyroball'))
        move = next(r for r in sample.records if r.kind == 'MOVE' and r.fields['owner_ref'].value.index == 0)
        self.assertEqual(move.fields['current_nominal_power_upper'].value, 150/250)
        self.assertEqual(move.fields['current_nominal_power'].state, UNKNOWN)
        sample = self.adapter(move_fixture(self.observations[0], self.schema, 'struggle'))
        move = next(r for r in sample.records if r.kind == 'MOVE' and r.fields['owner_ref'].value.index == 0)
        self.assertEqual(move.fields['move_type'].value, self.schema.dictionaries['move_type'].index('TYPELESS'))
        self.assertEqual(move.fields['own_current_pp'].state, NOT_APPLICABLE)
        self.assertEqual(move.fields['own_max_pp'].state, NOT_APPLICABLE)

    def test_unknown_category_dangling_cross_scope_wrong_owner_and_capacity_fail(self):
        sample = self.adapter(self.observations[0])
        mutations = [lambda s: s.records[0].fields.update(request_kind=known(9999)),
            lambda s: s.records[0].fields.update(own_active_ref=known(Ref('ENTITY',999,s.scope))),
            lambda s: s.records[0].fields.update(own_active_ref=known(Ref('ENTITY',0,'other-decision'))),
            lambda s: next(r for r in s.records if r.kind=='MOVE').fields.update(owner_ref=known(s.registry['ACTION'][0])),
            lambda s: s.records[0].fields.update(public_trapped=Value(0,UNKNOWN,(0,0))),
            lambda s: s.action_refs.__setitem__(1,s.action_refs[0])]
        for mutate in mutations:
            bad=copy.deepcopy(sample);mutate(bad)
            with self.assertRaises(ValueError):self.schema.validate(bad)
        bad=copy.deepcopy(sample)
        bad.registry['ENTITY'] += [Ref('ENTITY',i,bad.scope) for i in range(6,13)]
        with self.assertRaises(ValueError):self.schema.validate(bad)
        obs=copy.deepcopy(self.observations[0]);obs['available_moves'][0]['id']='notregistered'
        with self.assertRaises(ValueError):self.adapter(obs)

    def test_current_state_is_not_future_application_layers_and_heal_capacity(self):
        obs=move_fixture(self.observations[0],self.schema,'recover')
        obs['team'][obs['active']]['current_hp']=300
        obs['side_conditions']={'spikes':2,'light_screen':1}
        obs['team'][obs['active']]['effects']={'taunt':0,'confusion':0}
        sample=self.adapter(obs)
        effects=[r for r in sample.records if r.kind=='EFFECT']
        self.assertTrue(any(r.fields['layer_count'].state==KNOWN and r.fields['layer_count'].value==2/3 for r in effects))
        self.assertTrue(any(r.fields['current_hp_limited_heal'].state==KNOWN and r.fields['current_hp_limited_heal'].value==83/100 for r in effects))
        self.assertGreaterEqual(sum(r.kind=='CURRENT_EFFECT' for r in sample.records),4)

    def test_pending_wish_summary_public_only_and_failed_attempt_removed(self):
        known_state=Knowledge();known_state.feed(['','turn','4'],1,1)
        known_state.feed(['','move','p1a: Jirachi','Wish','p1a: Jirachi'],1,2)
        self.assertEqual(known_state.pending_effects['p1']['resolve_turn'],5)
        self.assertFalse(known_state.pending_effects['p1']['confirmed'])
        known_state.feed(['','-fail','p1a: Jirachi'],1,3)
        self.assertEqual(known_state.pending_effects,{})
        known_state.feed(['','move','p1a: Jirachi','Wish','p1a: Jirachi'],2,1)
        known_state.feed(['','turn','5'],2,2)
        self.assertTrue(known_state.pending_effects['p1']['confirmed'])
        obs=copy.deepcopy(self.observations[0]);obs['turn']=5
        obs['pending_effects']=list(known_state.pending_effects.values())
        sample=self.adapter(obs)
        wish=next(r for r in sample.records if r.kind=='CURRENT_EFFECT' and r.fields['holder_ref'].value.namespace=='BATTLE_SLOT')
        self.assertEqual(wish.fields['expiry_turn_offset'].value,0)
        known_state.feed(['','turn','6'],2,3);self.assertEqual(known_state.pending_effects,{})

    def test_last_public_bench_status_is_not_overwritten_by_client_current_state(self):
        obs=copy.deepcopy(self.observations[0])
        foe=next(iter(obs['opponent_team'].values()))
        foe.update(active=False,status=None,status_evidence=dict(value='psn'),hp_observation=dict(value='62/100'))
        sample=self.adapter(obs)
        row=next(r for r in sample.records if r.kind=='ENTITY' and r.fields['side'].value==1)
        self.assertEqual(row.fields['current_status'].state,UNKNOWN)
        self.assertEqual(row.fields['last_public_status'].value,self.schema.dictionaries['runtime.observed_status'].index('PSN'))
        self.assertEqual(row.fields['last_public_hp_fraction'].value,.62)

    def test_active_pp_is_authoritative_bench_tracking_is_not_asserted_exact(self):
        sample=self.adapter(self.observations[0])
        active=[r for r in sample.records if r.kind=='MOVE' and r.fields['owner_ref'].value.index==0]
        bench=[r for r in sample.records if r.kind=='MOVE' and r.fields['owner_ref'].value.index==1]
        self.assertTrue(all(r.fields['own_current_pp'].state==KNOWN for r in active))
        self.assertTrue(all(r.fields['own_current_pp'].state==UNKNOWN for r in bench))


class LearnedPipelineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        torch.manual_seed(20261124)
        cls.adapter=ObservationInput()
        cls.inputs=[cls.adapter(o) for o in fixture_observations()]
        cls.model=CandidateTransformer(cls.adapter.schema).eval()

    def test_variable_lengths_candidate_padding_and_isolated_decisions(self):
        short,long=min(self.inputs,key=lambda s:len(s.records)),max(self.inputs,key=lambda s:len(s.records))
        with torch.no_grad():
            a=self.model([short]);b=self.model([short,long],extra_padding=7)
        torch.testing.assert_close(a['logits'][0],b['logits'][0,:len(short.commands)],atol=2e-5,rtol=2e-4)
        self.assertEqual(float(b['probabilities'][0,len(short.commands):].sum()),0)
        self.assertEqual(self.model.parameter_counts()['encoder'],595072)
        self.assertEqual(self.model.parameter_counts()['value'],129)
        self.assertTrue(torch.equal(b['value'],torch.zeros(2)))

    def test_row_permutation_uses_logical_refs_not_array_positions(self):
        original=self.inputs[-1];permuted=copy.deepcopy(original)
        random.Random(7).shuffle(permuted.records)
        with torch.no_grad(): a=self.model([original]);b=self.model([permuted])
        torch.testing.assert_close(a['logits'],b['logits'],atol=2e-5,rtol=2e-4)

    def test_serialized_records_reconstruct_exact_inputs_without_double_normalization(self):
        original=self.inputs[-1]
        saved=json.loads(json.dumps(self.model.schema.serialize(original)))
        restored=self.model.schema.deserialize(saved)
        with torch.no_grad():a=self.model([original]);b=self.model([restored])
        torch.testing.assert_close(a['logits'],b['logits'],atol=0,rtol=0)

    def test_private_fields_and_labels_do_not_enter_model_fields(self):
        obs=fixture_observations()[0];bad=copy.deepcopy(obs)
        bad.update(teacher_choice='private_label',server_random=123456)
        for mon in bad['opponent_team'].values():
            mon.update(current_hp=99999,max_hp=99999,stats={'atk':99999},future_action='cheat')
            mon['item']=dict(status='known',value='lifeorb',evidence=None)
        with torch.no_grad():
            a=self.model([self.adapter(obs)]);b=self.model([self.adapter(bad)])
        torch.testing.assert_close(a['logits'],b['logits'],atol=0,rtol=0)

    def test_known_zero_unknown_na_payloads_and_value_loss_gradient_boundary(self):
        spec=next(f for f in self.model.schema.layouts['CONTEXT'] if f['name']=='public_trapped')
        encoded=self.model.field_vectors('CONTEXT',spec,[known(0),unknown(),na()])
        self.assertTrue(torch.equal(encoded[:,:1],torch.zeros(3,1)))
        self.assertFalse(torch.equal(encoded[0],encoded[1]))
        self.model.zero_grad(set_to_none=True)
        output=self.model([self.inputs[0]])
        ((output['value']-1)**2).mean().backward()
        self.assertTrue(all(p.grad is None for n,p in self.model.named_parameters() if not n.startswith('value.')))
        self.assertIsNotNone(self.model.value.weight.grad)
        self.model.zero_grad(set_to_none=True)
        F.cross_entropy(self.model([self.inputs[0]])['logits'],torch.tensor([0])).backward()
        self.assertGreater(float(self.model.projections['MOVE'].weight.grad.abs().sum()),0)
        self.assertIsNone(self.model.value.weight.grad)
        self.model.zero_grad(set_to_none=True)


class CommonBoundaryCheck(unittest.IsolatedAsyncioTestCase):
    async def test_public_request_model_command_returns_to_common_send_boundary(self):
        raw=fixture_observations()[0]
        with tempfile.TemporaryDirectory(dir=ROOT/'work') as directory:
            selector=ModelSelector(CandidateTransformer().eval(),ObservationInput())
            player=RecordedHeuristics(recorder=Recorder(Path(directory)),player_id='p1',fatal=asyncio.get_running_loop().create_future(),
                max_turns=1000,research_lifecycle=True,model_selector=selector,start_listening=False,loop=asyncio.get_running_loop())
            battle=Battle('battle-gen4ou-p3','Tester',logging.getLogger('model-boundary'),gen=4)
            battle.parse_request(raw['request'])
            player.ps_client.send_message=AsyncMock()
            await player._handle_battle_request(battle)
            command=selector.last['sample'].commands[selector.last['candidate_index']]
            self.assertIn(command,[str(o) for o in battle.valid_orders])
            self.assertEqual(player.ps_client.send_message.await_args.args[0],command+'|'+str(raw['request']['rqid']))


if __name__=='__main__':unittest.main()
