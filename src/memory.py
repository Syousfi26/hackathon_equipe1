"""Mémoire globale partagée par les outils (reprise du projet QDD)."""

from typing import Any


class Memory:
    """Stockage d'objets (DataFrames, résultats...) accessibles par leur nom."""

    def __init__(self) -> None:
        self._store: dict[str, Any] = {}

    def set(self, name: str, value: Any) -> None:
        self._store[name] = value

    def get(self, name: str) -> Any:
        if name not in self._store:
            raise KeyError(
                f"Object '{name}' not found in memory. "
                f"Available objects: {list(self._store.keys())}"
            )
        return self._store[name]

    def exists(self, name: str) -> bool:
        return name in self._store

    def list_objects(self) -> list[str]:
        return list(self._store.keys())

    def clear(self) -> None:
        self._store.clear()


MEMORY = Memory()
