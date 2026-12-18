"""Per-request timings without recording customer text or query parameters."""

import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class Timing:
    route: str = "llm"
    llm_ms: list[float] = field(default_factory=list)
    embedding_ms: list[float] = field(default_factory=list)
    tool_ms: list[float] = field(default_factory=list)
    db_ms: list[float] = field(default_factory=list)
    connection_acquire_ms: float | None = None


current_timing: ContextVar[Timing | None] = ContextVar("chat_timing", default=None)


@contextmanager
def measure(kind: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        timing = current_timing.get()
        if timing is not None:
            getattr(timing, f"{kind}_ms").append(round((time.perf_counter() - started) * 1000, 1))
