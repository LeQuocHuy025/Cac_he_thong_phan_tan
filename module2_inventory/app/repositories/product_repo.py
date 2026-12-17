"""Truy cập bảng products. Chỉ chứa SQL, không chứa nghiệp vụ."""
import sqlite3
from typing import List, Optional

# Số lượng đang bị giữ = tổng các reservation HELD CHƯA hết hạn.
# Reservation hết hạn bị bỏ qua ngay trong câu truy vấn (lazy expiry),
# nên kể cả khi job dọn dẹp chưa chạy, hàng vẫn được "nhả" đúng lúc.
_RESERVED_SUBQUERY = """
    COALESCE((SELECT SUM(r.quantity) FROM reservations r
              WHERE r.sku = p.sku AND r.status = 'HELD' AND r.expired_at > :now), 0)
"""


def list_with_availability(conn: sqlite3.Connection, now: str) -> List[sqlite3.Row]:
    sql = f"""
        SELECT p.sku, p.name, p.stock, p.base_price, {_RESERVED_SUBQUERY} AS reserved
        FROM products p ORDER BY p.sku
    """
    return conn.execute(sql, {"now": now}).fetchall()


def get_with_availability(conn: sqlite3.Connection, sku: str, now: str) -> Optional[sqlite3.Row]:
    sql = f"""
        SELECT p.sku, p.name, p.stock, p.base_price, {_RESERVED_SUBQUERY} AS reserved
        FROM products p WHERE p.sku = :sku
    """
    return conn.execute(sql, {"now": now, "sku": sku}).fetchone()


def decrease_stock(conn: sqlite3.Connection, sku: str, quantity: int) -> None:
    """Chỉ gọi khi reservation đã được THANH TOÁN -> lúc này mới trừ tồn kho gốc."""
    conn.execute("UPDATE products SET stock = stock - ? WHERE sku = ?", (quantity, sku))
