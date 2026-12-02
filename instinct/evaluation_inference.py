"""Frozen CPU inference artifacts for BC/RL evaluation; diagnostics are explicit.

Training checkpoint loading is permitted once at export. Workers load only the
small inference payload and never optimizer, training data or experience files.
"""
from __future__ import annotations

import math
from pathlib import Path

import torch

from instinct.candidate_model import CandidateTransformer,ModelSelector
from instinct.checkpoint_storage import publish
from instinct.learning import LearningSession,semantic_identity,weights_hash
from instinct.learning_data import digest
from instinct.observation_input import ObservationInput
from instinct.observation_replay import call_original
from instinct.research import ROOT,require,sha

VERSION='evaluation-inference-1'
FIELDS={'version','scope','method','model','model_version','input_fingerprint','identity',
        'manifest_sha256','source_sha256','provenance','runtime'}


def make_model(schema,weights):
    with torch.random.fork_rng(devices=[]):
        model=CandidateTransformer(schema)
    expected=model.state_dict()
    require(set(weights)==set(expected),'Inference parameter keys differ')
    require(all(isinstance(v,torch.Tensor) and v.device.type=='cpu' and v.dtype==expected[k].dtype and
                v.shape==expected[k].shape and bool(torch.isfinite(v).all()) for k,v in weights.items()),
            'Inference parameter shape/dtype/device/value differs')
    model.load_state_dict(weights,strict=True)
    return model.eval().requires_grad_(False)


def selected_weights(saved,method,*,diagnostic_rl=False):
    require(method in ('bc','bc_rl'),'Unknown evaluation method')
    if method=='bc':
        actor=saved['best_actor']
        require(actor is not None and math.isfinite(saved['bc']['raw_best']),'No BC-selected weights')
        weights={k:v.detach().cpu().clone() for k,v in actor.items()}
        require(not any(k.startswith('value.') for k in weights),'BC actor unexpectedly includes value head')
        # The value head is not trained by BC and is irrelevant to action selection.
        for key in ('value.weight','value.bias'):
            weights[key]=torch.zeros_like(saved['model'][key],device='cpu')
        return weights,dict(status='selected',criterion='lowest_validation_CE',ce=saved['bc']['raw_best'])
    if diagnostic_rl:
        require(saved['phase']=='rl','Diagnostic RL candidate requires an RL checkpoint')
        return {k:v.detach().cpu().clone() for k,v in saved['model'].items()},dict(
            status='diagnostic_candidate_not_selected',criterion=None,best_cycle=saved['rl']['best_cycle'])
    require(saved['best_rl'] is not None and saved['rl']['best_cycle'] is not None,'No RL-selected weights')
    cycle=saved['rl']['best_cycle']
    record=next((r for r in saved['rl']['evaluation'] if r['cycle']==cycle),None)
    require(record is not None and cycle>0,'Missing selected RL evaluation')
    return {k:v.detach().cpu().clone() for k,v in saved['best_rl'].items()},dict(
        status='selected',criterion='highest_development_mean_return',cycle=cycle,score=record['mean_return'])


def _write_snapshot(weights,*,manifest,schema,method,scope,provenance,directory):
    model=make_model(schema,weights)
    payload=dict(version=VERSION,scope=scope,method=method,model=model.state_dict(),
        model_version=weights_hash(model),input_fingerprint=schema.fingerprint,
        identity=semantic_identity(manifest,schema),manifest_sha256=manifest['manifest_sha256'],
        source_sha256={k:v for k,v in manifest['source_sha256'].items() if k.startswith('instinct/')},
        provenance=provenance,runtime=dict(torch=str(torch.__version__),device='cpu',dtype='float32',
                                         cpu_threads=torch.get_num_threads()))
    name=digest({k:v for k,v in payload.items() if k!='model'})
    path=Path(directory)/('evaluation-'+method+'-'+name+'.pt')
    root=ROOT/'work/learning-runs'
    require(path.resolve().is_relative_to(root.resolve()),'Evaluation snapshot outside shared artifact root')
    if not path.exists():
        publish(payload,path,allowance_root=root,
                allowance_bytes=manifest['method']['limits']['new_bc_rl_artifacts_limit_gib']*1024**3,
                allowance_limits=manifest['method']['limits'])
    # Hash is the external pin returned to the controller, not a mutable sidecar.
    expected_sha=sha(path)
    loaded,metadata=load_evaluation_snapshot(path,manifest,schema,expected_sha256=expected_sha,
                                           method=method,allow_diagnostic=scope=='diagnostic')
    require(metadata=={k:v for k,v in payload.items() if k!='model'} and
            all(torch.equal(v,loaded.state_dict()[k]) for k,v in payload['model'].items()),
            'Existing or newly saved evaluation snapshot differs')
    return dict(path=str(path.resolve()),sha256=expected_sha,method=method,scope=scope,
                model_version=payload['model_version'],source_checkpoint=provenance['checkpoint_sha256'])


def export_selected_snapshot(checkpoint,manifest,schema,method,directory,*,expected_checkpoint_sha256):
    """Strict current training-state loader; no changes to its source/identity gate."""
    checkpoint=Path(checkpoint)
    require(sha(checkpoint)==expected_checkpoint_sha256,'Selected checkpoint file changed')
    # No optimizer step, start_rl(), or checkpoint rewrite is performed.
    session=LearningSession.load(checkpoint,manifest,schema=schema,restore_rng=False)
    require(session.device.type=='cpu' and session.operation is None,'Unresolved/non-CPU source checkpoint')
    weights,selection=selected_weights(dict(model=session.model.state_dict(),best_actor=session.best_actor,
        best_rl=session.best_rl,bc=session.bc,rl=session.rl,phase=session.phase),method)
    provenance=dict(checkpoint_path=str(checkpoint.resolve()),checkpoint_sha256=expected_checkpoint_sha256,
                    source_identity=session.identity,selection=selection,source_phase=session.phase)
    descriptor=_write_snapshot(weights,manifest=manifest,schema=schema,method=method,scope='selected',
                               provenance=provenance,directory=directory)
    require(sha(checkpoint)==expected_checkpoint_sha256,'Selected checkpoint changed during export')
    return descriptor


def export_diagnostic_snapshot(checkpoint,manifest,schema,method,directory,*,expected_checkpoint_sha256):
    """Explicit legacy weights-only diagnostic, rejected by production inference.

    Does not forge a current training identity or load old optimizers/data. The
    historical identity and file hash remain distinct from current export identity.
    """
    checkpoint=Path(checkpoint)
    require(sha(checkpoint)==expected_checkpoint_sha256,'Diagnostic checkpoint file changed')
    saved=torch.load(checkpoint,map_location='cpu',weights_only=False)
    require(saved['input_fingerprint']==schema.fingerprint and saved['software']['device']=='cpu',
            'Diagnostic input/device differs')
    for component in ('input','effect_schema','effects','vectorization','encoder','runtime'):
        require(saved['manifest']['config']['components'][component]==manifest['config']['components'][component],
                'Diagnostic model/input component differs: '+component)
    require(saved['software']['torch']==torch.__version__,'Diagnostic Torch runtime differs')
    reference=make_model(schema,saved['model'])
    require(weights_hash(reference)==saved['model_version'],'Diagnostic source weight hash differs')
    weights,selection=selected_weights(saved,method,diagnostic_rl=method=='bc_rl')
    provenance=dict(checkpoint_path=str(checkpoint.resolve()),checkpoint_sha256=expected_checkpoint_sha256,
        source_identity=saved['identity'],source_manifest_sha256=saved['manifest']['manifest_sha256'],
        source_phase=saved['phase'],selection=selection,
        warning='Diagnostic export only; not a research-selected model or training-resume migration')
    descriptor=_write_snapshot(weights,manifest=manifest,schema=schema,method=method,scope='diagnostic',
                               provenance=provenance,directory=directory)
    require(sha(checkpoint)==expected_checkpoint_sha256,'Diagnostic source changed during export')
    return descriptor


def load_evaluation_snapshot(path,manifest,schema,*,expected_sha256,method,allow_diagnostic=False):
    require(method in ('bc','bc_rl'),'Unknown evaluation method')
    path=Path(path)
    require(sha(path)==expected_sha256,'Evaluation snapshot file changed')
    payload=torch.load(path,map_location='cpu',weights_only=False)
    require(set(payload)==FIELDS and payload['version']==VERSION,'Inference-only payload required')
    require(payload['method']==method,'BC/RL inference role differs')
    require(payload['scope']=='selected' or (allow_diagnostic and payload['scope']=='diagnostic'),
            'Diagnostic snapshots are not allowed in final evaluation')
    require(payload['input_fingerprint']==schema.fingerprint and
            payload['identity']==semantic_identity(manifest,schema),'Evaluation input/method identity differs')
    require(payload['source_sha256']=={k:v for k,v in manifest['source_sha256'].items() if k.startswith('instinct/')},
            'Evaluation implementation source differs')
    require(all(sha(ROOT/name)==expected for name,expected in payload['source_sha256'].items()),
            'Evaluation source files changed after manifest creation')
    require(payload['runtime']==dict(torch=str(torch.__version__),device='cpu',dtype='float32',
                                     cpu_threads=torch.get_num_threads()),'Evaluation runtime/thread profile differs')
    if payload['scope']=='selected':
        require(payload['provenance']['selection']['status']=='selected','Research-selected model required')
    model=make_model(schema,payload['model'])
    require(weights_hash(model)==payload['model_version'],'Evaluation model hash differs')
    require(sha(path)==expected_sha256,'Evaluation snapshot changed during load')
    return model,{k:v for k,v in payload.items() if k!='model'}


class EvaluationPolicy:
    """One replayed public decision -> one normalized legal command, all methods."""
    def __init__(self,method,*,model=None,schema=None):
        require(method in ('original','bc','bc_rl'),'Unknown evaluation method')
        self.method=method
        self.selector=None
        self.last=None
        if method!='original':
            require(model is not None and schema is not None and model.device.type=='cpu','CPU inference model required')
            model.eval().requires_grad_(False)
            self.selector=ModelSelector(model,ObservationInput(schema),stochastic=False)

    def choose(self,observation,*,teacher=None,battle=None,rng_state=None):
        """Model branch is directly usable as the common client's selector callback.

        The caller retains request handling, single-candidate bypass and retries.
        Original teacher additionally needs its reconstructed battle/RNG context.
        """
        if self.method=='original':
            require(teacher is not None and battle is not None and rng_state is not None,
                    'Original teacher battle/RNG context required')
            command,next_rng=call_original(teacher,battle,rng_state)
            self.last=dict(command=command,next_rng=next_rng,logits=None)
        else:
            command=self.selector(observation)
            self.last=self.selector.last
        require(command in observation['legal_actions'],'Evaluation returned a non-candidate command')
        return command

    def __call__(self,state):
        return self.choose(state.visible,teacher=state.teacher,battle=state.battle,rng_state=state.rng_before)
