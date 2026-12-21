"""Interactive text mock, no side effects. Pipe commands or use a terminal."""
menus = {
    "setup":"Check package integrity → create local pinned image → show identity",
    "doctor":"Docker / local socket · model / pinned · mounts / none · preflight only",
    "qualify":"Profile / claude · synthetic stream passed · live disabled unless selected",
    "run":"Trial 001   world 1   worker 2   turn 3\ncommitted 6 cells   output [7]   inherited calls 1",
    "resume":"Validated parent 001 → new independent trial 002",
    "inspect":"world 1   address 64   agent code   (+ (in 0) 1)\nwriter 1   calls 2",
    "verify":"Offline replay matched   2 workers   3 transactions",
    "compare":"arm       solved    tokens    seconds    inherited calls\nempty       1/3       1900       12.0      0\ninherit     2/3       1620       10.1      1",
    "export":"New local file only · cells and provenance · never run guest text on host",
    "mcp":"stdio · external client · guest-only isolation · no harness guarantee",
    "cleanup":"List owned resources → remove by validated id → verify absence",
    "error":"Stopped before client start · unexpected mount · inspect local engine policy",
}
print("Genesis 2   PREVIEW ONLY   simulated data")
print("   ".join(menus),"  quit")
while True:
    try:
        command=input("preview > ").strip()
    except EOFError:
        break
    if command=="quit":
        break
    print(menus.get(command,menus["error"]))
