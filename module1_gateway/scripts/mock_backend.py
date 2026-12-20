"""
Backend giả lập siêu nhẹ phục vụ tự kiểm thử độc lập cho Module 1 (Gateway).

Chức năng:
- Tự động báo danh POST /register lên Gateway khi khởi động (có retry).
- Cung cấp GET /health cho Active Health Checker.
- Echo lại method, path, query, body, header Idempotency-Key và X-Served-By.
- Hỗ trợ ?delay=<giây> để giả lập node xử lý chậm (test ReadTimeout -> 503).
- Hỗ trợ ?callback=<đường_dẫn> để gọi ngược lại Gateway (test đồng thời lồng nhau).

Ví dụ chạy thủ công:
    python scripts/mock_backend.py --service demo --port 7001
    python scripts/mock_backend.py --service demo --port 7002
"""
import argparse
import os
import threading
import time

from fastapi import FastAPI, Request, Response
import requests
import uvicorn


def create_app(service: str, port: int, gateway: str, heartbeat: float) -> FastAPI:
    instance_id = f"mock-{service}:{port}"
    app = FastAPI(title=f"Mock Backend {instance_id}")

    def register_loop() -> None:
        payload = {
            "service_name": service,
            "ip": "127.0.0.1",
            "port": port,
            "url": f"http://127.0.0.1:{port}",
            "instance_id": instance_id,
        }
        while True:
            try:
                resp = requests.post(f"{gateway.rstrip('/')}/register", json=payload, timeout=2)
                if resp.ok:
                    if heartbeat <= 0:
                        return
                    time.sleep(heartbeat)
                    continue
            except requests.exceptions.RequestException:
                pass
            time.sleep(1)

    @app.on_event("startup")
    def on_startup() -> None:
        threading.Thread(target=register_loop, daemon=True).start()

    @app.get("/health")
    def health():
        return {"status": "UP", "service": service, "served_by": instance_id}

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def echo(path: str, request: Request, response: Response):
        delay = float(request.query_params.get("delay", "0"))
        if delay > 0:
            time.sleep(delay)

        callback = request.query_params.get("callback")
        callback_result = None
        if callback:
            cb_url = f"{gateway.rstrip('/')}/{callback.lstrip('/')}"
            cb_resp = requests.get(cb_url, timeout=8)
            callback_result = {"status_code": cb_resp.status_code, "data": cb_resp.json()}

        response.headers["X-Served-By"] = instance_id
        return {
            "served_by": instance_id,
            "service": service,
            "port": port,
            "method": request.method,
            "path": f"/{path}",
            "query": dict(request.query_params),
            "idempotency_key": request.headers.get("idempotency-key"),
            "callback_result": callback_result,
        }

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock Backend cho test Module 1")
    parser.add_argument("--service", default=os.getenv("MOCK_SERVICE", "demo"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MOCK_PORT", "7001")))
    parser.add_argument("--gateway", default=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--heartbeat", type=float, default=0.0)
    args = parser.parse_args()

    app = create_app(args.service, args.port, args.gateway, args.heartbeat)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
