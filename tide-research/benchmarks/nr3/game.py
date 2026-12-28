"""Exact minimum ratio against one fixed adaptive adversary, with two independent checks."""
from fractions import Fraction
from itertools import product
from functools import lru_cache


def add(out, o, a):
    out[o] = min(out.get(o, a), a)


def compose(A, B, cap):
    out = {}
    for x, a in A.items():
        for y, b in B.items():
            add(out, min(cap, x+y), a+b)
    return out


def game(f, k, N, M):
    # Map restricted offline cost to minimum online cost. P means an ancestor
    # purchase interrupts this node. Its cost belongs to the ancestor.
    F, P = {0: 1, 1: k}, {0: 0, 1: 0}
    for j in range(2, f+1):
        c = N**(j-1)
        seq, stop = {0: 0}, {}
        for _ in range(M):
            for o, a in compose(seq, P, c).items():
                add(stop, o, a)
            seq = compose(seq, F, c)
        phase = seq.copy()
        for o, a in stop.items():
            add(phase, o, a+c)
        seq, P = {0: 0}, {0: 0}
        for _ in range(k):
            for o, a in compose(seq, stop, c).items():
                add(P, o, a)
            seq = compose(seq, phase, c)
        F = seq
        add(F, 0, c)
    return F


def direct(f, k, N, M):
    """Enumerate all action subsets against the revealed calendar, then solve
    each resulting trace as a separate interval-cover problem."""
    events = []
    def node(j):
        start = len(events)
        events.append([False, {}])
        for _ in range(k):
            a = len(events)
            if j == 1:
                events.append([True, {}])
            else:
                for _ in range(M):
                    node(j-1)
            for t in range(a, len(events)):
                events[t][1][j-1] = len(events)
        events[start][1][j-1] = len(events)
    node(f)
    costs = [N**i for i in range(f)]
    T = len(events)
    spans = [[e.get(i, t+1) for i in range(f)] for t, (_, e) in enumerate(events)]
    for i in range(f):
        # Maximum disjoint intervals starting inside each purchase.
        for s in range(T):
            r = s
            count = 0
            for t in sorted(range(s, spans[s][i]), key=lambda t: spans[t][i]):
                if t >= r:
                    r = spans[t][i]
                    count += 1
            assert count <= k

    @lru_cache(None)
    def opt(mask):
        if not mask:
            return 0
        t = (mask & -mask).bit_length()-1
        return min(costs[i]+opt(mask >> d << d)
                   for s in range(t+1) for i, d in enumerate(spans[s]) if d > t)

    states = {(0, 0): 0}
    for t, (leaf, _) in enumerate(events):
        nxt = {}
        for (end, m), a in states.items():
            rain = leaf and end <= t
            for buy in range(1 << f):
                if rain and not buy:
                    continue
                idx = [i for i in range(f) if buy >> i & 1]
                new = max([end]+[spans[t][i] for i in idx])
                add(nxt, (max(new, t+1), m | (rain << t)), a+sum(costs[i] for i in idx))
        states = nxt
    out = {}
    for (_, mask), a in states.items():
        add(out, opt(mask), a)
    return out


def floor_bound(f, k, N):
    r = Fraction(k)
    for j in range(2, f+1):
        r = k+r*(1-Fraction(k, N))
    return r


if __name__ == "__main__":
    assert __debug__
    for args in product((1, 2), (1, 2, 3), (2, 3), (1, 2)):
        a, b = game(*args), direct(*args)
        assert a == b, (args, a, b)
    print("24 explicit games matched all conditional minima")
    for f, k, N in [(2, 2, 4), (2, 2, 16), (2, 2, 64), (2, 3, 32), (3, 2, 4), (3, 2, 8)]:
        M = f*k*N**(f-1)
        pairs = game(f, k, N, M)
        best = min(Fraction(a, o) for o, a in pairs.items() if o)
        assert best >= floor_bound(f, k, N)
        print(f, k, N, M, 'min', best, 'floor', floor_bound(f,k,N), 'target', f*k)
