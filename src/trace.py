"""Trace d'exécution d'une question : appels d'outils, sources, consommation LLM.

Un outil peut déclarer une source consultée avec :

    from src.trace import add_source
    add_source("https://recherche-entreprises.api.gouv.fr/search?q=...")

Les sources remontent automatiquement dans le champ `sources` de la réponse.
"""

from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass
class Trace:
    tool_calls: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    usage: dict = field(
        default_factory=lambda: {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    )
    started: float = field(default_factory=time.perf_counter)

    def add_source(self, source: str) -> None:
        if source and source not in self.sources:
            self.sources.append(source)

    def add_usage(self, usage) -> None:
        self.usage["llm_calls"] += 1
        if usage is not None:
            self.usage["prompt_tokens"] += getattr(usage, "prompt_tokens", 0) or 0
            self.usage["completion_tokens"] += getattr(usage, "completion_tokens", 0) or 0

    @property
    def elapsed(self) -> float:
        return round(time.perf_counter() - self.started, 3)


_CURRENT: contextvars.ContextVar[Trace | None] = contextvars.ContextVar("trace", default=None)


def current() -> Trace | None:
    return _CURRENT.get()


def add_source(source: str) -> None:
    trace = current()
    if trace is not None:
        trace.add_source(source)


@contextmanager
def tracing():
    trace = Trace()
    token = _CURRENT.set(trace)
    try:
        yield trace
    finally:
        _CURRENT.reset(token)
