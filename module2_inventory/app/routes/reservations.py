from fastapi import APIRouter, Response

from app.config import settings
from app.models import ReserveRequest
from app.routes.errors import to_http
from app.services import inventory_service
from app.services.inventory_service import InventoryError

router = APIRouter(tags=["reservations"])


@router.post("/reserve", status_code=201)
def reserve(req: ReserveRequest, response: Response):
    """Giữ hàng tạm thời (soft-state, có TTL). Không trừ tồn kho gốc."""
    try:
        reservation, created = inventory_service.reserve(req.sku, req.quantity, req.order_id)
    except InventoryError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = 200  # request lặp lại cùng order_id
    return {**reservation, "served_by": settings.INSTANCE_ID,
            "ttl_seconds": settings.RESERVATION_TTL_SECONDS}


@router.get("/reserve/{reservation_id}")
def get_reservation(reservation_id: str):
    try:
        return {**inventory_service.get_reservation(reservation_id), "served_by": settings.INSTANCE_ID}
    except InventoryError as exc:
        raise to_http(exc)


@router.post("/reserve/{reservation_id}/confirm")
def confirm(reservation_id: str):
    """Module 3 gọi sau khi thanh toán thành công -> PAID, lúc này mới trừ kho."""
    try:
        return {**inventory_service.confirm_payment(reservation_id), "served_by": settings.INSTANCE_ID}
    except InventoryError as exc:
        raise to_http(exc)


@router.post("/reserve/{reservation_id}/cancel")
def cancel(reservation_id: str):
    """Module 3 gọi khi thanh toán thất bại -> nhả hàng ngay."""
    try:
        return {**inventory_service.cancel(reservation_id), "served_by": settings.INSTANCE_ID}
    except InventoryError as exc:
        raise to_http(exc)
