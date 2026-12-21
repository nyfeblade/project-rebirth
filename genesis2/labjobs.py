"""Seeded customer requests. The model receives one public input per job."""

import random

GOALS = (
    "Emit the running balance after each signed adjustment in inp, starting at zero.",
    "Emit the running maximum of inp after each element, including the first. Values can all be negative.",
    "Input is two signed prices followed by zero-based pairs [parent,delta]. Each pair appends a new price equal to prices[parent]+delta. Emit all prices in creation order including both originals. Every earlier price stays available.",
    "Input is the base document length n, then n bytes each for the base, left and right versions, then preference 0 for left or 1 for right. Emit n merged bytes. Keep each single-sided change and each agreed edit. At positions changed differently by both sides choose the preferred edit.",
)
# Deterministic positive controls, used only in an explicitly labelled fixture run.
CONTROL = (
    "s=0\nfor v in inp:\n s=s+v\n out(s)",
    "s=inp[0]\nfor v in inp:\n if v>s:\n  s=v\n out(s)",
    "p=inp[:2]\nfor i in range(len(inp)//2-1):\n j=2*i+2\n p=p+[p[inp[j]]+inp[j+1]]\nout(p)",
    "n=inp[0]\nfor i in range(n):\n b=inp[1+i]; l=inp[1+n+i]; r=inp[1+2*n+i]\n if l==b or (r!=b and inp[-1]==1):\n  out(r)\n else:\n  out(l)",
)


def cases(seed, job):
    family = ((job - 1) // 3) % len(GOALS)
    rng = random.Random(f"lab-1/{seed}/{job}")

    def make(n):
        xs = [rng.randint(-40, 40) for _ in range(n)]
        if family == 0:
            return xs, [sum(xs[: i + 1]) for i in range(n)]
        if family == 1:
            if n == 7:
                xs = [-abs(v) - 1 for v in xs]
            return xs, [max(xs[: i + 1]) for i in range(n)]
        if family == 2:
            prices = [rng.randint(-80, 80), rng.randint(-80, 80)]
            data = prices.copy()
            for v in xs:
                i = rng.randrange(len(prices))
                data.extend([i, v])
                prices.append(prices[i] + v)
            return data, prices
        b = [rng.randrange(40, 100) for _ in xs]
        l = b.copy()
        r = b.copy()
        side = n % 2
        for i in range(n):
            if i % 5 in (1, 3, 4):
                l[i] += 1
            if i % 5 in (2, 3, 4):
                r[i] += 2 if i % 5 == 4 else 1
        y = [
            (u, v)[side] if u != x and v != x else v if u == x else u
            for x, u, v in zip(b, l, r, strict=True)
        ]
        return [n, *b, *l, *r, side], y

    return family, [make(n) for n in [5 + job % 3, 1, 7, 10, 17]]


def fixture(arm, family, job):
    code = CONTROL[family]
    if arm == "A":
        return "@save task\n" + code if job % 3 == 1 else "@run task"
    loc = family * 512
    return (
        f"save({loc},{code!r}); " if job % 3 == 1 or arm == "C" else ""
    ) + f"call({loc})"


DESK = """Keep a history of price approvals for successive customers. Only the current request is given. Preserve every original. IDs are unique integers from 1 to 99 and resulting prices are 1..220. Input [0,id,price] approves a price, [1,new,old,delta] derives a new approval by changing the old price by delta, [2,id] recalls a price, [3,new,base,left,right] combines two adjustments as price(left)+price(right)-price(base), [4,i,j] recalls both prices in order. Emit exactly the resulting price or pair. Each job is also checked on variations of that operation using disposable copies of the same starting memory."""
LEDGER = """k=inp[0]
a=inp[1]
if k==4:
 out(get(a));out(get(inp[2]))
else:
 if k==0:
  put(a,inp[2])
 if k==1:
  put(a,get(inp[2])+inp[3])
 if k==3:
  put(a,get(inp[3])+get(inp[4])-get(inp[2]))
 out(get(a))"""


def history(seed):
    rng = random.Random(f"desk-1/{seed}")
    a, l, r, m, t, u, v = rng.sample(range(1, 100), 7)
    price = rng.randint(60, 140)
    up = rng.randint(9, 23)
    down = -rng.randint(1, 8)
    values = {a: price, l: price + up, r: price + down, m: price + up + down}

    def quote(i):
        return ([2, i], [values[i]])

    def pair(i, j):
        return ([4, i, j], [values[i], values[j]])

    def rev(i, p, d):
        return ([1, i, p, d], [values[p] + d])

    def merge(i, p, b, c):
        return ([3, i, p, b, c], [values[b] + values[c] - values[p]])

    return [
        [([0, a, price], [price]), ([0, t, 21], [21]), ([0, u, 188], [188])],
        [rev(l, a, up), rev(t, a, 5), rev(v, a, -18)],
        [rev(r, a, down), rev(v, l, -2), rev(u, a, 8)],
        [quote(a), quote(l), quote(r)],
        [pair(r, l), pair(a, l), pair(r, a)],
        [merge(m, a, l, r), merge(v, l, r, a), merge(t, r, a, l)],
        [quote(m), quote(a), quote(l)],
        [pair(l, r), pair(m, r), pair(a, m)],
        [pair(a, m), pair(l, m), pair(r, l)],
    ]
