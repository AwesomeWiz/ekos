"""Frozen GB-1 synthetic events. No external truth or provider adapter is enabled."""
from dataclasses import dataclass
from datetime import datetime,timezone
import hashlib,json

def date(day):
    return datetime(2026,1,day,tzinfo=timezone.utc)

@dataclass(frozen=True)
class Version:
    fid:str
    rev:int
    service:str
    owner:str
    start:int
    end:int=0
    @property
    def resource(self): return 'registry:'+self.fid
    @property
    def witness(self): return [self.owner,self.fid,str(self.rev),self.resource,str(self.rev)]

@dataclass(frozen=True)
class Request:
    name:str
    day:int=12
    epoch:int=4
    service:str='payments'
    op:str='owners'
    deny:str=''
    complete:bool=True
    available:bool=True

def events(n):
    assert n in (1000,10000,100000)
    def distract(i,rev):
        return Version(f'd{i}',rev,f's{i}',f'team{i%89}-{rev}',1)
    yield 'load',(),[Version('a',1,'payments','alice',1),Version('manager',1,'bob','carol',1),
                      *(distract(i,1) for i in range(n-2))]
    yield 'correction',('a:1',),[Version('a',2,'payments','alice',1,10),Version('b',1,'payments','bob',10)]
    yield 'alternative',(),[Version('c',1,'payments','bob',10)]
    yield 'same_start',('c:1',),[Version('c',2,'payments','dana',10)]
    for name,left,count in [('sparse',0,max(1,n//1000)),('dense',n//2,n//10)]:
        yield name,tuple(f'd{i}:1' for i in range(left,left+count)),[distract(i,2) for i in range(left,left+count)]

def cases(n):
    return [Request('initial',12,1),Request('before_boundary',9,2),Request('at_boundary',10,2),
            Request('alternative',12,3),Request('same_start'),Request('revoked',deny='registry:b'),
            Request('exact_empty',service='absent'),Request('missing_coverage',complete=False),
            Request('no_authority',available=False),Request('count',op='count'),Request('threshold',op='threshold'),
            Request('threshold_false',epoch=3,op='threshold'),Request('two_hop',op='chain'),
            Request('sparse_update',epoch=5,service='s0'),Request('dense_update',epoch=6,service=f's{n//2}')]

def fingerprint(batch):
    return hashlib.sha256(json.dumps(batch,default=vars,separators=(',',':')).encode()).hexdigest()

def labels(n):
    # Hand-authored expectations. No graph/ledger access.
    a=['alice','a','1','registry:a','1']
    b=['bob','b','1','registry:b','1']
    c=['bob','c','1','registry:c','1']
    d=['dana','c','2','registry:c','2']
    m=['carol','manager','1','registry:manager','1']
    def updated(i):return [f'team{i%89}-2',f'd{i}','2',f'registry:d{i}','2']
    return dict(initial=[['alice'],[a]],before_boundary=[['alice'],[['alice','a','2','registry:a','2']]],
        at_boundary=[['bob'],[b]],alternative=[['bob'],[b,c]],same_start=[['bob','dana'],[b,d]],
        revoked=[['dana'],[d]],exact_empty=[[],[]],missing_coverage=['withhold',[]],no_authority=['withhold',[]],
        count=[2,[b,d]],threshold=[True,[b,d]],threshold_false=[False,[b,c]],two_hop=[['carol'],[b,d,m]],
        sparse_update=[[updated(0)[0]],[updated(0)]],dense_update=[[updated(n//2)[0]],[updated(n//2)]])
