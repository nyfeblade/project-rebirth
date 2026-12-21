# Genesis integer machine

The machine accepts one expression per transaction. Its only persistent state is 4,096 integer cells numbered 0 through 4,095. A fresh world has all cells zero. Code occupies ordinary memory and can be written one integer at a time or with a single quoted expression. Agents choose all addresses and conventions. The host supplies the entire starting memory and a separate input vector. No machine operation exposes host libraries, filenames, clocks, identity or network.

## Worked example

An agent can save code in one transaction and invoke it in a later one. These are two separate programs.

```text
(store 120 (+ x3 2))
```

```text
(do (set x3 (in 0)) (out (call 120)))
```

With input [5] the second transaction emits [7]. Its register x3 is shared with the called expression and resets before the next transaction. The cells starting at 120 contain the printable ASCII bytes of the expression followed by zero. The agent could erase the entry with (put 120 0). Only the addressed cell changes. Clearing the rest is a separate choice.

## Language

Source contains 1–4,096 printable ASCII bytes. The space character separates tokens. Parentheses are separate tokens and can touch adjacent tokens. A program is exactly one expression. Parse depth starts at one for the root and is capped at 40. There are at most 1,024 nodes per parsed program. Each integer, register or parenthesized application counts once. Validation includes quoted expressions and unselected branches.

- Integers are signed 32-bit decimal literals with optional minus and no extra leading zeros. Negative zero renders as zero. Addition, subtraction, multiplication and division wrap to signed 32 bits. Division truncates toward zero. Remainder has the sign of the dividend or is zero. A zero divisor aborts.
- x0 through x255 name local registers initialized to zero. Leading zeros on longer register indices are invalid.
- Operands are evaluated left to right unless the table specifies otherwise. Every expression yields an integer. Zero is false. Other values are true.

|Form|Effect and result|
|---|---|
|(set x0 n)|Set the named register and return n. The target must be a literal register.|
|(do a b …)|Evaluate one or more expressions and return the last result.|
|(if cond a b)|Evaluate cond and only the chosen branch. Return that branch’s result.|
|(while cond body)|Recheck cond before every iteration. Return zero on termination.|
|(+ a b), (- a b), (* a b), (/ a b), (% a b)|Arithmetic as above.|
|(= a b), (< a b), (> a b)|Signed integer comparison returning 1 for true and 0 for false.|
|(get i), (put i n)|Read cell i or update it. Both return its resulting value.|
|(size), (in i)|Read length or zero-based input element.|
|(out n)|Append n to the output and return n.|
|(store i expr)|Evaluate i. Write expr as canonical source with one space between arguments, then a zero. Return i. The written expression is quoted and never evaluated by store.|
|(call i)|Evaluate i. Snapshot printable bytes up to the next zero, fully parse and execute them, returning the result. Changes to those bytes affect later calls. Registers, input, output and memory are shared across calls.|

Input and output are vectors of at most 256 signed 32-bit integers. Out-of-range memory access, invalid input index, output overflow, missing code terminator, malformed code, call depth beyond 24, division by zero and exhausted fuel abort the entire transaction. A call whose program returns successfully can still be followed by a failure later in its caller.

## Cost

Each transaction has 20,000 fuel. Each evaluated node costs one. A while form is entered once, then every condition and body evaluation is charged normally. Register assignment does not evaluate the target. Store does not evaluate the quoted expression, but charges one additional unit for every byte written including the zero. Call charges 40 additional units for the invocation and one per scanned cell including the zero. Called code pays normal execution costs. A failed request for more fuel than remains consumes the remainder. Initial parsing has independent source, syntax node and depth limits. A rejected initial parse uses no execution fuel.

## Python integration

```python
from genesis2.machine import execute

first = execute("(store 120 (+ x3 2))")
second = execute("(do (set x3 (in 0)) (out (call 120)))", [5], first["memory"])
assert second["output"] == [7]
```

Use execute(program, inputs=(), memory=None). Supply plain lists or tuples of exact integers. Boolean values are invalid. Invalid host memory raises ValueError before evaluation. Invalid guest submissions yield a failed receipt. The caller’s containers are never changed. All receipt fields are JSON-compatible.

|Field|Meaning|
|---|---|
|ok, error|True and empty string on success. Otherwise false and a bounded machine-owned diagnostic.|
|value, output|Last expression value and output vector. On failure null and an empty vector.|
|memory|Dense resulting memory. On failure a copy of the initial state.|
|changed|Decimal address strings mapped to final values differing from initial ones. Empty after rollback.|
|touched|Sorted distinct integer addresses written, including writes of identical values and writes later rolled back. Update world provenance only if ok is true and the surrounding experiment commits.|
|fuel|Units consumed including failed work.|
|calls|Invocation-order records, including failed loads and nested calls.|

Each call entry records address, bytes, sha256, origin, terminator_written, ok and error. Length and lowercase digest cover the exact source bytes before the zero, preserving any original spacing. Origin is inherited when no source byte had been written by this transaction at invocation, current when all were written and mixed otherwise. The terminating cell is tracked separately. A failed scan or empty body gets origin invalid, length zero and null digest. A completed scan followed by a syntax failure retains its byte identity. The call's ok records whether its own execution returned. An exception also marks each active caller failed. No call may commit independently.

Records identify executed bytes. They cannot establish that a stored routine was useful or caused a better outcome. A later consumer must distinguish a failed attempt, code written during the current turn, an unchanged prior program, and a result merely copied from memory.
