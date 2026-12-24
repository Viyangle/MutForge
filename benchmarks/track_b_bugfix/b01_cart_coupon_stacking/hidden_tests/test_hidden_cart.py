from models import CartItem, Coupon
from pricing import calculate_total


def test_exact_min_spend_boundary():
    items = [CartItem("item", 100.0, 1)]
    coupons = [Coupon("EXACT", "fixed", 15.0, min_spend=100.0)]
    assert calculate_total(items, coupons) == 85.0


def test_percent_applied_before_fixed_regardless_of_input_order():
    items = [CartItem("item", 200.0, 1)]
    # Fixed passed before percent -> percent (20% -> 160) then fixed (-30 -> 130)
    coupons = [
        Coupon("OFF30", "fixed", 30.0, min_spend=100.0),
        Coupon("PCT20", "percent", 20.0, min_spend=100.0),
    ]
    assert calculate_total(items, coupons) == 130.0


def test_total_clamped_to_zero():
    items = [CartItem("item", 20.0, 1)]
    coupons = [Coupon("BIG", "fixed", 50.0, min_spend=0.0)]
    assert calculate_total(items, coupons) == 0.0
