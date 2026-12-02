"""Parse real pinned-engine fixture requests with installed poke-env; no connection."""
from __future__ import annotations

import hashlib
import json
import logging
import platform
from importlib.metadata import version
from pathlib import Path

from poke_env.battle import Battle, Move

ROOT = Path(__file__).resolve().parents[1]
fixture = ROOT / 'work/action-review/2026-11-21-struggle-requests.json'
data = json.loads(fixture.read_text(encoding='utf-8'))
results = {}
for name, scene in data['cases'].items():
    battle = Battle(f'battle-gen4ou-struggle-{name}', 'probe_p1', logging.getLogger('struggle-probe'), gen=4)
    battle.parse_request(scene['request'])
    orders = battle.valid_orders
    results[name] = {
        'available_moves': [m.id for m in battle.available_moves],
        'switch_count': len(battle.available_switches),
        'candidate_count': len(orders),
        'move_candidates': [str(o) for o in orders if isinstance(o.order, Move)],
        'switch_candidates': [str(o) for o in orders if not isinstance(o.order, Move)],
        'original_owned_moves': list(battle.active_pokemon.moves),
        'struggle_object_metadata': [dict(type=m.type.name, base_power=m.base_power,
                                           accuracy=m.accuracy, raw_accuracy=m.entry.get('accuracy'),
                                           current_pp=m.current_pp, max_pp=m.max_pp, recoil=m.recoil)
                                     for m in battle.available_moves if m.id == 'struggle'],
    }
checks = {
    'installed_version_matches_pin': version('poke-env') == '0.16.1',
    'struggle_uses_regular_move_order': results['struggle_with_switches']['move_candidates'] == ['/choose move struggle'],
    'struggle_is_not_in_original_owned_slots': 'struggle' not in results['struggle_with_switches']['original_owned_moves'],
    'one_struggle_plus_five_switches': results['struggle_with_switches']['candidate_count'] == 6 and results['struggle_with_switches']['switch_count'] == 5,
    'struggle_only_when_no_switches': results['struggle_only']['candidate_count'] == 1 and results['struggle_only']['move_candidates'] == ['/choose move struggle'],
    'normal_request_does_not_offer_struggle': 'struggle' not in results['normal']['available_moves'],
}
if not all(checks.values()):
    raise RuntimeError(json.dumps(checks))
report = {
    'schema_version': 1, 'date': '2026-11-21',
    'scope': 'Pinned Showdown in-memory request generation + installed poke-env parsing/order serialization; not a live battle or learned policy test',
    'commands': ['node scripts/review-struggle-interface.cjs', 'uv run --cache-dir work/uv-cache --all-extras --locked --no-sync python scripts/review_struggle_interface.py'],
    'provenance': {'engine': data['provenance'], 'fixture_sha256': hashlib.sha256(fixture.read_bytes()).hexdigest(),
                   'python_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   'python': platform.python_version(), 'poke_env': version('poke-env')},
    'engine_checks': data['checks'], 'client_checks': checks, 'cases': results,
    'not_tested': ['live client-server exchange', 'combat outcomes', 'training', 'special-move feature encoder', 'Struggle recoil or typeless mechanics'],
}
dest = ROOT / 'docs/validation/2026-11-21-struggle-interface-review.json'
dest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'report': str(dest.relative_to(ROOT)), 'engine_checks': len(data['checks']),
                  'client_checks': len(checks), 'cases': results}, ensure_ascii=False, indent=2))
