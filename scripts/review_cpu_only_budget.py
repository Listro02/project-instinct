"""Read-only technical artifact inventory and conditional CPU budget arithmetic."""
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/validation/2026-11-25-cpu-only-budget.json'
GIB = 1024 ** 3


def inventory(path):
    size = count = 0
    skipped = []
    if not path.exists():
        return {'exists': False, 'bytes': 0, 'files': 0, 'gib': 0, 'skipped': []}
    pending = [path]
    while pending:
        current = pending.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                # Do not enter links/reparse points or inspect manuscript artifacts.
                lower = entry.name.lower()
                if (entry.is_symlink() or any(x in lower for x in ('paper', 'manuscript', '원고'))
                        or Path(lower).suffix in {'.doc', '.docx', '.pdf', '.odt'}):
                    skipped.append(str(Path(entry.path).relative_to(ROOT)))
                    continue
                stat = entry.stat(follow_symlinks=False)
                if getattr(stat, 'st_file_attributes', 0) & 0x400:
                    skipped.append(str(Path(entry.path).relative_to(ROOT)))
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    size += stat.st_size
                    count += 1
    return {'exists': True, 'bytes': size, 'files': count, 'gib': size/GIB, 'skipped': skipped}


def read_json(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'))


def main():
    roots = ['work/learning-runs', 'work/research-runs', 'work/accelerator-envs',
             'work/uv-cache', 'work/accelerator-g1-20261125',
             'work/accelerator-g1-remedy-20261125', 'work/gpu-environment-review-20261125']
    sizes = {p: inventory(ROOT / p) for p in roots}
    children = {}
    for parent in ('work/learning-runs', 'work/accelerator-envs'):
        children[parent] = {
            p.name: inventory(p) for p in sorted((ROOT / parent).iterdir())
            if p.is_dir() and not p.is_symlink()
            and not any(x in p.name.lower() for x in ('paper', 'manuscript', '원고'))
        }
    method = read_json('config/research/method-v2.json')
    # Latest main-environment CPU observations. Not B/Torch2.11 timings.
    train_n, dev_n = 10360, 1755  # Prior P5-derived planning counts, not collected totals.
    bc_update_s, bc_eval_s = 62.080747, 41.110  # 10 updates, two 117-row validations.
    # Rounded measured saving cost: 24.270 seconds / 14 checkpoints.
    saves = (train_n + 31)//32 + 2
    epoch = bc_update_s/2 * train_n/148 + bc_eval_s/2*dev_n/117 + saves*(24.270/14)
    prior = read_json('docs/validation/2026-11-25-resource-budget.json')
    e = prior['rl_time']['development24_seconds']
    b = prior['rl_time']['collection8_and_two_passes_seconds']
    # A sensitivity scenario ONLY: later PPO update+save observations replace
    # the old update/save component; collection unchanged is an assumption.
    rl_new_b = 279.68 + 35.543 + 52.783
    old_storage_baseline_gib = 4.45  # Rounded historical inventory used in prior table.
    current = sizes['work/learning-runs']['gib'] + sizes['work/research-runs']['gib']
    result = {
        'measured_at_utc': datetime.now(timezone.utc).isoformat(),
        'command': 'uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/review_cpu_only_budget.py',
        'scope': 'metadata sizes of explicitly listed technical directories; logical bytes, not allocated disk; no manuscript content read; no training or deletion',
        'inventory': sizes, 'children': children,
        'disk_free_gib': shutil.disk_usage(ROOT).free/GIB,
        'current_learning_and_research_runs_gib': current,
        'configured_limits_unchanged': method['limits'],
        'bc_conditional': {
            'assumed_train_decisions': train_n, 'assumed_dev_decisions': dev_n,
            'inputs': {'update10_s': bc_update_s, 'dev117_twice_s': bc_eval_s, 'save14_s': 24.270},
            'seconds_per_epoch': epoch, 'hours_for_epochs': {str(n): epoch*n/3600 for n in (6,10,20,30)},
            'formula': '(62.080747/2)*(10360/148)+(41.110/2)*(1755/117)+(ceil(10360/32)+2)*(24.270/14)',
            'caveats': ['linear extrapolation from small CPU run, not full experiment or upper bound',
                        'not combined with B-environment timings', 'file hashing and lengths may scale differently',
                        'startup/resume, direct combat validation, collection and repeat training runs excluded']},
        'rl_conditional': {
            'prior_cycle_minutes': prior['rl_time']['cycle_minutes'],
            'sensitivity_block8_s': rl_new_b,
            'sensitivity_cycle_minutes': {str(c): (e+c*(7*rl_new_b+e))/60 for c in range(1,6)},
            'caveat': 'not a newly measured end-to-end block: collection timing from prior run plus later update/save timings; includes no new throughput claim'},
        'storage_conditional': {
            'historical_baseline_gib_rounded': old_storage_baseline_gib,
            'historical_five_cycle_total_gib_rounded': 18.76,
            'additional_production_gib_rounded': 18.76-old_storage_baseline_gib,
            'current_plus_same_addition_gib': current+18.76-old_storage_baseline_gib,
            'caveats': ['prior production estimate, no full 140/30/280 battles collected',
                        'extra selected checkpoints, retries, exports and temporary files excluded',
                        'accelerator environments and uv cache are outside training-artifact total']},
        'proposals_not_adopted': {'bc_cumulative_hours': 30, 'rl_cumulative_hours': 6,
            'learning_and_research_runs_total_gib': 35, 'production_new_artifacts_planning_gib': 25,
            'note': 'one BC/RL training lineage only; inspection after first full BC epoch and RL cycle; no config change'},
        'source_sha256': {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in [
            'docs/validation/2026-11-25-resource-budget.json',
            'docs/validation/2026-11-25-input-preparation-check.json',
            'config/research/method-v2.json', 'config/research/run-v2.json',
            'scripts/review_cpu_only_budget.py']},
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in {'children','source_sha256'}}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
