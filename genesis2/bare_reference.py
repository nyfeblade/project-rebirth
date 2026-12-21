"""Symbolic grammar shared by no-example streams and tool sessions."""

TOOL_LABEL = "Bare reference · no built-in examples"
EXPRESSION = """one prefix expression in printable ASCII. Separate tokens with spaces. Operands are expressions unless specified. Evaluation is left to right.
Values: signed 32-bit decimal integers, no leading zeroes. Arithmetic wraps. Zero is false. Tests return 1 or 0.
(+ a b) sum; (- a b) difference; (* a b) product; (/ a b) integer quotient toward zero; (% a b) remainder. Zero divisor faults.
(= a b) equal; (< a b) less; (> a b) greater.
(if c a b) evaluate only a if c is nonzero, otherwise b.
(do a ...) evaluate one or more in order and return last. (while c a) repeat a while c, return zero.
x0 through x255 read registers initially zero per execution. (set r a) assign literal register r and return a's value.
(size) input length. (in i) read zero-based input i. (out a) append one output integer and return it.
(get i) read persistent cell i, addresses 0 through 4095. (put i a) write an integer and return it.
(store i a) write unevaluated a as canonical ASCII and a zero terminator starting at i. Return i.
(call i) execute zero-terminated code from i and return its value, sharing registers, input, output and cells.
These are all operations. Per execution: 4096 source bytes, 1024 syntax nodes, expression depth 40, call depth 24, 256 output integers, 20000 fuel."""
REFERENCE = (
    "Return one JSON object with a single string field program. Its value is "
    + EXPRESSION
)
