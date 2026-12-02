"""Persistent cooperative learning control. No Torch import or model loading."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with pending.open('x', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


class TrainingControl:
    def __init__(self, output, phase=None, run_id=None):
        self.output = Path(output).resolve()
        self.directory = self.output / 'control'
        self.state_path = self.directory / 'state.json'
        self.request_path = self.directory / 'stop-request.json'
        self.receipt_path = self.directory / 'pause-receipt.json'
        self.lock_path = self.directory / 'writer.lock'
        self.phase = phase
        self.run_id = run_id or self.output.name
        self.lock = None
        self.state = None
        self.boundary = None

    def __enter__(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = self.lock_path.open('x', encoding='utf-8')
        json.dump(dict(pid=os.getpid(), run_id=self.run_id, created_at=now()), self.lock)
        self.lock.flush()
        return self

    def __exit__(self, *_):
        if self.lock is not None:
            self.lock.close()
            self.lock_path.unlink()

    def start(self, *, resume=False, resume_stopped=False):
        previous = read(self.state_path) if self.state_path.exists() else None
        request = read(self.request_path) if self.request_path.exists() else None
        if previous:
            if previous['run_id'] != self.run_id or previous['phase'] != self.phase:
                raise ValueError('Learning control run/phase differs')
            if not resume:
                raise ValueError('Existing learning control requires --resume')
            if previous['status'] in ('running', 'failed'):
                raise ValueError('Unclean previous execution; inspect evidence before explicit recovery')
        if resume_stopped:
            if not resume or not previous or previous['status'] != 'paused_by_user':
                raise ValueError('--resume-stopped requires a normally paused --resume')
            receipt = read(self.receipt_path)
            if (receipt['run_id'] != self.run_id or not request or
                    receipt['request_id'] != request['request_id'] or
                    receipt['checkpoint_sha256'] != sha(self.output / 'latest.pt')):
                raise ValueError('Pause receipt/request/checkpoint differs; review required')
            request.update(status='resumed', resumed_at=now())
            atomic(self.request_path, request)
        elif (previous and previous['status'] == 'paused_by_user') or (request and request['status'] == 'pending'):
            raise ValueError('Stop request is retained; use --resume --resume-stopped after checking receipt')
        self.state = dict(version='learning-control-1', run_id=self.run_id, phase=self.phase,
                          status='running', pid=os.getpid(), launch_id=uuid.uuid4().hex,
                          started_at=now(), command=sys.argv,
                          previous=previous, updated_at=now())
        # Retain only the immediately previous launch summary, not a nested history.
        if previous:
            self.state['previous'] = {k: v for k, v in previous.items() if k != 'previous'}
        atomic(self.state_path, self.state)

    def should_stop(self, boundary):
        if not self.request_path.exists():
            return False
        request = read(self.request_path)
        if request['run_id'] != self.run_id:
            raise ValueError('Stop request belongs to a different learning run')
        if request['status'] == 'pending':
            self.boundary = boundary
            return True
        return False

    def pause(self, session, checkpoint, boundary=None):
        if session.operation is not None:
            raise ValueError('Unresolved operation cannot be marked as a safe pause')
        request = read(self.request_path)
        if request['run_id'] != self.run_id or request['status'] != 'pending':
            raise ValueError('No matching pending stop request')
        session.save(checkpoint)
        receipt = dict(version='learning-pause-1', run_id=self.run_id, phase=self.phase,
                       request_id=request['request_id'], boundary=boundary or self.boundary,
                       checkpoint=str(Path(checkpoint).resolve()), checkpoint_sha256=sha(checkpoint),
                       operation=None, consumed_seconds=session.elapsed,
                       bc_epoch=session.bc['epoch'], bc_step=session.bc['step'],
                       bc_cursor=session.bc.get('cursor'),
                       rl_pending_stage=(session.rl.get('pending') or {}).get('stage'),
                       rl_pending_steps=(session.rl.get('pending') or {}).get('steps'),
                       rl_event=session.rl['event'], saved_at=now())
        # A receipt exists only after a full checkpoint save succeeded.
        atomic(self.receipt_path, receipt)
        request.update(status='acknowledged', acknowledged_at=now())
        atomic(self.request_path, request)
        self.state.update(status='paused_by_user', receipt=receipt, updated_at=now())
        atomic(self.state_path, self.state)

    def finish(self, session, checkpoint, status='segment_complete'):
        if self.should_stop('after_final_checkpoint_save'):
            self.pause(session, checkpoint)
            return True
        self.state.update(status=status, checkpoint_sha256=sha(checkpoint), operation=session.operation,
                          consumed_seconds=session.elapsed, bc_step=session.bc['step'],
                          bc_epoch=session.bc['epoch'], rl_event=session.rl['event'], updated_at=now())
        atomic(self.state_path, self.state)
        return False

    def fail(self, error):
        if self.state is not None:
            self.state.update(status='failed', error=repr(error), updated_at=now())
            atomic(self.state_path, self.state)


def request_stop(output, reason='user_requested_safe_stop'):
    control = TrainingControl(output)
    state = read(control.state_path)
    if control.request_path.exists():
        old = read(control.request_path)
        if old['run_id'] == state['run_id'] and old['status'] in ('pending', 'acknowledged'):
            return old
    if state['status'] != 'running':
        raise ValueError('Learning is not running; inspect status instead of submitting a new request')
    request = dict(version='learning-stop-request-1', run_id=state['run_id'],
                   request_id=uuid.uuid4().hex, status='pending', reason=reason, requested_at=now())
    atomic(control.request_path, request)
    return request


def status(output):
    control = TrainingControl(output)
    result = dict(state=read(control.state_path) if control.state_path.exists() else None,
                  request=read(control.request_path) if control.request_path.exists() else None,
                  receipt=read(control.receipt_path) if control.receipt_path.exists() else None,
                  writer_lock_exists=control.lock_path.exists(),
                  process_liveness='not_checked; lock/receipt alone do not prove clean process exit')
    if result['receipt']:
        checkpoint = control.output / 'latest.pt'
        result['receipt_matches_latest'] = checkpoint.exists() and sha(checkpoint) == result['receipt']['checkpoint_sha256']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['request-stop', 'status'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--reason', default='user_requested_safe_stop')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / 'work/learning-runs'
    if not args.output.resolve().is_relative_to(root.resolve()):
        parser.error('output must stay under work/learning-runs')
    result = request_stop(args.output, args.reason) if args.command == 'request-stop' else status(args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
