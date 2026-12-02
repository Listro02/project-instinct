"""P3 record/model verification on saved public observations; no battle or optimizer."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import platform
import sys
import uuid
from datetime import datetime, timezone, timedelta

import torch
import torch.nn.functional as F

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.candidate_model import CandidateTransformer
from instinct.research import ROOT, build_manifest
from instinct.visibility import Knowledge


def public_pending_prefix(entries, directory):
    targets={(row['player'],row['batch_sequence'],row['message_index']):row for row in entries}
    matched=0
    sources={}
    for side in ['p1','p2']:
        path=directory/f'protocol-{side}.jsonl'
        sources[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
        trackers={}
        for line in path.read_text(encoding='utf-8').splitlines():
            frame=json.loads(line)
            if frame['kind']!='battle_batch':continue
            tracker=trackers.setdefault(frame['battle_id'],Knowledge())
            for offset,message in enumerate(frame['messages'][1:],1):
                tracker.feed(message,frame['sequence'],offset)
                row=targets.get((side,frame['sequence'],offset))
                if row is not None:
                    summary=copy.deepcopy(list(tracker.pending_effects.values()))
                    if 'pending_effects' in row['observation']:
                        assert row['observation']['pending_effects']==summary
                    row['observation']['pending_effects']=summary
                    row['observation']['public_state']=tracker.public_state.snapshot()
                    for key,mon in row['observation']['opponent_team'].items():
                        ability=tracker.mons.get(key,{}).get('ability',{}).get('value')
                        if ability and mon.get('ability') in {None,ability}:
                            mon.update(ability=ability,ability_source='revealed')
                    matched+=1
        assert all(not tracker.public_state.pp_disagreements for tracker in trackers.values())
    assert matched==len(entries)
    return sources


def run(observations_path, output_path, *, skip_xpu=False):
    torch.set_num_threads(2)
    manifest=build_manifest()
    seed=manifest['schedule']['learning_seeds']['actor_initialization']
    torch.manual_seed(seed)
    schema=InputSchema();adapter=ObservationInput(schema)
    entries=[json.loads(line) for line in observations_path.read_text(encoding='utf-8').splitlines()]
    public_sources=public_pending_prefix(entries,observations_path.parent)
    samples=[adapter(row['observation']) for row in entries]
    model=CandidateTransformer(schema).eval()
    valid=True
    with torch.no_grad():
        for sample in samples:
            output=model([sample])
            valid &= bool(torch.isfinite(output['logits']).all())
            torch.testing.assert_close(output['probabilities'].sum(),torch.tensor(1.0))
            assert sample.commands[output['logits'][0].argmax().item()] in sample.commands
    assert valid
    model.zero_grad(set_to_none=True)
    diagnostic=model([max(samples,key=lambda s:len(s.records))])
    F.cross_entropy(diagnostic['logits'],torch.tensor([0])).backward()
    assert model.score.weight.grad is not None and torch.isfinite(model.score.weight.grad).all()
    assert model.projections['EFFECT'].weight.grad is not None
    short,long=min(samples,key=lambda s:len(s.records)),max(samples,key=lambda s:len(s.records))
    with torch.no_grad():
        one=model([short]);mixed=model([short,long],extra_padding=11)
        padding_error=float((one['logits'][0]-mixed['logits'][0,:len(short.commands)]).abs().max())
        torch.testing.assert_close(one['logits'][0],mixed['logits'][0,:len(short.commands)],atol=2e-5,rtol=2e-4)
        permuted=copy.deepcopy(long);permuted.records.reverse()
        a,b=model([long]),model([permuted])
        permutation_error=float((a['logits']-b['logits']).abs().max())
        torch.testing.assert_close(a['logits'],b['logits'],atol=2e-5,rtol=2e-4)
        restored=schema.deserialize(json.loads(json.dumps(schema.serialize(short))))
        torch.testing.assert_close(model([short])['logits'],model([restored])['logits'],atol=0,rtol=0)
    device_check=dict(status='not_requested' if skip_xpu else 'unavailable',device='xpu')
    if not skip_xpu and torch.xpu.is_available():
        try:
            gpu=copy.deepcopy(model).to('xpu').eval()
            with torch.no_grad():
                cpu=model([short,long]);xpu=gpu([short,long])
                differences=[]
                for i,sample in enumerate([short,long]):
                    a=cpu['logits'][i,:len(sample.commands)].cpu();b=xpu['logits'][i,:len(sample.commands)].cpu()
                    torch.testing.assert_close(a,b,atol=2e-5,rtol=2e-4)
                    differences.append(float((a-b).abs().max()))
            model.zero_grad(set_to_none=True);gpu.zero_grad(set_to_none=True)
            cpu=model([short]);xpu=gpu([short])
            loss_cpu=F.cross_entropy(cpu['logits'],torch.tensor([0]))
            loss_xpu=F.cross_entropy(xpu['logits'],torch.tensor([0],device='xpu'))
            loss_cpu.backward();loss_xpu.backward()
            torch.testing.assert_close(loss_cpu.detach().cpu(),loss_xpu.detach().cpu(),atol=2e-5,rtol=2e-4)
            gradients={}
            for name in ['score.weight','projections.MOVE.weight','references.ENTITY.weight']:
                left=dict(model.named_parameters())[name].grad.detach().cpu()
                right=dict(gpu.named_parameters())[name].grad.detach().cpu()
                torch.testing.assert_close(left,right,atol=3e-5,rtol=3e-4)
                gradients[name]=float((left-right).abs().max())
            device_check=dict(status='passed_limited_real_input_forward_backward_parity',device=torch.xpu.get_device_name(0),
                              max_logit_error=max(differences),max_gradient_errors=gradients)
        except (RuntimeError,AssertionError,NotImplementedError) as error:
            device_check=dict(status='failed_cpu_remains_reference',error=str(error),device='xpu')
    artifacts=ROOT/'work/p3-inputs'/uuid.uuid4().hex
    artifacts.mkdir(parents=True)
    (artifacts/'sample.json').write_text(json.dumps(schema.serialize(short),ensure_ascii=False,indent=2),encoding='utf-8')
    report=dict(schema_version=1,date=datetime.now(timezone(timedelta(hours=9))).date().isoformat(),stage='P3',status='passed_cpu_pipeline_input_v2_weather_item',
        command=[sys.executable,*sys.argv], platform=platform.platform(),torch=torch.__version__,seed=seed,torch_cpu_threads=2,
        observation_file=observations_path.relative_to(ROOT).as_posix(),
        observation_sha256=hashlib.sha256(observations_path.read_bytes()).hexdigest(),actual_observations=len(samples),
        record_lengths=dict(min=min(len(s.records) for s in samples),max=max(len(s.records) for s in samples)),
        candidate_counts=sorted({len(s.commands) for s in samples}),reference_capacities=schema.capacities,
        semantic_record_upper_bound=schema.runtime['max_records'],parameters=model.parameter_counts(),
        checks=dict(all_inputs_validate=True,all_valid_logits_finite=True,all_probability_sums_one=True,
                    candidate_output_command_mapping=True,padding_and_independent_batch=True,
                    row_permutation_logical_reference_invariance=True,serialized_normalized_input_roundtrip=True),
        public_pp_reconciliation='no disagreements with subsequent authoritative own requests in the replayed prefixes',
        max_padding_error=padding_error,max_permutation_error=permutation_error,xpu=device_check,
        runtime_errata=schema.runtime['vectorization_errata'],
        deferred=schema.runtime['deferred'],sample_artifact=(artifacts/'sample.json').relative_to(ROOT).as_posix(),
        source_sha256=manifest['source_sha256'],versions=manifest['versions'],
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        data_source=dict(observations=str(observations_path),sha256=hashlib.sha256(observations_path.read_bytes()).hexdigest(),
                         public_protocol_sha256=public_sources,pending_summaries_from_same_player_prefix_only=True),
        activity=dict(new_battles=0,optimizer_steps=0,backward_diagnostics=True,performance_benchmark=False),
        limitations=['Untrained initialization, not evidence of battle performance, convergence or learned rule understanding.',
                     'XPU gate covers only two real inputs and selected gradients; full training/resource validation remains P4/P5.',
                     'Reference/record upper bounds are semantic capacity bounds, not a guarantee a maximal batch fits RAM.',
                     'Unit fixtures for 83+1 moves and selected reactions complement these actual observations; not all moves occurred here.'])
    output_path.parent.mkdir(parents=True,exist_ok=True)
    output_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['status','actual_observations','record_lengths','candidate_counts','parameters','xpu']},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observations',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--skip-xpu',action='store_true',help='CPU-only check; does not erase earlier device failure evidence')
    args=parser.parse_args()
    run(args.observations.resolve(),args.output.resolve(),skip_xpu=args.skip_xpu)
