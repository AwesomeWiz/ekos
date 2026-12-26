"""Sequence experiment on FR1 depth-three alternative-proof topology."""
from base import *
from maintenance import scope,Proof,MaintenanceTurn,maintain,Demand,replace,product,Item
from statistics import median
import random
MODES=['full','selective','heuristic','fit']
STREAMS={'sparse':[1,4]*12,'dense':[64,120]*12,
         'mixed':[1,4,16,64,120,4]*4,'shift':[1,4]*6+[64,120]*6}
def play(stream,reads,fan,repeat,threshold):
    def initial():
        leaves={str(i):replace(Item.capture(d,AUTH,'p','g'),payload=str(i%2)) for i,d in enumerate(scope(128))}
        steps={}
        for k in range(0,128,4):
            for level in range(3):
                src=str(k) if level==0 else f'{k}-{level-1}'
                steps[f'{k}-{level}']=Proof('sum',((src,),(str(k+2),)))
            if fan:steps[f'f{k}']=Proof('sum',((str(k),'0'),))
        return leaves,steps
    (leaves,steps),prep=timed(initial)
    def fresh():
        turn=MaintenanceTurn(AUTH,steps,lambda _,vs:sum(int(v.payload) if isinstance(v,Item) else v for v in vs))
        turn.refresh(leaves,lambda _:True,lambda:True)
        return turn
    rng=random.Random(SEED+repeat+reads)
    order=MODES.copy()
    rng.shuffle(order)
    turns={}
    cold={}
    for m in order:turns[m],cold[m]=timed(fresh)
    events=[]
    for i,width in enumerate(STREAMS[stream]):
        def change():
            return {k:replace(v,payload=str(1-int(v.payload))) if int(k)<width else v for k,v in leaves.items()}
        leaves,update=timed(change)
        rng.shuffle(order)
        results={}
        costs={}
        for mode in order:
            def run():
                t=turns[mode]
                args=(leaves,lambda _:True,lambda:True)
                if mode=='heuristic':return maintain(t,*args,demand=Demand(arrivals=width,index_us=2,queries=reads))
                full=mode=='full' or (mode=='fit' and width>=threshold)
                return t.refresh(*args,full=full),dict(strategy='full' if full else 'selective')
            ((out,dirty),pred),cost=timed(run)
            def queries():
                return tuple(out.get(f'{4*((i+j)%32)}-2') for j in range(reads))
            answers,qcost=timed(queries)
            results[mode]=(out,answers)
            costs[mode]=dict(refresh=cost,lookup=qcost,dirty=len(dirty),strategy=pred['strategy'])
        assert all(v==results['full'] for v in results.values())
        events.append(dict(width=width,create=update,modes=costs))
    recovery={}
    for m in order:
        t,recovery[m]=timed(fresh)
        assert t.live==turns[m].live
    return dict(stream=stream,reads=reads,fan=fan,repeat=repeat,threshold=threshold,create=prep,cold=cold,
                events=events,recovery=recovery)

def summarize(runs,fees):
    rows=[]
    for stream,reads,fan in product(STREAMS,(1,10,100),(False,True)):
        group=[r for r in runs if (r['stream'],r['reads'],r['fan'])==(stream,reads,fan)]
        def median_cost(fn):return median(fn(r) for r in group)
        result={}
        for m in MODES:
            def parts(r):
                return [r['create']['ms']+r['cold'][m]['ms'],
                    sum(x['create']['ms']+x['modes'][m]['refresh']['ms']+x['modes'][m]['lookup']['ms'] for x in r['events']),
                    r['recovery'][m]['ms']]
            result[m]=[median_cost(lambda r:parts(r)[i]) for i in range(3)]
        savings=min(result[m][1] for m in MODES[:-1])-result['fit'][1]
        rows.append(dict(stream=stream,reads=reads,fan=fan,setup_steady_recovery=result,
            best=min(MODES,key=lambda m:result[m][1]),saving=savings,
            cycles_to_pay=1+int(fees[fan]/savings) if savings>0 else None))
    return rows

if __name__=='__main__':
    dev=load('calibration')['development']
    thresholds={}
    fees={}
    for fan in (False,True):
        d=[r for r in dev if r['depth']==3 and r['fan']==fan and r['alternative']]
        assert len(d)==12
        thresholds[fan]=min((0,5,20,64,129),key=lambda t:sum(r['full' if r['width']>=t else 'selective']['ms'] for r in d))
        fees[fan]=sum(r[m]['ms'] for m in MODES[:2] for r in d)
    configs=list(product(STREAMS,(1,10,100),(False,True),range(3)))
    random.Random(SEED).shuffle(configs)
    runs=[play(s,q,f,i,thresholds[f]) for s,q,f,i in configs]
    store('cycles',dict(runs=runs,fees=fees,summary=summarize(runs,fees)))

