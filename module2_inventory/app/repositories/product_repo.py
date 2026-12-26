"""Truy cập bảng products. Chỉ chứa SQL, không chứa nghiệp vụ."""
import sqlite3
from typing import List, Optional

# Câu SQL con dùng chung cho 2 hàm đọc kho bên dưới.
# Tính số lượng đang bị giữ = tổng các phiếu HELD CHƯA hết hạn của sản phẩm.
# Phiếu hết hạn bị bỏ qua ngay trong câu truy vấn (lazy expiry),
# nên kể cả khi job dọn dẹp chưa chạy, hàng vẫn được "nhả" đúng lúc.
# COALESCE(..., 0): không có phiếu nào thì trả về 0 thay vì NULL.
_RESERVED_SUBQUERY = """
    COALESCE((SELECT SUM(r.quantity) FROM reservations r
              WHERE r.sku = p.sku AND r.status = 'HELD' AND r.expired_at > :now), 0)
"""


# Đọc TẤT CẢ sản phẩm, kèm cột reserved (số đang bị giữ), sắp xếp theo mã sku.
# now là giờ hiện tại, dùng để biết phiếu nào còn hạn.
# fetchall(): lấy mọi dòng, trả về danh sách.
def list_with_availability(conn: sqlite3.Connection, now: str) -> List[sqlite3.Row]:
    sql = f"""
        SELECT p.sku, p.name, p.stock, p.base_price, {_RESERVED_SUBQUERY} AS reserved
        FROM products p ORDER BY p.sku
    """
    return conn.execute(sql, {"now": now}).fetchall()


# Đọc 1 sản phẩm theo mã sku, kèm cột reserved (số đang bị giữ).
# fetchone(): lấy 1 dòng, không tìm thấy thì trả về None.
# Được dùng khi xem 1 sản phẩm, báo giá và kiểm tra còn hàng trước khi giữ.
def get_with_availability(conn: sqlite3.Connection, sku: str, now: str) -> Optional[sqlite3.Row]:
    sql = f"""
        SELECT p.sku, p.name, p.stock, p.base_price, {_RESERVED_SUBQUERY} AS reserved
        FROM products p WHERE p.sku = :sku
    """
    return conn.execute(sql, {"now": now, "sku": sku}).fetchone()


# Trừ tồn kho gốc (stock) của 1 sản phẩm theo số lượng đã bán.
# Chỉ hàm confirm_payment gọi hàm này, sau khi khách đã thanh toán.
# Dấu ? là chỗ điền giá trị an toàn, tránh chèn mã SQL độc hại (SQL injection).
def decrease_stock(conn: sqlite3.Connection, sku: str, quantity: int) -> None:
    """Chỉ gọi khi reservation đã được THANH TOÁN -> lúc này mới trừ tồn kho gốc."""
    conn.execute("UPDATE products SET stock = stock - ? WHERE sku = ?", (quantity, sku))