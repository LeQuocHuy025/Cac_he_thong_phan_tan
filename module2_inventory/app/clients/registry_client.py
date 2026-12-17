"""
Client báo danh lên Service Registry của Gateway (Module 1).

Fault tolerance: mọi lời gọi có timeout + try/except. Nếu Gateway chết,
service vẫn chạy bình thường (có thể gọi trực tiếp port 5001/5002) và
thử lại ở luồng nền cho tới khi Gateway lên, không chặn quá trình khởi động.
"""
import logging
import threading
import time

import requests

from app.config import settings

log = logging.getLogger("registry")


def _payload() -> dict:
    # Gửi nhiều kiểu tên trường để Registry của Module 1 đọc trường nào cũng được.
    ip, port = settings.ADVERTISE_HOST, settings.PORT
    return {
        "service_name": settings.SERVICE_NAME,   # "inventory"
        "name": settings.SERVICE_NAME,
        "ip": ip,
        "host": ip,
        "port": port,
        "address": f"{ip}:{port}",
        "url": f"http://{ip}:{port}",
        "instance_id": settings.INSTANCE_ID,
    }


def register_once() -> bool:
    url = settings.GATEWAY_URL.rstrip("/") + settings.REGISTER_PATH
    try:
        resp = requests.post(url, json=_payload(), timeout=settings.REGISTER_TIMEOUT_SECONDS)
        if resp.ok:
            log.info("Đã đăng ký với Gateway %s -> %s", url, resp.status_code)
            return True
        log.warning("Gateway trả về %s: %s", resp.status_code, resp.text[:200])
    except requests.exceptions.RequestException as exc:
        log.warning("Không kết nối được Gateway %s (%s). Service vẫn tiếp tục chạy.",
                    url, exc.__class__.__name__)
    return False


def _register_with_retry() -> None:
    limit = settings.REGISTER_RETRIES  # 0 = không giới hạn
    attempt = 0
    while True:
        attempt += 1
        if register_once():
            break
        if limit and attempt >= limit:
            log.error("Bỏ cuộc đăng ký sau %d lần. Có thể gọi POST /admin/register để thử lại.", limit)
            return
        log.info("Thử đăng ký lại lần %d sau %ss (Gateway chưa bật thì cứ để service chạy)",
                 attempt + 1, settings.REGISTER_RETRY_DELAY_SECONDS)
        time.sleep(settings.REGISTER_RETRY_DELAY_SECONDS)
    # Heartbeat tuỳ chọn: báo danh lại định kỳ để Gateway khởi động lại vẫn biết node này.
    while settings.REGISTER_HEARTBEAT_SECONDS > 0:
        time.sleep(settings.REGISTER_HEARTBEAT_SECONDS)
        register_once()


def register_in_background() -> None:
    threading.Thread(target=_register_with_retry, name="registry-client", daemon=True).start()
