"""
Logical Switch / Bộ phân giải tuyến đường (Fig. 3-12).

Ánh xạ đường dẫn HTTP từ Client sang tên service tương ứng trong Service Registry:
  - /inventory, /inventory/{sku}, /inventory/reserve, /inventory/price/... -> "inventory"
  - /reserve..., /price...                                                  -> "inventory"
  - /checkout, /checkout/{uuid}, /order/accounts/..., /order/payments       -> "order"
  - /{bat_ky_service_nao}/... đã đăng ký động trong Registry                -> "{bat_ky_service_nao}"
"""
from app.config import settings
from app.registry import ServiceRegistry


def resolve_service_name(path: str, reg: ServiceRegistry) -> str | None:
    """
    Trích xuất đoạn đầu tiên của đường dẫn để xác định service đích.
    Ưu tiên tên service đang có trong Registry (hỗ trợ mở rộng động không cần sửa Gateway),
    sau đó tra bảng ROUTE_ALIASES, cuối cùng trả về chính đoạn đầu để báo 503 rõ ràng.
    """
    cleaned = path.strip("/")
    if not cleaned:
        return None
    first_segment = cleaned.split("/", 1)[0].lower()

    if reg.has_service(first_segment):
        return first_segment
    if first_segment in settings.ROUTE_ALIASES:
        return settings.ROUTE_ALIASES[first_segment]
    return first_segment
