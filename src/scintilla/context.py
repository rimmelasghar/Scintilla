"""Request-scoped state shared between middleware and the tool runner.

Holds only what one request needs and nothing beyond its lifetime
(ARCHITECTURE.md §9). The tool runner reads the decision here as a backstop:
a tool refuses to run unless the authorization middleware allowed it.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field

from scintilla.auth.principal import Principal
from scintilla.policy.models import Decision


@dataclass(slots=True)
class RequestState:
    correlation_id: str
    principal: Principal | None = None
    tool_name: str | None = None
    decision: Decision | None = None
    resource_count: int = 0
    notes: dict[str, str] = field(default_factory=dict)


_state: ContextVar[RequestState | None] = ContextVar("scintilla_request_state", default=None)


def current_state() -> RequestState | None:
    return _state.get()


def set_state(state: RequestState | None) -> object:
    return _state.set(state)


def reset_state(token: object) -> None:
    _state.reset(token)  # type: ignore[arg-type]  # token is the Token from set_state
