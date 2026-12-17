from fastapi import APIRouter

from app.clients import registry_client
from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """Gateway có thể gọi để kiểm tra node còn sống."""
    return {"status": "UP", "service": settings.SERVICE_NAME, "served_by": settings.INSTANCE_ID,
            "port": settings.PORT}


@router.post("/admin/register")
def re_register():
    """Đăng ký lại thủ công khi Gateway khởi động sau Module 2."""
    ok = registry_client.register_once()
    return {"registered": ok}
