"""
Điểm lắp ráp ứng dụng Module 1 – Service Registry (UDDI-Lite) & API Gateway.

Thứ tự gắn router rất quan trọng:
  1. system_routes   (/, /health)
  2. registry_routes (/register, /deregister, /registry, /registry/details)
  3. gateway_routes  (/{path:path} – Catch-all Route, LUÔN gắn cuối cùng)
"""
import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.config import settings
from app.health_checker import health_check_loop
from app.proxy import start_proxy_pool, stop_proxy_pool
from app.registry import registry
from app.routes import gateway_routes, registry_routes, system_routes

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [gateway:{settings.PORT}] %(name)s: %(message)s",
)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    start_proxy_pool()
    log.info(
        "API Gateway khởi động tại http://%s:%d (connect_timeout=%.1fs, read_timeout=%.1fs, workers=%d)",
        settings.HOST,
        settings.PORT,
        settings.CONNECT_TIMEOUT_SECONDS,
        settings.READ_TIMEOUT_SECONDS,
        settings.PROXY_MAX_WORKERS,
    )
    stop_event = asyncio.Event()
    health_task = asyncio.create_task(health_check_loop(stop_event, registry))
    try:
        yield
    finally:
        stop_event.set()
        await health_task
        stop_proxy_pool()
        log.info("API Gateway đã dừng gọn.")


app = FastAPI(
    title="Module 1 - Service Registry (UDDI-Lite) & API Gateway",
    description="Cổng định tuyến Logical Switch (Round-Robin) và danh bạ dịch vụ động UDDI-Lite.",
    lifespan=lifespan,
)

# Gắn các route nội bộ của Gateway TRƯỚC, sau đó mới gắn Catch-all Route ở cuối cùng
app.include_router(system_routes.router)
app.include_router(registry_routes.router)
app.include_router(gateway_routes.router)
