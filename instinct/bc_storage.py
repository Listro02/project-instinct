"""Indexed independent BC frames, with logical order independent of physical shards."""
from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import uuid
import zlib

from instinct.fixed_data import freeze
from instinct.learning_data import digest
from instinct.research import ROOT, require
from instinct.learning_resources import artifact_bytes


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def file_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024**2),b''):h.update(block)
    return h.hexdigest()


def validator_identity(schema):
    return digest(dict(input=schema.fingerprint,code={p:file_sha(ROOT/'instinct'/p)
        for p in ('bc_storage.py','learning_data.py','model_input.py','prepared_input.py')}))


def row_key(row):return (row['condition_id'],row['player'],row['decision_id'])


def validate_row(row,schema):
    require(row['player'] in ('p1','p2') and isinstance(row['decision_id'],str),'Invalid BC row provenance')
    sample=schema.deserialize(row['input'])
    require(type(row['action']) is int and 0 <= row['action'] < len(sample.commands) and len(sample.commands)>=2,
            'Invalid dataset action or forced sample')


def logical_hash(metadata, raw_rows):
    """Same sorted JSON bytes as digest({**metadata, rows:[...]}); no row list."""
    h=hashlib.sha256();h.update(b'{')
    for i,key in enumerate(sorted([*metadata,'rows'])):
        if i:h.update(b',')
        h.update(canonical(key));h.update(b':')
        if key=='rows':
            h.update(b'[')
            for j,raw in enumerate(raw_rows):
                if j:h.update(b',')
                h.update(raw)
            h.update(b']')
        else:h.update(canonical(metadata[key]))
    h.update(b'}');return h.hexdigest()


class BCWriter:
    def __init__(self,path,schema,*,shard_bytes=32*1024**2,artifact_root=None,limit_bytes=20*1024**3,storage_limits=None):
        self.path=Path(path).resolve();self.schema=schema
        require(not self.path.exists() and shard_bytes>0,'Existing dataset or invalid shard size')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.pending=self.path.parent/('.'+self.path.name+'.'+uuid.uuid4().hex+'.pending')
        # Atomic directory publication is restricted to a verified sibling target.
        require(self.pending.resolve().parent==self.path.parent,'Invalid dataset publication path')
        self.pending.mkdir();self.root=Path(artifact_root).resolve() if artifact_root else self.path.parent
        require(self.pending.is_relative_to(self.root),'Dataset outside artifact allowance root')
        self.limit_bytes=limit_bytes
        self.storage_limits=storage_limits
        self.initial_bytes=artifact_bytes(self.root,storage_limits)
        self.written=0;self.shard_bytes=shard_bytes;self.index=[];self.shards=[];self.keys=set()
        self.conditions=set();self.stream=None;self.position=0

    def allowance(self,n):
        require(self.initial_bytes+self.written+n<=self.limit_bytes,'Dataset exceeds shared artifact allowance')

    def close_shard(self):
        if self.stream is None:return
        self.stream.close();name=f'part-{len(self.shards):05d}.zrec'
        path=self.pending/name
        self.shards.append(dict(path=name,bytes=path.stat().st_size,sha256=file_sha(path)))
        self.stream=None;self.position=0

    def append(self,row):
        validate_row(row,self.schema);key=row_key(row)
        require(key not in self.keys,'Duplicate BC sample/condition attempt')
        raw=canonical(row);packed=zlib.compress(raw,1);self.allowance(len(packed))
        if self.stream is not None and self.position+len(packed)>self.shard_bytes:self.close_shard()
        if self.stream is None:self.stream=(self.pending/f'part-{len(self.shards):05d}.zrec').open('xb')
        self.index.append(dict(shard=len(self.shards),offset=self.position,length=len(packed),raw_length=len(raw),
                               sha256=hashlib.sha256(raw).hexdigest(),key=list(key)))
        self.stream.write(packed);self.position+=len(packed);self.written+=len(packed)
        self.keys.add(key);self.conditions.add(row['condition_id'])

    def raw_rows(self):
        for row in self.index:
            with (self.pending/self.shards[row['shard']]['path']).open('rb') as stream:
                stream.seek(row['offset']);yield zlib.decompress(stream.read(row['length']))

    def finish(self,metadata,*,expected_sha256=None):
        self.close_shard();metadata={k:v for k,v in metadata.items() if k not in ('rows','sha256')}
        require(self.index and metadata['version']=='bc-data-1' and metadata['split'] in ('train','development'),
                'Empty or invalid BC dataset metadata')
        require(metadata['fingerprint']==self.schema.fingerprint,'Dataset input version mismatch')
        require(self.conditions<={s['condition_id'] for s in metadata['sources']},'Dataset source mismatch')
        logical=logical_hash(metadata,self.raw_rows())
        require(expected_sha256 is None or logical==expected_sha256,'Converted dataset logical hash differs')
        payload=canonical(self.index);self.allowance(len(payload));(self.pending/'index.json').write_bytes(payload);self.written+=len(payload)
        manifest=dict(format='bc-shards-1',codec='independent-json-zlib-1',metadata=metadata,
                      logical_sha256=logical,count=len(self.index),validator=validator_identity(self.schema),
                      index=dict(path='index.json',bytes=len(payload),sha256=file_sha(self.pending/'index.json')),
                      shards=self.shards,shard_target_bytes=self.shard_bytes)
        payload=canonical(manifest);self.allowance(len(payload));(self.pending/'manifest.json').write_bytes(payload)
        require(artifact_bytes(self.root,self.storage_limits)<=self.limit_bytes,
                'Dataset exceeds shared artifact allowance')
        require(not self.path.exists() and self.pending.parent==self.path.parent,'Publication target changed')
        os.rename(self.pending,self.path)
        return self.path


class Rows(Sequence):
    __slots__=('owner',)
    def __init__(self,owner):object.__setattr__(self,'owner',owner)
    def __setattr__(self,name,value):raise TypeError('BC row view is immutable')
    def __len__(self):return self.owner.manifest['count']
    def __getitem__(self,index):
        if isinstance(index,slice):return [self[i] for i in range(*index.indices(len(self))) ]
        require(type(index) is int,'BC row index must be an integer')
        if index<0:index+=len(self)
        if not 0<=index<len(self):raise IndexError(index)
        owner=self.owner;token=(owner.manifest_sha256,index)
        if owner.cache is not None:
            cached=owner.cache.source_for(token)
            if cached is not None:return cached
        entry=owner.index[index];path=owner.local(owner.manifest['shards'][entry['shard']]['path'])
        with path.open('rb') as stream:
            stream.seek(entry['offset']);packed=stream.read(entry['length'])
        require(len(packed)==entry['length'],'Truncated BC record')
        decoder=zlib.decompressobj();raw=decoder.decompress(packed,entry['raw_length']+1)
        require(len(raw)==entry['raw_length'] and decoder.eof and not decoder.unused_data and
                not decoder.unconsumed_tail and hashlib.sha256(raw).hexdigest()==entry['sha256'],'BC row content hash/length differs')
        row=json.loads(raw);require(list(row_key(row))==list(entry['key']),'BC row identity differs')
        require(row['condition_id'] in owner.conditions,'BC row source differs')
        if owner.cache is None:validate_row(row,owner.schema)
        fixed=freeze(row)
        if owner.cache is not None:
            sample=owner.cache.prepare(fixed['input'],token=token,owner=fixed)
            require(type(fixed['action']) is int and 0<=fixed['action']<len(sample.commands) and len(sample.commands)>=2,
                    'Invalid BC row label')
        return fixed


class ShardedBC(Mapping):
    def __setattr__(self,name,value):
        if getattr(self,'_sealed',False):raise TypeError('Sharded BC descriptor is immutable')
        object.__setattr__(self,name,value)

    def bind_cache(self,cache):
        require(cache.schema is self.schema,'BC cache schema differs')
        object.__setattr__(self,'cache',cache)

    def __init__(self,path,schema,*,expected_sha256=None):
        self.path=Path(path).resolve();self.schema=schema;self.cache=None
        self.manifest_sha256=file_sha(self.path/'manifest.json')
        require(expected_sha256 is None or self.manifest_sha256==expected_sha256,'BC manifest hash differs')
        self.manifest=freeze(json.loads((self.path/'manifest.json').read_text(encoding='utf-8')))
        m=self.manifest
        require(m['format']=='bc-shards-1' and m['codec']=='independent-json-zlib-1','Unsupported BC storage format')
        require(m['metadata']['version']=='bc-data-1' and m['metadata']['fingerprint']==schema.fingerprint and
                m['validator']==validator_identity(schema),'BC input/validator version differs')
        self.verify_files()
        self.index=freeze(json.loads(self.local(m['index']['path']).read_text(encoding='utf-8')))
        require(len(self.index)==m['count'] and m['count']>0,'BC index count differs')
        offsets=[0]*len(m['shards']);keys=set()
        self.conditions=frozenset(s['condition_id'] for s in m['metadata']['sources'])
        for row in self.index:
            shard=row['shard'];require(type(shard) is int and 0<=shard<len(offsets),'BC shard index invalid')
            require(type(row['offset']) is int and row['offset']==offsets[shard] and type(row['length']) is int and
                    row['length']>0 and type(row['raw_length']) is int and row['raw_length']>0,'BC index range invalid')
            offsets[shard]+=row['length'];key=tuple(row['key'])
            require(len(key)==3 and key[0] in self.conditions and key[1] in ('p1','p2') and key not in keys,'BC index provenance invalid')
            keys.add(key)
        require(offsets==[s['bytes'] for s in m['shards']],'BC index does not cover shard bytes')
        self.rows=Rows(self)
        self._sealed=True

    def local(self,name):
        path=(self.path/name).resolve()
        require(path.parent==self.path and path.name==name,'Invalid BC data path')
        return path

    def verify_files(self):
        require(file_sha(self.path/'manifest.json')==self.manifest_sha256,'BC manifest changed')
        for record in (self.manifest['index'],*self.manifest['shards']):
            path=self.local(record['path'])
            require(path.stat().st_size==record['bytes'] and file_sha(path)==record['sha256'],'BC referenced file hash differs')

    def __getitem__(self,key):
        if key=='rows':return self.rows
        if key=='sha256':return self.manifest['logical_sha256']
        return self.manifest['metadata'][key]
    def __iter__(self):return iter((*self.manifest['metadata'],'rows','sha256'))
    def __len__(self):return len(self.manifest['metadata'])+2


class JSONStream:
    """Legacy JSON conversion reads one value/row at a time, including large rows."""
    def __init__(self,stream):self.stream=stream;self.buffer='';self.position=0;self.eof=False;self.decoder=json.JSONDecoder()
    def fill(self):
        self.buffer=self.buffer[self.position:];self.position=0
        part=self.stream.read(64*1024);self.buffer+=part;self.eof=not part
    def peek(self):
        while True:
            while self.position<len(self.buffer) and self.buffer[self.position].isspace():self.position+=1
            if self.position<len(self.buffer):return self.buffer[self.position]
            if self.eof:return ''
            self.fill()
    def expect(self,char):
        require(self.peek()==char,'Malformed legacy dataset JSON');self.position+=1
    def value(self):
        self.peek()
        while True:
            try:
                value,end=self.decoder.raw_decode(self.buffer,self.position)
                if end==len(self.buffer) and not self.eof:
                    self.fill();continue  # A number/token might continue in the next chunk.
                self.position=end;return value
            except json.JSONDecodeError:
                require(not self.eof,'Truncated legacy dataset JSON');self.fill()


def convert_json(source,target,schema,**options):
    source=Path(source);original=file_sha(source);writer=BCWriter(target,schema,**options);metadata={}
    try:
        return _convert_json(source,original,writer,metadata)
    finally:
        writer.close_shard()


def _convert_json(source,original,writer,metadata):
    with source.open('r',encoding='utf-8') as stream:
        parser=JSONStream(stream);parser.expect('{')
        while parser.peek()!='}':
            key=parser.value();parser.expect(':');require(key not in metadata,'Duplicate legacy dataset key')
            if key=='rows':
                parser.expect('[')
                while parser.peek()!=']':
                    writer.append(parser.value())
                    if parser.peek()==']':break
                    parser.expect(',')
                parser.expect(']');metadata['rows']=None
            else:metadata[key]=parser.value()
            if parser.peek()=='}':break
            parser.expect(',')
        parser.expect('}');require(not parser.peek(),'Trailing legacy JSON content')
    require(file_sha(source)==original and 'sha256' in metadata and 'rows' in metadata,'Legacy source changed or incomplete')
    return writer.finish(metadata,expected_sha256=metadata['sha256'])
