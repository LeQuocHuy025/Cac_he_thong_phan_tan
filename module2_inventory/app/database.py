"""
Tầng kết nối Database (SQLite dùng chung giữa các bản sao).

- Mỗi request mở 1 kết nối mới và đóng ngay -> server không giữ trạng thái.
- WAL mode cho phép nhiều tiến trình đọc song song trong khi 1 tiến trình ghi.
- Ghi dùng BEGIN IMMEDIATE: lấy khoá ghi của DB ngay đầu giao dịch, nên
  hai bản sao 5001/5002 không thể cùng "kiểm tra rồi giữ hàng" một lúc
  -> tránh oversell (race condition check-then-act).
"""
import os
import sqlite3
import time
from contextlib import contextmanager

from app.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    sku         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    stock       INTEGER NOT NULL CHECK (stock >= 0),   -- tồn kho vật lý (gốc)
    base_price  REAL NOT NULL CHECK (base_price >= 0)
);

CREATE TABLE IF NOT EXISTS reservations (
    id          TEXT PRIMARY KEY,
    sku         TEXT NOT NULL REFERENCES products(sku),
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    unit_price  REAL NOT NULL,
    total_price REAL NOT NULL,
    status      TEXT NOT NULL,        -- HELD | PAID | EXPIRED | CANCELLED
    order_id    TEXT,                 -- mã đơn do Module 3 gửi (tuỳ chọn)
    created_at  TEXT NOT NULL,
    expired_at  TEXT NOT NULL,        -- TTL của soft-state
    paid_at     TEXT
);

CREATE INDEX IF NOT EXISTS idx_res_active ON reservations(sku, status, expired_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_res_order ON reservations(order_id) WHERE order_id IS NOT NULL;
"""

SEED_PRODUCTS = [
    ("SP001", "Ban phim co", 10, 500000),
    ("SP002", "Chuot khong day", 20, 250000),
    ("SP003", "Tai nghe", 5, 800000),
    ("SP004", "iPhone (hang hiem)", 1, 20000000),
]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000;")  # đợi tối đa 10s nếu bản sao kia đang giữ khoá
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def read_tx():
    """Kết nối chỉ đọc, đóng ngay sau khi dùng."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_tx():
    """Giao dịch ghi có khoá ngay từ đầu (BEGIN IMMEDIATE)."""
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Tạo bảng + dữ liệu mẫu. An toàn khi 2 bản sao cùng gọi."""
    os.makedirs(os.path.dirname(settings.DB_PATH), exist_ok=True)
    # 2 bản sao có thể khởi động cùng lúc trên DB mới -> thử lại vài lần nếu DB đang bị khoá.
    for attempt in range(40):
        conn = get_connection()
        try:
            conn.execute("PRAGMA journal_mode=WAL;")  # lưu vĩnh viễn trong file DB, chỉ cần đặt 1 lần
            conn.executescript(SCHEMA)  # CREATE ... IF NOT EXISTS: chạy lại nhiều lần vẫn an toàn
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == 39:
                raise
            time.sleep(0.25)
        finally:
            conn.close()
    with write_tx() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO products(sku, name, stock, base_price) VALUES (?, ?, ?, ?)",
            SEED_PRODUCTS,
        )
