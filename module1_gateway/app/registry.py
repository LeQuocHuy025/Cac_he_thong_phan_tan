"""
Service Registry (UDDI-Lite) & Round-Robin Load Balancer lưu trong RAM.

Chức năng chính:
- Lưu danh sách các backend node theo từng service_name trong bộ nhớ RAM (Dict/List).
- Chống trùng lặp node khi backend gửi heartbeat / báo danh lại định kỳ (so theo URL chuẩn hoá).
- Chọn node đích theo thuật toán Round-Robin: index = (index + 1) % len(nodes).
- Đảm bảo an toàn đa luồng (thread-safe) bằng threading.Lock khi nhiều request đồng thời
  vừa định tuyến vừa đăng ký / gỡ node.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import threading
import time

log = logging.getLogger("registry")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class NodeEntry:
    service_name: str
    url: str
    ip: str
    port: int
    instance_id: str
    registered_at: str
    last_seen: str
    request_count: int = 0
    consecutive_health_failures: int = 0

    def to_dict(self) -> dict:
        return {
            "service_name": self.service_name,
            "url": self.url,
            "ip": self.ip,
            "port": self.port,
            "instance_id": self.instance_id,
            "registered_at": self.registered_at,
            "last_seen": self.last_seen,
            "request_count": self.request_count,
            "consecutive_health_failures": self.consecutive_health_failures,
        }


class ServiceRegistry:
    """Kho danh bạ dịch vụ (UDDI-Lite) kết hợp bộ chia tải Round-Robin."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._services: dict[str, list[NodeEntry]] = {}
        self._rr_index: dict[str, int] = {}
        self._started_at: float = time.monotonic()
        self._total_routed: int = 0

    def register(
        self,
        service_name: str,
        url: str,
        ip: str,
        port: int,
        instance_id: str,
    ) -> tuple[NodeEntry, bool]:
        """
        Đăng ký hoặc cập nhật node trong RAM.
        Trả về (entry, created):
          - created=True  nếu là node mới
          - created=False nếu URL đã tồn tại (heartbeat / báo danh lại -> không thêm trùng)
        """
        now = _utc_now()
        with self._lock:
            nodes = self._services.setdefault(service_name, [])
            for existing in nodes:
                if existing.url == url:
                    existing.last_seen = now
                    existing.instance_id = instance_id
                    existing.consecutive_health_failures = 0
                    log.debug("Heartbeat cập nhật node %s (%s)", url, service_name)
                    return existing, False

            entry = NodeEntry(
                service_name=service_name,
                url=url,
                ip=ip,
                port=port,
                instance_id=instance_id,
                registered_at=now,
                last_seen=now,
            )
            nodes.append(entry)
            log.info(
                "Đăng ký MỚI service='%s' -> %s (instance=%s) | Tổng node: %d",
                service_name,
                url,
                instance_id,
                len(nodes),
            )
            return entry, True

    def deregister(
        self,
        url: str,
        service_name: str | None = None,
        reason: str = "manual",
    ) -> list[NodeEntry]:
        """Gỡ node khỏi Registry theo URL (toàn bộ hoặc trong 1 service cụ thể)."""
        removed: list[NodeEntry] = []
        with self._lock:
            target_services = [service_name] if service_name else list(self._services.keys())
            for svc in target_services:
                nodes = self._services.get(svc)
                if not nodes:
                    continue
                kept: list[NodeEntry] = []
                for node in nodes:
                    if node.url == url:
                        removed.append(node)
                    else:
                        kept.append(node)
                if len(kept) != len(nodes):
                    if kept:
                        self._services[svc] = kept
                    else:
                        del self._services[svc]
                        self._rr_index.pop(svc, None)
                    log.warning(
                        "Đã gỡ node %s khỏi service='%s' (lý do: %s) | Còn lại: %d node",
                        url,
                        svc,
                        reason,
                        len(kept),
                    )
        return removed

    def clear_service(self, service_name: str) -> int:
        """Xoá toàn bộ node của một service (phục vụ kiểm thử / quản trị)."""
        with self._lock:
            nodes = self._services.pop(service_name, [])
            self._rr_index.pop(service_name, None)
            if nodes:
                log.warning("Đã xoá toàn bộ %d node của service='%s'", len(nodes), service_name)
            return len(nodes)

    def has_service(self, service_name: str) -> bool:
        with self._lock:
            return bool(self._services.get(service_name))

    def select_node(
        self,
        service_name: str,
        exclude_urls: set[str] | None = None,
    ) -> NodeEntry | None:
        """
        Chọn 1 backend node bằng thuật toán Round-Robin:
            index = (index + 1) % len(nodes)

        Nếu exclude_urls được truyền (khi failover), sẽ xoay tiếp để tìm node chưa thử.
        """
        excluded = exclude_urls or set()
        with self._lock:
            nodes = self._services.get(service_name)
            if not nodes:
                return None

            count = len(nodes)
            current = self._rr_index.get(service_name, -1)
            for _ in range(count):
                # Công thức Round-Robin chuẩn
                index = (current + 1) % count
                current = index
                candidate = nodes[index]
                if candidate.url not in excluded:
                    self._rr_index[service_name] = index
                    candidate.request_count += 1
                    self._total_routed += 1
                    return candidate
            return None

    def list_all_nodes(self) -> list[tuple[str, str]]:
        """Trả về danh sách (service_name, url) để Active Health Checker kiểm tra."""
        with self._lock:
            result: list[tuple[str, str]] = []
            for svc, nodes in self._services.items():
                for node in nodes:
                    result.append((svc, node.url))
            return result

    def record_health_success(self, service_name: str, url: str) -> None:
        now = _utc_now()
        with self._lock:
            for node in self._services.get(service_name, []):
                if node.url == url:
                    node.last_seen = now
                    node.consecutive_health_failures = 0
                    break

    def record_health_failure(
        self,
        service_name: str,
        url: str,
        threshold: int,
        reason: str,
    ) -> bool:
        """
        Ghi nhận 1 lần health check thất bại.
        Nếu đạt ngưỡng threshold -> tự động gỡ node khỏi Registry và trả True.
        """
        should_evict = False
        with self._lock:
            for node in self._services.get(service_name, []):
                if node.url == url:
                    node.consecutive_health_failures += 1
                    log.warning(
                        "[HEALTH] Node %s (%s) lỗi %d/%d (%s)",
                        url,
                        service_name,
                        node.consecutive_health_failures,
                        threshold,
                        reason,
                    )
                    if node.consecutive_health_failures >= threshold:
                        should_evict = True
                    break
        if should_evict:
            self.deregister(url, service_name=service_name, reason=f"health_check_failed:{reason}")
            return True
        return False

    def snapshot_simple(self) -> dict[str, list[str]]:
        """
        Trả về định dạng gọn {service_name: [url1, url2, ...]}
        tương thích 100% với hợp đồng tích hợp của Module 2 & Module 3.
        """
        with self._lock:
            return {svc: [n.url for n in nodes] for svc, nodes in self._services.items()}

    def snapshot_detailed(self) -> dict:
        """Trả về thông tin chi tiết toàn bộ Registry + thống kê Round-Robin để demo/giám sát."""
        with self._lock:
            services_detail = {}
            total_nodes = 0
            for svc, nodes in self._services.items():
                total_nodes += len(nodes)
                services_detail[svc] = {
                    "node_count": len(nodes),
                    "rr_index": self._rr_index.get(svc, -1),
                    "nodes": [n.to_dict() for n in nodes],
                }
            return {
                "uptime_seconds": round(time.monotonic() - self._started_at, 1),
                "total_services": len(services_detail),
                "total_nodes": total_nodes,
                "total_routed_requests": self._total_routed,
                "services": services_detail,
            }


# Thể hiện Registry dùng chung toàn ứng dụng Gateway (lưu trong RAM)
registry = ServiceRegistry()
