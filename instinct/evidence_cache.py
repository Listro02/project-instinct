"""Closed-episode verification memo, scoped to this process and exact evidence bytes."""
from collections import OrderedDict
from pathlib import Path

from instinct.fixed_data import freeze, thaw
from instinct.learning_data import digest
from instinct.research import ROOT, sha

ENTRIES = OrderedDict()
MAX_ENTRIES = 4
MAX_FILES_BYTES = 64*1024**2
STATS = dict(hits=0,misses=0,unstable=0)


def signature(directory, context, *, exclude_audit=False):
    directory = Path(directory)
    files = {p.relative_to(directory).as_posix():sha(p) for p in sorted(directory.rglob('*'))
             if p.is_file() and not (exclude_audit and p.relative_to(directory).as_posix() == 'audit.json')}
    # Includes added/deleted files, teams, engine proof, raw protocol and termination evidence.
    code = {p.name:sha(p) for p in sorted((ROOT/'instinct').glob('*')) if p.suffix in ('.py','.cjs')}
    engine = sha(ROOT/'config/showdown.json')
    total = sum(p.stat().st_size for p in directory.rglob('*') if p.is_file())
    return digest(dict(files=files,code=code,engine=engine,context=context)),total


def reuse(directory, context, compute, eligible, *, exclude_audit=False):
    before,size = signature(directory,context,exclude_audit=exclude_audit)
    key = (str(Path(directory).resolve()),before)
    if key in ENTRIES:
        STATS['hits'] += 1;ENTRIES.move_to_end(key)
        return thaw(ENTRIES[key])  # Callers cannot mutate the stored result.
    STATS['misses'] += 1
    result = compute()
    if eligible(result) and size <= MAX_FILES_BYTES:
        after,_ = signature(directory,context,exclude_audit=exclude_audit)
        if before == after:
            while len(ENTRIES) >= MAX_ENTRIES:ENTRIES.popitem(last=False)
            ENTRIES[key] = freeze(result)
        else:
            STATS['unstable'] += 1
            raise ValueError('Evidence changed during verification')
    return result


def clear():
    ENTRIES.clear()
    for key in STATS:STATS[key] = 0
