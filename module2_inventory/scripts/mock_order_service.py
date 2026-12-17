"""
MODULE 3 GIẢ LẬP (Order Orchestrator + Payment) - CHỈ ĐỂ TEST GHÉP VỚI MODULE 2.
Không phải code của Nguyễn Quang Huy. Dùng để kiểm tra Module 2 trả lời đúng hợp đồng.

POST /checkout   header: Idempotency-Key: <UUID>
                 body:   {"sku": "SP001", "quantity": 2}
  tuỳ chọn để demo lỗi: "fail_payment": true    -> thanh toán lỗi, gọi huỷ giữ hàng
                         "crash_after_reserve": true -> giả lập Module 3 sập sau khi giữ hàng
Luồng: giữ hàng ở Kho (qua Gateway) -> trừ tiền -> xác nhận thanh toán ở Kho (qua Gateway)
Chạy:  python scripts/mock_order_service.py      (port 6001, tự báo danh lên Gateway)
"""
import threading
import time

import requests
import uvicorn
from fastapi import FastAPI, Header, Response

GATEWAY = "http://127.0.0.1:8000"
PORT = 6001
app = FastAPI()
processed_payments: dict[str, dict] = {}   # giả lập bảng processed_payments (Idempotency-Key unique)


def call_inventory(method, path, body=None):
    """Gọi Module 2 qua Gateway. Lỗi mạng / node chết -> None (để trả 503)."""
    try:
        return requests.request(method, f"{GATEWAY}{path}", json=body, timeout=5)
    except requests.exceptions.RequestException:
        return None


@app.post("/checkout")
def checkout(body: dict, response: Response, idempotency_key: str = Header(None)):
    if not idempotency_key:
        response.status_code = 400
        return {"error": "Thiếu header Idempotency-Key (UUID)"}
    if idempotency_key in processed_payments:          # retry -> trả kết quả cũ, không trừ tiền
        print(f"[ORDER] {idempotency_key} đã xử lý -> bỏ qua trừ tiền", flush=True)
        return {**processed_payments[idempotency_key], "duplicate": True}

    r = call_inventory("POST", "/inventory/reserve",
                       {"sku": body["sku"], "quantity": body["quantity"], "order_id": idempotency_key})
    if r is None or r.status_code >= 500:
        response.status_code = 503
        return {"error": "Kho (Module 2) không phản hồi"}
    if r.status_code not in (200, 201):
        response.status_code = r.status_code
        return {"error": "Kho từ chối giữ hàng", "inventory": r.json()}
    res = r.json()
    print(f"[ORDER] Đã giữ hàng {res['reservation_id']} ({res['served_by']})", flush=True)

    if body.get("crash_after_reserve"):
        print("[ORDER] GIẢ LẬP SẬP sau khi giữ hàng -> không thanh toán, không xác nhận", flush=True)
        response.status_code = 503
        return {"error": "Module 3 giả lập sập giữa chừng", "reservation_id": res["reservation_id"]}

    if body.get("fail_payment"):
        call_inventory("POST", f"/inventory/reserve/{res['reservation_id']}/cancel")
        response.status_code = 402
        return {"error": "Thanh toán thất bại, đã huỷ giữ hàng", "reservation_id": res["reservation_id"]}

    print(f"[ORDER] Trừ tiền {res['total_price']:.0f}", flush=True)       # giả lập trừ tiền
    c = call_inventory("POST", f"/inventory/reserve/{res['reservation_id']}/confirm")
    if c is None or c.status_code >= 500:
        response.status_code = 503
        return {"error": "Không xác nhận được với Kho"}
    if c.status_code != 200:
        response.status_code = c.status_code
        return {"error": "Kho không xác nhận", "inventory": c.json()}
    result = {"status": "SUCCESS", "reservation_id": res["reservation_id"], "paid": res["total_price"]}
    processed_payments[idempotency_key] = result
    return result


def register_loop():
    while True:
        try:
            requests.post(f"{GATEWAY}/register", timeout=2,
                          json={"service_name": "order", "ip": "127.0.0.1", "port": PORT,
                                "url": f"http://127.0.0.1:{PORT}"})
            print("[ORDER] Đã báo danh lên Gateway", flush=True)
            return
        except requests.exceptions.RequestException:
            time.sleep(3)


if __name__ == "__main__":
    threading.Thread(target=register_loop, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
