"""Cart pricing calculator."""

from __future__ import annotations

from models import CartItem, Coupon


def calculate_subtotal(items: list[CartItem]) -> float:
    return sum(item.unit_price * item.qty for item in items)


def calculate_total(items: list[CartItem], coupons: list[Coupon]) -> float:
    subtotal = calculate_subtotal(items)
    total = subtotal
    for c in coupons:
        if subtotal > c.min_spend:
            if c.kind == "percent":
                total = total * (1.0 - c.value / 100.0)
            elif c.kind == "fixed":
                total = total - c.value
    return round(total, 2)
