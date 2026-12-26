"""Point ablations never return evidence to a client."""
from common import *
from at01_harness import (checkpoints,run_checkpoint,synthetic_store,synthetic_policy,
    result_shape,bind_query,_point,_mapping,evaluate,EvaluationFailure)
from at01_policy_adapter import acquire
from at01_store_adapter import real_store
from benchmarks.task2.controls import a2
import subprocess

cases=checkpoints()
oracle=json.loads(subprocess.run([sys.executable,'-I',str(ROOT.parents[2]/'tide-oracle/oracle_main.py')],
    input=json.dumps([c.input() for c in cases]),text=True,capture_output=True,check=True,timeout=90).stdout)
assert len(cases)==len(oracle)==94
def ablate(p,mode):
    if mode=='static':
        p['known_epoch']=1
    else:
        p['known_epoch']=p['committed_epoch']
    if mode=='head-only':
        p['valid_at']='2026-12-26T00:00:00Z'
    pin=acquire(p)
    if isinstance(pin,EvaluationFailure):
        return result_shape(pin)
    a,policy=pin
    m=_mapping(p)
    res=evaluate(bind_query(p['query']),synthetic_store(p),a,policy,requested_point=_point(p),
                 requested_mapping=m.identity if m else None)
    return result_shape(res)
rows=[]
for repeat in range(3):
    for c in cases:
        p=c.input()
        label=oracle[c.id]
        for mode in ('static','refreshed','head-only','B7','TIDE-store','TIDE-policy','TIDE-joint'):
            def run():
                if mode in ('static','refreshed','head-only'):
                    return ablate(c.input(),mode)
                actual=run_checkpoint(c,store=real_store if mode in ('TIDE-store','TIDE-joint') else synthetic_store,
                                      policy=acquire if mode in ('TIDE-policy','TIDE-joint') else synthetic_policy)
                assert actual==label,c.id
                return actual['result']
            result,cost=timed(run)
            r=row('AT01',dict(id=c.id,question=p['query']),mode,[],repeat)
            target=label['result']
            r.update(cost,valid_at=p['valid_at'],known_epoch=p['known_epoch'],head=p['committed_epoch'],
                     principal=[p['tenant'],p['principal_id'],p['policy_epoch']],expected=target,answer=result,
                     status=result['status'],correct=result==target,corpus=len(p['facts'])+len(p['extra_facts']),
                     events=len(p['events']),complete=p['complete'],stale=result['status']=='exact' and result!=target,
                     abstention=result['status']!='exact' if target['status']!='exact' else None,
                     historical=p['known_epoch']<p['committed_epoch'])
            rows.append(r)
save('temporal',rows)
save('a2',[a2(n) for _ in range(3) for n in (10,100)])

