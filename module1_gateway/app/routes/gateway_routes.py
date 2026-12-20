"""
Catch-all Route của API Gateway / Logical Switch (Fig. 3-12).

Hứng mọi request từ Client (Postman hoặc lời gọi nội bộ từ Module 3) rồi chuyển tiếp xuống
backend node tương ứng thông qua Service Registry và thuật toán Round-Robin.
"""
from fastapi import APIRouter, Request

from app.proxy import forward_request
from app.registry import registry

router = APIRouter(tags=["API Gateway Catch-all"])


@router.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
async def catch_all_proxy(path: str, request: Request):
    return await forward_request(path=path, request=request, reg=registry)
