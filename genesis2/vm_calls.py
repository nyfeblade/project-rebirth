"""Public VM frame counts. Independent of correctness and retained effects."""


def observe(calls=()):
    return dict(
        vm_attempted=len(calls),
        vm_returned=sum(call["ok"] for call in calls),
        vm_faulted=sum(not call["ok"] for call in calls),
        vm_unresolved=sum(call["origin"] == "invalid" for call in calls),
        vm_inherited_faults=sum(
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
    if counts["vm_attempted"]:
        print(
            f"          {counts['vm_attempted']} VM calls · {counts['vm_returned']} returned · {counts['vm_faulted']} faulted ({counts['vm_unresolved']} unresolved, {counts['vm_inherited_faults']} on inherited source)"
        )
