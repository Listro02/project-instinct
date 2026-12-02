"""Read-only codec probe for a proposed indexed BC format; no runtime changes."""
import gc
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
import zlib

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/learning-runs/p5-20261125'


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    paths=[BASE/'train.json',BASE/'development.json']
    hashes={str(p.relative_to(ROOT)):sha(p) for p in paths}
    samples=[];counts={}
    for split,path in zip(('train','development'),paths):
        dataset=json.loads(path.read_text(encoding='utf-8'));rows=dataset['rows']
        indices=sorted({round(i*(len(rows)-1)/23) for i in range(24)})
        counts[split]=dict(rows=len(rows),games=len(dataset['sources']))
        samples.extend((split,i,rows[i]) for i in indices)
        del dataset,rows;gc.collect()
    outputs=[]
    for split,i,row in samples:
        start=time.perf_counter()
        raw=json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        encode=time.perf_counter()-start
        for level in (1,3):
            start=time.perf_counter();packed=zlib.compress(raw,level);compress=time.perf_counter()-start
            start=time.perf_counter();restored=json.loads(zlib.decompress(packed));decode=time.perf_counter()-start
            assert restored==row
            outputs.append(dict(split=split,index=i,level=level,canonical_bytes=len(raw),compressed_bytes=len(packed),
                                encode_seconds=encode,compress_seconds=compress,decode_seconds=decode))
    aggregate={}
    for level in (1,3):
        rows=[r for r in outputs if r['level']==level]
        aggregate[str(level)]={k:dict(mean=statistics.mean(r[k] for r in rows),min=min(r[k] for r in rows),max=max(r[k] for r in rows))
                              for k in ('canonical_bytes','compressed_bytes','encode_seconds','compress_seconds','decode_seconds')}
        aggregate[str(level)]['ratio_total']=sum(r['compressed_bytes'] for r in rows)/sum(r['canonical_bytes'] for r in rows)
        aggregate[str(level)]['projected_10360_and_1755_bytes']=sum(
            statistics.mean(r['compressed_bytes'] for r in rows if r['split']==split)*n
            for split,n in (('train',10360),('development',1755)))
    blob=b''.join(zlib.compress(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False).encode(),1) for _,_,r in samples)
    hash_times=[]
    for _ in range(5):
        start=time.perf_counter();hashlib.sha256(blob).hexdigest();hash_times.append(time.perf_counter()-start)
    assert all(sha(ROOT/p)==h for p,h in hashes.items())
    result=dict(date='2026-11-25',status='read_only_proposal_probe',proposal_not_adopted=True,
        command='uv run --all-extras --locked --cache-dir work/uv-cache --no-sync python scripts/probe_bc_record_codec.py',
        script_sha256=sha(Path(__file__)),originals_sha256=hashes,counts=counts,samples_per_split=24,
        codec=dict(format='one independent canonical JSON/zlib frame per decision',zlib=zlib.ZLIB_VERSION),
        aggregate=aggregate,rows=outputs,in_memory_sha256=dict(bytes=len(blob),seconds=hash_times),
        caveats=['48 evenly spaced P5 decisions from only four teacher games; not the full 16-team workload.',
                 'No shard files/reader were implemented; disk seeks, file hashing, validation and tensorization are excluded.',
                 'Size projections assume the previously estimated 10360 training and 1755 development decisions.',
                 'Compression time/ratio are exploratory single-record measurements, not a new data or training specification.'])
    path=ROOT/'docs/validation/2026-11-25-bc-codec-probe.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=result['status'],aggregate=aggregate),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
