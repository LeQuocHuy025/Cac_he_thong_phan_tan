"""
Tự chạy demo + tự kiểm tra đúng/sai cho Module 2.

Yêu cầu: 2 bản sao đang chạy (5001 và 5002). Nên chạy với --ttl ngắn (vd 10-30 giây).
Chạy:   python scripts/demo_check.py            (chạy một lèo)
Hoặc:   python scripts/demo_check.py --tung-buoc  (dừng từng phần để báo cáo)
Kết quả: mỗi kiểm tra in [PASS] hoặc [FAIL], cuối cùng in tổng kết.
"""
import argparse
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

N1, N2 = "http://127.0.0.1:5001", "http://127.0.0.1:5002"
passed = failed = 0
STEP_MODE = False  # bật bằng --tung-buoc: dừng sau mỗi phần để bạn vừa chạy vừa thuyết trình


def check(desc: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"   [PASS] {desc}")
    else:
        failed += 1
        print(f"   [FAIL] {desc}   <-- {detail}")
    return ok


def section(title: str) -> None:
    if STEP_MODE:
        input("\n>> Nhấn Enter để chạy phần tiếp theo...")
    print(f"\n=== {title} ===")


def get(url, **kw):
    return requests.get(url, timeout=5, **kw)


def post(url, body=None):
    return requests.post(url, json=body, timeout=15)


def item(node, sku):
    return get(f"{node}/inventory/{sku}").json()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n1", default=N1)
    p.add_argument("--n2", default=N2)
    p.add_argument("--tung-buoc", action="store_true",
                   help="Dừng sau mỗi phần, nhấn Enter mới chạy tiếp (để vừa chạy vừa báo cáo)")
    a = p.parse_args()
    global STEP_MODE
    STEP_MODE = a.tung_buoc
    n1, n2 = a.n1, a.n2

    # ---------------------------------------------------------------- 0
    section("0. Kiểm tra 2 bản sao đang sống (/health)")
    try:
        h1, h2 = get(f"{n1}/health").json(), get(f"{n2}/health").json()
    except requests.exceptions.RequestException as exc:
        print(f"Không kết nối được 5001/5002: {exc.__class__.__name__}. Hãy bật 2 bản sao trước.")
        sys.exit(2)
    check("Bản sao 5001 trả status UP", h1.get("status") == "UP", str(h1))
    check("Bản sao 5002 trả status UP", h2.get("status") == "UP", str(h2))
    check("Hai bản sao là 2 tiến trình khác nhau (served_by khác nhau)",
          h1.get("served_by") != h2.get("served_by"))

    # ---------------------------------------------------------------- 1
    section("1. Xem kho: GET /inventory")
    inv1, inv2 = get(f"{n1}/inventory").json(), get(f"{n2}/inventory").json()
    strip = lambda d: d["items"]
    check("5001 và 5002 trả CÙNG dữ liệu kho (dùng chung DB)", strip(inv1) == strip(inv2))
    check("available = stock - reserved ở mọi sản phẩm",
          all(i["available"] == i["stock"] - i["reserved"] for i in inv1["items"]))
    skus = {i["sku"]: i for i in inv1["items"]}
    usable = [s for s, i in skus.items() if i["available"] >= 3]
    if not usable:
        print("Không còn sản phẩm nào đủ hàng để demo. Hãy xoá thư mục data rồi bật lại 2 bản sao.")
        sys.exit(2)
    X = usable[0]
    print(f"   (dùng sản phẩm {X} cho các bước giữ hàng; hiện available={skus[X]['available']})")

    # ---------------------------------------------------------------- 2
    section("2. Báo giá có chiết khấu: GET /price")
    base = skus[X]["base_price"]
    q1 = get(f"{n1}/price/{X}?quantity=1").json()
    q5 = get(f"{n2}/price/{X}?quantity=5").json()
    q10 = get(f"{n1}/price/{X}?quantity=10").json()
    check("Mua 1 cái: không giảm giá", q1["unit_price"] == base and q1["discount_percent"] == 0, str(q1))
    check("Mua 5 cái: giảm 5%", abs(q5["unit_price"] - base * 0.95) < 0.01 and q5["discount_percent"] == 5, str(q5))
    check("Mua 10 cái: giảm 10%", abs(q10["unit_price"] - base * 0.90) < 0.01 and q10["discount_percent"] == 10, str(q10))
    check("Tổng tiền = đơn giá x số lượng", abs(q5["total_price"] - q5["unit_price"] * 5) < 0.01)
    check("Sản phẩm không tồn tại: 404", get(f"{n1}/price/KHONGCO?quantity=1").status_code == 404)

    # ---------------------------------------------------------------- 3
    section("3. Giữ hàng (soft-state): POST /reserve")
    before = item(n2, X)
    r = post(f"{n1}/reserve", {"sku": X, "quantity": 2})
    res = r.json()
    check("Giữ hàng ở 5001: HTTP 201 và status HELD", r.status_code == 201 and res.get("status") == "HELD", r.text)
    ttl = res.get("ttl_seconds", 30)
    after = item(n2, X)
    check("5002 thấy ngay số bị giữ tăng thêm 2 (dùng chung DB)", after["reserved"] == before["reserved"] + 2,
          f"{before['reserved']} -> {after['reserved']}")
    check("Tồn kho GỐC (stock) KHÔNG bị trừ khi mới giữ", after["stock"] == before["stock"])
    check("available giảm đi 2", after["available"] == before["available"] - 2)
    check("Có expired_at (thời hạn TTL)", bool(res.get("expired_at")))
    rid = res["reservation_id"]

    section("3b. Lỗi khi giữ hàng")
    r = post(f"{n1}/reserve", {"sku": X, "quantity": 100000})
    check("Giữ quá số lượng còn: 409 OutOfStock", r.status_code == 409 and "OutOfStock" in r.text, r.text)
    check("Sản phẩm không tồn tại: 404", post(f"{n1}/reserve", {"sku": "KHONGCO", "quantity": 1}).status_code == 404)
    check("Số lượng = 0: bị từ chối 422", post(f"{n1}/reserve", {"sku": X, "quantity": 0}).status_code == 422)

    # ---------------------------------------------------------------- 4
    section("4. Chống giữ trùng khi client retry (order_id)")
    oid = "ORD-" + uuid.uuid4().hex[:8]
    b = item(n1, X)["reserved"]
    r1 = post(f"{n1}/reserve", {"sku": X, "quantity": 1, "order_id": oid})
    r2 = post(f"{n2}/reserve", {"sku": X, "quantity": 1, "order_id": oid})
    check("Lần 1: 201 (tạo mới)", r1.status_code == 201, str(r1.status_code))
    check("Lần 2 (gửi sang bản sao KHÁC): 200 và cùng reservation_id",
          r2.status_code == 200 and r2.json()["reservation_id"] == r1.json()["reservation_id"], r2.text)
    check("Kho chỉ bị giữ 1 cái, không phải 2", item(n1, X)["reserved"] == b + 1)
    post(f"{n1}/reserve/{r1.json()['reservation_id']}/cancel")

    # ---------------------------------------------------------------- 5
    section("5. Xác nhận thanh toán: POST /reserve/{id}/confirm")
    s0 = item(n1, X)
    r = post(f"{n2}/reserve", {"sku": X, "quantity": 1, "order_id": "PAY-" + uuid.uuid4().hex[:6]})
    pid = r.json()["reservation_id"]
    c = post(f"{n1}/reserve/{pid}/confirm")   # giữ ở 5002, xác nhận ở 5001
    check("Giữ ở 5002, xác nhận ở 5001: PAID", c.status_code == 200 and c.json()["status"] == "PAID", c.text)
    s1 = item(n2, X)
    check("Lúc này tồn kho gốc mới bị trừ đúng 1", s1["stock"] == s0["stock"] - 1, f"{s0['stock']} -> {s1['stock']}")
    c2 = post(f"{n2}/reserve/{pid}/confirm")
    check("Confirm lần 2: vẫn 200 (idempotent)", c2.status_code == 200 and c2.json()["status"] == "PAID")
    check("Confirm lần 2 KHÔNG trừ kho thêm", item(n1, X)["stock"] == s1["stock"])
    check("Huỷ phiếu đã thanh toán: 409", post(f"{n1}/reserve/{pid}/cancel").status_code == 409)
    check("Confirm id không tồn tại: 404", post(f"{n1}/reserve/{uuid.uuid4()}/confirm").status_code == 404)

    # ---------------------------------------------------------------- 6
    section("6. Huỷ giữ hàng: POST /reserve/{id}/cancel")
    b = item(n1, X)["reserved"]
    cid = post(f"{n1}/reserve", {"sku": X, "quantity": 2}).json()["reservation_id"]
    check("Sau khi giữ, reserved tăng 2", item(n1, X)["reserved"] == b + 2)
    c = post(f"{n2}/reserve/{cid}/cancel")
    check("Huỷ: status CANCELLED", c.status_code == 200 and c.json()["status"] == "CANCELLED", c.text)
    check("Hàng được nhả NGAY (không chờ TTL)", item(n1, X)["reserved"] == b)

    # ---------------------------------------------------------------- 7
    section("7. Chống bán vượt tồn kho khi 2 bản sao nhận đơn cùng lúc")
    inv = get(f"{n1}/inventory").json()["items"]
    cand = sorted([i for i in inv if i["available"] > 0 and i["sku"] != X] or
                  [i for i in inv if i["available"] > 0], key=lambda i: i["available"])
    if not cand:
        print("   (bỏ qua: không còn sản phẩm nào có hàng)")
        Y = None
    else:
        Y, avail = cand[0]["sku"], cand[0]["available"]
        n = min(avail + 10, 60)
        print(f"   {Y} còn {avail} cái. Bắn {n} request giữ 1 cái cùng lúc, chia đều 2 bản sao...")
        nodes = [n1, n2]

        def hit(i):
            return post(f"{nodes[i % 2]}/reserve", {"sku": Y, "quantity": 1})

        with ThreadPoolExecutor(max_workers=n) as pool:
            rs = list(pool.map(hit, range(n)))
        ok = sum(1 for r in rs if r.status_code == 201)
        full = sum(1 for r in rs if r.status_code == 409)
        print(f"   Kết quả: {ok} thành công (201), {full} bị từ chối (409)")
        check(f"Số thành công đúng bằng số hàng còn ({avail})", ok == min(avail, n), f"{ok} != {avail}")
        check("Phần còn lại đều bị 409, không có lỗi khác", ok + full == n)
        check("available cuối cùng không âm", item(n2, Y)["available"] >= 0)
        check("available cuối cùng = 0 (bán hết, không vượt)", item(n2, Y)["available"] == 0)

    # ---------------------------------------------------------------- 8
    section(f"8. Soft-state: tự nhả hàng sau TTL ({ttl}s) - cần chờ")
    print(f"   Phiếu giữ hàng ở mục 3 sẽ hết hạn. Đang chờ {ttl + 2} giây, đừng tắt script...")
    for left in range(ttl + 2, 0, -5):
        print(f"   ...còn {left}s", flush=True)
        time.sleep(min(5, left))
    g = get(f"{n2}/reserve/{rid}").json()
    check("Phiếu không thanh toán: status chuyển EXPIRED", g["status"] == "EXPIRED", g["status"])
    c = post(f"{n1}/reserve/{rid}/confirm")
    check("Confirm phiếu đã hết hạn: 410", c.status_code == 410, str(c.status_code))
    if Y:
        check(f"Hàng {Y} đã tự nhả: available trở lại {avail}", item(n1, Y)["available"] == avail,
              str(item(n1, Y)))
    check("Không còn hàng nào bị giữ (reserved = 0) ở mọi sản phẩm",
          all(i["reserved"] == 0 for i in get(f"{n1}/inventory").json()["items"]),
          str([(i["sku"], i["reserved"]) for i in get(f"{n1}/inventory").json()["items"]]))

    # ---------------------------------------------------------------- summary
    print("\n" + "=" * 60)
    print(f"TỔNG KẾT: {passed} PASS, {failed} FAIL")
    print("=" * 60)
    print("""
Còn 2 phần làm tay (script không tự tắt server được):
 - Chịu lỗi: nhấn Ctrl+C ở terminal 5002, rồi gọi http://127.0.0.1:5001/inventory, vẫn chạy bình thường.
 - Báo danh Gateway: bật python scripts\\mock_gateway.py, rồi POST http://127.0.0.1:5001/admin/register
   phải trả {"registered": true}.""")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
