"""External MCP clients control just an ephemeral world."""

import json
import sys

from .bare_reference import EXPRESSION
from .mcp import Server
from .schedule import open_goal, REFERENCE
from .world import World, submit


class External:
    def __init__(self, inputs):
        self.task = open_goal("Execute", inputs)["steps"][0]
        self.state = World()
        self.index = 0

    def step(self, program):
        self.index += 1
        self.state, result = submit(
            self.state, self.task, json.dumps(dict(program=program)), str(self.index)
        )
        return observation(self.state, result)


def observation(state, result):
    return dict(
        ok=result["committed"],
        output=result["output"],
        error=result["error"],
        value=result["value"],
        fuel=result["fuel"],
        memory=state.view(),
    )


def run(inputs, limit, *, bare=False):
    world = External(inputs)
    reference = (
        "The program is " + EXPRESSION
        if bare
        else REFERENCE[REFERENCE.index("(out n)") :]
    )
    instructions = (
        f"Use step with a single expression as program. Input {inputs}. Up to {limit} steps. "
        + reference
    )
    Server(world.step, limit, instructions).serve(sys.stdin.buffer, sys.stdout.buffer)
