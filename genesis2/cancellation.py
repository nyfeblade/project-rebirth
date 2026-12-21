"""CLI stop requests with short protected ownership transitions."""

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
import signal


class _Stop:
    def __init__(self):
        self.depth = 0
        self.pending = None

    def __call__(self, number, frame):
        if self.depth and self.pending is None:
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
            if before in (signal.SIG_DFL, signal.default_int_handler):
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
