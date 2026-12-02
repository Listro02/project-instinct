"""G2 operator diagnosis only; no model or optimizer update."""
import json,sys,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
import torch
torch.set_num_threads(2)
BASE=ROOT/'work/learning-runs/gpu-bc-20261125/attention-primitives';BASE.mkdir(parents=True,exist_ok=True)
report=dict(checks=[])
def compare(a,b):
    b=b.detach().cpu();a=a.detach()
    finite=torch.isfinite(a)&torch.isfinite(b)
    try:torch.testing.assert_close(a,b,atol=3e-5,rtol=3e-4);passed=True
    except AssertionError:passed=False
    return dict(passed=passed,max_error=float((a[finite]-b[finite]).abs().max()) if finite.any() else None)
def save():
    (BASE/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report['checks'][-1]),flush=True)
g=torch.Generator().manual_seed(537)
try:
    for length in (9,323):
        raw=torch.randn(2,4,length,length,generator=g);raw[0,:,:,length//2:]=float('-inf')
        a=raw.clone().requires_grad_();b=raw.to('xpu').requires_grad_()
        grad=torch.randn(raw.shape,generator=g)
        x=a.softmax(-1);y=b.softmax(-1);x.backward(grad);y.backward(grad.to('xpu'));torch.xpu.synchronize()
        report['checks'].append(dict(op='softmax',length=length,forward=compare(x,y),backward=compare(a.grad,b.grad)))
        save()
    for transpose in (False,True):
        aa=torch.randn(2,4,323,32,generator=g).requires_grad_();bb=torch.randn(2,4,32,323,generator=g).requires_grad_()
        if transpose:
            bb=bb.transpose(-1,-2).contiguous().transpose(-1,-2).detach().requires_grad_()
        ax=aa.detach().to('xpu').requires_grad_();bx=bb.detach().to('xpu').requires_grad_()
        a=aa@bb;b=ax@bx;grad=torch.randn(a.shape,generator=g)
        a.backward(grad);b.backward(grad.to('xpu'));torch.xpu.synchronize()
        report['checks'].append(dict(op='batched_matmul',transpose=transpose,forward=compare(a,b),
            left_grad=compare(aa.grad,ax.grad),right_grad=compare(bb.grad,bx.grad)));save()
except BaseException as e:
    report.update(error=str(e),traceback=traceback.format_exc());save();print(report['traceback'],flush=True)
