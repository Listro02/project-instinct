"""Split the G2 padded-batch gradient mismatch without optimizer updates."""
import copy,json,sys,time,traceback
from contextlib import nullcontext
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import torch.nn.functional as F
from instinct.candidate_model import CandidateTransformer
from instinct.model_input import InputSchema
from diagnose_gpu_g1 import heads

MATH='--math' in sys.argv
WEIGHTS='--weights' in sys.argv
EXPLICIT='--explicit' in sys.argv
BASE=ROOT/('work/learning-runs/gpu-bc-20261125/gradient-split'+('-math' if MATH else '-weights' if WEIGHTS else '-explicit' if EXPLICIT else ''))
BASE.mkdir(parents=True,exist_ok=True)
report=dict(status='running',stages=[],optimizer_steps=0)
def mark(name,**extra):
    report['stages'].append(dict(name=name,**extra));(BASE/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(name,flush=True)
def compare(a,b):
    b=b.detach().cpu();a=a.detach().cpu()
    try:torch.testing.assert_close(a,b,atol=3e-5,rtol=3e-4);passed=True
    except AssertionError:passed=False
    return dict(passed=passed,max_error=float((a-b).abs().max()),cpu_norm=float(a.norm()),xpu_norm=float(b.norm()))
def body(model,rows,mask):
    ctx=torch.nn.attention.sdpa_kernel([torch.nn.attention.SDPBackend.MATH]) if MATH and model.device.type=='xpu' else nullcontext()
    with ctx:
        hidden=rows
        for layer in model.layers:hidden=layer(hidden,src_key_padding_mask=mask,is_causal=False)
        return heads(model,samples,model.final_norm(hidden))
def gradients(cpu,gpu):
    out={}
    for (n,p),(m,q) in zip(cpu.named_parameters(),gpu.named_parameters()):
        assert n==m
        if p.grad is not None and q.grad is not None:out[n]=compare(p.grad,q.grad)
        elif p.grad is not None or q.grad is not None:out[n]=dict(passed=False,missing=True)
    return out
try:
    torch.set_num_threads(2);schema=InputSchema()
    samples=[schema.deserialize(json.loads((ROOT/f'work/accelerator-g1-20261125/inputs/{r}.json').read_text(encoding='utf-8'))['input']) for r in ('short','long')]
    saved=torch.load(ROOT/'work/learning-runs/input-prep-20261125/after-bc/latest.pt',map_location='cpu',weights_only=False)
    cpu=CandidateTransformer(schema).eval();cpu.load_state_dict(saved['model']);del saved
    gpu=copy.deepcopy(cpu).to('xpu');target=torch.zeros(2,dtype=torch.long)
    if WEIGHTS:
        for layer in gpu.layers:
            original=layer.self_attn.forward
            def wrapped(*args,_original=original,**kwargs):
                kwargs['need_weights']=True
                return _original(*args,**kwargs)
            layer.self_attn.forward=wrapped
    if EXPLICIT:
        for layer in gpu.layers:
            module=layer.self_attn
            def explicit(query,key,value,_m=module,**kwargs):
                batch,length,width=query.shape
                projected=F.linear(query,_m.in_proj_weight,_m.in_proj_bias)
                q,k,v=[part.reshape(batch,length,4,32).transpose(1,2).contiguous() for part in projected.chunk(3,dim=-1)]
                scores=(q@k.transpose(-2,-1).contiguous())/(32**0.5)
                mask=kwargs.get('key_padding_mask')
                if mask is not None:scores=scores+mask[:,None,None,:]
                probs=scores.softmax(-1)
                combined=(probs@v).transpose(1,2).contiguous().reshape(batch,length,width)
                return F.linear(combined,_m.out_proj.weight,_m.out_proj.bias),None
            module.forward=explicit
    mark('body_same_rows')
    rows,mask=cpu.encode_records(samples);rows=rows.detach().requires_grad_();other=rows.detach().to('xpu').requires_grad_()
    a=body(cpu,rows,mask);b=body(gpu,other,mask.to('xpu'))
    seen=set();todo=[b['logits'].grad_fn]
    while todo:
        fn=todo.pop()
        if fn is None or fn in seen:continue
        seen.add(fn);todo.extend(n for n,_ in fn.next_functions)
    report['attention_backward_nodes']=sorted({type(fn).__name__ for fn in seen if 'attention' in type(fn).__name__.lower()})
    F.cross_entropy(a['logits'],target).backward();F.cross_entropy(b['logits'],target.to('xpu')).backward();torch.xpu.synchronize()
    incoming=rows.grad.detach().clone()
    mark('body_compared',logits=compare(a['logits'].masked_fill(~torch.isfinite(a['logits']),0),b['logits'].masked_fill(~torch.isfinite(b['logits']),0)),
        row_gradients=compare(rows.grad,other.grad),parameters=gradients(cpu,gpu))
    cpu.zero_grad(set_to_none=True);gpu.zero_grad(set_to_none=True)
    mark('frontend_same_incoming_gradient')
    a,_=cpu.encode_records(samples);b,_=gpu.encode_records(samples)
    a.backward(incoming);b.backward(incoming.to('xpu'));torch.xpu.synchronize()
    mark('frontend_compared',rows=compare(a,b),parameters=gradients(cpu,gpu))
    report['status']='completed';mark('complete')
except BaseException as e:
    report.update(status='failed',error=str(e),traceback=traceback.format_exc());mark('failed');print(report['traceback'],flush=True)
