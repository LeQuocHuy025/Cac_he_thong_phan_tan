"""
Inventory Service: nghiệp vụ kho + giữ hàng bằng soft-state.

Vòng đời một reservation:

    HELD ──(Module 3 confirm trước expired_at)──> PAID   (lúc này mới trừ stock)
     │
     ├──(quá expired_at, không ai confirm)──────> EXPIRED (hàng tự nhả)
     └──(Module 3 huỷ / bù trừ)─────────────────> CANCELLED
"""
import uuid

from app.config import settings
from app.database import read_tx, write_tx
from app.repositories import product_repo, reservation_repo
from app.services import pricing_service
from app.utils import after_seconds, now_str


# ---- Lỗi nghiệp vụ (routes sẽ map sang HTTP status) ----
class InventoryError(Exception):
    http_status = 400


class ProductNotFound(InventoryError):
    http_status = 404


class ReservationNotFound(InventoryError):
    http_status = 404


class OutOfStock(InventoryError):
    http_status = 409


class ReservationExpired(InventoryError):
    http_status = 410


class InvalidState(InventoryError):
    http_status = 409


# ---- Helpers ----
def _product_view(row) -> dict:
    reserved = int(row["reserved"])
    return {
        "sku": row["sku"],
        "name": row["name"],
        "stock": row["stock"],
        "reserved": reserved,
        "available": row["stock"] - reserved,
        "base_price": row["base_price"],
    }


def _reservation_view(row) -> dict:
    return {
        "reservation_id": row["id"],
        "sku": row["sku"],
        "quantity": row["quantity"],
        "unit_price": row["unit_price"],
        "total_price": row["total_price"],
        "status": row["status"],
        "order_id": row["order_id"],
        "created_at": row["created_at"],
        "expired_at": row["expired_at"],
        "paid_at": row["paid_at"],
    }


def _effective_status(row, now: str) -> str:
    """HELD nhưng đã quá hạn thì coi như EXPIRED, kể cả khi job dọn chưa chạy."""
    if row["status"] == "HELD" and row["expired_at"] <= now:
        return "EXPIRED"
    return row["status"]


# ---- Use cases ----
def list_inventory() -> list:
    with read_tx() as conn:
        rows = product_repo.list_with_availability(conn, now_str())
    return [_product_view(r) for r in rows]


def get_product(sku: str) -> dict:
    with read_tx() as conn:
        row = product_repo.get_with_availability(conn, sku, now_str())
    if row is None:
        raise ProductNotFound(f"Không tìm thấy sản phẩm {sku}")
    return _product_view(row)


def reserve(sku: str, quantity: int, order_id: str = None) -> tuple[dict, bool]:
    """
    Giữ hàng. KHÔNG trừ products.stock, chỉ thêm 1 dòng HELD có expired_at.
    Trả về (reservation, created) - created=False nếu là request lặp lại cùng order_id.
    """
    now = now_str()
    # BEGIN IMMEDIATE: kiểm tra tồn + insert nằm trong 1 giao dịch có khoá ghi
    # -> 2 bản sao không thể cùng thấy "còn 1" rồi cùng giữ (oversell).
    with write_tx() as conn:
        if order_id:
            existing = reservation_repo.get_by_order(conn, order_id)
            if existing is not None:
                view = _reservation_view(existing)
                view["status"] = _effective_status(existing, now)
                return view, False

        product = product_repo.get_with_availability(conn, sku, now)
        if product is None:
            raise ProductNotFound(f"Không tìm thấy sản phẩm {sku}")

        available = product["stock"] - int(product["reserved"])
        if quantity > available:
            raise OutOfStock(f"Không đủ hàng {sku}: còn {available}, yêu cầu {quantity}")

        price = pricing_service.calculate(product["base_price"], quantity)
        record = {
            "id": str(uuid.uuid4()),
            "sku": sku,
            "quantity": quantity,
            "unit_price": price["unit_price"],
            "total_price": price["total_price"],
            "status": "HELD",
            "order_id": order_id,
            "created_at": now,
            "expired_at": after_seconds(settings.RESERVATION_TTL_SECONDS),
        }
        reservation_repo.insert(conn, record)
        record["paid_at"] = None
        return _reservation_view(record), True


def get_reservation(reservation_id: str) -> dict:
    now = now_str()
    with read_tx() as conn:
        row = reservation_repo.get(conn, reservation_id)
    if row is None:
        raise ReservationNotFound(f"Không tìm thấy reservation {reservation_id}")
    view = _reservation_view(row)
    view["status"] = _effective_status(row, now)
    return view


def confirm_payment(reservation_id: str) -> dict:
    """
    Module 3 gọi sau khi thanh toán thành công.
    Idempotent: gọi lại nhiều lần với reservation đã PAID vẫn trả 200, không trừ kho lần 2.
    """
    now = now_str()
    with write_tx() as conn:
        row = reservation_repo.get(conn, reservation_id)
        if row is None:
            raise ReservationNotFound(f"Không tìm thấy reservation {reservation_id}")

        status = _effective_status(row, now)
        if status == "PAID":
            return _reservation_view(row)  # lặp lại -> bỏ qua, không trừ kho lần 2
        if status == "EXPIRED":
            reservation_repo.mark_status(conn, reservation_id, "EXPIRED")
            raise ReservationExpired("Reservation đã hết hạn TTL, hàng đã được nhả. Hãy giữ hàng lại.")
        if status != "HELD":
            raise InvalidState(f"Reservation đang ở trạng thái {status}, không thể xác nhận")

        # Chỉ tại thời điểm này mới trừ tồn kho gốc (hàng đã bán thật).
        product_repo.decrease_stock(conn, row["sku"], row["quantity"])
        reservation_repo.mark_paid(conn, reservation_id, now)
        return _reservation_view(reservation_repo.get(conn, reservation_id))


def cancel(reservation_id: str) -> dict:
    """Module 3 gọi khi thanh toán thất bại (bù trừ) -> nhả hàng ngay, không chờ TTL."""
    now = now_str()
    with write_tx() as conn:
        row = reservation_repo.get(conn, reservation_id)
        if row is None:
            raise ReservationNotFound(f"Không tìm thấy reservation {reservation_id}")
        status = _effective_status(row, now)
        if status == "PAID":
            raise InvalidState("Reservation đã thanh toán, không thể huỷ")
        if status == "HELD":
            reservation_repo.mark_status(conn, reservation_id, "CANCELLED")
        elif status == "EXPIRED":
            reservation_repo.mark_status(conn, reservation_id, "EXPIRED")
        return _reservation_view(reservation_repo.get(conn, reservation_id))


def release_expired() -> int:
    """Gọi định kỳ bởi background job."""
    with write_tx() as conn:
        return reservation_repo.expire_overdue(conn, now_str())
