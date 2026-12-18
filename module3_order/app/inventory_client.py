"""
Gọi Kho (Module 2) qua Gateway. Mọi lời gọi có timeout + try/except.

Phân biệt hai loại thất bại, vì cách xử lý khác hẳn nhau:
  InventoryUnavailable  không biết Kho đã làm hay chưa (timeout, node chết, 5xx) -> 503, retry được
  InventoryRejected     Kho trả lời dứt khoát là KHÔNG (hết hàng, phiếu hết hạn...)
"""
import requests

from app import config


class InventoryUnavailable(Exception):
    pass


class InventoryRejected(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code = status_code, code


def _post(path: str, body: dict = None) -> dict:
    try:
        resp = requests.post(config.GATEWAY_URL + path, json=body, timeout=config.HTTP_TIMEOUT)
        data = resp.json()
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise InventoryUnavailable(exc.__class__.__name__) from exc
    if resp.ok and isinstance(data, dict):
        return data
    detail = data.get("detail") if isinstance(data, dict) else None
    # Chỉ tin là "Kho từ chối" khi đúng định dạng lỗi của Module 2. 404 do Gateway chưa có
    # đường dẫn chẳng hạn thì KHÔNG được hiểu là phiếu không tồn tại rồi đi hoàn tiền.
    if resp.status_code < 500 and isinstance(detail, dict) and "error" in detail:
        raise InventoryRejected(resp.status_code, detail["error"], detail.get("message", ""))
    raise InventoryUnavailable(f"HTTP {resp.status_code}")


def reserve(order_id: str, sku: str, quantity: int) -> dict:
    return _post("/inventory/reserve", {"sku": sku, "quantity": quantity, "order_id": order_id})


def confirm(reservation_id: str) -> dict:
    return _post(f"/inventory/reserve/{reservation_id}/confirm")


def cancel(reservation_id: str) -> dict:
    return _post(f"/inventory/reserve/{reservation_id}/cancel")
