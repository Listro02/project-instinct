"""Immutable raw-data artifacts and compact inference snapshots; no feature changes."""
from __future__ import annotations

import copy
import os
from pathlib import Path
import uuid

import torch

from instinct.candidate_model import CandidateTransformer
from instinct.fixed_data import FixedData, thaw
from instinct.learning_data import digest
from instinct.research import require, sha
from instinct.learning_resources import artifact_bytes


def publish(value, target, *, allowance_root=None, allowance_bytes=None, allowance_limits=None):
    """Publish complete content without overwriting an existing immutable name."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / ('.publish-'+uuid.uuid4().hex+'.tmp')
    try:
        # File objects use a stable archive prefix independent of temporary filename.
        with temporary.open('wb') as stream:
            torch.save(value, stream)
        if allowance_root is not None:
            size = artifact_bytes(allowance_root, allowance_limits)
            require(size <= allowance_bytes, 'Immutable artifact exceeds shared storage allowance')
        try:
            os.link(temporary, target)  # Atomic publication, including concurrent writers.
        except FileExistsError:
            return False
        return True
    finally:
        temporary.unlink(missing_ok=True)


class DataArtifacts:
    """Content-addressed data; sealed memory identity and file hashes stay distinct."""
    def __init__(self, directory, fingerprint, *, allowance_root=None, allowance_bytes=None, allowance_limits=None):
        self.directory = Path(directory).resolve()
        self.fingerprint = fingerprint
        self.allowance_root, self.allowance_bytes = allowance_root, allowance_bytes
        self.allowance_limits = allowance_limits

    def put(self, kind, payload, *, expected=None):
        fixed = payload if isinstance(payload, FixedData) else None
        if fixed:
            require(fixed.kind == kind and fixed.fingerprint == self.fingerprint, 'Fixed payload role/input differs')
            content_hash = fixed.content_hash
        else:
            content_hash = digest(dict(version='learning-data-1', kind=kind,
                                       input_fingerprint=self.fingerprint, payload=payload))
        if expected:
            require(content_hash == expected['content_sha256'], 'Fixed raw data changed in memory: '+kind)
            path = Path(expected['absolute_path'])
            require(path.exists(), 'Missing immutable data artifact: '+str(path))
            require(sha(path) == expected['sha256'], 'Immutable data artifact changed: '+str(path))
            return copy.deepcopy(expected)
        path = self.directory / (content_hash+'.pt')
        created = False
        if not path.exists():
            envelope = dict(version='learning-data-1', kind=kind, input_fingerprint=self.fingerprint,
                            payload=thaw(fixed.value) if fixed else payload)
            created = publish(envelope, path, allowance_root=self.allowance_root, allowance_bytes=self.allowance_bytes,
                              allowance_limits=self.allowance_limits)
        descriptor = dict(version='learning-data-ref-1', kind=kind, input_fingerprint=self.fingerprint,
                          content_sha256=content_hash, sha256=sha(path), bytes=path.stat().st_size,
                          absolute_path=str(path))
        if not created:
            # An existing name is not proof of contents. Validate before referencing it.
            self.get(descriptor)
        return descriptor

    def get(self, descriptor):
        require(descriptor['version'] == 'learning-data-ref-1' and descriptor['input_fingerprint'] == self.fingerprint,
                'Data artifact input/version differs')
        path = Path(descriptor['absolute_path'])
        require(path.name == descriptor['content_sha256']+'.pt', 'Invalid data artifact name')
        require(path.exists(), 'Missing immutable data artifact: '+str(path))
        require(path.stat().st_size == descriptor['bytes'] and sha(path) == descriptor['sha256'], 'Data artifact byte hash differs')
        envelope = torch.load(path, map_location='cpu', weights_only=False)
        require(envelope['version'] == 'learning-data-1' and envelope['kind'] == descriptor['kind'] and
                envelope['input_fingerprint'] == self.fingerprint and digest(envelope) == descriptor['content_sha256'],
                'Data artifact logical identity differs')
        return envelope['payload']


def relative_reference(descriptor, checkpoint):
    result = {k:v for k,v in descriptor.items() if k != 'absolute_path'}
    result['path'] = Path(os.path.relpath(descriptor['absolute_path'], Path(checkpoint).resolve().parent)).as_posix()
    return result


def absolute_reference(descriptor, checkpoint):
    result = {k:v for k,v in descriptor.items() if k != 'path'}
    path = Path(descriptor['path'])
    require(not path.is_absolute(), 'Data references must be relative to checkpoint')
    result['absolute_path'] = str((Path(checkpoint).resolve().parent/path).resolve())
    return result


def compact_state(session, checkpoint, full):
    """Replace only raw data with checked references; all mutable state stays inline."""
    root = Path(session.artifact_root).resolve() if session.artifact_root else Path(checkpoint).resolve().parent
    store = DataArtifacts(root/'data-artifacts', session.schema.fingerprint, allowance_root=root,
                          allowance_bytes=session.method['limits']['new_bc_rl_artifacts_limit_gib']*1024**3,
                          allowance_limits=session.method['limits'])
    pins = session._data_pins
    result = dict(full, version='learning-state-2', train_data=None, dev_data=None)
    references = dict(bc={}, rl=[])
    for attribute in ('train_data','dev_data'):
        payload = getattr(session, attribute)
        if payload is not None:
            from instinct.bc_storage import ShardedBC
            if isinstance(payload,ShardedBC):
                payload.verify_files()  # Every save checks every referenced file, including warm-cache runs.
                references['bc'][attribute] = relative_reference(dict(version='bc-shards-ref-1',
                    absolute_path=str(payload.path),sha256=payload.manifest_sha256,
                    logical_sha256=payload['sha256'],input_fingerprint=session.schema.fingerprint),checkpoint)
                result['version'] = 'learning-state-3'
                continue
            descriptor = store.put(attribute, session.fixed_payload(attribute) if hasattr(session, 'fixed_payload') else payload,
                                   expected=pins.get(attribute))
            pins[attribute] = descriptor
            references['bc'][attribute] = relative_reference(descriptor, checkpoint)
    result['rl'] = dict(full['rl'])
    pending = full['rl']['pending']
    if pending is not None:
        if hasattr(session, 'fixed_payload'):
            session.check_fixed_experience()
        else:  # Legacy reference path, including diagnostic comparisons.
            grouped = {cid:[] for cid in pending['episodes']}
            for row in pending['rows']:
                require(row['condition_id'] in grouped, 'Experience without completed condition')
                grouped[row['condition_id']].append(row)
            ordered = [r for cid in pending['episodes'] for r in grouped[cid]]
            require(ordered == pending['rows'], 'Experience order is inconsistent with completed conditions')
        for cid in pending['episodes']:
            key = 'rl_episode:'+cid
            payload = session.fixed_payload(key) if hasattr(session, 'fixed_payload') else dict(condition_id=cid, rows=grouped[cid])
            descriptor = store.put(key, payload, expected=pins.get(key))
            pins[key] = descriptor
            references['rl'].append(relative_reference(descriptor, checkpoint))
        result['rl']['pending'] = {k:v for k,v in pending.items() if k != 'rows'}
        result['rl']['pending']['external_row_count'] = len(pending['rows'])
    result['data_references'] = references
    return result


def restore_data(saved, checkpoint, schema):
    pins = {}
    store = DataArtifacts(Path(checkpoint).parent, schema.fingerprint)
    refs = saved['data_references']
    for attribute in ('train_data','dev_data'):
        ref = refs['bc'].get(attribute)
        if ref is not None:
            descriptor = absolute_reference(ref, checkpoint)
            if descriptor['version']=='bc-shards-ref-1':
                from instinct.bc_storage import ShardedBC
                require(descriptor['input_fingerprint']==schema.fingerprint,'BC input differs')
                payload=ShardedBC(descriptor['absolute_path'],schema,expected_sha256=descriptor['sha256'])
                require(payload['sha256']==descriptor['logical_sha256'],'BC logical identity differs')
                saved[attribute]=payload
                continue
            require(descriptor['kind'] == attribute, 'BC artifact role differs')
            saved[attribute] = store.get(descriptor)
            pins[attribute] = descriptor
    pending = saved['rl']['pending']
    if pending is None:
        require(not refs['rl'], 'Unexpected experience artifacts')
    else:
        require('rows' not in pending and len(refs['rl']) == len(pending['episodes']), 'Missing experience references')
        rows = []
        for cid,ref in zip(pending['episodes'],refs['rl']):
            descriptor = absolute_reference(ref, checkpoint)
            require(descriptor['kind'] == 'rl_episode:'+cid, 'Experience artifact role/order differs')
            payload = store.get(descriptor)
            require(payload['condition_id'] == cid, 'Experience artifact condition differs')
            rows.extend(payload['rows'])
            pins[descriptor['kind']] = descriptor
        require(len(rows) == pending.pop('external_row_count'), 'Missing experience rows')
        pending['rows'] = rows
    return pins


def inference_payload(session):
    from instinct.learning import weights_hash
    require(session.phase == 'rl', 'Inference export requires a BC-selected RL initialization')
    return dict(version='inference-state-1', identity=session.identity, input_fingerprint=session.schema.fingerprint,
                model=session.model.state_dict(), model_version=weights_hash(session.model),
                manifest=session.manifest, phase=session.phase,
                software=dict(torch=torch.__version__, device='cpu', cpu_threads=torch.get_num_threads()))


def export_inference(session, directory):
    payload = inference_payload(session)
    # Includes metadata/source identity so an old same-weight filename is never reused silently.
    name = digest({k:v for k,v in payload.items() if k != 'model'})
    path = Path(directory)/('inference-'+name+'.pt')
    root = Path(session.artifact_root) if session.artifact_root else Path(directory).parent
    if not path.exists():
        publish(payload,path,allowance_root=root,
                allowance_bytes=session.method['limits']['new_bc_rl_artifacts_limit_gib']*1024**3,
                allowance_limits=session.method['limits'])
    # Validate existing or newly published snapshot as a complete immutable payload.
    stored = torch.load(path,map_location='cpu',weights_only=False)
    require({k:v for k,v in stored.items() if k != 'model'} == {k:v for k,v in payload.items() if k != 'model'},
            'Inference snapshot metadata differs')
    require(set(stored['model']) == set(payload['model']) and
            all(torch.equal(stored['model'][k],v) for k,v in payload['model'].items()), 'Inference snapshot weights differ')
    return path


def load_inference(path, manifest, schema, *, expected_sha256):
    from instinct.learning import semantic_identity, weights_hash
    path = Path(path)
    require(sha(path) == expected_sha256, 'Worker inference snapshot changed')
    saved = torch.load(path,map_location='cpu',weights_only=False)  # Exactly one deserialization.
    require(saved['version'] == 'inference-state-1' and saved['phase'] == 'rl', 'Inference snapshot required, not training state')
    require(saved['input_fingerprint'] == schema.fingerprint and saved['identity'] == semantic_identity(manifest,schema),
            'Inference input/method/schedule identity differs')
    for name,expected in saved['manifest']['source_sha256'].items():
        if name.startswith('instinct/'):
            require(manifest['source_sha256'].get(name) == expected, 'Inference implementation source differs: '+name)
    require(saved['software']['torch'] == torch.__version__ and saved['software']['device'] == 'cpu', 'Inference runtime differs')
    torch.set_num_threads(saved['software']['cpu_threads'])
    with torch.random.fork_rng(devices=[]):
        model = CandidateTransformer(schema)
    model.load_state_dict(saved['model'])
    require(weights_hash(model) == saved['model_version'], 'Inference model hash differs')
    return model.eval()
