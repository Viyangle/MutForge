"""Cart and coupon data models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CartItem:
    sku: str
    unit_price: float
    qty: int = 1


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str  # "percent" | "fixed"
    value: float
    min_spend: float = 0.0
