# Module 1 – Service Registry (UDDI-Lite) & API Gateway / Logical Switch

Người phụ trách: **Võ Gia Huy**.  
Công nghệ: **Python + FastAPI + Requests** (đồng bộ 100% thư viện với Module 2 và Module 3). Không làm UI, test bằng Postman, in log định tuyến & failover trực tiếp trên Terminal.

---

## 1. Cấu trúc thư mục

```text
module1_gateway/
├── run.py                          # Điểm chạy: python run.py --port 8000
├── requirements.txt                # fastapi, uvicorn, requests
├── postman_collection.json         # Import vào Postman để demo & test
├── chay_gateway.bat                # Bấm đúp bật riêng Gateway (port 8000)
├── chay_kiem_tra.bat               # Bấm đúp chạy kiểm thử tự động (độc lập + tích hợp)
├── chay_demo_toan_he_thong.bat     # Bấm đúp chạy Gateway thật + Module 2 + Module 3
├── app/
│   ├── config.py                   # Cấu hình port, timeout, health check, bảng alias route
│   ├── models.py                   # Schema & chuẩn hoá dữ liệu /register, /deregister
│   ├── registry.py                 # Service Registry (RAM, chống trùng) + Round-Robin thread-safe
│   ├── router.py                   # Logical Switch: ánh xạ đường dẫn -> tên service
│   ├── proxy.py                    # Reverse Proxy forwarder (try/except, timeout, failover, 503)
│   ├── health_checker.py           # Active Health Check nền (định kỳ gọi GET {node}/health)
│   ├── routes/
│   │   ├── system_routes.py        # GET /, GET /health
│   │   ├── registry_routes.py      # POST /register, POST /deregister, GET /registry, /registry/details
│   │   └── gateway_routes.py       # Catch-all Route /{path:path}
│   └── main.py                     # Lắp ráp FastAPI app, lifespan và thứ tự router
└── scripts/
    ├── mock_backend.py             # Backend giả lập để tự test độc lập Module 1
    ├── test_gateway.py             # Bộ kiểm thử tự động toàn diện cho riêng Module 1
    └── test_integration.py         # Kiểm thử tích hợp Gateway THẬT + Module 2 THẬT (+ Module 3)
```

---

## 2. Cài đặt và chạy

```bash
cd module1_gateway
pip install -r requirements.txt
python run.py --port 8000
```

Các tham số dòng lệnh tuỳ chọn:

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--host` | `0.0.0.0` | Địa chỉ lắng nghe (nhận request từ cả localhost và máy khác trong LAN) |
| `--port` | `8000` | Cổng của API Gateway |
| `--connect-timeout` | `2.0` | Timeout kết nối TCP tới backend (giây) – phát hiện nhanh node chết |
| `--read-timeout` | `10.0` | Timeout chờ backend xử lý xong (giây) – ≥ 7s để khớp luồng `/checkout` |
| `--health-interval` | `10.0` | Chu kỳ Active Health Check (giây). Đặt `0` để tắt, demo có thể để `5` |
| `--health-threshold` | `2` | Số lần `GET /health` lỗi liên tiếp trước khi tự động gỡ node |

---

## 3. API của Gateway & Quy tắc định tuyến (Logical Switch)

### A. Các API quản lý Registry & Hệ thống

| Method | Path | Mô tả | Mã trả về |
|---|---|---|---|
| GET | `/` | Thông tin tổng quan Gateway và các service đang đăng ký | 200 |
| GET | `/health` | Kiểm tra Gateway còn sống | 200 |
| POST | `/register` | Backend node tự báo danh khi khởi động hoặc gửi heartbeat (không trùng theo `url`) | 201 (mới) / 200 (cập nhật) / 400 |
| POST | `/deregister` | Gỡ node chủ động khỏi Registry | 200 / 404 / 400 |
| GET | `/registry` | Danh bạ dạng gọn `{"inventory": [...], "order": [...]}` (thêm `?detail=true` để xem chi tiết) | 200 |
| GET | `/registry/details` | Thống kê đầy đủ: `request_count` mỗi node, `rr_index`, `registered_at`, `last_seen`, `uptime_seconds` | 200 |
| DELETE | `/registry/{service}` | Xoá toàn bộ node của một service (phục vụ quản trị / test) | 200 |

**Body mẫu của `POST /register`** (chấp nhận linh hoạt nhiều dạng để tương thích Module 2, Module 3 và Postman):
```json
{
  "service_name": "inventory",
  "ip": "127.0.0.1",
  "port": 5001,
  "url": "http://127.0.0.1:5001",
  "instance_id": "LAPTOP:5001-ab12"
}
```

### B. Catch-all Route (`/{path:path}`) & Định tuyến

| Tiền tố URL từ Client | Service đích trong Registry | Ghi chú |
|---|---|---|
| `/inventory`, `/inventory/...`, `/reserve/...`, `/price/...` | `inventory` (Module 2) | Giữ nguyên toàn bộ đường dẫn & query string |
| `/checkout`, `/checkout/...`, `/order/...`, `/accounts/...`, `/payments` | `order` (Module 3) | Giữ nguyên header `Idempotency-Key` |
| `/{ten_service_moi}/...` | `{ten_service_moi}` | **Định tuyến động:** bất kỳ service mới nào báo danh đều chạy ngay không cần sửa code Gateway |

Mọi response đi qua Gateway đều có thêm header quan sát:
- `X-Gateway-Service`: tên service đích (`inventory` / `order`...)
- `X-Gateway-Target`: URL node được Round-Robin chọn (vd `http://127.0.0.1:5001`)
- `X-Gateway-Attempts`: số node đã thử (`1` bình thường, `2` nếu vừa failover)
- Giữ nguyên `X-Served-By` từ backend để kiểm chứng trực quan trên Postman.

---

## 4. Hướng dẫn tự kiểm thử (Test)

### Cách 1: Chạy kiểm thử tự động (khuyên chạy đầu tiên)
Bấm đúp `chay_kiem_tra.bat` hoặc chạy trực tiếp trong Terminal:

```bash
# 1. Test toàn diện riêng Module 1 (10 kịch bản: register, dedup, Round-Robin,
#    giữ header/path, đăng ký động, timeout 503, 30 request lồng nhau đồng thời,
#    passive failover, active health check, deregister)
python scripts/test_gateway.py

# 2. Test ghép Gateway THẬT + 2 bản sao Module 2 THẬT (+ Module 3 nếu đã merge)
python scripts/test_integration.py
```

### Cách 2: Tự test trực quan bằng Postman & nhiều cửa sổ Terminal

1. **Khởi động cụm:** bấm đúp `chay_demo_toan_he_thong.bat` (hoặc mở từng Terminal chạy `python run.py --port 8000`, bên `module2_inventory` chạy `--port 5001` và `--port 5002`, bên `module3_order` chạy `--port 6001`).
2. **Quan sát log báo danh:** trên Terminal Gateway sẽ hiện ngay log `Đăng ký MỚI service='inventory' -> http://127.0.0.1:5001` và `5002`.
3. **Import `postman_collection.json` vào Postman** và test lần lượt:
   - **Kiểm tra Registry:** gọi `1.3 GET /registry` và `1.4 GET /registry/details` → thấy danh sách node tự động cập nhật.
   - **Kiểm tra Round-Robin & Location Transparency:** bấm Send `2.1 GET /inventory` liên tục 4–6 lần → mở tab **Headers** của response xem `X-Gateway-Target` và `X-Served-By` luân phiên `5001 → 5002 → 5001 → 5002`, đồng thời gọi lại `1.4 GET /registry/details` thấy `request_count` chia đều 50/50.
   - **Kiểm tra Failover (Failure Transparency):** đóng đột ngột Terminal `Inventory 5001` (`Ctrl+C`), sau đó bấm Send `2.1 GET /inventory` ngay → Postman **vẫn nhận 200 OK** từ `5002` (header `X-Gateway-Attempts: 2` ở request đầu tiên), Terminal Gateway hiện `[FAILOVER] ... gỡ node khỏi Registry, thử node kế tiếp`.
   - **Kiểm tra Fault Tolerance (HTTP 503):** đóng nốt Terminal `Inventory 5002` → bấm Send `2.1 GET /inventory` → nhận **HTTP 503 Service Unavailable** kèm JSON thông báo rõ ràng, Gateway không hề crash (`1.2 GET /health` vẫn `200`).
   - **Kiểm tra tự phục hồi động:** bật lại `Inventory 5001` → tự động `POST /register` lại → gọi `2.1 GET /inventory` lập tức thành công trở lại `200 OK`.
   - **Kiểm tra luồng 3 tầng (khi chạy cùng Module 3):** gửi `3.2 POST /checkout` nhiều lần cùng `Idempotency-Key` → thấy request đi vòng `Postman → Gateway → Order → Gateway → Inventory` trơn tru, không bị treo.

---

## 5. Điểm lõi học thuật (Dùng để đối đáp giảng viên)

1. **Access & Location Transparency (Tanenbaum Ch. 1 & Ch. 2):**  
   Client (Postman) chỉ biết duy nhất một địa chỉ cố định là Gateway (`http://127.0.0.1:8000`). Client không cần biết bên dưới có bao nhiêu bản sao Inventory/Order, đang chạy ở IP/Port nào hay đã chuyển sang máy khác.

2. **Logical Switch & Cân bằng tải Round-Robin (Tanenbaum Fig. 3-12):**  
   Gateway đóng vai trò tầng chuyển mạch logic ở phía trước cụm server. Với mỗi service, Gateway duy trì con trỏ vòng tròn `index = (index + 1) % len(nodes)` được bảo vệ bằng `threading.Lock` để đảm bảo phân tải đều và an toàn khi có nhiều request đồng thời.

3. **Quản lý tính động (Dynamic Service Discovery – UDDI-Lite):**  
   Không cấu hình cứng (hardcode) IP của backend. Backend khởi động tự gọi `POST /register` (có chống trùng theo `url` cho cơ chế heartbeat); backend mới (vd `shipping`) chỉ cần tự báo danh là Gateway tự định tuyến được ngay.

4. **Kết hợp Passive Failover + Active Health Check (Failure Transparency):**
   - **Passive Failover:** khi chuyển tiếp request mà gặp `ConnectionError`/`ConnectTimeout`, Gateway lập tức gỡ node chết khỏi Registry và chuyển request sang node sống kế tiếp ngay trong cùng 1 lần gọi → Client không cảm nhận được sự cố khi 1 bản sao bị sập.
   - **Active Health Check:** luồng nền định kỳ gọi `GET {node}/health` để chủ động loại bỏ node chết ngay cả khi hệ thống không có traffic. (Không dùng TTL ép buộc lên `/register` vì Module 2 mặc định chỉ báo danh 1 lần lúc khởi động.)
   - **Phân biệt ConnectionError và ReadTimeout:** lỗi kết nối (`ConnectionError`) chắc chắn node chưa xử lý nên an toàn để failover; còn `ReadTimeout` (node đã nhận request nhưng xử lý lâu) trả thẳng `503` để tránh vô tình gửi lặp thao tác không luỹ đẳng.

5. **Xử lý đồng thời lồng nhau (Re-entrant Gateway – Chống Deadlock Threadpool):**  
   Trong kiến trúc 3 tầng, luồng `/checkout` đi qua Gateway **2 lần lồng nhau** (`Client → Gateway → Module 3 → Gateway → Module 2`). Nếu Gateway chặn event loop hoặc dùng threadpool quá nhỏ, khi có hàng chục request `/checkout` cùng lúc toàn bộ worker sẽ bị chiếm để chờ Module 3, khiến lời gọi ngược từ Module 3 vào Gateway không còn worker và bị **deadlock**. Module 1 giải quyết bằng `async def` kết hợp `ThreadPoolExecutor` riêng có 128 worker.

6. **Giới hạn thực tế cần thừa nhận (nếu giảng viên hỏi nâng cao):**
   - Gateway hiện chạy 1 instance lưu Registry trên RAM nên bản thân Gateway là **Single Point of Failure (SPOF)**; nếu Gateway khởi động lại thì RAM mất danh bạ (Module 3 có heartbeat tự báo danh lại sau 10s, Module 2 có thể bật `REGISTER_HEARTBEAT_SECONDS` hoặc gọi `/admin/register`).
   - Trong hệ thống sản xuất thực tế, khắc phục bằng cách chạy nhiều Gateway sau bộ cân bằng tải tầng 4 (Active-Active / Keepalived VIP) và tách Service Registry ra cụm phân tán chịu lỗi dùng giao thức đồng thuận Raft như **Consul / etcd / ZooKeeper**.
