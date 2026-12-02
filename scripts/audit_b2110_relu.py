import sys,json,copy,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import torch
import torch.nn.functional as F
from instinct.candidate_model import CandidateTransformer
from instinct.model_input import InputSchema
from instinct.bc_storage import ShardedBC
OUT=ROOT/"work/learning-runs/gpu-bc-b2110-20261125/relu-audit";OUT.mkdir(parents=True,exist_ok=True)
torch.set_num_threads(2);schema=InputSchema();data=ShardedBC(ROOT/"work/learning-runs/input-prep-20261125/data/train",schema)
rows=[json.loads((ROOT/f"work/accelerator-g1-20261125/inputs/{r}.json").read_text())["input"] for r in ("short","long")]
rows += [data["rows"][i]["input"] for i in range(2,32)]
samples=[schema.deserialize(r) for r in rows]
saved=torch.load(ROOT/"work/learning-runs/input-prep-20261125/after-bc/latest.pt",map_location="cpu",weights_only=False)
a=CandidateTransformer(schema).eval();a.load_state_dict(saved["model"]);del saved
b=copy.deepcopy(a).to("xpu");captured=[{},{}];handles=[]
for side,model in enumerate((a,b)):
 for i,layer in enumerate(model.layers):
  def hook(module,args,out,s=side,k=i):captured[s][k]=out.detach().cpu().clone()
  handles.append(layer.linear1.register_forward_hook(hook))
y=torch.zeros(32,dtype=torch.long);x=a(samples);z=b(samples)
F.cross_entropy(x["logits"],y).backward();F.cross_entropy(z["logits"],y.to("xpu")).backward();torch.xpu.synchronize()
def compare():
 result={}
 for (n,p),(m,q) in zip(a.named_parameters(),b.named_parameters()):
  if p.grad is None:continue
  q=q.grad.cpu()
  try:torch.testing.assert_close(p.grad,q,atol=3e-5,rtol=3e-4);ok=True
  except AssertionError:ok=False
  if not ok:result[n]={"max_error":float((p.grad-q).abs().max())}
 return result
report={"original_mismatches":compare(),"crossings":[]}
for h in handles:h.remove()
for i in range(3):
 c,g=captured[0][i],captured[1][i];mask=(c>0)!=(g>0)
 report["crossings"].append({"layer":i,"count":int(mask.sum()),"cpu_values":c[mask].tolist(),"gpu_values":g[mask].tolist(),"coordinates":mask.nonzero().tolist()})
# Diagnostic only: fixed CPU activation branches, not an adopted model/training change.
b.zero_grad(set_to_none=True)
for i,layer in enumerate(b.layers):
 mask=(captured[0][i]>0).to("xpu")
 layer.activation=lambda value,m=mask:value*m
z=b(samples);F.cross_entropy(z["logits"],y.to("xpu")).backward();torch.xpu.synchronize()
report["fixed_cpu_branch_mismatches"]=compare()
(OUT/"result.json").write_text(json.dumps(report,indent=2)+"\n")
print(json.dumps(report))
