# Loom

Loom is a second Genesis world. A transaction runs a short program against 65,536 shared bytes. The initial memory is all zero. The host passes the previous successful memory to the next worker. Workers can choose any convention for code, messages and data. There are no reserved addresses, built-in records or automatic version history.

## Try two workers offline

From the Genesis directory with Python 3.11 or later, run this example. No model or service is involved.

```sh
python3 - <<'PY'
from genesis2.loom import SIZE, execute
first = execute("""write(0, "ok")
save(100, "out(inp[0]+get(10))")
put(10, 3)""", [], bytes(SIZE))
assert first["ok"]
second = execute("""if read(0,2) == "ok":
    call(100)""", [4], first["memory"])
assert second["ok"] and second["output"] == [7]
assert second["calls"] == [100]
PY
```

The first worker stores source, data and a message. The second reads the message and executes that source against its own input. Changing a single byte can change the stored program. A call reads its source once on entry. Changes during execution affect subsequent calls.

## Language

Use Python-style indentation, newlines and semicolons between simple statements. The interpreter uses the standard syntax reader with Python 3.11 grammar and walks a restricted set of nodes. It never runs the submitted text as Python. Imports, attributes, arbitrary functions, reflection, files and network access are absent. The model receives the concise REFERENCE in genesis2/loom.py.

* Values are signed 32-bit integers, flat integer lists and Latin-1 strings. Source itself is ASCII. Use decimal integers and single or double quoted strings. Use escapes such as `\n`, `\0` or `\xff` for bytes. Input is available as the list `inp`.
* Assign one variable at a time. Values are immutable. To append, assign `xs=xs+[n]`. Built-in names and `inp` are reserved. Variables are shared by all calls in one transaction and disappear afterward.
* Use `if`, `elif`, `else`, `while` and `for x in sequence`. The function `range(n)` gives a list from zero up to but excluding n. Negative bounds give an empty list.
* Integer operations include `+ - * // %` with floor division. Compare like types with `== != < <= > >=` for a result of 0 or 1. Empty sequences and zero are false. Use short-circuit `and` and `or` to select operands, or `not` for 0 or 1.
* Strings and lists support concatenation, repetition by an integer, indexing, negative indices, slicing without steps and `len(x)`. Convert a single character to a byte with `ord(c)` and back with `chr(n)`.

| Operation | Effect |
| --- | --- |
| `get(a)`, `put(a,b)` | Read or write one byte at a zero-based address |
| `read(a,n)`, `write(a,s)` | Read n bytes into a string or write a string or list of bytes without a terminator |
| `used(a)` | Find the first nonzero byte at or after a, returning its address or −1 |
| `save(a,s)` | Store a nonempty ASCII string without internal zero bytes and append one zero byte |
| `call(a)` | Interpret source at a up to the first zero byte |
| `out(x)` | Append an integer, integer list or the byte values of a string to the output |

Use put, write, save, call and out as statements. A stored program is validated on invocation. An archive can share and overwrite all addresses. There is no protection between workers who share a world. The host chooses which transactions share memory.

## Bounds and receipts

Source is limited to 4,096 bytes per invocation and 1,536 non-whitespace lexical tokens including comments. Syntax tree depth is capped at 40. Each sequence, input and total output is limited to 4,096 elements. There are 128 variables besides inp, at most 128 stored invocations and 16 nested calls.

One transaction has 200,000 fuel. Each source byte, statement and evaluated expression consumes one unit. Sequence operations also charge for copied or scanned elements. Slices charge the full original length, comparisons the shorter length, and used charges each examined byte. This is an interpreter budget, independent of host CPU time and model tokens.

The receipt contains ok, error, output, memory, fuel and calls. On failure the memory is unchanged and output is empty. Fuel and an ordered list of nonempty, terminated ASCII targets entered for interpretation remain. A recorded address alone cannot prove that a prior worker wrote the executed bytes, or that the call succeeded. Supply immutable bytes as memory and a list of integers as inputs. Run `python3 -m unittest test_loom` for the offline checks.
