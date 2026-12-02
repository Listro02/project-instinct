"""P4 bounded local validation. No server, new battles, full BC or live PPO."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
import torch
from instinct.learning import LearningSession, weights_hash
from instinct.learning_data import digest, export_bc
from instinct.learning_resources import memory_snapshot
from instinct.model_input import InputSchema
from instinct.observation_input import ObservationInput
from instinct.research import build_manifest, sha
from test_model_pipeline import fixture_observations


def run():
    torch.set_num_threads(2)
    output = ROOT/'work/p4-validation'
    output.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    (output/'tests.txt').write_text(process.stdout+'\n'+process.stderr,encoding='utf-8')
    if process.returncode:
        raise RuntimeError(process.stderr[-10000:])
    count = int(re.search(r'Ran (\d+) tests',process.stderr).group(1))
    manifest, schema = build_manifest(), InputSchema()
    previous = json.loads((ROOT/'docs/validation/2026-11-25-input-v2-check.json').read_text(encoding='utf-8'))
    preserved = {**previous['original_artifacts_sha256'], **previous['generated_sha256']}
    assert all(sha(ROOT/p) == h for p,h in preserved.items())
    # Existing original-teacher P2 source; no final teams or new episodes.
    episode = ROOT/'work/research-runs/20261124-231753-69784da2/episode-0001-attempt-1'
    train = export_bc(manifest,[episode],'train',schema=schema)
    repeated = export_bc(manifest,[episode],'train',schema=schema)
    assert train == repeated
    (output/'actual-bc.json').write_text(json.dumps(train,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    # API-only development fixture is attached but NEVER used for model selection.
    # Actual held-out-team collection/BC validation and live games belong to P5.
    adapter = ObservationInput(schema)
    condition = manifest['schedule']['bc_development'][0]
    development = dict(version='bc-data-1', split='development', fingerprint=schema.fingerprint,
                       purpose='P4_fixture_not_actual_teacher_validation', sources=[dict(condition_id=condition['id'])], rows=[])
    for i,obs in enumerate(fixture_observations()[:2]):
        development['rows'].append(dict(input=schema.serialize(adapter(obs)),action=0,player='p1',decision_id=str(i),condition_id=condition['id']))
    development['sha256'] = digest(development)
    session = LearningSession(manifest,schema=schema)
    session.set_bc_data(train,development)
    before = {n:p.detach().clone() for n,p in session.model.named_parameters()}
    started = time.monotonic()
    update = session.advance_bc()
    update_wall = time.monotonic()-started
    changed = [n for n,p in session.model.named_parameters() if not torch.equal(before[n],p)]
    groups = ['categories.','states.','references.','projections.','layers.','score.']
    assert all(any(n.startswith(prefix) for n in changed) for prefix in groups)
    assert not any(n.startswith('value.') for n in changed)
    path = output/'actual-diagnostic-latest.pt'
    session.save(path)
    restored = LearningSession.load(path,manifest,schema=schema)
    assert weights_hash(restored.model) == weights_hash(session.model)
    assert restored.bc['cursor'] == session.bc['cursor'] == 32
    assert torch.equal(restored.dropout_rng,session.dropout_rng)
    result = dict(date='2026-11-25',stage='P4',status='passed_cpu_local_learning_and_resume',
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/check_learning.py',
        test_command=command,tests_passed=count,new_p4_tests=18,
        original_input_and_historical_artifacts_preserved=len(preserved),preserved_sha256=preserved,
        active_input_profile='config/research/run-v2.json',input_fingerprint=schema.fingerprint,
        manifest_sha256=manifest['manifest_sha256'],source_sha256=manifest['source_sha256'],versions=manifest['versions'],
        platform=platform.platform(),cpu_threads=torch.get_num_threads(),device='cpu',
        actual_source=dict(directory=str(episode.relative_to(ROOT)),condition=train['sources'][0]['condition_id'],
                           episode_sources=train['sources'][0]['sha256'],eligible_bc_samples=len(train['rows']),
                           deterministic_reexport=True,dataset_sha256=train['sha256']),
        actual_update=dict(**update,wall_seconds_diagnostic_only=update_wall,changed_parameter_tensors=len(changed),
                           changed_actor_groups=groups,value_unchanged=True,optimizer_steps=1,
                           checkpoint=str(path.relative_to(ROOT)),checkpoint_sha256=sha(path),checkpoint_bytes=path.stat().st_size,
                           restore_exact_weights_cursor_dropout_rng=True,development_not_evaluated=True),
        checks=dict(bc_masked_mean_CE_and_equal_weight=True,bc_warmup_decay_validation_early_stop=True,
                    bc_mid_minibatch_resume_exact=True,bc_to_rl_actor_only_new_optimizers_zero_value=True,
                    ppo_clip_numeric_examples=True,policy_value_gradient_separation=True,
                    frozen_behavior_targets_initial_ratio_one=True,ppo_two_epochs_last_small_batch_resume_exact=True,
                    collection_control_three_then_five_unique_roles=True,worker_checkpoint_selector=True,
                    no_update_evaluation_and_24_condition_selection=True,storage_failure_preserves_checkpoint=True,
                    cumulative_budget_resume_no_reset=True,normal_completed_RL_only_rejection_chain=True),
        resource_snapshot=memory_snapshot(manifest['method']['limits']),
        activity=dict(new_battles=0,actual_bc_optimizer_steps=1,local_fixture_optimizer_updates=True,
                      live_PPO_collection=False,full_BC_training=False,performance_benchmark=False),
        remaining=['P5 real held-out-team data and short BC/checkpoint to live eight-game/two-epoch PPO integration',
                   'P5 actual engine/model evaluation/resume/time-memory-storage checks across complete pipeline',
                   'XPU full-model/training gate; CPU remains the only verified reference',
                   'V final evaluation protocol, full research collection/training and measured battle performance'],
        boundaries=['Synthetic terminal/control fixtures are not newly completed Pokemon battles.',
                    'The actual BC update is a diagnostic, not a selected research checkpoint or convergence result.',
                    'Resume is at committed game/mini-batch boundaries; unresolved in-flight intents halt for review.',
                    'Memory targets are guidance; shared CLI artifact allowance and cumulative work-time gates are enforced.',
                    'Live server callback and watchdog are connected in code; the complete live learning path awaits P5.'])
    result['source_sha256']['scripts/check_learning.py'] = sha(Path(__file__))
    (ROOT/'docs/validation/2026-11-25-p4-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['status','tests_passed','new_p4_tests','original_input_and_historical_artifacts_preserved','actual_source','actual_update','remaining']},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    run()
