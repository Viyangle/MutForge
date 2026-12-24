"""In-memory tenant quota state records."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TenantRecord:
    used: int = 0
    window_start: float = 0.0
    window_end: float = 0.0


class QuotaStore:
    def __init__(self) -> None:
        self._records: dict[str, TenantRecord] = {}

    def get(self, tenant: str) -> TenantRecord | None:
        return self._records.get(tenant)

    def put(self, tenant: str, record: TenantRecord) -> None:
        self._records[tenant] = record
