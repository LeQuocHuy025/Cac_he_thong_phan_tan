"""
Chạy:  python run.py --port 6001
Các tham số khác: --gateway http://127.0.0.1:8000 --advertise-host auto --db data/payment.db
"""
import argparse
import os


def main():
    p = argparse.ArgumentParser(description="Module 3 - Order Orchestrator & Idempotent Payment")
    p.add_argument("--port", type=int, default=int(os.getenv("PORT", 6001)))
    p.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"))
    p.add_argument("--advertise-host", default=None,
                   help="IP gửi lên Registry (mặc định 127.0.0.1, gõ auto để tự lấy IP LAN)")
    p.add_argument("--gateway", default=None, help="URL Gateway, vd http://127.0.0.1:8000")
    p.add_argument("--db", default=None, help="Đường dẫn file SQLite của Module 3")
    a = p.parse_args()

    # Đặt biến môi trường TRƯỚC khi import app (config đọc env lúc import)
    os.environ["PORT"] = str(a.port)
    for env, val in (("ADVERTISE_HOST", a.advertise_host), ("GATEWAY_URL", a.gateway),
                     ("DB_PATH", os.path.abspath(a.db) if a.db else None)):
        if val is not None:
            os.environ[env] = val

    import uvicorn
    uvicorn.run("app.main:app", host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
