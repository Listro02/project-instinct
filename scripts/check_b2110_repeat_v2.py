"""B G2 repeat gate, original ReLU, identical full RNG states, no optimizer."""
import copy,json,sys,time,traceback,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import torch.nn.functional as F
from instinct.learning import LearningSession,weights_hash
from instinct.research import build_manifest
from instinct.learning_resources import memory_snapshot
DETERMINISTIC='--deterministic' in sys.argv
BASE=ROOT/('work/learning-runs/gpu-bc-b2110-final-v2-20261125/repeat-deterministic' if DETERMINISTIC else 'work/learning-runs/gpu-bc-b2110-final-v2-20261125/repeat')
BASE.mkdir(parents=True,exist_ok=True)
assert not (BASE/'result.json').exists()
report=dict(status='running',checks=[],optimizer_steps=0,steps=[]);start=time.perf_counter()
def write(stage):
    report['steps'].append(dict(stage=stage,seconds=time.perf_counter()-start,memory=memory_snapshot(manifest['method']['limits'])))
    (BASE/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(stage,flush=True)
try:
    assert torch.__version__=='2.11.0+xpu';torch.set_num_threads(2)
    torch.use_deterministic_algorithms(DETERMINISTIC)
    manifest=build_manifest(verify_runtime=False);s=LearningSession(manifest,device='xpu')
    saved=torch.load(ROOT/'work/learning-runs/input-prep-20261125/after-bc/latest.pt',map_location='cpu',weights_only=False)
    s.model.load_state_dict(saved['model']);del saved
    s.set_bc_shards(ROOT/'work/learning-runs/input-prep-20261125/data/train',ROOT/'work/learning-runs/input-prep-20261125/data/development')
    order=list(range(len(s.train_data['rows'])));shuffle=copy.deepcopy(s.shuffle);shuffle.shuffle(order)
    report.update(torch=torch.__version__,execution=s.execution_profile(),source_sha256=manifest['source_sha256'],model_version=weights_hash(s.model))
    for ids in (order[:32],order[128:]):
        rows=[s.train_data['rows'][i] for i in ids];samples=s.inputs(rows)
        targets=torch.tensor([r['action'] for r in rows],device='xpu')
        for dropout in (False,True):
            write(f'batch{len(ids)}_dropout{dropout}')
            cpu_rng=s.dropout_rng.clone();xpu_rng=s.dropout_xpu_rng.clone();values=[]
            global_cpu=torch.get_rng_state().clone();global_xpu=torch.xpu.get_rng_state().clone()
            for repeat in range(2):
                s.dropout_rng=cpu_rng.clone();s.dropout_xpu_rng=xpu_rng.clone();s.model.train(dropout);s.model.zero_grad(set_to_none=True)
                t=time.perf_counter()
                with s.training_randomness():
                    out=s.model(samples);loss=F.cross_entropy(out['logits'],targets);loss.backward();torch.xpu.synchronize()
                grads={n:p.grad.detach().cpu().clone() for n,p in s.model.named_parameters() if p.grad is not None}
                assert all(bool(torch.isfinite(v).all()) for v in grads.values())
                values.append(dict(logits=out['logits'].detach().cpu(),loss=loss.detach().cpu(),grads=grads,
                    cpu_rng=s.dropout_rng.clone(),xpu_rng=s.dropout_xpu_rng.clone(),seconds=time.perf_counter()-t))
                assert torch.equal(global_cpu,torch.get_rng_state()) and torch.equal(global_xpu,torch.xpu.get_rng_state())
            a,b=values;different=[n for n in a['grads'] if not torch.equal(a['grads'][n],b['grads'][n])]
            row=dict(batch=len(ids),indices=ids,dropout=dropout,loss=float(a['loss']),
                exact_logits=torch.equal(a['logits'],b['logits']),exact_loss=torch.equal(a['loss'],b['loss']),
                gradient_tensors=len(a['grads']),different_gradients=different,exact_rng=torch.equal(a['xpu_rng'],b['xpu_rng']),
                seconds=[a['seconds'],b['seconds']],xpu_peak_allocated=torch.xpu.max_memory_allocated())
            report['checks'].append(row)
            assert row['exact_logits'] and row['exact_loss'] and not different and row['exact_rng'],dict(batch=len(ids),dropout=dropout,different_gradient_count=len(different))
            if dropout:
                # Continue the RNG stream rather than resetting it: dropout should vary.
                s.model.zero_grad(set_to_none=True)
                with s.training_randomness():next_out=s.model(samples)
                torch.xpu.synchronize();row['continued_rng_changes_logits']=not torch.equal(next_out['logits'].detach().cpu(),a['logits'])
                assert row['continued_rng_changes_logits']
    assert weights_hash(s.model)==report['model_version']
    report['status']='passed';write('complete')
except BaseException as e:
    report.update(status='failed',error=str(e),traceback=traceback.format_exc());write('failed');print(report['traceback'],flush=True)
    raise
