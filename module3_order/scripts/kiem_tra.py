"""
Kiểm tra tự động Module 3, ghép với Module 2 THẬT và Gateway giả lập (module2_inventory/scripts).

Script tự bật/tắt tiến trình trên cổng 18000, 15001-15002, 16001-16002 với DB tạm, nên không đụng
tới server và dữ liệu đang chạy demo. Mất khoảng 1 phút.

Chạy: python scripts/kiem_tra.py
"""
import os
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

sys.stdout.reconfigure(encoding="utf-8")
M3 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M2 = os.path.join(os.path.dirname(M3), "module2_inventory")
GW = "http://127.0.0.1:18000"
TTL = 6
procs, failures = {}, []


def check(name, ok, info=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f"  <-- {info}"), flush=True)
    if not ok:
        failures.append(name)


def wait_for(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if cond():
                return True
        except (requests.exceptions.RequestException, ValueError, KeyError):
            pass
        time.sleep(0.2)
    return False


def start(name, tmp):
    kind, port = name.split(":")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HEARTBEAT_SECONDS": "1", "RECOVERY_INTERVAL": "1"}
    if kind == "gateway":
        cwd, cmd = M2, ["-m", "uvicorn", "mock_gateway:app", "--app-dir", "scripts", "--port", port,
                        "--log-level", "warning"]
    else:
        cwd = M2 if kind == "inventory" else M3
        cmd = ["run.py", "--port", port, "--gateway", GW, "--db", os.path.join(tmp, kind + ".db")]
        cmd += ["--ttl", str(TTL)] if kind == "inventory" else []
    with open(os.path.join(tmp, f"{kind}_{port}.log"), "ab") as out:
        procs[name] = subprocess.Popen([sys.executable, *cmd], cwd=cwd, env=env, stdout=out, stderr=out)


def kill(*names):
    """Tắt đột ngột (trên Windows là TerminateProcess), không cho tiến trình kịp dọn dẹp."""
    for n in names:
        p = procs.pop(n)
        p.kill()
        p.wait()


def registered(service, n):
    return lambda: len(requests.get(f"{GW}/registry", timeout=3).json().get(service, [])) == n


def buy(key, sku="SP002", quantity=1, **extra):
    return requests.post(f"{GW}/checkout", json={"sku": sku, "quantity": quantity, **extra},
                         headers={"Idempotency-Key": key}, timeout=20)


def order(key):
    return requests.get(f"{GW}/checkout/{key}", timeout=10).json()


def balance(acc="KH001"):
    return requests.get(f"{GW}/order/accounts/{acc}", timeout=10).json()["balance"]


def stock(sku="SP002"):
    p = requests.get(f"{GW}/inventory/{sku}", timeout=10).json()
    return p["stock"], p["reserved"]


def new():
    return str(uuid.uuid4())


INV, ORD = ("inventory:15001", "inventory:15002"), ("order:16001", "order:16002")


def run(tmp):
    start("gateway:18000", tmp)
    for n in INV + ORD:
        start(n, tmp)
    if not (wait_for(registered("inventory", 2), 30) and wait_for(registered("order", 2), 30)):
        check("Khởi động cụm", False, f"xem log trong {tmp}")
        return
    P = 250_000  # giá SP002

    print("1. Mua hàng thành công")
    b, (s, _) = balance(), stock()
    k = new()
    r = buy(k)
    check("200 SUCCESS", r.status_code == 200 and r.json()["status"] == "SUCCESS" and not r.json()["duplicate"], r.text)
    check("Trừ đúng tiền, đúng kho, không còn giữ chỗ", (balance(), stock()) == (b - P, (s - 1, 0)), (balance(), stock()))

    print("2. Retry 5 lần liên tiếp cùng mã")
    rs = [buy(k) for _ in range(5)]
    check("5 lần đều 200 và duplicate=true", all(r.status_code == 200 and r.json()["duplicate"] for r in rs))
    check("Tiền và kho không đổi", (balance(), stock()) == (b - P, (s - 1, 0)))

    print("3. 20 request cùng mã ĐỒNG THỜI trên 2 bản sao")
    b, (s, _), k = balance(), stock(), new()
    with ThreadPoolExecutor(20) as ex:
        rs = list(ex.map(lambda _: buy(k), range(20)))
    check("Tất cả 200", all(r.status_code == 200 for r in rs), [r.status_code for r in rs])
    check("Cả 2 bản sao đều tham gia", len({r.json().get("served_by") for r in rs}) == 2)
    check("Đúng 1 request trừ tiền, 19 request trùng", sum(not r.json().get("duplicate", True) for r in rs) == 1)
    check("Trừ tiền và kho đúng 1 lần", (balance(), stock()) == (b - P, (s - 1, 0)), (b, balance(), stock()))

    print("4. Mã UUID sai hoặc dùng lại cho đơn khác")
    r = requests.post(f"{GW}/checkout", json={"sku": "SP002", "quantity": 1}, timeout=10)
    check("Thiếu mã -> 400", r.status_code == 400, r.text)
    check("Không phải UUID -> 400", buy("abc").status_code == 400)
    check("Cùng mã, khác nội dung -> 422", buy(k, quantity=2).status_code == 422)

    print("5. Kho từ chối")
    b = balance()
    check("Hết hàng -> 409", buy(new(), "SP003", 99).status_code == 409)
    check("Sai mã sản phẩm -> 404", buy(new(), "KHONGCO").status_code == 404)
    check("Không mất tiền", balance() == b)

    print("6. Không đủ tiền")
    b, st, k = balance("KH002"), stock(), new()
    rs = [buy(k, account_id="KH002") for _ in range(2)]
    check("402, retry vẫn 402", [r.status_code for r in rs] == [402, 402], [r.text for r in rs])
    check("Không mất tiền, hàng được nhả ngay", (balance("KH002"), stock()) == (b, st))

    print("7. 10 khách tranh 1 sản phẩm cuối (SP004)")
    b = balance()
    with ThreadPoolExecutor(10) as ex:
        codes = sorted(r.status_code for r in ex.map(lambda _: buy(new(), "SP004"), range(10)))
    check("1 người mua được, 9 người 409", codes == [200] + [409] * 9, codes)
    check("Chỉ thu tiền 1 đơn", balance() == b - 20_000_000)

    print("8. Sập sau khi giữ hàng, client retry kịp")
    b, (s, _), k = balance(), stock(), new()
    check("Lần 1: 503", buy(k, crash_after_reserve=True).status_code == 503)
    check("Chưa trừ tiền", balance() == b)
    check("Retry: 200", buy(k).status_code == 200)
    check("Trừ đúng 1 lần", (balance(), stock()) == (b - P, (s - 1, 0)))

    print("9. Sập sau khi trừ tiền, client KHÔNG retry")
    b, (s, _), k = balance(), stock(), new()
    check("503", buy(k, crash_after_charge=True).status_code == 503)
    check("Job nền tự hoàn tất đơn", wait_for(lambda: order(k)["order_status"] == "COMPLETED", 5), order(k))
    check("Trừ đúng 1 lần", (balance(), stock()) == (b - P, (s - 1, 0)))

    print("10. Sập sau khi giữ hàng, retry khi phiếu đã hết hạn")
    b, st, k = balance(), stock(), new()
    buy(k, crash_after_reserve=True)
    time.sleep(TTL + 1.5)
    rs = [buy(k) for _ in range(2)]
    check("410, retry vẫn 410", [r.status_code for r in rs] == [410, 410], [r.text for r in rs])
    check("Chưa từng trừ tiền (VOIDED, không phải trừ rồi hoàn)", order(k)["payment_status"] == "VOIDED", order(k))
    check("Không mất tiền, hàng đã nhả", (balance(), stock()) == (b, st))

    print("11. Tắt hẳn Module 3 sau khi trừ tiền, bật lại khi phiếu đã hết hạn")
    b, st, k = balance(), stock(), new()
    buy(k, crash_after_charge=True)
    kill(*ORD)
    check("Module 3 tắt: Gateway trả 503", buy(new()).status_code == 503)
    time.sleep(TTL + 1.5)
    for n in ORD:
        start(n, tmp)
    check("Bật lại: tự hoàn tiền", wait_for(lambda: order(k)["order_status"] == "REFUNDED"), order(k))
    check("Số dư và kho như ban đầu", (balance(), stock()) == (b, st), (b, balance(), st, stock()))
    check("Retry mã cũ -> 410, không trừ lại", buy(k).status_code == 410 and balance() == b)

    print("12. Kho chết")
    wait_for(registered("order", 2))
    kill(INV[0])
    b, k = balance(), new()
    r = buy(k)
    r = r if r.status_code == 200 else buy(k)
    check("Chết 1 bản sao: vẫn mua được (tối đa 1 lần retry)", r.status_code == 200, r.text)
    check("Trừ đúng 1 lần", balance() == b - P)
    kill(INV[1])
    b, k = balance(), new()
    check("Chết cả 2: 503, không crash", buy(k).status_code == 503)
    check("Không mất tiền", balance() == b)
    for n in INV:
        start(n, tmp)
    wait_for(registered("inventory", 2))
    check("Kho sống lại, gửi lại cùng mã: 200", buy(k).status_code == 200)
    check("Trừ đúng 1 lần", balance() == b - P)

    print("13. Gateway khởi động lại (mất danh sách trong RAM)")
    kill("gateway:18000")
    start("gateway:18000", tmp)
    check("Module 3 tự báo danh lại", wait_for(registered("order", 2)))

    print("14. Đối soát")
    pays = requests.get(f"{GW}/order/payments", timeout=10).json()["items"]
    spent = sum(p["amount"] for p in pays if p["status"] == "SUCCESS")
    check("Tổng tiền SUCCESS = số dư đã giảm", 100_000_000 - balance() == spent, (balance(), spent))


def main():
    with tempfile.TemporaryDirectory(prefix="module3_", ignore_cleanup_errors=True) as tmp:
        try:
            run(tmp)
        finally:
            kill(*list(procs))
            if failures:
                for f in sorted(os.listdir(tmp)):
                    if f.endswith(".log"):
                        with open(os.path.join(tmp, f), encoding="utf-8", errors="replace") as log:
                            print(f"\n--- {f} (30 dòng cuối)\n" + "".join(log.readlines()[-30:]))
    print("\nTỔNG KẾT:", "TẤT CẢ PASS" if not failures else f"{len(failures)} FAIL: {failures}")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
