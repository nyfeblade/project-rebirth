"""Run on a Mac with a built guest. Uses only disposable VMs, no model requests."""

import json
import sqlite3
import sys
from pathlib import Path

from genesis2.rawc import assess
from genesis2.rawvm import RAM, Guest


def verify(root):
    src = """int run(const int *a,int n,int *b,unsigned char *m,const unsigned char *p,int t){
        if(!t){for(int i=0;i<65536;i++)m[i]=i%256;return 0;}
        int e=0;
        for(int i=0;i<65536;i++)if(m[i]!=i%256||p[i]!=m[i])e++;
        b[0]=e;b[1]=p[65536];b[2]=p[81920];return 3;
    }"""
    with Guest(root) as guest:
        err, code = guest.compile(src)
        assert not err, err
        err, _out, m = guest.run([])
        assert not err and m == bytes(range(256)) * 256
    with Guest(root) as guest:
        guest.append(m, src, code)
        assert not guest.compile(src)[0]
        assert guest.run([1])[:2] == ("", [0, ord("i"), code[0]])
        assert guest.compile("#include <stdio.h>")[0]
        for bad in [
            "int run(){for(;;){}}",
            'int run(){__asm__ volatile("svc 0");return 0;}',
            "int run(){return 9999;}",
        ]:
            assert not guest.compile(bad)[0]
            assert guest.run([1])[0]
        assert not guest.compile(src)[0]
        assert guest.run([1])[:2] == ("", [0, ord("i"), code[0]])
    print(
        "Archive, cold restart, fault recovery, output limit and execution controls passed"
    )
    if not (root / "world.sqlite").exists():
        return
    db = sqlite3.connect((root / "world.sqlite").as_uri() + "?mode=ro", uri=True)
    rows = db.execute("SELECT * FROM history ORDER BY id LIMIT 12").fetchall()
    with Guest(root) as guest:
        mem = bytes(RAM)
        for i, m, b, r in rows:
            event = json.loads(r)
            if event["program"]:
                restored, code, checks = assess(
                    guest, event["program"], mem, event["job"], "separate-replay"
                )
                assert restored == m and b == code
                print("Submission", i, "fresh checks", checks["checks"])
            guest.append(m, event["program"], b)
            mem = m


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
