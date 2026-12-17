from fastapi import APIRouter, HTTPException, Query

from app.config import settings
from app.services import pricing_service

router = APIRouter(tags=["pricing"])


@router.get("/price/{sku}")
def get_price(sku: str, quantity: int = Query(1, gt=0)):
    """Báo giá (có chiết khấu theo số lượng). Không giữ hàng."""
    try:
        return {"served_by": settings.INSTANCE_ID, **pricing_service.quote(sku, quantity)}
    except pricing_service.ProductNotFound:
        raise HTTPException(404, detail={"error": "ProductNotFound", "message": f"Không tìm thấy {sku}"})
