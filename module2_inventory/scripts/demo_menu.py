"""
DEMO TỪNG CHỨC NĂNG (menu chọn số).

Mỗi lần bạn chọn 1 số, script chỉ chạy ĐÚNG 1 chức năng, rồi in ra:
  1) Request gửi đi           (GỬI)
  2) Kết quả server trả về     (NHẬN)
  3) Kết quả mong đợi + tự so sánh  ([ĐÚNG] / [SAI])
Sau đó dừng lại chờ bạn nhấn Enter mới quay về menu.

Yêu cầu: 2 bản sao đang chạy ở 5001 và 5002.
Chạy:   python scripts/demo_menu.py
"""
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

N1, N2 = "http://127.0.0.1:5001", "http://127.0.0.1:5002"
last_reservation = {"id": None, "node": None}   # nhớ phiếu gần nhất để dùng cho xác nhận/huỷ


# ------------------------------------------------------------------ tiện ích in
def line():
    print("-" * 70)


def title(text):
    print("\n" + "=" * 70)
    print("  " + text)
    print("=" * 70)


def call(method, url, body=None, show=True):
    if show:
        print(f"\n>> GỬI:  {method} {url}")
        if body is not None:
            print(f"         body = {json.dumps(body, ensure_ascii=False)}")
    try:
        r = requests.request(method, url, json=body, timeout=15)
    except requests.exceptions.RequestException as exc:
        print(f"<< NHẬN: KHÔNG KẾT NỐI ĐƯỢC ({exc.__class__.__name__}). Server này đã bật chưa?")
        return None, None
    try:
        data = r.json()
    except ValueError:
        data = r.text
    if show:
        print(f"<< NHẬN: HTTP {r.status_code}")
        print("   " + json.dumps(data, ensure_ascii=False, indent=2).replace("\n", "\n   "))
    return r.status_code, data


def expect(desc, ok):
    print(f"   [{'ĐÚNG' if ok else 'SAI '}] {desc}")
    return ok


def ask(prompt, default):
    v = input(f"{prompt} [Enter = {default}]: ").strip()
    return v or str(default)


def product(node, sku):
    _, d = call("GET", f"{node}/inventory/{sku}", show=False)
    return d if isinstance(d, dict) and "stock" in d else None


def print_stock(label, p):
    print(f"   {label}: stock={p['stock']}  reserved={p['reserved']}  available={p['available']}")


def local_time(iso_utc):
    """Đổi giờ UTC trong DB (đuôi Z) sang giờ máy của bạn để dễ đọc."""
    dt = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%H:%M:%S")


def other(node):
    return N2 if node == N1 else N1


# ------------------------------------------------------------------ các chức năng
def f_health():
    title("1. HEALTH: kiểm tra 2 bản sao còn sống")
    s1, d1 = call("GET", f"{N1}/health")
    s2, d2 = call("GET", f"{N2}/health")
    line()
    print("KẾT QUẢ MONG ĐỢI: cả 2 trả 200, status UP, served_by khác nhau")
    expect("5001 trả 200 và UP", s1 == 200 and d1.get("status") == "UP")
    expect("5002 trả 200 và UP", s2 == 200 and d2.get("status") == "UP")
    if s1 == 200 and s2 == 200:
        expect("Là 2 tiến trình khác nhau (served_by khác nhau)", d1["served_by"] != d2["served_by"])


def f_inventory():
    title("2. XEM KHO: GET /inventory (gọi cả 2 bản sao)")
    s1, d1 = call("GET", f"{N1}/inventory")
    s2, d2 = call("GET", f"{N2}/inventory", show=False)
    print(f"\n>> GỬI:  GET {N2}/inventory   (kết quả giống trên, chỉ khác served_by)")
    if s1 != 200 or s2 != 200:
        return
    line()
    print(f"   {'SKU':6} {'Tên':22} {'stock':>6} {'reserved':>9} {'available':>10}")
    for i in d1["items"]:
        print(f"   {i['sku']:6} {i['name'][:22]:22} {i['stock']:>6} {i['reserved']:>9} {i['available']:>10}")
    line()
    print("KẾT QUẢ MONG ĐỢI: 2 bản sao trả cùng dữ liệu, available = stock - reserved")
    expect("5001 và 5002 thấy CÙNG dữ liệu kho", d1["items"] == d2["items"])
    expect("available = stock - reserved ở mọi sản phẩm",
           all(i["available"] == i["stock"] - i["reserved"] for i in d1["items"]))


def f_one():
    title("3. XEM 1 SẢN PHẨM: GET /inventory/{sku}")
    sku = ask("Nhập mã sản phẩm", "SP001")
    s, d = call("GET", f"{N1}/inventory/{sku}")
    line()
    print("KẾT QUẢ MONG ĐỢI: 200 nếu mã có thật, 404 nếu mã không tồn tại")
    expect(f"Trả về {'200' if s == 200 else s}", s in (200, 404))


def f_price():
    title("4. BÁO GIÁ: GET /price/{sku}?quantity=")
    sku = ask("Nhập mã sản phẩm", "SP001")
    qty = int(ask("Nhập số lượng (thử 1, 5, 10)", 5))
    s, d = call("GET", f"{N1}/price/{sku}?quantity={qty}")
    if s != 200:
        return
    p = product(N1, sku)
    pct = 10 if qty >= 10 else 5 if qty >= 5 else 0
    unit = round(p["base_price"] * (1 - pct / 100), 2)
    line()
    print(f"KẾT QUẢ MONG ĐỢI: giá gốc {p['base_price']:.0f}, mua {qty} cái giảm {pct}%"
          f" => đơn giá {unit:.0f}, tổng {unit * qty:.0f}")
    expect(f"Giảm đúng {pct}%", d["discount_percent"] == pct)
    expect(f"Đơn giá = {unit:.0f}", abs(d["unit_price"] - unit) < 0.01)
    expect(f"Tổng = {unit * qty:.0f}", abs(d["total_price"] - unit * qty) < 0.01)


def f_reserve():
    title("5. GIỮ HÀNG: POST /reserve (soft-state, KHÔNG trừ kho gốc)")
    sku = ask("Nhập mã sản phẩm", "SP001")
    qty = int(ask("Nhập số lượng", 2))
    node = N2 if ask("Gửi tới bản sao nào (gõ 5001 hoặc 5002)", 5001) in ("2", "5002") else N1
    before = product(N1, sku)
    if not before:
        print("Không tìm thấy sản phẩm.")
        return
    print_stock("TRƯỚC khi giữ", before)
    s, d = call("POST", f"{node}/reserve", {"sku": sku, "quantity": qty})
    after = product(other(node), sku)
    print(f"\n   (đọc lại kho từ bản sao KIA: {other(node)})")
    print_stock("SAU khi giữ ", after)
    line()
    if s == 201:
        last_reservation.update(id=d["reservation_id"], node=node)
        print(f"KẾT QUẢ MONG ĐỢI: 201, HELD, stock giữ nguyên {before['stock']}, "
              f"reserved {before['reserved']} -> {before['reserved'] + qty}")
        expect("HTTP 201, status HELD", d["status"] == "HELD")
        expect("Tồn kho gốc (stock) KHÔNG bị trừ", after["stock"] == before["stock"])
        expect(f"reserved tăng đúng {qty}", after["reserved"] == before["reserved"] + qty)
        expect("Bản sao kia thấy ngay (dùng chung DB)", after["reserved"] == before["reserved"] + qty)
        print(f"\n   Đã nhớ reservation_id = {d['reservation_id']}")
        print(f"   Hết hạn lúc {local_time(d['expired_at'])} giờ máy bạn (TTL {d['ttl_seconds']} giây). Dùng mục 8/9 trước lúc này.")
    else:
        print("KẾT QUẢ: không giữ được (xem lỗi ở trên). Nếu 409 là do không đủ hàng.")


def f_over():
    title("6. GIỮ QUÁ SỐ HÀNG CÒN: mong đợi 409")
    sku = ask("Nhập mã sản phẩm", "SP004")
    p = product(N1, sku)
    if not p:
        return
    qty = p["available"] + 5
    print(f"   {sku} còn available={p['available']}, thử giữ {qty} cái")
    s, d = call("POST", f"{N1}/reserve", {"sku": sku, "quantity": qty})
    line()
    print("KẾT QUẢ MONG ĐỢI: 409 OutOfStock, kho không thay đổi")
    expect("HTTP 409", s == 409)
    expect("Kho không đổi", product(N1, sku)["reserved"] == p["reserved"])


def f_retry():
    title("7. RETRY CÙNG order_id: không giữ trùng")
    sku = ask("Nhập mã sản phẩm", "SP002")
    oid = "ORD-" + uuid.uuid4().hex[:6]
    before = product(N1, sku)
    print_stock("TRƯỚC", before)
    print(f"   Gửi 2 lần cùng order_id={oid}: lần 1 vào 5001, lần 2 vào 5002 (giả lập client bấm lại do lag)")
    s1, d1 = call("POST", f"{N1}/reserve", {"sku": sku, "quantity": 1, "order_id": oid})
    s2, d2 = call("POST", f"{N2}/reserve", {"sku": sku, "quantity": 1, "order_id": oid})
    after = product(N1, sku)
    print_stock("SAU  ", after)
    line()
    print("KẾT QUẢ MONG ĐỢI: lần 1 = 201, lần 2 = 200 cùng reservation_id, chỉ giữ 1 cái")
    expect("Lần 1: 201", s1 == 201)
    expect("Lần 2: 200 và CÙNG reservation_id", s2 == 200 and d2["reservation_id"] == d1["reservation_id"])
    expect("reserved chỉ tăng 1", after["reserved"] == before["reserved"] + 1)
    if s1 == 201:
        last_reservation.update(id=d1["reservation_id"], node=N1)


def need_res():
    if not last_reservation["id"]:
        print("\n   Chưa có phiếu giữ hàng. Hãy chạy mục 5 trước.")
        return False
    print(f"   Dùng phiếu gần nhất: {last_reservation['id']}")
    return True


def f_view():
    title("8. XEM PHIẾU GIỮ HÀNG: GET /reserve/{id}")
    if not need_res():
        return
    s, d = call("GET", f"{N2}/reserve/{last_reservation['id']}")
    line()
    print("KẾT QUẢ MONG ĐỢI: HELD nếu còn hạn, PAID nếu đã thanh toán, EXPIRED nếu quá hạn, CANCELLED nếu đã huỷ")
    if s == 200:
        print(f"   Trạng thái hiện tại: {d['status']}")


def f_confirm():
    title("9. XÁC NHẬN THANH TOÁN: POST /reserve/{id}/confirm (Module 3 gọi)")
    if not need_res():
        return
    rid, node = last_reservation["id"], other(last_reservation["node"])
    _, r = call("GET", f"{N1}/reserve/{rid}", show=False)
    sku = r["sku"]
    before = product(N1, sku)
    print_stock("TRƯỚC", before)
    print(f"   Phiếu được tạo ở {last_reservation['node']}, giờ xác nhận ở bản sao KHÁC: {node}")
    s, d = call("POST", f"{node}/reserve/{rid}/confirm")
    after = product(N1, sku)
    print_stock("SAU  ", after)
    line()
    if s == 200:
        was_paid = r["status"] == "PAID"
        q = 0 if was_paid else r["quantity"]
        print(f"KẾT QUẢ MONG ĐỢI: 200, PAID, stock giảm {q}"
              + (" (đã PAID từ trước nên KHÔNG trừ lần nữa)" if was_paid else ""))
        expect("HTTP 200, status PAID", d["status"] == "PAID")
        expect(f"stock giảm đúng {q}", after["stock"] == before["stock"] - q)
    elif s == 410:
        print("KẾT QUẢ: 410 = phiếu đã HẾT HẠN, hàng đã được nhả. Đây là hành vi đúng khi xác nhận quá muộn.")
    else:
        print(f"KẾT QUẢ: HTTP {s}. Xem lỗi ở trên.")


def f_cancel():
    title("10. HUỶ GIỮ HÀNG: POST /reserve/{id}/cancel")
    if not need_res():
        return
    rid = last_reservation["id"]
    _, r = call("GET", f"{N1}/reserve/{rid}", show=False)
    before = product(N1, r["sku"])
    print_stock("TRƯỚC", before)
    s, d = call("POST", f"{N2}/reserve/{rid}/cancel")
    after = product(N1, r["sku"])
    print_stock("SAU  ", after)
    line()
    if r["status"] == "PAID":
        print("KẾT QUẢ MONG ĐỢI: 409 vì phiếu đã thanh toán thì không huỷ được")
        expect("HTTP 409", s == 409)
    else:
        print("KẾT QUẢ MONG ĐỢI: 200, CANCELLED, hàng được nhả NGAY (reserved giảm), không chờ TTL")
        expect("HTTP 200, CANCELLED", s == 200 and d["status"] == "CANCELLED")
        if r["status"] == "HELD":
            expect(f"reserved giảm {r['quantity']} ngay lập tức", after["reserved"] == before["reserved"] - r["quantity"])


def f_ttl():
    title("11. TỰ NHẢ HÀNG KHI HẾT HẠN (soft-state TTL)")
    sku = ask("Nhập mã sản phẩm", "SP003")
    before = product(N1, sku)
    print_stock("BAN ĐẦU     ", before)
    s, d = call("POST", f"{N1}/reserve", {"sku": sku, "quantity": 1})
    if s != 201:
        return
    ttl = d["ttl_seconds"]
    print_stock("NGAY SAU GIỮ", product(N1, sku))
    print(f"\n   KHÔNG ai thanh toán. Chờ {ttl + 2} giây (TTL = {ttl}s). ...")
    for left in range(ttl + 2, 0, -5):
        print(f"   ...còn {left} giây", flush=True)
        time.sleep(min(5, left))
    after = product(N1, sku)
    print_stock("SAU KHI CHỜ ", after)
    s2, d2 = call("GET", f"{N1}/reserve/{d['reservation_id']}")
    line()
    print("KẾT QUẢ MONG ĐỢI: reserved trở về như ban đầu, phiếu chuyển EXPIRED")
    expect("Hàng đã tự nhả (reserved về như ban đầu)", after["reserved"] == before["reserved"])
    expect("Phiếu có status EXPIRED", d2["status"] == "EXPIRED")
    print("   (Terminal server cũng in dòng: 'Đã nhả ... reservation hết hạn TTL')")


def f_race():
    title("12. HAI BẢN SAO TRANH NHAU MÓN CUỐI: chống bán vượt (oversell)")
    sku = ask("Nhập mã sản phẩm", "SP004")
    p = product(N1, sku)
    if not p:
        return
    avail = p["available"]
    n = int(ask("Số khách bấm mua cùng lúc", 20))
    print(f"   {sku} còn {avail} cái. {n} khách cùng giữ 1 cái, chia đều cho 5001 và 5002...")

    def hit(i):
        node = (N1, N2)[i % 2]
        try:
            r = requests.post(f"{node}/reserve", json={"sku": sku, "quantity": 1}, timeout=15)
            return r.status_code, node
        except requests.exceptions.RequestException:
            return 0, node

    with ThreadPoolExecutor(max_workers=n) as pool:
        rs = list(pool.map(hit, range(n)))
    ok = [node for s, node in rs if s == 201]
    print(f"\n<< NHẬN: {len(ok)} request thành công (201), {sum(1 for s, _ in rs if s == 409)} bị từ chối (409)")
    print(f"   Thành công ở 5001: {ok.count(N1)}, ở 5002: {ok.count(N2)}")
    after = product(N1, sku)
    print_stock("SAU", after)
    line()
    print(f"KẾT QUẢ MONG ĐỢI: đúng {min(avail, n)} thành công, available không âm")
    expect(f"Số thành công = {min(avail, n)}", len(ok) == min(avail, n))
    expect("available không âm", after["available"] >= 0)


def f_gateway():
    title("13. BÁO DANH VỚI GATEWAY: POST /admin/register")
    print("   (Nếu muốn thấy true: bật Gateway của Module 1 hoặc python scripts\\mock_gateway.py trước)")
    s, d = call("POST", f"{N1}/admin/register")
    line()
    print("KẾT QUẢ MONG ĐỢI: true nếu Gateway đang chạy, false nếu Gateway chết (server vẫn sống)")
    if s == 200:
        print(f"   registered = {d['registered']}")
        expect("Server không crash dù Gateway sống hay chết", True)


MENU = [
    ("Health: 2 bản sao còn sống", f_health),
    ("Xem kho (GET /inventory)", f_inventory),
    ("Xem 1 sản phẩm (GET /inventory/{sku})", f_one),
    ("Báo giá (GET /price)", f_price),
    ("Giữ hàng (POST /reserve)", f_reserve),
    ("Giữ quá số hàng còn (mong đợi 409)", f_over),
    ("Retry cùng order_id (không giữ trùng)", f_retry),
    ("Xem phiếu giữ hàng (GET /reserve/{id})", f_view),
    ("Xác nhận thanh toán (POST /reserve/{id}/confirm)", f_confirm),
    ("Huỷ giữ hàng (POST /reserve/{id}/cancel)", f_cancel),
    ("Tự nhả hàng khi hết hạn TTL (phải chờ)", f_ttl),
    ("2 bản sao tranh nhau món cuối (oversell)", f_race),
    ("Báo danh với Gateway", f_gateway),
]


def main():
    while True:
        print("\n" + "#" * 70)
        print("  DEMO MODULE 2 - INVENTORY & PRICING     (chọn số rồi nhấn Enter)")
        print("#" * 70)
        for i, (name, _) in enumerate(MENU, 1):
            print(f"  {i:>2}. {name}")
        print("   0. Thoát")
        if last_reservation["id"]:
            print(f"\n  (phiếu gần nhất: {last_reservation['id']})")
        try:
            choice = input("\nChọn: ").strip()
        except EOFError:
            break
        if choice == "0":
            break
        if choice.isdigit() and 1 <= int(choice) <= len(MENU):
            try:
                MENU[int(choice) - 1][1]()
            except Exception as exc:
                print(f"   Không chạy được mục này ({exc.__class__.__name__}). "
                      "Kiểm tra 2 server 5001 và 5002 còn chạy không, hoặc nhập lại cho đúng.")
            try:
                input("\n[Nhấn Enter để quay lại menu]")
            except EOFError:
                break


if __name__ == "__main__":
    main()
