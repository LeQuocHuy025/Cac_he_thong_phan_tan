"""Schema request/response (Pydantic) - hợp đồng JSON giữa các service."""
from typing import List, Optional

from pydantic import BaseModel, Field


class ReserveRequest(BaseModel):
    sku: str = Field(..., examples=["SP001"])
    quantity: int = Field(..., gt=0, examples=[2])
    order_id: Optional[str] = Field(
        None, description="Mã đơn của Module 3. Gửi lại cùng order_id sẽ nhận lại reservation cũ (idempotent)."
    )


class ProductOut(BaseModel):
    sku: str
    name: str
    stock: int          # tồn kho vật lý
    reserved: int       # đang bị giữ tạm (HELD, chưa hết hạn)
    available: int      # = stock - reserved
    base_price: float


class InventoryOut(BaseModel):
    served_by: str
    items: List[ProductOut]


class PriceQuote(BaseModel):
    sku: str
    quantity: int
    unit_price: float
    discount_percent: float
    total_price: float


class ReservationOut(BaseModel):
    reservation_id: str
    sku: str
    quantity: int
    unit_price: float
    total_price: float
    status: str
    order_id: Optional[str] = None
    created_at: str
    expired_at: str
    paid_at: Optional[str] = None
    served_by: Optional[str] = None
