"""
Idempotent Payment Service.

Mỗi Idempotency-Key có đúng một dòng trong processed_payments. Dòng này và việc trừ tiền
nằm trong CÙNG MỘT giao dịch DB: hoặc có cả hai, hoặc không có gì.

    SUCCESS ──(Kho báo phiếu giữ hàng đã mất)──> REFUNDED
    DECLINED  không đủ tiền, chưa trừ đồng nào
    VOIDED    phiếu giữ hàng hết hạn trước khi trừ tiền -> cấm trừ tiền cho mã này
"""
import logging
import sqlite3

from app.database import read_tx, write_tx

log = logging.getLogger("payment")


def get(key: str):
    with read_tx() as conn:
        return conn.execute("SELECT * FROM processed_payments WHERE idempotency_key = ?", (key,)).fetchone()


def _insert(conn, key: str, account_id: str, amount: int, status: str) -> None:
    conn.execute(
        "INSERT INTO processed_payments(idempotency_key, account_id, amount, status) VALUES (?, ?, ?, ?)",
        (key, account_id, amount, status))


def charge(key: str, account_id: str, amount: int, force_decline: bool = False):
    """Trừ tiền đúng một lần. Trả về (payment, duplicate)."""
    try:
        with write_tx() as conn:
            # INSERT trước: mã đã tồn tại thì cột UNIQUE báo lỗi, không chạy tới lệnh trừ tiền.
            _insert(conn, key, account_id, amount, "SUCCESS")
            paid = 0 if force_decline else conn.execute(
                "UPDATE accounts SET balance = balance - ? WHERE id = ? AND balance >= ?",
                (amount, account_id, amount)).rowcount
            if not paid:
                conn.execute("UPDATE processed_payments SET status = 'DECLINED' WHERE idempotency_key = ?", (key,))
    except sqlite3.IntegrityError:
        payment = get(key)
        if payment is None:  # lỗi ràng buộc khác, không phải trùng mã
            raise
        log.info("%s ĐÃ XỬ LÝ trước đó (%s) -> BỎ QUA lệnh trừ tiền", key, payment["status"])
        return payment, True
    log.info("%s %s %s VND (%s)", key, "TRỪ TIỀN" if paid else "TỪ CHỐI trừ", amount, account_id)
    return get(key), False


def void(key: str, account_id: str):
    """Khoá mã này lại, không cho trừ tiền nữa. Nếu đã có quyết định trước thì giữ nguyên."""
    try:
        with write_tx() as conn:
            _insert(conn, key, account_id, 0, "VOIDED")
    except sqlite3.IntegrityError:
        pass
    return get(key)


def refund(key: str) -> None:
    """Giao dịch bù (Saga). Gọi nhiều lần chỉ hoàn tiền một lần."""
    with write_tx() as conn:
        changed = conn.execute(
            "UPDATE processed_payments SET status = 'REFUNDED' WHERE idempotency_key = ? AND status = 'SUCCESS'",
            (key,)).rowcount
        if changed:
            conn.execute(
                """UPDATE accounts SET balance = balance + p.amount FROM processed_payments p
                   WHERE p.idempotency_key = ? AND accounts.id = p.account_id""", (key,))
            log.info("%s HOÀN TIỀN", key)


def list_payments() -> list:
    with read_tx() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM processed_payments ORDER BY rowid DESC LIMIT 50")]


def get_account(account_id: str):
    with read_tx() as conn:
        return conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
