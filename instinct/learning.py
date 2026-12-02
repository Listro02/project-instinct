"""CPU reference BC/PPO and explicit XPU BC; committed-boundary checkpoints."""
from __future__ import annotations

from contextlib import contextmanager
import copy
import hashlib
import math
from pathlib import Path
import random
import shutil
import time

import torch
from torch import nn
import torch.nn.functional as F

from instinct.candidate_model import CandidateTransformer
from instinct.fixed_data import FixedData, freeze, thaw
from instinct.prepared_input import InputCache
from instinct.learning_data import digest, validate_dataset
from instinct.model_input import InputSchema
from instinct.research import require


# G2 found incorrect padded-batch softmax gradients on the installed XPU stack.
# Do not turn this into an unchecked CLI training path while investigating.
XPU_BC_VALIDATED = False


def weights_hash(model):
    h = hashlib.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        h.update(name.encode())
        h.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    return h.hexdigest()


def actor_parameters(model):
    return [p for name, p in model.named_parameters() if not name.startswith('value.')]


def optimizer(parameters, spec):
    return torch.optim.AdamW(parameters, lr=spec['lr'], betas=tuple(spec['betas']),
                             eps=spec['eps'], weight_decay=spec['weight_decay'])


def bc_optimizer(model, spec):
    excluded = set()
    for module_name, module in model.named_modules():
        if isinstance(module, nn.LayerNorm):
            excluded.update(f'{module_name}.{n}' for n, _ in module.named_parameters(recurse=False))
    decay, clean = [], []
    for name, p in model.named_parameters():
        if name.startswith('value.'):
            continue
        (clean if name.endswith('.bias') or name in excluded else decay).append(p)
    return optimizer([dict(params=decay), dict(params=clean, weight_decay=0.0)], spec)


def ppo_objectives(logp, value, old_logp, old_value, reward, epsilon=0.2):
    """No GAE, normalization, entropy/KL/BC extras or value clipping."""
    advantage = (reward - old_value).detach()
    ratio = (logp - old_logp.detach()).exp()
    surrogate = torch.minimum(ratio * advantage, ratio.clamp(1-epsilon, 1+epsilon) * advantage)
    return -surrogate.mean(), F.mse_loss(value, reward.detach()), ratio


def finite_step(loss, optimizers, groups):
    require(bool(torch.isfinite(loss)), 'Nonfinite loss; no optimizer step')
    for opt in optimizers:
        opt.zero_grad(set_to_none=True)
    loss.backward()
    norms = []
    for params in groups:
        # Check all groups before either optimizer changes weights.
        norm = torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
        norms.append(float(norm))
    for opt in optimizers:
        opt.step()
    return norms


def semantic_identity(manifest, schema):
    return digest(dict(input=schema.fingerprint, method=manifest['method'], schedule=manifest['schedule'],
                       teams=[(t['id'], t['sha256']) for t in manifest['teams']], teacher=manifest['config']['teacher']))


class LearningSession:
    """Resumable mini-batch cursor, target data, optimizers, RNG and active-time budget.

    XPU BC is explicit; PPO/rollout device support has its own separate gate.
    Fixed raw data are deeply sealed;
    checkpoints reference them, never cached trainable embeddings or encoder graphs.
    """
    def __init__(self, manifest, *, schema=None, clock=time.monotonic, device='cpu'):
        self.manifest = copy.deepcopy(manifest)
        self.schema = schema or InputSchema()
        self.identity = semantic_identity(manifest, self.schema)
        self.clock, self.started, self.consumed = clock, clock(), 0.0
        requested = torch.device(device)
        require(requested.type in ('cpu', 'xpu'), 'Only CPU and explicit XPU BC are supported')
        require(requested.type == manifest['method'].get('execution', {}).get('device', requested.type),
                'Device differs from adopted execution profile')
        if requested.type == 'xpu':
            require(torch.xpu.is_available(), 'Requested XPU is unavailable; no silent CPU fallback')
            requested = torch.device('xpu', requested.index if requested.index is not None else torch.xpu.current_device())
        self.device = requested
        seeds = manifest['schedule']['learning_seeds']
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(seeds['actor_initialization'])
            self.model = CandidateTransformer(self.schema)
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(seeds['bc_dropout'])
            self.dropout_rng = torch.get_rng_state().clone()
        self.model.to(self.device)
        self.dropout_xpu_rng = (torch.Generator(device=self.device).manual_seed(seeds['bc_dropout']).get_state().clone()
                                if self.device.type == 'xpu' else None)
        self.shuffle = random.Random(seeds['bc_shuffle'])
        self.phase = 'bc'
        self.bc_opt = bc_optimizer(self.model, manifest['method']['bc']['optimizer'])
        self.actor_opt = self.value_opt = None
        self.train_data = self.dev_data = None
        self.bc = dict(epoch=0, step=0, order=[], cursor=0, stats=dict(loss_sum=0.0, n=0),
                       raw_best=math.inf, meaningful_best=math.inf, wait=0, stopped=False, history=[])
        self.best_actor = None
        self.rl = dict(event=0, pending=None, history=[], evaluation=[], best_score=None, best_cycle=None)
        self.best_rl = None
        self.lineage = dict(initialization_seed=seeds['actor_initialization'], origin='untrained')
        self.operation = None
        self.artifact_root = None
        self._data_pins = {}
        self._fixed_data = {}
        self._bc_shards = {}
        self._fixed_pending = self._fixed_rows = self._fixed_spec = None
        self._fixed_episodes = ()
        self._fixed_targets = self._fixed_model_version = None
        self.input_cache = InputCache(self.schema)

    @property
    def method(self):
        return self.manifest['method']

    @property
    def elapsed(self):
        return self.consumed + self.clock() - self.started

    def allow_work(self):
        limit = self.method['limits']['rl_cumulative_seconds' if self.phase == 'rl' else 'bc_training_review_seconds']
        return self.elapsed < limit

    @contextmanager
    def training_randomness(self):
        devices = [self.device.index] if self.device.type == 'xpu' else []
        # Older supported Torch versions reject an explicit device_type=None.
        with torch.random.fork_rng(devices=devices, **({'device_type':'xpu'} if devices else {})):
            torch.set_rng_state(self.dropout_rng)
            if devices:torch.xpu.set_rng_state(self.dropout_xpu_rng, self.device)
            try:
                yield
            finally:
                self.dropout_rng = torch.get_rng_state().clone()
                if devices:self.dropout_xpu_rng = torch.xpu.get_rng_state(self.device).clone()

    def execution_profile(self):
        return dict(device=str(self.device), device_name=torch.xpu.get_device_name(self.device) if self.device.type=='xpu' else 'cpu',
                    torch_commit=torch.version.git_version,
                    embedding_lookup='index_select' if self.device.type=='xpu' else 'native_embedding',
                    deterministic_algorithms=torch.are_deterministic_algorithms_enabled(),
                    deterministic_warn_only=torch.is_deterministic_algorithms_warn_only_enabled())

    def set_bc_data(self, train, development):
        require(self.phase == 'bc' and self.bc['step'] == 0, 'Cannot replace active BC data')
        self.seal_bc_data(train, development)
        self._data_pins.pop('train_data', None)
        self._data_pins.pop('dev_data', None)

    def reset_input_cache(self, *, max_bytes=None):
        """One phase-entry/restore policy; contents and incidental limits never leak."""
        self.input_cache.clear()
        self.input_cache = InputCache(self.schema,max_bytes=max_bytes)

    def seal_bc_data(self, train, development):
        from instinct.bc_storage import ShardedBC
        if isinstance(train, ShardedBC) or isinstance(development, ShardedBC):
            return self.seal_bc_shards(train, development)
        self._bc_shards.clear()
        self.reset_input_cache()
        fixed_train = FixedData.capture('train_data',self.schema.fingerprint,train)
        fixed_dev = FixedData.capture('dev_data',self.schema.fingerprint,development)
        validate_dataset(fixed_train.value, self.schema, 'train',prepare=self.input_cache.prepare)
        validate_dataset(fixed_dev.value, self.schema, 'development',prepare=self.input_cache.prepare)
        train_ids = {s['condition_id'] for s in train['sources']}
        dev_ids = {s['condition_id'] for s in development['sources']}
        allowed_train = {s['id'] for s in self.manifest['schedule']['bc_train']}
        allowed_dev = {s['id'] for s in self.manifest['schedule']['bc_development']}
        require(train_ids <= allowed_train and dev_ids <= allowed_dev and not train_ids & dev_ids, 'BC split leakage')
        for name, fixed in (('train_data', fixed_train), ('dev_data', fixed_dev)):
            self._fixed_data[name] = fixed
            setattr(self, name, fixed.value)

    def set_bc_shards(self, train, development):
        from instinct.bc_storage import ShardedBC
        require(self.phase == 'bc' and self.bc['step'] == 0, 'Cannot replace active BC data')
        values = [v if isinstance(v,ShardedBC) else ShardedBC(v,self.schema) for v in (train,development)]
        self.seal_bc_shards(*values)

    def seal_bc_shards(self, train, development):
        from instinct.bc_storage import ShardedBC
        require(all(isinstance(v,ShardedBC) and v.schema is self.schema for v in (train,development)),
                'Both BC splits must use the same sharded input schema')
        for value,split in ((train,'train'),(development,'development')):
            require(value['split']==split and value['fingerprint']==self.schema.fingerprint,'BC split/input differs')
            value.verify_files()
        allowed_train = {s['id'] for s in self.manifest['schedule']['bc_train']}
        allowed_dev = {s['id'] for s in self.manifest['schedule']['bc_development']}
        require(train.conditions <= allowed_train and development.conditions <= allowed_dev and
                not train.conditions & development.conditions,'BC split leakage')
        self.reset_input_cache(max_bytes=256*1024**2)
        for name,value in (('train_data',train),('dev_data',development)):
            self._fixed_data.pop(name,None);self._data_pins.pop(name,None)
            value.bind_cache(self.input_cache)
            self._bc_shards[name] = value
            setattr(self,name,value)

    def inputs(self, rows):
        return [self.input_cache.prepare(r['input']) for r in rows]

    def fixed_payload(self, kind):
        require(kind in self._fixed_data, 'Missing sealed payload: '+kind)
        fixed = self._fixed_data[kind]
        if kind in ('train_data', 'dev_data'):
            require(getattr(self, kind) is fixed.value, 'Fixed data object replaced: '+kind)
        return fixed

    def check_fixed_bc(self):
        for name in ('train_data', 'dev_data'):
            fixed = self._fixed_data.get(name)
            require(getattr(self, name) is self._bc_shards.get(name, fixed.value if fixed else None), 'Fixed data object replaced: '+name)

    def remember_fixed_experience(self):
        pending = self.rl['pending']
        self._fixed_pending, self._fixed_rows = pending, pending['rows']
        self._fixed_spec, self._fixed_model_version = pending['spec'], pending['model_version']
        self._fixed_episodes = pending['episodes']
        self._fixed_targets = pending.get('targets_sha256')

    def check_fixed_experience(self):
        pending = self.rl['pending']
        require(pending is self._fixed_pending and pending is not None and pending['rows'] is self._fixed_rows and
                pending['spec'] is self._fixed_spec and pending['episodes'] is self._fixed_episodes and
                pending['model_version'] == self._fixed_model_version and
                pending.get('targets_sha256') == self._fixed_targets, 'Fixed experience object/identity replaced')

    def validate_experience_rows(self, condition_id, rows, version):
        for row in rows:
            sample = self.input_cache.prepare(row['input'])
            require(row['condition_id'] == condition_id and row['model_version'] == version, 'Experience source mismatch')
            require(len(sample.commands) >= 2 and type(row['action']) is int and 0 <= row['action'] < len(sample.commands), 'Invalid experience action')
            require(row['reward'] in (-1, 0, 1), 'Invalid terminal return')
            require(all(math.isfinite(row[k]) for k in ('old_logp', 'old_value', 'advantage')), 'Nonfinite old target')
            require(row['old_logp'] <= 0 and math.isclose(row['advantage'], row['reward']-row['old_value'], abs_tol=1e-7), 'Invalid fixed advantage')

    def seal_restored_data(self):
        """Full validation/freezing once at the load boundary, including legacy format."""
        if self.phase=='rl':self.reset_input_cache()
        if self.train_data is not None or self.dev_data is not None:
            # Same split checks as first attachment, without changing resumed progress.
            self.seal_bc_data(self.train_data, self.dev_data)
        pending = self.rl['pending']
        if pending is not None:
            require(pending['spec'] == self.batch_spec(), 'Restored collection schedule differs')
            ids = pending['episodes']
            require(ids == [b['id'] for b in pending['spec']['battles'][:len(ids)]] and len(ids) <= 8,
                    'Restored collection order differs')
            grouped = {cid: [] for cid in ids}
            for row in pending['rows']:
                require(row['condition_id'] in grouped, 'Experience without completed condition')
                grouped[row['condition_id']].append(row)
            require([r for cid in ids for r in grouped[cid]] == pending['rows'], 'Restored experience order differs')
            values = ()
            for cid in ids:
                key = 'rl_episode:'+cid
                fixed = FixedData.capture(key, self.schema.fingerprint, dict(condition_id=cid, rows=grouped[cid]))
                self.validate_experience_rows(cid, fixed.value['rows'], pending['model_version'])
                self._fixed_data[key] = fixed
                values += fixed.value['rows']
            pending['rows'], pending['episodes'], pending['spec'] = values, tuple(ids), freeze(pending['spec'])
            if len(ids) == 8:
                require(bool(values) and digest(values) == pending['targets_sha256'], 'Frozen targets changed at load')
            else:
                require(pending['stage'] == 'collect' and 'targets_sha256' not in pending, 'Invalid partial collection stage')
            self.remember_fixed_experience()
        for kind, descriptor in self._data_pins.items():
            require(self.fixed_payload(kind).content_hash == descriptor['content_sha256'], 'Restored fixed payload identity differs')

    def evaluate_bc(self, rows=None):
        self.check_fixed_bc()
        rows = self.dev_data['rows'] if rows is None else rows
        require(bool(rows), 'Empty evaluation data')
        self.model.eval()
        total, correct = 0.0, 0
        with torch.no_grad():
            for start in range(0, len(rows), self.method['bc']['batch_decisions']):
                batch = rows[start:start+self.method['bc']['batch_decisions']]
                output = self.model(self.inputs(batch))
                targets = torch.tensor([r['action'] for r in batch], device=self.device)
                total += float(F.cross_entropy(output['logits'], targets, reduction='sum'))
                correct += int((output['logits'].argmax(-1) == targets).sum())
        return dict(ce=total/len(rows), accuracy=correct/len(rows), n=len(rows))

    def record_bc_validation(self, result):
        """Raw checkpoint optimum differs from the patience improvement reference."""
        score = result['ce']
        require(math.isfinite(score), 'Nonfinite BC validation')
        state = self.bc
        if score < state['raw_best']:
            state['raw_best'] = score
            self.best_actor = {n: p.detach().cpu().clone() for n, p in self.model.state_dict().items() if not n.startswith('value.')}
        if score < state['meaningful_best'] - self.method['bc']['early_stopping']['min_absolute_improvement']:
            state['meaningful_best'], state['wait'] = score, 0
        else:
            state['wait'] += 1
        state['history'].append(dict(epoch=state['epoch'], step=state['step'], **result,
                                    train_ce=state['stats']['loss_sum']/max(state['stats']['n'], 1)))
        state['stopped'] = (state['epoch'] >= self.method['bc']['max_epochs'] or
                            state['wait'] >= self.method['bc']['early_stopping']['patience'])

    def advance_bc(self):
        require(self.device.type != 'xpu' or XPU_BC_VALIDATED,
                'XPU BC is blocked: G2 softmax/encoder gradient parity failed; review required')
        self.check_fixed_bc()
        require(self.phase == 'bc' and self.train_data is not None, 'BC data not attached')
        require(self.operation is None, 'Unresolved work intent requires review')
        if self.bc['stopped']:
            return 'complete'
        if not self.allow_work():
            return 'budget_exhausted'
        state, cfg = self.bc, self.method['bc']
        rows = self.train_data['rows']
        if not state['order']:
            state['order'] = list(range(len(rows)))
            self.shuffle.shuffle(state['order'])
            state['stats'] = dict(loss_sum=0.0, n=0)
        ids = state['order'][state['cursor']:state['cursor']+cfg['batch_decisions']]
        batch = [rows[i] for i in ids]
        require(bool(batch), 'Invalid BC cursor')
        warmup_steps = math.ceil(len(rows)/cfg['batch_decisions'])
        lr = cfg['optimizer']['lr'] * min((state['step']+1)/warmup_steps, 1)
        for group in self.bc_opt.param_groups:
            group['lr'] = lr
        self.model.train()
        self.operation = dict(kind='bc_update_intent', step=state['step']+1)
        with self.training_randomness():
            output = self.model(self.inputs(batch))
            loss = F.cross_entropy(output['logits'], torch.tensor([r['action'] for r in batch], device=self.device))
            norms = finite_step(loss, [self.bc_opt], [actor_parameters(self.model)])
        state['stats']['loss_sum'] += float(loss.detach())*len(batch)
        state['stats']['n'] += len(batch)
        state['cursor'] += len(batch)
        state['step'] += 1
        self.operation = None
        if state['cursor'] == len(rows):
            # Validation is its own resumable operation if the budget just expired.
            return 'epoch_needs_validation'
        return dict(kind='bc_update', step=state['step'], n=len(batch), lr=lr, gradient_norm=norms[0])

    def finish_bc_epoch(self):
        state = self.bc
        require(self.operation is None, 'Unresolved work intent requires review')
        require(self.phase == 'bc' and state['order'] and state['cursor'] == len(state['order']), 'BC epoch not complete')
        if not self.allow_work():
            return 'budget_exhausted'
        result = self.evaluate_bc()
        state['epoch'] += 1
        self.record_bc_validation(result)
        state['cursor'], state['order'] = 0, []
        return result

    def start_rl(self, *, checkpoint_sha256):
        require(self.device.type == 'cpu', 'XPU PPO/rollout support requires the separate G3 gate')
        self.check_fixed_bc()
        require(self.phase == 'bc' and self.best_actor is not None, 'Validated BC checkpoint required')
        self.model.load_state_dict({**self.model.state_dict(), **self.best_actor})
        nn.init.zeros_(self.model.value.weight)
        nn.init.zeros_(self.model.value.bias)
        self.bc_opt = None
        self.actor_opt = optimizer(actor_parameters(self.model), self.method['rl']['actor_optimizer'])
        self.value_opt = optimizer(self.model.value.parameters(), self.method['rl']['value_optimizer'])
        self.phase = 'rl'
        self.lineage = dict(origin='bc-selected', checkpoint_sha256=checkpoint_sha256,
                            selected_bc_ce=self.bc['raw_best'], selected_actor=weights_hash(self.model),
                            bc_train_sha256=self.train_data['sha256'], bc_development_sha256=self.dev_data['sha256'])
        self.train_data = self.dev_data = None
        self._bc_shards.clear()
        self._fixed_data.pop('train_data', None)
        self._fixed_data.pop('dev_data', None)
        self._data_pins.pop('train_data', None)
        self._data_pins.pop('dev_data', None)
        self.reset_input_cache()
        self.consumed, self.started = 0.0, self.clock()  # New RL allowance, not a resume reset.
        self.model.eval()

    def expected_event(self):
        require(self.phase == 'rl', 'RL session required')
        events = self.manifest['schedule']['rl_events']
        return events[self.rl['event']] if self.rl['event'] < len(events) else None

    def batch_spec(self):
        event = self.expected_event()
        require(event and event['kind'] == 'collect_then_update', 'Evaluation is due before more collection')
        return next(b for b in self.manifest['schedule']['rl_batches'] if
                    (b['cycle'], b['batch']) == (event['cycle'], event['batch']))

    def begin_collection(self):
        require(self.rl['pending'] is None, 'Collection/update already active')
        spec = self.batch_spec()
        self.rl['pending'] = dict(spec=freeze(spec), model_version=weights_hash(self.model),
                                  episodes=(), rows=(), epoch=0, order=[], cursor=0, steps=0,
                                  stats=dict(actor_sum=0.0, value_sum=0.0, n=0), epoch_stats=[], stage='collect')
        self.remember_fixed_experience()

    def attach_experience(self, condition_id, rows, *, normal_completion):
        pending = self.rl['pending']
        require(pending and pending['stage'] == 'collect', 'No active collection')
        self.check_fixed_experience()
        require(weights_hash(self.model) == pending['model_version'], 'Weights changed during collection')
        expected = pending['spec']['battles'][len(pending['episodes'])]['id']
        require(normal_completion and condition_id == expected, 'Incomplete/out-of-order collection cannot update')
        key = 'rl_episode:'+condition_id
        fixed = FixedData.capture(key, self.schema.fingerprint, dict(condition_id=condition_id, rows=rows))
        self.validate_experience_rows(condition_id, fixed.value['rows'], pending['model_version'])
        self._fixed_data[key] = fixed
        pending['episodes'] += (condition_id,)
        pending['rows'] += fixed.value['rows']
        if len(pending['episodes']) == 8:
            require(bool(pending['rows']), 'No trainable decisions in completed batch')
            pending['targets_sha256'] = digest(pending['rows'])
            pending['stage'] = 'verify'
        self.remember_fixed_experience()

    def verify_old_policy(self):
        """Recompute unchanged collection probabilities before the first update."""
        pending = self.rl['pending']
        require(pending and pending['stage'] == 'verify', 'Collection not complete')
        self.check_fixed_experience()
        require(weights_hash(self.model) == pending['model_version'], 'Collection model changed')
        self.model.eval()
        max_error = 0.0
        with torch.no_grad():
            for row in pending['rows']:
                output = self.model(self.inputs([row]))
                logp = output['logits'].log_softmax(-1)[0, row['action']]
                error = abs(float(logp)-row['old_logp'])
                require(error < 2e-5 and abs(float(output['value'][0])-row['old_value']) < 2e-5,
                        'Stored behavior probabilities/baseline differ from collection model')
                max_error = max(max_error, error)
        pending.update(stage='update', max_old_logp_error=max_error)

    def advance_rl(self):
        pending, cfg = self.rl['pending'], self.method['rl']
        require(pending and pending['stage'] == 'update', 'Verified complete collection required')
        require(self.operation is None, 'Unresolved work intent requires review')
        if not self.allow_work():
            return 'budget_exhausted'
        self.check_fixed_experience()
        if not pending['order']:
            pending['order'] = list(range(len(pending['rows'])))
            random.Random(pending['spec']['shuffle_seeds'][pending['epoch']]).shuffle(pending['order'])
        ids = pending['order'][pending['cursor']:pending['cursor']+cfg['batch_decisions']]
        batch = [pending['rows'][i] for i in ids]
        require(bool(batch), 'Invalid PPO cursor')
        self.model.eval()  # Gradients remain enabled; dropout remains OFF.
        output = self.model(self.inputs(batch))
        indices = torch.tensor([r['action'] for r in batch])
        logp = output['logits'].log_softmax(-1).gather(1, indices[:, None]).squeeze(1)
        old_logp, old_value, reward = [torch.tensor([r[k] for r in batch], dtype=torch.float32) for k in ('old_logp', 'old_value', 'reward')]
        actor_loss, value_loss, ratio = ppo_objectives(logp, output['value'], old_logp, old_value, reward, cfg['epsilon'])
        self.operation = dict(kind='ppo_update_intent', step=pending['steps']+1)
        norms = finite_step(actor_loss+value_loss, [self.actor_opt, self.value_opt],
                            [actor_parameters(self.model), list(self.model.value.parameters())])
        pending['cursor'] += len(batch)
        pending['steps'] += 1
        self.operation = None
        stats = pending['stats']
        stats['actor_sum'] += float(actor_loss.detach())*len(batch)
        stats['value_sum'] += float(value_loss.detach())*len(batch)
        stats['n'] += len(batch)
        result = dict(kind='ppo_update', n=len(batch), actor_loss=float(actor_loss.detach()), value_loss=float(value_loss.detach()),
                      ratio_mean=float(ratio.detach().mean()), actor_gradient_norm=norms[0], value_gradient_norm=norms[1])
        if pending['cursor'] == len(pending['rows']):
            pending['epoch_stats'].append(dict(actor_loss=stats['actor_sum']/stats['n'], value_loss=stats['value_sum']/stats['n'], n=stats['n']))
            pending['epoch'] += 1
            pending['order'], pending['cursor'] = [], 0
            pending['stats'] = dict(actor_sum=0.0, value_sum=0.0, n=0)
            if pending['epoch'] == 2:
                pending['stage'] = 'complete'
                self.rl['history'].append(dict(checkpoint=pending['spec']['checkpoint_out'],
                    steps=pending['steps'], decisions=len(pending['rows']), targets_sha256=pending['targets_sha256'],
                    model_version_in=pending['model_version'], model_version_out=weights_hash(self.model), epochs=pending['epoch_stats']))
                self.rl['event'] += 1
                self.rl['pending'] = None
                for key in [k for k in self._fixed_data if k.startswith('rl_episode:')]:
                    del self._fixed_data[key]
                self._fixed_pending = self._fixed_rows = self._fixed_spec = None
                self._fixed_episodes = ()
                self._fixed_targets = self._fixed_model_version = None
                self.input_cache.clear()
        return result

    def record_development(self, results):
        event = self.expected_event()
        require(event and event['kind'] == 'evaluate' and self.rl['pending'] is None, 'Development not due')
        expected = self.manifest['schedule']['development_combat']
        by_id = {r['condition_id']: r for r in results}
        count = len(expected)
        require(count > 0 and len(results) == len(by_id) == count and set(by_id) == {c['id'] for c in expected}, 'Incomplete/duplicate development round')
        for condition in expected:
            row = by_id[condition['id']]
            require(row['normal_completion'] and row['outcome'] in ('win', 'loss', 'tie'), 'Incomplete development result')
            require(row['seeds'] == condition['seeds'] and row['model_version'] == weights_hash(self.model), 'Development condition/model drift')
        wins = sum(r['outcome'] == 'win' for r in results)
        losses = sum(r['outcome'] == 'loss' for r in results)
        score = (wins-losses)/count
        # The adopted schedule names evaluation endpoints by checkpoint, not cycle.
        cycle = next((b['cycle'] for b in self.manifest['schedule']['rl_batches']
                      if b['checkpoint_out'] == event['checkpoint']), 0)
        record = dict(cycle=cycle, checkpoint=event['checkpoint'], wins=wins, losses=losses,
                      draws=count-wins-losses, mean_return=score, results=copy.deepcopy(results))
        self.rl['evaluation'].append(record)
        if cycle > 0 and (self.rl['best_score'] is None or score > self.rl['best_score']):
            self.rl['best_score'], self.rl['best_cycle'] = score, cycle
            self.best_rl = copy.deepcopy(self.model.state_dict())
        self.rl['event'] += 1
        return record

    def state(self, *, include_raw_data=True):
        if self.device.type=='xpu':torch.xpu.synchronize(self.device)
        self.check_fixed_bc()
        require(not include_raw_data or not self._bc_shards, 'Sharded data require compact save(), not a full raw state export')
        rl = dict(self.rl)
        if rl['pending'] is not None:
            self.check_fixed_experience()
            rl['pending'] = dict(rl['pending'], spec=thaw(rl['pending']['spec']), episodes=list(rl['pending']['episodes']))
            if include_raw_data:
                rl['pending']['rows'] = thaw(rl['pending']['rows'])
        return dict(version='learning-state-1', identity=self.identity, input_fingerprint=self.schema.fingerprint,
                    manifest=self.manifest, model=self.model.state_dict(), model_version=weights_hash(self.model),
                    phase=self.phase, bc=self.bc, rl=rl, best_actor=self.best_actor, best_rl=self.best_rl,
                    train_data=thaw(self.train_data) if include_raw_data else self.train_data,
                    dev_data=thaw(self.dev_data) if include_raw_data else self.dev_data, lineage=self.lineage,
                    bc_optimizer=self.bc_opt.state_dict() if self.bc_opt else None,
                    actor_optimizer=self.actor_opt.state_dict() if self.actor_opt else None,
                    value_optimizer=self.value_opt.state_dict() if self.value_opt else None,
                    dropout_rng=self.dropout_rng, dropout_xpu_rng=self.dropout_xpu_rng,
                    xpu_rng=torch.xpu.get_rng_state(self.device).clone() if self.device.type=='xpu' else None,
                    execution=self.execution_profile(), shuffle_rng=self.shuffle.getstate(),
                    python_rng=random.getstate(), torch_rng=torch.get_rng_state(),
                    consumed_seconds=self.elapsed, operation=self.operation,
                    artifact_root=str(self.artifact_root) if self.artifact_root else None,
                    software=dict(torch=torch.__version__, device=str(self.device), cpu_threads=torch.get_num_threads()))

    def save(self, path):
        from instinct.checkpoint_storage import compact_state
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        from instinct.learning_resources import artifact_bytes
        # Includes pending writes and both configured production artifact roots.
        artifact_root = Path(self.artifact_root) if self.artifact_root else path.parent
        require(path.resolve().is_relative_to(artifact_root.resolve()), 'Checkpoint outside its artifact allowance root')
        total = artifact_bytes(artifact_root, self.method['limits'])
        allowance = self.method['limits']['new_bc_rl_artifacts_limit_gib']*1024**3
        require(total < allowance, 'Artifact storage allowance exhausted')
        require(shutil.disk_usage(path.parent).free > sum(p.numel()*p.element_size() for p in self.model.parameters())*4,
                'Insufficient free storage for atomic checkpoint')
        pending = path.with_suffix(path.suffix+'.tmp')
        state = compact_state(self, path, self.state(include_raw_data=False))
        total = artifact_bytes(artifact_root, self.method['limits'])
        torch.save(state, pending)
        if total + pending.stat().st_size > allowance:
            pending.unlink()
            raise ValueError('Checkpoint exceeds artifact allowance; previous checkpoint preserved')
        pending.replace(path)

    def export_inference(self, directory):
        from instinct.checkpoint_storage import export_inference
        return export_inference(self, directory)

    @classmethod
    def load(cls, path, manifest, *, schema=None, clock=time.monotonic, restore_rng=True, device=None):
        # Only locally produced checkpoints are supported; pickle is not an interchange format.
        saved = torch.load(path, map_location='cpu', weights_only=False)
        saved_device = torch.device(saved['software'].get('device', 'cpu'))
        if device is not None:
            requested = torch.device(device)
            if requested.type=='xpu' and requested.index is None:requested=torch.device('xpu',torch.xpu.current_device())
            require(requested==saved_device,'Resume device differs; explicit migration is required')
        session = cls(manifest, schema=schema, clock=clock, device=saved_device)
        require(session.device.type=='cpu' or saved['phase']=='bc', 'XPU PPO resume requires G3')
        if saved_device.type=='xpu':
            require(saved.get('execution')==session.execution_profile(), 'Checkpoint XPU execution profile differs')
            require(isinstance(saved.get('dropout_xpu_rng'),torch.Tensor) and isinstance(saved.get('xpu_rng'),torch.Tensor),
                    'Checkpoint lacks XPU RNG state')
            session.dropout_xpu_rng = saved['dropout_xpu_rng'].clone()
        require(saved['version'] in {'learning-state-1','learning-state-2','learning-state-3'} and saved['identity'] == session.identity and
                saved['input_fingerprint'] == session.schema.fingerprint, 'Checkpoint input/method/schedule identity differs')
        for name, expected in saved['manifest']['source_sha256'].items():
            if name.startswith('instinct/'):
                require(manifest['source_sha256'].get(name) == expected, 'Checkpoint implementation source differs: '+name)
        require(saved['software']['torch'] == torch.__version__ and saved['software']['cpu_threads'] == torch.get_num_threads(),
                'Checkpoint runtime/thread setting differs')
        if saved['version'] in {'learning-state-2','learning-state-3'}:
            from instinct.checkpoint_storage import restore_data
            session._data_pins = restore_data(saved, path, session.schema)
        session.model.load_state_dict(saved['model'])
        require(weights_hash(session.model) == saved['model_version'], 'Checkpoint model hash differs')
        for name in ('phase', 'bc', 'rl', 'best_actor', 'best_rl', 'train_data', 'dev_data', 'lineage', 'dropout_rng', 'operation'):
            setattr(session, name, saved[name])
        session.seal_restored_data()
        session.shuffle.setstate(saved['shuffle_rng'])
        session.artifact_root = saved.get('artifact_root')
        session.consumed, session.started = saved['consumed_seconds'], clock()
        if session.phase == 'bc':
            session.bc_opt.load_state_dict(saved['bc_optimizer'])
        else:
            session.bc_opt = None
            session.actor_opt = optimizer(actor_parameters(session.model), session.method['rl']['actor_optimizer'])
            session.value_opt = optimizer(session.model.value.parameters(), session.method['rl']['value_optimizer'])
            session.actor_opt.load_state_dict(saved['actor_optimizer'])
            session.value_opt.load_state_dict(saved['value_optimizer'])
        if restore_rng:
            random.setstate(saved['python_rng'])
            torch.set_rng_state(saved['torch_rng'])
            if session.device.type=='xpu':torch.xpu.set_rng_state(saved['xpu_rng'],session.device)
        session.model.eval()
        return session
