# Module 2 – Inventory & Pricing Service

Người phụ trách: **Lê Quốc Huy**. Viết bằng Python + FastAPI, dùng SQLite làm DB dùng chung cho các bản sao. Không có UI, test bằng Postman, log in thẳng ra Terminal.

## 0. Ghép với cả nhóm (đọc trước)

Xem file `TICH_HOP_NHOM.md`: hợp đồng API gửi Module 1 (Gateway) và Module 3 (Thanh toán).
Thử ghép khi chưa có code của 2 bạn kia: bấm đúp `chay_ghep_thu.bat` (bật Gateway giả lập, 2 bản sao Inventory, Module 3 giả lập), rồi chạy folder **10** trong Postman.

Qua Gateway, mọi API của Module 2 có tiền tố `/inventory`: `/inventory`, `/inventory/{sku}`, `/inventory/price/{sku}`, `/inventory/reserve`, `/inventory/reserve/{id}/confirm`, `/inventory/reserve/{id}/cancel`, `/inventory/health`. Gọi thẳng 5001/5002 thì dùng được cả kiểu có và không có tiền tố.

## 1. Cấu trúc thư mục

```
module2_inventory/
├── run.py                      # Điểm chạy: python run.py --port 5001
├── requirements.txt
├── postman_collection.json     # Import vào Postman
├── app/
│   ├── config.py               # Cấu hình (PORT, TTL, DB_PATH, GATEWAY_URL...) đọc từ env
│   ├── database.py             # Kết nối SQLite, schema, seed, giao dịch BEGIN IMMEDIATE
│   ├── models.py               # Schema JSON request/response (Pydantic)
│   ├── utils.py                # Xử lý thời gian UTC
│   ├── repositories/           # Chỉ chứa SQL
│   │   ├── product_repo.py
│   │   └── reservation_repo.py
│   ├── services/               # Nghiệp vụ
│   │   ├── inventory_service.py   # giữ hàng, xác nhận, huỷ, nhả hàng hết hạn
│   │   └── pricing_service.py     # tính giá + chiết khấu theo số lượng
│   ├── routes/                 # HTTP endpoints (mỏng, chỉ gọi service)
│   │   ├── inventory.py  pricing.py  reservations.py  health.py  errors.py
│   ├── background/
│   │   └── ttl_cleanup.py      # Job nền dọn reservation hết hạn
│   ├── clients/
│   │   └── registry_client.py  # POST /register lên Gateway (try/except + timeout + retry)
│   └── main.py                 # Lắp ráp app, middleware log, lifespan
└── scripts/
    ├── concurrency_test.py     # Chứng minh không oversell giữa 2 bản sao
    ├── demo_menu.py            # Menu demo từng chức năng
    ├── demo_check.py           # Kiểm tra tất cả một lèo
    ├── mock_gateway.py         # Gateway giả lập (Module 1) để thử ghép
    └── mock_order_service.py   # Module 3 giả lập để thử ghép
```

Luồng phụ thuộc một chiều: `routes → services → repositories → database`.

## 2. Cài đặt và chạy

```bash
pip install -r requirements.txt

# Terminal 1 – bản sao 1
python run.py --port 5001

# Terminal 2 – bản sao 2 (cùng source, cùng DB data/inventory.db)
python run.py --port 5002
```

Tham số tuỳ chọn:

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--port` | 5001 | Port của bản sao |
| `--ttl` | 180 | TTL giữ hàng (giây). Demo nên để `--ttl 30` cho nhanh |
| `--gateway` | `http://127.0.0.1:8000` | URL Gateway của Module 1 |
| `--advertise-host` | `127.0.0.1` | IP gửi lên Registry. Chạy nhiều máy thì đặt IP LAN thật |
| `--db` | `data/inventory.db` | File SQLite dùng chung |

Khi khởi động, mỗi bản sao tự `POST {GATEWAY_URL}/register` với body:

```json
{"service_name": "inventory", "ip": "127.0.0.1", "port": 5001,
 "url": "http://127.0.0.1:5001", "instance_id": "may:5001-ab12"}
```

Nếu Gateway chưa chạy, service ghi log cảnh báo, **thử lại mỗi 5 giây cho tới khi Gateway lên**, và trong lúc đó vẫn chạy bình thường.
> Cần thống nhất với Võ Gia Huy tên trường trong body `/register` (hiện gửi cả `ip`, `port`, `url` để Module 1 dùng trường nào cũng được).

Dữ liệu mẫu tự seed: `SP001` (10 cái), `SP002` (20), `SP003` (5), `SP004` (1 cái, dùng để demo tranh chấp). Xoá thư mục `data/` để reset.

## 3. API

| Method | Path | Mô tả | Mã trả về |
|---|---|---|---|
| GET | `/inventory` | Danh sách sp: `stock`, `reserved`, `available` | 200 |
| GET | `/inventory/{sku}` | 1 sản phẩm | 200 / 404 |
| GET | `/price/{sku}?quantity=5` | Báo giá có chiết khấu | 200 / 404 |
| POST | `/reserve` | Giữ hàng (soft-state, TTL) | 201 / 200 (lặp order_id) / 404 / 409 hết hàng |
| GET | `/reserve/{id}` | Xem reservation | 200 / 404 |
| POST | `/reserve/{id}/confirm` | **Module 3 gọi sau khi thanh toán xong** → PAID, trừ kho | 200 / 404 / 409 / 410 hết hạn |
| POST | `/reserve/{id}/cancel` | Module 3 gọi khi thanh toán lỗi → nhả hàng ngay | 200 / 409 |
| GET | `/health` | Kiểm tra node sống | 200 |
| POST | `/admin/register` | Đăng ký lại với Gateway | 200 |

Mọi response có header `X-Served-By` (vd `may:5002-ab12`) để thấy Round-Robin của Gateway đang chia request cho bản sao nào.

### Ví dụ

```http
POST /reserve
{"sku": "SP001", "quantity": 2, "order_id": "ORD-123"}
```
```json
{"reservation_id": "507b...", "sku": "SP001", "quantity": 2, "unit_price": 500000.0,
 "total_price": 1000000.0, "status": "HELD", "order_id": "ORD-123",
 "created_at": "2026-12-17T10:13:43Z", "expired_at": "2026-12-17T10:16:43Z",
 "served_by": "may:5001-a906", "ttl_seconds": 180}
```

Hết hàng → `409 {"detail": {"error": "OutOfStock", "message": "Không đủ hàng SP001: còn 0, yêu cầu 2"}}`
Confirm sau TTL → `410 {"detail": {"error": "ReservationExpired", ...}}`

### Hợp đồng với Module 3 (Nguyễn Quang Huy)

1. `POST /reserve` với `order_id` = mã đơn/UUID của checkout. Gửi lại cùng `order_id` (retry) sẽ nhận lại đúng reservation cũ, không giữ hàng thêm.
2. Lấy `reservation_id` và `total_price` (giá đã chốt) để trừ tiền.
3. Thanh toán thành công → `POST /reserve/{id}/confirm`. Gọi lại nhiều lần vẫn 200, không trừ kho 2 lần.
4. Thanh toán thất bại → `POST /reserve/{id}/cancel` (hoặc không làm gì, TTL sẽ tự nhả).
5. Nhận `410` khi confirm nghĩa là đã quá TTL: phải hoàn tiền hoặc giữ hàng lại.

## 4. Kịch bản demo

1. Chạy 2 bản sao (`--ttl 30`) và Gateway (của Module 1, hoặc `python scripts/mock_gateway.py`). Log Gateway cho thấy 2 node tự báo danh.
2. `GET http://localhost:8000/inventory` nhiều lần: `served_by` luân phiên 5001/5002 → Replication + Round-Robin.
3. **Chống oversell:** `python scripts/concurrency_test.py --sku SP004 --n 20` → đúng 1 request thành công, 19 request nhận 409, dù chia đều cho 2 bản sao.
4. **Soft-state:** giữ hàng SP003 hết 5 cái → `available = 0`. Không confirm, đợi 30 giây → log `Đã nhả 1 reservation hết hạn TTL`, `available` về 5.
5. **Failure transparency:** tắt Terminal 5002 (Ctrl+C) → request qua Gateway vẫn được 5001 phục vụ, không mất dữ liệu vì server không giữ state.
6. **Gateway chết:** tắt Gateway rồi khởi động lại Module 2 → log cảnh báo nhưng service không crash.

Kết quả đã chạy thử: 30 request đồng thời vào SP001 (10 cái) → 10 thành công (5 ở mỗi node), 20 nhận 409, `available = 0`. Sau TTL, 10 reservation tự nhả.

## 4b. Tự chạy demo và tự kiểm tra đúng/sai

Bật 2 bản sao (nên dùng `--ttl 10` cho nhanh), rồi chạy:

```bash
python scripts/demo_check.py
```

Script gọi lần lượt: health, kho, báo giá, giữ hàng, lỗi hết hàng, order_id lặp, confirm, cancel, tranh chấp đồng thời và hết hạn TTL. Mỗi bước in `[PASS]` hoặc `[FAIL]`, cuối cùng in tổng kết (lần chạy thử: 38 PASS, 0 FAIL). Chạy lại nhiều lần được; hết hàng thì xoá thư mục `data` để reset.

## 5. Điểm học thuật để đối đáp

**Soft-state reservation và tránh deadlock.** Giữ hàng là "trạng thái mềm": nó có thời hạn và tự biến mất nếu không được làm mới/xác nhận. Nếu Module 3 sập hoặc mạng đứt giữa chừng, không có ai giữ "khoá" tài nguyên mãi mãi; sau TTL hàng tự trở lại. Đây là Failure Transparency: người mua khác không nhận ra có sự cố, và không cần người quản trị can thiệp.

**Không trừ thẳng tồn kho.** `products.stock` chỉ bị trừ khi reservation chuyển sang PAID. Số có thể bán được tính động: `available = stock − Σ(quantity của reservation HELD và expired_at > now)`.

**Lazy expiry + job nền.** Tính đúng không phụ thuộc vào job dọn dẹp: mọi truy vấn đã tự bỏ qua reservation quá hạn. Job nền chỉ đổi trạng thái HELD → EXPIRED cho DB sạch và để log khi demo. Vì vậy kể cả khi cả hai bản sao đều tắt rồi bật lại sau 1 giờ, dữ liệu vẫn đúng.

**Stateless và scale-out.** Server không có session, không cache trong RAM; mọi trạng thái nằm ở DB dùng chung. Request bất kỳ có thể rơi vào bản sao bất kỳ (thấy qua `X-Served-By`), nên thêm bản sao chỉ là chạy thêm `python run.py --port 5003`.

**Tính nhất quán khi nhân bản (chống oversell).** Hai bản sao cùng đọc "còn 1" rồi cùng giữ là race condition kiểu check-then-act. Giải pháp: kiểm tra tồn và insert reservation nằm trong một giao dịch `BEGIN IMMEDIATE`, lấy khoá ghi ngay từ đầu, nên các giao dịch giữ hàng được tuần tự hoá (serializable) ở tầng DB.

**Idempotency phía Module 2.** `confirm` gọi lại nhiều lần không trừ kho hai lần; `reserve` cùng `order_id` không giữ thêm hàng (unique index trên `order_id`). Điều này khớp với thanh toán luỹ đẳng của Module 3: retry ở bất kỳ bước nào đều an toàn.

**Fault tolerance khi gọi Registry.** Gọi Gateway có timeout 2s, try/except, retry ở luồng nền. Gateway chết không kéo Module 2 chết theo (loose coupling).

**Giới hạn cần thừa nhận (nếu bị hỏi).** DB dùng chung là điểm lỗi đơn (SPOF) và điểm nghẽn ghi. SQLite phù hợp demo trên 1 máy; triển khai thật nhiều máy sẽ dùng PostgreSQL/MySQL với `SELECT ... FOR UPDATE` hoặc `UPDATE ... WHERE available >= qty`, và nhân bản DB (primary–replica). Đồng hồ: `expired_at` lấy theo đồng hồ của bản sao tạo reservation; chạy nhiều máy cần đồng bộ NTP.
