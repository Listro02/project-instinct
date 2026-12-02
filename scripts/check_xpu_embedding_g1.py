"""G1 operator isolation; existing diagnostic weight, no model/optimizer update."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/accelerator-g1-20261125'


def worker(name):
    import torch
    torch.set_num_threads(2)
    result=dict(case=name,status='running',torch=torch.__version__,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    out=BASE/('micro-'+name)/'result.json';out.parent.mkdir(parents=True,exist_ok=True)
    def save(stage):
        result['stage']=stage;out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(stage,flush=True)
    try:
        save('load_existing_weight')
        meta=json.loads((BASE/'inputs.json').read_text(encoding='utf-8'))
        path=ROOT/meta['weights'];assert hashlib.sha256(path.read_bytes()).hexdigest()==meta['weights_sha256']
        saved=torch.load(path,map_location='cpu',weights_only=False)
        weight=saved['model']['states.ACTION__self_ref.weight'].clone();del saved
        result['weight_sha256']=hashlib.sha256(weight.numpy().tobytes()).hexdigest()
        n=int(name.split('-')[0]);mode=name.split('-')[1]
        ids=torch.tensor([0]*n if mode in ('zero','contiguous') else [i%3 for i in range(n)])
        cpu=torch.nn.Embedding.from_pretrained(weight.clone(),freeze=False)
        gpu=torch.nn.Embedding.from_pretrained(weight.clone().to('xpu'),freeze=False)
        result.update(indices=ids.tolist(),weight_shape=list(weight.shape),device=torch.xpu.get_device_name(0),
            gradient='contiguous_arange' if mode=='contiguous' else 'sum_expanded_ones')
        torch.xpu.synchronize();torch.xpu.reset_peak_memory_stats();save('forward')
        a=cpu(ids);b=gpu(ids.to('xpu'));torch.xpu.synchronize()
        torch.testing.assert_close(a.detach(),b.detach().cpu())
        save('backward')
        if mode=='contiguous':
            grad=torch.arange(n*4,dtype=torch.float32).reshape(n,4)/max(n*4,1)
            a.backward(grad);b.backward(grad.to('xpu'))
        else:a.sum().backward();b.sum().backward()
        torch.xpu.synchronize();save('gradient_compare')
        torch.testing.assert_close(cpu.weight.grad,gpu.weight.grad.cpu(),atol=3e-5,rtol=3e-4)
        result.update(status='passed',max_gradient_error=float((cpu.weight.grad-gpu.weight.grad.cpu()).abs().max()))
        save('complete')
    except BaseException as e:
        result.update(status='failed',error_type=type(e).__name__,error=str(e),traceback=traceback.format_exc())
        out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(result['traceback'],flush=True)
    return 0 if result['status']=='passed' else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--worker');parser.add_argument('--run-root',default=str(BASE));args=parser.parse_args()
    BASE=(ROOT/args.run_root).resolve()
    if not BASE.is_relative_to(ROOT/'work'):parser.error('--run-root must be inside project work/')
    if args.worker:raise SystemExit(worker(args.worker))
    for name in ('1-zero','8-zero','9-zero','12-zero','9-mixed','9-contiguous'):
        folder=BASE/('micro-'+name);folder.mkdir(parents=True,exist_ok=True)
        assert not (folder/'launcher.json').exists(),'Do not overwrite existing evidence'
        command=[sys.executable,str(Path(__file__).resolve()),'--run-root',str(BASE),'--worker',name];start=time.perf_counter();expired=False
        with (folder/'console.log').open('w',encoding='utf-8') as log:
            proc=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:code=proc.wait(timeout=60)
            except subprocess.TimeoutExpired:expired=True;proc.kill();code=proc.wait(timeout=15)
        result=dict(command=command,returncode=code,timeout=expired,wall_seconds=time.perf_counter()-start)
        (folder/'launcher.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(dict(case=name,**result)),flush=True)
