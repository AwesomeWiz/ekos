"""Bounded single-view index microbenchmarks."""
from common import *
from benchmarks.task3.scale import Partition,View,resolve,scope,Target
from benchmarks.task2.scale import state
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import ctypes, gc

def capacity():
    if os.name=='nt':
        m=(ctypes.c_ulonglong*8)()
        m[0]=64
        assert ctypes.windll.kernel32.GlobalMemoryStatusEx(m)
        return min(m[2],m[4])//2**20
    return os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')//2**20

def sample(n,i):
    view=View(AUTH,'source','pub','v1','grant')
    rows,ingest=timed(lambda:tuple(replace(d,source_instance='source') for d in scope(n)))
    def capture(d):
        return Item.capture(d,AUTH,view.publication,view.grant)
    items,prep=timed(lambda:tuple(map(capture,rows)))
    index=Partition(lambda v,t:v==view and t is items)
    def build():
        return index.publish(view,items)
    token,cold=timed(build)
    def read(t):
        return index.lookup(token,AUTH,t)[0]
    costs=[]
    for name in ('task 1','package bridge','absent queue'):
        target=Target(name,'commit','author')
        a,scan=timed(lambda:resolve(target,rows))
        b,first=timed(lambda:read(target))
        assert a.state==b.state and set(r.document_id for r in a.records)==set(r.document_id for r in b.records)
        _,hundred=timed(lambda:[read(target) for _ in range(100)])
        costs.append(dict(query=name,state=state(a),scan=scan,first=first,warm100=hundred))
    with ThreadPoolExecutor(4) as pool:
        results,concurrent=timed(lambda:list(pool.map(read,[Target('task 1','commit','author')]*100)))
        assert all(r.records==(rows[1],) for r in results)
    updates=[]
    for width in (1,10,n//4):
        def delta():
            return tuple(capture(replace(rows[k],metadata=dict(aliases=[f'changed {width} {k}']))) if k<width else v
                         for k,v in enumerate(items))
        items,create=timed(delta)
        old=token
        token,commit=timed(build)
        assert read(Target(f'changed {width} 0','commit','author')).records[0].document_id=='0'
        try:index.lookup(old,AUTH,target)
        except PermissionError:pass
        else:raise AssertionError('old token')
        updates.append(dict(width=width,create=create,commit=commit))
    items=items[1:]
    token,eligibility=timed(build)
    assert not read(Target(f'changed {n//4} 0','commit','author')).records
    index.withdraw()
    token,rebuild=timed(build)
    assert not read(Target(f'changed {n//4} 0','commit','author')).records
    view=replace(view,publication='replacement')
    items,recapture=timed(lambda:tuple(map(capture,rows)))
    token,replacement=timed(build)
    assert read(Target('task 1','commit','author')).records==(rows[1],)
    return dict(n=n,repeat=i,ingest=ingest,capture=prep,build=cold,queries=costs,concurrent100=concurrent,
                updates=updates,eligibility=eligibility,recovery=rebuild,recapture=recapture,replacement=replacement)

if __name__=='__main__':
    for n in (1000,10000,100000,500000,1000000):
        available=capacity()
        if available < (8192 if n>100000 else 900 if n==100000 else 192):
            save('scale'+str(n),dict(skipped='memory budget',available_MiB=available))
            continue
        batch=[]
        for i in range(3):
            gc.collect()
            r=sample(min(n,100000),i)
            batch.append(r)
            if n>100000:
                if r['build']['ms']>120000:break
                batch.extend(sample(100000,i) for _ in range(n//100000-1))
            print(n,i,flush=True)
        save('scale'+str(n),dict(samples=batch,available_MiB=available))

