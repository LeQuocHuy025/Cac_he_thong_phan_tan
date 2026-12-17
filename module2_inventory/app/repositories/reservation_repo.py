"""Truy cập bảng reservations (soft-state cache)."""
import sqlite3
from typing import Optional


def insert(conn: sqlite3.Connection, r: dict) -> None:
    conn.execute(
        """INSERT INTO reservations
           (id, sku, quantity, unit_price, total_price, status, order_id, created_at, expired_at)
           VALUES (:id, :sku, :quantity, :unit_price, :total_price, :status, :order_id, :created_at, :expired_at)""",
        r,
    )


def get(conn: sqlite3.Connection, reservation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()


def get_by_order(conn: sqlite3.Connection, order_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM reservations WHERE order_id = ?", (order_id,)).fetchone()


def mark_paid(conn: sqlite3.Connection, reservation_id: str, paid_at: str) -> None:
    conn.execute(
        "UPDATE reservations SET status = 'PAID', paid_at = ? WHERE id = ?", (paid_at, reservation_id)
    )


def mark_status(conn: sqlite3.Connection, reservation_id: str, status: str) -> None:
    conn.execute("UPDATE reservations SET status = ? WHERE id = ?", (status, reservation_id))


def expire_overdue(conn: sqlite3.Connection, now: str) -> int:
    """Chuyển HELD đã quá hạn -> EXPIRED. Trả về số dòng bị nhả."""
    cur = conn.execute(
        "UPDATE reservations SET status = 'EXPIRED' WHERE status = 'HELD' AND expired_at <= ?", (now,)
    )
    return cur.rowcount
