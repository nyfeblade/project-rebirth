"""Pure, deterministic Genesis integer machine. No guest code runs on the host VM.

execute() takes a single expression, optional integer input and optional dense
initial memory. It returns a JSON-compatible transaction receipt. See
docs/v2/machine.md for grammar, cost, rollback and provenance semantics.
"""

import hashlib
import re
from dataclasses import dataclass
from typing import Any

CELLS = 4096
FUEL = 20_000
VECTOR = 256
SOURCE = 4096
NODES = 1024
DEPTH = 40
CALL_DEPTH = 24
REGISTERS = 256
CALL_COST = 40
_SIGN = 1 << 31
_ARITY = {
    "set": 2,
    "if": 3,
    "while": 2,
    "+": 2,
    "-": 2,
    "*": 2,
    "/": 2,
    "%": 2,
    "=": 2,
    "<": 2,
    ">": 2,
    "get": 1,
    "put": 2,
    "in": 1,
    "size": 0,
    "out": 1,
    "store": 2,
    "call": 1,
}


class _Fault(Exception):
    """Only interpreter-owned, printable diagnostics reach callers."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise _Fault(message)


def _word(n: int) -> int:
    return (n + _SIGN) % (2 * _SIGN) - _SIGN


def _vector(values: object, maximum: int) -> bool:
    return (
        (type(values) is tuple or type(values) is list)
        and len(values) <= maximum
        and all(type(n) is int and -_SIGN <= n < _SIGN for n in values)
    )


@dataclass(frozen=True, slots=True)
class _Expr:
    op: str
    args: tuple["_Expr", ...] = ()
    number: int = 0

    def render(self) -> str:
        if self.op == "integer":
            return str(self.number)
        if self.op == "register":
            return f"x{self.number}"
        return "(" + self.op + "".join(" " + a.render() for a in self.args) + ")"


def _parse(source: str, diagnostic: dict | None = None) -> _Expr:
    _require(
        type(source) is str and 0 < len(source) <= SOURCE,
        "expected 1..4096 source bytes",
    )
    _require(
        source.isascii() and source.isprintable(), "source must be printable ASCII"
    )
    tokens = re.findall(r"[()]|[^() ]+", source)
    cursor = 0
    count = 0

    def mark(index, **fields):
        if diagnostic is not None:
            diagnostic.clear()
            diagnostic.update(token=index, **fields)

    def take() -> str:
        nonlocal cursor
        mark(cursor)
        _require(cursor < len(tokens), "expression ended early")
        token = tokens[cursor]
        cursor += 1
        return token

    def parse(depth: int) -> _Expr:
        nonlocal count
        count += 1
        _require(count <= NODES, "too many syntax nodes")
        _require(depth <= DEPTH, "syntax depth exceeded")
        token = take()
        if token == "(":
            op = take()
            op_index = cursor - 1
            _require(op in _ARITY or op == "do", "unknown or missing operator")
            args = []
            while cursor < len(tokens) and tokens[cursor] != ")":
                args.append(parse(depth + 1))
            _require(take() == ")", "missing closing parenthesis")
            mark(op_index, arguments=len(args))
            _require(
                bool(args) if op == "do" else len(args) == _ARITY[op],
                "wrong argument count",
            )
            if op == "set":
                _require(args[0].op == "register", "set needs a register")
            return _Expr(op, tuple(args))
        if re.fullmatch(r"x(0|[1-9][0-9]{0,2})", token):
            index = int(token[1:])
            _require(index < REGISTERS, "register out of range")
            return _Expr("register", number=index)
        _require(
            re.fullmatch(r"-?(0|[1-9][0-9]{0,9})", token) is not None,
            "expected integer, register or expression",
        )
        n = int(token)
        _require(-_SIGN <= n < _SIGN, "integer literal out of range")
        return _Expr("integer", number=n)

    root = parse(1)
    mark(cursor)
    _require(cursor == len(tokens), "expected exactly one expression")
    return root


def valid_program(source: str) -> bool:
    """Validate without running an expression or retaining its syntax tree."""
    try:
        _parse(source)
    except _Fault:
        return False
    return True


def syntax_detail(source: str) -> str:
    """Optional public error context. Never change persisted VM fault strings."""
    hint: dict = {}
    try:
        _parse(source, hint)
    except _Fault as exc:
        if "token" not in hint:
            return ""
        pos = hint["token"]
        matches = list(re.finditer(r"[()]|[^() ]+", source))
        if pos >= len(matches):
            return f"End of input at byte {len(source)}."
        token = matches[pos].group()
        context = f"At byte {matches[pos].start()} near {ascii(token[:32])}."
        if str(exc) == "wrong argument count":
            arity = "at least 1" if token == "do" else str(_ARITY[token])
            context += f" {token} expects {arity} argument(s), got {hint['arguments']}."
        return context
    return ""


def _arithmetic(op: str, a: int, b: int) -> int:
    if op == "+":
        return _word(a + b)
    if op == "-":
        return _word(a - b)
    if op == "*":
        return _word(a * b)
    if op == "=":
        return int(a == b)
    if op == "<":
        return int(a < b)
    if op == ">":
        return int(a > b)
    _require(op in ("/", "%"), "invalid arithmetic operation")
    _require(b != 0, "division by zero")
    q = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return _word(q if op == "/" else a - q * b)


class _Transaction:
    def __init__(self, memory: list[int]):
        self.cells = memory.copy()
        self.locals = [0] * REGISTERS
        self.output: list[int] = []
        self.touched: set[int] = set()
        self.calls: list[dict[str, Any]] = []
        self.active: list[dict[str, Any]] = []
        self.fuel = 0

    def charge(self, amount: int = 1) -> None:
        if self.fuel + amount > FUEL:
            self.fuel = FUEL
            raise _Fault("fuel exhausted")
        self.fuel += amount

    def load_code(self, address: int) -> _Expr:
        """Freeze what is executed, including its origin, before any guest effects."""
        call: dict[str, Any] = dict(
            address=address,
            bytes=0,
            sha256=None,
            origin="invalid",
            terminator_written=False,
            ok=False,
            error="",
        )
        self.calls.append(call)
        self.active.append(call)
        self.charge(CALL_COST)
        _require(len(self.active) <= CALL_DEPTH, "call depth exceeded")
        _require(0 <= address < CELLS, "call address out of range")
        data = bytearray()
        written = 0
        for i in range(address, CELLS):
            self.charge()
            v = self.cells[i]
            if v == 0:
                call["terminator_written"] = i in self.touched
                break
            _require(32 <= v <= 126, "stored code must be printable ASCII")
            written += int(i in self.touched)
            data.append(v)
        else:
            raise _Fault("unterminated stored code")
        _require(bool(data), "empty stored code")
        origin = (
            "inherited"
            if written == 0
            else "current"
            if written == len(data)
            else "mixed"
        )
        call.update(
            bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), origin=origin
        )
        return _parse(data.decode("ascii"))

    def apply(self, expr: _Expr, values: list[int], inputs: tuple[int, ...]) -> int:
        op = expr.op
        if op == "size":
            return len(inputs)
        n = values[0]
        if op == "set":
            self.locals[expr.args[0].number] = n
            return n
        if op == "in":
            _require(0 <= n < len(inputs), "input index out of range")
            return inputs[n]
        if op == "out":
            _require(len(self.output) < VECTOR, "output exceeds 256 values")
            self.output.append(n)
            return n
        if op in ("get", "put", "store"):
            _require(0 <= n < CELLS, "address out of range")
            if op == "get":
                return self.cells[n]
            if op == "put":
                self.cells[n] = values[1]
                self.touched.add(n)
                return values[1]
            data = expr.args[1].render().encode("ascii") + b"\0"
            end = n + len(data)
            _require(end <= CELLS, "stored code exceeds memory")
            self.charge(len(data))
            self.cells[n:end] = data
            self.touched.update(range(n, end))
            return n
        return _arithmetic(op, n, values[1])

    def run(self, root: _Expr, inputs: tuple[int, ...]) -> int:
        # Explicit continuations prevent user recursion from expanding the Python
        # call stack. Sequences keep a cursor instead of scheduling the whole tail.
        stack: list[tuple[str, _Expr, int]] = [("eval", root, 0)]
        values: list[int] = []
        while stack:
            phase, expr, index = stack.pop()
            op, args = expr.op, expr.args
            if phase == "eval":
                self.charge()
                if op == "integer":
                    values.append(expr.number)
                elif op == "register":
                    values.append(self.locals[expr.number])
                elif op == "do":
                    stack.append(("next", expr, 1))
                    stack.append(("eval", args[0], 0))
                elif op in ("if", "while"):
                    stack.append(("branch", expr, 0))
                    stack.append(("eval", args[0], 0))
                else:
                    # The set target and quoted store expression are syntax.
                    operands = (
                        args[1:] if op == "set" else args[:1] if op == "store" else args
                    )
                    stack.append(("apply", expr, len(operands)))
                    stack.extend(("eval", child, 0) for child in reversed(operands))
            elif phase == "next":
                if index < len(args):
                    values.pop()
                    stack.append(("next", expr, index + 1))
                    stack.append(("eval", args[index], 0))
            elif phase == "branch":
                condition = values.pop()
                if op == "if":
                    stack.append(("eval", args[1 if condition else 2], 0))
                elif condition:
                    stack.append(("loop", expr, 0))
                    stack.append(("eval", args[1], 0))
                else:
                    values.append(0)
            elif phase == "loop":
                values.pop()
                stack.append(("branch", expr, 0))
                stack.append(("eval", args[0], 0))
            elif phase == "return":
                self.active.pop()["ok"] = True
            elif op == "call":
                program = self.load_code(values.pop())
                stack.append(("return", expr, 0))
                stack.append(("eval", program, 0))
            else:
                start = len(values) - index
                operands_values = values[start:]
                del values[start:]
                values.append(self.apply(expr, operands_values, inputs))
        return values[0]


def execute(program: Any, inputs: Any = (), memory: Any = None) -> dict[str, Any]:
    """Return atomic effects and a meter. Invalid *host* memory raises ValueError.

    Guest faults produce a failed receipt with the original memory, empty output
    and no changed cells. Attempted writes and calls remain visible for audit.
    No caller-owned objects are modified.
    """
    if memory is None:
        original = [0] * CELLS
    elif _vector(memory, CELLS) and len(memory) == CELLS:
        original = list(memory)
    else:
        raise ValueError("initial memory must have 4096 signed 32-bit integers")
    tx = _Transaction(original)
    try:
        _require(
            _vector(inputs, VECTOR), "input needs at most 256 signed 32-bit integers"
        )
        value = tx.run(_parse(program), tuple(inputs))
        error = ""
    except _Fault as fault:
        error = str(fault)
        value = None
        for call in tx.active:
            call["error"] = error
    final = original if error else tx.cells
    touched = sorted(tx.touched)
    return dict(
        ok=not error,
        error=error,
        value=value,
        output=[] if error else tx.output,
        memory=final,
        touched=touched,
        changed={str(i): final[i] for i in touched if original[i] != final[i]},
        fuel=tx.fuel,
        calls=tx.calls,
    )
