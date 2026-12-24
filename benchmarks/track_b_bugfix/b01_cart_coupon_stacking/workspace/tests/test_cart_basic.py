from models import CartItem, Coupon
from pricing import calculate_total


def test_single_percent_coupon():
    items = [CartItem("book", 50.0, 3)]  # 150
    coupons = [Coupon("SAVE10", "percent", 10.0, min_spend=100.0)]
    assert calculate_total(items, coupons) == 135.0
