"""Warm process, cold partition rebuilds and simulated placement controls."""
from common import *
from benchmarks.task3 import recovery
import tracemalloc

if __name__=='__main__':
    checks=recovery.controls()
    rows=[dict(repeat=i,**recovery.serving(n)) for i in range(3) for n in (1000,10000)]
    tracemalloc.start()
    recovery.serving(1000)
    mem=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    save('serving',dict(controls=checks,rows=rows,peak_1k_python=mem))

