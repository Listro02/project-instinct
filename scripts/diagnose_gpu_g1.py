"""G1 isolated GPU diagnosis with existing weights; no optimizer or battles."""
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
import zlib

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import torch.nn.functional as F
from instinct.bc_storage import ShardedBC,file_sha
from instinct.candidate_model import CandidateTransformer
from instinct.learning import weights_hash
from instinct.learning_resources import memory_snapshot
from instinct.model_input import InputSchema

BASE=ROOT/'work/accelerator-g1-20261125'
WEIGHTS=ROOT/'work/learning-runs/input-prep-20261125/after-bc/latest.pt'


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def prepare():
    BASE.mkdir(parents=True,exist_ok=True);schema=InputSchema()
    path=ROOT/'work/learning-runs/input-prep-20261125/data/train'
    data=ShardedBC(path,schema);items=[]
    for i,entry in enumerate(data.index):
        with data.local(data.manifest['shards'][entry['shard']]['path']).open('rb') as stream:
            stream.seek(entry['offset']);raw=zlib.decompress(stream.read(entry['length']))
        assert hashlib.sha256(raw).hexdigest()==entry['sha256']
        row=json.loads(raw);items.append((len(row['input']['records']),i,row))
    chosen={}
    for role,item in (('short',min(items,key=lambda r:(r[0],r[1]))),('long',max(items,key=lambda r:(r[0],-r[1])))):
        length,index,row=item;schema.deserialize(row['input'])
        target=BASE/'inputs'/(role+'.json')
        if target.exists():assert json.loads(target.read_text(encoding='utf-8'))==row
        else:write(target,row)
        chosen[role]=dict(path=str(target.relative_to(ROOT)),sha256=file_sha(target),index=index,records=length,
            candidates=len(row['input']['commands']),condition=row['condition_id'],decision=row['decision_id'])
    metadata=dict(status='prepared_diagnostic_only',weights=str(WEIGHTS.relative_to(ROOT)),weights_sha256=file_sha(WEIGHTS),
        input_fingerprint=schema.fingerprint,inputs=chosen,source_sha256={p.relative_to(ROOT).as_posix():file_sha(p)
            for p in (ROOT/'instinct').glob('*') if p.suffix in ('.py','.cjs')},
        torch=torch.__version__,python=sys.version,script_sha256=file_sha(Path(__file__)),
        no_optimizer_steps=True,no_battles=True)
    write(BASE/'inputs.json',metadata);print(json.dumps(chosen),flush=True)


def heads(model,samples,hidden):
    # Same tensor operations and candidate order as CandidateTransformer.forward.
    positions=[{r.fields['self_ref'].value:i for i,r in enumerate(s.records)} for s in samples]
    count=max(len(s.commands) for s in samples)
    candidate_positions=[[pos[r] for r in s.action_refs]+[0]*(count-len(s.commands)) for s,pos in zip(samples,positions)]
    candidate_mask=model.tensor([[j>=len(s.commands) for j in range(count)] for s in samples],dtype=torch.bool)
    selected=hidden.gather(1,model.tensor(candidate_positions)[...,None].expand(-1,-1,128))
    logits=model.score(selected).squeeze(-1).masked_fill(candidate_mask,float('-inf'))
    context_positions=[[positions[b][s.registry['CONTEXT'][0]]] for b,s in enumerate(samples)]
    context=hidden.gather(1,model.tensor(context_positions)[...,None].expand(-1,-1,128)).squeeze(1)
    return dict(logits=logits,probabilities=logits.softmax(-1),value=model.value(context.detach()).squeeze(-1))


def worker(case,selection):
    torch.set_num_threads(2);folder=BASE/(case+'-'+selection);folder.mkdir(parents=True,exist_ok=True)
    limits=json.loads((ROOT/'config/research/method-v2.json').read_text(encoding='utf-8'))['limits']
    report=dict(case=case,selection=selection,status='running',steps=[],no_optimizer_steps=True,
        script_sha256=file_sha(Path(__file__)))
    initialized=False;current='start';started=time.perf_counter()
    def mark(name,done=False):
        nonlocal current
        current=name
        row=dict(stage=name,done=done,seconds=time.perf_counter()-started,memory=memory_snapshot(limits))
        if initialized:
            try:row['xpu_memory']=dict(allocated=torch.xpu.memory_allocated(),reserved=torch.xpu.memory_reserved(),
                peak_allocated=torch.xpu.max_memory_allocated(),peak_reserved=torch.xpu.max_memory_reserved())
            except Exception as e:row['xpu_stats_error']=str(e)
        report['steps'].append(row);write(folder/'result.json',report)
        print(json.dumps(dict(stage=name,done=done)),flush=True)
    try:
        mark('load_cpu_weights_and_input')
        meta=json.loads((BASE/'inputs.json').read_text(encoding='utf-8'));schema=InputSchema()
        assert file_sha(WEIGHTS)==meta['weights_sha256']
        saved=torch.load(WEIGHTS,map_location='cpu',weights_only=False)
        assert saved['input_fingerprint']==schema.fingerprint
        for n,h in saved['manifest']['source_sha256'].items():
            if n.startswith('instinct/'):assert file_sha(ROOT/n)==h,n
        cpu=CandidateTransformer(schema).eval();cpu.load_state_dict(saved['model'])
        assert weights_hash(cpu)==saved['model_version'];report['model_version']=saved['model_version']
        roles=['short','long'] if selection=='pair' else [selection]
        rows=[json.loads((ROOT/meta['inputs'][r]['path']).read_text(encoding='utf-8')) for r in roles]
        samples=[schema.deserialize(r['input']) for r in rows]
        report['records']=[len(s.records) for s in samples];report['candidates']=[len(s.commands) for s in samples]
        del saved;mark('load_cpu_weights_and_input',True)
        gradient=case in ('grad','staged-grad','cpu-encoded-grad','anomaly-grad')
        with torch.set_grad_enabled(gradient):
            reference=cpu(samples)
            if gradient:
                cpu_loss=F.cross_entropy(reference['logits'],torch.tensor([r['action'] for r in rows]));cpu_loss.backward()
        mark('xpu_initialize')
        assert torch.xpu.is_available(),'XPU unavailable'
        torch.xpu.init();initialized=True
        report['device']=torch.xpu.get_device_name(0)
        report['mha_fastpath']=torch.backends.mha.get_fastpath_enabled()
        report['environment']={k:os.environ.get(k) for k in ('SYCL_CACHE_DIR','ONEAPI_DEVICE_SELECTOR','SYCL_DEVICE_FILTER','ZE_AFFINITY_MASK')}
        mark('xpu_initialize',True)
        mark('model_transfer');gpu=copy.deepcopy(cpu).to('xpu').eval();gpu.zero_grad(set_to_none=True)
        torch.xpu.synchronize();torch.xpu.reset_peak_memory_stats();mark('model_transfer',True)
        if case=='embedding-grad':
            report['embedding_checks']=[]
            for kind,specs in schema.layouts.items():
                records=[r for s in samples for r in s.records if r.kind==kind]
                if not records:continue
                for spec in specs:
                    key=cpu.field_key(kind,spec['name']);ids=[r.fields[spec['name']].state for r in records]
                    assert all(0<=v<3 for v in ids)
                    report['embedding_current']=dict(field=key,indices=ids,weight_shape=list(cpu.states[key].weight.shape))
                    mark('embedding_forward:'+key)
                    a=cpu.states[key](torch.tensor(ids));b=gpu.states[key](gpu.tensor(ids))
                    torch.xpu.synchronize();torch.testing.assert_close(a.detach(),b.detach().cpu())
                    a.sum().backward();mark('embedding_backward:'+key)
                    b.sum().backward();torch.xpu.synchronize()
                    torch.testing.assert_close(cpu.states[key].weight.grad,gpu.states[key].weight.grad.cpu())
                    report['embedding_checks'].append(report['embedding_current']);mark('embedding_backward:'+key,True)
            assert weights_hash(gpu)==report['model_version']
            report['status']='passed';mark('embedding_comparison',True);return 0
        if case=='fastpath-off':torch.backends.mha.set_fastpath_enabled(False);report['mha_fastpath']=False
        if case=='field-sync':
            original=gpu.field_vectors
            def field(kind,spec,values):
                name=kind+'.'+spec['name'];mark('field:'+name)
                result=original(kind,spec,values);torch.xpu.synchronize();mark('field:'+name,True);return result
            gpu.field_vectors=field
        if case=='anomaly-grad':torch.autograd.set_detect_anomaly(True)
        with torch.set_grad_enabled(gradient):
            if case in ('whole','grad','fastpath-off','repeat','anomaly-grad'):
                for i in range(3 if case=='repeat' else 1):
                    mark('whole_forward'+str(i));out=gpu(samples);torch.xpu.synchronize();mark('whole_forward'+str(i),True)
            else:
                mark('encode_records')
                if case in ('cpu-encoded','cpu-encoded-grad'):
                    with torch.no_grad():vectors,mask=cpu.encode_records(samples)
                    hidden,mask=vectors.to('xpu'),mask.to('xpu')
                else:hidden,mask=gpu.encode_records(samples)
                torch.xpu.synchronize();mark('encode_records',True)
                for i,layer in enumerate(gpu.layers):
                    mark('encoder_'+str(i));hidden=layer(hidden,src_key_padding_mask=mask,is_causal=False)
                    torch.xpu.synchronize();mark('encoder_'+str(i),True)
                mark('normalization_heads');out=heads(gpu,samples,gpu.final_norm(hidden))
                torch.xpu.synchronize();mark('normalization_heads',True)
            if gradient:
                for i,s in enumerate(samples):
                    torch.testing.assert_close(out['logits'][i,:len(s.commands)].detach().cpu(),
                        reference['logits'][i,:len(s.commands)].detach().cpu(),atol=2e-5,rtol=2e-4)
                report['grad_enabled_forward_matches_cpu']=True
                mark('loss');loss=F.cross_entropy(out['logits'],torch.tensor([r['action'] for r in rows],device='xpu'))
                torch.xpu.synchronize();mark('loss',True)
                mark('backward');loss.backward();torch.xpu.synchronize();mark('backward',True)
                torch.testing.assert_close(loss.cpu(),cpu_loss,atol=2e-5,rtol=2e-4)
                errors={}
                names=('score.weight','layers.0.linear1.weight') if case=='cpu-encoded-grad' else ('score.weight','projections.MOVE.weight','references.ENTITY.weight')
                for name in names:
                    a=dict(cpu.named_parameters())[name].grad;b=dict(gpu.named_parameters())[name].grad.cpu()
                    torch.testing.assert_close(a,b,atol=3e-5,rtol=3e-4);errors[name]=float((a-b).abs().max())
                report['gradient_max_errors']=errors
        mark('compare_cpu')
        errors=[]
        for i,s in enumerate(samples):
            n=len(s.commands);a=reference['logits'][i,:n].detach().cpu();b=out['logits'][i,:n].detach().cpu()
            torch.testing.assert_close(a,b,atol=2e-5,rtol=2e-4);errors.append(float((a-b).abs().max()))
            assert bool(torch.isfinite(b).all())
            probs=out['probabilities'][i].detach().cpu()
            assert bool((probs[n:]==0).all())
            torch.testing.assert_close(probs.sum(),torch.tensor(1.),atol=2e-5,rtol=2e-4)
        torch.testing.assert_close(reference['value'].detach().cpu(),out['value'].detach().cpu(),atol=2e-5,rtol=2e-4)
        assert weights_hash(gpu)==report['model_version']
        report.update(status='passed',max_logit_errors=errors);mark('compare_cpu',True)
    except BaseException as e:
        report.update(status='failed',failed_stage=current,error_type=type(e).__name__,error=str(e),traceback=traceback.format_exc())
        write(folder/'result.json',report);print(report['traceback'],flush=True)
    return 0 if report['status']=='passed' else 1


def launch(case,selection,timeout):
    target=BASE/(case+'-'+selection);target.mkdir(parents=True,exist_ok=True)
    assert not (target/'launcher.json').exists(),'Use a new explicit case name instead of overwriting evidence'
    args=[sys.executable,str(Path(__file__).resolve()),'--run-root',str(BASE),'--worker','--case',case,'--selection',selection]
    started=time.perf_counter();expired=False
    with (target/'console.log').open('w',encoding='utf-8') as log:
        proc=subprocess.Popen(args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:code=proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            expired=True;proc.kill();code=proc.wait(timeout=15)
    result=dict(command=args,returncode=code,timeout=expired,wall_seconds=time.perf_counter()-started)
    write(target/'launcher.json',result);print(json.dumps(dict(case=case,selection=selection,**result)),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--worker',action='store_true')
    p.add_argument('--run-root',default=str(BASE))
    p.add_argument('--case',choices=['whole','staged','cpu-encoded','field-sync','fastpath-off','grad','staged-grad','repeat','cpu-encoded-grad','anomaly-grad','embedding-grad'])
    p.add_argument('--selection',choices=['short','long','pair'],default='short');p.add_argument('--timeout',type=int,default=120)
    args=p.parse_args()
    BASE=(ROOT/args.run_root).resolve()
    if not BASE.is_relative_to(ROOT/'work'):p.error('--run-root must be inside project work/')
    if args.prepare:prepare()
    elif not args.case:p.error('--case is required without --prepare')
    elif args.worker:raise SystemExit(worker(args.case,args.selection))
    else:launch(args.case,args.selection,args.timeout)
