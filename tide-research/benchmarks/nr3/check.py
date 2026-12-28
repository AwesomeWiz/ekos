"""Run python -B check.py. No writes unless redirected by the reviewer."""
import sys
from pathlib import Path
from fractions import Fraction
from itertools import product, combinations
from functools import lru_cache
from random import Random
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "nr2"))
from reference import Tick, offline
from policies import run

assert __debug__
names = ("rental", "capgreedy", "expiry", "partition", "decay", "scaled")


def instance(c, tr):
    n = len(c)
    assert n and all(type(x) is int and x >= 0 for x in c)
    for t, q in enumerate(tr):
        assert all(len(a) == n for a in (q.rent, q.end, q.check))
        assert all(type(x) is int and x >= 0 for x in q.rent+q.check)
        assert all(type(x) is int and x > t for x in q.end)
        assert all(type(p) is int and 0 <= p < 2**n for p in (*q.proofs, q.denied, q.cut))
        assert all(not p & q.denied for p in q.proofs)


def intervals(tr, i):
    for s, q in enumerate(tr):
        if q.denied >> i & 1:
            continue
        e = s+1
        while e < min(len(tr), q.end[i]) and not (tr[e].cut | tr[e].denied) >> i & 1:
            e += 1
        yield s, e


def packing(tr, i):
    # Enumerate all subsets, no greedy partition or balance simulation.
    spans = list(intervals(tr, i))
    best = 1
    for s, e in spans:
        sub = [(a, b) for a, b in spans if s <= a < e]
        for r in range(best+1, len(sub)+1):
            if any(all(b <= u for (_, b), (u, _) in zip(S, S[1:]))
                   for S in combinations(sub, r)):
                best = r
            else:
                break
    return best


def oracle(c, tr):
    # Eliminate one item at a time for a fixed proof schedule. A first uncovered
    # use can be served by any prior legal start, including an idle prefetch.
    def item(i):
        spans = list(intervals(tr, i))

        @lru_cache(None)
        def price(times):
            if not times:
                return 0
            return min(c[i]+sum(tr[t].rent[i] for t in range(s+1, u+1)) +
                       price(times[j+1:]) for s, e in spans if s <= times[0] < e
                       for j, u in enumerate(times) if u < e)
        return price
    prices = [item(i) for i in range(len(c))]
    return min(sum(prices[i](times)+sum(tr[t].check[i] for t in times)
                   for i in range(len(c))
                   for times in [tuple(t for t, p in enumerate(schedule) if p >> i & 1)])
               for schedule in product(*(q.proofs or (0,) for q in tr)))


def examine(c, tr, caps, benchmark=False):
    instance(c, tr)
    n = len(c)
    assert len(caps) == n and all(type(k) is int and k >= packing(tr, i)
                                   for i, k in enumerate(caps))
    opt = oracle(c, tr)
    if benchmark:
        assert offline(c, tr) == opt
    m, rows = run(c, tr, "scaled", caps)
    assert m["correct"] == sum(bool(q.proofs) for q in tr)
    limit = 0
    dual = 0
    for t, b, y in rows:
        assert y >= 0 and tr[t].proofs and b
        proofs = [x | x << n for x in tr[t].proofs]
        assert all(b & p for p in proofs)
        assert all(any(b & p == 1 << i for p in proofs) for i in range(2*n) if b >> i & 1)
        limit = max(limit, sum(caps[i]+int(any(q.rent[i] for q in tr))
                               for i in range(n) if b >> i & 1)+(b >> n).bit_count())
        dual += y
    for i in range(n):
        for t, q in enumerate(tr):
            assert sum(y for j, b, y in rows if j == t and b >> (n+i) & 1) <= q.check[i]
        for s, e in intervals(tr, i):
            for u in range(s, e):
                assert sum(y for t, b, y in rows if s <= t <= u and b >> i & 1) <= (
                    c[i]+sum(tr[t].rent[i] for t in range(s+1, u+1)))
    assert dual <= opt <= m['total'] <= limit*dual
    if benchmark:
        bills = [run(c, tr, p, caps)[0]['total'] for p in names]
        assert min(bills) >= opt
        return [opt]+bills
    return m['total'], opt, limit


def grid():
    # Exhaustive Cartesian subdomains, no post-hoc caps.
    families = ((0,), (1,), (2,), (3,), (1, 2))
    offers = tuple(product(range(1, 4), range(2, 4), (3,)))
    for mode in ('offers', 'charges', 'scope'):
        count = 0
        worst = Fraction()
        example = None
        if mode == 'offers':
            layouts = list(product(offers, repeat=2))
            cases = product(layouts, [(1, 1)], [(0, 0)], [(0, 0)], [(0, 0)], [(0, 0)])
        elif mode == 'charges':
            cases = product([((3, 2, 3), (3, 3, 3))], product(range(3), repeat=2),
                            product(range(2), repeat=2), product(range(2), repeat=2),
                            [(0, 0)], [(0, 0)])
        else:
            cases = product([((3, 2, 3), (3, 2, 3))], [(1, 2)], [(0, 1)], [(1, 0)],
                            product(range(4), repeat=2), product(range(4), repeat=2))
        for (a, b), c, h, v, cuts, denials in cases:
            for ps in product(families, repeat=3):
                tr = [Tick(tuple(p for p in ps[t] if not p & d), (a[t], b[t]), h, v, cut, d)
                      for t, cut, d in zip(range(3), (0,)+cuts, (0,)+denials)]
                caps = (2, 1) if mode == 'charges' else (2, 2)
                bill, opt, limit = examine(c, tr, caps)
                count += 1
                if opt and Fraction(bill, opt) > worst:
                    worst = Fraction(bill, opt)
                    example = (a, b, c, h, v, cuts, denials, ps, bill, opt, limit)
        print(mode, count, 'max', worst, example, flush=True)


def adversaries():
    for k in range(1, 10):
        # Uniform hidden identity. Exhaust all advance subsets. Once revealed,
        # each missed singleton costs one per tick. Every distribution over
        # subsets is a convex combination of the checked expectations.
        for bought in range(1 << k):
            assert sum(bought.bit_count()+k*(1-(bought >> j & 1)) for j in range(k)) == k*k
        tr = [Tick((0,), (k+1,), (0,), (0,))] + [
            Tick((1,), (j+1,), (0,), (0,)) for j in range(1, k+1)]
        assert oracle((1,), tr) == 1 and run((1,), tr, "scaled", (k,))[0]['total'] == k
    print("uniform and singleton 1..9 passed")
    for f, k in product(range(1, 9), range(1, 9)):
        z = (0,)*f
        tr = [Tick((0,), (1+f*k,)*f, z, z)]
        for j in range(k):
            for a in range(f):
                tr.append(Tick(tuple(1 << b for b in range(a, f)), (1+(j+1)*f,)*f, z, z))
        assert run((1,)*f, tr, 'scaled', (k,)*f)[0]['total'] == f*k
        if f*k <= 6:
            assert oracle((1,)*f, tr) == 1
    print("joint equality f,k=1..8 passed")


def permits():
    # Coester & Turoczy, ESA 2026 Algorithm 1 on its actual fixed-menu domain.
    # Standard PPP assumes no check fee, no retention payment and no cuts.
    costs, lengths = (1, 3, 6), (1, 5, 12)
    total = [0]*8
    for pattern in product((0, 1), repeat=8):
        y = [0]*len(pattern)
        price = end = 0
        tr = []
        for t, rain in enumerate(pattern):
            if rain and end <= t:
                y[t], j = min((c-sum(y[max(0, t-d+1):t]), i)
                              for i, (c, d) in enumerate(zip(costs, lengths)))
                assert y[t] >= 0
                end = t+lengths[j]
                price += costs[j]
            tr.append(Tick((1, 2, 4) if rain else (0,), tuple(t+d for d in lengths),
                           (0,)*3, (0,)*3))
        # No prefetch advantage with fixed duration, so use first uncovered day.
        dp = [0]*(len(tr)+max(lengths))
        for t in reversed(range(len(tr))):
            dp[t] = min(c+dp[t+d] for c, d in zip(costs, lengths)) if pattern[t] else dp[t+1]
        assert dp[0] <= price <= 3*dp[0]
        bills = [run(costs, tr, p, (1,)*3)[0]['total'] for p in names]
        assert dp[0] <= min(bills) and bills[-1] <= 3*dp[0]
        total = list(map(sum, zip(total, [dp[0]]+bills+[price])))
    print('PPP 256', total, 'last column ESA')


def unseen():
    bills = []
    for seed in range(3300, 3364):
        rng = Random(seed)
        c = tuple(rng.randint(1, 6) for _ in range(3))
        tr = []
        for t in range(5):
            d = rng.choice((0, 0, 1, 2, 4))
            p = tuple(x for x in rng.sample(range(1, 8), 3) if not x & d)
            tr.append(Tick(p, (t+rng.randint(1, 3), t+2, t+3),
                           tuple(rng.randint(0, 2) for _ in c),
                           tuple(rng.randint(0, 2) for _ in c), rng.randrange(8), d))
        b = examine(c, tr, (3, 1, 1), True)
        bills.append(b)
        print(seed, *b)
    print("unseen totals", *map(sum, zip(*bills)))


if __name__ == '__main__':
    print("OPT", *names)
    # A cheap, apparently durable decoy is cut at every boundary.
    tr = [Tick((1, 2), (60, 60), (0, 0), (0, 0), int(t > 0)) for t in range(60)]
    costs = [offline((1, 2), tr)] + [run((1, 2), tr, p, (1, 1))[0]["total"] for p in names]
    assert costs == [2, 60, 60, 60, 4, 4, 4]
    print("cut decoy", *costs)
    adversaries()
    unseen()
    permits()
    grid()
