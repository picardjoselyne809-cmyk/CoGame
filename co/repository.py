"""Stable persistence boundary used by application services."""
from typing import Any, ContextManager, Protocol


class Repository(Protocol):
    def connection(self) -> ContextManager[Any]: ...
