"""
Order Orchestrator (tầng giữa): giữ hàng -> trừ tiền -> xác nhận với Kho.

Không có khoá phân tán. An toàn khi retry và khi nhiều request cùng mã chạy song song vì
từng bước đều luỹ đẳng: reserve (theo order_id), charge (theo UNIQUE key), confirm, cancel, refund.
Retry chỉ đơn giản là chạy lại từ đầu, bước nào xong rồi thì không có tác dụng thêm.
"""
import logging

from app import config, inventory_client, payment_service
from app.database import read_tx, write_tx
from app.inventory_client import InventoryRejected, InventoryUnavailable

log = logging.getLogger("order")

# Trạng thái cuối của đơn -> (HTTP status, thông báo). Retry cùng mã nhận lại đúng kết quả này.
FAILED = {
    "PAYMENT_FAILED": (402, "Thanh toán thất bại, đã huỷ giữ hàng. Muốn mua lại hãy dùng mã UUID mới."),
    "EXPIRED": (410, "Phiếu giữ hàng đã hết hạn, chưa trừ tiền. Muốn mua lại hãy dùng mã UUID mới."),
    "REFUNDED": (410, "Phiếu giữ hàng hết hạn trước khi xác nhận, đã hoàn tiền. Hãy dùng mã UUID mới."),
}


class CheckoutError(Exception):
    def __init__(self, status_code: int, error: str, message: str, **extra):
        super().__init__(message)
        self.status_code = status_code
        self.body = {"status": "FAILED", "error": error, "message": message, **extra,
                     "served_by": config.INSTANCE_ID}


def get_order(key: str):
    with read_tx() as conn:
        return conn.execute("SELECT * FROM orders WHERE idempotency_key = ?", (key,)).fetchone()


def _get_or_create_order(key: str, sku: str, quantity: int, account_id: str):
    with write_tx() as conn:
        conn.execute(
            """INSERT INTO orders(idempotency_key, sku, quantity, account_id, status)
               VALUES (?, ?, ?, ?, 'PENDING') ON CONFLICT DO NOTHING""", (key, sku, quantity, account_id))
    order = get_order(key)
    if (order["sku"], order["quantity"], order["account_id"]) != (sku, quantity, account_id):
        raise CheckoutError(422, "IdempotencyKeyReused", "Mã UUID này đã dùng cho một đơn có nội dung khác")
    return order


def _set_reserved(key: str, reservation_id: str) -> None:
    with write_tx() as conn:
        conn.execute("""UPDATE orders SET reservation_id = ?, status = 'RESERVED'
                        WHERE idempotency_key = ? AND status = 'PENDING'""", (reservation_id, key))


def _finish(key: str, status: str) -> None:
    """Ghi trạng thái cuối. Đơn đã kết thúc rồi thì không đổi nữa."""
    with write_tx() as conn:
        changed = conn.execute("""UPDATE orders SET status = ? WHERE idempotency_key = ?
                                  AND status IN ('PENDING', 'RESERVED')""", (status, key)).rowcount
    if changed:
        log.info("%s -> %s", key, status)


def checkout(key: str, sku: str, quantity: int, account_id: str, *, fail_payment: bool = False,
             crash_after_reserve: bool = False, crash_after_charge: bool = False) -> dict:
    if payment_service.get_account(account_id) is None:
        raise CheckoutError(404, "AccountNotFound", f"Không có tài khoản {account_id}")
    order = _get_or_create_order(key, sku, quantity, account_id)
    if order["status"] == "COMPLETED" or order["status"] in FAILED:
        log.info("%s trùng mã, đơn đã %s -> trả kết quả cũ, không trừ tiền", key, order["status"])
        return _result(key, duplicate=True)

    payment, duplicate = payment_service.get(key), True
    if payment is None:
        payment, duplicate = _reserve_and_charge(key, sku, quantity, account_id, fail_payment, crash_after_reserve)
        if crash_after_charge and not duplicate:
            raise CheckoutError(503, "SimulatedCrash", "Giả lập sập sau khi trừ tiền, chưa xác nhận với Kho")
    try:
        settle(key)
    except InventoryUnavailable as exc:
        log.warning("%s đã trừ tiền nhưng Kho không phản hồi (%s), sẽ tự xác nhận lại", key, exc)
        raise CheckoutError(503, "InventoryUnavailable",
                            "Đã ghi nhận thanh toán nhưng Kho chưa phản hồi. Hệ thống tự xử lý tiếp; "
                            "gửi lại cùng mã UUID sẽ không bị trừ tiền lần hai.")
    return _result(key, duplicate)


def _reserve_and_charge(key, sku, quantity, account_id, fail_payment, crash_after_reserve):
    try:
        res = inventory_client.reserve(key, sku, quantity)
    except InventoryUnavailable as exc:
        log.warning("%s không giữ được hàng, Kho không phản hồi (%s)", key, exc)
        raise CheckoutError(503, "InventoryUnavailable",
                            "Kho không phản hồi, chưa trừ tiền. Hãy gửi lại cùng mã UUID.")
    except InventoryRejected as exc:
        log.info("%s Kho từ chối: %s", key, exc)
        raise CheckoutError(exc.status_code, exc.code, str(exc))

    _set_reserved(key, res["reservation_id"])
    log.info("%s đã giữ hàng, phiếu %s %s (%s)", key, res["reservation_id"], res["status"], res.get("served_by"))
    if crash_after_reserve:
        raise CheckoutError(503, "SimulatedCrash", "Giả lập sập sau khi giữ hàng, chưa trừ tiền",
                            reservation_id=res["reservation_id"])

    # Kho trả 200 cho order_id cũ KỂ CẢ khi phiếu đã hết hạn/huỷ, nên phải xem status mới được trừ tiền.
    if res["status"] in ("EXPIRED", "CANCELLED"):
        return payment_service.void(key, account_id), True
    return payment_service.charge(key, account_id, round(res["total_price"]), force_decline=fail_payment)


def settle(key: str) -> None:
    """Đưa đơn đã có quyết định thanh toán về trạng thái cuối. Dùng chung cho /checkout và job phục hồi."""
    order, payment = get_order(key), payment_service.get(key)
    if payment["status"] == "SUCCESS":
        try:
            inventory_client.confirm(order["reservation_id"])
            _finish(key, "COMPLETED")
        except InventoryRejected as exc:
            log.warning("%s Kho không xác nhận (%s) -> bù trừ", key, exc)
            payment_service.refund(key)
            _finish(key, "REFUNDED")
    elif payment["status"] == "DECLINED":
        try:
            inventory_client.cancel(order["reservation_id"])
        except (InventoryUnavailable, InventoryRejected) as exc:
            log.warning("%s không huỷ được phiếu (%s), TTL của Kho sẽ tự nhả hàng", key, exc)
        _finish(key, "PAYMENT_FAILED")
    else:
        _finish(key, {"VOIDED": "EXPIRED", "REFUNDED": "REFUNDED"}[payment["status"]])


def recover_unfinished() -> None:
    """Hoàn tất các đơn đã có quyết định thanh toán nhưng dở dang (mất mạng, tiến trình bị tắt)."""
    with read_tx() as conn:
        keys = [r[0] for r in conn.execute(
            """SELECT o.idempotency_key FROM orders o JOIN processed_payments p USING (idempotency_key)
               WHERE o.status IN ('PENDING', 'RESERVED') AND p.created_at <= datetime('now', '-2 seconds')""")]
    for key in keys:
        log.info("%s phục hồi đơn dở dang", key)
        try:
            settle(key)
        except InventoryUnavailable as exc:
            log.warning("Kho vẫn chưa phản hồi (%s), thử lại sau", exc)
            return


def describe(order) -> dict:
    payment = payment_service.get(order["idempotency_key"])
    return {"order_id": order["idempotency_key"], "order_status": order["status"], "sku": order["sku"],
            "quantity": order["quantity"], "account_id": order["account_id"],
            "reservation_id": order["reservation_id"],
            "payment_status": payment["status"] if payment else None,
            "amount": payment["amount"] if payment else None, "served_by": config.INSTANCE_ID}


def _result(key: str, duplicate: bool) -> dict:
    order = get_order(key)
    info = describe(order)
    if order["status"] in FAILED:
        code, message = FAILED[order["status"]]
        raise CheckoutError(code, order["status"], message, duplicate=duplicate,
                            reservation_id=order["reservation_id"])
    return {"status": "SUCCESS", "duplicate": duplicate, "paid": info["amount"], **info}
