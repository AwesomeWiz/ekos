from fractions import Fraction
from reference import bits, value, live

POLICIES = ('fresh', 'cheapest', 'rental', 'expiry', 'cover', 'decay', 'scaled', 'partition', 'capgreedy')


def run(c, trace, policy, caps=None):
    n = len(c)
    from math import lcm
    scale = caps if policy == 'scaled' else (1,)*n
    unit = lcm(*scale)
    credit, end, paid, seen = [0]*n, [0]*n, [0]*n, [False]*n
    m = dict(buy=0, validation=0, storage=0, held=0, repeat=0, available=0,
             abstain=0, correct=0, width=0, dual=0)
    limit, spent, last = [0]*n, [0]*n, [-1]*n
    m['avoidable'] = 0
    rows = []
    for t, q in enumerate(trace):
        assert all(d > t for d in q.end)
        assert all(not p & q.denied and p < 1 << n for p in q.proofs)
        old = live(end, t, q)
        for i, d in enumerate(old):
            h = q.rent[i]
            if (end[i] and not d) or (q.cut | q.denied) >> i & 1:
                credit[i] = 0
            if policy == 'partition':
                if (limit[i] <= t or (q.cut | q.denied) >> i & 1 or spent[i]+h > c[i]):
                    limit[i], spent[i], credit[i], d = q.end[i], 0, 0, 0
                else:
                    limit[i] = min(limit[i], q.end[i])
                    spent[i] += h
            if policy in ('decay', 'scaled'):
                credit[i] = max(0, credit[i]-unit*h)
            if d and (policy == 'fresh' or
                      (policy in ('rental', 'expiry', 'capgreedy') and paid[i]+h >= c[i] and h) or
                      (policy in ('decay', 'scaled') and not credit[i] and h)):
                d = 0
            if d:
                paid[i] += h
                m['storage'] += h
                m['held'] += 1
            end[i] = d

        def acquire(i):
            assert not end[i] and not q.denied >> i & 1
            m['buy'] += c[i]
            s = last[i]
            if (s >= 0 and trace[s].end[i] > t and
                    not any((x.denied | x.cut) >> i & 1 for x in trace[s+1:t+1]) and
                    sum(x.rent[i] for x in trace[s+1:t+1])-paid[i] < c[i]):
                m['avoidable'] += 1
            last[i] = t
            m['repeat'] += int(seen[i])
            seen[i], end[i], paid[i] = True, q.end[i], 0

        if not q.proofs:
            m['abstain'] += 1
            continue
        a = sum(1 << i for i, d in enumerate(end) if d)
        if policy in ('cover', 'decay', 'scaled', 'partition'):
            fees = tuple(cost*unit//k for cost, k in zip(c, scale)) + tuple(v*unit for v in q.check)
            loads = credit + [0]*n
            proofs = [p | p << n for p in q.proofs]
            while not any(p & a == p for p in proofs):
                missing = [p & ~a for p in proofs]
                b = 0
                for s in missing:
                    if not s & b:
                        b |= s & -s
                for i in bits(b):
                    if all(s & (b ^ (1 << i)) for s in missing):
                        b ^= 1 << i
                assert b and not b & a and all(p & b for p in proofs)
                y, j = min((fees[i]-loads[i], i) for i in bits(b))
                assert y >= 0
                for i in bits(b):
                    loads[i] += y
                rows.append((t, b, y))
                m['dual'] += y
                m['width'] = max(m['width'], b.bit_count())
                if j < n:
                    acquire(j)
                else:
                    m['validation'] += q.check[j-n]
                a |= 1 << j
            credit = loads[:n]
            chosen = next(p for p in q.proofs if (p | p << n) & a == (p | p << n))
        else:
            def price(p):
                return value(p, q.check) + sum(
                    Fraction(c[i], q.end[i]-t) if policy == 'expiry' else
                    Fraction(c[i], caps[i]) if policy == 'capgreedy' else c[i]
                    for i in bits(p & ~a))
            chosen = min(q.proofs, key=lambda p: (price(p), p))
            for i in bits(chosen & ~a):
                acquire(i)
            m['validation'] += value(chosen, q.check)
            a |= chosen << n
        assert chosen in q.proofs and all(end[i] > t and a >> (i+n) & 1 for i in bits(chosen))
        m['available'] += 1
        m['correct'] += 1
    m['total'] = m['buy']+m['storage']+m['validation']
    m['dual'] = Fraction(m['dual'], unit)
    return m, [(t, b, Fraction(y, unit)) for t, b, y in rows]


def audit(c, trace, metrics, rows, opt, caps=None):
    """Independently check every legal hold interval and validation column."""
    n = len(c)
    k = 1
    for t, q in enumerate(trace):
        for i in range(n):
            assert sum(y for j, b, y in rows if j == t and b >> (i+n) & 1) <= q.check[i]
    load = [[sum(y for j, b, y in rows if j == t and b >> i & 1)
             for t in range(len(trace))] for i in range(n)]
    factors = []
    for i, cost in enumerate(c):
        ki = 1
        for s, q in enumerate(trace):
            if q.denied >> i & 1:
                continue
            fee, count, r, mass = 0, 0, s, 0
            for t in range(s, min(q.end[i], len(trace))):
                x = trace[t]
                if t > s and (x.cut | x.denied) >> i & 1:
                    break
                if t == r:
                    r = x.end[i]
                    count += 1
                r = min(r, x.end[i])
                fee += x.rent[i] if t > s else 0
                mass += load[i][t]
                assert mass <= Fraction(count*cost, caps[i] if caps else 1) + fee
                ki = max(ki, count)
        if caps:
            assert ki <= caps[i]
        factors.append(1 if caps else ki)
        k = max(k, ki)
    # Local scaling: a row pays the largest factor of its incident items.
    lower = sum((Fraction(y, max(factors[i] if i < n else 1 for i in bits(b)))
                 for _, b, y in rows), Fraction())
    assert lower <= opt
    charge = sum(y * sum((1+caps[i] if caps else 2) if i < n else 1 for i in bits(b)) for _, b, y in rows)
    if caps:
        assert metrics['total'] <= charge <= (max(caps)+1)*metrics['width']*opt
        if not any(any(x.rent) for x in trace):
            assert metrics['total'] <= sum(y*sum(caps[i] if i < n else 1 for i in bits(b)) for _, b, y in rows)
        return k, str(lower)
    assert metrics['total'] <= charge <= 2*metrics['width']*k*opt
    if not any(any(x.rent) for x in trace):
        assert metrics['total'] <= metrics['width']*k*opt
    return k, str(lower)
