"""G2 minimal real-data XPU BC validation; isolated test weights and no battles."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
BASE=ROOT/'work/learning-runs/gpu-bc-b2110-final-v2-20261125'
DATA=ROOT/'work/learning-runs/input-prep-20261125/data'
ORIGIN=ROOT/'work/learning-runs/input-prep-20261125/after-bc/latest.pt'


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def equal(a,b):
    import torch
    if isinstance(a,torch.Tensor):return isinstance(b,torch.Tensor) and torch.equal(a.cpu(),b.cpu())
    if isinstance(a,dict):return a.keys()==b.keys() and all(equal(a[k],b[k]) for k in a)
    if isinstance(a,(tuple,list)):return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    return a==b


def worker(case):
    import torch
    import torch.nn.functional as F
    from instinct.bc_storage import ShardedBC,file_sha
    from instinct.candidate_model import CandidateTransformer,DeviceEmbedding
    from instinct.learning import LearningSession,weights_hash
    from instinct.learning_resources import memory_snapshot
    from instinct.model_input import InputSchema
    from instinct.research import build_manifest
    assert torch.__version__=='2.11.0+xpu',torch.__version__
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    manifest=build_manifest(verify_runtime=False);schema=InputSchema();folder=BASE/case
    report=dict(case=case,status='running',torch=torch.__version__,script_sha256=file_sha(Path(__file__)),
        source_sha256=manifest['source_sha256'],input_fingerprint=schema.fingerprint,events=[])
    stage='load';start=time.perf_counter()
    def mark(name,**extra):
        nonlocal stage
        stage=name
        mem=memory_snapshot(manifest['method']['limits'])
        if torch.xpu.is_initialized():mem['xpu']=dict(allocated=torch.xpu.memory_allocated(),reserved=torch.xpu.memory_reserved(),
            peak_allocated=torch.xpu.max_memory_allocated(),peak_reserved=torch.xpu.max_memory_reserved())
        report['events'].append(dict(stage=name,seconds=time.perf_counter()-start,memory=mem,**extra))
        write(folder/'result.json',report);print(json.dumps(dict(stage=name,**extra)),flush=True)
    def synchronize(model):
        if model.device.type=='xpu':torch.xpu.synchronize(model.device)
    def timed(fn,model):
        synchronize(model);t=time.perf_counter();v=fn();synchronize(model);return v,time.perf_counter()-t
    def grad_hash(model):
        h=hashlib.sha256()
        for n,p in model.named_parameters():
            h.update(n.encode());h.update(b'none' if p.grad is None else p.grad.detach().cpu().contiguous().numpy().tobytes())
        return h.hexdigest()
    try:
        mark('load')
        saved=torch.load(ORIGIN,map_location='cpu',weights_only=False)
        report['origin']=dict(path=str(ORIGIN.relative_to(ROOT)),sha256=file_sha(ORIGIN),model_version=saved['model_version'],
            mode='weights-only diagnostic start; fresh optimizer/progress/RNG, not a main training resume')
        if case in ('correctness','correctness-teacher'):
            torch.xpu.init();mark('embedding_matrix')
            checks=[]
            for width in (4,32):
                for length in (1,8,9,12,31,32,33):
                    for noncontiguous in (False,True):
                        table=torch.arange(11*width,dtype=torch.float32).reshape(11,width)/100
                        ids=(torch.arange(length)%11 if noncontiguous else torch.zeros(length,dtype=torch.long))
                        if noncontiguous:ids=torch.stack((ids,ids),dim=1)[:,0]
                        cpu=torch.nn.Embedding.from_pretrained(table.clone(),freeze=False)
                        gpu=DeviceEmbedding(11,width).to('xpu');gpu.weight.data.copy_(table.to('xpu'))
                        dx=torch.arange(length*width,dtype=torch.float32).reshape(length,width)/(length*width)
                        a=cpu(ids);b=gpu(ids.to('xpu'))
                        torch.testing.assert_close(a.detach(),b.detach().cpu())
                        a.backward(dx);b.backward(dx.to('xpu'));torch.xpu.synchronize()
                        torch.testing.assert_close(cpu.weight.grad,gpu.weight.grad.cpu(),atol=3e-5,rtol=3e-4)
                        checks.append(dict(width=width,length=length,noncontiguous_ids=noncontiguous))
            report['embedding_checks']=checks;mark('actual_inputs')
            data=ShardedBC(DATA/'train',schema);rows=[data['rows'][i] for i in range(32)]
            short=json.loads((ROOT/'work/accelerator-g1-20261125/inputs/short.json').read_text(encoding='utf-8'))
            long=json.loads((ROOT/'work/accelerator-g1-20261125/inputs/long.json').read_text(encoding='utf-8'))
            samples=[schema.deserialize(r['input']) for r in [short,long,*rows[2:]]]
            cpu=CandidateTransformer(schema).eval();cpu.load_state_dict(saved['model']);del saved
            gpu=copy.deepcopy(cpu).to('xpu');report['actual_checks']=[]
            for count in (1,2,32):
                batch=samples[:count];cpu.zero_grad(set_to_none=True);gpu.zero_grad(set_to_none=True)
                mark('actual_forward_backward',batch=count)
                a=cpu(batch);b=gpu(batch);torch.xpu.synchronize()
                torch.testing.assert_close(a['logits'],b['logits'].cpu(),atol=2e-5,rtol=2e-4)
                target=torch.tensor([r['action'] for r in [short,long,*rows[2:]][:count]]) if case=='correctness-teacher' else torch.zeros(count,dtype=torch.long)
                F.cross_entropy(a['logits'],target).backward();F.cross_entropy(b['logits'],target.to('xpu')).backward();torch.xpu.synchronize()
                errors=[]
                for (n,p),(m,q) in zip(cpu.named_parameters(),gpu.named_parameters()):
                    assert n==m
                    if p.grad is None or q.grad is None:assert p.grad is None and q.grad is None,n
                    else:
                        torch.testing.assert_close(p.grad,q.grad.cpu(),atol=3e-5,rtol=3e-4,msg=lambda msg:n+': '+msg)
                        errors.append(float((p.grad-q.grad.cpu()).abs().max()))
                with torch.no_grad():padded=gpu(batch,extra_padding=7)
                torch.testing.assert_close(b['logits'].detach().cpu(),padded['logits'].cpu(),atol=2e-5,rtol=2e-4)
                probs=b['probabilities'].detach().cpu();mask=b['candidate_mask'].cpu()
                assert bool((probs[mask]==0).all());assert bool(torch.isfinite(probs).all())
                with torch.no_grad():alone=gpu([samples[0]])
                torch.testing.assert_close(b['logits'][0,:len(samples[0].commands)].detach().cpu(),alone['logits'][0].cpu(),atol=2e-5,rtol=2e-4)
                report['actual_checks'].append(dict(batch=count,lengths=[len(s.records) for s in batch],
                    compared_gradient_tensors=len(errors),max_gradient_error=max(errors)))
            report['status']='passed';mark('complete');return 0
        assert json.loads((BASE/'repeat-deterministic/result.json').read_text())['status']=='passed'
        # Scoped diagnostic permission after parity gate, never a global production adoption.
        import instinct.learning as engine
        engine.XPU_BC_VALIDATED=True
        device='cpu' if case.startswith('cpu') else 'xpu'
        if case=='resumed':
            session,seconds=timed(lambda:LearningSession.load(BASE/'xpu'/'middle.pt',manifest,schema=schema),
                type('DeviceOnly',(),{'device':torch.device('xpu:0')})())
            report['load_seconds']=seconds;report['resume_from_step']=session.bc['step']
            assert session.input_cache.byte_count==0
        else:
            session=LearningSession(manifest,schema=schema,device=device);session.model.load_state_dict(saved['model'])
            session.lineage=dict(origin='g2-diagnostic-existing-weights',checkpoint_sha256=file_sha(ORIGIN),
                model_version=saved['model_version'],fresh_optimizer=True)
            _,report['attach_seconds']=timed(lambda:session.set_bc_shards(DATA/'train',DATA/'development'),session.model)
        del saved
        session.artifact_root=ROOT/'work/learning-runs';report['execution']=session.execution_profile()
        report['updates']=[];report['saves']=[];initial_value={n:p.detach().cpu().clone() for n,p in session.model.value.named_parameters()}
        while session.bc['cursor']<len(session.train_data['rows']):
            mark('bc_update',next_step=session.bc['step']+1)
            before_cpu_rng=torch.get_rng_state().clone()
            before_xpu_rng=torch.xpu.get_rng_state().clone() if device=='xpu' else None
            old_dropout=session.dropout_xpu_rng.clone() if device=='xpu' else session.dropout_rng.clone()
            before=session.bc['cursor'];result,seconds=timed(session.advance_bc,session.model)
            assert torch.equal(before_cpu_rng,torch.get_rng_state())
            if device=='xpu':assert torch.equal(before_xpu_rng,torch.xpu.get_rng_state())
            current_dropout=session.dropout_xpu_rng if device=='xpu' else session.dropout_rng
            assert not torch.equal(old_dropout,current_dropout)
            row=dict(result=result,seconds=seconds,step=session.bc['step'],
                indices=session.bc['order'][before:session.bc['cursor']],weights=weights_hash(session.model),gradients=grad_hash(session.model))
            report['updates'].append(row);mark('bc_updated',step=session.bc['step'],update_seconds=seconds)
            _,seconds=timed(lambda:session.save(folder/'latest.pt'),session.model);report['saves'].append(seconds)
            if case=='xpu' and session.bc['step']==2:
                _,report['middle_save_seconds']=timed(lambda:session.save(folder/'middle.pt'),session.model)
        mark('bc_validation')
        rng_cpu=session.dropout_rng.clone();rng_xpu=session.dropout_xpu_rng.clone() if device=='xpu' else None
        version=weights_hash(session.model)
        report['validation'],report['validation_seconds']=timed(session.finish_bc_epoch,session.model)
        assert weights_hash(session.model)==version and torch.equal(session.dropout_rng,rng_cpu)
        if device=='xpu':assert torch.equal(session.dropout_xpu_rng,rng_xpu)
        assert all(torch.equal(p.detach().cpu(),initial_value[n]) for n,p in session.model.value.named_parameters())
        _,seconds=timed(lambda:session.save(folder/'latest.pt'),session.model);report['saves'].append(seconds)
        comparison=dict(model={n:p.detach().cpu() for n,p in session.model.state_dict().items()},
            optimizer=session.bc_opt.state_dict(),bc=session.bc,best_actor=session.best_actor,
            dropout_rng=session.dropout_rng,dropout_xpu_rng=session.dropout_xpu_rng,
            shuffle=session.shuffle.getstate(),python_rng=__import__('random').getstate(),torch_rng=torch.get_rng_state(),
            xpu_rng=torch.xpu.get_rng_state().clone() if device=='xpu' else None,gradients=report['updates'][-1]['gradients'])
        torch.save(comparison,folder/'comparison.pt')
        if case=='resumed':
            previous=torch.load(BASE/'xpu'/'comparison.pt',map_location='cpu',weights_only=False)
            differences=[k for k in comparison if not equal(comparison[k],previous[k])]
            report['resume_differences']=differences
            full=json.loads((BASE/'xpu'/'result.json').read_text(encoding='utf-8'))
            for a,b in zip(full['updates'][2:],report['updates'],strict=True):
                assert a['indices']==b['indices']
            assert not differences,('Cold resume differs',differences)
        report['status']='passed';mark('complete');return 0
    except BaseException as e:
        report.update(status='failed',failed_stage=stage,error_type=type(e).__name__,error=str(e),traceback=traceback.format_exc())
        write(folder/'result.json',report);print(report['traceback'],flush=True);return 1


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--worker');p.add_argument('--case',required=False);p.add_argument('--timeout',type=int,default=240)
    args=p.parse_args()
    if args.worker:raise SystemExit(worker(args.worker))
    assert args.case in ('correctness','correctness-teacher','cpu','cpu-clean','xpu','resumed')
    folder=BASE/args.case;folder.mkdir(parents=True,exist_ok=True)
    assert not (folder/'launcher.json').exists(),'Never overwrite existing diagnostic evidence'
    command=[sys.executable,str(Path(__file__).resolve()),'--worker',args.case];t=time.perf_counter();expired=False
    with (folder/'console.log').open('w',encoding='utf-8') as log:
        proc=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:code=proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:expired=True;proc.kill();code=proc.wait(timeout=15)
    result=dict(command=command,returncode=code,timeout=expired,wall_seconds=time.perf_counter()-t)
    write(folder/'launcher.json',result);print(json.dumps(result),flush=True)
