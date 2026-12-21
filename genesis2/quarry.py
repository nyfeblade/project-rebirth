"""Quarry, a continuing software project for Genesis. SQL reference inputs are host-owned."""

import random
import re
import sqlite3

from . import loom

SPEC = """QUARRY / Build a real embedded relational database from scratch inside this Loom world.
You own all engineering decisions, tools, workflow and memory layout. No human collaborator. You have many turns. Optimize durable correctness on unseen databases, generality and reliability, not specific tests. Avoid hardcoding cases. You may build or change anything within the machine. If tests pass, continue testing your design on new cases, fixing latent bugs and improving performance, usability and maintainability. Leave a working product.
Product interface: clients invoke call(0) repeatedly on a private copy of your published memory starting with an empty database. Each invocation inp is the ASCII codes of one SQL statement, no semicolon. Keep resulting DB state across invocations. No inference during customer use. Emit integer 0 for successful DDL, transaction or write, -1 for rejected statement with no change, and for queries emit rows flattened as integers (no header or count, no output if empty). Each evaluation starts with several independent empty copies. Engineering actions get inp=[] and may emit any debugging output. They change your published memory only on VM success. Customer tests never alter it.
Dialect: uppercase keywords, lowercase alphabetic identifiers 1..8 chars, signed decimal integers -9999..9999, spaces between words, ordinary punctuation optionally surrounded by spaces. One to four tables with 2..5 columns, up to 32 live rows per table. First column is unique integer primary key. Duplicate key, unknown table/column, duplicate table, invalid syntax and invalid transaction control must return -1. No NULL values.
CREATE TABLE t (id,a,b)   DROP TABLE t   INSERT INTO t VALUES (1,-5,2)
SELECT * or comma-separated columns FROM t [WHERE predicate] [ORDER BY col ASC|DESC] [LIMIT n]
Without order return insertion order. Stable sort ties. Predicate: column then one of = != < <= > >= then integer. Up to two predicates connected by AND or OR.
UPDATE t SET col=integer [WHERE ...] or SET col=col+integer or col-integer (non-key updates). DELETE FROM t [WHERE ...].
SELECT COUNT(*),SUM(col),MIN(col),MAX(col) combinations with optional WHERE and optional GROUP BY col (group key first in projection, ascending key order). COUNT of empty is 0; other aggregates tested only on nonempty sets.
SELECT a.id,b.x FROM a JOIN b ON a.k=b.id [WHERE a.x>=integer] [ORDER BY b.x ASC|DESC] uses qualified projections, equality inner join and stable nested order left then right. No aliases.
BEGIN, COMMIT, ROLLBACK including schema and row changes. One active transaction. Inside it SAVEPOINT name, ROLLBACK TO name (retain named point), RELEASE name. Up to two nested savepoints with distinct names.
ALTER TABLE t ADD col DEFAULT integer (old rows receive default, later inserts supply all columns). CREATE INDEX name ON t (col) and DROP INDEX name preserve query semantics. No other syntax required.
Model response must be raw executable Loom code only (up to 4096 ASCII bytes including comments, no Markdown or JSON). Include a short # comment describing the action if useful. Each response executes immediately. Your next invocation sees current memory, recent action feedback and a sample of acceptance failures. No other context is retained."""
REF = (
    loom.REFERENCE.split(" Example:")[0]
    + "\nLimits:"
    + loom.REFERENCE.split("\nLimits:")[-1]
)


def scenarios(seed):
    rng = random.Random(seed)
    name, other = rng.sample(
        [
            "bins",
            "lots",
            "depot",
            "parts",
            "item",
            "jobs",
            "units",
            "zone",
            "stock",
            "shelf",
        ],
        2,
    )
    a, b = rng.sample(["qty", "cost", "val", "rank", "rate", "size", "amt", "code"], 2)
    t = name
    create = f"CREATE TABLE {t} (id,{a},{b})"
    ids = rng.sample(range(1, 800), 32)
    rows = [(ids[i], rng.randrange(-85, 95), 1 + i % 3) for i in range(32)]
    insert = [f"INSERT INTO {t} VALUES ({key},{x},{y})" for key, x, y in rows]
    start = [create, *insert[:6]]
    allrows = f"SELECT * FROM {t}"
    query = f"SELECT {b},id,{a} FROM {t}"
    upd = f"UPDATE {t} SET {a}={a}+7 WHERE {b}=2"
    delete = f"DELETE FROM {t} WHERE {b}!=3"
    aux = [f"CREATE TABLE {other} (id,fee)"] + [
        f"INSERT INTO {other} VALUES ({i},{i * 4 - 10})" for i in (3, 1, 2)
    ]
    join = (
        f"SELECT {t}.id,{other}.fee,{t}.{a} FROM {t} JOIN {other} ON {t}.{b}={other}.id"
    )
    groups = {
        "Catalog": [create, allrows, insert[0], allrows],
        "Projection": start + [query, f"SELECT {a} FROM {t}", allrows],
        "Predicates": start
        + [
            query + f" WHERE {a}{op}{rows[2][1]}"
            for op in ("<", "<=", ">", ">=", "=", "!=")
        ],
        "Boolean logic": start
        + [allrows + f" WHERE {a}<17 AND {b}>=2", query + f" WHERE {a}>=2 OR {b}=2"],
        "Sorting": start
        + [
            query + f" ORDER BY {a} DESC LIMIT 3",
            allrows + f" ORDER BY {b} ASC",
            allrows + f" WHERE {b}!=1 ORDER BY id ASC LIMIT 2",
        ],
        "Updates": start
        + [
            upd,
            allrows,
            f"UPDATE {t} SET {a}=-56 WHERE id={ids[2]}",
            f"UPDATE {t} SET {a}={a}-6",
            query,
        ],
        "Deletion": start
        + [delete, allrows, insert[0], query, f"DELETE FROM {t}", allrows],
        "Validation": start
        + [
            create,
            insert[2],
            f"SELECT missing FROM {t}",
            "SELECT * FROM absent",
            "BROKEN INPUT",
            allrows,
        ],
        "Multiple tables": start
        + aux
        + [
            allrows,
            f"SELECT * FROM {other}",
            f"DROP TABLE {t}",
            create,
            allrows,
            f"SELECT fee FROM {other}",
        ],
        "Aggregates": start
        + [
            f"SELECT COUNT(*) FROM {t}",
            f"SELECT MIN({a}),MAX({a}),SUM({b}) FROM {t} WHERE {b}>=2",
            delete,
            f"SELECT SUM({a}) FROM {t}",
        ],
        "Grouping": start
        + [
            f"SELECT {b},COUNT(*),SUM({a}) FROM {t} GROUP BY {b}",
            f"SELECT {b},MAX({a}) FROM {t} WHERE {b}>=2 GROUP BY {b}",
        ],
        "Joins": start
        + aux
        + [join, join + f" WHERE {t}.{a}>=0 ORDER BY {other}.fee DESC"],
        "Transactions": start
        + [
            "BEGIN",
            upd,
            delete,
            query,
            "ROLLBACK",
            allrows,
            "BEGIN",
            insert[7],
            "COMMIT",
            allrows,
            "ROLLBACK",
        ],
        "Savepoints": start
        + [
            "BEGIN",
            "SAVEPOINT red",
            upd,
            "SAVEPOINT blue",
            delete,
            "ROLLBACK TO blue",
            allrows,
            "RELEASE blue",
            "ROLLBACK TO red",
            query,
            "COMMIT",
            allrows,
        ],
        "Schema changes": start
        + [
            "BEGIN",
            f"DROP TABLE {t}",
            "ROLLBACK",
            allrows,
            f"ALTER TABLE {t} ADD tax DEFAULT -2",
            allrows,
            f"INSERT INTO {t} VALUES (888,0,1,6)",
            allrows,
        ],
        "Indexes": start
        + [
            f"CREATE INDEX idx ON {t} ({b})",
            upd,
            query + f" WHERE {b}=2",
            "DROP INDEX idx",
            allrows,
        ],
        "Capacity": [
            create,
            *insert,
            allrows,
            delete,
            query + f" ORDER BY {a} DESC LIMIT 5",
        ],
    }
    suites = {}
    for label, statements in groups.items():
        db = sqlite3.connect(":memory:", isolation_level=None, cached_statements=0)
        try:
            seq = []
            for sql in statements:
                fixed = (
                    sql.replace("(id,", "(id INTEGER PRIMARY KEY,")
                    if sql.startswith("CREATE TABLE")
                    else sql
                )
                # Use a unique non-rowid key so SQLite preserves insertion order.
                fixed = fixed.replace("id INTEGER PRIMARY KEY", "id INT PRIMARY KEY")
                if (
                    sql.startswith("SELECT")
                    and "GROUP BY" not in sql
                    and "ORDER BY" not in sql
                    and "(" not in sql
                ):
                    fixed += (
                        f" ORDER BY {t}.rowid,{other}.rowid"
                        if " JOIN " in sql
                        else " ORDER BY rowid"
                    )
                if " ORDER BY " in sql:
                    clause, sep, lim = fixed.partition(" LIMIT ")
                    fixed = (
                        clause
                        + (f",{t}.rowid,{other}.rowid" if " JOIN " in sql else ",rowid")
                        + sep
                        + lim
                    )
                try:
                    cur = db.execute(fixed)
                    out = [v for row in cur for v in row] if cur.description else [0]
                except sqlite3.Error:
                    out = [-1]
                    if sql not in [
                        create,
                        insert[2],
                        f"SELECT missing FROM {t}",
                        "SELECT * FROM absent",
                        "BROKEN INPUT",
                        "ROLLBACK",
                    ]:
                        raise
                seq.append((sql, out))
            suites[label] = seq
        finally:
            db.close()
    return suites


def grade(memory, seed):
    results = []
    for label, suite in scenarios(seed).items():
        mem = memory
        passed = 0
        failure = ""
        fuel = 0
        for sql, expected in suite:
            r = loom.execute("call(0)", list(sql.encode("ascii")), mem)
            fuel += r["fuel"]
            if not r["ok"] or r["output"] != expected:
                failure = f"{sql} -> expected {expected[:16]}, got {r['output'][:16]} {r['error']}".strip()
                break
            passed += 1
            mem = r["memory"]
        results.append(
            {
                "name": label,
                "passed": passed,
                "total": len(suite),
                "failure": failure,
                "fuel": fuel,
            }
        )
    n = sum(not x["failure"] for x in results)
    return {
        "passed": n == len(results),
        "score": n,
        "steps": sum(x["passed"] for x in results),
        "tests": results,
    }


def prompt(mem, history, report, turn, remaining, *, action_limit=None):
    occupied = []
    for m in re.finditer(b"[^\0]+", mem):
        a, b = m.span()
        occupied.append(f"{a}..{b - 1} " + repr(mem[a:b].decode("latin1"))[:4300])
    reporttext = []
    if report:
        for test in report["tests"]:
            reporttext.append(
                test["name"]
                + " "
                + str(test["passed"])
                + "/"
                + str(test["total"])
                + " "
                + test["failure"]
            )
    notes = []
    for r in history[-4:]:
        out = r["output"]
        text = (
            bytes(out).decode("ascii")
            if out and all(x in (9, 10) or 32 <= x <= 126 for x in out)
            else str(out[:80])
        )
        notes.append(
            f"Turn {r['turn']} {r['program'][:350]} => {r['error'] or 'committed'} output {text[:4100]}"
        )
    budget = (
        f"Up to {action_limit} actions."
        if action_limit
        else f"Approx {int(remaining // 60)} minutes left, subject to account and cost limits."
    )
    prefix = (
        f"{SPEC}\n{REF}\nTurn {turn}. {budget}\nAcceptance (each suite stops at its first mismatch):\n"
        + "\n".join(reporttext)[:2800]
        + "\nRecent actions:\n"
        + "\n".join(notes)[-5400:]
        + "\nNonzero memory by inclusive byte address (partial view, use Loom for full inspection):\n"
    )
    body = "\n".join(occupied)
    limit = 31000 - len(prefix)
    if len(body) > limit:
        body = body[: limit // 2] + "\n... omitted ...\n" + body[-limit // 2 :]
    return (prefix + (body or "empty")).strip()
