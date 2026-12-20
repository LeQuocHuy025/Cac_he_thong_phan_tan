"""
HTTP API cho Service Registry (UDDI-Lite).

- POST /register             : Backend node tự báo danh khi khởi động hoặc gửi heartbeat.
- POST /deregister           : Gỡ node chủ động khi tắt server gọn hoặc test demo.
- GET  /registry             : Xem danh bạ dạng gọn {service: [url, ...]} (hoặc ?detail=true).
- GET  /registry/details     : Xem chi tiết từng node, request_count, rr_index, last_seen.
- DELETE /registry/{service} : Xoá toàn bộ node của một service (quản trị / test).
"""
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.models import DeregisterRequest, RegisterRequest
from app.registry import registry

router = APIRouter(tags=["Service Registry (UDDI-Lite)"])


@router.post("/register")
def register_node(payload: RegisterRequest):
    try:
        service_name, url, ip, port, instance_id = payload.resolve()
    except ValueError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "InvalidRegistration", "message": str(exc)},
        )

    entry, created = registry.register(
        service_name=service_name,
        url=url,
        ip=ip,
        port=port,
        instance_id=instance_id,
    )
    status_code = 201 if created else 200
    return JSONResponse(
        status_code=status_code,
        content={
            "registered": True,
            "created": created,
            "service": service_name,
            "node": entry.to_dict(),
            "nodes": registry.snapshot_simple().get(service_name, []),
        },
    )


@router.post("/deregister")
def deregister_node(payload: DeregisterRequest):
    try:
        service_name, url = payload.resolve()
    except ValueError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "InvalidDeregistration", "message": str(exc)},
        )

    removed = registry.deregister(url=url, service_name=service_name, reason="deregister_api")
    if not removed:
        return JSONResponse(
            status_code=404,
            content={
                "deregistered": False,
                "message": f"Không tìm thấy node '{url}' trong Registry.",
            },
        )
    return {
        "deregistered": True,
        "removed": [n.to_dict() for n in removed],
        "registry": registry.snapshot_simple(),
    }


@router.get("/registry")
def get_registry(detail: bool = Query(default=False, description="Đặt true để xem thống kê chi tiết")):
    if detail:
        return registry.snapshot_detailed()
    return registry.snapshot_simple()


@router.get("/registry/details")
def get_registry_details():
    return registry.snapshot_detailed()


@router.delete("/registry/{service_name}")
def clear_service_nodes(service_name: str):
    count = registry.clear_service(service_name.strip().lower())
    return {
        "cleared": True,
        "service": service_name.strip().lower(),
        "removed_count": count,
        "registry": registry.snapshot_simple(),
    }
