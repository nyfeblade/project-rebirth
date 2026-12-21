"""Deterministic product contracts. Reference code never consumes model data."""

import random

from . import loom

# A domain defines a stream of event triples and a scalar measurement after each.
DOMAINS = [
    (
        "Ferry",
        "Boat capacity 12. Maintain a FIFO line of groups. Op 0 appends group x+1. Op 1 removes the oldest group of size x+1 if present. Op 2 sends one boat, boarding whole groups in order until the next won't fit. Measure people still waiting.",
    ),
    (
        "Reservoir",
        "Five tanks initially hold 9 each, capacity 20. Op 0 adds y to tank x, discarding overflow. Op 1 drains up to y. Op 2 transfers as much as possible from x to tank y%5 respecting capacity (same tank does nothing). Measure sum of squares of tank levels.",
    ),
    (
        "Gallery",
        "Start with an empty 5 by 5 canvas. Op 0 paints cell (x,y%5) with color 1+y//5. Op 1 cyclically shifts row x right by y. Op 2 cyclically shifts column x down by y. Measure number of horizontally or vertically adjacent pairs of different colors including empty, no wrap.",
    ),
    (
        "Transit",
        "Five stops, no initial links. Op 0 adds undirected link x to y%5, op 1 deletes it if present, self links ignored. Op 2 sets origin to x (initial 0). Measure number of stops reachable from origin including itself.",
    ),
    (
        "Inn",
        "Five rooms initially free. Op 0 books room x for y+1 nights only if free. Op 1 cancels room x. Op 2 advances time by 1+y%3 nights. Measure sum of remaining nights.",
    ),
    (
        "Orchard",
        "Five trees start at height 1. Op 0 adds y to x. Op 1 cuts x to at most y. Op 2 raises every tree shorter than tree x by 1. Measure tallest minus shortest.",
    ),
    (
        "Courier",
        "Courier starts at (0,0), no parcels. Op 0 puts one parcel at (x,y%5), duplicates allowed. Op 1 moves courier to (x,y%5) and picks up every parcel there. Op 2 removes all parcels with first coordinate x. Measure sum of Manhattan distances to outstanding parcels.",
    ),
    (
        "Radio",
        "Empty playlist of unique track ids 0..9. Op 0 moves or appends track y to front. Op 1 removes track y. Op 2 rotates list left x steps cyclically, empty unchanged. Measure sum of (position+1)*(track+1) with zero-based positions.",
    ),
    (
        "Exchange",
        "One stock. Op 0 places a bid at y, op 1 places an ask at y. If highest bid >= lowest ask discard one of each immediately. Op 2 cancels all orders at y. Duplicates allowed. Measure sum of prices of remaining orders.",
    ),
    (
        "Race",
        "Five runners begin tied at distance 0. Op 0 advances x by y. Op 1 penalizes x by y, floor at zero. Op 2 advances all currently last runners by y simultaneously. Measure zero-based id of leader, ties lowest id.",
    ),
    (
        "Greenhouse",
        "Five beds have moisture 5. Op 0 sets bed x to y. Op 1 evaporates 1 from all beds, floor zero. Op 2 replaces all levels simultaneously by floor average of self and two cyclic neighbors. Measure sum of absolute differences around the ring.",
    ),
    (
        "Baggage",
        "Five empty stacks. Op 0 pushes bag of weight y+1 on x. Op 1 removes top bag from x if any. Op 2 moves top of x to stack y%5 if any. Measure total weight of exposed top bags.",
    ),
    (
        "Cinema",
        "Five rows of ten vacant seats. Op 0 reserves first contiguous free block of 1+y%4 seats in row x from left if possible. Op 1 frees seat y in row x. Op 2 clears row x. Measure longest free contiguous block within any one row.",
    ),
    (
        "Beacon",
        "Ten lamps initially off in a ring. Op 0 flips lamps x through y inclusive clockwise, wrapping if x>y. Op 1 sets lamp y off. Op 2 turns lamp y on. Measure count of lit lamps whose clockwise neighbor is off.",
    ),
    (
        "Mill",
        "Five machines start with no queued minutes. Op 0 assigns y+1 minutes to least loaded machine, ties lowest id. Op 1 adds y minutes to x. Op 2 lets all machines work y minutes in parallel, floor zero. Measure highest workload.",
    ),
    (
        "Ladder",
        "Players 0..4 initially ordered by id. Op 0 moves player x up y places, stopping at first. Op 1 moves x down y places, stopping at last. Others keep relative order. Op 2 swaps players x and y%5. Measure sum of absolute displacements from original positions.",
    ),
    (
        "Harbor",
        "Five empty docks, each holds at most one ship. Op 0 places ship y+1 in first empty dock starting at x cyclically, ignoring if full. Op 1 empties dock x. Op 2 removes every ship numbered y+1. Measure sum of (dock index+1)*ship number, empty contributes 0.",
    ),
    (
        "Aquarium",
        "Five tanks each start with 2 fish. Op 0 adds y fish to x. Op 1 removes up to y from x. Op 2 moves floor half of each tank to the next cyclic tank simultaneously. Measure largest tank population.",
    ),
    (
        "Ballot",
        "Five candidates initially eligible, zero votes. Op 0 adds y+1 votes to x if eligible. Op 1 disqualifies x, losing all votes. Op 2 restores eligibility of x without changing votes. Measure the top vote total minus the second highest with ties counted separately and missing totals zero.",
    ),
    (
        "Trail",
        "Five by five grid, initially clear. Op 0 blocks (x,y%5). Op 1 clears (x,y%5). Op 2 clears row x. Measure number of paths from (0,0) to (4,4) moving only right and down through clear cells including endpoints.",
    ),
]
PRODUCTS = [
    ("Monitor", "Emit the measurement after every event."),
    (
        "Impact",
        "For each event in order emit the final measurement if just that event had been omitted from the original sequence. Each omission is independent. With no events use the initial measurement.",
    ),
    (
        "Alert",
        "Emit flattened triples (start,end,peak) for maximal consecutive runs of measurements strictly above the floor average of all measurements. Indices zero-based inclusive, chronological. Emit nothing if none.",
    ),
    (
        "Forecast",
        "For each prefix ending after an event, independently append one extra event (op,x,y) with that event's x,y. Emit the three resulting measurements for op 0,1,2 in that order for each prefix.",
    ),
    (
        "Rewind",
        "For each length k from 1 to event count, emit final measurement after replaying only the last k events in original order from initial state.",
    ),
    (
        "Audit",
        "Rank event indices by absolute difference between original final measurement and final measurement after omitting that event. Emit flattened pairs (index, signed original minus omitted) in descending difference magnitude, ties lower zero-based index first. With no events use the initial measurement.",
    ),
    (
        "Stability",
        "For each consecutive pair of events swap just those two in the original stream. Emit first zero-based measurement index where that run differs from original, or -1 if identical, in increasing pair order.",
    ),
    (
        "Shift",
        "For each cyclic left rotation of the event list by k=0..count-1, emit the sum of measurements of that run, then its final measurement. Each run starts fresh.",
    ),
    (
        "Recovery",
        "After each event independently repeat that same event until a measurement repeats within this experiment, including the actual post-event value as the first seen. Emit number of extra events needed or -1 if no repeat in four extra events.",
    ),
    (
        "Breakdown",
        "For each op 0,1,2 in order, omit every event of that op. Emit count of remaining events, sum of their measurements, peak of those measurements (0 if none), and final measurement (0 if none). Start fresh each time.",
    ),
]


def contract(j):
    d, p = j % 20, j // 20
    return DOMAINS[d][0] + " / " + PRODUCTS[p][0], (
        "Input inp is 1.."
        + str(16 if p in (0, 2) else 7 if d in (2, 12, 19) else 9)
        + " consecutive event triples (op,x,y), flat integers without length. op=0..2, x=0..4, y=0..9. Indices start at 0. Unspecified fields have no effect. "
        + DOMAINS[d][1]
        + " "
        + PRODUCTS[p][1]
    )


def trace(d, events):
    a = [0] * 5
    b = []
    c = []
    g = [[0] * 10 for _ in range(5)]
    u = v = 0
    ans = []
    if d in (1, 5, 10, 15, 17):
        a = list(range(5)) if d == 15 else [{1: 9, 5: 1, 10: 5, 17: 2}[d]] * 5
    for op, x, y in events:
        z = y % 5
        k = x + 1
        if d == 0:
            if op == 0:
                b.append(k)
            if op == 1 and k in b:
                b.remove(k)
            if op == 2:
                free = 12
                while b and b[0] <= free:
                    free -= b.pop(0)
            m = sum(b)
        elif d == 1:
            if op == 0:
                a[x] = min(20, a[x] + y)
            if op == 1:
                a[x] = max(0, a[x] - y)
            if op == 2:
                t = min(a[x], 20 - a[z])
                a[x] -= t
                a[z] += t
            m = sum(h * h for h in a)
        elif d == 2:
            if op == 0:
                g[x][z] = 1 + y // 5
            if op == 1:
                g[x] = [g[x][(i - y) % 5] for i in range(5)]
            if op == 2:
                h = [g[(i - y) % 5][x] for i in range(5)]
                for i in range(5):
                    g[i][x] = h[i]
            m = sum(
                int(g[i][j] != g[i + di][j + dj])
                for di, dj in [(0, 1), (1, 0)]
                for i in range(5 - di)
                for j in range(5 - dj)
            )
        elif d == 3:
            if op == 2:
                u = x
            elif x != z:
                g[x][z] = g[z][x] = int(op == 0)
            reach = {u}
            for _ in range(4):
                reach.update(j for i in list(reach) for j in range(5) if g[i][j])
            m = len(reach)
        elif d == 4:
            if op == 0 and not a[x]:
                a[x] = y + 1
            if op == 1:
                a[x] = 0
            if op == 2:
                a = [max(0, h - 1 - y % 3) for h in a]
            m = sum(a)
        elif d == 5:
            if op == 0:
                a[x] += y
            if op == 1:
                a[x] = min(a[x], y)
            if op == 2:
                a = [h + int(h < a[x]) for h in a]
            m = max(a) - min(a)
        elif d == 6:
            if op == 0:
                b.append((x, z))
            if op == 1:
                u, v = x, z
                b = [h for h in b if h != (u, v)]
            if op == 2:
                b = [h for h in b if h[0] != x]
            m = sum(abs(i - u) + abs(j - v) for i, j in b)
        elif d == 7:
            if op < 2 and y in b:
                b.remove(y)
            if op == 0:
                b.insert(0, y)
            if op == 2 and b:
                b = b[x % len(b) :] + b[: x % len(b)]
            m = sum((i + 1) * (h + 1) for i, h in enumerate(b))
        elif d == 8:
            if op == 0:
                b.append(y)
            if op == 1:
                c.append(y)
            if op == 2:
                b = [h for h in b if h != y]
                c = [h for h in c if h != y]
            if b and c and max(b) >= min(c):
                b.remove(max(b))
                c.remove(min(c))
            m = sum(b + c)
        elif d == 9:
            if op == 0:
                a[x] += y
            if op == 1:
                a[x] = max(0, a[x] - y)
            if op == 2:
                a = [h + y * int(h == min(a)) for h in a]
            m = a.index(max(a))
        elif d == 10:
            if op == 0:
                a[x] = y
            if op == 1:
                a = [max(0, h - 1) for h in a]
            if op == 2:
                a = [(a[i - 1] + a[i] + a[(i + 1) % 5]) // 3 for i in range(5)]
            m = sum(abs(h - a[i - 1]) for i, h in enumerate(a))
        elif d == 11:
            if not b:
                b = [[] for _ in range(5)]
            if op == 0:
                b[x].append(y + 1)
            elif b[x]:
                h = b[x].pop()
                if op == 2:
                    b[z].append(h)
            m = sum(h[-1] for h in b if h)
        elif d == 12:
            if op == 0:
                l = 1 + y % 4
                for i in range(11 - l):
                    if not any(g[x][i : i + l]):
                        g[x][i : i + l] = [1] * l
                        break
            if op == 1:
                g[x][y] = 0
            if op == 2:
                g[x] = [0] * 10
            m = max(len(t) for row in g for t in "".join(map(str, row)).split("1"))
        elif d == 13:
            if op == 0:
                for i in range((y - x) % 10 + 1):
                    g[0][(x + i) % 10] ^= 1
            else:
                g[0][y] = op - 1
            m = sum(int(g[0][i - 1] > g[0][i]) for i in range(10))
        elif d == 14:
            if op == 0:
                a[a.index(min(a))] += y + 1
            if op == 1:
                a[x] += y
            if op == 2:
                a = [max(0, h - y) for h in a]
            m = max(a)
        elif d == 15:
            i = a.index(x)
            j = a.index(z)
            if op == 2:
                a[i], a[j] = a[j], a[i]
            else:
                a.insert(max(0, i - y) if op == 0 else i + y, a.pop(i))
            m = sum(abs(i - h) for i, h in enumerate(a))
        elif d == 16:
            if op == 0:
                for i in range(x, x + 5):
                    if not a[i % 5]:
                        a[i % 5] = y + 1
                        break
            if op == 1:
                a[x] = 0
            if op == 2:
                a = [h if h != y + 1 else 0 for h in a]
            m = sum((i + 1) * h for i, h in enumerate(a))
        elif d == 17:
            if op == 0:
                a[x] += y
            if op == 1:
                a[x] = max(0, a[x] - y)
            if op == 2:
                a = [h - h // 2 + a[i - 1] // 2 for i, h in enumerate(a)]
            m = max(a)
        elif d == 18:
            if op == 0 and a[x] >= 0:
                a[x] += y + 1
            if op == 1:
                a[x] = -1
            if op == 2:
                a[x] = max(0, a[x])
            h = sorted(a + [0, 0])
            m = h[-1] - h[-2]
        else:
            if op == 2:
                g[x] = [0] * 5
            else:
                g[x][z] = int(op == 0)
            h = [1, 0, 0, 0, 0]
            for row in g:
                for i in range(5):
                    h[i] = 0 if row[i] else h[i] + (h[i - 1] if i else 0)
            m = h[-1]
        ans.append(m)
    return ans


def answer(j, e):
    d, p = j % 20, j // 20

    def run(events):
        return trace(d, events)

    a = run(e)
    n = len(e)
    out = []
    if p == 0:
        return a
    if p in (1, 5):
        vals = [run(e[:i] + e[i + 1 :])[-1] if n > 1 else initial(d) for i in range(n)]
        if p == 1:
            return vals
        for i in sorted(range(n), key=lambda i: -abs(a[-1] - vals[i])):
            out.extend([i, a[-1] - vals[i]])
    if p == 2:
        mean = sum(a) // n
        i = 0
        while i < n:
            if a[i] <= mean:
                i += 1
                continue
            start = i
            while i < n and a[i] > mean:
                i += 1
            out.extend([start, i - 1, max(a[start:i])])
    if p == 3:
        for i, (_, x, y) in enumerate(e):
            for op in range(3):
                out.append(run(e[: i + 1] + [(op, x, y)])[-1])
    if p == 4:
        return [run(e[-k:])[-1] for k in range(1, n + 1)]
    if p == 6:
        for i in range(n - 1):
            alt = run(e[:i] + [e[i + 1], e[i]] + e[i + 2 :])
            out.append(next((k for k in range(n) if a[k] != alt[k]), -1))
    if p == 7:
        for i in range(n):
            alt = run(e[i:] + e[:i])
            out.extend([sum(alt), alt[-1]])
    if p == 8:
        for i, t in enumerate(e):
            h = run(e[: i + 1] + [t] * 4)[i:]
            out.append(next((k for k in range(1, 5) if h[k] in h[:k]), -1))
    if p == 9:
        for op in range(3):
            h = run([t for t in e if t[0] != op])
            out.extend([len(h), sum(h), max(h), h[-1]] if h else [0] * 4)
    return out


def initial(d):
    return {1: 405, 3: 1, 12: 10, 17: 2, 19: 70}.get(d, 0)


def cases(j, seed):
    rng = random.Random(f"continuum/{j}/{seed}")
    n = 16 if j // 20 in (0, 2) else 7 if j % 20 in (2, 12, 19) else 9
    for length in [1, 2, 4, n, n, n, 5, n]:
        e = [
            (rng.randrange(3), rng.randrange(5), rng.randrange(10))
            for _ in range(length)
        ]
        if length == 4:
            e = [(0, 0, 9), (0, 0, 9), (2, 4, 0), (1, 0, 9)]
        yield [x for t in e for x in t], answer(j, e)


def grade(j, mem, archive, seeds):
    count = 0
    for seed in seeds:
        for data, expected in cases(j, seed):
            r = loom.execute("call(0)", data, mem, archive=archive)
            if not r["ok"] or r["output"] != expected:
                return (
                    count,
                    f"inp={data} expected {expected}, received {r['output'][:50]} {r['error']}",
                )
            count += 1
    return count, ""
