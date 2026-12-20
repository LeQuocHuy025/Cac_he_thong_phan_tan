"""
Cấu hình tập trung cho Module 1 – Service Registry & API Gateway.

Đọc từ biến môi trường để dễ thay đổi khi chạy demo hoặc kiểm thử tự động
mà không cần sửa mã nguồn.
"""
import os


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    # --- Mạng ---
    SERVICE_NAME: str = "gateway"
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = _env_int("PORT", 8000)

    # --- Fault Tolerance / Timeout khi chuyển tiếp xuống Backend ---
    # CONNECT_TIMEOUT ngắn (2s) để phát hiện nhanh node chết và failover sang node khác.
    # READ_TIMEOUT >= 10s vì luồng POST /checkout của Module 3 gọi ngược qua Gateway sang Kho 2 lần
    # (mỗi lần Kho timeout 3s) nên tổng thời gian có thể cần >= 7s.
    CONNECT_TIMEOUT_SECONDS: float = _env_float("CONNECT_TIMEOUT_SECONDS", 2.0)
    READ_TIMEOUT_SECONDS: float = _env_float("READ_TIMEOUT_SECONDS", 10.0)

    # --- ThreadPool riêng cho chuyển tiếp HTTP ---
    # Cần số worker đủ lớn để tránh deadlock khi request đi vòng:
    # Client -> Gateway -> Module 3 -> Gateway -> Module 2 (nhiều request đồng thời).
    PROXY_MAX_WORKERS: int = _env_int("PROXY_MAX_WORKERS", 128)

    # --- Active Health Check nền ---
    # Định kỳ gọi GET {node}/health để chủ động phát hiện node đã tắt ngay cả khi không có traffic.
    # Đặt HEALTH_CHECK_INTERVAL_SECONDS=0 nếu muốn tắt active health check (chỉ dùng passive failover).
    HEALTH_CHECK_INTERVAL_SECONDS: float = _env_float("HEALTH_CHECK_INTERVAL_SECONDS", 10.0)
    HEALTH_CHECK_TIMEOUT_SECONDS: float = _env_float("HEALTH_CHECK_TIMEOUT_SECONDS", 2.0)
    HEALTH_CHECK_FAIL_THRESHOLD: int = _env_int("HEALTH_CHECK_FAIL_THRESHOLD", 2)

    # --- Bảng ánh xạ đường dẫn (Logical Switch) ---
    # Đoạn đầu tiên của URL -> tên service trong Registry.
    # Ngoài bảng alias này, Gateway còn tự động định tuyến theo tên service bất kỳ đã đăng ký!
    ROUTE_ALIASES: dict[str, str] = {
        "inventory": "inventory",
        "reserve": "inventory",
        "price": "inventory",
        "checkout": "order",
        "order": "order",
        "accounts": "order",
        "payments": "order",
    }


settings = Settings()
