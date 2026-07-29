from __future__ import annotations

from collections.abc import Iterable

from .base import Connector, ConnectorDisabled


class ConnectorRegistry:
    def __init__(self, connectors: Iterable[Connector] = ()) -> None:
        self._connectors: dict[str, Connector] = {}
        for connector in connectors:
            self.register(connector)

    def register(self, connector: Connector) -> Connector:
        key = getattr(connector, "key", "")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("connector key is required")
        key = key.strip()
        if key in self._connectors:
            raise ValueError(f'duplicate connector key: "{key}"')
        self._connectors[key] = connector
        return connector

    def all_connectors(self) -> tuple[Connector, ...]:
        return self.enabled_connectors()

    def registered_connectors(self) -> tuple[Connector, ...]:
        return tuple(self._connectors.values())

    def enabled_connectors(self) -> tuple[Connector, ...]:
        return tuple(
            connector
            for connector in self._connectors.values()
            if self._is_enabled_and_compliant(connector)
        )

    def get(self, key: str) -> Connector:
        connector = self._connectors.get(key)
        if connector is None:
            raise KeyError(key)
        if not self._is_enabled_and_compliant(connector):
            raise ConnectorDisabled(
                f'connector "{key}" is disabled or disallows automated access'
            )
        return connector

    def close(self) -> None:
        first_error = None
        for connector in self._connectors.values():
            close = getattr(connector, "close", None)
            if not callable(close):
                continue
            try:
                close()
            except Exception as exc:
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise first_error

    @staticmethod
    def _is_enabled_and_compliant(connector: Connector) -> bool:
        compliance = getattr(connector, "compliance", None)
        return bool(
            getattr(connector, "enabled", False)
            and compliance is not None
            and compliance.allows_automated_access
        )


registry = ConnectorRegistry()
