"""
Kiểm chứng chống OVERSELL giữa 2 bản sao.
Bắn N request giữ hàng đồng thời, chia đều cho 5001 và 5002, vào sản phẩm chỉ còn ít hàng.
Kỳ vọng: số request thành công đúng bằng số hàng còn lại, phần còn lại nhận 409.

Chạy: python scripts/concurrency_test.py --sku SP004 --n 20
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sku", default="SP004")
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--nodes", default="http://127.0.0.1:5001,http://127.0.0.1:5002")
    a = p.parse_args()
    nodes = a.nodes.split(",")

    before = requests.get(f"{nodes[0]}/inventory/{a.sku}", timeout=3).json()
    print(f"Trước: available={before['available']}")

    def hit(i):
        try:
            r = requests.post(f"{nodes[i % len(nodes)]}/reserve", json={"sku": a.sku, "quantity": 1}, timeout=15)
            return r.status_code, r.headers.get("X-Served-By")
        except requests.exceptions.RequestException as exc:
            return f"ERR {exc.__class__.__name__}", None

    with ThreadPoolExecutor(max_workers=a.n) as pool:
        results = list(pool.map(hit, range(a.n)))

    print("Kết quả theo status:", Counter(s for s, _ in results))
    print("Thành công theo node:", Counter(n for s, n in results if s == 201))
    after = requests.get(f"{nodes[1]}/inventory/{a.sku}", timeout=3).json()
    print(f"Sau: stock={after['stock']} reserved={after['reserved']} available={after['available']}")
    assert after["available"] >= 0, "OVERSELL!"
    print("OK: không oversell")


if __name__ == "__main__":
    main()
