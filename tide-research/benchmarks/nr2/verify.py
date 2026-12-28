"""Run with Python 3.10+ and assertions enabled."""
import csv
from itertools import product
from random import Random
from time import perf_counter_ns
from fractions import Fraction
from reference import Tick, cover, certificates, brute, offline, optimum, decision
from policies import POLICIES, run, audit

assert __debug__


def check():
    count = 0
    for costs in product(range(3), repeat=3):
        for family in range(1, 128):
            rows = tuple(i+1 for i in range(7) if family >> i & 1)
            obj, s = cover(rows, costs)
            proofs = [p for p in range(8) if all(r & p for r in rows)]
            assert certificates(proofs, costs)[0] == (obj, s)
            count += 1
    print('cover', count)
    count = 0
    for demands in product([(0,), (1,), (2,), (3,), (1, 2)], repeat=3):
        for ttls in product((1, 3), repeat=3):
            for h, cut in product((0, 1), (0, 1)):
                tr = [Tick(p, (t+ttls[t], t+2), (h, 2*h), (1-h, h),
                           cut if t == 1 else 0) for t, p in enumerate(demands)]
                c = (2, 3)
                opt = offline(c, tr)
                assert brute(c, tr) == opt
                for name in POLICIES:
                    m, r = run(c, tr, name, (3, 1))
                    assert m['total'] >= opt and m['correct'] == 3
                    if name == 'decay':
                        audit(c, tr, m, r, opt)
                    if name == 'scaled':
                        audit(c, tr, m, r, opt, (3, 1))
                count += 1
    print('traces', count)
    permits = [Tick((1, 2), (j+1, 60), (0, 0), (0, 0)) for j in range(60)]
    assert offline((1, 3), permits) == 3
    assert [run((1, 3), permits, p, (1, 1))[0]['total']
            for p in ('capgreedy', 'scaled', 'expiry')] == [60, 6, 3]
    uncut = next([Tick(x.proofs, x.end, x.rent, x.check) for x in tr]
                 for mode, seed, c, tr in examples() if mode == 'mixed' and seed == 2)
    assert run((1,)*4, uncut, 'scaled', (1, 1, 1, 2))[0]['total'] == 5
    q = lambda p: Tick(p, (2, 2), (0, 0), (0, 0))
    root = q((1, 2))
    children = [q((1,)), q((2,))]
    assert optimum((1, 1), [[(1, root)], [(1, x) for x in children]]) == Fraction(3, 2)
    assert all(offline((1, 1), [root, x]) == 1 for x in children)
    print('nonclairvoyant 3/2 vs offline 1')
    for n in range(1, 8):
        w = [(1 << i, 1, (1 << i,)) for i in range(n)]
        a, b, g = decision(w, (1,)*n)
        assert a[0] == b[0] == g == Fraction(n+1, 2)
    # Address bits in positions 0,1, four payload bits in positions 2..5.
    worlds = [(x, 1, (3 | (4 << (x & 3)),)) for x in range(64)]
    a, b, g = decision(worlds, (1,)*6)
    print('address', a, b, g)
    assert a[0] == 3 and b[0] == g == Fraction(9, 2)
    # Independent OR, both outcomes get explicit proofs.
    w = [(x, (9 if x & 4 else 1), tuple(1 << i for i in range(3) if x >> i & 1) or (7,))
         for x in range(8)]
    a, b, g = decision(w, (2, 2, 3))
    print('independent OR', a, b, g)
    assert a[0] == b[0] == Fraction(33, 10)


def random_trace(seed, mode):
    rng = Random(seed)
    c = tuple(rng.randrange(1, 10) for _ in range(3))
    trace = []
    for t in range(6):
        p = sorted(rng.sample(range(1, 8), rng.randint(1, 4)))
        h, v, d = [tuple(rng.randrange(4) for _ in c) for _ in range(3)]
        cut, denial = rng.randrange(8), rng.choice([0, 0, 1, 2, 4])
        deny = denial if mode == 'change' else 0
        proofs = tuple(s for s in p if not s & deny)
        end = tuple(t+1+x for x in (d if mode == 'rolling' else (3, 1, 2)))
        trace.append(Tick(proofs, end, h, v, cut if mode == 'change' else 0, deny))
    return c, trace


def examples():
    for mode in ('fifo', 'rolling', 'change'):
        for seed in range(32):
            yield mode, seed, *random_trace(seed, mode)
    for k in range(1, 7):
        yield 'reversal', k, (1,), [Tick((0,), (k+1,), (0,), (0,))] + [
            Tick((1,), (t+1,), (0,), (0,)) for t in range(1, k+1)]
    for fee in (0, 99):
        tr = [Tick(tuple(1 << i for i in range(t, 4)), (6,)*4, (0,)*4, (0,)*4)
              for t in range(4)]
        tr.append(Tick((0,), (6,)*4, (fee,)*4, (0,)*4))
        yield 'nested', fee, (100,)*4, tr
    for k in (2, 4, 6):
        f = 4
        tr = [Tick((0,), (1, 1, 1, 1+k*f), (0,)*f, (0,)*f)]
        for j in range(k):
            for i in range(f):
                tr.append(Tick(tuple(1 << x for x in range(i,f)), (1+(j+1)*f,)*f, (0,)*f, (0,)*f, 7 if i == 0 else 0))
        yield 'mixed', k, (1,)*f, tr
    # Distinct failure: retaining an irrelevant item at high cumulative rent.
    yield 'idle', 0, (5,), [Tick((1,) if not t else (0,), (9,), (4,), (1,)) for t in range(9)]
    yield 'zero', 0, (0, 3), [Tick((1, 2), (4, 4), (1, 1), (0, 2)) for _ in range(4)]


def compare():
    rows = []
    for mode, seed, c, trace in examples():
        start = perf_counter_ns()
        opt = offline(c, trace)
        off_ns = perf_counter_ns()-start
        caps = {'rolling': (4,)*3, 'reversal': (seed,), 'mixed': (1, 1, 1, seed)}.get(mode, (1,)*len(c))
        for name in POLICIES:
            start = perf_counter_ns()
            m, dual = run(c, trace, name, caps)
            ns = perf_counter_ns()-start
            assert opt <= m['total'] and m['correct']+m['abstain'] == len(trace)
            k, lb = audit(c, trace, m, dual, opt, caps if name == 'scaled' else None) if name in ('decay', 'scaled') else ('', '')
            if mode == 'mixed' and name in ('decay', 'scaled'):
                assert opt == 1 and m['total'] == (seed if name == 'scaled' else 4*seed)
            if mode == 'nested' and name == 'decay':
                assert m['total'] == 4*(100+seed) and opt == 100
            if mode == 'reversal' and name == 'decay':
                assert k == m['total'] == seed and opt == 1
            rows.append(dict(mode=mode, seed=seed, policy=name, **m, opt=opt, K=k,
                             lower=lb, ns=ns, offline_ns=off_ns))
    for name in POLICIES:
        group = [r for r in rows if r['policy'] == name and r['mode'] in ('fifo','rolling','change')]
        print(name, *(sum(r[x] for r in group) for x in
                      'buy validation storage held repeat correct abstain total opt ns'.split()),
              round(max(r['total']/r['opt'] for r in group), 3))
    return rows


if __name__ == '__main__':
    import sys
    check()
    rows = compare()
    if '--write' in sys.argv:
        with open('observations.csv', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
    else:
        with open('observations.csv', newline='') as f:
            expected = list(csv.DictReader(f))
        assert len(expected) == len(rows)
        for row, ref in zip(rows, expected):
            assert all(str(v) == ref[key] for key, v in row.items() if not key.endswith('_ns') and key != 'ns')
