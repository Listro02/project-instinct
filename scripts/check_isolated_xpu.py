"""A/B isolated primitive checks; standard library parent, no model or optimizer."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
import winreg

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/accelerator-envs/ab-20261125'
CASES=('embedding-native-4','embedding-select-4','embedding-native-32','embedding-select-32','softmax-9','softmax-323')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda:stream.read(1024**2),b''):h.update(part)
    return h.hexdigest()


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def driver():
    result=[]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}') as parent:
        for i in range(winreg.QueryInfoKey(parent)[0]):
            try:
                with winreg.OpenKey(parent,winreg.EnumKey(parent,i)) as key:
                    name=winreg.QueryValueEx(key,'DriverDesc')[0]
                    if 'Intel' in name:result.append(dict(name=name,version=winreg.QueryValueEx(key,'DriverVersion')[0]))
            except OSError:pass
    return result


def loaded_modules():
    kernel=ctypes.WinDLL('kernel32',use_last_error=True);psapi=ctypes.WinDLL('psapi',use_last_error=True)
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    kernel.GetModuleFileNameW.argtypes=[wintypes.HMODULE,wintypes.LPWSTR,wintypes.DWORD]
    psapi.EnumProcessModulesEx.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.HMODULE),wintypes.DWORD,ctypes.POINTER(wintypes.DWORD),wintypes.DWORD]
    modules=(wintypes.HMODULE*4096)();needed=wintypes.DWORD();result=[]
    if psapi.EnumProcessModulesEx(kernel.GetCurrentProcess(),modules,ctypes.sizeof(modules),ctypes.byref(needed),3):
        for handle in modules[:needed.value//ctypes.sizeof(wintypes.HMODULE)]:
            buffer=ctypes.create_unicode_buffer(32768)
            if kernel.GetModuleFileNameW(handle,buffer,len(buffer)):
                name=Path(buffer.value).name.lower()
                if any(s in name for s in ('sycl','ur_loader','ur_adapter','ze_loader','ze_intel','torch_xpu','igc64')):
                    result.append(buffer.value)
    return result


def memory():
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in
            ('peak_working_set','working_set','peak_paged','paged','peak_nonpaged','nonpaged','pagefile','peak_pagefile')]
    kernel=ctypes.WinDLL('kernel32');psapi=ctypes.WinDLL('psapi');kernel.GetCurrentProcess.restype=wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
    counters=Counters();counters.cb=ctypes.sizeof(counters)
    return dict(rss=counters.working_set,peak_rss=counters.peak_working_set) if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(counters),counters.cb) else {}


def worker(label,case):
    out=BASE/label/case/'result.json';stage='import';start=time.perf_counter()
    report=dict(label=label,case=case,status='running',steps=[],script_sha256=sha(Path(__file__)),optimizer_steps=0)
    def mark(name):
        nonlocal stage
        stage=name;report['steps'].append(dict(stage=name,seconds=time.perf_counter()-start,memory=memory()))
        write(out,report);print(name,flush=True)
    try:
        mark('import')
        import torch
        torch.set_num_threads(2)
        expected=(ROOT/'work/accelerator-envs'/label.lower()).resolve()
        assert Path(sys.prefix).resolve()==expected,(sys.prefix,expected)
        assert not any(str(ROOT/'.venv/Lib/site-packages').lower() in p.lower() for p in sys.path)
        assert torch.__version__==('2.14.1+xpu' if label=='A' else '2.11.0+xpu'),torch.__version__
        report.update(python=sys.version,executable=sys.executable,prefix=sys.prefix,torch=torch.__version__,
            torch_commit=torch.version.git_version,torch_location=torch.__file__,driver=driver(),
            packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions()},
            environment={n:os.environ.get(n) for n in ('VIRTUAL_ENV','PYTHONPATH','PYTHONNOUSERSITE','SYCL_CACHE_DIR','ONEAPI_ROOT','ONEAPI_DEVICE_SELECTOR','SYCL_DEVICE_FILTER')})
        assert all(d['version']=='32.0.101.8626' for d in report['driver']) and report['driver']
        mark('xpu_initialize');assert torch.xpu.is_available(),'Explicit XPU unavailable'
        torch.xpu.init();report.update(device=torch.xpu.get_device_name(0),device_properties=str(torch.xpu.get_device_properties(0)),loaded_modules=loaded_modules())
        assert all(not str(Path(p)).lower().startswith(str(ROOT/'.venv').lower()+os.sep) for p in report['loaded_modules'])
        def compare(a,b,atol,rtol):
            a=a.detach().cpu();b=b.detach().cpu()
            finite=bool(torch.isfinite(a).all() and torch.isfinite(b).all())
            try:torch.testing.assert_close(a,b,atol=atol,rtol=rtol);passed=finite
            except AssertionError:passed=False
            return dict(passed=passed,finite=finite,max_absolute_error=float((a-b).abs().max()),atol=atol,rtol=rtol)
        if case.startswith('embedding'):
            width=int(case.split('-')[-1]);vocab=3 if width==4 else 11
            weight=torch.arange(vocab*width,dtype=torch.float32).reshape(vocab,width)/100
            ids=torch.zeros(9,dtype=torch.long) if width==4 else torch.arange(9,dtype=torch.long)%vocab
            grad=torch.arange(9*width,dtype=torch.float32).reshape(9,width)/(9*width)
            cpu=weight.clone().requires_grad_();gpu=weight.clone().to('xpu').requires_grad_()
            a=torch.nn.functional.embedding(ids,cpu)
            oracle=torch.zeros_like(weight)
            for i,g in zip(ids,grad):oracle[int(i)]+=g
            a.backward(grad);report['cpu_formula']=compare(cpu.grad,oracle,3e-5,3e-4)
            assert report['cpu_formula']['passed']
            report['input']=dict(weight_shape=list(weight.shape),indices=ids.tolist(),gradient='arange/(9*width)')
            mark('xpu_forward')
            b=torch.nn.functional.embedding(ids.to('xpu'),gpu) if '-native-' in case else gpu.index_select(0,ids.to('xpu'))
            torch.xpu.synchronize();report['forward']=compare(a,b,2e-5,2e-4)
            mark('xpu_backward');b.backward(grad.to('xpu'));torch.xpu.synchronize()
            report['backward']=compare(cpu.grad,gpu.grad,3e-5,3e-4)
            report['xpu_formula']=compare(oracle,gpu.grad,3e-5,3e-4)
        else:
            length=int(case.split('-')[-1]);meta=json.loads((BASE/'fixtures/manifest.json').read_text(encoding='utf-8'))[str(length)]
            tensors=[]
            for name in ('scores','gradient'):
                file=BASE/'fixtures'/meta[name]['file'];assert sha(file)==meta[name]['sha256']
                tensors.append(torch.frombuffer(bytearray(file.read_bytes()),dtype=torch.float32).clone().reshape(meta['shape']))
            scores,grad=tensors;cpu=scores.clone().requires_grad_();gpu=scores.to('xpu').requires_grad_()
            a=cpu.softmax(-1);a.backward(grad)
            oracle=a.detach()*(grad-(grad*a.detach()).sum(-1,keepdim=True))
            report['input']=meta;report['cpu_formula']=compare(cpu.grad,oracle,3e-5,3e-4)
            assert report['cpu_formula']['passed']
            mark('xpu_forward');b=gpu.softmax(-1);torch.xpu.synchronize()
            report['forward']=compare(a,b,2e-5,2e-4)
            mark('xpu_backward');b.backward(grad.to('xpu'));torch.xpu.synchronize()
            report['backward']=compare(cpu.grad,gpu.grad,3e-5,3e-4)
            report['xpu_formula']=compare(oracle,gpu.grad,3e-5,3e-4)
        report['status']='passed' if all(report[n]['passed'] for n in ('forward','backward','xpu_formula')) else 'numerical_mismatch'
        report['xpu_memory']=dict(allocated=torch.xpu.memory_allocated(),reserved=torch.xpu.memory_reserved(),peak_allocated=torch.xpu.max_memory_allocated())
        mark('complete')
    except BaseException as e:
        report.update(status='runtime_error',failed_stage=stage,error_type=type(e).__name__,error=str(e),traceback=traceback.format_exc())
        write(out,report);print(report['traceback'],flush=True)
    return 0 if report['status']=='passed' else 1


def launch(label):
    executable=ROOT/'work/accelerator-envs'/label.lower()/'Scripts/python.exe'
    for case in CASES:
        folder=BASE/label/case;folder.mkdir(parents=True,exist_ok=True)
        assert not (folder/'launcher.json').exists(),'Do not overwrite existing evidence'
        command=[str(executable),str(Path(__file__).resolve()),'--worker',case,'--label',label]
        env=os.environ.copy();env.update(VIRTUAL_ENV=str(executable.parents[1]),PYTHONNOUSERSITE='1',PYTHONPATH='',
            SYCL_CACHE_DIR=str(BASE/label/'sycl-cache'),PYTHONIOENCODING='utf-8')
        env['PATH']=os.pathsep.join([str(executable.parent),str(executable.parents[1]/'Library/bin'),
            *[p for p in env.get('PATH','').split(os.pathsep) if not str(Path(p)).lower().startswith(str(ROOT/'.venv').lower())]])
        start=time.perf_counter();expired=False
        with (folder/'console.log').open('w',encoding='utf-8') as log:
            proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:code=proc.wait(timeout=90)
            except subprocess.TimeoutExpired:expired=True;proc.kill();code=proc.wait(timeout=15)
        record=dict(command=command,returncode=code,timeout=expired,wall_seconds=time.perf_counter()-start)
        write(folder/'launcher.json',record);print(json.dumps(dict(label=label,case=case,**record)),flush=True)
        if expired:break
        if (folder/'result.json').exists():
            r=json.loads((folder/'result.json').read_text(encoding='utf-8'))
            if 'DEVICE_LOST' in r.get('error',''):break


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--label',choices=('A','B'),required=True);parser.add_argument('--worker',choices=CASES)
    args=parser.parse_args()
    if args.worker:raise SystemExit(worker(args.label,args.worker))
    launch(args.label)
