"""
Điểm lắp ráp ứng dụng: tạo FastAPI app, gắn routes, khởi động các tác vụ nền.
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.background.ttl_cleanup import cleanup_loop
from app.clients import registry_client
from app.config import settings
from app.database import init_db
from app.routes import health, inventory, pricing, reservations

logging.basicConfig(level=logging.INFO,
                    format=f"%(asctime)s [{settings.SERVICE_NAME}:{settings.PORT}] %(name)s: %(message)s")
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    log.info("DB dùng chung: %s", settings.DB_PATH)
    registry_client.register_in_background()          # báo danh lên Gateway, không chặn
    stop = asyncio.Event()
    task = asyncio.create_task(cleanup_loop(stop))     # dọn soft-state hết hạn
    yield
    stop.set()
    await task


app = FastAPI(title="Module 2 - Inventory & Pricing", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log mỗi request ra terminal + header X-Served-By để thấy Round-Robin."""
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Served-By"] = settings.INSTANCE_ID
    log.info("%s %s -> %s (%.1f ms)", request.method, request.url.path, response.status_code,
             (time.perf_counter() - start) * 1000)
    return response


# Đường dẫn gốc: gọi thẳng vào 5001/5002 (menu, Postman, test riêng)
#   /health  /inventory  /inventory/{sku}  /price/{sku}  /reserve  /reserve/{id}/confirm ...
# Đường dẫn có tiền tố /inventory: để Gateway (Module 1) định tuyến theo tên service "inventory"
#   /inventory/health  /inventory/price/{sku}  /inventory/reserve  /inventory/reserve/{id}/confirm ...
# Router có tiền tố phải gắn TRƯỚC router inventory, để /inventory/health không bị hiểu là sku="health".
for r in (health.router, pricing.router, reservations.router):
    app.include_router(r, prefix="/inventory", include_in_schema=False)
for r in (health.router, inventory.router, pricing.router, reservations.router):
    app.include_router(r)


@app.get("/", include_in_schema=False)
def root():
    """Gateway kiểu 'cắt tên service' (/inventory -> /) vẫn nhận được danh sách kho."""
    return inventory.list_inventory()
