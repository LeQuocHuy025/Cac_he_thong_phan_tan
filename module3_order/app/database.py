"""
SQLite của Module 3.

processed_payments là bảng quan trọng nhất: cột idempotency_key là khoá duy nhất, nên
mỗi mã UUID chỉ có thể có ĐÚNG MỘT quyết định thanh toán, dù bao nhiêu request đến cùng lúc.
"""
import os
import sqlite3
import time
from contextlib import contextmanager

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id       TEXT PRIMARY KEY,
    balance  INTEGER NOT NULL CHECK (balance >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    idempotency_key TEXT PRIMARY KEY,
    sku             TEXT NOT NULL,
    quantity        INTEGER NOT NULL,
    account_id      TEXT NOT NULL REFERENCES accounts(id),
    reservation_id  TEXT,
    status          TEXT NOT NULL,   -- PENDING | RESERVED | COMPLETED | PAYMENT_FAILED | EXPIRED | REFUNDED
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS processed_payments (
    idempotency_key TEXT NOT NULL UNIQUE,
    account_id      TEXT NOT NULL REFERENCES accounts(id),
    amount          INTEGER NOT NULL,
    status          TEXT NOT NULL,   -- SUCCESS | DECLINED | VOIDED | REFUNDED
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# KH002 cố tình ít tiền để demo thanh toán thất bại
SEED_ACCOUNTS = [("KH001", 100_000_000), ("KH002", 100_000)]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def read_tx():
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_tx():
    """BEGIN IMMEDIATE lấy khoá ghi ngay từ đầu; có lỗi thì ROLLBACK toàn bộ."""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def init_db() -> None:
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    for attempt in range(40):  # 2 bản sao có thể cùng khởi tạo DB mới
        try:
            with read_tx() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(SCHEMA)
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == 39:
                raise
            time.sleep(0.25)
    with write_tx() as conn:
        conn.executemany("INSERT OR IGNORE INTO accounts(id, balance) VALUES (?, ?)", SEED_ACCOUNTS)
