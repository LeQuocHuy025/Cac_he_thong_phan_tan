"""
Kiểm thử tích hợp Gateway THẬT (Module 1) với Module 2 THẬT (2 bản sao Inventory)
và Module 3 THẬT (nếu thư mục ../module3_order đã được merge).

Dùng port tạm (18100, 15101-15102, 16101-16102) và DB tạm nên không đụng dữ liệu demo.

Chạy:
    python scripts/test_integration.py
"""
import os
import subprocess
import sys
import tempfile
import time
import uuid

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

M1 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(M1)
M2 = os.path.join(REPO_ROOT, "module2_inventory")
M3 = os.path.join(REPO_ROOT, "module3_order")

GW_PORT = 18100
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


def wait_for(cond, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def start_proc(name: str, cmd: list[str], cwd: str, tmp: str, extra_env: dict | None = None) -> None:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(extra_env or {})}
    log_f = open(os.path.join(tmp, f"{name}.log"), "ab")
    procs[name] = subprocess.Popen([sys.executable, *cmd], cwd=cwd, env=env, stdout=log_f, stderr=log_f)


def kill(*names: str) -> None:
    for name in names:
        proc = procs.pop(name, None)
        if proc is not None:
            proc.kill()
            proc.wait()


def run(tmp: str) -> None:
    if not os.path.isdir(M2):
        check("Tìm thấy thư mục module2_inventory", False, f"Không thấy {M2}")
        return

    print("1. Khởi động Module 1 Gateway THẬT + 2 bản sao Module 2 Inventory THẬT")
    start_proc("gateway", ["run.py", "--port", str(GW_PORT), "--health-interval", "3"], M1, tmp)
    check("Gateway sẵn sàng", wait_for(lambda: requests.get(f"{GW}/health", timeout=2).status_code == 200))

    inv_db = os.path.join(tmp, "inventory.db")
    start_proc("inv1", ["run.py", "--port", "15101", "--gateway", GW, "--ttl", "15", "--db", inv_db], M2, tmp)
    start_proc("inv2", ["run.py", "--port", "15102", "--gateway", GW, "--ttl", "15", "--db", inv_db], M2, tmp)

    inv_ready = wait_for(lambda: len(requests.get(f"{GW}/registry", timeout=2).json().get("inventory", [])) == 2)
    check("2 bản sao Module 2 tự động báo danh vào Gateway THẬT", inv_ready, requests.get(f"{GW}/registry").json())

    print("2. Kiểm tra Round-Robin & các API của Module 2 đi qua Gateway THẬT")
    served_by = []
    for _ in range(4):
        r = requests.get(f"{GW}/inventory", timeout=5)
        served_by.append(r.headers.get("X-Served-By"))
    check("4 lần GET /inventory luân phiên giữa 2 bản sao Module 2", len(set(served_by)) == 2 and served_by[0] != served_by[1], served_by)

    r_sku = requests.get(f"{GW}/inventory/SP001", timeout=5)
    check("GET /inventory/SP001 -> 200", r_sku.status_code == 200 and r_sku.json()["sku"] == "SP001", r_sku.text)

    r_price = requests.get(f"{GW}/inventory/price/SP001?quantity=5", timeout=5)
    check("GET /inventory/price/SP001?quantity=5 -> 200", r_price.status_code == 200, r_price.text)

    order_id = str(uuid.uuid4())
    r_res = requests.post(
        f"{GW}/inventory/reserve",
        json={"sku": "SP001", "quantity": 2, "order_id": order_id},
        timeout=5,
    )
    check("POST /inventory/reserve -> 201 HELD", r_res.status_code == 201 and r_res.json()["status"] == "HELD", r_res.text)
    res_id = r_res.json()["reservation_id"]

    r_conf = requests.post(f"{GW}/inventory/reserve/{res_id}/confirm", timeout=5)
    check("POST /inventory/reserve/{id}/confirm -> 200 PAID", r_conf.status_code == 200 and r_conf.json()["status"] == "PAID", r_conf.text)

    if os.path.isdir(M3):
        print("3. Phát hiện module3_order -> Kiểm thử ghép đầy đủ cả 3 Module THẬT")
        pay_db = os.path.join(tmp, "payment.db")
        start_proc("ord1", ["run.py", "--port", "16101", "--gateway", GW, "--db", pay_db], M3, tmp, {"HEARTBEAT_SECONDS": "2"})
        start_proc("ord2", ["run.py", "--port", "16102", "--gateway", GW, "--db", pay_db], M3, tmp, {"HEARTBEAT_SECONDS": "2"})
        ord_ready = wait_for(lambda: len(requests.get(f"{GW}/registry", timeout=2).json().get("order", [])) == 2)
        check("2 bản sao Module 3 tự báo danh vào Gateway THẬT", ord_ready)

        key = str(uuid.uuid4())
        b_before = requests.get(f"{GW}/order/accounts/KH001", timeout=5).json()["balance"]
        r_buy1 = requests.post(
            f"{GW}/checkout",
            json={"sku": "SP002", "quantity": 1, "account_id": "KH001"},
            headers={"Idempotency-Key": key},
            timeout=12,
        )
        check("POST /checkout qua Gateway -> 200 SUCCESS", r_buy1.status_code == 200 and r_buy1.json()["status"] == "SUCCESS", r_buy1.text)

        # Retry 3 lần cùng Idempotency-Key qua Gateway
        retries = [
            requests.post(
                f"{GW}/checkout",
                json={"sku": "SP002", "quantity": 1, "account_id": "KH001"},
                headers={"Idempotency-Key": key},
                timeout=12,
            )
            for _ in range(3)
        ]
        b_after = requests.get(f"{GW}/order/accounts/KH001", timeout=5).json()["balance"]
        check(
            "Retry 3 lần cùng Idempotency-Key -> đều 200 duplicate=true, chỉ trừ tiền 1 lần",
            all(r.status_code == 200 and r.json()["duplicate"] for r in retries) and (b_before - b_after == 250_000),
            (b_before, b_after),
        )
    else:
        print("3. (Bỏ qua kiểm thử Module 3 THẬT vì nhánh hiện tại chưa merge module3_order)")

    print("4. Kiểm tra Failover khi tắt 1 bản sao Module 2 và 503 khi tắt hết")
    kill("inv1")
    r_after_one_down = requests.get(f"{GW}/inventory", timeout=5)
    check("Tắt bản sao 15101 -> GET /inventory vẫn 200 qua bản sao 15102", r_after_one_down.status_code == 200)

    kill("inv2")
    r_all_down = requests.get(f"{GW}/inventory", timeout=5)
    check("Tắt nốt bản sao 15102 -> Gateway trả 503, không crash", r_all_down.status_code == 503)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="module1_int_", ignore_cleanup_errors=True) as tmp:
        try:
            run(tmp)
        finally:
            kill(*list(procs.keys()))
            if failures:
                for fn in sorted(os.listdir(tmp)):
                    if fn.endswith(".log"):
                        with open(os.path.join(tmp, fn), encoding="utf-8", errors="replace") as f:
                            print(f"\n--- {fn} (20 dòng cuối) ---")
                            print("".join(f.readlines()[-20:]))

    print(f"\nTỔNG KẾT TÍCH HỢP: {passed} PASS, {len(failures)} FAIL")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
