"""
Bộ kiểm thử tự động toàn diện cho Module 1 – Service Registry & API Gateway.

Tự động khởi chạy Gateway và các mock backend trên dải port riêng (18000, 17001-17004)
nên KHÔNG ảnh hưởng tới Gateway đang chạy demo ở port 8000.

Chạy:
    python scripts/test_gateway.py
"""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import tempfile
import time

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GW_PORT = 18000
GW = f"http://127.0.0.1:{GW_PORT}"

procs: dict[str, subprocess.Popen] = {}
failures: list[str] = []
passed = 0


def check(name: str, ok: bool, detail: object = "") -> None:
    global passed
    if ok:
        passed += 1
        print(f"  [PASS] {name}", flush=True)
    else:
        failures.append(name)
        print(f"  [FAIL] {name}  <-- {detail}", flush=True)


def wait_for(predicate, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def start_gateway(tmp: str) -> None:
    cmd = [
        sys.executable,
        "run.py",
        "--port",
        str(GW_PORT),
        "--connect-timeout",
        "1.5",
        "--read-timeout",
        "2.0",
        "--health-interval",
        "1.0",
        "--health-threshold",
        "2",
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    log_file = open(os.path.join(tmp, "gateway.log"), "ab")
    procs["gateway"] = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log_file, stderr=log_file)


def start_backend(key: str, service: str, port: int, tmp: str, heartbeat: float = 0.0) -> None:
    cmd = [
        sys.executable,
        os.path.join("scripts", "mock_backend.py"),
        "--service",
        service,
        "--port",
        str(port),
        "--gateway",
        GW,
        "--heartbeat",
        str(heartbeat),
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    log_file = open(os.path.join(tmp, f"{key}.log"), "ab")
    procs[key] = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log_file, stderr=log_file)


def kill(*keys: str) -> None:
    for key in keys:
        proc = procs.pop(key, None)
        if proc is not None:
            proc.kill()
            proc.wait()


def run_suite(tmp: str) -> None:
    print("1. Khởi động Gateway và kiểm tra endpoint hệ thống")
    start_gateway(tmp)
    up = wait_for(lambda: requests.get(f"{GW}/health", timeout=2).status_code == 200)
    check("Gateway khởi động thành công (GET /health -> 200)", up)
    if not up:
        return

    r_root = requests.get(f"{GW}/", timeout=3)
    check("GET / trả thông tin Gateway", r_root.status_code == 200 and r_root.json().get("status") == "UP")
    check("Registry ban đầu rỗng", requests.get(f"{GW}/registry", timeout=3).json() == {})
    check(
        "Gọi service chưa có node -> 503 Service Unavailable",
        requests.get(f"{GW}/inventory", timeout=3).status_code == 503,
    )

    print("2. Kiểm tra validate POST /register và chống trùng node (dedup)")
    bad = requests.post(f"{GW}/register", json={"service_name": "inventory"}, timeout=3)
    check("Thiếu ip/port/url -> 400", bad.status_code == 400, bad.text)

    bad2 = requests.post(f"{GW}/register", json={"ip": "127.0.0.1", "port": 9999}, timeout=3)
    check("Thiếu service_name -> 400", bad2.status_code == 400, bad2.text)

    # Khởi động 2 node inventory (17001, 17002), 1 node order (17003), 1 node dịch vụ mới shipping (17004)
    start_backend("inv1", "inventory", 17001, tmp)
    start_backend("inv2", "inventory", 17002, tmp)
    start_backend("ord1", "order", 17003, tmp, heartbeat=1.5)
    start_backend("ship1", "shipping", 17004, tmp)

    ready = wait_for(
        lambda: len(requests.get(f"{GW}/registry", timeout=2).json().get("inventory", [])) == 2
        and len(requests.get(f"{GW}/registry", timeout=2).json().get("order", [])) == 1
        and len(requests.get(f"{GW}/registry", timeout=2).json().get("shipping", [])) == 1
    )
    check("Cả 4 node backend tự động báo danh thành công", ready, requests.get(f"{GW}/registry").json())

    # Gửi đăng ký trùng bằng nhiều định dạng khác nhau (ip+port, address, url)
    dup1 = requests.post(
        f"{GW}/register",
        json={"service_name": "inventory", "ip": "127.0.0.1", "port": 17001},
        timeout=3,
    )
    dup2 = requests.post(
        f"{GW}/register",
        json={"name": "inventory", "address": "127.0.0.1:17001"},
        timeout=3,
    )
    reg_now = requests.get(f"{GW}/registry", timeout=3).json()
    check(
        "Đăng ký trùng trả 200 (created=False) và không nhân đôi node",
        dup1.status_code == 200
        and dup2.status_code == 200
        and not dup1.json()["created"]
        and len(reg_now["inventory"]) == 2,
        (dup1.status_code, reg_now),
    )

    print("3. Kiểm tra cân bằng tải Round-Robin (index = (index + 1) % len(nodes))")
    targets = []
    served = []
    for _ in range(6):
        resp = requests.get(f"{GW}/inventory/items", timeout=3)
        targets.append(resp.headers.get("X-Gateway-Target"))
        served.append(resp.json()["served_by"])
    expected_cycle = [
        "http://127.0.0.1:17001",
        "http://127.0.0.1:17002",
    ] * 3
    # Chấp nhận bắt đầu từ 17001 hoặc 17002 (tuỳ thứ tự 2 tiến trình đăng ký trước)
    alt_cycle = [
        "http://127.0.0.1:17002",
        "http://127.0.0.1:17001",
    ] * 3
    check("6 request luân phiên chặt chẽ giữa 2 bản sao", targets in (expected_cycle, alt_cycle), targets)
    check("Giữ nguyên header X-Served-By từ backend", len(set(served)) == 2, served)

    details = requests.get(f"{GW}/registry/details", timeout=3).json()
    counts = [n["request_count"] for n in details["services"]["inventory"]["nodes"]]
    check("Thống kê /registry/details chia đều mỗi node 3 request", counts == [3, 3], counts)

    print("4. Kiểm tra giữ nguyên path, query, header Idempotency-Key & định tuyến động")
    r_order = requests.post(
        f"{GW}/checkout?mode=express",
        json={"sku": "SP001", "quantity": 2},
        headers={"Idempotency-Key": "11111111-2222-3333-4444-555555555555"},
        timeout=3,
    )
    body_order = r_order.json()
    check(
        "POST /checkout định tuyến sang 'order', giữ nguyên path/query/Idempotency-Key",
        r_order.status_code == 200
        and body_order["service"] == "order"
        and body_order["path"] == "/checkout"
        and body_order["query"].get("mode") == "express"
        and body_order["idempotency_key"] == "11111111-2222-3333-4444-555555555555",
        body_order,
    )

    r_alias = requests.get(f"{GW}/price/SP001?quantity=5", timeout=3)
    check(
        "Alias /price/... định tuyến đúng sang 'inventory'",
        r_alias.status_code == 200 and r_alias.json()["service"] == "inventory",
        r_alias.text,
    )

    r_dyn = requests.get(f"{GW}/shipping/track/999", timeout=3)
    check(
        "Service đăng ký động 'shipping' tự động định tuyến không cần sửa code Gateway",
        r_dyn.status_code == 200
        and r_dyn.json()["service"] == "shipping"
        and r_dyn.json()["path"] == "/shipping/track/999",
        r_dyn.text,
    )

    print("5. Kiểm tra chịu lỗi Timeout (ReadTimeout -> 503, không crash)")
    r_slow = requests.get(f"{GW}/inventory/slow?delay=3.5", timeout=10)
    check("Backend phản hồi chậm quá read-timeout -> trả 503", r_slow.status_code == 503, r_slow.text)
    check("Sau timeout, Gateway vẫn sống và phục vụ bình thường", requests.get(f"{GW}/inventory/ping", timeout=3).status_code == 200)

    print("6. Kiểm tra đồng thời lồng nhau (Re-entrant: Client -> Gateway -> Order -> Gateway -> Inventory)")
    with ThreadPoolExecutor(max_workers=25) as pool:
        futs = [
            pool.submit(
                requests.get,
                f"{GW}/order/chain?callback=/inventory/inner",
                timeout=10,
            )
            for _ in range(30)
        ]
        results = [f.result() for f in futs]
    ok_all = all(
        r.status_code == 200 and r.json()["callback_result"]["status_code"] == 200
        for r in results
    )
    check("30 request lồng nhau đồng thời đều 200, không deadlock threadpool", ok_all)

    print("7. Kiểm tra Passive Failover khi 1 node sập đột ngột (Failure Transparency)")
    kill("inv1")
    failover_ok = True
    for _ in range(4):
        resp = requests.get(f"{GW}/inventory/items", timeout=5)
        if resp.status_code != 200 or resp.json()["port"] != 17002:
            failover_ok = False
    reg_after = requests.get(f"{GW}/registry", timeout=3).json()
    check("Tắt đột ngột 17001 -> 4 request đều 200 qua 17002", failover_ok)
    check("Node chết 17001 đã tự động bị gỡ khỏi Registry", reg_after.get("inventory") == ["http://127.0.0.1:17002"], reg_after)

    print("8. Kiểm tra khi sập toàn bộ bản sao -> 503 và tự phục hồi khi node bật lại")
    kill("inv2")
    r_down = requests.get(f"{GW}/inventory/items", timeout=5)
    check("Chết hết node inventory -> trả 503, Gateway không crash", r_down.status_code == 503, r_down.text)
    check("Gateway /health vẫn UP", requests.get(f"{GW}/health", timeout=3).status_code == 200)

    start_backend("inv1_back", "inventory", 17001, tmp)
    recovered = wait_for(lambda: len(requests.get(f"{GW}/registry", timeout=2).json().get("inventory", [])) == 1)
    check("Node 17001 bật lại tự báo danh thành công", recovered)
    check("Request /inventory phục hồi 200 ngay lập tức", requests.get(f"{GW}/inventory/items", timeout=3).status_code == 200)

    print("9. Kiểm tra Active Health Check chủ động gỡ node chết khi không có traffic")
    kill("ship1")
    evicted = wait_for(lambda: "shipping" not in requests.get(f"{GW}/registry", timeout=2).json(), timeout=8)
    check("Active Health Check tự phát hiện và gỡ 'shipping' dù không ai gọi tới", evicted)

    print("10. Kiểm tra API POST /deregister chủ động")
    r_dereg = requests.post(
        f"{GW}/deregister",
        json={"service_name": "inventory", "url": "http://127.0.0.1:17001"},
        timeout=3,
    )
    check("POST /deregister gỡ node thành công (200)", r_dereg.status_code == 200 and r_dereg.json()["deregistered"])
    r_dereg_404 = requests.post(
        f"{GW}/deregister",
        json={"service_name": "inventory", "url": "http://127.0.0.1:17001"},
        timeout=3,
    )
    check("Gỡ lại node không tồn tại -> 404", r_dereg_404.status_code == 404)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="module1_test_", ignore_cleanup_errors=True) as tmp:
        try:
            run_suite(tmp)
        finally:
            kill(*list(procs.keys()))
            if failures:
                gw_log = os.path.join(tmp, "gateway.log")
                if os.path.exists(gw_log):
                    with open(gw_log, encoding="utf-8", errors="replace") as f:
                        print("\n--- gateway.log (30 dòng cuối) ---")
                        print("".join(f.readlines()[-30:]))

    print(f"\nTỔNG KẾT MODULE 1: {passed} PASS, {len(failures)} FAIL")
    if failures:
        print("Các mục FAIL:", failures)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
