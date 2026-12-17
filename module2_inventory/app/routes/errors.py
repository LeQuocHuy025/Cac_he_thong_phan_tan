"""Chuyển lỗi nghiệp vụ thành HTTP response JSON thống nhất."""
from fastapi import HTTPException

from app.services.inventory_service import InventoryError


def to_http(exc: InventoryError) -> HTTPException:
    return HTTPException(status_code=exc.http_status,
                         detail={"error": exc.__class__.__name__, "message": str(exc)})
