"""
Điểm khởi chạy Module 1 – Service Registry (UDDI-Lite) & API Gateway.

Ví dụ chạy:
    python run.py
    python run.py --port 8000
    python run.py --port 8000 --health-interval 5 --read-timeout 10
    python run.py --port 8000 --health-interval 0     # tắt active health check
"""
import argparse
import os
import sys


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Module 1 - Service Registry (UDDI-Lite) & API Gateway"
    )
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"), help="Địa chỉ lắng nghe (mặc định 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="Cổng Gateway (mặc định 8000)")
    parser.add_argument("--connect-timeout", type=float, default=None, help="Timeout kết nối tới backend (giây, mặc định 2)")
    parser.add_argument("--read-timeout", type=float, default=None, help="Timeout chờ backend trả lời (giây, mặc định 10)")
    parser.add_argument(
        "--health-interval",
        type=float,
        default=None,
        help="Chu kỳ Active Health Check (giây, mặc định 10; đặt 0 để tắt)",
    )
    parser.add_argument(
        "--health-threshold",
        type=int,
        default=None,
        help="Số lần health check lỗi liên tiếp trước khi gỡ node (mặc định 2)",
    )
    args = parser.parse_args()

    # Đặt biến môi trường TRƯỚC khi import app để config.py đọc đúng cấu hình
    os.environ["HOST"] = args.host
    os.environ["PORT"] = str(args.port)
    env_overrides = (
        ("CONNECT_TIMEOUT_SECONDS", args.connect_timeout),
        ("READ_TIMEOUT_SECONDS", args.read_timeout),
        ("HEALTH_CHECK_INTERVAL_SECONDS", args.health_interval),
        ("HEALTH_CHECK_FAIL_THRESHOLD", args.health_threshold),
    )
    for key, value in env_overrides:
        if value is not None:
            os.environ[key] = str(value)

    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
