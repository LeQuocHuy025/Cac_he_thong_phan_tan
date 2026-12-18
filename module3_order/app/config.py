"""Cấu hình Module 3, đọc từ biến môi trường để chạy nhiều bản sao bằng cùng 1 source."""
import os
import socket


def _detect_lan_ip() -> str:
    """Lấy IP LAN của máy (chỉ hỏi hệ điều hành, không gửi gói tin nào)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --- Node ---
SERVICE_NAME = os.getenv("SERVICE_NAME", "order")
PORT = int(os.getenv("PORT", "6001"))
ADVERTISE_HOST = os.getenv("ADVERTISE_HOST", "127.0.0.1")
if ADVERTISE_HOST == "auto":
    ADVERTISE_HOST = _detect_lan_ip()
INSTANCE_ID = f"{socket.gethostname()}:{PORT}"

# --- Database riêng của Module 3 (KHÔNG dùng chung với Kho) ---
DB_PATH = os.getenv("DB_PATH", os.path.join(_ROOT, "data", "payment.db"))

# --- Gateway (Module 1). Gọi Kho cũng đi qua đây, không gọi thẳng 5001/5002 ---
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000").rstrip("/")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "3"))
# Báo danh lại định kỳ: Gateway khởi động lại (mất danh sách trong RAM) vẫn tìm thấy node này.
HEARTBEAT_SECONDS = float(os.getenv("HEARTBEAT_SECONDS", "10"))

# --- Job phục hồi đơn đã trừ tiền nhưng chưa xác nhận được với Kho ---
RECOVERY_INTERVAL = float(os.getenv("RECOVERY_INTERVAL", "5"))
