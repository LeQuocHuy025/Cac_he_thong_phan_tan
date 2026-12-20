"""
Active Health Checker chạy nền trong Gateway.

Định kỳ gọi GET {node_url}/health tới tất cả các node đang có trong Registry.
- Kết hợp song song với Passive Failover (phát hiện tức thì khi forward request bị lỗi):
  + Passive Failover: phản ứng ngay lập tức khi có request rơi vào node vừa sập.
  + Active Health Check: chủ động dọn node chết ngay cả khi chưa có client gọi tới.
- Lưu ý thiết kế: Module 2 mặc định chỉ gọi POST /register 1 lần lúc khởi động (không gửi
  heartbeat định kỳ), nên dùng cơ chế Gateway chủ động ping GET /health thay vì ép TTL
  lên /register để đảm bảo tương thích 100% với cả Module 2 và Module 3.
"""
import asyncio
import logging

import requests

from app.config import settings
from app.proxy import get_proxy_executor
from app.registry import ServiceRegistry

log = logging.getLogger("health-checker")


def _probe_node(url: str) -> tuple[bool, str]:
    """Gửi GET {url}/health với timeout ngắn. Trả về (is_alive, reason)."""
    try:
        resp = requests.get(
            f"{url}/health",
            timeout=settings.HEALTH_CHECK_TIMEOUT_SECONDS,
        )
        # < 500 coi là node còn sống và phản hồi HTTP bình thường (200 ở Module 2 & 3)
        if resp.status_code < 500:
            return True, f"HTTP {resp.status_code}"
        return False, f"HTTP {resp.status_code}"
    except requests.exceptions.RequestException as exc:
        return False, exc.__class__.__name__


async def run_health_check_once(reg: ServiceRegistry) -> None:
    """Kiểm tra 1 lượt tất cả node đang đăng ký."""
    targets = reg.list_all_nodes()
    if not targets:
        return

    loop = asyncio.get_running_loop()
    executor = get_proxy_executor()

    async def check_one(service_name: str, url: str) -> None:
        alive, reason = await loop.run_in_executor(executor, _probe_node, url)
        if alive:
            reg.record_health_success(service_name, url)
        else:
            reg.record_health_failure(
                service_name=service_name,
                url=url,
                threshold=settings.HEALTH_CHECK_FAIL_THRESHOLD,
                reason=reason,
            )

    await asyncio.gather(*(check_one(svc, url) for svc, url in targets))


async def health_check_loop(stop_event: asyncio.Event, reg: ServiceRegistry) -> None:
    """Vòng lặp nền chạy suốt vòng đời Gateway."""
    interval = settings.HEALTH_CHECK_INTERVAL_SECONDS
    if interval <= 0:
        log.info("Active Health Check đang TẮT (chỉ dùng Passive Failover khi forward).")
        return

    log.info(
        "Active Health Check đã bật: chu kỳ %.1fs, ngưỡng gỡ node %d lần lỗi liên tiếp.",
        interval,
        settings.HEALTH_CHECK_FAIL_THRESHOLD,
    )
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except asyncio.TimeoutError:
            pass
        try:
            await run_health_check_once(reg)
        except Exception:
            log.exception("Lỗi không mong muốn trong vòng lặp Active Health Check")
