"""Public VM frame counts. Independent of correctness and retained effects."""


def observe(calls=()):
    return dict(
        attempted=len(calls),
        returned=sum(call["ok"] for call in calls),
        faulted=sum(not call["ok"] for call in calls),
        unresolved=sum(call["origin"] == "invalid" for call in calls),
        inherited_faults=sum(
            not call["ok"]
            and call["origin"] == "inherited"
            and not call["terminator_written"]
            for call in calls
        ),
    )


def combine(groups):
    result = observe()
    for group in groups:
        for name in result:
            result[name] += group[name]
    return result


def display(counts):
    if counts["attempted"]:
        print(
            f"          {counts['attempted']} VM calls · {counts['returned']} returned · {counts['faulted']} faulted ({counts['unresolved']} unresolved, {counts['inherited_faults']} on inherited source)"
        )
