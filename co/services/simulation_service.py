"""Stable simulation-service facade for future algorithm implementations."""
from typing import Any

from co.simulation import Environment, replay


class SimulationService:
    def create_environment(self, task: dict[str, Any], setup: dict[str, Any], strategy_version: str,
                           seed: int, **kwargs: Any) -> Environment:
        return Environment(task, setup, strategy_version, seed, **kwargs)

    def replay(self, record: dict[str, Any], actor: str) -> dict[str, Any]:
        return replay(record, actor)
