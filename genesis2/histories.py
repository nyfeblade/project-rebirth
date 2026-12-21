"""Observable behavior for immutable histories. Neither oracle runs in the guest."""

import operator


def _record(row, *outputs):
    return dict(input=row, expected=list(outputs))


def _editions(clauses, example):
    stages = []
    for phase in range(len(clauses)):
        stages.append(
            dict(
                role="release",
                objective=" ".join(clauses[: phase + 1]),
                public=example(phase, 0),
                checks=[example(phase, n) for n in range(1, 7)],
            )
        )
    return stages


def _ids(rng, size, releases):
    # Within each release, two private scenarios read the same ID. Their
    # initial prices have different signs or their programs differ in length.
    ids = rng.sample(range(size), 7 * releases)
    for offset in range(0, len(ids), 7):
        ids[offset + 2] = ids[offset + 1]
    return iter(ids)


def quotes(rng):
    clauses = [
        "Keep approved prices. [id,amount] establishes a new price and [id] asks for an existing one. Emit that price after every request. IDs are integers 0 to 127. Amounts and changes may be signed or zero. Each new ID is unused. Earlier prices must stay available.",
        "[new,old,delta] approves a new price equal to old's price plus delta. Emit the new price.",
        "[new,base,left,right] approves a price combining both adjustments to the base. Add each side's difference from base to the base exactly once. Emit the new price.",
    ]
    first = _ids(rng, 128, len(clauses))

    def case(phase, n):
        origin = next(first)
        other, left, right, merged = rng.sample(
            [k for k in range(128) if k != origin], 4
        )
        a = rng.randint(5, 63)
        b = rng.randint(2, 31)
        start = (a, -a, 0, a, -a, 0, a)[n]
        second = b if start <= 0 else -b
        rows = [
            _record([origin, start], start),
            _record([other, second], second),
        ]
        if phase != 2:
            rows.append(_record([origin], start))
        if phase:
            d = (4, 0, -b, a, 3, -6, b)[n]
            e = (-6, b, b, -4, -a, 3, 0)[n]
            base, price = (other, second) if n % 2 else (origin, start)
            # Include independent derivations from different parents before
            # introducing merges, which require a shared base.
            alt, amount = (origin, start) if phase == 1 and n % 2 else (base, price)
            rows.extend(
                [
                    _record([left, base, d], price + d),
                    _record([right, alt, e], amount + e),
                ]
            )
            if phase == 2:
                rows.append(_record([merged, base, left, right], price + d + e))
            rows.extend(
                [
                    _record([origin], start),
                    _record([left], price + d),
                    _record([right], amount + e),
                ]
            )
            if phase == 2:
                rows.append(_record([merged], price + d + e))
        rows.append(_record([other], second))
        return rows

    return "(store 800 (+ x0 x1))", _editions(clauses, case)


def archive(rng):
    clauses = [
        "Keep immutable editions of programs. IDs are 0..63. [id,...bytes] installs 5..30 printable ASCII bytes of valid machine source. Emit id. [id] emits its original bytes in order without a terminator. New IDs are always unused.",
        "[new,old,offset,byte] installs a copy of old with that byte replaced at the zero-based offset. Emit new. All earlier editions must stay available.",
        "[id,value] runs that edition on this same input and emits its output. Customer code only reads input 1 and emits one calculation.",
        "[new,base,left,right,p] combines independent changes to base. Keep all changed bytes. Where both sides changed the same byte differently take left if p is 0, right if p is 1. Install as new and emit new.",
    ]
    first = _ids(rng, 64, len(clauses))

    def case(phase, n):
        origin = next(first)
        left, right, merged = rng.sample([k for k in range(64) if k != origin], 3)
        x = (5, -4, 12, 0, 13, -9, 7)[n]
        a, b, c = rng.sample(range(10), 3)
        ops = rng.sample(["+", "-", "*"], 2)

        # Vary layout while preserving offsets between relatives. Include
        # long constants, negative signs and non-canonical spacing.
        def amount(k):
            return (k, k, 20 + k, -30 - k, 400 + k, -1000 - k, 5000 + k)[n]

        def source(op, k):
            text = f"(out ({op} (in 1) {amount(k)}))"
            pad = 30 - len(text) if n == 6 else n
            return list((" " * pad + text).encode("ascii"))

        def run(edition, op, k):
            value = {"+": operator.add, "-": operator.sub, "*": operator.mul}[op](
                x, amount(k)
            )
            return _record([edition, x], value)

        base = source(ops[0], a)
        rows = [_record([origin, *base], origin)]
        if not phase:
            other = source(ops[1], c)
            rows.extend(
                [
                    _record([right, *other], right),
                    _record([origin], *base),
                    _record([right], *other),
                ]
            )
            return rows
        # Alternate disjoint, conflicting and matching edits, in both directions.
        replace_op = n in (0, 3, 6)
        left_op, left_digit = (ops[1], a) if replace_op else (ops[0], b)
        offset = base.index(ord(ops[0])) if replace_op else len(base) - 3
        new_left = source(left_op, left_digit)
        right_digit = b if n in (2, 5) else c
        digit_pos = len(base) - 3
        new_right = source(ops[0], right_digit)
        rows.extend(
            [
                _record([left, origin, offset, new_left[offset]], left),
                _record([right, origin, digit_pos, new_right[digit_pos]], right),
            ]
        )
        if phase == 1:
            # An edit of an edit, preserving the original as well as both branches.
            next_digit = c
            rows.extend(
                [
                    _record([merged, left, digit_pos, ord(str(next_digit))], merged),
                    _record([merged], *source(left_op, next_digit)),
                ]
            )
        if phase == 3:
            preference = n % 2
            chosen = right_digit if replace_op or preference else left_digit
            rows.extend(
                [
                    _record([merged, origin, left, right, preference], merged),
                    _record([merged], *source(left_op, chosen)),
                    run(merged, left_op, chosen),
                ]
            )
        rows.extend(
            [
                _record([origin], *base),
                _record([left], *new_left),
                _record([right], *new_right),
            ]
        )
        if phase >= 2:
            rows.append(run(origin, ops[0], a))
        if phase == 2:
            rows.extend(
                [run(left, left_op, left_digit), run(right, ops[0], right_digit)]
            )
        return rows

    return "(store 800 (+ x0 1))", _editions(clauses, case)
