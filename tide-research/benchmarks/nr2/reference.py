"""NR2 finite references. Masks encode proofs, integer ticks, exclusive deadlines."""
from dataclasses import dataclass
from functools import lru_cache
from fractions import Fraction
from itertools import product, permutations


def bits(mask):
    while mask:
        b = mask & -mask
        yield b.bit_length()-1
        mask -= b


def value(mask, costs):
    return sum(costs[i] for i in bits(mask))


def cover(rows, costs):
    return min((value(s, costs), s) for s in range(1 << len(costs))
               if all(s & r for r in rows))


def certificates(proofs, costs):
    return sorted((value(s, costs), s) for s in range(1 << len(costs))
                  if any(s & p == p for p in proofs))


def decision(worlds, costs):
    """(bit vector, positive integer mass, tuple of valid explicit proof masks).
    A terminal proof must be physically tested and valid in ALL surviving worlds."""
    n = len(costs)

    def done(ids, tested):
        return any(p & tested == p and all(p in worlds[j][2] for j in ids)
                   for p in worlds[ids[0]][2])

    @lru_cache(None)
    def best(ids, tested):
        if done(ids, tested):
            return Fraction(0), None
        mass = sum(worlds[j][1] for j in ids)
        choices = []
        for i in bits(((1 << n)-1) ^ tested):
            val = Fraction(costs[i])
            for k in (0, 1):
                branch = tuple(j for j in ids if worlds[j][0] >> i & 1 == k)
                if branch:
                    val += Fraction(sum(worlds[j][1] for j in branch), mass) * best(
                        branch, tested | 1 << i)[0]
            choices.append((val, i))
        return min(choices)

    root = tuple(range(len(worlds)))

    def fixed(order):
        total = 0
        for x, w, _ in worlds:
            ids, m = root, 0
            for i in order:
                if done(ids, m):
                    break
                total += w * costs[i]
                m |= 1 << i
                ids = tuple(j for j in ids if (worlds[j][0] ^ x) & m == 0)
            assert done(ids, m)
        return Fraction(total, sum(w for _, w, _ in worlds))

    return best(root, 0), min((fixed(p), p) for p in permutations(range(n))), fixed(tuple(
        sorted(range(n), key=lambda i: costs[i])))


@dataclass(frozen=True)
class Tick:
    proofs: tuple  # empty family = mandatory abstention, (0,) = free proof
    end: tuple
    rent: tuple
    check: tuple
    cut: int = 0
    denied: int = 0


def live(state, t, q):
    return tuple(d if d > t and not (q.cut | q.denied) >> i & 1 else 0
                 for i, d in enumerate(state))


def transitions(c, t, q, state):
    """Independent options: drop, continue, acquire (including early replacement)."""
    choices = []
    for i, d in enumerate(live(state, t, q)):
        opts = [(0, 0)]
        if d:
            opts.append((d, q.rent[i]))
        if not q.denied >> i & 1:
            opts.append((q.end[i], c[i]))
        choices.append(opts)
    for action in product(*choices):
        nxt, fees = zip(*action)
        mask = sum(1 << i for i, d in enumerate(nxt) if d)
        tests = [value(p, q.check) for p in q.proofs or (0,) if mask & p == p]
        if tests:
            yield nxt, sum(fees)+min(tests)


def optimum(c, levels):
    """Independent request draws from each level, observed before acting."""
    @lru_cache(None)
    def rec(t, state):
        if t == len(levels):
            return Fraction()
        return sum(w * min(cost + rec(t+1, nxt) for nxt, cost in transitions(c, t, q, state))
                   for w, q in levels[t]) / sum(w for w, _ in levels[t])
    return rec(0, (0,)*len(c))


def offline(c, trace):
    return int(optimum(c, [[(1, q)] for q in trace]))


def brute(c, trace):
    """No Bellman recursion. Enumerate whole buy masks and proof choices.
    Bridge only gaps ending in use. No need to retain after final use."""
    best = float('inf')
    for buys in product(range(1 << len(c)), repeat=len(trace)):
        if any(b & q.denied for b, q in zip(buys, trace)):
            continue
        base = sum(value(b, c) for b in buys)
        for proofs in product(*(q.proofs or (0,) for q in trace)):
            cost = base
            edges = set()
            for t, p in enumerate(proofs):
                cost += value(p, trace[t].check)
                for i in bits(p):
                    s = next((j for j in range(t, -1, -1) if buys[j] >> i & 1), -1)
                    if s < 0 or trace[s].end[i] <= t or any(
                            (q.cut | q.denied) >> i & 1 for q in trace[s+1:t+1]):
                        cost = float('inf')
                        break
                    edges.update((j, i) for j in range(s+1, t+1))
            best = min(best, cost + sum(trace[j].rent[i] for j, i in edges))
    return best
