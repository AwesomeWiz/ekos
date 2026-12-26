"""Exploratory ownership projection. This does not certify evidence witnesses."""
from common import *
from at01_harness import checkpoints
from at01_policy_adapter import acquire
from datetime import datetime
from tide.model import EvaluationFailure
import tracemalloc

def owners(p,mode):
    pin=acquire(p)
    if isinstance(pin,EvaluationFailure) or p['known_epoch']>p['committed_epoch']:
        return 'unavailable',[],[]
    if not p['complete']:return 'insufficient_data',[],[]
    auth,allows=pin
    target=p['query']['params']['service_id']
    epoch={'static':1,'refresh':p['committed_epoch']}.get(mode,p['known_epoch'])
    def current(f):
        return f['tx_from']<=epoch and (f['tx_to'] is None or epoch<f['tx_to'])
    def valid(f):
        instant=datetime.fromisoformat(p['valid_at'])
        return datetime.fromisoformat(f['valid_from'])<=instant and (f['valid_to'] is None or instant<datetime.fromisoformat(f['valid_to']))
    candidates=[f for f in p['facts'] if f['tenant']==p['tenant'] and allows(auth,f['resource_id'])
        and allows(auth,f['source']['resource_id']) and current(f) and (mode!='both' or valid(f))]
    ranks=bm25(target,[json.dumps(f['fields']) for f in candidates])
    docs=[candidates[j] for j in ranks[:3] if candidates[j]['fields']['service_id']==target]
    return 'exact',sorted({f['fields']['owner_id'] for f in docs}),[(f['fact_id'],f['version']) for f in docs]

if __name__=='__main__':
    gold={r['case']:r['expected'] for r in load('temporal') if r['architecture']=='B7'}
    rows=[]
    tracemalloc.start()
    for c in checkpoints():
        p=c.input()
        if p['query']['template']!='service_owners':continue
        g=gold[c.id]
        expected=sorted({r['owner_id'] for r in g.get('rows',[])})
        for mode in ('static','refresh','observed','both'):
            for i in range(3):
                (status,values,ids),cost=timed(lambda:owners(p,mode))
                rows.append(dict(case=c.id,mode=mode,repeat=i,answer=values,expected=expected,status=status,
                                 expected_status=g['status'],refs=ids,correct=values==expected and status==g['status'],**cost))
    save('ownership',dict(rows=rows,python_peak=tracemalloc.get_traced_memory()[1]))

