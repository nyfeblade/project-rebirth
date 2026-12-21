"""Loom. Parse a restricted Python grammar, then interpret data nodes only."""

import ast
import operator
import re
from collections.abc import Callable

SIZE = 65536
FUEL = 200_000
LIMIT = 4096
REFERENCE = """Loom is a small Python subset. Send up to 4096 ASCII source bytes, 1536 tokens, syntax depth 40. Use normal Python indentation and newlines, or semicolons for simple statements.
Values: signed 32-bit integers, flat integer lists [1,2], Latin-1 strings "abc" or 'abc' with backslash escapes. No floats, attributes, imports or libraries.
inp is the input list. Variables start fresh each transaction. Assign x=expr. if expr: ... else: ..., while expr: ..., for x in range(n): ... or for x in inp: ... . No functions, break, slicing steps, index assignment or +=.
Operators + - * // % == != < <= > >= and or not. Zero and empty are false. Comparisons give 0/1. Lists and strings support +, repetition *, x[i], x[a:b], len(x). ord(char), chr(byte), range(n) returns [0,...,n-1].
out(x) appends an integer, integer list or string bytes to output.
Shared persistent byte addresses 0..65535 initially zero. get(a) reads one byte; put(a,b) writes one. read(a,n) gives a string of n bytes. write(a,s) writes string or byte list. used(a) finds first nonzero address >= a or -1.
save(a,s) writes an ASCII source string followed by zero. call(a) runs zero-terminated source there with the SAME variables, input, output and memory. Use out, put, write, save, call as statements. Example: save(200,'out(inp[0]+1)'); call(200)
Limits: 4096 items per list/string and total output, 128 variables, 128 calls, 16 nested calls, 200000 fuel including parsing and data costs. Any error rolls back all writes and output."""

_ARITY = {
    "out": 1,
    "get": 1,
    "put": 2,
    "read": 2,
    "write": 2,
    "used": 1,
    "save": 2,
    "call": 1,
    "len": 1,
    "chr": 1,
    "ord": 1,
    "range": 1,
}
_EFFECT = {"out", "put", "write", "save", "call"}
_ALLOWED = {
    ast.Module,
    ast.Assign,
    ast.If,
    ast.While,
    ast.For,
    ast.Expr,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.List,
    ast.Subscript,
    ast.Slice,
    ast.Call,
    ast.Compare,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.FloorDiv,
    ast.Mod,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
}
# Bound parser input before invoking Python's syntax reader. No interpolation,
# string prefixes, encoding escapes, Unicode identifiers or line continuations.
_TOKEN = re.compile(
    r"""[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+|[ \t\r\n]+|\#[^\n\r]*|"""
    r"""'(?:[^'\\\n\r]|\\(?:[abfnrtv'"\\]|0|x[0-9a-fA-F]{2}))*'|"""
    r""""(?:[^"\\\n\r]|\\(?:[abfnrtv'"\\]|0|x[0-9a-fA-F]{2}))*"|"""
    r"[][(),:;+*/%=<>!-]"
)


_COMPARE: dict[type, Callable] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_ARITH = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


class _Fault(Exception):
    pass


def _need(condition, message="invalid operand"):
    if not condition:
        raise _Fault(message)


def _int(x):
    _need(type(x) is int, "integer required")
    _need(-(2**31) <= x < 2**31, "integer overflow")
    return x


def _byte(x):
    _need(0 <= _int(x) <= 255, "expected byte")
    return x


def _addr(x, count=1):
    _need(0 <= _int(x) <= SIZE - count, "address out of bounds")
    return x


def _parse(source):
    pos = count = 0
    while pos < len(source):
        m = _TOKEN.match(source, pos)
        if m is None:
            raise _Fault("invalid syntax or escape")
        pos = m.end()
        if not source[m.start()].isspace():
            count += 1
            _need(count <= 1536, "too many tokens")
        if source[pos - 1] in "'\"" and source[m.start()] in "'\"":
            _need(pos == len(source) or source[pos] not in "'\"", "separate strings")
        elif source[m.start()].isalpha() or source[m.start()] == "_":
            _need(pos == len(source) or source[pos] not in "'\"", "string prefix")
        elif source[m.start()].isdigit():
            _need(
                pos == len(source)
                or (not source[pos].isalpha() and source[pos] != "_"),
                "separate numbers and names",
            )
            _need(pos - m.start() <= 10, "integer literal too long")
    tree = ast.parse(source, mode="exec", feature_version=(3, 11))
    _need(tree.body, "empty program")
    pending = [(tree, 0)]
    while pending:
        node, depth = pending.pop()
        _need(depth <= 40, "syntax too deep")
        line = getattr(node, "lineno", 1)
        _need(type(node) in _ALLOWED, f"unsupported syntax at line {line}")
        if isinstance(node, ast.Assign):
            _need(
                len(node.targets) == 1 and isinstance(node.targets[0], ast.Name),
                "assign one name",
            )
        if isinstance(node, (ast.For, ast.While)):
            _need(not node.orelse, "loop else unsupported")
            if isinstance(node, ast.For):
                _need(isinstance(node.target, ast.Name), "loop variable required")
        if isinstance(node, ast.Expr):
            _need(isinstance(node.value, ast.Call), "expected statement")
        if isinstance(node, ast.Constant):
            _need(type(node.value) in (int, str), "invalid literal")
            if isinstance(node.value, str):
                _need(all(ord(c) < 256 for c in node.value), "invalid character")
        if isinstance(node, ast.Call):
            _need(
                isinstance(node.func, ast.Name)
                and not node.keywords
                and _ARITY.get(node.func.id) == len(node.args),
                f"invalid call at line {line}",
            )
        if isinstance(node, ast.Slice):
            _need(node.step is None, "slice steps unsupported")
        pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return tree.body


class _World:
    def __init__(self, memory, inputs):
        self.archive = None
        self.buf = bytearray(memory)
        self.env = {"inp": inputs}
        self.output = []
        self.calls = []
        self.fuel = 0
        self.depth = 0

    def charge(self, n=1):
        self.fuel += n
        if self.fuel > FUEL:
            self.fuel = FUEL
            raise _Fault("fuel exhausted")

    def sequence(self, n):
        _need(0 <= n <= LIMIT, "sequence size out of bounds")
        self.charge(n)
        return n

    def run(self, source):
        _need(
            type(source) is str and 0 < len(source) <= LIMIT and source.isascii(),
            "expected 1..4096 ASCII bytes",
        )
        self.charge(len(source))
        self.block(_parse(source))

    def assign(self, name, value):
        _need(name not in _ARITY and name != "inp", "reserved name")
        self.env[name] = value
        _need(len(self.env) <= 129, "variable limit")

    def block(self, body):
        for stmt in body:
            self.charge()
            if isinstance(stmt, ast.Assign):
                self.assign(stmt.targets[0].id, self.expr(stmt.value))
            elif isinstance(stmt, ast.Expr):
                self.invoke(stmt.value, True)
            elif isinstance(stmt, ast.If):
                self.block(stmt.body if self.expr(stmt.test) else stmt.orelse)
            elif isinstance(stmt, ast.While):
                while self.expr(stmt.test):
                    self.block(stmt.body)
            elif isinstance(stmt, ast.For):
                seq = self.expr(stmt.iter)
                _need(type(seq) in (list, str))
                for val in seq:
                    self.assign(stmt.target.id, val)
                    self.block(stmt.body)
            else:
                raise _Fault("unknown statement")

    def expr(self, node):
        self.charge()
        if isinstance(node, ast.Name):
            _need(node.id in self.env, f"undefined variable at line {node.lineno}")
            return self.env[node.id]
        if isinstance(node, ast.Constant):
            return node.value if type(node.value) is str else _int(node.value)
        if isinstance(node, ast.List):
            self.sequence(len(node.elts))
            return [_int(self.expr(x)) for x in node.elts]
        if isinstance(node, ast.Call):
            return self.invoke(node, False)
        if isinstance(node, ast.UnaryOp):
            if (
                isinstance(node.op, ast.USub)
                and isinstance(node.operand, ast.Constant)
                and node.operand.value == 2147483648
            ):
                return -2147483648
            x = self.expr(node.operand)
            if isinstance(node.op, ast.Not):
                return int(not x)
            return _int(-_int(x)) if isinstance(node.op, ast.USub) else _int(x)
        if isinstance(node, ast.Subscript):
            seq = self.expr(node.value)
            _need(type(seq) in (list, str))
            sl = node.slice
            if isinstance(sl, ast.Slice):
                a = None if sl.lower is None else _int(self.expr(sl.lower))
                b = None if sl.upper is None else _int(self.expr(sl.upper))
                self.charge(len(seq))
                return seq[a:b]
            i = _int(self.expr(sl))
            _need(-len(seq) <= i < len(seq), "index out of bounds")
            return seq[i]
        if isinstance(node, ast.BoolOp):
            for item in node.values:
                value = self.expr(item)
                if bool(value) == isinstance(node.op, ast.Or):
                    break
            return value
        if isinstance(node, ast.Compare):
            x = self.expr(node.left)
            for op, item in zip(node.ops, node.comparators, strict=True):
                y = self.expr(item)
                _need(type(x) is type(y), "different comparison types")
                if type(x) is not int:
                    self.charge(min(len(x), len(y)))
                if not _COMPARE[type(op)](x, y):
                    return 0
                x = y
            return 1
        if isinstance(node, ast.BinOp):
            x, y = self.expr(node.left), self.expr(node.right)
            if type(x) is int and type(y) is int:
                _need(
                    y or type(node.op) not in (ast.FloorDiv, ast.Mod),
                    "division by zero",
                )
                return _int(_ARITH[type(node.op)](x, y))
            if isinstance(node.op, ast.Add) and type(x) is type(y):
                self.sequence(len(x) + len(y))
                return x + y
            if isinstance(node.op, ast.Mult):
                if type(x) is int:
                    x, y = y, x
                self.sequence(len(x) * max(0, _int(y)))
                return x * y
        raise _Fault("invalid expression")

    def invoke(self, node, effect):
        name = node.func.id
        _need((name in _EFFECT) == effect, "wrong function context")
        args = [self.expr(n) for n in node.args]
        a = args[0]
        if name == "len":
            _need(type(a) in (str, list))
            return len(a)
        if name == "ord":
            _need(type(a) is str and len(a) == 1)
            return ord(a)
        if name == "chr":
            return chr(_byte(a))
        if name == "range":
            return list(range(self.sequence(max(0, _int(a)))))
        if name == "out":
            values = [a] if type(a) is int else a
            _need(len(self.output) + len(values) <= LIMIT, "output limit")
            self.charge(len(values))
            self.output.extend(map(ord, values) if type(a) is str else values)
        elif name in ("get", "read") and self.archive is not None and _int(a) >= SIZE:
            n = 1 if name == "get" else self.sequence(_int(args[1]))
            data = self.archive(a, n)
            _need(type(data) is bytes and len(data) == n, "archive address out of bounds")
            return data[0] if name == "get" else data.decode("latin1")
        elif name == "get":
            return self.buf[_addr(a)]
        elif name == "put":
            self.buf[_addr(a)] = _byte(args[1])
        elif name == "read":
            n = self.sequence(_int(args[1]))
            _addr(a, n)
            return self.buf[a : a + n].decode("latin1")
        elif name in ("write", "save"):
            val = args[1]
            _need(type(val) in (list, str))
            self.charge(len(val))
            if name == "save":
                _need(
                    type(val) is str and val and val.isascii() and "\0" not in val,
                    "expected ASCII source",
                )
                val += "\0"
            _addr(a, len(val))
            self.buf[a : a + len(val)] = (
                val.encode("latin1") if type(val) is str else bytes(map(_byte, val))
            )
        elif name == "used":
            _addr(a, 0)
            for i in range(a, SIZE):
                self.charge()
                if self.buf[i]:
                    return i
            return -1
        elif name == "call":
            _addr(a)
            _need(self.depth < 16 and len(self.calls) < 128, "call limit")
            end = self.buf.find(b"\0", a, a + LIMIT + 1)
            _need(end > a, "empty or unterminated program")
            text = self.buf[a:end].decode("ascii")
            self.depth += 1
            self.calls.append(a)
            self.run(text)
            self.depth -= 1


def execute(program: str, inputs: list[int], memory: bytes, *, archive=None) -> dict:
    """Run one transaction. Failed attempts retain cost and attempted calls."""
    world = None
    try:
        _need(type(memory) is bytes and len(memory) == SIZE, "expected 65536 bytes")
        _need(type(inputs) is list and len(inputs) <= LIMIT, "invalid input")
        world = _World(memory, [_int(n) for n in inputs])
        world.archive = archive
        world.run(program)
    except _Fault as exc:
        error = str(exc)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        error = "invalid syntax or encoding"
    else:
        return {
            "ok": True,
            "error": "",
            "output": world.output,
            "memory": bytes(world.buf),
            "fuel": world.fuel,
            "calls": world.calls,
        }
    return {
        "ok": False,
        "error": error,
        "output": [],
        "memory": memory,
        "fuel": world.fuel if world else 0,
        "calls": world.calls if world else [],
    }
