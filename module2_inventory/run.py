"""
Chạy 1 bản sao:   python run.py --port 5001
Bản sao thứ 2:    python run.py --port 5002
Các tham số khác: --ttl 300 --gateway http://127.0.0.1:8000 --db data/inventory.db
"""
import argparse
import os


def main():
    p = argparse.ArgumentParser(description="Module 2 - Inventory & Pricing")
    p.add_argument("--port", type=int, default=int(os.getenv("PORT", 5001)))
    p.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"))
    p.add_argument("--advertise-host", default=None, help="IP gửi lên Registry (mặc định 127.0.0.1, gõ auto để tự lấy IP LAN khi chạy nhiều máy)")
    p.add_argument("--gateway", default=None, help="URL Gateway, vd http://127.0.0.1:8000")
    p.add_argument("--ttl", type=int, default=None, help="TTL giữ hàng (giây)")
    p.add_argument("--db", default=None, help="Đường dẫn file SQLite dùng chung")
    a = p.parse_args()

    # Đặt biến môi trường TRƯỚC khi import app (config đọc env lúc import)
    os.environ["PORT"] = str(a.port)
    os.environ["HOST"] = a.host
    for env, val in (("ADVERTISE_HOST", a.advertise_host), ("GATEWAY_URL", a.gateway),
                     ("RESERVATION_TTL_SECONDS", a.ttl), ("DB_PATH", a.db)):
        if val is not None:
            os.environ[env] = str(os.path.abspath(val) if env == "DB_PATH" else val)

    import uvicorn
    uvicorn.run("app.main:app", host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
