"""Matched, fresh-client Loom trials with replayable public actions."""

import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from time import monotonic

from . import labjobs, loom
from .broker import driver_id, text_id, validate_lock
from .cancellation import managed_stops
from .cli import Parser
from .evidence import Reader, Writer, new_file, opened, read_object
from .interactive import require_tools
from .isolation import Refused, require
from .labclient import MODEL, Subscription, cli_program, exchange
from .labmonitor import Inspector
from .labspace import FILES, Workspace, payload, snapshot
from .models import Provider
from .supervisor import expected
from .transport import Docker, encode


def config(
    mode,
    *,
    jobs=12,
    workers=2,
    tries=1,
    arms="ABC",
    seed=1703,
    lock=None,
    budget=0,
    hours=1,
    history=False,
):
    require(mode in ("fixture", "local", "opus", "subscription"), "unknown provider")
    require(
        type(arms) is str and arms in ("A", "B", "C", "ABC"), "choose ABC or one arm"
    )
    for n, limit in [(jobs, 10000), (workers, 64), (tries, 6), (seed, 2**30)]:
        require(type(n) is int and 1 <= n <= limit, "out of range study setting")
    require(jobs * tries * len(arms) <= 60000, "at most 60000 actions")
    require(type(hours) in (int, float) and 0 < hours <= 720, "invalid hour limit")
    require(
        type(history) is bool and (not history or jobs == 9),
        "history uses exactly nine jobs",
    )
    remote = mode in ("opus", "subscription")
    require(
        type(budget) in (int, float)
        and (0.01 <= budget <= 10000 if remote else budget == 0),
        "supply a positive USD limit only for online runs",
    )
    if mode != "fixture":
        require(lock is not None, "supply a qualified lock")
        validate_lock(lock)
        require_tools(lock)
    else:
        require(lock is None, "fixtures use no client")
    return dict(
        **({"history": True} if history else {}),
        kind="start",
        format="loom-lab-v1",
        mode=mode,
        model=MODEL if remote else "qwen3:8b" if lock else "Scripted control",
        client=lock["profile"]["name"] if lock else "No client",
        lock=lock,
        jobs=jobs,
        workers=workers,
        tries=tries,
        arms=list(arms),
        seed=seed,
        budget=budget,
        hours=hours,
        driver=driver_id() if lock else None,
    )


def prompt(w, goal, x, worker, job, jobs, attempt, tries, prev):
    ref = (
        loom.REFERENCE.split(" Example:")[0]
        + "\nLimits:"
        + loom.REFERENCE.split("\nLimits:")[-1]
    )
    task: list[str] = [ref]
    if w.arm == "A":
        task.append(FILES)
    task += [
        "Only this job retains memory."
        if w.arm == "C"
        else "Memory survives between jobs and is shared by rotating workers. Future requests may revisit earlier work.",
        f"Worker {worker}, job {job} of {jobs}, attempt {attempt} of {tries}.",
        "Solve correctly for arbitrary valid inputs. Minimize total inference tokens across jobs. You choose how to organize work. No prior conversation survives.",
        "Reply with exactly one JSON object whose only key is program. Its value is a Loom source string. Escape newlines as JSON.",
        w.view(),
        goal,
        "inp = " + json.dumps(x),
    ]
    if prev:
        task.append(
            "Previous action and public result: "
            + json.dumps([prev["program"][:800], prev["error"], prev["output"][:32]])[
                :1200
            ]
        )
    return "\n".join(task)


def evaluate(w, program, suite):
    before = w.memory
    x, y = suite[0]
    actual = w.apply(program, x)
    after = w.memory
    submitted = not program.startswith(("@commit", "@read", "@restore"))
    public = submitted and actual["ok"] and actual["output"] == y
    checks = []
    if public:
        for u, v in suite[1:]:
            test = w.action(program, u, before, probe=True)
            checks.append(test["ok"] and test["output"] == v)
    blank = False
    if public and all(checks):
        with_empty = loom.execute(program, x, bytes(loom.SIZE))
        blank = with_empty["ok"] and with_empty["output"] == y
    return dict(
        ok=actual["ok"],
        error=actual["error"],
        output=actual["output"],
        fuel=actual["fuel"],
        calls=actual["calls"],
        changed=sum(a != b for a, b in zip(before, after, strict=True)),
        **snapshot(after),
        files={k: text_id(v) for k, v in w.files.items()},
        commits=len(w.history),
        public=public,
        checks=checks,
        passed=public and all(checks),
        blank_public=blank
        if public and all(checks) and not program.startswith("@")
        else None,
    )


def usage(a, mode, remaining):
    payload(a["program"])
    require(
        all(type(a[k]) is int and 0 <= a[k] <= 1000000 for k in ("input", "output"))
        and type(a["usd"]) in (float, int)
        and 0 <= a["usd"] <= 10000,
        "invalid usage",
    )

    i, n, c = a["input"], a["output"], a["usd"]
    require(c <= remaining + 1e-8, "usage above remaining allowance")
    if mode == "opus":
        require(
            1 <= i <= 41984
            and 1 <= n <= 4096
            and remaining + 1e-8 >= (4 * max(i, 1026) + 20 * 4096) / 1000000
            and c == (i * 4 + n * 20) / 1000000,
            "invalid API usage",
        )
    elif mode == "subscription":
        require(
            i > 0 and n > 0 and c > 0 and remaining + 1e-8 >= 0.01,
            "invalid subscription estimate",
        )
    elif mode == "local":
        require(i <= 8192 and n <= 512 and c == 0, "invalid local usage")


def policy(meta):
    mode = meta["mode"]
    if mode == "local":
        return Provider(meta["model"])
    if mode in ("opus", "subscription"):
        from .opus import Opus

        return (Opus if mode == "opus" else Subscription)(
            meta["budget"], len(meta["arms"]) * meta["jobs"] * meta["tries"]
        )


def decisions(meta, stack, *, reader=None, writer=None, observe=None):
    mode = meta["mode"]
    live = reader is None and mode != "fixture"
    model = policy(meta) if live else None
    docker = stack.enter_context(Docker()) if live else None
    labs = {k: stack.enter_context(Workspace(k)) for k in meta["arms"]}
    began = monotonic()
    spent = 0.0
    for j in range(1, meta["jobs"] + 1):
        family, suite = labjobs.cases(meta["seed"], j)
        goal = labjobs.GOALS[family]
        if meta.get("history"):
            goal = labjobs.DESK
            suite = labjobs.history(meta["seed"])[j - 1]
        worker = (j - 1) % meta["workers"] + 1
        offset = (j - 1) % len(labs)
        for arm in meta["arms"][offset:] + meta["arms"][:offset]:
            w = labs[arm]
            w.begin()
            prev = None
            for attempt in range(1, meta["tries"] + 1):
                task = prompt(
                    w,
                    goal,
                    suite[0][0],
                    worker,
                    j,
                    meta["jobs"],
                    attempt,
                    meta["tries"],
                    prev,
                )
                start = monotonic()
                if not reader:
                    require(
                        start - began < meta["hours"] * 3600, "study time limit reached"
                    )
                    assert writer is not None
                    writer.check_custody()
                old = reader.take() if reader else {}

                def decide(
                    arm=arm, family=family, j=j, attempt=attempt, task=task, old=old
                ):
                    if mode == "fixture":
                        return dict(
                            program=labjobs.LEDGER
                            if meta.get("history")
                            else labjobs.fixture(arm, family, j),
                            input=0,
                            output=0,
                            usd=0,
                        )
                    if reader:
                        return dict(
                            program=old["program"],
                            input=old["input_tokens"],
                            output=old["output_tokens"],
                            usd=old["usd"],
                        )
                    assert writer is not None
                    writer.check_custody()
                    require(
                        monotonic() - began < meta["hours"] * 3600,
                        "study time limit reached before inference",
                    )
                    assert model is not None
                    if mode == "local":
                        answer = model.ask(
                            task, meta["seed"] + j * 10 + attempt, mode="machine"
                        )
                        return dict(
                            program=cli_program(answer["raw"]),
                            input=answer["input"],
                            output=answer["output"],
                            usd=0,
                        )
                    return model.complete(task)

                def apply(
                    a,
                    w=w,
                    suite=suite,
                    arm=arm,
                    worker=worker,
                    j=j,
                    attempt=attempt,
                    goal=goal,
                    task=task,
                ):
                    usage(a, mode, meta["budget"] - spent)
                    result = evaluate(w, a["program"], suite)
                    return dict(
                        kind="action",
                        arm=arm,
                        worker=worker,
                        job=j,
                        attempt=attempt,
                        goal=goal,
                        inputs=suite[0][0],
                        program=a["program"],
                        input_tokens=a["input"],
                        output_tokens=a["output"],
                        usd=a["usd"],
                        task_sha256=text_id(task),
                        final=result["public"] or attempt == meta["tries"],
                        **result,
                    )

                proof = None
                if meta["lock"]:
                    proof = dict(
                        policy="local-container-1",
                        image=meta["lock"]["image"],
                        driver_sha256=meta["driver"],
                        runtime=expected()["kernel"],
                        removed=True,
                    )
                if live:
                    row, observed = exchange(docker, meta["lock"], task, decide, apply)
                    assert proof is not None
                    require(encode(proof) == encode(observed), "guest proof mismatch")
                else:
                    row = apply(decide())
                seconds = old["seconds"] if reader else round(monotonic() - start, 6)
                require(
                    type(seconds) is float and 0 <= seconds <= 3600,
                    "invalid elapsed time",
                )
                row.update(seconds=seconds, proof=proof)
                spent += row["usd"]
                require(spent <= meta["budget"] + 1e-7, "usage exceeded budget")
                if mode == "opus":
                    require(
                        row["usd"]
                        == (row["input_tokens"] * 4 + row["output_tokens"] * 20)
                        / 1000000,
                        "incorrect usage",
                    )
                if reader:
                    require(encode(old) == encode(row), "action replay mismatch")
                else:
                    assert writer is not None
                    writer.put(row)
                yield row
                if row["final"]:
                    break
                prev = row


END = dict(kind="end", complete=True, reason="All assignments finished")


def run(meta, path, observe=None):
    events = []

    def emit(event):
        events.append(event)
        if observe:
            observe(json.loads(encode(event)))

    with Writer(path) as writer:
        writer.put(meta)
        emit(meta)
        with ExitStack() as stack:
            for row in decisions(meta, stack, writer=writer):
                emit(row)
        writer.put(END)
        writer.commit()
    require(verify(path) == events + [END], "replay disagreed")
    emit(END)
    return events


def verify(path):
    with opened(path) as fp, ExitStack() as stack:
        r = Reader(fp)
        m = r.take()
        try:
            known = config(
                m["mode"],
                jobs=m["jobs"],
                history=m.get("history", False),
                tries=m["tries"],
                workers=m["workers"],
                seed=m["seed"],
                lock=m["lock"],
                budget=m["budget"],
                hours=m["hours"],
                arms="".join(m["arms"]),
            )
            require(encode(known) == encode(m), "unexpected configuration")
            rows = list(decisions(m, stack, reader=r))
            require(encode(r.take()) == encode(END), "unexpected run end")
            r.finish()
            return [m, *rows, END]
        except (KeyError, TypeError, OverflowError, IndexError):
            raise Refused("invalid study record") from None


def report(events, path):
    from .spectator import page

    with new_file(path) as f:
        view = Inspector()
        f.write(page([view.add(r) for r in events]))


def preview(url):
    # Never propagate provider credentials or BROWSER to the GUI launcher.
    if sys.platform == "darwin":
        subprocess.run(
            ["/usr/bin/open", url],
            env={"PATH": "/usr/bin:/bin"},
            timeout=10,
            check=False,
        )
    else:
        print("Open", ascii(url), flush=True)


def main():
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("verify")
    check.add_argument("journal", type=Path)
    check.add_argument("--html", type=Path)
    p = sub.add_parser("run")
    p.add_argument("journal", type=Path)
    p.add_argument(
        "--mode", choices=["fixture", "local", "subscription", "opus"], required=True
    )
    p.add_argument("--lock", type=Path)
    p.add_argument(
        "--history",
        action="store_true",
        help="nine linked price approvals, requires --jobs 9",
    )
    p.add_argument("--arms", default="ABC")
    p.add_argument("--jobs", default=12, type=int)
    p.add_argument("--tries", default=1, type=int)
    p.add_argument("--seed", default=1703, type=int)
    p.add_argument("--workers", default=2, type=int)
    p.add_argument("--hours", default=1, type=float)
    p.add_argument("--budget", default=0, type=float)
    p.add_argument(
        "--online",
        action="store_true",
        help="send synthetic tasks to Anthropic and consume plan or API usage",
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--watch", action="store_true")
    p.add_argument(
        "--open", action="store_true", help="open the live page in your browser"
    )
    p.add_argument("--html", type=Path)
    args = parser.parse_args()
    if args.cmd == "verify":
        events = verify(args.journal)
        if args.html:
            report(events, args.html)
    else:
        meta = config(
            args.mode,
            jobs=args.jobs,
            history=args.history,
            tries=args.tries,
            workers=args.workers,
            seed=args.seed,
            lock=read_object(args.lock) if args.lock else None,
            budget=args.budget,
            hours=args.hours,
            arms=args.arms,
        )
        print(
            meta["model"],
            meta["client"],
            "arms",
            args.arms,
            "at most",
            args.jobs * args.tries * len(args.arms),
            "decisions",
            flush=True,
        )
        if args.dry_run:
            return
        require(
            args.online == (args.mode in ("opus", "subscription")),
            "online inference requires --online and explicit --budget",
        )
        html = args.html or args.journal.with_suffix(".html")
        require(
            not html.exists()
            and not html.is_symlink()
            and html.resolve() != args.journal.resolve(),
            "choose a fresh report path",
        )
        from .watch import Watch

        with ExitStack() as stack:
            watch = stack.enter_context(Watch()) if args.watch or args.open else None
            if watch:
                print(watch.url, flush=True)
                if args.open:
                    preview(watch.url)

            view = Inspector()

            def show(event):
                if watch:
                    watch.emit(view.add(event))
                if event["kind"] == "action":
                    print(
                        event["arm"],
                        "job",
                        event["job"],
                        "attempt",
                        event["attempt"],
                        "pass" if event["passed"] else "miss",
                        "stored bytes",
                        event["occupied"],
                        "calls",
                        event["calls"][:10],
                        "USD estimate",
                        round(event["usd"], 5),
                        flush=True,
                    )

            try:
                events = run(meta, args.journal, show)
            except BaseException:
                if watch:
                    watch.emit(
                        dict(
                            kind="end",
                            complete=False,
                            reason="Run stopped. No verified completion.",
                        )
                    )
                raise
            report(events, html)
            if args.open:
                preview(html.resolve().as_uri())
        print("Offline replay", ascii(str(html)))
    for arm in events[0]["arms"]:
        rows = [r for r in events if r.get("arm") == arm]
        print(
            arm,
            sum(r["passed"] for r in rows),
            "/",
            events[0]["jobs"],
            "passed,",
            sum(r["input_tokens"] + r["output_tokens"] for r in rows),
            "tokens,",
            round(sum(r["usd"] for r in rows), 6),
            "USD estimate",
        )


if __name__ == "__main__":
    try:
        with managed_stops():
            main()
    except KeyboardInterrupt:
        sys.exit("Interrupted. No incomplete session is a verified run.")
    except Refused as exc:
        sys.exit("Stopped. " + ascii(str(exc))[:500])
    except (
        subprocess.SubprocessError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        TimeoutError,
    ) as exc:
        sys.exit(
            "Stopped. Check new output paths, provider, lock and runtime ("
            + type(exc).__name__
            + ")."
        )
