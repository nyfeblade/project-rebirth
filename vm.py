"""Genesis v1. Parse with Python's syntax tree and interpret a closed subset."""

import ast
import json
import keyword
import operator
import re
import warnings
from typing import Any

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
_COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
            ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def integer(v):
    return type(v) is int and abs(v) <= 1_000_000


def value(v):
    require(integer(v) or (type(v) is list and len(v) <= 128 and all(map(integer, v))),
            "expected bounded integer or flat list of up to 128 integers")
    return v


def unique(items):
    result = dict(items)
    require(len(items) == len(result), "duplicate key")
    return result


def valid_name(name):
    require(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9_]{0,19}", name)
            and not keyword.iskeyword(name) and name not in ("x", "len"), "invalid name")


def parse(source, bank):
    require(type(source) is str and source.isascii() and source.isprintable() and "#" not in source and len(source) <= 240,
            "expression must be ASCII, at most 240 characters")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source.strip(), mode="eval").body

    def validate(n, depth):
        require(depth <= 40, "expression depth exceeds 40")
        if isinstance(n, ast.Constant):
            value(n.value)
            return
        if isinstance(n, ast.Name):
            require(n.id == "x", "only x is a variable")
            return
        if isinstance(n, ast.Call):
            require(isinstance(n.func, ast.Name) and n.func.id in (*bank, "len")
                    and len(n.args) == 1 and not n.keywords, "unknown or invalid unary call")
            children = n.args
        elif isinstance(n, ast.Compare):
            require(len(n.ops) == 1 and type(n.ops[0]) in _COMPARE, "invalid comparison")
            children = [n.left, *n.comparators]
        elif isinstance(n, ast.BinOp) and type(n.op) in _BINARY:
            children = [n.left, n.right]
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            children = [n.operand]
        elif isinstance(n, (ast.IfExp, ast.Subscript, ast.Slice, ast.List)):
            children = [c for c in ast.iter_child_nodes(n) if not isinstance(c, ast.Load)]
        else:
            raise ValueError("unsupported expression")
        for child in children:
            validate(child, depth + 1)

    validate(tree, 1)
    return tree


def execute(root, x, functions, inherited, used, meter):
    # Explicit continuations keep guest recursion off the host call stack.
    todo = [("visit", root, value(x))]
    stack: list[Any] = []  # heterogeneous operands validated by value()
    start = meter[0]
    while todo:
        action, n, arg = todo.pop()
        if action == "branch":
            todo.append(("visit", n.body if stack.pop() else n.orelse, arg))
            continue
        if action == "visit":
            require(meter[0] - start < 5000, "fuel exhausted")
            meter[0] += 1
            if isinstance(n, ast.Name):
                stack.append(arg)
            elif isinstance(n, ast.Constant):
                stack.append(n.value)
            elif isinstance(n, ast.IfExp):
                todo.extend([("branch", n, arg), ("visit", n.test, arg)])
            else:
                if isinstance(n, ast.Call):
                    children = n.args
                else:
                    children = [c for c in ast.iter_child_nodes(n)
                                if isinstance(c, (ast.expr, ast.Slice))]
                todo.append(("apply", n, len(children)))
                todo.extend(("visit", c, arg) for c in reversed(children))
            continue

        args = stack[len(stack)-arg:]
        del stack[len(stack)-arg:]
        if isinstance(n, ast.Call):
            name = n.func.id
            if name != "len":
                if name in inherited:
                    used.add(name)
                todo.append(("visit", functions[name], args[0]))
                continue
            result = len(args[0])
        elif isinstance(n, ast.BinOp):
            if not (isinstance(n.op, ast.Add) and all(type(a) is list for a in args)):
                require(all(map(integer, args)), "arithmetic requires integers")
            result = _BINARY[type(n.op)](*args)
        elif isinstance(n, ast.Compare):
            result = int(_COMPARE[type(n.ops[0])](*args))
        elif isinstance(n, ast.UnaryOp):
            result = -args[0]
        elif isinstance(n, ast.List):
            result = args
        elif isinstance(n, ast.Slice):
            it = iter(args)
            stack.append(slice(*(next(it) if field is not None else None
                                 for field in (n.lower, n.upper, n.step))))
            continue
        elif isinstance(n, ast.Subscript):
            result = args[0][args[1]]
        else:
            raise ValueError("unsupported node")
        stack.append(value(result))
    return stack[0]


def judge(bank, raw, cases):
    """Validate the entire proposed world before testing any example."""
    used, meter = set(), [0]
    try:
        require(type(raw) is str and len(raw) <= 65536, "invalid action length")
        action = json.loads(raw, object_pairs_hook=unique)
        require(type(action) is dict and action.keys() == {"write", "run"},
                "expected exactly write and run")
        writes = action["write"]
        require(type(writes) is dict, "write must be an object")
        candidate = bank.copy()
        for name, source in writes.items():
            valid_name(name)
            if source is None:
                candidate.pop(name, None)
            else:
                candidate[name] = source
        require(len(candidate) <= 24, "too many functions")
        for name in candidate:
            valid_name(name)
        funcs = {k: parse(v, candidate) for k, v in candidate.items()}
        require(sum(map(len, candidate.values())) <= 2000, "bank exceeds 2000 characters")
        root = parse(action["run"], candidate)
        inherited = {k for k, v in candidate.items() if bank.get(k) == v}
        require(cases, "no cases")
        for i, (x, expected) in enumerate(cases):
            actual = execute(root, x, funcs, inherited, used, meter)
            require(actual == value(expected), f"case {i+1} produced {actual}")
        error = ""
    except (ValueError, SyntaxError, ArithmeticError, TypeError, IndexError, RecursionError) as exc:
        error = str(exc)[:160] or "invalid action"
        candidate = bank
    return dict(ok=not error, bank=candidate, error=error, fuel=meter[0], used=sorted(used))
