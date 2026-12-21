"""Bounded public diagnostics independent of objective and grader."""

from .actions import parse_program
from .isolation import Refused, require
from .machine import syntax_detail

NOTES = {
    "expected exactly one expression": "Group operations into one (do expr expr ...) expression.",
    "unknown or missing operator": "Use only the listed primitives. Express other operations with those primitives.",
    "expected integer, register or expression": "Only integer literals and x0 through x255 may appear as bare values.",
    "input index out of range": "Input indexes start at zero and must be less than (size).",
    "empty stored code": "Check that persistent bytes at this address hold a zero-terminated expression.",
    "expression ended early": "Check closing parentheses and complete each expression.",
    "public output mismatch": "Check each emitted value and its position. Returning a value does not append it.",
}


def feedback(response, receipt):
    require(
        receipt.get("locked") is False and receipt.get("error") != "held-out failure",
        "cannot retry a locked response",
    )
    error = receipt["error"]
    problem = ["Error: " + error]
    try:
        program = parse_program(response["raw"])
    except Refused:
        if response.get("output") == 512:
            problem.append(
                "Response reached the 512-token limit. Use a shorter expression."
            )
        problem.append("Send just one complete JSON object with a program string.")
        program = response["raw"]
    else:
        detail = syntax_detail(program)
        if detail:
            problem.append(detail)
        if error in NOTES:
            problem.append(NOTES[error])
    problem += [
        "Emitted: " + str(receipt["output"])[:200],
        "Submitted: " + ascii(program[:500])[:500],
    ]
    return "\n".join(problem)[:900]
