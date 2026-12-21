"""CLI stop requests with short protected ownership transitions."""

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
import signal


class _Stop:
    def __init__(self):
        self.depth = 0
        self.pending = None
        self.received = False

    def __call__(self, number, frame):
        first = not self.received
        self.received = True
        if self.depth and first:
            self.pending = number
            return
        raise KeyboardInterrupt(signal.Signals(number).name)


_active: ContextVar[_Stop | None] = ContextVar("cli_stop", default=None)


@contextmanager
def managed_stops():
    """Install for CLI duration only. Honor caller-installed handlers."""
    stop = _Stop()
    with ExitStack() as scope:
        scope.callback(_active.reset, _active.set(stop))
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            before = signal.getsignal(sig)
            if before is signal.SIG_DFL or (
                sig == signal.SIGINT and before is signal.default_int_handler
            ):
                scope.callback(signal.signal, sig, before)
                signal.signal(sig, stop)
        yield


@contextmanager
def ownership_transition():
    """Defer one CLI stop. A second stop can still interrupt cleanup."""
    stop = _active.get()
    if stop is None:
        yield
        return
    stop.depth += 1
    try:
        yield
    finally:
        stop.depth -= 1
        if not stop.depth:
            pending, stop.pending = stop.pending, None
        else:
            pending = None
    # If the transition failed, propagate its own actionable error instead.
    if pending is not None:
        raise KeyboardInterrupt(signal.Signals(pending).name)
