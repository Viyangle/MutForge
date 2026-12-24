"""Multi-tenant quota enforcement logic."""

from __future__ import annotations

from storage import QuotaStore, TenantRecord


class QuotaManager:
    def __init__(self, limit: int, window_seconds: float, store: QuotaStore | None = None) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.store = store or QuotaStore()

    def _get_or_rollover(self, tenant: str, now: float) -> TenantRecord:
        rec = self.store.get(tenant)
        if rec is None:
            rec = TenantRecord(used=0, window_start=now, window_end=now + self.window_seconds)
            self.store.put(tenant, rec)
            return rec
        if now > rec.window_end:
            rec.used = 0
            rec.window_start = now
            rec.window_end = now + self.window_seconds
        return rec

    def consume(self, tenant: str, amount: int, now: float) -> bool:
        rec = self._get_or_rollover(tenant, now)
        if rec.used + amount >= self.limit:
            return False
        rec.used += amount
        return True

    def refund(self, tenant: str, amount: int, now: float) -> int:
        rec = self._get_or_rollover(tenant, now)
        rec.used -= amount
        return rec.used

    def remaining(self, tenant: str, now: float) -> int:
        rec = self._get_or_rollover(tenant, now)
        return max(0, self.limit - rec.used)
