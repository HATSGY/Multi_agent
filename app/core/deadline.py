"""How long the running agent has left, so its network calls give up before it does."""
import time
from contextlib import contextmanager
from contextvars import ContextVar

_END: ContextVar[float | None] = ContextVar("deadline", default=None)
MARGIN = 2.0  # seconds kept back to finish after a call returns


@contextmanager
def within(seconds: float):
    token = _END.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _END.reset(token)


def remaining(longest: float) -> float:
    """A timeout for one call: at most `longest`, and inside the agent's limit."""
    end = _END.get()
    if end is None:
        return longest
    left = end - time.monotonic() - MARGIN
    if left <= 0:
        raise TimeoutError("No time left for another network call")
    return min(longest, left)
