"""Static poke-env view for the selected Gen 4 move inventory, no battles."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import sys
from enum import Enum
from pathlib import Path

from poke_env.battle import Move
from poke_env.player import SimpleHeuristicsPlayer

ROOT = Path(__file__).resolve().parents[1]


def plain(value):
    if isinstance(value, Enum):
        return value.name.lower()
    if isinstance(value, dict):
        return {str(plain(k)): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        result = [plain(v) for v in value]
        return sorted(result) if isinstance(value, set) else result
    return value


def main():
    engine = json.loads((ROOT / 'work/move-review/engine.json').read_text(encoding='utf-8'))
    attrs = ['id', 'type', 'category', 'base_power', 'accuracy', 'max_pp', 'priority',
             'expected_hits', 'boosts', 'target', 'damage', 'drain', 'heal', 'recoil',
             'crit_ratio', 'secondary', 'self_boost', 'self_switch', 'force_switch',
             'side_condition', 'status', 'volatile_status', 'flags']
    moves = []
    for entry in engine['moves']:
        move = Move(entry['id'], gen=4)
        values, errors = {}, {}
        for attr in attrs:
            try:
                values[attr] = plain(getattr(move, attr))
            except Exception as error:
                errors[attr] = f'{type(error).__name__}: {error}'
        moves.append({'id': entry['id'], 'properties': values, 'property_errors': errors,
                      'entry': plain(move.entry)})
    package_path = Path(sys.modules[Move.__module__].__file__)
    from poke_env.data import GenData
    import poke_env.data
    result = {'python': platform.python_version(), 'platform': platform.platform(),
              'poke_env_version': importlib.metadata.version('poke-env'),
              'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'move_api_file_sha256': hashlib.sha256(package_path.read_bytes()).hexdigest(),
              'gen4_data_sha256': hashlib.sha256(json.dumps(GenData.from_gen(4).moves,
                  sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
              'moves': moves}
    result['teacher_static_lists'] = {
        'entry_hazards': sorted(SimpleHeuristicsPlayer.ENTRY_HAZARDS),
        'anti_hazards': sorted(SimpleHeuristicsPlayer.ANTI_HAZARDS_MOVES),
        'teacher_source_sha256': hashlib.sha256((ROOT / 'instinct/teacher.py').read_bytes()).hexdigest(),
        'inherited_baseline_source_sha256': hashlib.sha256((package_path.parent.parent / 'player/baselines.py').read_bytes()).hexdigest(),
    }
    (ROOT / 'work/move-review/api.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps({'moves': len(moves), 'errors': {m['id']: m['property_errors']
        for m in moves if m['property_errors']}}))


if __name__ == '__main__':
    main()
