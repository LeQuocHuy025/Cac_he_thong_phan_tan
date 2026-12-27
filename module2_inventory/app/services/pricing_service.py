"""
Pricing Service: tính giá bán.

Quy tắc mẫu (dễ giải thích khi demo):
- Giá gốc lấy từ bảng products.base_price
- Chiết khấu theo số lượng: >=5 sp giảm 5%, >=10 sp giảm 10%
Giá được "chốt" (snapshot) vào reservation để Module 3 thu đúng số tiền
kể cả khi giá gốc thay đổi sau đó.
"""
from app.database import read_tx
from app.repositories import product_repo
from app.utils import now_str

DISCOUNT_TIERS = [(10, 10.0), (5, 5.0)]  # (số lượng tối thiểu, % giảm)


class ProductNotFound(Exception):
    pass


# Tìm % giảm giá theo số lượng mua
def discount_for(quantity: int) -> float:
    for min_qty, percent in DISCOUNT_TIERS:
        if quantity >= min_qty:
            return percent
    return 0.0


# Tính đơn giá sau giảm và tổng tiền
def calculate(base_price: float, quantity: int) -> dict:
    percent = discount_for(quantity)
    unit_price = round(base_price * (1 - percent / 100), 2)
    return {
        "unit_price": unit_price,
        "discount_percent": percent,
        "total_price": round(unit_price * quantity, 2),
    }


# Báo giá 1 sản phẩm theo mã sku, không có thì báo lỗi ProductNotFound
def quote(sku: str, quantity: int) -> dict:
    with read_tx() as conn:
        row = product_repo.get_with_availability(conn, sku, now_str())
    if row is None:
        raise ProductNotFound(sku)
    return {"sku": sku, "quantity": quantity, **calculate(row["base_price"], quantity)}
