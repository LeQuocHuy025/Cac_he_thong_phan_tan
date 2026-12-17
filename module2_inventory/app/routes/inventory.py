from fastapi import APIRouter

from app.config import settings
from app.routes.errors import to_http
from app.services import inventory_service
from app.services.inventory_service import InventoryError

router = APIRouter(tags=["inventory"])


@router.get("/inventory")
def list_inventory():
    """Danh sách sản phẩm: stock (gốc), reserved (đang giữ), available (có thể bán)."""
    return {"served_by": settings.INSTANCE_ID, "items": inventory_service.list_inventory()}


@router.get("/inventory/{sku}")
def get_product(sku: str):
    try:
        return {"served_by": settings.INSTANCE_ID, **inventory_service.get_product(sku)}
    except InventoryError as exc:
        raise to_http(exc)
