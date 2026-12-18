"""HTTP API của Module 3."""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import background, config, orchestrator, payment_service
from app.database import init_db
from app.orchestrator import CheckoutError

logging.basicConfig(level=logging.INFO,
                    format=f"%(asctime)s [{config.SERVICE_NAME}:{config.PORT}] %(name)s: %(message)s")
log = logging.getLogger("http")


class CheckoutRequest(BaseModel):
    sku: str = Field(min_length=1, examples=["SP001"])
    quantity: int = Field(gt=0, examples=[1])
    account_id: str = "KH001"
    # Chỉ để demo lỗi
    fail_payment: bool = False
    crash_after_reserve: bool = False
    crash_after_charge: bool = False


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    log.info("DB thanh toán: %s", config.DB_PATH)
    background.start()
    yield


app = FastAPI(title="Module 3 - Order Orchestrator & Idempotent Payment", lifespan=lifespan)
router = APIRouter()


def _parse_key(raw: str | None) -> str:
    try:
        return str(uuid.UUID(raw or ""))
    except ValueError:
        raise CheckoutError(400, "InvalidIdempotencyKey", "Cần header Idempotency-Key là một mã UUID")


# Dùng "def" thường (không async): FastAPI chạy trong threadpool nên gọi requests không chặn server.
@router.post("/checkout")
def checkout(req: CheckoutRequest, idempotency_key: str | None = Header(None)):
    return orchestrator.checkout(_parse_key(idempotency_key), **req.model_dump())


@router.get("/checkout/{key}")
def get_checkout(key: str):
    """Tra cứu đơn theo mã UUID, dùng khi client không nhận được trả lời."""
    order = orchestrator.get_order(_parse_key(key))
    if order is None:
        raise CheckoutError(404, "OrderNotFound", "Không có đơn với mã này")
    return orchestrator.describe(order)


@router.get("/accounts/{account_id}")
def get_account(account_id: str):
    account = payment_service.get_account(account_id)
    if account is None:
        raise CheckoutError(404, "AccountNotFound", f"Không có tài khoản {account_id}")
    return {**dict(account), "served_by": config.INSTANCE_ID}


@router.get("/payments")
def list_payments():
    return {"served_by": config.INSTANCE_ID, "items": payment_service.list_payments()}


@router.get("/health")
def health():
    return {"status": "UP", "service": config.SERVICE_NAME, "served_by": config.INSTANCE_ID}


app.include_router(router)                                             # /checkout, /payments...
app.include_router(router, prefix="/order", include_in_schema=False)   # /order/checkout... (Gateway theo tên service)


@app.exception_handler(CheckoutError)
def on_checkout_error(_: Request, exc: CheckoutError):
    return JSONResponse(exc.body, exc.status_code)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Served-By"] = config.INSTANCE_ID
    log.info("%s %s -> %s (%.0f ms)", request.method, request.url.path, response.status_code,
             (time.perf_counter() - start) * 1000)
    return response
