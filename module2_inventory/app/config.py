"""
Cấu hình tập trung cho Module 2.

Mọi giá trị đều đọc từ biến môi trường để cùng 1 source code có thể chạy
nhiều bản sao (replica) chỉ bằng cách đổi PORT, không phải sửa code.
"""
import os
import socket
import uuid


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class Settings:
    # --- Thông tin node ---
    SERVICE_NAME: str = os.getenv("SERVICE_NAME", "inventory")
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = _env_int("PORT", 5001)
    # IP mà Gateway dùng để gọi ngược về node này (khác HOST=0.0.0.0).
    # "auto" = tự lấy IP LAN của máy (dùng khi Gateway chạy ở máy khác).
    ADVERTISE_HOST: str = os.getenv("ADVERTISE_HOST", "127.0.0.1")
    # Mã định danh bản sao, chỉ để log/quan sát cân bằng tải (KHÔNG phải session)
    INSTANCE_ID: str = os.getenv(
        "INSTANCE_ID", f"{socket.gethostname()}:{_env_int('PORT', 5001)}-{uuid.uuid4().hex[:4]}"
    )

    # --- Database dùng chung giữa các bản sao ---
    DB_PATH: str = os.getenv(
        "DB_PATH",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "inventory.db"),
    )

    # --- Soft-state reservation ---
    RESERVATION_TTL_SECONDS: int = _env_int("RESERVATION_TTL_SECONDS", 180)  # 3 phút
    CLEANUP_INTERVAL_SECONDS: int = _env_int("CLEANUP_INTERVAL_SECONDS", 10)

    # --- Service Registry / Gateway (Module 1) ---
    GATEWAY_URL: str = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000")
    REGISTER_PATH: str = os.getenv("REGISTER_PATH", "/register")
    REGISTER_TIMEOUT_SECONDS: float = float(os.getenv("REGISTER_TIMEOUT_SECONDS", "2"))
    # 0 = thử lại mãi cho tới khi Gateway lên (bật service trước hay Gateway trước đều được)
    REGISTER_RETRIES: int = _env_int("REGISTER_RETRIES", 0)
    REGISTER_RETRY_DELAY_SECONDS: float = float(os.getenv("REGISTER_RETRY_DELAY_SECONDS", "5"))
    # >0: sau khi đăng ký xong, cứ N giây báo danh lại 1 lần (phòng khi Gateway khởi động lại
    # và mất danh sách trong RAM). Chỉ bật nếu Registry của Module 1 không bị trùng node.
    REGISTER_HEARTBEAT_SECONDS: int = _env_int("REGISTER_HEARTBEAT_SECONDS", 0)


def _detect_lan_ip() -> str:
    """Lấy IP LAN của máy (không gửi gói tin nào ra ngoài, chỉ hỏi hệ điều hành)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


settings = Settings()
if settings.ADVERTISE_HOST == "auto":
    settings.ADVERTISE_HOST = _detect_lan_ip()
