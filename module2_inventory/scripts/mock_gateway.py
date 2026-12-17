"""
GATEWAY GIẢ LẬP (Module 1) - CHỈ ĐỂ TEST GHÉP KHI CHƯA CÓ CODE CỦA VÕ GIA HUY.
Làm đúng theo quy định nhóm:
  - POST /register : node backend báo danh, lưu vào RAM (dict: tên service -> danh sách node)
  - Catch-all route: hứng mọi request, chọn node bằng Round-Robin
                     index = (index + 1) % len(nodes), rồi forward nguyên đường dẫn xuống node
  - Gọi node thất bại (chết / quá thời gian) -> gỡ node khỏi Registry, thử node kế tiếp;
    hết node -> trả 503, không crash. Node bật lại sẽ tự báo danh lại.
  - Gọi requests trong threadpool để Gateway xử lý được nhiều request cùng lúc
    (Module 3 đang chờ Gateway lại gọi ngược qua Gateway sang Module 2).

Cách chọn service theo đoạn đầu của đường dẫn:
  /inventory/...  -> service "inventory" (Module 2)
  /checkout       -> service "order"     (Module 3)

Chạy: python scripts/mock_gateway.py        (port 8000)
"""
import uvicorn
import requests
from fastapi import FastAPI, Request, Response
from starlette.concurrency import run_in_threadpool

app = FastAPI()
registry: dict[str, list[str]] = {}   # {"inventory": ["http://127.0.0.1:5001", ...]}
rr_index: dict[str, int] = {}
ROUTE_ALIAS = {"checkout": "order", "reserve": "inventory", "price": "inventory"}


@app.post("/register")
async def register(body: dict):
    name = body.get("service_name") or body.get("name")
    url = body.get("url") or f"http://{body['ip']}:{body['port']}"
    nodes = registry.setdefault(name, [])
    if url not in nodes:          # không thêm trùng khi node báo danh lại
        nodes.append(url)
    print(f"[REGISTRY] {name}: {nodes}", flush=True)
    return {"registered": True, "service": name, "nodes": nodes}


@app.get("/registry")
async def show_registry():
    return registry


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def forward(path: str, request: Request):
    first = path.split("/", 1)[0]
    service = first if first in registry else ROUTE_ALIAS.get(first, first)
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
    while True:
        nodes = registry.get(service, [])
        if not nodes:
            print(f"[GATEWAY] {request.method} /{path}: không còn node nào của '{service}' -> 503", flush=True)
            return Response(f'{{"error":"Service Unavailable: {service}"}}', 503, media_type="application/json")
        i = rr_index[service] = (rr_index.get(service, -1) + 1) % len(nodes)   # Round-Robin
        node = nodes[i]
        try:
            r = await run_in_threadpool(requests.request, request.method, f"{node}/{path}",
                                        params=dict(request.query_params), data=body,
                                        headers=headers, timeout=5)
        except requests.exceptions.RequestException as exc:
            print(f"[GATEWAY] {node} lỗi {exc.__class__.__name__} -> gỡ khỏi Registry, thử node khác", flush=True)
            if node in nodes:
                nodes.remove(node)
            continue
        print(f"[GATEWAY] {request.method} /{path} -> {node} ({r.status_code})", flush=True)
        return Response(r.content, r.status_code, media_type="application/json")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
