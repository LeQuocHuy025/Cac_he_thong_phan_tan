"""Hai luồng nền: báo danh lên Gateway và phục hồi đơn dở dang. Lỗi ở đây không làm sập service."""
import logging
import threading
import time

import requests

from app import config, orchestrator

log = logging.getLogger("background")


def register_once() -> bool:
    ip, port = config.ADVERTISE_HOST, config.PORT
    try:
        return requests.post(f"{config.GATEWAY_URL}/register", timeout=config.HTTP_TIMEOUT, json={
            "service_name": config.SERVICE_NAME, "name": config.SERVICE_NAME, "ip": ip, "host": ip,
            "port": port, "address": f"{ip}:{port}", "url": f"http://{ip}:{port}",
            "instance_id": config.INSTANCE_ID}).ok
    except requests.exceptions.RequestException:
        return False


def _heartbeat() -> None:
    last = None
    while True:
        ok = register_once()
        if ok != last:  # chỉ log khi trạng thái đổi
            log.info("Đã báo danh với Gateway %s", config.GATEWAY_URL) if ok else \
                log.warning("Chưa báo danh được với %s, service vẫn chạy và sẽ thử lại", config.GATEWAY_URL)
            last = ok
        time.sleep(config.HEARTBEAT_SECONDS if ok else min(3, config.HEARTBEAT_SECONDS))


def _recovery() -> None:
    while True:
        try:
            orchestrator.recover_unfinished()
        except Exception:
            log.exception("Lỗi khi phục hồi đơn, sẽ thử lại")
        time.sleep(config.RECOVERY_INTERVAL)


def start() -> None:
    for target in (_heartbeat, _recovery):
        threading.Thread(target=target, name=target.__name__, daemon=True).start()
