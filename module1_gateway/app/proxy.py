"""
Reverse Proxy Forwarder – Chuyển tiếp request xuống Backend với Fault Tolerance.

Điểm kỹ thuật:
- Dùng ThreadPoolExecutor riêng (128 worker) để xử lý đồng thời các request lồng nhau:
    Postman -> Gateway -> Module 3 (/checkout) -> Gateway -> Module 2 (/inventory/reserve)
  mà không bị cạn luồng / deadlock như khi dùng threadpool nhỏ hoặc chặn event loop.
- Mọi lệnh gọi HTTP sang Backend đều có try/except + timeout rõ ràng (connect & read timeout).
- Failover tự động: khi node chết (ConnectionError / ConnectTimeout), lập tức gỡ node đó khỏi
  Registry và chuyển tiếp sang node kế tiếp qua Round-Robin (Failure Transparency).
- Nếu hết node khả dụng hoặc backend quá thời gian phản hồi -> trả HTTP 503 Service Unavailable,
  tuyệt đối không để Gateway crash.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
import time

from fastapi import Request, Response
from fastapi.responses import JSONResponse
import requests

from app.config import settings
from app.registry import ServiceRegistry
from app.router import resolve_service_name

log = logging.getLogger("gateway")

# Các header tầng kết nối (hop-by-hop) không được chuyển tiếp giữa proxy và backend (RFC 7230)
HOP_BY_HOP_REQUEST_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

HOP_BY_HOP_RESPONSE_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "content-length",
        "content-encoding",
    }
)

_executor: ThreadPoolExecutor | None = None


def start_proxy_pool() -> None:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(
            max_workers=settings.PROXY_MAX_WORKERS,
            thread_name_prefix="gateway-proxy",
        )


def stop_proxy_pool() -> None:
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def get_proxy_executor() -> ThreadPoolExecutor:
    if _executor is None:
        start_proxy_pool()
    return _executor  # type: ignore[return-value]


def _filter_request_headers(request: Request) -> dict[str, str]:
    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in HOP_BY_HOP_REQUEST_HEADERS
    }
    client_host = request.client.host if request.client else "unknown"
    prior_xff = headers.get("x-forwarded-for") or headers.get("X-Forwarded-For")
    headers["X-Forwarded-For"] = f"{prior_xff}, {client_host}" if prior_xff else client_host
    headers["X-Forwarded-Proto"] = request.url.scheme
    return headers


def _filter_response_headers(
    upstream_headers: requests.structures.CaseInsensitiveDict,
    service_name: str,
    target_url: str,
    attempts: int,
) -> dict[str, str]:
    headers = {
        k: v
        for k, v in upstream_headers.items()
        if k.lower() not in HOP_BY_HOP_RESPONSE_HEADERS
    }
    # Header bổ sung giúp người dùng trên Postman nhìn rõ Gateway đã định tuyến sang node nào
    headers["X-Gateway-Service"] = service_name
    headers["X-Gateway-Target"] = target_url
    headers["X-Gateway-Attempts"] = str(attempts)
    return headers


def _do_http_request(
    method: str,
    url: str,
    params: list[tuple[str, str]],
    body: bytes,
    headers: dict[str, str],
) -> requests.Response:
    # Dùng requests.request (không chia sẻ cookie jar giữa các client -> giữ Gateway stateless)
    return requests.request(
        method=method,
        url=url,
        params=params,
        data=body,
        headers=headers,
        timeout=(settings.CONNECT_TIMEOUT_SECONDS, settings.READ_TIMEOUT_SECONDS),
        allow_redirects=False,
    )


def _service_unavailable(
    service_name: str,
    message: str,
    attempted_nodes: list[str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "error": "ServiceUnavailable",
            "service": service_name,
            "message": message,
            "attempted_nodes": attempted_nodes or [],
        },
        headers={"X-Gateway-Service": service_name},
    )


async def forward_request(path: str, request: Request, reg: ServiceRegistry) -> Response:
    """
    Nhận mọi request từ Catch-all Route, chọn node bằng Round-Robin và chuyển tiếp xuống Backend.
    """
    service_name = resolve_service_name(path, reg)
    if not service_name:
        return _service_unavailable("unknown", "Đường dẫn không xác định được service đích.")

    body = await request.body()
    headers = _filter_request_headers(request)
    query_params = list(request.query_params.multi_items())
    attempted: list[str] = []
    attempted_set: set[str] = set()
    loop = asyncio.get_running_loop()
    executor = get_proxy_executor()

    while True:
        node = reg.select_node(service_name, exclude_urls=attempted_set)
        if node is None:
            if not attempted:
                log.warning(
                    "%s /%s -> 503 (Chưa có node nào đăng ký cho service '%s')",
                    request.method,
                    path,
                    service_name,
                )
                return _service_unavailable(
                    service_name,
                    f"Chưa có node backend nào khả dụng cho service '{service_name}'.",
                )
            log.error(
                "%s /%s -> 503 (Tất cả %d node của '%s' đều thất bại: %s)",
                request.method,
                path,
                len(attempted),
                service_name,
                attempted,
            )
            return _service_unavailable(
                service_name,
                f"Tất cả các node của service '{service_name}' đều không thể kết nối.",
                attempted_nodes=attempted,
            )

        attempted.append(node.url)
        attempted_set.add(node.url)
        target_url = f"{node.url}/{path}"
        start = time.perf_counter()

        try:
            upstream = await loop.run_in_executor(
                executor,
                _do_http_request,
                request.method,
                target_url,
                query_params,
                body,
                headers,
            )
        except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as exc:
            # Node chết hoặc từ chối kết nối -> gỡ ngay khỏi Registry và failover sang node kế tiếp
            log.warning(
                "[FAILOVER] %s /%s -> %s lỗi %s -> gỡ node khỏi Registry, thử node kế tiếp",
                request.method,
                path,
                node.url,
                exc.__class__.__name__,
            )
            reg.deregister(node.url, service_name=service_name, reason=exc.__class__.__name__)
            continue
        except requests.exceptions.ReadTimeout:
            # Node đã nhận kết nối nhưng xử lý quá lâu -> trả 503, không tự retry mù quáng
            elapsed_ms = (time.perf_counter() - start) * 1000
            log.warning(
                "[TIMEOUT] %s /%s -> %s quá thời gian chờ (%.0f ms > %.1fs) -> trả 503",
                request.method,
                path,
                node.url,
                elapsed_ms,
                settings.READ_TIMEOUT_SECONDS,
            )
            return _service_unavailable(
                service_name,
                f"Node '{node.url}' của service '{service_name}' phản hồi quá thời gian ({settings.READ_TIMEOUT_SECONDS}s).",
                attempted_nodes=attempted,
            )
        except requests.exceptions.RequestException as exc:
            log.error(
                "[ERROR] %s /%s -> %s gặp lỗi mạng (%s) -> trả 503",
                request.method,
                path,
                node.url,
                exc.__class__.__name__,
            )
            return _service_unavailable(
                service_name,
                f"Lỗi kết nối tới service '{service_name}': {exc.__class__.__name__}.",
                attempted_nodes=attempted,
            )

        elapsed_ms = (time.perf_counter() - start) * 1000
        log.info(
            "%s /%s -> [%s] %s (%d, %.1f ms)",
            request.method,
            path,
            service_name,
            node.url,
            upstream.status_code,
            elapsed_ms,
        )

        resp_headers = _filter_response_headers(
            upstream.headers,
            service_name=service_name,
            target_url=node.url,
            attempts=len(attempted),
        )
        media_type = upstream.headers.get("content-type")
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            headers=resp_headers,
            media_type=media_type,
        )
