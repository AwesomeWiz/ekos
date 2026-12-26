"""Calibrate per topology on disjoint event widths. No change to product selection."""
from common import *
from benchmarks.task3.scale import trials, scope, Proof, MaintenanceTurn, Demand, maintain
from dataclasses import replace
from statistics import median
from itertools import product

def workload(width,depth,fan,alternative,repeat,threshold=None):
    leaves={str(i):replace(Item.capture(d,AUTH,'p','g'),payload=str(i%2)) for i,d in enumerate(scope(128))}
    steps={}
    for k in range(0,128,4):
        for level in range(depth):
            src=str(k) if level==0 else f'{k}-{level-1}'
            pairs=((src,), (str(k+2),)) if alternative else ((src,),)
            steps[f'{k}-{level}']=Proof('sum',pairs)
        if fan:
            steps[f'f{k}']=Proof('sum',((str(k),'0'),))
    def compute(op,values):
        return sum(int(v.payload) if isinstance(v,Item) else v for v in values)
    def fresh():
        t=MaintenanceTurn(AUTH,steps,compute)
        t.refresh(leaves,lambda _:True,lambda:True)
        return t
    order=['full','selective','heuristic']+(['fit'] if threshold is not None else [])
    random.Random(SEED+repeat+width).shuffle(order)
    turns,setup=timed(lambda:{name:fresh() for name in order})
    new=leaves.copy()
    for i in range(width):
        new[str(i)]=replace(new[str(i)],payload='7')
    out=dict(width=width,depth=depth,fan=fan,alternative=alternative,repeat=repeat,
             threshold=threshold,setup_per_ms=setup['ms']/len(order),steps=len(steps))
    states={}
    for name in order:
        turn=turns[name]
        def call():
            args=new,lambda _:True,lambda:True
            if name=='heuristic':return maintain(turn,*args,demand=Demand(arrivals=width,index_us=2))
            full=name=='full' or (name=='fit' and width>=threshold)
            return turn.refresh(*args,full=full),dict(strategy='full' if full else 'selective')
        old=turn.live
        ((states[name],dirty),pred),cost=timed(call)
        delta={k for k in steps if old.get(k)!=states[name].get(k)}
        out[name]=dict(**cost,strategy=pred['strategy'],missed=len(delta-dirty),extra=len(dirty-delta))
        assert not delta-dirty
    assert all(state==states['full'] for state in states.values())
    return out

if __name__=='__main__':
    save('events',[dict(r,repeat=i) for i in range(3) for r in trials()])
    train=[]
    test=[]
    for shape in product((1,3),(False,True),(False,True)):
        dev=[workload(w,*shape,i) for w in (2,8,32,96) for i in range(3)]
        train.extend(dev)
        def objective(t):
            return sum(r['full' if r['width']>=t else 'selective']['ms'] for r in dev)
        cut=min((0,5,20,64,129),key=objective)
        test.extend(workload(w,*shape,i,cut) for w in (1,4,16,64,120) for i in range(3))
    save('calibration',dict(development=train,evaluation=test))

