"""Các endpoint hệ thống của bản thân API Gateway."""
from fastapi import APIRouter

from app.config import settings
from app.registry import registry

router = APIRouter(tags=["Gateway System"])


@router.get("/")
def gateway_info():
    """Thông tin tổng quan về Gateway và danh sách service hiện đang hoạt động."""
    return {
        "service": "Module 1 - Service Registry (UDDI-Lite) & API Gateway",
        "owner": "Võ Gia Huy",
        "status": "UP",
        "port": settings.PORT,
        "load_balancing": "Round-Robin",
        "registered_services": registry.snapshot_simple(),
        "endpoints": {
            "register": "POST /register",
            "deregister": "POST /deregister",
            "registry_simple": "GET /registry",
            "registry_details": "GET /registry/details",
            "health": "GET /health",
            "proxy_examples": [
                "GET /inventory",
                "GET /inventory/{sku}",
                "GET /inventory/price/{sku}?quantity=5",
                "POST /inventory/reserve",
                "POST /checkout",
                "GET /order/accounts/KH001",
                "GET /order/payments",
            ],
        },
    }


@router.get("/health")
def gateway_health():
    """Kiểm tra bản thân Gateway còn sống."""
    detail = registry.snapshot_detailed()
    return {
        "status": "UP",
        "service": settings.SERVICE_NAME,
        "uptime_seconds": detail["uptime_seconds"],
        "total_services": detail["total_services"],
        "total_nodes": detail["total_nodes"],
    }
