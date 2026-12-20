"""
Định nghĩa schema dữ liệu (Pydantic) cho API của Service Registry.

Chấp nhận linh hoạt nhiều kiểu tên trường (service_name/name, url hoặc ip/host + port hoặc address)
để tương thích hoàn toàn với Module 2, Module 3 và các bài test Postman thủ công.
"""
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict


def normalize_node_endpoint(
    url: str | None = None,
    ip: str | None = None,
    host: str | None = None,
    port: int | None = None,
    address: str | None = None,
) -> tuple[str, str, int]:
    """
    Chuẩn hoá thông tin địa chỉ node về bộ (url, ip, port).
    Ví dụ: ("http://127.0.0.1:5001", "127.0.0.1", 5001).
    """
    raw_url = (url or "").strip()
    if not raw_url:
        raw_addr = (address or "").strip()
        if raw_addr:
            raw_url = raw_addr if "://" in raw_addr else f"http://{raw_addr}"
        else:
            resolved_host = (ip or host or "").strip()
            if not resolved_host or port is None:
                raise ValueError("Cần cung cấp 'url', 'address' hoặc cặp ('ip'/'host' và 'port')")
            raw_url = f"http://{resolved_host}:{port}"
    elif "://" not in raw_url:
        raw_url = f"http://{raw_url}"

    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Giao thức không hợp lệ: '{parsed.scheme}'. Chỉ hỗ trợ http hoặc https.")
    if not parsed.hostname:
        raise ValueError(f"Không trích xuất được địa chỉ host từ '{raw_url}'")

    resolved_port = parsed.port
    if resolved_port is None:
        if port is not None:
            resolved_port = port
        else:
            resolved_port = 443 if parsed.scheme == "https" else 80

    if not (1 <= resolved_port <= 65535):
        raise ValueError(f"Port không hợp lệ: {resolved_port}")

    normalized_url = f"{parsed.scheme}://{parsed.hostname}:{resolved_port}"
    return normalized_url, parsed.hostname, resolved_port


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    service_name: str | None = None
    name: str | None = None
    ip: str | None = None
    host: str | None = None
    port: int | None = None
    address: str | None = None
    url: str | None = None
    instance_id: str | None = None

    def resolve(self) -> tuple[str, str, str, int, str]:
        """Trả về (service_name, normalized_url, ip, port, instance_id)."""
        raw_name = (self.service_name or self.name or "").strip().lower()
        if not raw_name:
            raise ValueError("Thiếu tên service ('service_name' hoặc 'name')")
        if "/" in raw_name or " " in raw_name:
            raise ValueError(f"Tên service không hợp lệ: '{raw_name}'")

        normalized_url, resolved_ip, resolved_port = normalize_node_endpoint(
            url=self.url,
            ip=self.ip,
            host=self.host,
            port=self.port,
            address=self.address,
        )
        inst_id = (self.instance_id or "").strip() or f"{resolved_ip}:{resolved_port}"
        return raw_name, normalized_url, resolved_ip, resolved_port, inst_id


class DeregisterRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    service_name: str | None = None
    name: str | None = None
    ip: str | None = None
    host: str | None = None
    port: int | None = None
    address: str | None = None
    url: str | None = None

    def resolve(self) -> tuple[str | None, str]:
        """Trả về (service_name_or_None, normalized_url)."""
        raw_name = (self.service_name or self.name or "").strip().lower() or None
        normalized_url, _, _ = normalize_node_endpoint(
            url=self.url,
            ip=self.ip,
            host=self.host,
            port=self.port,
            address=self.address,
        )
        return raw_name, normalized_url
